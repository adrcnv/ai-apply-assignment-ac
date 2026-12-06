"""Counters collected during ingest, printed as a summary at the end."""

from collections import Counter

# Shown even when zero: "nothing went wrong here" is a finding too.
ALWAYS_REPORTED = (
    "read: quarantined",
    "date: missing or unparseable",
    "date: after the reference date (kept)",
    "remote: is_remote disagrees with location work types",
)


def new_stats() -> Counter:
    return Counter({key: 0 for key in ALWAYS_REPORTED})


def variant_histogram(variants_per_job: Counter) -> dict[str, int]:
    """How many jobs (job_keys) have 1, 2-5, 6-20 or 21+ variant documents."""
    buckets = {"1": 0, "2-5": 0, "6-20": 0, "21+": 0}
    for size in variants_per_job.values():
        if size == 1:
            buckets["1"] += 1
        elif size <= 5:
            buckets["2-5"] += 1
        elif size <= 20:
            buckets["6-20"] += 1
        else:
            buckets["21+"] += 1
    return buckets


def print_summary(stats: Counter, variants_per_job: Counter, job_labels: dict[str, str]) -> None:
    """Counters are named 'group: what'; print them grouped, in a stable order."""
    print("\n=== ingest summary")
    group = None
    for key in sorted(stats):
        name, _, label = key.partition(": ")
        if name != group:
            group = name
            print(f"[{group}]")
        print(f"  {label:<62} {stats[key]:>8,}")

    print("[jobs]")
    print(f"  {'distinct jobs (job_key)':<62} {len(variants_per_job):>8,}")
    for bucket, count in variant_histogram(variants_per_job).items():
        print(f"  {'jobs with ' + bucket + ' variant document(s)':<62} {count:>8,}")
    print("  largest jobs by variant count:")
    for job_key, size in variants_per_job.most_common(5):
        print(f"    {size:>4}  {job_labels[job_key]}")
