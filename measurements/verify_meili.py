"""Throwaway: check the index-setting assumptions against the running Meilisearch."""
import json
import meilisearch
from meilisearch.errors import MeilisearchApiError

c = meilisearch.Client("http://localhost:7700", "assignment")
UID = "verify_tmp"
try:
    c.wait_for_task(c.delete_index(UID).task_uid)
except MeilisearchApiError:
    pass

t = c.create_index(UID, {"primaryKey": "id"})
print("create:", c.wait_for_task(t.task_uid).status)
t = c.create_index(UID, {"primaryKey": "id"})
task = c.wait_for_task(t.task_uid)
print("create again:", task.status, task.error)

idx = c.index(UID)
settings = {
    "searchableAttributes": ["title"],
    "filterableAttributes": [
        {"attributePatterns": ["eligibility"],
         "features": {"facetSearch": False, "filter": {"equality": True, "comparison": False}}},
        {"attributePatterns": ["posted_at", "salary_eur_year_max"],
         "features": {"facetSearch": False, "filter": {"equality": True, "comparison": True}}},
    ],
    "distinctAttribute": "job_key",
    "typoTolerance": {"enabled": False},
    "proximityPrecision": "byAttribute",
    "prefixSearch": "disabled",
    "facetSearch": False,
}
task = c.wait_for_task(idx.update_settings(settings).task_uid)
print("settings:", task.status, task.error)
print(json.dumps({k: v for k, v in idx.get_settings().items() if k in settings}, indent=None))

docs = [
    {"id": "a1", "job_key": "k1", "eligibility": ["onsite:us:forest-park"], "posted_at": 100, "salary_eur_year_max": 50000, "title": "x"},
    {"id": "a2", "job_key": "k1", "eligibility": ["onsite:us:flower-mound"], "posted_at": 200, "salary_eur_year_max": 60000, "title": "x"},
    {"id": "b1", "job_key": "k2", "eligibility": ["remote:us"], "posted_at": 300, "salary_eur_year_max": None, "title": "y"},
    {"id": "c1", "job_key": "k3", "eligibility": ["remote:us"], "posted_at": 300, "title": "z"},  # key missing
]
ndjson = "\n".join(json.dumps(d) for d in docs).encode()
task = c.wait_for_task(idx.add_documents_ndjson(ndjson).task_uid)
print("add:", task.status, task.error)

def q(f):
    r = idx.search("", {"filter": f, "limit": 10})
    return sorted(h["id"] for h in r["hits"]), r.get("estimatedTotalHits")

print("two AutoZone cities ->", q('eligibility IN ["onsite:us:forest-park", "onsite:us:flower-mound"]'))
print("salary >= 55000 OR IS NULL ->", q("salary_eur_year_max >= 55000 OR salary_eur_year_max IS NULL"))
print("IS NULL only ->", q("salary_eur_year_max IS NULL"))
print("NOT EXISTS ->", q("salary_eur_year_max NOT EXISTS"))
print("posted_at >= 150 ->", q("posted_at >= 150"))
try:
    print("comparison on eligibility ->", q('eligibility > "a"'))
except MeilisearchApiError as e:
    print("comparison on eligibility rejected:", e.code)
c.wait_for_task(c.delete_index(UID).task_uid)
