from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PromptStore:
    agent_system: str
    agent_answer_system: str
    final_auditor_system: str
    versions: dict[str, str]

    @classmethod
    def load(cls, directory: Path) -> "PromptStore":
        names = {
            "agent": "agent.md",
            "agent_answer": "agent_answer.md",
            "final_auditor": "final_auditor.md",
        }
        loaded: dict[str, str] = {}
        for key, filename in names.items():
            path = directory / filename
            try:
                loaded[key] = path.read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise RuntimeError(f"Unable to read prompt file {path}") from exc
        return cls(
            agent_system=loaded["agent"],
            agent_answer_system=loaded["agent_answer"],
            final_auditor_system=loaded["final_auditor"],
            versions={
                "agent": "agent-v2",
                "agent_answer": "agent-answer-v1",
                "final_auditor": "final-auditor-v1",
            },
        )
