"""Compare the Earth Engine CHIRPS exports with CHC's own files over Java (ledger L12, L36).

  python scripts/check_chirps_chc.py --months 2024-10 2025-10 2025-11 2025-12 --days 2025-12-25

Needs CHC files already downloaded into --chc (from https://data.chc.ucsb.edu/products/CHIRPS/v3.0/):
  monthly/global/tifs/chirps-v3.0.<YYYY>.<MM>.tif           for --months
  daily/final/rnl/<YYYY>/chirps-v3.0.rnl.<YYYY>.<MM>.<DD>.tif for --days
For each month it sums the local daily Java files (prepare_chirps.py output, the same values as
raw.chirps_rnl_daily) and the six pentad bands of the pentad export, and compares both with CHC's monthly
total, cell by cell over Java land. For each day it compares the local daily file with CHC's daily file.
Grids are matched by cell position (all are 0.05 degree; offsets from each file's own transform).
"""
import os

os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")

import argparse
import calendar
from pathlib import Path

import numpy as np
import rasterio

JAVA_DAILY = Path("E:/temp/pgci/chirps/rnl_java")
PENTAD = "H:/temp/chirps/pentad/chirps3_pentad_idn_bbox_{year}.tif"


def read_like(path, band, ref) -> np.ndarray:
    """Read `band` of `path` on the cells of raster `ref` (same 0.05 degree grid), nodata and NaN as NaN."""
    with rasterio.open(path) as r:
        col0 = int(round((ref.transform.c - r.transform.c) / r.transform.a))
        row0 = int(round((ref.transform.f - r.transform.f) / r.transform.e))
        a = r.read(band, window=((row0, row0 + ref.height), (col0, col0 + ref.width))).astype("float64")
        if r.nodata is not None:
            a[a == r.nodata] = np.nan
        a[a < -999] = np.nan
    return a


def report(label: str, a: np.ndarray, b: np.ndarray) -> None:
    ok = ~np.isnan(a) & ~np.isnan(b)
    d = np.abs(a[ok] - b[ok])
    print(f"  {label}: {int(ok.sum())} cells, max |diff| {d.max():.4f} mm, mean |diff| {d.mean():.4f} mm, "
          f"cells over 0.01 mm {int((d > 0.01).sum())}, Java mean {np.nanmean(a[ok]):.2f} vs {np.nanmean(b[ok]):.2f} mm")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chc", default="E:/temp/pgci/chirps/chc")
    ap.add_argument("--months", nargs="*", default=[])
    ap.add_argument("--days", nargs="*", default=[])
    args = ap.parse_args()
    chc = Path(args.chc)
    for ym in args.months:
        y, m = (int(x) for x in ym.split("-"))
        days = sorted((JAVA_DAILY / str(y)).glob(f"chirps3_rnl_java_{y}{m:02d}*.tif"))
        if len(days) != calendar.monthrange(y, m)[1]:
            print(f"{ym}: {len(days)} local daily files, skipped"); continue
        with rasterio.open(days[0]) as ref:
            local = sum(read_like(f, 1, ref) for f in days)
            official = read_like(chc / f"chirps-v3.0.{y}.{m:02d}.tif", 1, ref)
            with rasterio.open(PENTAD.format(year=y)) as p:
                names = list(p.descriptions)
            bands = [names.index(n) + 1 for n in names if n.startswith(f"p{y}{m:02d}")]
            pentads = sum(read_like(PENTAD.format(year=y), b, ref) for b in bands)
        print(f"{ym} (CHC monthly vs exports):")
        report("daily export, summed ", local, official)
        report("pentad export, summed", pentads, official)
    for d in args.days:
        y, m, dd = d.split("-")
        with rasterio.open(JAVA_DAILY / y / f"chirps3_rnl_java_{y}{m}{dd}.tif") as ref:
            local = read_like(JAVA_DAILY / y / f"chirps3_rnl_java_{y}{m}{dd}.tif", 1, ref)
            official = read_like(chc / f"chirps-v3.0.rnl.{y}.{m}.{dd}.tif", 1, ref)
        print(f"{d} (CHC daily rnl vs daily export):")
        report("daily export         ", local, official)


if __name__ == "__main__":
    main()
