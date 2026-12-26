"""Document-aware chunking preserving headings, fenced code blocks, and stack traces."""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^```")
_STACK_LINE_RE = re.compile(
    r"^(?:\s+at\s+|\s+File\s+\"|\s*Caused by:\s+|Traceback \(most recent call last\):)"
)


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    content: str
    section: str | None


def _split_atomic_blocks(text: str) -> list[tuple[str | None, str]]:
    """Split text into (section_heading, block) units without breaking code or stack traces."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[tuple[str | None, str]] = []
    current_section: str | None = None
    buffer: list[str] = []
    in_fence = False

    def _flush() -> None:
        if not buffer:
            return
        block = "\n".join(buffer).strip()
        if block:
            blocks.append((current_section, block))
        buffer.clear()

    for line in lines:
        if _FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            buffer.append(line)
            if not in_fence:
                _flush()
            continue

        if in_fence:
            buffer.append(line)
            continue

        heading_match = _HEADING_RE.match(line)
        if heading_match:
            _flush()
            current_section = heading_match.group(2).strip()[:120]
            buffer.append(line)
            continue

        if not line.strip():
            _flush()
            continue

        # Keep stack-trace lines glued to the preceding error header block.
        if _STACK_LINE_RE.match(line):
            buffer.append(line)
            continue

        buffer.append(line)

    _flush()
    return blocks


def chunk_document(
    text: str,
    *,
    max_chunk_chars: int = 1200,
    overlap_chars: int = 150,
    max_chunks: int = 200,
) -> list[TextChunk]:
    """Chunk Markdown/text/log content while keeping code blocks and stack traces intact."""
    if max_chunk_chars < 100:
        raise ValueError("max_chunk_chars must be >= 100.")
    if overlap_chars < 0 or overlap_chars >= max_chunk_chars:
        raise ValueError("overlap_chars must be in [0, max_chunk_chars).")

    blocks = _split_atomic_blocks(text)
    if not blocks:
        return []

    chunks: list[TextChunk] = []
    current_parts: list[str] = []
    current_section: str | None = blocks[0][0]
    current_len = 0

    def _emit() -> None:
        nonlocal current_parts, current_len
        if not current_parts:
            return
        content = "\n\n".join(current_parts).strip()
        if content:
            chunks.append(
                TextChunk(
                    chunk_index=len(chunks),
                    content=content,
                    section=current_section,
                )
            )

    for section, block in blocks:
        if len(chunks) >= max_chunks:
            break

        # If a single atomic block itself exceeds max_chunk_chars, split cleanly by lines.
        if len(block) > max_chunk_chars:
            if current_parts:
                _emit()
                current_parts = []
                current_len = 0
            start = 0
            while start < len(block) and len(chunks) < max_chunks:
                end = min(start + max_chunk_chars, len(block))
                slice_text = block[start:end].strip()
                if slice_text:
                    chunks.append(
                        TextChunk(
                            chunk_index=len(chunks),
                            content=slice_text,
                            section=section,
                        )
                    )
                if end >= len(block):
                    break
                start = max(end - overlap_chars, start + 1)
            current_section = section
            continue

        added_len = len(block) + (2 if current_parts else 0)
        section_changed = (
            section is not None and current_section is not None and section != current_section
        )
        if current_parts and (current_len + added_len > max_chunk_chars or section_changed):
            _emit()
            tail = current_parts[-1]
            # Carry a bounded overlap only within the same section.
            if not section_changed and overlap_chars > 0 and len(tail) <= overlap_chars * 2:
                current_parts = [tail]
                current_len = len(tail)
            else:
                current_parts = []
                current_len = 0
            current_section = section
        elif not current_parts:
            current_section = section

        current_parts.append(block)
        current_len += len(block) + (2 if len(current_parts) > 1 else 0)

    if len(chunks) < max_chunks:
        _emit()

    return chunks
