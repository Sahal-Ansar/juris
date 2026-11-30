"""Add the answer-level metrics to finished experiments, without running any config again.

    uv run scripts/rescore_answers.py b1-dev-n5-s1 juris_full-dev-n5-s1
    uv run scripts/rescore_answers.py b1-dev-n5-s1 --judge --max-usd 0.10

Options:
    --judge             also judge the final summary's cited sentences with the verifier role's
                        model (answer_faithfulness; calls the model)
    --max-usd USD       most this may spend on paid models (default JURIS_LLM_MAX_USD; with
                        neither, paid calls are refused; see scripts/spend.py)
    --seed S            the judge's seed (default 0)
    --results-dir DIR   default eval/results

Without --judge nothing is called and nothing is spent.
"""

import argparse
import asyncio
import sys
from pathlib import Path

from juris.config import Role, get_settings
from juris.eval.metrics.sentences import LLMSentenceJudge
from juris.eval.rescore import rescore_experiment
from juris.eval.runner import RESULTS_DIR, GatewayFactory
from juris.llm.errors import SpendCapReached

SHOWN = (
    "citation_faithfulness",
    "answer_faithfulness",
    "answer_faithfulness.lenient",
    "answer_faithfulness.checked",
    "relied_faithfulness",
    "relied_faithfulness.lenient",
    "unsupported_claim_rate.positions",
    "unsupported_claim_rate.summary",
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("experiments", nargs="+")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--max-usd", type=float)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    args = ap.parse_args(argv)

    settings = get_settings()
    if args.max_usd is not None:
        if args.max_usd <= 0:
            ap.error("--max-usd must be positive")
        settings = settings.model_copy(update={"llm_max_usd": args.max_usd})
    directories = [args.results_dir / e for e in args.experiments]
    for d in directories:
        if not (d / "experiment.json").exists():
            ap.error(f"no experiment at {d}")

    gateways = GatewayFactory.from_settings(settings)
    judge = (
        LLMSentenceJudge(gateways(), settings.models.for_role(Role.VERIFIER), seed=args.seed)
        if args.judge
        else None
    )

    async def rescore() -> list[tuple[str, dict[str, object]]]:
        return [(d.name, await rescore_experiment(d, judge)) for d in directories]

    try:
        summaries = asyncio.run(rescore())
    except SpendCapReached as exc:
        print(f"STOPPED by the spending cap: {exc}\nFinished calls are cached; re-run to resume.")
        return 3
    print("| experiment | " + " | ".join(SHOWN) + " |")
    print("|---|" + "---|" * len(SHOWN))
    for name, summary in summaries:
        aggregate = summary["aggregate"]
        assert isinstance(aggregate, dict)
        cells = [aggregate.get(m) for m in SHOWN]
        shown = ["n/a" if c is None else f"{c['mean']:.3f} (n={c['n']})" for c in cells]
        print(f"| {name} | " + " | ".join(shown) + " |")
    guard = gateways.guard
    if args.judge and guard is not None and guard.run_cap is not None:
        print(f"paid calls: ${guard.spent():.4f} of ${guard.run_cap:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
