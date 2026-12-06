import gzip, json, sys, re
from collections import Counter, defaultdict
import pycountry

path = sys.argv[1]

# US/CA subdivision lookup: name or code -> code
sub = {}
for cc in ("US", "CA"):
    for s in pycountry.subdivisions.get(country_code=cc):
        code = s.code.split("-")[1]
        sub[(cc, s.name.casefold())] = code
        sub[(cc, code.casefold())] = code
sub[("CA", "quebec")] = "QC"

def region_code(cc, region):
    if not region: return None
    return sub.get((cc, region.casefold().strip()))

city_region = defaultdict(Counter)
fallback3 = Counter(); fallback3_samples = Counter()
annual_2080 = 0; vals = []
with gzip.open(path, "rt", encoding="utf-8") as f:
    for line in f:
        d = json.loads(line)
        for l in d["locations"]:
            cc = l.get("country_code")
            if l.get("work_type") in ("on_site", "hybrid"):
                if l.get("city") and cc in ("US", "CA"):
                    city_region[(cc, l["city"].casefold())][region_code(cc, l.get("region")) or f"?{l.get('region')}"] += 1
                elif not l.get("city"):
                    parts = [p.strip() for p in (l.get("full_location") or "").split(",") if p.strip()]
                    if len(parts) >= 3:
                        first = parts[0].casefold()
                        if re.search(r"\b(county|parish|borough)\b", first):
                            fallback3["3+ parts, county"] += 1
                        elif first in ((l.get("region") or "").casefold(), (l.get("country") or "").casefold()):
                            fallback3["3+ parts, region/country"] += 1
                        else:
                            fallback3["3+ parts, recovered"] += 1
                            fallback3_samples[l["full_location"]] += 1
                    else:
                        fallback3[f"{len(parts)} parts"] += 1
        if d["salary_currency"] in ("USD", "CAD"):
            for v in (d["salary_min"], d["salary_max"]):
                if v is not None and 300 <= v < 20000:
                    vals.append(v)
                    h = v / 2080
                    if abs(h * 100 - round(h * 100)) < 1e-6:
                        annual_2080 += 1

print("salary bounds in [300,20000) USD/CAD:", len(vals), " exactly cents-rate x 2080:", annual_2080)

off_dominant = 0; total = 0; homonyms = []
for k, c in city_region.items():
    total += sum(c.values())
    dom, dn = c.most_common(1)[0]
    off_dominant += sum(c.values()) - dn
    real = [(r, n) for r, n in c.items() if not r.startswith("?") and n >= 3]
    if len(real) >= 2:
        homonyms.append((k, sorted(real, key=lambda x: -x[1])))
print("US/CA onsite city entries:", total, " outside the city's dominant region:", off_dominant)
print("unresolvable region values:", sum(n for c in city_region.values() for r, n in c.items() if r.startswith("?")))
print("cities with >=2 regions each having >=3 entries:", len(homonyms))
for k, v in sorted(homonyms, key=lambda x: -sum(n for _, n in x[1]))[:25]:
    print("  ", k, v)
print("\nfull_location fallback (3-part rule):", fallback3.most_common())
print("  recovered samples:", fallback3_samples.most_common(12))
