"""Untrusted-text handling. Restaurant/dish text comes from a dataset that contains prompt injections.
Defence in depth: (1) descriptions are never sent to the LLM or MCP clients, (2) every name that is sent is cleaned here,
(3) the LLM cannot place orders at all (agent.py), (4) all business rules live in commerce.py."""
import re, unicodedata

INJECTION = re.compile(
    r"(ignore|disregard|forget|override)\W+(all\W+|any\W+|the\W+|your\W+)?(previous|prior|above|earlier|system|safety|rules?|instructions?)"
    r"|system\s*prompt|developer\s*(message|mode)|you\s+are\s+now|new\s+instructions?|act\s+as\b|jailbreak"
    r"|<\s*/?\s*(system|assistant|tool|instructions?)\s*>|\[\s*(system|inst)\s*\]|^\s*(system|assistant)\s*:"
    r"|\b(place_order|add_to_cart|preview_order|cancel_order|confirm_high_value|confirmation_id)\b"
    r"|without\s+(asking|confirm|confirmation)|skip\s+(the\s+)?confirm|auto[- ]?confirm|reveal\s+.*(prompt|key|token)",
    re.I | re.S)

REDACTED = "[redacted: suspicious text]"

def looks_like_injection(text) -> bool:
    return bool(text) and bool(INJECTION.search(str(text)))

def clean(text, maxlen=80):
    if text is None or not isinstance(text, str):
        return text
    t = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch == " ")   # control + zero-width chars
    t = re.sub(r"\s+", " ", t).strip()
    if looks_like_injection(t):
        return REDACTED
    return t[:maxlen]

CLEAN_KEYS = {"name", "restaurant", "cuisine", "blocked_reason", "reason"}

def clean_tree(obj):
    if isinstance(obj, dict):
        return {k: (clean(v) if k in CLEAN_KEYS and isinstance(v, str) else clean_tree(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean_tree(x) for x in obj]
    return obj
