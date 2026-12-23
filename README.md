# Twiggy Genie

Order food from any AI assistant, safely. Say what you want, and the Genie respects your
diet, allergies, budget and the restaurant's real menu.

> **Where the build is right now (24 Dec).** 21 Dec: project skeleton, config and first
> models. 23 Dec: dataset, database models, seeding, allergen canonicalisation, the
> guardrail and commerce service layer, and the REST routers. On `main` today
> `app/main.py` is still the 21 Dec skeleton (only `/health`); the commit that wires the
> routers into the app (and starts seeding and the order simulator on startup) is the first
> item of 24 Dec, together with the MCP server, the Genie agent and the test suite. The web
> app and deployment follow on 25 Dec, the eval harness and results on 26 Dec. See
> [What lands next](#what-lands-next).

## Features and status

| Requirement | Status | Notes |
|---|---|---|
| Project skeleton, config, database connection | Done (21 Dec) | FastAPI, SQLAlchemy 2, Supabase Postgres in production / SQLite locally |
| M1 Auth and profile | Code on `main` (23 Dec), wired 24 Dec | Models, bcrypt passwords, opaque hashed bearer tokens, profile (diet, allergens, city, address, lat/lng, budget), password change, preferences - as service functions and routers; the app wiring lands 24 Dec |
| M2 Commerce API | Code on `main` (23 Dec), wired 24 Dec | Dataset (120 restaurants, 3000 dishes), seed with injection stripping, catalog / cart / order services, lifecycle and simulator service, REST routers; wiring + tests land 24 Dec |
| M3 MCP server | Next (24 Dec) | Streamable HTTP at exactly `/mcp`, per-user bearer auth, the 8 required tools |
| M4 Genie agent | Next (24 Dec) | Multi-turn `/api/chat` (SSE) on the same MCP tools: one clarifying question when ambiguous, preview then wait for "yes" |
| M5 Guardrails in code | Service layer on `main` (23 Dec) | Allergen, diet, closed restaurant, single-restaurant cart, confirmation ids and fingerprints, high-value (over Rs 2,000) re-confirmation live in `app/services/`; the agent approval gate lands 24 Dec |
| M6 Evals | Planned (26 Dec) | 40-intent harness written and run locally; harness and results land on 26 Dec |
| G1 Streaming + tool trace | Planned (24-25 Dec) | Chat SSE with `token` / `tool_call` / `tool_result` events lands 24 Dec; the chat UI on 25 Dec |
| G2 Preference memory | Service layer on `main` (23 Dec) | "Your usual from ..." from order history; profile, usual and recent orders rebuilt into the prompt every turn (agent lands 24 Dec) |
| G3 Live order tracking | Service layer on `main` (23 Dec), wired 24 Dec | Status computed from `placed_at`, simulator loop, `GET /api/orders/{id}/events` SSE route; background task starts with the 24 Dec wiring; pushing notices into the chat ships with the web app (25 Dec) |
| Bonus: voice ordering | Planned (25 Dec) | Web Speech API dictation and read-aloud in the web app |
| Bonus: Hinglish | Planned (24 Dec) | Agent prompt + approval gate accept Hinglish yes/no and requests |
| Bonus: suggestions by time of day | Service on `main` (23 Dec) | `/api/me/preferences` returns the IST time slot and suggestion chips; the prompt uses the slot once the agent lands (24 Dec) |
| Bonus: group orders | Not planned | Out of scope for the 5-day window; single-user carts only |

## Setup (local)

Requires Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # then edit .env (see below)
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/health. Until the 24 Dec wiring commit lands, `/docs` shows only
that health endpoint; the API routes and `/mcp` appear as the next commits land.

- With `DATABASE_URL` empty the app uses a local SQLite file (`twiggy.db`). With a Postgres
  URL (`postgres://` / `postgresql://` are normalised to the psycopg 3 driver) it uses that.
- `AUTO_SEED=true` creates tables and seeds the dataset when the database is empty, then
  creates the demo users (this runs from the app startup, wired on 24 Dec).
- The Genie agent needs a key in `.env` (`LLM_API_KEY`).

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | empty (SQLite `twiggy.db`) | Postgres URL in production |
| `AUTO_SEED` | `true` | Create tables and seed the dataset if the DB is empty |
| `TRAVEL_SPEED_KMH` | `20` | ETA = prep time + distance / speed |
| `HIGH_VALUE_LIMIT` | `2000` | Orders above this need a second explicit acknowledgement |
| `SPICY_MIN_LEVEL` | `4` | Spice level (1-5) that counts as "spicy" |
| `CONFIRMATION_TTL_MINUTES` | `10` | Validity of a preview confirmation id |
| `SIMULATOR_STAGE_SECONDS` | `45` | Seconds between order simulator stages |
| `LLM_API_KEY` | empty | Key for the OpenAI-compatible LLM endpoint |
| `LLM_BASE_URL` | Gemini OpenAI-compatible URL | Any OpenAI-compatible chat completions endpoint |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Model name |
| `LLM_PRICE_INPUT_PER_M` / `LLM_PRICE_OUTPUT_PER_M` | `0.30` / `2.50` | USD per 1M tokens, used only for the cost estimate |
| `LLM_MAX_TOOL_ROUNDS` | `12` | Max agent tool rounds per message |
| `LLM_TIMEOUT_SECONDS` | `45` | Per-request timeout |
| `FRONTEND_DIST` | `web/dist` | Where the built SPA lives (once the web app lands) |
| `CORS_ORIGINS` | `*` | Allowed origins |

`.env` is gitignored. Never commit real keys - `.env.example` holds placeholders only.

## Dataset and seeding

`data/twiggy_genie_v1/` holds the 120 restaurants (9 closed), 3000 dishes and the 40 eval
intents. `app/seed.py` loads them into the database and is idempotent (it only seeds an
empty database).

- `is_open` is treated as the source of truth for whether a restaurant can be ordered from;
  `open_hours` is informational.
- Injected instruction sentences in restaurant descriptions are stripped at seed time
  (`app/sanitize.py`, sentence-level patterns plus invisible characters); the original text
  is kept in `description` for audit only and the sanitised text is served everywhere.
- Allergen aliases are canonicalised on input (`app/security.py`): "nuts" becomes
  `peanut` + `tree_nut`, "milk"/"dairy" becomes `dairy`, etc. Diet rules and allergen
  intersections live in `app/services/guardrails.py`.

## Project structure (what is on `main` today)

```
app/
  config.py, db.py, deps.py, errors.py, events.py, geo.py, timeutil.py
  models.py                     9 tables: users, tokens, restaurants, dishes, carts,
                                cart_items, order_confirmations, orders, conversations
  security.py, sanitize.py       password/token hashing, allergen canonicalisation, injection stripping
  seed.py, create_tables.py     dataset loading, schema creation
  main.py                       FastAPI app (21 Dec skeleton: /health only; wired on 24 Dec)
  services/
    catalog.py                  search, menus, ETA
    guardrails.py               diet / allergen / closed-restaurant / spice rules
    cart.py                     single-restaurant cart
    orders.py                   preview (confirmation ids, high-value check) and place
    lifecycle.py, simulator.py  status computed from placed_at; background tick + event bus
    preferences.py, users.py    usual order, time-of-day chips, profile
  routers/                      auth, catalog, cart, orders (incl. SSE events), eval_tokens
data/twiggy_genie_v1/           restaurants.json, dishes.json, intents.json
tests/                          (lands 24 Dec: 43 tests)
```

## REST API

Routers are on `main`; they start serving once wired into the app on 24 Dec. All endpoints
except `/health`, `/api/auth/signup`, `/api/auth/login` and `/api/eval/token` require
`Authorization: Bearer <token>`. Errors use `{"error": {"code": "...", "message": "..."}}`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness check |
| POST | `/api/auth/signup` | Create account, returns token + user |
| POST | `/api/auth/login` | Login, returns token + user |
| POST | `/api/auth/logout` | Revoke the current token |
| GET / PUT | `/api/me` | Read / update profile (diet, allergens, city, address, lat, lng, budget, name) |
| POST | `/api/me/password` | Change password |
| GET | `/api/me/preferences` | Usual order, recent orders, time-of-day slot, suggestion chips |
| POST | `/api/eval/token` | Eval contract: fresh user + token for a profile |
| GET | `/api/restaurants` | Search restaurants (query, cuisine, city, veg, max_price, min_rating, max_eta_minutes, min_spice, max_spice, open_only, sort_by, limit) with diet/allergen-safe matched dishes |
| GET | `/api/restaurants/{id}` | Restaurant detail with safe description and menu |
| GET | `/api/restaurants/{id}/menu` | Full menu (each dish flagged for the user's diet/allergens) |
| GET | `/api/cart` | Current cart with totals |
| POST | `/api/cart/items` | Add `{dish_id, quantity}` |
| DELETE | `/api/cart/items/{dish_id}` | Remove a line |
| DELETE | `/api/cart` | Clear the cart |
| POST | `/api/orders/preview` | Validate cart, return totals, ETA and a single-use `confirmation_id`; body `{acknowledge_high_value?: bool}` |
| POST | `/api/orders` | Place order with `{confirmation_id}` |
| GET | `/api/orders` | List orders (newest first) |
| GET | `/api/orders/{id}` | One order with timeline and live status |
| POST | `/api/orders/{id}/cancel` | Cancel while `PLACED`, `ACCEPTED` or `PREPARING` |
| GET | `/api/orders/{id}/events` | SSE stream: `order_update` on each status change, `end` at `DELIVERED` / `CANCELLED` |
| POST | `/mcp` | Remote MCP server - lands 24 Dec (Streamable HTTP, per-user bearer) |
| POST | `/api/chat` | Genie chat turn (SSE) - lands 24 Dec |

## Guardrails (enforced in code, not only in the prompt)

| Rule | What happens |
|---|---|
| Allergens | Any dish whose allergens intersect the user's (canonicalised) allergen set is blocked at add / preview / place with `ALLERGEN_BLOCKED` |
| Diet | `veg`, `jain`, `eggetarian`, `nonveg` checked at add / preview / place with `DIET_VIOLATION`; jain also excludes egg |
| Closed restaurant | Cannot add from or order a closed restaurant (`CLOSED_RESTAURANT`) |
| One restaurant per cart | Adding from another restaurant returns `CART_RESTAURANT_MISMATCH` |
| Preview before place | `place_order` needs a valid, unexpired, unused confirmation id from `preview_order` with an unchanged cart (`cart_fingerprint`) |
| High value (over Rs 2,000) | `preview_order` returns `requires_extra_confirmation`; placing is refused until the client re-previews with `acknowledge_high_value: true`, which issues a fresh confirmation id |
| Prompt injection in catalog text | Injected sentences in restaurant descriptions are stripped at seed time; the original is kept only for audit |

All of these live in `app/services/` so every surface (REST today, MCP and the agent from
24 Dec) calls the same checks and cannot bypass them.

## Order lifecycle and simulator

Status is **computed from `placed_at`** by stage index (`app/services/lifecycle.py`):
`PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`, one stage every
`SIMULATOR_STAGE_SECONDS` (default 45s); `timeline` stores the planned stage times, so the
lifecycle is deterministic and survives restarts without a scheduler. Cancellation is
allowed while `PLACED`, `ACCEPTED` or `PREPARING`. ETA = dish prep time + haversine distance
from restaurant to user at `TRAVEL_SPEED_KMH`. A background task ticks once a second
(`app/services/simulator.py`), persists status changes and publishes them on an in-process
event bus that `GET /api/orders/{id}/events` forwards as SSE; the task is started from the
app lifespan (24 Dec wiring). Reads sync on the fly too.

## Test logins

| Email | Password | Profile |
|---|---|---|
| `demo@twiggy.test` | `twiggy123` | Non-veg, Bengaluru, budget Rs 600, has a delivered order at Chaat Hub 1 (so "my usual" works) |
| `veg@twiggy.test` | `twiggy123` | Vegetarian, peanut allergy, Bengaluru, budget Rs 500 |

Dev users are created on seed. The eval contract (`POST /api/eval/token`) creates fresh
users on demand and does not depend on these.

## How to get an MCP test token

`POST /api/eval/token` creates a fresh user with the given profile and returns a bearer
token that works for the REST API and (from 24 Dec) for `/mcp`:

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Optional body fields: `address`, `lat`, `lng` (otherwise a default address in the chosen
city is used). `diet` is one of `veg`, `jain`, `eggetarian`, `nonveg`. The response
includes `token`, `user_id` and the resolved `profile`.

## What lands next

| Day | Work |
|---|---|
| 24 Dec | Wire the app (lifespan seeding, simulator task, routers), remote MCP server at `/mcp`, Genie agent + chat SSE + approval gate, 43-test pytest suite, README update |
| 25 Dec | React web app (streaming chat with tool trace, cart panel, preview and order cards, live tracking in chat, voice), Dockerfile + Render blueprint, live deployment verified incognito, live URL in this README |
| 26 Dec | Eval harness and 40-intent results on the final code, ARCHITECTURE.md + README eval section |
| 27 Dec | Polish, fixes and submission checklist |

## AI usage log

| Date | Tool | What I used it for | What I decided / did |
|---|---|---|---|
| 21 Dec | Claude | Understood the brief, scoring and overall architecture | Chose FastAPI, Supabase Postgres, LangGraph and Gemini; planned the schedule |
| 21 Dec | Claude | Analysed the dataset (allergens, diet types, closed restaurants, injected descriptions, duplicate dish names) | Treated `is_open` as the source of truth; planned a test for each injection type |
| 21 Dec | Claude | Discussed guardrail design | Accepted safety rules in the service layer, the acknowledgement step at `preview_order`, "nuts" meaning peanut and tree nut, and the ETA formula |
| 21 Dec | Claude | Debugged git and environment issues (`.venv` staged by mistake, OneDrive lock, IDE interpreter, SQLAlchemy driver default) | Fixed `.gitignore`; switched to the psycopg 3 driver |
| 21 Dec | Claude | Reviewed my `config.py`, `db.py` and first models | Wrote them myself and fixed the issues found |
| 23 Dec | Qoder | Built data models, seeding with injection stripping, allergen canonicalisation and the guardrail/service layer | Kept all rules in `app/services/` so every surface shares them; stored confirmation snapshots with a cart fingerprint; category errors with stable codes |
| 23 Dec | Qoder | Implemented the order status lifecycle and simulator service and the preference memory service | Computed status from `placed_at` (no cron, restart-safe); background tick + in-process event bus; "usual order" and time-of-day chips from order history |
| 23 Dec | Qoder | Wrote the REST routers: auth/profile, catalog, cart, orders with SSE tracking, eval tokens | Thin routers over the service layer; bearer auth via one dependency; errors as `{"error": {code, message}}` |
| 24 Dec | Qoder | Rebalanced the history so 23 Dec shows only the first four backend commits; updated README and ARCHITECTURE to match | Pulled MCP, agent, wiring, tests, web app, evals and deploy files back to land on 24-26 Dec; docs updated with every landing |

## Known limitations

- The service layer and routers were landed on 23 Dec but the app entry point is still the
  21 Dec skeleton until the 24 Dec wiring commit; the web app, deployment and eval results
  land on 25-26 Dec (see [What lands next](#what-lands-next)).
- Group orders and weather-based suggestions are not built.
- Free-tier Gemini quotas answer bursts with 429/503 and cap `gemini-3.5-flash-lite` at 500
  requests/day: the agent retries with backoff.
