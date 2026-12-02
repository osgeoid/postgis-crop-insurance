"""Create the tutorial database and its PostGIS extensions, then print what was installed.

  python scripts/setup_database.py                  database crop_insurance on localhost:5432 as postgres
  python scripts/setup_database.py --check-only     only connect and report; create nothing

The password comes from your pgpass file (%APPDATA%\\postgresql\\pgpass.conf on Windows, ~/.pgpass elsewhere),
never from this script. Safe to run again: it creates only what is missing.
"""
import argparse

import psycopg
from psycopg import sql

# Only the GeoTIFF driver, the one format the series uses; out-db rasters off, so a SELECT cannot make the server
# read files from its disk (ledger L131, L135). The same values as en/02-setup.ipynb and config.yml.
RASTER_SETTINGS = {
    "postgis.gdal_datapath": "C:/Program Files/PostgreSQL/18/gdal-data",
    "postgis.gdal_enabled_drivers": "GTiff",
    "postgis.enable_outdb_rasters": "off",
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=5432)
    ap.add_argument("--user", default="postgres")
    ap.add_argument("--dbname", default="crop_insurance")
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args()
    conn = dict(host=args.host, port=args.port, user=args.user)

    with psycopg.connect(dbname="postgres", autocommit=True, **conn) as c:   # CREATE DATABASE needs autocommit
        print(c.execute("SELECT version()").fetchone()[0])
        print("data directory:", c.execute("SHOW data_directory").fetchone()[0])
        print("server encoding:", c.execute("SHOW server_encoding").fetchone()[0],
              "| lc_collate:", c.execute("SELECT datcollate FROM pg_database WHERE datname = 'postgres'").fetchone()[0])
        for name, version in c.execute("SELECT name, default_version FROM pg_available_extensions "
                                       "WHERE name LIKE 'postgis%' ORDER BY name"):
            print(f"available: {name} {version}")
        exists = c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [args.dbname]).fetchone()
        if not exists and not args.check_only:
            c.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8'").format(sql.Identifier(args.dbname)))
            print(f"created database {args.dbname}")
        elif not exists:
            print(f"database {args.dbname} does not exist (--check-only: not created)")
            return

    with psycopg.connect(dbname=args.dbname, autocommit=True, **conn) as c:
        if not args.check_only:
            for ext in ("postgis", "postgis_raster"):
                c.execute(sql.SQL("CREATE EXTENSION IF NOT EXISTS {}").format(sql.Identifier(ext)))
            # Raster settings stored on the database, so they do not depend on the environment the server
            # service happened to start with (on Windows the PostGIS installer's variables reach the service
            # only after a restart). New sessions pick them up.
            for name, value in RASTER_SETTINGS.items():
                c.execute(sql.SQL("ALTER DATABASE {} SET {} = {}").format(
                    sql.Identifier(args.dbname), sql.Identifier(name), sql.Literal(value)))
    with psycopg.connect(dbname=args.dbname, autocommit=True, **conn) as c:     # new session: settings apply
        for name, version in c.execute("SELECT extname, extversion FROM pg_extension ORDER BY extname"):
            print(f"installed in {args.dbname}: {name} {version}")
        if c.execute("SELECT 1 FROM pg_extension WHERE extname = 'postgis'").fetchone():
            print("postgis_full_version:", c.execute("SELECT postgis_full_version()").fetchone()[0])
        if c.execute("SELECT 1 FROM pg_extension WHERE extname = 'postgis_raster'").fetchone():
            drivers = c.execute("SELECT count(*) FROM ST_GDALDrivers()").fetchone()[0]
            gtiff = c.execute("SELECT count(*) FROM ST_GDALDrivers() WHERE short_name = 'GTiff'").fetchone()[0]
            print(f"GDAL drivers visible to PostGIS raster: {drivers} (GTiff: {'yes' if gtiff else 'no'})")
            print("postgis.gdal_enabled_drivers:", c.execute("SHOW postgis.gdal_enabled_drivers").fetchone()[0])
            print("postgis.enable_outdb_rasters:", c.execute("SHOW postgis.enable_outdb_rasters").fetchone()[0])
            if gtiff:                                 # write a small raster to GeoTIFF bytes and read it back
                n, srid, mean = c.execute(
                    "WITH r AS (SELECT ST_AsRaster(ST_MakeEnvelope(110, -7.1, 110.1, -7, 4326), 0.01, -0.01, "
                    "'32BF', 5.5, -9999) AS rast), g AS (SELECT ST_AsGDALRaster(rast, 'GTiff') AS tif FROM r) "
                    "SELECT length(tif), ST_SRID(ST_FromGDALRaster(tif)), "
                    "(ST_SummaryStats(ST_FromGDALRaster(tif))).mean FROM g").fetchone()
                print(f"GTiff round trip: {n} bytes, SRID read back {srid}, mean {mean} (written: 5.5, SRID 4326)")
        # One transform and one geography area, as a smoke test of PROJ inside the server.
        x, y = c.execute("SELECT ST_X(g), ST_Y(g) FROM ST_Transform(ST_SetSRID(ST_MakePoint(110, -7), 4326), 32749) g").fetchone()
        print(f"ST_Transform 110E 7S -> EPSG:32749: {x:.1f} {y:.1f}")
        ha = c.execute("SELECT ST_Area(ST_MakeEnvelope(110, -7.01, 110.01, -7, 4326)::geography) / 10000").fetchone()[0]
        print(f"area of a 0.01 x 0.01 degree cell at 7S: {ha:.1f} ha")


if __name__ == "__main__":
    main()
