"""Where the answers go wrong, traced through the stored test runs (PLAN 10.5).

    uv run scripts/error_analysis.py
        Markdown tables for B1, B2, juris_full and juris_v2 on the 42 test items
    uv run scripts/error_analysis.py --sample eval/errors/sample.json
        also write the fixed sample of failures that was read and categorised by hand, and
        count the categories in eval/errors/categories.json (--list prints every row)

No model call. Three kinds of failure are counted, each from the scores of the run:

- a gold authority the final analysis does not rely on, traced to where it was lost: never
  retrieved, retrieved but cited by no claim, or cited by a claim and then left out;
- a gold key point the grader found missing or only partly covered;
- a cited sentence of the final summary that the answer judge did not find fully supported.
"""

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from juris.eval.juris_eval import load_split
from juris.eval.runner import RESULTS_DIR

SYSTEMS = {
    "B1": "b1-test-n42-s1-main",
    "B2": "b2-test-n42-s1-main",
    "juris_full": "juris_full-test-n42-s1-main",
    "juris_v2": "juris_v2-test-n42-s1-main",
}
LOST = ("not retrieved", "retrieved, cited by no claim", "cited by a claim, left out")
SAMPLE_SEED = 20261213
SENTENCES_PER_SYSTEM = 10
KEY_POINTS_PER_SYSTEM = 5


def _runs(experiment: Path) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """Item ID -> (score details, case view)."""
    out = {}
    for run in sorted((experiment / "runs").iterdir()):
        scores = json.loads((run / "scores.json").read_text(encoding="utf-8"))
        view = json.loads((run / "caseview.json").read_text(encoding="utf-8"))
        out[scores["item_id"]] = (scores["details"], view)
    return out


def trace_authority(doc_id: str, view: dict[str, Any]) -> tuple[str, str]:
    """Where a gold judgment missing from the analysis was lost, and a note on how."""
    evidence = {e["id"] for e in view["evidence"].values() if e["document_id"] == doc_id}
    if not evidence:
        return LOST[0], ""
    claims = {
        c["claim_id"]
        for a in view["arguments"].values()
        for c in a["citations"]
        if c["evidence_id"] in evidence
    }
    if not claims:
        return LOST[1], ""
    statuses = Counter(view["claims"][c]["status"] for c in claims if c in view["claims"])
    return LOST[2], ", ".join(f"{n} {s}" for s, n in sorted(statuses.items()))


def authorities_table(
    runs: dict[str, dict[str, tuple[dict[str, Any], dict[str, Any]]]], gold: dict[str, Any]
) -> str:
    rows = [
        "| System | Gold judgments | Missing | " + " | ".join(LOST) + " |",
        "|---|---|---|" + "---|" * len(LOST),
    ]
    notes = []
    for name, by_item in runs.items():
        total, where, statuses = 0, Counter[str](), Counter[str]()
        for item_id, (details, view) in by_item.items():
            item = gold[item_id]
            total += len(
                {a.doc_id for a in item.gold_supporting_authorities}
                | {a.doc_id for a in item.gold_contrary_authorities}
            )
            recall = details["authority_recall"]
            for doc_id in set(recall["missing_supporting"]) | set(recall["missing_contrary"]):
                lost, note = trace_authority(doc_id, view)
                where[lost] += 1
                for part in filter(None, note.split(", ")):
                    count, status = part.split(" ", 1)
                    statuses[status] += int(count)
        missing = sum(where.values())
        rows.append(
            f"| {name} | {total} | {missing} | " + " | ".join(str(where[k]) for k in LOST) + " |"
        )
        if statuses:
            notes.append(
                f"- {name}, claims citing a judgment that was then left out: "
                + ", ".join(f"{n} {s}" for s, n in statuses.most_common())
            )
    return "\n".join([*rows, "", *notes])


def counts_table(
    runs: dict[str, dict[str, tuple[dict[str, Any], dict[str, Any]]]],
    metric: str,
    field: str,
    key: str,
    order: tuple[str, ...],
) -> str:
    rows = ["| System | " + " | ".join(order) + " | Total |", "|---|" + "---|" * (len(order) + 1)]
    for name, by_item in runs.items():
        seen = Counter[str]()
        for details, _ in by_item.values():
            seen.update(j[key] for j in details[metric].get(field, []) if j[key] in order)
        total = sum(seen.values())
        cells = [f"{seen[k]} ({100 * seen[k] / total:.0f}%)" for k in order]
        rows.append(f"| {name} | " + " | ".join(cells) + f" | {total} |")
    return "\n".join(rows)


def sample(
    runs: dict[str, dict[str, tuple[dict[str, Any], dict[str, Any]]]],
) -> list[dict[str, Any]]:
    """A fixed draw of failures to read: per system, cited summary sentences not fully
    supported and key points judged missing."""
    rng = random.Random(SAMPLE_SEED)
    out: list[dict[str, Any]] = []
    for name, by_item in runs.items():
        sentences, points = [], []
        for item_id, (details, _) in sorted(by_item.items()):
            for row in details["answer_faithfulness"].get("labels", []):
                if row["label"] not in ("supports", "nothing_to_check"):
                    sentences.append(
                        {
                            "system": name,
                            "item": item_id,
                            "kind": "sentence",
                            "label": row["label"],
                            "text": row["text"],
                            "reason": row["reason"],
                        }
                    )
            for row in details["key_point_coverage"].get("judgements", []):
                if row["verdict"] == "missing":
                    points.append(
                        {
                            "system": name,
                            "item": item_id,
                            "kind": "key_point",
                            "label": "missing",
                            "text": row["key_point"],
                            "reason": row["reason"],
                        }
                    )
        out += rng.sample(sentences, min(SENTENCES_PER_SYSTEM, len(sentences)))
        out += rng.sample(points, min(KEY_POINTS_PER_SYSTEM, len(points)))
    for number, row in enumerate(out, start=1):
        row["id"] = f"F-{number:02d}"
    return out


def categories_table(rows: list[dict[str, Any]], labels: dict[str, dict[str, str]]) -> str:
    """Counts of the hand categories, per kind of failure and system."""
    out = []
    for kind in ("sentence", "key_point"):
        mine = [r for r in rows if r["kind"] == kind]
        names = sorted(
            {labels[r["id"]]["category"] for r in mine},
            key=lambda c: -sum(labels[r["id"]]["category"] == c for r in mine),
        )
        out += [
            f"\n{kind}:\n",
            "| Category | " + " | ".join(SYSTEMS) + " | Total |",
            "|---|" + "---|" * (len(SYSTEMS) + 1),
        ]
        for name in names:
            cells = [
                sum(labels[r["id"]]["category"] == name and r["system"] == s for r in mine)
                for s in SYSTEMS
            ]
            out.append(f"| {name} | " + " | ".join(map(str, cells)) + f" | {sum(cells)} |")
    return "\n".join(out)


def list_table(rows: list[dict[str, Any]], labels: dict[str, dict[str, str]]) -> str:
    out = ["| ID | System | Item | Failure | Category | Note |", "|---|---|---|---|---|---|"]
    for r in rows:
        label = labels[r["id"]]
        kind = "key point missing" if r["kind"] == "key_point" else r["label"]
        out.append(
            f"| {r['id']} | {r['system']} | {r['item']} | {kind} | {label['category']} "
            f"| {label['note']} |"
        )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    ap.add_argument("--sample", type=Path, help="write the sample of failures to read here")
    ap.add_argument("--categories", type=Path, default=Path("eval/errors/categories.json"))
    ap.add_argument("--list", action="store_true", help="print every categorised failure")
    args = ap.parse_args(argv)

    gold = {item.id: item for item in load_split("test")}
    runs = {name: _runs(args.results_dir / e) for name, e in SYSTEMS.items()}
    print("## Gold judgments missing from the final analysis\n")
    print(authorities_table(runs, gold))
    print("\n## Gold key points\n")
    print(
        counts_table(
            runs,
            "key_point_coverage",
            "judgements",
            "verdict",
            ("covered", "partially", "missing"),
        )
    )
    print("\n## Cited sentences of the final summary\n")
    print(
        counts_table(
            runs,
            "answer_faithfulness",
            "labels",
            "label",
            ("supports", "partially_supports", "does_not_support", "contradicts"),
        )
    )
    if args.sample:
        rows = sample(runs)
        args.sample.parent.mkdir(parents=True, exist_ok=True)
        args.sample.write_text(
            json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"\nsample: {len(rows)} failures -> {args.sample}")
        if args.categories.exists():
            labels = json.loads(args.categories.read_text(encoding="utf-8"))["categories"]
            print("\n## Categories of the sampled failures (labelled by hand)")
            print(categories_table(rows, labels))
            if args.list:
                print("\n" + list_table(rows, labels))
    return 0


if __name__ == "__main__":
    sys.exit(main())
