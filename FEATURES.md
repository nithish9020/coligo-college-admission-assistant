# Coligo: features, tech stack and roadmap

Read this first. It tells you what exists, what we use, how it is deployed, and what is planned.
Last updated: 1 January 2027.

## 1. What Coligo is

A counselling assistant for **TNEA** (Tamil Nadu engineering admissions). Students ask about cutoffs,
colleges, rules and dates in English or Tanglish, on **WhatsApp** or on the **web**. Exact marks come
from a database of official cutoffs, not from the AI's memory.

Live site: https://coligo-college-admission-assistant.onrender.com (chat page at `/demo`, staff portal at `/`).

## 2. What is built

| Area | What works |
|---|---|
| WhatsApp chat | Text, buttons and menus, location, contact card, voice notes in and out |
| Web chat | `/demo`, part of the web app in `web/`. Staff replies show in the same chat, and students can rate each answer |
| Cards in the chat | The answer to a question can bring a card: seats with their chance, 2 or 3 colleges side by side with a chart, the cost of 4 years with the schemes that fit, the TNEA calendar, or a PDF. Fees, hostel and placements on a card come only from documents that the college uploaded |
| AI agent | LangGraph agent with 14 tools (below), chat memory, Tanglish understanding, a numeric check on answers |
| Cutoff data | 18,123 official rows, TNEA 2023-2025, in the `tnea_cutoffs` table |
| Document search | 2026 brochure, schedule and fee concessions (6 documents, 245 passages) |
| Student tools | Chance meter and choice list check (both also in the student chat), cutoff trends 2023-2025 by college, branch and community, marks to cutoff, round and rank range, college comparison, choice list PDF, upward-movement simulator, placements |
| Documents | Upload PDF, Word, TXT, MD or CSV files, name them, give them a category and choose who can find them. They go straight into search. Website pages can be imported too |
| Ask documents | Staff ask questions over their own documents, including staff-only ones, and see the sources |
| People and access | Accounts with 5 roles, a unit tree (group, college, campus, department, office), and None/View/Edit per module |
| Escalations | Questions are routed to the right college, assigned, answered on WhatsApp or in the web chat, or passed up to a manager |
| Escalation help | New questions go to the staff member with the fewest open ones. "Suggest a reply" drafts an answer from public documents; staff check and send it |
| Knowledge gaps | Questions the assistant could not answer, or that got a thumbs down, most asked first. Staff close them with a document or a written answer, and the assistant uses it |
| Notifications | A bell for new, passed-up and late questions, failed uploads, and documents about to expire (checked every 5 minutes) |
| Dashboard and monitoring | Key numbers, daily chart, heatmaps (weekday by hour, college by branch, document coverage), gaps by topic, waiting time, replies on time, ratings, channel, language, most used documents, service state, activity log |
| Exports | Escalations and the activity log as CSV for Excel; the dashboard prints to PDF |
| Quality | 338 backend tests, web tests, ruff, mypy, ESLint, Docker build, all run in CI |

Agent tools (`api/services/agent/tools.py`): list colleges, query cutoffs, compare colleges,
choice-filling recommendations, search brochures, marks to cutoff, placements, rank predictor,
choice sheet PDF, upward-movement simulation, admission chance, choice list check, cost and
scholarships, counselling calendar. The 2026 rounds and dates live in `api/services/tnea_2026.py`.

## 3. How it fits together

```
 Student (WhatsApp)  --> Meta Cloud API --> /webhook (FastAPI) --+
 Student (browser /demo) ------------------> /chat   (FastAPI) --+--> LangGraph agent --> Gemini
 Staff (browser /) ------------------------> /api    (FastAPI) --+        |
                                                                           +--> tools --> PostgreSQL
                                                                                          (cutoff table + pgvector passages)
 One FastAPI process serves the API and the built web app, in one Docker image on Render
```

## 4. Tech stack

| Layer | We use | Notes |
|---|---|---|
| Language | Python 3.12 | |
| API | FastAPI, Uvicorn, Pydantic v2 | routers in `api/routers/` |
| Agent | LangGraph, LangChain | nodes in `api/services/agent/nodes/` |
| LLM | **Gemini 3.1 Flash-Lite** (live); Groq GPT-OSS-20B is the backup | Groq key is currently invalid on Render |
| Embeddings | `gemini-embedding-001`, 768 dimensions | |
| Database | PostgreSQL + **pgvector** + pg_trgm; **Supabase** in production, Docker locally | SQLAlchemy 2 async, asyncpg |
| Search | Dense vector search. Keyword search and FlashRank reranking exist but are **off on Render** (memory) | `ENABLE_HYBRID_SEARCH`, `ENABLE_RERANKING` |
| WhatsApp | Meta WhatsApp Cloud API, signed webhooks | |
| Voice | Gemini transcribes voice notes; **Edge-TTS** speaks replies | |
| Cache | Redis if present, in-memory otherwise; semantic cache for repeated questions | |
| Web | React 19, TypeScript, Vite, Tailwind 4, TanStack Router and Query | `web/` |
| PDF | ReportLab (choice sheets) | |
| Hosting | **Render** free plan, one Docker image | 512 MB, sleeps when idle |
| CI/CD | GitHub Actions | section 6 |
| Dev tools | uv, ruff, mypy, pytest, pre-commit | `make setup` |

## 5. Run it on your laptop

```bash
cp .env.example .env              # then fill in the values (never commit .env)
docker compose up -d postgres     # Postgres with pgvector on port 5433
make setup                        # virtual environment, dependencies, pre-commit hooks
make dev                          # API on http://localhost:8000 (Swagger at /docs)
make web                          # build the web app: portal at :8000, student chat at :8000/demo
make web-dev                      # or: web app with hot reload on http://localhost:5173
.venv/bin/pytest -q               # tests (database tests skip if Postgres is down)
```

Cutoffs load automatically at startup when the table is empty. To rebuild the data files from the
raw tables, run `python scripts/build_cutoff_data.py`. `scripts/seed_database.py` creates the tables
and loads the documents.

Settings are environment variables. Names are in `.env.example`: database, `LLM_PROVIDER`,
`GEMINI_API_KEY`, `GEMINI_MODEL`, `GROQ_API_KEY`, `WHATSAPP_*`, `ADMIN_NUMBERS`, `JWT_SECRET_KEY`,
`ADMIN_EMAIL`, `ADMIN_PASSWORD`, `CORS_ALLOWED_ORIGINS`.

## 6. CI/CD

| Step | Where | When |
|---|---|---|
| Format, lint, type check | `.github/workflows/ci.yml` | every push and pull request to `main` |
| Tests (`pytest`), web lint, tests and build | `ci.yml` | same |
| Docker build | `ci.yml` | after the ones above pass |
| Deploy | Render, from `main` | Render deploys each push to `main` by itself |
| Wait for deploy and smoke test (`/health`, `/demo`) | `.github/workflows/deploy.yml` | after CI succeeds; can also be run by hand |

Needed GitHub secrets: `RENDER_API_KEY` (Render dashboard, Account settings, API keys) and
`RENDER_SERVICE_ID`. If the key is missing or wrong, the workflow warns and still smoke-tests the site.

Working rules: branch from `main`, open a pull request, wait for green CI, then merge.
Render deploys on merge, so keep `main` working.

## 7. Planned features and what to use

| Feature | Plan | Tools | Cost and notes |
|---|---|---|---|
| **Smart alerts** | Remind students of dates (registration, certificate check, rounds, allotment) | APScheduler inside FastAPI, an `alerts` table in Postgres, WhatsApp **message templates** | Free to build. Needs the WhatsApp account unlocked. Meta charges per template message |
| **Voice call counsellor** | Talk to Coligo by voice | Option A (recommended first): browser page with a microphone button, Gemini speech-to-text, our agent, Edge-TTS. Option B: a real phone call with Twilio or Exotel plus the same speech tools | A is free and works in a demo. B costs money and Indian numbers need registration |

## 8. Known issues and to-do (pick any)

| # | Issue | Where |
|---|---|---|
| 1 | WhatsApp replies are blocked by Meta (error 131031) until business verification and the business profile are complete | Meta Business settings |
| 2 | **Before deploying:** Render needs `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `JWT_SECRET_KEY` and `WHATSAPP_APP_SECRET`. The Docker image runs in production mode and does not start with the built-in defaults. Remove any `ENVIRONMENT=development` setting there | Render dashboard |
| 3 | Gemini free tier allows 15 requests per minute; many users at once will see "tiny hiccup" replies | use a paid key before real traffic |
| 4 | `render.yaml` is stale (old service name, Groq) and the live service is not created from it | `render.yaml` |
| 5 | `README.md` is long and partly out of date (it still shows `uvicorn app.main:app`); `features_and_testing_guide.md` is older than this file | docs |
| 6 | Unused deployment files: `docker-compose.prod.yml`, `Caddyfile` | repo root |
| 7 | Keyword search and the reranker are off on Render. A bigger plan would let us turn them on again | `Dockerfile` |
| 8 | The placement figures (highest, average, placed) are typed into the code and name no source. They need a source or should go | `placement_service.py` |

## 9. Where things are

| Path | What |
|---|---|
| `api/` | FastAPI app: routers, services, agent, models |
| `web/` | React app: staff portal and the `/demo` student chat |
| `api/core/access.py` | Who can see which rows: the scope added to every portal query |
| `data/` | Cutoff tables and the 2026 documents as text; no secrets |
| `coligo_eval/` | The test program: runs questions through several setups and scores them |
| `scripts/` | Data building and seeding |
| `tests/` | pytest suite |
| `docs/` | Architecture diagrams (`.excalidraw`) |
| `Dockerfile` | How Render builds and starts everything |

## 10. Rules for everyone

- Never commit `.env`, keys, tokens or phone numbers. List names only in docs and messages.
- Never invent or adjust a number. Every figure comes from saved data or a saved test run.
- The research material (test questions, results, paper) is in a **separate private repository**.
  Ask the maintainer for access. Do not copy it here.
- Old branches in this repo's history may contain secrets. Branch from `main` only.
