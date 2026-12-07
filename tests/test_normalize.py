"""The per-field rules in jobingest/normalize.py, one rule per test.

Expected values are worked out from the rule, by hand; the comments show the arithmetic.
"""

from collections import Counter
from datetime import UTC, datetime

import pytest

from jobingest import normalize as n
from jobingest.fx import EUR_PER_UNIT

USD = EUR_PER_UNIT["USD"]
REFERENCE_DATE = datetime(2026, 8, 14, tzinfo=UTC)


def salary(low, high, currency="USD", full_time=False):
    return n.salary_eur_per_year(low, high, currency, full_time=full_time, stats=Counter())


# --- salary ---------------------------------------------------------------------------


def test_amount_under_200_eur_is_hourly_and_annualized():
    # Real posting 31712204: 13.50-15 USD. 15 USD is under EUR 200, so both bounds are x 2080 hours.
    assert salary(13.5, 15) == (round(13.5 * USD * 2080), round(15 * USD * 2080))


def test_amount_over_200_eur_is_already_annual():
    assert salary(50_000, 70_000) == (round(50_000 * USD), round(70_000 * USD))


def test_small_part_time_amount_is_annual_not_monthly():
    # Real posting 31848360: a part-time server at $4,430.40 a year ($2.13 x 2080).
    # A "x 12, it's monthly" rule would turn it into about EUR 46k.
    assert salary(None, 4_430.40) == (round(4_430.40 * USD), round(4_430.40 * USD))


def test_min_greater_than_max_is_swapped():
    stats = Counter()
    result = n.salary_eur_per_year(70_000, 50_000, "USD", full_time=False, stats=stats)
    assert result == (round(50_000 * USD), round(70_000 * USD))
    assert stats["salary: min > max, swapped"] == 1


def test_one_bound_is_used_for_both():
    assert salary(None, 60_000) == (round(60_000 * USD), round(60_000 * USD))


@pytest.mark.parametrize("currency", [None, "", "XYZ"])
def test_missing_or_unknown_currency_means_unknown_salary(currency):
    assert salary(50_000, 70_000, currency) == (None, None)


def test_currency_code_is_trimmed_and_upper_cased():
    assert salary(50_000, 70_000, " usd ") == (round(50_000 * USD), round(70_000 * USD))


@pytest.mark.parametrize("low, high", [(None, None), (0, 0), (-5, None)])
def test_zero_negative_or_missing_amounts_mean_unknown(low, high):
    assert salary(low, high) == (None, None)


# The thresholds, each pinned from both sides. EUR amounts, so the rate is exactly 1.


def test_hourly_cutoff_is_200_eur():
    assert salary(None, 199, "EUR") == (199 * 2080, 199 * 2080)  # hourly: 413,920 a year
    assert salary(None, 200, "EUR") == (None, None)  # annual, and 200 a year is under the 3,000 minimum


def test_yearly_range_is_3_000_to_1_000_000_eur():
    assert salary(None, 2_999, "EUR") == (None, None)
    assert salary(None, 3_000, "EUR") == (3_000, 3_000)
    assert salary(None, 1_000_000, "EUR") == (1_000_000, 1_000_000)
    assert salary(None, 1_000_001, "EUR") == (None, None)


def test_full_time_floor_is_about_13_000_eur():
    # $14,000 is EUR 12,040 (under the floor: unknown); $16,000 is EUR 13,760 (kept).
    assert salary(None, 14_000, full_time=True) == (None, None)
    assert salary(None, 16_000, full_time=True) == (round(16_000 * USD), round(16_000 * USD))


def test_min_below_three_thousand_eur_is_dropped_and_max_kept():
    # 1,000 USD is over EUR 200, so annual, but under EUR 3,000: junk as a yearly minimum.
    assert salary(1_000, 50_000) == (None, round(50_000 * USD))


def test_full_time_below_us_minimum_wage_means_unknown():
    # Real posting 31758668: full-time at $6,240 a year, under $7.25 x 2080 = $15,080.
    assert salary(None, 6_240, full_time=True) == (None, None)


def test_the_same_amount_part_time_is_kept():
    assert salary(None, 6_240, full_time=False) == (round(6_240 * USD), round(6_240 * USD))


def test_minimum_wage_rule_applies_to_usd_and_cad_only():
    php = EUR_PER_UNIT["PHP"]
    # 600,000 PHP is about EUR 9,060 a year: under the US floor, which doesn't apply to PHP.
    assert salary(None, 600_000, "PHP", full_time=True) == (round(600_000 * php), round(600_000 * php))


# --- work type ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("on-site", "onsite"),
        ("on_site", "onsite"),
        ("Onsite", "onsite"),
        ("hybrid", "hybrid"),
        ("Remote", "remote"),
        ("flexible", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_work_type(raw, expected):
    assert n.normalize_work_type(raw) == expected


def test_work_type_comes_from_the_location_then_the_posting_then_is_remote():
    assert n.location_work_type({"work_type": "remote"}, {"work_arrangement": "on-site"}) == "remote"
    assert n.location_work_type({}, {"work_arrangement": "hybrid", "is_remote": 1}) == "hybrid"
    assert n.location_work_type({}, {"is_remote": 1}) == "remote"
    assert n.location_work_type({}, {"is_remote": 0}) == "onsite"
    assert n.location_work_type({}, {}) is None


# --- places ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("São Paulo", "sao-paulo"),
        ("Québec", "quebec"),
        ("St. Louis", "saint-louis"),
        ("Ft. Worth", "fort-worth"),
        ("Winston-Salem", "winston-salem"),
        ("  New   York ", "new-york"),
        ("Stanford", "stanford"),  # "st" is expanded only as a whole first word
    ],
)
def test_normalize_city(raw, expected):
    assert n.normalize_city(raw) == expected


@pytest.mark.parametrize(
    "location, expected",
    [
        ({"city": "Houston", "full_location": "Houston, Texas, United States"}, "Houston"),
        # No city field: the first of three parts is taken...
        ({"region": "Florida", "full_location": "Tallahassee, Florida, United States"}, "Tallahassee"),
        # ...but not from two parts, which name a region,
        ({"region": "Texas", "full_location": "Texas, United States"}, None),
        # not when the first part is a county,
        ({"region": "Tennessee", "full_location": "Wilson County, Tennessee, United States"}, None),
        # and not when the first part is the region itself (the only such location in the data).
        ({"region": "Idaho", "full_location": "Idaho, Idaho, United States"}, None),
    ],
)
def test_city_falls_back_to_full_location_only_when_it_is_safe(location, expected):
    assert n.location_city(location) == expected


@pytest.mark.parametrize(
    "location, expected",
    [
        ({"country_code": "us"}, "US"),
        ({"country_code": "XX", "country": "Germany"}, "DE"),  # invalid code: use the name
        ({"full_location": "Berlin, Germany"}, "DE"),  # neither: the last part of full_location
        ({}, None),
    ],
)
def test_country_code(location, expected):
    assert n.location_country_code(location) == expected


# --- eligibility tokens -----------------------------------------------------------------


def tokens(*locations):
    return n.eligibility_tokens({"locations": list(locations)}, Counter())


def test_onsite_city_gets_a_plain_and_a_state_qualified_token():
    # Real posting 31723960.
    springfield = {"city": "Springfield", "region": "Illinois", "country": "United States", "country_code": "US",
                   "full_location": "Springfield, Illinois, United States", "work_type": "on_site"}
    assert tokens(springfield) == ["onsite:us:il:springfield", "onsite:us:springfield"]


def test_hybrid_counts_as_onsite_and_a_wrong_region_keeps_only_the_plain_token():
    # Real posting 32324976: Houston, with region "England".
    houston = {"city": "Houston", "region": "England", "country": "United States", "country_code": "US",
               "full_location": "London, England, United Kingdom", "work_type": "hybrid"}
    assert tokens(houston) == ["onsite:us:houston"]


def test_place_and_work_type_stay_paired():
    # The nested-array problem: onsite in Berlin plus remote from Spain must not become "remote from Germany".
    berlin = {"city": "Berlin", "country_code": "DE", "full_location": "Berlin, Germany", "work_type": "on_site"}
    spain = {"country_code": "ES", "full_location": "Spain", "work_type": "remote"}
    assert tokens(berlin, spain) == ["onsite:de:berlin", "remote:es"]


def test_remote_without_a_country_is_remote_unknown():
    stats = Counter()
    assert n.eligibility_tokens({"locations": [{"work_type": "remote"}]}, stats) == ["remote:unknown"]
    assert stats["location: remote without country -> remote:unknown"] == 1


def test_onsite_with_only_a_county_gets_no_token_and_is_counted():
    # Real posting 31726240.
    wilson = {"region": "Tennessee", "country": "United States", "country_code": "US",
              "full_location": "Wilson County, Tennessee, United States", "work_type": "on_site"}
    stats = Counter()
    assert n.eligibility_tokens({"locations": [wilson]}, stats) == []
    assert stats["location: posting with no eligibility token (unreachable)"] == 1


@pytest.mark.parametrize(
    "posting, expected",
    [
        ({"work_arrangement": "remote"}, ["remote:unknown"]),
        ({"is_remote": 1}, ["remote:unknown"]),
        ({"work_arrangement": "on-site"}, []),
    ],
)
def test_posting_without_locations_falls_back_to_its_arrangement(posting, expected):
    assert n.eligibility_tokens({"locations": [], **posting}, Counter()) == expected


def test_limitation_remote_limited_to_a_state_becomes_the_whole_country():
    # Known loss, listed in SOLUTION.md: a Texas-only remote job also reaches people elsewhere in the US.
    texas = {"region": "Texas", "country_code": "US", "full_location": "Texas, United States", "work_type": "remote"}
    assert tokens(texas) == ["remote:us"]


# --- dates, hours, text ---------------------------------------------------------------


def test_posted_at_becomes_unix_seconds_in_utc():
    expected = int(datetime(2026, 8, 7, 10, 8, 24, tzinfo=UTC).timestamp())
    assert n.parse_posted_at("2026-08-07T10:08:24Z", REFERENCE_DATE, Counter()) == expected
    assert n.parse_posted_at("2026-08-07T12:08:24+02:00", REFERENCE_DATE, Counter()) == expected
    assert n.parse_posted_at("2026-08-07T10:08:24", REFERENCE_DATE, Counter()) == expected  # no zone: UTC


@pytest.mark.parametrize("raw", [None, "", "yesterday"])
def test_unparseable_date_is_none_and_counted(raw):
    stats = Counter()
    assert n.parse_posted_at(raw, REFERENCE_DATE, stats) is None
    assert stats["date: missing or unparseable"] == 1


def test_date_after_the_reference_date_is_kept_and_counted():
    stats = Counter()
    assert n.parse_posted_at("2026-09-01T00:00:00Z", REFERENCE_DATE, stats) is not None
    assert stats["date: after the reference date (kept)"] == 1


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("PART_TIME||FULL_TIME", ["FULL_TIME", "PART_TIME"]),  # sorted: order doesn't make a new variant
        ("FULL_TIME||FULL_TIME", ["FULL_TIME"]),
        ("full time", ["FULL_TIME"]),
        (None, []),
    ],
)
def test_normalize_hours(raw, expected):
    assert n.normalize_hours(raw) == expected


def test_html_entities_case_and_spacing_are_removed_before_hashing():
    assert n.text_for_hash("<p>Build&nbsp;data   <b>Pipelines</b></p>") == "build data pipelines"
