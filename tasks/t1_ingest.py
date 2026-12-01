"""
Task 1 - Ingest SF incident reports 2022-2024 (Socrata wg3w-h783).
Pages through the API with $limit/$offset and saves raw Parquet to data/raw/ (not submitted).
Needs SOCRATA_APP_TOKEN set in the environment or .env. SF has no demographic fields;
an explicit column list keeps them out anyway.
"""
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

BASE_URL = "https://data.sf.gov/resource/wg3w-h783.json"
START = "2022-01-01T00:00:00"
END = "2024-12-31T23:59:59"
PAGE_SIZE = 50_000          #SODA 2.x max per request with an app token
RAW_DIR = Path("data/raw")

#Only the columns we need downstream. Requesting them explicitly keeps
#pages schema-consistent (Socrata omits null keys from JSON rows).
COLUMNS = [
    "row_id", "incident_id", "incident_number", "incident_code",
    "incident_datetime", "incident_date", "incident_year",
    "report_datetime", "report_type_code",
    "incident_category", "incident_subcategory", "incident_description",
    "resolution", "police_district", "analysis_neighborhood",
    "latitude", "longitude",
]

#Safety net (required for NYC; harmless for SF)
DEMOGRAPHIC_PATTERNS = ("race", "sex", "age_group", "_age", "gender")


def drop_demographics(df: pd.DataFrame) -> pd.DataFrame:
    bad = [c for c in df.columns if any(p in c.lower() for p in DEMOGRAPHIC_PATTERNS)]
    if bad:
        print(f"  dropping demographic columns: {bad}")
    return df.drop(columns=bad)


def fetch_page(session: requests.Session, offset: int, retries: int = 5) -> list:
    params = {
        "$select": ",".join(COLUMNS),
        "$where": f"incident_datetime between '{START}' and '{END}'",
        "$order": "row_id",          #stable ordering is required for $offset paging
        "$limit": PAGE_SIZE,
        "$offset": offset,
    }
    for attempt in range(1, retries + 1):
        try:
            r = session.get(BASE_URL, params=params, timeout=120)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            wait = 2 ** attempt
            print(f"  offset {offset}: attempt {attempt} failed ({e}); retrying in {wait}s")
            time.sleep(wait)
    raise RuntimeError(f"Giving up on offset {offset}")


def main():
    token = os.environ.get("SOCRATA_APP_TOKEN")
    if not token:
        print("WARNING: SOCRATA_APP_TOKEN not set - requests will be heavily throttled.",
              file=sys.stderr)

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for old in RAW_DIR.glob("page_*.parquet"):
        old.unlink()

    session = requests.Session()
    if token:
        session.headers["X-App-Token"] = token

    offset, page, total = 0, 0, 0
    while True:
        rows = fetch_page(session, offset)
        if not rows:
            break
        df = pd.DataFrame(rows).reindex(columns=COLUMNS)   #same schema every page
        df = drop_demographics(df).astype("string")        #keep raw as text; typed in t1_clean
        out = RAW_DIR / f"page_{page:04d}.parquet"
        df.to_parquet(out, index=False)
        total += len(df)
        print(f"page {page:3d}  offset {offset:>8,}  rows {len(df):>6,}  cumulative {total:>9,}  -> {out}")
        if len(rows) < PAGE_SIZE:
            break
        offset += PAGE_SIZE
        page += 1

    print(f"\nDone. {total:,} raw rows saved to {RAW_DIR}/")


if __name__ == "__main__":
    main()
