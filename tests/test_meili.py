"""Batching and the upload loop (jobingest/meili.py), with a fake client instead of a server."""

import json
from types import SimpleNamespace

import pytest

from jobingest import meili


def ids_per_batch(batches):
    return [[json.loads(line)["id"] for line in batch.splitlines()] for batch in batches]


def test_batches_hold_every_document_once_in_order_and_stay_under_the_limit():
    docs = [{"id": str(i), "text": "x" * 100} for i in range(50)]
    batches = list(meili.ndjson_batches(docs, max_bytes=1_000))
    assert all(len(batch) <= 1_000 for batch in batches)
    all_ids = [doc_id for batch in ids_per_batch(batches) for doc_id in batch]
    assert all_ids == [str(i) for i in range(50)]


def test_a_document_over_the_limit_goes_alone():
    docs = [{"id": "a"}, {"id": "big", "text": "x" * 5_000}, {"id": "b"}]
    assert ids_per_batch(meili.ndjson_batches(docs, max_bytes=1_000)) == [["a"], ["big"], ["b"]]


class FakeClient:
    """Stands in for meilisearch.Client and its index. A task finishes when it is waited on."""

    def __init__(self, failing_task=None):
        self.failing_task = failing_task
        self.sent = 0
        self.unfinished = {}  # task uid -> number of documents in it
        self.most_unfinished = 0

    def index(self, uid):
        return self

    def add_documents_ndjson(self, payload, primary_key):
        self.sent += 1
        self.unfinished[self.sent] = payload.count(b"\n")
        self.most_unfinished = max(self.most_unfinished, len(self.unfinished))
        return SimpleNamespace(task_uid=self.sent)

    def wait_for_task(self, task_uid, timeout_in_ms, interval_in_ms):
        documents = self.unfinished.pop(task_uid)
        status = "failed" if task_uid == self.failing_task else "succeeded"
        return SimpleNamespace(uid=task_uid, type="documentAdditionOrUpdate", status=status, error=None,
                               details={"indexedDocuments": documents}, duration="PT0.1S")


def test_upload_keeps_at_most_two_tasks_in_flight_and_counts_documents():
    client = FakeClient()
    batches = [b'{"id": "1"}\n{"id": "2"}\n'] * 5
    assert meili.upload(client, "jobs", batches, max_in_flight=2, timeout_ms=1_000) == 10
    assert client.most_unfinished == 2


def test_a_failed_task_stops_the_upload():
    client = FakeClient(failing_task=2)
    with pytest.raises(meili.TaskFailed):
        meili.upload(client, "jobs", [b'{"id": "1"}\n'] * 5, max_in_flight=2, timeout_ms=1_000)
    assert client.sent == 3  # task 2 is checked before batch 4 goes out; nothing after it is sent


def client_whose_index_creation_ends(status, code):
    task = SimpleNamespace(uid=1, type="indexCreation", status=status, error={"code": code})
    return SimpleNamespace(
        create_index=lambda uid, options: SimpleNamespace(task_uid=1),
        wait_for_task=lambda task_uid, timeout_in_ms, interval_in_ms: task,
    )


def test_an_index_that_already_exists_is_not_an_error():
    meili.ensure_index(client_whose_index_creation_ends("failed", "index_already_exists"), "jobs", "id", 1_000)


def test_any_other_index_creation_failure_stops_the_run():
    with pytest.raises(meili.TaskFailed):
        meili.ensure_index(client_whose_index_creation_ends("failed", "invalid_index_uid"), "jobs", "id", 1_000)
