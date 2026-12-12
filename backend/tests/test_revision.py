"""The revision made after the main comparison (docs/eval/revision.md), on scripted outputs:
narrowed concessions at S6, the plain answer and the review at S9, the repair at S10. The frozen
profiles have every switch off. No model, no database."""

import copy
import dataclasses
import json
from typing import Any

import pytest
from pydantic import ValidationError

from juris.agents.counsel_reply import NARROWED
from juris.agents.judge import CORPUS_LIMITATION
from juris.agents.juror import describe_objections
from juris.config import DeliberationParams, load_profile
from juris.llm.types import ProviderRequest, ProviderResponse
from juris.models.common import Stage
from juris.pipeline.orchestrator import StageContext
from juris.pipeline.stages.cross_exam import CrossExamStage, has_verified_support
from juris.pipeline.stages.final_verify import FinalVerificationStage, Ref, settle, strip_refs
from juris.pipeline.stages.judge import JudgeStage
from juris.pipeline.system import ABLATIONS
from tests.test_b2 import EXTRA
from tests.test_cross_exam import objection, reply
from tests.test_cross_exam import setup as cross_exam_setup
from tests.test_judge import OUT, WRONG
from tests.test_jury import setup as jury_setup
from tests.test_rebuttal import Script, at

SWITCHES = ("narrow_concessions", "plain_answer", "judge_review", "final_repair")
PLAIN, REVIEW, REVISE, REPAIR = "judge_plain", "judge_review", "judge_revise", "judge_repair"
REPLY = "counsel_reply_v2"


def revised(ctx: StageContext, **switches: bool) -> StageContext:
    """The same run with the revision's switches set."""
    config = ctx.run.config
    params = config.profile.params.model_copy(update=switches)
    profile = config.profile.model_copy(update={"params": params})
    run = dataclasses.replace(ctx.run, config=config.model_copy(update={"profile": profile}))
    return StageContext(run, ctx.record, ctx.budget, ctx.stage, ctx.mode)


def test_only_juris_v2_turns_the_revision_on() -> None:
    v2 = load_profile("juris_v2").params
    assert all(getattr(v2, name) for name in SWITCHES)
    full = load_profile("juris_full").params
    assert v2.model_dump(exclude=set(SWITCHES)) == full.model_dump(exclude=set(SWITCHES))
    for name in ("juris_full", *ABLATIONS):
        params = load_profile(name).params
        assert not any(getattr(params, s) for s in SWITCHES), name
    with pytest.raises(ValidationError, match="judge_review needs plain_answer"):
        DeliberationParams(judge_review=True)


# ---- S6 ------------------------------------------------------------------------------------


async def test_a_concession_fells_a_claim_only_when_it_attacks_its_support() -> None:
    objections = {
        "objections": [
            objection("unsupported_claim", "C-2", "E-003 only partly supports it.", "high"),
            objection("distinguishable_precedent", "A-003", "Fateh Chand differs."),
            objection("logical_gap", "C-004", "Capping is not the price.", "low"),
        ]
    }
    replies: dict[tuple[str, str], list[Any]] = {
        ("cross_examiner", "cross_examiner"): [objections],
        ("counsel_b", REPLY): [
            {"replies": [reply("O-1", "concede"), reply("O-002", "concede", "On other facts.")]}
        ],
        ("counsel_a", REPLY): [{"replies": [reply("O-003", "narrow", "Only as a cap.")]}],
    }
    ctx, provider = await cross_exam_setup(replies)
    view = ctx.record.view
    # C-002 is weak, C-003 verified, C-004 (from S5) has no result yet
    assert [has_verified_support(view, c) for c in ("C-002", "C-003", "C-004")] == [
        False, True, True,
    ]  # fmt: skip
    await CrossExamStage().run(revised(ctx, narrow_concessions=True))
    view = ctx.record.view
    statuses = {c.id: c.status.value for c in view.claims.values()}
    # O-001 attacks C-002's support: it falls. O-002 only distinguishes the judgment behind the
    # verified C-003, and A narrowed C-004: both still stand, contested.
    assert statuses == {
        "C-001": "verified",
        "C-002": "falls",
        "C-003": "contested",
        "C-004": "contested",
    }
    o = view.objections
    assert all(o[i].resolved for i in ("O-001", "O-002", "O-003"))
    assert o["O-003"].response == f"{NARROWED}Only as a cap."
    assert view.unresolved_questions == []
    values = ctx.run.values
    assert (values["s6.falls"], values["s6.narrowed"], values["s6.conceded"]) == (1.0, 2.0, 3.0)
    shown = describe_objections(view, "I-1")
    assert "reply narrowed: Only as a cap." in shown and "reply conceded: On other facts." in shown
    body = provider.prompts(REPLY)[0].messages[0].content
    assert '"narrow"' in body and "narrowing it" in (provider.prompts(REPLY)[0].system or "")


# ---- S9 ------------------------------------------------------------------------------------


async def judge_setup(replies: dict[tuple[str, str], list[Any]]) -> tuple[StageContext, Script]:
    """As the Judge tests: S0-S8 done, C-002 (B) weak on E-003, one unresolved question."""
    ctx, provider = await jury_setup(replies)
    ctx.record.register_evidence(EXTRA, ["I-1"], stage=Stage.S5, agent="researcher")
    return at(ctx, Stage.S9), provider


async def test_the_plain_answer_is_reviewed_and_revised() -> None:
    labelled = copy.deepcopy(OUT)
    labelled["issues"][0]["confidence_reason"] = "C-002 is only weakly supported, see O-001."
    final = copy.deepcopy(OUT)
    final["overall_summary"] = "Compensation is capped [E-001]. Some forfeiture is allowed [E-003]."
    review = {
        "problems": [
            {
                "where": "overall_summary",
                "kind": "misreads_source",
                "problem": f'"{WRONG}" is wider than the section.',
                "fix": "E-001 caps the compensation; say only that.",
            }
        ]
    }
    ctx, provider = await judge_setup(
        {
            ("judge", PLAIN): [labelled, OUT],
            ("judge_reviewer", REVIEW): [review],
            ("judge", REVISE): [final],
        }
    )
    ctx = revised(ctx, plain_answer=True, judge_review=True)
    await JudgeStage().run(ctx)
    analysis = ctx.record.view.analysis
    assert analysis is not None and analysis.overall_summary == final["overall_summary"]
    [issue] = analysis.issues
    assert issue.unresolved_questions == ["It does not hold."]  # the answer, without the label
    assert analysis.limitations == [
        "The facts are thin.",
        "1 claim still standing in the record had only weak (partial) support.",
        analysis.limitations[2],
        CORPUS_LIMITATION,
    ]
    treatment = analysis.limitations[2]
    assert treatment.startswith("Whether later judgments followed, doubted or overruled the")
    assert "Fateh Chand v. Balkishan Dass; " in treatment
    values = ctx.run.values
    assert (values["s9.review_problems"], values["s9.revised"]) == (1.0, 1.0)
    assert values["s9.labels_left"] == 0.0
    # the Judge is told which evidence is only weak, and sent back once for the labels
    first, repair = provider.prompts(PLAIN)
    assert "[E-003] " in first.messages[0].content
    line = next(x for x in first.messages[0].content.splitlines() if x.startswith("[E-003] "))
    assert "(weak: supports its claim only in part)" in line
    assert "the text names record labels (C-002, O-001)" in repair.messages[2].content
    # the reviewer reads the draft with the whole passages; the revision gets both
    seen = provider.prompts(REVIEW)[0].messages[0].content
    assert "I-1.A summary: Compensation is capped [E-001]." in seen
    passage = ctx.record.view.chunks[ctx.record.view.evidence["E-001"].chunk_id].text
    assert passage in seen and "[E-004]" not in seen  # only what the draft cites
    again = provider.prompts(REVISE)[0].messages[0].content
    assert "1. overall_summary (misreads_source):" in again and f"overall_summary: {WRONG}" in again


async def test_a_sound_draft_is_not_revised() -> None:
    ctx, provider = await judge_setup(
        {("judge", PLAIN): [OUT], ("judge_reviewer", REVIEW): [{"problems": []}]}
    )
    await JudgeStage().run(revised(ctx, plain_answer=True, judge_review=True))
    analysis = ctx.record.view.analysis
    assert analysis is not None and analysis.overall_summary == OUT["overall_summary"]
    assert ctx.run.values["s9.revised"] == 0.0 and not provider.prompts(REVISE)


# ---- S10 -----------------------------------------------------------------------------------


class LabelJudge:
    """The verifier at S10: a sentence with ``WRONG`` is partly supported, one with "Bad" is
    not supported, the rest are supported."""

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        body = request.messages[0].content
        claim = body.split("<claim>\n", 1)[1].split("\n</claim>", 1)[0]
        label = (
            "partially_supports"
            if WRONG in claim
            else "does_not_support"
            if "Bad" in claim
            else "supports"
        )
        text = json.dumps({"label": label, "justification": "Scripted."})
        return ProviderResponse(
            text=text, input_tokens=10, output_tokens=10, stop_reason="end_turn"
        )


SUMMARY = f"{WRONG} [E-001]. Some forfeiture is allowed [E-003]. Bad one [E-002]."


async def final_check(*repairs: Any) -> tuple[StageContext, Script]:
    out = copy.deepcopy(OUT)
    out["overall_summary"] = SUMMARY
    ctx, provider = await judge_setup({("judge", PLAIN): [out], ("judge", REPAIR): list(repairs)})
    ctx = revised(ctx, plain_answer=True, final_repair=True)
    await JudgeStage().run(ctx)
    provider.judge = LabelJudge()  # type: ignore[assignment]
    await FinalVerificationStage().run(at(ctx, Stage.S10))
    return ctx, provider


async def test_failing_sentences_are_rewritten_or_removed_not_flagged() -> None:
    fix = {
        "sentences": [
            {"label": "S1", "action": "rewrite", "text": "Compensation is capped [E-001]."},
            {"label": "s2", "action": "remove", "text": ""},
        ]
    }
    ctx, provider = await final_check(fix)
    final = ctx.record.view.analysis
    assert final is not None and final.created_by.stage is Stage.S10
    assert final.overall_summary == (
        "Compensation is capped [E-001]. Some forfeiture is allowed [E-003]."
    )
    assert not any("Stated without support" in x for x in final.limitations)
    values = ctx.run.values
    assert (values["s10.repair_sentences"], values["s10.rewritten"]) == (2.0, 1.0)
    assert (values["s10.sentences_removed"], values["s10.still_partial"]) == (1.0, 0.0)
    assert values["s10.sentences_flagged"] == 0.0
    # the Judge saw each failing sentence with the verifier's finding and the whole passage
    body = provider.prompts(REPAIR)[0].messages[0].content
    assert f'<sentence label="S1" in="the overall summary">\n{WRONG} [E-001].' in body
    assert "- E-001: partially_supports. Scripted." in body
    assert "- E-002: does_not_support. Scripted." in body
    assert ctx.record.view.chunks[ctx.record.view.evidence["E-002"].chunk_id].text in body
    after = "Compensation is capped [E-001]."
    assert ctx.run.details["s10.repairs"] == [
        {"text": "overall", "before": f"{WRONG} [E-001].", "after": after},
        {"text": "overall", "before": "Bad one [E-002].", "after": None},
    ]


async def test_without_a_valid_repair_partial_support_stays_and_no_support_goes() -> None:
    bad = {  # cites a passage not shown for S1, and says nothing of S2: twice
        "sentences": [{"label": "S1", "action": "rewrite", "text": "It is capped [E-004]."}]
    }
    ctx, provider = await final_check(bad, bad)
    final = ctx.record.view.analysis
    assert final is not None
    assert final.overall_summary == f"{WRONG} [E-001]. Some forfeiture is allowed [E-003]."
    values = ctx.run.values
    assert (values["s10.rewritten"], values["s10.sentences_removed"]) == (0.0, 1.0)
    feedback = provider.prompts(REPAIR)[1].messages[2].content
    assert "sentences[0]: E-004 not shown for S1 (shown: E-001)" in feedback


def test_a_sentence_is_settled_by_its_citations() -> None:
    assert strip_refs("Held [E-12] and [E-120].", ["E-012"]) == "Held and [E-120]."
    assert strip_refs("E-12 holds it [E-012].", ["E-012"]) is None  # named in the prose
    good = Ref("overall", 0, "E-001", label="supports")
    part = Ref("overall", 0, "E-002", label="partially_supports")
    bad = Ref("overall", 0, "E-003", keep=False, reason="does_not_support")
    text = "Held [E-001] [E-002] [E-003]."
    assert settle(text, [good, part, bad], partial=False) == "Held [E-001] [E-002]."
    assert settle(text, [part, bad], partial=False) is None  # no passage supports it fully
    assert settle(text, [part, bad], partial=True) == "Held [E-001] [E-002]."
    assert settle(text, [bad], partial=True) is None
