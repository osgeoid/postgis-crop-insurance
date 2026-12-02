"""Check the Python side of the install: packages, and that GDAL/PROJ in this env still work next to the
PostGIS bundle's system-wide GDAL_DATA, PROJ_LIB and CURL_CA_BUNDLE variables.

  python scripts/check_install.py

Prints versions, which PROJ data directory pyproj uses, one coordinate transform, a GeoTIFF read, and an
HTTPS request. Does not connect to the database (Chapter 2 does). The GeoTIFF read needs a file path as argument; without one it is skipped.
"""
import os
import sys

print("python", sys.version.split()[0], sys.executable)
for k in ("GDAL_DATA", "PROJ_LIB", "PROJ_DATA", "CURL_CA_BUNDLE", "REQUESTS_CA_BUNDLE"):
    print(f"  env {k} = {os.environ.get(k)}")

import psycopg, geoalchemy2, geopandas, pyproj, rasterio, requests  # noqa: E401

print("psycopg", psycopg.__version__, "| libpq", psycopg.pq.version(), "| geoalchemy2", geoalchemy2.__version__,
      "| geopandas", geopandas.__version__)
print("pyproj", pyproj.__version__, "PROJ", pyproj.proj_version_str, "data dir", pyproj.datadir.get_data_dir())
t = pyproj.Transformer.from_crs(4326, 32749, always_xy=True)
x, y = t.transform(110.0, -7.0)                      # a point in Central Java, to UTM zone 49S
print(f"transform 110E 7S -> EPSG:32749: {x:.1f} {y:.1f}")
print("rasterio", rasterio.__version__, "GDAL", rasterio.__gdal_version__)
if len(sys.argv) > 1:                                # python scripts/check_install.py path/to/any.tif
    with rasterio.open(sys.argv[1]) as r:
        print("read GeoTIFF:", r.crs, r.width, "x", r.height, r.count, "bands")
else:
    print("read GeoTIFF: skipped (pass a .tif path to test it)")
r = requests.get("https://datanonkom.pertanian.go.id/robots.txt", timeout=60)
print("HTTPS via requests:", r.status_code, "| CA bundle used:", requests.utils.get_environ_proxies and
      (os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("CURL_CA_BUNDLE") or "certifi default"))
