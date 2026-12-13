"""Do the automatic graders agree with each other? (PLAN 10.4, the substitute for a human check)

    uv run scripts/grader_consistency.py

No model call: reads the stored scores of the five systems on the 42 test items. Prints the
Spearman rank correlation, over runs, between the rubric (an LLM grader reading the answer
beside the gold answer) and measures made another way: key points (another grader prompt),
authority recall (no model), answer faithfulness (the sentence judge) and unsupported claims.
A rubric that scored answers at random, or on their style alone, would not follow them.
"""

import statistics
import sys
from collections.abc import Sequence

from juris.eval.compare import load_experiment
from juris.eval.runner import RESULTS_DIR

SYSTEMS = {
    "B0": "b0-test-n42-s1-main",
    "B1": "b1-test-n42-s1-main",
    "B2": "b2-test-n42-s1-main",
    "juris_full": "juris_full-test-n42-s1-main",
    "juris_v2": "juris_v2-test-n42-s1-main",
}
PAIRS = (
    ("quality_rubric", "key_point_coverage"),
    ("quality_rubric.completeness", "key_point_coverage"),
    ("quality_rubric", "authority_recall"),
    ("quality_rubric.correctness", "answer_faithfulness"),
    ("quality_rubric", "unsupported_claim_rate"),
)


def ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    return statistics.correlation(ranks(xs), ranks(ys))


def main() -> int:
    per_item = {n: load_experiment(RESULTS_DIR / e).per_item for n, e in SYSTEMS.items()}
    print("| Rubric score | Other measure | All runs | n | " + " | ".join(SYSTEMS) + " |")
    print("|---|---|---|---|" + "---|" * len(SYSTEMS))
    for a, b in PAIRS:
        cells, xs_all, ys_all = [], [], []
        for name in SYSTEMS:
            pairs = [
                (v[a], v[b])
                for v in per_item[name].values()
                if v.get(a) is not None and v.get(b) is not None
            ]
            xs, ys = [float(p[0] or 0) for p in pairs], [float(p[1] or 0) for p in pairs]
            xs_all += xs
            ys_all += ys
            rho = spearman(xs, ys)
            cells.append("n/a" if rho is None else f"{rho:+.2f}")
        rho = spearman(xs_all, ys_all)
        print(f"| {a} | {b} | {rho:+.2f} | {len(xs_all)} | " + " | ".join(cells) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
