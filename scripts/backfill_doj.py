"""One-off: backfill DOJ press releases back to a cutoff date.

Usage:  python -m scripts.backfill_doj 90      (90 = days back; default 90)
Safe to re-run: INSERT OR IGNORE skips releases already stored.
"""
import json
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

from pipeline.db import connect

URL = "https://www.justice.gov/api/v1/press_releases.json"
DAYS_BACK = int(sys.argv[1]) if len(sys.argv) > 1 else 90
CUTOFF = datetime.now(timezone.utc) - timedelta(days=DAYS_BACK)
MAX_PAGES = 400   # safety cap, in case the stop condition never triggers

INSERT = """
    INSERT OR IGNORE INTO raw_doj_press_releases
    VALUES (?, ?, ?, ?, ?, ?, current_timestamp)
"""

con = connect()
before = con.execute("SELECT count(*) FROM raw_doj_press_releases").fetchone()[0]
print(f"Backfilling to {CUTOFF:%Y-%m-%d} ({DAYS_BACK} days)...")

page = 0
while page < MAX_PAGES:
    response = requests.get(
        URL, params={"sort": "date", "direction": "DESC", "page": page}, timeout=30
    )
    response.raise_for_status()
    releases = response.json()["results"]
    if not releases:
        print("No more results from the API.")
        break

    con.executemany(INSERT, [
        [r["uuid"], r["title"], r["body"], r["url"], int(r["date"]), json.dumps(r)]
        for r in releases
    ])

    oldest = datetime.fromtimestamp(min(int(r["date"]) for r in releases), tz=timezone.utc)
    if page % 10 == 0:
        print(f"  page {page}: reached {oldest:%Y-%m-%d}")
    if oldest < CUTOFF:
        print(f"Reached the cutoff at page {page}.")
        break

    page += 1
    time.sleep(1)   # be polite to the DOJ's server

after = con.execute("SELECT count(*) FROM raw_doj_press_releases").fetchone()[0]
con.close()
print(f"New releases saved: {after - before}  |  Total in database: {after}")