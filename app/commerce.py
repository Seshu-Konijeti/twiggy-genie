"""Commerce layer. Pure functions used by both the REST API and (Day 3) the MCP server.
All guardrails live here, in code, never in a prompt."""
import hashlib, json, math, os, secrets, time
from .db import conn

CONFIRM_TTL = int(os.getenv("CONFIRM_TTL_SECONDS", "300"))
HIGH_VALUE = 2000                                   # INR, ask again above this
SIM_SPEED = float(os.getenv("SIM_SPEED", "20"))     # simulated minutes per real minute
MAX_LINE_QTY = 50
ACTIVE = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY")


class GenieError(Exception):
    def __init__(self, code, message, status=400, **extra):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra

    def as_dict(self):
        return {"error": self.code, "message": self.message, **self.extra}


# ---------- helpers ----------
def _norm(a):
    a = str(a).strip().lower()
    return a[:-1] if len(a) > 3 and a.endswith("s") else a

def _allergens(raw):
    return {_norm(a) for a in json.loads(raw or "[]")}

def _km(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))

def _origin(c, city, lat, lng):
    if lat is not None and lng is not None:
        return lat, lng
    r = c.execute("SELECT AVG(lat), AVG(lng) FROM restaurants WHERE lower(city)=lower(?)", (city,)).fetchone()
    return (r[0], r[1]) if r and r[0] is not None else (None, None)

def _travel(rest, origin):
    if origin[0] is None or rest["lat"] is None:
        return 15, 0.0
    km = _km(origin[0], origin[1], rest["lat"], rest["lng"])
    return 5 + round(km * 3), round(km, 1)       # 5 min handover + ~20 km/h

def block_reason(user, d):
    """Why this dish must never reach this user's cart (None = fine)."""
    diet, dd = user["diet"], d["diet"]
    if diet == "jain" and (dd != "veg" or not d["jain"]):
        return "not Jain-friendly"
    if diet == "veg" and dd != "veg":
        return f"not vegetarian ({dd})"
    if diet == "eggetarian" and dd == "nonveg":
        return "contains non-veg"
    hit = _allergens(user["allergens"]) & _allergens(d["allergens"])
    if hit:
        return "contains allergen: " + ", ".join(sorted(hit))
    return None

def _dish(c, dish_id):
    d = c.execute("SELECT * FROM dishes WHERE id=?", (dish_id,)).fetchone()
    if not d:
        raise GenieError("DISH_NOT_FOUND", f"No dish {dish_id}", 404)
    return d

def _rest(c, rid):
    r = c.execute("SELECT * FROM restaurants WHERE id=?", (rid,)).fetchone()
    if not r:
        raise GenieError("RESTAURANT_NOT_FOUND", f"No restaurant {rid}", 404)
    return r


# ---------- search & menu ----------
def search_restaurants(user, q=None, cuisine=None, veg=None, max_price=None, min_rating=None,
                       max_eta=None, city=None, lat=None, lng=None, include_closed=False, limit=20):
    c = conn()
    city = city or user["city"] or None
    rests = c.execute("SELECT * FROM restaurants WHERE (? IS NULL OR lower(city)=lower(?))",
                      (city, city)).fetchall()
    dishes = {}
    for d in c.execute("SELECT * FROM dishes").fetchall():
        dishes.setdefault(d["restaurant_id"], []).append(d)
    out = []
    ql, cl = (q or "").lower(), (cuisine or "").lower()
    for r in rests:
        if not r["is_open"] and not include_closed: continue
        if min_rating is not None and (r["rating"] or 0) < min_rating: continue
        name_hit = ql and ql in (r["name"] or "").lower()
        good = []
        for d in dishes.get(r["id"], []):
            if block_reason(user, d): continue
            if veg is True and d["diet"] != "veg": continue
            if veg is False and d["diet"] == "veg": continue
            if max_price is not None and d["price"] > max_price: continue
            if cl and cl not in (r["cuisine"] or "").lower() and cl not in (d["cuisine"] or "").lower(): continue
            if ql and not name_hit and ql not in (d["name"] or "").lower(): continue
            good.append(d)
        if not good: continue
        origin = _origin(c, r["city"], lat, lng)
        travel, km = _travel(r, origin)
        prep = round(sum(d["prep_minutes"] or 15 for d in good) / len(good))
        eta = prep + travel
        if max_eta is not None and eta > max_eta: continue
        good.sort(key=lambda d: -(d["rating"] or 0))
        out.append({"restaurant_id": r["id"], "name": r["name"], "cuisine": r["cuisine"],
                    "rating": r["rating"], "city": r["city"], "is_open": bool(r["is_open"]),
                    "distance_km": km, "eta_minutes": eta, "matching_dishes": len(good),
                    "top_dishes": [{"dish_id": d["id"], "name": d["name"], "price": d["price"],
                                    "veg_type": d["diet"], "spice_level": d["spice"]} for d in good[:3]]})
    c.close()
    out.sort(key=lambda x: (-(x["rating"] or 0), x["eta_minutes"]))
    return out[:limit]

def get_menu(user, restaurant_id):
    c = conn()
    r = _rest(c, restaurant_id)
    items = []
    for d in c.execute("SELECT * FROM dishes WHERE restaurant_id=? ORDER BY name", (restaurant_id,)):
        why = block_reason(user, d)
        items.append({"dish_id": d["id"], "name": d["name"], "price": d["price"], "veg_type": d["diet"],
                      "jain_friendly": bool(d["jain"]), "spice_level": d["spice"],
                      "allergens": json.loads(d["allergens"] or "[]"), "prep_minutes": d["prep_minutes"],
                      "rating": d["rating"], "compatible": why is None, "blocked_reason": why})
    c.close()
    return {"restaurant_id": r["id"], "name": r["name"], "is_open": bool(r["is_open"]), "menu": items}


# ---------- cart ----------
def _cart_rows(c, uid):
    return c.execute("SELECT ci.dish_id, ci.qty, ci.restaurant_id, d.name, d.price, d.prep_minutes "
                     "FROM cart_items ci JOIN dishes d ON d.id=ci.dish_id WHERE ci.user_id=? ORDER BY ci.id",
                     (uid,)).fetchall()

def _cart_view(c, user):
    rows = _cart_rows(c, user["id"])
    items = [{"dish_id": x["dish_id"], "name": x["name"], "qty": x["qty"], "price": x["price"],
              "line_total": x["price"] * x["qty"]} for x in rows]
    total = sum(i["line_total"] for i in items)
    rid = rows[0]["restaurant_id"] if rows else None
    return {"restaurant_id": rid, "items": items, "total": total,
            "over_budget": total > (user["default_budget"] or 10**9)}

def view_cart(user):
    c = conn(); v = _cart_view(c, user); c.close(); return v

def add_to_cart(user, dish_id, qty=1):
    if not isinstance(qty, int) or not 1 <= qty <= MAX_LINE_QTY:
        raise GenieError("BAD_QTY", f"qty must be 1..{MAX_LINE_QTY}")
    c = conn()
    try:
        d = _dish(c, dish_id); r = _rest(c, d["restaurant_id"])
        if not r["is_open"]:
            raise GenieError("RESTAURANT_CLOSED", f"{r['name']} is closed and cannot take orders")
        why = block_reason(user, d)
        if why:
            raise GenieError("GUARDRAIL_BLOCKED", f"{d['name']} blocked: {why}", dish_id=dish_id)
        cur = c.execute("SELECT DISTINCT restaurant_id FROM cart_items WHERE user_id=?", (user["id"],)).fetchone()
        if cur and cur[0] != d["restaurant_id"]:
            raise GenieError("CART_OTHER_RESTAURANT", "Cart already has items from another restaurant; clear it first")
        row = c.execute("SELECT id, qty FROM cart_items WHERE user_id=? AND dish_id=?", (user["id"], dish_id)).fetchone()
        if row:
            c.execute("UPDATE cart_items SET qty=? WHERE id=?", (min(row["qty"] + qty, MAX_LINE_QTY), row["id"]))
        else:
            c.execute("INSERT INTO cart_items(user_id,restaurant_id,dish_id,qty) VALUES(?,?,?,?)",
                      (user["id"], d["restaurant_id"], dish_id, qty))
        c.commit()
        return _cart_view(c, user)
    finally:
        c.close()

def remove_from_cart(user, dish_id, qty=None):
    c = conn()
    row = c.execute("SELECT id, qty FROM cart_items WHERE user_id=? AND dish_id=?", (user["id"], dish_id)).fetchone()
    if not row:
        c.close(); raise GenieError("NOT_IN_CART", f"{dish_id} is not in the cart", 404)
    if qty and qty < row["qty"]:
        c.execute("UPDATE cart_items SET qty=? WHERE id=?", (row["qty"] - qty, row["id"]))
    else:
        c.execute("DELETE FROM cart_items WHERE id=?", (row["id"],))
    c.commit(); v = _cart_view(c, user); c.close(); return v

def clear_cart(user):
    c = conn(); c.execute("DELETE FROM cart_items WHERE user_id=?", (user["id"],)); c.commit(); c.close()
    return {"restaurant_id": None, "items": [], "total": 0, "over_budget": False}


# ---------- order: preview -> place ----------
def _cart_hash(uid, rows):
    payload = json.dumps([uid, rows[0]["restaurant_id"], sorted((x["dish_id"], x["qty"], x["price"]) for x in rows)])
    return hashlib.sha256(payload.encode()).hexdigest()

def _validated_cart(c, user):
    rows = _cart_rows(c, user["id"])
    if not rows:
        raise GenieError("CART_EMPTY", "Cart is empty")
    r = _rest(c, rows[0]["restaurant_id"])
    if not r["is_open"]:
        raise GenieError("RESTAURANT_CLOSED", f"{r['name']} is closed and cannot take orders")
    for x in rows:                                   # re-check: profile may have changed since add
        d = _dish(c, x["dish_id"]); why = block_reason(user, d)
        if why: raise GenieError("GUARDRAIL_BLOCKED", f"{d['name']} blocked: {why}", dish_id=d["id"])
    return rows, r

def _eta(c, rows, r, lat=None, lng=None):
    prep = max(x["prep_minutes"] or 15 for x in rows)
    travel, _ = _travel(r, _origin(c, r["city"], lat, lng))
    return prep + travel

def preview_order(user):
    c = conn()
    try:
        rows, r = _validated_cart(c, user)
        total = sum(x["price"] * x["qty"] for x in rows)
        cid = "CONF-" + secrets.token_hex(8)
        c.execute("UPDATE confirmations SET used=1 WHERE user_id=? AND used=0", (user["id"],))
        c.execute("INSERT INTO confirmations VALUES(?,?,?,?,?,0)",
                  (cid, user["id"], _cart_hash(user["id"], rows), total, time.time() + CONFIRM_TTL))
        c.commit()
        return {"confirmation_id": cid, "expires_in_seconds": CONFIRM_TTL, "restaurant": r["name"],
                "items": [{"name": x["name"], "qty": x["qty"], "line_total": x["price"] * x["qty"]} for x in rows],
                "total": total, "eta_minutes": _eta(c, rows, r),
                "over_budget": total > (user["default_budget"] or 10**9),
                "requires_high_value_confirmation": total > HIGH_VALUE}
    finally:
        c.close()

def place_order(user, confirmation_id, confirm_high_value=False):
    c = conn()
    try:
        conf = c.execute("SELECT * FROM confirmations WHERE id=?", (confirmation_id or "",)).fetchone()
        if not conf or conf["user_id"] != user["id"]:
            raise GenieError("INVALID_CONFIRMATION", "Unknown confirmation id. Call preview_order first.")
        if conf["used"]:
            raise GenieError("CONFIRMATION_USED", "Confirmation already used or superseded. Call preview_order again.")
        if conf["expires_at"] < time.time():
            raise GenieError("CONFIRMATION_EXPIRED", "Confirmation expired. Call preview_order again.")
        rows, r = _validated_cart(c, user)
        if _cart_hash(user["id"], rows) != conf["cart_hash"]:
            raise GenieError("CART_CHANGED", "Cart changed after preview. Call preview_order again.")
        total = sum(x["price"] * x["qty"] for x in rows)
        if total > HIGH_VALUE and not confirm_high_value:
            raise GenieError("HIGH_VALUE_CONFIRMATION_REQUIRED",
                             f"Order total Rs {total} is above Rs {HIGH_VALUE}. Ask the user to confirm the amount explicitly, "
                             "then call place_order again with confirm_high_value=true.", total=total)
        if c.execute("UPDATE confirmations SET used=1 WHERE id=? AND used=0", (confirmation_id,)).rowcount != 1:
            raise GenieError("CONFIRMATION_USED", "Confirmation already used.")
        oid, now, eta = "ORD-" + secrets.token_hex(5).upper(), time.time(), _eta(c, rows, r)
        items = [{"dish_id": x["dish_id"], "name": x["name"], "qty": x["qty"], "price": x["price"]} for x in rows]
        c.execute("INSERT INTO orders VALUES(?,?,?,?,?,?,?,?,?)",
                  (oid, user["id"], r["id"], json.dumps(items), total, "PLACED", eta, now, now))
        c.execute("DELETE FROM cart_items WHERE user_id=?", (user["id"],))
        c.commit()
        return {"order_id": oid, "status": "PLACED", "total": total, "eta_minutes": eta, "restaurant": r["name"]}
    finally:
        c.close()


# ---------- order lifecycle simulator (lazy, no background worker) ----------
STAGES = [(1.00, "DELIVERED"), (0.60, "OUT_FOR_DELIVERY"), (0.10, "PREPARING"), (0.05, "ACCEPTED")]

def _advance(c, o):
    if o["status"] in ("DELIVERED", "CANCELLED"):
        return o["status"], 0
    sim_min = (time.time() - o["created_at"]) * SIM_SPEED / 60
    status = "PLACED"
    for frac, name in STAGES:
        if sim_min >= o["eta_minutes"] * frac:
            status = name; break
    if status != o["status"]:
        c.execute("UPDATE orders SET status=?, updated_at=? WHERE id=?", (status, time.time(), o["id"])); c.commit()
    return status, max(0, round(o["eta_minutes"] - sim_min))

def _order(c, user, oid):
    o = c.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (oid, user["id"])).fetchone()
    if not o:
        raise GenieError("ORDER_NOT_FOUND", f"No order {oid}", 404)
    return o

def track_order(user, order_id):
    c = conn()
    try:
        o = _order(c, user, order_id)
        status, remaining = _advance(c, o)
        return {"order_id": o["id"], "status": status, "eta_minutes_remaining": remaining,
                "total": o["total"], "items": json.loads(o["items"])}
    finally:
        c.close()

def cancel_order(user, order_id):
    c = conn()
    try:
        o = _order(c, user, order_id)
        status, _ = _advance(c, o)
        if status not in ("PLACED", "ACCEPTED", "PREPARING"):
            raise GenieError("CANNOT_CANCEL", f"Order is {status} and can no longer be cancelled")
        c.execute("UPDATE orders SET status='CANCELLED', updated_at=? WHERE id=?", (time.time(), o["id"])); c.commit()
        return {"order_id": o["id"], "status": "CANCELLED"}
    finally:
        c.close()

def list_orders(user):
    c = conn()
    ids = [r["id"] for r in c.execute("SELECT id FROM orders WHERE user_id=? ORDER BY created_at DESC", (user["id"],))]
    c.close()
    return [track_order(user, i) for i in ids]
