"""Build the drought index of the series in schema idx (decisions Q5 and Q6, methods.md; ledger L60-L80).

  python scripts/build_season_index.py              build if missing
  python scripts/build_season_index.py --replace    drop and rebuild (also drops out.payout, idx.contract and the basis-risk views)

Needs idx.season_dekad (scripts/build_crop_calendar.py) and idx.dekad_rain (scripts/build_index_inputs.py).

  idx.season_index   one row per insured unit, season (MH, MK1), crop year 1981-2025 and stage ('vegetative',
                     'reproductive', 'ripening', and 'season' for the whole season):
                       rain_mm         paddy-weighted rain of the stage (regime 'all')
                       normal_mm       sum of the stage's dekad normals; a dekad normal is the mean rain of that
                                       unit, season and dekad of the season (1-10) over crop years 1991-2020
                       deficit_mm      sum over the stage's dekads of greatest(normal - rain, 0): mm below normal
                       deficit_prank   rank of deficit_mm against the 30 reference crop years 1991-2020 of the same
                                       unit, season and stage: the hypothetical-set aggregate
                                       percent_rank(x) WITHIN GROUP (ORDER BY reference deficits), which equals
                                       (number of reference deficits below x) / 30. 0 = drier than none of them,
                                       1 = drier than all of them (reachable only outside 1991-2020)
                       stage_mean_prank  'season' rows only: the mean of the three stage deficit_prank values, the
                                       equal-weight index (Q5), rounded to 12 decimals so that equal means are equal
                                       doubles (ledger L166). NULL on stage rows.
                     Normal and ranks both use 1991-2020 only (Q6), so adding a crop year never changes the index
                     of earlier years (ledger L73).

Connection: localhost, postgres, pgpass.
"""
import argparse
import datetime as dt
import time

import psycopg
from psycopg import sql

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
FIRST_YEAR, LAST_YEAR = 1981, 2025
REF_FIRST, REF_LAST = 1991, 2020

# The index query for crop years {first}..{last}. scripts/check_contract.py runs it again with an earlier
# last year to show that earlier years do not move.
INDEX_SELECT = """
    WITH d AS (
        SELECT s.kabupaten_code, s.season, s.crop_year, s.stage, s.dekad_no, r.mm,
               avg(r.mm) FILTER (WHERE s.crop_year BETWEEN {ref_first} AND {ref_last})
                   OVER (PARTITION BY s.kabupaten_code, s.season, s.dekad_no) AS normal_mm
        FROM idx.season_dekad s
        JOIN idx.dekad_rain r
          ON r.kabupaten_code = s.kabupaten_code
         AND r.dekad_start = s.dekad_start
         AND r.regime = 'all'
        WHERE s.crop_year BETWEEN {first} AND {last}
    ),
    st AS (
        SELECT kabupaten_code, season, crop_year, stage,
               sum(mm) AS rain_mm, sum(normal_mm) AS normal_mm, sum(greatest(normal_mm - mm, 0)) AS deficit_mm
        FROM d
        GROUP BY kabupaten_code, season, crop_year, stage
        UNION ALL
        SELECT kabupaten_code, season, crop_year, 'season',
               sum(mm), sum(normal_mm), sum(greatest(normal_mm - mm, 0))
        FROM d
        GROUP BY kabupaten_code, season, crop_year
    ),
    ranked AS (
        -- pair every season with the 30 reference seasons of the same unit, season and stage,
        -- then rank its deficit among them
        SELECT a.kabupaten_code, a.season, a.crop_year, a.stage, a.rain_mm, a.normal_mm, a.deficit_mm,
               percent_rank(a.deficit_mm) WITHIN GROUP (ORDER BY f.deficit_mm) AS deficit_prank
        FROM st a
        JOIN st f
          ON f.kabupaten_code = a.kabupaten_code
         AND f.season = a.season
         AND f.stage = a.stage
         AND f.crop_year BETWEEN {ref_first} AND {ref_last}
        GROUP BY a.kabupaten_code, a.season, a.crop_year, a.stage, a.rain_mm, a.normal_mm, a.deficit_mm
    )
    SELECT ranked.*,
           -- rounded to 12 decimals: the mean of three float ranks k/30 can land one bit off the double nearest
           -- its exact value j/90, and that noise would decide payouts at the trigger and exit (ledger L166)
           CASE WHEN stage = 'season'
                THEN round((avg(deficit_prank) FILTER (WHERE stage <> 'season')
                                OVER (PARTITION BY kabupaten_code, season, crop_year))::numeric, 12)::double precision
           END AS stage_mean_prank
    FROM ranked
"""
KEYS = """
    ALTER TABLE idx.season_index ADD PRIMARY KEY (kabupaten_code, season, crop_year, stage);
    ALTER TABLE idx.season_index ADD FOREIGN KEY (kabupaten_code, season)
        REFERENCES idx.crop_calendar (kabupaten_code, season)
"""
COMMENT = ("Drought index (Q5, Q6): rain, 1991-2020 normal and deficit below normal (mm) per unit, season, crop year "
           "and stage ('season' = whole season); deficit_prank = hypothetical-set percent_rank of the deficit "
           "against crop years 1991-2020 of the same unit, season and stage; stage_mean_prank = equal-weight mean "
           "of the stage ranks (season rows).")


def index_select(last: int = LAST_YEAR) -> sql.Composed:
    """The index query for crop years FIRST_YEAR..last."""
    return sql.SQL(INDEX_SELECT).format(first=sql.Literal(FIRST_YEAR), last=sql.Literal(last),
                                        ref_first=sql.Literal(REF_FIRST), ref_last=sql.Literal(REF_LAST))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replace", action="store_true")
    args = ap.parse_args()
    with psycopg.connect(**DSN, autocommit=True) as c:
        if args.replace:
            c.execute("DROP TABLE IF EXISTS out.payout CASCADE")  # also drops the basis-risk views
            # the contract's thresholds come from this index: drop them too, or build_contract.py keeps stale ones
            c.execute("DROP TABLE IF EXISTS idx.contract")
            c.execute("DROP TABLE IF EXISTS idx.season_index")
        if not c.execute("SELECT to_regclass('idx.season_index')").fetchone()[0]:
            t = time.time()
            with c.transaction():                     # all or nothing: no half-built table for later runs to skip
                c.execute(sql.SQL("CREATE TABLE idx.season_index AS {}").format(index_select()))
                for stmt in [x for x in KEYS.split(";") if x.strip()]:
                    c.execute(stmt)
                c.execute(sql.SQL("COMMENT ON TABLE idx.season_index IS {}").format(
                    sql.Literal(f"{COMMENT} Built {dt.date.today()} by scripts/build_season_index.py.")))
                c.execute("ANALYZE idx.season_index")
            n = c.execute("SELECT count(*) FROM idx.season_index").fetchone()[0]
            print(f"idx.season_index: {n:,} rows in {time.time() - t:.1f} s", flush=True)

        print("== checks")
        for row in c.execute("""SELECT season, stage, count(*), count(DISTINCT kabupaten_code), min(crop_year), max(crop_year),
                                       round(avg(normal_mm)::numeric, 1), round(avg(deficit_mm)::numeric, 1),
                                       round(100.0 * avg((deficit_mm = 0)::int), 1)
                                FROM idx.season_index GROUP BY season, stage
                                ORDER BY season, array_position(ARRAY['vegetative','reproductive','ripening','season'], stage)"""):
            print(f"{row[0]:3s} {row[1]:12s}: rows {row[2]:,}, units {row[3]}, crop years {row[4]}-{row[5]}, "
                  f"mean normal {row[6]} mm, mean deficit {row[7]} mm, zero deficit {row[8]}%")
        bad = c.execute("""SELECT count(*) FROM (
                               SELECT kabupaten_code, season, crop_year,
                                      sum(deficit_mm) FILTER (WHERE stage <> 'season') - max(deficit_mm) FILTER (WHERE stage = 'season') AS d,
                                      sum(rain_mm) FILTER (WHERE stage <> 'season') - max(rain_mm) FILTER (WHERE stage = 'season') AS r
                               FROM idx.season_index GROUP BY 1, 2, 3) s
                           WHERE abs(d) > 1e-6 OR abs(r) > 1e-6""").fetchone()[0]
        nulls = c.execute("""SELECT count(*) FILTER (WHERE stage = 'season' AND stage_mean_prank IS NULL),
                                    count(*) FILTER (WHERE stage <> 'season' AND stage_mean_prank IS NOT NULL),
                                    min(deficit_prank), max(deficit_prank),
                                    max(deficit_prank) FILTER (WHERE crop_year BETWEEN %s AND %s)
                             FROM idx.season_index""", (REF_FIRST, REF_LAST)).fetchone()
        print(f"season rows whose stage sums differ from the season value: {bad}; season rows without the equal-weight "
              f"index: {nulls[0]}; stage rows with it: {nulls[1]}; deficit_prank range {nulls[2]} to {nulls[3]}, "
              f"within {REF_FIRST}-{REF_LAST} at most {nulls[4]:.4f} (29/30 = {29 / 30:.4f})")


if __name__ == "__main__":
    main()
