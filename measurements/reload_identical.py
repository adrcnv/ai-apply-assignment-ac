"""Throwaway: load identical documents twice into one index; does Meilisearch short-circuit the second load?

usage: reload_identical.py <lean|default>
"""
from pathlib import Path
import os
import runpy
import subprocess
import sys
from collections import Counter

PROJECT = str(Path(__file__).resolve().parent.parent)
mode = sys.argv[1]
uid = f"reload_{mode}"
os.environ.update(INDEX_UID=uid, QUARANTINE_PATH=str(Path(__file__).with_name("q.jsonl")))
sys.path.insert(0, PROJECT)

import meilisearch  # noqa: E402
import jobingest.schema as schema  # noqa: E402

client = meilisearch.Client("http://localhost:7700", "assignment")
client.wait_for_task(client.delete_index(uid).task_uid)
if mode == "default":
    schema.INDEX_SETTINGS = {
        "filterableAttributes": ["eligibility", "posted_at", "salary_eur_year_max"],
        "sortableAttributes": ["posted_at"],
        "distinctAttribute": "job_key",
    }


def index_dirs():
    out = subprocess.run(["docker", "compose", "exec", "-T", "meilisearch", "sh", "-c",
                          "du -sm /meili_data/data.ms/indexes/*"], cwd=PROJECT, capture_output=True, text=True).stdout
    return {line.split()[1]: int(line.split()[0]) for line in out.splitlines()}


UNITS = {"ns": 1e-9, "µs": 1e-6, "us": 1e-6, "ms": 1e-3, "s": 1.0, "m": 60.0}


def secs(d):
    """'PT1M2.5S' (batch durations) or '45.00µs' / '1.2ms' / '3.4s' (progress trace) -> seconds."""
    import re
    if d.startswith("PT"):
        m = re.fullmatch(r"PT(?:([\d.]+)M)?(?:([\d.]+)S)?", d)
        return 60 * float(m.group(1) or 0) + float(m.group(2) or 0)
    value, unit = re.fullmatch(r"([\d.]+)\s*([a-zµ]+)", d).groups()
    return float(value) * UNITS[unit]


def load(n, seen_batches):
    sys.argv = ["ingest.py"]
    sys.stdout = open(os.devnull, "w")
    try:
        runpy.run_path(f"{PROJECT}/ingest.py", run_name="__main__")
    except SystemExit:
        pass
    sys.stdout = sys.__stdout__
    batches = [b for b in client.http.get(f"batches?indexUids={uid}&limit=1000")["results"]
               if "documentAdditionOrUpdate" in b["stats"]["types"] and b["uid"] not in seen_batches]
    seen_batches.update(b["uid"] for b in batches)
    steps = Counter()
    for b in batches:
        for step, took in (b["stats"].get("progressTrace") or {}).items():
            steps[step] += secs(took)
    total = sum(secs(b["duration"]) for b in batches)
    print(f"{mode:<8} load {n}: indexing {total:6.1f}s over {len(batches)} batches")
    return steps


seen: set = {b['uid'] for b in client.http.get(f'batches?indexUids={uid}&limit=1000')['results']}
dirs_before = index_dirs()
first = load(1, seen)
dirs_after_1 = index_dirs()
second = load(2, seen)
dirs_after_2 = index_dirs()
new_dir = next(d for d in dirs_after_2 if d not in dirs_before)
print(f"{mode:<8} index on disk: after load 1 {dirs_after_1[new_dir]} MB, after load 2 {dirs_after_2[new_dir]} MB")
print(f"{mode:<8} slowest steps (load 1 -> load 2):")
for step, took in first.most_common(6):
    print(f"           {took:6.1f}s -> {second.get(step, 0):6.1f}s  {step}")
print(f"{mode:<8} where load 2 still spends time:")
for step, took in second.most_common(8):
    print(f"           {took:6.2f}s  {step}")
print(f"{mode:<8} documents: {client.index(uid).get_stats().number_of_documents}")
client.wait_for_task(client.delete_index(uid).task_uid)
