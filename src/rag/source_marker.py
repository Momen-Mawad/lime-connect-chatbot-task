"""Strip the trailing `[[SOURCES: 1, 3]]` line from a token stream and record the numbers."""

from __future__ import annotations

import re

SOURCE_MARKER_PREFIX = "[[SOURCES:"

_MARKER_RE = re.compile(
    r"\[\[\s*SOURCES?\s*:(?P<double>[^\[\]\n]*)\]\]"
    r"|(?<!\[)\[\s*SOURCES?\s*:(?P<single>(?:[\s\d,]|none)*)\]",
    re.IGNORECASE,
)
_PREFIXES = ("[[SOURCES:", "[[SOURCE:", "[SOURCES:", "[SOURCE:")
_UNCLOSED_RE = re.compile(
    r"\[\[\s*SOURCES?\s*:[^\[\]\n]*\]?|\[\s*SOURCES?\s*:(?:[ \t\d,]|n|o|e)*",
    re.IGNORECASE,
)
_MAX_MARKER_CHARS = 80


def _could_become_marker(tail: str) -> bool:
    if len(tail) > _MAX_MARKER_CHARS:
        return False
    compact = "".join(tail.split()).upper()
    if any(prefix.startswith(compact) for prefix in _PREFIXES):
        return True
    return _UNCLOSED_RE.fullmatch(tail) is not None


class SourceMarkerFilter:
    """Incremental filter: text that may still turn into the marker is held back."""

    def __init__(self) -> None:
        self._buffer = ""
        self._sources: list[int] = []
        self.found = False

    @property
    def sources(self) -> tuple[int, ...]:
        """Passage numbers the model marked as used, in order, without duplicates."""
        return tuple(dict.fromkeys(self._sources))

    def feed(self, text: str) -> str:
        """Add a stream delta and return the text that is safe to show."""
        self._buffer += text
        emitted = ""
        while (match := _MARKER_RE.search(self._buffer)) is not None:
            numbers = match.group("double") or match.group("single") or ""
            self._sources.extend(int(n) for n in re.findall(r"\d+", numbers))
            self.found = True
            emitted += self._buffer[: match.start()].rstrip()
            self._buffer = self._buffer[match.end() :]

        cut = next(
            (
                pos.start()
                for pos in re.finditer(r"\[", self._buffer)
                if _could_become_marker(self._buffer[pos.start() :])
            ),
            len(self._buffer),
        )
        # Trailing whitespace waits too, so the blank line before the marker is never shown.
        cut = len(self._buffer[:cut].rstrip())
        emitted += self._buffer[:cut]
        self._buffer = self._buffer[cut:]
        return emitted

    def finish(self) -> str:
        """Flush held text at end of stream, dropping a truncated marker."""
        rest, self._buffer = self._buffer, ""
        for pos in re.finditer(r"\[", rest):
            tail = rest[pos.start() :].rstrip()
            if len(tail) >= 3 and _could_become_marker(tail):
                return rest[: pos.start()].rstrip()
        return rest.rstrip()
