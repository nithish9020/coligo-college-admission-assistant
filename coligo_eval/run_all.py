"""Orchestrate the evaluation on the dedicated `coligo_2025` database.

  python -m coligo_eval.run_all prepare  --out-dir eval_results/<ts>
  python -m coligo_eval.run_all estimate --out-dir ... --questions gold/questions.jsonl
  python -m coligo_eval.run_all run      --out-dir ... --questions gold/questions.jsonl [--limit 5 --repeats 1]

prepare : creates `coligo_eval` if needed, force-reseeds tnea_cutoffs from the
          cleaned CSVs, stores the knowledge-base texts that are not in the
          database yet in word512 and record chunking modes, records chunk
          counts in manifest.json.
estimate: prints expected LLM calls / tokens / wall time against the provider
          limits, using measured per-config averages from rows already in
          answers.csv when available (otherwise conservative defaults).
run     : for each configuration starts the API with its flags, then runs
          eval_answers (append-only, resumable). Every run uses
          EVAL_MODE=true, LLM_FALLBACK_ENABLED=false, the same model, and the
          production temperature (0.2, hard-coded in the app).

It never touches Supabase or dte_chatbot: DATABASE_URL is forced to the local
`coligo_2025` database and the run aborts if that is not the case.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import importlib.metadata as md
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PG = {"user": "dte", "password": "dte_secret", "port": "5433", "db": "coligo_2025"}
EVAL_DB_URL = f"postgresql+asyncpg://{PG['user']}:{PG['password']}@localhost:{PG['port']}/{PG['db']}"
YEARS = (2025, 2024, 2023)
# Small files first: the free embedding quota is 1,000 passages a day.
KB_DOCS = [
    "data/tnea_2026_brochure.txt",
    "data/tnea_2026_schedule.txt",
    "data/tnea_fee_concessions.txt",
    *(f"data/tnea_{y}_cutoffs.txt" for y in YEARS),
]
CLEAN_CSVS = [f"data/tnea_{y}_table.csv" for y in YEARS]

COMMON_ENV = {
    "DATABASE_URL": EVAL_DB_URL,
    "ENVIRONMENT": "evaluation",
    "EVAL_MODE": "true",
    "LLM_FALLBACK_ENABLED": "false",
    "RAG_TOP_K": "5",
    # room for all 4 kept passages (512 words is about 3,300 characters)
    "RAG_MAX_CONTEXT_CHARS": "20000",
    "CUTOFF_SEED_FILE": ",".join(CLEAN_CSVS),
    "SEMANTIC_CACHE": "off",
    "REDIS_URL": "redis://127.0.0.1:1/0",  # unreachable -> in-memory cache, nothing shared between runs
}

CONFIGS: dict[str, dict[str, str]] = {
    "zeroshot": {"PIPELINE": "zeroshot", "NUMERIC_VERIFIER_ACTION": "off"},
    "rag_dense": {
        "PIPELINE": "rag",
        "RETRIEVAL_MODE": "dense",
        "ENABLE_RERANKING": "false",
        "NUMERIC_VERIFIER_ACTION": "off",
        "CHUNK_MODE": "word512",
    },
    "rag_hybrid": {
        "PIPELINE": "rag",
        "RETRIEVAL_MODE": "hybrid",
        "ENABLE_RERANKING": "true",
        "NUMERIC_VERIFIER_ACTION": "off",
        "CHUNK_MODE": "word512",
    },
    "rag_hybrid_verify": {
        "PIPELINE": "rag",
        "RETRIEVAL_MODE": "hybrid",
        "ENABLE_RERANKING": "true",
        "NUMERIC_VERIFIER_ACTION": "retry",
        "CHUNK_MODE": "word512",
    },
    "agent": {
        "PIPELINE": "langgraph",
        "NUMERIC_VERIFIER_ACTION": "off",
        "CHUNK_MODE": "word512",
    },
    "agent_verify": {
        "PIPELINE": "langgraph",
        "NUMERIC_VERIFIER_ACTION": "retry",
        "CHUNK_MODE": "word512",
    },
    "rag_hybrid_record": {
        "PIPELINE": "rag",
        "RETRIEVAL_MODE": "hybrid",
        "ENABLE_RERANKING": "true",
        "NUMERIC_VERIFIER_ACTION": "off",
        "CHUNK_MODE": "record",
    },
    # C5 ablation (multi-turn stratum only)
    "rag_hybrid_norewrite": {
        "PIPELINE": "rag",
        "RETRIEVAL_MODE": "hybrid",
        "ENABLE_RERANKING": "true",
        "NUMERIC_VERIFIER_ACTION": "off",
        "CHUNK_MODE": "word512",
        "ENABLE_QUERY_REWRITING": "false",
    },
}
MAIN_CONFIGS = list(CONFIGS)[:7]

# Conservative defaults until measured (LLM calls per turn, tokens per call).
DEFAULT_COST = {
    "zeroshot": (1, 1500),
    "rag_dense": (1, 3500),
    "rag_hybrid": (1, 3500),
    "rag_hybrid_verify": (1.3, 3800),
    "agent": (2.5, 3000),
    "agent_verify": (2.8, 3000),
    "rag_hybrid_record": (1, 3000),
    "rag_hybrid_norewrite": (1, 3500),
}


def sha(path: str) -> str:
    p = ROOT / path
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def configured_model() -> tuple[str, str]:
    from api.core.config import settings

    if settings.LLM_PROVIDER.lower() == "gemini":
        return "gemini", settings.GEMINI_MODEL
    return settings.LLM_PROVIDER, settings.LLM_MODEL


def load_manifest(out_dir: Path) -> dict:
    p = out_dir / "manifest.json"
    return json.loads(p.read_text()) if p.exists() else {}


def save_manifest(out_dir: Path, update: dict) -> dict:
    m = load_manifest(out_dir)
    for k, v in update.items():
        if isinstance(v, dict) and isinstance(m.get(k), dict):
            m[k].update(v)
        else:
            m[k] = v
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_text(json.dumps(m, indent=2, sort_keys=True))
    return m


def base_manifest(questions: str | None) -> dict:
    provider, model = configured_model()
    pkgs = {}
    for name in (
        "fastapi",
        "sqlalchemy",
        "asyncpg",
        "pgvector",
        "pypdf",
        "google-genai",
        "openai",
        "langgraph",
        "langchain-core",
        "langchain-openai",
        "langchain-google-genai",
        "flashrank",
        "httpx",
        "matplotlib",
    ):
        try:
            pkgs[name] = md.version(name)
        except md.PackageNotFoundError:
            pkgs[name] = None
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    dirty = bool(
        subprocess.run(
            ["git", "status", "--porcelain", "api", "coligo_eval", "data"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        ).stdout.strip()
    )
    return {
        "git_commit": commit,
        "git_dirty_code_or_data": dirty,
        "model": {
            "provider": provider,
            "model": model,
            "temperature": 0.2,
            "fallback_enabled": False,
        },
        "common_flags": {k: v for k, v in COMMON_ENV.items() if k != "DATABASE_URL"},
        "database": f"localhost:5433/{PG['db']}",
        "config_flags": CONFIGS,
        "dataset_sha256": {
            **{p: sha(p) for p in (*KB_DOCS, *CLEAN_CSVS)},
            **({questions: sha(questions)} if questions else {}),
        },
        "python": sys.version.split()[0],
        "packages": pkgs,
    }


class Server:
    def __init__(self, flags: dict[str, str], port: int, log: Path) -> None:
        self.flags = flags
        self.env = {**os.environ, **COMMON_ENV, **flags}
        if "supabase" in self.env["DATABASE_URL"] or not self.env[
            "DATABASE_URL"
        ].endswith(f"/{PG['db']}"):
            raise SystemExit(
                "refusing: DATABASE_URL is not the local evaluation database"
            )
        self.port, self.log = port, log
        self.proc: subprocess.Popen | None = None

    def __enter__(self) -> str:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        logf = self.log.open("a")
        shown = {
            k: self.env[k]
            for k in sorted(set(COMMON_ENV) | set(self.flags))
            if k != "DATABASE_URL"
        }
        logf.write(f"\n===== {utc_now()} flags={json.dumps(shown)}\n")
        logf.flush()
        self.proc = subprocess.Popen(
            [
                str(ROOT / ".venv/bin/uvicorn"),
                "api.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--no-access-log",
            ],
            cwd=ROOT,
            env=self.env,
            stdout=logf,
            stderr=subprocess.STDOUT,
        )
        import httpx

        url = f"http://127.0.0.1:{self.port}"
        for _ in range(120):
            if self.proc.poll() is not None:
                raise SystemExit(f"server exited early; see {self.log}")
            try:
                if httpx.get(url + "/health", timeout=2).status_code == 200:
                    return url
            except httpx.HTTPError:
                pass
            time.sleep(1)
        raise SystemExit(f"server not healthy; see {self.log}")

    def __exit__(self, *exc) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def ensure_database() -> None:
    q = f"select 1 from pg_database where datname = '{PG['db']}'"
    have = subprocess.run(
        [
            "docker",
            "exec",
            "coligo_postgres",
            "psql",
            "-U",
            PG["user"],
            "-d",
            "postgres",
            "-Atc",
            q,
        ],
        capture_output=True,
        text=True,
    ).stdout.strip()
    if have != "1":
        subprocess.run(
            [
                "docker",
                "exec",
                "coligo_postgres",
                "psql",
                "-U",
                PG["user"],
                "-d",
                "postgres",
                "-qc",
                f'CREATE DATABASE "{PG["db"]}"',
            ],
            check=True,
        )
        print(f"created database {PG['db']}")


def admin_token() -> str:
    from api.core.security import create_access_token

    return create_access_token({"role": "admin", "email": "eval@localhost"})


def stored_chunks() -> dict[str, int]:
    """Documents already in the evaluation database and their chunk counts."""
    out = subprocess.run(
        [
            "docker",
            "exec",
            "coligo_postgres",
            "psql",
            "-U",
            PG["user"],
            "-d",
            PG["db"],
            "-Atc",
            "select d.document_ref, count(c.id) from documents d "
            "join document_chunks c on c.document_id = d.id group by 1",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {
        ref: int(n) for ref, n in (line.rsplit("|", 1) for line in out.splitlines())
    }


def cmd_prepare(a) -> None:
    import httpx

    out = Path(a.out_dir)
    ensure_database()
    headers = {"Authorization": f"Bearer {admin_token()}"}
    with Server({}, a.port, out / "server.log") as url:
        seed = httpx.post(
            f"{url}/cutoffs/seed?force=true", headers=headers, timeout=120
        )
        seed.raise_for_status()
        chunks = {}
        stored = stored_chunks()
        for doc in KB_DOCS:
            for mode in ("word512", "record"):
                ref = doc + ("#record" if mode == "record" else "")
                if ref in stored:
                    chunks[ref] = stored[ref]
                    continue
                r = httpx.post(
                    f"{url}/documents/process",
                    headers=headers,
                    timeout=1800,
                    json={"document_ref": doc, "chunk_mode": mode},
                )
                r.raise_for_status()
                chunks[ref] = r.json()["total_chunks"]
                print(f"  {ref}: {chunks[ref]} chunks", flush=True)
    m = save_manifest(
        out,
        {
            **base_manifest(None),
            "prepare": {
                "at": utc_now(),
                "tnea_cutoffs_rows": seed.json()["records_seeded"],
                "kb_chunks": chunks,
            },
        },
    )
    print(json.dumps(m["prepare"], indent=2))


def measured_costs(answers: Path) -> dict[str, tuple[float, float]]:
    if not answers.exists():
        return {}
    agg: dict[str, list[float]] = {}
    with answers.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["error"] or not r["llm_calls"]:
                continue
            calls, tok, turns = (
                float(r["llm_calls"]),
                float(r["llm_tokens"] or 0),
                float(r["n_turns"]),
            )
            a_ = agg.setdefault(r["label"], [0, 0, 0])
            a_[0] += calls
            a_[1] += tok
            a_[2] += turns
    return {
        k: (v[0] / v[2], v[1] / v[0] if v[0] else 0) for k, v in agg.items() if v[2]
    }


def cmd_estimate(a, quiet: bool = False) -> dict:
    from coligo_eval.common import load_questions

    items = load_questions(a.questions)[: a.limit or None]
    measured = measured_costs(Path(a.out_dir) / "answers.csv")
    configs = a.configs.split(",")
    total_calls = total_tokens = 0.0
    lines = []
    for c in configs:
        qs = [
            i
            for i in items
            if c != "rag_hybrid_norewrite" or i["stratum"] == "multi_turn"
        ]
        turns = sum(len(i["turns"]) for i in qs) * a.repeats
        cpt, tpc = measured.get(c, DEFAULT_COST[c])
        calls, tokens = turns * cpt, turns * cpt * tpc
        total_calls += calls
        total_tokens += tokens
        src = "measured" if c in measured else "default"
        lines.append(
            f"  {c:<22} turns={turns:>4} calls~{calls:>6.0f} tokens~{tokens:>9.0f} ({src})"
        )
    minutes_tpm = total_tokens / a.tpm if a.tpm else 0
    days_rpd = total_calls / a.rpd if a.rpd else 0
    days_tpd = total_tokens / a.tpd if a.tpd else 0
    est = {
        "llm_calls": round(total_calls),
        "tokens": round(total_tokens),
        "minutes_at_tpm": round(minutes_tpm),
        "days_at_rpd": round(days_rpd, 2),
        "days_at_tpd": round(days_tpd, 2),
    }
    if not quiet:
        print("\n".join(lines))
        print(f"TOTAL ~{est['llm_calls']} LLM calls, ~{est['tokens']:,} tokens")
        print(f"  token pacing ({a.tpm}/min): >= {minutes_tpm:.0f} min")
        print(
            f"  request quota ({a.rpd}/day): {days_rpd:.2f} days;  token quota ({a.tpd}/day): {days_tpd:.2f} days"
        )
    return est


def cmd_run(a) -> None:
    from coligo_eval.common import load_questions
    from coligo_eval.eval_answers import DailyQuotaExhausted, evaluate

    out = Path(a.out_dir)
    items = load_questions(a.questions)[: a.limit or None]
    provider, model = configured_model()
    est = cmd_estimate(a)
    started = utc_now()
    save_manifest(
        out,
        {
            **base_manifest(a.questions),
            "runs": {
                f"{started}": {
                    "configs": a.configs,
                    "repeats": a.repeats,
                    "limit": a.limit,
                    "estimate": est,
                }
            },
        },
    )
    totals = {}
    try:
        for c in a.configs.split(","):
            qs = [
                i
                for i in items
                if c != "rag_hybrid_norewrite" or i["stratum"] == "multi_turn"
            ]
            print(f"\n=== {c}: {len(qs)} questions x {a.repeats} repeats ===")
            with Server(
                {
                    **CONFIGS[c],
                    "LLM_PROVIDER": provider,
                    "GEMINI_MODEL" if provider == "gemini" else "LLM_MODEL": model,
                },
                a.port,
                out / "server.log",
            ) as url:
                totals[c] = evaluate(
                    qs,
                    out / "answers.csv",
                    c,
                    url,
                    a.repeats,
                    f"{provider}:{model}",
                    tpm=a.tpm,
                    rpm=a.rpm,
                )
    except DailyQuotaExhausted as e:
        print(
            f"\nSTOPPED: provider daily quota exhausted: {e}\nRe-run the same command later; finished rows are kept."
        )
        totals["stopped"] = str(e)[:300]
    finally:
        save_manifest(
            out,
            {
                "runs": {
                    started: {
                        "configs": a.configs,
                        "repeats": a.repeats,
                        "limit": a.limit,
                        "estimate": est,
                        "ended": utc_now(),
                        "counts": totals,
                    }
                }
            },
        )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["prepare", "estimate", "run"])
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--questions")
    ap.add_argument("--configs", default=",".join(MAIN_CONFIGS))
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--port", type=int, default=8010)
    ap.add_argument("--tpm", type=int, default=8000, help="provider tokens/minute")
    ap.add_argument(
        "--rpm", type=int, default=0, help="provider requests/minute (0 = no pacing)"
    )
    ap.add_argument("--rpd", type=int, default=1000, help="provider requests/day")
    ap.add_argument("--tpd", type=int, default=200000, help="provider tokens/day")
    a = ap.parse_args()
    {"prepare": cmd_prepare, "estimate": cmd_estimate, "run": cmd_run}[a.command](a)


if __name__ == "__main__":
    main()
