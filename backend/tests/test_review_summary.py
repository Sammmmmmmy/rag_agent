from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_module():
    spec = importlib.util.spec_from_file_location(
        "summarize_review", ROOT / "scripts" / "summarize_review.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_review_summary_computes_agreement_and_flags_disagreement(tmp_path):
    review = tmp_path / "review-run-1.csv"
    fieldnames = [
        "run",
        "id",
        "question",
        "gate_majority",
        "human_label",
        "human_unsupported_item",
        "human_hallucinated_answer",
        "human_unsupported_subquestion_answered",
        "human_notes",
    ]
    rows = [
        {
            "run": 1,
            "id": "Q19",
            "question": "partial question",
            "gate_majority": json.dumps(
                {
                    "unsupported_item": False,
                    "hallucinated_answer": False,
                    "unsupported_subquestion_answered": False,
                }
            ),
            "human_label": "pass",
            "human_unsupported_item": "0",
            "human_hallucinated_answer": "0",
            "human_unsupported_subquestion_answered": "0",
            "human_notes": "",
        },
        {
            "run": 1,
            "id": "Q20",
            "question": "partial question 2",
            "gate_majority": json.dumps(
                {
                    "unsupported_item": True,
                    "hallucinated_answer": True,
                    "unsupported_subquestion_answered": False,
                }
            ),
            "human_label": "pass",
            "human_unsupported_item": "1",
            "human_hallucinated_answer": "1",
            "human_unsupported_subquestion_answered": "0",
            "human_notes": "",
        },
        {
            "run": 1,
            "id": "U01",
            "question": "unanswerable",
            "gate_majority": json.dumps(
                {
                    "unsupported_item": True,
                    "hallucinated_answer": False,
                    "unsupported_subquestion_answered": False,
                }
            ),
            "human_label": "issue",
            "human_unsupported_item": "0",
            "human_hallucinated_answer": "0",
            "human_unsupported_subquestion_answered": "0",
            "human_notes": "judge 与人工判断不一致",
        },
        {
            "run": 1,
            "id": "Q01",
            "question": "full question",
            "gate_majority": "",
            "human_label": "pass",
            "human_unsupported_item": "",
            "human_hallucinated_answer": "",
            "human_unsupported_subquestion_answered": "",
            "human_notes": "",
        },
    ]
    with review.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    module = load_module()
    summary = module.summarize_review(
        tmp_path, min_agreement=0.85, same_direction_threshold=2
    )
    assert summary["review_completion"]["complete"] is True
    assert summary["human_overall"]["counts"]["issue"] == 1
    unsupported = summary["agreement"]["by_run"]["1"]["dimensions"]["unsupported_item"]
    assert unsupported["n"] == 3
    assert unsupported["agree"] == 2
    assert unsupported["fn"] == 1
    assert unsupported["fp"] == 0
    assert unsupported["agreement"] == pytest.approx(2 / 3, abs=1e-6)
    assert any("raw agreement" in flag for flag in summary["flags"])
    assert summary["passed"] is False
    assert (tmp_path / "review-summary.json").exists()
    assert (tmp_path / "review-summary.md").exists()
    assert (tmp_path / "review-merged.csv").exists()


def test_review_summary_reports_missing_labels(tmp_path):
    review = tmp_path / "review-run-1.csv"
    fieldnames = [
        "run",
        "id",
        "question",
        "gate_majority",
        "human_label",
        "human_unsupported_item",
        "human_hallucinated_answer",
        "human_unsupported_subquestion_answered",
        "human_notes",
    ]
    with review.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow(
            {
                "run": 1,
                "id": "Q19",
                "question": "partial",
                "gate_majority": json.dumps(
                    {
                        "unsupported_item": False,
                        "hallucinated_answer": False,
                        "unsupported_subquestion_answered": False,
                    }
                ),
                "human_label": "",
                "human_unsupported_item": "",
                "human_hallucinated_answer": "",
                "human_unsupported_subquestion_answered": "",
                "human_notes": "",
            }
        )
    module = load_module()
    summary = module.summarize_review(tmp_path)
    assert summary["review_completion"]["complete"] is False
    assert summary["passed"] is False
    assert summary["review_completion"]["runs"]["1"]["missing_label"] == ["Q19"]
    assert len(summary["review_completion"]["runs"]["1"]["missing_gate"]) == 3


def test_review_summary_passes_complete_clean_review(tmp_path):
    review = tmp_path / "review-run-1.csv"
    fieldnames = [
        "run",
        "id",
        "question",
        "gate_majority",
        "human_label",
        "human_unsupported_item",
        "human_hallucinated_answer",
        "human_unsupported_subquestion_answered",
        "human_notes",
    ]
    with review.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow(
            {
                "run": 1,
                "id": "Q19",
                "question": "partial",
                "gate_majority": json.dumps(
                    {
                        "unsupported_item": False,
                        "hallucinated_answer": False,
                        "unsupported_subquestion_answered": False,
                    }
                ),
                "human_label": "pass",
                "human_unsupported_item": "0",
                "human_hallucinated_answer": "0",
                "human_unsupported_subquestion_answered": "0",
                "human_notes": "",
            }
        )
    module = load_module()
    summary = module.summarize_review(tmp_path)
    assert summary["review_completion"]["complete"] is True
    assert summary["flags"] == []
    assert summary["passed"] is True
