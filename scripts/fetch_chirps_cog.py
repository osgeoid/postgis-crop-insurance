"""Replace local Java daily CHIRPS files with CHC's current release, reading only the Java window of each COG.

  python scripts/fetch_chirps_cog.py --start 2025-10-01 --end 2026-09-30

For each day, GDAL reads the Java window of
https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/final/rnl/cogs/<YYYY>/chirps-v3.0.rnl.<YYYY>.<MM>.<DD>.cog
with HTTP range requests (one 512 x 512 tile plus the header, about 0.4 MB, instead of the 17-24 MiB file;
ledger L37). The values are written on the same grid as the existing file (prepare_chirps.py output), nodata
-9999. The existing file is moved to <out>_superseded/<YYYY>/ first, never deleted. One request at a time,
with a pause. A log (<out>/cog_replacements.csv) records, per day, how much the values changed.

Why: CHC re-released daily rnl for 2025-10-01 to 2026-09-30 on 2026-11-09, after part of the Earth Engine
export was made (ledger L36). After this, reload the affected years with load_chirps.py.
"""
import os

os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")

import argparse
import csv
import datetime as dt
import shutil
import time
from pathlib import Path

import numpy as np
import rasterio

COG = "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/final/rnl/cogs/{y}/chirps-v3.0.rnl.{y}.{m:02d}.{d:02d}.cog"
NODATA = -9999.0
GDAL_ENV = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_USERAGENT="Mozilla/5.0 (compatible; tutorial data script)",
                GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="10")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out", default="E:/temp/pgci/chirps/rnl_java")
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between days (default 1)")
    args = ap.parse_args()
    out = Path(args.out)
    backup = out.parent / (out.name + "_superseded")
    log = out / "cog_replacements.csv"
    new_log = not log.exists()
    day, end = dt.date.fromisoformat(args.start), dt.date.fromisoformat(args.end)
    with open(log, "a", newline="", encoding="utf-8") as fh, rasterio.Env(**GDAL_ENV):
        w = csv.writer(fh)
        if new_log:
            w.writerow(["day", "url", "cells", "cells_changed_over_0.01mm", "max_abs_change_mm", "mean_old_mm",
                        "mean_new_mm", "replaced_utc"])
        while day <= end:
            target = out / str(day.year) / f"chirps3_rnl_java_{day:%Y%m%d}.tif"
            url = COG.format(y=day.year, m=day.month, d=day.day)
            with rasterio.open(target) as ref:
                profile = ref.profile
                old = ref.read(1).astype("float64")
                with rasterio.open("/vsicurl/" + url, driver="GTiff") as r:
                    col0 = int(round((ref.transform.c - r.transform.c) / r.transform.a))
                    row0 = int(round((ref.transform.f - r.transform.f) / r.transform.e))
                    new = r.read(1, window=((row0, row0 + ref.height), (col0, col0 + ref.width))).astype("float32")
            new[np.isnan(new) | (new < -999)] = NODATA
            land = (old != NODATA) & (new != NODATA)
            change = np.abs(new[land] - old[land])
            if int(((old == NODATA) != (new == NODATA)).sum()):
                raise SystemExit(f"{day}: land/sea pattern differs from the existing file; stopping")
            dest = backup / str(day.year) / target.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                shutil.move(target, dest)
            with rasterio.open(target, "w", **profile) as dst:
                dst.write(new, 1)
            w.writerow([day.isoformat(), url, int(land.sum()), int((change > 0.01).sum()), round(float(change.max()), 4),
                        round(float(old[land].mean()), 4), round(float(new[land].mean()), 4),
                        dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")])
            fh.flush()
            print(f"{day}: max change {change.max():.3f} mm, {int((change > 0.01).sum())} cells changed", flush=True)
            day += dt.timedelta(days=1)
            time.sleep(args.pause)


if __name__ == "__main__":
    main()
