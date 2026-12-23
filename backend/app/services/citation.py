from __future__ import annotations

from dataclasses import dataclass, field

from ..schemas import AgentFinalAnswer
from .retrieval import ChunkRecord


@dataclass(frozen=True)
class ValidatedCitation:
    chunk_id: str
    doc_id: str
    doc_name: str
    heading_path: list[str]
    quote: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class ValidatedAnswerItem:
    id: str
    text: str
    block_index: int
    block_type: str
    hit_ids: list[str]
    citations: list[ValidatedCitation]


@dataclass
class AnswerItemValidationOutcome:
    items: list[ValidatedAnswerItem] = field(default_factory=list)
    dropped_items: list[dict] = field(default_factory=list)
    invalid_hit_refs: list[dict] = field(default_factory=list)


def validate_agent_answer(
    final_answer: AgentFinalAnswer,
    hits_by_id: dict[str, ChunkRecord],
) -> AnswerItemValidationOutcome:
    """Validate that every final answer item cites an actual retrieval hit.

    Citations are hit-level: one retrieval hit is one citation source, and its
    quote is the original chunk content. No second model re-splits the chunk
    into smaller quotes.
    """

    outcome = AnswerItemValidationOutcome()
    item_number = 0
    seen_invalid: set[tuple[str, str]] = set()
    for block_index, block in enumerate(final_answer.blocks):
        for item_index, item in enumerate(block.items):
            item_number += 1
            item_id = f"a{item_number}"
            text = item.text.strip()
            if not text:
                outcome.dropped_items.append(
                    {
                        "item_id": item_id,
                        "text": item.text,
                        "reason": "EMPTY_ITEM",
                    }
                )
                continue

            hit_ids: list[str] = []
            citations: list[ValidatedCitation] = []
            seen_hits: set[str] = set()
            for hit_id in item.hit_ids:
                hit_id = hit_id.strip()
                if not hit_id or hit_id in seen_hits:
                    continue
                seen_hits.add(hit_id)
                chunk = hits_by_id.get(hit_id)
                if chunk is None:
                    key = (item_id, hit_id)
                    if key not in seen_invalid:
                        seen_invalid.add(key)
                        outcome.invalid_hit_refs.append(
                            {
                                "item_id": item_id,
                                "hit_id": hit_id,
                                "reason": "HIT_NOT_RETRIEVED",
                            }
                        )
                    continue
                hit_ids.append(hit_id)
                citations.append(
                    ValidatedCitation(
                        chunk_id=chunk.chunk_id,
                        doc_id=chunk.doc_id,
                        doc_name=chunk.doc_name,
                        heading_path=list(chunk.heading_path),
                        quote=chunk.content,
                        char_start=chunk.char_start,
                        char_end=chunk.char_end,
                    )
                )
            if not citations:
                outcome.dropped_items.append(
                    {
                        "item_id": item_id,
                        "text": text,
                        "reason": "NO_RETRIEVED_HIT",
                        "block_index": block_index,
                        "item_index": item_index,
                    }
                )
                continue
            outcome.items.append(
                ValidatedAnswerItem(
                    id=item_id,
                    text=text,
                    block_index=block_index,
                    block_type=block.type,
                    hit_ids=hit_ids,
                    citations=citations,
                )
            )
    return outcome
