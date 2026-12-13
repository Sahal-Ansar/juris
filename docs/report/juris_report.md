# Juris: adversarial multi-agent deliberation for Indian contract-law research

Report of the evaluation (PLAN 10.5). Written on 2026-12-13.

## Summary

Juris answers a question of Indian contract law by staging a debate: two counsel argue
opposite positions from retrieved judgments and statute sections, a verifier checks every
citation against its source, a cross-examiner and a jury test the arguments, and a Judge
writes the analysis. The project asked whether this structure gives answers that are more
faithful to their sources than a single agent given the same compute.

**For the version frozen before the test runs, the answer is no.** On 42 test questions, the
share of cited sentences in the final answer that are fully supported by their sources was
0.705 for Juris, against 0.837 for a single agent with the same token budget (B2) and 0.800
for a plain retrieval baseline (B1) at a ninth of the cost. Juris was also lower on the quality
rubric. Switching roles off one at a time showed no role that clearly helps.

A revised version, built after reading those runs, reaches the baselines on faithfulness
(0.856) for 16% more cost. It stays below B2 on quality. Because its fixes were found on the
test questions, it is reported as a later revision, not as a held-out result.

Every score in this report was given by automatic graders (Claude Haiku 5.5) against reference
answers that no lawyer reviewed. No result here was checked by a person trained in law.

## 1. Motivation and questions

Language models asked legal questions cite cases that do not exist and misstate the ones that
do. Retrieval fixes the first problem and not the second: a real passage can still be cited
for more than it says. Courts handle the same risk with an adversarial process, in which each
side attacks the other's authorities. Juris tests whether a staged version of that process,
run by role-specialised agents over a shared record of verified evidence, grounds an answer
better than one agent working alone.

The hypothesis, fixed before any experiment: structured adversarial deliberation gives
analysis that is more faithfully grounded and more complete in counterarguments than a
single-agent system, even when the single agent is given the same compute. The last clause
matters. Without a compute-matched baseline a gain could come from more model calls and not
from structure.

| | Question | Measured by |
|---|---|---|
| RQ1 | Does deliberation improve the faithfulness of citations over a single agent at equal compute? | `answer_faithfulness`: the share of cited sentences of the final summary fully supported by the passages they cite |
| RQ2 | Does it surface more of the contrary authorities? | Recall of gold contrary judgments; the quality rubric |
| RQ3 | Which roles carry the benefit? | Ablations, one role off at a time |
| RQ4 | What does it cost? | Tokens, dollars and seconds per case |
| RQ5 | Does hybrid retrieval beat dense-only on Indian legal text? | Recall and nDCG on IL-PCR, AILA and Juris-Eval |

Negative results were declared valid outcomes in advance.

## 2. The system

**Scope.** Indian law, English documents, contract law: the Indian Contract Act 1872, with the
Specific Relief Act 1963 as a second statute. Juris is a research instrument. It gives no
legal advice and predicts no outcomes.

**Corpus.** 2,098 Supreme Court judgments chosen for their bearing on those Acts (with cited
judgments one hop away and 200 unrelated judgments as distractors), 197 High Court judgments,
and 3 statutes at section level (the two Acts and the Sale of Goods Act 1930): 2,298 documents
in 125,036 chunks (`docs/data/corpus_slice.md`,
`docs/data/chunk_stats.md`).

**Retrieval.** Postgres full-text search and two dense models (bge-m3, multilingual-e5-large)
fused by reciprocal rank, without a reranker. The default was chosen by measurement
(`docs/eval/retrieval_results.md`).

**Pipeline.** A fixed sequence of typed stages, not a free conversation. Each agent returns
structured output that is validated before it enters the record.

| Stage | Role | What it adds to the record |
|---|---|---|
| S0 | Issue framer | Facts, assumptions, up to four issues with two opposed positions each |
| S1 | Researcher | Evidence passages for each issue, each with an ID |
| S2 | Counsel A and B | Claims for their positions, each citing evidence with a quote |
| S3 | Precedent analyst | A card for every cited judgment: what it held, how well it fits |
| S4 | Verifier | Each citation marked verified, weak or unsupported |
| S5 | Counsel A and B | One round of rebuttal, with extra retrieval |
| S6 | Cross-examiner | Objections; counsel reply once |
| S7 | Verifier | The same check on the new material |
| S8 | Three jurors | Independent ballots, aggregated by rule |
| S9 | Judge | The analysis: positions, leaning, confidence, summary with citations |
| S10 | Verifier | A check of the Judge's own citations |

Three rules hold throughout: no authority appears unless it is in the corpus; a claim may rely
only on a citation the verifier has passed; and the Judge may cite only evidence already in
the record.

**What it is compared with.** All systems share the corpus, the retriever, the model, the
verifier and the output format.

| System | What it does |
|---|---|
| B0 | The model alone, no retrieval |
| B1 | One retrieval, one answer with citations |
| B2 | A single agent with Juris's token budget: several queries, then draft, self-critique and revision over many rounds |
| `juris_full` | The pipeline above, as frozen |
| Ablations | `juris_full` with one role off |
| `juris_v2` | The later revision (section 5) |

## 3. Setup

- **Questions.** Juris-Eval: 60 contract-law questions written for this project, each with
  gold issues, supporting and contrary judgments, statute sections and key points, all drawn
  from the corpus. 18 are for development and 42 for testing. They were drafted with an AI
  assistant and not reviewed by a lawyer.
- **Model.** Claude Haiku 5.5 for every role; agents at `medium` effort, the verifier, the
  answer judge and the graders at `high`. Earlier development used a local 7B model and then
  Claude Opus 5.5; none of those runs is reported here.
- **Freeze.** Code, prompts and settings were fixed at tag `eval-freeze-2026-12-07` before any
  test run. B2's budget was matched to Juris's: 491,737 tokens a case against 464,802.
- **Runs.** One seed. The plan asked for three; the credit covered one.
- **Statistics.** Means over items with 95% bootstrap intervals; paired differences on the same
  items with a sign-flip randomisation test.
- **Measures.**
  - `answer_faithfulness` (RQ1): each cited sentence of the final summary is judged against
    all the passages it cites; only "supports" counts.
  - `quality_rubric`: a grader scores correctness, completeness, consistency of reasoning and
    calibration of uncertainty from 1 to 5, reading the answer beside the gold answer.
  - `key_point_coverage`, `authority_recall`: how much of the gold answer's points and
    authorities the analysis contains.
  - `unsupported_claim_rate`: the share of legal assertions with no supporting citation.

## 4. Main comparison

42 test items, mean with 95% interval (`docs/eval/main_results.md`).

| Measure | B0 | B1 | B2 | `juris_full` |
|---|---|---|---|---|
| answer_faithfulness (RQ1) | n/a | 0.800 (0.739-0.858) | **0.837** (0.792-0.879) | 0.705 (0.621-0.786) |
| quality_rubric (1 to 5) | 3.18 | 3.52 | **3.76** | 3.25 |
| unsupported_claim_rate (lower is better) | 1.000 | 0.055 | **0.019** | 0.104 |
| authority_recall | 0.187 | 0.794 | **0.861** | 0.794 |
| key_point_coverage | 0.509 | 0.613 | **0.687** | 0.626 |
| Dollars per case | 0.002 | 0.009 | 0.115 | 0.080 |

- **RQ1 is answered in the negative for the frozen pipeline.** `juris_full` is below B2 on
  `answer_faithfulness` by 0.133 (interval -0.221 to -0.050, p = 0.003) and below B1 by 0.102
  (p = 0.052).
- It is below both on the rubric (-0.51 against B2 and -0.27 against B1, both p < 0.001).
- Retrieval accounts for the gain over B0. The debate adds nothing measurable to it.
- No headline measure favours `juris_full` over B2.

## 5. The revision (`juris_v2`)

Reading the stored runs gave four causes (`docs/eval/revision.md`): counsel conceded 85% of
objections, so sound claims were deleted at cross-examination; the Judge wrote once and
overstated its passages; the final check patched text instead of fixing it; and the answer
was full of internal labels and repeated caveats. Four changes followed, each behind a switch
that is off in the frozen profiles:

1. Counsel may narrow a claim instead of giving it up, and a conceded claim with a verified
   citation is kept as contested.
2. The Judge writes for a reader who has not seen the record.
3. A reviewer reads the draft against the cited passages and the Judge revises once.
4. A sentence its passages do not fully support is rewritten by the Judge, or removed.

On development items the revision had to beat the frozen pipeline on both headline measures
before it could be run on test. It did (0.807 against 0.615 on faithfulness, p = 0.002).

| 42 test items | B1 | B2 | `juris_full` | `juris_v2` |
|---|---|---|---|---|
| answer_faithfulness | 0.800 | 0.837 | 0.705 | **0.856** |
| quality_rubric | 3.52 | **3.76** | 3.25 | 3.43 |
| unsupported_claim_rate | 0.055 | **0.019** | 0.104 | 0.096 |
| key_point_coverage | 0.613 | **0.687** | 0.626 | 0.635 |
| Dollars per case | 0.009 | 0.115 | 0.080 | 0.093 |

- Against `juris_full`: faithfulness +0.151 (p = 0.005), rubric +0.18 (p = 0.019).
- Against B2: faithfulness level (+0.019, p = 0.482); rubric lower by 0.33 (p = 0.001).
- Against B1: no clear difference on either (p = 0.223 and p = 0.293).

**This is not a held-out result.** The causes were found by reading test runs, so the test
items informed the fixes. The frozen `juris_full` row is the answer to RQ1. `juris_v2` shows
what the same design scores once four identified faults are repaired: it catches up with a
single agent on faithfulness and does not pass it.

## 6. Ablations

Six profiles, each `juris_full` with one role off, on 21 of the test items (the credit did not
cover all 42). Paired against `juris_full` on the same items (`docs/eval/ablations.md`,
`docs/eval/cost.md`).

| Role off | Cost | answer_faithfulness | quality_rubric |
|---|---|---|---|
| Opponent | -50% | -0.094 (p = 0.325) | -0.167 (p = 0.277) |
| Rebuttal | -26% | +0.042 (p = 0.573) | +0.048 (p = 0.710) |
| Precedent analyst | -13% | +0.009 (p = 0.888) | -0.024 (p = 0.916) |
| Jury | -8% | -0.055 (p = 0.414) | +0.262 (p = 0.030) |
| Cross-examination | -6% | -0.063 (p = 0.348) | +0.310 (p = 0.014) |
| Verifier gates | +3% | -0.142 (p = 0.153) | +0.202 (p = 0.080) |

No role is shown to help faithfulness. The opponent adds recall and coverage. Removing the
jury or the cross-examination raised the rubric score, so in the frozen pipeline those two
stages did harm on that measure. These are 21 items at one seed: leads, not findings.

## 7. Where the answers go wrong

From `docs/eval/error_analysis.md`: every failure of one kind traced by script, and a sample of
60 others read and sorted by hand (by an AI, not a lawyer).

- **The baselines lose gold judgments at retrieval; Juris loses them afterwards.** Of 62 gold
  judgments, B1 fails to retrieve 15 and B2 9. Juris fails to retrieve only 5, then leaves out
  13 it had retrieved: 8 that no counsel cited and 5 cited in claims that did not survive the
  debate. Its better retrieval is not turned into a better answer.
- **The failure of a cited sentence is overstatement, not invention.** Of 869 cited sentences
  across the four systems, 11 (1.3%) were judged unsupported or contradicted and 161 partly
  supported. In the 40 that were read, the commonest fault in every system (20) was a rule
  stated without one of its conditions.
- **The frozen Judge had a fault of its own**: remarks about the record or its own leaning
  inside a sentence that carries a citation (5 of its 10 sampled sentences). The revision's
  plain answer removed it.
- **Missing key points** follow the same split: the baselines mostly lacked the source (7 of
  10 sampled), Juris mostly had it and did not use it (7 of 10).

So the debate's cost is not in its last stages, which the revision repaired, but in the
middle: counsel choose what to cite, and much of what is retrieved is never argued.

## 8. Cost

Per case at list price, from the stored calls (`docs/eval/cost.md`).

| System | Calls | Tokens | Dollars | Seconds |
|---|---|---|---|---|
| B0 | 1 | 6,781 | 0.0025 | 24 |
| B1 | 14 | 45,314 | 0.0094 | 70 |
| `juris_full` | 93 | 464,802 | 0.0800 | 374 |
| `juris_v2` | 105 | 545,110 | 0.0931 | about 454 |
| B2 | 52 | 491,737 | 0.1150 | 607 |

![Answer faithfulness and quality rubric against dollars per case](../eval/img/cost_quality.svg)

- B1 is the cheap gain: under one cent a case for 0.800 on faithfulness.
- The revision costs $0.013 a case more than the frozen pipeline (16%) and about 80 seconds.
- Counsel take 37% of Juris's cost, the verifier 25%, the precedent analyst 15%. The rebuttal
  is the dearest stage (18%), and switching it off lost nothing measurable.
- The project's ledger counts $87.30 for the whole evaluation, of which $27.04 is for work on
  Haiku 5.5 (pilots, the main comparison, the ablations and the revision). $6.79 of the total
  is held for calls that were cut off and may not have been billed.

## 9. Answers to the questions

| | Answer |
|---|---|
| RQ1 | **No, for the frozen pipeline**: 0.705 against 0.837 for the compute-matched single agent (p = 0.003). A later revision is level with it (0.856, p = 0.482) and not better. |
| RQ2 | **Not shown.** Recall of contrary judgments is 0.455 for both Juris profiles against 0.364 for B2, on only 11 items that have one, and the difference is not significant (p = 1.0). The rubric is lower for Juris. Juris does cite more of the gold statute sections (`juris_v2` 0.548 against 0.290, p = 0.002). |
| RQ3 | **No role is shown to carry a benefit** on faithfulness. The opponent adds recall and coverage; the jury and the cross-examination lowered the rubric in the frozen pipeline. |
| RQ4 | Juris costs nine to ten times B1 and 0.7 to 0.8 times B2 per case, and takes six to eight minutes against one for B1 and ten for B2. |
| RQ5 | Hybrid retrieval is at or above dense-only on the sets tested (nDCG@10 0.363 against 0.341 on IL-PCR test, 0.535 against 0.494 on Juris-Eval dev), within the intervals. Reranking did not help and was left off (`docs/eval/retrieval_results.md`). |

The hypothesis is not supported. With these models, this corpus and these questions, a single
agent that drafts, criticises and revises its own answer is at least as faithful to its sources
as an adversarial pipeline of the same cost, and is rated higher.

## 10. Limitations

- **No human evaluation.** The planned check by a reader of law was not done
  (`docs/eval/human_eval.md`). The graders agree with AI-written labels (0.845 for the answer
  judge; 0.94 for the verifier on 50 pairs), which shows they follow their rules, not that the
  rules match a lawyer's judgement.
- **Unreviewed gold.** The 60 questions and their reference answers were drafted in this
  project and never reviewed. The rubric, the key points and the authority recall measure
  closeness to that gold.
- **One model family throughout.** The systems, the verifier, the graders and the labels are
  all Claude models. Errors they share are invisible here.
- **The rubric grader sees each system's format.** It is not blind, and the revision changed
  how the answer reads. `answer_faithfulness` depends least on format.
- **One seed, 42 items, one area of law.** The intervals are wide; the ablations ran on 21
  items. Nothing here speaks for other areas, other courts or other languages.
- **The revision is post-hoc**, as stated in section 5.
- **Faithful is not correct.** A sentence can be fully supported by its passage and the answer
  still be wrong or incomplete: across runs the rubric's correctness score and
  `answer_faithfulness` are almost unrelated (rank correlation +0.15).
- **Treatment of precedents is checked only inside the corpus.** Whether a cited judgment was
  later overruled or doubted by a judgment outside the corpus is unknown. Each answer lists
  the precedents whose treatment it could not verify.
- **Departures from the plan**: one seed where three were planned, ablations on half the test
  items, no human evaluation, and a revision after the main comparison. Each is recorded with
  its reason in the project's decision log.

## 11. Ethics and safe use

- **Not legal advice.** Every output carries a fixed notice that it is a research output, not
  advice and not a judgment, and that every authority must be checked against the official
  source.
- **The measured error rate is the reason for that notice.** In the best version, about one
  cited sentence in seven says more than its source does. Nobody should act on these answers.
- **Sources.** Only public Supreme Court and High Court judgments and bare Acts are used, under their
  licences, with attribution kept in each answer's sources and in `docs/DATA_NOTICE.md`.
  Judgment text is not redistributed.
- **People.** The system holds no personal data beyond what public judgments contain, and has
  no feature that profiles litigants, lawyers or judges.
- **Honest reporting.** The main result is negative and is reported as such. The revision is
  labelled as post-hoc wherever its numbers appear.
- **AI in the method.** The questions, the labels and the grading are AI-made. That is stated
  wherever a number depends on it.

## 12. Reproducing the numbers

All runs are stored under `eval/results/<experiment>/` (not tracked in git; the summary row of
each is in `eval/results/results.csv`). No command below makes a paid call.

| Section | Source | Command |
|---|---|---|
| 4 | `docs/eval/main_results.md`; experiments `b0-`, `b1-`, `b2-`, `juris_full-test-n42-s1-main` | `uv run scripts/compare_experiments.py A B --paired` |
| 5 | `docs/eval/revision.md`; `juris_v2-test-n42-s1-main`, `juris_full-dev-n18-s1-rev`, `juris_v2-dev-n18-s1-rev` | same |
| 6 | `docs/eval/ablations.md`; `<profile>-test-n21-s1-abl` | `uv run scripts/cost_report.py` |
| 7 | `docs/eval/error_analysis.md`; `eval/errors/` | `uv run scripts/error_analysis.py --sample eval/errors/sample.json --list` |
| 8 | `docs/eval/cost.md` | `uv run scripts/cost_report.py --plot docs/eval/img/cost_quality.svg` |
| 9, RQ2 | the same test experiments | `uv run scripts/compare_experiments.py b2-test-n42-s1-main juris_v2-test-n42-s1-main --paired --metrics authority_recall.contrary authority_recall.sections` |
| 9, RQ5 | `docs/eval/retrieval_results.md` | `uv run scripts/eval_retrieval.py report` |
| 10 | `docs/eval/human_eval.md`, `docs/eval/verifier.md`, `docs/eval/answer_metrics.md` | `uv run scripts/grader_consistency.py` |

The frozen version is tag `eval-freeze-2026-12-07`. `juris_v2` is the profile
`configs/pipeline/juris_v2.yaml` at commit `b47357d`.
