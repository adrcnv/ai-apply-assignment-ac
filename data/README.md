# Data

## `jobs.jsonl.gz`

50,000 job postings, one JSON object per line, gzipped. Real postings, lightly anonymised. The export
was taken on 2026-08-14; treat that date as today.

| field | type | notes |
| --- | --- | --- |
| `id` | string | unique posting id |
| `title` | string | as published, not normalised |
| `company_name` | string | may be an agency rather than the employer |
| `url` | string | link to the original posting |
| `description` | string | full text, often long, sometimes not in English |
| `locations` | list | a posting can be listed in several places |
| `is_remote` | int | `1` or `0`, as published, which is not always what the description says |
| `work_arrangement` | string | `on-site`, `hybrid` or `remote` |
| `hours` | string \| null | e.g. `FULL_TIME`; a posting can list several |
| `salary_min` | number \| null | often null |
| `salary_max` | number \| null | often null |
| `salary_currency` | string \| null | |
| `posted_at` | string | ISO 8601 timestamp |

Each entry in `locations` has `city`, `region`, `country`, `country_code`, `full_location` and
`work_type`, any of which may be null.

Fields are missing more often than you would like. Nothing here is normalised for you.
