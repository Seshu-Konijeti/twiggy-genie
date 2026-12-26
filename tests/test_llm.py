import pytest, httpx
from app import llm

class R:
    def __init__(self, code, body=None): self.status_code, self._b, self.text = code, body or {}, str(code)
    def json(self): return self._b

OK = R(200, {"choices": [{"message": {"content": "hi"}}]})

def setup(monkeypatch, calls):
    monkeypatch.setenv("LLM_API_KEY", "k"); monkeypatch.setattr(llm, "BACKOFF", (0, 0))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    def post(url, headers=None, json=None, timeout=None):
        calls.append(json["model"]); return calls_resp.pop(0)
    monkeypatch.setattr(llm.httpx, "post", post)

def test_retries_503_then_succeeds(monkeypatch):
    global calls_resp; calls_resp = [R(503), R(503), OK]; calls = []
    setup(monkeypatch, calls); monkeypatch.setenv("LLM_MODEL", "m1")
    assert llm.chat([], [])["content"] == "hi" and calls == ["m1"] * 3

def test_falls_back_to_second_model(monkeypatch):
    global calls_resp; calls_resp = [R(503)] * 3 + [OK]; calls = []
    setup(monkeypatch, calls); monkeypatch.setenv("LLM_MODEL", "m1"); monkeypatch.setenv("LLM_FALLBACK_MODEL", "m2")
    assert llm.chat([], [])["content"] == "hi" and calls == ["m1"] * 3 + ["m2"]

def test_bad_request_not_retried(monkeypatch):
    global calls_resp; calls_resp = [R(404)]; calls = []
    setup(monkeypatch, calls); monkeypatch.setenv("LLM_MODEL", "m1"); monkeypatch.delenv("LLM_FALLBACK_MODEL", raising=False)
    with pytest.raises(llm.LLMError): llm.chat([], [])
    assert calls == ["m1"]
