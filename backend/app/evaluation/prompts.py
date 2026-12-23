from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class EvalPromptStore:
    gate_system: str
    answer_system: str
    support_system: str
    versions: dict[str, str]

    @classmethod
    def load(cls, directory: Path) -> "EvalPromptStore":
        files = {
            "gate": "gate_judge.md",
            "answer": "answer_judge.md",
            "support": "support_judge.md",
        }
        loaded: dict[str, str] = {}
        for key, name in files.items():
            path = directory / name
            try:
                loaded[key] = path.read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise RuntimeError(f"Unable to read eval prompt file {path}") from exc
        return cls(
            gate_system=loaded["gate"],
            answer_system=loaded["answer"],
            support_system=loaded["support"],
            versions={
                "gate_judge": "gate-judge-v1",
                "answer_judge": "answer-judge-v1",
                "support_judge": "support-judge-v1",
            },
        )
