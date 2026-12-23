from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.container import build_services  # noqa: E402
from app.evaluation.runner import seed_demo_documents  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed the demo knowledge base.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete the configured SQLite database (and WAL/SHM files) before seeding.",
    )
    args = parser.parse_args()

    settings = get_settings()
    db_path = settings.resolved_database_path
    if args.reset:
        for path in [
            db_path,
            Path(str(db_path) + "-wal"),
            Path(str(db_path) + "-shm"),
        ]:
            if path.exists():
                path.unlink()
                print(f"removed {path}")
    if not settings.deepseek_api_key or not settings.zhipu_api_key:
        print(
            "Missing DEEPSEEK_API_KEY or ZHIPU_API_KEY. "
            "Copy .env.example to .env and configure both keys before seeding.",
            file=sys.stderr,
        )
        return 2

    services = build_services(settings)
    result = seed_demo_documents(services, ROOT / "data" / "demo_docs")
    print(f"database: {db_path}")
    print(f"snapshot: {result.snapshot_id}")
    for document in result.documents:
        print(
            f"{document.name}: version={document.doc_version}, "
            f"chunks={document.chunk_count}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
