"""Recompute the crop calendar outside SQL and compare it with idx.crop_calendar and idx.season_dekad.

  python scripts/check_crop_calendar.py

Plain Python loops over the dekad rain of each unit (no window functions, no percentile_disc): onsets per year,
the lower median, transplanting dekads, the clamp, and the dates of every season dekad of 5 crop years.
"""
import datetime as dt
from collections import defaultdict

import psycopg

DSN = dict(host="localhost", port=5432, user="postgres", dbname="crop_insurance")
STAGES = ["vegetative"] * 4 + ["reproductive"] * 3 + ["ripening"] * 3


def k_to_date(crop_year: int, k: int) -> dt.date:
    m = 8 + k // 3
    return dt.date(crop_year + (m - 1) // 12, (m - 1) % 12 + 1, 1 + 10 * (k % 3))


def lower_median(v: list) -> int:
    v = sorted(v)
    return v[(len(v) - 1) // 2]


def main() -> None:
    with psycopg.connect(**DSN) as c:
        rain = defaultdict(list)
        for code, d, mm in c.execute("""SELECT kabupaten_code, dekad_start, mm FROM idx.dekad_rain
                                        WHERE regime = 'all' AND kabupaten_code IN (SELECT code FROM idx.insured_unit)
                                        ORDER BY kabupaten_code, dekad_start"""):
            rain[code].append((d, mm))
        sqlcal = {(r[0], r[1]): r[2:] for r in c.execute(
            "SELECT kabupaten_code, season, transplant_k, onset_k, onset_years, clamped FROM idx.crop_calendar")}
        mine = {}
        for code, series in rain.items():
            wet, dry = {}, {}
            for i in range(len(series) - 2):
                d = series[i][0]
                three = [series[i + j][1] for j in range(3)]
                cy = d.year if d.month >= 8 else d.year - 1
                k = (d.year - cy) * 36 + (d.month - 8) * 3 + (d.day - 1) // 10
                if 1991 <= cy <= 2020 and 3 <= k <= 20 and cy not in wet and min(three) >= 50:
                    wet[cy] = k
                dk = (d.month - 1) * 3 + (d.day - 1) // 10
                if 1991 <= d.year <= 2020 and 6 <= dk <= 32 and d.year not in dry and max(three) < 50:
                    dry[d.year] = dk
            w = lower_median(list(wet.values()))
            dso = lower_median(list(dry.values())) + 15
            mh = w + 2
            mk1 = max(dso - 2, mh + 11)
            mine[(code, "MH")] = (mh, w, len(wet), False)
            mine[(code, "MK1")] = (mk1, dso, len(dry), dso - 2 < mh + 11)
        diff = [k for k in mine if tuple(mine[k]) != tuple(sqlcal.get(k, ()))]
        print(f"calendar rows: Python {len(mine)}, SQL {len(sqlcal)}, differing {len(diff)}", diff[:5])

        n = bad = 0
        for (code, season), (tk, *_rest) in mine.items():
            for cy in (1985, 1997, 2015, 2019, 2024):
                got = c.execute("""SELECT dekad_no, stage, dekad_start FROM idx.season_dekad
                                   WHERE kabupaten_code = %s AND season = %s AND crop_year = %s
                                   ORDER BY dekad_no""", [code, season, cy]).fetchall()
                want = [(i + 1, STAGES[i], k_to_date(cy, tk + i)) for i in range(10)]
                n += 1
                bad += got != want
        print(f"season dekads: {n} unit-season-years compared, {bad} differ")


if __name__ == "__main__":
    main()
