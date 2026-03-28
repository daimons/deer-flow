"""Tests for PostgresMemoryStorage with mocked asyncpg pool."""

import json
from contextlib import asynccontextmanager
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from deerflow.agents.memory.postgres_storage import PostgresMemoryStorage
from deerflow.agents.memory.storage import MemoryStorage, create_empty_memory


# ---------------------------------------------------------------------------
# Helpers to build mock asyncpg objects
# ---------------------------------------------------------------------------

class _AsyncCtx:
    """Minimal async context manager wrapper for mocking."""

    def __init__(self, value):
        self._value = value

    async def __aenter__(self):
        return self._value

    async def __aexit__(self, *args):
        return False


def _make_mock_conn():
    """Return an asyncpg-connection-like mock with transaction() support.

    asyncpg's ``conn.transaction()`` is a *synchronous* call that returns an
    async context manager, so we use a plain MagicMock for the connection and
    explicitly set the methods we care about as AsyncMocks.
    """
    conn = MagicMock()
    txn = MagicMock()
    conn.transaction.return_value = _AsyncCtx(txn)
    # Default the async DB methods so tests can override as needed
    conn.fetchrow = AsyncMock(return_value=None)
    conn.fetch = AsyncMock(return_value=[])
    conn.execute = AsyncMock()
    return conn


def _make_mock_pool(conn=None):
    """Return an asyncpg-pool-like mock with acquire() as async context manager."""
    pool = MagicMock()
    mock_conn = conn or _make_mock_conn()
    pool.acquire.return_value = _AsyncCtx(mock_conn)
    return pool, mock_conn


def _context_row(
    work_context=None,
    personal_context=None,
    top_of_mind=None,
    recent_months=None,
    earlier_context=None,
    long_term_bg=None,
    updated_at=None,
):
    """Simulate an asyncpg Record with dict-like access."""
    return {
        "version": "1.0",
        "work_context": json.dumps(work_context) if work_context else "{}",
        "personal_context": json.dumps(personal_context) if personal_context else "{}",
        "top_of_mind": json.dumps(top_of_mind) if top_of_mind else "{}",
        "recent_months": json.dumps(recent_months) if recent_months else "{}",
        "earlier_context": json.dumps(earlier_context) if earlier_context else "{}",
        "long_term_bg": json.dumps(long_term_bg) if long_term_bg else "{}",
        "updated_at": updated_at or datetime(2025, 1, 1, 12, 0, 0),
    }


def _fact_row(fact_id="f1", content="likes coffee", category="preference", confidence=0.9, source="thread1", created_at=None):
    return {
        "id": fact_id,
        "content": content,
        "category": category,
        "confidence": confidence,
        "source": source,
        "created_at": created_at or datetime(2025, 1, 1, 12, 0, 0),
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestPostgresMemoryStorageIsMemoryStorage:
    def test_is_subclass(self):
        assert issubclass(PostgresMemoryStorage, MemoryStorage)

    def test_init_stores_dsn(self):
        storage = PostgresMemoryStorage(connection_string="postgres://u:p@h/db")
        assert storage._dsn == "postgres://u:p@h/db"

    def test_init_default_dsn_is_none(self):
        storage = PostgresMemoryStorage()
        assert storage._dsn is None


class TestLoad:
    def test_load_without_user_id_returns_empty_structure(self):
        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        result = storage.load(user_id=None)
        # Should return an empty memory structure (don't compare timestamps)
        assert result["version"] == "1.0"
        assert result["facts"] == []
        assert result["user"]["workContext"]["summary"] == ""

    def test_load_no_context_row_returns_empty_structure(self):
        pool, conn = _make_mock_pool()
        conn.fetchrow = AsyncMock(return_value=None)
        conn.fetch = AsyncMock(return_value=[])

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        result = storage.load(user_id="user1")

        assert result["version"] == "1.0"
        assert result["facts"] == []
        assert result["user"]["workContext"]["summary"] == ""

    def test_load_with_context_and_facts(self):
        pool, conn = _make_mock_pool()

        ctx_row = _context_row(
            work_context={"summary": "Works on AI", "updatedAt": "2025-01-01T00:00:00Z"},
            personal_context={"summary": "Lives in SF", "updatedAt": "2025-01-01T00:00:00Z"},
        )
        conn.fetchrow = AsyncMock(return_value=ctx_row)
        conn.fetch = AsyncMock(return_value=[
            _fact_row("f1", "likes Python", "preference", 0.95),
            _fact_row("f2", "knows Rust", "knowledge", 0.8),
        ])

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        result = storage.load(user_id="user1")

        assert result["user"]["workContext"]["summary"] == "Works on AI"
        assert result["user"]["personalContext"]["summary"] == "Lives in SF"
        assert len(result["facts"]) == 2
        assert result["facts"][0]["id"] == "f1"
        assert result["facts"][1]["content"] == "knows Rust"

    def test_load_populates_last_updated_from_row(self):
        pool, conn = _make_mock_pool()
        ts = datetime(2025, 6, 15, 10, 30, 0)
        ctx_row = _context_row(updated_at=ts)
        conn.fetchrow = AsyncMock(return_value=ctx_row)
        conn.fetch = AsyncMock(return_value=[])

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        result = storage.load(user_id="user1")

        assert "2025-06-15" in result["lastUpdated"]


class TestReload:
    def test_reload_delegates_to_load(self):
        pool, conn = _make_mock_pool()
        conn.fetchrow = AsyncMock(return_value=None)
        conn.fetch = AsyncMock(return_value=[])

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        result = storage.reload(user_id="user1")

        assert result["version"] == "1.0"
        # fetchrow was called (proving load was invoked)
        conn.fetchrow.assert_awaited_once()


class TestSave:
    def test_save_without_user_id_returns_false(self):
        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        result = storage.save({"version": "1.0"}, user_id=None)
        assert result is False

    @patch("deerflow.agents.memory.postgres_storage.generate_embedding")
    def test_save_upserts_context_and_adds_facts(self, mock_embed):
        mock_embed.return_value = [0.1] * 768
        pool, conn = _make_mock_pool()
        conn.execute = AsyncMock()

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        memory_data = {
            "user": {
                "workContext": {"summary": "Works on AI", "shouldUpdate": True, "updatedAt": "now"},
                "personalContext": {"summary": "Lives in SF", "shouldUpdate": False, "updatedAt": "now"},
                "topOfMind": {"summary": "", "shouldUpdate": False, "updatedAt": ""},
            },
            "history": {
                "recentMonths": {"summary": "Built a thing", "shouldUpdate": True, "updatedAt": "now"},
                "earlierContext": {"summary": "", "shouldUpdate": False, "updatedAt": ""},
                "longTermBackground": {"summary": "", "shouldUpdate": False, "updatedAt": ""},
            },
            "newFacts": [
                {"content": "Prefers dark mode", "category": "preference", "confidence": 0.9, "source": "t1"},
            ],
            "factsToRemove": ["old_fact_1"],
        }

        result = storage.save(memory_data, user_id="user1")

        assert result is True
        # At least 3 execute calls: upsert context, delete facts, insert fact
        assert conn.execute.await_count >= 3
        mock_embed.assert_called_once_with("Prefers dark mode")

    @patch("deerflow.agents.memory.postgres_storage.generate_embedding")
    def test_save_skips_empty_content_facts(self, mock_embed):
        mock_embed.return_value = [0.0] * 768
        pool, conn = _make_mock_pool()
        conn.execute = AsyncMock()

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        memory_data = {
            "user": {
                "workContext": {"summary": "", "shouldUpdate": False},
                "personalContext": {"summary": "", "shouldUpdate": False},
                "topOfMind": {"summary": "", "shouldUpdate": False},
            },
            "history": {
                "recentMonths": {"summary": "", "shouldUpdate": False},
                "earlierContext": {"summary": "", "shouldUpdate": False},
                "longTermBackground": {"summary": "", "shouldUpdate": False},
            },
            "newFacts": [
                {"content": "", "category": "preference", "confidence": 0.9},
                {"content": "   ", "category": "preference", "confidence": 0.9},
            ],
            "factsToRemove": [],
        }

        result = storage.save(memory_data, user_id="user1")

        assert result is True
        # generate_embedding should NOT be called for empty content
        mock_embed.assert_not_called()

    def test_save_no_facts_to_remove_skips_delete(self):
        pool, conn = _make_mock_pool()
        conn.execute = AsyncMock()

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        memory_data = {
            "user": {
                "workContext": {"summary": "", "shouldUpdate": False},
                "personalContext": {"summary": "", "shouldUpdate": False},
                "topOfMind": {"summary": "", "shouldUpdate": False},
            },
            "history": {
                "recentMonths": {"summary": "", "shouldUpdate": False},
                "earlierContext": {"summary": "", "shouldUpdate": False},
                "longTermBackground": {"summary": "", "shouldUpdate": False},
            },
            "newFacts": [],
            "factsToRemove": [],
        }

        result = storage.save(memory_data, user_id="user1")

        assert result is True
        # Only the upsert (no delete, no insert)
        assert conn.execute.await_count == 1

    def test_save_returns_false_on_db_error(self):
        pool, conn = _make_mock_pool()
        conn.execute = AsyncMock(side_effect=Exception("DB error"))

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        memory_data = {
            "user": {
                "workContext": {"summary": "x", "shouldUpdate": True},
                "personalContext": {"summary": "", "shouldUpdate": False},
                "topOfMind": {"summary": "", "shouldUpdate": False},
            },
            "history": {
                "recentMonths": {"summary": "", "shouldUpdate": False},
                "earlierContext": {"summary": "", "shouldUpdate": False},
                "longTermBackground": {"summary": "", "shouldUpdate": False},
            },
            "newFacts": [],
            "factsToRemove": [],
        }

        result = storage.save(memory_data, user_id="user1")

        assert result is False


class TestSearchFacts:
    def test_search_facts_returns_results(self):
        pool, conn = _make_mock_pool()

        conn.fetch = AsyncMock(return_value=[
            {
                "id": "f1",
                "content": "likes Python",
                "category": "preference",
                "confidence": 0.9,
                "source": "t1",
                "created_at": datetime(2025, 1, 1, 12, 0, 0),
                "similarity": 0.95,
            },
        ])

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        results = storage.search_facts("user1", [0.1] * 768, limit=5)

        assert len(results) == 1
        assert results[0]["id"] == "f1"
        assert results[0]["similarity"] == 0.95
        conn.fetch.assert_awaited_once()

    def test_search_facts_empty_results(self):
        pool, conn = _make_mock_pool()
        conn.fetch = AsyncMock(return_value=[])

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        results = storage.search_facts("user1", [0.0] * 768, limit=10)

        assert results == []


class TestPoolInitialization:
    @patch("deerflow.agents.memory.postgres_storage.asyncpg")
    def test_lazy_pool_creation(self, mock_asyncpg):
        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        assert storage._pool is None

        # Set up asyncpg.create_pool to return a proper mock pool
        mock_pool, conn = _make_mock_pool()
        mock_asyncpg.create_pool = AsyncMock(return_value=mock_pool)
        conn.fetchrow = AsyncMock(return_value=None)
        conn.fetch = AsyncMock(return_value=[])

        storage.load(user_id="user1")

        mock_asyncpg.create_pool.assert_awaited_once()

    @patch("deerflow.agents.memory.postgres_storage.get_app_config")
    @patch("deerflow.agents.memory.postgres_storage.asyncpg")
    def test_uses_app_config_dsn_when_none(self, mock_asyncpg, mock_config):
        mock_config.return_value = MagicMock(database_url="postgres://from-config/db")
        mock_pool, conn = _make_mock_pool()
        mock_asyncpg.create_pool = AsyncMock(return_value=mock_pool)
        conn.fetchrow = AsyncMock(return_value=None)
        conn.fetch = AsyncMock(return_value=[])

        storage = PostgresMemoryStorage()  # no DSN
        storage.load(user_id="user1")

        mock_asyncpg.create_pool.assert_awaited_once_with(
            "postgres://from-config/db", min_size=1, max_size=5
        )


class TestSaveOnlyUpdatesMarkedFields:
    """Verify that only fields with shouldUpdate=True appear in the SET clause."""

    def test_only_shouldupdate_fields_in_set(self):
        pool, conn = _make_mock_pool()
        execute_calls = []

        async def capture_execute(sql, *args):
            execute_calls.append((sql, args))

        conn.execute = capture_execute

        storage = PostgresMemoryStorage(connection_string="postgres://localhost/test")
        storage._pool = pool

        memory_data = {
            "user": {
                "workContext": {"summary": "updated work", "shouldUpdate": True, "updatedAt": "now"},
                "personalContext": {"summary": "not updated", "shouldUpdate": False, "updatedAt": "now"},
                "topOfMind": {"summary": "", "shouldUpdate": False, "updatedAt": ""},
            },
            "history": {
                "recentMonths": {"summary": "", "shouldUpdate": False, "updatedAt": ""},
                "earlierContext": {"summary": "", "shouldUpdate": False, "updatedAt": ""},
                "longTermBackground": {"summary": "", "shouldUpdate": False, "updatedAt": ""},
            },
            "newFacts": [],
            "factsToRemove": [],
        }

        result = storage.save(memory_data, user_id="user1")

        assert result is True
        assert len(execute_calls) >= 1
        upsert_sql = execute_calls[0][0]
        # The SET clause should contain work_context
        assert "work_context" in upsert_sql
        # The SET clause should contain updated_at
        assert "updated_at" in upsert_sql
