"""Add the answer-level metrics (D-074) to experiments that ran before they existed.

The folded run (``caseview.json``) holds everything these metrics read, so no config runs again.
Only the new values are written: ``scores.json`` keeps every other value, and the experiment's
``results.csv`` row keeps its commit and date. Without a judge the stored
``answer_faithfulness`` (if any) is left alone, unless another version of the judge's prompt
made it: then it is dropped, so that a table never mixes two definitions.
"""

import csv
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from juris.eval.metrics import MetricResult, SentenceJudge
from juris.eval.metrics.answer import ANSWER, answer_faithfulness, relied_faithfulness
from juris.eval.metrics.claims import unsupported_claim_rate
from juris.eval.metrics.sentences import sentence_prompt_id
from juris.eval.runner import (
    RESULTS_TABLE,
    ExperimentSpec,
    _write_json,
    summarise,
    summary_table,
)
from juris.events.fold import CaseView

NEW_COLUMNS = ("answer_faithfulness", "relied_faithfulness")
SPLIT_VALUES = ("unsupported_claim_rate.positions", "unsupported_claim_rate.summary")


def _is_stale(details: Mapping[str, Any]) -> bool:
    """Stored sentence labels that the present prompt did not make."""
    return "labels" in details and details.get("prompt") != sentence_prompt_id()


async def rescore_run(directory: Path, judge: SentenceJudge | None) -> None:
    """Score one stored run's answer again; a run with a grader keeps its assertion decisions."""
    path = directory / "scores.json"
    scores = json.loads(path.read_text(encoding="utf-8"))
    view = CaseView.model_validate_json((directory / "caseview.json").read_text(encoding="utf-8"))
    results: list[MetricResult] = [relied_faithfulness(view)]
    if judge is not None:
        results.append(await answer_faithfulness(view, judge))
    if _is_stale(scores["details"].get(ANSWER, {})):
        scores["values"] = {k: v for k, v in scores["values"].items() if k.split(".")[0] != ANSWER}
        scores["details"].pop(ANSWER, None)
    for result in results:
        scores["values"] |= result.values
        scores["details"][result.name] = result.details
    stored = scores["details"].get("unsupported_claim_rate", {})
    if not stored.get("assertions_classified"):  # else the grader's decisions are needed again
        values = unsupported_claim_rate(view).values
        scores["values"] |= {name: values[name] for name in SPLIT_VALUES}
    _write_json(path, scores)


async def rescore_experiment(directory: Path, judge: SentenceJudge | None = None) -> dict[str, Any]:
    """Every finished run, one after the other (a spending cap stops between runs, and the
    judge's finished calls are cached), then the summary files and the ``results.csv`` row."""
    spec = json.loads((directory / "experiment.json").read_text(encoding="utf-8"))
    runs = sorted(p.parent for p in (directory / "runs").glob("*/scores.json"))
    for run in runs:
        await rescore_run(run, judge)
    summary = summarise(
        ExperimentSpec(
            experiment_id=spec["experiment_id"],
            profile=spec["profile"],
            kind=spec["kind"],
            split=spec["split"],
            item_ids=tuple(spec["item_ids"]),
            seeds=tuple(spec["seeds"]),
        ),
        directory,
    )
    summary["spec"] = spec  # the grader as stored
    _write_json(directory / "summary.json", summary)
    (directory / "summary.md").write_text(
        f"# {spec['experiment_id']}\n\n{summary_table(summary)}\n", encoding="utf-8"
    )
    _update_row(directory.parent / RESULTS_TABLE, spec["experiment_id"], summary)
    return summary


def _update_row(path: Path, experiment_id: str, summary: Mapping[str, Any]) -> None:
    """Fill the new columns of one existing row, and leave the rest of the table as it is."""
    if not path.exists():
        return
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    at = fields.index("citation_faithfulness") + 1
    for name in reversed(NEW_COLUMNS):
        if name not in fields:
            fields.insert(at, name)
    for row in rows:
        if row["experiment_id"] == experiment_id:
            for name in NEW_COLUMNS:
                agg = summary["aggregate"].get(name)
                row[name] = "" if agg is None else f"{agg['mean']:.6g}"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
