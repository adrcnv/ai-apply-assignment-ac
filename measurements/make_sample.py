"""Build .vscode/debug-sample.jsonl.gz: a few dozen real postings that hit every branch."""
from pathlib import Path
import gzip, json, sys
from collections import Counter, defaultdict

PROJECT = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, PROJECT)
from jobingest import config
from jobingest.documents import build_document

rows = []
with gzip.open(config.DATA_PATH, "rt", encoding="utf-8") as f:
    for line in f:
        p = json.loads(line)
        s = Counter()
        rows.append((p, build_document(p, config.REFERENCE_DATE, s), s))

by_id = defaultdict(list)
for i, (p, d, s) in enumerate(rows):
    by_id[d["id"]].append(i)

picked: dict[str, list[int]] = {}

def pick(label, indexes):
    picked[label] = indexes
    print(f"{label:<55} {[rows[i][0]['id'] for i in indexes]}")

def first(pred, n=1):
    return [i for i, (p, d, s) in enumerate(rows) if pred(p, d, s)][:n]

raw = lambda p: sorted(l.get("full_location") or "" for l in p["locations"])
pick("true duplicate, identical raw locations",
     next(ix[:2] for ix in by_id.values() if len(ix) > 1 and raw(rows[ix[0]][0]) == raw(rows[ix[1]][0])))
pick("true duplicate, same tokens, different spelling",
     next(ix[:2] for ix in by_id.values() if len(ix) > 1 and rows[ix[0]][1]["eligibility"] and raw(rows[ix[0]][0]) != raw(rows[ix[1]][0])))
pick("AutoZone variants (distinctAttribute)",
     first(lambda p, d, s: p["title"].startswith("Retail Sales Associate") and p["company_name"] == "AutoZone", 4))
county = defaultdict(list)
for i, (p, d, s) in enumerate(rows):
    if not d["eligibility"] and any("County" in x for x in d["locations"]):
        county[d["job_key"]].append(i)
pick("same job, two counties, no token (kept apart)", next(ix[:2] for ix in county.values() if len({rows[i][1]["id"] for i in ix[:2]}) == 2))
pick("hourly salary", first(lambda p, d, s: s["salary: period inferred hourly"] and s["salary: known"]))
pick("full-time below minimum wage", first(lambda p, d, s: s["salary: full-time below minimum wage -> unknown"]))
pick("min > max swapped", first(lambda p, d, s: s["salary: min > max, swapped"]))
pick("one salary bound only", first(lambda p, d, s: s["salary: one bound only"] and s["salary: known"]))
pick("non-USD currency", first(lambda p, d, s: p["salary_currency"] in ("GBP", "EUR") and s["salary: known"]))
pick("remote posting", first(lambda p, d, s: d["eligibility"] == ["remote:us"]))
pick("remote without country -> remote:unknown", first(lambda p, d, s: "remote:unknown" in d["eligibility"]))
pick("several locations", first(lambda p, d, s: len(d["eligibility"]) >= 6))
pick("Springfield IL and Springfield MO",
     first(lambda p, d, s: "onsite:us:il:springfield" in d["eligibility"]) + first(lambda p, d, s: "onsite:us:mo:springfield" in d["eligibility"]))
pick("region field wrong (Houston, England)",
     first(lambda p, d, s: any(l.get("city") == "Houston" and l.get("region") == "England" for l in p["locations"])))
pick("city recovered from full_location", first(lambda p, d, s: any(not l.get("city") and (l.get("full_location") or "").startswith("Tallahassee") for l in p["locations"])))
pick("onsite with only a state (no token)", first(lambda p, d, s: s["location: posting with no eligibility token (unreachable)"] and not any("County" in x for x in d["locations"])))
pick("onsite, description mentions remote", first(lambda p, d, s: s["remote: onsite, but description mentions remote"]))

chosen = sorted({i for ix in picked.values() for i in ix} | set(range(40)))
out = f"{PROJECT}/.vscode/debug-sample.jsonl.gz"
with gzip.open(out, "wt", encoding="utf-8") as f:
    for n, i in enumerate(chosen):
        f.write(json.dumps(rows[i][0], ensure_ascii=False) + "\n")
        if n == 10:
            f.write('{"id": "broken-line", "title": "truncated JSON\n')   # -> quarantine: invalid json
        if n == 20:
            f.write('{"title": "posting without an id"}\n')             # -> quarantine: no id
print(f"\n{len(chosen)} postings + 2 bad lines -> {out}")
