"""Throwaway: one ingest run with a given batch size and settings into a scratch index.

usage: batch_size.py <lean|default> <batch_bytes>
"""
from pathlib import Path
import os
import resource
import runpy
import sys
import time

PROJECT = str(Path(__file__).resolve().parent.parent)
mode, batch_bytes = sys.argv[1], sys.argv[2]
in_flight = int(sys.argv[3]) if len(sys.argv) > 3 else 2
uid = f"bs_{mode}_{batch_bytes}_{in_flight}"
os.environ.update(INDEX_UID=uid, BATCH_BYTES=batch_bytes,
                  QUARANTINE_PATH=str(Path(__file__).with_name("q.jsonl")))
sys.path.insert(0, PROJECT)

import meilisearch  # noqa: E402
import jobingest.schema as schema  # noqa: E402
import jobingest.config as config  # noqa: E402
config.MAX_TASKS_IN_FLIGHT = in_flight

client = meilisearch.Client("http://localhost:7700", "assignment")
client.wait_for_task(client.delete_index(uid).task_uid)
if mode == "default":
    schema.INDEX_SETTINGS = {
        "filterableAttributes": ["eligibility", "posted_at", "salary_eur_year_max"],
        "sortableAttributes": ["posted_at"],
        "distinctAttribute": "job_key",
    }

sys.argv = ["ingest.py"]
sys.stdout = open(os.devnull, "w")
started = time.monotonic()
try:
    runpy.run_path(f"{PROJECT}/ingest.py", run_name="__main__")
except SystemExit:
    pass
wall = time.monotonic() - started
sys.stdout = sys.__stdout__


def secs(d):
    return float(d.removeprefix("PT").removesuffix("S"))


tasks = client.get_tasks({"indexUids": [uid], "types": ["documentAdditionOrUpdate"], "limit": 1000}).results
assert all(t.status == "succeeded" for t in tasks), [t.error for t in tasks if t.status != "succeeded"]
batch_ids = {t.batch_uid for t in tasks} if hasattr(tasks[0], "batch_uid") else set()
batches = client.http.get(f"batches?indexUids={uid}&limit=1000")["results"]
doc_batches = [b for b in batches if "documentAdditionOrUpdate" in b["stats"]["types"]]
indexing = sum(secs(b["duration"]) for b in doc_batches)
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
print(f"in-flight {in_flight}  {mode:<8} {int(batch_bytes)/1e6:>5.0f} MB  http requests {len(tasks):>3}  meili batches {len(doc_batches):>3}  "
      f"indexing {indexing:6.1f}s  wall {wall:5.1f}s  client peak {peak:4.0f} MB")
client.wait_for_task(client.delete_index(uid).task_uid)
