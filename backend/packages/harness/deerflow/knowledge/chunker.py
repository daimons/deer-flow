"""Hybrid document chunker: structure-first, then token-based secondary split."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class ChunkResult:
    content: str
    chunk_index: int
    token_count: int
    metadata: dict = field(default_factory=dict)


def _estimate_tokens(text: str) -> int:
    return max(1, len(text.split()))


def _split_by_structure(text: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    lines = text.split("\n")
    in_code_block = False

    for line in lines:
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
            current.append(line)
            continue
        if in_code_block:
            current.append(line)
            continue
        if re.match(r"^#{1,6}\s", line) and current:
            block = "\n".join(current).strip()
            if block:
                parts.append(block)
            current = [line]
        else:
            current.append(line)

    if current:
        block = "\n".join(current).strip()
        if block:
            parts.append(block)

    result: list[str] = []
    for part in parts:
        if "```" in part:
            result.append(part)
            continue
        sub_parts = re.split(r"\n\n+", part)
        if len(sub_parts) > 1:
            heading_match = re.match(r"^#{1,6}\s.*$", sub_parts[0].strip())
            if heading_match and len(sub_parts) > 1:
                result.append(sub_parts[0] + "\n\n" + sub_parts[1])
                for sp in sub_parts[2:]:
                    if sp.strip():
                        result.append(sp.strip())
            else:
                for sp in sub_parts:
                    if sp.strip():
                        result.append(sp.strip())
        else:
            result.append(part)
    return result


def _split_by_tokens(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    words = text.split()
    if len(words) <= max_tokens:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(words):
        end = start + max_tokens
        chunk = " ".join(words[start:end])
        chunks.append(chunk)
        start = end - overlap_tokens
        if start >= len(words):
            break
    return chunks


def hybrid_chunk(
    text: str,
    filename: str,
    max_tokens: int = 512,
    overlap_tokens: int = 64,
    min_tokens: int = 64,
    heading: str | None = None,
) -> list[ChunkResult]:
    if not text.strip():
        return []

    blocks = _split_by_structure(text)

    split_blocks: list[str] = []
    for block in blocks:
        token_count = _estimate_tokens(block)
        if token_count > max_tokens:
            sub_blocks = _split_by_tokens(block, max_tokens, overlap_tokens)
            split_blocks.extend(sub_blocks)
        else:
            split_blocks.append(block)

    merged: list[str] = []
    for block in split_blocks:
        is_heading_block = bool(re.match(r"^#{1,6}\s", block.split("\n")[0]))
        if merged and _estimate_tokens(block) < min_tokens and not is_heading_block:
            merged[-1] = merged[-1] + "\n\n" + block
        else:
            merged.append(block)

    results: list[ChunkResult] = []
    for i, content in enumerate(merged):
        chunk_heading = heading
        heading_match = re.match(r"^(#{1,6})\s+(.+?)$", content.split("\n")[0])
        if heading_match:
            chunk_heading = heading_match.group(2).strip()

        metadata = {"source_filename": filename, "chunk_index": i}
        if chunk_heading:
            metadata["heading"] = chunk_heading

        results.append(
            ChunkResult(
                content=content,
                chunk_index=i,
                token_count=_estimate_tokens(content),
                metadata=metadata,
            )
        )
    return results
