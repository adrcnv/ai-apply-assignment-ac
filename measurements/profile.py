import gzip, json, sys, re, hashlib
from collections import Counter, defaultdict

path = sys.argv[1]
n = 0
bad = 0
null = Counter()
types = defaultdict(Counter)
wa = Counter(); hours = Counter(); cur = Counter(); isr = Counter()
wt = Counter(); nloc = Counter()
loc_null = Counter()
cc_vals = Counter()
conflict = Counter()
posted = []
sal_by_cur = defaultdict(list)
sal_shape = Counter()
keys = defaultdict(Counter)
ids = Counter()
extra_keys = Counter()
title_desc = defaultdict(list)
tz = Counter()

def norm(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    return " ".join(s.casefold().split())

with gzip.open(path, "rt", encoding="utf-8") as f:
    for line in f:
        if not line.strip():
            continue
        try:
            d = json.loads(line)
        except Exception:
            bad += 1
            continue
        n += 1
        for k in d:
            extra_keys[k] += 1
        for k in ["id","title","company_name","url","description","locations","is_remote","work_arrangement","hours","salary_min","salary_max","salary_currency","posted_at"]:
            v = d.get(k)
            types[k][type(v).__name__] += 1
            if v is None or v == "" or v == []:
                null[k] += 1
        ids[d.get("id")] += 1
        wa[d.get("work_arrangement")] += 1
        hours[d.get("hours")] += 1
        cur[d.get("salary_currency")] += 1
        isr[d.get("is_remote")] += 1
        locs = d.get("locations") or []
        nloc[min(len(locs), 6) if isinstance(locs, list) else 'notlist'] += 1
        wts = set()
        for l in locs if isinstance(locs, list) else []:
            if not isinstance(l, dict):
                loc_null['notdict'] += 1; continue
            for k in ["city","region","country","country_code","full_location","work_type"]:
                if not l.get(k):
                    loc_null[k] += 1
            wt[l.get("work_type")] += 1
            wts.add(l.get("work_type"))
            cc_vals[l.get("country_code")] += 1
        r = d.get("is_remote")
        conflict[(r, d.get("work_arrangement"), tuple(sorted(map(str, wts))))] += 1
        p = d.get("posted_at")
        posted.append(p)
        if isinstance(p, str):
            tz[p[19:] if len(p) > 19 else 'short'] += 1
        mn, mx, c = d.get("salary_min"), d.get("salary_max"), d.get("salary_currency")
        sal_shape[(mn is not None, mx is not None, c is not None)] += 1
        if mn is not None or mx is not None:
            sal_by_cur[c].append((mn, mx))
        t = norm(d.get("title")); de = norm(d.get("description"))
        keys["title+desc"][hashlib.sha1((t+"\x00"+de).encode()).hexdigest()] += 1
        keys["desc"][hashlib.sha1(de.encode()).hexdigest()] += 1
        keys["url"][d.get("url")] += 1
        keys["title+company"][(t, norm(d.get("company_name")))] += 1
        first = re.split(r"[.!?\n]", de, 1)[0]
        keys["title+firstsent"][hashlib.sha1((t+"\x00"+first).encode()).hexdigest()] += 1

print("lines ok", n, "bad", bad)
print("top-level keys", dict(extra_keys))
print("dup ids", sum(c-1 for c in ids.values() if c > 1))
print("\nnull/empty rates:")
for k, v in null.most_common():
    print(f"  {k:18} {v:6} {v/n:.1%}")
print("\ntypes:", {k: dict(v) for k, v in types.items() if len(v) > 1})
print("\nwork_arrangement", wa.most_common())
print("is_remote", isr.most_common())
print("hours", hours.most_common(20))
print("currency", cur.most_common(30))
print("\nlocations per posting", sorted(nloc.items(), key=lambda x: str(x[0])))
print("location null counts", loc_null.most_common())
print("work_type", wt.most_common())
print("country_code top", cc_vals.most_common(25))
print("country_code odd", [c for c in cc_vals if c and (len(c) != 2 or not c.isupper())][:30])
print("\nis_remote x work_arrangement x set(work_type) top 30:")
for k, v in conflict.most_common(30):
    print(f"  {v:6} {k}")
print("\nposted_at suffixes", tz.most_common(10))
ps = sorted(p for p in posted if isinstance(p, str))
print("posted_at min/max", ps[0], ps[-1])
print("posted >= 2026-08-15", sum(1 for p in ps if p >= "2026-08-15"))
print("posted months", Counter(p[:7] for p in ps).most_common(15))
print("\nsalary shape (min?,max?,cur?)", sal_shape.most_common())
for k, v in keys.items():
    c = Counter(v.values())
    dupes = sum(x-1 for x in v.values() if x > 1)
    hist = Counter('1' if x == 1 else '2-5' if x <= 5 else '6-20' if x <= 20 else '21+' for x in v.values())
    print(f"key {k:16} distinct {len(v):6} redundant {dupes:6} clusters {dict(hist)} max {max(v.values())}")
json.dump({k: v for k, v in sal_by_cur.items() if k}, open(path + ".sal.json", "w"))
