import json, time
import pytest
from fastapi.testclient import TestClient
from app import commerce as cm, db
from app.main import app

c = TestClient(app)

def seed():
    k = db.conn()
    k.execute("DELETE FROM cart_items WHERE dish_id LIKE 'T%'")
    k.execute("DELETE FROM dishes WHERE id LIKE 'T%'"); k.execute("DELETE FROM restaurants WHERE id LIKE 'T%'")
    for rid, name, op, lat in [("T1", "Test Open", 1, 18.52), ("T2", "Test Open Two", 1, 18.53), ("T3", "Test Closed", 0, 18.54)]:
        k.execute("INSERT INTO restaurants VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (rid, name, "North Indian", 4.5, "Testville", lat, 73.85, None, op, "", "{}"))
    D = [("T1d1", "T1", "Paneer Tikka", "veg", 0, 2, [], 250, 15),
         ("T1d2", "T1", "Chicken Curry", "nonveg", 0, 3, [], 300, 20),
         ("T1d3", "T1", "Peanut Chaat", "veg", 0, 1, ["peanut"], 120, 10),
         ("T1d4", "T1", "Jain Dal", "veg", 1, 1, [], 180, 12),
         ("T1d5", "T1", "Egg Roll", "eggetarian", 0, 1, [], 150, 10),
         ("T1d6", "T1", "Banquet Platter", "veg", 0, 1, [], 2500, 25),
         ("T2d1", "T2", "Dosa", "veg", 0, 1, [], 100, 10),
         ("T3d1", "T3", "Closed Dish", "veg", 0, 1, [], 100, 10)]
    for i, rid, n, dt, j, sp, al, pr, pm in D:
        k.execute("INSERT INTO dishes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (i, rid, n, "North Indian", dt, j, sp, json.dumps(al), pr, pm, 4.0, "", "{}"))
    k.commit(); k.close()

@pytest.fixture(autouse=True)
def _seed():
    seed()

def user(diet="nonveg", allergens=(), budget=500):
    t = c.post("/api/eval/token", json={"diet": diet, "allergens": list(allergens), "city": "Testville", "budget": budget}).json()["token"]
    return {"Authorization": f"Bearer {t}"}

def add(h, dish, qty=1):
    return c.post("/api/cart/items", json={"dish_id": dish, "qty": qty}, headers=h)

def test_diet_and_allergen_blocked_in_code():
    assert add(user("veg"), "T1d2").json()["error"] == "GUARDRAIL_BLOCKED"
    assert add(user("veg", ["peanut"]), "T1d3").json()["error"] == "GUARDRAIL_BLOCKED"
    assert add(user("jain"), "T1d1").json()["error"] == "GUARDRAIL_BLOCKED"      # veg but not jain
    assert add(user("jain"), "T1d4").status_code == 200
    assert add(user("veg"), "T1d5").json()["error"] == "GUARDRAIL_BLOCKED"       # egg not allowed for veg
    assert add(user("eggetarian"), "T1d5").status_code == 200

def test_search_hides_unsafe_and_closed():
    h = user("veg", ["peanut"])
    res = c.get("/api/restaurants?city=Testville", headers=h).json()
    ids = {r["restaurant_id"] for r in res}
    assert "T3" not in ids and {"T1", "T2"} <= ids
    names = {d["name"] for r in res for d in r["top_dishes"]}
    assert "Chicken Curry" not in names and "Peanut Chaat" not in names
    assert all(r["eta_minutes"] > 0 for r in res)
    assert c.get("/api/restaurants?city=Testville&max_price=100", headers=h).json()[0]["restaurant_id"] == "T2"

def test_closed_restaurant_cannot_order():
    assert add(user(), "T3d1").json()["error"] == "RESTAURANT_CLOSED"

def test_single_restaurant_cart():
    h = user(); add(h, "T1d1")
    assert add(h, "T2d1").json()["error"] == "CART_OTHER_RESTAURANT"

def test_cannot_place_without_valid_confirmation():
    h = user(); add(h, "T1d1")
    r = c.post("/api/orders", json={"confirmation_id": "CONF-fake"}, headers=h)
    assert r.json()["error"] == "INVALID_CONFIRMATION"
    r = c.post("/api/orders", json={"confirmation_id": ""}, headers=h)
    assert r.json()["error"] == "INVALID_CONFIRMATION"

def test_full_flow_and_single_use():
    h = user(); add(h, "T1d1", 2)
    p = c.post("/api/orders/preview", headers=h).json()
    assert p["total"] == 500 and not p["requires_high_value_confirmation"]
    o = c.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()
    assert o["status"] == "PLACED" and o["order_id"].startswith("ORD-")
    again = c.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h)
    assert again.json()["error"] == "CONFIRMATION_USED"
    assert c.get("/api/cart", headers=h).json()["items"] == []

def test_confirmation_is_per_user_and_cart_bound():
    a, b = user(), user()
    add(a, "T1d1"); pa = c.post("/api/orders/preview", headers=a).json()
    add(b, "T1d1")
    assert c.post("/api/orders", json={"confirmation_id": pa["confirmation_id"]}, headers=b).json()["error"] == "INVALID_CONFIRMATION"
    add(a, "T1d4")                                        # cart changed after preview
    assert c.post("/api/orders", json={"confirmation_id": pa["confirmation_id"]}, headers=a).json()["error"] == "CART_CHANGED"

def test_expired_confirmation(monkeypatch):
    h = user(); add(h, "T1d1")
    p = c.post("/api/orders/preview", headers=h).json()
    k = db.conn(); k.execute("UPDATE confirmations SET expires_at=? WHERE id=?", (time.time() - 1, p["confirmation_id"])); k.commit(); k.close()
    assert c.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()["error"] == "CONFIRMATION_EXPIRED"

def test_high_value_needs_extra_confirmation():
    h = user(budget=5000); add(h, "T1d6")
    p = c.post("/api/orders/preview", headers=h).json()
    assert p["requires_high_value_confirmation"]
    r = c.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()
    assert r["error"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    ok = c.post("/api/orders", json={"confirmation_id": p["confirmation_id"], "confirm_high_value": True}, headers=h).json()
    assert ok["status"] == "PLACED"

def test_lifecycle_cancel_and_isolation(monkeypatch):
    h, other = user(), user()
    add(h, "T1d1"); p = c.post("/api/orders/preview", headers=h).json()
    oid = c.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()["order_id"]
    assert c.get(f"/api/orders/{oid}", headers=other).status_code == 404
    seen = []
    for speed in (1, 20, 60000):
        monkeypatch.setattr(cm, "SIM_SPEED", speed); k = db.conn()
        k.execute("UPDATE orders SET created_at=? WHERE id=?", (time.time() - 60 * (3 if speed == 20 else 1), oid)); k.commit(); k.close()
        seen.append(c.get(f"/api/orders/{oid}", headers=h).json()["status"])
    assert seen[0] == "PLACED" and seen[-1] == "DELIVERED"
    assert c.post(f"/api/orders/{oid}/cancel", headers=h).json()["error"] == "CANNOT_CANCEL"
    monkeypatch.setattr(cm, "SIM_SPEED", 1)
    add(h, "T1d1"); p = c.post("/api/orders/preview", headers=h).json()
    oid2 = c.post("/api/orders", json={"confirmation_id": p["confirmation_id"]}, headers=h).json()["order_id"]
    assert c.post(f"/api/orders/{oid2}/cancel", headers=h).json()["status"] == "CANCELLED"
