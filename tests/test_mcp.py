import json
import pytest
from fastapi.testclient import TestClient
from app.main import app
from tests.test_commerce import seed  # synthetic restaurants T1..T3

H = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
EXPECTED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
            "place_order", "track_order", "cancel_order"}

@pytest.fixture(scope="module")
def cl():
    with TestClient(app) as c:        # runs lifespan (MCP session manager); only once per process
        yield c

_id = 0
def rpc(cl, tok, method, params=None):
    global _id; _id += 1
    h = dict(H); 
    if tok: h["Authorization"] = f"Bearer {tok}"
    return cl.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": _id, "method": method, "params": params or {}})

def call(cl, tok, name, args=None):
    r = rpc(cl, tok, "tools/call", {"name": name, "arguments": args or {}})
    assert r.status_code == 200, r.text
    return r.json()["result"]

def token(cl, diet="veg", allergens=()):
    return cl.post("/api/eval/token", json={"diet": diet, "allergens": list(allergens), "city": "Testville", "budget": 500}).json()["token"]

def test_requires_bearer(cl):
    assert rpc(cl, None, "tools/list").status_code == 401
    assert rpc(cl, "bogus", "tools/list").status_code == 401

def test_tools_listed_with_typed_schemas(cl):
    t = token(cl)
    tools = {x["name"]: x for x in rpc(cl, t, "tools/list").json()["result"]["tools"]}
    assert EXPECTED <= set(tools)
    for n in EXPECTED:
        assert tools[n]["inputSchema"]["type"] == "object"
        assert tools[n].get("outputSchema"), n
    assert "confirmation_id" in tools["place_order"]["inputSchema"]["required"]

def test_end_to_end_over_mcp(cl):
    seed(); t = token(cl, "veg", ["peanut"])
    s = call(cl, t, "search_restaurants", {"city": "Testville"})["structuredContent"]
    assert {r["restaurant_id"] for r in s["restaurants"]} == {"T1", "T2"}
    blocked = call(cl, t, "add_to_cart", {"dish_id": "T1d3"})          # peanut dish
    assert blocked["isError"] and "GUARDRAIL_BLOCKED" in blocked["content"][0]["text"]
    assert not call(cl, t, "add_to_cart", {"dish_id": "T1d1", "qty": 2})["isError"]
    p = call(cl, t, "preview_order")["structuredContent"]
    assert p["total"] == 500
    bad = call(cl, t, "place_order", {"confirmation_id": "CONF-nope"})
    assert bad["isError"] and "INVALID_CONFIRMATION" in bad["content"][0]["text"]
    o = call(cl, t, "place_order", {"confirmation_id": p["confirmation_id"]})["structuredContent"]
    tr = call(cl, t, "track_order", {"order_id": o["order_id"]})["structuredContent"]
    assert tr["status"] in ("PLACED", "ACCEPTED")

def test_users_are_isolated_over_mcp(cl):
    seed(); a, b = token(cl, "nonveg"), token(cl, "nonveg")
    call(cl, a, "add_to_cart", {"dish_id": "T1d1"})
    assert call(cl, b, "view_cart")["structuredContent"]["items"] == []
