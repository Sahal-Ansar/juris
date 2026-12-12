"""Hand labels and probes for the answer_faithfulness judge (D-076, D-077).

    uv run scripts/answer_sheet.py build EXPERIMENT...   # label.html and key.json; no calls
    uv run scripts/answer_sheet.py score [--labels F]    # labels against the judge; no calls
    uv run scripts/answer_sheet.py probe --max-usd USD   # changed sentences; calls the judge

Open eval/answers/label.html in a browser, label the sentences (any number, from the top), press
"Download labels" and save the file as eval/answers/labels.json. Do not open key.json before: it
says which config wrote each sentence.

``probe`` needs the sheet's runs judged first (``rescore_answers.py --judge``): their labels
are the baseline. Faulty rewrites are read from mutations.json ({"AS-001": {"negated": ...,
"overstated": ...}}). It writes probes.json and prints how the labels moved.

Options:
    --out DIR          default eval/answers
    --results-dir DIR  default eval/results
    --seed S           the order of the sentences (build; default 0)
    --labels FILE      score these labels (default <out>/labels.json)
    --n N              probe the first N sentences (default 30)
    --max-usd USD      most the probes may spend (default JURIS_LLM_MAX_USD; else refused)
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from juris.config import REPO_ROOT, Role, get_settings
from juris.eval.answer_probes import build_probes, probe_report
from juris.eval.answer_sheet import agreement, collect, judge_labels, key, render_page
from juris.eval.metrics.sentences import LLMSentenceJudge, SentenceJudgement
from juris.eval.runner import RESULTS_DIR, GatewayFactory
from juris.llm.errors import SpendCapReached

OUT_DIR = REPO_ROOT / "eval" / "answers"
TEMPLATE = Path(__file__).resolve().parent / "answer_sheet.html"


def _write(path: Path, data: Any) -> None:
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


def build(args: argparse.Namespace) -> int:
    directories = [args.results_dir / e for e in args.experiments]
    for d in directories:
        if not (d / "experiment.json").exists():
            print(f"no experiment at {d}")
            return 2
    if (args.out / "key.json").exists():
        print(f"{args.out / 'key.json'} exists: labels made for it would no longer match. Move it.")
        return 2
    rows = collect(directories, args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    page = render_page(rows, TEMPLATE.read_text(encoding="utf-8"))
    (args.out / "label.html").write_text(page, encoding="utf-8", newline="\n")
    _write(
        args.out / "key.json",
        {"seed": args.seed, "experiments": args.experiments, "sentences": key(rows)},
    )
    print(f"{len(rows)} sentences: {args.out / 'label.html'}")
    return 0


def score(args: argparse.Namespace) -> int:
    stored = json.loads((args.out / "key.json").read_text(encoding="utf-8"))
    path = args.labels or args.out / "labels.json"
    if not path.exists():
        print(f"no labels at {path}: label some sentences in label.html first")
        return 2
    labels = json.loads(path.read_text(encoding="utf-8"))["labels"]
    judged = judge_labels([args.results_dir / e for e in stored["experiments"]])
    result = agreement(stored["sentences"], labels, judged)
    print(json.dumps(result, indent=2))
    if result["n"] == 0:
        print("no sentence has both a hand label and the judge's (rescore_answers.py --judge)")
    return 0


def probe(args: argparse.Namespace) -> int:
    stored = json.loads((args.out / "key.json").read_text(encoding="utf-8"))
    directories = [args.results_dir / e for e in stored["experiments"]]
    rows = collect(directories, stored["seed"])
    if [r.text for r in rows] != [s["text"] for s in stored["sentences"]]:
        print("the stored runs no longer give the sheet's sentences")
        return 2
    judged = judge_labels(directories)
    base = {r.id: judged[(r.experiment, r.run, r.number)]["label"] for r in rows[: args.n]
            if (r.experiment, r.run, r.number) in judged}  # fmt: skip
    if len(base) < min(args.n, len(rows)):
        print("judge the sheet's runs first: rescore_answers.py EXPERIMENT... --judge")
        return 2
    mutations_path = args.out / "mutations.json"
    mutations = (
        json.loads(mutations_path.read_text(encoding="utf-8")) if mutations_path.exists() else {}
    )
    probes = build_probes(rows, mutations, n=args.n, seed=stored["seed"])

    settings = get_settings()
    if args.max_usd is not None:
        settings = settings.model_copy(update={"llm_max_usd": args.max_usd})
    gateways = GatewayFactory.from_settings(settings)
    judge = LLMSentenceJudge(gateways(), settings.models.for_role(Role.VERIFIER))
    try:
        judgements = asyncio.run(judge([p.sentence for p in probes]))
    except SpendCapReached as exc:
        print(f"STOPPED by the spending cap: {exc}\nFinished calls are cached; re-run to resume.")
        return 3
    labels: dict[str, str] = {}
    out = []
    for p, j in zip(probes, judgements, strict=True):
        row: dict[str, Any] = {"id": p.id, "kind": p.kind, "text": p.sentence.text}
        if isinstance(j, SentenceJudgement):
            labels[p.id] = j.label
            row |= {"label": j.label, "says": j.says, "set_aside": j.set_aside}
        row["reason"] = j.reason
        out.append(row)
    report = probe_report(probes, labels, base, {r.id: r.experiment for r in rows[: args.n]})
    _write(args.out / "probes.json", {"prompt": judge.prompt, "report": report, "probes": out})
    print(json.dumps(report, indent=2))
    guard = gateways.guard
    if guard is not None and guard.run_cap is not None:
        print(f"paid calls: ${guard.spent():.4f} of ${guard.run_cap:.4f}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("build", "score", "probe"):
        p = sub.add_parser(name)
        if name == "build":
            p.add_argument("experiments", nargs="+")
            p.add_argument("--seed", type=int, default=0)
        if name == "score":
            p.add_argument("--labels", type=Path)
        if name == "probe":
            p.add_argument("--n", type=int, default=30)
            p.add_argument("--max-usd", type=float)
        p.add_argument("--out", type=Path, default=OUT_DIR)
        p.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    args = ap.parse_args(argv)
    if getattr(args, "max_usd", None) is not None and args.max_usd <= 0:
        ap.error("--max-usd must be positive")
    return {"build": build, "score": score, "probe": probe}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
