"""Throwaway: search latency on `jobs` while idle vs while another index is being loaded."""
from pathlib import Path
import statistics
import subprocess
import sys
import threading
import time

import meilisearch

PY = sys.executable
SCRATCH = str(Path(__file__).resolve().parent)
FILTER = ('eligibility IN ["onsite:us:houston", "onsite:us:tx:austin", "remote:us"] AND posted_at >= 1786060800 '
          'AND (salary_eur_year_max >= 60000 OR salary_eur_year_max IS NULL)')

index = meilisearch.Client("http://localhost:7700", "assignment").index("jobs")
samples: list[float] = []
stop = threading.Event()


def hammer():
    while not stop.is_set():
        t = time.perf_counter()
        index.search("", {"filter": FILTER, "limit": 20, "sort": ["posted_at:desc"]})
        samples.append((time.perf_counter() - t) * 1000)


def measure(label, during):
    samples.clear()
    stop.clear()
    thread = threading.Thread(target=hammer)
    thread.start()
    during()
    stop.set()
    thread.join()
    s = sorted(samples)
    pct = lambda p: s[min(len(s) - 1, int(len(s) * p))]
    print(f"{label:<34} searches {len(s):>6}  p50 {pct(.5):6.1f} ms  p95 {pct(.95):6.1f}  "
          f"p99 {pct(.99):6.1f}  max {s[-1]:7.1f}")


measure("idle (20 s)", lambda: time.sleep(20))
for batch in ("20971520", "95000000"):
    measure(f"during default-settings load, {int(batch) / 1e6:.0f} MB",
            lambda: subprocess.run([PY, f"{SCRATCH}/batch_size.py", "default", batch], capture_output=True))
