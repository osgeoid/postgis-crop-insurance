"""Build the inputs of the rainfall index in schema idx: insured units, paddy weights, dekad rasters, dekad rain.

  python scripts/build_index_inputs.py              build what is missing
  python scripts/build_index_inputs.py --replace    drop and rebuild all four tables

Decisions behind it (methods.md): Q1 CHIRPS v3 rnl summed to dekads; Q2 the insured unit is a kabupaten/kota
with at least 1,000 ha of MoA paddy; Q3 paddy = ref.paddy_moa2015.

  idx.insured_unit   code, name, paddy_ha, irrigated_ha, rainfed_ha for kabupaten/kota with >= 1,000 ha paddy
  idx.paddy_weight   kabupaten_code, regime, col, row, ha: paddy area of each unit and irrigation regime in each
                     CHIRPS cell (col/row are the 1-based pixel indices of raw.chirps_rnl_daily). A paddy polygon
                     goes to the cell holding its inside point (ST_PointOnSurface); ledger L41 measures the error
                     against an exact intersection (1.5-5.5% of paddy ha moves to a neighbouring cell).
  idx.chirps_dekad   dekad_start, dekad_end, n_days, rast = ST_Union(rast, 'SUM') of the daily rasters. A dekad is
                     days 1-10, 11-20 or 21 to month end; only complete dekads are kept.
  idx.dekad_rain     kabupaten_code, regime ('all', 'irrigated', 'rainfed'), dekad_start, mm: paddy-weighted mean
                     dekad rainfall, sum(value * ha) / sum(ha) over the unit's cells, for every unit with paddy.

Connection: localhost, postgres, pgpass.
"""
import argparse
import datetime as dt
import time

import psycopg
from psycopg import sql

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
MIN_HA = 1000

STEPS = {
    "idx.insured_unit": f"""
        CREATE TABLE idx.insured_unit AS
        SELECT k.code, k.name, round(sum(p.area_ha)::numeric, 1) AS paddy_ha,
               round((sum(p.area_ha) FILTER (WHERE p.regime = 'irrigated'))::numeric, 1) AS irrigated_ha,
               round((sum(p.area_ha) FILTER (WHERE p.regime = 'rainfed'))::numeric, 1) AS rainfed_ha
        FROM ref.kabupaten k JOIN ref.paddy_moa2015 p ON p.kabupaten_code = k.code
        GROUP BY k.code, k.name
        HAVING sum(p.area_ha) >= {MIN_HA};
        ALTER TABLE idx.insured_unit ADD PRIMARY KEY (code);""",

    # Cell indices from the raster's own georeference, so the weights fit raw.chirps_rnl_daily exactly.
    "idx.paddy_weight": """
        CREATE TABLE idx.paddy_weight AS
        WITH g AS (SELECT ST_UpperLeftX(rast) AS x0, ST_UpperLeftY(rast) AS y0, ST_ScaleX(rast) AS dx,
                          ST_ScaleY(rast) AS dy, ST_Width(rast) AS w, ST_Height(rast) AS h
                   FROM raw.chirps_rnl_daily WHERE day = '2020-01-01'),
             p AS (SELECT kabupaten_code, regime, area_ha, ST_PointOnSurface(geometry) AS pt FROM ref.paddy_moa2015)
        SELECT p.kabupaten_code, p.regime,
               floor((ST_X(p.pt) - g.x0) / g.dx)::int + 1 AS col,
               floor((ST_Y(p.pt) - g.y0) / g.dy)::int + 1 AS row,
               sum(p.area_ha) AS ha
        FROM p, g
        GROUP BY 1, 2, 3, 4;
        ALTER TABLE idx.paddy_weight ADD PRIMARY KEY (kabupaten_code, regime, col, row);""",

    "idx.chirps_dekad": """
        CREATE TABLE idx.chirps_dekad AS
        WITH d AS (SELECT day, rast,
                          make_date(extract(year FROM day)::int, extract(month FROM day)::int,
                                    CASE WHEN extract(day FROM day) <= 10 THEN 1
                                         WHEN extract(day FROM day) <= 20 THEN 11 ELSE 21 END) AS dekad_start
                   FROM raw.chirps_rnl_daily)
        SELECT dekad_start, max(day) AS dekad_end, count(*)::int AS n_days,
               ST_Union(rast, 'SUM' ORDER BY day) AS rast   -- fixed order: reproducible float sums (L149)
        FROM d GROUP BY dekad_start
        HAVING count(*) = CASE WHEN extract(day FROM dekad_start) < 21 THEN 10
                               ELSE (date_trunc('month', dekad_start) + interval '1 month')::date - dekad_start END;
        ALTER TABLE idx.chirps_dekad ADD PRIMARY KEY (dekad_start);""",

    "idx.dekad_rain": """
        CREATE TABLE idx.dekad_rain AS
        WITH px AS (SELECT d.dekad_start, p.x AS col, p.y AS row, p.val
                    FROM idx.chirps_dekad d, LATERAL ST_PixelAsPoints(d.rast, 1, true) p),
             w AS (SELECT kabupaten_code, regime, col, row, ha FROM idx.paddy_weight
                   UNION ALL
                   SELECT kabupaten_code, 'all', col, row, sum(ha) FROM idx.paddy_weight GROUP BY 1, 3, 4)
        SELECT w.kabupaten_code, w.regime, px.dekad_start, sum(px.val * w.ha) / sum(w.ha) AS mm, sum(w.ha) AS ha_used
        FROM w JOIN px USING (col, row)
        GROUP BY 1, 2, 3;
        ALTER TABLE idx.dekad_rain ADD PRIMARY KEY (kabupaten_code, regime, dekad_start);""",
}
COMMENTS = {
    "idx.insured_unit": f"Insured units (Q2): kabupaten/kota with at least {MIN_HA} ha of MoA paddy (ref.paddy_moa2015).",
    "idx.paddy_weight": "MoA paddy ha per kabupaten, regime and CHIRPS cell (col/row of raw.chirps_rnl_daily), "
                        "polygons assigned by ST_PointOnSurface (ledger L41).",
    "idx.chirps_dekad": "CHIRPS v3 rnl dekad totals (mm), ST_Union(rast, 'SUM') of raw.chirps_rnl_daily; complete dekads only.",
    "idx.dekad_rain": "Paddy-weighted dekad rainfall (mm) per kabupaten/kota and regime (all, irrigated, rainfed); "
                      "ha_used = paddy ha in non-nodata cells.",
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replace", action="store_true")
    args = ap.parse_args()
    with psycopg.connect(**DSN, autocommit=True) as c:
        c.execute("CREATE SCHEMA IF NOT EXISTS idx")
        if args.replace:
            c.execute("DROP TABLE IF EXISTS idx.dekad_rain, idx.chirps_dekad, idx.paddy_weight, idx.insured_unit")
        for table, ddl in STEPS.items():
            if c.execute("SELECT to_regclass(%s)", [table]).fetchone()[0]:
                continue
            t = time.time()
            s, n = table.split(".")
            # one transaction per table: a failed step leaves no half-built table that later runs would skip
            with c.transaction():
                for stmt in [x for x in ddl.split(";") if x.strip()]:
                    c.execute(stmt)
                c.execute(sql.SQL("COMMENT ON TABLE {}.{} IS {}").format(
                    sql.Identifier(s), sql.Identifier(n),
                    sql.Literal(f"{COMMENTS[table]} Built {dt.date.today()} by scripts/build_index_inputs.py.")))
                c.execute(sql.SQL("ANALYZE {}.{}").format(sql.Identifier(s), sql.Identifier(n)))
            rows = c.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            print(f"{table}: {rows:,} rows in {time.time() - t:.0f} s", flush=True)

        print("== checks")
        units, paddy, share = c.execute(
            "SELECT count(*), sum(paddy_ha), sum(paddy_ha) / (SELECT sum(area_ha) FROM ref.paddy_moa2015) "
            "FROM idx.insured_unit").fetchone()
        print(f"insured units {units}, paddy {paddy:,.0f} ha ({share:.2%} of MoA paddy)")
        wsum, psum = c.execute("SELECT (SELECT sum(ha) FROM idx.paddy_weight), "
                               "(SELECT sum(area_ha) FROM ref.paddy_moa2015)").fetchone()
        print(f"weights sum {wsum:,.1f} ha vs paddy layer {psum:,.1f} ha")
        off = c.execute("SELECT count(*), coalesce(sum(ha), 0) FROM idx.paddy_weight "
                        "WHERE col < 1 OR col > 225 OR row < 1 OR row > 76").fetchone()
        print(f"weights outside the raster: {off[0]} cells, {off[1]:,.1f} ha")
        nd = c.execute("""SELECT count(*), coalesce(sum(w.ha), 0) FROM idx.paddy_weight w
                          WHERE NOT EXISTS (SELECT 1 FROM ST_PixelAsPoints((SELECT rast FROM idx.chirps_dekad
                                            ORDER BY dekad_start LIMIT 1), 1, true) p
                                            WHERE p.x = w.col AND p.y = w.row)""").fetchone()
        print(f"weights in nodata cells: {nd[0]} cells, {nd[1]:,.1f} ha")
        n, first, last, bad = c.execute("SELECT count(*), min(dekad_start), max(dekad_end), "
                                        "count(*) FILTER (WHERE n_days NOT BETWEEN 8 AND 11) FROM idx.chirps_dekad").fetchone()
        print(f"dekads {n:,}, {first} to {last}, with odd day counts {bad}")
        miss = c.execute("""SELECT count(*) FROM idx.insured_unit u WHERE NOT EXISTS
                            (SELECT 1 FROM idx.dekad_rain r WHERE r.kabupaten_code = u.code AND r.regime = 'all')""").fetchone()[0]
        per = c.execute("""SELECT min(n), max(n) FROM (SELECT kabupaten_code, count(*) n FROM idx.dekad_rain
                           WHERE regime = 'all' GROUP BY 1) s""").fetchone()
        print(f"insured units without dekad rain: {miss}; dekads per unit (all): {per[0]} to {per[1]}")
        print("size:", c.execute("SELECT pg_size_pretty(sum(pg_total_relation_size(c.oid))) FROM pg_class c "
                                 "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'idx' "
                                 "AND c.relkind = 'r'").fetchone()[0])


if __name__ == "__main__":
    main()
