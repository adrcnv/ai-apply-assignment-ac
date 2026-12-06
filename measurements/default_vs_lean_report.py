"""Report for compare_defaults.py: indexing time and disk of `jobs` vs `jobs_defaults`, then delete the latter.

Run `python ingest.py` and `python measurements/compare_defaults.py` first. Was an inline command.
"""
import subprocess
from pathlib import Path

import meilisearch

PROJECT = Path(__file__).resolve().parent.parent
c = meilisearch.Client("http://localhost:7700", "assignment")


def secs(d):
    return float(d.removeprefix("PT").removesuffix("S"))


for uid in ("jobs", "jobs_defaults"):
    tasks = c.get_tasks({"indexUids": [uid], "types": ["documentAdditionOrUpdate"], "statuses": ["succeeded"], "limit": 14}).results
    print(uid, f"indexing {sum(secs(t.duration) for t in tasks):.1f}s over {len(tasks)} tasks (latest load)")
print(subprocess.run(["docker", "compose", "exec", "-T", "meilisearch", "sh", "-c", "du -sh /meili_data/data.ms/indexes/*"],
                     cwd=PROJECT, capture_output=True, text=True).stdout)
print("delete experiment index:", c.wait_for_task(c.delete_index("jobs_defaults").task_uid).status,
      [i.uid for i in c.get_indexes()["results"]])
