"""Index configuration, and the contract with the matcher that reads the index.

The matcher answers "which jobs can this person take?" with one filter, for example:

    eligibility IN ["onsite:us:il:springfield", "onsite:us:chicago", "remote:us"]
    AND posted_at >= 1754524800
    AND (salary_eur_year_max >= 40000 OR salary_eur_year_max IS NULL)

Token format (build city names with jobingest.normalize.normalize_city):
    onsite:{iso2}:{city}            onsite or hybrid in that city
    onsite:{iso2}:{region}:{city}   the same, also emitted when the region resolves to an
                                    ISO 3166-2 code; query it when the person's state is known
    remote:{iso2}                   remote, from that country
    remote:unknown                  remote without a country; not queried unless the matcher opts in

Eligibility is one flat list of tokens rather than a filter over a `locations` array because
Meilisearch has no nested type: `locations.city = X AND locations.work_type = remote` would
match a posting that is onsite in X and remote from somewhere else.

The salary floor is compared against the top of the range ("this job can reach your floor").
"""

PRIMARY_KEY = "id"

INDEX_SETTINGS = {
    # The matcher filters, it doesn't search text. Every searchable attribute gets word,
    # position and word-pair proximity tables at indexing time, so only the short title is
    # searchable (useful for debugging). description is stored and displayed, nothing more.
    "searchableAttributes": ["title"],
    # Only the three fields the matcher filters on. The object form (Meilisearch >= 1.14)
    # builds only what each one needs: equality for tokens (that also serves IS NULL),
    # ranges for numbers, and no facet-search structures for any of them.
    "filterableAttributes": [
        {
            "attributePatterns": ["eligibility"],
            "features": {"facetSearch": False, "filter": {"equality": True, "comparison": False}},
        },
        {
            "attributePatterns": ["posted_at", "salary_eur_year_max"],
            "features": {"facetSearch": False, "filter": {"equality": True, "comparison": True}},
        },
    ],
    # Lets the matcher ask for the newest matches first. A search returns at most
    # pagination.maxTotalHits (1000) hits, and without a sort those are in arbitrary order.
    # posted_at already has numeric facet tables for its range filter, so this adds ~nothing.
    "sortableAttributes": ["posted_at"],
    # "Each job should come up once": search filters first, then keeps one document per
    # job_key, so the variant returned is one that actually matched the person.
    "distinctAttribute": "job_key",
    # Search-quality features the matcher doesn't use. Prefix search and facet search would
    # each build extra tables; byAttribute shrinks the word-pair proximity table; typo
    # tolerance is query-time only and is off so debug searches on title are exact.
    "prefixSearch": "disabled",
    "facetSearch": False,
    "proximityPrecision": "byAttribute",
    "typoTolerance": {"enabled": False},
}
