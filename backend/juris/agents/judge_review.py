"""The Judge's second look at its own answer: the revision made after the main comparison
(docs/eval/revision.md). Nothing here runs in the frozen profiles.

Three calls, all in the Judge's role and model:

- ``JudgeReviewer`` (S9, ``params.judge_review``): reads the draft with the **whole passages**
  it cites (the Judge itself sees only the verified quotes) and lists problems: a source
  misread, a leaning that does not follow, parts that disagree, a point missed, an unclear
  sentence. It rewrites nothing.
- ``JudgeRevision`` (S9): the Judge again, with its draft and the review, writing the whole
  analysis once more. It is checked like any Judge output; if nothing valid comes back, the
  draft stands.
- ``JudgeRepair`` (S10, ``params.final_repair``): the sentences whose citations the final
  verification did not accept, each with its passages and the verifier's findings. Per
  sentence: a rewrite that says what the passages do establish, or its removal.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from juris.agents.base import Agent, Problem
from juris.agents.judge import (
    AGENT,
    LABEL,
    Judge,
    JudgeOutput,
    citable,
    inline_refs,
    normalise_refs,
    resolve,
    sentences,
)
from juris.config import Role
from juris.events import CaseView
from juris.models.common import Stage
from juris.pipeline.case_record import CaseRecord
from juris.pipeline.citing import clean_evidence_id, pinpoint
from juris.verify.verifier import chunk_text

REVIEWER = "judge_reviewer"
MAX_PROBLEMS = 6


class ReviewProblem(BaseModel):
    where: str = Field(description='e.g. "I-1.A summary", "I-2 leaning" or "overall_summary"')
    kind: Literal["misreads_source", "wrong_leaning", "inconsistent", "missing", "unclear"]
    problem: str = Field(description="One sentence, quoting the words at fault")
    fix: str = Field(description="One sentence: what the passage supports instead")


class ReviewOutput(BaseModel):
    problems: list[ReviewProblem] = Field(description="Most serious first; empty if sound")


def render_draft(output: JudgeOutput) -> str:
    """The draft as the reviewer and the revising Judge read it."""
    lines: list[str] = []
    for issue in output.issues:
        lines.append(f"Issue {issue.issue_id.strip()}")
        for p in issue.positions:
            keys = ", ".join(p.key_evidence) or "none"
            lines.append(f"  {p.position_id.strip()} summary: {p.summary.strip()}")
            lines.append(f"  {p.position_id.strip()} key_evidence: {keys}")
        for c in issue.key_conflicts:
            lines.append(
                f"  conflict: {c.evidence_a} vs {c.evidence_b}. {c.distinction} "
                f"Weightier: {c.weightier}. {c.reason}"
            )
        lines.append(
            f"  leaning: {issue.leaning.value}; confidence: {issue.confidence.value} "
            f"({issue.confidence_reason.strip()})"
        )
        lines += [
            f"  unresolved {a.question.strip()}: {a.answer.strip()}" for a in issue.unresolved
        ]
    lines.append(f"overall_summary: {output.overall_summary.strip()}")
    lines += [f"limitation: {x.strip()}" for x in output.limitations if x.strip()]
    return "\n".join(lines)


def cited(output: JudgeOutput, view: CaseView) -> list[str]:
    """The citable evidence the draft uses: inline, as key evidence or in a conflict."""
    quotes = citable(view)
    found: list[str] = []
    for issue in output.issues:
        for p in issue.positions:
            found += inline_refs(normalise_refs(p.summary, view))
            found += [e for raw in p.key_evidence for e in resolve(view, raw, quotes)]
        for c in issue.key_conflicts:
            found += [clean_evidence_id(c.evidence_a), clean_evidence_id(c.evidence_b)]
    found += inline_refs(normalise_refs(output.overall_summary, view))
    return sorted(e for e in dict.fromkeys(found) if e in quotes)


def describe_passage(view: CaseView, evidence_id: str) -> str:
    evidence = view.evidence[evidence_id]
    title = view.documents[evidence.document_id].title
    where = pinpoint(view.chunks[evidence.chunk_id], None)
    return f"[{evidence_id}] {title}, {where}:\n{chunk_text(view, evidence_id) or ''}"


def render_review(review: ReviewOutput) -> str:
    return "\n".join(
        f"{n}. {p.where.strip()} ({p.kind}): {p.problem.strip()} Fix: {p.fix.strip()}"
        for n, p in enumerate(review.problems, 1)
    )


class JudgeReviewer(Agent[ReviewOutput]):
    role = Role.JUDGE
    prompt = "judge_review"
    duty = (
        "The reviewer checks the Judge's draft analysis against the passages it cites and "
        "lists what must be fixed, without rewriting it."
    )
    output_model = ReviewOutput
    max_tokens = 2500

    def __init__(self, draft: JudgeOutput) -> None:
        super().__init__(REVIEWER)
        self.draft = draft

    def input_view(self, view: CaseView) -> dict[str, str]:
        facts = [*view.facts, *(f"(assumed) {a}" for a in view.assumptions)]
        passages = [describe_passage(view, e) for e in cited(self.draft, view)]
        return {
            "question": view.question,
            "facts": "\n".join(f"- {f}" for f in facts) or "(none stated)",
            "draft": render_draft(self.draft),
            "evidence": "\n\n".join(passages) or "(the draft cites no evidence)",
            "max_problems": str(MAX_PROBLEMS),
        }

    def validate(self, output: ReviewOutput, record: CaseRecord) -> list[Problem]:
        problems = [
            Problem("the problem or its fix is empty", ("problems", n))
            for n, p in enumerate(output.problems)
            if not p.problem.strip() or not p.fix.strip()
        ]
        problems += [
            Problem(f"at most {MAX_PROBLEMS} problems", ("problems", n))
            for n in range(MAX_PROBLEMS, len(output.problems))
        ]
        return problems

    def apply(self, output: ReviewOutput, record: CaseRecord, *, stage: Stage) -> None:
        return None  # the review goes to the revising Judge, not into the record


class JudgeRevision(Judge):
    """The Judge writing its analysis again from the record, its draft and the review."""

    def __init__(self, draft: JudgeOutput, review: ReviewOutput) -> None:
        super().__init__(plain=True)
        self.prompt = "judge_revise"  # type: ignore[misc]
        self.draft = draft
        self.review = review

    def input_view(self, view: CaseView) -> dict[str, str]:
        return super().input_view(view) | {
            "draft": render_draft(self.draft),
            "review": render_review(self.review),
        }


# ---- S10: the sentences the final verification did not accept -------------------------------


@dataclass(frozen=True)
class Finding:
    evidence_id: str
    label: str  # the verifier's label, or "not citable"
    justification: str


@dataclass(frozen=True)
class Failing:
    """One sentence to repair. ``text`` is where it stands: "I-1.A" or "overall"."""

    label: str  # "S1", "S2", ...
    text: str
    sentence: str
    findings: tuple[Finding, ...]


class Rewrite(BaseModel):
    label: str = Field(description='The sentence\'s label, e.g. "S2"')
    action: Literal["rewrite", "remove"]
    text: str = Field(default="", description="The new wording with its citations; empty to remove")


class RepairOutput(BaseModel):
    sentences: list[Rewrite] = Field(description="One entry per sentence")


class JudgeRepair(Agent[RepairOutput]):
    role = Role.JUDGE
    prompt = "judge_repair"
    duty = (
        "The Judge rewrites, or removes, each sentence of its analysis that the final "
        "verification did not accept, saying only what the cited passages establish."
    )
    output_model = RepairOutput
    max_tokens = 3000

    def __init__(self, failing: list[Failing]) -> None:
        super().__init__(AGENT)
        self.failing = {f.label: f for f in failing}

    def input_view(self, view: CaseView) -> dict[str, str]:
        blocks = []
        for f in self.failing.values():
            where = "the overall summary" if f.text == "overall" else f"the summary of {f.text}"
            lines = [f'<sentence label="{f.label}" in="{where}">', f.sentence, "", "Verifier:"]
            lines += [
                f"- {x.evidence_id}: {x.label}. {x.justification}".rstrip() for x in f.findings
            ]
            shown = [x.evidence_id for x in f.findings if x.evidence_id in view.evidence]
            lines += ["", "Passages:", "\n\n".join(describe_passage(view, e) for e in shown)]
            blocks.append("\n".join(lines) + "\n</sentence>")
        return {"question": view.question, "sentences": "\n\n".join(blocks)}

    def validate(self, output: RepairOutput, record: CaseRecord) -> list[Problem]:
        problems: list[Problem] = []
        seen: set[str] = set()
        for n, item in enumerate(output.sentences):
            at = ("sentences", n)
            label = item.label.strip().upper()
            failing = self.failing.get(label)
            if failing is None:
                problems.append(Problem(f"{item.label!r} is not one of the sentences", at))
                continue
            if label in seen:
                problems.append(Problem(f"{label} is given twice", at))
                continue
            seen.add(label)
            if item.action == "remove":
                continue
            allowed = {x.evidence_id for x in failing.findings if x.label != "not citable"}
            parts = sentences(item.text)
            if not parts:
                problems.append(Problem("a rewrite needs its new wording", at))
            for part in parts:
                refs = inline_refs(part)
                other = [e for e in refs if e not in allowed]
                if not refs:
                    problems.append(Problem(f"this sentence cites no passage: {part!r}", at))
                elif other:
                    shown = ", ".join(sorted(allowed)) or "none"
                    problems.append(
                        Problem(f"{', '.join(other)} not shown for {label} (shown: {shown})", at)
                    )
            if LABEL.search(item.text):
                problems.append(Problem("the wording names a record label", at, soft=True))
        return problems

    def apply(self, output: RepairOutput, record: CaseRecord, *, stage: Stage) -> None:
        return None  # S10 checks the rewrites and writes the analysis

    def rewrites(self, output: RepairOutput | None) -> dict[str, str | None]:
        """By sentence label: the new wording, or None to remove. A sentence with no entry
        is not in the result."""
        out: dict[str, str | None] = {}
        for item in output.sentences if output else []:
            out[item.label.strip().upper()] = (
                item.text.strip() if item.action == "rewrite" else None
            )
        return out
