"""Runtime configuration. Every value can be overridden with an environment variable."""

import os
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

MEILI_URL = os.environ.get("MEILI_URL", "http://localhost:7700")
MEILI_KEY = os.environ.get("MEILI_KEY", "assignment")
INDEX_UID = os.environ.get("INDEX_UID", "jobs")

DATA_PATH = Path(os.environ.get("DATA_PATH", ROOT / "data" / "jobs.jsonl.gz"))
QUARANTINE_PATH = Path(os.environ.get("QUARANTINE_PATH", ROOT / "quarantine.jsonl"))

# "Today" for this dataset is the export date, not the wall clock, so runs are reproducible.
REFERENCE_DATE = datetime.fromisoformat(os.environ.get("REFERENCE_DATE", "2026-08-14")).replace(tzinfo=UTC)

# Batches are sized by bytes, not document count: postings vary from 1 KB to 16 KB.
# Measured with these index settings, 5, 20 and 95 MB all take ~19 s (building documents
# is the bottleneck), while client memory grows to ~2x the batch. The hard ceiling is
# Meilisearch's payload limit: 100,000,000 bytes (decimal, not MiB).
BATCH_BYTES = int(os.environ.get("BATCH_BYTES", 20 * 1024 * 1024))
MAX_TASKS_IN_FLIGHT = 2

HEALTH_TIMEOUT_S = 60
TASK_TIMEOUT_MS = 10 * 60 * 1000
