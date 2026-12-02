"""Recompute out.backtest_year, out.backtest_summary and out.backtest_bootstrap in plain Python and compare.

  python scripts/check_backtest.py

Reads out.payout (payout_frac, payout_ha_eq), idx.insured_unit, idx.season_dekad and idx.data_status; recomputes each
season's last day from its dekads (a dekad starting on the 21st ends at the month's end), the provisional flags,
the period statistics with loops, and an independent year-block bootstrap (numpy, 5,000 replicates) whose 90%
interval should agree with the SQL one (2,000 replicates, another random stream) to about 0.02 for periods of 10 or
more crop years. Periods of 2-6 crop years are enumerated exactly (all n^n draws): their bootstrap distribution is
coarse, so a 5% or 95% bound can sit on a jump and Monte Carlo bounds may differ by one step; reported, not judged.
"""
import os
os.environ.setdefault("MKL_THREADING_LAYER", "SEQUENTIAL")
import datetime as dt
import itertools
from collections import defaultdict

import numpy as np
import psycopg

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
TOL = 1e-12


def dekad_end(d: dt.date) -> dt.date:
    if d.day == 21:
        return (d.replace(day=1) + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    return d + dt.timedelta(days=9)


def main() -> None:
    with psycopg.connect(**DSN) as c:
        rain_final = c.execute("SELECT final_through FROM idx.data_status WHERE source = 'chirps_rnl'").fetchone()[0]
        last = {}
        for code, s, cy, d in c.execute("SELECT kabupaten_code, season, crop_year, max(dekad_start) FROM idx.season_dekad GROUP BY 1, 2, 3"):
            last[(code, s, cy)] = dekad_end(d)
        ha = dict(c.execute("SELECT code, paddy_ha::double precision FROM idx.insured_unit").fetchall())
        yr = defaultdict(lambda: dict(units=0, paid=0, pay_ha=0.0, ha=0.0, prov=False))
        bad_end = 0
        for code, s, cy, frac, ha_eq, end in c.execute(
                "SELECT kabupaten_code, season, crop_year, payout_frac, payout_ha_eq, season_end FROM out.payout"):
            bad_end += end != last[(code, s, cy)]
            y = yr[(s, cy)]
            y["units"] += 1
            y["paid"] += frac > 0
            y["pay_ha"] += ha_eq
            y["ha"] += ha[code]
            y["prov"] |= last[(code, s, cy)] > rain_final
        mine_year = {k: (v["prov"], v["units"], v["paid"], v["paid"] / v["units"], v["pay_ha"] / v["ha"]) for k, v in yr.items()}
        got_year = {(r[0], r[1]): r[2:] for r in c.execute(
            "SELECT season, crop_year, provisional, units, units_paid, frequency, pure_premium FROM out.backtest_year")}
        diff_year = sum(any((abs(a - b) > TOL) if isinstance(a, float) else a != b for a, b in zip(mine_year[k], got_year[k]))
                        for k in mine_year)
        print(f"out.payout.season_end wrong in {bad_end} rows; out.backtest_year: Python {len(mine_year)} rows, SQL "
              f"{len(got_year)}, rows differing {diff_year}; provisional: "
              f"{sorted(k for k, v in mine_year.items() if v[0])}")

        periods = {"final record": (lambda y: y >= 1981, False), "reference": (lambda y: 1991 <= y <= 2020, False),
                   "out-of-reference": (lambda y: 1981 <= y <= 1990 or y >= 2021, False),
                   "before reference": (lambda y: 1981 <= y <= 1990, False), "after reference": (lambda y: y >= 2021, False),
                   "provisional": (lambda y: y >= 1981, True)}
        sql_rows = {(r[0], r[1]): r[2:] for r in c.execute(
            """SELECT season, period, crop_years, unit_seasons, frequency, pure_premium, years_no_payout,
                      years_50_units_paid, worst_crop_year, top3_share FROM out.backtest_summary""")}
        boot = {(r[0], r[1]): r[3:] for r in c.execute("SELECT * FROM out.backtest_bootstrap()")}
        rng = np.random.default_rng(20261201)
        worst_stat = worst_boot = 0.0
        small = []
        n_bad = 0
        for s in ("MK1", "MH"):
            for name, (inside, prov) in periods.items():
                ys = sorted(cy for (ss, cy), v in mine_year.items() if ss == s and inside(cy) and v[0] == prov)
                fr = np.array([mine_year[(s, y)][3] for y in ys])
                pp = np.array([mine_year[(s, y)][4] for y in ys])
                paid = [mine_year[(s, y)][2] for y in ys]
                top = sorted(pp, reverse=True)
                mine = (len(ys), sum(mine_year[(s, y)][1] for y in ys), fr.mean(), pp.mean(), sum(p == 0 for p in paid),
                        sum(p >= 50 for p in paid), ys[int(np.argmax(pp))], sum(top[:3]) / pp.sum())
                got = sql_rows[(s, name)]
                n_bad += any(a != b for a, b in zip(mine[:2] + mine[4:7], got[:2] + got[4:7]))
                worst_stat = max(worst_stat, abs(mine[2] - got[2]), abs(mine[3] - got[3]), abs(mine[7] - got[7]))
                if len(ys) < 2:
                    continue
                if len(ys) <= 6:
                    idx = np.array(list(itertools.product(range(len(ys)), repeat=len(ys))))
                else:
                    idx = rng.integers(0, len(ys), size=(5000, len(ys)))
                m = "inverted_cdf" if len(ys) <= 6 else "linear"  # exact: the value where the CDF reaches 5% / 95%
                q = [np.percentile(fr[idx].mean(1), 5, method=m), np.percentile(fr[idx].mean(1), 95, method=m),
                     np.percentile(pp[idx].mean(1), 5, method=m), np.percentile(pp[idx].mean(1), 95, method=m)]
                d = max(abs(a - b) for a, b in zip(q, boot[(s, name)]))
                if len(ys) <= 6:
                    small.append(f"{s} {name} ({len(ys)} yrs): exact {np.round(q, 3).tolist()}, SQL "
                                 f"{np.round(boot[(s, name)], 3).tolist()}")
                else:
                    worst_boot = max(worst_boot, d)
        print(f"out.backtest_summary: {len(sql_rows)} rows; rows with a different count, year or worst year {n_bad}; "
              f"largest difference in frequency, premium or top-3 share {worst_stat:.1e}")
        print(f"out.backtest_bootstrap, periods of 10 or more crop years: largest difference between SQL and numpy "
              f"90% bounds {worst_boot:.3f}")
        for line in small:
            print("  " + line)


if __name__ == "__main__":
    main()
