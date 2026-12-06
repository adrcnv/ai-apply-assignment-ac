"""Throwaway experiment: same documents, default (everything searchable) settings, separate index."""
from pathlib import Path
import os
import runpy
import sys

PROJECT = str(Path(__file__).resolve().parent.parent)
os.environ["INDEX_UID"] = "jobs_defaults"
os.environ["QUARANTINE_PATH"] = str(Path(__file__).with_name("q.jsonl"))
sys.path.insert(0, PROJECT)

import jobingest.schema as schema  # noqa: E402

schema.INDEX_SETTINGS = {
    "filterableAttributes": ["eligibility", "posted_at", "salary_eur_year_max"],
    "sortableAttributes": ["posted_at"],
    "distinctAttribute": "job_key",
}
sys.argv = ["ingest.py"]
try:
    runpy.run_path(f"{PROJECT}/ingest.py", run_name="__main__")
except SystemExit as e:
    print("exit", e.code)
