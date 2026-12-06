"""Throwaway: how sensitive are salary outcomes to the hourly cutoff, and where do the rules assume US wages?"""
from pathlib import Path
import gzip, json, sys
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jobingest import config, normalize as n
from jobingest.fx import EUR_PER_UNIT

postings = []
with gzip.open(config.DATA_PATH, "rt", encoding="utf-8") as f:
    for line in f:
        p = json.loads(line)
        if p["salary_min"] is not None or p["salary_max"] is not None:
            postings.append(p)

def outcomes(cutoff):
    n.HOURLY_BELOW_EUR = cutoff
    out = []
    for p in postings:
        s = Counter()
        hours = n.normalize_hours(p["hours"])
        res = n.salary_eur_per_year(p["salary_min"], p["salary_max"], p["salary_currency"], hours == ["FULL_TIME"], s)
        out.append((res, "hourly" if s["salary: period inferred hourly"] else "yearly"))
    return out

base = outcomes(200)
print("cutoff (EUR)  inferred hourly  known  outcomes different from cutoff=200")
for cutoff in (25, 50, 100, 150, 200, 300, 500, 1000, 3000):
    o = outcomes(cutoff)
    print(f"{cutoff:>12}  {sum(k == 'hourly' for _, k in o):>15}  {sum(r[1] is not None for r, _ in o):>5}  "
          f"{sum(a[0] != b[0] for a, b in zip(o, base)):>5}")

print("\nwhat lives in the valley: upper bound between EUR 25 and 3,000 (before any rule)")
valley = Counter()
for p in postings:
    rate = EUR_PER_UNIT.get((p["salary_currency"] or "").upper())
    hi = p["salary_max"] if p["salary_max"] is not None else p["salary_min"]
    if rate and hi:
        eur = hi * rate
        for lo_, hi_ in ((25, 50), (50, 100), (100, 150), (150, 200), (200, 300), (300, 1000), (1000, 3000)):
            if lo_ <= eur < hi_:
                valley[(lo_, hi_)] += 1
for k in sorted(valley):
    print(f"   EUR {k[0]:>5}-{k[1]:<5} {valley[k]:>4}")

n.HOURLY_BELOW_EUR = 200
print("\nnon-USD/CAD postings under the current rules:")
for p in postings:
    if p["salary_currency"] not in ("USD", "CAD", None, ""):
        hours = n.normalize_hours(p["hours"])
        s = Counter()
        res = n.salary_eur_per_year(p["salary_min"], p["salary_max"], p["salary_currency"], hours == ["FULL_TIME"], s)
        rule = [k.split(": ")[1] for k in s if "->" in k or "swapped" in k]
        cc = {l.get("country_code") for l in p["locations"]}
        print(f"   {p['salary_currency']} {p['salary_min']}-{p['salary_max']} {hours} {cc} -> {res} {rule}")
