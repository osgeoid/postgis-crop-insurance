"""Check the scraped datanonkom damage table (output of scrape_datanonkom.py) and print the facts the ledger uses.

  python scripts/check_datanonkom.py
  python scripts/check_datanonkom.py --csv E:/temp/pgci/datanonkom/java/datanonkom_long.csv --boundary F:/.../idn_bnd_adm2.shp

Prints, in order:
  1. size and completeness: rows, regions, keys per region, duplicate keys
  2. coverage: first and last year with values per topic and variable; first year per region (how many
     regions start in each year); share of empty and 0.00 monthly cells per topic and year
  3. the year in progress: months flagged after_update and their values
  4. Setahun (month 13) against the sum of months 1-12
  5. cells where puso > terkena
  6. codes and names against the boundary layer (with --boundary)

Reads only; writes nothing. Needs pandas (and pyogrio for --boundary).
"""
import argparse

import pandas as pd

KEY = ["code", "topik", "variabel_id", "year", "month", "klasifikasi_id"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default="E:/temp/pgci/datanonkom/java/datanonkom_long.csv")
    ap.add_argument("--boundary", default="F:/temp/hybrid-bias-correction/data/subset/bnd/idn_bnd_adm2.shp")
    args = ap.parse_args()
    d = pd.read_csv(args.csv, dtype={"code": str})

    print("== 1. size")
    per_region = d.groupby("code").size()
    print(f"rows {len(d):,}; regions {d.code.nunique()}; keys per region {sorted(per_region.unique())}; "
          f"duplicate keys {int(d.duplicated(KEY).sum())}; names per code {d.groupby('code').name.nunique().max()}")

    print("== 2. coverage")
    v = d[d.ha.notna()]
    print(v.groupby(["topik", "variabel"]).year.agg(["min", "max"]).to_string())
    start = v.groupby(["topik", "code"]).year.min()
    print("regions by first year with values:", start.groupby(level=0).value_counts().to_dict())
    mon = d[d.month <= 12]
    share = mon.groupby(["topik", "year"]).ha.agg(share_empty=lambda s: s.isna().mean(),
                                                   share_zero=lambda s: (s == 0).mean())
    print("monthly cells, years with any value:")
    print(share[share.share_empty < 1].round(3).to_string())

    print("== 3. year in progress")
    f = d[d.after_update == 1]
    print(f"source_update values {sorted(d.source_update.dropna().unique())}; flagged rows {len(f):,}; "
          f"flagged (year, month) {sorted(set(zip(f.year, f.month)))}")
    fm = f[f.month <= 12]
    print(f"flagged monthly cells {len(fm):,}: positive {int((fm.ha > 0).sum())}, zero {int((fm.ha == 0).sum())}, "
          f"empty {int(fm.ha.isna().sum())}")

    print("== 4. Setahun vs sum of months")
    g = ["code", "topik", "variabel_id", "year", "klasifikasi_id"]
    months = d[d.month <= 12].groupby(g).ha.sum(min_count=1)
    annual = d[d.month == 13].set_index(g).ha
    both = pd.concat({"months": months, "annual": annual}, axis=1)
    one_side = both.months.isna() ^ both.annual.isna()
    diff = (both.months - both.annual).abs().round(2).dropna()
    print(f"groups {len(both):,}; both values {len(diff):,}; both empty {int((both.months.isna() & both.annual.isna()).sum()):,}; "
          f"one side empty {int(one_side.sum())}; |difference| counts {diff.value_counts().sort_index().to_dict()}")

    print("== 5. puso > terkena")
    w = d.pivot_table(index=["code", "name", "topik", "variabel", "year", "month"], columns="klasifikasi",
                      values="ha", aggfunc="first")
    pair = w.dropna(subset=["Puso", "Terkena"])
    bad = pair[pair.Puso > pair.Terkena]
    print(f"cells with both {len(pair):,}; puso > terkena {len(bad)}; puso = terkena > 0 "
          f"{int(((pair.Puso == pair.Terkena) & (pair.Puso > 0)).sum())}")
    print(bad.sort_values("Puso", ascending=False).head(5).to_string())

    if args.boundary:
        print("== 6. codes against the boundary layer")
        import pyogrio
        b = pyogrio.read_dataframe(args.boundary, read_geometry=False, columns=["a1bps", "a2bps", "a2name"])
        b = b[b.a1bps.astype(str).str[:2].isin(sorted({c[:2] for c in d.code}))]
        b = b[b.a2name.notna() & (b.a2bps.astype(str) != "0")]
        bn = dict(zip(b.a2bps.astype(str), b.a2name))
        dn = d.drop_duplicates("code").set_index("code").name.to_dict()
        same = sum(dn[c] == bn[c] for c in dn if c in bn)
        prefix = sum(dn[c] == "Kab. " + bn[c] for c in dn if c in bn)
        print(f"boundary codes {len(bn)}, scraped codes {len(dn)}, only in boundary {sorted(set(bn) - set(dn))}, "
              f"only scraped {sorted(set(dn) - set(bn))}; names identical {same}, differ by 'Kab. ' prefix {prefix}, "
              f"other {len(dn) - same - prefix}")


if __name__ == "__main__":
    main()
