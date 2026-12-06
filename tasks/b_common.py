"""
Helpers shared by Task 4 and Task 8.
Owner: Akshay Arora (B)

fetch_json() caches every response with its retrieval time. It can be replaced by
common.cache.cached_get once that is written.
"""
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / "cache"
OUTPUT_DIR = ROOT / "output"
HEADERS = {"User-Agent": "SafeStay-CS4371-Group44"}
# (connect, read) seconds. A slow or dead service must not hold up a search for minutes.
TIMEOUT = (5, 20)
_last_call = {}


def fetch_json(url, params=None, refresh=False, cache_only=False):
    """Return (data, meta). Uses the cache unless refresh=True; falls back to the cache if a call fails.

    The web app's sidebar switches work here too: SAFESTAY_OFFLINE=1 (or cache_only=True) answers
    from the cache only, and SAFESTAY_FORCE_LIVE=xotelo forces live calls to hosts containing "xotelo".
    """
    host = urlparse(url).netloc
    offline = cache_only or os.environ.get("SAFESTAY_OFFLINE") == "1"
    forced = [s for s in os.environ.get("SAFESTAY_FORCE_LIVE", "").split(",") if s.strip()]
    if any(s.strip() in host for s in forced):
        refresh = True
    key = hashlib.sha256(json.dumps([url, params], sort_keys=True).encode()).hexdigest()[:24]
    path = CACHE_DIR / host / f"{key}.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def from_cache(fallback=False):
        return saved["data"], {"source": "cache", "retrieved_at": saved["retrieved_at"],
                               "fallback": fallback}

    if saved and (not refresh or offline):
        return from_cache()
    if offline:
        raise RuntimeError(f"{host}: offline (cache only) and no cached response")
    try:
        wait = 1.1 - (time.time() - _last_call.get(host, 0))  # at least 1 s between calls
        if wait > 0:
            time.sleep(wait)
        _last_call[host] = time.time()
        reply = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
        reply.raise_for_status()
        data = reply.json()
        if isinstance(data, dict) and data.get("error"):
            raise RuntimeError(f"{host} returned an error: {data['error']}")
    except (requests.RequestException, ValueError, RuntimeError) as err:
        if saved:
            print(f"WARNING: {host} failed ({err}). Using cached copy ({age(saved['retrieved_at'])} old).")
            return from_cache(fallback=True)
        raise
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"url": url, "params": params, "retrieved_at": now, "data": data}), encoding="utf-8")
    return data, {"source": "live", "retrieved_at": now}


def age(timestamp):
    hours = (datetime.now(timezone.utc) - datetime.fromisoformat(timestamp)).total_seconds() / 3600
    return f"{hours:.1f} hours" if hours < 48 else f"{hours / 24:.1f} days"


def monthly_incidents(month):
    """Average reported incidents per neighbourhood in this month over 2022-2024."""
    df = pd.read_parquet(OUTPUT_DIR / "neighbourhood_month.parquet")
    totals = df[df["month"] == month].groupby("neighbourhood")["total_incidents"].sum()
    # Divide by 3 years, so a month with no row counts as zero.
    return (totals / 3).reindex(sorted(df["neighbourhood"].unique()), fill_value=0)
