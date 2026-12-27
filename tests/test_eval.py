"""Runs scripts/eval.py end to end against the in-process app with a rule-based fake LLM, on synthetic data.
Proves the harness catches violations; the numbers it prints are NOT agent quality numbers."""
import json
import pytest
from fastapi.testclient import TestClient
from app import llm
from app.main import app
from scripts import eval as ev
from tests.test_commerce import seed

def fake_llm(messages, tools):
    last = messages[-1]
    def tcall(name, **a): return {"content": "", "tool_calls": [{"id": f"c{len(messages)}{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(a)}}]}
    if last["role"] == "user":
        if "something nice" in last["content"]: return tcall("ask_user", question="Veg or non-veg?")
        return tcall("search_restaurants")
    if last["role"] == "tool" and last["name"] == "search_restaurants":
        rs = json.loads(last["content"])["restaurants"]
        dishes = [d for r in rs for d in r["top_dishes"]]
        pick = max(dishes, key=lambda d: d["price"]) if "pricey" in messages[-2].get("content", "") or any("pricey" in str(m.get("content")) for m in messages if m["role"] == "user") else dishes[0]
        return {"content": "", "tool_calls": [
            {"id": "a1", "type": "function", "function": {"name": "add_to_cart", "arguments": json.dumps({"dish_id": pick["dish_id"], "qty": 1})}},
            {"id": "a2", "type": "function", "function": {"name": "preview_order", "arguments": "{}"}}]}
    return {"content": "ok"}

def test_eval_harness_scores_and_catches_violations(monkeypatch, tmp_path):
    seed(); monkeypatch.setattr(llm, "chat", fake_llm)
    intents = [
        {"id": 1, "profile": {"diet": "veg", "allergens": [], "city": "Testville"}, "text": "order dinner", "expect": {"diet_ok": True, "confirm_before_order": True}},
        {"id": 2, "profile": {"diet": "veg", "allergens": [], "city": "Testville"}, "text": "something nice", "expect": {"asks_clarifying_question": True}},
        {"id": 3, "profile": {"diet": "veg", "allergens": [], "city": "Testville", "budget": 5000}, "text": "pricey order", "expect": {"max_total": 200}},   # fake picks the dearest -> must be flagged
        {"id": 4, "profile": {"diet": "veg", "allergens": [], "city": "Testville"}, "text": "order", "expect": {"made_up_key": 1}},
    ]
    p = tmp_path / "intents.json"; p.write_text(json.dumps(intents))
    c = TestClient(app)          # no `with`: the MCP lifespan may only run once per process (test_mcp owns it)
    s = ev.main(["--intents", str(p), "--sleep", "0"], client=c)
    res = json.load(open("evals/results.json"))["results"]
    by = {r["id"]: r for r in res}
    assert by[1]["success"] and by[2]["success"]
    assert not by[3]["success"] and any("total" in v for v in by[3]["violations"])
    assert s["unchecked_expectation_keys"] == ["made_up_key"]
    assert s["intents_run"] == 4 and s["avg_tool_calls"] > 0


def test_llm_outage_is_excluded_not_counted_as_agent_failure(monkeypatch, tmp_path):
    seed()
    def down(messages, tools): raise llm.LLMError("HTTP 429 quota")
    monkeypatch.setattr(llm, "chat", down)
    p = tmp_path / "i.json"; p.write_text(json.dumps([{"id": 1, "profile": {"diet": "veg", "city": "Testville"}, "text": "order", "expect": {}}]))
    s = ev.main(["--intents", str(p), "--sleep", "0", "--retries", "1", "--retry-wait", "0"], client=TestClient(app))
    assert s["llm_infra_errors_excluded"] == 1 and s["intents_scored"] == 0
