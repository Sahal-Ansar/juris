"""S9, the Judge (IDEA_final §6.1, PLAN 7.11): one call writes the ``CaseAnalysis`` through the
Case Record (``set_analysis`` checks invariants 3 and 5). S10 then checks its citations.

The Judge may cite only verified or weak evidence, so every argument citation needs a result
first. When some have none (the no_verifier_gates ablation turns S4 and S7 off, PLAN 7.12),
they are verified here, by S10's gate, before the Judge runs: the one final check then comes
before the Judge instead of after it, and the agents of S5-S8 worked without verdicts.

Recorded (``s9.*``): citations verified first, the record checks the Judge was given (PLAN 8.2),
whether an analysis was written, its issues, and the inline citations and key evidence it gives.

Passthrough runs the Judge too: every pipeline needs an analysis.

The revision after the main comparison (off in the frozen profiles): with
``params.plain_answer`` the Judge writes for a reader who has not seen the record, and with
``params.judge_review`` a reviewer reads the draft against the whole passages it cites and, if
it finds problems, the Judge writes the analysis once more (``juris.agents.judge_review``).
The draft stands if the review or the revision gives nothing valid. Recorded then:
``s9.review_problems`` and ``s9.revised``.
"""

from juris.agents.judge import Judge, inline_refs, labels_left, record_checks
from juris.agents.judge_review import JudgeReviewer, JudgeRevision
from juris.models.common import Stage
from juris.pipeline.budget import Spend
from juris.pipeline.orchestrator import StageContext
from juris.pipeline.stages.verify import VerificationGate, pending


class JudgeStage:
    stage = Stage.S9
    optional = False

    def __init__(self, *, batch_size: int = 1, max_passage_chars: int | None = None) -> None:
        self.gate = VerificationGate(
            Stage.S10, batch_size=batch_size, max_passage_chars=max_passage_chars
        )

    def estimate(self, ctx: StageContext) -> Spend | None:
        return None  # required: never skipped

    async def run(self, ctx: StageContext) -> None:
        values = ctx.run.values
        unchecked = len(pending(ctx.record.view))
        values["s9.verified_first"] = float(unchecked)
        if unchecked:
            final = StageContext(ctx.run, ctx.record, ctx.budget, Stage.S10, ctx.mode)
            await self.gate.run(final)
        checks = record_checks(ctx.record.view)
        values["s9.record_checks"] = float(len({c for found in checks.values() for c in found}))
        params = ctx.run.config.profile.params
        judge = Judge(plain=params.plain_answer)
        output = await judge.produce(ctx)
        if output is not None and params.judge_review:
            review = await JudgeReviewer(output).produce(ctx)
            found = len(review.problems) if review else 0
            values["s9.review_problems"] = float(found)
            values["s9.revised"] = 0.0
            if review is not None and found:
                ctx.run.details["s9.review"] = [p.model_dump() for p in review.problems]
                revised = await JudgeRevision(output, review).produce(ctx)
                if revised is not None:
                    output = revised
                    values["s9.revised"] = 1.0
        if output is not None:
            judge.apply(output, ctx.record, stage=ctx.stage)
            if params.plain_answer:
                values["s9.labels_left"] = float(len(labels_left(output, ctx.record.view)))
        analysis = ctx.record.view.analysis
        values["s9.analysis"] = float(analysis is not None)
        if analysis is None:
            return
        positions = [p for i in analysis.issues for p in i.positions]
        values["s9.issues"] = float(len(analysis.issues))
        values["s9.inline_citations"] = float(
            sum(len(inline_refs(p.summary)) for p in positions)
            + len(inline_refs(analysis.overall_summary))
        )
        values["s9.key_evidence"] = float(sum(len(p.key_evidence) for p in positions))

    async def passthrough(self, ctx: StageContext) -> None:
        await self.run(ctx)
