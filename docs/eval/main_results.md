# Main comparison (PLAN 10.1)

Run on 2026-12-06 and 2026-12-07. B0, B1, B2 and `juris_full` on the 42 test items of
Juris-Eval, one seed (seed 0).

## Setup

| | |
|---|---|
| Frozen commit | `32569f9`, tag `eval-freeze-2026-12-07` |
| Corpus snapshot | `mvp_contract-1f53c208a8` |
| Model | Claude Haiku 5.5 for every role |
| Effort | agents `medium`; verifier, answer judge and graders `high` |
| RQ1's primary metric | strict `answer_faithfulness`, prompt `grader_answer_sentence` v1 |
| Items | 42 (the test split), all completed for all four systems |
| Seeds | 1 (the plan asks for 3; the credit covers 1) |
| Experiments | `b0-`, `b1-`, `b2-`, `juris_full-test-n42-s1-main` under `eval/results/` |

B2's compute match: 491,737 tokens a case against 464,802 for `juris_full` (1.06; the plan
allows 0.8 to 1.2). In dollars B2 costs 1.44 times `juris_full`.

## Results

Mean over items, with the 95% bootstrap interval.

| Metric | B0 | B1 | B2 | juris_full |
|---|---|---|---|---|
| answer_faithfulness (RQ1) | n/a | 0.800 (0.739-0.858) | **0.837** (0.792-0.879) | 0.705 (0.621-0.786) |
| citation_validity | n/a | 0.998 | 0.999 | 1.000 |
| citation_faithfulness | n/a | 0.851 (0.809-0.891) | 0.884 (0.860-0.908) | 0.583 (0.548-0.617) |
| relied_faithfulness | n/a | 0.875 (0.845-0.906) | 0.886 (0.862-0.910) | 0.685 (0.648-0.719) |
| unsupported_claim_rate (lower is better) | 1.000 | 0.055 (0.027-0.091) | **0.019** (0.009-0.030) | 0.104 (0.075-0.134) |
| authority_recall | 0.187 (0.091-0.298) | 0.794 (0.687-0.889) | **0.861** (0.774-0.933) | 0.794 (0.694-0.885) |
| key_point_coverage | 0.509 (0.458-0.560) | 0.613 (0.557-0.670) | **0.687** (0.633-0.739) | 0.626 (0.565-0.683) |
| quality_rubric (1 to 5) | 3.18 (3.04-3.32) | 3.52 (3.39-3.66) | **3.76** (3.63-3.89) | 3.25 (3.11-3.40) |
| weak_only_claim_rate | n/a | 0.096 | 0.093 | 0.334 |
| orphan_claim_rate | n/a | 0.026 | 0.005 | 0.054 |
| tokens per case | 6,781 | 45,314 | 491,737 | 464,802 |
| dollars per case | 0.002 | 0.009 | 0.115 | 0.080 |
| seconds per case | 24 | 70 | 607 | 360 |

`answer_faithfulness` has n = 41 for B1: one answer (JE-045) had no sentence to score.

## Paired tests

`juris_full` minus the baseline on the same items: mean difference, 95% bootstrap interval,
sign-flip randomisation p-value (`scripts/compare_experiments.py --paired`).

| Metric | vs B1 | p | vs B2 | p |
|---|---|---|---|---|
| answer_faithfulness | -0.102 (-0.203 to -0.005) | 0.052 | -0.133 (-0.221 to -0.050) | 0.003 |
| citation_faithfulness | -0.268 (-0.321 to -0.216) | <0.001 | -0.301 (-0.333 to -0.270) | <0.001 |
| unsupported_claim_rate | +0.049 (+0.007 to +0.088) | 0.032 | +0.085 (+0.053 to +0.119) | <0.001 |
| authority_recall | 0.000 (-0.123 to +0.123) | 1.000 | -0.067 (-0.175 to +0.036) | 0.245 |
| key_point_coverage | +0.012 (-0.054 to +0.080) | 0.743 | -0.061 (-0.123 to -0.002) | 0.066 |
| quality_rubric | -0.274 (-0.405 to -0.143) | <0.001 | -0.506 (-0.685 to -0.333) | <0.001 |

Against B0, `juris_full` is better on authority recall (+0.607, p < 0.001) and key-point
coverage (+0.117, p = 0.002) and level on the rubric (+0.071, p = 0.478).

B2 against B1: rubric +0.232 (p = 0.003), key-point coverage +0.073 (p = 0.016),
unsupported claims -0.036 (p = 0.040); `answer_faithfulness` +0.042 (p = 0.290).

## Reading

- **RQ1 is answered in the negative for this setup.** On the primary metric the adversarial
  pipeline is below the same-compute single agent (B2) by 0.133, and the interval excludes
  zero. Against the cheap retrieval baseline (B1) it is lower by 0.102, at the edge of
  significance.
- No headline metric favours `juris_full` over B2. It matches B1 on authority recall and
  key-point coverage at about nine times the cost.
- Retrieval explains most of the gain over B0; the extra roles do not add to it here.
- A third of `juris_full`'s claims rest only on weak support (0.334 against 0.09 for both
  baselines), and its citations are judged supported far less often (0.583 against 0.85 and
  0.88). Which roles cause this is the question for the ablations (PLAN 10.2).

## Limits

- One seed. Differences are tested over items; run-to-run noise is not measured.
- One model family and one size (Haiku 5.5 at `medium`). On the 5 dev items at `high`,
  `juris_full` scored above both baselines on this metric (`baselines.md`, 2026-11-27, with
  the caveat recorded there); the result may not carry to stronger settings.
- The judge and graders are the same model as the systems. The judge was checked against
  blind AI labels, not a lawyer's (`answer_metrics.md`).
- Juris-Eval's gold answers are unreviewed by a reader of law.

## Run notes

- Paid: about $10.8 by the ledger (B0 $0.20, B1 $0.63, B2 $5.17, `juris_full` $4.81),
  of which $1.56 is calls still marked reserved.
- `juris_full` stopped at its $4.70 run cap after 39 items and was resumed from the cache.
- One item (JE-060) then failed at S10 with `attempt to write a readonly database`: B2 and
  `juris_full` were writing the same SQLite cache at once. It was re-run alone and completed.
  Two paid runs should not share the cache at the same time.
- B1, B2 and `juris_full` manifests record the tree as dirty: the only changed file was
  `eval/results/results.csv`, to which B0's row had just been appended.
