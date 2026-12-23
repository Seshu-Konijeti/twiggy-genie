# Twiggy Genie
Food-ordering agent over MCP. FastAPI + SQLite.

## Setup
1. `pip install -r requirements.txt`
2. Copy `.env.example` to `.env`
3. Unzip the organiser dataset into `data/`, then `python -m scripts.seed data`
4. `uvicorn app.main:app --reload`  (docs at /docs)
5. Test token: `POST /api/eval/token` with `{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}`

## Commerce API (Day 2)
`GET /api/restaurants` (q, cuisine, veg, max_price, min_rating, max_eta, city) | `GET /api/restaurants/{id}/menu`
`GET/POST/DELETE /api/cart...` | `POST /api/orders/preview` | `POST /api/orders` | `GET /api/orders/{id}` | `POST /api/orders/{id}/cancel`

Rules enforced in code (app/commerce.py): diet and allergen blocks, closed restaurants rejected, one restaurant per cart,
place_order needs a valid, unexpired, single-use confirmation id bound to user and cart hash, extra confirmation above Rs 2000.
Order lifecycle PLACED > ACCEPTED > PREPARING > OUT_FOR_DELIVERY > DELIVERED is simulated lazily from elapsed time (SIM_SPEED env, default 20 sim-min per real minute).

Run tests: `python -m pytest -q`

## MCP server (Day 3)
Endpoint: `/mcp` (streamable HTTP, stateless). Header on every request: `Authorization: Bearer <token>`.
Tools: search_restaurants, get_menu, add_to_cart, view_cart, preview_order, place_order, track_order, cancel_order (+ remove_from_cart, clear_cart).
Every tool has typed input and output schemas. Errors come back as tool errors with a code, e.g. `GUARDRAIL_BLOCKED: ...`.

Get a test token: `POST /api/eval/token`, then connect a real client:
- MCP Inspector: `npx @modelcontextprotocol/inspector`, transport Streamable HTTP, URL `http://localhost:8000/mcp`, add header `Authorization: Bearer <token>`.
- Claude Desktop (claude_desktop_config.json): `"command": "npx", "args": ["mcp-remote", "http://localhost:8000/mcp", "--header", "Authorization: Bearer <token>"]`
- Script: `python -m scripts.mcp_smoke http://localhost:8000/mcp <token>`

Status: auth, commerce API, MCP server done. Agent, injection handling, evals pending.
