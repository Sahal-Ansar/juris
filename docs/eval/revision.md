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

Not yet run.
