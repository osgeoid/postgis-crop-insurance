"""Recompute out.basis_risk and out.basis_risk_summary in plain Python and compare every row.

  python scripts/check_basis_risk.py

Reads only raw.datanonkom_damage, idx.season_dekad, idx.insured_unit and out.payout; rebuilds the damage windows,
damage sums, flags and the 2x2 rates with dictionaries and loops (no SQL ranges, no GROUPING SETS). Also counts
the months where puso exceeds terkena per window and the windows where summed puso exceeds summed terkena (Q10:
must be 0).
"""
import datetime as dt
from collections import defaultdict

import psycopg

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
COLS = ("drought_terkena_ha", "drought_puso_ha", "flood_terkena_ha", "flood_puso_ha")
VAR = {(11, 2): 0, (11, 3): 1, (8, 2): 2, (8, 3): 3}


def mnum(d) -> int:
    return d.year * 12 + d.month - 1


def main() -> None:
    with psycopg.connect(**DSN) as c:
        status = {r[0]: r[1:] for r in c.execute("SELECT source, first_day, available_through, final_through FROM idx.data_status")}
        first, avail, final = status["datanonkom_dpi"]
        rain_final = status["chirps_rnl"][2]
        FIRST, LAST, FINAL = mnum(first), mnum(avail), mnum(final)  # month numbers, inclusive
        ends = {}
        for code, s, cy, d in c.execute("SELECT kabupaten_code, season, crop_year, max(dekad_start) FROM idx.season_dekad GROUP BY 1, 2, 3"):
            nxt = (d.replace(day=1) + dt.timedelta(days=32)).replace(day=1)  # dekad 21 ends at month end
            ends[(code, s, cy)] = nxt - dt.timedelta(days=1) if d.day == 21 else d + dt.timedelta(days=9)
        dmg = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
        for code, y, m, v, k, ha in c.execute("""SELECT code, year, month, variabel_id, klasifikasi_id, ha::float
                                                 FROM raw.datanonkom_damage WHERE topik = 3 AND month <= 12"""):
            if (v, k) in VAR and ha is not None:
                dmg[(code.strip(), y * 12 + m - 1)][VAR[(v, k)]] += ha
        paddy = dict(c.execute("SELECT code, paddy_ha::float FROM idx.insured_unit").fetchall())
        span = {}
        for code, s, cy, d in c.execute("SELECT kabupaten_code, season, crop_year, dekad_start FROM idx.season_dekad"):
            lo, hi = span.get((code, s, cy), (10 ** 9, -1))
            span[(code, s, cy)] = (min(lo, mnum(d)), max(hi, mnum(d)))

        mine = {}
        for code, s, cy, frac, ha_eq in c.execute("SELECT kabupaten_code, season, crop_year, payout_frac, payout_ha_eq FROM out.payout"):
            lo, hi = span[(code, s, cy)]
            hi += 1  # one month of reporting lag
            if lo < FIRST or hi > LAST:
                continue
            sums = [0.0] * 4
            positive = over = 0
            for m in range(lo, hi + 1):
                v = dmg.get((code, m))
                if v:
                    sums = [a + b for a, b in zip(sums, v)]
                    positive += max(v) > 0
                    over += v[1] > v[0] or v[3] > v[2]
            mine[(code, s, cy)] = dict(zip(COLS, sums), provisional=hi > FINAL or ends[(code, s, cy)] > rain_final, positive_months=positive,
                                       puso_gt_terkena_months=over,
                                       loss_event=sums[0] > 0.01 * paddy[code], paid=frac > 0, payout_ha_eq=ha_eq)

        got = {}
        for r in c.execute("SELECT kabupaten_code, season, crop_year, provisional, positive_months, loss_event, paid, "
                           "puso_gt_terkena_months, " + ", ".join(COLS) + " FROM out.basis_risk"):
            got[r[:3]] = dict(provisional=r[3], positive_months=r[4], loss_event=r[5], paid=r[6],
                              puso_gt_terkena_months=r[7], **dict(zip(COLS, r[8:])))
        worst = max(abs(mine[k][col] - got[k][col]) for k in mine if k in got for col in COLS)
        flags = sum(any(mine[k][f] != got[k][f] for f in ("provisional", "positive_months", "loss_event", "paid",
                                                                "puso_gt_terkena_months"))
                    for k in mine if k in got)
        print(f"out.basis_risk: Python {len(mine):,} rows, SQL {len(got):,}, keys equal {set(mine) == set(got)}; largest "
              f"damage difference {worst:.1e} ha; rows with a different flag or month count {flags}")
        over_windows = sum(v["drought_puso_ha"] > v["drought_terkena_ha"] + 1e-9 or v["flood_puso_ha"] > v["flood_terkena_ha"] + 1e-9
                           for v in mine.values())
        flagged = sorted((k[0], k[1], k[2]) for k, v in mine.items() if v["puso_gt_terkena_months"])
        print(f"Q10: windows with summed puso above summed terkena {over_windows} (must be 0); windows with a flagged month {flagged}")

        # summary rates, Java and province, non-provisional rows
        acc = defaultdict(lambda: defaultdict(float))
        for (code, s, cy), v in mine.items():
            if v["provisional"]:
                continue
            for key in ((s, "Java"), (s, code[:2])):
                a = acc[key]
                a["n"] += 1
                a["losses"] += v["loss_event"]
                a["payouts"] += v["paid"]
                a["hits"] += v["paid"] and v["loss_event"]
                a["false_alarms"] += v["paid"] and not v["loss_event"]
                a["pay_loss"] += v["payout_ha_eq"] * v["loss_event"]
                a["pay_all"] += v["payout_ha_eq"]
                a["dmg_paid"] += v["drought_terkena_ha"] * v["paid"]
                a["dmg_all"] += v["drought_terkena_ha"]
        div = lambda a, b: a / b if b else None
        worst = 0.0
        diff_counts = 0
        rows = c.execute("""SELECT season, province_code, n, losses, payouts, hits, false_alarms, p_paid_given_loss,
                                   p_noloss_given_paid, p_paid_given_noloss, payout_share_to_loss, damage_share_paid,
                                   max_p_paid_given_loss FROM out.basis_risk_summary""").fetchall()
        for s, prov, n, lo, pa, h, fa, *rates in rows:
            a = acc[(s, prov)]
            diff_counts += (n, lo, pa, h, fa) != (a["n"], a["losses"], a["payouts"], a["hits"], a["false_alarms"])
            want = [div(a["hits"], a["losses"]), div(a["false_alarms"], a["payouts"]),
                    div(a["false_alarms"], a["n"] - a["losses"]), div(a["pay_loss"], a["pay_all"]),
                    div(a["dmg_paid"], a["dmg_all"]),
                    None if not a["losses"] else min(a["payouts"] / a["losses"], 1.0)]
            for x, y in zip(rates, want):
                if (x is None) != (y is None):
                    worst = float("inf")
                elif x is not None:
                    worst = max(worst, abs(float(x) - y))
        print(f"out.basis_risk_summary: Python {len(acc)} groups, SQL {len(rows)}; groups with different counts "
              f"{diff_counts}; largest rate difference {worst:.1e}")
        j = acc[("MK1", "Java")]
        print(f"MK1 Java: n {int(j['n'])}, losses {int(j['losses'])}, payouts {int(j['payouts'])}, hits {int(j['hits'])}, "
              f"P(pay|loss) {j['hits'] / j['losses']:.3f}, P(no loss|pay) {j['false_alarms'] / j['payouts']:.3f}")


if __name__ == "__main__":
    main()
