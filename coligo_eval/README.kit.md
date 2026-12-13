# Coligo evaluation kit

Three scripts that produce the numbers for Section V. Each result traces back to a saved raw reply or SQL ranking.

```
pip install "psycopg[binary]" google-genai requests
export DATABASE_URL=postgresql://USER:PASS@localhost:5432/DB
export GEMINI_API_KEY=...
export GEN_MODEL=<the exact generation model your app calls>
```

## 1. Build the question set (about 2 hours, by hand)

```
python eval_retrieval.py --dump-chunks chunks.txt
cp questions.template.jsonl questions.jsonl
```

Write 30–40 questions. Copy each `gold_numbers` value from the official SKCET table, not from Coligo's output. Use `chunks.txt` to label `gold_chunk_indices`.

Aim for about 35% community cutoffs, 25% multi-turn, 20% Tanglish and 20% blank-cell or not-in-corpus questions.

Add `forbidden_numbers` wherever a neighbouring category could be swapped in, such as the BC value on a BCM question. That is how BC/BCM confusion gets counted.

Check the column names first: `psql -c '\d document_chunks'`. If they are not `chunk_index`, `content` and `embedding`, pass `--id-col`, `--text-col` and `--vec-col`.

## 2. Retrieval: dense vs. full-text vs. hybrid RRF (no app changes needed)

```
python eval_retrieval.py --questions questions.jsonl
```

`--task-type` must match how your app embeds queries. Pass `''` if your app sets no task type.

With 11 chunks, top-5 returns 45% of the corpus. Report Hit@1 and MRR, not Recall@5, and say this in the paper.

To measure the BC-vs-OC similarity claim in Sec. IV-C instead of asserting it, run:

```
python eval_retrieval.py --pair-sim "What is the BC cutoff for CSE?" "What is the OC cutoff for CSE?"
```

## 3. End-to-end answers

```
python eval_answers.py --system zeroshot --label zeroshot  --questions questions.jsonl
python eval_answers.py --system chat     --label dense_rag --questions questions.jsonl \
    --chat-url http://localhost:8000/chat --message-field message --session-field session_id --reply-field response
# restart the app with ENABLE_QUERY_REWRITING=False
python eval_answers.py --system chat     --label dense_norewrite --questions questions.jsonl ...
# after moving the hybrid SQL from eval_retrieval.py into the RAG service:
python eval_answers.py --system chat     --label hybrid_rag --questions questions.jsonl ...
python summarize.py results/zeroshot.csv results/dense_rag.csv results/dense_norewrite.csv results/hybrid_rag.csv
```

Match `--message-field`, `--session-field` and `--reply-field` to your `/chat` request and response schema. A dotted path such as `data.answer` works.

Scoring is deterministic, with no LLM judge:

- **correct**: every gold number appears and no forbidden number appears. For a blank cell, the reply must say the value is unavailable and invent no numbers.
- **unsupported**: numbers in the reply that are not gold and not in the question. Read these rows yourself before calling any of them a hallucination.
- **latency**: wall-clock time for the final turn, including network time. Report p50 and p95 with the hardware and network you used.

`--repeats 3` is the default because Gemini output varies even at temperature 0. The summary prints the spread across repeats and a 95% Wilson interval. With n ≈ 35 the interval is wide, so report it rather than a bare percentage.

## Tested and not tested

- Tested: the retrieval SQL (dense, full-text and RRF) against PostgreSQL 16 + pgvector with a toy table, the scoring functions, `/chat` mode against a mock server, and the summary script.
- Not tested: the live Gemini calls (zero-shot generation and query embedding), because no API key was available here. Run 2–3 questions first.
