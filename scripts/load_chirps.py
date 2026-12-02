"""Load the daily Java CHIRPS GeoTIFFs (from prepare_chirps.py) into raw.chirps_rnl_daily with raster2pgsql.

  python scripts/load_chirps.py              load the years not yet in the table, then finish the table
  python scripts/load_chirps.py --replace    drop the table and load everything again
  python scripts/load_chirps.py --years 2025 2026    reload these years (after fetch_chirps_cog.py, ledger L36)

One row per day: rast (one band, mm/day, nodata -9999), filename, day (date, unique). Each year is one
raster2pgsql run piped into psql (password from pgpass):

  raster2pgsql -s 4326 -n filename -Y [-c | -a] <dir>/<year>/*.tif raw.chirps_rnl_daily | psql ...

No -t: every file is 225 x 76 cells and becomes one row. raster2pgsql skips rasters that are entirely
nodata unless -k is given; the per-year counts printed at the end would show such a loss. All rows cover
the same extent, so a GiST index on rast would not narrow any query: the index is on day instead.
"""
import argparse
import datetime as dt
import os
import subprocess
from pathlib import Path

import psycopg

BIN = Path("C:/Program Files/PostgreSQL/18/bin")
SRC = Path("E:/temp/pgci/chirps/rnl_java")
TABLE = "raw.chirps_rnl_daily"
DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")


def load_year(folder: Path, create: bool) -> None:
    env = dict(os.environ, GDAL_DATA=str(BIN.parent / "gdal-data"))
    r2p = [str(BIN / "raster2pgsql.exe"), "-s", "4326", "-n", "filename", "-Y", "-c" if create else "-a",
           str(folder / "*.tif"), TABLE]
    psql = [str(BIN / "psql.exe"), "-h", DSN["host"], "-p", str(DSN["port"]), "-U", DSN["user"], "-d", DSN["dbname"],
            "-X", "-q", "-v", "ON_ERROR_STOP=1"]
    p1 = subprocess.Popen(r2p, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    p2 = subprocess.run(psql, stdin=p1.stdout, capture_output=True, text=True, env=env)
    p1.stdout.close()
    if p1.wait() or p2.returncode:
        raise SystemExit(f"{folder.name}: raster2pgsql exit {p1.returncode}, psql exit {p2.returncode}\n{p2.stderr[-2000:]}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default=str(SRC))
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--years", nargs="+", default=[], help="delete these years from the table and load them again")
    args = ap.parse_args()
    years = sorted(p for p in Path(args.src).iterdir() if p.is_dir() and p.name.isdigit())

    with psycopg.connect(**DSN, autocommit=True) as c:
        if args.replace:
            c.execute(f"DROP TABLE IF EXISTS {TABLE}")
        exists = c.execute("SELECT to_regclass(%s)", [TABLE]).fetchone()[0] is not None
        done = set()
        if exists:
            c.execute("SELECT DropRasterConstraints(rastschema => 'raw', rasttable => 'chirps_rnl_daily', "
                      "rastcolumn => 'rast', srid => true)")   # named: 3 plain names pick another overload
            # raster2pgsql appends leave `day` empty; it is filled below and made NOT NULL again.
            if c.execute("SELECT 1 FROM information_schema.columns WHERE table_schema = 'raw' "
                         "AND table_name = 'chirps_rnl_daily' AND column_name = 'day'").fetchone():
                c.execute(f"ALTER TABLE {TABLE} ALTER COLUMN day DROP NOT NULL")
            for y in args.years:
                n = c.execute(f"DELETE FROM {TABLE} WHERE filename LIKE %s", [f"%\\_{int(y)}____.tif"]).rowcount
                print(f"{y}: deleted {n} rows to reload", flush=True)
            done = {r[0] for r in c.execute(f"SELECT DISTINCT substring(filename from '_(\\d{{4}})\\d{{4}}\\.tif$') "
                                            f"FROM {TABLE}")}

    for y in years:
        if y.name in done:
            continue
        t = dt.datetime.now()
        load_year(y, create=not exists)
        exists = True
        print(f"{y.name}: loaded in {(dt.datetime.now() - t).total_seconds():.0f} s", flush=True)

    with psycopg.connect(**DSN, autocommit=True) as c:
        c.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS day date")
        c.execute(f"UPDATE {TABLE} SET day = to_date(substring(filename from '(\\d{{8}})\\.tif$'), 'YYYYMMDD') "
                  f"WHERE day IS NULL")
        c.execute(f"ALTER TABLE {TABLE} ALTER COLUMN day SET NOT NULL")
        c.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS chirps_rnl_daily_day ON {TABLE} (day)")
        c.execute("SELECT AddRasterConstraints(rastschema => 'raw', rasttable => 'chirps_rnl_daily', "
                  "rastcolumn => 'rast', srid => true)")   # named, see DropRasterConstraints above
        c.execute(f"COMMENT ON TABLE {TABLE} IS 'CHIRPS v3.0 daily rainfall, rnl (ERA5-disaggregated pentads), mm/day, "
                  f"Java window 105.05-116.30 E, 8.80-5.00 S, source grid 0.05 degree, nodata -9999. Source: Earth Engine "
                  f"UCSB-CHC/CHIRPS/V3/DAILY_RNL exports in H:/temp/chirps/daily, cut by scripts/prepare_chirps.py, "
                  f"loaded {dt.date.today()} by scripts/load_chirps.py (raster2pgsql). Ledger L10-L11, L27-L28.'")
        c.execute(f"VACUUM ANALYZE {TABLE}")
        n, first, last = c.execute(f"SELECT count(*), min(day), max(day) FROM {TABLE}").fetchone()
        print(f"{TABLE}: {n:,} days, {first} to {last}")
        bad = c.execute(f"""
            SELECT extract(year FROM day)::int AS y, count(*) AS n,
                   (make_date(extract(year FROM day)::int, 12, 31) - make_date(extract(year FROM day)::int, 1, 1) + 1) AS days
            FROM {TABLE} GROUP BY 1 HAVING count(*) <> (make_date(extract(year FROM day)::int, 12, 31)
                                                        - make_date(extract(year FROM day)::int, 1, 1) + 1)
            ORDER BY 1""").fetchall()
        print("years with fewer rows than calendar days:", bad or "none")
        for row in c.execute("SELECT srid, scale_x, scale_y, blocksize_x, blocksize_y, num_bands, pixel_types, "
                             "nodata_values, same_alignment FROM raster_columns WHERE r_table_schema = 'raw' "
                             "AND r_table_name = 'chirps_rnl_daily'"):
            print("raster_columns:", row)
        print("size:", c.execute(f"SELECT pg_size_pretty(pg_total_relation_size('{TABLE}'))").fetchone()[0])


if __name__ == "__main__":
    main()
