"""Fills the README placeholders from evals/results.json (real numbers) and your own text.
  python -m scripts.fill_readme --url https://YOUR-LINK --model gemini-4-hydrogen --fix "Intent 5 failed because ... I changed ..." --changes "I fixed X and wrote Y"
Anything you do not pass stays as a placeholder (and is reported)."""
import argparse, json, os

ap = argparse.ArgumentParser()
ap.add_argument("--url"); ap.add_argument("--model", default="the model set in LLM_MODEL")
ap.add_argument("--fix"); ap.add_argument("--changes")
a = ap.parse_args()

readme = open("README.md", encoding="utf-8").read()
rp = os.path.join("evals", "results.json")
if not os.path.exists(rp):
    raise SystemExit("evals/results.json not found: run `python -m scripts.eval --n 15 --sleep 10` first (it now saves after every intent).")
if a.url and "YOUR-" in a.url.upper():
    raise SystemExit("--url is still the placeholder. Paste your real live link.")
d = json.load(open(rp, encoding="utf-8"))
s, res = d["summary"], d["results"]
rows = ["| metric | value |", "|---|---|"]
for k in ("intents_run", "intents_scored", "llm_infra_errors_excluded", "task_success", "constraint_violations",
          "avg_tool_calls", "avg_latency_s", "p95_latency_s", "tokens_in", "tokens_out"):
    if k in s: rows.append(f"| {k} | {s[k]} |")
rows.append(f"| est_cost_usd | {s.get('est_cost_usd')} (assumed list price; free tier actual cost is 0) |")
fails = [r for r in res if not r.get("success") and not r.get("infra_error")]
table = f"Model used for the whole run: `{a.model}`. Full detail in `evals/RESULTS.md`.\n\n" + "\n".join(rows)
if fails:
    table += "\n\nFailed intents (not excluded): " + "; ".join(f"#{r['id']}" for r in fails)

def put(text, key, val, label):
    if val and key in text: return text.replace(key, val)
    if key in text: print(f"NOT FILLED: {label} (pass --{label})")
    return text

readme = put(readme, "PASTE_RESULTS_TABLE_HERE", table, "results")
readme = put(readme, "ADD_LIVE_URL_HERE", a.url, "url")
readme = put(readme, "PASTE_ONE_FAILURE_AND_FIX_HERE", a.fix, "fix")
readme = put(readme, "EDIT_THIS_WITH_YOUR_OWN_CHANGES", a.changes, "changes")
open("README.md", "w", encoding="utf-8").write(readme)
print("README updated. Failed intents:", [r["id"] for r in fails], "| summary:", s.get("task_success"))
