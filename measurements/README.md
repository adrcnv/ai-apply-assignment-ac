# Measurements

The one-off experiments behind the numbers in `SOLUTION.md`. They're kept as evidence, not as part of the
pipeline, and they aren't maintained or tested.

Run them from the repo root with the venv's Python, Meilisearch up (`docker compose up -d`), and after one
`python ingest.py`. Each script creates and deletes its own scratch index. Two of them only read `jobs`
(`search_during_ingest.py` and `default_vs_lean_report.py`), and none of them write to it. Timings depend on
the machine; the originals were taken on a 16-core Linux machine. Most scripts take seconds. The slow ones
are `search_during_ingest.py` (~2.5 min), `reload_identical.py default` (~1.5 min) and `compare_defaults.py`
(~1 min). Running each once takes about 8 minutes. Four scripts were inline shell commands
during the build and were saved as files afterwards: `default_vs_lean_report.py`, `payload_limit.py`,
`dedup_memory.py` and `peak_memory.py`.

| claim in SOLUTION.md | script | run |
|---|---|---|
| Data profile: null rates, remote-flag agreement, currencies, dates, duplicate counts under candidate keys | `profile.py`, then `profile2.py` (reads the `.sal.json` that `profile.py` writes) | `python measurements/profile.py data/jobs.jsonl.gz` |
| City fallback and fake cities, same-name cities, 99 of 382 amounts are an hourly rate × 2080 | `profile3.py`, `profile4.py` | `python measurements/profile4.py data/jobs.jsonl.gz` |
| Homonym, duplicate and low-salary claims | `check_claims.py` | `python measurements/check_claims.py` |
| The €200 hourly cutoff changes at most 4 of ~30,700 outcomes; non-USD salaries | `salary_sensitivity.py` | `python measurements/salary_sensitivity.py` |
| Settings assumptions: `IS NULL` vs a missing key, creating an index twice, comparison refused on tokens | `verify_meili.py` | `python measurements/verify_meili.py` |
| ~20 s and ~190 MB peak for a full ingest | `peak_memory.py` | `python measurements/peak_memory.py` |
| Default settings 55 s and 3.0 GB vs these settings 1.2 s and 0.42 GB | `compare_defaults.py`, then `default_vs_lean_report.py` | run both, in that order |
| Batch size 5 / 20 / 95 MB, lean vs default; tasks in flight | `batch_size.py` | `python measurements/batch_size.py <lean\|default> <bytes> [in_flight]` |
| Payload limit is exactly 100,000,000 bytes | `payload_limit.py` | `python measurements/payload_limit.py` |
| Big batches don't block searches (p50/p95/p99 idle vs during a load) | `search_during_ingest.py` | `python measurements/search_during_ingest.py` |
| Reloading identical documents: 6 s instead of 55 s | `reload_identical.py` | `python measurements/reload_identical.py <lean\|default>` |
| The dedup dict holds ~1.5 KB per document | `dedup_memory.py` | `python measurements/dedup_memory.py` |
| Typo tolerance is query-time; cost of facet search; adding a filter later | `settings_probe.py` | `python measurements/settings_probe.py` |
| `swap-indexes`: what moves, how long it takes, missing index, `rename` | `swap_probe.py` | `python measurements/swap_probe.py` |

Counts that `python ingest.py` prints itself aren't repeated here: documents, true duplicates, distinct
jobs, unreachable postings, salary rules, remote signals and the largest jobs by variant. Neither are the
matcher-shaped queries in `python smoke_check.py`.

`make_sample.py` builds `.vscode/debug-sample.jsonl.gz`, the small file the debug launch configuration loads.
