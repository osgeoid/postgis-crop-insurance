"""Build the crop calendar of the index in schema idx (decision Q4, methods.md; ledger L49-L58).

  python scripts/build_crop_calendar.py              build what is missing
  python scripts/build_crop_calendar.py --replace    drop and rebuild the three tables

Needs idx.insured_unit and idx.dekad_rain (scripts/build_index_inputs.py).

Positions are counted in dekads from 1 August of the crop year: k = 0 is 1-10 August, k = 3 is 1-10 September,
k = 15 is 1-10 January of the next year, k = 36 is 1-10 August of the next year. Crop year Y runs from
1 August Y to 31 July Y+1 and holds the MH planted in Y and the MK1 planted in Y+1. A crop year therefore
crosses the calendar year, which is why positions are not dekads of the calendar year.

  idx.crop_stage     stage, first and last dekad after transplanting: vegetative 1-4, reproductive 5-7,
                     ripening 8-10 (Yoshida's 60/30/30 days for a 120-day variety, ledger L56).
  idx.crop_calendar  one row per insured unit and season (MH, MK1), fixed across years, from 1991-2020:
                     MH: wet-season onset = first dekad from 1 September to 21 February starting 3 dekads of at
                         least 50 mm each (the BMKG rule, L55), per crop year; the unit's median (percentile_disc,
                         so always an observed dekad) + 2 dekads of nursery = MH transplanting.
                     MK1: dry-season onset = first dekad from 1 March to 21 November starting 3 dekads of less
                         than 50 mm each, per calendar year; the unit's median - 2 dekads = MK1 transplanting, but
                         not before the dekad after MH harvest (MH transplant + 10 dekads of growth + 1 free dekad).
                     Rain is the paddy-weighted rain of regime 'all'.
  idx.season_dekad   the calendar laid over the record: one row per unit, season, crop year and dekad of the
                     season (1-10), with its stage and dekad_start. Only seasons whose 10 dekads are all in
                     idx.chirps_dekad are kept. Join it to idx.dekad_rain on (kabupaten_code, dekad_start).

Connection: localhost, postgres, pgpass.
"""
import argparse
import datetime as dt
import time

import psycopg
from psycopg import sql

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")

# Dekad position k (from 1 August of the crop year) of a dekad_start d, and the crop year of d.
CROP_YEAR = "(extract(year FROM {d})::int - CASE WHEN extract(month FROM {d}) >= 8 THEN 0 ELSE 1 END)"
K_OF = ("((extract(year FROM {d})::int - {y}) * 36 + (extract(month FROM {d})::int - 8) * 3 "
        "+ (extract(day FROM {d})::int - 1) / 10)")

STEPS = {
    "idx.crop_stage": """
        CREATE TABLE idx.crop_stage (
            stage        text PRIMARY KEY,
            stage_no     smallint NOT NULL UNIQUE,
            first_dekad  smallint NOT NULL,
            last_dekad   smallint NOT NULL);
        INSERT INTO idx.crop_stage VALUES
            ('vegetative', 1, 1, 4),
            ('reproductive', 2, 5, 7),
            ('ripening', 3, 8, 10)""",

    "idx.crop_calendar": f"""
        CREATE TABLE idx.crop_calendar AS
        WITH r AS (
            SELECT kabupaten_code, dekad_start, mm,
                   lead(mm, 1) OVER w AS mm1,
                   lead(mm, 2) OVER w AS mm2
            FROM idx.dekad_rain
            WHERE regime = 'all'
              AND kabupaten_code IN (SELECT code FROM idx.insured_unit)
            WINDOW w AS (PARTITION BY kabupaten_code ORDER BY dekad_start)
        ),
        rk AS (
            SELECT r.*, {CROP_YEAR.format(d='dekad_start')} AS crop_year,
                   extract(year FROM dekad_start)::int AS cal_year,
                   (extract(month FROM dekad_start)::int - 1) * 3
                     + (extract(day FROM dekad_start)::int - 1) / 10 AS dk
            FROM r
        ),
        wet AS (                                   -- one row per unit and crop year 1991-2020
            SELECT kabupaten_code, crop_year,
                   min({K_OF.format(d='dekad_start', y='crop_year')}) FILTER (
                       WHERE mm >= 50 AND mm1 >= 50 AND mm2 >= 50
                         AND dekad_start >= make_date(crop_year, 9, 1)
                         AND dekad_start <  make_date(crop_year + 1, 3, 1)) AS onset_k
            FROM rk
            WHERE crop_year BETWEEN 1991 AND 2020
            GROUP BY kabupaten_code, crop_year
        ),
        dry AS (                                   -- one row per unit and calendar year 1991-2020
            SELECT kabupaten_code, cal_year,
                   min(dk) FILTER (WHERE mm < 50 AND mm1 < 50 AND mm2 < 50 AND dk BETWEEN 6 AND 32) AS onset_dk
            FROM rk
            WHERE cal_year BETWEEN 1991 AND 2020
            GROUP BY kabupaten_code, cal_year
        ),
        clim AS (
            SELECT w.kabupaten_code, w.wet_onset_k, w.wet_years, d.dry_onset_k, d.dry_years
            FROM (SELECT kabupaten_code,
                         percentile_disc(0.5) WITHIN GROUP (ORDER BY onset_k) AS wet_onset_k,
                         count(onset_k) AS wet_years
                  FROM wet GROUP BY kabupaten_code) w
            JOIN (SELECT kabupaten_code,
                         percentile_disc(0.5) WITHIN GROUP (ORDER BY onset_dk) + 15 AS dry_onset_k,
                         count(onset_dk) AS dry_years
                  FROM dry GROUP BY kabupaten_code) d USING (kabupaten_code)
        )
        SELECT kabupaten_code, 'MH'::text AS season,
               (wet_onset_k + 2)::smallint AS transplant_k,
               wet_onset_k::smallint AS onset_k, wet_years::smallint AS onset_years,
               false AS clamped
        FROM clim
        UNION ALL
        SELECT kabupaten_code, 'MK1',
               greatest(dry_onset_k - 2, wet_onset_k + 2 + 10 + 1)::smallint,
               dry_onset_k::smallint, dry_years::smallint,
               dry_onset_k - 2 < wet_onset_k + 2 + 10 + 1
        FROM clim;
        ALTER TABLE idx.crop_calendar ADD PRIMARY KEY (kabupaten_code, season);
        ALTER TABLE idx.crop_calendar ADD FOREIGN KEY (kabupaten_code) REFERENCES idx.insured_unit (code)""",

    "idx.season_dekad": """
        CREATE TABLE idx.season_dekad AS
        WITH s AS (
            SELECT c.kabupaten_code, c.season, y AS crop_year, n AS dekad_no, st.stage,
                   c.transplant_k + n - 1 AS k
            FROM idx.crop_calendar c
            CROSS JOIN generate_series(1980, 2026) AS y
            CROSS JOIN generate_series(1, 10) AS n
            JOIN idx.crop_stage st ON n BETWEEN st.first_dekad AND st.last_dekad
        ),
        d AS (
            SELECT s.*,
                   (make_date(crop_year, 8, 1) + make_interval(months => k / 3))::date + (k % 3) * 10 AS dekad_start
            FROM s
        )
        SELECT d.kabupaten_code, d.season, d.crop_year, d.dekad_no, d.stage, d.dekad_start
        FROM d
        WHERE (d.kabupaten_code, d.season, d.crop_year) IN (
            SELECT d2.kabupaten_code, d2.season, d2.crop_year
            FROM d d2 JOIN idx.chirps_dekad cd ON cd.dekad_start = d2.dekad_start
            GROUP BY 1, 2, 3
            HAVING count(*) = 10);
        ALTER TABLE idx.season_dekad ADD PRIMARY KEY (kabupaten_code, season, crop_year, dekad_no);
        CREATE INDEX ON idx.season_dekad (kabupaten_code, dekad_start)""",
}
COMMENTS = {
    "idx.crop_stage": "Rice growth stages in dekads after transplanting, 4/3/3 (Q4; Yoshida 1981, ledger L56).",
    "idx.crop_calendar": "Per-unit crop calendar fixed across years (Q4): transplant_k in dekads from 1 August of the "
                         "crop year; MH = median 1991-2020 BMKG wet onset (onset_k) + 2; MK1 = median 1991-2020 "
                         "dry-season onset (onset_k) - 2, not before MH transplant + 11 (clamped).",
    "idx.season_dekad": "idx.crop_calendar laid over the CHIRPS record: unit x season x crop year x dekad 1-10 with "
                        "stage and dekad_start; complete seasons only.",
}
MONTHS = "Aug Sep Oct Nov Dec Jan Feb Mar Apr May Jun Jul".split()


def label(k: int) -> str:
    """Dekad position from 1 August, as '11 Nov' (+1y when it falls in the next crop year)."""
    y, r = divmod(int(k), 36)
    return f"{(1, 11, 21)[r % 3]} {MONTHS[r // 3]}" + (f" +{y}y" if y else "")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replace", action="store_true")
    args = ap.parse_args()
    with psycopg.connect(**DSN, autocommit=True) as c:
        if args.replace:
            c.execute("DROP TABLE IF EXISTS idx.season_dekad, idx.crop_calendar, idx.crop_stage")
        for table, ddl in STEPS.items():
            if c.execute("SELECT to_regclass(%s)", [table]).fetchone()[0]:
                continue
            t = time.time()
            s, n = table.split(".")
            # one transaction per table: a failed step leaves no half-built table that later runs would skip
            with c.transaction():
                for stmt in [x for x in ddl.split(";") if x.strip()]:
                    c.execute(stmt)
                c.execute(sql.SQL("COMMENT ON TABLE {}.{} IS {}").format(
                    sql.Identifier(s), sql.Identifier(n),
                    sql.Literal(f"{COMMENTS[table]} Built {dt.date.today()} by scripts/build_crop_calendar.py.")))
                c.execute(sql.SQL("ANALYZE {}.{}").format(sql.Identifier(s), sql.Identifier(n)))
            rows = c.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            print(f"{table}: {rows:,} rows in {time.time() - t:.1f} s", flush=True)

        print("== checks")
        units = c.execute("SELECT count(DISTINCT kabupaten_code), count(*) FROM idx.crop_calendar").fetchone()
        print(f"units {units[0]}, unit-seasons {units[1]}")
        for season in ("MH", "MK1"):
            q = c.execute("""SELECT percentile_disc(ARRAY[0, 0.1, 0.5, 0.9, 1]) WITHIN GROUP (ORDER BY onset_k),
                                    percentile_disc(ARRAY[0, 0.1, 0.5, 0.9, 1]) WITHIN GROUP (ORDER BY transplant_k),
                                    min(onset_years), sum(30 - onset_years), count(*) FILTER (WHERE clamped)
                             FROM idx.crop_calendar WHERE season = %s""", [season]).fetchone()
            print(f"{season}: onset min/p10/p50/p90/max {' / '.join(label(k) for k in q[0])}; "
                  f"transplant {' / '.join(label(k) for k in q[1])}; "
                  f"years with an onset per unit >= {q[2]} of 30 (unit-years without: {q[3]}); clamped units {q[4]}")
        gap = c.execute("""SELECT min(k1.transplant_k - (mh.transplant_k + 10)),
                                  percentile_disc(0.5) WITHIN GROUP (ORDER BY k1.transplant_k - (mh.transplant_k + 10)),
                                  max(k1.transplant_k - (mh.transplant_k + 10)),
                                  min(mh.transplant_k + 36 - (k1.transplant_k + 10))
                           FROM idx.crop_calendar mh JOIN idx.crop_calendar k1 USING (kabupaten_code)
                           WHERE mh.season = 'MH' AND k1.season = 'MK1'""").fetchone()
        print(f"free dekads between MH harvest and MK1 transplanting: min {gap[0]}, median {gap[1]}, max {gap[2]}; "
              f"between MK1 harvest and next MH transplanting: min {gap[3]}")
        bad = c.execute("""SELECT count(*) FROM (SELECT kabupaten_code, season, crop_year
                           FROM idx.season_dekad GROUP BY 1, 2, 3
                           HAVING count(*) <> 10 OR count(DISTINCT dekad_start) <> 10
                               OR max(dekad_start) - min(dekad_start) NOT BETWEEN 87 AND 93) s""").fetchone()[0]
        miss = c.execute("""SELECT count(*) FROM idx.season_dekad s WHERE NOT EXISTS (SELECT 1 FROM idx.dekad_rain r
                            WHERE r.kabupaten_code = s.kabupaten_code AND r.regime = 'all'
                              AND r.dekad_start = s.dekad_start)""").fetchone()[0]
        yrs = c.execute("""SELECT season, min(crop_year), max(crop_year), count(DISTINCT crop_year),
                                  count(DISTINCT (kabupaten_code, crop_year))
                           FROM idx.season_dekad GROUP BY season ORDER BY season""").fetchall()
        print(f"seasons with other than 10 consecutive dekads: {bad}; season dekads without dekad rain: {miss}")
        for s_, a, b, n, nu in yrs:
            print(f"{s_}: crop years {a}-{b} ({n} years), unit-seasons {nu:,}")


if __name__ == "__main__":
    main()
