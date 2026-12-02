"""Load the two paddy-field layers for Java and the official LBS 2024 table, then compare them per kabupaten.

  python scripts/load_paddy.py              load what is missing, then print the comparison
  python scripts/load_paddy.py --replace    drop and reload the three tables

Tables (schema ref; needs ref.kabupaten from load_data.py):
  ref.paddy_lbs2024      Lahan baku sawah 2024 (ATR/BPN) polygons whose inside point lies in a Java kabupaten:
                         objectid, jswh (irrigation type, mostly empty in Java), kabupaten_code, area_ha
                         (from the geometry: the file's LUASHA is wrong for unattributed rows), geometry
  ref.paddy_moa2015      Ministry of Agriculture Java rice fields, two files (irrigated, rainfed), reprojected
                         from their custom Mercator to EPSG:4326: regime, irigasi_09, intens_09, produk_09,
                         hectares (file field), kode_bps, kabupaten_code (by inside point), area_ha, geometry
  ref.lbs2024_official   per kabupaten LBS 2024 hectares from LBSNASIONAL2024_7.384.341HA.xlsx (Java sheets),
                         matched to BPS codes by name

Geometries: Z dropped, invalid ones repaired with ST_MakeValid, a polygon belongs to the kabupaten that holds
ST_PointOnSurface of it (a field crossing a boundary is not split). Connection: localhost, postgres, pgpass.
"""
import os

os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")

import argparse
import datetime as dt
import re

import geopandas as gpd
import pandas as pd
import psycopg
import shapely
from psycopg import sql
from sqlalchemy import create_engine

LBS = "E:/temp/idn-lbs/idn_phy_luasbakusawah_atrbpn_2024_a.gpkg"
MOA = {"irrigated": "E:/temp/idn-lbs/idn_phy_ricefield_java_irrigated_moa_a.shp",
       "rainfed": "E:/temp/idn-lbs/idn_phy_ricefield_java_rainfed_moa_a.shp"}
XLSX = "E:/temp/idn-lbs/LBSNASIONAL2024_7.384.341HA.xlsx"
JAVA_SHEETS = ["Banten", "DKI", "Jabar", "Jateng", "DIY", "Jatim"]
BBOX = (105.0, -9.0, 116.4, -4.9)                  # a little wider than Java; selection is by kabupaten below
DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
CHUNK = 50_000


def comment(c, table: str, text: str) -> None:
    s, t = table.split(".")
    c.execute(sql.SQL("COMMENT ON TABLE {}.{} IS {}").format(sql.Identifier(s), sql.Identifier(t), sql.Literal(text)))


def two_d_multi(g: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    geom = shapely.force_2d(g.geometry.values)
    single = shapely.get_type_id(geom) == 3
    geom[single] = [shapely.MultiPolygon([x]) for x in geom[single]]
    return g.set_geometry(gpd.GeoSeries(geom, index=g.index, crs=g.crs))


def stage(engine, gdf: gpd.GeoDataFrame, table: str) -> None:
    for i in range(0, len(gdf), CHUNK):
        gdf.iloc[i:i + CHUNK].to_postgis(table, engine, schema="raw", if_exists="append" if i else "replace", index=False)
        print(f"  raw.{table}: {min(i + CHUNK, len(gdf)):,} of {len(gdf):,}", flush=True)


def finish(c, staging: str, target: str, cols: str) -> None:
    """Repair, assign kabupaten by inside point, compute area, index; staging table dropped afterwards."""
    n_bad = c.execute(f"UPDATE raw.{staging} SET geometry = ST_Multi(ST_CollectionExtract(ST_MakeValid(geometry), 3)) "
                      f"WHERE NOT ST_IsValid(geometry)").rowcount
    c.execute(f"CREATE INDEX ON raw.{staging} USING gist (geometry)")
    c.execute(f"""CREATE TABLE {target} AS
        SELECT {cols}, k.code AS kabupaten_code,
               ST_Area(s.geometry::geography) / 10000 AS area_ha,
               s.geometry::geometry(MultiPolygon, 4326) AS geometry
        FROM raw.{staging} s
        JOIN ref.kabupaten k ON ST_Intersects(k.geometry, ST_PointOnSurface(s.geometry))
        WHERE NOT ST_IsEmpty(s.geometry)""")
    total, kept = c.execute(f"SELECT (SELECT count(*) FROM raw.{staging}), (SELECT count(*) FROM {target})").fetchone()
    c.execute(f"ALTER TABLE {target} ADD COLUMN id bigserial PRIMARY KEY")
    c.execute(f"ALTER TABLE {target} ADD FOREIGN KEY (kabupaten_code) REFERENCES ref.kabupaten (code)")
    c.execute(f"CREATE INDEX ON {target} USING gist (geometry)")
    c.execute(f"CREATE INDEX ON {target} (kabupaten_code)")
    c.execute(f"DROP TABLE raw.{staging}")
    print(f"{target}: {kept:,} polygons in Java kabupaten of {total:,} read; {n_bad:,} repaired with ST_MakeValid", flush=True)


def norm(name: str) -> str:
    s = re.sub(r"\s+", " ", str(name)).strip().lower()
    s = re.sub(r"^(kabupaten|kab\.)\s+", "", s)
    s = s.replace("kota administrasi ", "kota ").replace("administrasi ", "")
    return s.replace(" ", "")                       # "Gunung Kidul" = "Gunungkidul", "Kulonprogo" = "Kulon Progo"


def official_table(c) -> None:
    kab = {norm(n): code for code, n in c.execute("SELECT code, name FROM ref.kabupaten")}
    rows, unmatched = [], []
    for sheet in JAVA_SHEETS:
        df = pd.read_excel(XLSX, sheet_name=sheet, header=None)
        for no, name, ha in df.iloc[3:, 1:4].itertuples(index=False):
            if str(no).startswith("Total") or pd.isna(name):
                continue
            key = norm(name)
            code = kab.get(key) or kab.get("kota" + key)
            (rows if code else unmatched).append((sheet, str(name).strip(), code, float(ha)))
    c.execute("CREATE TABLE ref.lbs2024_official (sheet text, name text, kabupaten_code char(4) "
              "REFERENCES ref.kabupaten (code), ha numeric)")
    with c.cursor() as cur:
        cur.executemany("INSERT INTO ref.lbs2024_official VALUES (%s, %s, %s, %s)", rows + unmatched)
    comment(c, "ref.lbs2024_official", f"Per kabupaten LBS 2024 ha from {XLSX}, sheets {', '.join(JAVA_SHEETS)}. "
                                       f"Names matched to BPS codes. Loaded {dt.date.today()} by scripts/load_paddy.py.")
    print(f"ref.lbs2024_official: {len(rows)} rows matched to a kabupaten, unmatched {[(u[0], u[1]) for u in unmatched]}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replace", action="store_true")
    args = ap.parse_args()
    engine = create_engine("postgresql+psycopg://{user}@{host}:{port}/{dbname}".format(**DSN))
    today = dt.date.today().isoformat()
    with psycopg.connect(**DSN, autocommit=True) as c:
        if args.replace:
            c.execute("DROP TABLE IF EXISTS ref.paddy_lbs2024, ref.paddy_moa2015, ref.lbs2024_official")
        have = {r[0] for r in c.execute("SELECT table_schema || '.' || table_name FROM information_schema.tables "
                                        "WHERE table_schema = 'ref'")}
        if "ref.lbs2024_official" not in have:
            official_table(c)

    if "ref.paddy_lbs2024" not in have:
        g = gpd.read_file(LBS, bbox=BBOX, columns=["OBJECTID", "JSWH"], engine="pyogrio")
        print(f"LBS 2024: {len(g):,} polygons in the box", flush=True)
        g = two_d_multi(g.rename(columns={"OBJECTID": "objectid", "JSWH": "jswh"}))
        stage(engine, g, "stage_lbs2024")
        del g
        with psycopg.connect(**DSN, autocommit=True) as c:
            finish(c, "stage_lbs2024", "ref.paddy_lbs2024", "s.objectid, s.jswh")
            comment(c, "ref.paddy_lbs2024", f"Source: {LBS} (lahan baku sawah 2024, ATR/BPN; licence not documented). "
                                            f"Java by inside point. area_ha from geometry. Loaded {today} by "
                                            f"scripts/load_paddy.py.")

    if "ref.paddy_moa2015" not in have:
        parts = []
        for regime, path in MOA.items():
            g = gpd.read_file(path, columns=["KODE_BPS", "IRIGASI_09", "INTENS_09", "PRODUK_09", "HECTARES"],
                              engine="pyogrio").to_crs(4326)
            g = g.assign(regime=regime).rename(columns=str.lower)
            parts.append(g)
            print(f"MoA {regime}: {len(g):,} polygons", flush=True)
        g = two_d_multi(gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=4326))
        del parts
        stage(engine, g, "stage_moa2015")
        del g
        with psycopg.connect(**DSN, autocommit=True) as c:
            finish(c, "stage_moa2015", "ref.paddy_moa2015",
                   "s.regime, s.irigasi_09, s.intens_09, s.produk_09, s.hectares, s.kode_bps")
            comment(c, "ref.paddy_moa2015", f"Source: {MOA['irrigated']} and {MOA['rainfed']} (Ministry of Agriculture "
                                            f"Java rice fields, dated 2015; licence not documented), reprojected from a "
                                            f"custom Mercator. Loaded {today} by scripts/load_paddy.py.")

    with psycopg.connect(**DSN) as c:
        tot = c.execute("""SELECT (SELECT sum(area_ha) FROM ref.paddy_lbs2024), (SELECT sum(area_ha) FROM ref.paddy_moa2015),
                                  (SELECT sum(hectares) FROM ref.paddy_moa2015), (SELECT sum(ha) FROM ref.lbs2024_official)""").fetchone()
        print("Java totals, ha: LBS 2024 polygons {:,.0f} | MoA 2015 polygons {:,.0f} (file HECTARES {:,.0f}) | "
              "LBS 2024 official table {:,.0f}".format(*tot))
        print(c.execute("SELECT regime, count(*), round(sum(area_ha)) FROM ref.paddy_moa2015 GROUP BY 1 ORDER BY 1").fetchall())
        q = c.execute("""
            WITH l AS (SELECT kabupaten_code, sum(area_ha) ha FROM ref.paddy_lbs2024 GROUP BY 1),
                 m AS (SELECT kabupaten_code, sum(area_ha) ha FROM ref.paddy_moa2015 GROUP BY 1),
                 o AS (SELECT kabupaten_code, sum(ha) ha FROM ref.lbs2024_official WHERE kabupaten_code IS NOT NULL GROUP BY 1)
            SELECT count(*) FILTER (WHERE o.ha > 0),
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY l.ha / o.ha) FILTER (WHERE o.ha > 1000),
                   min(l.ha / o.ha) FILTER (WHERE o.ha > 1000), max(l.ha / o.ha) FILTER (WHERE o.ha > 1000),
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY m.ha / o.ha) FILTER (WHERE o.ha > 1000),
                   min(m.ha / o.ha) FILTER (WHERE o.ha > 1000), max(m.ha / o.ha) FILTER (WHERE o.ha > 1000)
            FROM ref.kabupaten k LEFT JOIN l ON l.kabupaten_code = k.code LEFT JOIN m ON m.kabupaten_code = k.code
            LEFT JOIN o ON o.kabupaten_code = k.code""").fetchone()
        print("per kabupaten with > 1,000 ha official: ratio polygons / official, LBS median {1:.3f} (min {2:.3f}, max {3:.3f}); "
              "MoA median {4:.3f} (min {5:.3f}, max {6:.3f}); kabupaten with official ha > 0: {0}".format(*q))


if __name__ == "__main__":
    main()
