"""Count the software the chapters use, from the code cells of the English notebooks.

  python scripts/software_inventory.py            # counts per group, third-party Python libraries, programs
  python scripts/software_inventory.py --md en    # every PostGIS function with its chapters, as Markdown (en or id)

Only code cells are read, so a function named in the prose but never run is not counted. Every PostGIS function found
must belong to one of the groups below: a new one stops the script, so the counts quoted on the home pages ("56
PostGIS functions: 31 for geometries, 22 for rasters and 3 for vector tiles") cannot fall behind the chapters
silently. Ledger L174.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# The groups, in the order the home pages list them. ST_SRID and ST_Union also take rasters (Chapters 2 and 4).
GROUPS = [
    ({"en": "Making geometries and setting coordinate systems", "id": "Membuat geometri dan menetapkan sistem koordinat"},
     ["ST_MakePoint", "ST_MakeEnvelope", "ST_SetSRID", "ST_SRID", "ST_Transform", "ST_Multi", "ST_CollectionExtract"]),
    ({"en": "Checking and repairing geometries", "id": "Memeriksa dan memperbaiki geometri"},
     ["ST_IsValid", "ST_IsValidReason", "ST_MakeValid", "ST_IsEmpty", "ST_NPoints"]),
    ({"en": "Measuring, relating and describing geometries", "id": "Mengukur, menghubungkan, dan menjelaskan geometri"},
     ["ST_Area", "ST_Intersects", "ST_Centroid", "ST_PointOnSurface", "ST_X", "ST_Y", "ST_XMin", "ST_XMax", "ST_YMin",
      "ST_YMax", "ST_Extent", "ST_Envelope", "ST_AsText", "ST_AsBinary"]),
    ({"en": "Merging, splitting and simplifying", "id": "Menggabungkan, memecah, dan menyederhanakan"},
     ["ST_Union", "ST_Subdivide", "ST_Simplify", "ST_SimplifyPreserveTopology", "ST_CoverageSimplify"]),
    ({"en": "Rasters", "id": "Raster"},
     ["ST_AsRaster", "ST_FromGDALRaster", "ST_AsGDALRaster", "ST_GDALDrivers", "ST_MetaData", "ST_BandMetaData",
      "ST_Width", "ST_Height", "ST_ScaleX", "ST_ScaleY", "ST_SkewX", "ST_SkewY", "ST_UpperLeftX", "ST_UpperLeftY",
      "ST_SameAlignment", "ST_Count", "ST_SummaryStats", "ST_Value", "ST_Clip", "ST_PixelAsPoints",
      "ST_PixelAsPolygons", "ST_WorldToRasterCoord"]),
    ({"en": "Vector tiles", "id": "Vector tile"},
     ["ST_TileEnvelope", "ST_AsMVTGeom", "ST_AsMVT"]),
]
OTHER_POSTGIS = ["AddRasterConstraints"]        # listed after the groups; not an ST_ function
NOT_POSTGIS = {"st_mtime", "st_size"}             # Python's os.stat fields
PROGRAMS = r"\b(raster2pgsql|shp2pgsql|ogr2ogr|gdalwarp|gdal_translate|gdalinfo|psql|pg_dump|pg_restore)\b"
STDLIB = set(sys.stdlib_module_names)


def scan():
    funcs, programs, libs = defaultdict(set), defaultdict(set), defaultdict(set)
    for nb in sorted((ROOT / "en").glob("*.ipynb")):
        ch = int(nb.name[:2])
        for cell in json.loads(nb.read_text(encoding="utf-8"))["cells"]:
            if cell["cell_type"] != "code":
                continue
            code = "".join(cell["source"])
            for name in re.findall(r"\b(ST_\w+|AddRasterConstraints)\b", code, re.I):
                if name.lower() not in NOT_POSTGIS:
                    funcs[name].add(ch)
            for name in re.findall(PROGRAMS, code):
                programs[name].add(ch)
            # Python imports only: a line starting with import/from followed by a module and, for from, "import"
            for mod in re.findall(r"^(?:import\s+([\w\.]+)|from\s+([\w\.]+)\s+import\b)", code, re.M):
                top = (mod[0] or mod[1]).split(".")[0]
                if top not in STDLIB:
                    libs[top].add(ch)
    return funcs, programs, libs


def chapters(chs: set) -> str:
    return ", ".join(str(c) for c in sorted(chs))


def markdown(funcs: dict, lang: str) -> str:
    grouped = {n for _, names in GROUPS for n in names} | set(OTHER_POSTGIS)
    missing = sorted(set(funcs) - grouped)
    unused = sorted(grouped - set(funcs))
    if missing or unused:
        sys.exit(f"update GROUPS: found but not grouped {missing}; grouped but not found {unused}")
    lines = []
    for label, names in GROUPS:
        items = ", ".join(f"`{n}` ({chapters(funcs[n])})" for n in names)
        lines.append(f"- **{label[lang]} ({len(names)}):** {items}")
    extra = {"en": "Also", "id": "Juga"}[lang]
    lines.append(f"- **{extra}:** " + ", ".join(f"`{n}` ({chapters(funcs[n])})" for n in OTHER_POSTGIS))
    return "\n".join(lines)


def main() -> None:
    funcs, programs, libs = scan()
    listing = markdown(funcs, sys.argv[sys.argv.index("--md") + 1] if "--md" in sys.argv else "en")  # checks groups
    if "--md" in sys.argv:
        print(listing)
        return
    st = [n for n in funcs if n.upper().startswith("ST_")]
    print(f"PostGIS ST_ functions: {len(st)}; other PostGIS functions: {sorted(set(funcs) - set(st))}")
    geometry = sum(len(names) for label, names in GROUPS[:4])
    print(f"by group: geometries {geometry}, rasters {len(GROUPS[4][1])}, vector tiles {len(GROUPS[5][1])}")
    print("programs:", {k: chapters(v) for k, v in sorted(programs.items())})
    print("third-party Python libraries:", {k: chapters(v) for k, v in sorted(libs.items())})


if __name__ == "__main__":
    main()
