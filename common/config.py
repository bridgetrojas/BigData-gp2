"""
Configuration: reads API keys and paths from environment variables.
Owner: Zina Assali (D)

Contract:
    get(name) -> str | None      read a key from the environment (.env loaded via python-dotenv)
    ROOT, DATA_DIR, OUTPUT_DIR, CACHE_DIR   pathlib.Path constants

Keys: SOCRATA_APP_TOKEN, GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, SERPAPI_KEY.
Never print or display key values.
"""
