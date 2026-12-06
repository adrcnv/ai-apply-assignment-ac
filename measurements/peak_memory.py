"""Throwaway: wall time and peak memory of a full ingest, into a scratch index that is deleted after.

Was an inline command (it loaded into `jobs` on a wiped volume); this version leaves `jobs` alone. Unix only.
"""
import os
import resource
import runpy
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
os.environ.update(INDEX_UID="peak_memory", QUARANTINE_PATH=str(Path(__file__).with_name("q.jsonl")))
sys.path.insert(0, str(PROJECT))

import meilisearch  # noqa: E402

c = meilisearch.Client("http://localhost:7700", "assignment")
c.wait_for_task(c.delete_index("peak_memory").task_uid)
sys.argv = ["ingest.py"]
try:
    runpy.run_path(str(PROJECT / "ingest.py"), run_name="__main__")
except SystemExit as e:
    print("exit", e.code)
print(f"peak RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB")
c.wait_for_task(c.delete_index("peak_memory").task_uid)
