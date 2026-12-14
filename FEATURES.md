# Coligo: features, tech stack and roadmap

Read this first. It tells you what exists, what we use, how it is deployed, and what is planned.
Last updated: 14 December 2026.

## 1. What Coligo is

A counselling assistant for **TNEA** (Tamil Nadu engineering admissions). Students ask about cutoffs,
colleges, rules and dates in English or Tanglish, on **WhatsApp** or on the **web**. Exact marks come
from a database of official cutoffs, not from the AI's memory.

Live site: https://coligo-college-admission-assistant.onrender.com (chat page at `/demo`, staff portal at `/`).

## 2. What is built

| Area | What works |
|---|---|
| WhatsApp chat | Text, buttons and menus, location, contact card, voice notes in and out |
| Web chat | `/demo` (one HTML page, `demo/coligo_chat.html`) and the Streamlit portal |
| AI agent | LangGraph agent with 10 tools (below), chat memory, Tanglish understanding, a numeric check on answers |
| Cutoff data | 18,123 official rows, TNEA 2023-2025, in the `tnea_cutoffs` table |
| Document search | 2026 brochure, schedule and fee concessions (6 documents, 245 passages) |
| Student tools | Marks to cutoff, rank predictor, college comparison, choice list PDF, upward-movement simulator, placements |
| Staff portal | Colleges, courses, brochures, unanswered questions, analytics, login |
| Quality | 265 tests, ruff, mypy, Docker build, all run in CI |

Agent tools (`api/services/agent/tools.py`): list colleges, query cutoffs, compare colleges,
choice-filling recommendations, search brochures, marks to cutoff, placements, rank predictor,
choice sheet PDF, upward-movement simulation.

## 3. How it fits together

```
 Student (WhatsApp)  --> Meta Cloud API --> /webhook (FastAPI) --+
 Student (browser /demo) ------------------> /chat   (FastAPI) --+--> LangGraph agent --> Gemini
 Staff (Streamlit portal) ----------------------------------------+        |
                                                                           +--> tools --> PostgreSQL
                                                                                          (cutoff table + pgvector passages)
 nginx (public port) -> FastAPI :8001, Streamlit :8501 ;  all inside one Docker image on Render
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
| Web | Streamlit (portal), plain HTML and JavaScript (`/demo`) | |
| PDF | ReportLab (choice sheets) | |
| Hosting | **Render** free plan, one Docker image, nginx in front | 512 MB, sleeps when idle |
| CI/CD | GitHub Actions | section 6 |
| Dev tools | uv, ruff, mypy, pytest, pre-commit | `make setup` |

## 5. Run it on your laptop

```bash
cp .env.example .env              # then fill in the values (never commit .env)
docker compose up -d postgres     # Postgres with pgvector on port 5433
make setup                        # virtual environment, dependencies, pre-commit hooks
make dev                          # API on http://localhost:8000 (Swagger at /docs)
.venv/bin/streamlit run administration_portal/portal.py --server.port 8501   # portal
.venv/bin/pytest -q               # tests (database tests skip if Postgres is down)
```

Cutoffs load automatically at startup when the table is empty. To rebuild the data files from the
raw tables, run `python scripts/build_cutoff_data.py`. `scripts/seed_database.py` creates the tables
and loads the documents.

Settings are environment variables. Names are in `.env.example`: database, `LLM_PROVIDER`,
`GEMINI_API_KEY`, `GEMINI_MODEL`, `GROQ_API_KEY`, `WHATSAPP_*`, `ADMIN_NUMBERS`, `JWT_SECRET_KEY`,
`ADMIN_PASSWORD`, `CORS_ALLOWED_ORIGINS`.

## 6. CI/CD

| Step | Where | When |
|---|---|---|
| Format, lint, type check | `.github/workflows/ci.yml` | every push and pull request to `main` |
| Tests (`pytest`) | `ci.yml` | same |
| Docker build | `ci.yml` | after the two above pass |
| Deploy | Render, from `main` | Render deploys each push to `main` by itself |
| Wait for deploy and smoke test (`/health`, `/demo`) | `.github/workflows/deploy.yml` | after CI succeeds; can also be run by hand |

Needed GitHub secrets: `RENDER_API_KEY` (Render dashboard, Account settings, API keys) and
`RENDER_SERVICE_ID`. If the key is missing or wrong, the workflow warns and still smoke-tests the site.

Working rules: branch from `main`, open a pull request, wait for green CI, then merge.
Render deploys on merge, so keep `main` working.

## 7. Planned features and what to use

| Feature | Plan | Tools | Cost and notes |
|---|---|---|---|
| **Chance meter** | Show how likely a student's mark is to get a college and branch, from past cutoffs | Our cutoff table and plain Python (no machine learning) | Free. Easiest to build; start here |
| **Choice list reviewer** | Student sends a draft list (PDF text or a photo). We check order, safe and dream picks, and missing rules, then explain | Rule checks on the cutoff table; Gemini only writes the explanation; PDF text or Gemini vision as reader | Free. The rules matter more than the AI |
| **Smart alerts** | Remind students of dates (registration, certificate check, rounds, allotment) | APScheduler inside FastAPI, an `alerts` table in Postgres, WhatsApp **message templates** | Free to build. Needs the WhatsApp account unlocked. Meta charges per template message |
| **Demand heatmap** | Which colleges and branches students ask about most | The chat logs already in the database; Altair charts in Streamlit | Free. No new tools |
| **Voice call counsellor** | Talk to Coligo by voice | Option A (recommended first): browser page with a microphone button, Gemini speech-to-text, our agent, Edge-TTS. Option B: a real phone call with Twilio or Exotel plus the same speech tools | A is free and works in a demo. B costs money and Indian numbers need registration |

## 8. Known issues and to-do (pick any)

| # | Issue | Where |
|---|---|---|
| 1 | **SKCET code is wrong.** It is **2718**; the app lists it as 2722 (2722 is Sri Krishna College of Technology) | `api/services/faq_router.py:11`, `placement_service.py:35`, `message_formatter.py:101`, `agent/tools.py:60,71`, `app/services/chart_builder.py` |
| 2 | Refund question after choosing upward movement gets a canned reply about upward movement; the brochure says **75%** is refunded | `faq_router.py` |
| 3 | WhatsApp replies are blocked by Meta (error 131031) until business verification and the business profile are complete | Meta Business settings |
| 4 | Render needs `ADMIN_PASSWORD`, `JWT_SECRET_KEY`, `WHATSAPP_APP_SECRET`; then set `ENVIRONMENT=production` last | Render dashboard |
| 5 | Gemini free tier allows 15 requests per minute; many users at once will see "tiny hiccup" replies | use a paid key before real traffic |
| 6 | `render.yaml` is stale (old service name, Groq) and the live service is not created from it | `render.yaml` |
| 7 | `README.md` is long and partly out of date (it still shows `uvicorn app.main:app`); `features_and_testing_guide.md` is older than this file | docs |
| 8 | Unused deployment files: `docker-compose.prod.yml`, `Caddyfile`, `Dockerfile.portal`, root `requirements.txt` | repo root |
| 9 | Keyword search and the reranker are off on Render. A bigger plan would let us turn them on again | `Dockerfile` |

## 9. Where things are

| Path | What |
|---|---|
| `api/` | FastAPI app: routers, services, agent, models |
| `administration_portal/` | Streamlit staff portal that Render runs (`portal.py`) |
| `app/` | Student-facing Streamlit components that the portal imports |
| `demo/` | The `/demo` chat page |
| `data/` | Cutoff tables and the 2026 documents as text; no secrets |
| `coligo_eval/` | The test program: runs questions through several setups and scores them |
| `scripts/` | Data building and seeding |
| `tests/` | pytest suite |
| `docs/` | Architecture diagrams (`.excalidraw`) |
| `Dockerfile`, `start.sh`, `nginx.conf.template` | How Render builds and starts everything |

## 10. Rules for everyone

- Never commit `.env`, keys, tokens or phone numbers. List names only in docs and messages.
- Never invent or adjust a number. Every figure comes from saved data or a saved test run.
- The research material (test questions, results, paper) is in a **separate private repository**.
  Ask the maintainer for access. Do not copy it here.
- Old branches in this repo's history may contain secrets. Branch from `main` only.
