"""The Meilisearch calls ingest needs, on top of the official client.

Every write in Meilisearch is an asynchronous task: a 202 only means "queued". Each task
here is waited on and its final status checked, so a failed batch stops the run instead of
disappearing silently.
"""

import json
import logging
import time
from collections import deque
from collections.abc import Iterable, Iterator

import meilisearch
from meilisearch.errors import MeilisearchError
from meilisearch.models.task import Task, TaskInfo

log = logging.getLogger(__name__)


class TaskFailed(RuntimeError):
    pass


def wait_until_healthy(client: meilisearch.Client, timeout_s: int) -> None:
    """`docker compose up -d` returns before the server accepts requests."""
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            if client.health().get("status") == "available":
                return
        except MeilisearchError:
            pass  # not up yet
        if time.monotonic() > deadline:
            raise TimeoutError(f"Meilisearch not available after {timeout_s}s; is `docker compose up -d` running?")
        time.sleep(1)


def wait_for(client: meilisearch.Client, info: TaskInfo, timeout_ms: int) -> Task:
    return client.wait_for_task(info.task_uid, timeout_in_ms=timeout_ms, interval_in_ms=200)


def check(task: Task) -> Task:
    if task.status != "succeeded":
        raise TaskFailed(f"task {task.uid} ({task.type}) ended {task.status}: {task.error}")
    return task


def ensure_index(client: meilisearch.Client, uid: str, primary_key: str, timeout_ms: int) -> None:
    """Create the index; on a re-run it already exists, which is fine."""
    task = wait_for(client, client.create_index(uid, {"primaryKey": primary_key}), timeout_ms)
    if task.status == "failed" and (task.error or {}).get("code") == "index_already_exists":
        log.info("index %r already exists", uid)
        return
    check(task)
    log.info("index %r created", uid)


def apply_settings(client: meilisearch.Client, uid: str, settings: dict, timeout_ms: int) -> None:
    """Must run before the first document: changing settings later re-indexes everything."""
    task = check(wait_for(client, client.index(uid).update_settings(settings), timeout_ms))
    log.info("settings applied in %s", task.duration)


def ndjson_batches(docs: Iterable[dict], max_bytes: int) -> Iterator[bytes]:
    """Group documents into NDJSON payloads of at most `max_bytes` (one oversized doc goes alone)."""
    lines: list[bytes] = []
    size = 0
    for doc in docs:
        line = json.dumps(doc, ensure_ascii=False).encode("utf-8") + b"\n"
        if lines and size + len(line) > max_bytes:
            yield b"".join(lines)
            lines, size = [], 0
        lines.append(line)
        size += len(line)
    if lines:
        yield b"".join(lines)


def upload(
    client: meilisearch.Client, uid: str, batches: Iterable[bytes], max_in_flight: int, timeout_ms: int
) -> int:
    """Send every batch, with at most `max_in_flight` tasks queued at once. Returns documents indexed.

    Two in flight keeps both sides busy: Meilisearch indexes one payload while the next is
    built and uploaded. Waiting on the oldest before sending more is the backpressure: the
    queue never holds more than two payloads, however fast the producer is. With so few
    queued, Meilisearch never merges them, so each payload is one write transaction.
    """
    index = client.index(uid)
    in_flight: deque[TaskInfo] = deque()
    indexed = 0

    def finish_oldest() -> None:
        nonlocal indexed
        task = check(wait_for(client, in_flight.popleft(), timeout_ms))
        indexed += (task.details or {}).get("indexedDocuments") or 0
        log.info("task %d succeeded in %s (%d documents so far)", task.uid, task.duration, indexed)

    for number, payload in enumerate(batches, start=1):
        if len(in_flight) >= max_in_flight:
            finish_oldest()
        info = index.add_documents_ndjson(payload, primary_key="id")
        log.info("batch %d: %.1f MB enqueued as task %d", number, len(payload) / 1e6, info.task_uid)
        in_flight.append(info)
    while in_flight:
        finish_oldest()
    return indexed
