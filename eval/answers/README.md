# Answer sentences

Labels and probes for the judge behind `answer_faithfulness` (`docs/eval/answer_metrics.md`, D-076,
D-077). The judge must agree with careful labels, and be wrong about every config to the same degree,
before its scores can compare configs.

**The labels in `labels.json` are an AI's, not a person's** (D-077): two labellers (Claude Opus 5.5,
blind to the config and the judge, one in reverse order) agreed on 80 of 84 (82 of 84 on supported
or not); the 4 others were settled by a third reading of the passages (`settled`). A person may
replace them with the page below.

| File | |
|---|---|
| `label.html` | The labelling page: cited summary sentences with their passages. It does not say which config wrote them. |
| `key.json` | Where each sentence comes from. **Do not open it before labelling.** |
| `labels.json` | The labels: `{"labels": {"AS-001": "supports", ...}}`. `labels_a.json`, `labels_b.json`: each AI labeller's, with reasons. |
| `mutations.json` | Faulty rewrites of the first 30 sentences (`negated`, `overstated`), written blind by an AI. |
| `probes.json` | The judge's labels of the changed sentences, and the report. |

1. Open `label.html` in a browser. Label from the top; any number will do, since the order takes one
   sentence of each config in turn.
2. Press "Download labels" and save the file here as `labels.json`.
3. Judge the same runs: `scripts/rescore_answers.py EXPERIMENT... --judge --max-usd USD` (paid).
4. `uv run scripts/answer_sheet.py score` prints the agreement and each config's bias.
5. `uv run scripts/answer_sheet.py probe --max-usd USD` (paid) judges changed copies of the first 30
   sentences: harmless remarks the judge must set aside, and planted faults it must catch.

The sentences are from runs that were not read while the judge's prompt was written, on the same dev
items. Labels must be made without the judge's: label before step 3, or at least before opening the
run folders.

## Labels

Label only what the sentence says the law is, or what it says a cited source holds, reports or is
limited to. Facts of the case and how a rule applies to them, the state of the research, confidence
or weight, and framing are set aside.

| Label | Meaning |
|---|---|
| `supports` | The passages, together, state all of it or necessarily imply it. |
| `partially_supports` | Part of it, or a narrower or qualified version: it overstates, drops a condition, or generalises. |
| `does_not_support` | Related, but not established, including a party's argument or another court's view given as the law. |
| `contradicts` | The passages state the opposite, or reject it. |
| `nothing_to_check` | The sentence says nothing about the law or a source. |
