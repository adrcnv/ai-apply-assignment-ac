"""Load the job postings into Meilisearch.

    docker compose up -d
    pip install -r requirements.txt
    python ingest.py

Pipeline (see SOLUTION.md):
  1. wait for Meilisearch, create the index, apply settings (before any document)
  2. pass 1: stream the file, build every document, remember merge fields per id
  3. pass 2: stream again, send each id once with its merged fields, in NDJSON batches
"""

import argparse
import logging
import sys
import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import meilisearch
from meilisearch.errors import MeilisearchError

from jobingest import config, meili
from jobingest.documents import build_document, merge_fields, merge_into
from jobingest.schema import INDEX_SETTINGS, PRIMARY_KEY
from jobingest.source import iter_postings
from jobingest.stats import new_stats, print_summary

log = logging.getLogger("ingest")


def collect_merge_fields(path: Path, stats: Counter) -> tuple[dict[str, dict], Counter, dict[str, str]]:
    """Pass 1. Returns merge fields per id, variant count per job_key, and a label per job_key.

    Only the small merge fields are kept, never the description, so memory grows with the
    number of postings, not with their size.
    """
    merged: dict[str, dict] = {}
    variants_per_job: Counter = Counter()
    job_labels: dict[str, str] = {}
    with open(config.QUARANTINE_PATH, "w", encoding="utf-8") as quarantine:
        for posting in iter_postings(path, stats, quarantine):
            stats["documents: postings read"] += 1
            doc = build_document(posting, config.REFERENCE_DATE, stats)
            if doc["id"] in merged:
                merge_into(merged[doc["id"]], doc)
                stats["documents: true duplicates collapsed"] += 1
            else:
                merged[doc["id"]] = merge_fields(doc)
                variants_per_job[doc["job_key"]] += 1
                job_labels.setdefault(doc["job_key"], f"{doc['title']} @ {', '.join(doc['company_names'])}")
    stats["documents: unique documents to send"] = len(merged)
    return merged, variants_per_job, job_labels


def unique_documents(path: Path, merged: dict[str, dict]) -> Iterator[dict]:
    """Pass 2. Rebuild each document and yield each id once, with its merged fields.

    `pop` both marks the id as sent (later duplicates find nothing and are skipped) and
    frees its entry. Pass 1 already counted everything, so this pass's counts are discarded.
    """
    already_counted = Counter()
    for posting in iter_postings(path, already_counted):
        doc = build_document(posting, config.REFERENCE_DATE, already_counted)
        fields = merged.pop(doc["id"], None)
        if fields is None:
            continue
        doc.update(fields)
        yield doc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jobs", type=Path, default=config.DATA_PATH, help="gzipped JSONL postings")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    client = meilisearch.Client(config.MEILI_URL, config.MEILI_KEY)
    stats = new_stats()
    started = time.monotonic()
    try:
        meili.wait_until_healthy(client, config.HEALTH_TIMEOUT_S)
        meili.ensure_index(client, config.INDEX_UID, PRIMARY_KEY, config.TASK_TIMEOUT_MS)
        meili.apply_settings(client, config.INDEX_UID, INDEX_SETTINGS, config.TASK_TIMEOUT_MS)

        log.info("pass 1: normalizing %s", args.jobs)
        merged, variants_per_job, job_labels = collect_merge_fields(args.jobs, stats)
        log.info("pass 1 done: %d postings -> %d documents", stats["documents: postings read"], len(merged))

        log.info("pass 2: uploading")
        batches = meili.ndjson_batches(unique_documents(args.jobs, merged), config.BATCH_BYTES)
        stats["documents: indexed by meilisearch"] = meili.upload(
            client, config.INDEX_UID, batches, config.MAX_TASKS_IN_FLIGHT, config.TASK_TIMEOUT_MS
        )
        in_index = client.index(config.INDEX_UID).get_stats().number_of_documents
    except (MeilisearchError, meili.TaskFailed, TimeoutError) as error:
        log.error("ingest failed: %s", error)
        return 1

    print_summary(stats, variants_per_job, job_labels)
    print(f"\nindex {config.INDEX_UID!r} holds {in_index:,} documents; took {time.monotonic() - started:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
