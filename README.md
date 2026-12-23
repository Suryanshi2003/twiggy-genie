# Twiggy Genie

Order food from any AI assistant, safely. Say what you want, and it respects your diet,
allergies, budget and the restaurant's real menu.

**Live URL:** not deployed yet

## Feature status

| Requirement | Status | Notes |
|---|---|---|
| Project skeleton, config, database connection | Done | FastAPI, SQLAlchemy 2, Supabase Postgres (SQLite for local dev) |
| M1 Auth and profile | In progress | Models, bcrypt passwords, hashed bearer tokens, profile and preferences services and routers written (23 Dec); not wired into the running app yet |
| M2 Commerce API | In progress | Dataset (120 restaurants, 3000 dishes), seed, catalog / cart / order services, order lifecycle and simulator service, REST routers written (23 Dec); not wired into the running app yet |
| M3 MCP server | Pending | Remote MCP server at `/mcp` with the 8 required tools |
| M4 Genie agent | Pending | Chat agent on the same MCP tools: one clarifying question when ambiguous, preview then wait for "yes" |
| M5 Guardrails in code | In progress | Allergen, diet, closed restaurant, single-restaurant cart, confirmation-id and high-value (over Rs 2,000) rules live in `app/services/`; agent approval gate pending |
| M6 Evals | Pending | 40-intent eval harness and results |
| G1 Streaming + tool trace | Pending | Chat SSE with tool trace and the web UI |
| G2 Preference memory | In progress | "Your usual from ..." and time-of-day chips in `app/services/preferences.py`; use in the agent prompt pending |
| G3 Live order tracking | In progress | Status computed from `placed_at`, simulator loop and the order SSE route written; background task not started yet |
| Bonus: voice ordering | Pending | Web Speech API dictation and read-aloud |
| Bonus: Hinglish | Pending | Hinglish support in the agent prompt and approval gate |
| Bonus: suggestions by time of day | In progress | `/api/me/preferences` returns the IST time slot and suggestion chips; use in the agent prompt pending |
| Bonus: group orders | Not built | Out of scope for the 5-day window |

## Setup

Requires Python 3.12+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # then fill in the values
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/health. `.env.example` lists every setting with its default:
`DATABASE_URL` (empty = local SQLite `twiggy.db`; Postgres URL in production),
`LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_MAX_TOOL_ROUNDS`, `LLM_TIMEOUT_SECONDS`,
`LLM_PRICE_INPUT_PER_M`, `LLM_PRICE_OUTPUT_PER_M`, `AUTO_SEED`, `HIGH_VALUE_LIMIT`,
`SPICY_MIN_LEVEL`, `TRAVEL_SPEED_KMH`, `CONFIRMATION_TTL_MINUTES`,
`SIMULATOR_STAGE_SECONDS`, `FRONTEND_DIST`, `CORS_ORIGINS`. `.env` is gitignored; never
commit real keys.

Right now only `/health` is served: the routers are in `app/routers/` but not included in
the app yet.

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

## Eval results

Pending: the eval harness and its results are not on `main` yet.

## AI usage log

| Date | What I used it for | What I decided / did |
|---|---|---|
| 21 Dec | Understood the brief, scoring and overall architecture | Chose FastAPI, Supabase Postgres, LangGraph and Gemini; planned the schedule |
| 21 Dec | Analysed the dataset (allergens, diet types, closed restaurants, injected descriptions, duplicate dish names) | Treated `is_open` as the source of truth; planned a test for each injection type |
| 21 Dec | Discussed guardrail design | Accepted safety rules in the service layer, the acknowledgement step at `preview_order`, "nuts" meaning peanut and tree nut, and the ETA formula |
| 21 Dec | Debugged git and environment issues (`.venv` staged by mistake, OneDrive lock, IDE interpreter, SQLAlchemy driver default) | Fixed `.gitignore`; switched to the psycopg 3 driver |
| 21 Dec | Reviewed my `config.py`, `db.py` and first models | Wrote them myself and fixed the issues found |
| 23 Dec | Built data models, seeding with injection stripping, allergen canonicalisation and the guardrail/service layer | Kept all rules in `app/services/` so every surface shares them; stored confirmation snapshots with a cart fingerprint; category errors with stable codes |
| 23 Dec | Implemented the order status lifecycle and simulator service and the preference memory service | Computed status from `placed_at` (no cron, restart-safe); background tick + in-process event bus; "usual order" and time-of-day chips from order history |
| 23 Dec | Wrote the REST routers: auth/profile, catalog, cart, orders with SSE tracking, eval tokens | Thin routers over the service layer; bearer auth via one dependency; errors as `{"error": {code, message}}` |
