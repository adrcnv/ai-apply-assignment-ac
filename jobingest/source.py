"""Stream postings from the gzipped JSONL file without loading it into memory."""

import gzip
import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO


def iter_postings(path: Path, stats: Counter, quarantine: TextIO | None = None) -> Iterator[dict]:
    """Yield one posting dict per valid line.

    A line that isn't JSON, or has no id, is counted and written to `quarantine`
    with its line number and the reason. One bad line never stops the run.
    """
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            stats["read: lines"] += 1
            try:
                posting = json.loads(line)
            except json.JSONDecodeError:
                reason = "invalid json"
            else:
                if isinstance(posting, dict) and posting.get("id"):
                    yield posting
                    continue
                reason = "not an object with an id"

            stats["read: quarantined"] += 1
            if quarantine is not None:
                record = {"line": line_no, "reason": reason, "raw": line.rstrip("\n")}
                quarantine.write(json.dumps(record, ensure_ascii=False) + "\n")
