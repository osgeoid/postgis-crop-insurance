"""Check idx.contract, idx.payout and out.payout, and show that past payouts do not drift.

  python scripts/check_contract.py

1. Recomputes every trigger and exit in plain Python (percentile_cont as PostgreSQL defines it: linear
   interpolation at position p x (n - 1) of the sorted values) from idx.season_index, and compares.
2. Recomputes every payout share and hectare-equivalent from the index and the thresholds, and compares.
3. Tests idx.payout at and around its corners.
4. Drift check: builds the index again in a TEMP table with the record ending in crop year 2024 instead of
   2025 (the same SQL as scripts/build_season_index.py) and counts index values, thresholds and payouts of
   crop years 1981-2024 that differ from the stored ones. Ledger L73 found 430 (MK1) and 491 (MH) changed
   payouts with ranks over the whole record; with 1991-2020 ranks the count should be 0.
"""
from collections import defaultdict

import psycopg
from psycopg import sql

from build_season_index import index_select

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
REF = range(1991, 2021)
TOL = 1e-12


def percentile_cont(values: list, p: float) -> float:
    v = sorted(values)
    pos = p * (len(v) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (pos - lo) * (v[hi] - v[lo])


def payout(x: float, trig: float, ex: float) -> float:
    return min(max((x - trig) / (ex - trig), 0.0), 1.0)


def main() -> None:
    with psycopg.connect(**DSN) as c:
        idx = {(k, s, y): v for k, s, y, v in c.execute(
            "SELECT kabupaten_code, season, crop_year, stage_mean_prank FROM idx.season_index WHERE stage = 'season'")}
        ha = dict(c.execute("SELECT code, paddy_ha::double precision FROM idx.insured_unit").fetchall())

        # 1. thresholds
        ref = defaultdict(list)
        for (k, s, y), v in idx.items():
            if y in REF:
                ref[(k, s)].append(v)
        mine = {key: (percentile_cont(vals, 0.80), percentile_cont(vals, 0.95)) for key, vals in ref.items()}
        got = {(k, s): (t, e) for k, s, t, e in c.execute(
            "SELECT kabupaten_code, season, trigger_value, exit_value FROM idx.contract")}
        diff = max(abs(a - b) for key in mine for a, b in zip(mine[key], got[key]))
        print(f"1. contract: Python {len(mine)} rows, SQL {len(got)}, keys equal {set(mine) == set(got)}, "
              f"largest threshold difference {diff:.1e}")

        # 2. payouts
        pay = {(k, s, y): (lab, iv, f, h) for k, s, y, lab, iv, f, h in c.execute(
            "SELECT kabupaten_code, season, crop_year, season_label, index_value, payout_frac, payout_ha_eq FROM out.payout")}
        worst = [0.0, 0.0, 0.0]
        bad_label = 0
        for (k, s, y), v in idx.items():
            lab, iv, f, h = pay[(k, s, y)]
            p = payout(v, *mine[(k, s)])
            worst = [max(worst[0], abs(iv - v)), max(worst[1], abs(f - p)), max(worst[2], abs(h - p * ha[k]))]
            bad_label += lab != f"{s} {y}/{(y + 1) % 100:02d}"
        print(f"2. out.payout: Python {len(idx):,} rows, SQL {len(pay):,}, keys equal {set(idx) == set(pay)}; largest "
              f"difference index {worst[0]:.1e}, payout share {worst[1]:.1e}, ha-equivalent {worst[2]:.1e} ha; "
              f"wrong labels {bad_label}")

        # 3. the function
        cases = [(0.5, 0.6, 0.8, 0.0), (0.6, 0.6, 0.8, 0.0), (0.7, 0.6, 0.8, 0.5), (0.8, 0.6, 0.8, 1.0), (0.9, 0.6, 0.8, 1.0)]
        res = c.execute("SELECT " + ", ".join(f"idx.payout({x}, {t}, {e})" for x, t, e, _ in cases)
                        + ", idx.payout(NULL, 0.6, 0.8)").fetchone()
        ok = all(abs(r - want) < TOL for r, (*_, want) in zip(res, cases)) and res[-1] is None
        print(f"3. idx.payout corners (below, at trigger, midway, at exit, above, NULL): {res} -> {'ok' if ok else 'WRONG'}")

        # 4. drift
        c.execute(sql.SQL("CREATE TEMP TABLE season_index_2024 AS {}").format(index_select(2024)))
        n, d_rank, d_idx, max_idx = c.execute(f"""
            SELECT count(*),
                   count(*) FILTER (WHERE abs(a.deficit_prank - b.deficit_prank) > {TOL}),
                   count(*) FILTER (WHERE a.stage = 'season' AND abs(a.stage_mean_prank - b.stage_mean_prank) > {TOL}),
                   max(abs(a.stage_mean_prank - b.stage_mean_prank))
            FROM season_index_2024 a
            JOIN idx.season_index b USING (kabupaten_code, season, crop_year, stage)""").fetchone()
        last = c.execute("SELECT max(crop_year) FROM season_index_2024").fetchone()[0]
        d_thr, d_pay = c.execute(f"""
            WITH k AS (
                SELECT kabupaten_code, season,
                       percentile_cont(0.80) WITHIN GROUP (ORDER BY stage_mean_prank) FILTER (WHERE crop_year BETWEEN 1991 AND 2020) AS t,
                       percentile_cont(0.95) WITHIN GROUP (ORDER BY stage_mean_prank) FILTER (WHERE crop_year BETWEEN 1991 AND 2020) AS e
                FROM season_index_2024 WHERE stage = 'season' GROUP BY 1, 2)
            SELECT count(*) FILTER (WHERE abs(k.t - c.trigger_value) > {TOL} OR abs(k.e - c.exit_value) > {TOL}),
                   (SELECT count(*) FROM season_index_2024 a JOIN k USING (kabupaten_code, season)
                    JOIN out.payout p USING (kabupaten_code, season, crop_year)
                    WHERE a.stage = 'season' AND abs(idx.payout(a.stage_mean_prank, k.t, k.e) - p.payout_frac) > {TOL})
            FROM k JOIN idx.contract c USING (kabupaten_code, season)""").fetchone()
        print(f"4. drift, record ending {last} vs 2025: {n:,} rows compared; changed stage ranks {d_rank}, changed "
              f"season index values {d_idx} (largest {max_idx:.1e}), changed thresholds {d_thr}, changed payouts {d_pay}")


if __name__ == "__main__":
    main()
