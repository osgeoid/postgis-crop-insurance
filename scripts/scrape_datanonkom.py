"""Scrape flood, drought (DPI) and pest (OPT) damage per kabupaten/kota and month from datanonkom (Kementan).

  python scripts/scrape_datanonkom.py --boundary F:/temp/.../idn_bnd_adm2.shp             all of Java
  python scripts/scrape_datanonkom.py --names Indramayu Bogor --out E:/temp/pgci/datanonkom/test
  python scripts/scrape_datanonkom.py --boundary ... --prov 33 --topics dpi                Jawa Tengah, DPI only

Source: the HTML data page https://datanonkom.pertanian.go.id/master/iklim/data (ledger L1-L9). Its
robots.txt allows that page and disallows the XLSX export (/*/export), so this script reads the page only.

How it works
- The page filters regions by name only (ledger L4), so it searches each region name once per topic, with
  every year, variable, class (terkena, puso) and month (1-12 and 13 = Setahun) in one request, and keeps
  the rows whose code is in the requested provinces. A name can match several regions ("Blitar" gives
  Kab. Blitar and Kota Blitar): rows are kept by code, each code once.
- Every response is cached gzipped under <out>/raw/ with a .json sidecar (URL, access time in UTC, HTTP
  status, size). Re-runs read the cache; --refresh fetches again. One request at a time, --delay seconds
  apart, with retries and backoff on 429 and 5xx. A 403 (bot challenge) stops the run.
- "-" on the page is written as an empty value. For Java it marks years outside the database period (DPI
  before 2016, OPT before 2022, ledger L18), not a missing report. "0.00" means no positive report, which
  includes months not reported yet: December 2026 is 0.00 everywhere (ledger L19).
- after_update = 1 marks months that start after the page's "Data update per tanggal" date, and the Setahun
  (month 13) total of that year, which is partial. Treat those values as not yet reported.

Output, in --out (outside OneDrive):
  datanonkom_long.csv    code, name, topik, variabel_id, variabel, year, month (13 = Setahun),
                         klasifikasi_id, klasifikasi, ha (empty = outside the database period),
                         after_update (1 = not yet reported, see above), source_update, accessed_utc
  regions.csv            per code: name, province, the search term that found it, cache file
  report.txt             region codes expected but not found, codes found that the list did not expect

Needs requests and beautifulsoup4 (Python's html.parser); pyogrio only with --boundary.
"""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup                         # with Python's own html.parser: no lxml needed

URL = "https://datanonkom.pertanian.go.id/master/iklim/data"
USER_AGENT = "Mozilla/5.0 (compatible; postgis-crop-insurance tutorial data script; one request at a time)"
YEARS = list(range(2002, 2027))                      # the years the form offers (ledger L1)
TOPICS = {                                           # topik id, variabel id -> label as printed on the page
    "dpi": (3, {8: "Banjir Padi", 9: "Banjir Jagung", 10: "Banjir Kedelai",
                11: "Kekeringan Padi", 12: "Kekeringan Jagung", 13: "Kekeringan Kedelai"}),
    "opt": (2, {5: "Padi", 6: "Jagung", 7: "Kedelai"}),
}
KLAS = {2: "Terkena", 3: "Puso"}
MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
          "Oktober", "November", "Desember", "Setahun"]
JAVA = ["31", "32", "33", "34", "35", "36"]


def search_term(name: str) -> str:
    """Boundary name -> the part the site's name search will match ("Kota Blitar" -> "Blitar")."""
    s = re.sub(r"^(Kabupaten|Kab\.|Kota Administrasi|Kota Adm\.|Kota|Administrasi)\s+", "", name.strip(), flags=re.I)
    return s.strip()


def regions_from_boundary(path: str, provinces: list) -> dict:
    import pyogrio
    df = pyogrio.read_dataframe(path, read_geometry=False, columns=["a1bps", "a2bps", "a1name", "a2name"])
    df = df[df["a1bps"].astype(str).str[:2].isin(provinces)]
    # The 2022 layer has features with a2bps 0 and no name (two in Jawa Timur): not a kabupaten/kota.
    df = df[df["a2name"].notna() & (df["a2bps"].astype(str) != "0")]
    return {str(r.a2bps): (r.a2name, r.a1name) for r in df.itertuples()}


def params_for(topic: str, term: str) -> list:
    topik, variables = TOPICS[topic]
    return ([("topik", topik), ("tampilan", 2), ("vertikal", 3), ("q", term)]
            + [("tahun[]", y) for y in YEARS] + [("variabel[]", v) for v in variables]
            + [("klasifikasi[]", k) for k in KLAS] + [("bulan[]", m) for m in range(1, 14)])


class Fetcher:
    def __init__(self, raw: Path, delay: float, refresh: bool):
        self.raw, self.delay, self.refresh, self.last = raw, delay, refresh, 0.0
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        raw.mkdir(parents=True, exist_ok=True)

    def get(self, params: list) -> tuple:
        key = hashlib.sha1(json.dumps(params).encode()).hexdigest()[:16]
        body, meta = self.raw / f"{key}.html.gz", self.raw / f"{key}.json"
        if body.exists() and meta.exists() and not self.refresh:
            return gzip.decompress(body.read_bytes()), json.loads(meta.read_text(encoding="utf-8")), key
        for attempt in range(5):
            wait = self.delay - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            try:
                r = self.session.get(URL, params=params, timeout=180)
            except requests.RequestException as e:
                print(f"  network error ({e.__class__.__name__}), retry {attempt + 1}", flush=True)
                time.sleep(30 * (attempt + 1))
                continue
            finally:
                self.last = time.time()               # the pause counts from the end of the answer
            if r.status_code == 403:
                sys.exit(f"HTTP 403 for {r.url}: the site is refusing automated requests. Stopping.")
            if r.status_code in (429, 500, 502, 503, 504):
                print(f"  HTTP {r.status_code}, retry {attempt + 1}", flush=True)
                time.sleep(60 * (attempt + 1))
                continue
            r.raise_for_status()
            info = {"url": r.url, "accessed_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                    "status": r.status_code, "bytes": len(r.content)}
            body.write_bytes(gzip.compress(r.content))
            meta.write_text(json.dumps(info, indent=1), encoding="utf-8")
            return r.content, info, key
        sys.exit(f"giving up after 5 attempts: {params[:4]}")


def update_date(text: str):
    """'27 November 2026' -> date(2026, 11, 27); None if empty or unreadable."""
    m = re.fullmatch(r"(\d{1,2})\s+(\w+)\s+(\d{4})", text.strip())
    if not m or m.group(2).capitalize() not in MONTHS[:12]:
        return None
    return dt.date(int(m.group(3)), MONTHS.index(m.group(2).capitalize()) + 1, int(m.group(1)))


def after_update(year: int, month: int, updated) -> int:
    if updated is None:
        return 0
    if month == 13:
        return int(year >= updated.year)
    return int(dt.date(year, month, 1) > updated)


def cells_of(tr) -> list:
    return tr.find_all(["th", "td"], recursive=False)


def expand(cells: list) -> list:
    out = []
    for c in cells:
        out += [c.get_text(strip=True)] * int(c.get("colspan") or 1)
    return out


def parse(content: bytes, topic: str) -> tuple:
    """Return (rows, source_update). rows: (code, name, variabel_id, year, month, klas_id, ha or None)."""
    main = BeautifulSoup(content, "html.parser").find("main")
    m = re.search(r"Data update per tanggal\s+(\d{1,2}\s+\w+\s+\d{4})", main.get_text(" ") if main else "")
    update = m.group(1) if m else ""
    table = main.find("table") if main else None
    if table is None:
        return [], update                             # no region matched the search
    head = table.find("thead").find_all("tr", recursive=False)
    if len(head) != 4:
        raise ValueError(f"expected 4 header rows, found {len(head)}")
    var_row = expand(cells_of(head[0])[2:])           # first two cells are Kode and Wilayah (rowspan 4)
    year_row, month_row, klas_row = (expand(cells_of(h)) for h in head[1:])
    n = len(var_row)
    if not (len(year_row) == len(month_row) == len(klas_row) == n):
        raise ValueError(f"header widths differ: {n}, {len(year_row)}, {len(month_row)}, {len(klas_row)}")
    by_label = {v: k for k, v in TOPICS[topic][1].items()}
    klas_id = {v: k for k, v in KLAS.items()}
    cols = [(by_label[v], int(y), MONTHS.index(mo) + 1, klas_id[k])
            for v, y, mo, k in zip(var_row, year_row, month_row, klas_row)]
    rows = []
    for tr in table.find("tbody").find_all("tr", recursive=False):
        cells = [c.get_text(strip=True) for c in cells_of(tr)]
        code, name, values = cells[0], cells[1], cells[2:]
        if code == "-" or name == "INDONESIA":
            continue
        if len(values) != n:
            raise ValueError(f"{code} {name}: {len(values)} values for {n} columns")
        for (v, y, mo, k), raw in zip(cols, values):
            ha = None if raw in ("-", "") else float(raw.replace(",", ""))
            rows.append((code, name, v, y, mo, k, ha))
    return rows, update


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--boundary", help="adm2 layer with a1bps, a2bps, a1name, a2name (BPS codes)")
    src.add_argument("--names", nargs="+", help="search terms instead of a boundary layer")
    ap.add_argument("--prov", nargs="+", default=JAVA, help="2-digit province codes to keep (default: Java)")
    ap.add_argument("--topics", nargs="+", choices=list(TOPICS), default=list(TOPICS))
    ap.add_argument("--out", default="E:/temp/pgci/datanonkom")
    ap.add_argument("--delay", type=float, default=5.0, help="seconds between requests (default 5)")
    ap.add_argument("--refresh", action="store_true", help="fetch again even if cached")
    args = ap.parse_args()

    out = Path(args.out)
    if "onedrive" in str(out.resolve()).lower():
        sys.exit("--out must be outside OneDrive")
    expected = regions_from_boundary(args.boundary, args.prov) if args.boundary else {}
    terms = sorted({search_term(n) for n, _ in expected.values()}) if expected else args.names
    fetch = Fetcher(out / "raw", args.delay, args.refresh)

    found, records = {}, []
    total = len(terms) * len(args.topics)
    i = 0
    for topic in args.topics:
        topik = TOPICS[topic][0]
        for term in terms:
            i += 1
            content, info, key = fetch.get(params_for(topic, term))
            rows, update = parse(content, topic)
            updated = update_date(update)
            kept = {r[0] for r in rows if r[0][:2] in args.prov}
            print(f"[{i}/{total}] {topic} '{term}': {len(kept)} region(s) {sorted(kept)} ({info['bytes'] / 1e6:.1f} MB)",
                  flush=True)
            for code, name, v, y, mo, k, ha in rows:
                if code[:2] not in args.prov or (code, topik) in found and found[(code, topik)][1] != term:
                    continue
                found[(code, topik)] = (name, term, key)
                records.append((code, name, topik, v, TOPICS[topic][1][v], y, mo, k, KLAS[k],
                                "" if ha is None else ha, after_update(y, mo, updated), update,
                                info["accessed_utc"]))

    out.mkdir(parents=True, exist_ok=True)
    with open(out / "datanonkom_long.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code", "name", "topik", "variabel_id", "variabel", "year", "month", "klasifikasi_id",
                    "klasifikasi", "ha", "after_update", "source_update", "accessed_utc"])
        w.writerows(sorted(records))
    codes = sorted({c for c, _ in found})
    with open(out / "regions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code", "name", "province", "search_term", "cache_key"])
        for c in codes:
            name, term, key = next(found[(c, t)] for t in (3, 2) if (c, t) in found)
            w.writerow([c, name, expected.get(c, ("", ""))[1], term, key])
    missing = sorted(set(expected) - set(codes))
    extra = sorted(set(codes) - set(expected)) if expected else []
    report = [f"run {dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}, {len(terms)} search terms, "
              f"topics {args.topics}, provinces {args.prov}",
              f"regions found: {len(codes)}; rows written: {len(records)}",
              f"expected but not found ({len(missing)}): " + ", ".join(f"{c} {expected[c][0]}" for c in missing),
              f"found but not expected ({len(extra)}): " + ", ".join(extra)]
    (out / "report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
