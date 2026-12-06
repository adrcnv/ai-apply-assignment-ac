"""Throwaway: is Meilisearch's payload limit exactly 100,000,000 bytes? Was an inline curl command.

A body one byte over the limit is refused with 413; one byte under is accepted and then
rejected as malformed (it's not real NDJSON), which shows the size check passed.
"""
import json
import urllib.error
import urllib.request

import meilisearch

for n in (100_000_001, 99_999_999):
    request = urllib.request.Request(
        "http://localhost:7700/indexes/bs_limit/documents", data=b"x" * n, method="POST",
        headers={"Authorization": "Bearer assignment", "Content-Type": "application/x-ndjson"})
    try:
        with urllib.request.urlopen(request) as response:
            status, body = response.status, json.load(response)
    except urllib.error.HTTPError as error:
        status, body = error.code, json.load(error)
    print(f"{n:,} bytes -> {status} {body.get('code') or body.get('status')}")

c = meilisearch.Client("http://localhost:7700", "assignment")
c.wait_for_task(c.delete_index("bs_limit").task_uid)
print("indexes left:", [i.uid for i in c.get_indexes()["results"]])
