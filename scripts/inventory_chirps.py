"""Inventory the local CHIRPS v3 daily archive (Earth Engine exports, one GeoTIFF per month, one band per day).

  python scripts/inventory_chirps.py                       default folder H:/temp/chirps/daily
  python scripts/inventory_chirps.py --root D:/chirps/daily --sample 2024-01

For each variant folder (pycpt_CHIRPS3_IDN_rnl, pycpt_CHIRPS3_IDN_sat) it reports the first and last day,
missing days, files whose days are already covered by another file (duplicates to skip when loading),
and the total size. For one sample month it prints the grid (CRS, resolution, bounds, size, band names)
and how nodata is encoded, plus rainfall statistics over a Java box.

Reads file names and raster metadata only; writes nothing.
"""
import argparse
import datetime as dt
import re
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import from_bounds

JAVA_BOX = (105.0, -9.0, 114.7, -5.0)        # lon min, lat min, lon max, lat max (xdssat rice-java box)
NAME = re.compile(r"_(\d{8})_(\d{8})\.tif$")


def day_span(name: str) -> tuple:
    a, b = (dt.datetime.strptime(x, "%Y%m%d").date() for x in NAME.search(name).groups())
    return a, b


def coverage(folder: Path) -> None:
    files = {f.name: (*day_span(f.name), f.stat().st_size) for f in sorted(folder.glob("*.tif"))}
    days, size = set(), 0
    for a, b, s in files.values():
        days |= {a + dt.timedelta(i) for i in range((b - a).days + 1)}
        size += s
    # A file is redundant when another single file spans all its days (longer span wins; ties by name).
    dupes = [n for n, (a, b, _) in files.items()
             if any(m != n and a2 <= a and b2 >= b and ((b2 - a2) > (b - a) or m < n)
                    for m, (a2, b2, _) in files.items())]
    lo, hi = min(days), max(days)
    missing = [lo + dt.timedelta(i) for i in range((hi - lo).days + 1) if lo + dt.timedelta(i) not in days]
    print(f"{folder.name}: {len(list(folder.glob('*.tif')))} files, {lo} to {hi}, {len(days)} days, "
          f"{len(missing)} missing {missing[:5]}, {size / 1e9:.2f} GB")
    print(f"  files fully covered by others (skip when loading): {dupes}")


def sample(path: Path) -> None:
    with rasterio.open(path) as r:
        a = r.read(1)
        print(f"sample {path.name}: {r.crs}, res {r.res[0]:.4f}, bounds {tuple(round(v, 3) for v in r.bounds)}, "
              f"{r.width} x {r.height}, {r.count} bands ({r.descriptions[0]} ...), {r.dtypes[0]}, nodata {r.nodata}")
        print(f"  band 1 cells: NaN {int(np.isnan(a).sum())}, equal to nodata {int((a == r.nodata).sum())}, "
              f"other {int(np.isfinite(a).sum() - (a == r.nodata).sum())}, total {a.size}")
        j = r.read(window=from_bounds(*JAVA_BOX, r.transform)).astype("float64")
        j[j == r.nodata] = np.nan
        print(f"  Java box {JAVA_BOX}, all bands: share without data {np.isnan(j).mean():.3f}, "
              f"min {np.nanmin(j):.2f}, mean {np.nanmean(j):.2f}, max {np.nanmax(j):.2f} mm/day")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default="H:/temp/chirps/daily")
    ap.add_argument("--sample", default="2024-01", help="month YYYY-MM of the rnl file to describe")
    args = ap.parse_args()
    root = Path(args.root)
    for variant in ("rnl", "sat"):
        folder = root / f"pycpt_CHIRPS3_IDN_{variant}"
        if folder.is_dir():
            coverage(folder)
    y, m = args.sample.split("-")
    hits = sorted((root / "pycpt_CHIRPS3_IDN_rnl").glob(f"*_{y}{m}01_*.tif"))
    if hits:
        sample(hits[0])


if __name__ == "__main__":
    main()
