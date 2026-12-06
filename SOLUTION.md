# Solution

```
docker compose up -d && pip install -r requirements.txt && python ingest.py   # ~20 s, ~190 MB peak
python smoke_check.py                                                         # optional: matcher-shaped queries
```

No other setup. Optional environment variables: `MEILI_URL` (`http://localhost:7700`), `MEILI_KEY`
(`assignment`), `INDEX_UID` (`jobs`), `DATA_PATH`, `QUARANTINE_PATH` (`quarantine.jsonl`),
`REFERENCE_DATE` (`2026-08-14`, used instead of the clock), `BATCH_BYTES` (20 MiB).

## How it works

```
wait for /health ─► create index ─► apply settings (before any document)
pass 1: stream gzip ─► normalize ─► build document ─► keep merge fields per id     (bad lines → quarantine.jsonl)
pass 2: stream gzip ─► rebuild ─► each id once, merged ─► 20 MB NDJSON batches ─► ≤ 2 tasks in flight, all checked
```

`ingest.py` orchestrates. The `jobingest/` package holds one concern per module:
- `source.py`: reading
- `normalize.py`: per-field rules
- `documents.py`: document, ids, duplicate merge
- `schema.py`: index settings and the matcher contract
- `meili.py`: the Meilisearch calls
- `fx.py`, `stats.py`, `config.py`

The matcher asks one filter. City tokens are built with `normalize_city`:

```
eligibility IN ["onsite:us:il:springfield", "remote:us"] AND posted_at >= <ts>
AND (salary_eur_year_max >= <floor> OR salary_eur_year_max IS NULL)          sort: posted_at:desc
```

## Decisions

**Eligibility tokens, not a filter over `locations`.** Meilisearch has no nested type, so
`locations.city = X AND locations.work_type = remote` matches a posting that is onsite in X and remote
elsewhere. Each location becomes tokens that keep place and work type together:
- `onsite:us:springfield` and, when the region resolves to an ISO code, also `onsite:us:il:springfield`
- `remote:us`

Hybrid counts as onsite, because the person must be within reach. The state is needed because same-name
cities are common: any US Springfield has 172 documents, Springfield IL has 47. The plain token stays
because the region is sometimes plainly wrong ("Houston, England"), and only the plain token still finds
those postings.

**Variants plus `distinctAttribute`, not folding.** `job_key` is a hash of the title and full description
("the same job"). `id` is a hash of `job_key` plus eligibility, salary, arrangement and hours ("one concrete
variant").
- **Same `id`:** a true duplicate (755). The URLs, companies and source ids are unioned, and the latest
  `posted_at` is kept so an old repost can't push a live job out of a recency filter.
- **Same `job_key`, different `id`:** separate documents. `distinctAttribute: job_key` returns one per job
  *after* filtering, so the matcher gets the variant that actually matched.

Rejected: folding variants into one document (any-remote, min of mins, union of cities). That invents
combinations no posting offered. The largest clusters are chains hiring per store (AutoZone: 142 variants),
not boilerplate collisions. The full description is hashed because openers are often boilerplate.

**Index only what the matcher uses.**
- Only `title` is searchable.
- Three filterable fields use the granular form: equality for tokens, ranges for numbers, no facet search.
- Prefix search is off and proximity is `byAttribute`.
- `posted_at` is sortable, because a search returns at most 1,000 hits and newest-first is the useful 1,000.
- The description is stored, not indexed.

Measured on the same 49,245 documents: default settings (everything searchable) took **55 s of indexing
and 3.0 GB on disk; these settings take 1.2 s and 0.42 GB**. Settings are applied before any document,
because changing them later re-indexes everything.

**Loading.** IDs are content hashes, so a re-run upserts the same documents (verified). Meilisearch compares
each incoming document with the stored one and skips unchanged ones: reloading identical documents with
default settings took 6 s instead of 55 s. Our side skips nothing; a re-run normalizes and uploads
everything again, which the canonical store's content hashes would avoid. Two streaming passes
keep memory bounded by the merge fields, not by the descriptions (370 MB stored). At most two tasks are in
flight: one indexing while the next is built, and the queue can't be flooded. A failed task exits non-zero,
because a 202 only means "queued".

**Batch size: 20 MB, by bytes.** With these settings, 5, 20 and 95 MB batches all take ~19 s, because
building documents is the bottleneck, while client memory grows from 133 to 195 to 390 MB. Batch size
starts to matter with heavy settings: with everything searchable, indexing took 118, 55 and 35 s. Fewer,
larger write transactions rewrite the hot bitmaps less often. The ceiling is the payload limit of
100,000,000 bytes.

**Big batches don't block searches.** LMDB writes copy-on-write and readers keep a snapshot, so a write
never blocks a read. Measured during a default-settings load of another index on the same server:
matcher-shaped searches went from p95 3.0 ms to about 5 ms (CPU contention), with no stalls at 20 or 95 MB.
What a big batch does cost is visibility: its documents appear only when it commits, all at once.

**Salary → EUR per year, unknown = `null`.** There's no period field. Small USD amounts look monthly but
aren't: 99 of the 382 USD/CAD amounts between 300 and 20,000 are exactly an hourly rate × 2080. A part-time
server at $4,430.40 is $2.13 × 2080; a "× 12" rule would make that €46k. The rules:
- an amount under €200 is hourly and is multiplied by 2,080; anything else is annual
- outside €3k–1M is junk and becomes unknown
- a full-time-only USD/CAD job below the US minimum wage × 2080 (≈ €13k) is unknown, not low (35 jobs, e.g. an RN at $6,240)
- one bound is used for both; min > max is swapped; an unknown currency means an unknown salary

The €200 cutoff isn't fitted to the sample, and it isn't load-bearing: few amounts fall near it, so any
cutoff from €150 to €3,000 changes at most 4 of ~30,700 outcomes. The real risk is that the thresholds
assume US/Canadian pay. A low-wage monthly salary (₹15,000 ≈ €155) would be read as hourly. So `fx.py`
lists only currencies checked against these rules; any other currency stays unknown.

FX is a static, dated table (`fx.py`). Unknown is an explicit `null`, because `IS NULL` doesn't match a
missing key. The floor is compared to the max ("this job can reach your floor"). Raw amounts are kept in
`salary_source`.

**`remote:unknown`.** A remote posting with no country is kept but not queried by default. Showing a job
someone can't legally take is worse than missing it. That's 2 postings.

## What the data showed

- 50,000 lines: 0 malformed, 0 duplicate ids or URLs. Dates are all UTC, 2026-02-20 to 2026-08-13.
- 49,245 documents and 45,382 distinct jobs. 30,632 salaries known (61%).
- `is_remote`, `work_arrangement` and per-location `work_type` never disagree. The real conflict is the
  description: 1,538 onsite postings mention remote work (rough keyword count), and 1,147 remote ones never do.
- **2,719 postings (5.4%) get no token.** They're onsite jobs given only a state, county or country
  ("Fairfax County, Virginia"). They're indexed, but no city query reaches them.

## Next

- Remedy the unreachable 5.4% - map counties and regions to cities, run additional extraction or crawling to fill in missing information (derive location from where company is located for example).
- Use description as remote signal: either simple heurestic of word matching on remote and related terms - this might break down. For a more robust solution, perhaps use a classifier like Jev to stuff everything into filterable enum - LLM workload seems overkill.
- Translate descriptions themselves for better signal processing
- Remote jobs limited to one state ("remote, Texas") currently become `remote:us` (~3,000 location entries). Narrower filtering for remote by county gets caught by everything.
- Salary period: get it from the source instead of inferring it. The `hours` values are schema.org
  `employmentType`, whose `baseSalary` carries a period (`HOUR`/`MONTH`/`YEAR`); it looks dropped in export.
  Until then, use per-currency thresholds before adding low-wage currencies.
- FX: 99.8% of salaries are USD/CAD, so the EUR base makes nearly every value depend on one rate. Use rates
  dated per ingest. EUR normalization was an early call that turned out to not be correct.
- Deduplication store in a canonical. Move from dict to a backing SQL database
- Reassess variant collapsing. In e-commerce collapsing of variants usually creates a master document that contains all accumulated data.
- Separate index settings that on change force a rebuild of index from search time settings that can be freely altered.
- Near-duplicates (the same text with a store number in it): MinHash/LSH instead of an exact hash. Exonyms
  (München/Munich) normalizaton. Agency vs employer possible prioritization. URL normalization - better domain handling.
- Better collapsing based on description. Slightly reworded job postings that pass a MinHash threshold qualify as a new job post. Requires further deliberation of course.
- Obtain conversions through a service not a hardcoded table

**At 1M+ postings, growing hourly.** Dedup here is an in-memory dict, which is enough for a one-off full
load. It holds ~1.5 KB per document (72 MB here, ~1.5 GB at 1M), so memory isn't what breaks first.
What breaks is that it forgets everything between runs:
- a duplicate arriving next hour would replace the merged document
- a changed posting gets a new content-hash `id`, and its old version would stay in the index

So the dict becomes a canonical store (Postgres, keyed by `id`, plus a source-id → `id` map), and that store
is the system of record. Meilisearch is a projection of it:
- **Hourly runs** upsert only changed documents. A changed posting gets a new content-hash `id`, so the
  store also says which old ids to delete. Postings past a retention window are deleted too.
- **Settings or normalization changes** rebuild into a new index and `swap-indexes` (like an ES alias flip),
  with no in-place re-index.
- **Indexing** costs ~1.2 s per 50k with these settings, so the single LMDB writer isn't the bottleneck as
  long as batches stay large and settings lean.
- **Alerts** on failed tasks, quarantine volume and the unreachable share.
