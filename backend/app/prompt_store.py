from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PromptStore:
    agent_system: str
    evidence_system: str
    synthesis_system: str
    claim_system: str
    versions: dict[str, str]

    @classmethod
    def load(cls, directory: Path) -> "PromptStore":
        names = {
            "agent": "agent.md",
            "evidence_verifier": "evidence_verifier.md",
            "answer_synthesizer": "answer_synthesizer.md",
            "claim_verifier": "claim_verifier.md",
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
            evidence_system=loaded["evidence_verifier"],
            synthesis_system=loaded["answer_synthesizer"],
            claim_system=loaded["claim_verifier"],
            versions={
                "agent": "agent-v1",
                "evidence_verifier": "evidence-verifier-v1",
                "answer_synthesizer": "answer-synthesizer-v1",
                "claim_verifier": "claim-verifier-v1",
            },
        )
