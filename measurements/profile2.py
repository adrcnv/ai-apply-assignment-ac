import gzip, json, sys, re, hashlib, math
from collections import Counter, defaultdict

path = sys.argv[1]
sal = json.load(open(path + ".sal.json"))

def bucket(x):
    if x is None: return None
    if x <= 0: return "<=0"
    return f"1e{int(math.floor(math.log10(x)))}"

print("=== salary magnitude buckets by currency (max bound; min bound)")
for c, rows in sorted(sal.items(), key=lambda kv: -len(kv[1])):
    mx = Counter(bucket(r[1]) for r in rows if r[1] is not None)
    mn = Counter(bucket(r[0]) for r in rows if r[0] is not None)
    print(c, len(rows), "max:", sorted(mx.items()), "min:", sorted(mn.items()))
# finer USD histogram of max
usd = [r[1] if r[1] is not None else r[0] for r in sal["USD"]]
edges = [0, 1, 10, 20, 50, 100, 200, 300, 500, 1000, 2000, 5000, 10000, 15000, 20000, 30000, 50000, 100000, 300000, 1e6, 1e9]
h = Counter()
for v in usd:
    for i in range(len(edges) - 1):
        if edges[i] <= v < edges[i+1]:
            h[(edges[i], edges[i+1])] += 1; break
print("USD max-bound histogram:")
for k in sorted(h): print(f"  [{k[0]:>9}, {k[1]:>9})  {h[k]}")
print("min > max:", sum(1 for c, rows in sal.items() for r in rows if r[0] is not None and r[1] is not None and r[0] > r[1]))
print("min == max:", sum(1 for c, rows in sal.items() for r in rows if r[0] is not None and r[0] == r[1]))
print("ratio max/min > 3:", sum(1 for c, rows in sal.items() for r in rows if r[0] and r[1] and r[1] / r[0] > 3))
print("samples ratio>3:", [r for c, rows in sal.items() for r in rows if r[0] and r[1] and r[1] / r[0] > 3][:15])
print("non-USD/CAD raw:", {c: rows[:5] for c, rows in sal.items() if c not in ("USD", "CAD")})

def norm(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return " ".join(s.casefold().split())

clusters = defaultdict(list)
remote_locs = Counter()
remote_shapes = Counter()
city_null_samples = Counter()
fullloc_patterns = Counter()
html = 0
desc_len = []
remote_kw = re.compile(r"\b(remote|work from home|wfh|home[- ]?office|télétravail|teletrabajo|remoto)\b", re.I)
kw_hits = Counter()
with gzip.open(path, "rt", encoding="utf-8") as f:
    for line in f:
        d = json.loads(line)
        t = norm(d["title"]); de = norm(d["description"])
        k = hashlib.sha1((t + "\x00" + de).encode()).hexdigest()
        clusters[k].append(d)
        if re.search(r"<[a-z][^>]*>", d["description"] or ""): html += 1
        desc_len.append(len(d["description"] or ""))
        kw_hits[(d["work_arrangement"], bool(remote_kw.search(d["description"] or "")), bool(re.search(r"\bremote\b", d["title"] or "", re.I)))] += 1
        for l in d["locations"]:
            shape = tuple(int(bool(l.get(x))) for x in ["city", "region", "country", "country_code"])
            if l.get("work_type") == "remote":
                remote_shapes[shape] += 1
                remote_locs[(l.get("city"), l.get("region"), l.get("country_code"), l.get("full_location"))] += 1
            elif not l.get("city"):
                city_null_samples[(l.get("region"), l.get("country"), l.get("country_code"), l.get("full_location"), l.get("work_type"))] += 1
print("\nhtml-ish descriptions:", html, " desc len p50/p90/max:", sorted(desc_len)[len(desc_len)//2], sorted(desc_len)[int(len(desc_len)*.9)], max(desc_len))
print("\n(work_arrangement, desc mentions remote kw, title mentions remote):")
for k, v in sorted(kw_hits.items()): print("  ", v, k)
print("\nremote location shapes (city,region,country,cc):", remote_shapes.most_common())
print("remote location top values:")
for k, v in remote_locs.most_common(25): print("  ", v, k)
print("\nonsite/hybrid locations without city, top:")
for k, v in city_null_samples.most_common(25): print("  ", v, k)

print("\n=== clusters by title+desc: what varies inside")
vary = Counter()
for k, rows in clusters.items():
    if len(rows) < 2: continue
    for fld in ["company_name", "url", "locations", "salary_min", "salary_max", "salary_currency", "work_arrangement", "hours", "posted_at", "is_remote"]:
        vals = {json.dumps(r[fld], sort_keys=True) for r in rows}
        if len(vals) > 1: vary[fld] += 1
multi = sum(1 for r in clusters.values() if len(r) > 1)
print("multi clusters", multi, "fields varying:", vary.most_common())
big = sorted(clusters.values(), key=len, reverse=True)[:8]
for rows in big:
    r0 = rows[0]
    print(f"\n-- size {len(rows)} title={r0['title']!r} companies={Counter(r['company_name'] for r in rows).most_common(3)}")
    print("   distinct locs", len({json.dumps(r['locations'], sort_keys=True) for r in rows}),
          "sample", [l['full_location'] for r in rows[:4] for l in r['locations']][:6])
    print("   distinct salaries", len({(r['salary_min'], r['salary_max']) for r in rows}), "wa", Counter(r['work_arrangement'] for r in rows))
    print("   desc head:", r0['description'][:160].replace("\n", " "))
# Identical clusters: everything except id/url/posted_at equal
def variant(r):
    return json.dumps({k: r[k] for k in ["locations", "salary_min", "salary_max", "salary_currency", "work_arrangement", "hours", "is_remote", "company_name"]}, sort_keys=True)
exact = sum(len(rows) - len({variant(r) for r in rows}) for rows in clusters.values())
print("\nrecords redundant even including locations/salary/company:", exact)
