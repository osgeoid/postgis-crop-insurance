"""Cut daily CHIRPS v3 rainfall for Java out of the Indonesia exports, one GeoTIFF per day, ready for raster2pgsql.

  python scripts/prepare_chirps.py                                   rnl, Java box, every day on disk
  python scripts/prepare_chirps.py --start 2016-01-01 --end 2016-12-31 --out E:/temp/pgci/chirps/test

Input: monthly GeoTIFFs with one band per day named dYYYYMMDD (Earth Engine exports, ledger L10-L11), e.g.
H:/temp/chirps/daily/pycpt_CHIRPS3_IDN_rnl/chirps3_rnl_idn_bbox_20240101_20240131.tif. Days are taken from
the band names, not the file names, because some months are split over two files and pilot exports repeat
days (ledger L10, L32). A repeated day is compared with the copy already written and reported.

Output: <out>/<YYYY>/chirps3_rnl_java_<YYYYMMDD>.tif, float32 mm/day, nodata -9999 (NaN in the source is
turned into -9999, ledger L11), on the source grid (no resampling), and <out>/days.csv listing each day and
its source file. Writes outside OneDrive only.
"""
import os

os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")   # numpy linear algebra crashes in `climate` without it

import argparse
import csv
import datetime as dt
import re
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import Affine

NODATA = -9999.0
JAVA_BOX = (105.05, -8.80, 116.30, -5.00)   # lon min, lat min, lon max, lat max: Java's extent (ST_Extent of
                                            # ref.province) widened to CHIRPS cell edges


def window_of(r, box) -> tuple:
    """Row/column offsets and size of box on r's grid, computed by hand (no numpy linear algebra)."""
    a = r.transform
    col0 = int(round((box[0] - a.c) / a.a))
    col1 = int(round((box[2] - a.c) / a.a))
    row0 = int(round((box[3] - a.f) / a.e))
    row1 = int(round((box[1] - a.f) / a.e))
    return row0, col0, row1 - row0, col1 - col0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default="H:/temp/chirps/daily/pycpt_CHIRPS3_IDN_rnl")
    ap.add_argument("--out", default="E:/temp/pgci/chirps/rnl_java")
    ap.add_argument("--start", default="1981-01-01")
    ap.add_argument("--end", default="2026-12-31")
    args = ap.parse_args()
    out = Path(args.out)
    if "onedrive" in str(out.resolve()).lower():
        raise SystemExit("--out must be outside OneDrive")
    start, end = dt.date.fromisoformat(args.start), dt.date.fromisoformat(args.end)

    def span(f: Path) -> int:                   # longest files first, so pilot files are the repeats
        a, b = re.search(r"_(\d{8})_(\d{8})\.tif$", f.name).groups()
        return (dt.datetime.strptime(b, "%Y%m%d") - dt.datetime.strptime(a, "%Y%m%d")).days
    files = sorted(Path(args.src).glob("*.tif"), key=lambda f: (-span(f), f.name))

    written, repeats, rows = {}, [], []
    for f in files:
        with rasterio.open(f) as r:
            names = r.descriptions
            days = {i + 1: dt.datetime.strptime(n[1:], "%Y%m%d").date() for i, n in enumerate(names)}
            want = [b for b, d in days.items() if start <= d <= end]
            if not want:
                continue
            row0, col0, h, w = window_of(r, JAVA_BOX)
            data = r.read(want, window=((row0, row0 + h), (col0, col0 + w))).astype("float32")
            data[np.isnan(data)] = NODATA
            transform = Affine(r.transform.a, 0.0, r.transform.c + col0 * r.transform.a,
                               0.0, r.transform.e, r.transform.f + row0 * r.transform.e)
        for k, b in enumerate(want):
            d = days[b]
            if d in written:                    # same day again: must be the same numbers
                with rasterio.open(written[d]) as prev:
                    old = prev.read(1)
                both = (old != NODATA) & (data[k] != NODATA)
                repeats.append((d, f.name, float(np.abs(old[both] - data[k][both]).max()) if both.any() else 0.0,
                                int(((old == NODATA) != (data[k] == NODATA)).sum())))
                continue
            target = out / f"{d.year}" / f"chirps3_rnl_java_{d:%Y%m%d}.tif"
            target.parent.mkdir(parents=True, exist_ok=True)
            with rasterio.open(target, "w", driver="GTiff", width=w, height=h, count=1, dtype="float32",
                               crs="EPSG:4326", transform=transform, nodata=NODATA, compress="deflate") as dst:
                dst.write(data[k], 1)
            written[d] = target
            rows.append((d.isoformat(), f.name, b))
        print(f"{f.name}: {len(want)} days", flush=True)

    with open(out / "days.csv", "w", newline="", encoding="utf-8") as fh:
        wr = csv.writer(fh)
        wr.writerow(["day", "source_file", "band"])
        wr.writerows(sorted(rows))
    expected = (min(end, max(written)) - max(start, min(written))).days + 1
    print(f"days written {len(written)} ({min(written)} to {max(written)}; {expected} calendar days in that span); "
          f"grid {w} x {h}; repeats {len(repeats)}, largest value difference "
          f"{max((x[2] for x in repeats), default=0):.6f} mm, nodata pattern differences "
          f"{sum(x[3] for x in repeats)}")


if __name__ == "__main__":
    main()
