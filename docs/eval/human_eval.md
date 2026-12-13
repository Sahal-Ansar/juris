# Human evaluation (PLAN 10.4): not done, and what stands in its place

Written on 2026-12-13. No paid call was made for this step.

## What the plan asked for

1. A person grades at least 20 test items for B1, B2 and `juris_full`, blind, with the same
   rubric as the automatic grader. Their agreement with the grader is reported.
2. A person audits at least 100 decisions of the citation verifier, for its precision.

## Why it was not done

Both need someone who can read Indian contract law. The author does not, and has no lawyer or
law student to ask. The step is skipped by the author's decision (2026-12-13). Every result of
this project is therefore a score given by automatic graders, and none has been confirmed by a
person trained in law.

## What stands in its place

Checks already made during the project, and one new check from the stored scores. All of them
use labels written in this project or by an AI. None is a human expert's judgement.

| The plan's human check | What exists | Result | Where |
|---|---|---|---|
| Audit of verifier decisions | 50 claim-passage pairs labelled in this project, drafted with Claude models | Verifier (Haiku 5.5, `high`) gives the labelled status on 0.94 of them (0.86-1.00), kappa 0.91, and never calls an unsupported pair verified | `verifier.md` |
| | 200 pairs of the COLIEE benchmark (human labels, but not Indian law) | Run on the local 7B model only, as a sanity check of the prompt; not re-measured on Haiku 5.5 | `verifier.md` |
| Agreement with the grader, for answer faithfulness | 84 answer sentences labelled blind by two Claude Opus 5.5 labellers (they agreed on 82 of 84) | The judge agrees with them on 0.845; its bias differs between systems by at most 0.12 | `answer_metrics.md`, `eval/answers/` |
| | 87 faults planted in 30 of those sentences (wrong passage, reversed rule, widened rule) | The judge caught 87 of 87 | `eval/answers/probes.json` |
| Agreement with the grader, for the quality rubric | Nothing with labels | See the next section | |

## The rubric against the other measures

The quality rubric and the key-point grader were never checked against any labels. What the
stored scores can show is whether the rubric moves with measures made another way. From the
210 runs of the five systems on the 42 test items (`uv run scripts/grader_consistency.py`),
Spearman rank correlation over runs:

| Rubric score | Other measure | All runs | B0 | B1 | B2 | `juris_full` | `juris_v2` |
|---|---|---|---|---|---|---|---|
| Whole rubric | Key points covered (another grader prompt) | +0.54 | +0.56 | +0.61 | +0.38 | +0.44 | +0.58 |
| Completeness | Key points covered | +0.58 | +0.28 | +0.58 | +0.50 | +0.55 | +0.61 |
| Whole rubric | Authority recall (no model, against the gold list) | +0.32 | -0.12 | +0.41 | +0.46 | +0.15 | +0.27 |
| Correctness | Answer faithfulness (the sentence judge) | +0.15 | n/a | +0.23 | -0.03 | +0.09 | +0.08 |

- The rubric follows the gold answer: an answer that covers more of the gold key points gets
  a higher rubric score, inside every system. For the gold authorities the link is clear for
  B1 and B2 and weak for the Juris profiles. The rubric is not scoring at random or on style
  alone.
- The rubric's correctness score and answer faithfulness are almost unrelated. They measure
  different things: faithfulness asks whether a cited passage supports the sentence that
  cites it, correctness asks whether the answer matches the gold answer. An answer can be
  faithful to its sources and still miss the point. Neither can stand in for the other.
- This is agreement between automatic measures that share one model (Claude Haiku 5.5) and one
  gold set. It does not show that any of them matches a lawyer's view.

## What this does not cover

- **The gold answers were never reviewed.** All 60 items of Juris-Eval were drafted in this
  project from the corpus text and carry `reviewed_by: null`. The rubric, the key points and
  the authority recall all measure closeness to that gold, not legal correctness.
- **The labels are an AI's.** The verifier pairs and the answer-sentence labels were written
  with Claude models, the same family as the systems and the graders. Agreement shows that the
  graders follow the rules as written, not that the rules are the ones a lawyer would apply.
- **The grader is not blind to the system.** It reads each answer as the system formats it,
  and the systems format differently. `juris_v2` changed the wording and the layout of the
  final answer, so part of its rubric gain over `juris_full` may be presentation.
- **Verifier precision on real runs is unknown.** The 50 pairs are from dev authorities. The
  verifier's 4,782 decisions in the test runs of B1, B2 and the two Juris profiles were not
  audited.
- **Quality as a lawyer would judge it** (is the answer usable, is anything dangerous or
  misleading in it) was not measured at all.

## How results must be worded

- Scores are "as scored by automatic graders (Claude Haiku 5.5)", not "correct" or "accurate".
- No claim that any system gives legally sound answers.
- Differences between systems stand as differences in these scores, with the limits above.
  The comparison is fairest where the measure does not depend on format (`answer_faithfulness`,
  authority recall) and weakest for the rubric.

## If a reader of law becomes available

- **Answer sentences:** open `eval/answers/label.html`, label, save as `labels.json`, and run
  `uv run scripts/answer_sheet.py score` (`eval/answers/README.md`). About 84 sentences.
- **Verifier pairs:** review `eval/verifier/juris_pairs.yaml` and set `reviewed_by`
  (`eval/verifier/README.md`). 50 pairs.
- **Gold answers:** review `eval/juris_eval/items.yaml` and set `reviewed_by`
  (`eval/juris_eval/README.md`). 60 items.
- **Rubric grading:** 20 test items for B1, B2 and `juris_full` with
  `backend/juris/prompts/grader_quality_rubric.md` as the rubric. No page for this exists yet.

## A stronger substitute that was not run

A second, stronger AI grader could re-grade 20 test items for three systems and audit 100
verifier decisions, as was done for the answer-sentence labels. It would show whether two
models agree, which is more than nothing and still not a human check. It was not run: it was
not asked for, and it costs either API credit or assistant usage.
