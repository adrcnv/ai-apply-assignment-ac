"""Building a document, its two keys, and the merge of true duplicates (jobingest/documents.py)."""

from collections import Counter
from datetime import UTC, datetime

from jobingest.documents import build_document, merge_fields, merge_into

REFERENCE_DATE = datetime(2026, 8, 14, tzinfo=UTC)
HOUSTON = {"city": "Houston", "region": "Texas", "country": "United States", "country_code": "US",
           "full_location": "Houston, Texas, United States", "work_type": "on_site"}
DALLAS = {"city": "Dallas", "region": "Texas", "country": "United States", "country_code": "US",
          "full_location": "Dallas, Texas, United States", "work_type": "on_site"}


def posting(**changes):
    """A posting shaped like the real data. Keyword arguments replace fields."""
    base = {
        "id": "1",
        "title": "Data Engineer",
        "company_name": "Acme",
        "url": "https://jobs.example/1",
        "description": "<p>Build data pipelines.</p>",
        "locations": [HOUSTON],
        "is_remote": 0,
        "work_arrangement": "on-site",
        "hours": "FULL_TIME",
        "salary_min": 90_000.0,
        "salary_max": 120_000.0,
        "salary_currency": "USD",
        "posted_at": "2026-08-07T10:00:00Z",
    }
    return base | changes


def build(raw_posting):
    return build_document(raw_posting, REFERENCE_DATE, Counter())


def test_ids_are_content_hashes_so_a_rerun_gives_the_same_ids():
    assert build(posting())["id"] == build(posting())["id"]


def test_postings_that_differ_only_in_url_company_or_date_are_true_duplicates():
    original = build(posting())
    repost = build(posting(id="2", url="https://agency.example/9", company_name="Staffing Agency",
                           posted_at="2026-08-01T00:00:00Z"))
    assert original["id"] == repost["id"]


def test_the_same_job_in_another_city_is_another_variant_of_the_same_job():
    houston, dallas = build(posting()), build(posting(locations=[DALLAS]))
    assert houston["job_key"] == dallas["job_key"]
    assert houston["id"] != dallas["id"]


def test_the_same_job_at_another_salary_is_another_variant():
    assert build(posting())["id"] != build(posting(salary_max=130_000.0))["id"]


def test_formatting_differences_do_not_make_a_new_job():
    html = build(posting(description="<p>Build data pipelines.</p>"))
    plain = build(posting(description="Build   data pipelines."))
    assert html["job_key"] == plain["job_key"]


def test_postings_without_tokens_in_different_counties_stay_apart():
    # Real postings 31726240 and 31859636. Neither has a city, so neither gets a token. Without the
    # raw-location fallback in the variant key they would share an id and merge into one document.
    wilson = {"region": "Tennessee", "country": "United States", "country_code": "US",
              "full_location": "Wilson County, Tennessee, United States", "work_type": "on_site"}
    montgomery = {"region": "Texas", "country": "United States", "country_code": "US",
                  "full_location": "Montgomery County, Texas, United States", "work_type": "on_site"}
    a, b = build(posting(locations=[wilson])), build(posting(locations=[montgomery]))
    assert a["eligibility"] == b["eligibility"] == []
    assert a["id"] != b["id"]


def test_unknown_salary_is_an_explicit_null_not_a_missing_key():
    # The matcher's filter `salary_eur_year_max IS NULL` doesn't match a document without the key.
    doc = build(posting(salary_min=None, salary_max=None, salary_currency=None))
    assert "salary_eur_year_max" in doc
    assert doc["salary_eur_year_max"] is None


def test_display_locations_show_their_own_work_type():
    spain = {"country_code": "ES", "full_location": "Spain", "work_type": "remote"}
    doc = build(posting(locations=[HOUSTON, spain]))
    assert doc["locations"] == ["Houston, Texas, United States (onsite)", "Spain (remote)"]


def test_merge_unions_the_lists_and_keeps_the_latest_date():
    original = build(posting())
    repost = build(posting(id="2", url="https://agency.example/9", posted_at="2026-08-12T00:00:00Z"))
    merged = merge_fields(original)
    merge_into(merged, repost)
    merge_into(merged, repost)  # seeing the same duplicate again adds nothing
    assert merged["urls"] == ["https://jobs.example/1", "https://agency.example/9"]
    assert merged["source_ids"] == ["1", "2"]
    assert merged["company_names"] == ["Acme"]
    assert merged["posted_at"] == repost["posted_at"]


def test_merge_keeps_a_known_date_over_a_missing_one():
    original = build(posting())
    undated = build(posting(id="2", posted_at=None))
    merged = merge_fields(original)
    merge_into(merged, undated)
    assert merged["posted_at"] == original["posted_at"]
