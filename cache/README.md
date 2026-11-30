# cache/

Saved API responses with the time they were received, written by `common/cache.py`, one subfolder per service.
Committed so teammates reuse responses instead of calling the APIs again, and submitted if under 200 MB.
Never put API keys in cached URLs or files.
