"""Embedding service using Google text-embedding-004."""

import logging
import os

from google import genai

logger = logging.getLogger(__name__)

_client: genai.Client | None = None
_MODEL = "text-embedding-004"


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        api_key = os.environ.get("GOOGLE_API_KEY", "")
        _client = genai.Client(api_key=api_key)
    return _client


def generate_embedding(text: str) -> list[float]:
    """Generate embedding vector for text using Google text-embedding-004.

    Args:
        text: Input text to embed.

    Returns:
        List of 768 floats.
    """
    if not text.strip():
        text = " "  # API requires non-empty input

    try:
        client = _get_client()
        result = client.models.embed_content(model=_MODEL, contents=text)
        return list(result.embeddings[0].values)
    except Exception:
        logger.exception("Failed to generate embedding, returning zero vector")
        return [0.0] * 768
