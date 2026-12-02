"""Load the Java reference boundaries and the datanonkom damage table into the tutorial database.

  python scripts/load_data.py              create what is missing
  python scripts/load_data.py --replace    drop and reload every table this script owns

Tables (schema ref = reference layers, raw = data as received):
  ref.province     code (2), name, geom                      Java provinces (BPS codes 31-36)
  ref.kabupaten    code (4, BPS), name, type, province_code, code_pum (the layer's KDPKAB), geom
                   kabupaten/kota; the two features with code 0 left out
  ref.kecamatan    code (6, from KDCPUM: "31.71.02" -> "317102"), name, kabupaten_code (BPS, via code_pum), geom;
                   one 12 ha feature coded "35.--.--" left out
  raw.datanonkom_damage   the scraper's CSV as is, one row per code, topic, variable, year, month (13 = Setahun)
                          and class; ha NULL = "-" on the site; after_update = not yet reported (ledger L19)

Geometries: EPSG:4326, MultiPolygon, Z dropped, invalid ones repaired with ST_MakeValid (counted in the output).
Each table gets a comment naming its source file and load date. Connection: localhost, user postgres, password
from pgpass. Needs geopandas, geoalchemy2, sqlalchemy, psycopg.
"""
import argparse
import datetime as dt
from pathlib import Path

import geopandas as gpd
import psycopg
import shapely
from psycopg import sql
from sqlalchemy import create_engine

BND = "F:/temp/hybrid-bias-correction/data/subset/bnd"
SOURCES = {
    "province": f"{BND}/idn_bnd_adm1.shp",
    "kabupaten": f"{BND}/idn_bnd_adm2.shp",
    "kecamatan": "E:/temp/idn-bnd/idn_bnd_adm3.shp",
    "damage": "E:/temp/pgci/datanonkom/java/datanonkom_long.csv",
}
JAVA = ["31", "32", "33", "34", "35", "36"]
DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")

DAMAGE_DDL = """
CREATE TABLE raw.datanonkom_damage (
    code            char(4)     NOT NULL REFERENCES ref.kabupaten (code),
    name            text        NOT NULL,
    topik           smallint    NOT NULL,      -- 2 OPT (pests), 3 DPI (flood, drought)
    variabel_id     smallint    NOT NULL,
    variabel        text        NOT NULL,
    year            smallint    NOT NULL,
    month           smallint    NOT NULL CHECK (month BETWEEN 1 AND 13),   -- 13 = Setahun (annual)
    klasifikasi_id  smallint    NOT NULL,      -- 2 Terkena (affected), 3 Puso (crop failure)
    klasifikasi     text        NOT NULL,
    ha              numeric(12, 2),            -- NULL = "-" on the site
    after_update    boolean     NOT NULL,      -- month starts after the stated update date
    source_update   text,
    accessed_utc    timestamptz NOT NULL,
    PRIMARY KEY (code, topik, variabel_id, year, month, klasifikasi_id)
)"""


def comment(conn, table: str, text: str) -> None:
    """COMMENT ON takes no bound parameters: compose the literal safely instead."""
    schema, name = table.split(".")
    conn.execute(sql.SQL("COMMENT ON TABLE {}.{} IS {}").format(
        sql.Identifier(schema), sql.Identifier(name), sql.Literal(text)))


def two_d_multi(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    geom = shapely.force_2d(gdf.geometry.values)
    gdf = gdf.set_geometry(gpd.GeoSeries(geom, index=gdf.index, crs=gdf.crs))
    single = gdf.geom_type == "Polygon"
    gdf.loc[single, "geometry"] = gdf.loc[single, "geometry"].apply(lambda g: shapely.MultiPolygon([g]))
    return gdf


def read_layers() -> dict:
    p = gpd.read_file(SOURCES["province"], columns=["a1bps", "a1name"], engine="pyogrio")
    p = p[p.a1bps.astype(str).isin(JAVA)].rename(columns={"a1bps": "code", "a1name": "name"})
    k = gpd.read_file(SOURCES["kabupaten"], columns=["a1bps", "a2bps", "a2name", "type", "KDPKAB"], engine="pyogrio")
    k = k[k.a1bps.astype(str).isin(JAVA) & k.a2name.notna() & (k.a2bps.astype(str) != "0")]
    k = k.rename(columns={"a2bps": "code", "a2name": "name", "a1bps": "province_code"})
    k["code_pum"] = k.KDPKAB.str.replace(".", "", regex=False)
    # Kecamatan carry only the other code system (KDCPUM, "31.71.02"); a3bps is 0. The two systems differ for the
    # five Jakarta cities (ledger L25), so the kabupaten of a kecamatan is found through code_pum -> BPS code.
    pum_to_bps = dict(zip(k.code_pum, k.code.astype(str)))
    c = gpd.read_file(SOURCES["kecamatan"], columns=["KDCPUM", "a3name", "a1bps"], engine="pyogrio")
    c = c[c.a1bps.astype(str).isin(JAVA) & c.KDCPUM.fillna("").str.fullmatch(r"\d\d\.\d\d\.\d\d")]
    c = c.assign(code=c.KDCPUM.str.replace(".", "", regex=False),
                 kabupaten_code=c.KDCPUM.str[:5].str.replace(".", "", regex=False).map(pum_to_bps))
    c = c.rename(columns={"a3name": "name"})[["code", "name", "kabupaten_code", "geometry"]]
    out = {"province": p[["code", "name", "geometry"]],
           "kabupaten": k[["code", "name", "type", "province_code", "code_pum", "geometry"]],
           "kecamatan": c}
    for name, g in out.items():
        for col in [x for x in g.columns if x.endswith("code")]:
            g[col] = g[col].astype(str)
        out[name] = two_d_multi(g.reset_index(drop=True))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replace", action="store_true", help="drop and reload all tables this script owns")
    args = ap.parse_args()
    today = dt.date.today().isoformat()

    with psycopg.connect(**DSN, autocommit=True) as c:
        for s in ("ref", "raw"):
            c.execute(f"CREATE SCHEMA IF NOT EXISTS {s}")
        if args.replace:                                       # dependants first
            c.execute("DROP TABLE IF EXISTS raw.datanonkom_damage, ref.kecamatan, ref.kabupaten, ref.province")
        have = {r[0] for r in c.execute("SELECT table_schema || '.' || table_name FROM information_schema.tables "
                                        "WHERE table_schema IN ('ref', 'raw')")}

    engine = create_engine("postgresql+psycopg://{user}@{host}:{port}/{dbname}".format(**DSN))
    if not {"ref.province", "ref.kabupaten", "ref.kecamatan"} <= have:
        layers = read_layers()
        for name, gdf in layers.items():
            if f"ref.{name}" in have:
                continue
            gdf.to_postgis(name, engine, schema="ref", index=False)
            print(f"loaded ref.{name}: {len(gdf)} features from {SOURCES[name]}")

    with psycopg.connect(**DSN, autocommit=True) as c:
        for name, key in (("province", "code"), ("kabupaten", "code"), ("kecamatan", "code")):
            t = f"ref.{name}"
            if not c.execute("SELECT 1 FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'p'", [t]).fetchone():
                c.execute(f"ALTER TABLE {t} ADD PRIMARY KEY ({key})")
            c.execute(f"ALTER TABLE {t} ALTER COLUMN geometry TYPE geometry(MultiPolygon, 4326)")
            fixed = c.execute(f"UPDATE {t} SET geometry = ST_Multi(ST_CollectionExtract(ST_MakeValid(geometry), 3)) "
                              f"WHERE NOT ST_IsValid(geometry)").rowcount
            c.execute(f"CREATE INDEX IF NOT EXISTS {name}_geom_gist ON {t} USING gist (geometry)")
            comment(c, t, f"Source: {SOURCES[name]} (Java, BPS codes). Loaded {today} by scripts/load_data.py. "
                          f"Z dropped; invalid geometries repaired with ST_MakeValid.")
            n, ha = c.execute(f"SELECT count(*), sum(ST_Area(geometry::geography)) / 10000 FROM {t}").fetchone()
            print(f"{t}: {n} rows, area {ha:,.0f} ha, repaired {fixed}")
        if not c.execute("SELECT 1 FROM pg_constraint WHERE conname = 'kecamatan_kabupaten_fk'").fetchone():
            c.execute("ALTER TABLE ref.kecamatan ADD CONSTRAINT kecamatan_kabupaten_fk "
                      "FOREIGN KEY (kabupaten_code) REFERENCES ref.kabupaten (code)")
        # Attribute link checked against geometry: a point inside each kecamatan should lie in its kabupaten.
        off = c.execute("SELECT count(*) FROM ref.kecamatan k JOIN ref.kabupaten b "
                        "ON ST_Intersects(b.geometry, ST_PointOnSurface(k.geometry)) "
                        "WHERE b.code <> k.kabupaten_code").fetchone()[0]
        print(f"kecamatan whose inside point lies in another kabupaten than its code says: {off}")

        if "raw.datanonkom_damage" not in have:
            c.execute(DAMAGE_DDL)
            cols = ("code, name, topik, variabel_id, variabel, year, month, klasifikasi_id, klasifikasi, ha, "
                    "after_update, source_update, accessed_utc")
            with c.cursor().copy(f"COPY raw.datanonkom_damage ({cols}) FROM STDIN WITH (FORMAT csv, HEADER true)") as cp:
                with open(SOURCES["damage"], "rb") as f:
                    while chunk := f.read(1 << 20):
                        cp.write(chunk)
            comment(c, "raw.datanonkom_damage",
                    f"Source: {SOURCES['damage']}, scraped from https://datanonkom.pertanian.go.id/master/iklim/data "
                    f"(HTML page; ledger L1-L22). Loaded {today} by scripts/load_data.py. ha NULL = '-' on the site.")
        n, nulls, flagged, total = c.execute(
            "SELECT count(*), count(*) FILTER (WHERE ha IS NULL), count(*) FILTER (WHERE after_update), sum(ha) "
            "FROM raw.datanonkom_damage").fetchone()
        print(f"raw.datanonkom_damage: {n:,} rows, ha NULL {nulls:,}, after_update {flagged:,}, sum of ha {total:,.2f}")


if __name__ == "__main__":
    main()
