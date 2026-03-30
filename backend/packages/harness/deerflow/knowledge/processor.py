"""Async document processing pipeline: convert -> chunk -> embed -> store."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

import asyncpg

logger = logging.getLogger(__name__)

_TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".tsv", ".py", ".js", ".ts",
                    ".jsx", ".tsx", ".java", ".go", ".rs", ".c", ".cpp", ".h", ".hpp",
                    ".rb", ".php", ".sh", ".bash", ".zsh", ".yaml", ".yml", ".toml",
                    ".json", ".xml", ".sql", ".r", ".swift", ".kt", ".scala", ".lua"}

_MARKITDOWN_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx", ".html", ".htm"}

_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tiff"}


async def convert_file_to_text(file_path: Path) -> str:
    """Convert a file to text/markdown.

    - TXT/CSV/code: read directly
    - PDF/Word/Excel/PPT/HTML: markitdown
    - Images: LLM vision OCR
    """
    ext = file_path.suffix.lower()

    if ext in _TEXT_EXTENSIONS:
        return file_path.read_text(encoding="utf-8", errors="replace")

    if ext in _MARKITDOWN_EXTENSIONS:
        return await _convert_with_markitdown(file_path)

    if ext in _IMAGE_EXTENSIONS:
        return await _convert_with_vision(file_path)

    # Unknown extension: try reading as text
    try:
        return file_path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        logger.warning("Cannot convert file %s, skipping", file_path)
        return ""


async def _convert_with_markitdown(file_path: Path) -> str:
    """Use markitdown library to convert document to markdown."""
    from deerflow.utils.file_conversion import convert_file_to_markdown

    md_path = await convert_file_to_markdown(file_path)
    if md_path and md_path.exists():
        return md_path.read_text(encoding="utf-8", errors="replace")
    return ""


async def _convert_with_vision(file_path: Path) -> str:
    """Use LLM vision to extract text from image."""
    import base64

    try:
        from deerflow.config.app_config import get_app_config
        from deerflow.models import create_chat_model

        config = get_app_config()
        vision_model = None
        for m in config.models:
            if m.supports_vision:
                vision_model = m.name
                break

        if not vision_model:
            logger.warning("No vision-capable model configured, skipping image OCR")
            return ""

        image_data = base64.b64encode(file_path.read_bytes()).decode("utf-8")
        ext = file_path.suffix.lower().lstrip(".")
        mime = f"image/{ext}" if ext != "jpg" else "image/jpeg"

        model = create_chat_model(name=vision_model, thinking_enabled=False)
        from langchain_core.messages import HumanMessage

        msg = HumanMessage(
            content=[
                {"type": "text", "text": "Extract all text content from this image. Return only the extracted text, no commentary."},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_data}"}},
            ]
        )
        response = await model.ainvoke([msg])
        return response.content if isinstance(response.content, str) else str(response.content)
    except Exception:
        logger.exception("Vision OCR failed for %s", file_path)
        return ""


async def process_document(
    pool: asyncpg.Pool,
    document_id: str,
    file_path: Path,
    filename: str,
    max_tokens: int = 512,
    overlap_tokens: int = 64,
    embedding_batch_size: int = 20,
) -> None:
    """Full async pipeline: convert -> chunk -> embed -> store.

    Updates knowledge_document status throughout.
    """
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE knowledge_document SET status = 'processing', updated_at = NOW() WHERE id = $1",
                uuid.UUID(document_id),
            )

        text = await convert_file_to_text(file_path)
        if not text.strip():
            async with pool.acquire() as conn:
                await conn.execute(
                    "UPDATE knowledge_document SET status = 'failed', error_message = 'Empty content after conversion', updated_at = NOW() WHERE id = $1",
                    uuid.UUID(document_id),
                )
            return

        from deerflow.knowledge.chunker import hybrid_chunk

        chunks = hybrid_chunk(text, filename=filename, max_tokens=max_tokens, overlap_tokens=overlap_tokens)
        if not chunks:
            async with pool.acquire() as conn:
                await conn.execute(
                    "UPDATE knowledge_document SET status = 'failed', error_message = 'No chunks produced', updated_at = NOW() WHERE id = $1",
                    uuid.UUID(document_id),
                )
            return

        from deerflow.agents.memory.embedding import generate_embedding

        embeddings: list[list[float]] = []
        for i in range(0, len(chunks), embedding_batch_size):
            batch = chunks[i : i + embedding_batch_size]
            batch_embeddings = [generate_embedding(c.content) for c in batch]
            embeddings.extend(batch_embeddings)

        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "DELETE FROM knowledge_chunk WHERE document_id = $1",
                    uuid.UUID(document_id),
                )

                import json as _json

                for chunk, embedding in zip(chunks, embeddings):
                    await conn.execute(
                        """INSERT INTO knowledge_chunk
                           (id, document_id, chunk_index, content, metadata, token_count, embedding)
                           VALUES ($1, $2, $3, $4, $5, $6, $7)""",
                        uuid.uuid4(),
                        uuid.UUID(document_id),
                        chunk.chunk_index,
                        chunk.content,
                        _json.dumps(chunk.metadata),
                        chunk.token_count,
                        str(embedding),
                    )

                await conn.execute(
                    "UPDATE knowledge_document SET status = 'ready', chunk_count = $2, updated_at = NOW() WHERE id = $1",
                    uuid.UUID(document_id),
                    len(chunks),
                )

        logger.info("Document %s processed: %d chunks", document_id, len(chunks))

    except Exception as e:
        logger.exception("Document processing failed for %s", document_id)
        try:
            async with pool.acquire() as conn:
                await conn.execute(
                    "UPDATE knowledge_document SET status = 'failed', error_message = $2, updated_at = NOW() WHERE id = $1",
                    uuid.UUID(document_id),
                    str(e)[:500],
                )
        except Exception:
            logger.exception("Failed to update document status")
