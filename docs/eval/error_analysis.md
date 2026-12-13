# Error analysis (PLAN 10.5)

Written on 2026-12-13 from the stored test runs. No paid call was made.

    uv run scripts/error_analysis.py --sample eval/errors/sample.json --list

## What was looked at

B1, B2, `juris_full` and `juris_v2` on the 42 test items (B0 retrieves and cites nothing, so it
has none of these failures). Three kinds of failure, each taken from the scores of the run:

1. A gold judgment the final analysis does not rely on.
2. A gold key point the grader found missing or only partly covered.
3. A cited sentence of the final summary that the answer judge did not find fully supported.

The first is traced for every case by the script, with no judgement involved. For the other
two, a fixed random sample of 60 failures was read and put in categories by hand
(`eval/errors/sample.json`, labels in `eval/errors/categories.json`).

**The hand labels are an AI's.** They were made by Claude from the grader's stated reason and a
keyword search of each run's evidence, not by a person and not by a reader of law. The counts
show where to look; they are not measurements.

## 1. Gold judgments: where they are lost

Of the 62 gold judgments (supporting and contrary) of the 42 items:

| System | Missing from the analysis | Never retrieved | Retrieved, cited by no claim | Cited by a claim, then left out |
|---|---|---|---|---|
| B1 | 18 | 15 | 3 | 0 |
| B2 | 14 | 9 | 5 | 0 |
| `juris_full` | 18 | 5 | 8 | 5 |
| `juris_v2` | 16 | 5 | 8 | 3 |

- **The baselines lose judgments at retrieval; Juris loses them afterwards.** Juris asks more
  queries, for two sides, and fails to retrieve only 5 gold judgments where B1 misses 15 and B2
  9. But it then leaves out 13 that it had in hand: 8 that neither counsel cited and 5 that a
  counsel cited in a claim that did not reach the answer. Its better retrieval is spent.
- **Claims lost in the debate.** In `juris_full` the claims citing those 5 judgments ended as
  4 fallen at cross-examination, 2 weak and 1 unsupported. `juris_v2` keeps conceded claims
  that have a verified citation, and recovers 2 of the 5.
- B2 has the best recall with fewer retrieved than Juris, because what it retrieves it uses.

## 2. Gold key points

| System | Covered | Partly | Missing |
|---|---|---|---|
| B1 | 75 (43%) | 62 (35%) | 38 (22%) |
| B2 | 85 (49%) | 68 (39%) | 22 (13%) |
| `juris_full` | 73 (42%) | 71 (41%) | 31 (18%) |
| `juris_v2` | 79 (45%) | 63 (36%) | 33 (19%) |

Twenty missing key points were read, five per system:

| Why the point is missing | B1 | B2 | `juris_full` | `juris_v2` | Total |
|---|---|---|---|---|---|
| Its source was not retrieved | 3 | 4 | 0 | 1 | 8 |
| It is in the evidence, and the answer does not use it | 2 | 1 | 4 | 3 | 10 |
| It is not in the materials (an outcome of the gold judgment) | 0 | 0 | 1 | 1 | 2 |

The same pattern as for the judgments: the baselines mostly lack the source, Juris mostly has
it and does not use it. "In the evidence" here means that the section or the judgment's name
appears in the run's retrieved passages, which is a rough test.

## 3. Cited sentences of the final summary

| System | Supported | Partly supported | Not supported | Contradicted | Cited sentences |
|---|---|---|---|---|---|
| B1 | 154 (80%) | 38 (20%) | 1 | 0 | 193 |
| B2 | 223 (83%) | 41 (15%) | 2 | 2 | 268 |
| `juris_full` | 106 (68%) | 47 (30%) | 2 | 2 | 157 |
| `juris_v2` | 214 (85%) | 35 (14%) | 1 | 1 | 251 |

- **The failure is partial support, not invention.** Of 869 cited sentences only 11 (1.3%) were
  judged unsupported or contradicted. 161 were partly supported: the passage is the right one
  and the sentence says more than it does.
- `juris_v2` writes 60% more cited sentences than `juris_full` (251 against 157) and has fewer
  that fail (37 against 51). Its gain does not come from saying less.

Forty of the 172 failing sentences were read, ten per system:

| What is wrong with the sentence | B1 | B2 | `juris_full` | `juris_v2` | Total |
|---|---|---|---|---|---|
| A condition, exception or context of the rule is dropped | 7 | 5 | 3 | 5 | 20 |
| The passage is misdescribed (a condition on the wrong part, two things merged) | 2 | 3 | 2 | 1 | 8 |
| Part of the sentence is in no cited passage | 1 | 0 | 5 | 0 | 6 |
| The rule is made absolute ("only", "only if") | 0 | 0 | 0 | 4 | 4 |
| The source is understated, or its holding denied | 0 | 2 | 0 | 0 | 2 |

- **Dropping a condition is the common fault of every system** (20 of 40): "section 14 bars
  contracts requiring continuous supervision" for a section that bars only those the court
  cannot supervise. A summary sentence is short and the statute's sentence is long.
- **`juris_full` has a fault of its own.** In 5 of its 10, part of the sentence is in no cited
  passage: the Judge wove a remark about the record or its own leaning into a sentence that
  carries a citation ("E-003 is withdrawn for citation mismatch", "the leaning is toward
  I-2.B"). The baselines do not write about a record. `juris_v2`'s plain answer removed this
  (0 of 10).
- **`juris_v2` has a new, smaller one.** In 4 of its 10 the sentence adds "only" where the
  passage has none. These read like the repair step tightening a sentence past its source.
- In 3 of the 40 (F-16, F-21, F-51) the sentence claims less than the passage does. Counting
  those as failures is strict, and arguable.

## The plan's categories

| Category in the plan | What the runs show |
|---|---|
| Retrieval miss | The main loss for the baselines (15 and 9 of 62 gold judgments; 7 of 10 sampled key points). Rare for Juris (5 of 62). |
| Evidence retrieved and not used | The main loss for Juris: 8 of 62 gold judgments cited by no claim, 7 of 10 sampled key points. Not a category the plan foresaw. |
| Lost in the debate | 5 gold judgments in `juris_full`, 3 in `juris_v2`: cited in a claim that fell, was weak or was contested. |
| Judge over-confidence | The largest group among failing sentences: a rule stated wider or more absolutely than its passage (24 of 40 sampled). It is as common in the baselines' single agent as in the Judge. |
| Wrong precedent fit | Seen as a rule lifted out of its facts (F-08, F-23, F-36), 3 of the 40 and counted in the row above. Not a main cause. |
| Verifier error | Every failing sentence had passed its system's own final check, which removes unsupported citations and lets partly supported ones stand (`juris_v2` rewrites them once). So most are not verifier errors but a tolerance built into the check. Outright disagreement between the check and the answer judge is rare (11 of 869). |
| Framing error | Not measured. At most a few of the sampled key points (F-12, F-41) look like a question the system never framed. |

## What this says about the result

- The frozen pipeline was below B2 on faithfulness for reasons inside its last two stages (the
  Judge's sentences and the final check), which is where `juris_v2` acted and where it gained.
- It is still below B2 on quality for a reason the revision did not touch: the debate retrieves
  more and uses less. Of the 57 gold judgments `juris_full` retrieved, 13 did not reach the
  answer, 8 of them because no counsel cited them. Counsel choosing what to cite, not
  retrieval and not the Judge, is the next place to look.
- Conditions dropped in summary sentences are common to all four systems. The fix that worked
  (check each sentence against its passage and rewrite it) is not specific to a debate and
  would apply to B2 as well. This was not tried.

## Limits

- The sample is 60 failures, read once, by an AI. Counts of 10 per system cannot carry a
  comparison between systems on their own; they are read together with the full counts above.
- The reason for each failure is the grader's own, read at face value. Where the grader is
  wrong, so is the label.
- Key points and judgments are those of gold answers that no person has reviewed
  (`human_eval.md`).

## The sample

| ID | System | Item | Failure | Category | Note |
|---|---|---|---|---|---|
| F-01 | B1 | JE-040 | partly supported | condition dropped | s. 73: the knowledge condition of the second limb is left out |
| F-02 | B1 | JE-044 | partly supported | condition dropped | s. 14: 'which the court cannot supervise' is left out |
| F-03 | B1 | JE-060 | partly supported | condition dropped | s. 64VB(4): the duty is only on an agent who collects a premium for the insurer |
| F-04 | B1 | JE-055 | partly supported | passage misdescribed | s. 56: 'could not prevent' is attached to impossibility as well as unlawfulness |
| F-05 | B1 | JE-053 | partly supported | condition dropped | co-extensive liability stated without 'unless otherwise provided' |
| F-06 | B1 | JE-053 | partly supported | passage misdescribed | s. 141: 'without consent' attached to loss as well as parting |
| F-07 | B1 | JE-018 | partly supported | not in the passage | passage says where part of the cause of action arose, not where the contract is made |
| F-08 | B1 | JE-006 | partly supported | condition dropped | holding on wagering partnerships stated as a general rule |
| F-09 | B1 | JE-024 | partly supported | condition dropped | 'if not void for uncertainty' left out, and widened to any dispute |
| F-10 | B1 | JE-014 | partly supported | condition dropped | three-year limitation stated without its limit to specific performance suits |
| F-11 | B1 | JE-032 | key point missing | in the evidence, not used | repudiation and frustration appear in the evidence, not in the answer |
| F-12 | B1 | JE-058 | key point missing | not retrieved | s. 148 was not retrieved |
| F-13 | B1 | JE-020 | key point missing | not retrieved | Kuju Collieries was not retrieved |
| F-14 | B1 | JE-014 | key point missing | not retrieved | the amended s. 20 was not retrieved; the answer says so |
| F-15 | B1 | JE-006 | key point missing | in the evidence, not used | public policy passages are in the evidence, not used |
| F-16 | B2 | JE-008 | partly supported | source understated | calls a general rule one 'stated for flats'; the sentence claims less than the passage |
| F-17 | B2 | JE-012 | partly supported | condition dropped | headnote's purpose limit (proof of readiness) left out |
| F-18 | B2 | JE-022 | contradicted | source understated | says the passage does not decide a point it decides |
| F-19 | B2 | JE-032 | partly supported | condition dropped | arbitration clause widened to any clause; 'validly executed' left out |
| F-20 | B2 | JE-045 | partly supported | condition dropped | set-aside rule stated for all voidable transactions |
| F-21 | B2 | JE-006 | partly supported | passage misdescribed | s. 65: the 'contract becomes void' limb left out |
| F-22 | B2 | JE-027 | partly supported | passage misdescribed | describes as a reservation what the passage states as policy |
| F-23 | B2 | JE-010 | partly supported | condition dropped | Maula Bux quote is limited to earnest money on a sale of property |
| F-24 | B2 | JE-014 | partly supported | condition dropped | rule on delay stated for 'a suit', passage is on specific performance suits |
| F-25 | B2 | JE-002 | partly supported | passage misdescribed | two illustrations merged; 'undated' moved to the wrong one |
| F-26 | B2 | JE-050 | key point missing | in the evidence, not used | theft by stealth appears in the evidence, not in the answer |
| F-27 | B2 | JE-053 | key point missing | not retrieved | s. 20 Sale of Goods Act was not retrieved |
| F-28 | B2 | JE-039 | key point missing | not retrieved | s. 10 was not retrieved |
| F-29 | B2 | JE-020 | key point missing | not retrieved | Kuju Collieries was not retrieved |
| F-30 | B2 | JE-032 | key point missing | not retrieved | nothing on revival of the old contract in the evidence |
| F-31 | juris_full | JE-008 | partly supported | passage misdescribed | passages speak of special circumstances communicated, not an intention |
| F-32 | juris_full | JE-014 | partly supported | not in the passage | 'remedy short of refusal' and the payee are not in the passage |
| F-33 | juris_full | JE-060 | partly supported | not in the passage | 'without prohibition' is not in either passage |
| F-34 | juris_full | JE-002 | partly supported | condition dropped | s. 15: 'unlawful' left out |
| F-35 | juris_full | JE-054 | partly supported | not in the passage | passage says nothing on the mistake proviso; the sentence mixes in the leaning |
| F-36 | juris_full | JE-012 | partly supported | condition dropped | a deadline of that agreement stated as a general requirement |
| F-37 | juris_full | JE-032 | partly supported | passage misdescribed | E-003 is on substitution and rescission, not express removal of arbitration |
| F-38 | juris_full | JE-012 | partly supported | not in the passage | 'delay counts only if it caused hardship' is in no passage |
| F-39 | juris_full | JE-039 | partly supported | not in the passage | the signature-clause point is addressed by no passage |
| F-40 | juris_full | JE-058 | partly supported | condition dropped | Madras view's 'absent express agreement' left out; survival not addressed |
| F-41 | juris_full | JE-044 | key point missing | in the evidence, not used | supervision is mentioned in the evidence; s. 14 itself was not retrieved or raised |
| F-42 | juris_full | JE-057 | key point missing | in the evidence, not used | personal covenants discussed; s. 40 and vicinage not used |
| F-43 | juris_full | JE-033 | key point missing | in the evidence, not used | writing appears in the evidence; the point is not made |
| F-44 | juris_full | JE-002 | key point missing | in the evidence, not used | arbitrability is in the evidence; the answer leaves it undecided |
| F-45 | juris_full | JE-048 | key point missing | not in the materials | the rejected cost items are an outcome of the gold judgment, barely in the evidence |
| F-46 | juris_v2 | JE-004 | partly supported | made absolute | 'only' added: s. 33(1) and 33(2)(a) also give restoration |
| F-47 | juris_v2 | JE-047 | partly supported | condition dropped | s. 70 compensation stated without its three conditions |
| F-48 | juris_v2 | JE-034 | partly supported | made absolute | 'only on discharge' is not in the passage |
| F-49 | juris_v2 | JE-038 | partly supported | made absolute | 'holds only' leaves out what else the passage holds |
| F-50 | juris_v2 | JE-032 | partly supported | made absolute | 'only if' limit and instalment defaults are not in the passages |
| F-51 | juris_v2 | JE-025 | partly supported | passage misdescribed | s. 65: narrows the 'agreement discovered to be void' limb |
| F-52 | juris_v2 | JE-002 | partly supported | condition dropped | s. 15: the intention condition left out |
| F-53 | juris_v2 | JE-054 | partly supported | condition dropped | s. 26: the fraud or mutual mistake threshold left out |
| F-54 | juris_v2 | JE-059 | partly supported | condition dropped | proviso protects a transferee for consideration without notice |
| F-55 | juris_v2 | JE-054 | partly supported | condition dropped | s. 92 applies only between the parties to the instrument |
| F-56 | juris_v2 | JE-055 | key point missing | in the evidence, not used | Naihati Jute Mills is in the evidence, cited by no claim |
| F-57 | juris_v2 | JE-018 | key point missing | not retrieved | the dissent was not retrieved |
| F-58 | juris_v2 | JE-039 | key point missing | in the evidence, not used | s. 10 is in the evidence, not used |
| F-59 | juris_v2 | JE-020 | key point missing | in the evidence, not used | s. 65 is mentioned in the evidence, not used |
| F-60 | juris_v2 | JE-048 | key point missing | not in the materials | the rejected cost items are an outcome of the gold judgment, barely in the evidence |
