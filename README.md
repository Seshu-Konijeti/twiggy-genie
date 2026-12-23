# Twiggy Genie
Setup: `pip install -r requirements.txt`, copy `.env.example` to `.env`, unzip the dataset into `data/`, run `python -m scripts.seed data/`, then `uvicorn app.main:app --reload`.
Get a test token: `curl -X POST localhost:8000/api/eval/token -H 'content-type: application/json' -d '{"diet":"veg","allergens":[],"city":"Pune","budget":500}'`
Status: Day 1 (auth, profile, eval token, seed loader). Commerce API, MCP server, agent, guardrails, evals: pending.
