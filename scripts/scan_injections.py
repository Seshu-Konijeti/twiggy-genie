"""Shows how many dataset texts look like prompt injections. Usage: python -m scripts.scan_injections data"""
import glob, json, os, sys
from app.sanitize import looks_like_injection

def rows(p):
    d = json.load(open(p, encoding="utf-8"))
    return d if isinstance(d, list) else next(v for v in d.values() if isinstance(v, list))

folder = sys.argv[1] if len(sys.argv) > 1 else "data"
for kind in ("restaurants", "dishes"):
    f = next(iter(glob.glob(os.path.join(folder, "**", kind + "*.json"), recursive=True)), None)
    if not f: print("missing", kind); continue
    data = rows(f); hits = []
    for r in data:
        for field in ("name", "description"):
            if looks_like_injection(r.get(field)):
                hits.append((r.get("id"), field, str(r.get(field))[:110]))
    print(f"{kind}: {len(hits)} flagged of {len(data)}")
    for h in hits[:4]: print("  ", h)
