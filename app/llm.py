"""One OpenAI-compatible chat client. Works with Gemini, Groq, OpenRouter by changing env vars:
LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, optional LLM_FALLBACK_MODEL (tried when the main model is overloaded)."""
import os, time
import httpx

class LLMError(Exception):
    pass

RETRY_CODES = (429, 500, 502, 503, 504)
BACKOFF = (2, 4, 8, 12)          # seconds between attempts on the same model

def _call(base, key, model, messages, tools):
    body = {"model": model, "messages": messages, "tools": tools, "tool_choice": "auto", "temperature": 0.2}
    if os.getenv("LLM_REASONING_EFFORT"):          # e.g. "low" for Gemini: much faster, enough for tool calling
        body["reasoning_effort"] = os.getenv("LLM_REASONING_EFFORT")
    last = "unknown error"
    for i in range(len(BACKOFF) + 1):
        try:
            r = httpx.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=body, timeout=60)
        except httpx.HTTPError as e:
            last = f"network error: {e}"
        else:
            if r.status_code < 400:
                j = r.json(); msg = j["choices"][0]["message"]; msg["_usage"] = j.get("usage") or {}
                return msg
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code not in RETRY_CODES:
                raise LLMError(f"{model} {last}")
        if i < len(BACKOFF):
            time.sleep(BACKOFF[i])
    raise LLMError(f"{model} {last}")

def chat(messages, tools):
    key = os.getenv("LLM_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not key:
        raise LLMError("LLM_API_KEY is not set (see README)")
    base = os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")
    main = os.getenv("LLM_MODEL", "gemini-3.6-flash")
    fallback = os.getenv("LLM_FALLBACK_MODEL", "").strip()
    try:
        return _call(base, key, main, messages, tools)
    except LLMError as e:
        if not fallback or fallback == main:
            raise
        try:
            return _call(base, key, fallback, messages, tools)
        except LLMError as e2:
            raise LLMError(f"main failed ({e}); fallback failed ({e2})")
