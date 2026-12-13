# Cost and latency (PLAN 10.3)

Written on 2026-12-13 from the stored runs. No paid call was made for this step.

Every table comes from `scripts/cost_report.py`, which reads the calls and events of the runs
under `eval/results/`:

    uv run scripts/cost_report.py --plot docs/eval/img/cost_quality.svg

## How the numbers are counted

- **Runs:** the 42 test items, seed 0, Claude Haiku 5.5 for every role (agents at `medium`
  effort, verifier at `high`): B0, B1, B2 and `juris_full` from the main comparison
  (`main_results.md`), and `juris_v2` (`revision.md`). The ablations ran on 21 of the items.
- **Dollars** are the list price of every call a system makes, cache hits included: $0.10 per
  million input tokens and $0.50 per million output tokens, five times that for a prompt over
  100,000 tokens (`DEFAULT_PRICES` in `backend/juris/config.py`). A warm cache does not make a
  system look cheaper.
- **Not counted:** the graders and the answer judge that score a run. They are a cost of the
  evaluation, not of the system (about $0.01 a run, see the last section).
- **Seconds** are wall-clock, from a stage's start to its end. Several cases ran at once
  and shared the provider's rate limit, so the times are an upper bound on a case run alone.
  Stage times are means, so that they add up to the run; the median run is given beside it.
- **Verifier calls** carry no stage label in the stored calls. Each is given to the stage that
  was open when it was made (S4, S7 or S10).

## Systems, per case

| System | Calls | Input tokens | Output tokens | Dollars | Seconds, mean (median) | answer_faithfulness | quality_rubric |
|---|---|---|---|---|---|---|---|
| B0 | 1 | 2,256 | 4,525 | 0.0025 | 24 (23) | n/a | 3.18 |
| B1 | 14 | 33,058 | 12,256 | 0.0094 | 70 (55) | 0.800 | 3.52 |
| B2 | 52 | 327,099 | 164,638 | 0.1150 | 607 (605) | 0.837 | 3.76 |
| `juris_full` | 93 | 380,879 | 83,923 | 0.0800 | 374 (367) | 0.705 | 3.25 |
| `juris_v2` | 105 | 448,704 | 96,406 | 0.0931 | about 454, estimated | 0.856 | 3.43 |

- B2 and `juris_full` use about the same number of tokens (the compute match of the plan), but
  B2 writes twice the output, and output costs five times input. That is why B2 costs 1.44
  times `juris_full`.
- `juris_v2` replayed stages S0 to S7 from the cache, so its run was not timed as a whole. The
  estimate is `juris_full`'s time for S0 to S7 (287 s) plus its own S8 to S10 (167 s).
- `juris_full`'s seconds are from the 39 runs that were not replayed.

![Answer faithfulness and quality rubric against dollars per case for the five systems](img/cost_quality.svg)

The figure plots the two quality columns of the table against the dollars column; the bars
are the 95% bootstrap interval of the mean over the 42 items.

What the figure shows:

- **Retrieval is the cheap gain.** B1 costs under one cent a case. Going from B1 to B2 costs
  twelve times more for +0.23 on the rubric (p = 0.003) and no clear gain in faithfulness
  (+0.037, p = 0.290).
- **The frozen pipeline paid more for less.** `juris_full` costs 8.5 times B1 and is below it
  on both measures.
- **The revision was cheap for what it bought.** `juris_v2` adds $0.013 a case (16%) to
  `juris_full` and gains 0.151 in faithfulness and 0.18 on the rubric.
- **Against B2, `juris_v2` is 19% cheaper** and level on faithfulness, but 0.33 lower on the
  rubric. Against B1 it costs ten times more with no clear difference on either measure.

## Juris by stage, per case

`juris_full`:

| Stage | Calls | Input tokens | Output tokens | Dollars | Share | Seconds (mean) |
|---|---|---|---|---|---|---|
| S0 framing | 1.2 | 3,194 | 1,922 | 0.0013 | 2% | 18 |
| S1 research | 0.0 | 0 | 0 | 0.0000 | 0% | 22 |
| S2 opening | 4.6 | 58,567 | 14,421 | 0.0131 | 16% | 38 |
| S3 precedent | 7.8 | 47,689 | 13,797 | 0.0117 | 15% | 39 |
| S4 verify | 21.3 | 32,144 | 6,704 | 0.0066 | 8% | 31 |
| S5 rebuttal | 9.0 | 71,043 | 13,892 | 0.0141 | 18% | 78 |
| S6 cross-examination | 6.2 | 27,709 | 7,486 | 0.0065 | 8% | 40 |
| S7 verify | 13.2 | 20,036 | 5,650 | 0.0048 | 6% | 21 |
| S8 jury | 3.0 | 50,868 | 3,782 | 0.0070 | 9% | 13 |
| S9 judge | 1.4 | 31,457 | 6,046 | 0.0062 | 8% | 36 |
| S10 final verify | 25.2 | 38,171 | 10,224 | 0.0089 | 11% | 36 |
| **Total** | 93 | 380,879 | 83,923 | 0.0800 | 100% | 372 |

`juris_v2`, the stages that differ (S0 to S5 and S7 are the same calls as above):

| Stage | Calls | Input tokens | Output tokens | Dollars | Against `juris_full` | Seconds (mean) |
|---|---|---|---|---|---|---|
| S6 cross-examination | 6.2 | 28,841 | 7,484 | 0.0066 | +0.0001 | replayed in part |
| S8 jury | 3.1 | 51,970 | 4,008 | 0.0072 | +0.0002 | 9 |
| S9 judge | 3.7 | 72,364 | 15,388 | 0.0149 | +0.0087 | 88 |
| S10 final verify | 34.8 | 62,855 | 13,140 | 0.0129 | +0.0040 | 70 |

- The rebuttal (S5) is the dearest and slowest stage of the frozen pipeline: 18% of the
  dollars and a fifth of the time.
- S1 makes no model call. Its 22 seconds are retrieval and reranking on the local machine.
- The whole revision costs $0.013 a case and about 80 seconds: the review and the rewrite in
  S9 (one reviewer call and about one more Judge call), and the repair in S10 (about one more
  Judge call and eight more verifier calls for the rewritten sentences).

## Juris by role, per case

| Role | `juris_full` dollars | Share | `juris_v2` dollars | Share |
|---|---|---|---|---|
| Counsel (opening, rebuttal, replies) | 0.0295 | 37% | 0.0296 | 32% |
| Verifier | 0.0203 | 25% | 0.0226 | 24% |
| Precedent analyst | 0.0117 | 15% | 0.0117 | 13% |
| Jurors (three) | 0.0070 | 9% | 0.0072 | 8% |
| Judge (with the reviewer in `juris_v2`) | 0.0062 | 8% | 0.0166 | 18% |
| Cross-examiner | 0.0042 | 5% | 0.0042 | 4% |
| Issue framer | 0.0013 | 2% | 0.0013 | 1% |

The verifier makes 60 of the 93 calls but each is small (about 1,500 tokens in, 380 out). The
three jurors each read the whole record: 51,000 input tokens for 3,800 of output.

## What switching a role off saves

The ablations (`ablations.md`), on the 21 items they ran on, paired against `juris_full` on
the same items. One seed, so these are leads, not findings.

| Role off | Dollars | Against `juris_full` | answer_faithfulness | quality_rubric |
|---|---|---|---|---|
| `no_opponent` | 0.0375 | -50% | -0.094 (p = 0.325) | -0.167 (p = 0.277) |
| `no_rebuttal` | 0.0557 | -26% | +0.042 (p = 0.573) | +0.048 (p = 0.710) |
| `no_precedent_analyst` | 0.0650 | -13% | +0.009 (p = 0.888) | -0.024 (p = 0.916) |
| `no_jury` | 0.0692 | -8% | -0.055 (p = 0.414) | +0.262 (p = 0.030) |
| `no_cross_exam` | 0.0704 | -6% | -0.063 (p = 0.348) | +0.310 (p = 0.014) |
| `no_verifier_gates` | 0.0771 | +3% | -0.142 (p = 0.153) | +0.202 (p = 0.080) |

## Which roles could run cheaper

Every role already ran on Haiku 5.5, the cheapest model the project has a price for. So
"cheaper" here means a lower effort setting, fewer calls, or no call at all. None of the
following was run; each is what the tables above suggest.

| Role | Share of cost | What the runs suggest |
|---|---|---|
| Counsel, rebuttal (S5) | 18% | First candidate. Without it the pipeline cost 26% less and no measure fell. |
| Precedent analyst (S3) | 15% | Candidate. Without it nothing measured changed, for 13% less. |
| Jurors (S8) | 9% | Candidate to drop or cut to one. Without them faithfulness did not clearly change and the rubric rose. The three read the same record, so most of their cost is repeated input. |
| Cross-examiner and replies (S6) | 8% | Unclear. Off, the frozen pipeline scored higher on the rubric, but `juris_v2` changed this stage and was not ablated. |
| Counsel, opening (S2) | 16% | Keep. The opponent's side adds authority recall and key points (`ablations.md`). |
| Verifier (S4, S7, S10) | 25% | Keep at `high`. Without its gates faithfulness fell the most (not significant on 21 items) and nothing was saved. The repair in `juris_v2` depends on it. |
| Judge (S9, S10) | 8%, 18% in `juris_v2` | Keep, and the first place to spend more. The two extra Judge passes are where the revision's gain came from. |

Taken together, the stored runs point to a shorter pipeline (no rebuttal, one juror or none)
at roughly 30% less cost. Whether it keeps `juris_v2`'s scores is not known: the
ablations were run on the frozen pipeline, one role at a time.

On a stronger model: the same pipeline on Claude Opus 5.5 cost $4.51 a case on five dev items
(716,000 tokens), 56 times the Haiku 5.5 price; B2 cost $3.86 and B1 $0.46. Those runs predate
`answer_faithfulness`, so there is no quality-per-dollar comparison between the two models.

## What the evaluation cost

By the spending ledger (`scripts/spend.py show`), which also counts the graders:

| Work | Dollars |
|---|---|
| Runs on Claude Opus 5.5 before the ledger existed (recounted from the cache at list price, a lower bound) | 60.25 |
| Haiku 5.5 pilots, verifier tests and the pre-freeze pilot | 2.92 |
| Main comparison: four systems on 42 test items | 10.81 |
| Ablations: six profiles on 21 test items | 7.84 |
| `juris_v2` on dev (with `juris_full` on dev) | 2.74 |
| `juris_v2` on 42 test items | 2.73 |
| **Total counted** | **87.30** |

- $6.79 of the total is held for 230 calls that were cut off and may not have been billed. The
  provider's console is the authority on the real balance.
- The main comparison cost $10.81 against $8.69 for its 168 runs at list price. The rest,
  about $0.01 a run, is the graders and the answer judge.
- Everything measured on Haiku 5.5 (the pilots, the main comparison, the ablations and the
  revision) cost $27.04. The Opus 5.5 runs before it cost more than twice that and are not
  part of the main comparison.

## Limits

- One seed. Costs vary little between items (the 95% interval of `juris_full`'s dollars per
  case is under 10% of its mean), but the quality columns carry the intervals of
  `main_results.md` and `revision.md`.
- Seconds depend on the provider's load and on how many cases ran at once. They rank the
  systems; they are not a benchmark.
- List prices are those in the project's config on the day of the runs.
