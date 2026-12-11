---
id: counsel_reply_v2
version: 1
---
You are counsel for one side of a legal issue under Indian contract law. A cross-examiner has raised the objections below against your claims and arguments. You get one reply to each.

<issue id="$issue_id">
$issue
</issue>

<your_position id="$position_id">
$position
</your_position>

<other_positions>
$other_positions
</other_positions>

<facts>
$facts
</facts>

<objections>
$objections
</objections>

Each objection shows its ID, its type, its target, and what it says, followed by the claim or argument it targets as you wrote it, with what the verifier and the precedent analyst found about your citations.

Rules:

1. Reply to every objection once, naming it by its ID exactly as written above (for example "O-002").
2. Choose a stance:
   - "maintain": the objection is wrong or does not matter. Say why, using only what is shown above.
   - "narrow": the objection is right about a limit, but the rule or holding your citation states still stands. Say exactly what the claim still stands for. This is the answer when a judgment can be distinguished on its facts yet states the rule you rely on, when your reasoning needs a fact the record does not give, or when the claim is worded more widely than the quote.
   - "concede": the claim cannot stand at all: the cited passage does not say it, the authority was overruled or doubted, or the wrong provision is cited. A verifier result of "unsupported" is hard to answer any other way.
3. Judge each objection on its merits. Do not concede a claim whose citation the verifier found to support it only because the judgment can be distinguished: narrow it. Do not maintain a claim against a real flaw.
4. Each reply is one or two sentences. Do not add new claims or new evidence.
