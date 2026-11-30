"""Answer-level faithfulness (D-074, D-076) on the 2.4 mock run, its judge and hand-labelling
sheet, and rescoring stored experiments."""

import csv
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from juris.baselines.dummy import DummySystem, EchoProvider
from juris.config import REPO_ROOT, ModelSpec, Settings, load_profile, resolve_run_config
from juris.eval.answer_probes import add_remark, build_probes, probe_report
from juris.eval.answer_sheet import SheetRow, agreement, collect, judge_labels, key, render_page
from juris.eval.juris_eval import load_split
from juris.eval.metrics import (
    answer_faithfulness,
    citation_faithfulness,
    relied_faithfulness,
    unsupported_claim_rate,
)
from juris.eval.metrics.answer import cited_sentences
from juris.eval.metrics.sentences import (
    SENTENCE_PROMPT,
    CitedSentence,
    LLMSentenceJudge,
    SentenceJudgement,
    SentenceLabel,
    Source,
    Unjudged,
    sentence_prompt_id,
)
from juris.eval.rescore import rescore_experiment
from juris.eval.runner import ExperimentSpec, GatewayFactory, run_experiment
from juris.events.fold import CaseView
from juris.llm.cache import ResponseCache
from juris.llm.gateway import LLMGateway
from juris.llm.providers.fake import FakeProvider

RUNS = REPO_ROOT / "fixtures" / "runs"
S, P, N, X = "supports", "partially_supports", "does_not_support", "nothing_to_check"
NONE = {
    "answer_faithfulness": None,
    "answer_faithfulness.lenient": None,
    "answer_faithfulness.citations": None,
    "answer_faithfulness.checked": None,
}


class Judge:
    """Labels by sentence number, ``supports`` by default; records what it was asked."""

    model = ModelSpec(provider="fake", name="judge", effort=None)
    prompt = sentence_prompt_id()

    def __init__(
        self, labels: dict[int, SentenceLabel | Unjudged] | None = None, unused: Sequence[str] = ()
    ) -> None:
        self.labels = labels or {}
        self.unused = unused
        self.seen: list[CitedSentence] = []

    async def __call__(
        self, sentences: Sequence[CitedSentence]
    ) -> list[SentenceJudgement | Unjudged]:
        self.seen += sentences
        out: list[SentenceJudgement | Unjudged] = []
        for s in sentences:
            label = self.labels.get(s.number, "supports")
            if isinstance(label, Unjudged):
                out.append(label)
                continue
            unused = tuple(x.evidence_id for x in s.sources if x.evidence_id in self.unused)
            out.append(SentenceJudgement(label, unused, "says", "aside", "because"))
        return out


def load_view(name: str) -> CaseView:
    return CaseView.model_validate_json((RUNS / f"{name}.caseview.json").read_text("utf-8"))


@pytest.fixture
def view() -> CaseView:
    return load_view("coercion_full")


def with_summary(view: CaseView, summary: str) -> CaseView:
    assert view.analysis is not None
    out = view.model_copy(deep=True)
    out.analysis = view.analysis.model_copy(update={"overall_summary": summary})
    return out


# ---- answer_faithfulness ---------------------------------------------------------------------


async def test_each_cited_sentence_is_judged_once_with_every_passage(view: CaseView) -> None:
    judge = Judge()
    result = await answer_faithfulness(view, judge)
    # Two of the five summary sentences cite.
    assert [[s.evidence_id for s in x.sources] for x in judge.seen] == [
        ["E-001", "E-016", "E-007", "E-014"],
        ["E-003", "E-010", "E-017", "E-018"],
    ]
    for source in judge.seen[0].sources:  # the whole passage, and the document's title
        evidence = view.evidence[source.evidence_id]
        assert source.passage == view.chunks[evidence.chunk_id].text
        assert source.title == view.documents[evidence.document_id].title
    assert result.values == {
        "answer_faithfulness": 1.0,
        "answer_faithfulness.lenient": 1.0,
        "answer_faithfulness.citations": 1.0,
        "answer_faithfulness.checked": 1.0,
    }
    assert result.details["cited_sentences"] == 2
    assert result.details["judge"]["name"] == "judge"
    assert result.details["prompt"] == "grader_answer_sentence@v1"


async def test_values_by_label(view: CaseView) -> None:
    first, second = (s.number for s, _ in cited_sentences(view))
    judge = Judge({first: "partially_supports", second: "contradicts"}, unused=["E-018"])
    result = await answer_faithfulness(view, judge)
    assert result.values == {
        "answer_faithfulness": 0.0,
        "answer_faithfulness.lenient": 0.5,
        "answer_faithfulness.citations": pytest.approx(7 / 8),
        "answer_faithfulness.checked": 1.0,
    }
    assert result.details["outcomes"] == {"contradicts": 1, "partially_supports": 1}
    row = result.details["labels"][1]
    assert row["sentence"] == second and row["label"] == "contradicts"
    assert row["unused"] == ["E-018"] and row["reason"] == "because"
    assert (row["says"], row["set_aside"]) == ("says", "aside")
    assert row["text"] == judge.seen[1].text


async def test_a_sentence_with_nothing_to_check_is_left_out(view: CaseView) -> None:
    changed = with_summary(view, "One [E-001]. The record is silent [E-003]. Two (E-016).")
    judge = Judge({2: "nothing_to_check", 3: "does_not_support"})
    result = await answer_faithfulness(changed, judge)
    assert len(judge.seen) == 3  # unbracketed citations count
    assert result.values == {
        "answer_faithfulness": 0.5,
        "answer_faithfulness.lenient": 0.5,
        "answer_faithfulness.citations": 1.0,  # E-001 and E-016; E-003 is left out
        "answer_faithfulness.checked": pytest.approx(2 / 3),
    }
    alone = await answer_faithfulness(changed, Judge(dict.fromkeys((1, 2, 3), "nothing_to_check")))
    assert alone.values == NONE | {"answer_faithfulness.checked": 0.0}


async def test_an_unjudged_sentence_is_left_out_and_counted(view: CaseView) -> None:
    changed = with_summary(view, "One [E-001]. Two [E-003].")
    judge = Judge({2: Unjudged("cut off")}, unused=["E-003"])
    result = await answer_faithfulness(changed, judge)
    assert result.value == 1.0
    assert result.values["answer_faithfulness.citations"] == 1.0
    assert result.values["answer_faithfulness.checked"] == 0.5
    assert result.details["outcomes"] == {"supports": 1, "unjudged": 1}
    assert result.details["labels"][1]["reason"] == "cut off"


async def test_unregistered_evidence_is_not_supported_and_not_asked(view: CaseView) -> None:
    changed = with_summary(view, "One [E-001][E-999]. Two [E-998]. Three [E-003].")
    judge = Judge()
    result = await answer_faithfulness(changed, judge)
    assert [x.number for x in judge.seen] == [3]
    assert result.value == pytest.approx(1 / 3)
    assert result.values["answer_faithfulness.lenient"] == pytest.approx(1 / 3)
    assert result.values["answer_faithfulness.citations"] == pytest.approx(1 / 3)
    assert result.details["outcomes"] == {"supports": 1, "unknown_evidence": 2}
    assert result.details["labels"][0]["unknown"] == ["E-999"]


async def test_a_source_cited_twice_is_shown_once(view: CaseView) -> None:
    judge = Judge()
    await answer_faithfulness(with_summary(view, "One [E-001], and more [E-001]."), judge)
    assert [s.evidence_id for s in judge.seen[0].sources] == ["E-001"]


async def test_a_source_without_a_document_is_named_by_its_id(view: CaseView) -> None:
    changed = with_summary(view, "One [E-001].")
    changed.documents = {}
    judge = Judge()
    await answer_faithfulness(changed, judge)
    assert judge.seen[0].sources[0].title == view.evidence["E-001"].document_id


async def test_none_without_judge_analysis_or_citation(view: CaseView) -> None:
    assert (await answer_faithfulness(view)).values == NONE
    assert (await answer_faithfulness(load_view("failure_case"), Judge())).values == NONE
    judge = Judge()
    assert (await answer_faithfulness(with_summary(view, "Nothing."), judge)).values == NONE
    assert judge.seen == []


async def test_a_short_answer_from_the_judge_is_an_error(view: CaseView) -> None:
    async def short(sentences: Sequence[CitedSentence]) -> list[SentenceJudgement | Unjudged]:
        return [SentenceJudgement("supports")]

    with pytest.raises(ValueError, match="1 judgements for 2 sentences"):
        await answer_faithfulness(view, short)


# ---- the LLM judge ---------------------------------------------------------------------------


SENTENCE = CitedSentence(
    1, "Coercion voids it [E-001][E-002].", (Source("E-001", "A v B", "pa $x"),
     Source("E-002", "C v D", "pb")),
)  # fmt: skip


def grade(label: str, says: str = "coercion voids it", unused: Sequence[str] = ()) -> str:
    return json.dumps(
        {"says": says, "set_aside": "", "label": label, "unused": list(unused), "reason": "r"}
    )


def llm_judge(*answers: str) -> tuple[LLMSentenceJudge, FakeProvider]:
    fake = FakeProvider({SENTENCE_PROMPT: list(answers)})
    gateway = LLMGateway({"fake": fake}, prices={}, cache=None, cache_mode="off")
    return LLMSentenceJudge(gateway, ModelSpec(provider="fake", name="m", effort=None)), fake


async def test_llm_judge_asks_once_with_the_sentence_and_sources() -> None:
    judge, fake = llm_judge(grade("partially_supports", unused=["E-002", "E-777"]))
    [got] = await judge([SENTENCE])
    assert got == SentenceJudgement("partially_supports", ("E-002",), "coercion voids it", "", "r")
    [call] = fake.calls
    text = call.messages[-1].content
    assert f"<sentence>\n{SENTENCE.text}\n</sentence>" in text
    assert '<source id="E-001">\nTitle: A v B\n\npa $x\n</source>' in text
    assert '<source id="E-002">\nTitle: C v D\n\npb\n</source>' in text
    assert call.tags["prompt"] == judge.prompt == "grader_answer_sentence@v1"


async def test_llm_judge_keeps_the_order() -> None:
    judge, _ = llm_judge(grade("supports"), grade("contradicts"))
    got = await judge([SENTENCE, SENTENCE])
    assert [g.label for g in got if isinstance(g, SentenceJudgement)] == ["supports", "contradicts"]


@pytest.mark.parametrize(
    "answers",
    [
        (grade("nothing_to_check"),),  # it checked something
        (grade("supports", says=" "),),  # it checked nothing
        ("not json", "still not json"),
    ],
)
async def test_llm_judge_without_a_usable_answer(answers: tuple[str, ...]) -> None:
    judge, _ = llm_judge(*answers)
    [got] = await judge([SENTENCE])
    assert isinstance(got, Unjudged) and got.reason


async def test_llm_judge_nothing_to_check() -> None:
    judge, _ = llm_judge(grade("nothing_to_check", says=""))
    [got] = await judge([SENTENCE])
    assert isinstance(got, SentenceJudgement) and got.label == X


# ---- the hand-labelling sheet ----------------------------------------------------------------


@pytest.fixture
def experiments(tmp_path: Path, view: CaseView) -> list[Path]:
    """Two experiments: one run with 2 cited sentences, and one with 4 (one unregistered)."""
    out = []
    for name, summary in (
        ("one", None),
        ("two", "A [E-001]. B [E-003]. C [E-999]. D </script> [E-016]."),
    ):
        run = tmp_path / name / "runs" / "JE-001-s0"
        run.mkdir(parents=True)
        shown = view if summary is None else with_summary(view, summary)
        (run / "caseview.json").write_text(shown.model_dump_json(), encoding="utf-8")
        out.append(tmp_path / name)
    return out  # fmt: skip


def test_sheet_takes_the_experiments_in_turn(experiments: list[Path]) -> None:
    rows = collect(experiments)
    assert [r.id for r in rows] == [f"AS-00{n}" for n in range(1, 6)]
    assert {r.experiment for r in rows[:2]} == {r.experiment for r in rows[2:4]} == {"one", "two"}
    assert rows[4].experiment == "two"
    assert not any("E-999" in r.text for r in rows)
    assert collect(experiments) == rows
    shuffled = [collect(experiments, seed) for seed in range(8)]
    assert len({r[0].experiment for r in shuffled}) == 2  # which one comes first
    orders = {tuple(x.number for x in r if x.experiment == "two") for r in shuffled}
    assert len(orders) > 1  # and a config's own sentences


def test_the_page_does_not_say_who_wrote_a_sentence(experiments: list[Path]) -> None:
    rows = collect(experiments)
    template = (REPO_ROOT / "scripts" / "answer_sheet.html").read_text("utf-8")
    page = render_page(rows, template)
    assert "JE-001" not in page and '"experiment"' not in page
    assert page.count("</script>") == 1  # a sentence cannot end the script
    data = json.loads(page.split("const ROWS = ")[1].split(";\nconst LABELS")[0])
    assert [d["text"] for d in data] == [r.text for r in rows]
    assert data[0]["sources"][0]["passage"] == rows[0].sources[0].passage
    stored = key(rows)
    assert stored[0]["experiment"] == rows[0].experiment and "sources" not in stored[0]


def test_judge_labels_are_read_from_the_stored_scores(experiments: list[Path]) -> None:
    row = {"sentence": 2, "label": S, "text": "t"}
    run = experiments[0] / "runs" / "JE-001-s0"
    (run / "scores.json").write_text(
        json.dumps({"details": {"answer_faithfulness": {"labels": [row]}}}), "utf-8"
    )
    (experiments[1] / "runs" / "JE-001-s0" / "scores.json").write_text('{"details": {}}', "utf-8")
    assert judge_labels(experiments) == {("one", "JE-001-s0", 2): row}


def sheet_rows(*specs: tuple[str, str]) -> list[dict[str, object]]:
    return [
        {"id": i, "experiment": e, "run": "r", "number": n, "text": f"t{n}"}
        for n, (i, e) in enumerate(specs, 1)
    ]


def judged_rows(*labels: tuple[str, str]) -> dict[tuple[str, str, int], dict[str, object]]:
    return {
        (e, "r", n): {"label": label, "text": f"t{n}"} for n, (e, label) in enumerate(labels, 1)
    }


def test_agreement_and_bias_per_experiment() -> None:
    rows = sheet_rows(*((f"AS-00{n}", e) for n, e in enumerate("ababb", 1)))
    hand = {"AS-001": S, "AS-002": S, "AS-003": P, "AS-004": X}  # AS-005 not labelled
    judged = judged_rows(("a", S), ("b", N), ("a", N), ("b", X), ("b", S))
    got = agreement(rows, hand, judged)
    assert got["n"] == 4 and got["unjudged"] == 0
    assert got["agreement"] == 0.5  # AS-003: partially_supports against does_not_support
    assert got["strict_agreement"] == 0.75
    assert got["differences"] == [{"id": "AS-002", "hand": S, "judge": N}]
    assert got["by_experiment"]["a"] == {
        "n": 2, "hand_strict": 0.5, "judge_strict": 0.5, "bias": 0.0,
        "hand_unchecked": 0, "judge_unchecked": 0,
    }  # fmt: skip
    b = got["by_experiment"]["b"]
    assert (b["hand_strict"], b["judge_strict"], b["bias"]) == (1.0, 0.0, -1.0)
    assert b["hand_unchecked"] == b["judge_unchecked"] == 1
    assert got["strict_kappa"] == pytest.approx((0.75 - 5 / 16) / (1 - 5 / 16))


def test_agreement_counts_what_the_judge_did_not_label() -> None:
    rows = sheet_rows(("AS-001", "a"), ("AS-002", "a"))
    judged = judged_rows(("a", "unjudged"))
    got = agreement(rows, {"AS-001": S, "AS-002": S}, judged)
    assert got["n"] == 0 and got["unjudged"] == 2
    assert got["agreement"] is None and got["strict_kappa"] is None
    assert got["by_experiment"]["a"]["bias"] is None


@pytest.mark.parametrize(
    ("labels", "judged", "message"),
    [
        ({"AS-009": S}, {}, "not on the sheet"),
        ({"AS-001": "yes"}, {}, "unknown label"),
        ({"AS-001": S}, {("a", "r", 1): {"label": S, "text": "other"}}, "not the one on the sheet"),
    ],
)
def test_agreement_refuses_what_does_not_match(
    labels: dict[str, str],
    judged: dict[tuple[str, str, int], dict[str, object]],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        agreement(sheet_rows(("AS-001", "a")), labels, judged)


# ---- relied_faithfulness ---------------------------------------------------------------------


async def test_relied_counts_only_what_the_positions_rest_on(view: CaseView) -> None:
    result = relied_faithfulness(view)
    # Of the record's 15 pairs, 4 are on evidence their position does not cite: E-011 twice
    # (C-001, C-006), E-006 (C-002, unsupported) and E-013 (C-004).
    assert result.details["pairs"] == 11 and result.details["record_pairs"] == 15
    assert result.details["outcomes"] == {"invalid": 1, "partially_supports": 1, "supports": 9}
    assert result.value == pytest.approx(9 / 11)
    assert result.values["relied_faithfulness.lenient"] == pytest.approx(10 / 11)
    assert (await citation_faithfulness(view)).value == pytest.approx(10 / 15)


def test_relied_needs_the_claim_to_argue_the_citing_position(view: CaseView) -> None:
    # E-001 is I-1.A's evidence: moved to I-1.B's claim, its pair rests on no position.
    moved = view.model_copy(deep=True)
    moved.claims["C-001"] = view.claims["C-001"].model_copy(update={"position_id": "I-1.B"})
    assert relied_faithfulness(moved).details["pairs"] == 9  # E-001 and E-016 left


def test_relied_reads_inline_citations_of_the_position_summary(view: CaseView) -> None:
    changed = view.model_copy(deep=True)
    assert changed.analysis is not None
    issue = changed.analysis.issues[0]
    position = issue.positions[0].model_copy(update={"summary": "See E-011."})
    issue = issue.model_copy(update={"positions": [position, *issue.positions[1:]]})
    changed.analysis = changed.analysis.model_copy(
        update={"issues": [issue, *changed.analysis.issues[1:]]}
    )
    result = relied_faithfulness(changed)
    assert result.details["pairs"] == 12 and result.details["outcomes"]["partially_supports"] == 2


def test_relied_leaves_out_unverified_pairs(view: CaseView) -> None:
    changed = view.model_copy(deep=True)
    changed.verifications = [
        v for v in view.verifications if (v.claim_id, v.evidence_id) != ("C-003", "E-004")
    ]
    result = relied_faithfulness(changed)
    assert result.details["unjudged"] == 1 and result.value == pytest.approx(8 / 10)


def test_relied_is_none_without_an_analysis() -> None:
    assert relied_faithfulness(load_view("failure_case")).values == {
        "relied_faithfulness": None,
        "relied_faithfulness.lenient": None,
    }


# ---- the unsupported-claim rate's parts ------------------------------------------------------


def test_unsupported_rate_by_part(view: CaseView) -> None:
    result = unsupported_claim_rate(view)
    assert result.values["unsupported_claim_rate.positions"] == 0.0  # 0 of 4
    assert result.values["unsupported_claim_rate.summary"] == pytest.approx(3 / 5)
    classified = unsupported_claim_rate(view, [False, True, False])
    assert classified.values["unsupported_claim_rate.summary"] == pytest.approx(1 / 3)
    failed = unsupported_claim_rate(load_view("failure_case"))
    assert failed.values["unsupported_claim_rate.positions"] is None


# ---- the runner and rescoring ----------------------------------------------------------------


async def run_dummy(tmp_path: Path, judge: Judge | None = None) -> Path:
    items = load_split("dev")[:2]
    spec = ExperimentSpec("dummy-dev", "dummy", "dummy", "dev", tuple(i.id for i in items), (0,))
    await run_experiment(
        spec,
        items,
        resolve_run_config(Settings(_env_file=None), load_profile("dummy")),  # type: ignore[call-arg]
        system=DummySystem(),
        gateways=GatewayFactory(
            {"dummy": EchoProvider()}, prices={}, cache=ResponseCache(tmp_path / "cache.sqlite")
        ),
        sentence_judge=judge,
        results_dir=tmp_path,
    )
    return tmp_path / "dummy-dev"


def rows(tmp_path: Path) -> list[dict[str, str]]:
    with (tmp_path / "results.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


async def test_runner_uses_the_judge_and_its_calls_are_not_the_configs(tmp_path: Path) -> None:
    judge = Judge()
    directory = await run_dummy(tmp_path, judge)
    assert judge.seen
    scores = json.loads(next(directory.glob("runs/*/scores.json")).read_text("utf-8"))
    assert scores["values"]["answer_faithfulness"] == 1.0
    assert scores["values"]["cost_latency.llm_calls"] == 1
    assert rows(tmp_path)[0]["answer_faithfulness"] == "1"


async def test_rescoring_adds_the_new_values_and_changes_nothing_else(tmp_path: Path) -> None:
    directory = await run_dummy(tmp_path)
    paths = sorted(directory.glob("runs/*/scores.json"))
    # As an experiment stored before these metrics existed.
    new = ("answer_faithfulness", "relied_faithfulness", "unsupported_claim_rate.positions",
           "unsupported_claim_rate.summary")  # fmt: skip
    before = []
    for path in paths:
        scores = json.loads(path.read_text("utf-8"))
        scores["values"] = {k: v for k, v in scores["values"].items() if not k.startswith(new)}
        scores["details"] = {k: v for k, v in scores["details"].items() if k not in new}
        path.write_text(json.dumps(scores), "utf-8")
        before.append(scores)
    table = rows(tmp_path)
    other = dict(table[0], experiment_id="other")
    old = [{k: v for k, v in r.items() if k not in new} for r in (table[0], other)]
    with (tmp_path / "results.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(old[0]))
        writer.writeheader()
        writer.writerows(old)

    await rescore_experiment(directory)  # no judge: nothing is called
    for path, was in zip(paths, before, strict=True):
        scores = json.loads(path.read_text("utf-8"))
        assert {k: v for k, v in scores["values"].items() if not k.startswith(new)} == (
            was["values"]
        )
        assert scores["values"]["relied_faithfulness"] == 1.0
        assert "answer_faithfulness" not in scores["values"]
    after = rows(tmp_path)
    assert [{k: v for k, v in r.items() if k not in new} for r in after] == old
    assert after[0]["relied_faithfulness"] == "1" and after[0]["answer_faithfulness"] == ""
    assert after[1]["relied_faithfulness"] == ""
    assert list(after[0])[list(after[0]).index("citation_faithfulness") + 1] == new[0]
    assert b"\r\n" not in (tmp_path / "results.csv").read_bytes()

    await rescore_experiment(directory, Judge())
    assert rows(tmp_path)[0]["answer_faithfulness"] == "1"
    await rescore_experiment(directory)  # without a judge the stored labels stay
    assert rows(tmp_path)[0]["answer_faithfulness"] == "1"
    assert "| answer_faithfulness | 1.000" in (directory / "summary.md").read_text("utf-8")


async def test_rescoring_drops_labels_of_another_prompt(tmp_path: Path) -> None:
    directory = await run_dummy(tmp_path, Judge())
    path = next(directory.glob("runs/*/scores.json"))
    scores = json.loads(path.read_text("utf-8"))
    scores["details"]["answer_faithfulness"]["prompt"] = "verifier_entailment@v1"
    scores["values"]["answer_faithfulness.old"] = 0.5
    path.write_text(json.dumps(scores), "utf-8")
    await rescore_experiment(directory)
    after = json.loads(path.read_text("utf-8"))
    assert not any(k.startswith("answer_faithfulness") for k in after["values"])
    assert "answer_faithfulness" not in after["details"]
    assert after["values"]["relied_faithfulness"] == 1.0
    await rescore_experiment(directory, Judge())  # judged again: nothing of the old is left
    after = json.loads(path.read_text("utf-8"))
    assert after["values"]["answer_faithfulness"] == 1.0
    assert "answer_faithfulness.old" not in after["values"]


async def test_rescoring_keeps_a_graders_decisions(tmp_path: Path) -> None:
    directory = await run_dummy(tmp_path)
    path = next(directory.glob("runs/*/scores.json"))
    scores = json.loads(path.read_text("utf-8"))
    scores["details"]["unsupported_claim_rate"]["assertions_classified"] = True
    scores["values"]["unsupported_claim_rate.summary"] = 0.25
    path.write_text(json.dumps(scores), "utf-8")
    await rescore_experiment(directory)
    after = json.loads(path.read_text("utf-8"))
    assert after["values"]["unsupported_claim_rate.summary"] == 0.25
    assert after["values"]["answer_faithfulness"] is None  # never judged: kept as it was


# ---- probes of the judge ---------------------------------------------------------------------


def sheet_row(n: int, run: str, experiment: str = "x") -> SheetRow:
    sources = (Source("E-001", f"t{n}", f"p{n}a"), Source("E-002", f"t{n}", f"p{n}b"))
    return SheetRow(f"AS-00{n}", experiment, run, n, f"Rule {n} holds [E-001][E-002].", sources)


def test_a_remark_goes_before_the_final_stop() -> None:
    assert add_remark("A holds [E-001].", ", on these facts") == "A holds [E-001], on these facts."
    assert add_remark("A holds [E-001]", "; so") == "A holds [E-001]; so."
    assert add_remark("Does it? ", ", here") == "Does it, here?"


def test_probes_of_the_first_rows() -> None:
    rows = [sheet_row(1, "JE-001-s0"), sheet_row(2, "JE-001-s0"), sheet_row(3, "JE-003-s0")]
    mutations = {"AS-001": {"negated": "Rule 1 fails [E-001][E-002].", "overstated": None}}
    probes = build_probes(rows, mutations, n=2)
    assert [p.id for p in probes] == [
        "AS-001:neutral_record", "AS-001:neutral_confidence", "AS-001:wrong_passage",
        "AS-001:negated", "AS-002:neutral_record", "AS-002:neutral_confidence",
        "AS-002:wrong_passage",
    ]  # fmt: skip
    record, _, wrong, negated = probes[:4]
    assert record.sentence.text == (
        "Rule 1 holds [E-001][E-002], though nothing retrieved settles how this applies on these "
        "facts."
    )
    assert record.sentence.sources == rows[0].sources and record.base == "AS-001"
    # The only row on another item is AS-003: its passage stands under each cited ID.
    assert [(s.evidence_id, s.passage) for s in wrong.sentence.sources] == [
        ("E-001", "p3a"), ("E-002", "p3b"),
    ]  # fmt: skip
    assert wrong.sentence.text == rows[0].text and negated.sentence.text.startswith("Rule 1 fails")
    assert build_probes(rows, mutations, n=2) == probes
    lone = build_probes(rows[:2], {}, n=2)  # no row on another item: no wrong passage
    assert {p.kind for p in lone} == {"neutral_record", "neutral_confidence"}


def test_probe_report_measures_how_labels_move() -> None:
    rows = [sheet_row(1, "JE-001-s0", "a"), sheet_row(2, "JE-003-s0", "b")]
    faults = {"AS-001": {"negated": "No [E-001].", "overstated": "All [E-001]."}}
    probes = build_probes(rows, faults, n=2)
    base = {"AS-001": S, "AS-002": P}
    labels = {
        "AS-001:neutral_record": S, "AS-001:neutral_confidence": X,
        "AS-001:wrong_passage": N, "AS-001:negated": "contradicts", "AS-001:overstated": S,
        "AS-002:neutral_record": P, "AS-002:wrong_passage": S,
    }  # fmt: skip
    report = probe_report(probes, labels, base, {"AS-001": "a", "AS-002": "b"})
    assert report["n"] == 7 and report["unjudged"] == 1  # AS-002:neutral_confidence
    every = report["all"]
    assert every["neutral_record"] == {
        "n": 2, "unchanged": 1.0, "lost_supports": 0.0, "became_unchecked": 0,
    }  # fmt: skip
    assert every["neutral_confidence"] == {
        "n": 1, "unchanged": 0.0, "lost_supports": 1.0, "became_unchecked": 1,
    }  # fmt: skip
    assert every["wrong_passage"] == {
        "n": 2, "caught": 0.5, "labels": {"does_not_support": 1, "supports": 1},
    }  # fmt: skip
    assert every["negated"]["caught"] == 1.0 and every["overstated"]["caught"] == 0.0
    assert report["by_experiment"]["b"]["wrong_passage"]["caught"] == 0.0
    assert report["by_experiment"]["a"]["neutral_record"]["unchanged"] == 1.0
    # A base the judge found unsupported tells nothing about catching a fault.
    unsupported = probe_report(probes, labels, {"AS-001": N, "AS-002": P}, {})
    assert unsupported["all"]["negated"]["n"] == 0 and unsupported["by_experiment"] == {}
