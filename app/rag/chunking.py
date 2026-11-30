"""Heading-aware recursive chunking with overlap.

Markdown headings start new sections; the section path ("Leave > Paid Time Off") is kept
on every chunk. Long sections are split at paragraph, line, sentence, then word
boundaries, with a small overlap so an answer is rarely cut in half.
"""
import re
from dataclasses import dataclass

from app.rag.loaders import Page

MAX_CHARS = 1000
OVERLAP = 150
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_SEPARATORS = ["\n\n", "\n", ". ", " "]


@dataclass
class TextChunk:
    text: str
    section: str | None
    page: int | None


def _split(text: str, max_chars: int, seps: list[str]) -> list[str]:
    """Recursively split on the coarsest separator that makes pieces fit."""
    if len(text) <= max_chars:
        return [text]
    if not seps:  # no separator left: hard cut
        return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]
    sep, rest = seps[0], seps[1:]
    pieces, current = [], ""
    for part in text.split(sep):
        part = part + sep if sep != " " else part + " "
        if len(part) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            pieces.extend(_split(part, max_chars, rest))
        elif len(current) + len(part) > max_chars:
            pieces.append(current)
            current = part
        else:
            current += part
    if current:
        pieces.append(current)
    return pieces


def _with_overlap(pieces: list[str], overlap: int) -> list[str]:
    out = []
    for i, piece in enumerate(pieces):
        tail = pieces[i - 1][-overlap:] if i and overlap else ""
        out.append((tail + piece).strip())
    return [p for p in out if p]


def chunk_pages(pages: list[Page], max_chars: int = MAX_CHARS, overlap: int = OVERLAP):
    chunks: list[TextChunk] = []
    headings: list[tuple[int, str]] = []  # carried across pages

    for page in pages:
        sections: list[tuple[str | None, list[str]]] = []
        lines: list[str] = []

        def current_section() -> str | None:
            return " > ".join(h for _, h in headings) or None

        for line in page.text.splitlines():
            m = _HEADING.match(line)
            if m:
                if lines:
                    sections.append((current_section(), lines))
                    lines = []
                level, title = len(m.group(1)), m.group(2)
                headings[:] = [h for h in headings if h[0] < level] + [(level, title)]
            else:
                lines.append(line)
        sections.append((current_section(), lines))

        for section, body_lines in sections:
            body = "\n".join(body_lines).strip()
            if not body:
                continue
            pieces = _with_overlap(_split(body, max_chars, _SEPARATORS), overlap)
            chunks += [TextChunk(p, section, page.page) for p in pieces]
    return chunks
