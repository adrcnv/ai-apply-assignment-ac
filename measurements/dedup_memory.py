"""Throwaway: how much memory does pass 1's in-memory dedup state hold? Was an inline command. Linux only."""
import gc
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobingest import config  # noqa: E402
from ingest import collect_merge_fields  # noqa: E402


def rss_mb():
    with open("/proc/self/statm") as f:
        return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6


config.QUARANTINE_PATH = Path(__file__).with_name("q.jsonl")
gc.collect(); before = rss_mb()
stats = Counter()
merged, variants, labels = collect_merge_fields(config.DATA_PATH, stats)
gc.collect(); after = rss_mb()
print(f"entries: merged {len(merged):,}  variants_per_job {len(variants):,}  job_labels {len(labels):,}")
print(f"RSS after pass 1 state: +{after - before:.0f} MB  -> {1000 * (after - before) / len(merged):.2f} KB per document")
print(f"linear estimate at 1,000,000 documents: ~{(after - before) * 1_000_000 / len(merged) / 1000:.1f} GB")
