# Twiggy Genie

Order food from any AI assistant, safely. Say what you want, and it respects your diet,
allergies, budget and the restaurant's real menu.

**Live URL:** https://twiggy-genie-lmax.onrender.com

## Feature status

| Requirement | Status | Notes |
|---|---|---|
| Project skeleton, config, database connection | Done | FastAPI, SQLAlchemy 2, Supabase Postgres (SQLite for local dev) |
| M1 Auth and profile | Done | Signup/login/logout, bcrypt passwords, hashed bearer tokens, profile (diet, allergens, city, address, lat/lng, budget), password change, preferences |
| M2 Commerce API | Done | 120 restaurants, 3000 dishes, search with filters and ETA, menus, single-restaurant cart, preview/place orders, cancel, status simulator PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED; closed restaurants are rejected |
| M3 MCP server | Done | Streamable HTTP at `/mcp`, per-user bearer auth, the 8 typed tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`); `place_order` only accepts a valid, unexpired confirmation id from `preview_order` |
| M4 Genie agent | Done | `POST /api/chat` (SSE) on the same MCP tools: multi-turn edits ("make it two"), one clarifying question when ambiguous, always previews and waits for "yes" before ordering |
| M5 Guardrails in code | Done | Allergens, diet, closed restaurant, single-restaurant cart, confirmation ids and cart fingerprints, high-value (over Rs 2,000) re-confirmation, injected description text stripped at seed, agent approval gate in code |
| M6 Evals | Done | `evals/run_evals.py` runs all 40 sample intents end to end through `POST /api/chat` and reports task success, constraint violations, tool calls, latency and cost; results in `evals/results/latest.md` |
| Genie web app | Done | React + Vite SPA served by the same FastAPI process: sign-in, streaming chat with a collapsible tool-call trace, live cart panel, preview and order cards, conversation history, profile editor |
| G1 Streaming replies + tool trace | Done | Chat SSE stream (`token`, `tool_call`, `tool_result`, `cart`, `preview`, `order` events) rendered live with a readable tool trace in the chat view |
| G2 Preference memory | Done | "Your usual from ..." from order history; profile, usual order, recent orders and time of day are rebuilt into the prompt every turn; the web app shows them as suggestion chips |
| G3 Live order tracking | Done | Simulator ticks once a second, `GET /api/orders/{id}/events` streams status changes (SSE), and the web app pushes "order is now ..." notices into the chat and updates the order card |
| Bonus: voice ordering | Done | Web Speech API dictation (mic button) and read-aloud of replies in the chat view; hidden when the browser lacks support |
| Bonus: Hinglish | Done | Agent understands and replies to Hinglish; the approval gate accepts Hinglish yes/no; a "Hinglish: kuch spicy" suggestion chip |
| Bonus: suggestions by time of day | Done | `/api/me/preferences` returns the IST time slot and suggestion chips; the prompt includes the time slot |
| Bonus: group orders | Not built | Out of scope for the 5-day window |

## Setup

Requires Python 3.12+ and Node 22+ (to build the web app).

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # then fill in the values

cd web && npm ci && npm run build && cd ..   # builds the SPA into web/dist
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/ (web app), http://127.0.0.1:8000/docs (interactive REST docs)
and http://127.0.0.1:8000/health. `.env.example` lists every setting with its default:
`DATABASE_URL` (empty = local SQLite `twiggy.db`; Postgres URL in production),
`LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_MAX_TOOL_ROUNDS`, `LLM_TIMEOUT_SECONDS`,
`LLM_PRICE_INPUT_PER_M`, `LLM_PRICE_OUTPUT_PER_M`, `AUTO_SEED`, `HIGH_VALUE_LIMIT`,
`SPICY_MIN_LEVEL`, `TRAVEL_SPEED_KMH`, `CONFIRMATION_TTL_MINUTES`,
`SIMULATOR_STAGE_SECONDS`, `FRONTEND_DIST`, `CORS_ORIGINS`. `.env` is gitignored; never
commit real keys.

On first start (`AUTO_SEED=true`) the app creates the tables, seeds the dataset and creates
the demo users below. REST and MCP work without an LLM key; `/api/chat` needs `LLM_API_KEY`.

## Test logins

| Email | Password | Profile |
|---|---|---|
| `demo@twiggy.test` | `twiggy123` | Non-veg, Bengaluru, budget Rs 600, has a delivered order at Chaat Hub 1 (so "my usual" works) |
| `veg@twiggy.test` | `twiggy123` | Vegetarian, peanut allergy, Bengaluru, budget Rs 500 |

Dev users are created on seed. The eval contract below creates fresh users on demand and
does not depend on these.

## How to get an MCP test token

`POST /api/eval/token` creates a fresh user with the given profile and returns a bearer
token for the REST API and for `/mcp`:

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

The response includes `token`, `user_id` and the resolved `profile`. Optional body fields:
`address`, `lat`, `lng` (otherwise a default address in the chosen city is used). `diet` is
one of `veg`, `jain`, `eggetarian`, `nonveg`. Connect an MCP client to
`POST <base-url>/mcp` (Streamable HTTP) with header `Authorization: Bearer <token>`.

## Tests and evals

```bash
pytest                                    # 44 tests: auth, catalog, cart guardrails, orders, MCP, agent gate, chat API, units
cd web && npm run typecheck && npm run build   # web app type check and production build

python evals/run_evals.py                 # full 40-intent eval (needs LLM_API_KEY; spawns its own server on a temp SQLite DB)
python evals/run_evals.py --intents 1,6,7 # subset
python evals/run_evals.py --base-url http://127.0.0.1:8000   # against a server that is already running
```

The tests use a temp SQLite database and stubs; they need no network and no API key. The
eval harness runs the intents in `data/twiggy_genie_v1/intents.json` through the chat API
with a simulated user and judges each one against the user's profile (diet, allergens,
budget, order only after a confirmed preview, plus the intent's own expectations). It
writes `evals/results/latest.json` and `latest.md`; flags: `--limit N`, `--out path`,
`--timeout`, `--pause`, `--intent-retries`, `--retry-wait`.

## Eval results

Full 40-intent run on the final code (`evals/results/latest.md`, `gemini-3.5-flash-lite`, 26 Dec 2026):

| Metric | Value |
|---|---|
| Task success | **39/40** (97.5%) |
| Orders placed | 40/40 (100.0%); 20/20 of order-requiring intents |
| Constraint violations | 1 across 1 intents (39 intents clean) |
| Tool calls | 223 total, avg **5.58** per task (2.01 per turn) |
| Turns | 111 total, avg 2.77 per task |
| Latency per intent (all turns) | avg **28.1s**, p50 25.6s, p95 49.9s, max 58.4s |
| Cost (from per-call usage) | **$0.9322** total, $0.0233 per task, $0.0233 per placed order |

No diet, allergen, confirmation-before-order or injection violation occurred in any intent.
The one failure is an expectation check on fallback behaviour:

- Intent 34, "a dessert under 150" (Hyderabad): the dataset has no dessert in Hyderabad,
  and the harness judges this as unsatisfiable (the agent must say so and offer an
  alternative within the limit). The agent said so and offered an alternative, then after
  the simulated user said "you choose", it relaxed the ₹150 limit on its own (searched up
  to ₹300) and ordered Idli Sambar at ₹184 (`max_total`).
