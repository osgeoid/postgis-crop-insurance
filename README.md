# Crop index insurance with PostGIS

A tutorial by [OSGeo Indonesia](https://osgeo.id/) that builds one applied case from start to finish in
PostgreSQL and PostGIS, driven from Python: **crop index insurance for rice in Java**. It loads daily satellite
rainfall and nearly a million paddy-field polygons into a spatial database, turns them into a drought index for 99
insured kabupaten/kota, sets the trigger and exit of a contract, tests what it would have paid since 1981, measures
its basis risk against the drought damage reported by the Ministry of Agriculture, and serves the payouts as a web
map. Bahasa Indonesia: [README.id.md](README.id.md).

**Read it at [osgeo.id/postgis-crop-insurance](https://osgeo.id/postgis-crop-insurance/)**, in English or Bahasa
Indonesia.

| | Chapter | Bab |
|---|---|---|
| 1 | [Index insurance in one case](en/01-index-insurance.qmd) | [Asuransi indeks dalam satu kasus](id/01-index-insurance.qmd) |
| 2 | [Setting up PostgreSQL, PostGIS and Python](en/02-setup.ipynb) | [Menyiapkan PostgreSQL, PostGIS, dan Python](id/02-setup.ipynb) |
| 3 | [Boundaries and reported crop damage](en/03-boundaries-damage.ipynb) | [Batas wilayah dan laporan kerusakan tanaman](id/03-boundaries-damage.ipynb) |
| 4 | [Daily rainfall as rasters](en/04-rainfall-rasters.ipynb) | [Curah hujan harian sebagai raster](id/04-rainfall-rasters.ipynb) |
| 5 | [Paddy fields and insured units](en/05-paddy-units.ipynb) | [Sawah dan unit pertanggungan](id/05-paddy-units.ipynb) |
| 6 | [Rainfall per insured unit](en/06-rain-per-unit.ipynb) | [Curah hujan per unit pertanggungan](id/06-rain-per-unit.ipynb) |
| 7 | [A crop calendar from rainfall](en/07-crop-calendar.ipynb) | [Kalender tanam dari curah hujan](id/07-crop-calendar.ipynb) |
| 8 | [A drought index](en/08-drought-index.ipynb) | [Indeks kekeringan](id/08-drought-index.ipynb) |
| 9 | [Trigger, exit and payout](en/09-contract.ipynb) | [Titik picu, titik keluar, dan pembayaran](id/09-contract.ipynb) |
| 10 | [Back-testing the contract](en/10-backtest.ipynb) | [Uji balik kontrak](id/10-backtest.ipynb) |
| 11 | [Basis risk: payouts against reported damage](en/11-basis-risk.ipynb) | [Risiko basis: pembayaran dan kerusakan yang dilaporkan](id/11-basis-risk.ipynb) |
| 12 | [Serving payouts as a web map](en/12-web-map.ipynb) | [Menyajikan pembayaran sebagai peta web](id/12-web-map.ipynb) |

## Who it is for

Analysts who are comfortable with Python and pandas, have used QGIS and some SQL, and are new to PostGIS. No
background in insurance is assumed: Chapter 1 explains the parts of an index contract and the words used throughout.
Each chapter builds on the tables of the ones before it.

## What it is, and is not

- **A PostGIS tutorial, not a guide to designing crop insurance.** The insurance method follows the case only as far
  as the PostGIS lessons need it: the index is not calibrated against yields or insured losses, the rainfall is not
  checked against rain gauges, and the contract is not priced. Trigger, exit and payout are illustrative, and nothing
  here is advice on buying or selling insurance.
- **PostGIS at the centre, not alone.** Every analysis step is SQL run in the database: the chapters use 56 PostGIS
  functions, 31 for geometries, 22 for rasters and 3 for vector tiles. Getting data in, drawing figures and serving
  the map use other open-source tools from Python: raster2pgsql and rasterio, geopandas, pyarrow and shapely,
  requests and BeautifulSoup, psycopg and SQLAlchemy, pyproj, pandas and matplotlib, and MapLibre GL JS in the
  browser (sources page, row L174).

## Running the chapters

1. **Install PostgreSQL with PostGIS.** [Chapter 2](en/02-setup.ipynb) walks through it on Windows, where the series
   was written and run with PostgreSQL 18.7 and PostGIS 3.7.0, with pointers for macOS and Linux. It also sets up a
   password file, so no password is ever typed into a notebook.
2. **Create the Python environment:** `conda env create -f environment.yml` (environment `crop-insurance`; the
   versions the chapters were run with are noted in the file).
3. **Edit [`config.yml`](config.yml):** the database connection, `pg_bin` (where `raster2pgsql` is), and `data_dir`,
   the folder for downloads. Keep `data_dir` and the database outside any folder a cloud client synchronises
   (OneDrive, Dropbox): the tutorial database grows to a few gigabytes.
4. **Open the notebooks in `en/` or `id/`** with that environment's kernel and run them in order, from Chapter 2.
   Each chapter opens with "At a glance" (what it builds, what it needs, how long it took) and ends with a checkpoint
   that stops with an error if its results are not what the next chapter expects.

The notebooks are stored with the outputs of the author's run; running them replaces those outputs with yours.

## Data

The chapters download what they need on their first run and check every file against a checksum in
[`config.yml`](config.yml) or [`checksums/`](checksums/). About 1.4 GB in all comes from this repository's
releases:

| Release | Files | Size | Source | Chapter |
|---|---|---|---|---|
| [`data-boundaries-v1`](https://github.com/osgeoid/postgis-crop-insurance/releases/tag/data-boundaries-v1) | `java_kabupaten_big2022.parquet` | 38.9 MB | Badan Informasi Geospasial (BIG) 2022 kabupaten/kota boundaries of Java, with BPS and Kemendagri codes (L139) | 3 |
| [`data-chirps-v1`](https://github.com/osgeoid/postgis-crop-insurance/releases/tag/data-chirps-v1) | 46 GeoTIFFs `chirps-v3.0-rnl-java-<year>.tif`, 1981-2026 | 385.4 MB | CHIRPS v3.0 daily rainfall (Climate Hazards Center), cut to Java, one band per day (L148) | 4 |
| [`data-paddy-v1`](https://github.com/osgeoid/postgis-crop-insurance/releases/tag/data-paddy-v1) | `moa-ricefield-java-2015-irrigated.parquet`, `moa-ricefield-java-2015-rainfed.parquet` | 941.8 MB | Ministry of Agriculture rice-field layer of Java, 2015 (L154) | 5 |

The monthly flood, drought and pest damage reports are not redistributed: Chapter 3 collects them from the Ministry
of Agriculture's [datanonkom](https://datanonkom.pertanian.go.id/) web pages, one request at a time with a local copy,
and only from the pages its `robots.txt` allows.

## Where the numbers come from

Every number in the chapters comes from a cell output in the same chapter or from a row of [`ledger.md`](ledger.md),
published as the sources page of the website. Each row says how a fact was measured, or where and when it was read;
"L148" above is a row of that table.

## Repository layout

| Path | What it holds |
|---|---|
| `en/`, `id/` | the chapters (executed notebooks, Chapter 1 as Quarto) and the home pages, in English and Bahasa Indonesia |
| `i18n/` | the Indonesian text of every chapter as YAML, the source of `id/`, with the English beside it for review ([README](i18n/README.md)) |
| `tutorial.yml` | chapter titles and order in both languages; menus and chapter tables are built from it |
| `ledger.md` | the source ledger: every measured or cited fact |
| `config.yml`, `environment.yml`, `checksums/` | settings every chapter reads, the conda environment, data checksums |
| `scripts/` | the maintainer's data scripts: they built the reference tables the chapters were checked against, and the release files |
| `tools/` | building the website, translations and new chapters |
| `_quarto.yml`, `index.qmd`, `assets/` | the website, in the structure and style of [osgeo.id](https://osgeo.id/) |
| `.github/` | the workflow that builds and publishes the website |

The website is built by GitHub Actions with [Quarto](https://quarto.org/) and Python with pyyaml: the notebooks
already hold their outputs, so publishing needs neither PostgreSQL nor the data. To build it yourself:
`python tools/site.py render` (add `--outside <folder>` when the repository sits in a cloud-synced folder).

## Contributing

Corrections, new chapters and translations are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Questions and
corrections: [issues](https://github.com/osgeoid/postgis-crop-insurance/issues).

## Licence and citation

Code under the [Mozilla Public License 2.0](LICENSE); text and figures under [CC BY 4.0](LICENSE-CONTENT.md). The data
keep their own terms, listed in the source ledger: CHIRPS is published under CC BY 4.0 (L27); for the BIG boundaries
and the Ministry of Agriculture rice fields, no redistribution terms are stated with the source files (L143, L155).
To cite the tutorial, use [CITATION.cff](CITATION.cff) ("Cite this repository" on GitHub).

Maintained by Benny Istanto for OSGeo Indonesia.
