# Asuransi pertanian berbasis indeks dengan PostGIS

Tutorial dari [OSGeo Indonesia](https://osgeo.id/) yang membangun satu kasus terapan dari awal sampai akhir di
PostgreSQL dan PostGIS, dijalankan dari Python: **asuransi berbasis indeks untuk padi di Jawa**. Tutorial ini memuat
curah hujan harian dari satelit dan hampir satu juta poligon sawah ke dalam basis data spasial, mengolahnya menjadi
indeks kekeringan untuk 99 kabupaten/kota yang diasuransikan, menetapkan titik picu dan titik keluar kontrak, menguji
berapa yang akan dibayarkan kontrak itu sejak 1981, mengukur risiko basisnya terhadap kerusakan akibat kekeringan yang
dilaporkan Kementerian Pertanian, dan menyajikan pembayarannya sebagai peta web. English: [README.md](README.md).

**Baca di [osgeo.id/postgis-crop-insurance](https://osgeo.id/postgis-crop-insurance/)**, dalam bahasa Indonesia atau
bahasa Inggris.

| | Bab | Chapter |
|---|---|---|
| 1 | [Asuransi indeks dalam satu kasus](id/01-index-insurance.qmd) | [Index insurance in one case](en/01-index-insurance.qmd) |
| 2 | [Menyiapkan PostgreSQL, PostGIS, dan Python](id/02-setup.ipynb) | [Setting up PostgreSQL, PostGIS and Python](en/02-setup.ipynb) |
| 3 | [Batas wilayah dan laporan kerusakan tanaman](id/03-boundaries-damage.ipynb) | [Boundaries and reported crop damage](en/03-boundaries-damage.ipynb) |
| 4 | [Curah hujan harian sebagai raster](id/04-rainfall-rasters.ipynb) | [Daily rainfall as rasters](en/04-rainfall-rasters.ipynb) |
| 5 | [Sawah dan unit pertanggungan](id/05-paddy-units.ipynb) | [Paddy fields and insured units](en/05-paddy-units.ipynb) |
| 6 | [Curah hujan per unit pertanggungan](id/06-rain-per-unit.ipynb) | [Rainfall per insured unit](en/06-rain-per-unit.ipynb) |
| 7 | [Kalender tanam dari curah hujan](id/07-crop-calendar.ipynb) | [A crop calendar from rainfall](en/07-crop-calendar.ipynb) |
| 8 | [Indeks kekeringan](id/08-drought-index.ipynb) | [A drought index](en/08-drought-index.ipynb) |
| 9 | [Titik picu, titik keluar, dan pembayaran](id/09-contract.ipynb) | [Trigger, exit and payout](en/09-contract.ipynb) |
| 10 | [Uji balik kontrak](id/10-backtest.ipynb) | [Back-testing the contract](en/10-backtest.ipynb) |
| 11 | [Risiko basis: pembayaran dan kerusakan yang dilaporkan](id/11-basis-risk.ipynb) | [Basis risk: payouts against reported damage](en/11-basis-risk.ipynb) |
| 12 | [Menyajikan pembayaran sebagai peta web](id/12-web-map.ipynb) | [Serving payouts as a web map](en/12-web-map.ipynb) |

## Untuk siapa

Analis yang terbiasa dengan Python dan pandas, pernah memakai QGIS dan sedikit SQL, dan baru mengenal PostGIS. Tidak
diperlukan latar belakang asuransi: Bab 1 menjelaskan bagian-bagian kontrak berbasis indeks dan istilah yang dipakai
di seluruh seri. Setiap bab memakai tabel-tabel yang dibuat bab sebelumnya.

## Cakupan dan batasannya

- **Tutorial PostGIS, bukan panduan merancang asuransi pertanian.** Metode asuransinya mengikuti kasus ini hanya
  sejauh yang dibutuhkan materi PostGIS: indeksnya tidak dikalibrasi terhadap hasil panen atau kerugian yang
  diasuransikan, curah hujannya tidak diperiksa terhadap penakar hujan, dan kontraknya tidak diberi harga premi. Titik
  picu, titik keluar, dan pembayarannya bersifat ilustratif, dan tidak ada bagian tutorial ini yang merupakan saran
  untuk membeli atau menjual asuransi.
- **PostGIS sebagai inti, bukan satu-satunya.** Setiap langkah analisis adalah SQL yang dijalankan di dalam basis
  data: bab-bab tutorial memakai 56 fungsi PostGIS, 31 untuk geometri, 22 untuk raster, dan 3 untuk vector tile.
  Memasukkan data, membuat gambar, dan menyajikan peta memakai perangkat lunak sumber terbuka lain dari Python:
  raster2pgsql dan rasterio, geopandas, pyarrow, dan shapely, requests dan BeautifulSoup, psycopg dan SQLAlchemy,
  pyproj, pandas, dan matplotlib, serta MapLibre GL JS di browser (halaman sumber, baris L174).

## Menjalankan bab-bab

1. **Pasang PostgreSQL dengan PostGIS.** [Bab 2](id/02-setup.ipynb) memandu pemasangannya di Windows, tempat seri ini
   ditulis dan dijalankan dengan PostgreSQL 18.7 dan PostGIS 3.7.0, beserta petunjuk untuk macOS dan Linux. Bab itu
   juga menyiapkan file kata sandi, sehingga tidak ada kata sandi yang diketik di notebook.
2. **Buat environment Python:** `conda env create -f environment.yml` (environment `crop-insurance`; versi yang
   dipakai saat bab-bab dijalankan tercatat di file itu).
3. **Sesuaikan [`config.yml`](config.yml):** koneksi basis data, `pg_bin` (lokasi `raster2pgsql`), dan `data_dir`,
   folder untuk unduhan. Simpan `data_dir` dan basis data di luar folder yang disinkronkan layanan cloud (OneDrive,
   Dropbox): basis data tutorial tumbuh hingga beberapa gigabyte.
4. **Buka notebook di `id/` atau `en/`** dengan kernel environment tersebut, lalu jalankan secara berurutan mulai
   dari Bab 2. Setiap bab dibuka dengan "Sekilas" (apa yang dibangun, apa yang dibutuhkan, berapa lama waktunya) dan
   diakhiri dengan checkpoint yang berhenti dengan galat jika hasilnya tidak sesuai dengan yang dibutuhkan bab
   berikutnya.

Notebook disimpan bersama keluaran dari eksekusi penulis; menjalankannya akan mengganti keluaran itu dengan keluaran
Anda.

## Data

Bab-bab tutorial mengunduh data yang dibutuhkan saat pertama kali dijalankan dan memeriksa setiap file dengan checksum
di [`config.yml`](config.yml) atau [`checksums/`](checksums/). Sekitar 1,4 GB seluruhnya berasal dari rilis
repositori ini:

| Rilis | File | Ukuran | Sumber | Bab |
|---|---|---|---|---|
| [`data-boundaries-v1`](https://github.com/osgeoid/postgis-crop-insurance/releases/tag/data-boundaries-v1) | `java_kabupaten_big2022.parquet` | 38,9 MB | Batas kabupaten/kota Jawa dari Badan Informasi Geospasial (BIG) 2022, dengan kode BPS dan Kemendagri (L139) | 3 |
| [`data-chirps-v1`](https://github.com/osgeoid/postgis-crop-insurance/releases/tag/data-chirps-v1) | 46 GeoTIFF `chirps-v3.0-rnl-java-<tahun>.tif`, 1981-2026 | 385,4 MB | Curah hujan harian CHIRPS v3.0 (Climate Hazards Center), dipotong untuk Jawa, satu band per hari (L148) | 4 |
| [`data-paddy-v1`](https://github.com/osgeoid/postgis-crop-insurance/releases/tag/data-paddy-v1) | `moa-ricefield-java-2015-irrigated.parquet`, `moa-ricefield-java-2015-rainfed.parquet` | 941,8 MB | Layer sawah Jawa 2015 dari Kementerian Pertanian (L154) | 5 |

Laporan kerusakan bulanan akibat banjir, kekeringan, dan OPT tidak didistribusikan ulang: Bab 3 mengumpulkannya dari
halaman web [datanonkom](https://datanonkom.pertanian.go.id/) Kementerian Pertanian, satu permintaan setiap kali
dengan salinan lokal, dan hanya dari halaman yang diizinkan `robots.txt`-nya.

## Asal angka-angka

Setiap angka dalam bab berasal dari keluaran sel di bab yang sama atau dari satu baris [`ledger.md`](ledger.md), yang
diterbitkan sebagai halaman sumber di situs. Setiap baris menyebutkan bagaimana sebuah fakta diukur, atau di mana dan
kapan fakta itu dibaca; "L148" di atas adalah salah satu baris tabel itu.

## Susunan repositori

| Lokasi | Isi |
|---|---|
| `en/`, `id/` | bab-bab (notebook yang sudah dieksekusi, Bab 1 dalam Quarto) dan halaman beranda, dalam bahasa Inggris dan bahasa Indonesia |
| `i18n/` | teks bahasa Indonesia setiap bab dalam YAML, sumber `id/`, dengan teks bahasa Inggris di sampingnya untuk ditinjau ([README](i18n/README.md)) |
| `tutorial.yml` | judul dan urutan bab dalam kedua bahasa; menu dan tabel bab dibangun dari file ini |
| `ledger.md` | daftar sumber: setiap fakta yang diukur atau dikutip |
| `config.yml`, `environment.yml`, `checksums/` | pengaturan yang dibaca setiap bab, environment conda, checksum data |
| `scripts/` | skrip data pengelola: membangun tabel acuan yang dipakai untuk memeriksa bab-bab, dan file-file rilis |
| `tools/` | pembangunan situs, terjemahan, dan bab baru |
| `_quarto.yml`, `index.qmd`, `assets/` | situs web, dengan struktur dan gaya [osgeo.id](https://osgeo.id/) |
| `.github/` | workflow yang membangun dan menerbitkan situs |

Situs dibangun oleh GitHub Actions dengan [Quarto](https://quarto.org/) dan Python dengan pyyaml: notebook sudah
berisi keluarannya, sehingga penerbitan tidak memerlukan PostgreSQL maupun data. Untuk membangunnya sendiri:
`python tools/site.py render` (tambahkan `--outside <folder>` jika repositori berada di folder yang disinkronkan
layanan cloud).

## Berkontribusi

Koreksi, bab baru, dan terjemahan sangat diterima: lihat [CONTRIBUTING.id.md](CONTRIBUTING.id.md). Pertanyaan dan
koreksi: [issues](https://github.com/osgeoid/postgis-crop-insurance/issues).

## Lisensi dan sitasi

Kode berlisensi [Mozilla Public License 2.0](LICENSE); teks dan gambar berlisensi [CC BY 4.0](LICENSE-CONTENT.md).
Data mengikuti ketentuannya masing-masing, yang tercantum di daftar sumber: CHIRPS diterbitkan dengan CC BY 4.0
(L27); untuk batas wilayah BIG dan sawah Kementerian Pertanian, tidak ada ketentuan distribusi ulang yang tercantum
bersama file sumbernya (L143, L155). Untuk mengutip tutorial ini, gunakan [CITATION.cff](CITATION.cff) ("Cite this
repository" di GitHub).

Dikelola oleh Benny Istanto untuk OSGeo Indonesia.
