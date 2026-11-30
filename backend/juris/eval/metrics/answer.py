"""Faithfulness of the final answer, measured on the same unit for every config (D-074, D-076).

``citation_faithfulness`` scores the whole record. For B1 and B2 that is the answer's own
claims; for Juris it is both counsels' arguments, with those the Judge went on to reject.
These two score what the final answer rests on:

- ``answer_faithfulness``: what each cited sentence of the overall summary says about the law
  or its sources, against the passages it cites. Every config writes that summary with inline
  ``E-###`` citations, so the unit is the same. It needs a ``SentenceJudge`` and is ``None``
  without one: no run verifies these sentences in a comparable way (Juris checks its bracketed
  citations one by one in S10, B1 and B2 check none).
- ``relied_faithfulness``: the record's claim-citation pairs behind each position's evidence
  (the pair's claim argues that position and the position cites its evidence), with the run's
  own labels. It needs no calls. Every config keeps only evidence with a supported citation
  in the analysis, so ``.lenient`` is close to 1 for all of them; read the strict value.
"""

from collections import Counter
from collections.abc import Sequence

from juris.eval.metrics.citations import invalid_reason
from juris.eval.metrics.common import (
    EVIDENCE_REF,
    MetricResult,
    argument_citations,
    pair_results,
    ratio,
    split_sentences,
)
from juris.eval.metrics.sentences import (
    NOTHING,
    CitedSentence,
    SentenceJudge,
    SentenceJudgement,
    Source,
)
from juris.events.fold import CaseView
from juris.models.common import EntailmentLabel
from juris.verify.verifier import chunk_text

ANSWER = "answer_faithfulness"
RELIED = "relied_faithfulness"
ANSWER_VALUES = (ANSWER, f"{ANSWER}.lenient", f"{ANSWER}.citations", f"{ANSWER}.checked")
UNKNOWN = "unknown_evidence"
UNJUDGED = "unjudged"

_SUPPORTS = EntailmentLabel.SUPPORTS.value
_LENIENT = (_SUPPORTS, EntailmentLabel.PARTIALLY_SUPPORTS.value)


def _share(outcomes: Sequence[str], labels: Sequence[str]) -> float | None:
    return ratio(sum(o in labels for o in outcomes), len(outcomes))


def _title(view: CaseView, evidence_id: str) -> str:
    document_id = view.evidence[evidence_id].document_id
    document = view.documents.get(document_id)
    return document_id if document is None else document.title


def cited_sentences(view: CaseView) -> list[tuple[CitedSentence, list[str]]]:
    """The overall summary's sentences that cite evidence, bracketed or not, each with the
    passages it cites and the IDs that are not registered evidence."""
    if view.analysis is None:
        return []
    out: list[tuple[CitedSentence, list[str]]] = []
    for n, text in enumerate(split_sentences(view.analysis.overall_summary), 1):
        sources: list[Source] = []
        unknown: list[str] = []
        for evidence_id in dict.fromkeys(EVIDENCE_REF.findall(text)):
            passage = chunk_text(view, evidence_id)
            if passage is None:
                unknown.append(evidence_id)
            else:
                sources.append(Source(evidence_id, _title(view, evidence_id), passage))
        if sources or unknown:
            out.append((CitedSentence(n, text, tuple(sources)), unknown))
    return out


async def answer_faithfulness(view: CaseView, judge: SentenceJudge | None = None) -> MetricResult:
    """Share of the overall summary's checked sentences that their cited passages support.

    A cited sentence is judged once, against all the whole passages it cites together, and
    only on what it says about the law or its sources. One that says nothing of the kind is
    left out, as is one the judge gave no usable answer for; both are counted in the details.
    A sentence citing evidence that is not registered is not supported, and is not asked.

    Sub-values: ``.lenient`` (also ``partially_supports``), ``.citations`` (share of the
    checked sentences' citations whose passage supports some part; a sentence with
    unregistered evidence counts only those IDs) and ``.checked`` (share of the cited
    sentences that are checked). ``None`` without a judge, an analysis or a citation.
    """
    values: dict[str, float | None] = dict.fromkeys(ANSWER_VALUES)
    if view.analysis is None:
        return MetricResult(ANSWER, values, {"note": "no analysis"})
    cited = cited_sentences(view)
    details: dict[str, object] = {"cited_sentences": len(cited)}
    if judge is None:
        return MetricResult(ANSWER, values, details | {"note": "no judge"})

    ask = [sentence for sentence, unknown in cited if not unknown]
    judged = await judge(ask) if ask else []
    if len(judged) != len(ask):
        raise ValueError(f"the judge returned {len(judged)} judgements for {len(ask)} sentences")
    given = iter(judged)
    outcomes: list[str] = []  # one per cited sentence
    used = citations = 0  # over the checked sentences
    rows: list[dict[str, object]] = []
    for sentence, unknown in cited:
        row: dict[str, object] = {"sentence": sentence.number, "text": sentence.text}
        if unknown:
            outcome = UNKNOWN
            row["unknown"] = unknown
            citations += len(unknown)
        else:
            judgement = next(given)
            row["reason"] = judgement.reason
            if isinstance(judgement, SentenceJudgement):
                outcome = judgement.label
                row["says"], row["set_aside"] = judgement.says, judgement.set_aside
                row["unused"] = list(judgement.unused)
                if outcome != NOTHING:
                    citations += len(sentence.sources)
                    used += len(sentence.sources) - len(judgement.unused)
            else:
                outcome = UNJUDGED
        outcomes.append(outcome)
        rows.append(row | {"label": outcome})
    checked = [o for o in outcomes if o not in (NOTHING, UNJUDGED)]
    values = {
        ANSWER: _share(checked, (_SUPPORTS,)),
        f"{ANSWER}.lenient": _share(checked, _LENIENT),
        f"{ANSWER}.citations": ratio(used, citations),
        f"{ANSWER}.checked": ratio(len(checked), len(outcomes)),
    }
    details |= {"outcomes": dict(sorted(Counter(outcomes).items())), "labels": rows}
    model = getattr(judge, "model", None)
    if model is not None:
        details["judge"] = model.model_dump(mode="json")
    details["prompt"] = getattr(judge, "prompt", None)
    return MetricResult(ANSWER, values, details)


def relied_faithfulness(view: CaseView) -> MetricResult:
    """Share of the pairs behind the analysis's positions whose passage supports the claim.

    An invalid citation counts as not supporting; a pair the run never verified is left out.
    """
    if view.analysis is None:
        values: dict[str, float | None] = dict.fromkeys((RELIED, f"{RELIED}.lenient"))
        return MetricResult(RELIED, values, {"note": "no analysis"})
    relied: dict[str, set[str]] = {}  # position -> the evidence it cites
    for issue in view.analysis.issues:
        for position in issue.positions:
            refs = {r.evidence_id for r in position.key_evidence}
            relied[position.position_id] = refs | set(EVIDENCE_REF.findall(position.summary))
    results = pair_results(view)
    citations = argument_citations(view)
    outcomes: list[str] = []
    unjudged = 0
    for c in citations:
        claim = view.claims.get(c.claim_id)
        if claim is None or c.evidence_id not in relied.get(claim.position_id, ()):
            continue
        result = results.get((c.claim_id, c.evidence_id))
        if invalid_reason(view, c) is not None:
            outcomes.append("invalid")
        elif result is None or result.label is None:
            unjudged += 1
        else:
            outcomes.append(result.label.value)
    return MetricResult(
        RELIED,
        {RELIED: _share(outcomes, (_SUPPORTS,)), f"{RELIED}.lenient": _share(outcomes, _LENIENT)},
        {
            "pairs": len(outcomes) + unjudged,
            "unjudged": unjudged,
            "record_pairs": len(citations),
            "outcomes": dict(sorted(Counter(outcomes).items())),
        },
    )
