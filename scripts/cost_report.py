"""Cost and latency of the stored test runs (PLAN 10.3).

    uv run scripts/cost_report.py
        Markdown tables: per system, per stage and per role of the Juris profiles, and the
        ablations
    uv run scripts/cost_report.py --plot docs/eval/img/cost_quality.svg
        also draw quality against cost per case for the five systems

Reads ``eval/results/<experiment>/runs/*/`` (``calls.json``, ``events.jsonl``) and the scores.

- Dollars are the list price of every call, cache hits included, as ``cost_latency`` counts
  them: a warm cache must not make a profile look cheaper.
- Verifier calls carry no stage tag. Each is given to the stage that was open when it was made.
- Seconds are the span from a stage's start to its end, and the mean over the runs in which
  no call of that stage came from the cache ("replayed" when there is no such run), so the
  stages add up to the run. Stage times are skewed: the median run is given too. A run's own
  seconds count when at most a quarter of its calls were cache hits: a few hits are the same
  citation checked twice in one run. Runs shared the provider's rate limit with the other runs
  in flight, so the times are an upper bound on a run alone.
"""

import argparse
import json
import math
import statistics
import sys
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from juris.config import DEFAULT_PRICES
from juris.eval.compare import Experiment, load_experiment, paired
from juris.eval.runner import RESULTS_DIR
from juris.eval.stats import aggregate
from juris.llm.cost import cost_usd

SYSTEMS = {
    "B0": "b0-test-n42-s1-main",
    "B1": "b1-test-n42-s1-main",
    "B2": "b2-test-n42-s1-main",
    "juris_full": "juris_full-test-n42-s1-main",
    "juris_v2": "juris_v2-test-n42-s1-main",
}
ABLATIONS = (
    "no_opponent",
    "no_precedent_analyst",
    "no_rebuttal",
    "no_cross_exam",
    "no_jury",
    "no_verifier_gates",
)
STAGES = ("S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10")
STAGE_NAMES = {
    "S0": "framing",
    "S1": "research",
    "S2": "opening",
    "S3": "precedent",
    "S4": "verify",
    "S5": "rebuttal",
    "S6": "cross-examination",
    "S7": "verify",
    "S8": "jury",
    "S9": "judge",
    "S10": "final verify",
}
LIVE_SHARE = 0.25  # a run with more cache hits than this was replayed; its seconds are not used
ROLES = {
    "issue_framer": "issue framer",
    "counsel_a": "counsel",
    "counsel_b": "counsel",
    "precedent_analyst": "precedent analyst",
    "cross_examiner": "cross-examiner",
    "juror_1": "jurors",
    "juror_2": "jurors",
    "juror_3": "jurors",
    "judge": "judge",
    "judge_reviewer": "judge",
    "citation_verifier": "verifier",
}


@dataclass
class Sum:
    calls: int = 0
    cached: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    usd: float = 0.0

    def add(self, call: dict[str, object]) -> None:
        tokens_in, tokens_out = int(str(call["input_tokens"])), int(str(call["output_tokens"]))
        self.calls += 1
        self.cached += bool(call["cached"])
        self.tokens_in += tokens_in
        self.tokens_out += tokens_out
        self.usd += cost_usd(str(call["model"]), tokens_in, tokens_out, DEFAULT_PRICES) or 0.0


@dataclass
class Profile:
    """One experiment, summed over its runs."""

    runs: int = 0
    total: Sum = field(default_factory=Sum)
    by_stage: dict[str, Sum] = field(default_factory=lambda: defaultdict(Sum))
    by_role: dict[str, Sum] = field(default_factory=lambda: defaultdict(Sum))
    stage_seconds: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    run_seconds: list[float] = field(default_factory=list)  # live runs only


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def read_profile(directory: Path) -> Profile:
    out = Profile()
    for run in sorted((directory / "runs").iterdir()):
        calls_path = run / "calls.json"
        if not calls_path.exists():
            continue
        out.runs += 1
        events = [
            json.loads(line)
            for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        window: dict[str, list[datetime]] = {}
        for ev in events:
            if ev["type"] in ("stage_started", "stage_completed"):
                window.setdefault(ev["stage"], []).append(_ts(ev["ts"]))
        cached_in: dict[str, int] = defaultdict(int)
        calls = json.loads(calls_path.read_text(encoding="utf-8"))
        for call in calls:
            tags = call["tags"]
            stage = tags.get("stage")
            if stage is None:
                at = _ts(call["at"])
                stage = next(
                    (s for s, w in window.items() if len(w) == 2 and w[0] <= at <= w[1]), "-"
                )
            out.total.add(call)
            out.by_stage[stage].add(call)
            out.by_role[ROLES.get(tags.get("agent", ""), tags.get("agent", "?"))].add(call)
            cached_in[stage] += bool(call["cached"])
        for stage, w in window.items():
            if len(w) == 2 and not cached_in[stage]:
                out.stage_seconds[stage].append((w[1] - w[0]).total_seconds())
        if sum(cached_in.values()) <= LIVE_SHARE * len(calls) and len(events) > 1:
            out.run_seconds.append((_ts(events[-1]["ts"]) - _ts(events[0]["ts"])).total_seconds())
    return out


def _mean(e: Experiment, metric: str) -> str:
    agg = aggregate([v.get(metric) for v in e.per_item.values()])
    return "n/a" if agg is None else f"{agg.mean:.3f}"


def _seconds(values: Sequence[float]) -> str:
    return f"{statistics.mean(values):.0f}" if values else "replayed"


def systems_table(profiles: dict[str, Profile], scores: dict[str, Experiment]) -> str:
    rows = [
        "| System | Calls | Input tokens | Output tokens | Dollars | Seconds (mean) "
        "| Seconds (median) | answer_faithfulness | quality_rubric |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for name, p in profiles.items():
        n = p.runs
        rows.append(
            f"| {name} | {p.total.calls / n:.0f} | {p.total.tokens_in / n:,.0f} "
            f"| {p.total.tokens_out / n:,.0f} | {p.total.usd / n:.4f} "
            f"| {_seconds(p.run_seconds)} "
            f"| {f'{statistics.median(p.run_seconds):.0f}' if p.run_seconds else 'replayed'} "
            f"| {_mean(scores[name], 'answer_faithfulness')} "
            f"| {_mean(scores[name], 'quality_rubric')} |"
        )
    return "\n".join(rows)


def breakdown_table(p: Profile, by: dict[str, Sum], keys: Iterable[str], stages: bool) -> str:
    head = "| Stage | Calls | Input tokens | Output tokens | Dollars | Share | Seconds (mean) |"
    if not stages:
        head = "| Role | Calls | Input tokens | Output tokens | Dollars | Share |"
    rows = [head, "|---|" + "---|" * (head.count("|") - 2)]
    n = p.runs
    for key in keys:
        s = by.get(key, Sum())
        label = f"{key} {STAGE_NAMES[key]}" if stages else key
        row = (
            f"| {label} | {s.calls / n:.1f} | {s.tokens_in / n:,.0f} | {s.tokens_out / n:,.0f} "
            f"| {s.usd / n:.4f} | {100 * s.usd / p.total.usd:.0f}% |"
        )
        if stages:
            row += f" {_seconds(p.stage_seconds.get(key, []))} |"
        rows.append(row)
    return "\n".join(rows)


def ablation_table(results: Path) -> str:
    full = load_experiment(results / SYSTEMS["juris_full"])
    rows = [
        "| Role off | Dollars | Against juris_full | answer_faithfulness | quality_rubric |",
        "|---|---|---|---|---|",
    ]
    for name in ABLATIONS:
        e = load_experiment(results / f"{name}-test-n21-s1-abl")
        cells = []
        for metric in ("cost_latency.usd", "answer_faithfulness", "quality_rubric"):
            d = paired(full, e, metric)
            assert d is not None
            cells.append(d)
        usd, faith, quality = cells
        rows.append(
            f"| {name} | {usd.mean_b:.4f} | {100 * (usd.mean_b / usd.mean_a - 1):+.0f}% "
            f"| {faith.mean_b - faith.mean_a:+.3f} (p = {faith.p:.3f}) "
            f"| {quality.mean_b - quality.mean_a:+.3f} (p = {quality.p:.3f}) |"
        )
    return "\n".join(rows)


# ---- the plot: plain SVG, no plotting library

BLUE, ORANGE = "#257de0", "#f47230"  # categorical slots 1 and 2, checked for colour blindness
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
X_MIN, X_MAX = 0.001, 0.2
PLOT_W, PLOT_H, TOP, LEFT, GAP = 350, 250, 78, 56, 76
# where each label sits from its point: (dx, dy, anchor)
LABELS = {
    "B0": (10, 4, "start"),
    "B1": (10, 4, "start"),
    "B2": (10, -6, "start"),
    "juris_full": (-10, 14, "end"),
    "juris_v2": (-10, -8, "end"),
}


def _x(usd: float) -> float:
    span = math.log10(X_MAX) - math.log10(X_MIN)
    return PLOT_W * (math.log10(usd) - math.log10(X_MIN)) / span


def _panel(
    left: float,
    title: str,
    metric: str,
    y_lo: float,
    y_hi: float,
    ticks: Sequence[float],
    fmt: str,
    profiles: dict[str, Profile],
    scores: dict[str, Experiment],
    note: str | None,
) -> list[str]:
    def y(v: float) -> float:
        return TOP + PLOT_H * (1 - (v - y_lo) / (y_hi - y_lo))

    out = [
        f'<text x="{left}" y="{TOP - 16}" font-size="13" font-weight="600" fill="{INK}">'
        f"{title}</text>"
    ]
    for t in ticks:
        out.append(
            f'<line x1="{left}" x2="{left + PLOT_W}" y1="{y(t):.1f}" y2="{y(t):.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        out.append(
            f'<text x="{left - 8}" y="{y(t) + 4:.1f}" font-size="11" fill="{INK2}" '
            f'text-anchor="end">{format(t, fmt)}</text>'
        )
    for usd, label in ((0.001, "$0.001"), (0.01, "$0.01"), (0.1, "$0.10")):
        gx = left + _x(usd)
        out.append(
            f'<line x1="{gx:.1f}" x2="{gx:.1f}" y1="{TOP}" y2="{TOP + PLOT_H}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        out.append(
            f'<text x="{gx:.1f}" y="{TOP + PLOT_H + 18}" font-size="11" fill="{INK2}" '
            f'text-anchor="middle">{label}</text>'
        )
    out.append(
        f'<line x1="{left}" x2="{left + PLOT_W}" y1="{TOP + PLOT_H}" y2="{TOP + PLOT_H}" '
        f'stroke="{AXIS}" stroke-width="1"/>'
    )
    out.append(
        f'<text x="{left + PLOT_W / 2}" y="{TOP + PLOT_H + 40}" font-size="11" fill="{INK2}" '
        f'text-anchor="middle">Dollars per case at list price (log scale)</text>'
    )
    marks, labels = [], []
    for name, p in profiles.items():
        agg = aggregate([v.get(metric) for v in scores[name].per_item.values()])
        if agg is None:
            continue
        cx = left + _x(p.total.usd / p.runs)
        colour = ORANGE if name.startswith("juris") else BLUE
        marks.append(
            f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{y(agg.lo):.1f}" y2="{y(agg.hi):.1f}" '
            f'stroke="{colour}" stroke-width="1.5" stroke-linecap="round"/>'
        )
        marks.append(
            f'<circle cx="{cx:.1f}" cy="{y(agg.mean):.1f}" r="5" fill="{colour}" '
            f'stroke="#ffffff" stroke-width="2"><title>{name}: {agg.mean:.3f} '
            f"({agg.lo:.3f} to {agg.hi:.3f}), ${p.total.usd / p.runs:.4f} a case</title></circle>"
        )
        dx, dy, anchor = LABELS[name]
        labels.append(
            f'<text x="{cx + dx:.1f}" y="{y(agg.mean) + dy:.1f}" font-size="12" fill="{INK}" '
            f'text-anchor="{anchor}">{name}</text>'
        )
    if note:
        out.append(
            f'<text x="{left + 6}" y="{TOP + PLOT_H - 8}" font-size="11" fill="{INK2}">'
            f"{note}</text>"
        )
    return out + marks + labels


def plot(profiles: dict[str, Profile], scores: dict[str, Experiment]) -> str:
    width = LEFT + PLOT_W + GAP + PLOT_W + 24
    height = TOP + PLOT_H + 56
    right = LEFT + PLOT_W + GAP
    body = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" font-family=\'{FONT}\' role="img" '
        'aria-label="Answer faithfulness and quality against dollars per case for B0, B1, B2, '
        'juris_full and juris_v2 on the 42 test items">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{LEFT}" y="22" font-size="14" font-weight="600" fill="{INK}">'
        "Quality against cost, 42 test items</text>",
        f'<circle cx="{LEFT + 5}" cy="38" r="5" fill="{BLUE}"/>',
        f'<text x="{LEFT + 16}" y="42" font-size="12" fill="{INK2}">Baselines</text>',
        f'<circle cx="{LEFT + 95}" cy="38" r="5" fill="{ORANGE}"/>',
        f'<text x="{LEFT + 106}" y="42" font-size="12" fill="{INK2}">Juris</text>',
        f'<text x="{LEFT + 160}" y="42" font-size="12" fill="{INK2}">'
        "Bars: 95% interval of the mean</text>",
    ]
    body += _panel(
        LEFT,
        "Answer faithfulness",
        "answer_faithfulness",
        0.5,
        1.0,
        (0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
        ".1f",
        profiles,
        scores,
        "B0 cites nothing, so it has no score here",
    )
    body += _panel(
        right,
        "Quality rubric (1 to 5)",
        "quality_rubric",
        2.5,
        4.5,
        (2.5, 3.0, 3.5, 4.0, 4.5),
        ".1f",
        profiles,
        scores,
        None,
    )
    return "\n".join([*body, "</svg>"]) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    ap.add_argument("--plot", type=Path, help="write the SVG plot here")
    args = ap.parse_args(argv)

    profiles = {n: read_profile(args.results_dir / e) for n, e in SYSTEMS.items()}
    scores = {n: load_experiment(args.results_dir / e) for n, e in SYSTEMS.items()}
    print("## Systems, per case\n\n" + systems_table(profiles, scores))
    for name in ("juris_full", "juris_v2"):
        p = profiles[name]
        print(f"\n## {name}: stages, per case\n\n" + breakdown_table(p, p.by_stage, STAGES, True))
        roles = sorted(p.by_role, key=lambda r: -p.by_role[r].usd)
        print(f"\n## {name}: roles, per case\n\n" + breakdown_table(p, p.by_role, roles, False))
    print("\n## Ablations, 21 items, per case\n\n" + ablation_table(args.results_dir))
    if args.plot:
        args.plot.parent.mkdir(parents=True, exist_ok=True)
        args.plot.write_text(plot(profiles, scores), encoding="utf-8")
        print(f"\nplot: {args.plot}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
