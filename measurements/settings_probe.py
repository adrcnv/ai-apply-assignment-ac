"""Throwaway: what does each index setting cost at indexing time, and what would adding filters later cost?

Loads a copy of the index with the real settings, applies one change at a time, records how
long the settings task took, which indexing steps it ran, and how the index grew on disk,
then reverts it. The copy is deleted at the end; the real `jobs` index is never touched.
"""
from pathlib import Path
import os
import re
import runpy
import subprocess
import sys
from collections import Counter

PROJECT = str(Path(__file__).resolve().parent.parent)
UID = "settings_probe"
os.environ.update(INDEX_UID=UID, QUARANTINE_PATH=str(Path(__file__).with_name("q.jsonl")))
sys.path.insert(0, PROJECT)

import meilisearch  # noqa: E402
from meilisearch.errors import MeilisearchApiError  # noqa: E402
from jobingest.schema import INDEX_SETTINGS  # noqa: E402

c = meilisearch.Client("http://localhost:7700", "assignment")
UNITS = {"ns": 1e-9, "µs": 1e-6, "us": 1e-6, "ms": 1e-3, "s": 1.0, "m": 60.0}


def secs(d: str) -> float:
    if d.startswith("PT"):
        m = re.fullmatch(r"PT(?:([\d.]+)M)?(?:([\d.]+)S)?", d)
        return 60 * float(m.group(1) or 0) + float(m.group(2) or 0)
    value, unit = re.fullmatch(r"([\d.]+)\s*([a-zµ]+)", d).groups()
    return float(value) * UNITS[unit]


def index_dirs() -> dict[str, int]:
    out = subprocess.run(["docker", "compose", "exec", "-T", "meilisearch", "sh", "-c",
                          "du -sk /meili_data/data.ms/indexes/*"], cwd=PROJECT, capture_output=True, text=True).stdout
    return {line.split()[1]: int(line.split()[0]) for line in out.splitlines()}


def apply(settings: dict) -> tuple[float, list[tuple[str, float]]]:
    info = c.index(UID).update_settings(settings)
    task = c.wait_for_task(info.task_uid, timeout_in_ms=600_000, interval_in_ms=100)
    assert task.status == "succeeded", task.error
    raw = c.http.get(f"tasks/{info.task_uid}")
    batch = c.http.get(f"batches/{raw['batchUid']}")
    steps = Counter({k: secs(v) for k, v in (batch["stats"].get("progressTrace") or {}).items()})
    return secs(raw["duration"]), [(s, t) for s, t in steps.most_common(3) if t >= 0.05]


def facet_search(attribute: str) -> str:
    try:
        r = c.index(UID).facet_search(attribute, "spring")
        return f"ok: {[(h['value'], h['count']) for h in r['facetHits'][:3]]}"
    except MeilisearchApiError as e:
        return f"rejected: {e.code}"


try:
    c.wait_for_task(c.delete_index(UID).task_uid)
except MeilisearchApiError:
    pass
before = index_dirs()
sys.argv = ["ingest.py"]
sys.stdout = open(os.devnull, "w")
try:
    runpy.run_path(f"{PROJECT}/ingest.py", run_name="__main__")
except SystemExit:
    pass
sys.stdout = sys.__stdout__
probe_dir = next(d for d in index_dirs() if d not in before)
print(f"loaded {c.index(UID).get_stats().number_of_documents:,} documents; index on disk {index_dirs()[probe_dir] / 1024:.0f} MB")
original = c.index(UID).get_settings()

print("\nfacet search on eligibility, as configured:", facet_search("eligibility"))

EXPERIMENTS = [
    ("typoTolerance enabled: true",
     {"typoTolerance": {"enabled": True}},
     {"typoTolerance": {"enabled": False}}),
    ("typoTolerance disableOnAttributes: [title]",
     {"typoTolerance": {"disableOnAttributes": ["title"]}},
     {"typoTolerance": {"disableOnAttributes": []}}),
    ("global facetSearch: true (per-attribute stays false)",
     {"facetSearch": True},
     {"facetSearch": False}),
    ("facetSearch: true globally and on eligibility",
     {"facetSearch": True, "filterableAttributes": [
         {**INDEX_SETTINGS["filterableAttributes"][0], "features": {**INDEX_SETTINGS["filterableAttributes"][0]["features"], "facetSearch": True}},
         INDEX_SETTINGS["filterableAttributes"][1]]},
     {"facetSearch": False, "filterableAttributes": INDEX_SETTINGS["filterableAttributes"]}),
    ("add filterable: hours, work_arrangement (equality)",
     {"filterableAttributes": INDEX_SETTINGS["filterableAttributes"] + [
         {"attributePatterns": ["hours", "work_arrangement"],
          "features": {"facetSearch": False, "filter": {"equality": True, "comparison": False}}}]},
     {"filterableAttributes": INDEX_SETTINGS["filterableAttributes"]}),
]

for label, change, revert in EXPERIMENTS:
    size0 = index_dirs()[probe_dir]
    took, steps = apply(change)
    size1 = index_dirs()[probe_dir]
    print(f"\n{label}")
    print(f"  settings task {took * 1000:8.0f} ms   disk {size0 / 1024:6.0f} -> {size1 / 1024:6.0f} MB")
    for step, t in steps:
        print(f"    {t:6.2f}s  {step}")
    if "facetSearch" in change:
        print("  facet search on eligibility:", facet_search("eligibility"))
    if "hours" in str(change):
        r = c.index(UID).search("", {"filter": 'hours = "PART_TIME" AND work_arrangement = "remote"', "hitsPerPage": 0, "page": 1})
        print(f"  filter hours = PART_TIME AND work_arrangement = remote -> {r['totalHits']} jobs")
    took_back, _ = apply(revert)
    print(f"  revert        {took_back * 1000:8.0f} ms")

assert c.index(UID).get_settings() == original, "revert did not restore the settings"
print("\nsettings restored to the original; deleting the probe index")
c.wait_for_task(c.delete_index(UID).task_uid)
