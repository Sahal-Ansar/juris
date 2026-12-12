"""Probes of the sentence judge that need no hand labels (D-077).

Each probe is a sheet sentence (``answer_sheet``) changed in a known way:

- harmless: a remark the judge must set aside is added (``NEUTRAL``). Its label should not move.
- faulty: the passages are swapped for another item's (``wrong_passage``), or the sentence's
  rule is reversed or widened (``negated``, ``overstated``: written beforehand, kept in a file).
  It should no longer be ``supports``.

The judge's own label of the unchanged sentence is the baseline, so this measures how its
label moves, not whether it is right. ``by_experiment`` shows whether it moves alike for
every config, which is what a fair comparison needs.
"""

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from juris.eval.answer_sheet import SheetRow
from juris.eval.metrics.sentences import NOTHING, CitedSentence, Source

NEUTRAL = {
    "neutral_record": ", though nothing retrieved settles how this applies on these facts",
    "neutral_confidence": "; confidence in this reading is moderate",
}
FAULTY = ("wrong_passage", "negated", "overstated")
KINDS = (*NEUTRAL, *FAULTY)


@dataclass(frozen=True)
class Probe:
    id: str  # "<sheet id>:<kind>"
    base: str  # the sheet id
    kind: str
    sentence: CitedSentence


def add_remark(text: str, remark: str) -> str:
    """The sentence with ``remark`` before its final full stop (or at its end)."""
    body = text.rstrip()
    end = body[-1] if body and body[-1] in ".!?" else ""
    return body[: len(body) - len(end)] + remark + (end or ".")


def _item(row: SheetRow) -> str:
    return row.run.rsplit("-s", 1)[0]


def build_probes(
    rows: Sequence[SheetRow],
    mutations: Mapping[str, Mapping[str, str | None]],
    *,
    n: int,
    seed: int = 0,
) -> list[Probe]:
    """Probes of the first ``n`` sheet rows. A wrong passage comes from a row on another item,
    one passage for each cited ID, under the cited IDs; a mutation that is missing or null
    gives no probe."""
    rng = random.Random(seed)
    probes: list[Probe] = []
    for row in rows[:n]:
        changed: list[tuple[str, str, tuple[Source, ...]]] = [
            (kind, add_remark(row.text, remark), row.sources) for kind, remark in NEUTRAL.items()
        ]
        donors = [r for r in rows if _item(r) != _item(row) and r.sources]
        if donors:
            donor = rng.choice(donors).sources
            swapped = tuple(
                Source(s.evidence_id, donor[i % len(donor)].title, donor[i % len(donor)].passage)
                for i, s in enumerate(row.sources)
            )
            changed.append(("wrong_passage", row.text, swapped))
        for kind in ("negated", "overstated"):
            text = mutations.get(row.id, {}).get(kind)
            if text:
                changed.append((kind, text, row.sources))
        probes += [
            Probe(f"{row.id}:{kind}", row.id, kind, CitedSentence(row.number, text, sources))
            for kind, text, sources in changed
        ]
    return probes


def probe_report(
    probes: Sequence[Probe],
    labels: Mapping[str, str],
    base: Mapping[str, str],
    experiment: Mapping[str, str],
) -> dict[str, Any]:
    """How the judge's labels move from its label of the unchanged sentence.

    ``labels``: probe ID -> label (a probe without one is counted as unjudged); ``base``:
    sheet ID -> the judge's label of the unchanged sentence; ``experiment``: sheet ID -> who
    wrote it. Harmless probes report the share whose label stayed and the share that lost
    ``supports``; faulty ones the share no longer ``supports``, over bases that were
    ``supports`` or ``partially_supports``.
    """

    def share(hits: Sequence[bool]) -> float | None:
        return sum(hits) / len(hits) if hits else None

    rows: list[tuple[Probe, str, str]] = []  # probe, its label, the base label
    unjudged = 0
    for p in probes:
        label, was = labels.get(p.id), base.get(p.base)
        if label is None or was is None:
            unjudged += 1
        else:
            rows.append((p, label, was))

    def summary(selected: Sequence[tuple[Probe, str, str]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for kind in KINDS:
            of_kind = [(label, was) for p, label, was in selected if p.kind == kind]
            if kind in NEUTRAL:
                out[kind] = {
                    "n": len(of_kind),
                    "unchanged": share([label == was for label, was in of_kind]),
                    "lost_supports": share(
                        [label != "supports" for label, was in of_kind if was == "supports"]
                    ),
                    "became_unchecked": sum(label == NOTHING != was for label, was in of_kind),
                }
            else:
                checked = [label for label, was in of_kind if was in _CHECKED_BASE]
                out[kind] = {
                    "n": len(checked),
                    "caught": share([label != "supports" for label in checked]),
                    "labels": dict(sorted(Counter(checked).items())),
                }
        return out

    names = list(dict.fromkeys(experiment[p.base] for p in probes if p.base in experiment))
    return {
        "n": len(rows),
        "unjudged": unjudged,
        "all": summary(rows),
        "by_experiment": {
            name: summary([r for r in rows if experiment.get(r[0].base) == name]) for name in names
        },
    }


_CHECKED_BASE = ("supports", "partially_supports")
