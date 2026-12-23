#!/usr/bin/env python3
"""Merge completed human-review CSVs and compute judge-human agreement.

Human review labels
-------------------
- ``human_label``: ``pass`` / ``issue`` / ``uncertain`` — overall review result
  for the row.
- ``human_unsupported_item``,
  ``human_hallucinated_answer``,
  ``human_unsupported_subquestion_answered``: ``0`` / ``1`` / ``uncertain`` —
  required for rows that have a non-null ``gate_majority``. These three labels
  mirror the gate judge dimensions. The script compares them with the gate
  majority and computes raw agreement and Cohen's kappa.

The runner creates ``review-run-<n>.csv`` with these columns empty. After the
reviewer fills them, run this script against the evaluation output directory.
It writes ``review-merged.csv``, ``review-summary.json`` and
``review-summary.md``. It does not modify the input CSVs.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GATE_DIMENSIONS = (
    "unsupported_item",
    "hallucinated_answer",
    "unsupported_subquestion_answered",
)
GATE_COLUMNS = {
    "unsupported_item": "human_unsupported_item",
    "hallucinated_answer": "human_hallucinated_answer",
    "unsupported_subquestion_answered": "human_unsupported_subquestion_answered",
}
OVERALL_VALUES = {
    "pass": "pass",
    "ok": "pass",
    "通过": "pass",
    "一致": "pass",
    "无问题": "pass",
    "issue": "issue",
    "fail": "issue",
    "有问题": "issue",
    "不一致": "issue",
    "问题": "issue",
    "uncertain": "uncertain",
    "不确定": "uncertain",
    "待定": "uncertain",
    "?": "uncertain",
}
TRUE_VALUES = {"1", "true", "yes", "y", "是", "有"}
FALSE_VALUES = {"0", "false", "no", "n", "否", "无"}
UNCERTAIN_VALUES = {"uncertain", "不确定", "待定", "?"}


@dataclass
class Observation:
    run: int
    question_id: str
    question: str
    dimension: str
    judge: bool
    human: bool | None
    human_state: str
    human_label: str
    notes: str


def _norm_overall(value: str | None) -> str:
    raw = (value or "").strip().lower()
    return OVERALL_VALUES.get(raw, raw)


def _norm_gate(value: str | None) -> tuple[bool | None, str]:
    raw = (value or "").strip().lower()
    if not raw:
        return None, "missing"
    if raw in TRUE_VALUES:
        return True, "valid"
    if raw in FALSE_VALUES:
        return False, "valid"
    if raw in UNCERTAIN_VALUES:
        return None, "uncertain"
    return None, "invalid"


def _bool_cell(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


def _json_cell(value: str | None) -> Any:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def _load_report(input_dir: Path) -> dict[str, Any] | None:
    path = input_dir / "report.json"
    if not path.is_file():
        return None
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {
        "baseline_passed": report.get("baseline_passed"),
        "runs": report.get("metadata", {}).get("runs"),
        "eval_set_version": report.get("metadata", {}).get("eval_set_version"),
        "generated_at": report.get("metadata", {}).get("generated_at"),
    }


def _load_rows(input_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    paths = sorted(input_dir.glob("review-run-*.csv"))
    rows: list[dict[str, Any]] = []
    files: list[str] = []
    for path in paths:
        files.append(path.name)
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                row["_source_file"] = path.name
                rows.append(row)
    return rows, files


def _agreement(observations: list[Observation]) -> dict[str, Any]:
    valid = [
        item
        for item in observations
        if item.human_state == "valid" and item.human is not None
    ]
    n = len(valid)
    if not n:
        return {
            "n": 0,
            "agree": 0,
            "agreement": None,
            "kappa": None,
            "tp": 0,
            "tn": 0,
            "fp": 0,
            "fn": 0,
            "uncertain": sum(1 for item in observations if item.human_state == "uncertain"),
            "invalid": sum(1 for item in observations if item.human_state == "invalid"),
        }
    tp = sum(1 for item in valid if item.judge and item.human)
    tn = sum(1 for item in valid if not item.judge and not item.human)
    fp = sum(1 for item in valid if not item.judge and item.human)
    fn = sum(1 for item in valid if item.judge and not item.human)
    agree = tp + tn
    po = agree / n
    pe = (
        ((tn + fp) * (tn + fn) + (tp + fn) * (tp + fp)) / (n * n)
    )
    kappa = None if abs(1.0 - pe) < 1e-12 else (po - pe) / (1.0 - pe)
    return {
        "n": n,
        "agree": agree,
        "agreement": round(po, 6),
        "kappa": None if kappa is None else round(kappa, 6),
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "uncertain": sum(1 for item in observations if item.human_state == "uncertain"),
        "invalid": sum(1 for item in observations if item.human_state == "invalid"),
    }


def _dimension_stats(observations: list[Observation]) -> dict[str, Any]:
    stats: dict[str, Any] = {}
    for dimension in GATE_DIMENSIONS:
        stats[dimension] = _agreement(
            [item for item in observations if item.dimension == dimension]
        )
    return stats


def _evaluate(
    rows: list[dict[str, Any]],
    *,
    min_agreement: float,
    same_direction_threshold: int,
) -> tuple[list[Observation], dict[str, Any], list[str], dict[str, Any], dict[str, Any]]:
    observations: list[Observation] = []
    completion_runs: dict[int, dict[str, list[str]]] = {}
    human_overall = Counter()
    human_issue_rows: list[dict[str, Any]] = []
    invalid_rows: list[dict[str, Any]] = []
    for row in rows:
        run = int(str(row.get("run") or "0"))
        run_key = str(run)
        completion_runs.setdefault(run, {"missing_label": [], "missing_gate": [], "invalid": [], "uncertain": []})
        question_id = str(row.get("id") or "")
        question = str(row.get("question") or "")
        overall = _norm_overall(row.get("human_label"))
        if not overall:
            completion_runs[run]["missing_label"].append(question_id)
        elif overall not in {"pass", "issue", "uncertain"}:
            completion_runs[run]["invalid"].append(f"{question_id}:human_label={row.get('human_label')!r}")
        else:
            human_overall[overall] += 1
            if overall in {"issue", "uncertain"}:
                human_issue_rows.append(
                    {
                        "run": run,
                        "id": question_id,
                        "question": question,
                        "human_label": overall,
                        "human_notes": str(row.get("human_notes") or ""),
                    }
                )

        gate = _json_cell(row.get("gate_majority"))
        if not isinstance(gate, dict):
            for dimension, column in GATE_COLUMNS.items():
                if (row.get(column) or "").strip():
                    completion_runs[run]["invalid"].append(
                        f"{question_id}:{column} filled but gate_majority is empty"
                    )
            continue

        for dimension, column in GATE_COLUMNS.items():
            human, state = _norm_gate(row.get(column))
            if state == "missing":
                completion_runs[run]["missing_gate"].append(f"{question_id}:{dimension}")
            elif state == "invalid":
                completion_runs[run]["invalid"].append(
                    f"{question_id}:{column}={row.get(column)!r}"
                )
            elif state == "uncertain":
                completion_runs[run]["uncertain"].append(f"{question_id}:{dimension}")
            observations.append(
                Observation(
                    run=run,
                    question_id=question_id,
                    question=question,
                    dimension=dimension,
                    judge=bool(gate.get(dimension)),
                    human=human,
                    human_state=state,
                    human_label=overall,
                    notes=str(row.get("human_notes") or ""),
                )
            )

    labels = {
        "human_label": "pass|issue|uncertain (overall review result; required for every review row)",
        "gate_labels": "0|1|uncertain for unsupported_item / hallucinated_answer / unsupported_subquestion_answered (required when gate_majority is present)",
    }
    completion = {}
    for run, counts in sorted(completion_runs.items()):
        completion[str(run)] = {
            **counts,
            "complete": not counts["missing_label"] and not counts["invalid"],
            "gate_uncertain": len(counts["uncertain"]),
        }
    agreement_flags: list[str] = []
    by_run: dict[str, Any] = {}
    for run in sorted({item.run for item in observations}):
        run_observations = [item for item in observations if item.run == run]
        dimensions = _dimension_stats(run_observations)
        pooled = _agreement(run_observations)
        by_run[str(run)] = {"dimensions": dimensions, "pooled": pooled}
        for dimension, stats in dimensions.items():
            if stats["n"] == 0:
                continue
            if stats["agreement"] is not None and stats["agreement"] < min_agreement:
                agreement_flags.append(
                    f"run {run} / {dimension}: raw agreement {stats['agreement']:.3f} < {min_agreement:.2f}"
                )
            if stats["fp"] >= same_direction_threshold:
                agreement_flags.append(
                    f"run {run} / {dimension}: {stats['fp']} judge-negative/human-positive disagreements (>= {same_direction_threshold})"
                )
            if stats["fn"] >= same_direction_threshold:
                agreement_flags.append(
                    f"run {run} / {dimension}: {stats['fn']} judge-positive/human-negative disagreements (>= {same_direction_threshold})"
                )
    combined_observations = observations
    combined = {
        "dimensions": _dimension_stats(combined_observations),
        "pooled": _agreement(combined_observations),
    }
    for dimension, stats in combined["dimensions"].items():
        if stats["n"] == 0:
            continue
        if stats["agreement"] is not None and stats["agreement"] < min_agreement:
            agreement_flags.append(
                f"combined / {dimension}: raw agreement {stats['agreement']:.3f} < {min_agreement:.2f}"
            )
        if stats["fp"] >= same_direction_threshold:
            agreement_flags.append(
                f"combined / {dimension}: {stats['fp']} judge-negative/human-positive disagreements (>= {same_direction_threshold})"
            )
        if stats["fn"] >= same_direction_threshold:
            agreement_flags.append(
                f"combined / {dimension}: {stats['fn']} judge-positive/human-negative disagreements (>= {same_direction_threshold})"
            )

    summary = {
        "rules": {
            "min_agreement": min_agreement,
            "same_direction_threshold": same_direction_threshold,
        },
        "label_guide": labels,
        "review_completion": {
            "runs": completion,
            "complete": all(item["complete"] for item in completion.values()),
        },
        "human_overall": {
            "counts": dict(human_overall),
            "issue_or_uncertain": human_issue_rows,
        },
        "agreement": {"by_run": by_run, "combined": combined},
        "flags": agreement_flags,
        "passed": (
            all(item["complete"] for item in completion.values())
            and not agreement_flags
            and not any(item["human_state"] == "uncertain" for item in observations)
            and not human_issue_rows
        ),
    }
    return observations, summary, agreement_flags, completion, {
        "human_overall": human_overall,
        "human_issue_rows": human_issue_rows,
        "invalid_rows": invalid_rows,
    }


def _render_markdown(
    summary: dict[str, Any],
    report: dict[str, Any] | None,
    input_dir: Path,
    output_dir: Path,
) -> str:
    lines: list[str] = []
    lines.append("# 人工复核汇总与 judge-人工一致性")
    lines.append("")
    lines.append(f"- 输入目录：`{input_dir}`")
    lines.append(f"- 输出目录：`{output_dir}`")
    lines.append(f"- 生成时间（UTC）：{summary['generated_at']}")
    lines.append(f"- 结论：**{'通过' if summary['passed'] else '未通过/需复核'}**")
    if report:
        lines.append(f"- 自动基线结论：`{report.get('baseline_passed')}`")
        lines.append(f"- 评测集版本：`{report.get('eval_set_version')}`")
    lines.append("")
    lines.append("## 复核完成情况")
    lines.append("")
    lines.append("| Run | 缺少整体标签 | 缺少门禁标签 | 非法标签 | 不确定标签 | 完成 |")
    lines.append("| --- | ---: | ---: | ---: | ---: | --- |")
    for run, item in summary["review_completion"]["runs"].items():
        lines.append(
            f"| {run} | {len(item['missing_label'])} | {len(item['missing_gate'])} | "
            f"{len(item['invalid'])} | {item['gate_uncertain']} | {'是' if item['complete'] else '否'} |"
        )
    if not summary["review_completion"]["complete"]:
        for run, item in summary["review_completion"]["runs"].items():
            if item["missing_label"]:
                lines.append("")
                lines.append(f"Run {run} 缺少整体标签：{', '.join(item['missing_label'])}")
            if item["missing_gate"]:
                lines.append("")
                lines.append(f"Run {run} 缺少门禁标签：{', '.join(item['missing_gate'])}")
            if item["invalid"]:
                lines.append("")
                lines.append(f"Run {run} 非法标签：{', '.join(item['invalid'])}")
    lines.append("")
    lines.append("## 人工整体复核")
    lines.append("")
    counts = summary["human_overall"]["counts"]
    lines.append(
        f"- pass：{counts.get('pass', 0)}；issue：{counts.get('issue', 0)}；uncertain：{counts.get('uncertain', 0)}"
    )
    for item in summary["human_overall"]["issue_or_uncertain"]:
        lines.append(
            f"- Run {item['run']} · {item['id']} · {item['human_label']}：{item['question']}"
            + (f"（{item['human_notes']}）" if item["human_notes"] else "")
        )
    lines.append("")
    lines.append("## 硬门禁 judge-人工一致性")
    lines.append("")
    lines.append("| 范围 | 维度 | n | 一致 | 原始一致率 | Cohen's κ | TN | FP | FN | TP |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for label, stats in [
        (f"Run {run}", item) for run, item in summary["agreement"]["by_run"].items()
    ] + [("合并", summary["agreement"]["combined"])]:
        for dimension, item in stats["dimensions"].items():
            if item["n"] == 0:
                continue
            lines.append(
                f"| {label} | {dimension} | {item['n']} | {item['agree']} | "
                f"{item['agreement']:.3f} | {item['kappa'] if item['kappa'] is not None else 'n/a'} | "
                f"{item['tn']} | {item['fp']} | {item['fn']} | {item['tp']} |"
            )
    lines.append("")
    lines.append(
        "说明：FP = judge 判否、人工判是；FN = judge 判是、人工判否。"
        "同一方向分歧达到阈值或原始一致率低于阈值时，先修 judge rubric 并重跑，不能把人工标签反向用于降低硬门禁。"
    )
    lines.append("")
    lines.append("## 分歧案例")
    lines.append("")
    disagreements = [
        item
        for item in summary["observations"]
        if item["human_state"] == "valid" and item["human"] != item["judge"]
    ]
    if not disagreements:
        lines.append("无。")
    else:
        for item in disagreements:
            lines.append(
                f"- Run {item['run']} · {item['id']} · {item['dimension']}："
                f"judge={item['judge']} / human={item['human']} — {item['question']}"
            )
    lines.append("")
    lines.append("## 需要处理的 flag")
    lines.append("")
    if not summary["flags"]:
        lines.append("无。")
    else:
        for flag in summary["flags"]:
            lines.append(f"- {flag}")
    lines.append("")
    return "\n".join(lines)


def summarize_review(
    input_dir: Path,
    *,
    output_dir: Path | None = None,
    min_agreement: float = 0.85,
    same_direction_threshold: int = 2,
) -> dict[str, Any]:
    input_dir = input_dir.resolve()
    output_dir = (output_dir or input_dir).resolve()
    rows, files = _load_rows(input_dir)
    if not rows:
        raise FileNotFoundError(f"no review-run-*.csv rows found in {input_dir}")
    report = _load_report(input_dir)
    observations, summary, flags, completion, meta = _evaluate(
        rows,
        min_agreement=min_agreement,
        same_direction_threshold=same_direction_threshold,
    )
    summary = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "input_files": files,
        "report": report,
        **summary,
    }
    # Include every observation so the Markdown renderer and downstream tools can
    # list disagreements without reading the CSV again.
    summary["observations"] = [
        {
            "run": item.run,
            "id": item.question_id,
            "question": item.question,
            "dimension": item.dimension,
            "judge": item.judge,
            "human": item.human,
            "human_state": item.human_state,
            "human_label": item.human_label,
            "human_notes": item.notes,
        }
        for item in observations
    ]
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "review-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "review-summary.md").write_text(
        _render_markdown(summary, report, input_dir, output_dir),
        encoding="utf-8",
    )
    merged_fields: list[str] = []
    for row in rows:
        for key in row:
            if key != "_source_file" and key not in merged_fields:
                merged_fields.append(key)
    normalized_fields = [
        "human_label_norm",
        "judge_unsupported_item",
        "judge_hallucinated_answer",
        "judge_unsupported_subquestion_answered",
        "human_unsupported_item_norm",
        "human_hallucinated_answer_norm",
        "human_unsupported_subquestion_answered_norm",
        "disagreement_dimensions",
    ]
    merged_fields.extend(field for field in normalized_fields if field not in merged_fields)
    with (output_dir / "review-merged.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=merged_fields)
        writer.writeheader()
        for row in rows:
            gate = _json_cell(row.get("gate_majority"))
            merged = {key: row.get(key, "") for key in merged_fields}
            merged["human_label_norm"] = _norm_overall(row.get("human_label"))
            if isinstance(gate, dict):
                for dimension, column in GATE_COLUMNS.items():
                    merged[f"judge_{dimension}"] = int(bool(gate.get(dimension)))
                    merged[f"{column}_norm"], _ = _norm_gate(row.get(column))
            disagreements = []
            if isinstance(gate, dict):
                for dimension, column in GATE_COLUMNS.items():
                    human, state = _norm_gate(row.get(column))
                    if state == "valid" and human is not None and human != bool(gate.get(dimension)):
                        disagreements.append(dimension)
            merged["disagreement_dimensions"] = "; ".join(disagreements)
            writer.writerow(merged)
    summary["output_files"] = [
        "review-summary.json",
        "review-summary.md",
        "review-merged.csv",
    ]
    (output_dir / "review-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Merge filled review-run-*.csv files and compute judge-human agreement."
    )
    parser.add_argument("--input-dir", required=True, type=Path, help="Evaluation output directory containing review-run-*.csv")
    parser.add_argument("--output-dir", type=Path, default=None, help="Output directory; defaults to --input-dir")
    parser.add_argument("--min-agreement", type=float, default=0.85)
    parser.add_argument("--same-direction-threshold", type=int, default=2)
    args = parser.parse_args()
    try:
        summary = summarize_review(
            args.input_dir,
            output_dir=args.output_dir,
            min_agreement=args.min_agreement,
            same_direction_threshold=args.same_direction_threshold,
        )
    except FileNotFoundError as exc:
        print(f"review summary failed: {exc}")
        return 2
    print(f"report: {summary['output_dir']}/review-summary.md")
    print(f"json:   {summary['output_dir']}/review-summary.json")
    print(f"merged: {summary['output_dir']}/review-merged.csv")
    print(f"passed: {summary['passed']}")
    for flag in summary["flags"]:
        print(f"- {flag}")
    if not summary["review_completion"]["complete"]:
        print("- review labels are incomplete or invalid")
    if any(item["human_state"] == "uncertain" for item in summary["observations"]):
        print("- review contains uncertain gate labels")
    if summary["human_overall"]["issue_or_uncertain"]:
        print("- review contains issue/uncertain overall labels")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
