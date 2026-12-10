from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from pydantic import HttpUrl, TypeAdapter

from src.ingest.scraper import ScrapedPage
from src.schemas.models import DocumentChunk

_HTTP_URL_ADAPTER = TypeAdapter(HttpUrl)
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_TABLE_ROW_RE = re.compile(r"^\|.*\|\s*$")
_FENCE_RE = re.compile(r"^```")


@dataclass(frozen=True)
class _MdBlock:
    """Atomic Markdown block paired with its active heading breadcrumb."""

    kind: str  # "heading" | "table" | "code" | "prose"
    text: str
    section_path: str
    heading_level: int = 0

    @property
    def word_count(self) -> int:
        return len(self.text.split())


@dataclass(frozen=True)
class _SectionGroup:
    """Cohesive parent section composed of atomic Markdown blocks."""

    section_path: str
    blocks: tuple[_MdBlock, ...]


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _format_section_path(stack: dict[int, str], fallback_title: str) -> str:
    parts = [stack[lvl] for lvl in sorted(stack) if stack[lvl]]
    path = " > ".join(parts) if parts else fallback_title
    return path[:500]


def _consume_table(lines: list[str], start: int) -> tuple[str, int]:
    end = start
    while end < len(lines) and _TABLE_ROW_RE.match(lines[end].strip()):
        end += 1
    return "\n".join(line.strip() for line in lines[start:end]), end


def _consume_code_fence(lines: list[str], start: int) -> tuple[str, int]:
    end = start + 1
    while end < len(lines) and not _FENCE_RE.match(lines[end].strip()):
        end += 1
    if end < len(lines):
        end += 1
    return "\n".join(lines[start:end]), end


def _consume_prose(lines: list[str], start: int) -> tuple[str, int]:
    end = start
    buf: list[str] = []
    while end < len(lines):
        stripped = lines[end].strip()
        if not stripped:
            break
        if (
            _HEADING_RE.match(stripped)
            or _TABLE_ROW_RE.match(stripped)
            or _FENCE_RE.match(stripped)
        ):
            break
        buf.append(lines[end].rstrip())
        end += 1
    return "\n".join(buf).strip(), end


def _parse_markdown_blocks(markdown: str, title: str) -> list[_MdBlock]:
    """Parse Markdown into atomic blocks while tracking H1 > H2 > H3 breadcrumbs."""
    lines = markdown.splitlines()
    stack: dict[int, str] = {1: title}
    blocks: list[_MdBlock] = []
    idx = 0

    while idx < len(lines):
        stripped = lines[idx].strip()
        if not stripped:
            idx += 1
            continue

        heading_match = _HEADING_RE.match(stripped)
        if heading_match:
            level = min(len(heading_match.group(1)), 3)
            heading_text = heading_match.group(2).strip()
            stack[level] = heading_text
            for deeper in list(stack):
                if deeper > level:
                    del stack[deeper]
            section_path = _format_section_path(stack, title)
            blocks.append(_MdBlock("heading", stripped, section_path, heading_level=level))
            idx += 1
            continue

        section_path = _format_section_path(stack, title)
        if _FENCE_RE.match(stripped):
            text, idx = _consume_code_fence(lines, idx)
            blocks.append(_MdBlock("code", text, section_path))
        elif _TABLE_ROW_RE.match(stripped):
            text, idx = _consume_table(lines, idx)
            blocks.append(_MdBlock("table", text, section_path))
        else:
            text, idx = _consume_prose(lines, idx)
            if text:
                blocks.append(_MdBlock("prose", text, section_path))

    return blocks


def _split_oversized_table(table_text: str, max_words: int) -> list[str]:
    """Split a large Markdown table strictly on complete row boundaries, keeping headers."""
    rows = [row for row in table_text.splitlines() if row.strip()]
    if len(rows) <= 3:
        return [table_text]

    header = rows[:2]
    header_words = sum(len(r.split()) for r in header)
    chunks: list[str] = []
    current_rows = list(header)
    current_words = header_words

    for row in rows[2:]:
        row_words = len(row.split())
        if len(current_rows) > 2 and current_words + row_words > max_words:
            chunks.append("\n".join(current_rows))
            current_rows = list(header)
            current_words = header_words
        current_rows.append(row)
        current_words += row_words

    if len(current_rows) > 2:
        chunks.append("\n".join(current_rows))
    return chunks or [table_text]


def _split_oversized_prose(text: str, max_words: int, overlap_words: int) -> list[str]:
    words = text.split()
    if len(words) <= max_words:
        return [text]
    step = max(1, max_words - overlap_words)
    parts: list[str] = []
    for start in range(0, len(words), step):
        slice_words = words[start : start + max_words]
        parts.append(" ".join(slice_words))
        if start + max_words >= len(words):
            break
    return parts


def _group_parent_sections(
    blocks: list[_MdBlock],
    parent_max_words: int,
    fallback_title: str,
) -> list[_SectionGroup]:
    """Group atomic blocks into cohesive ~1000-word parent sections without splitting tables."""
    if not blocks:
        return []

    groups: list[_SectionGroup] = []
    current: list[_MdBlock] = []
    current_words = 0

    for block in blocks:
        is_h1 = block.kind == "heading" and block.heading_level == 1
        is_h2 = block.kind == "heading" and block.heading_level == 2
        exceeds_budget = current_words + block.word_count > parent_max_words
        should_flush = bool(current) and (
            (is_h1 and current_words >= 40)
            or (is_h2 and current_words >= parent_max_words // 2)
            or (exceeds_budget and current_words >= 120)
        )
        if should_flush:
            section_path = current[0].section_path or fallback_title
            groups.append(_SectionGroup(section_path=section_path, blocks=tuple(current)))
            current = []
            current_words = 0

        current.append(block)
        current_words += block.word_count

    if current:
        section_path = current[0].section_path or fallback_title
        groups.append(_SectionGroup(section_path=section_path, blocks=tuple(current)))

    return groups


def _split_oversized_code(code_text: str, max_words: int) -> list[str]:
    """Split an oversized fenced code block on newline boundaries."""
    lines = code_text.splitlines()
    inner = lines[1:-1] if len(lines) >= 2 and lines[0].startswith("```") else lines
    if not inner:
        return [code_text]
    chunks: list[str] = []
    buf: list[str] = []
    buf_words = 0
    for line in inner:
        w = len(line.split())
        if buf and buf_words + w > max_words:
            chunks.append("```\n" + "\n".join(buf) + "\n```")
            buf = []
            buf_words = 0
        buf.append(line)
        buf_words += w
    if buf:
        chunks.append("```\n" + "\n".join(buf) + "\n```")
    return chunks or [code_text]


def _expand_group_units(
    group: _SectionGroup,
    child_max_words: int,
    overlap_words: int,
) -> list[tuple[str, str]]:
    """Flatten a parent group into atomic (section_path, block_text) units."""
    units: list[tuple[str, str]] = []
    for block in group.blocks:
        if block.kind == "table" and block.word_count > child_max_words:
            for sub_table in _split_oversized_table(block.text, child_max_words):
                units.append((block.section_path, sub_table))
        elif block.kind == "code" and block.word_count > child_max_words:
            for sub_code in _split_oversized_code(block.text, child_max_words):
                units.append((block.section_path, sub_code))
        elif block.kind == "prose" and block.word_count > child_max_words:
            for sub_prose in _split_oversized_prose(block.text, child_max_words, overlap_words):
                units.append((block.section_path, sub_prose))
        else:
            units.append((block.section_path, block.text))
    return units


def _build_child_texts(
    units: list[tuple[str, str]],
    child_target_words: int,
    child_max_words: int,
    fallback_path: str,
) -> list[tuple[str, str]]:
    """Pack atomic units into ~300-word child chunks with [Breadcrumb: ...] headers."""
    if not units:
        return []

    children: list[tuple[str, str]] = []
    buf: list[str] = []
    buf_words = 0
    active_path = units[0][0] or fallback_path

    for unit_path, unit_text in units:
        unit_words = len(unit_text.split())
        if buf and (buf_words + unit_words > child_max_words or buf_words >= child_target_words):
            body = "\n\n".join(buf).strip()
            if len(body) >= 10:
                children.append((active_path, f"[Breadcrumb: {active_path}]\n\n{body}"))
            # Keep last short prose unit as lightweight overlap when safe
            last_unit = buf[-1]
            if len(last_unit.split()) <= 50 and not last_unit.startswith(("|", "```", "#")):
                buf = [last_unit]
                buf_words = len(last_unit.split())
            else:
                buf = []
                buf_words = 0
            active_path = unit_path or fallback_path

        if not buf:
            active_path = unit_path or fallback_path
        buf.append(unit_text)
        buf_words += unit_words

    if buf:
        body = "\n\n".join(buf).strip()
        if len(body) >= 10:
            children.append((active_path, f"[Breadcrumb: {active_path}]\n\n{body}"))
        elif children:
            prev_path, prev_text = children[-1]
            children[-1] = (prev_path, f"{prev_text}\n\n{body}")

    return children


def chunk_page(
    page: ScrapedPage,
    *,
    parent_max_words: int = 1050,
    child_target_words: int = 280,
    child_max_words: int = 360,
    overlap_words: int = 35,
) -> list[DocumentChunk]:
    """Split a scraped Markdown page into hierarchical parent-child DocumentChunks."""
    blocks = _parse_markdown_blocks(page.markdown, page.title)
    groups = _group_parent_sections(
        blocks, parent_max_words=parent_max_words, fallback_title=page.title
    )
    validated_url = _HTTP_URL_ADAPTER.validate_python(page.url)
    chunks: list[DocumentChunk] = []

    for parent_idx, group in enumerate(groups):
        parent_body = "\n\n".join(b.text for b in group.blocks).strip()
        if len(parent_body) < 10:
            continue
        parent_text = f"[Breadcrumb: {group.section_path}]\n\n{parent_body}"
        parent_id = _sha256_hex(f"{page.url}::{parent_idx}::{group.section_path}")[:24]

        units = _expand_group_units(
            group, child_max_words=child_max_words, overlap_words=overlap_words
        )
        child_items = _build_child_texts(
            units,
            child_target_words=child_target_words,
            child_max_words=child_max_words,
            fallback_path=group.section_path,
        )
        if not child_items:
            child_items = [(group.section_path, parent_text)]

        for child_idx, (section_path, child_text) in enumerate(child_items):
            chunk_id = _sha256_hex(f"{parent_id}::{child_idx}::{child_text}")[:32]
            chunks.append(
                DocumentChunk(
                    chunk_id=chunk_id,
                    parent_id=parent_id,
                    url=validated_url,
                    source=page.source,
                    language=page.language,
                    title=page.title[:300],
                    section_path=section_path[:500],
                    text=child_text,
                    parent_text=parent_text,
                    content_hash=_sha256_hex(child_text),
                )
            )

    return chunks
