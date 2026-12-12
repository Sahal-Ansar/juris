"""A hand-labelling sheet for the sentence judge, and its score against the labels (D-076).

The sheet holds cited summary sentences of stored runs with their passages, without saying
which config wrote them, in a seeded order that takes one sentence of each config in turn (in
a shuffled order), so that labelling only the first part still covers every config evenly.
The key (which run each sentence is from) is kept apart from the page the labeller reads.

Pure functions; ``scripts/answer_sheet.py`` reads and writes the files.
"""

import html
import json
import random
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from string import Template
from typing import Any

from juris.eval.metrics.answer import ANSWER, cited_sentences
from juris.eval.metrics.sentences import LABELS, NOTHING, Source
from juris.eval.verifier_eval import cohens_kappa
from juris.events.fold import CaseView

HINTS = {
    "supports": "the passages state all of it, or necessarily imply it",
    "partially_supports": "part of it, or a narrower version: it overstates or drops a condition",
    "does_not_support": "related, but not established (or only an argument or view reported)",
    "contradicts": "the passages say the opposite, or reject it",
    NOTHING: "it says nothing about the law or a source: only facts, the record or confidence",
}


@dataclass(frozen=True)
class SheetRow:
    id: str
    experiment: str
    run: str
    number: int  # the sentence's number in its summary
    text: str
    sources: tuple[Source, ...]


def collect(directories: Sequence[Path], seed: int = 0) -> list[SheetRow]:
    """The cited sentences of every run, interleaved by experiment in a seeded order. A
    sentence citing unregistered evidence is left out (the judge is not asked about it)."""
    rng = random.Random(seed)
    pools: list[list[SheetRow]] = []
    for directory in directories:
        pool = []
        for path in sorted((directory / "runs").glob("*/caseview.json")):
            view = CaseView.model_validate_json(path.read_text(encoding="utf-8"))
            for sentence, unknown in cited_sentences(view):
                if not unknown:
                    run = path.parent.name
                    where = (directory.name, run, sentence.number)
                    pool.append(SheetRow("", *where, sentence.text, sentence.sources))
        rng.shuffle(pool)
        pools.append(pool)
    ordered: list[SheetRow] = []
    while any(pools):
        turn = [pool.pop() for pool in pools if pool]
        rng.shuffle(turn)
        ordered += turn
    return [SheetRow(f"AS-{n:03d}", *_where(r)) for n, r in enumerate(ordered, 1)]


def _where(r: SheetRow) -> tuple[str, str, int, str, tuple[Source, ...]]:
    return (r.experiment, r.run, r.number, r.text, r.sources)


def key(rows: Sequence[SheetRow]) -> list[dict[str, Any]]:
    """Where each sentence comes from; not for the labeller."""
    return [{k: v for k, v in asdict(r).items() if k != "sources"} for r in rows]


def render_page(rows: Sequence[SheetRow], template: str) -> str:
    """The labelling page: the sentences and passages, and nothing about who wrote them."""
    shown = [{"id": r.id, "text": r.text, "sources": [asdict(s) for s in r.sources]} for r in rows]
    data = json.dumps(shown, ensure_ascii=False).replace("<", "\\u003c")
    labels = json.dumps([[label, HINTS[label]] for label in LABELS])
    return Template(template).substitute(
        rows=data, labels=labels, count=html.escape(str(len(rows)))
    )


def judge_labels(directories: Sequence[Path]) -> dict[tuple[str, str, int], dict[str, Any]]:
    """The stored judgement of every sentence, by experiment, run and sentence number."""
    out: dict[tuple[str, str, int], dict[str, Any]] = {}
    for directory in directories:
        for path in sorted((directory / "runs").glob("*/scores.json")):
            details = json.loads(path.read_text(encoding="utf-8"))["details"].get(ANSWER, {})
            for row in details.get("labels", []):
                out[(directory.name, path.parent.name, row["sentence"])] = row
    return out


def _strict(labels: Sequence[str]) -> float | None:
    checked = [x for x in labels if x != NOTHING]
    return sum(x == "supports" for x in checked) / len(checked) if checked else None


def agreement(
    key_rows: Sequence[Mapping[str, Any]],
    labels: Mapping[str, str],
    judged: Mapping[tuple[str, str, int], Mapping[str, Any]],
) -> dict[str, Any]:
    """The judge against the hand labels, over the sentences that have both.

    ``strict_agreement`` is on the question the metric asks (supports, not supported, or not
    checked). ``by_experiment`` gives the strict value each would score with the hand labels
    and with the judge's: the difference is the judge's bias, which must be alike for every
    config. A label outside the known ones, or a sentence that is not the one judged, is an
    error.
    """
    unknown = sorted(set(labels) - {str(r["id"]) for r in key_rows})
    if unknown:
        raise ValueError(f"labels for sentences that are not on the sheet: {unknown}")
    pairs: list[tuple[str, str, str, str]] = []  # id, experiment, hand, judge
    unjudged = 0
    for r in key_rows:
        hand = labels.get(str(r["id"]))
        if hand is None:
            continue
        if hand not in LABELS:
            raise ValueError(f"{r['id']}: unknown label {hand!r}")
        row = judged.get((r["experiment"], r["run"], r["number"]))
        if row is None or row["label"] not in LABELS:
            unjudged += 1
            continue
        if row["text"] != r["text"]:
            raise ValueError(f"{r['id']}: the judged sentence is not the one on the sheet")
        pairs.append((r["id"], r["experiment"], hand, row["label"]))
    hands, judges = [p[2] for p in pairs], [p[3] for p in pairs]

    def asked(label: str) -> str:
        return label if label in ("supports", NOTHING) else "not_supported"

    def share(same: Sequence[bool]) -> float | None:
        return sum(same) / len(same) if same else None

    strict = [asked(h) == asked(j) for h, j in zip(hands, judges, strict=True)]
    by: dict[str, dict[str, Any]] = {}
    for name in dict.fromkeys(str(r["experiment"]) for r in key_rows):
        hand_labels = [p[2] for p in pairs if p[1] == name]
        judge_side = [p[3] for p in pairs if p[1] == name]
        h, j = _strict(hand_labels), _strict(judge_side)
        by[name] = {
            "n": len(hand_labels),
            "hand_strict": h,
            "judge_strict": j,
            "bias": None if h is None or j is None else j - h,
            "hand_unchecked": sum(x == NOTHING for x in hand_labels),
            "judge_unchecked": sum(x == NOTHING for x in judge_side),
        }
    return {
        "n": len(pairs),
        "unjudged": unjudged,
        "agreement": share([h == j for h, j in zip(hands, judges, strict=True)]),
        "strict_agreement": share(strict),
        "strict_kappa": cohens_kappa([asked(h) for h in hands], [asked(j) for j in judges])
        if pairs
        else None,
        "by_experiment": by,
        "differences": [
            {"id": i, "hand": h, "judge": j} for i, _, h, j in pairs if asked(h) != asked(j)
        ],
    }
