from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.container import build_services  # noqa: E402
from app.evaluation.runner import run_evaluation  # noqa: E402
from app.evaluation.schema import load_eval_set  # noqa: E402
from app.services.clients import DeepSeekChatClient  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the offline RAG evaluation baseline."
    )
    parser.add_argument("--runs", type=int, default=None, help="Number of end-to-end runs.")
    parser.add_argument(
        "--eval-set",
        default=str(ROOT / "data" / "eval" / "rag_eval_set.yaml"),
    )
    parser.add_argument(
        "--docs-dir",
        default=str(ROOT / "data" / "demo_docs"),
    )
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--review-seed", type=int, default=20261223)
    args = parser.parse_args()

    settings = get_settings()
    if not settings.deepseek_api_key or not settings.zhipu_api_key:
        print(
            "Missing DEEPSEEK_API_KEY or ZHIPU_API_KEY. "
            "Copy .env.example to .env and configure both keys before running evaluation.",
            file=sys.stderr,
        )
        return 2

    runs = args.runs if args.runs is not None else settings.eval_runs
    if runs < 1:
        parser.error("--runs must be >= 1")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_dir = (
        Path(args.output_dir)
        if args.output_dir
        else ROOT / "data" / "runtime" / "eval" / timestamp
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    eval_db_path = output_dir / "eval.db"
    eval_settings = settings.model_copy(update={"database_path": str(eval_db_path)})

    eval_set = load_eval_set(args.eval_set)
    services = build_services(eval_settings)
    judge_settings = eval_settings.model_copy(
        update={"deepseek_model": eval_settings.judge_model}
    )
    judge_chat = DeepSeekChatClient(judge_settings)
    report = run_evaluation(
        services,
        eval_set,
        docs_dir=Path(args.docs_dir),
        judge_chat=judge_chat,
        runs=runs,
        output_dir=output_dir,
        review_seed=args.review_seed,
    )
    print(f"report: {output_dir / 'report.md'}")
    print(f"json:   {output_dir / 'report.json'}")
    print(f"baseline passed: {report['baseline_passed']}")
    return 0 if report["baseline_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
