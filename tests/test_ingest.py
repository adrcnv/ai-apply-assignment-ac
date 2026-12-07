"""The two passes in ingest.py, over a small file and without Meilisearch."""

import gzip
import json
from collections import Counter

import ingest
from jobingest import config

HOUSTON = {"city": "Houston", "region": "Texas", "country": "United States", "country_code": "US",
           "full_location": "Houston, Texas, United States", "work_type": "on_site"}
DALLAS = {"city": "Dallas", "region": "Texas", "country": "United States", "country_code": "US",
          "full_location": "Dallas, Texas, United States", "work_type": "on_site"}
POSTING = {"id": "1", "title": "Data Engineer", "company_name": "Acme", "url": "https://jobs.example/1",
           "description": "Build data pipelines.", "locations": [HOUSTON], "work_arrangement": "on-site",
           "hours": "FULL_TIME", "salary_min": None, "salary_max": None, "salary_currency": None,
           "posted_at": "2026-08-07T10:00:00Z"}


def test_each_document_is_sent_once_with_its_true_duplicates_merged(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "QUARANTINE_PATH", tmp_path / "quarantine.jsonl")
    postings = [
        POSTING,
        POSTING | {"id": "2", "url": "https://agency.example/9"},  # a true duplicate of posting 1
        POSTING | {"id": "3", "locations": [DALLAS]},  # the same job in another city
    ]
    path = tmp_path / "jobs.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.writelines(json.dumps(p) + "\n" for p in postings)

    merged, variants_per_job, _ = ingest.collect_merge_fields(path, Counter())
    docs = list(ingest.unique_documents(path, merged))

    assert [d["source_ids"] for d in docs] == [["1", "2"], ["3"]]
    assert docs[0]["urls"] == ["https://jobs.example/1", "https://agency.example/9"]
    assert len(variants_per_job) == 1  # two documents, one job
    assert merged == {}  # pass 2 removes each id as it sends it
