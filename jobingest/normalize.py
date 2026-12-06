"""Field-level normalization: raw posting values in, index-ready values out.

Every function is pure apart from incrementing `stats`, so the counts printed at the end
show how often each rule fired.
"""

import html
import re
import unicodedata
from collections import Counter
from datetime import UTC, datetime, timedelta
from functools import cache

import pycountry

from .fx import EUR_PER_UNIT

# --- dates ---------------------------------------------------------------------------


def parse_posted_at(value: str | None, reference_date: datetime, stats: Counter) -> int | None:
    """ISO 8601 string -> Unix seconds. Meilisearch range filters only work on numbers."""
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        stats["date: missing or unparseable"] += 1
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    if parsed > reference_date + timedelta(days=1):
        stats["date: after the reference date (kept)"] += 1
    return int(parsed.timestamp())


# --- salary --------------------------------------------------------------------------

HOURS_PER_YEAR = 2080  # 40 h x 52 weeks
# There is no period field. Amounts under this (in EUR) are hourly rates: few employees earn
# more per hour. Everything else is treated as annual: in this data the small "monthly-looking"
# amounts are mostly hourly rates already multiplied by 2080 (part-time annual pay), not months.
# Few amounts fall near the cutoff, so any value from 150 to 3,000 changes at most 4 outcomes.
# These thresholds assume US/Canadian-level pay, which is 99.8% of this data. A low-wage
# monthly salary (15,000 INR ~ EUR 155) would be misread as hourly, which is why fx.py only
# lists currencies whose amounts were checked against these rules.
HOURLY_BELOW_EUR = 200
# An annual amount outside this range is junk (per-gig fees, typos) and becomes unknown.
YEARLY_MIN_EUR = 3_000
YEARLY_MAX_EUR = 1_000_000
# A full-time job can't pay less than the US federal minimum wage: $7.25 x 2080 = $15,080.
# Below that the number is something else (a shift differential, a tipped base rate), so
# it is unknown, not low. Part-time annual pay can legitimately be that small. The anchor is
# American (Canada's minimum is higher), so the rule applies to USD and CAD pay only.
FULL_TIME_MIN_EUR = 13_000
MINIMUM_WAGE_CURRENCIES = {"USD", "CAD"}


def salary_eur_per_year(
    low: float | None, high: float | None, currency: str | None, full_time: bool, stats: Counter
) -> tuple[int | None, int | None]:
    """Return (min, max) annual salary in EUR. None means unknown, never 0."""
    low = low if low is not None and low > 0 else None
    high = high if high is not None and high > 0 else None
    if low is None and high is None:
        stats["salary: none given"] += 1
        return None, None

    currency = (currency or "").strip().upper()
    rate = EUR_PER_UNIT.get(currency)
    if rate is None:
        stats["salary: unknown or missing currency -> unknown"] += 1
        return None, None

    if low is None or high is None:
        stats["salary: one bound only"] += 1
    if low is None:
        low = high
    if high is None:
        high = low
    if low > high:
        stats["salary: min > max, swapped"] += 1
        low, high = high, low

    # The period is inferred once, from the upper bound, and applied to both bounds.
    if high * rate < HOURLY_BELOW_EUR:
        stats["salary: period inferred hourly"] += 1
        multiplier = HOURS_PER_YEAR
    else:
        stats["salary: period inferred yearly"] += 1
        multiplier = 1
    low_eur = round(low * rate * multiplier)
    high_eur = round(high * rate * multiplier)

    if not YEARLY_MIN_EUR <= high_eur <= YEARLY_MAX_EUR:
        stats["salary: max outside sanity range -> unknown"] += 1
        return None, None
    if full_time and currency in MINIMUM_WAGE_CURRENCIES and high_eur < FULL_TIME_MIN_EUR:
        stats["salary: full-time below minimum wage -> unknown"] += 1
        return None, None
    if not YEARLY_MIN_EUR <= low_eur:
        stats["salary: min below sanity range -> min dropped"] += 1
        low_eur = None
    stats["salary: known"] += 1
    return low_eur, high_eur


# --- work type -----------------------------------------------------------------------


def normalize_work_type(value: str | None) -> str | None:
    """'on-site' / 'on_site' / 'Onsite' -> 'onsite'; likewise 'hybrid' and 'remote'."""
    if not value:
        return None
    key = re.sub(r"[\s_-]", "", value).casefold()
    return key if key in ("onsite", "hybrid", "remote") else None


def location_work_type(location: dict, posting: dict) -> str | None:
    """Precedence: the location's own work_type, then the posting's work_arrangement, then is_remote."""
    work_type = normalize_work_type(location.get("work_type"))
    if work_type is None:
        work_type = normalize_work_type(posting.get("work_arrangement"))
    if work_type is None and posting.get("is_remote") in (0, 1):
        work_type = "remote" if posting["is_remote"] == 1 else "onsite"
    return work_type


# --- locations -----------------------------------------------------------------------

ABBREVIATIONS = {"st": "saint", "ste": "sainte", "ft": "fort", "mt": "mount"}


def fold(text: str) -> str:
    """Strip accents and casefold: 'Québec' -> 'quebec'."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold().strip()


def normalize_city(name: str) -> str:
    """'São Paulo' -> 'sao-paulo', 'St. Louis' -> 'saint-louis'.

    Part of the contract with the matcher: it must pass its city names through this same
    function to build the tokens it queries with. Exonyms (München vs Munich) aren't handled.
    """
    words = re.sub(r"[\W_]+", " ", fold(name)).split()
    if words and words[0] in ABBREVIATIONS:
        words[0] = ABBREVIATIONS[words[0]]
    return "-".join(words)


@cache
def subdivision_codes(country: str) -> dict[str, str]:
    """Region name or code -> ISO 3166-2 suffix for one country: 'ohio' and 'oh' -> 'oh'."""
    codes = {}
    for subdivision in pycountry.subdivisions.get(country_code=country) or []:
        suffix = subdivision.code.split("-", 1)[1].casefold()
        codes[fold(subdivision.name)] = suffix
        codes[suffix] = suffix
    return codes


def location_region(location: dict, country: str) -> str | None:
    """The location's region as an ISO 3166-2 suffix, or None if it doesn't resolve."""
    region = location.get("region")
    return subdivision_codes(country).get(fold(region)) if region else None


@cache
def country_code_from_name(name: str) -> str | None:
    try:
        return pycountry.countries.lookup(name.strip()).alpha_2
    except LookupError:
        return None


def location_country_code(location: dict) -> str | None:
    """country_code if it's a real ISO alpha-2 code, else look up country, else the last part of full_location."""
    code = (location.get("country_code") or "").strip().upper()
    if code and pycountry.countries.get(alpha_2=code):
        return code
    if location.get("country"):
        found = country_code_from_name(location["country"])
        if found:
            return found
    parts = [p.strip() for p in (location.get("full_location") or "").split(",") if p.strip()]
    return country_code_from_name(parts[-1]) if parts else None


COUNTY_LIKE = re.compile(r"\b(county|parish|borough)\b", re.IGNORECASE)


def location_city(location: dict) -> str | None:
    """The city field, or the first part of a 'City, Region, Country' full_location.

    Only a full_location with 3+ parts is trusted, and only when its first part isn't the
    region, the country or a county. Shorter ones ('Texas, United States') name a region,
    not a city, and would create fake city tokens.
    """
    if location.get("city"):
        return location["city"]
    parts = [p.strip() for p in (location.get("full_location") or "").split(",") if p.strip()]
    if len(parts) < 3:
        return None
    first = parts[0].casefold()
    not_a_city = {(location.get("region") or "").casefold(), (location.get("country") or "").casefold()}
    if first in not_a_city or COUNTY_LIKE.search(first):
        return None
    return parts[0]


def eligibility_tokens(posting: dict, stats: Counter) -> list[str]:
    """Flatten locations into tokens that keep each place paired with its work type.

    onsite:{cc}:{city}           the person must be in that city (hybrid counts as onsite)
    onsite:{cc}:{region}:{city}  the same, qualified by state when the region resolves
    remote:{cc}                  the person can work from that country
    remote:unknown               remote, but no country given: kept, not matched by default

    Both onsite forms are emitted. Same-name cities are common (Springfield IL / MO), so a
    matcher that knows the person's state should query the qualified token. But the region
    field is sometimes plainly wrong ('Chicago, Oregon'), and only the plain token still
    finds those postings.
    """
    tokens: set[str] = set()
    locations = [loc for loc in posting.get("locations") or [] if isinstance(loc, dict)]

    for location in locations:
        work_type = location_work_type(location, posting)
        country = location_country_code(location)
        if work_type == "remote":
            if country:
                tokens.add(f"remote:{country.lower()}")
            else:
                tokens.add("remote:unknown")
                stats["location: remote without country -> remote:unknown"] += 1
        elif work_type in ("onsite", "hybrid"):
            city = location_city(location)
            if city and country and normalize_city(city):
                cc, city_key = country.lower(), normalize_city(city)
                tokens.add(f"onsite:{cc}:{city_key}")
                region = location_region(location, country)
                if region:
                    tokens.add(f"onsite:{cc}:{region}:{city_key}")
            else:
                stats["location: onsite/hybrid without city or country (no token)"] += 1
        else:
            stats["location: no work type at all (no token)"] += 1

    if not locations:
        stats["location: posting has no locations"] += 1
        if normalize_work_type(posting.get("work_arrangement")) == "remote" or posting.get("is_remote") == 1:
            tokens.add("remote:unknown")

    if not tokens:
        stats["location: posting with no eligibility token (unreachable)"] += 1
    return sorted(tokens)


# --- hours and text ------------------------------------------------------------------


def normalize_hours(value: str | None) -> list[str]:
    """'PART_TIME||FULL_TIME' -> ['FULL_TIME', 'PART_TIME']. Sorted, so the variant key is stable."""
    if not value:
        return []
    parts = re.split(r"[|,/]+", value)
    return sorted({re.sub(r"[\s-]+", "_", p.strip()).upper() for p in parts if p.strip()})


def clean_display_text(value: str | None) -> str:
    """Trim and collapse whitespace, for titles and company names shown to people."""
    return " ".join((value or "").split())


def text_for_hash(value: str | None) -> str:
    """Strip HTML tags and entities, casefold, collapse whitespace: formatting doesn't make a new job."""
    without_tags = re.sub(r"<[^>]+>", " ", value or "")
    return " ".join(html.unescape(without_tags).casefold().split())


REMOTE_WORDS = re.compile(
    r"\b(remote|work from home|wfh|home[- ]?office|telework|télétravail|teletrabajo|remoto|zdaln\w*)\b",
    re.IGNORECASE,
)


def mentions_remote(text: str | None) -> bool:
    """Rough signal only, used for a stat. Not used to change eligibility (see SOLUTION.md)."""
    return bool(REMOTE_WORDS.search(text or ""))
