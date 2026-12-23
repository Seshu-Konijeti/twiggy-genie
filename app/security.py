import hashlib, hmac, os, secrets, time
from .db import conn

def hash_pw(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return salt.hex() + "$" + h.hex()

def check_pw(pw: str, stored: str) -> bool:
    salt, h = stored.split("$")
    cand = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000)
    return hmac.compare_digest(cand.hex(), h)

def _th(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()

def issue_token(user_id: int, ttl: int = 86400) -> str:
    t = secrets.token_urlsafe(32)
    c = conn()
    c.execute("INSERT INTO tokens VALUES(?,?,?)", (_th(t), user_id, time.time() + ttl))
    c.commit(); c.close()
    return t

def user_from_token(t: str):
    c = conn()
    r = c.execute("SELECT u.* FROM tokens k JOIN users u ON u.id=k.user_id "
                  "WHERE k.token_hash=? AND k.expires_at>?", (_th(t), time.time())).fetchone()
    c.close()
    return r
