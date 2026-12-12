"""S10, final verification (IDEA_final §6, PLAN 7.11): the last verification gate, then the
Judge's own citations.

1. **The gate** (``VerificationGate(S10)``): argument citations still without a result.
2. **The Judge's citations.** Every sentence of the position summaries and the overall summary
   that cites evidence inline (``[E-012]``, or named in the prose: ``E-012 holds``) is checked
   against each evidence it cites:
   - evidence that is not citable (not verified or weak; invariant 3) fails without a call;
   - otherwise the entailment judge reads the sentence as the claim, with the evidence's
     verified quote and its chunk as the passage (the 6.1 verifier's third check).
     ``supports`` or ``partially_supports`` keeps the citation.
3. **Rewrite.** A failing citation is removed from its sentence (one named in the prose
   becomes "a source"). A sentence left with no
   citation is listed in ``limitations``. Supporting authorities and sources are recomputed
   from what is still cited (key evidence included), and the analysis is written again; S10's
   is the final one.

Recorded (``s10.*``, besides the gate's): the Judge's citations checked, failing as not citable
or as unsupported, and the sentences flagged.

Passthrough: the gate's passthrough, and the Judge's citations checked in code only (the
non-citable ones removed).

**Repair** (``params.final_repair``; the revision after the main comparison, off in the frozen
profiles) replaces step 3. A sentence is sound when a passage it cites ``supports`` it; its
failing citations are then removed if they are bracketed. Every other cited sentence (its
passages support it only in part, or not at all, or a failing source is named in its prose)
goes back to the Judge once (``JudgeRepair``), with the whole passages and the verifier's
findings: the Judge says what the passages do establish, or removes the sentence. The new
wording is checked the same way: a sentence a passage supports, or still supports in part, is
kept without its failing citations; one that no passage supports is removed. Nothing is
flagged in the limitations and no placeholder is written. Without a valid answer from the
Judge, a sentence with partial support stays as it was and one with none is removed. Recorded:
``s10.repair_sentences``, ``s10.rewritten``, ``s10.sentences_removed``, ``s10.still_partial``.
"""

import re
from dataclasses import dataclass

from juris.agents.judge import BARE, citable, inline_refs, sentences
from juris.agents.judge_review import Failing, Finding, JudgeRepair
from juris.config import Role
from juris.events import CaseView
from juris.models import CaseAnalysis, IssueAnalysis, PositionAnalysis
from juris.models.analysis import SUMMARY_MAX_WORDS
from juris.models.common import DocumentKind, EntailmentLabel, Stage
from juris.pipeline.budget import Spend
from juris.pipeline.orchestrator import StageContext
from juris.pipeline.stages.verify import VerificationGate
from juris.verify import LLMEntailmentJudge
from juris.verify.entailment import ClaimEvidencePair
from juris.verify.verifier import chunk_text

AGENT = "final_verifier"
KEEP = frozenset({EntailmentLabel.SUPPORTS, EntailmentLabel.PARTIALLY_SUPPORTS})
NOT_CITABLE = "not citable"
SUPPORTS = EntailmentLabel.SUPPORTS.value
NOTHING_LEFT = {
    "overall": "No sentence of the overall summary passed the final check of its citations; "
    "see the issues.",
    "position": "No statement for this position passed the final check of its citations.",
}


@dataclass
class Ref:
    """One inline citation: sentence ``sentence`` of text ``text`` cites ``evidence_id``."""

    text: str  # "I-1.A" for a position summary, "overall" for the overall summary
    sentence: int
    evidence_id: str
    keep: bool = True
    reason: str = ""
    label: str = ""  # the verifier's label, when it was asked
    justification: str = ""


def strip_refs(sentence: str, evidence_ids: list[str]) -> str | None:
    """The sentence without its bracketed citations of ``evidence_ids``; None if one of them
    is also named in the prose, where removing it would break the sentence."""
    for evidence_id in evidence_ids:
        number = int(evidence_id.split("-")[1])
        sentence = re.sub(rf"\s*\[\s*E\s*-?\s*0*{number}\s*\]", "", sentence, flags=re.IGNORECASE)
        if any(int(m.split("-")[1]) == number for m in BARE.findall(sentence)):
            return None
    return sentence


def settle(sentence: str, mine: list[Ref], *, partial: bool) -> str | None:
    """A checked sentence as it may stay, or None. It stays when a passage supports it (with
    ``partial``, also in part) and its failing citations can be removed cleanly."""
    good = [r for r in mine if r.label == SUPPORTS or (partial and r.keep)]
    if not good:
        return None
    return strip_refs(sentence, [r.evidence_id for r in mine if not r.keep])


def drop_ref(sentence: str, evidence_id: str) -> str:
    """The sentence without its inline citation of ``evidence_id``. A bracketed citation is
    removed; an ID named in the prose ("E-012 holds") becomes "a source", so the sentence
    still reads."""
    number = int(evidence_id.split("-")[1])
    pattern = rf"\s*\[\s*E\s*-?\s*0*{number}\s*\]"
    out = re.sub(pattern, "", sentence, flags=re.IGNORECASE)
    named = re.sub(rf"(?<![\[\w-])E-0*{number}\b", "a source", out)
    if named.startswith("a source") and not out.startswith("a source"):
        named = "A" + named[1:]
    return named


class FinalVerificationStage:
    stage = Stage.S10
    optional = False

    def __init__(self, *, batch_size: int = 1, max_passage_chars: int | None = None) -> None:
        self.gate = VerificationGate(
            Stage.S10, batch_size=batch_size, max_passage_chars=max_passage_chars
        )
        self.batch_size = batch_size
        self.max_passage_chars = max_passage_chars

    def estimate(self, ctx: StageContext) -> Spend | None:
        return None  # required: never skipped

    async def run(self, ctx: StageContext) -> None:
        await self.gate.run(ctx)
        await self._judge_citations(ctx, entailment=True)

    async def passthrough(self, ctx: StageContext) -> None:
        await self.gate.passthrough(ctx)
        await self._judge_citations(ctx, entailment=False)

    async def _judge_citations(self, ctx: StageContext, *, entailment: bool) -> None:
        view = ctx.record.view
        analysis = view.analysis
        values = ctx.run.values
        if analysis is None:
            values["s10.judge_citations"] = 0.0
            return
        texts = {p.position_id: p.summary for i in analysis.issues for p in i.positions}
        texts["overall"] = analysis.overall_summary
        split = {name: sentences(text) for name, text in texts.items()}
        refs = [
            Ref(name, n, e)
            for name, parts in split.items()
            for n, sentence in enumerate(parts)
            for e in inline_refs(sentence)
        ]
        quotes = citable(view)
        for ref in refs:
            if ref.evidence_id not in quotes:
                ref.keep, ref.reason = False, NOT_CITABLE
        if entailment:
            await self._entail(ctx, [(r, split[r.text][r.sentence]) for r in refs if r.keep])
        flagged: list[str] = []
        if entailment and ctx.run.config.profile.params.final_repair:
            await self._repair(ctx, refs, split)
            texts = {
                name: " ".join(p for p in parts if p)
                or NOTHING_LEFT["overall" if name == "overall" else "position"]
                for name, parts in split.items()
            }
        else:
            for ref in refs:
                if not ref.keep:
                    split[ref.text][ref.sentence] = drop_ref(
                        split[ref.text][ref.sentence], ref.evidence_id
                    )
            for name, parts in split.items():
                for n, sentence in enumerate(parts):
                    mine = [r for r in refs if r.text == name and r.sentence == n]
                    if mine and not any(r.keep for r in mine):
                        flagged.append(sentence)
            texts = {name: " ".join(parts) for name, parts in split.items()}
        final = rebuild(analysis, view, texts, flagged)
        ctx.record.set_analysis(final, stage=self.stage, agent=AGENT)
        values["s10.judge_citations"] = float(len(refs))
        values["s10.judge_not_citable"] = float(sum(r.reason == "not citable" for r in refs))
        values["s10.judge_unsupported"] = float(
            sum(not r.keep and r.reason != "not citable" for r in refs)
        )
        values["s10.sentences_flagged"] = float(len(flagged))
        ctx.run.details["s10.removed"] = [
            {"text": r.text, "sentence": r.sentence, "evidence": r.evidence_id, "why": r.reason}
            for r in refs
            if not r.keep
        ]

    async def _entail(self, ctx: StageContext, asked: list[tuple[Ref, str]]) -> None:
        """Ask the verifier whether each citation's passage supports its sentence; the label
        and the justification are written on the ``Ref``."""
        if not asked:
            return
        view = ctx.record.view
        quotes = citable(view)
        judge = LLMEntailmentJudge(
            ctx.run.gateway,
            ctx.run.config.model_for(Role.VERIFIER),
            batch_size=self.batch_size,
            seed=ctx.run.seed,
            max_passage_chars=self.max_passage_chars,
        )
        pairs = [
            ClaimEvidencePair(
                claim_id=f"{r.text}:{r.sentence}",
                claim=sentence,
                evidence_id=r.evidence_id,
                quote=quotes[r.evidence_id],
                passage=chunk_text(view, r.evidence_id) or "",
            )
            for r, sentence in asked
        ]
        for (ref, _), judgement in zip(asked, await judge.judge(pairs), strict=True):
            ref.label, ref.justification = judgement.label.value, judgement.justification
            if judgement.label not in KEEP:
                ref.keep, ref.reason = False, judgement.label.value

    async def _repair(
        self, ctx: StageContext, refs: list[Ref], split: dict[str, list[str]]
    ) -> None:
        """The repair (see the module docstring). ``split`` is changed in place: a removed
        sentence becomes ""."""
        quotes = citable(ctx.record.view)
        failing: list[Failing] = []
        cited: dict[str, list[Ref]] = {}
        place: dict[str, int] = {}
        removed = 0
        for name, parts in split.items():
            for n, sentence in enumerate(parts):
                mine = [r for r in refs if r.text == name and r.sentence == n]
                if not mine:
                    continue
                sound = settle(sentence, mine, partial=False)
                if sound is not None:
                    parts[n] = sound
                elif all(r.reason == NOT_CITABLE for r in mine):
                    parts[n] = ""  # nothing to show the Judge
                    removed += 1
                else:
                    label = f"S{len(failing) + 1}"
                    cited[label], place[label] = mine, n
                    findings = tuple(
                        Finding(r.evidence_id, r.label or r.reason, r.justification) for r in mine
                    )
                    failing.append(Failing(label, name, sentence, findings))
        values = ctx.run.values
        values["s10.repair_sentences"] = float(len(failing))
        rewritten = still_partial = 0
        repairs: list[dict[str, object]] = []
        if failing:
            agent = JudgeRepair(failing)
            answers = agent.rewrites(await agent.produce(ctx))
            spare = SUMMARY_MAX_WORDS - sum(len(p.split()) for p in split["overall"])
            for f in failing:
                n = place[f.label]
                new = answers.get(f.label, f.sentence)
                grows = 0 if new is None else len(new.split()) - len(f.sentence.split())
                if new is not None and f.text == "overall" and grows > spare:
                    new = f.sentence  # no room in the summary: as if the Judge gave no answer
                if new is None:
                    kept: str | None = None
                elif new == f.sentence:
                    kept = settle(f.sentence, cited[f.label], partial=True)
                else:
                    parts = sentences(new)
                    again = [
                        Ref(f.text, k, e)
                        for k, part in enumerate(parts)
                        for e in inline_refs(part)
                        if e in quotes
                    ]
                    await self._entail(ctx, [(r, parts[r.sentence]) for r in again])
                    done = [
                        settle(part, [r for r in again if r.sentence == k], partial=True)
                        for k, part in enumerate(parts)
                    ]
                    kept = " ".join(d for d in done if d) or None
                    rewritten += kept is not None
                    still_partial += sum(
                        d is not None
                        and not any(r.label == SUPPORTS for r in again if r.sentence == k)
                        for k, d in enumerate(done)
                    )
                if f.text == "overall":
                    spare -= len((kept or "").split()) - len(f.sentence.split())
                removed += kept is None
                split[f.text][n] = kept or ""
                repairs.append({"text": f.text, "before": f.sentence, "after": kept})
        values["s10.rewritten"] = float(rewritten)
        values["s10.sentences_removed"] = float(removed)
        values["s10.still_partial"] = float(still_partial)
        ctx.run.details["s10.repairs"] = repairs


def rebuild(
    analysis: CaseAnalysis, view: CaseView, texts: dict[str, str], flagged: list[str]
) -> CaseAnalysis:
    """The analysis with the checked texts; authorities and sources from what is still cited."""
    quotes = citable(view)

    def judgments(evidence_ids: list[str]) -> list[str]:
        return list(dict.fromkeys(
            view.evidence[e].document_id for e in evidence_ids
            if view.documents[view.evidence[e].document_id].kind is DocumentKind.JUDGMENT
        ))  # fmt: skip

    issues: list[IssueAnalysis] = []
    still: list[str] = []  # evidence still cited anywhere
    for issue in analysis.issues:
        positions: list[PositionAnalysis] = []
        for p in issue.positions:
            summary = texts[p.position_id]
            cited = [r.evidence_id for r in p.key_evidence]
            cited += [e for e in inline_refs(summary) if e in quotes]
            still += cited
            positions.append(
                p.model_copy(
                    update={"summary": summary, "supporting_authorities": judgments(cited)}
                )
            )
        issues.append(issue.model_copy(update={"positions": positions}))
    still += [e for e in inline_refs(texts["overall"]) if e in quotes]
    documents = {view.evidence[e].document_id for e in still}
    limitations = list(analysis.limitations) + [
        f'Stated without support: its citations did not check out at the final verification: "{s}"'
        for s in flagged
    ]
    return analysis.model_copy(
        update={
            "issues": issues,
            "overall_summary": texts["overall"],
            "limitations": limitations,
            "sources": [s for s in analysis.sources if s.document_id in documents],
            "created_by": analysis.created_by.model_copy(update={"stage": Stage.S10}),
        }
    )
