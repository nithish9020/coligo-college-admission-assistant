"""Re-score saved replies offline (no LLM calls): recompute every scoring
column of an answers.csv from its stored `reply` with the current
deterministic scorer and the given question file. Writes a new CSV; the input
is never modified.

  python -m coligo_eval.rescore IN.csv --questions gold/questions.jsonl --out OUT.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from coligo_eval.common import load_questions  # noqa: E402
from coligo_eval.eval_answers import FIELDS, score_item  # noqa: E402

SCORE_FIELDS = FIELDS[FIELDS.index("correct") : FIELDS.index("path")]


def rescore(in_path: str, questions: str, out_path: str) -> int:
    items = {i["id"]: i for i in load_questions(questions)}
    with open(in_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r["error"]:
            continue
        r.update(score_item(items[r["id"]], r["reply"]))
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return len(rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("in_csv")
    ap.add_argument("--questions", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    print(f"rescored {rescore(a.in_csv, a.questions, a.out)} rows -> {a.out}")
