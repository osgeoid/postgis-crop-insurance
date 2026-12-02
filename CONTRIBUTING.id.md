# Berkontribusi

Terima kasih atas bantuan Anda. Koreksi, bab baru, dan terjemahan sangat diterima, dalam bahasa Indonesia
atau bahasa Inggris. English: [CONTRIBUTING.md](CONTRIBUTING.md).

Untuk perbaikan kecil (salah ketik, tautan rusak), sunting file langsung di GitHub dan buka pull request.
Untuk perubahan yang lebih besar, buka issue terlebih dahulu agar pekerjaan yang sama tidak dikerjakan dua kali.

## Persiapan

```bash
git clone https://github.com/osgeoid/postgis-crop-insurance.git
cd postgis-crop-insurance
conda env create -f environment.yml
conda activate tutorial
python tools/site.py preview
```

Anda juga memerlukan [Quarto](https://quarto.org/docs/get-started/) 1.11 atau lebih baru di PATH. `preview`
membuka situs di peramban dan memuatnya ulang setiap kali Anda menyimpan file.

## Menulis atau mengubah sebuah bab

- Mulai bab baru dengan `python tools/new_chapter.py NN nama "Judul" --lang id` (tanpa `--lang id` untuk
  bahasa Inggris, `--qmd` untuk halaman tanpa kode). Bab itu ditambahkan ke `tutorial.yml`; sunting
  `summary`-nya di sana.
- Ikuti susunan dan gaya penulisan di Bab 2, "Writing a chapter": front matter dengan `glance`, tujuan
  pembelajaran, bagian bernomor, "Lihat dulu sebelum lanjut" setelah keluaran, checkpoint di akhir,
  pemecahan masalah, dan bagian selanjutnya.
- **Ukur atau kutip.** Setiap angka dan fakta berasal dari keluaran sel di bab yang sama atau dari baris
  `ledger.md`, dirujuk dalam teks sebagai "ledger L1". Tambahkan barisnya dulu, baru kalimatnya.
- Beri setiap gambar teks alternatif: baris `#| fig-alt: "..."` di awal sel yang menggambarnya.
- Sebelum melakukan commit notebook, mulai ulang kernel dan jalankan semua sel, agar keluaran yang
  tersimpan lengkap dan berurutan. Jangan masukkan data ke repositori, kecuali file kecil di `sample-data/`.

## Menerjemahkan sebuah bab

1. `python tools/translations.py` menampilkan setiap bab, bahasa sumbernya, dan status terjemahannya:
   current (mutakhir), stale (usang), unstamped (belum di-stamp), atau missing (belum ada).
2. Untuk memulai terjemahan yang belum ada: `python tools/translations.py start id/NN-nama`. Perintah ini
   menyalin bab sumber sebagai titik awal.
3. Terjemahkan teks dan komentar yang menjelaskan suatu langkah; biarkan kode, angka, nama file, dan
   perintah apa adanya. Tambahkan judul dalam bahasa lainnya ke `tutorial.yml`.
4. Setelah selesai, catat versi sumber yang Anda terjemahkan: `python tools/translations.py stamp id/NN-nama`.

Untuk memutakhirkan terjemahan yang usang, bandingkan sumber dengan versi sebelumnya (`git log -p` pada file
sumber menampilkan perubahannya; mulai dari perubahan setelah stamp terakhir), perbarui terjemahannya, lalu stamp kembali.

## Sebelum membuka pull request

```bash
python tools/site.py render
```

Perintah ini menyiapkan halaman yang dibuat otomatis, memeriksa ukuran notebook, merender situs, dan
memeriksanya. Hasil akhirnya harus `check_site: ok`. Pemeriksaan yang sama berjalan di GitHub untuk setiap
pull request.

## File yang tidak perlu Anda sunting

`tools/prepare.py` menulis file-file berikut sebelum setiap render, dan file-file itu tidak di-commit:
`_nav.yml`, `_translation-status.json`, `en/_chapters.md`, `id/_chapters.md`, `en/untranslated/`,
`id/untranslated/`, `en/sources.qmd`, `id/sources.qmd`. Sunting `tutorial.yml` dan `ledger.md` saja.
