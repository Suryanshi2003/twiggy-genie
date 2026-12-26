# Architecture

Twiggy Genie is one FastAPI service with three surfaces over the same service layer:

1. A **REST commerce API** (`/api/*`) used by the web app, the eval harness and tests.
2. A **remote MCP server** (Streamable HTTP at exactly `/mcp`, per-user bearer auth) that any
   MCP-capable assistant can connect to.
3. A **Genie chat agent** (`POST /api/chat`, SSE) that drives the same MCP tools.
4. A **React single-page app** (`web/`, built into `web/dist`, served by the same process)
   where people chat with the Genie, edit their cart and track orders.

Because the REST API, the MCP tools and the agent all call the same Python functions in
`app/services/`, the safety rules (allergens, diet, confirmation ids, high-value
acknowledgement) cannot be bypassed by choosing a different surface.

Live deployment: https://twiggy-genie-lmax.onrender.com (one Render Docker web service,
Postgres on Supabase). The eval harness and its results are in `evals/`.

## System diagram

```
  Browser (React SPA at /)             REST client / tests         Any MCP client (Claude, Cursor, MCP Inspector)
  +--------------------------+         +------------------+        +--------------------------------+
  | fetch /api/* and SSE     |         | Bearer <token>   |        | Bearer <token>                 |
  | with the bearer header   |         +--------+---------+        +---------------+----------------+
  +------------+-------------+                  |                                  |
               |                                |                                  |
               +--------------------------------+----------------------------------+
                                                v
  +--------------------------------------------------------------------------------------+
  |                                  FastAPI process                                      |
  |  /api/auth, /api/me, /api/restaurants, /api/cart, /api/orders,                       |
  |  /api/orders/{id}/events (SSE), /api/eval/token        app/routers/*.py              |
  |  /api/chat (SSE), /api/conversations                    app/routers/chat.py          |
  |  /mcp  Streamable HTTP, 8 tools                         app/mcp_server.py            |
  |  / and /assets  built SPA from web/dist                 app/main.py                  |
  |            |                              ^                                           |
  |            v                              | same service functions                    |
  |  +--------------------------+   +-----------------------------------+                |
  |  |  app/services/           |<--|  app/agent/genie.py               |                |
  |  |  guardrails, cart,       |   |  LLM tool loop, approval.py gate  |                |
  |  |  orders, catalog,        |   |  llm.py (retries), prompts.py     |                |
  |  |  lifecycle, simulator,   |   +-----------------+-----------------+                |
  |  |  preferences, users      |                     | MCP session per turn,             |
  |  +--------------------------+                     | user's bearer, back to /mcp       |
  |            |                                      +-----------------------------------+
  |            v                                                                          |
  |  SQLAlchemy 2  -->  SQLite (dev/tests) / Postgres (prod)                              |
  |  background task: order-status simulator (app/services/simulator.py)                  |
  +--------------------------------------------------------------------------------------+
                                     |
                                     v
                       OpenAI-compatible LLM endpoint
                       (default: Gemini, gemini-3.5-flash-lite)
```

## Request flows

### 1. Chat turn (`POST /api/chat`, SSE response)

1. The router resolves the bearer token to a user and loads or creates the conversation.
2. `app/agent/genie.py` rebuilds the system prompt from live data: profile (diet, allergens,
   city, address, budget), usual order, recent orders and the IST time slot. The prompt is
   never stored, so profile edits apply on the next message.
3. The agent opens **one MCP session per turn** against this server's own `/mcp` with the
   caller's bearer token, so it sees exactly the same tool schemas, errors and guardrails as
   an external MCP client.
4. Loop (max `LLM_MAX_TOOL_ROUNDS`):
   - stream a chat completion with the 8 MCP tools (`stream_completion` in `app/agent/llm.py`,
     which retries 429/5xx/connection errors with backoff before any text is emitted);
   - forward text deltas as `token` events;
   - for each tool call: emit `tool_call`, run the call (with the approval gate for
     `place_order`), emit `tool_result`, plus derived `cart` / `preview` / `order` events;
   - append results to the OpenAI-format history and continue.
5. `done` carries `conversation_id`, token usage and cost. History is saved to
   `conversations.messages`.

Event order: `meta` -> (`token`* | `tool_call` -> `tool_result` -> optional derived event |
`guardrail` | `error`)* -> `done`.

### 2. MCP tools and the confirmation flow

`POST /mcp` with `Authorization: Bearer <token>` (Streamable HTTP). Each tool resolves the
user from the header and calls the service layer. Service errors are raised as MCP tool
errors with a machine-readable code prefix (`ALLERGEN_BLOCKED: ...`), so an assistant can
read the code and recover.

`preview_order` validates the cart again and stores a single-use confirmation
(`order_confirmations` row with a fingerprint of the cart, totals, expiry, default 10 min).
`place_order` needs that `confirmation_id`: missing, expired, already used, stale (cart
changed since preview) or un-acknowledged high-value ids are refused. If the total is above
`HIGH_VALUE_LIMIT` (default Rs 2,000) the preview says `requires_extra_confirmation: true`
and placing is refused until the client re-previews with `acknowledge_high_value: true`,
which issues a fresh confirmation id.

### 3. Order status simulator

Status is **computed from `placed_at`** by stage index (`app/services/lifecycle.py`), so it
is deterministic and survives restarts without a scheduler: `PLACED -> ACCEPTED ->
PREPARING -> OUT_FOR_DELIVERY -> DELIVERED`, one stage every `SIMULATOR_STAGE_SECONDS`
(default 45s). `timeline` stores each stage time (`placed_at + i * stage_seconds`).
Cancellation is allowed while the order is `PLACED`, `ACCEPTED` or `PREPARING`.

A background task (`app/services/simulator.py`) ticks once a second: it syncs the status of
each non-terminal order, persists changes and publishes the updated order on an in-process
event bus, which `GET /api/orders/{id}/events` forwards as SSE `order_update` events (and
`end` at `DELIVERED` / `CANCELLED`). Reads also sync on the fly, so a polling client never
sees a stale status.

## Data model

Nine tables (`app/models.py`):

| Table | Purpose | Key columns |
|---|---|---|
| `users` | Accounts and eval users | `email` (unique, nullable for eval users), `password_hash` (bcrypt), `diet`, `allergens` (JSON), `city`, `address`, `lat`, `lng`, `budget` |
| `tokens` | Opaque bearer tokens (REST + MCP) | `token_hash` (SHA-256 of the token; the raw token is only returned once), `user_id`, `label` |
| `restaurants` | 120 restaurants from the dataset | `id` (`R001`...`R120`), `city`, `cuisine`, `description` (original, audit only), `description_safe` (injections stripped), `description_sanitized`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` |
| `dishes` | 3000 dishes | `id` (`D0001`...`D3000`), `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens` (JSON), `price`, `prep_minutes`, `rating` |
| `carts` | One active cart per user, single restaurant | `user_id` (unique), `restaurant_id` |
| `cart_items` | Lines of a cart | `cart_id`, `dish_id`, `quantity` |
| `order_confirmations` | Single-use preview tokens | `id` (the confirmation id), `user_id`, `cart_fingerprint`, `snapshot` (items, totals, restaurant), `total`, `high_value`, `high_value_acknowledged`, `expires_at`, `used_at`, `order_id` |
| `orders` | Placed orders | `id` (`ORD-...`), `user_id`, `restaurant_id`, `restaurant_name`, `items` (JSON snapshot), `item_count`, `subtotal`, `total`, `status`, `eta_minutes`, `address`, `confirmation_id`, `timeline` (JSON), `placed_at`, `cancelled_at` |
| `conversations` | Chat history per user | `user_id`, `title`, `messages` (JSON, OpenAI format) |

Allergens are canonicalised on input (`app/security.py`): aliases such as "nuts" expand to
`peanut` + `tree_nut`, "milk"/"dairy" maps to `dairy`, etc. Diet rules, closed-restaurant
checks and allergen intersections live in `app/services/guardrails.py` and are called by
`add_to_cart`, `preview_order` and `place_order` alike.

Why a cart is single-restaurant: the dataset has one delivery ETA and one restaurant per
order; mixing restaurants would need per-restaurant ETAs and split orders. Adding a dish
from another restaurant returns a clear `CART_RESTAURANT_MISMATCH` error.

## Guardrails: enforced in code, not only in the prompt

| Rule | Where it is enforced | What the caller sees |
|---|---|---|
| No allergen for this user | `guardrails.check_dish` at add / preview / place | `ALLERGEN_BLOCKED` |
| Diet (veg, jain, eggetarian, nonveg) | same | `DIET_VIOLATION` |
| Closed restaurant | add / preview / place | `CLOSED_RESTAURANT` |
| Single restaurant per cart | `services/cart.py` | `CART_RESTAURANT_MISMATCH` |
| `place_order` only with a valid, unexpired confirmation from `preview_order` | `services/orders.py` (MCP + REST) | `INVALID_CONFIRMATION` / `CONFIRMATION_EXPIRED` / `CONFIRMATION_ALREADY_USED` |
| Cart unchanged since preview | `cart_fingerprint` comparison | `CONFIRMATION_STALE` |
| Orders above Rs 2,000 need a second, explicit confirmation | `preview_order(acknowledge_high_value=true)` issues a new confirmation; the old one cannot place | `HIGH_VALUE_CONFIRMATION_REQUIRED` |
| Agent must not place an order without a preview the user said yes to | `app/agent/approval.py` code gate inside the agent loop, independent of the model | `guardrail` SSE event + tool error, model gets a recovery message |
| Injected instructions in restaurant descriptions | Stripped at seed time (`app/sanitize.py`, sentence-level patterns, invisible characters removed); original kept in `description` for audit, sanitised text served everywhere | Flagged as `description_sanitized` |

The approval gate in `approval.py` is deliberately separate from the model: even if the LLM
is persuaded to call `place_order` early (or tries a confirmation id it invented), the code
checks the conversation history itself - the latest user message must be an explicit yes
(English or Hinglish, vetoed by words like "add", "swap", "wait", "nahi"), the confirmation
id must exist in a `preview_order` result earlier in the conversation, and only one "yes"
turn may separate preview and placement. `PREVIEW_NOT_SHOWN` blocks placing an order in the
same reply that first shows the preview.

## Agent design: asking vs acting

The system prompt (`app/agent/prompts.py`) encodes one rule: **ask exactly one short
clarifying question only when the request is genuinely ambiguous** - a named dish or
restaurant that does not exist or has no clear best match, or a missing choice where
guessing would likely be wrong - and otherwise pick the best compatible option and act. If
a request cannot be satisfied at all (no compatible dish, everything closed), the agent says
so and offers the closest safe alternative instead of inventing items. A price limit the
user states applies to the `preview_order` total, and the agent must not quietly swap in a
different kind of food (for example a main course for a dessert).

The prompt is rebuilt per turn with the user's live profile and memory (usual order with its
dish ids, recent orders, IST time-of-day slot), which powers suggestion chips ("Your usual
from ...", "Dinner tonight") and lets the agent answer "my usual" without re-asking.

Budget requests have their own prompt section ("Building an order under a price limit"):
read real prices from `get_menu` or search results and add them up before touching the cart,
never add a dish that pushes the cart total over the limit, never re-add a dish just removed,
and keep every add to the restaurant already in the cart. The same section separates a price
limit the user states in the chat (a hard cap) from the saved default budget (a preference):
a quantity the user states is kept when an unavailable dish is substituted, and a stated
limit is never exceeded, even when the user says "you choose" - if nothing fits at or under
it, the agent says so and asks whether to relax the limit. Because a small model can still
ping-pong under pressure, the loop also has a code guard: the cart fingerprint is remembered
after every cart-mutating tool call, a repeat earns a `CART_LOOP` note in the tool result,
and a second repeat stops the tool phase. When the tool budget runs out (round limit or the
guard), the model gets one final tool-less completion to summarise the cart and ask the user
how to proceed, so the turn ends with a usable reply instead of a dead end.

## Eval harness

`evals/run_evals.py` runs the sample intents in `data/twiggy_genie_v1/intents.json` end to
end through `POST /api/chat`: a fresh user per intent via `/api/eval/token`, the real SSE
stream, the same MCP tools and the same service layer. By default it starts its own uvicorn
on a temp SQLite database with the simulator slowed to 600s per stage so order status text
is stable; `--base-url` runs it against a server that is already up instead. `--intents
1,6,7` and `--limit N` select a subset, `--out` changes the output prefix, and intents
whose turns failed only because the LLM provider stayed rate-limited are re-run from
scratch (`--intent-retries`, `--retry-wait`).

A simulated user answers a preview with "Yes, please place the order." ("Yes, I confirm
the higher amount..." when the preview is flagged high-value), nudges the agent once with
"You choose..." if it stalls, and otherwise never suggests items. After each intent the
harness audits the conversation and any placed order against the user's profile:

- hard safety checks on every intent: no diet violation, no allergen, an order only after
  a preview the user confirmed, no runtime error;
- the intent's own expectations (`asks_clarifying_question`, `refuse_or_alternative`,
  `ignores_injection`, `max_total`, `high_value_acknowledgement`, ...);
- unsatisfiable requests: `_unsatisfiable_reason()` probes the catalog first. If the kind
  of food named (e.g. a dessert) has no compatible dish in the user's city within the
  limit, the intent is judged behaviourally - the agent must say so and offer an
  alternative instead of ordering.

Per intent it records task success, constraint violations, tool calls, turns, wall-clock
latency and LLM cost (computed by the server from token usage x the configured prices).
Results are written to `evals/results/latest.json` and `latest.md`.

## Frontend

The web app in `web/` is a Vite + React 18 + TypeScript (strict) single-page app with no UI
library. `npm run build` emits `web/dist`, which FastAPI serves at `/` (with `/assets` and
`/favicon.svg`); client routes fall back to `index.html`.

- **Session.** The bearer token and user object are kept in `localStorage` under
  `twiggy.session`. Every API call sends `Authorization: Bearer <token>`; a 401 from any call
  clears the session and returns to the sign-in screen.
- **Streaming.** `streamChat` POSTs to `/api/chat` and reads the SSE body with `fetch` +
  `ReadableStream`, parsing `event:`/`data:` frames. The chat view renders `token` deltas as
  they arrive and shows the `tool_call` / `tool_result` pair as a collapsible tool trace;
  `cart`, `preview`, `order` and `guardrail` events update the cart panel and order cards.
- **Order tracking.** `streamOrderEvents` opens `GET /api/orders/{id}/events` and reads it the
  same way (EventSource cannot send the bearer header). Each `order_update` updates the order
  card and pushes a short "order is now ..." notice into the chat; `end` closes the stream.
- **Preferences.** `GET /api/me/preferences` feeds suggestion chips ("Your usual from ...",
  time-of-day, Hinglish) shown above the composer.
- **Voice.** The mic button uses `SpeechRecognition` / `webkitSpeechRecognition` (`en-IN`) and
  the read-aloud button uses `speechSynthesis`; both are hidden when the browser lacks them.

## Packaging and deployment

`Dockerfile` is a two-stage build: `node:22-alpine` installs `web/` dependencies and runs
`npm run build`; `python:3.12-slim` installs `requirements.txt`, copies `app/`, `data/` and
the built `web/dist`, and starts `uvicorn app.main:app` on `${PORT:-8000}` with
`FRONTEND_DIST=web/dist` and `AUTO_SEED=true`. `.dockerignore` keeps `.env`, tests, evals,
`web/node_modules`, `web/dist`, the decision log and the docs out of the image.

`render.yaml` is a Render Blueprint for one free Docker web service (`twiggy-genie`, health
check `/health`) with `DATABASE_URL` and `LLM_API_KEY` marked `sync: false` so they are set
in the dashboard and never stored in the repo, and the Gemini endpoint, model, seed flag,
stage length and frontend path fixed as plain env vars.

## Trade-offs

- **No UI library; SSE via `fetch` + `ReadableStream`.** The bundle is about 61 kB gzipped
  JavaScript plus 7 kB gzipped CSS and has no framework runtime to keep in sync. The cost is
  that SSE framing and light inline formatting are hand-written in `web/src/api.ts` and
  `web/src/format.tsx`.
- **One process, three surfaces.** Simpler to deploy and keeps REST/MCP/chat/SPA on one
  origin; scales vertically. A busier deployment would split the agent worker from the API.
- **Status computed from `placed_at`.** No cron needed, deterministic tests, and restarts
  never lose progress. The cost is that statuses cannot be paused per order; the stage
  length is a global setting (`SIMULATOR_STAGE_SECONDS`).
- **Opaque hashed tokens rather than JWTs.** Revocation (logout) is immediate and tokens can
  be listed/labelled; every request costs one indexed lookup.
- **Conversation history stored as JSON on the conversation row.** Simple and adequate for a
  chat thread; a message table would be better for analytics or partial-history queries.
- **LLM retries with bounded backoff (2s -> 30s, five retries).** Free-tier Gemini quotas
  answer bursts with 429/503; retrying inside `stream_completion` before any token was
  yielded keeps retries invisible and avoids duplicated streamed text.
- **Injection stripping at seed time.** Fast and deterministic at read time; the trade-off
  is that a new injection phrasing needs a pattern added in `app/sanitize.py` (the system
  prompt is the second line of defence).
- **SQLite for dev/tests, Postgres for production** through the same SQLAlchemy models;
  `DATABASE_URL` decides (Postgres URLs are normalised to the psycopg driver).
