"""Test embedding service."""

from unittest.mock import MagicMock, patch


def test_generate_embedding_returns_list():
    with patch("deerflow.agents.memory.embedding._get_client") as mock_get:
        mock_client = MagicMock()
        mock_client.models.embed_content.return_value = MagicMock(
            embeddings=[MagicMock(values=[0.1] * 768)]
        )
        mock_get.return_value = mock_client

        from deerflow.agents.memory.embedding import generate_embedding

        result = generate_embedding("hello world")
        assert isinstance(result, list)
        assert len(result) == 768
        assert all(isinstance(v, float) for v in result)


def test_generate_embedding_empty_string():
    with patch("deerflow.agents.memory.embedding._get_client") as mock_get:
        mock_client = MagicMock()
        mock_client.models.embed_content.return_value = MagicMock(
            embeddings=[MagicMock(values=[0.0] * 768)]
        )
        mock_get.return_value = mock_client

        from deerflow.agents.memory.embedding import generate_embedding

        result = generate_embedding("")
        assert len(result) == 768


def test_generate_embedding_fallback_on_error():
    with patch("deerflow.agents.memory.embedding._get_client") as mock_get:
        mock_client = MagicMock()
        mock_client.models.embed_content.side_effect = Exception("API error")
        mock_get.return_value = mock_client

        from deerflow.agents.memory.embedding import generate_embedding

        result = generate_embedding("test")
        assert result == [0.0] * 768
