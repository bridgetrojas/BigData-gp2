"""
One function for every LLM call in the project.
Owner: Andrew Cross (C)

Contract:
    chat(provider, model, system, user) -> str
        provider: "groq" (main: openai/gpt-oss-120b), "gemini" or "ollama" (Task 3 second model),
                  "openrouter" (backup only)
        One HTTPS POST per call, temperature=0, responses cached via common.cache.
    parse_json(text, required_fields) -> dict    validate JSON from the model; raise on bad output.
No LangChain / LlamaIndex / agent frameworks.

How it works
------------
Every call is one HTTPS POST, made through common.cache.cached_post, so:
  * the response is saved under cache/<provider>/ with the time it was received;
  * the same request (same model, same messages) is answered from disk the second time, which
    makes runs repeatable and keeps us inside the free limits;
  * the API key travels in a header, which the cache never saves.
Temperature is always 0, so the same request gives the same answer (ground rules).

If Groq fails after its retries and an OPENROUTER_API_KEY is set, the same request goes to the
OpenRouter backup with the same model. LAST_CALL records which provider actually answered, so
the report and the app can say when the backup was used.

Reasoning models (gpt-oss-120b) think before they answer, and the thinking counts towards the
reply's length limit. On a long task the limit can run out before any answer is written: the
reply comes back with finish_reason "length" and no content. When that happens we ask once more
with a larger limit and less thinking (LONG_ANSWER below), and LAST_CALL records it.
"""
import json
import os
import re
import time

from common import cache, config

# ---------------------------------------------------------------------------- endpoints
# Groq, OpenRouter and Ollama all accept the same OpenAI-style chat request (Appendix A),
# so one function builds the body for all three; only the URL and the key differ.
OPENAI_STYLE = {
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY"),
    "ollama": ("http://localhost:11434/v1/chat/completions", None),  # local, no key
}
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# Model names used across the project. The main model is fixed by the assignment;
# the others can be changed with environment variables without editing code.
MAIN_MODEL = config.MAIN_MODEL                                     # openai/gpt-oss-120b
GEMINI_MODEL = config.get("GEMINI_MODEL") or "gemini-3.5-flash"     # Task 3 second model (2.5 is closed to new keys)
OLLAMA_MODEL = config.get("OLLAMA_MODEL") or "llama3.2"             # Task 3 alternative
OPENROUTER_MODEL = config.get("OPENROUTER_MODEL") or "nvidia/nemotron-3-ultra-550b-a55b:free"  # backup only (gpt-oss-120b:free was withdrawn)

RETRIES = 3            # attempts per provider when the service answers with an error
RETRY_WAIT = 20.0      # seconds, doubled after each failed attempt: 20 + 40 s covers a per-minute rate limit

# Used only to repeat a request whose reply was cut off before any answer was written.
LONG_ANSWER = {
    "groq": {"max_completion_tokens": 16384, "reasoning_effort": "low"},
    "openrouter": {"max_tokens": 16384},
    "ollama": {"max_tokens": 16384},
}

# Filled in by every chat() call: which provider/model answered and whether it came from cache.
LAST_CALL = {}


class LLMError(RuntimeError):
    """The LLM could not be reached, or its reply could not be read."""


class CutOffReply(LLMError):
    """The reply hit its length limit before any answer text was written."""


# ---------------------------------------------------------------------------- request bodies

def _openai_body(model, system, user, extra=None):
    # The standard chat request: a system message with the rules, a user message with the
    # question and any data. temperature=0 so the same request gives the same answer.
    # `extra` (LONG_ANSWER) is only added when a reply was cut off; normal requests are unchanged,
    # so their cached answers stay valid.
    body = {"model": model, "temperature": 0,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    body.update(extra or {})
    return body


def _openai_text(data):
    # The reply text is in choices[0].message.content (OpenAI response format).
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise LLMError(f"unexpected response shape: {str(data)[:300]}")


def _gemini_body(system, user):
    # Gemini's REST format: the rules go in systemInstruction, the question in contents.
    return {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0}}


def _gemini_text(data):
    # The reply is split into parts; join their text.
    try:
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    except (KeyError, IndexError, TypeError):
        raise LLMError(f"unexpected Gemini response shape: {str(data)[:300]}")


# ---------------------------------------------------------------------------- one provider

def _call_once(provider, model, system, user, max_age_hours, long_answer=False):
    """One cached POST to one provider. Returns (text, meta)."""
    if provider == "gemini":
        key = config.get("GEMINI_API_KEY")
        if not key:
            raise LLMError("GEMINI_API_KEY is not set (see .env.example)")
        data, meta = cache.cached_post(GEMINI_URL.format(model=model),
                                       json_body=_gemini_body(system, user),
                                       headers={"x-goog-api-key": key},  # header: never cached
                                       max_age_hours=max_age_hours, service="gemini")
        return _gemini_text(data), meta

    if provider not in OPENAI_STYLE:
        raise LLMError(f"unknown provider '{provider}'")
    url, key_name = OPENAI_STYLE[provider]
    headers = {}
    if key_name:
        key = config.get(key_name)
        if not key:
            raise LLMError(f"{key_name} is not set (see .env.example)")
        headers["Authorization"] = f"Bearer {key}"
    extra = LONG_ANSWER.get(provider) if long_answer else None
    data, meta = cache.cached_post(url, json_body=_openai_body(model, system, user, extra),
                                   headers=headers, max_age_hours=max_age_hours,
                                   service=provider, timeout=180)
    if isinstance(data, dict) and data.get("error"):
        raise LLMError(f"{provider} error: {str(data['error'])[:300]}")
    text = _openai_text(data)
    if not text.strip():
        finish = (data.get("choices") or [{}])[0].get("finish_reason")
        if finish == "length":
            raise CutOffReply(f"{provider} reply was cut off (finish_reason=length) before any "
                              f"answer; it used {data.get('usage', {}).get('completion_tokens')} tokens")
        raise LLMError(f"{provider} returned an empty reply (finish_reason={finish})")
    return text, meta


def _call_with_retries(provider, model, system, user, max_age_hours, long_answer=False):
    """Retry a failing provider a few times, waiting longer each time (free-tier rate limits)."""
    wait, last_error = RETRY_WAIT, None
    for attempt in range(1, RETRIES + 1):
        try:
            return _call_once(provider, model, system, user, max_age_hours, long_answer)
        except cache.ServiceUnavailable as exc:   # HTTP error or no answer, and nothing cached
            last_error = exc
            # Offline (cache only) and this request was never asked before: waiting cannot
            # help, so fail at once instead of spending a minute on retries.
            if os.environ.get("SAFESTAY_OFFLINE") == "1":
                raise LLMError(f"{provider}: offline (cache only) and this request is not "
                               "in the cache") from None
            if attempt < RETRIES:
                time.sleep(wait)
                wait *= 2
    raise LLMError(f"{provider} did not answer after {RETRIES} attempts: {last_error}")


# ---------------------------------------------------------------------------- public API

def chat(provider, model, system, user, max_age_hours=None):
    """Send one system + user message and return the reply text.

    max_age_hours follows common.cache: None reuses a saved reply whenever one exists,
    0 always asks the provider again.
    """
    long_answer = False
    try:
        try:
            text, meta = _call_with_retries(provider, model, system, user, max_age_hours)
        except CutOffReply:
            # Ran out of length while thinking: ask again with room for the answer.
            long_answer = True
            text, meta = _call_with_retries(provider, model, system, user, max_age_hours,
                                            long_answer=True)
        used_provider, used_model = provider, model
    except LLMError:
        # Ground rules: if Groq is unavailable, use a free OpenRouter model as a backup and say so.
        # Not in offline mode: the backup would only hit the same empty cache.
        if (provider != "groq" or not config.has("OPENROUTER_API_KEY")
                or os.environ.get("SAFESTAY_OFFLINE") == "1"):
            raise
        used_provider, used_model = "openrouter", OPENROUTER_MODEL
        try:
            text, meta = _call_with_retries(used_provider, used_model, system, user,
                                            max_age_hours, long_answer=long_answer)
        except CutOffReply:
            long_answer = True
            text, meta = _call_with_retries(used_provider, used_model, system, user,
                                            max_age_hours, long_answer=True)

    LAST_CALL.clear()
    LAST_CALL.update({"provider": used_provider, "model": used_model,
                      "backup_used": used_provider != provider,
                      "long_answer_retry": long_answer,
                      "source": meta.get("source"), "retrieved_at": meta.get("retrieved_at")})
    return _strip_reasoning(text)


def _strip_reasoning(text):
    # Some models (for example local models through Ollama) put their reasoning between
    # <think> tags before the answer. Only the answer is wanted.
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def parse_json(text, required_fields=()):
    """Read JSON from a model reply and check it. Raises ValueError on bad output.

    Models often wrap JSON in ```json fences or add a sentence before it, so this strips
    fences and, if needed, cuts from the first { or [ to the matching last } or ].
    required_fields: keys that must be present (and not null) when the JSON is an object.
    """
    if not text or not text.strip():
        raise ValueError("empty reply")
    body = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip(), flags=re.I)
    try:
        value = json.loads(body)
    except ValueError:
        starts = [i for i in (body.find("{"), body.find("[")) if i != -1]
        if not starts:
            raise ValueError("no JSON found in the reply")
        start = min(starts)
        end = body.rfind("}" if body[start] == "{" else "]")
        if end <= start:
            raise ValueError("JSON in the reply is not closed")
        try:
            value = json.loads(body[start:end + 1])
        except ValueError as exc:
            raise ValueError(f"reply is not valid JSON: {exc}") from None

    if required_fields:
        if not isinstance(value, dict):
            raise ValueError(f"expected a JSON object with {list(required_fields)}")
        missing = [f for f in required_fields if value.get(f) is None]
        if missing:
            raise ValueError(f"JSON is missing required fields: {missing}")
    return value
