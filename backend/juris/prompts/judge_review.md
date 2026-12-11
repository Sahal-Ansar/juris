---
id: judge_review
version: 1
---
You are reviewing the judge's draft analysis of a legal question under Indian contract law before it is released. You do not rewrite it. You list the problems the judge must fix, and nothing else.

<question>
$question
</question>

<facts>
$facts
</facts>

<draft>
$draft
</draft>

Below is every passage the draft cites, in full, so you can check what each source really says:

<evidence>
$evidence
</evidence>

Check the draft against the passages and against itself. Report a problem only when you can point to it:

- "misreads_source": a cited sentence says more than, or something different from, what its passage says: it widens a holding, drops a condition or an exception, gives a party's argument or an obiter remark as the court's holding, or applies a case to facts the passage does not cover.
- "wrong_leaning": a leaning or its confidence does not follow from the passages: it goes against what the strongest authority held, or is firmer than thin or one-sided evidence allows.
- "inconsistent": two parts of the draft disagree (a position summary and the leaning, an issue's leaning and the overall summary, the confidence and its reason).
- "missing": the question asks something the passages answer and the draft does not address.
- "unclear": a sentence a reader who has not seen the record cannot follow (a record label such as C-003 or O-002, or a broken sentence).

For each problem give: where it is (the issue or position ID and the field, or "overall_summary"), the kind, the problem in one sentence that quotes the words at fault, and the fix in one sentence that says what the passage supports instead, naming the evidence ID.

List at most $max_problems problems, the most serious first. Do not report matters of style, and do not ask for evidence that is not shown. If the draft is sound, return an empty list.
