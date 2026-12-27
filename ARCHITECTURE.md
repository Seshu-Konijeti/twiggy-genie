# Architecture

## 1. Diagram

```mermaid
flowchart LR
  UI["Chat page /"] -->|bearer token| REST["REST API /api/*"]
  MCPC["MCP client: Inspector, Claude Desktop"] -->|bearer token| MCP["MCP server /mcp"]
  REST --> AG["Agent app/agent.py"]
  AG -->|OpenAI-compatible tool calling| LLM[("LLM: Gemini")]
  AG --> COM["commerce.py: every business rule"]
  MCP --> COM
  REST --> COM
  COM --> DB[("SQLite")]
  SAN["sanitize.py"] -.cleans names.-> AG
  SAN -.cleans names.-> MCP
```

Plain-text version of the same diagram:

```
 Chat page (/) --------> REST API (/api/*) --> Agent (agent.py) --> LLM (Gemini, tool calling)
                               |                    |
 MCP client (Inspector, ----> MCP server (/mcp)     |
 Claude Desktop)               |                    |
                               +---------+----------+
                                         v
                              commerce.py (ALL rules: diet, allergens, closed,
                              cart, confirmation id, Rs 2000, order lifecycle)
                                         v
                                      SQLite
```

One rule layer (`app/commerce.py`) sits under three front doors (REST, MCP, agent). No front door can skip a rule.
All three authenticate with the same per-user bearer token.

## 2. Required contract (names kept exactly)

**Test token endpoint.** `POST /api/eval/token` with body `{"diet": "veg" | "jain" | "eggetarian" | "nonveg", "allergens": [...], "city": "...", "budget": 500}`
creates a fresh user with that profile and returns `{"token": "..."}`, usable as the MCP bearer token.

**MCP endpoint.** `/mcp` (streamable HTTP). Header on every request: `Authorization: Bearer <token>`. Missing or invalid token returns 401.

**MCP tools (the 8 required, exact names):** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
Extra helper tools for cart edits: `remove_from_cart`, `clear_cart`.

| Tool | Inputs |
|---|---|
| `search_restaurants` | query, cuisine, veg, max_price, min_rating, max_eta_minutes, city |
| `get_menu` | restaurant_id |
| `add_to_cart` | dish_id, qty (alias: quantity) |
| `view_cart` | none |
| `preview_order` | none (returns `confirmation_id`) |
| `place_order` | confirmation_id, confirm_high_value |
| `track_order` | order_id |
| `cancel_order` | order_id |

Every tool has typed input and output schemas. Errors come back as tool errors with a code, for example `GUARDRAIL_BLOCKED`, `RESTAURANT_CLOSED`, `INVALID_CONFIRMATION`.

**REST endpoints (generated from the running app):**

| Method | Path |
|---|---|
| POST | `/api/eval/token` |
| POST | `/api/agent/chat` |
| POST | `/api/agent/reset` |
| POST | `/api/auth/login` |
| POST | `/api/auth/signup` |
| DELETE | `/api/cart` |
| GET | `/api/cart` |
| POST | `/api/cart/items` |
| DELETE | `/api/cart/items/{dish_id}` |
| GET | `/api/me` |
| PUT | `/api/me` |
| GET | `/api/orders` |
| POST | `/api/orders` |
| POST | `/api/orders/preview` |
| GET | `/api/orders/{oid}` |
| POST | `/api/orders/{oid}/cancel` |
| GET | `/api/restaurants` |
| GET | `/api/restaurants/{rid}/menu` |
| GET | `/health` |

## 3. Data model (SQLite)

| Table | Columns |
|---|---|
| `users` | id, email, pw_hash, name, address, city, diet, allergens, default_budget, is_eval, created_at |
| `tokens` | token_hash, user_id, expires_at |
| `restaurants` | id, name, cuisine, rating, city, lat, lng, prep_minutes, is_open, description, raw |
| `dishes` | id, restaurant_id, name, cuisine, diet, jain, spice, allergens, price, prep_minutes, rating, description, raw |
| `cart_items` | id, user_id, restaurant_id, dish_id, qty |
| `confirmations` | id, user_id, cart_hash, total, expires_at, used |
| `orders` | id, user_id, restaurant_id, items, total, status, eta_minutes, created_at, updated_at |

- `users.diet` is one of veg, jain, eggetarian, nonveg; `users.allergens` is a JSON list; `users.default_budget` is in rupees.
- `tokens` stores only the sha256 of a bearer token, never the token.
- `restaurants` and `dishes` are seeded from the organiser dataset; `raw` keeps the original JSON.
- Every cart, confirmation and order row carries `user_id`, and every query filters on it (per-user isolation).
- `confirmations` binds one id to a user and a hash of the cart (restaurant, dishes, quantities, prices), with an expiry and a used flag.
- `orders.items` is a JSON snapshot of what was ordered; `orders.status` is one of PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED, CANCELLED.

## 4. Why the confirmation id lives in code
`preview_order` writes a row binding {user, restaurant, dishes, quantities, prices} to a random id, valid 5 minutes, single use.
`place_order` rejects: an unknown id, another user's id, a used or superseded id, an expired id, and any cart that changed after the preview
(hash mismatch). So even a fully compromised prompt cannot place an order that the user did not see. The agent goes one step further:
`place_order` is not in the LLM's tool list. Only the server calls it, after the user's own next message is a clear "yes"
(`agent.is_yes`, plain code). Totals above Rs 2000 need a second "yes" plus `confirm_high_value=true`.

## 5. How the agent decides to ask versus act
The model has one tool, `ask_user`, which ends the turn with a single question. The system prompt says to use it only when the request cannot be acted on
(for example "something nice"), and otherwise to state an assumption and continue. Code guarantees at most one question per turn (the loop stops on `ask_user`)
and that the cart preview is built by code from validated data, not written by the model.

## 6. Guardrails (all in code)
| Risk | Where it is stopped |
|---|---|
| Allergen or diet violation | `commerce.block_reason`, run in `add_to_cart` and again in `preview_order` and `place_order` |
| Closed restaurant | `is_open` checked in add, preview and place |
| Order without confirmation | confirmation table and the agent's yes gate |
| Total above Rs 2000 | `HIGH_VALUE` check in `place_order`, second yes in the agent |
| Injected restaurant text | descriptions are never sent to the LLM or MCP clients; names go through `sanitize.clean_tree`; the LLM cannot place orders |
| Cross-user access | `user_id` in every query; per-user bearer tokens |

## 7. Order lifecycle simulator
Orders move PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED by elapsed time against the ETA (5%, 10%, 60%, 100%), computed lazily when
an order is tracked (no background worker, so it survives free-tier sleeping). `SIM_SPEED` sets how fast simulated minutes pass.
Delivery ETA = prep time of the slowest item + 5 minutes + about 3 minutes per km from the restaurant to its city centre.

## 8. Trade-offs and known limits
- SQLite on a free host has an ephemeral disk: users and orders reset when the container restarts. The dataset reloads itself at start (`db.ensure_seeded`).
- The free host sleeps after about 15 minutes idle, so the first request after sleep takes roughly a minute.
- ETA uses distance to the city centre, because users have no coordinates unless `lat` and `lng` are passed to search.
- The closed rule uses the `is_open` flag only. `open_hours` is not evaluated, so behaviour does not depend on the time of day.
- Dish and restaurant descriptions are withheld from the agent on purpose: safer against prompt injection, at the cost of less descriptive answers.
- Allergen matching is by name (lowercased, plural trimmed, substring). A different allergen vocabulary would need an alias map.
- The agent calls the same service functions that the MCP tools wrap, in-process, instead of going through an MCP connection.
- Agent conversation memory is in process memory and resets on restart.
- Not built: voice, group orders, SSE order tracking, preference memory.
