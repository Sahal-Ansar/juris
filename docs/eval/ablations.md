# Ablations (PLAN 10.2)

Run on 2026-12-07. Each profile is `juris_full` with one role switched off, on the frozen
version of `main_results.md` (tag `eval-freeze-2026-12-07`, Claude Haiku 5.5, agents at
`medium`, verifier, judge and graders at `high`, seed 0).

## Setup

- **Items:** 21, every second test item by ID (`run_experiment.py --split test --every 2`).
  The six profiles on all 42 did not fit the credit, so the fallback fixed before the runs
  applies. `juris_full` and B2 are compared on the same 21 items from the main run.
- **Profiles**, in the order run: `no_opponent` (one counsel per issue; the rebuttal is off
  too, as there is nobody to rebut), `no_precedent_analyst`, `no_cross_exam`, `no_jury`,
  `no_verifier_gates` (S4 and S7 off; the final check S10 stays), `no_rebuttal`.
- All 126 runs completed. Experiments: `<profile>-test-n21-s1-abl` under `eval/results/`.
- The pipeline code and configs are unchanged since the tag; only the runner gained `--every`.

## Means on the 21 items

| | answer_faithfulness (RQ1) | citation_faithfulness | unsupported claims | authority recall | key points | rubric | weak-only claims | $ / case |
|---|---|---|---|---|---|---|---|---|
| B2 | 0.817 | n/c | 0.014 | 0.905 | 0.694 | 3.83 | n/c | 0.116 |
| juris_full | 0.741 | 0.607 | 0.116 | 0.786 | 0.581 | 3.10 | 0.318 | 0.075 |
| no_opponent | 0.647 | 0.736 | 0.132 | 0.643 | 0.477 | 2.93 | 0.212 | 0.037 |
| no_precedent_analyst | 0.750 | 0.578 | 0.072 | 0.786 | 0.571 | 3.07 | 0.336 | 0.065 |
| no_cross_exam | 0.679 | 0.607 | 0.114 | 0.810 | 0.647 | 3.40 | 0.318 | 0.070 |
| no_jury | 0.687 | 0.607 | 0.097 | 0.802 | 0.634 | 3.36 | 0.318 | 0.069 |
| no_verifier_gates | 0.599 | 0.576 | 0.093 | 0.802 | 0.601 | 3.30 | 0.332 | 0.077 |
| no_rebuttal | 0.783 | 0.735 | 0.086 | 0.762 | 0.574 | 3.14 | 0.214 | 0.056 |

n/c: not computed on this subset.

## Deltas against `juris_full`

Ablation minus `juris_full` on the same 21 items: mean difference, 95% bootstrap interval,
sign-flip p-value. A positive delta on a quality metric means Juris does better **without**
the role.

| Profile | answer_faithfulness | citation_faithfulness | authority recall | key points | rubric | cost |
|---|---|---|---|---|---|---|
| no_opponent | -0.094 (-0.268 to +0.072), p 0.33 | **+0.130** (+0.072 to +0.183), p <0.001 | -0.143 (-0.286 to -0.024), p 0.12 | -0.104 (-0.199 to -0.008), p 0.06 | -0.167 (-0.440 to +0.107), p 0.28 | -50% |
| no_precedent_analyst | +0.009 (-0.102 to +0.117), p 0.89 | -0.029 (-0.060 to -0.001), p 0.07 | 0.000 | -0.009 (-0.085 to +0.073), p 0.82 | -0.024 (-0.226 to +0.155), p 0.92 | -13% |
| no_cross_exam | -0.063 (-0.192 to +0.063), p 0.35 | 0.000 | +0.024, p 1.00 | **+0.067** (+0.019 to +0.119), p 0.02 | **+0.310** (+0.107 to +0.500), p 0.01 | -6% |
| no_jury | -0.055 (-0.171 to +0.063), p 0.41 | 0.000 | +0.016, p 1.00 | +0.054 (-0.007 to +0.118), p 0.13 | **+0.262** (+0.048 to +0.452), p 0.03 | -8% |
| no_verifier_gates | -0.142 (-0.313 to +0.029), p 0.15 | -0.031 (-0.063 to +0.003), p 0.08 | +0.016, p 1.00 | +0.020 (-0.050 to +0.088), p 0.60 | +0.202 (+0.012 to +0.417), p 0.08 | +3% |
| no_rebuttal | +0.042 (-0.087 to +0.169), p 0.57 | **+0.128** (+0.094 to +0.164), p <0.001 | -0.024, p 1.00 | -0.006 (-0.085 to +0.071), p 0.89 | +0.048 (-0.131 to +0.226), p 0.71 | -25% |

Weak-only claim rate: -0.106 without the opponent and -0.104 without the rebuttal (both
p <= 0.001); unchanged elsewhere.

## Deltas against B2

Profile minus B2 on the same 21 items.

| Profile | answer_faithfulness | unsupported claims | authority recall | key points | rubric |
|---|---|---|---|---|---|
| juris_full | -0.076 | +0.102 | -0.119 | -0.113 | -0.74 |
| no_opponent | -0.170 (-0.337 to -0.009), p 0.06 | +0.118, p 0.002 | -0.262, p 0.02 | -0.217, p 0.001 | -0.91, p <0.001 |
| no_precedent_analyst | -0.067 (-0.151 to +0.021), p 0.15 | +0.058, p 0.007 | -0.119, p 0.19 | -0.123, p 0.02 | -0.76, p <0.001 |
| no_cross_exam | -0.139 (-0.249 to -0.028), p 0.03 | +0.100, p 0.001 | -0.095, p 0.37 | -0.047, p 0.29 | -0.43, p 0.01 |
| no_jury | -0.131 (-0.272 to +0.008), p 0.09 | +0.083, p <0.001 | -0.103, p 0.25 | -0.060, p 0.24 | -0.48, p 0.002 |
| no_verifier_gates | -0.218 (-0.386 to -0.053), p 0.03 | +0.079, p 0.002 | -0.103, p 0.25 | -0.093, p 0.03 | -0.54, p <0.001 |
| no_rebuttal | -0.034 (-0.168 to +0.081), p 0.62 | +0.072, p 0.002 | -0.143, p 0.09 | -0.120, p 0.009 | -0.69, p <0.001 |

The `juris_full` row is the difference of the two means on these 21 items; on all 42 it is
-0.133 (p = 0.003) for `answer_faithfulness` (`main_results.md`). No profile reaches B2 on
any of these metrics.

## Each role, plainly (RQ3)

- **Opponent (second counsel): contributes coverage.** Without it, authority recall and
  key-point coverage fall (-0.143 and -0.104; the intervals exclude zero, the p-values are
  0.12 and 0.06), at half the cost. This is the one role whose removal makes the answer
  visibly poorer.
- **Verifier gates (S4, S7): probably help faithfulness, not shown.** Removing them gives the
  largest drop on RQ1's metric (-0.142), but the interval includes zero (p = 0.15).
- **Precedent Analyst: no measurable effect** on any headline metric, for 13% of the cost.
- **Cross-examination: hurts.** Without it the rubric rises by 0.31 (p = 0.01) and key-point
  coverage by 0.067 (p = 0.02); nothing gets worse beyond noise.
- **Jury: hurts the rubric** (+0.26 without it, p = 0.03); no other measurable effect.
- **Rebuttal round: hurts citation quality.** Without it citation faithfulness rises by 0.128
  and weak-only claims fall by 0.104 (both p < 0.001), `answer_faithfulness` is not worse
  (+0.042, p = 0.57), and the run costs a quarter less. The claims and citations added in
  rebuttal are the weakest in the record.
- **No role is shown to carry a benefit on RQ1's metric.** No ablation differs from
  `juris_full` on `answer_faithfulness` beyond noise at n = 21.

## Limits

- 21 items and one seed: only large effects are detectable, and the intervals are wide.
- Six profiles and several metrics are tested without a correction for multiple comparisons.
  The effects with p near 0.01 to 0.03 (cross-examination, jury) should be read as
  indications; the two with p < 0.001 (rebuttal, opponent on citation faithfulness) are
  robust to a correction.
- Removing a role also removes its text from what the Judge reads, so a shorter record may
  explain part of the rubric gains.
- The limits of `main_results.md` apply (one model, AI judge and graders, unreviewed gold).

## Run notes

- Paid: $7.84 by the ledger for the six profiles (`no_opponent` $0.62,
  `no_precedent_analyst` $1.46, `no_cross_exam` $2.06, `no_jury` $1.61,
  `no_verifier_gates` $1.40, `no_rebuttal` $0.70), run one at a time. Part of it is calls
  the ledger keeps at their worst case after a retry or a cancel.
- Stages shared with an earlier profile were served from the cache.
