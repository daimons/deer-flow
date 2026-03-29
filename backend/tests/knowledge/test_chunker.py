"""Tests for hybrid document chunker."""

from deerflow.knowledge.chunker import hybrid_chunk, ChunkResult


def test_short_document_single_chunk():
    text = "Hello world. This is a short document."
    chunks = hybrid_chunk(text, filename="test.md")
    assert len(chunks) == 1
    assert chunks[0].content == text
    assert chunks[0].chunk_index == 0
    assert chunks[0].metadata["source_filename"] == "test.md"


def test_heading_split():
    text = "# Section 1\n\nParagraph one content here.\n\n# Section 2\n\nParagraph two content here."
    chunks = hybrid_chunk(text, filename="test.md")
    assert len(chunks) == 2
    assert "Section 1" in chunks[0].content
    assert "Section 2" in chunks[1].content


def test_long_block_secondary_split():
    long_text = "word " * 600
    chunks = hybrid_chunk(long_text, filename="test.md", max_tokens=512, overlap_tokens=64)
    assert len(chunks) >= 2
    for c in chunks:
        assert c.token_count <= 600


def test_short_blocks_merged():
    text = "# A\n\nHi\n\n# B\n\nBye"
    chunks = hybrid_chunk(text, filename="test.md", min_tokens=10)
    for c in chunks:
        assert c.token_count >= 2


def test_chunk_indices_sequential():
    text = "# A\n\nContent A.\n\n# B\n\nContent B.\n\n# C\n\nContent C."
    chunks = hybrid_chunk(text, filename="test.md")
    for i, c in enumerate(chunks):
        assert c.chunk_index == i


def test_code_block_not_split():
    text = "# Code\n\n```python\nfor i in range(100):\n    print(i)\n```\n\n# Next\n\nMore text."
    chunks = hybrid_chunk(text, filename="test.md")
    code_chunk = [c for c in chunks if "```python" in c.content]
    assert len(code_chunk) == 1
