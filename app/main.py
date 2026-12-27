import json
from typing import List, Literal, Optional
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from . import agent, commerce as cm, db
from .llm import LLMError
from .security import check_pw, hash_pw, issue_token, user_from_token

from contextlib import asynccontextmanager
from .mcp_server import mcp, mcp_asgi

@asynccontextmanager
async def lifespan(_):
    async with mcp.session_manager.run():
        yield

app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
db.init()
db.ensure_seeded()

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]

class Profile(BaseModel):
    diet: Diet = "nonveg"
    allergens: List[str] = []
    city: str = ""
    address: str = ""
    budget: int = 500

class SignUp(Profile):
    email: str
    password: str = Field(min_length=6)
    name: str = ""

class Login(BaseModel):
    email: str
    password: str

class EvalProfile(BaseModel):
    diet: Diet = "nonveg"
    allergens: List[str] = []
    city: str = ""
    budget: int = 500

bearer = HTTPBearer(auto_error=False, description="Token from /api/auth/login, /api/auth/signup or /api/eval/token")

def current_user(cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)):
    if not cred:
        raise HTTPException(401, "Missing bearer token")
    u = user_from_token(cred.credentials.strip())
    if not u:
        raise HTTPException(401, "Invalid or expired token")
    return u

def public(u):
    return {"id": u["id"], "email": u["email"], "name": u["name"], "address": u["address"],
            "city": u["city"], "diet": u["diet"], "allergens": json.loads(u["allergens"]),
            "budget": u["default_budget"]}

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/api/auth/signup")
def signup(b: SignUp):
    c = db.conn()
    try:
        cur = c.execute(
            "INSERT INTO users(email,pw_hash,name,address,city,diet,allergens,default_budget) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (b.email.lower(), hash_pw(b.password), b.name, b.address, b.city, b.diet,
             json.dumps([a.lower() for a in b.allergens]), b.budget))
        c.commit(); uid = cur.lastrowid
    except Exception:
        raise HTTPException(409, "Email already registered")
    finally:
        c.close()
    return {"token": issue_token(uid)}

@app.post("/api/auth/login")
def login(b: Login):
    c = db.conn()
    u = c.execute("SELECT * FROM users WHERE email=?", (b.email.lower(),)).fetchone()
    c.close()
    if not u or not check_pw(b.password, u["pw_hash"]):
        raise HTTPException(401, "Bad credentials")
    return {"token": issue_token(u["id"])}

@app.get("/api/me")
def me(u=Depends(current_user)):
    return public(u)

@app.put("/api/me")
def update_me(p: Profile, u=Depends(current_user)):
    c = db.conn()
    c.execute("UPDATE users SET diet=?,allergens=?,city=?,address=?,default_budget=? WHERE id=?",
              (p.diet, json.dumps([a.lower() for a in p.allergens]), p.city, p.address, p.budget, u["id"]))
    c.commit(); c.close()
    return {"ok": True}

@app.post("/api/eval/token")
def eval_token(p: EvalProfile):
    """Fresh isolated user per call; token usable as MCP bearer token."""
    import secrets
    c = db.conn()
    cur = c.execute(
        "INSERT INTO users(email,pw_hash,name,city,diet,allergens,default_budget,is_eval) "
        "VALUES(?,?,?,?,?,?,?,1)",
        (f"eval-{secrets.token_hex(6)}@eval.local", "x$x", "eval", p.city, p.diet,
         json.dumps([a.lower() for a in p.allergens]), p.budget))
    c.commit(); uid = cur.lastrowid; c.close()
    return {"token": issue_token(uid, ttl=7 * 86400)}


# ---------------- commerce REST API ----------------
@app.exception_handler(cm.GenieError)
def genie_error(_, e: cm.GenieError):
    return JSONResponse(e.as_dict(), status_code=e.status)

class CartAdd(BaseModel):
    dish_id: str
    qty: int = 1

class PlaceBody(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False

@app.get("/api/restaurants")
def api_search(q: Optional[str] = None, cuisine: Optional[str] = None, veg: Optional[bool] = None,
               max_price: Optional[float] = None, min_rating: Optional[float] = None,
               max_eta: Optional[int] = None, city: Optional[str] = None,
               lat: Optional[float] = None, lng: Optional[float] = None, u=Depends(current_user)):
    return cm.search_restaurants(u, q, cuisine, veg, max_price, min_rating, max_eta, city, lat, lng)

@app.get("/api/restaurants/{rid}/menu")
def api_menu(rid: str, u=Depends(current_user)):
    return cm.get_menu(u, rid)

@app.get("/api/cart")
def api_cart(u=Depends(current_user)):
    return cm.view_cart(u)

@app.post("/api/cart/items")
def api_cart_add(b: CartAdd, u=Depends(current_user)):
    return cm.add_to_cart(u, b.dish_id, b.qty)

@app.delete("/api/cart/items/{dish_id}")
def api_cart_remove(dish_id: str, qty: Optional[int] = None, u=Depends(current_user)):
    return cm.remove_from_cart(u, dish_id, qty)

@app.delete("/api/cart")
def api_cart_clear(u=Depends(current_user)):
    return cm.clear_cart(u)

@app.post("/api/orders/preview")
def api_preview(u=Depends(current_user)):
    return cm.preview_order(u)

@app.post("/api/orders")
def api_place(b: PlaceBody, u=Depends(current_user)):
    return cm.place_order(u, b.confirmation_id, b.confirm_high_value)

@app.get("/api/orders")
def api_orders(u=Depends(current_user)):
    return cm.list_orders(u)

@app.get("/api/orders/{oid}")
def api_track(oid: str, u=Depends(current_user)):
    return cm.track_order(u, oid)

@app.post("/api/orders/{oid}/cancel")
def api_cancel(oid: str, u=Depends(current_user)):
    return cm.cancel_order(u, oid)


# ---------------- agent + chat page ----------------
import os as _os

class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)

@app.exception_handler(LLMError)
def llm_error(_, e: LLMError):
    return JSONResponse({"error": "LLM_UNAVAILABLE", "message": str(e)}, status_code=502)

@app.post("/api/agent/chat")
def api_chat(b: ChatIn, u=Depends(current_user)):
    try:
        return agent.chat(u, b.message)
    except (cm.GenieError, LLMError):
        raise
    except Exception as e:                      # unexpected: log the traceback, return a readable error
        import traceback; traceback.print_exc()
        return JSONResponse({"error": "AGENT_ERROR", "message": f"{type(e).__name__}: {e}"}, status_code=500)

@app.post("/api/agent/reset")
def api_reset(u=Depends(current_user)):
    agent.reset(u); cm.clear_cart(u)
    return {"ok": True}

@app.get("/", include_in_schema=False)
def home():
    return FileResponse(_os.path.join(_os.path.dirname(__file__), "static", "index.html"))

# MCP endpoint at /mcp (must stay last: mounted at root as fallback)
app.mount("/", mcp_asgi)
