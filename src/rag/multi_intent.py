"""Combine the separately answered parts of a multi-question message into one reply."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import zip_longest

from src.schemas.models import Citation, PipelinePath, SubQuery

SECTION_SEPARATOR = "\n\n"
# At most one source per part when a message has the maximum number of parts.
MAX_MERGED_CITATIONS = 5
_MAX_HEADING_CHARS = 80


@dataclass(frozen=True)
class PartAnswer:
    """Outcome of one part: its section text, sources and usage."""

    heading: str
    text: str
    path: PipelinePath
    citations: list[Citation] = field(default_factory=list)
    failed: bool = False
    cacheable: bool = True
    confidence: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    retrieval_ms: float = 0.0
    rerank_ms: float = 0.0

    @property
    def section(self) -> str:
        """Markdown section shown to the user."""
        return f"### {self.heading}{SECTION_SEPARATOR}{self.text}"


def part_question(part: SubQuery) -> str:
    """The standalone question of a part, falling back to its search queries."""
    return part.question.strip() or part.en.strip() or part.de.strip()


def part_heading(part: SubQuery) -> str:
    """A short one-line heading, falling back to the question itself."""
    text = " ".join((part.heading.strip(" #*\n") or part_question(part)).split())
    if len(text) <= _MAX_HEADING_CHARS:
        return text
    return f"{text[:_MAX_HEADING_CHARS].rsplit(' ', 1)[0]}…"


def merge_citations(parts: Sequence[PartAnswer]) -> list[Citation]:
    """Take every part's best source first, then the next ones, without repeating a URL."""
    merged: dict[str, Citation] = {}
    for rank in zip_longest(*(part.citations for part in parts)):
        for citation in rank:
            if citation is not None:
                merged.setdefault(str(citation.url), citation)
    return list(merged.values())[:MAX_MERGED_CITATIONS]


def overall_path(parts: Sequence[PartAnswer]) -> PipelinePath:
    """The message abstains only when no part could be answered."""
    answered = [p.path for p in parts if not p.failed and p.path != PipelinePath.ABSTAIN]
    if not answered:
        return PipelinePath.ABSTAIN
    if all(path == PipelinePath.FAST_PATH for path in answered):
        return PipelinePath.FAST_PATH
    return PipelinePath.FALLBACK_REWRITE
