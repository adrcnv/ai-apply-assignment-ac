"""Throwaway: how does swap-indexes behave on this Meilisearch version?

Loads a full copy of the index under a scratch name, swaps it with a tiny index that has
different settings and a different primary key, and reports what moved and how long it took.
Then tries a swap with a missing index, and the `rename` option. Only scratch indexes are used.
"""
from pathlib import Path
import os
import re
import runpy
import sys
import time

PROJECT = str(Path(__file__).resolve().parent.parent)
os.environ.update(INDEX_UID="swap_big", QUARANTINE_PATH=str(Path(__file__).with_name("q.jsonl")))
sys.path.insert(0, PROJECT)

import meilisearch  # noqa: E402
from meilisearch.errors import MeilisearchApiError  # noqa: E402

c = meilisearch.Client("http://localhost:7700", "assignment")
SCRATCH = ("swap_big", "swap_small", "swap_missing", "swap_renamed")


def secs(d: str) -> float:
    m = re.fullmatch(r"PT(?:([\d.]+)M)?(?:([\d.]+)S)?", d)
    return 60 * float(m.group(1) or 0) + float(m.group(2) or 0)


def describe(uid: str) -> str:
    try:
        idx = c.get_index(uid)
    except MeilisearchApiError as e:
        return f"{uid:<13} -> {e.code}"
    s = idx.get_settings()
    return (f"{uid:<13} -> {idx.get_stats().number_of_documents:>6,} docs  primaryKey {idx.primary_key!r:<6} "
            f"searchable {s['searchableAttributes']}  distinct {s['distinctAttribute']!r}")


def swap(pairs: list[dict]) -> None:
    started = time.monotonic()
    try:
        info = c.http.post("swap-indexes", pairs)
    except MeilisearchApiError as e:
        print(f"  rejected at request time: {e.code}")
        return
    task = c.wait_for_task(info["taskUid"], interval_in_ms=20)
    wall = (time.monotonic() - started) * 1000
    took = f"task {secs(task.duration) * 1000:.0f} ms, wall {wall:.0f} ms" if task.duration else ""
    print(f"  task {task.status} {took} {(task.error or {}).get('code', '')}")


for uid in SCRATCH:
    try:
        c.wait_for_task(c.delete_index(uid).task_uid)
    except MeilisearchApiError:
        pass

# swap_big: a full load with the real settings. swap_small: 2 docs, defaults, primary key "pk".
sys.argv = ["ingest.py"]
sys.stdout = open(os.devnull, "w")
try:
    runpy.run_path(f"{PROJECT}/ingest.py", run_name="__main__")
except SystemExit:
    pass
sys.stdout = sys.__stdout__
c.wait_for_task(c.create_index("swap_small", {"primaryKey": "pk"}).task_uid)
c.wait_for_task(c.index("swap_small").add_documents([{"pk": 1, "title": "a"}, {"pk": 2, "title": "b"}]).task_uid)

print("before the swap")
print(" ", describe("swap_big"))
print(" ", describe("swap_small"))
print("\nswap [swap_big, swap_small]")
swap([{"indexes": ["swap_big", "swap_small"]}])
print(" ", describe("swap_big"))
print(" ", describe("swap_small"))

print("\nswap back (the rollback)")
swap([{"indexes": ["swap_big", "swap_small"]}])
print(" ", describe("swap_big"))

print("\nswap with an index that doesn't exist [swap_big, swap_missing]")
swap([{"indexes": ["swap_big", "swap_missing"]}])
print(" ", describe("swap_big"))

print("\nrename: true [swap_small, swap_renamed]")
swap([{"indexes": ["swap_small", "swap_renamed"], "rename": True}])
print(" ", describe("swap_small"))
print(" ", describe("swap_renamed"))

for uid in SCRATCH:
    try:
        c.wait_for_task(c.delete_index(uid).task_uid)
    except MeilisearchApiError:
        pass
print("\nscratch indexes deleted; left:", [i.uid for i in c.get_indexes()["results"]])
