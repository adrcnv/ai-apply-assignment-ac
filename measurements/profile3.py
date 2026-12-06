import gzip, json, sys, re
from collections import Counter, defaultdict

path = sys.argv[1]
city_regions = defaultdict(set)
city_postings = Counter()
onsite_city_null_region = 0
onsite_city = 0
region_vals = Counter()
fallback = Counter()
fallback_samples = defaultdict(Counter)
sal_mid = []
cities_raw = Counter()
with gzip.open(path, "rt", encoding="utf-8") as f:
    for line in f:
        d = json.loads(line)
        for l in d["locations"]:
            if l.get("region"):
                region_vals[(l.get("country_code"), l["region"])] += 1
            if l.get("work_type") in ("on_site", "hybrid"):
                if l.get("city"):
                    onsite_city += 1
                    cities_raw[l["city"]] += 1
                    key = (l.get("country_code"), l["city"].casefold())
                    city_regions[key].add(l.get("region"))
                    city_postings[key] += 1
                    if not l.get("region"):
                        onsite_city_null_region += 1
                else:
                    fl = l.get("full_location") or ""
                    first = fl.split(",")[0].strip()
                    cf = first.casefold()
                    if not first:
                        kind = "empty"
                    elif cf == (l.get("country") or "").casefold() or cf == (l.get("country_code") or "").casefold():
                        kind = "is_country"
                    elif cf == (l.get("region") or "").casefold():
                        kind = "is_region"
                    elif re.search(r"\b(county|parish|borough|municipality)\b", cf):
                        kind = "county-like"
                    else:
                        kind = "other"
                    fallback[kind] += 1
                    fallback_samples[kind][fl] += 1
        mx = d["salary_max"] if d["salary_max"] is not None else d["salary_min"]
        if d["salary_currency"] in ("USD", "CAD") and mx is not None and 300 <= mx < 20000:
            sal_mid.append((d["salary_currency"], d["salary_min"], d["salary_max"], d["hours"], d["title"][:50]))

print("onsite/hybrid location entries with city:", onsite_city, " of which region null:", onsite_city_null_region)
amb = {k: v for k, v in city_regions.items() if len({r for r in v if r}) > 1}
print("(cc, city) keys:", len(city_regions), " ambiguous across regions:", len(amb),
      " location entries affected:", sum(city_postings[k] for k in amb))
for k in sorted(amb, key=lambda k: -city_postings[k])[:20]:
    print("  ", city_postings[k], k, sorted(r for r in amb[k] if r))
print("\nregion values: distinct", len(region_vals), " sample US:", [r for (c, r), _ in region_vals.most_common(60) if c == "US"][:15])
print("short/abbrev regions:", [(c, r, n) for (c, r), n in region_vals.items() if len(r) <= 3][:20])
print("\ncity-null onsite fallback kinds:", fallback.most_common())
for kind in ["other", "county-like"]:
    print(f"  {kind} samples:", fallback_samples[kind].most_common(15))
print("\ncity spellings sample (st/saint, nyc):", [(c, n) for c, n in cities_raw.items() if re.search(r"^(st\.?|saint|ft\.?|fort|new york|nyc|mt\.?)\b", c, re.I)][:25])
print("\nUSD/CAD salaries with bound in [300, 20000):", len(sal_mid))
for r in sorted(sal_mid, key=lambda r: r[2] or r[1])[::max(1, len(sal_mid)//40)]:
    print("  ", r)
