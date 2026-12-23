"""Load the organiser dataset. Usage: python -m scripts.seed data/   (folder with the unzipped files)
Field names are guessed from several aliases; check the dataset README and adjust ALIASES if a count looks wrong."""
import glob, json, os, sys
from app import db

ALIASES = {
  "id": ["id", "restaurant_id", "dish_id"],
  "rid": ["restaurant_id", "restaurantId", "rid"],
  "name": ["name", "title"],
  "cuisine": ["cuisine", "category"],
  "rating": ["rating", "stars"],
  "city": ["city"],
  "lat": ["lat", "latitude"], "lng": ["lng", "lon", "longitude"],
  "prep": ["prep_time", "prep_minutes", "prep_time_min", "prep_time_minutes"],
  "open": ["is_open", "open", "isOpen"],
  "desc": ["description", "desc"],
  "price": ["price", "price_inr"],
  "diet": ["veg_type", "diet", "type", "veg_nonveg", "veg_or_nonveg"],
  "jain": ["jain_friendly", "jain", "is_jain"],
  "spice": ["spice_level", "spice"],
  "allergens": ["allergens"],
}

def pick(d, key, default=None):
    for k in ALIASES[key]:
        if k in d and d[k] is not None:
            return d[k]
    return default

def norm_diet(v):
    s = str(v).lower().replace("-", "").replace("_", "").replace(" ", "")
    if "non" in s: return "nonveg"
    if "egg" in s: return "eggetarian"
    if "veg" in s or "jain" in s: return "veg"
    return "nonveg"

def load(path):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if isinstance(d, dict):
        for v in d.values():
            if isinstance(v, list): return v
    return d

def main(folder):
    rp = next(iter(glob.glob(os.path.join(folder, "**", "restaurants*.json"), recursive=True)), None)
    dp = next(iter(glob.glob(os.path.join(folder, "**", "dishes*.json"), recursive=True)), None)
    if not rp or not dp:
        sys.exit("restaurants*.json / dishes*.json not found in " + folder)
    db.init(); c = db.conn()
    for r in load(rp):
        loc = r.get("location") if isinstance(r.get("location"), dict) else {}
        c.execute("INSERT OR REPLACE INTO restaurants VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
            str(pick(r, "id")), pick(r, "name"), json.dumps(pick(r, "cuisine")) if isinstance(pick(r, "cuisine"), list) else pick(r, "cuisine"),
            pick(r, "rating"), pick(r, "city") or loc.get("city"),
            pick(r, "lat") or loc.get("lat"), pick(r, "lng") or loc.get("lng"),
            pick(r, "prep"), 1 if pick(r, "open", True) else 0, pick(r, "desc"), json.dumps(r)))
    n = 0
    for x in load(dp):
        al = pick(x, "allergens", [])
        if isinstance(al, str): al = [a.strip().lower() for a in al.split(",") if a.strip()]
        c.execute("INSERT OR REPLACE INTO dishes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            str(pick(x, "id")), str(pick(x, "rid")), pick(x, "name"), pick(x, "cuisine"),
            norm_diet(pick(x, "diet", "nonveg")), 1 if pick(x, "jain", False) else 0,
            pick(x, "spice", 0), json.dumps([a.lower() for a in al]), pick(x, "price"),
            pick(x, "prep"), pick(x, "rating"), pick(x, "desc"), json.dumps(x)))
        n += 1
    c.commit()
    print("restaurants:", c.execute("select count(*) from restaurants").fetchone()[0], "dishes:", n)

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data")
