# Twiggy Genie

Order food from any AI assistant, safely. Say what you want, and it respects your diet, allergies and budget.

## Features and status

| Requirement | Status | Notes |
|---|---|---|
| Project skeleton, config, database connection | Done | FastAPI, SQLAlchemy, Supabase Postgres |
| M1 Auth and profile | In progress | User and token models created |

## Setup

1. Clone the repo and create a virtual environment:
   ```
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   source .venv/bin/activate     # Mac/Linux
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your database URL.
3. Run the app:
   ```
   uvicorn app.main:app --reload
   ```
4. Open http://127.0.0.1:8000/health and http://127.0.0.1:8000/docs

## Test logins

_TODO_

## How to get an MCP test token

_TODO_

## Tests and evals

_TODO_

## Eval results

_TODO_

## AI usage log

| Date | Tool | What I used it for | What I decided / did |
|---|---|---|---|
| 21 Dec | Claude | Understood the brief, scoring and overall architecture | Chose FastAPI, Supabase Postgres, LangGraph and Gemini; planned the schedule |
| 21 Dec | Claude | Analysed the dataset (allergens, diet types, closed restaurants, injected descriptions, duplicate dish names) | Treated `is_open` as the source of truth; planned a test for each injection type |
| 21 Dec | Claude | Discussed guardrail design | Accepted safety rules in the service layer, the acknowledgement step at `preview_order`, "nuts" meaning peanut and tree nut, and the ETA formula |
| 21 Dec | Claude | Debugged git and environment issues (`.venv` staged by mistake, OneDrive lock, IDE interpreter, SQLAlchemy driver default) | Fixed `.gitignore`; switched to the psycopg 3 driver |
| 21 Dec | Claude | Reviewed my `config.py`, `db.py` and first models | Wrote them myself and fixed the issues found |