import os, tempfile
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)

def test_eval_token_isolated_profiles():
    t1 = c.post("/api/eval/token", json={"diet": "jain", "allergens": ["Peanut"], "city": "Pune", "budget": 500}).json()["token"]
    t2 = c.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Delhi", "budget": 900}).json()["token"]
    a = c.get("/api/me", headers={"Authorization": f"Bearer {t1}"}).json()
    b = c.get("/api/me", headers={"Authorization": f"Bearer {t2}"}).json()
    assert a["diet"] == "jain" and a["allergens"] == ["peanut"] and a["id"] != b["id"]

def test_signup_login_and_401():
    r = c.post("/api/auth/signup", json={"email": "a@b.com", "password": "secret1", "diet": "veg"})
    assert r.status_code == 200
    assert c.post("/api/auth/signup", json={"email": "a@b.com", "password": "secret1"}).status_code == 409
    assert c.post("/api/auth/login", json={"email": "a@b.com", "password": "wrong!!"}).status_code == 401
    assert c.get("/api/me").status_code == 401
