#!/usr/bin/env bash
# Run every evaluation configuration against a LOCAL stack and write CSVs.
#
#   scripts/run_all_evals.sh [questions.csv]
#
# - Database: a dedicated "coligo_eval" database (override: EVAL_DB) on the
#   compose Postgres, localhost:${POSTGRES_PORT:-5433}. Never Supabase: the
#   script refuses any DATABASE_URL containing "supabase".
# - Every run: EVAL_MODE=true LLM_FALLBACK_ENABLED=false, the same LLM
#   (LLM_PROVIDER / LLM_MODEL from .env or the environment), --repeats 3, and
#   the configured model name recorded in every CSV row (model_used comes from
#   the server's debug trace).
# - Needs GEMINI_API_KEY (embeddings) and the LLM provider key in .env.
#
# Env overrides: REPEATS (3), PORT (8010), RAG_TOP_K (5), DOCS (space-separated,
# paths inside data/), INCLUDE_RECORD (1), EVAL_DB (coligo_eval),
# OUT_DIR (results/<timestamp>).
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$(pwd)"
PY="$ROOT/.venv/bin/python"
QUESTIONS="${1:-coligo_eval/questions.example.csv}"
REPEATS="${REPEATS:-3}"
PORT="${PORT:-8010}"
INCLUDE_RECORD="${INCLUDE_RECORD:-1}"
DOCS="${DOCS:-data/tnea_2026_brochure.txt}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT_DIR="${OUT_DIR:-results/$STAMP}"
BASE_URL="http://127.0.0.1:$PORT"

PG_USER="${POSTGRES_USER:-dte}"
PG_PASS="${POSTGRES_PASSWORD:-dte_secret}"
# A dedicated database so evaluation never mixes with (or modifies) dev data.
PG_DB="${EVAL_DB:-coligo_eval}"
PG_PORT="${POSTGRES_PORT:-5433}"
export DATABASE_URL="postgresql+asyncpg://$PG_USER:$PG_PASS@localhost:$PG_PORT/$PG_DB"
case "$DATABASE_URL" in *supabase*) echo "refusing to evaluate against Supabase" >&2; exit 1;; esac

# Common evaluation environment (exported to every server and script).
export ENVIRONMENT=evaluation
export EVAL_MODE=true
export LLM_FALLBACK_ENABLED=false
# Pin retrieval depth for every run (.env may carry a different RAG_TOP_K).
export RAG_TOP_K="${RAG_TOP_K:-5}"
export REDIS_URL="${REDIS_URL:-redis://localhost:6379/0}"

# The same model for every run: read once from settings (.env + environment).
CONFIGURED_MODEL="$("$PY" -c 'from api.core.config import settings as s; print(f"{s.LLM_PROVIDER}:{s.LLM_MODEL}")' 2>/dev/null | tail -1)"
export LLM_PROVIDER="${CONFIGURED_MODEL%%:*}"
export LLM_MODEL="${CONFIGURED_MODEL#*:}"

mkdir -p "$OUT_DIR"
ANSWERS="$OUT_DIR/answers.csv"
RETRIEVAL="$OUT_DIR/retrieval.csv"
SERVER_LOG="$OUT_DIR/server.log"
: > "$SERVER_LOG"

SERVER_PID=""
stop_server() {
  if [[ -n "$SERVER_PID" ]] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  SERVER_PID=""
}
trap stop_server EXIT

# start_server "VAR=value ..."  — starts uvicorn with extra flags, waits for /health
start_server() {
  stop_server
  echo "=== server: $* ===" >> "$SERVER_LOG"
  env "$@" "$ROOT/.venv/bin/uvicorn" api.main:app --host 127.0.0.1 --port "$PORT" \
    --no-access-log >> "$SERVER_LOG" 2>&1 &
  SERVER_PID=$!
  for _ in $(seq 1 90); do
    curl -sf "$BASE_URL/health" > /dev/null 2>&1 && return 0
    kill -0 "$SERVER_PID" 2>/dev/null || { echo "server exited; see $SERVER_LOG" >&2; exit 1; }
    sleep 1
  done
  echo "server did not become healthy; see $SERVER_LOG" >&2
  exit 1
}

echo "[1/4] starting compose postgres"
docker compose up -d postgres > /dev/null
for _ in $(seq 1 60); do
  docker exec coligo_postgres pg_isready -U "$PG_USER" > /dev/null 2>&1 && break
  sleep 1
done
if [[ "$(docker exec coligo_postgres psql -U "$PG_USER" -d postgres -Atc \
      "select 1 from pg_database where datname = '$PG_DB'")" != "1" ]]; then
  docker exec coligo_postgres psql -U "$PG_USER" -d postgres -qc "CREATE DATABASE \"$PG_DB\""
  echo "  created database $PG_DB"
fi

echo "[2/4] ingesting corpus (tables, FTS index and cutoff seed are created at startup)"
start_server
# Admin token minted with the server's own JWT secret (no password handling).
TOKEN="$("$PY" -c 'from api.core.security import create_access_token as t; print(t({"role": "admin", "email": "eval@localhost"}))' 2>/dev/null | tail -1)"
ingest() {  # ingest <path> <chunk_mode>
  local body
  body="$(printf '{"document_ref": "%s", "chunk_mode": "%s"}' "$1" "$2")"
  curl -sf -X POST "$BASE_URL/documents/process" -H "Authorization: Bearer $TOKEN" \
    -H 'Content-Type: application/json' -d "$body" \
    | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print("  %s: %s chunks" % (d["document_ref"], d["total_chunks"]))'
}
# Reseed structured cutoffs so blank cells are stored as NULL rows.
curl -sf -X POST "$BASE_URL/cutoffs/seed?force=true" -H "Authorization: Bearer $TOKEN" \
  | "$PY" -c 'import json,sys; print("  tnea_cutoffs rows:", json.load(sys.stdin)["records_seeded"])'
for doc in $DOCS; do
  ingest "$doc" word512
  if [[ "$INCLUDE_RECORD" == "1" ]]; then
    ingest "$doc" record
  fi
done
stop_server

echo "[3/4] retrieval evaluation (k=$RAG_TOP_K)"
CHUNK_MODES="word512"
[[ "$INCLUDE_RECORD" == "1" ]] && CHUNK_MODES="word512 record"
for cm in $CHUNK_MODES; do
  # dense, and hybrid with reranking ON and OFF (rows carry chunk_mode/reranking)
  CHUNK_MODE="$cm" ENABLE_RERANKING=true "$PY" coligo_eval/eval_retrieval.py \
    --questions "$QUESTIONS" --out "$RETRIEVAL" --modes dense,hybrid \
    --k "$RAG_TOP_K" --text-col text_content --task-type ''
  CHUNK_MODE="$cm" ENABLE_RERANKING=false "$PY" coligo_eval/eval_retrieval.py \
    --questions "$QUESTIONS" --out "$RETRIEVAL" --modes hybrid \
    --k "$RAG_TOP_K" --text-col text_content --task-type ''
done

echo "[4/4] answer evaluation ($REPEATS repeats, model $CONFIGURED_MODEL)"
declare -a CONFIGS=(
  "zeroshot|PIPELINE=zeroshot"
  "rag_dense|PIPELINE=rag RETRIEVAL_MODE=dense ENABLE_RERANKING=false NUMERIC_VERIFIER_ACTION=off"
  "rag_hybrid|PIPELINE=rag RETRIEVAL_MODE=hybrid ENABLE_RERANKING=true NUMERIC_VERIFIER_ACTION=off"
  "rag_hybrid_verify|PIPELINE=rag RETRIEVAL_MODE=hybrid ENABLE_RERANKING=true NUMERIC_VERIFIER_ACTION=retry"
  "agent|PIPELINE=langgraph NUMERIC_VERIFIER_ACTION=off"
  "agent_verify|PIPELINE=langgraph NUMERIC_VERIFIER_ACTION=retry"
)
if [[ "$INCLUDE_RECORD" == "1" ]]; then
  CONFIGS+=("rag_hybrid_record|PIPELINE=rag RETRIEVAL_MODE=hybrid ENABLE_RERANKING=true NUMERIC_VERIFIER_ACTION=off CHUNK_MODE=record")
fi

{
  echo "git_commit=$(git rev-parse HEAD)"
  echo "configured_model=$CONFIGURED_MODEL"
  echo "repeats=$REPEATS"
  echo "rag_top_k=$RAG_TOP_K"
  echo "questions=$QUESTIONS"
  echo "docs=$DOCS"
  echo "common=ENVIRONMENT=$ENVIRONMENT EVAL_MODE=$EVAL_MODE LLM_FALLBACK_ENABLED=$LLM_FALLBACK_ENABLED"
} > "$OUT_DIR/manifest.txt"

for entry in "${CONFIGS[@]}"; do
  label="${entry%%|*}"
  read -r -a flags <<< "${entry#*|}"
  echo "--- $label: ${flags[*]}"
  echo "$label=${flags[*]}" >> "$OUT_DIR/manifest.txt"
  start_server "${flags[@]}"
  "$PY" coligo_eval/eval_answers.py --questions "$QUESTIONS" --out "$ANSWERS" \
    --label "$label" --base-url "$BASE_URL" --repeats "$REPEATS" \
    --configured-model "$CONFIGURED_MODEL"
  stop_server
done

echo "done: $OUT_DIR (answers.csv, retrieval.csv, manifest.txt, server.log)"
