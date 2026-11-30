"""
Disk cache for every API response.
Owner: Zina Assali (D)

Contract:
    cached_get(url, params=None, headers=None, max_age_hours=None) -> (data, meta)
        meta = {"source": "live" | "cache", "retrieved_at": ISO timestamp}
    Saves every response under cache/<service>/ with the time it was received.
    Waits at least 1 second between calls to the same host.
    If the service fails, returns the cached copy and says so (meta["source"] == "cache").
"""
