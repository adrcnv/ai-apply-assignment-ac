# Job ingest — take-home assignment

We match people to jobs. Before any matching can happen, postings have to get into our search index in
a shape the matcher can use. This assignment is that step.

You get **50,000 real job postings** as JSON. Load them into Meilisearch.

Keep in mind while you design it: in production this corpus is over a million postings and grows every
hour. The approach that works on 50,000 is not always the one that works on 1,000,000.

## Time and submission

Plan on about **3 hours**. When you get there, stop and write down in `SOLUTION.md` what you would do
next. We would rather see a smaller pipeline you can explain than a complete one you can't.

**Submit by Friday 11 December 2026.**

To submit:

1. Create a new **private** Git repository.
2. Copy these task files into it, commit your solution and push.
3. Invite https://github.com/martinpazicky and https://github.com/xberesik as collaborators.
4. Send us the repository link.

We review the code directly from the repository.

## Tools

Use whatever you normally use, AI assistants included. Be ready to explain every line in the interview.

## What to build

`python ingest.py` loads the postings from `data/jobs.jsonl.gz` into Meilisearch.

The index is read by our matcher. It looks for jobs a person can take: onsite in the cities they will
go to, remote from the countries they can work from, posted recently, and paying at least their floor
where a salary is known. Each job should come up once.

What goes into a document, how the index is configured, and whether anything sits between the file and
Meilisearch is up to you. `ingest.py` is a starting point, not a required structure: split it up, add
packages, organise it however you think is right.

### Required entry point

```bash
docker compose up -d                 # local Meilisearch on :7700, master key "assignment"
pip install -r requirements.txt
python ingest.py                     # load the postings
```

This has to work on a clean checkout and an empty index — we will run it. If you add a service, add it
to `docker-compose.yml`. If your code needs environment variables or any other setup step, list them in
`SOLUTION.md`.

Python 3.12+.

## Out of scope

Don't spend time on any of this:

- search code, an API, a web UI, or any kind of service wrapper
- postings that arrive after ingest, updates, removals
- authentication, deployment, containerising your own code
- tests beyond whatever you find useful while building

## Deliverables

- **Your code.**
- **`SOLUTION.md`** — short, a page or so:
  - how the pipeline works and how the code is organised
  - **decisions** — what you chose, what you rejected, and the tradeoffs
  - what you would do next with more time

## What's in the repo

| Path | Description |
| --- | --- |
| `data/jobs.jsonl.gz` | 50,000 job postings, one JSON object per line |
| `data/README.md` | field-by-field description of the postings |
| `ingest.py` | starting point for the entry point |
| `docker-compose.yml` | local Meilisearch |

## Questions

Ask. Email martin@aiapply.co — a question costs you nothing and getting stuck on setup tells us nothing
useful about you.

## Notes

- The data is real, so it is messy: missing fields, mixed languages, inconsistent locations, the same
  job posted more than once. That is the job.
