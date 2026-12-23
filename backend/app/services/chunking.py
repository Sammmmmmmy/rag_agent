from __future__ import annotations

import re
from dataclasses import dataclass

from markdown_it import MarkdownIt


@dataclass(frozen=True)
class ChunkDraft:
    order: int
    heading_path: list[str]
    content: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class _Heading:
    level: int
    text: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class _Section:
    heading_path: list[str]
    start: int
    end: int


@dataclass(frozen=True)
class _Unit:
    start: int
    end: int
    atomic: bool


_ATOMIC_MAX_CHARS = 3000


def build_embedding_text(heading_path: list[str], content: str) -> str:
    """Text used for embedding/BM25/rerank; never used as a citation quote."""
    if not heading_path:
        return content
    return "\n".join([*heading_path, content])


def _line_offsets(source: str) -> tuple[list[str], list[int]]:
    lines = source.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    # splitlines() does not include an empty final line for trailing newlines;
    # the accumulated offset still equals len(source).
    return lines, offsets


def _extract_headings(source: str) -> list[_Heading]:
    md = MarkdownIt("commonmark").enable("table")
    tokens = md.parse(source)
    headings: list[_Heading] = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        level = int(token.tag[1:])
        line_map = token.map or [0, 0]
        text = ""
        for inner in tokens[index + 1 :]:
            if inner.type == "heading_close":
                break
            if inner.type == "inline":
                text = inner.content
                break
        headings.append(
            _Heading(
                level=level,
                text=text.strip(),
                start_line=int(line_map[0]),
                end_line=int(line_map[1]),
            )
        )
    return headings


def _trimmed_range(source: str, start: int, end: int) -> tuple[int, int] | None:
    start = max(0, min(start, len(source)))
    end = max(start, min(end, len(source)))
    segment = source[start:end]
    if not segment.strip():
        return None
    left = len(segment) - len(segment.lstrip())
    right = len(segment) - len(segment.rstrip())
    return start + left, end - right


def _sections(source: str, headings: list[_Heading]) -> list[_Section]:
    lines, offsets = _line_offsets(source)
    if not headings:
        trimmed = _trimmed_range(source, 0, len(source))
        return [_Section([], trimmed[0], trimmed[1])] if trimmed else []

    sections: list[_Section] = []
    # Content before the first heading belongs to the document preamble.
    first_start = min(headings[0].start_line, len(lines))
    preamble_end = offsets[first_start] if first_start < len(offsets) else len(source)
    trimmed = _trimmed_range(source, 0, preamble_end)
    if trimmed:
        sections.append(_Section([], trimmed[0], trimmed[1]))

    stack: list[tuple[int, str]] = []
    for index, heading in enumerate(headings):
        while stack and stack[-1][0] >= heading.level:
            stack.pop()
        stack.append((heading.level, heading.text))
        heading_path = [text for _, text in stack]

        next_start_line = (
            headings[index + 1].start_line
            if index + 1 < len(headings)
            else len(lines)
        )
        body_start_line = min(heading.end_line, len(lines))
        body_end_line = min(next_start_line, len(lines))
        if body_end_line <= body_start_line:
            continue
        body_start = offsets[body_start_line]
        body_end = offsets[body_end_line] if body_end_line < len(offsets) else len(source)
        trimmed_body = _trimmed_range(source, body_start, body_end)
        if trimmed_body:
            sections.append(_Section(heading_path, trimmed_body[0], trimmed_body[1]))
    return sections


def _split_blocks(body: str) -> list[_Unit]:
    """Split a section body into blocks, keeping fenced code together.

    Blank lines separate ordinary blocks. A fenced code block keeps its blank
    lines until the closing fence.
    """
    lines = body.splitlines(keepends=True)
    units: list[_Unit] = []
    current_start: int | None = None
    current_end: int | None = None
    in_fence = False
    position = 0

    for line in lines:
        line_start = position
        line_end = position + len(line)
        position = line_end
        stripped = line.strip()
        is_blank = stripped == ""
        fence = stripped.startswith("```") or stripped.startswith("~~~")

        if in_fence:
            if current_start is None:
                current_start = line_start
            current_end = line_end
            if fence:
                in_fence = False
            continue

        if is_blank:
            if current_start is not None and current_end is not None:
                units.append(_Unit(current_start, current_end, _is_atomic(body, current_start, current_end)))
            current_start = None
            current_end = None
            continue

        if current_start is None:
            current_start = line_start
        current_end = line_end
        if fence:
            in_fence = True

    if current_start is not None and current_end is not None:
        units.append(_Unit(current_start, current_end, _is_atomic(body, current_start, current_end)))
    return units


def _is_atomic(body: str, start: int, end: int) -> bool:
    text = body[start:end]
    stripped = text.lstrip()
    if stripped.startswith("```") or stripped.startswith("~~~"):
        return True
    non_empty = [line.strip() for line in text.splitlines() if line.strip()]
    return bool(non_empty) and all(line.startswith("|") for line in non_empty)


def _split_text_ranges(text: str, target: int, maximum: int) -> list[tuple[int, int]]:
    if len(text) <= maximum:
        return [(0, len(text))]
    ranges: list[tuple[int, int]] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + maximum)
        if end < len(text):
            search_from = min(len(text), start + max(target, 1))
            cut = -1
            for index in range(end - 1, search_from - 1, -1):
                if text[index] in "\n。！？!?；;":
                    cut = index + 1
                    break
            if cut > start:
                end = cut
        if end <= start:
            end = min(len(text), start + maximum)
        ranges.append((start, end))
        start = end
    return ranges


def _split_long_unit(body: str, unit: _Unit, target: int, maximum: int) -> list[_Unit]:
    length = unit.end - unit.start
    if length <= maximum:
        return [unit]
    if unit.atomic and length <= _ATOMIC_MAX_CHARS:
        return [unit]
    text = body[unit.start:unit.end]
    limit = _ATOMIC_MAX_CHARS if unit.atomic else maximum
    ranges = _split_text_ranges(text, target, limit)
    return [_Unit(unit.start + start, unit.start + end, unit.atomic) for start, end in ranges]


def _group_units(units: list[_Unit], maximum: int) -> list[tuple[int, int]]:
    groups: list[tuple[int, int]] = []
    current_start: int | None = None
    current_end: int | None = None
    for unit in units:
        unit_length = unit.end - unit.start
        if current_start is None:
            current_start, current_end = unit.start, unit.end
            if unit_length >= maximum:
                groups.append((current_start, current_end))
                current_start = None
                current_end = None
            continue
        assert current_end is not None
        if unit.end - current_start <= maximum:
            current_end = unit.end
        else:
            groups.append((current_start, current_end))
            current_start, current_end = unit.start, unit.end
            if unit_length >= maximum:
                groups.append((current_start, current_end))
                current_start = None
                current_end = None
    if current_start is not None and current_end is not None:
        groups.append((current_start, current_end))
    return groups


def _adjust_overlap_start(body: str, start: int, overlap: int) -> int:
    if overlap <= 0:
        return start
    candidate = max(0, start - overlap)
    if candidate == start:
        return start
    window = body[candidate:start]
    # Prefer a sentence boundary so an overlapping chunk starts at a readable
    # point. Skip a delimiter at the very end of the window: starting after it
    # would produce no overlap at all.
    for index in range(len(window) - 2, -1, -1):
        if window[index] in "\n。！？!?；;":
            return candidate + index + 1
    return candidate


def chunk_markdown(
    source: str,
    *,
    target_chars: int = 500,
    max_chars: int = 800,
    overlap_chars: int = 80,
) -> list[ChunkDraft]:
    """Split Markdown into heading-aware chunks.

    The heading line itself is represented in ``heading_path``; chunk content
    is an exact source slice of the section body. Chunks within a section can
    overlap, and every chunk is a contiguous slice of the original document.
    """
    if not source.strip():
        return []
    target = max(1, target_chars)
    maximum = max(target, max_chars)
    overlap = max(0, overlap_chars)

    headings = _extract_headings(source)
    sections = _sections(source, headings)
    chunks: list[ChunkDraft] = []
    order = 0

    for section in sections:
        body = source[section.start:section.end]
        if not body.strip():
            continue
        blocks: list[_Unit] = []
        for raw_block in _split_blocks(body):
            blocks.extend(_split_long_unit(body, raw_block, target, maximum))
        groups = _group_units(blocks, maximum)
        for group_index, (start, end) in enumerate(groups):
            if group_index > 0:
                start = _adjust_overlap_start(body, start, overlap)
            content = body[start:end]
            if not content.strip():
                continue
            chunks.append(
                ChunkDraft(
                    order=order,
                    heading_path=list(section.heading_path),
                    content=content,
                    char_start=section.start + start,
                    char_end=section.start + end,
                )
            )
            order += 1
    return chunks


def tokenize_for_bm25(text: str) -> list[str]:
    """Tokenise Chinese/English text for the lexical retriever."""
    import jieba

    jieba.setLogLevel(30)
    tokens: list[str] = []
    for token in jieba.cut_for_search(text.lower()):
        token = token.strip()
        if not token:
            continue
        if not re.search(r"[0-9a-z\u4e00-\u9fff]", token):
            continue
        tokens.append(token)
    return tokens
