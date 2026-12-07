"""Reading the gzipped JSONL file and quarantining bad lines (jobingest/source.py)."""

import gzip
import io
import json
from collections import Counter

from jobingest.source import iter_postings


def test_bad_lines_are_quarantined_with_their_line_number_and_reason(tmp_path):
    lines = [
        '{"id": "1", "title": "fine"}',
        '{"id": "2", "title": "truncated',
        "",
        '{"title": "no id"}',
        "[1, 2]",
        '{"id": "3", "title": "fine"}',
    ]
    path = tmp_path / "jobs.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    stats, quarantine = Counter(), io.StringIO()

    postings = list(iter_postings(path, stats, quarantine))

    assert [p["id"] for p in postings] == ["1", "3"]
    records = [json.loads(line) for line in quarantine.getvalue().splitlines()]
    assert [(r["line"], r["reason"]) for r in records] == [
        (2, "invalid json"),
        (4, "not an object with an id"),
        (5, "not an object with an id"),
    ]
    assert stats["read: quarantined"] == 3
    assert stats["read: lines"] == 5  # the blank line isn't counted
