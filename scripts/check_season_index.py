"""Recompute idx.season_index in plain Python and compare every row.

  python scripts/check_season_index.py

Reads only idx.season_dekad and idx.dekad_rain, then rebuilds normals, deficits, ranks and the equal-weight
index with dictionaries and loops (no window functions, no pandas), and compares all rows with the SQL table.
Ranks as the hypothetical-set percent_rank(x) WITHIN GROUP (ORDER BY ref) is defined in PostgreSQL: x is added
to the 30 reference values (crop years 1991-2020), rank - 1 = reference values strictly below x, divided by
(31 - 1) rows: so (reference values below x) / 30.
"""
from bisect import bisect_left
from collections import defaultdict

import psycopg

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
STAGES = ("vegetative", "reproductive", "ripening")
COLS = ("rain_mm", "normal_mm", "deficit_mm", "deficit_prank", "stage_mean_prank")


REF = range(1991, 2021)


def fixed_rank(values: dict) -> dict:
    """values: crop year -> deficit. Rank of each against the reference years only."""
    ref = sorted(v for cy, v in values.items() if cy in REF)
    return {cy: bisect_left(ref, v) / len(ref) for cy, v in values.items()}


def main() -> None:
    with psycopg.connect(**DSN) as c:
        rows = c.execute("""SELECT s.kabupaten_code, s.season, s.crop_year, s.stage, s.dekad_no, r.mm
                            FROM idx.season_dekad s JOIN idx.dekad_rain r ON r.kabupaten_code = s.kabupaten_code
                             AND r.dekad_start = s.dekad_start AND r.regime = 'all'
                            WHERE s.crop_year BETWEEN 1981 AND 2025""").fetchall()
        tot = defaultdict(lambda: [0.0, 0])
        for code, season, cy, stage, n, mm in rows:
            if cy in REF:
                tot[(code, season, n)][0] += mm
                tot[(code, season, n)][1] += 1
        normal = {k: s / m for k, (s, m) in tot.items()}

        acc = defaultdict(lambda: [0.0, 0.0, 0.0])
        for code, season, cy, stage, n, mm in rows:
            nm = normal[(code, season, n)]
            for st in (stage, "season"):
                a = acc[(code, season, cy, st)]
                a[0] += mm
                a[1] += nm
                a[2] += max(nm - mm, 0.0)

        groups = defaultdict(dict)
        for (code, season, cy, st), a in acc.items():
            groups[(code, season, st)][cy] = a[2]
        prank = {}
        for (code, season, st), vals in groups.items():
            for cy, p in fixed_rank(vals).items():
                prank[(code, season, cy, st)] = p

        mine = {}
        for (code, season, cy, st), a in acc.items():
            eq = (sum(prank[(code, season, cy, s)] for s in STAGES) / 3) if st == "season" else None
            mine[(code, season, cy, st)] = (a[0], a[1], a[2], prank[(code, season, cy, st)], eq)

        got = {r[:4]: r[4:] for r in c.execute(
            "SELECT kabupaten_code, season, crop_year, stage, " + ", ".join(COLS) + " FROM idx.season_index")}
        worst = dict.fromkeys(COLS, 0.0)
        missing = 0
        for k, v in mine.items():
            g = got.get(k)
            if g is None:
                missing += 1
                continue
            for name, a, b in zip(COLS, v, g):
                if a is None or b is None:
                    worst[name] = max(worst[name], 0.0 if a is b else float("inf"))
                else:
                    worst[name] = max(worst[name], abs(a - b))
        print(f"rows: Python {len(mine):,}, SQL {len(got):,}, missing in SQL {missing}, extra in SQL {len(set(got) - set(mine))}")
        print("largest differences:", {k: f"{v:.1e}" for k, v in worst.items()})


if __name__ == "__main__":
    main()
