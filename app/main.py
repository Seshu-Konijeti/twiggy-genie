import json
from typing import List, Literal, Optional
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, EmailStr, Field
from . import db
from .security import check_pw, hash_pw, issue_token, user_from_token

app = FastAPI(title="Twiggy Genie")
db.init()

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

def current_user(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Missing bearer token")
    u = user_from_token(authorization[7:].strip())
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
