# Revision after the main comparison (`juris_v2`)

Plan step 10.2a. Status on 2026-12-11: built and tested without paid calls; not yet measured.

## Why

The frozen pipeline (`juris_full`, tag `eval-freeze-2026-12-07`) scored below the single-agent
baseline B2 on the 42 test items (`main_results.md`): strict answer faithfulness 0.705 against
0.837, quality rubric 3.25 against 3.76. The ablations (`ablations.md`) showed no single role
making up the gap. This revision fixes the faults found in the stored runs. It was designed
**after** seeing test results, so it is a later version and not the frozen system: `juris_full`
and its results stay as they are, and the answer to RQ1 stays the frozen result.

## What the stored runs showed

All from the 10.1 and 10.2 runs, with no new calls.

| Finding | Number |
|---|---|
| Summary sentences only partly supported by their passages | Juris 30%, B2 15%, B1 19% |
| Answers with a "a source" placeholder left by the final check | 21 of 42 |
| Answers listing sentences as "Stated without support" | 33 of 42 |
| Answers showing record labels (C-, O-, A-) to the reader | 42 of 42 |
| Limitation lines per answer, mostly repeated boilerplate | 22.9 |
| Opening claims that fell at cross-examination | 29% (246 of 838) |
| Fallen claims that had a fully supporting citation | 62% |
| Objections conceded by counsel | 85% |
| Rubric parts, B2 against Juris: correctness / consistency / completeness | 3.60 / 2.83, 3.91 / 3.14, 3.79 / 3.10 |

In words: counsel gave up sound claims too easily, so the Judge wrote from a thinned record;
the Judge wrote once, with no second look, and often said a little more than its passage did;
the final check then patched the text instead of fixing it; and the answer carried internal
labels and pages of repeated caveats.

## What changed

Four switches in `DeliberationParams`, all off by default and off in `juris_full` and the six
ablation profiles. `configs/pipeline/juris_v2.yaml` turns all four on and is otherwise equal to
`juris_full`.

| Switch | Stage | Change |
|---|---|---|
| `narrow_concessions` | S6 | Counsel may *narrow* a claim instead of conceding it (prompt `counsel_reply_v2`). A conceded objection makes a claim fall only if it attacks the claim's support (unsupported claim, citation mismatch, overruled or doubted, wrong statute or version) or the claim has no verified citation. Otherwise the claim stays, contested, with the reply saying what it still stands for. |
| `plain_answer` | S9 | The Judge writes for a reader who has not seen the record (prompt `judge_plain`): no claim, objection or question labels, each cited sentence no wider than its passage, weak evidence marked as such. A label left in the text sends the output back once. Limitations: assumptions are not repeated, record checks are counts, unverified treatment is one line naming the judgments. |
| `judge_review` | S9 | A reviewer reads the draft with the whole passages it cites (the Judge sees only the quotes) and lists problems: a source misread, a leaning that does not follow, parts that disagree, a point missed. If there are any, the Judge writes the analysis once more. The draft stands if the review or the revision gives nothing valid. |
| `final_repair` | S10 | A sentence stays untouched when a passage it cites fully supports it. Every other cited sentence goes back to the Judge once, with the passages and the verifier's findings, to be rewritten to what the passages establish or removed. The rewrite is checked again; one that no passage supports is removed. No placeholder, no "Stated without support" line. |

Stages S0 to S5 are unchanged, so those calls come from the cache.

## Left out

- **Showing the Judge passages no counsel cited.** It would let the answer cite evidence that
  no claim was checked against, which breaks the record's rule that only verified or weak
  citations may be relied on (IDEA_final §8, invariant 3).
- **A separate rule for weak rebuttal claims.** Covered by two of the changes above: the Judge
  is told which evidence is only weak, and the final check no longer accepts partial support
  without a rewrite. Dropping the rebuttal round remains a setting (`rebuttal_rounds: 0`).
- **Removing the 28,000-character cut of counsel's evidence, and framing more issues.** Both
  change S0 to S2, so every call would be paid again. Kept for later if credit allows.

## Checks run, at no cost

- 8 new tests (7 in `backend/tests/test_revision.py`, one in `test_system.py`): each switch on
  scripted outputs, `juris_v2` end to end on the fake model, and the frozen profiles with every
  switch off. Full suite: 850 passed; the 2 that fail need the local model server and the
  database. Lint and type checks pass.
- Replay of `juris_full` on two test items (JE-002, JE-004) with paid calls refused: every call
  came from the cache, so the frozen profile sends the same prompts as at the freeze.
- `juris_v2` under the same refusal stopped at its first new call, and the ledger did not move.

## How it will be measured

1. Dev first (18 items, seed 0): `juris_full` and `juris_v2`, same model and graders as 10.1.
2. Go rule, fixed before any run: go to the test split only if `juris_v2` is above `juris_full`
   on both `answer_faithfulness` and `quality_rubric` on dev.
3. Test (42 items, seed 0), paired against `juris_full` and B2 as in `main_results.md`.

## How to read its results

The faults were found by reading test runs, so a test score of `juris_v2` is not a clean
held-out result. It shows what the pipeline scores once those faults are fixed, on items that
informed the fixes. The dev step limits this (the go decision uses the 18 dev items, of which
the analysis read only the five of the pilot), but does not remove it. Any report states both versions and says which is the frozen one.

## Results

### Dev, 18 items, seed 0 (2026-12-11)

Experiments `juris_full-dev-n18-s1-rev` and `juris_v2-dev-n18-s1-rev`; Haiku 5.5 for agents
(medium effort), the verifier and the graders (high effort), as in 10.1. Paired on the same 18
items: bootstrap 95% interval of the mean difference, sign-flip p-value
(`scripts/compare_experiments.py A B --paired`).

| Metric | `juris_full` | `juris_v2` | Difference | 95% interval | p |
|---|---|---|---|---|---|
| answer_faithfulness | 0.615 | 0.807 | +0.193 | +0.093 to +0.291 | 0.002 |
| quality_rubric (1 to 5) | 3.306 | 3.514 | +0.208 | -0.014 to +0.417 | 0.107 |
| unsupported_claim_rate | 0.074 | 0.082 | +0.007 | -0.068 to +0.079 | 0.858 |
| key_point_coverage | 0.674 | 0.669 | -0.006 | -0.049 to +0.037 | 0.949 |
| authority_recall | 0.718 | 0.750 | +0.032 | -0.120 to +0.148 | 0.752 |
| relied_faithfulness | 0.659 | 0.657 | -0.002 | -0.024 to +0.019 | 0.863 |
| cost per item at list price | $0.092 | $0.105 | +$0.014 | +$0.011 to +$0.018 | <0.001 |

Per item, `answer_faithfulness` rose on 13, fell on 1 (JE-046) and was equal on 4;
`quality_rubric` rose on 12, fell on 4 and was equal on 2.

What each switch did, per item on average:

| | `juris_full` | `juris_v2` |
|---|---|---|
| Claims that fell at cross-examination | 6.6 | 1.2 |
| Replies that narrowed a claim | n/a | 6.7 |
| Problems the reviewer listed | n/a | 4.8 (every draft was revised) |
| Sentences sent to repair at the final check | n/a | 8.7: 6.6 rewritten, 1.7 removed |
| Sentences left with "Stated without support" | 1.9 | 0 |
| Internal labels left in the answer | not counted | 0 |
| Words in the overall summary | 189 | 201 |

Reading:

- The go rule is met: `juris_v2` is above `juris_full` on both measures.
- The faithfulness gain is clear on 18 items. The quality gain is not: its interval includes
  zero. The other measures did not move, so the gain did not come from saying less
  (`key_point_coverage` is unchanged and the summary is slightly longer).
- The share of uncited or unsupported claims did not fall.
- No baseline ran on these 18 dev items, so this says nothing yet about B1 or B2.

Spent on this step: $2.74 of the $3.00 cap, of which $0.61 is held for calls that were cut off
and may not have been billed.

### Test, 42 items, seed 0 (2026-12-13)

Experiment `juris_v2-test-n42-s1-main`, at commit `508061e`, same model and graders as 10.1.
This is the post-hoc result described under "How to read its results": the faults were found on
these items. The frozen `juris_full` row is the held-out result.

| Metric | B1 | B2 | `juris_full` (frozen) | `juris_v2` |
|---|---|---|---|---|
| answer_faithfulness | 0.800 | 0.837 | 0.705 | 0.856 |
| quality_rubric (1 to 5) | 3.52 | 3.76 | 3.25 | 3.43 |
| unsupported_claim_rate | 0.055 | 0.019 | 0.104 | 0.096 |
| key_point_coverage | 0.613 | 0.687 | 0.626 | 0.635 |
| authority_recall | 0.794 | 0.861 | 0.794 | 0.813 |
| relied_faithfulness | 0.875 | 0.886 | 0.685 | 0.689 |
| cost per item at list price | $0.009 | $0.115 | $0.080 | $0.093 |

Paired differences of `juris_v2` against each other system (bootstrap 95% interval, sign-flip
p-value):

| Against | answer_faithfulness | quality_rubric |
|---|---|---|
| `juris_full` | +0.151 (+0.057 to +0.258), p = 0.005 | +0.179 (+0.036 to +0.321), p = 0.019 |
| B2 | +0.019 (-0.031 to +0.070), p = 0.482 | -0.327 (-0.494 to -0.161), p = 0.001 |
| B1 (41 items for faithfulness) | +0.053 (-0.034 to +0.136), p = 0.223 | -0.095 (-0.256 to +0.071), p = 0.293 |

Per item against `juris_full`: `answer_faithfulness` rose on 22, fell on 13, equal on 7;
`quality_rubric` rose on 22, fell on 11, equal on 9. Against B2, `quality_rubric` rose on 7 and
fell on 26.

The switches behaved as on dev: claims falling at cross-examination 6.4 to 1.1 per item, 4.7
review problems per draft (every draft revised), 8.6 sentences per item sent to repair (6.5
rewritten, 1.5 removed), no internal labels and no "Stated without support" lines left.

Reading:

- Against the frozen pipeline, both gains hold on test and both intervals exclude zero.
- On RQ1's metric `juris_v2` is level with B2 and B1: the frozen pipeline was below B2
  (p = 0.003); the revised one is not distinguishable from it. It is not shown to be better.
- On quality B2 is still ahead, clearly. So is its rate of unsupported claims (0.019 against
  0.096) and the faithfulness of the claims it relies on (0.886 against 0.689): the revision
  repaired the final answer, not the record of claims under it, which is unchanged.
- `juris_v2` costs less per item than B2 at list price and more than `juris_full`.

Spent on this step: $2.73 of the $3.50 cap, of which $0.92 is held for cut-off calls.
