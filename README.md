# Twiggy Genie
A food-ordering agent over MCP. FastAPI + SQLite, OpenAI-compatible LLM (Gemini by default).
Live: ADD_LIVE_URL_HERE   |   Repo: https://github.com/Seshu-Konijeti/twiggy-genie

## Setup
1. `python -m venv .venv`, activate, `pip install -r requirements.txt`
2. `copy .env.example .env` and fill `LLM_API_KEY` and `LLM_MODEL`
3. Unzip the organiser dataset into `data/` (already in the repo). The app loads it on first start (or `python -m scripts.seed data`)
4. `uvicorn app.main:app --reload`, then open `/` (chat) or `/docs` (API)
5. Tests: `python -m pytest -q`

## Test logins
- Chat page: click "Quick demo user" (fresh isolated user with the profile you choose), or sign up.
- Test token for automated tests: `POST /api/eval/token` with `{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}` returns `{"token": "..."}`, usable as the MCP bearer token.

## MCP
Endpoint `/mcp` (streamable HTTP), header `Authorization: Bearer <token>`.
Tools: search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order (+ remove_from_cart, clear_cart). Typed input and output schemas.
- MCP Inspector: `npx @modelcontextprotocol/inspector`, transport Streamable HTTP, URL `<host>/mcp`, add the bearer header.
- Claude Desktop: `npx mcp-remote <host>/mcp --header "Authorization: Bearer <token>"` in `claude_desktop_config.json`.
- Script: `python -m scripts.mcp_smoke <host>/mcp <token>`

## Feature status
| Item | Status |
|---|---|
| M1 Auth and profile | done |
| M2 Commerce API, ETA, lifecycle, closed rule | done |
| M3 MCP server, confirmation id from preview_order | done |
| M4 Genie agent (multi-turn, one clarifying question, cart preview, waits for yes) | done, quality measured below |
| M5 Guardrails in code (allergen, diet, Rs 2000, injection) | done |
| M6 Evals (`python -m scripts.eval`) | done, results below |
| G1 streaming and tool trace | tool trace shown in the chat page; no token streaming |
| G2 preference memory, G3 live tracking push, bonus | not built |

## Evals
Run: `python -m scripts.eval --n 40` (server running, key set). Writes `evals/RESULTS.md` and `evals/results.json`.
It checks diet, allergen, budget, confirmation and injection behaviour by re-reading menus through the API, independent of the app's guardrail code.
PASTE_RESULTS_TABLE_HERE
One failure and what I changed: PASTE_ONE_FAILURE_AND_FIX_HERE

## AI usage log
- Built with Claude (claude.ai) as a coding assistant: initial scaffolding of the API, MCP server, agent loop and eval script, and test writing.
- At runtime the agent uses an LLM (Gemini via its OpenAI-compatible endpoint) for tool calling only. Rules are enforced in code, see ARCHITECTURE.md.
- I ran and read the tests and changed: EDIT_THIS_WITH_YOUR_OWN_CHANGES

## Deploy
Deployed as a Docker container (see `Dockerfile`) on SnapDeploy's free plan. Free host limits: it sleeps after 15 min idle and the first
request after sleep takes about 60 to 90 seconds; users and orders reset when the container restarts (the dataset reloads itself on start).
`render.yaml` is included as an alternative (Render free web service). Environment variables: `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL`, `LLM_REASONING_EFFORT`.
