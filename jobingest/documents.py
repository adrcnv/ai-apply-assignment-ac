"""Raw posting -> index document, and the merge of true duplicates.

Two keys, both derived from content only, so re-running ingest produces the same ids:

  job_key  "the same job": hash of the normalized title and the full description.
  id       "one concrete variant of it": hash of job_key plus everything the matcher filters
           or displays as facts of the job (eligibility, salary, arrangement, hours).

Postings with the same id differ only in url, company name (agency vs employer) or date:
they are true duplicates and become one document. Postings with the same job_key but a
different id (same job in another city, at another salary) stay separate documents, and
the index's distinctAttribute returns one of them per job. Merging them instead would
invent combinations that no posting offered.
"""

import hashlib
import json
from collections import Counter
from datetime import datetime

from . import normalize as n

LIST_FIELDS = ("urls", "company_names", "source_ids", "locations")


def sha1_hex(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def build_document(posting: dict, reference_date: datetime, stats: Counter) -> dict:
    title = n.clean_display_text(posting.get("title"))
    description = posting.get("description") or ""
    company = n.clean_display_text(posting.get("company_name"))
    locations = [
        location_label(loc, posting)
        for loc in posting.get("locations") or []
        if isinstance(loc, dict) and loc.get("full_location")
    ]
    eligibility = n.eligibility_tokens(posting, stats)
    hours = n.normalize_hours(posting.get("hours"))
    salary_min, salary_max = n.salary_eur_per_year(
        posting.get("salary_min"),
        posting.get("salary_max"),
        posting.get("salary_currency"),
        full_time=hours == ["FULL_TIME"],
        stats=stats,
    )
    work_arrangement = n.normalize_work_type(posting.get("work_arrangement"))
    count_remote_signals(posting, stats)

    job_key = sha1_hex(n.text_for_hash(title) + "\n" + n.text_for_hash(description))
    # Without tokens (e.g. 'Wilson County, Tennessee' vs 'Harris County, Texas') postings
    # can't be told apart by eligibility, so their raw locations decide the variant.
    place = eligibility or sorted(locations)
    variant = json.dumps([place, salary_min, salary_max, work_arrangement, hours])

    return {
        "id": sha1_hex(job_key + "\n" + variant),
        "job_key": job_key,
        "eligibility": eligibility,
        "posted_at": n.parse_posted_at(posting.get("posted_at"), reference_date, stats),
        # Always present, null when unknown: the filter `IS NULL` doesn't match a missing key.
        "salary_eur_year_min": salary_min,
        "salary_eur_year_max": salary_max,
        "salary_source": {
            "min": posting.get("salary_min"),
            "max": posting.get("salary_max"),
            "currency": posting.get("salary_currency") or None,
        },
        "work_arrangement": work_arrangement,
        "hours": hours,
        "title": title,
        "company_names": [company] if company else [],
        "urls": [posting["url"]] if posting.get("url") else [],
        "source_ids": [str(posting["id"])],
        "locations": locations,
        "description": description,
    }


def location_label(location: dict, posting: dict) -> str:
    """'Houston, Texas, United States (hybrid)': a place with its own work type, for display.

    Matching never reads this (it uses the eligibility tokens), but a person reading the
    document should still see which place is onsite and which is remote.
    """
    work_type = n.location_work_type(location, posting)
    return f"{location['full_location']} ({work_type})" if work_type else location["full_location"]


def count_remote_signals(posting: dict, stats: Counter) -> None:
    """Measure how often the remote signals disagree. Nothing here changes the document."""
    locations = [loc for loc in posting.get("locations") or [] if isinstance(loc, dict)]
    work_types = {n.location_work_type(loc, posting) for loc in locations}
    has_remote_location = "remote" in work_types
    if locations and (posting.get("is_remote") == 1) != has_remote_location:
        stats["remote: is_remote disagrees with location work types"] += 1
    if work_types == {"onsite"} and n.mentions_remote(posting.get("description")):
        stats["remote: onsite, but description mentions remote"] += 1
    if has_remote_location and not n.mentions_remote(posting.get("description")):
        stats["remote: remote, but description never mentions it"] += 1


def merge_fields(doc: dict) -> dict:
    """What a document contributes when its id turns out to have duplicates."""
    return {field: list(doc[field]) for field in LIST_FIELDS} | {"posted_at": doc["posted_at"]}


def merge_into(merged: dict, doc: dict) -> None:
    """Fold a true duplicate into `merged`: union the lists, keep the latest posted_at.

    A repost means the job is still open, so the most recent date is the truthful one.
    """
    for field in LIST_FIELDS:
        for value in doc[field]:
            if value not in merged[field]:
                merged[field].append(value)
    dates = [d for d in (merged["posted_at"], doc["posted_at"]) if d is not None]
    merged["posted_at"] = max(dates) if dates else None
