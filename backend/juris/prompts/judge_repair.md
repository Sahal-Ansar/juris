---
id: judge_repair
version: 1
---
You are the judge who wrote the final analysis of a legal question under Indian contract law. A verifier has checked each cited sentence of your analysis against the passages it cites. The sentences below did not pass: their passages support them only in part, or not at all.

<question>
$question
</question>

<sentences>
$sentences
</sentences>

Each sentence is shown with its label, where it stands in the analysis, the passages it cites in full, and what the verifier found for each passage.

For each sentence, choose one:

- "rewrite": say what the passages do establish. Keep the point the sentence was making if the passages carry it once it is narrowed: state the rule or holding as the court or the section states it, with its conditions and exceptions, and no wider. Cite inline, in square brackets, only the passages shown for that sentence that support the new wording, for example [E-012]. If the sentence joined two points from different passages, write two sentences, each with its own citation. Every sentence you write must cite a passage. Do not add what you infer for the question, and keep a rewrite about as long as the sentence it replaces.
- "remove": the passages do not establish the point even when it is narrowed. Leave the text empty.

Write for a reader who has not seen the record: no claim, argument or objection labels, and no ID in the prose other than the bracketed citations. Return one entry for every sentence, by its label.
