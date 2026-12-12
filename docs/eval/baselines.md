# Baselines

PLAN 6.2-6.4, IDEA_final §5. Results tables come in PLAN 6.5 (`docs/eval/baselines_dev.md`).

## Which model

Every config uses the settings default model for its role (`.env`). An Anthropic key is available
since 2026-11-25 (D-066), and the runs named `*-opus55` use `claude-opus-5-5`. The earlier runs
use a local model served by Ollama (D-041):

- `juris-qwen2.5-7b`: Qwen 2.5 7B Instruct (Q4, ~4.7 GB) with a 16k-token context, on the RTX
  4070 laptop GPU. Set up with `scripts/ollama_setup.ps1`; `.env.example` has the four lines
  that point the `openai` provider at Ollama's OpenAI-compatible endpoint.
- To use Claude later: delete those lines and set `ANTHROPIC_API_KEY`. The default model is
  then `claude-opus-5-5` again; no code changes.

A 7B local model is far weaker than the intended model. Results with it test the pipeline
and give a floor, not the comparison the research questions need (IDEA_final §4).

## B0: LLM only (PLAN 6.2)

`backend/juris/baselines/b0.py`, prompt `backend/juris/prompts/baseline_b0.md`,
profile `configs/pipeline/b0.yaml`, tests `backend/tests/test_b0.py`.

- One structured call (`B0Answer`): facts, assumptions, 1-4 issues with positions A and B,
  leaning and confidence, numbered authorities in free text (case name + reporter citation,
  or Act + section), an overall summary and limitations. No retrieval.
- Post-processor (`backend/juris/baselines/authorities.py`): each authority is looked up in
  the corpus. Judgments by citation (4.5's normaliser, aliases and citation graph), else by a
  close title match (trigram score at least 0.75). Sections by `parse_provision`. Status:
  `corpus`, `outside_corpus` (a real judgment known from the citation graph but outside the
  slice), `mismatch` (the citation names a corpus judgment with different parties),
  `unverified` (found nowhere) or `unknown_act` (a statute outside the three Acts).
- The `CaseAnalysis` names only authorities found in the corpus (judgments by document ID;
  sections as sources whose pinpoint is the section ID, which `authority_recall.sections`
  counts). The others are listed in its limitations.
- Recorded with the scores (`system` metric): `b0.authorities_cited`, `b0.judgments_cited`,
  `b0.judgments_in_corpus`, `b0.judgments_outside_corpus`, `b0.judgments_mismatched`,
  `b0.judgments_unverified`, `b0.statutes_cited`, `b0.statutes_unverified`, and
  **`b0.unverified_judgment_rate`** = (mismatched + unverified) / judgments cited: the
  hallucinated-authority rate. It is an upper bound, since a real judgment outside the slice
  and never cited by a corpus judgment also counts as unverified.
- B0 registers no evidence, so citation validity and faithfulness do not apply (`None`).

Run: `uv run scripts/run_experiment.py --config b0 --split dev`.

### First run (local model, Juris-Eval dev, 2026-10-02)

Experiment `b0-dev-nall-s1`: 18 dev items, seed 0, `juris-qwen2.5-7b`, no grader. All 18
runs completed and every output validated as a `CaseAnalysis`.

| Value | Mean | 95% CI | n |
|---|---|---|---|
| authorities cited per answer | 1.83 | 1.28-2.33 | 18 |
| judgments cited per answer | 0.50 | 0.28-0.72 | 18 |
| statutes cited per answer | 1.33 | 0.89-1.83 | 18 |
| **unverified-judgment rate** (hallucinated, upper bound) | **0.889** | 0.667-1.000 | 9 |
| authority recall (gold judgments) | 0.000 | 0.000-0.000 | 18 |
| section recall | 0.028 | 0.000-0.083 | 18 |
| unsupported-claim rate | 1.000 | | 18 |
| tokens per case | 1,559 | 1,426-1,670 | 18 |

- The 7B model names few cases: 9 of 18 answers cite one judgment, the others none. 8 of
  those 9 judgments were found nowhere (e.g. "Bharat Steel Ltd. v. N. K. Ghosh", with no
  citation); one resolved to the corpus. The rate rests on only 9 judgments.
- It never named a gold authority, and its sections were often off-point (s. 56 for an
  undue-influence question).
- The unsupported-claim rate is 1 by construction: B0 cites no evidence.
- Wall-clock per case (mean 488 s, very uneven) reflects a shared laptop GPU, not B0.
- Graders were off (no approved grader model), so key-point coverage and the rubric are empty.
- Re-run on Claude: see "Claude Opus 5.5" below.

## B1: single-agent RAG (PLAN 6.3)

`backend/juris/baselines/b1.py`, prompts `backend/juris/prompts/baseline_b1_queries.md`,
`baseline_b1.md` and `baseline_b1_repair.md`, profile `configs/pipeline/b1.yaml`, tests
`backend/tests/test_b1.py`.

Question -> hybrid retrieval -> one LLM call -> cited answer, with the same retriever, model,
citation format and Citation Verifier as every config (IDEA_final §5).

- **Queries (S0).** `queries: llm`: one structured call writes 3 to `max_queries` short
  issue-style queries (the legal questions, doctrines and statute sections, no party names;
  D-037 found these retrieve better than the pasted fact pattern). `queries: question`: the
  question alone, no call. Recorded as `query_issued` events.
- **Retrieval (S1).** `RetrievalService.search(queries, k=evidence_k, rerank=rerank)`. The
  hits are shown to the model as `[E-001] <header>` + text, in hit order, and registered
  through `EvidenceRegistry` in that order, so the model's IDs are the registry's. The
  encoders run on the CPU (`RetrievalService.local(device="cpu")`), because the local LLM
  holds the 8 GB GPU; a few queries per case do not need it.
- **Answer (S9).** One structured call (`B1Answer`, `max_tokens` 6000): facts, assumptions,
  1-4 issues with positions A and B, each position's claims (one legal proposition each) with
  citations (an evidence ID and a verbatim quote of at most 40 words), a leaning and
  confidence per issue, an overall summary citing `[E-###]` inline, and limitations. Every claim
  must cite at least one evidence item (prompt v2); a point with no support goes to the issue's
  unresolved questions or the limitations. The schema requires a citation per claim; if the
  output is still invalid after the gateway's retry, claims with none are dropped
  (`b1.uncited_claims_dropped`).
- **Record.** `issue_framed`, `evidence_registered`, `claim_created` (`C-001` ...,
  `author_agent` b1) and one `argument_created` per claim, whose citations carry a pinpoint
  derived from the chunk (`s. 74`, `para 12`, `paras 3-5`, `p. 7`). A citation to an ID that
  was not presented is recorded and fails the verifier's existence check; one whose ID or
  quote cannot be a `Citation` at all (a malformed ID, an empty quote) is dropped and counted.
- **Verification (S10).** `CitationVerifier` with `LLMEntailmentJudge` (the VERIFIER role,
  one pair per call). The `CaseAnalysis` lists as key evidence only the verified and weak
  citations of each position (§8 invariant 3); its limitations say, per issue, how many
  citations failed verification. The overall summary is left as written.
- **Repair** (`repair_quotes`, on in `b1.yaml`). One call lists each citation
  whose quote is not in its chunk and asks for a corrected verbatim quote, or null to drop it
  (IDEA_final §8: one repair attempt). A quote that is still wrong stays in and the verifier
  marks it invalid.

Config knobs (`baseline:` in the profile, `BaselineParams` in `config.py`): `queries`
(`llm` or `question`), `max_queries` (5), `evidence_k` (20), `rerank` (false, D-037),
`repair_quotes` (true in the profile; the schema default is false).

Recorded with the scores (`system` metric): `b1.queries`, `b1.evidence`, `b1.claims`,
`b1.citations`, `b1.invalid_citations`, `b1.share_verified`, `b1.share_weak`,
`b1.share_unsupported`, `b1.share_invalid` (shares of all citations),
`b1.malformed_citations_dropped`, `b1.uncited_claims_dropped`, `b1.ids_normalised` (IDs like `E-3` or `[E-003]` put in the `E-003` form), and with repair on `b1.citation_failures_before_repair`,
`b1.citation_failures_after_repair`, `b1.citations_dropped_by_repair`. The per-citation
outcomes and the queries are in the run's `scores.json` details.

Run: `uv run scripts/run_experiment.py --config b1 --split dev`.

### Dev runs (local model, Juris-Eval dev)

18 dev items, seed 0, `juris-qwen2.5-7b`, no grader. Every run completed and validated.

| Metric | v1 `b1-dev-nall-s1` | v2 `b1-v2-dev-nall-s1` | n (v2) |
|---|---|---|---|
| **citation validity** (bar: ≥ 0.95) | 0.120 (0.016-0.208) | **0.291** (0.152-0.433) | 10 |
| citation faithfulness | 0.042 | 0.140 (0.067-0.213) | 10 |
| unsupported-claim rate | 0.989 | 0.893 (0.820-0.960) | 18 |
| authority recall | 0.361 | 0.278 (0.111-0.463) | 18 |
| tokens per case | 12,568 | 20,454 | 18 |

- **v1** (answer prompt v1, no repair): 14 of 18 answers cited nothing, because the prompt
  allowed claims without citations. v2 makes every claim cite, as the spec requires (IDEA_final
  §6.1, §10), and turns on the one quote-repair call (§8). Both changes were made on dev.
- **v2, pooled:** 131 citations in 10 answers. Every evidence ID was one the model was shown.
  Only 34 quotes are exact substrings of their chunk. The verifier rated those 34 as
  15 verified, 6 weak and 13 unsupported.
- **The 97 failing quotes:** 39 are invented (under 40% of the quote appears in the chunk) and 30
  are partial. 16 are near-verbatim, 8 are real text from another evidence item, and 4 differ
  only in case. Repair fixed 6 of 103.
- **Empty answers:** 8 of 18 answers have no claims. In 6, every claim the model wrote lacked a
  citation and was dropped (62 claims in all). In 2, the model wrote no claims at all.
- **Reading:** the 7B model paraphrases instead of copying. That is a limit of the model,
  not of the pipeline. The bar is not met, and 6.3 stays open until it is re-measured with the
  intended model (D-044). The citation format is unchanged, so every config is measured the same
  way.

## B2: compute-matched single agent (PLAN 6.4)

`backend/juris/baselines/b2.py` (`B2System`, a subclass of `B1System`), prompts
`backend/juris/prompts/baseline_b2_critique.md` and `baseline_b2_revise.md`, profile
`configs/pipeline/b2.yaml`, tests `backend/tests/test_b2.py`. Decision: D-045.

B2 answers IDEA_final R1: it gets roughly Juris's token budget with one agent, so a Juris gain
over B2 is not just "more tokens". It is B1 with a longer S9:

- **Draft.** B1's answer, with the same queries, evidence and prompt.
- **Critique.** One call lists the draft's problems: unsupported claims, missing arguments,
  unframed issues, unjustified leanings. The quote errors are found in code with the verifier's
  exact-quote rule and handed to it, as Juris's agents get them from the Case Record.
- **Second search** (first round only). The first critique also writes up to
  `follow_up_queries` searches. Their results add up to `follow_up_k` new chunks, numbered after
  the first search's (`E-021` ...). The new queries are recorded as `query_issued` at S1.
- **Revise.** One call rewrites the whole answer from the draft, the critique and the evidence.
  If the output never validates, the last valid answer stands (`b2.revise_failures`).
- **Rounds.** Critique and revise repeat up to `max_rounds`. A round starts only while the
  estimated generation spend is under `target_tokens`. The spend counts prompt plus output
  characters / 4 over every BASELINE call. It is an estimate, not the gateway's usage, because a
  cache hit reports zero tokens and would make a cached re-run take more rounds. A critique with
  no problems (and no new evidence) ends the rounds.
- **Context.** Critique and revise see at most `revise_evidence_k` (12) chunks: the cited ones,
  then the new ones, then the rest by rank. With the draft in the prompt, all 28 would not fit
  the local model's 16k window.
- After the rounds, B1's quote repair, record, verifier and analysis run unchanged. Values are
  named `b2.*`: B1's set plus `b2.critiques`, `b2.revisions`, `b2.revise_failures`,
  `b2.follow_up_queries`, `b2.follow_up_evidence` and `b2.tokens_estimate`. The critiques and
  follow-up queries are in the run's details.

The budget (`target_tokens` 170,000, `max_rounds` 8) is a first estimate of `juris_full`, at
about 185k tokens per case:

| Stage | Estimate |
|---|---|
| Framer and researcher | 5k |
| Two counsel | 30k |
| Precedent analyst | 20k |
| Verifier gates | 30k |
| Rebuttal | 30k |
| Cross-examination and replies | 25k |
| Three jurors | 30k |
| Judge | 15k |

PLAN 7.12 measures `juris_full` and resets the budget to within ±20% of it.

Run: `uv run scripts/run_experiment.py --config b2 --split dev`.

### Dev run (local model, Juris-Eval dev, 2026-10-19)

Experiment `b2-dev-nall-s1`: 18 dev items, seed 0, `juris-qwen2.5-7b`, no grader. All 18 runs
completed, and none needed a revise fallback. Token usage, with B1's next to it:

| Metric | B1 (`b1-v2-dev-nall-s1`) | B2 (`b2-dev-nall-s1`) |
|---|---|---|
| **tokens per case** | **20,454** (17,661-23,067) | **158,971** (146,761-172,015) |
| tokens per case, range | | 123,902-206,986 |
| wall-clock per case | 193 s | 890 s |
| citation validity (bar ≥ 0.95) | 0.291 (0.152-0.433), n 10 | 0.263 (0.141-0.386), n 18 |
| citation faithfulness | 0.140 (0.067-0.213) | 0.148 (0.054-0.252) |
| unsupported-claim rate | 0.893 (0.820-0.960) | 0.866 (0.744-0.956) |
| authority recall | 0.278 (0.111-0.463) | 0.185 (0.056-0.343) |
| answers with no claims | 8 of 18 | 0 of 18 |
| claims / citations (pooled) | 126 / 131 | 84 / 90 |
| exact quotes (pooled) | 34 (26%) | 25 (28%) |

- **Budget.** B2 spends 7.8 times B1's tokens per case: 0.86 of the 185k estimate for
  `juris_full`, so within ±20% of it. Every case ran all 8 rounds: the critique never returned an
  empty problem list, and the estimate stayed under `target_tokens`. The estimate (149k per case
  on average) undercounts the measured total: it leaves out the verifier calls and the gateway's
  retries.
- **Quality on the 7B.** The extra compute bought no clear gain. Validity, faithfulness and the
  unsupported-claim rate are within each other's CIs. Revision removed the empty answers (B1's 8
  became 0), but it also cut the claims. Authority recall fell: revised answers cite fewer gold
  judgments.
- **Failing quotes** (65 of 90): 28 invented, 21 partial, 9 near-verbatim, 5 with the wrong ID,
  2 differing only in case. Repair fixed 8 of 73. Each critique was given the quote errors the answer still had,
  but the revisions still did not copy the text verbatim.
- **Near misses are often the corpus's noise.** In the smoke run, 4 of 7 quotes were the passage
  "cleaned up": an OCR typo in the chunk (`influene`), an em dash, `"` written as `'`. The
  exact-quote rule counts these as invalid. This is worth a look before the re-measure in 6.3
  and 6.5, but it does not change the rule (D-038).
- The 2-item smoke run (`b2-smoke-n2`) is not in `results.csv`: the machine slept during it,
  so its wall-clock is meaningless.

## Claude Opus 5.5 (2026-11-25)

18 dev items, seed 0, effort `high`, no grader. Prompts and profiles are unchanged.

| Metric | B0 `b0-dev-nall-s1-opus55` | B1 `b1-dev-nall-s1-opus55` | B2, 1 item only |
|---|---|---|---|
| **citation validity** (bar ≥ 0.95) | n/a | **1.000** (1.000-1.000) | 1.000 |
| citation faithfulness (strict / lenient) | n/a | 0.830 (0.785-0.876) / 0.987 | 0.905 / - |
| unsupported-claim rate | 1.000 (by construction) | 0.128 (0.100-0.157) | 0.200 |
| authority recall | 0.806 (0.611-0.972) | 0.787 (0.639-0.917) | 0.667 |
| section recall | 0.926 (0.843-1.000) | 0.269 (0.083-0.481) | - |
| unverified-judgment rate | 0.133 (0.065-0.208) | - | - |
| tokens per case | 7,181 | 65,386 | 343,598 |
| $ per case (list price) | 0.108 | 0.464 | 2.72 |

- **B1 meets the 6.3 bar.** Every one of its 442 citations is registered evidence with an exact
  quote; 2 failed before the one repair call and none after. 18/18 completed, 0 empty answers.
- **B0 names real cases.** 13% of its judgments are unverified (7B: 89%), an upper bound.
- **Recall does not separate B0 from B1.** The paired difference is -0.019 (-0.250 to +0.231,
  p 0.95): the gold judgments are leading cases, and Opus appears to know most of them. B1's gain is that its
  statements are checkable (unsupported 0.128 against 1.000), not that it finds more. B1's section
  recall is lower because its 20 chunks rarely include the section text.
- **B2 was priced, not re-run.** One item (JE-001) used 343,598 tokens and $2.72: 270,844 in the
  draft, critiques and revisions, 72,754 in the verifier. The full 18 items would cost about $49.
- **B2 is not compute-matched on this model.** `juris_full` spends 715,773 tokens per case (5 dev
  items, `juris_smoke.md`) and 717,313 on JE-001, so B2 is at 0.48 of it, outside the ±20% PLAN 6.4
  asks (572,600-858,900). Two causes:
  - The estimate (characters / 4) does not see thinking or the verifier: B2's 170,525 estimated
    tokens were 270,844 measured ones, 1.59 times as many.
  - **Its critique ran out of problems.** The sixth critique on JE-001 returned an empty list, so
    the rounds ended there. (The estimate passed 170k in that same call, so the budget would have
    ended them too.) On the 7B the critique never came back empty.
- **Raising the limits does not match it.** From that item, matching would take `target_tokens`
  about 405,000 and 14 rounds (now 170,000 and 8). `b2-raised-dev-n5-s1-opus55` is `b2.yaml` with
  those two values on the 5 `juris_full` items (JE-001 replayed from the cache):

  | Item | B2 tokens | juris_full | ratio | problems per critique |
  |---|---|---|---|---|
  | JE-001 | 343,598 | 717,313 | 0.48 | 7 3 2 2 3 **0** |
  | JE-003 | 406,162 | 842,599 | 0.48 | 10 4 4 3 2 2 **0** |
  | JE-005 | 528,246 | 479,420 | 1.10 | 8 8 4 7 3 5 4 **0** |
  | JE-007 | 263,817 | 713,787 | 0.37 | 7 5 6 **0** |
  | JE-009 | 780,746 | 825,747 | 0.95 | 7 6 5 4 3 2 1 3 5 4 7 3 (budget) |
  | **mean** | **464,514** | **715,773** | **0.65** | |

  - Four of five ended on an empty critique; only JE-009 reached the budget. A larger budget would
    change only JE-009, which alone would have to grow to about 1.32M tokens to bring the mean
    into the ±20% band.
  - In dollars B2 is closer: $3.86 against $4.51 a case (0.86), because it writes more output.
    PLAN 6.4 measures tokens.
  - The estimate is 1.59 to 1.74 times too low on every item (thinking).
  - Quality on these 5: citation validity 1.000, strict faithfulness 0.919 (B1 0.868), lenient 0.995
    (B1 0.993), unsupported claims 0.111 (B1 0.115), authority recall 0.733 and section recall 0.167
    (both as B1). Five items; not a test.
  - `b2.yaml` is unchanged (D-068): how B2 should spend the rest is a design choice. PLAN 6.4 names
    self-consistency over N drafts.

## Claude Haiku 5.5 pilot (2026-11-25)

The 5 dev items of the Opus runs (JE-001, 003, 005, 007, 009), seed 0, effort `high`, committed
profiles, no grader; the verifier is Haiku too. Experiments `{b0,b1,b2,juris_full}-dev-n5-s1-haiku55`.

| | B0 Haiku / Opus | B1 Haiku / Opus | B2 Haiku / Opus | juris_full Haiku / Opus |
|---|---|---|---|---|
| citation validity | n/a | 1.000 / 1.000 | (invalid) / 1.000 | 1.000 / 1.000 |
| faithfulness, strict | n/a | 0.909 / 0.868 | (invalid) / 0.919 | 0.528 / 0.490 |
| faithfulness, lenient | n/a | 1.000 / 0.993 | (invalid) / 0.995 | 0.946 / 0.980 |
| unsupported-claim rate | 1.000 / 1.000 | 0.152 / 0.115 | (invalid) / 0.111 | 0.354 / 0.289 |
| authority recall | 0.400 / 0.800 | 0.800 / 0.733 | (invalid) / 0.733 | 0.667 / 0.933 |
| section recall | 0.733 / 0.833 | 0.167 / 0.167 | (invalid) / 0.167 | 0.633 / 0.800 |
| tokens per case | 11,259 / 6,914 | 64,755 / 70,379 | 178,861 / 464,514 | 669,745 / 715,773 |
| $ per case (list price) | 0.005 / 0.10 | 0.017 / 0.50 | 0.053 / 3.86 | 0.143 / 4.51 |

- **B2 on Haiku is not a valid run.** In all 5 runs the rounds ended when a revision was cut off at
  the output ceiling (22,000 tokens: 6,000 for the answer, 16,000 for thinking) and so was its
  repair. Three runs kept their first draft; JE-007 and JE-009 kept their one good revision. The
  Opus B2 column is the raised-limit run. The Judge hit its ceiling (20,000) in 2 of 5 juris_full
  runs (JE-003, JE-007), so their analyses come from a repair call; JE-009's broke the Judge's
  record rules and was repaired for that. One B1 draft was cut off and repaired. The thinking
  allowance is now 48,000; these runs were made before it.
- **Faithfulness is judged by Haiku here and by Opus there**, so those rows are not comparable
  across models. Haiku agrees with 0.94 of the verifier pairs at effort high and 0.84 at medium,
  Opus with 0.98 (`verifier.md`).
- **Haiku without retrieval knows fewer of the cases** (authority recall 0.400 against 0.800), so
  recall can show a retrieval gain on it: B1 0.800 against B0 0.400. Five items; a signal.
- **Cost is about twice the estimate** for B0 and B1 and 1.3 times for juris_full (which came to
  $0.152 a case paid, retries included): Haiku writes more tokens than Opus.

### The same at effort `medium` (2026-11-25)

Same items, seed and profiles, with the 48,000 thinking allowance. The verifier runs at medium too.
Experiments `{b0,b1,b2,juris_full}-dev-n5-s1-haiku55-medium`. Medium / high:

| | B0 | B1 | B2 | juris_full |
|---|---|---|---|---|
| citation validity | n/a | 1.000 / 1.000 | 1.000 / (invalid) | 1.000 / 1.000 |
| faithfulness, strict | n/a | 0.726 / 0.909 | 0.810 / (invalid) | 0.612 / 0.528 |
| faithfulness, lenient | n/a | 0.983 / 1.000 | 0.981 / (invalid) | 0.959 / 0.946 |
| unsupported-claim rate | 1.000 / 1.000 | 0.296 / 0.152 | 0.137 / (invalid) | 0.118 / 0.354 |
| authority recall | 0.467 / 0.400 | 0.800 / 0.800 | 0.867 / (invalid) | 0.733 / 0.667 |
| section recall | 0.633 / 0.733 | 0.300 / 0.167 | 0.300 / (invalid) | 0.533 / 0.633 |
| verifier pairs, 5 items | n/a | 57 / 70 | 146 / 79 | 192 / 239 |
| tokens per case | 7,095 / 11,259 | 42,032 / 64,755 | 380,387 / 178,861 | 481,649 / 669,745 |
| $ per case (list price) | 0.003 / 0.005 | 0.008 / 0.017 | 0.086 / 0.053 | 0.080 / 0.143 |

- **All 20 runs completed and no reply was cut off** (longest 15,849 tokens; every ceiling is
  above 48,000). No reply needed a schema repair. The Judge's 3 repairs and the counsel's 5 were for
  breaking record rules.
- **B2 is a valid run here**: 7 or 8 revisions in every run, none lost. It costs $0.086 a case
  against juris_full's $0.080, and 0.79 of its tokens, so `b2.yaml`'s budget matches in dollars.
- **Medium's faithfulness figures come from the medium verifier**: see the re-judging below. The
  answers were written at medium and so were the verdicts on them (the verifier wrote 115 tokens a
  pair against 263).
- Juris against B2 at medium: unsupported 0.118 / 0.137, authority recall 0.733 / 0.867, section
  recall 0.533 / 0.300, strict faithfulness 0.612 / 0.810 (not like for like: Juris's pairs pool both
  counsels' arguments). Five items; a signal, not a test.
- Paid: $0.99 ($0.86 settled, $0.14 reserved for 5 calls that failed after answering may have begun).

### The medium answers judged at effort `high` (2026-11-25)

B1 and B2 again, with the agents at medium and only the verifier at high (`JURIS_MODELS__ROLES`).
Every answer came from the cache and is identical to the medium run's, so only the verdicts differ.
Experiments `{b1,b2}-dev-n5-s1-haiku55-medium-vhigh`.

| | B1, judged at medium | B1, judged at high | B1 written and judged at high | B2, judged at medium | B2, judged at high |
|---|---|---|---|---|---|
| faithfulness, strict | 0.726 | 0.898 | 0.909 | 0.810 | 0.876 |
| faithfulness, lenient | 0.983 | 1.000 | 1.000 | 0.981 | 0.980 |
| unsupported-claim rate | 0.296 | 0.276 | 0.152 | 0.137 | 0.148 |
| of which uncited | 0.234 | 0.234 | 0.152 | 0.137 | 0.137 |

- **B1's lower strict faithfulness at medium was the verifier, not the answers**: the same answers
  score 0.898 judged at high, against 0.909 for B1 written at high. At high, 10 of 57 pairs moved to
  verified and 2 away from it (sign test p = 0.039; pairs within an item are not independent). For
  B2: 12 and 4 of 146 (p = 0.077).
- **B1's higher unsupported-claim rate at medium is the answers**: 0.276 against 0.152, because more
  of its statements carry no citation (0.234 against 0.152).
- juris_full was not re-judged: its S4 verdicts feed later stages. Its medium row above is judged at
  medium, so its strict faithfulness is not comparable with these B1 and B2 columns.
- Paid: $0.088 ($0.056 settled, $0.032 reserved for 1 call that failed after answering may have begun).

### Like for like: what the final answers rest on (2026-11-25)

`relied_faithfulness` (`answer_metrics.md`, D-074) on the same 5 dev items, from the stored runs; no
model was called. Within a model each row uses one verifier setting (Opus high; Haiku medium, since
juris_full was not re-judged at high).

| | B1 | B2 | juris_full |
|---|---|---|---|
| **Opus 5.5:** faithfulness of the whole record (before) | 0.868 | 0.919 | 0.490 |
| relied faithfulness, strict | 0.875 | 0.919 | 0.545 |
| relied faithfulness, lenient | 1.000 | 0.995 | 0.996 |
| pairs relied on / in the record | 135/136 | 248/248 | 272/392 |
| **Haiku 5.5 medium:** faithfulness of the whole record (before) | 0.726 | 0.810 | 0.612 |
| relied faithfulness, strict | 0.736 | 0.822 | 0.710 |
| relied faithfulness, lenient | 1.000 | 0.994 | 0.975 |
| pairs relied on / in the record | 56/57 | 144/146 | 137/192 |

- **Leaving out what the Judge rejected closes part of the gap, not all of it**: Juris rises by 0.055
  on Opus and 0.098 on Haiku, and stays below B1 and B2 on both. On Opus the gap to B1 is 0.330.
- **Juris's shortfall is partial support**: lenient values are 0.975 or more everywhere.
- The unit is still counsel's claims for Juris. `answer_faithfulness` judges the final summaries
  themselves (next section).
- **Unsupported claims are all in the overall summary**: position summaries are at 0.000 for all three
  (B2 on Haiku medium 0.025). Summary sentences, medium: B1 0.432, B2 0.236, juris_full 0.213; Opus:
  0.173, 0.204, 0.408. Without the assertion grader an uncited framing sentence counts as
  unsupported, so this depends on style until a grader is chosen.
- The B2 column on Opus is the raised-limit run. Five items.

### The final summaries themselves (2026-11-26)

**Superseded: these are the first version of the metric (D-074). It was replaced on 2026-11-26 (D-076),
and its values were taken out of `results.csv`.**

`answer_faithfulness` (D-074) on the Haiku 5.5 medium answers, the same 5 dev items. One judge for all
three: Haiku 5.5 at high. Paid: $0.069 of a $0.30 limit.

| | B1 | B2 | juris_full |
|---|---|---|---|
| answer faithfulness, strict (mean of items) | 0.630 | 0.539 | 0.250 |
| lenient | 1.000 | 0.877 | 0.850 |
| single citations, at least partial | 0.971 | 0.858 | 0.755 |
| cited sentences: supports / all | 14/23 | 17/32 | 5/19 |
| citations per cited sentence | 1.4 | 1.7 | 2.3 |

- **The strict value is not a fair comparison.** The judge's reasons for the sentences that were not
  fully supported were read (from the cache, no cost): the missing part was about the case facts, the
  state of the record or the confidence, which no cited passage can contain, in 11 of Juris's 14, 5 of
  B2's 15 and 3 of B1's 9. Example, counted as `does_not_support`: "E-002, is marked doubted", which
  the precedent card does say (an unverified cue). This reading was not blind, knew the scores and
  covers one seed. It shows the bias and is not a corrected score.
- **The quote is borrowed.** It is the one another claim chose, and the judge held it against at
  least one sentence whose passage has the rule (B2, JE-009, sentence 6: "in a separate part of the
  passage that the quote does not rely on").
- **Real faults among them** (by the judge's reasons), in every config: an overstated rule (B1,
  JE-009, sentence 4), textbook statements given as a Supreme Court holding (B1, JE-007, sentence 2),
  a qualification the passages do not have (Juris, JE-001, sentence 4; JE-005, sentence 5).
- **A false statement about its own record** (Juris, JE-001, sentence 2, an unbracketed citation that
  S10 does not check): "E-051, which is unverified". S7 verified E-051 for C-015. It comes from the
  cross-examiner, which at S6 called it unverified before S7 had checked the new S5 claims; the
  jury and the Judge repeated it. Searching the objections of 15 runs for "unverified" finds three
  fallen S5 claims whose evidence S7 then verified (Haiku medium JE-001 C-015 and JE-009 C-021; Opus
  JE-003 C-038). In the one read in full the objection also had another ground.

### The final summaries, judged again (2026-11-27)

`answer_faithfulness` as redefined (D-076), judge Haiku 5.5 high, 5 dev items. The judge was checked
first (D-077): strict agreement 0.845 with blind AI labels, bias per config within 0.12 of each other,
every planted fault caught. Paid: $0.098 for these 158 sentences, $0.097 for the probes.

| Agents' effort | | B1 | B2 | juris_full |
|---|---|---|---|---|
| high | strict | 0.770 | 0.730 | 0.833 |
| | lenient | 1.000 | 1.000 | 1.000 |
| | checked | 1.000 | 0.967 | 0.950 |
| | per item | .75 .60 .50 1 1 | .75 .60 .50 .80 1 | .67 .75 .75 1 1 |
| medium | strict | 0.800 | 0.777 | 0.467 |
| | lenient | 1.000 | 1.000 | 0.900 |
| | checked | 1.000 | 0.902 | 1.000 |
| | per item | .60 1 .60 1 .80 | 1 .71 .57 1 .60 | .50 .33 0 .50 1 |

- **Correction (2026-11-28, D-079): the high row is not a fair comparison.** Its runs are the
  first Haiku pilot (D-070), in which B2's last revision was cut off in all 5 runs: B2 used
  178,861 tokens a case against Juris's 669,745 (0.27), and 3 of Juris's 5 analyses are repaired
  ones. The row was sound for checking the judge sentence by sentence (D-077), not for comparing
  configs. Only the medium runs have four valid systems (D-071).
- **High effort: no gap.** Juris is level with B1 and B2 or above them. The judge's bias on these
  runs (against the AI labels) is +0.054 for Juris and -0.067 for B1, so about 0.12 of Juris's lead
  over B1 may be the judge's. With the labels themselves: B1 0.867, B2 0.793, Juris 0.810.
- **Medium effort: Juris trails** (0.467). The judge's reasons: Juris's summaries attribute
  conditions and limits to sources that the passages do not state ("conditioned on an
  active-confidence relation", "tied to covenants during service"). This is the run with 23 of 106
  inline citations unbracketed, which S10 did not check (D-074; fixed on 2026-11-28, D-079, so
  this value describes the pipeline before the fix).
- Five items, one seed: per-item values range from 0 to 1, so none of these differences is
  established. The medium and high runs are separate generations, not the same answers.
- Juris costs $0.143 a case at high and $0.080 at medium (B1 $0.017 and $0.008).

### Pre-freeze pilot (2026-12-06)

The setting chosen for the experiments (D-079): Claude Haiku 5.5, agents at effort medium; verifier,
answer judge and graders at high. 5 dev items, seed 0. `juris_full` ran with the two fixes of
2026-11-28 (S10 checks IDs named in the prose; `cross_examiner` v2). B0, B1 and B2 answers came from
the cache; the graders ran live for the first time. Experiments `*-dev-n5-s1-prefreeze`.

| | B0 | B1 | B2 (221k) | juris_full |
|---|---|---|---|---|
| answer_faithfulness (strict) | n/a | 0.800 | 0.774 | 0.570 |
| per item | | .60 1 .60 1 .80 | 1 1 .57 .80 .50 | .60 .50 .75 .50 .50 |
| unsupported_claim_rate (graded) | 1.000 | 0.152 | 0.059 | 0.123 |
| authority_recall | 0.467 | 0.800 | 0.867 | 0.533 |
| key_point_coverage | 0.700 | 0.667 | 0.725 | 0.758 |
| quality_rubric (1-5) | 3.70 | 3.65 | 4.00 | 3.50 |
| tokens per case | 7,095 | 43,964 | 480,851 | 501,833 |
| $ per case | 0.003 | 0.009 | 0.111 | 0.087 |

- **The fixes did what they were for.** S10 checked 125 of the Judge's citations (102 before) and
  removed 11; 2 IDs named in the prose remain, both checked (32 unchecked before). No objection
  leans on "not verified yet" (3 before). `juris_full` answer_faithfulness 0.467 -> 0.570; a new
  generation from S4 on, so not the same answers.
- **Juris still trails B1 and B2 on answer_faithfulness** (0.570 against 0.800 and 0.774) and on
  authority recall (0.533; JE-001 fell from 1.000 to 0.333 between the two Juris runs). It is first
  on key-point coverage and last on the rubric. Five items: the intervals overlap, and nothing here
  is established.
- **B2 recalibrated once (D-079's rule).** At 170k and 8 rounds B2 used 385,148 tokens against
  501,833 (0.77, outside PLAN 6.4's +-20%). `b2.yaml` is now 221k and 11 rounds (x1.30): 480,851
  tokens, ratio 0.96. In dollars B2 is now above Juris (0.111 against 0.087): its tokens are more
  often output.
- **Graders:** about $0.0024 a run (three calls). Not validated against people (10.4).
- **Paid:** $0.475 ($0.036 graders on B0-B2, $0.279 juris_full, $0.161 the rescaled B2).
- **10.1 at these prices:** about $0.21 a case for the four systems, so about $8.8 for the 42 test
  items, plus about $0.4 graders and $0.6 judge: about $10 a seed. Six ablations at up to $0.087 a
  case: at most about $23 before cache sharing.
