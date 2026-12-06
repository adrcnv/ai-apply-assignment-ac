from pathlib import Path
import gzip, json, sys
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pycountry
from jobingest import config
from jobingest.documents import build_document
from jobingest.normalize import normalize_city, location_work_type

sub = {}
for cc in ("US", "CA"):
    for s in pycountry.subdivisions.get(country_code=cc):
        code = s.code.split("-")[1]
        sub[(cc, s.name.casefold())] = code
        sub[(cc, code.casefold())] = code
sub[("CA", "quebec")] = "QC"

# --- 1. homonyms: (cc, city) -> region -> companies / entries
entries = defaultdict(Counter)
companies = defaultdict(lambda: defaultdict(set))
# --- 2. ids with several postings
by_id = defaultdict(list)
# --- 3. low known salaries
low = Counter()
low_samples = []
with gzip.open(config.DATA_PATH, "rt", encoding="utf-8") as f:
    for line in f:
        p = json.loads(line)
        for loc in p["locations"]:
            if loc.get("city") and loc.get("country_code") in ("US", "CA") and location_work_type(loc, p) in ("onsite", "hybrid"):
                region = sub.get((loc["country_code"], (loc.get("region") or "").casefold()))
                if region:
                    key = (loc["country_code"], normalize_city(loc["city"]))
                    entries[key][region] += 1
                    companies[key][region].add(p["company_name"])
        d = build_document(p, config.REFERENCE_DATE, Counter())
        by_id[d["id"]].append((p, d))
        mx = d["salary_eur_year_max"]
        if mx is not None and mx < 13000:
            low[tuple(d["hours"])] += 1
            if len(low_samples) < 12 and d["hours"] == ["FULL_TIME"]:
                low_samples.append((p["salary_min"], p["salary_max"], p["salary_currency"], p["title"][:45]))

real_entries = noise_entries = 0
real_pairs = []
for key, regions in entries.items():
    dominant, _ = regions.most_common(1)[0]
    for region, n in regions.items():
        if region == dominant:
            continue
        if len(companies[key][region]) >= 2:
            real_entries += n
            real_pairs.append((n, key, region, len(companies[key][region])))
        else:
            noise_entries += n
print("1. off-dominant entries: real-place (>=2 companies)", real_entries, " single-company", noise_entries)
for row in sorted(real_pairs, reverse=True)[:15]:
    print("    ", row)

dup_groups = {k: v for k, v in by_id.items() if len(v) > 1}
extra = sum(len(v) - 1 for v in dup_groups.values())
kinds = Counter()
for rows in dup_groups.values():
    raw_locs = {json.dumps(sorted(l.get("full_location") or "" for l in p["locations"])) for p, _ in rows}
    companies_ = {p["company_name"] for p, _ in rows}
    empty = rows[0][1]["eligibility"] == []
    if len(raw_locs) == 1:
        kind = "same raw locations" + (", different company" if len(companies_) > 1 else "")
    elif empty:
        kind = "DIFFERENT raw locations, no eligibility token"
    else:
        kind = "different raw locations, same tokens"
    kinds[kind] += len(rows) - 1
print("\n2. postings merged into another:", extra)
for k, v in kinds.most_common():
    print("    ", v, k)
sample = [rows for rows in dup_groups.values() if rows[0][1]["eligibility"] == [] and len({json.dumps([l.get('full_location') for l in p['locations']]) for p, _ in rows}) > 1][:3]
for rows in sample:
    print("     e.g.", rows[0][0]["title"][:40], [[l.get("full_location") for l in p["locations"]] for p, _ in rows][:4])
sample = [rows for rows in dup_groups.values() if rows[0][1]["eligibility"] and len({json.dumps(sorted(l.get('full_location') or '' for l in p['locations'])) for p, _ in rows}) > 1][:3]
for rows in sample:
    print("     e.g.", rows[0][1]["eligibility"], [[l.get("full_location") for l in p["locations"]] for p, _ in rows][:3])

print("\n3. known salaries with max < EUR 13k, by hours:", sum(low.values()))
for k, v in low.most_common():
    print("    ", v, k)
print("   full-time samples:", low_samples)
