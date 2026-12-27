import json
import pytest
from fastapi.testclient import TestClient
from app import agent, commerce as cm, db
from app.main import app
from app.security import user_from_token
from tests.test_commerce import seed

c = TestClient(app)

@pytest.fixture(autouse=True)
def _s():
    seed(); agent.SESSIONS.clear()

def mk(diet="veg", allergens=(), budget=500):
    t = c.post("/api/eval/token", json={"diet": diet, "allergens": list(allergens), "city": "Testville", "budget": budget}).json()["token"]
    return user_from_token(t)

def tc(name, **args):
    return {"id": f"x_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}

class Script:
    def __init__(self, *msgs): self.msgs = list(msgs)
    def __call__(self, messages, tools):
        assert self.msgs, "LLM called more than scripted"
        return self.msgs.pop(0)

def no_llm(messages, tools):
    raise AssertionError("LLM must not be called here")

def orders(u):
    k = db.conn(); n = k.execute("SELECT count(*) FROM orders WHERE user_id=?", (u["id"],)).fetchone()[0]; k.close(); return n

def test_never_orders_without_yes_then_places_on_yes():
    u = mk()
    r = agent.chat(u, "get me two paneer tikka", Script({"content": "", "tool_calls": [tc("add_to_cart", dish_id="T1d1", qty=2), tc("preview_order")]}))
    assert r["awaiting_confirmation"] and "Total: Rs 500" in r["reply"] and orders(u) == 0
    r2 = agent.chat(u, "yes", no_llm)
    assert r2["order"]["order_id"].startswith("ORD-") and orders(u) == 1

def test_high_value_needs_two_yes():
    u = mk(budget=5000)
    agent.chat(u, "banquet", Script({"content": "", "tool_calls": [tc("add_to_cart", dish_id="T1d6"), tc("preview_order")]}))
    r = agent.chat(u, "yes", no_llm)
    assert r["order"] is None and "above Rs 2000" in r["reply"] and orders(u) == 0
    assert agent.chat(u, "yes", no_llm)["order"] and orders(u) == 1

def test_no_cancels_and_other_text_goes_to_llm():
    u = mk()
    agent.chat(u, "x", Script({"content": "", "tool_calls": [tc("add_to_cart", dish_id="T1d1"), tc("preview_order")]}))
    assert agent.chat(u, "no", no_llm)["order"] is None and orders(u) == 0
    agent.chat(u, "x", Script({"content": "", "tool_calls": [tc("preview_order")]}))
    r = agent.chat(u, "make it two", Script({"content": "ok, updating"}))   # not a yes -> LLM handles it
    assert r["reply"] == "ok, updating" and orders(u) == 0

def test_llm_cannot_place_order_directly():
    u = mk()
    r = agent.chat(u, "order now", Script({"content": "", "tool_calls": [tc("place_order", confirmation_id="CONF-x")]}, {"content": "done?"}))
    assert orders(u) == 0 and r["trace"][0]["error"] == "UNKNOWN_TOOL"

def test_ask_user_ends_turn_with_one_question():
    u = mk()
    r = agent.chat(u, "something nice", Script({"content": "", "tool_calls": [tc("ask_user", question="Veg or spicy?")]}))
    assert r["reply"] == "Veg or spicy?" and not r["awaiting_confirmation"]

def test_guardrail_blocks_allergen_even_if_llm_tries():
    u = mk("veg", ["peanut"])
    r = agent.chat(u, "peanut chaat", Script({"content": "", "tool_calls": [tc("add_to_cart", dish_id="T1d3")]}, {"content": "That contains peanut, try Dosa instead."}))
    assert r["trace"][0]["error"] == "GUARDRAIL_BLOCKED" and cm.view_cart(u)["items"] == []

def test_yes_does_not_leak_between_users():
    a, b = mk(), mk()
    agent.chat(a, "x", Script({"content": "", "tool_calls": [tc("add_to_cart", dish_id="T1d1"), tc("preview_order")]}))
    assert agent.chat(b, "yes", Script({"content": "What would you like?"}))["order"] is None and orders(b) == 0

def test_accepts_odd_model_formats():
    u = mk()
    odd = {"content": [{"type": "text", "text": ""}], "tool_calls": [
        {"id": None, "type": "function", "function": {"name": "add_to_cart", "arguments": {"dish_id": "T1d1", "qty": 1}}},
        {"type": "function", "function": {"name": "preview_order", "arguments": None}}]}
    r = agent.chat(u, "x", Script(odd))
    assert r["awaiting_confirmation"] and "Total: Rs 250" in r["reply"]
    r2 = agent.chat(mk(), "hi", Script({"content": [{"type": "text", "text": "hello there"}]}))
    assert r2["reply"] == "hello there"
