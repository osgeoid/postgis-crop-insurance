"""Build the back-test summary: payouts by period, final and provisional years apart (decision Q8, methods.md;
ledger L94-L105).

  python scripts/build_backtest.py    (re)create the period table, both views and the bootstrap function

Needs out.payout and idx.data_status (scripts/build_contract.py). Rebuilding out.payout drops the views (CASCADE):
run this script again afterwards.

  idx.backtest_period    the periods the chapter reports, as int4multirange of crop years, with a role:
                           final record       every final crop year from 1981 (now 1981-2024): the headline
                           reference          1991-2020, where the thresholds were set: frequency is about 0.2 by
                                              construction, so this row checks the build, it is not evidence (L95)
                           out-of-reference   1981-1990 and 2021 onward, together and apart: the only test (L94)
                           provisional        crop years whose rain is not final yet (now 2025): never pooled (L98)
                         Open upper bounds ('[2021,)') let new final years join without editing the table.
  out.backtest_year      one row per season and crop year: units, units paid, frequency (share of units paid),
                         pure premium (paddy-weighted mean payout share = payout ha-eq / paddy ha) and provisional
                         (any season ending after idx.data_status.final_through of chirps_rnl).
  out.backtest_summary   one row per season and period: crop years, unit-seasons, mean frequency and pure premium,
                         crop years with no unit paid and with at least 50 units paid, the worst crop year, its
                         premium, and the share of all payout held by the worst 3 crop years. Final years only,
                         except in the provisional period.
  out.backtest_bootstrap(replicates, seed)
                         90% year-block bootstrap intervals of frequency and pure premium for every season and
                         period: crop years drawn with replacement (whole years, because payouts cluster across
                         Java in a year, L96). Same seed, same answer.

The back-test is as-if: today's contract and today's (2015 MoA) paddy applied to past weather (L104).
Connection: localhost, postgres, pgpass.
"""
import time

import psycopg

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")

PERIODS = """
    CREATE TABLE idx.backtest_period (
        period     text PRIMARY KEY,
        role       text NOT NULL CHECK (role IN ('final record', 'reference', 'out-of-reference', 'provisional')),
        years      int4multirange NOT NULL,
        sort_order int NOT NULL
    );
    INSERT INTO idx.backtest_period VALUES
        ('final record',     'final record',     '{[1981,)}',                1),
        ('reference',        'reference',        '{[1991,2020]}',            2),
        ('out-of-reference', 'out-of-reference', '{[1981,1990],[2021,)}',    3),
        ('before reference', 'out-of-reference', '{[1981,1990]}',            4),
        ('after reference',  'out-of-reference', '{[2021,)}',                5),
        ('provisional',      'provisional',      '{[1981,)}',                6)
"""
YEAR = """
    CREATE VIEW out.backtest_year AS
    SELECT p.season, p.crop_year,
           bool_or(p.season_end > rain.final_through) AS provisional,
           count(*) AS units,
           count(*) FILTER (WHERE p.payout_frac > 0) AS units_paid,
           avg((p.payout_frac > 0)::int)::double precision AS frequency,
           sum(p.payout_ha_eq) / sum(u.paddy_ha::double precision) AS pure_premium
    FROM out.payout p
    JOIN idx.insured_unit u ON u.code = p.kabupaten_code
    CROSS JOIN (SELECT final_through FROM idx.data_status WHERE source = 'chirps_rnl') rain
    GROUP BY p.season, p.crop_year
"""
SUMMARY = """
    CREATE VIEW out.backtest_summary AS
    SELECT y.season, b.period, b.role, b.sort_order,
           min(y.crop_year) AS first_crop_year, max(y.crop_year) AS last_crop_year,
           count(*) AS crop_years,
           sum(y.units)::bigint AS unit_seasons,
           avg(y.frequency) AS frequency,
           avg(y.pure_premium) AS pure_premium,
           count(*) FILTER (WHERE y.units_paid = 0) AS years_no_payout,
           count(*) FILTER (WHERE y.units_paid >= 50) AS years_50_units_paid,
           (array_agg(y.crop_year ORDER BY y.pure_premium DESC, y.crop_year))[1] AS worst_crop_year,
           max(y.pure_premium) AS worst_premium,
           (SELECT sum(t) FROM unnest((array_agg(y.pure_premium ORDER BY y.pure_premium DESC))[1:3]) AS t)
               / nullif(sum(y.pure_premium), 0) AS top3_share
    FROM out.backtest_year y
    JOIN idx.backtest_period b
      ON b.years @> y.crop_year
     AND y.provisional = (b.role = 'provisional')
    GROUP BY y.season, b.period, b.role, b.sort_order
"""
BOOTSTRAP = """
    CREATE FUNCTION out.backtest_bootstrap(replicates int DEFAULT 2000, seed double precision DEFAULT 0.20261201)
    RETURNS TABLE (season text, period text, crop_years bigint,
                   frequency_p05 double precision, frequency_p95 double precision,
                   premium_p05 double precision, premium_p95 double precision)
    LANGUAGE plpgsql VOLATILE AS $$
    #variable_conflict use_column
    BEGIN
        PERFORM setseed(seed);
        RETURN QUERY
        WITH yrs AS (
            SELECT y.season, b.period, array_agg(y.crop_year ORDER BY y.crop_year) AS ys
            FROM out.backtest_year y
            JOIN idx.backtest_period b ON b.years @> y.crop_year AND y.provisional = (b.role = 'provisional')
            GROUP BY y.season, b.period
        ),
        -- every draw in a fixed order, materialised before random() is called, so the same seed gives the same
        -- intervals whatever plan the planner picks (Chapter 10 SQL review, ledger L169)
        slots AS MATERIALIZED (
            SELECT yrs.season, yrs.period, r.rep, k.i, yrs.ys
            FROM yrs
            CROSS JOIN generate_series(1, replicates) AS r(rep)
            CROSS JOIN LATERAL generate_series(1, cardinality(yrs.ys)) AS k(i)
            ORDER BY yrs.season COLLATE "C", yrs.period COLLATE "C", r.rep, k.i
        ),
        draws AS (
            SELECT slots.season, slots.period, slots.rep, slots.ys[random(1, cardinality(slots.ys))] AS crop_year
            FROM slots
        ),
        rep AS (
            SELECT d.season, d.period, d.rep, avg(y.frequency) AS frequency, avg(y.pure_premium) AS premium
            FROM draws d
            JOIN out.backtest_year y ON y.season = d.season AND y.crop_year = d.crop_year
            GROUP BY d.season, d.period, d.rep
        )
        SELECT rep.season, rep.period, (SELECT cardinality(ys) FROM yrs
                                        WHERE yrs.season = rep.season AND yrs.period = rep.period)::bigint,
               percentile_cont(0.05) WITHIN GROUP (ORDER BY rep.frequency),
               percentile_cont(0.95) WITHIN GROUP (ORDER BY rep.frequency),
               percentile_cont(0.05) WITHIN GROUP (ORDER BY rep.premium),
               percentile_cont(0.95) WITHIN GROUP (ORDER BY rep.premium)
        FROM rep
        GROUP BY rep.season, rep.period;
    END
    $$
"""
COMMENTS = [
    "COMMENT ON TABLE idx.backtest_period IS 'Back-test periods (Q8) as int4multirange of crop years; role final "
    "record / reference / out-of-reference / provisional. Created by scripts/build_backtest.py.'",
    "COMMENT ON VIEW out.backtest_year IS 'Back-test per season and crop year (Q8): units paid, frequency, pure "
    "premium, provisional (rain after idx.data_status.final_through). Created by scripts/build_backtest.py.'",
    "COMMENT ON VIEW out.backtest_summary IS 'Back-test per season and period (Q8): frequency, pure premium, "
    "clustering and worst year; final years only except the provisional period. Created by scripts/build_backtest.py.'",
    "COMMENT ON FUNCTION out.backtest_bootstrap(int, double precision) IS '90% year-block bootstrap intervals of "
    "frequency and pure premium per season and period (Q8). Created by scripts/build_backtest.py.'",
]


def main() -> None:
    with psycopg.connect(**DSN, autocommit=True) as c:
        t = time.time()
        c.execute("DROP FUNCTION IF EXISTS out.backtest_bootstrap(int, double precision)")
        c.execute("DROP VIEW IF EXISTS out.backtest_summary")
        c.execute("DROP VIEW IF EXISTS out.backtest_year")
        c.execute("DROP TABLE IF EXISTS idx.backtest_period")
        for stmt in [s for s in PERIODS.split(";") if s.strip()]:
            c.execute(stmt)
        c.execute(YEAR)
        c.execute(SUMMARY)
        c.execute(BOOTSTRAP)
        for stmt in COMMENTS:
            c.execute(stmt)
        print(f"created in {time.time() - t:.2f} s")

        print("== checks")
        print("data status:", c.execute("SELECT source, first_day, available_through, final_through FROM idx.data_status "
                                        "ORDER BY source").fetchall())
        print("provisional crop years:", c.execute("SELECT season, crop_year, units FROM out.backtest_year WHERE provisional "
                                                   "ORDER BY 1, 2").fetchall())
        t = time.time()
        summary = c.execute("""SELECT season, period, first_crop_year, last_crop_year, crop_years, unit_seasons, frequency,
                                      pure_premium, years_no_payout, years_50_units_paid, worst_crop_year, worst_premium, top3_share
                               FROM out.backtest_summary ORDER BY season DESC, sort_order""").fetchall()
        boot = {(r[0], r[1]): r[2:] for r in c.execute("SELECT * FROM out.backtest_bootstrap()")}
        print(f"summary and bootstrap (2,000 replicates) in {time.time() - t:.2f} s")
        for s, per, y0, y1, ny, n, fr, pp, y_no, y50, wy, wp, t3 in summary:
            b = boot[(s, per)]
            print(f"{s:3s} {per:16s} {y0}-{y1} ({ny:2d} yrs, n {n:4d}): frequency {fr:.3f} ({b[1]:.3f}-{b[2]:.3f}), "
                  f"premium {pp:.3f} ({b[3]:.3f}-{b[4]:.3f}); no payout {y_no}, >= 50 units {y50}; worst {wy} {wp:.3f}; "
                  f"top 3 share {t3:.3f}")


if __name__ == "__main__":
    main()
