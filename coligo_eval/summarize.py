"""Aggregate results/*.csv (from eval_answers.py) into a console table + a LaTeX table.

python summarize.py results/zeroshot.csv results/dense_rag.csv results/hybrid_rag.csv
"""

import csv
import sys
from collections import defaultdict
from statistics import mean, pstdev

from common import percentile, wilson


def main(paths):
    rows = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            rows += list(csv.DictReader(f))
    by_label = defaultdict(list)
    for r in rows:
        by_label[r["label"]].append(r)

    print(
        f"{'system':<14}{'n':>5}{'err':>5}  {'accuracy [95% CI]':<22}{'per-repeat sd':>14}{'swap':>7}"
        f"{'unsupp.':>9}{'p50 ms':>9}{'p95 ms':>9}"
    )
    tex = []
    for label, rs in by_label.items():
        ok = [r for r in rs if not r["error"]]
        errs = len(rs) - len(ok)
        k = sum(int(r["correct"]) for r in ok)
        n = len(ok)
        lo, hi = wilson(k, n)
        reps = defaultdict(list)
        for r in ok:
            reps[r["repeat"]].append(int(r["correct"]))
        per_rep = [mean(v) for v in reps.values()]
        sd = pstdev(per_rep) if len(per_rep) > 1 else 0.0
        swap = sum(int(r["swap_error"]) for r in ok)
        uns = sum(1 for r in ok if int(r["n_unsupported"]) > 0)
        lat = [float(r["latency_ms"]) for r in ok]
        p50, p95 = percentile(lat, 0.5), percentile(lat, 0.95)
        print(
            f"{label:<14}{n:>5}{errs:>5}  {k / n:.2f} [{lo:.2f}, {hi:.2f}]{'':<6}{sd:>12.3f}{swap:>7}{uns:>9}{p50:>9.0f}{p95:>9.0f}"
        )
        tex.append(
            f"{label.replace('_', ' ')} & {k}/{n} ({100 * k / n:.1f}\\%) & [{100 * lo:.1f}, {100 * hi:.1f}] & "
            f"{swap} & {uns} & {p50:.0f} & {p95:.0f} \\\\"
        )

    print("\nPer stratum accuracy:")
    strata = sorted({r["stratum"] for r in rows})
    print(f"{'system':<14}" + "".join(f"{s:>16}" for s in strata))
    for label, rs in by_label.items():
        cells = []
        for s in strata:
            v = [int(r["correct"]) for r in rs if r["stratum"] == s and not r["error"]]
            cells.append(f"{sum(v)}/{len(v)}" if v else "-")
        print(f"{label:<14}" + "".join(f"{c:>16}" for c in cells))

    print(
        "\n% LaTeX (IEEEtran) - paste into Section V, then write the caption yourself"
    )
    print(
        "\\begin{table}[t]\n\\centering\n\\caption{CAPTION}\n\\label{tab:results}\n\\begin{tabular}{lcccccc}\n\\hline"
    )
    print(
        "System & Correct & 95\\% CI & Swaps & Unsupp. & p50 ms & p95 ms \\\\\n\\hline"
    )
    print("\n".join(tex))
    print("\\hline\n\\end{tabular}\n\\end{table}")
    print(
        "\nReview every row with n_unsupported > 0 by hand before calling it a hallucination."
    )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
