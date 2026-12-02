"""Build the payout function, the contract and the back-tested payouts (decision Q6, methods.md; ledger L70-L80).

  python scripts/build_contract.py              build what is missing
  python scripts/build_contract.py --replace    drop and rebuild the function and both tables (drops the basis-risk
                                                views: run scripts/build_basis_risk.py again)

Needs idx.season_index (scripts/build_season_index.py), idx.insured_unit, idx.season_dekad, idx.chirps_dekad.

  idx.data_status    one row per source (chirps_rnl, datanonkom_dpi): first_day, available_through (last day loaded)
                     and final_through (last day not expected to change; later days are provisional), with a note.
                     Created with today's values if missing and never overwritten: when CHC publishes again or
                     datanonkom settles a year, UPDATE the row by hand, then rebuild the views
                     (scripts/build_basis_risk.py, scripts/build_backtest.py) - they read it, nothing to recompute.

  idx.payout(index_value, trigger_value, exit_value)
                     the linear payout as a share of the sum insured: 0 at or below the trigger, 1 at or above
                     the exit, a straight line between. IMMUTABLE and STRICT (NULL in, NULL out).
  idx.contract       one row per insured unit and season (MH, MK1): the thresholds on the equal-weight index
                     (idx.season_index.stage_mean_prank) taken from the unit's own crop years 1991-2020:
                       trigger_value = percentile_cont(1 - 1/trigger_rp), trigger_rp = 5  (the 80th percentile)
                       exit_value    = percentile_cont(1 - 1/exit_rp),    exit_rp = 20    (the 95th percentile)
                     sum_insured_idr_per_ha stays NULL until a source is checked (ledger L79).
  out.payout         the back-test: one row per unit, season and crop year 1981-2025 with the index, the payout
                     share (payout_frac) and the paddy hectares it is worth (payout_ha_eq = payout_frac x paddy_ha
                     of idx.insured_unit). season_label: 'MH 2017/18' and 'MK1 2017/18' both belong to crop year
                     2017 (1 August 2017 to 31 July 2018): MH is planted in 2017, MK1 in 2018.
                     season_end: the last day of the season's last dekad (idx.chirps_dekad.dekad_end); a payout is
                     provisional when season_end is after idx.data_status.final_through of chirps_rnl (Q8).
                     Payouts are illustrative, not a priced insurance product.

Connection: localhost, postgres, pgpass.
"""
import argparse
import datetime as dt
import time

import psycopg
from psycopg import sql

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
REF_FIRST, REF_LAST = 1991, 2020
TRIGGER_RP, EXIT_RP = 5, 20

DATA_STATUS = """
    CREATE TABLE IF NOT EXISTS idx.data_status (
        source            text PRIMARY KEY,
        first_day         date NOT NULL,
        available_through date NOT NULL,
        final_through     date NOT NULL CHECK (final_through <= available_through),
        note              text
    );
    INSERT INTO idx.data_status VALUES
        ('chirps_rnl', DATE '1981-01-01', DATE '2026-09-30', DATE '2025-09-30',
         'CHIRPS v3 rnl daily in raw.chirps_rnl_daily. CHC re-released 2025-10-01..2026-09-30 (ledger L36-L37, L98): '
         'treat days after 2025-09-30 as provisional until a later release leaves them unchanged.'),
        ('datanonkom_dpi', DATE '2016-01-01', DATE '2026-11-30', DATE '2025-12-31',
         'datanonkom DPI (flood, drought) monthly damage, scraped 2026-11-30 (L17-L19). 0.00 also means not reported '
         'yet (L19): months of 2026 are provisional.')
    ON CONFLICT (source) DO NOTHING
"""
FUNCTION = """
    CREATE OR REPLACE FUNCTION idx.payout(index_value double precision, trigger_value double precision,
                                          exit_value double precision)
    RETURNS double precision
    LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
    RETURN least(greatest((index_value - trigger_value) / (exit_value - trigger_value), 0), 1)
"""
CONTRACT = """
    CREATE TABLE idx.contract AS
    SELECT kabupaten_code, season,
           {ref_first} AS ref_first, {ref_last} AS ref_last,
           {trigger_rp} AS trigger_rp, {exit_rp} AS exit_rp,
           percentile_cont(1 - 1.0 / {trigger_rp}) WITHIN GROUP (ORDER BY stage_mean_prank)
               FILTER (WHERE crop_year BETWEEN {ref_first} AND {ref_last}) AS trigger_value,
           percentile_cont(1 - 1.0 / {exit_rp}) WITHIN GROUP (ORDER BY stage_mean_prank)
               FILTER (WHERE crop_year BETWEEN {ref_first} AND {ref_last}) AS exit_value,
           NULL::numeric AS sum_insured_idr_per_ha
    FROM idx.season_index
    WHERE stage = 'season'
    GROUP BY kabupaten_code, season
"""
CONTRACT_KEYS = """
    ALTER TABLE idx.contract ADD PRIMARY KEY (kabupaten_code, season);
    ALTER TABLE idx.contract ADD FOREIGN KEY (kabupaten_code, season)
        REFERENCES idx.crop_calendar (kabupaten_code, season);
    ALTER TABLE idx.contract ADD CHECK (exit_value > trigger_value)
"""
PAYOUT = """
    CREATE TABLE out.payout AS
    SELECT i.kabupaten_code, i.season, i.crop_year,
           format('%s %s/%s', i.season, i.crop_year, right((i.crop_year + 1)::text, 2)) AS season_label,
           i.stage_mean_prank AS index_value,
           idx.payout(i.stage_mean_prank, k.trigger_value, k.exit_value) AS payout_frac,
           idx.payout(i.stage_mean_prank, k.trigger_value, k.exit_value) * u.paddy_ha::double precision AS payout_ha_eq,
           e.season_end
    FROM idx.season_index i
    JOIN idx.contract k USING (kabupaten_code, season)
    JOIN idx.insured_unit u ON u.code = i.kabupaten_code
    JOIN (SELECT s.kabupaten_code, s.season, s.crop_year, max(d.dekad_end) AS season_end
          FROM idx.season_dekad s
          JOIN idx.chirps_dekad d USING (dekad_start)
          GROUP BY s.kabupaten_code, s.season, s.crop_year) e USING (kabupaten_code, season, crop_year)
    WHERE i.stage = 'season'
"""
PAYOUT_KEYS = """
    ALTER TABLE out.payout ADD PRIMARY KEY (kabupaten_code, season, crop_year);
    ALTER TABLE out.payout ADD FOREIGN KEY (kabupaten_code, season) REFERENCES idx.contract (kabupaten_code, season)
"""
COMMENTS = {
    "idx.contract": ("Contract (Q6): trigger and exit on the equal-weight index per unit and season, the "
                     "percentile_cont(1 - 1/return period) of crop years ref_first-ref_last; sum insured NULL "
                     "until sourced."),
    "out.payout": ("Back-tested payouts 1981-2025 (Q6): payout_frac = idx.payout(index, trigger, exit) as a share "
                   "of the sum insured, payout_ha_eq = payout_frac x paddy ha; season_end = last day of the season "
                   "(provisional when after idx.data_status.final_through of chirps_rnl). Illustrative, not a priced product."),
}


def run(c: psycopg.Connection, block: str) -> None:
    for stmt in [s for s in block.split(";") if s.strip()]:
        c.execute(stmt)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replace", action="store_true")
    args = ap.parse_args()
    with psycopg.connect(**DSN, autocommit=True) as c:
        c.execute("CREATE SCHEMA IF NOT EXISTS out")
        run(c, DATA_STATUS)
        if args.replace:
            c.execute("DROP TABLE IF EXISTS out.payout CASCADE")  # also drops the basis-risk views
            c.execute("DROP TABLE IF EXISTS idx.contract")
        c.execute(FUNCTION)
        c.execute("COMMENT ON FUNCTION idx.payout(double precision, double precision, double precision) IS "
                  "'Linear payout share: 0 at or below the trigger, 1 at or above the exit (Q6).'")
        built = []
        if not c.execute("SELECT to_regclass('idx.contract')").fetchone()[0]:
            c.execute("DROP TABLE IF EXISTS out.payout CASCADE")  # depends on the contract; also drops the basis-risk views
            c.execute(sql.SQL(CONTRACT).format(ref_first=sql.Literal(REF_FIRST), ref_last=sql.Literal(REF_LAST),
                                               trigger_rp=sql.Literal(TRIGGER_RP), exit_rp=sql.Literal(EXIT_RP)))
            run(c, CONTRACT_KEYS)
            built.append("idx.contract")
        if not c.execute("SELECT to_regclass('out.payout')").fetchone()[0]:
            t = time.time()
            c.execute(PAYOUT)
            run(c, PAYOUT_KEYS)
            built.append("out.payout")
            print(f"out.payout built in {time.time() - t:.2f} s", flush=True)
        for name in built:
            c.execute(sql.SQL("COMMENT ON TABLE {} IS {}").format(
                sql.Identifier(*name.split(".")),
                sql.Literal(f"{COMMENTS[name]} Built {dt.date.today()} by scripts/build_contract.py.")))
            c.execute(sql.SQL("ANALYZE {}").format(sql.Identifier(*name.split("."))))

        print("== checks")
        print("idx.payout(0.70, 0.75, 0.85), (0.80, 0.75, 0.85), (0.90, 0.75, 0.85), (NULL, 0.75, 0.85):",
              c.execute("SELECT idx.payout(0.70, 0.75, 0.85), idx.payout(0.80, 0.75, 0.85), "
                        "idx.payout(0.90, 0.75, 0.85), idx.payout(NULL, 0.75, 0.85)").fetchone())
        for row in c.execute("""SELECT season, count(*), round(min(trigger_value)::numeric, 3), round(max(trigger_value)::numeric, 3),
                                       round(min(exit_value)::numeric, 3), round(max(exit_value)::numeric, 3),
                                       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY exit_value - trigger_value)::numeric, 3),
                                       round(min(exit_value - trigger_value)::numeric, 3),
                                       count(*) FILTER (WHERE exit_value - trigger_value < 0.05)
                                FROM idx.contract GROUP BY season ORDER BY season"""):
            print(f"contract {row[0]}: {row[1]} units, trigger {row[2]}-{row[3]}, exit {row[4]}-{row[5]}, exit minus "
                  f"trigger median {row[6]}, min {row[7]}, under 0.05 in {row[8]} units")
        for row in c.execute("""
                WITH y AS (
                    SELECT season, crop_year, count(*) FILTER (WHERE payout_frac > 0) AS units,
                           count(*) FILTER (WHERE payout_frac >= 1) AS full_units,
                           sum(payout_ha_eq) AS ha_eq,
                           sum(payout_ha_eq) / (SELECT sum(paddy_ha) FROM idx.insured_unit)::double precision AS share
                    FROM out.payout GROUP BY season, crop_year)
                SELECT p.season, count(*), round(avg((p.payout_frac > 0)::int), 3),
                       round(avg((p.payout_frac > 0)::int) FILTER (WHERE p.crop_year BETWEEN 1991 AND 2020), 3),
                       round((sum(p.payout_ha_eq) / sum(u.paddy_ha))::numeric, 3),
                       (SELECT count(*) FROM y WHERE y.season = p.season AND y.units = 0),
                       (SELECT count(*) FROM y WHERE y.season = p.season AND y.units >= 50),
                       (SELECT format('%s (%s units, %s at 100%%, %s of the Java sum insured)', crop_year, units, full_units,
                                      round(share::numeric, 3))
                        FROM y WHERE y.season = p.season ORDER BY ha_eq DESC LIMIT 1)
                FROM out.payout p JOIN idx.insured_unit u ON u.code = p.kabupaten_code
                GROUP BY p.season ORDER BY p.season"""):
            print(f"payout {row[0]}: {row[1]:,} unit-seasons, frequency 1981-2025 {row[2]}, in 1991-2020 {row[3]}, "
                  f"Java pure premium {row[4]}; crop years with no unit paying {row[5]}, with >= 50 units {row[6]}; "
                  f"largest crop year {row[7]}")


if __name__ == "__main__":
    main()
