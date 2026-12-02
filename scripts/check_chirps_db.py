"""Check raw.chirps_rnl_daily against the CHIRPS pentad files: dekad sums made in SQL vs pentad pairs.

  python scripts/check_chirps_db.py
  python scripts/check_chirps_db.py --dekads 1981-01-01 2019-01-21 2023-01-01 2025-02-21

A dekad is days 1-10, 11-20 or 21 to month end; a CHIRPS pentad is days 1-5, 6-10, 11-15, 16-20, 21-25 or
26 to month end, so each dekad is exactly two pentads. For each dekad the database sums its days with
ST_Union(rast, 'SUM'), returns the result as GeoTIFF, and every Java cell is compared with the sum of the two
pentad bands (H:/temp/chirps/pentad/chirps3_pentad_idn_bbox_<year>.tif, bands pYYYYMMDD). The default dekads
include the two months that are split over two daily files and a dekad with pilot-file repeats (ledger L32).
The last default dekad (2025-12-21) failed until 2025-10-01..2026-09-30 were replaced with CHC's current
release (fetch_chirps_cog.py, ledger L36-L37); it stays in the list as a guard.
"""
import os

os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")

import argparse
import datetime as dt

import numpy as np
import psycopg
import rasterio
from rasterio.io import MemoryFile

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
PENTAD = "H:/temp/chirps/pentad/chirps3_pentad_idn_bbox_{year}.tif"
DEFAULT = ["1981-01-01", "1997-08-11", "2015-09-21", "2018-09-01", "2018-09-11", "2019-01-11", "2019-01-21",
           "2023-01-01", "2023-01-11", "2024-02-21", "2025-12-21"]


def dekad_end(start: dt.date) -> dt.date:
    if start.day < 21:
        return start + dt.timedelta(days=9)
    nxt = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return nxt - dt.timedelta(days=1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dekads", nargs="+", default=DEFAULT, help="first day of each dekad (day 1, 11 or 21)")
    args = ap.parse_args()
    worst = 0.0
    with psycopg.connect(**DSN) as c:
        for s in args.dekads:
            start = dt.date.fromisoformat(s)
            end = dekad_end(start)
            n, tif = c.execute(
                "SELECT count(*), ST_AsGDALRaster(ST_Union(rast, 'SUM'), 'GTiff') "
                "FROM raw.chirps_rnl_daily WHERE day BETWEEN %s AND %s", [start, end]).fetchone()
            with MemoryFile(bytes(tif)) as mem, mem.open() as db:
                a = db.read(1).astype("float64")
                nd = db.nodata
                west, north = db.transform.c, db.transform.f
                res = db.transform.a
            a[a == nd] = np.nan
            p2 = start + dt.timedelta(days=5)
            with rasterio.open(PENTAD.format(year=start.year)) as p:
                names = list(p.descriptions)
                bands = [names.index(f"p{d:%Y%m%d}") + 1 for d in (start, p2)]
                col0 = int(round((west - p.transform.c) / p.transform.a))
                row0 = int(round((north - p.transform.f) / p.transform.e))
                b = p.read(bands, window=((row0, row0 + a.shape[0]), (col0, col0 + a.shape[1]))).astype("float64")
                b[(b == p.nodata) | np.isnan(b)] = np.nan
                b = b.sum(axis=0)
            both = ~np.isnan(a) & ~np.isnan(b)
            diff = float(np.abs(a[both] - b[both]).max())
            worst = max(worst, diff)
            print(f"dekad {start}..{end}: {n} days in the table, {int(both.sum())} cells compared, "
                  f"{int((np.isnan(a) != np.isnan(b)).sum())} nodata mismatches, max |SQL dekad - pentads| {diff:.5f} mm, "
                  f"Java mean {np.nanmean(a):.1f} mm, grid step {res}")
    print(f"largest difference over all dekads: {worst:.5f} mm")


if __name__ == "__main__":
    main()
