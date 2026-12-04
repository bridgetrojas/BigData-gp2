"""
Disk cache for every API response.
Owner: Zina Assali (D)

Contract:
    cached_get(url, params=None, headers=None, max_age_hours=None, service=None) -> (data, meta)
    cached_post(url, json_body=None, data=None, params=None, headers=None,
                max_age_hours=None, service=None) -> (data, meta)
        meta = {"source": "live" | "cache", "retrieved_at": ISO timestamp (UTC),
                "age_hours": float, "service": str, "error": str (only when a call failed)}

    Saves every response under cache/<service>/<hash>.json with the time it was received.
    Waits at least 1 second between calls to the same host.
    If the service fails, returns the cached copy and says so (meta["source"] == "cache" and
    meta["error"] is set). If there is no cached copy either, raises ServiceUnavailable.

    max_age_hours:
        None -> reuse a saved response whenever one exists (never call again)
        0    -> always call the service (used for the live hotel search in the demo);
                the saved copy is still the fallback if the call fails
        N    -> reuse the saved response if it is younger than N hours

    Offline mode: set SAFESTAY_OFFLINE=1 to answer from the cache only (demo backup if Wi-Fi fails).
    Force live:   set SAFESTAY_FORCE_LIVE=xotelo (comma-separated service names) to treat every
                  call to those services as max_age_hours=0. The app's "Hotel prices: live" switch
                  sets this, so the demo can show a live search and then the same search from cache.

    describe(meta) -> "live, retrieved 2026-12-03 18:02 UTC" / "cached, 5.1 hours old"
    STATS, reset_stats()  counters of live calls / cache hits, used by Task 7.

API keys: headers are never saved. Query parameters that carry keys (key, api_key, $$app_token, ...)
are left out of both the cache key and the saved file, and any key value that still appears in a
saved response is replaced by "***".
"""
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests

from common import config

MIN_GAP_SECONDS = 1.0
SECRET_PARAMS = {"key", "api_key", "apikey", "token", "app_token", "$$app_token", "access_token"}
USER_AGENT = "SafeStay/1.0 (CS4371 Group 44 student project; San Francisco)"

STATS = {"live_calls": 0, "cache_hits": 0, "fallbacks": 0}
_last_call = {}  # host -> time.monotonic() of the previous call


class ServiceUnavailable(RuntimeError):
    """The service failed and there is no cached copy to fall back on."""


def reset_stats():
    for k in STATS:
        STATS[k] = 0


# --------------------------------------------------------------------------- helpers

def _now():
    return datetime.now(timezone.utc)


def _service_name(url):
    host = urlparse(url).hostname or "other"
    parts = [p for p in host.split(".") if p not in ("www", "api", "data", "com", "org", "gov", "de", "ai", "io")]
    return parts[0] if parts else host


def _public_params(params):
    return {k: v for k, v in (params or {}).items() if k.lower() not in SECRET_PARAMS}


def _cache_path(service, method, url, params, body):
    blob = json.dumps({"m": method, "u": url, "p": _public_params(params), "b": body},
                      sort_keys=True, default=str)
    digest = hashlib.sha256(blob.encode()).hexdigest()[:24]
    return config.CACHE_DIR / service / f"{digest}.json"


def _scrub(text):
    for secret in config.secret_values():
        text = text.replace(secret, "***")
    return text


def _age_hours(retrieved_at):
    then = datetime.fromisoformat(retrieved_at)
    return round((_now() - then).total_seconds() / 3600, 2)


def _read(path):
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        return record
    except (OSError, ValueError):
        return None


def _write(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(_scrub(json.dumps(record, indent=1, default=str)), encoding="utf-8")
    os.replace(tmp, path)


def _throttle(url):
    host = urlparse(url).hostname or ""
    last = _last_call.get(host)
    if last is not None:
        wait = MIN_GAP_SECONDS - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
    _last_call[host] = time.monotonic()


def _meta(record, source, service, error=None):
    meta = {"source": source, "retrieved_at": record["retrieved_at"],
            "age_hours": _age_hours(record["retrieved_at"]), "service": service}
    if error:
        meta["error"] = error
    return meta


def describe(meta):
    """Short human label for a meta dict, shown next to every price on screen."""
    if not meta or not meta.get("retrieved_at"):
        return "retrieval time unknown"
    then = datetime.fromisoformat(str(meta["retrieved_at"]))
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    when = then.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    if meta.get("source") == "live":
        return f"live, retrieved {when}"
    age = meta.get("age_hours")
    if age is None:
        age = (_now() - then).total_seconds() / 3600
    age_txt = f"{age * 60:.0f} minutes" if age < 1 else (f"{age:.1f} hours" if age < 48 else f"{age / 24:.1f} days")
    label = f"cached, retrieved {when} ({age_txt} old)"
    if meta.get("error"):
        label += " - live service did not answer"
    return label


# --------------------------------------------------------------------------- main entry

def _request(method, url, params=None, headers=None, json_body=None, data=None,
             max_age_hours=None, service=None, timeout=60):
    service = service or _service_name(url)
    body = json_body if json_body is not None else data
    path = _cache_path(service, method, url, params, body)
    saved = _read(path)
    offline = os.environ.get("SAFESTAY_OFFLINE") == "1"
    if service in os.environ.get("SAFESTAY_FORCE_LIVE", "").split(","):
        max_age_hours = 0

    # 1. reuse the saved copy if it is fresh enough
    if saved and (offline or max_age_hours is None or
                  (max_age_hours > 0 and _age_hours(saved["retrieved_at"]) <= max_age_hours)):
        STATS["cache_hits"] += 1
        return saved["data"], _meta(saved, "cache", service)

    if offline:
        raise ServiceUnavailable(f"{service}: offline mode and no cached response")

    # 2. call the service
    error = None
    try:
        _throttle(url)
        STATS["live_calls"] += 1
        hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
        resp = requests.request(method, url, params=params, headers=hdrs,
                                json=json_body, data=data, timeout=timeout)
        if resp.status_code >= 400:
            error = f"HTTP {resp.status_code}: {resp.text[:200]}"
        else:
            try:
                payload = resp.json()
            except ValueError:
                payload = resp.text
            record = {"retrieved_at": _now().isoformat(timespec="seconds"), "service": service,
                      "method": method, "url": url, "params": _public_params(params),
                      "request_body": body, "status": resp.status_code, "data": payload}
            _write(path, record)
            return payload, _meta(record, "live", service)
    except requests.RequestException as exc:
        error = f"{type(exc).__name__}: {exc}"

    # 3. the call failed: fall back to the saved copy, whatever its age
    error = _scrub(error)
    if saved:
        STATS["fallbacks"] += 1
        return saved["data"], _meta(saved, "cache", service, error=error)
    raise ServiceUnavailable(f"{service} failed and nothing is cached: {error}")


def cached_get(url, params=None, headers=None, max_age_hours=None, service=None, timeout=60):
    return _request("GET", url, params=params, headers=headers,
                    max_age_hours=max_age_hours, service=service, timeout=timeout)


def cached_post(url, json_body=None, data=None, params=None, headers=None,
                max_age_hours=None, service=None, timeout=120):
    return _request("POST", url, params=params, headers=headers, json_body=json_body, data=data,
                    max_age_hours=max_age_hours, service=service, timeout=timeout)
