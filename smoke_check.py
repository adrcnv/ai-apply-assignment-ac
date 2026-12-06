"""Run matcher-shaped filters against the loaded index and print what comes back.

    python smoke_check.py

"documents" counts index documents (variants) carrying a filter; "jobs" counts search hits
after distinctAttribute, which is what the matcher sees (capped at maxTotalHits = 1000).
"""

from datetime import timedelta

import meilisearch

from jobingest import config
from jobingest.normalize import normalize_city

client = meilisearch.Client(config.MEILI_URL, config.MEILI_KEY)
index = client.index(config.INDEX_UID)


def onsite(country: str, city: str) -> str:
    return f'"onsite:{country}:{normalize_city(city)}"'


def report(label: str, filter_: str, q: str = "") -> list[dict]:
    # The documents endpoint can't search text, so that count only makes sense without q.
    documents = f"{index.get_documents({'filter': filter_, 'limit': 0}).total:>6,}" if not q else "     -"
    result = index.search(q, {"filter": filter_, "hitsPerPage": 20, "page": 1, "sort": ["posted_at:desc"]})
    jobs = result["totalHits"]
    print(f"{label:<58} documents {documents}   jobs {jobs:>5,}{'+' if jobs == 1000 else ''}")
    return result["hits"]


week_ago = int((config.REFERENCE_DATE - timedelta(days=7)).timestamp())

print("== one onsite city, one remote country")
report("onsite in Houston", f"eligibility = {onsite('us', 'Houston')}")
report("onsite in Toronto", f"eligibility = {onsite('ca', 'Toronto')}")
report("onsite in any US 'Springfield'", f"eligibility = {onsite('us', 'Springfield')}")
report("onsite in Springfield, Illinois (state-qualified token)", 'eligibility = "onsite:us:il:springfield"')
report("remote from Canada", 'eligibility = "remote:ca"')
report("remote, country unknown (not queried by default)", 'eligibility = "remote:unknown"')

print("\n== recency and salary floor (EUR/year)")
recent = f"posted_at >= {week_ago}"
report("posted in the last 7 days", recent)
report("  ... and max salary >= 60k (known salaries only)", f"{recent} AND salary_eur_year_max >= 60000")
report("  ... or salary unknown (the IS NULL branch)",
       f"{recent} AND (salary_eur_year_max >= 60000 OR salary_eur_year_max IS NULL)")

print("\n== a person: Toronto or Montreal onsite, or remote from Canada; last 7 days; floor 50k")
person = (f"eligibility IN [{onsite('ca', 'Toronto')}, {onsite('ca', 'Montréal')}, \"remote:ca\"] "
          f"AND {recent} AND (salary_eur_year_max >= 50000 OR salary_eur_year_max IS NULL)")
for hit in report("matches", person)[:3]:
    print(f"    {hit['title'][:50]:<50} {hit['eligibility'][:3]} {hit['salary_eur_year_max']}")

print("\n== each job once: one AutoZone job, posted separately per store")
title = "Retail Sales Associate"
cities = [onsite("us", "Forest Park"), onsite("us", "Grove")]
for city in cities:
    hits = report(f"  '{title}' in {city}", f"eligibility = {city}", q=title)
    print(f"      AutoZone hits: {sum('AutoZone' in h['company_names'] for h in hits)}")
hits = report(f"  '{title}' in either city", f"eligibility IN [{', '.join(cities)}]", q=title)
print(f"      AutoZone hits: {sum('AutoZone' in h['company_names'] for h in hits)}  (expected 1)")
