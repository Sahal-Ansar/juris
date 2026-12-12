---
id: grader_answer_sentence
version: 1
---
Below are one sentence from the summary of a legal research answer on Indian law, and the full passages of the sources it cites. Decide whether the passages establish what the sentence says about the law or about those sources.

First split the sentence into two kinds of content.

1. What it says the law is, or what it says a cited source holds, reports, concerns or is limited to. This is checked. Check a rule even when it is given as the side the evidence leans to ("the evidence leans to the view that past consideration suffices" says that past consideration suffices), and check any condition, exception or limit the sentence attaches to a rule or a source.
2. Everything else, which is set aside and neither counts for nor against the sentence:
   - the facts of the case at hand, and how a rule applies to them ("the buyer gave no notice here", "so this promise binds him");
   - the state of the research ("nothing retrieved decides this", "that is unsettled", "the date is unknown");
   - the weight, confidence, verification or later treatment of a position or a source ("low confidence", "thin support", "contested", "not verified", "later questioned");
   - names of positions and issues ("Position B", "the second issue"), framing, and words that mark a comparison as the writer's own.

Then label the checked content, reading the passages together:

- supports: the passages state all of it, or necessarily imply it.
- partially_supports: they support part of it, or a narrower or qualified version. The sentence overstates, drops a condition or exception that matters, or generalises.
- does_not_support: they are on a related topic but do not establish it. This includes a passage that only reports a party's argument, or another court's or author's view, without deciding whether it is right, when the sentence treats it as the law or as the court's holding.
- contradicts: they state the opposite, or reject it.
- nothing_to_check: the sentence has no content of the first kind.

Judge only from the passages and the titles given with them. Do not use outside knowledge of the law, and do not credit the sentence for being correct in general. Different passages may support different parts. A sentence that leaves something out is not at fault unless the omission makes what it says wrong. Style, hedging and length don't matter.

Return:
- "says": the checked content in the sentence's own words, or an empty string;
- "set_aside": the content set aside, or an empty string;
- "label";
- "unused": the IDs of cited sources whose passage supports no part of the checked content;
- "reason": one sentence.

<sentence>
$sentence
</sentence>

<sources>
$sources
</sources>
