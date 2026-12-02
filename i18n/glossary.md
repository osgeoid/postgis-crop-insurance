# Glossary of the Bahasa Indonesia edition

Terms and conventions agreed while translating (2026-12-02), and from the review rounds (chapters 1-12 and the home page, same day). Use them when reviewing or retranslating.

## Conventions

- Prose numbers: decimal comma, thousands dot (0,05; 4.455). Version numbers keep dots (PostGIS 3.7.0). Page and
  table literals stay as shown ("0.00", `MK1 2017/18`; datanonkom's "0.00" confirmed by the user in review, 2026-12-02). Cell outputs stay English (decimal point).
- "ledger Lnn" stays literal (the render filter links it, line breaks included since 2026-12-02).
- Never translated: the PL/pgSQL `#variable_conflict use_column` (Ch 10) and the HTML/CSS/JS of the map page (Ch 12),
  which look like comments but are code.
- Coordinates: 110 BT, 7 LS; 60 LU.

## Terms

| English | Indonesian |
|---|---|
| Look before moving on | Periksa sebelum lanjut |
| Setup / Troubleshooting / Summary / What comes next / References | Persiapan / Pemecahan masalah / Ringkasan / Selanjutnya / Referensi |
| insured unit / unit-season | unit pertanggungan / unit-musim |
| trigger / exit / payout / sum insured | titik picu / titik keluar / pembayaran / uang pertanggungan |
| hectare-equivalent / pure premium | setara hektare / premi murni |
| basis risk / loss / damage window | risiko basis / kerugian / jendela kerusakan |
| crop year / dekad / transplanting / nursery | tahun tanam / dasarian / tanam pindah / persemaian |
| vegetative / reproductive / ripening | fase vegetatif / reproduktif / pemasakan |
| wet-season onset / dry-season onset | awal musim hujan / awal musim kemarau |
| rank / deficit below normal / reference period | peringkat / defisit di bawah normal / periode acuan |
| equal-weight index / 80th percentile | indeks berbobot sama / persentil ke-80 |
| return period / 1-in-5 | periode ulang / 1-dari-5 |
| payout frequency / share / in clusters | frekuensi pembayaran / proporsi / mengelompok (review 2026-12-02; not bergerombol) |
| back-test / as-if / out-of-reference / final record | uji balik / seandainya / di luar acuan / rekaman final |
| interval / replicate / resampling with replacement | selang / replikasi / pengambilan ulang dengan pengembalian |
| hit / miss / false alarm / quiet | tepat (hit) / luput (miss) / alarm palsu / tenang (quiet) |
| rate / ceiling / pooled / within a year | rasio / batas atas / gabungan / di dalam satu tahun |
| paddy field / irrigated / rainfed | sawah / irigasi / tadah hujan |
| provisional | sementara (column values such as `provisional` stay in English) |
| error | galat |
| keep (rows, polygons, units: a filter) / store, save | mempertahankan / menyimpan (review 2026-12-02) |
| cloud service / layer (reference data) | layanan cloud / layer |
| rain over paddy | (curah) hujan pada lahan sawah |
| running total / reproducible / rolled up (GROUPING SETS) | total kumulatif / dapat direproduksi / diagregasi (*rolled up*) |
| round trip / challenge page / listens on a port | uji tulis-baca (*round trip*) / halaman verifikasi (*challenge*) / berjalan di port |
| ..., and what they are not (heading) | ..., dan batasannya (not "dan apa yang bukan", a calque) |
| by construction / running mean (window AVG with ORDER BY) | secara definisi / rata-rata kumulatif (not "bergerak": the window grows, it does not slide) |
| on the way (chapter summaries) / bare formula / out of date / the same say | dalam prosesnya / rumus langsung / tidak lagi mutakhir / bobot yang sama |
| seconds in prose | detik (not "s") |
| running five-day sum (ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) | jumlah bergerak lima harian (a sliding window; "kumulatif" only for totals that grow from the start) |
| listens on (a server) / stays up (a map) / draws as nothing / over (an area) | berjalan di / selalu aktif / dibiarkan kosong / pada, untuk (not "di atas") |
| Expect ... (imperative) | Hasilnya kemungkinan ... / ... kemungkinan besar ... |
| Bahasa Indonesia (inside an Indonesian sentence) | bahasa Indonesia (EYD) |
| database index (B-tree, GiST) / drought index | indeks basis data / indeks kekeringan (keep the two apart; Ch 5 section 8) |
| plan step, pages read, sequential scan | langkah rencana, halaman yang dibaca, Seq Scan (plan node names stay English) |
