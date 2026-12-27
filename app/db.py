import os, sqlite3
DB_PATH = os.getenv("DB_PATH", "genie.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE, pw_hash TEXT, name TEXT,
  address TEXT, city TEXT, diet TEXT DEFAULT 'nonveg',
  allergens TEXT DEFAULT '[]', default_budget INTEGER DEFAULT 500,
  is_eval INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS tokens(
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS restaurants(
  id TEXT PRIMARY KEY, name TEXT, cuisine TEXT, rating REAL,
  city TEXT, lat REAL, lng REAL, prep_minutes INTEGER,
  is_open INTEGER DEFAULT 1, description TEXT, raw TEXT);
CREATE TABLE IF NOT EXISTS dishes(
  id TEXT PRIMARY KEY, restaurant_id TEXT REFERENCES restaurants(id),
  name TEXT, cuisine TEXT, diet TEXT, jain INTEGER DEFAULT 0,
  spice INTEGER DEFAULT 0, allergens TEXT DEFAULT '[]', price REAL,
  prep_minutes INTEGER, rating REAL, description TEXT, raw TEXT);
CREATE INDEX IF NOT EXISTS ix_dish_rest ON dishes(restaurant_id);
CREATE TABLE IF NOT EXISTS cart_items(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
  restaurant_id TEXT, dish_id TEXT, qty INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS confirmations(
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, cart_hash TEXT NOT NULL,
  total REAL, expires_at REAL NOT NULL, used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders(
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, restaurant_id TEXT,
  items TEXT, total REAL, status TEXT, eta_minutes INTEGER,
  created_at REAL, updated_at REAL);
"""

def conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init():
    c = conn(); c.executescript(SCHEMA); c.commit(); c.close()


def ensure_seeded():
    """Fresh deploys (ephemeral disk) load the dataset from ./data on first start."""
    import os
    c = conn(); n = c.execute("SELECT count(*) FROM restaurants").fetchone()[0]; c.close()
    if n == 0:
        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
        try:
            from scripts.seed import main as seed_main
            seed_main(folder)
        except SystemExit:
            pass
