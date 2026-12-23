# Architecture

Twiggy Genie is one FastAPI service that will expose three surfaces over the same service
layer: a **REST commerce API** (`/api/*`), a **remote MCP server** (Streamable HTTP at
exactly `/mcp`, per-user bearer auth) and a **React single-page app** served by the same
process. Because every surface calls the same Python functions in `app/services/`, the
safety rules (allergens, diet, confirmation ids, high-value acknowledgement) cannot be
bypassed by choosing a different surface.

> **State of this document (24 Dec).** The data layer, service layer and REST routers are on
> `main` (23 Dec). The app wiring, MCP server and Genie agent land on 24 Dec; the web app
> and deployment on 25 Dec; the eval harness on 26 Dec. Sections marked *landing next*
> describe the design they follow and are expanded as each lands.

## Layers (on `main` today)

```
  REST client / future SPA / eval harness
            |
            v
  app/routers/*.py          auth, catalog, cart, orders (incl. SSE events), eval_tokens
            |               thin HTTP layer: bearer auth -> user, pydantic in/out,
            |               ServiceError -> {"error": {code, message}}
            v
  app/services/*.py         catalog, guardrails, cart, orders, lifecycle, simulator,
            |               preferences, users   <- all business rules live here
            v
  app/models.py             SQLAlchemy 2  ->  SQLite (dev/tests) / Postgres (prod)
```

`app/main.py` is still the 21 Dec skeleton (`/health` only). The 24 Dec wiring commit adds
the lifespan (schema creation, seeding, demo users, simulator task, event-bus loop) and
includes the routers, the `/mcp` mount and the `/api/chat` router.

*Landing next (24 Dec):* `app/mcp_server.py` (8 tools calling the same services, Streamable
HTTP at `/mcp`, bearer guard) and `app/agent/` (Genie loop opening one MCP session per turn
against its own `/mcp`, LLM retry/backoff in `llm.py`, approval gate in `approval.py`).

## Data model

Nine tables (`app/models.py`):

| Table | Purpose | Key columns |
|---|---|---|
| `users` | Accounts and eval users | `email` (unique, nullable for eval users), `password_hash` (bcrypt), `diet`, `allergens` (JSON), `city`, `address`, `lat`, `lng`, `budget` |
| `tokens` | Opaque bearer tokens | `token_hash` (SHA-256 of the token; the raw token is only returned once), `user_id`, `label` |
| `restaurants` | 120 restaurants from the dataset | `id` (`R001`...`R120`), `city`, `cuisine`, `description` (original, audit only), `description_safe` (injections stripped), `description_sanitized`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` |
| `dishes` | 3000 dishes | `id` (`D0001`...`D3000`), `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens` (JSON), `price`, `prep_minutes`, `rating` |
| `carts` | One active cart per user, single restaurant | `user_id` (unique), `restaurant_id` |
| `cart_items` | Lines of a cart | `cart_id`, `dish_id`, `quantity` |
| `order_confirmations` | Single-use preview tokens | `id` (the confirmation id), `user_id`, `cart_fingerprint`, `snapshot` (items, totals, restaurant), `total`, `high_value`, `high_value_acknowledged`, `expires_at`, `used_at`, `order_id` |
| `orders` | Placed orders | `id` (`ORD-...`), `user_id`, `restaurant_id`, `restaurant_name`, `items` (JSON snapshot), `item_count`, `subtotal`, `total`, `status`, `eta_minutes`, `address`, `confirmation_id`, `timeline` (JSON), `placed_at`, `cancelled_at` |
| `conversations` | Chat history per user (used by the agent from 24 Dec) | `user_id`, `title`, `messages` (JSON, OpenAI format) |

Allergens are canonicalised on input (`app/security.py`): aliases such as "nuts" expand to
`peanut` + `tree_nut`, "milk"/"dairy" maps to `dairy`, etc. Diet rules, closed-restaurant
checks and allergen intersections live in `app/services/guardrails.py` and are called by
`add_to_cart`, `preview_order` and `place_order` alike.

Why a cart is single-restaurant: the dataset has one delivery ETA and one restaurant per
order; mixing restaurants would need per-restaurant ETAs and split orders, which the brief
does not ask for. Adding a dish from another restaurant returns a clear
`CART_RESTAURANT_MISMATCH` error.

## Guardrails: enforced in code, not only in the prompt

| Rule | Where it is enforced | What the caller sees |
|---|---|---|
| No allergen for this user | `guardrails.check_dish` at add / preview / place | `ALLERGEN_BLOCKED` |
| Diet (veg, jain, eggetarian, nonveg) | same | `DIET_VIOLATION` |
| Closed restaurant | add / preview / place | `CLOSED_RESTAURANT` |
| Single restaurant per cart | `services/cart.py` | `CART_RESTAURANT_MISMATCH` |
| Place only with a valid, unexpired confirmation from preview | `services/orders.py` | `INVALID_CONFIRMATION` / `CONFIRMATION_EXPIRED` / `CONFIRMATION_ALREADY_USED` |
| Cart unchanged since preview | `cart_fingerprint` comparison | `CONFIRMATION_STALE` |
| Orders above Rs 2,000 need a second, explicit confirmation | `preview_order(acknowledge_high_value=true)` issues a new confirmation; the old one cannot place | `HIGH_VALUE_CONFIRMATION_REQUIRED` |
| Injected instructions in restaurant descriptions | Stripped at seed time (`app/sanitize.py`, sentence-level patterns, invisible characters removed); original kept in `description` for audit, sanitised text served everywhere | Flagged as `description_sanitized` |

*Landing next (24 Dec):* the agent approval gate (`app/agent/approval.py`) checks the
conversation history itself before allowing `place_order`: the latest user message must be
an explicit yes (English or Hinglish, vetoed by words like "add", "swap", "wait", "nahi"),
the confirmation id must come from a `preview_order` result earlier in the conversation,
and placing in the same reply that first shows the preview is blocked (`PREVIEW_NOT_SHOWN`).

## Order lifecycle and simulator

Status is **computed from `placed_at`** by stage index (`app/services/lifecycle.py`), so it
is deterministic and survives restarts without a scheduler: `PLACED -> ACCEPTED ->
PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`, one stage every `SIMULATOR_STAGE_SECONDS`
(default 45s). `timeline` stores the stage time (`placed_at + i * stage_seconds`).
Cancellation is allowed while the order is `PLACED`, `ACCEPTED` or `PREPARING`. ETA = dish
prep time + haversine distance from restaurant to user at `TRAVEL_SPEED_KMH`.

A background task (`app/services/simulator.py`) ticks once a second: it syncs the status of
each non-terminal order, persists changes and publishes the updated order on an in-process
event bus, which `GET /api/orders/{id}/events` forwards as SSE `order_update` events (and
`end` at `DELIVERED` / `CANCELLED`). Reads also sync on the fly, so a client that polls
never sees a stale status between ticks. The task is started from the app lifespan in the
24 Dec wiring commit.

## Endpoints on `main`

| Group | Routes |
|---|---|
| health | `GET /health` (served today) |
| auth and profile (`routers/auth.py`) | `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET/PUT /api/me`, `POST /api/me/password`, `GET /api/me/preferences` |
| eval contract (`routers/eval_tokens.py`) | `POST /api/eval/token` |
| catalog (`routers/catalog.py`) | `GET /api/restaurants`, `GET /api/restaurants/{id}`, `GET /api/restaurants/{id}/menu` |
| cart (`routers/cart.py`) | `GET /api/cart`, `POST /api/cart/items`, `DELETE /api/cart/items/{dish_id}`, `DELETE /api/cart` |
| orders (`routers/orders.py`) | `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{id}`, `POST /api/orders/{id}/cancel`, `GET /api/orders/{id}/events` (SSE) |

*Landing next:* `POST /mcp` (24 Dec), `POST /api/chat` + `/api/conversations` (24 Dec), the
SPA at `/` (25 Dec).

## Trade-offs

- **One process, three surfaces.** Simpler to deploy and keeps REST/MCP/SPA on one origin;
  scales vertically. A busier deployment would split the agent worker from the API.
- **Status computed from `placed_at`.** No cron needed, deterministic tests, and restarts
  never lose progress. The cost is that statuses cannot be paused per order; the stage
  length is a global setting (`SIMULATOR_STAGE_SECONDS`).
- **Opaque hashed tokens rather than JWTs.** Revocation (logout) is immediate and tokens
  can be listed/labelled; every request costs one indexed lookup.
- **Conversation history stored as JSON on the conversation row.** Simple and adequate for
  a chat thread; a message table would be better for analytics or partial-history queries.
- **Injection stripping at seed time.** Fast and deterministic at read time; the trade-off
  is that a new injection phrasing needs a pattern added in `app/sanitize.py`.
- **SQLite for dev/tests, Postgres for production** through the same SQLAlchemy models;
  `DATABASE_URL` decides (Postgres URLs are normalised to the psycopg driver).
