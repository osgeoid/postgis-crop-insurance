"""Build the basis-risk views: payouts set against reported damage (decision Q7, methods.md; ledger L81-L92).

  python scripts/build_basis_risk.py    (re)create both views; they hold no data, so this is always safe

Needs out.payout and idx.data_status (scripts/build_contract.py), idx.season_dekad, idx.insured_unit,
raw.datanonkom_damage.
Rebuilding out.payout or idx.season_index drops these views (CASCADE): run this script again afterwards.

  out.basis_risk          one row per insured unit, season and crop year whose damage window lies inside the
                          damage record (idx.data_status 'datanonkom_dpi': first_day to available_through, now
                          January 2016 to November 2026, ledger L18-L19):
                            damage_window   the season's months from idx.season_dekad plus 1 month of reporting
                                            lag, a daterange '[first month, last month + 2 months)'
                            provisional     true when the season ends after the rainfall's final_through or the
                                            window ends after the damage's final_through (idx.data_status; now
                                            2025-09-30 and 2025-12-31, L36, L98): crop year 2025 is the hold-out
                            drought_/flood_terkena_ha, _puso_ha   rice damage summed over the window's months
                                            (datanonkom topik 3: variabel 11 drought, 8 flood; klasifikasi 2
                                            terkena = affected, 3 puso = crop failure); 0.00 is read as zero
                            positive_months window months with any positive rice drought or flood value (0 = the
                                            unit reported no rice drought or flood in the window; a narrower
                                            test than L88's unit-years with no DPI report of any kind)
                            puso_gt_terkena_months  window months where rice puso exceeds terkena (drought or
                                            flood). Values are kept as published (Q10, L107-L112): puso behaves as a
                                            same-month subset of terkena, and the few exceptions look like timing
                                            (puso reported a month after its terkena). The build stops if any window's
                                            summed puso exceeds its summed terkena; if a refresh ever does that, cap
                                            with least(puso, terkena) per month and record it.
                            loss_event      drought terkena above 1% of the unit's MoA paddy_ha (the insured peril)
                            paid            payout_frac > 0
  out.basis_risk_summary  the 2x2 table and its rates per season, for Java and per province, over the rows that
                          are not provisional (MK1 crop years 2015-2024; MH 2016-2024 plus the 4 units whose MH
                          2015 window starts in 2016): hits, misses, false
                          alarms, quiet; p_paid_given_loss (the farmer's rate), p_noloss_given_paid,
                          p_paid_given_noloss; payout_share_to_loss (payout ha-equivalents in loss unit-seasons);
                          damage_share_paid (drought terkena in paid unit-seasons); max_p_paid_given_loss
                          (payouts / losses: the ceiling a contract paying this often can reach). Report n with
                          every rate; intervals come from a year-block bootstrap in the chapter (L84).

Connection: localhost, postgres, pgpass.
"""
import time

import psycopg

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")

BASIS_RISK = """
    CREATE VIEW out.basis_risk AS
    WITH damage_month AS (
        SELECT code::text AS kabupaten_code, make_date(year, month, 1) AS month_start,
               sum(ha) FILTER (WHERE variabel_id = 11 AND klasifikasi_id = 2) AS drought_terkena,
               sum(ha) FILTER (WHERE variabel_id = 11 AND klasifikasi_id = 3) AS drought_puso,
               sum(ha) FILTER (WHERE variabel_id = 8 AND klasifikasi_id = 2)  AS flood_terkena,
               sum(ha) FILTER (WHERE variabel_id = 8 AND klasifikasi_id = 3)  AS flood_puso
        FROM raw.datanonkom_damage
        WHERE topik = 3 AND variabel_id IN (8, 11) AND month BETWEEN 1 AND 12
        GROUP BY 1, 2
    ),
    season_window AS (
        SELECT kabupaten_code, season, crop_year,
               daterange(date_trunc('month', min(dekad_start)::timestamp)::date,
                         (date_trunc('month', max(dekad_start)::timestamp) + interval '2 months')::date) AS damage_window
        FROM idx.season_dekad
        GROUP BY kabupaten_code, season, crop_year
    )
    SELECT p.kabupaten_code, p.season, p.crop_year, p.season_label,
           w.damage_window,
           (p.season_end > rain.final_through OR upper(w.damage_window) - 1 > dpi.final_through) AS provisional,
           u.paddy_ha::double precision AS paddy_ha,
           p.index_value, p.payout_frac, p.payout_ha_eq,
           p.payout_frac > 0 AS paid,
           coalesce(sum(d.drought_terkena), 0)::double precision AS drought_terkena_ha,
           coalesce(sum(d.drought_puso), 0)::double precision    AS drought_puso_ha,
           coalesce(sum(d.flood_terkena), 0)::double precision   AS flood_terkena_ha,
           coalesce(sum(d.flood_puso), 0)::double precision      AS flood_puso_ha,
           count(*) FILTER (WHERE greatest(d.drought_terkena, d.drought_puso, d.flood_terkena, d.flood_puso) > 0)
               AS positive_months,
           count(*) FILTER (WHERE coalesce(d.drought_puso, 0) > coalesce(d.drought_terkena, 0)
                               OR coalesce(d.flood_puso, 0) > coalesce(d.flood_terkena, 0)) AS puso_gt_terkena_months,
           coalesce(sum(d.drought_terkena), 0) > 0.01 * u.paddy_ha AS loss_event
    FROM out.payout p
    JOIN idx.insured_unit u ON u.code = p.kabupaten_code
    JOIN season_window w USING (kabupaten_code, season, crop_year)
    CROSS JOIN (SELECT first_day, available_through, final_through FROM idx.data_status
                WHERE source = 'datanonkom_dpi') dpi
    CROSS JOIN (SELECT final_through FROM idx.data_status WHERE source = 'chirps_rnl') rain
    LEFT JOIN damage_month d
           ON d.kabupaten_code = p.kabupaten_code
          AND d.month_start <@ w.damage_window
    WHERE w.damage_window <@ daterange(dpi.first_day, dpi.available_through, '[]')
    GROUP BY p.kabupaten_code, p.season, p.crop_year, p.season_label, w.damage_window, u.paddy_ha,
             p.index_value, p.payout_frac, p.payout_ha_eq, p.season_end, rain.final_through, dpi.final_through
"""
SUMMARY = """
    CREATE VIEW out.basis_risk_summary AS
    SELECT b.season,
           CASE WHEN grouping(left(b.kabupaten_code, 2)) = 1 THEN 'Java' ELSE left(b.kabupaten_code, 2) END AS province_code,
           CASE WHEN grouping(left(b.kabupaten_code, 2)) = 1 THEN 'Java' ELSE min(pr.name) END AS province,
           min(b.crop_year) AS first_crop_year, max(b.crop_year) AS last_crop_year,
           count(*) AS n,
           count(*) FILTER (WHERE b.loss_event) AS losses,
           count(*) FILTER (WHERE b.paid) AS payouts,
           count(DISTINCT b.crop_year) FILTER (WHERE b.paid) AS payout_years,
           count(*) FILTER (WHERE b.paid AND b.loss_event)         AS hits,
           count(*) FILTER (WHERE NOT b.paid AND b.loss_event)     AS misses,
           count(*) FILTER (WHERE b.paid AND NOT b.loss_event)     AS false_alarms,
           count(*) FILTER (WHERE NOT b.paid AND NOT b.loss_event) AS quiet,
           avg(b.paid::int) FILTER (WHERE b.loss_event)            AS p_paid_given_loss,
           avg((NOT b.loss_event)::int) FILTER (WHERE b.paid)      AS p_noloss_given_paid,
           avg(b.paid::int) FILTER (WHERE NOT b.loss_event)        AS p_paid_given_noloss,
           -- coalesce: no loss (or no paid) rows means a share of 0, not NULL; the ceiling is NULL without losses
           -- (least() would skip the NULL and return 1); Chapter 11 SQL review
           coalesce(sum(b.payout_ha_eq) FILTER (WHERE b.loss_event), 0) / nullif(sum(b.payout_ha_eq), 0) AS payout_share_to_loss,
           coalesce(sum(b.drought_terkena_ha) FILTER (WHERE b.paid), 0) / nullif(sum(b.drought_terkena_ha), 0) AS damage_share_paid,
           CASE WHEN count(*) FILTER (WHERE b.loss_event) > 0
                THEN least(count(*) FILTER (WHERE b.paid)::double precision / count(*) FILTER (WHERE b.loss_event), 1)
           END AS max_p_paid_given_loss
    FROM out.basis_risk b
    LEFT JOIN ref.province pr ON pr.code = left(b.kabupaten_code, 2)
    WHERE NOT b.provisional
    GROUP BY GROUPING SETS ((b.season), (b.season, left(b.kabupaten_code, 2)))
"""
# Q10 listing: months where puso exceeds terkena, next to the month before. The filter sits outside the window
# function: a WHERE inside the CTE would make lag() see only the flagged months.
LISTING = """
    WITH pair AS (
        SELECT d.code::text AS code, d.variabel, d.year, d.month,
               max(d.ha) FILTER (WHERE d.klasifikasi_id = 2) AS terkena,
               max(d.ha) FILTER (WHERE d.klasifikasi_id = 3) AS puso
        FROM raw.datanonkom_damage d
        JOIN idx.insured_unit u ON u.code = d.code
        WHERE d.topik = 3 AND d.variabel_id IN (8, 11) AND d.month BETWEEN 1 AND 12
        GROUP BY d.code, d.variabel, d.year, d.month
    ),
    with_prev AS (
        SELECT pair.*, lag(terkena) OVER w AS terkena_month_before, lag(puso) OVER w AS puso_month_before
        FROM pair
        WINDOW w AS (PARTITION BY code, variabel ORDER BY year, month)
    )
    SELECT code, variabel, make_date(year, month, 1) AS month, terkena, puso, terkena_month_before, puso_month_before
    FROM with_prev
    WHERE puso > terkena
    ORDER BY code, year, month
"""
COMMENTS = [
    ("VIEW out.basis_risk",
     "Basis risk (Q7): payout per unit, season and crop year against datanonkom rice damage summed over the season "
     "months + 1 month; loss_event = drought terkena above 1% of paddy_ha; provisional = rain or damage after "
     "final_through in idx.data_status. "
     "Created by scripts/build_basis_risk.py."),
    ("VIEW out.basis_risk_summary",
     "Basis risk (Q7): 2x2 table and rates per season, Java and province, non-provisional rows only. "
     "Created by scripts/build_basis_risk.py."),
]


def main() -> None:
    with psycopg.connect(**DSN, autocommit=True) as c:
        t = time.time()
        c.execute("DROP VIEW IF EXISTS out.basis_risk_summary")
        c.execute("DROP VIEW IF EXISTS out.basis_risk")
        c.execute(BASIS_RISK)
        c.execute(SUMMARY)
        for obj, text in COMMENTS:
            c.execute(f"COMMENT ON {obj} IS '{text}'")
        print(f"views created in {time.time() - t:.2f} s")

        print("== checks")
        # Q10: puso is a subset of terkena at the window level; stop the build if a refresh breaks it
        bad = c.execute("""SELECT count(*) FROM out.basis_risk
                           WHERE drought_puso_ha > drought_terkena_ha OR flood_puso_ha > flood_terkena_ha""").fetchone()[0]
        flagged = c.execute("""SELECT kabupaten_code, season_label, puso_gt_terkena_months FROM out.basis_risk
                               WHERE puso_gt_terkena_months > 0 ORDER BY 1, 2""").fetchall()
        print(f"windows with summed puso above summed terkena: {bad} (must be 0); windows with a month of puso above "
              f"terkena: {flagged}")
        print("rice months with puso above terkena, insured units, with the month before:")
        for r in c.execute(LISTING):
            print("  ", r)
        if bad:
            raise SystemExit("puso exceeds terkena in a damage window: decide the Q10 fallback (least per month) first")
        for row in c.execute("""SELECT season, provisional, count(*), min(crop_year), max(crop_year),
                                       count(*) FILTER (WHERE loss_event), count(*) FILTER (WHERE paid),
                                       count(*) FILTER (WHERE positive_months = 0)
                                FROM out.basis_risk GROUP BY 1, 2 ORDER BY 1, 2"""):
            print(f"{row[0]:3s} provisional={row[1]!s:5s}: rows {row[2]}, crop years {row[3]}-{row[4]}, "
                  f"losses {row[5]}, payouts {row[6]}, silent windows {row[7]}")
        t = time.time()
        rows = c.execute("""SELECT season, province, n, losses, payouts, payout_years, hits, misses, false_alarms, quiet,
                                   p_paid_given_loss, p_noloss_given_paid, p_paid_given_noloss,
                                   payout_share_to_loss, damage_share_paid, max_p_paid_given_loss
                            FROM out.basis_risk_summary ORDER BY season, province_code <> 'Java', province_code""").fetchall()
        print(f"summary in {time.time() - t:.2f} s")
        f = lambda v: "-" if v is None else f"{v:.3f}"
        for r in rows:
            print(f"{r[0]:3s} {r[1]:22s} n {r[2]:3d}, losses {r[3]:3d}, payouts {r[4]:3d} in {r[5]} years; H {r[6]} M {r[7]} "
                  f"FA {r[8]} Q {r[9]}; P(pay|loss) {f(r[10])}, P(no loss|pay) {f(r[11])}, P(pay|no loss) {f(r[12])}, "
                  f"payout share to loss {f(r[13])}, damage share paid {f(r[14])}, ceiling {f(r[15])}")


if __name__ == "__main__":
    main()
