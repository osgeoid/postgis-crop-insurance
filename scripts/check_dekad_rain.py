"""Recompute paddy-weighted dekad rainfall outside the database and compare it with idx.dekad_rain.

  python scripts/check_dekad_rain.py
  python scripts/check_dekad_rain.py --units 3212 3301 3505 --dekads 1982-07-11 2019-08-21 2025-12-21

For each unit and dekad: the unit's MoA paddy polygons (from ref.paddy_moa2015) are reduced to their inside
point with shapely, placed in a CHIRPS cell with the daily GeoTIFF's own transform (rasterio), the daily files
of the dekad (prepare_chirps.py output, E:/temp/pgci/chirps/rnl_java) are summed with numpy, and the weighted
mean is compared with the SQL result for regime 'all', 'irrigated' and 'rainfed'.
"""
import os

os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")

import argparse
import datetime as dt
from pathlib import Path

import numpy as np
import psycopg
import rasterio
import shapely

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
DAILY = Path("E:/temp/pgci/chirps/rnl_java")


def dekad_days(start: dt.date) -> list:
    if start.day < 21:
        return [start + dt.timedelta(days=i) for i in range(10)]
    nxt = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return [start + dt.timedelta(days=i) for i in range((nxt - start).days)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--units", nargs="+", default=["3212", "3301", "3505", "3603", "3404"])
    ap.add_argument("--dekads", nargs="+", default=["1982-07-11", "1997-09-21", "2019-08-21", "2024-02-21", "2025-12-21"])
    args = ap.parse_args()
    worst = 0.0
    with psycopg.connect(**DSN) as c:
        for code in args.units:
            rows = c.execute("SELECT regime, area_ha, ST_AsBinary(geometry) FROM ref.paddy_moa2015 "
                             "WHERE kabupaten_code = %s", [code]).fetchall()
            regime = np.array([r[0] for r in rows])
            ha = np.array([r[1] for r in rows], dtype="float64")
            pts = shapely.point_on_surface(shapely.from_wkb([bytes(r[2]) for r in rows]))
            x, y = shapely.get_x(pts), shapely.get_y(pts)
            for s in args.dekads:
                start = dt.date.fromisoformat(s)
                days = dekad_days(start)
                total = None
                for d in days:
                    with rasterio.open(DAILY / str(d.year) / f"chirps3_rnl_java_{d:%Y%m%d}.tif") as r:
                        a = r.read(1).astype("float64")
                        t = r.transform
                    a[a == -9999] = np.nan
                    total = a if total is None else total + a
                col = np.floor((x - t.c) / t.a).astype(int)
                row = np.floor((y - t.f) / t.e).astype(int)
                val = total[row, col]
                for reg, mask in (("all", np.ones(len(ha), bool)), ("irrigated", regime == "irrigated"),
                                  ("rainfed", regime == "rainfed")):
                    m = mask & ~np.isnan(val)
                    if not m.any():
                        continue
                    mine = float((val[m] * ha[m]).sum() / ha[m].sum())
                    got = c.execute("SELECT mm FROM idx.dekad_rain WHERE kabupaten_code = %s AND regime = %s "
                                    "AND dekad_start = %s", [code, reg, start]).fetchone()
                    diff = abs(mine - got[0]) if got else float("nan")
                    worst = max(worst, diff if got else worst)
                    print(f"{code} {start} {reg:9s}: numpy {mine:9.4f} mm, SQL {got[0] if got else 'missing':>9} mm, "
                          f"|diff| {diff:.2e}")
    print(f"largest difference: {worst:.2e} mm")


if __name__ == "__main__":
    main()
