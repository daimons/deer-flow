"""PostgreSQL + pgvector memory storage backend."""

import asyncio
import json
import logging
import uuid
from datetime import datetime
from typing import Any

import asyncpg

from deerflow.agents.memory.embedding import generate_embedding
from deerflow.agents.memory.storage import MemoryStorage, create_empty_memory
from deerflow.config.app_config import get_app_config

logger = logging.getLogger(__name__)


def _run_async(coro):
    """Run an async coroutine from a sync context.

    The memory system calls sync methods from background threads, so we need
    a helper to bridge sync -> async.  We try to get the running loop first;
    if there is one (and we are NOT in it), we schedule onto it.  Otherwise
    we create a fresh loop for this call.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None and loop.is_running():
        # We are inside an async context (e.g. FastAPI).  Create a new loop
        # on this thread -- but since there is already a running loop, we
        # must use a new event loop in a new thread.
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()

    return asyncio.run(coro)


class PostgresMemoryStorage(MemoryStorage):
    """Postgres + pgvector backed memory storage.

    Stores structured user memory context and discrete facts (with vector
    embeddings) in PostgreSQL tables ``user_memory_context`` and
    ``user_memory_fact`` respectively.
    """

    def __init__(self, connection_string: str | None = None):
        """Initialize with a DSN.  Pool creation is lazy.

        Args:
            connection_string: PostgreSQL DSN.  When ``None`` the value is read
                from ``AppConfig.database_url`` at first use.
        """
        self._dsn = connection_string
        self._pool: asyncpg.Pool | None = None

    async def _get_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            dsn = self._dsn
            if dsn is None:
                dsn = get_app_config().database_url
            self._pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5)
        return self._pool

    # ------------------------------------------------------------------
    # ABC implementations (sync wrappers around async internals)
    # ------------------------------------------------------------------

    def load(self, user_id: str | None = None, agent_name: str | None = None) -> dict[str, Any]:
        """Load memory for *user_id* from Postgres."""
        if user_id is None:
            return create_empty_memory()
        return _run_async(self._load_async(user_id))

    def reload(self, user_id: str | None = None, agent_name: str | None = None) -> dict[str, Any]:
        """Reload is identical to load -- no cache layer in Postgres backend."""
        return self.load(user_id=user_id, agent_name=agent_name)

    def save(self, memory_data: dict[str, Any], user_id: str | None = None, agent_name: str | None = None) -> bool:
        """Save (upsert) memory data for *user_id*."""
        if user_id is None:
            logger.warning("PostgresMemoryStorage.save() called without user_id; skipping")
            return False
        return _run_async(self._save_async(user_id, memory_data))

    # ------------------------------------------------------------------
    # Extra method (not part of ABC)
    # ------------------------------------------------------------------

    def search_facts(self, user_id: str, query_embedding: list[float], limit: int = 10) -> list[dict[str, Any]]:
        """Search facts by cosine similarity using pgvector.

        Args:
            user_id: User whose facts to search.
            query_embedding: 768-dim query vector.
            limit: Max results.

        Returns:
            List of fact dicts sorted by similarity (most similar first).
        """
        return _run_async(self._search_facts_async(user_id, query_embedding, limit))

    # ------------------------------------------------------------------
    # Async internals
    # ------------------------------------------------------------------

    async def _load_async(self, user_id: str) -> dict[str, Any]:
        pool = await self._get_pool()

        memory = create_empty_memory()

        async with pool.acquire() as conn:
            # Load context row
            row = await conn.fetchrow(
                "SELECT version, work_context, personal_context, top_of_mind, "
                "recent_months, earlier_context, long_term_bg, updated_at "
                "FROM user_memory_context WHERE user_id = $1",
                user_id,
            )
            if row is not None:
                memory["version"] = row["version"] or "1.0"
                memory["lastUpdated"] = row["updated_at"].isoformat() + "Z" if row["updated_at"] else ""
                memory["user"]["workContext"] = json.loads(row["work_context"]) if row["work_context"] else {"summary": "", "updatedAt": ""}
                memory["user"]["personalContext"] = json.loads(row["personal_context"]) if row["personal_context"] else {"summary": "", "updatedAt": ""}
                memory["user"]["topOfMind"] = json.loads(row["top_of_mind"]) if row["top_of_mind"] else {"summary": "", "updatedAt": ""}
                memory["history"]["recentMonths"] = json.loads(row["recent_months"]) if row["recent_months"] else {"summary": "", "updatedAt": ""}
                memory["history"]["earlierContext"] = json.loads(row["earlier_context"]) if row["earlier_context"] else {"summary": "", "updatedAt": ""}
                memory["history"]["longTermBackground"] = json.loads(row["long_term_bg"]) if row["long_term_bg"] else {"summary": "", "updatedAt": ""}

            # Load facts
            fact_rows = await conn.fetch(
                "SELECT id, content, category, confidence, source, created_at "
                "FROM user_memory_fact WHERE user_id = $1 ORDER BY created_at DESC",
                user_id,
            )
            memory["facts"] = [
                {
                    "id": r["id"],
                    "content": r["content"],
                    "category": r["category"],
                    "confidence": r["confidence"],
                    "source": r["source"] or "",
                    "createdAt": r["created_at"].isoformat() + "Z" if r["created_at"] else "",
                }
                for r in fact_rows
            ]

        return memory

    async def _save_async(self, user_id: str, memory_data: dict[str, Any]) -> bool:
        """Upsert context and add/remove facts."""
        pool = await self._get_pool()
        now = datetime.utcnow()

        try:
            async with pool.acquire() as conn:
                async with conn.transaction():
                    # --- Upsert context ---
                    user_section = memory_data.get("user", {})
                    history_section = memory_data.get("history", {})

                    # Build SET clauses: only update fields where shouldUpdate is True
                    set_parts: list[str] = []
                    values: list[Any] = [user_id]  # $1 = user_id
                    param_idx = 2

                    field_map = {
                        "work_context": user_section.get("workContext", {}),
                        "personal_context": user_section.get("personalContext", {}),
                        "top_of_mind": user_section.get("topOfMind", {}),
                        "recent_months": history_section.get("recentMonths", {}),
                        "earlier_context": history_section.get("earlierContext", {}),
                        "long_term_bg": history_section.get("longTermBackground", {}),
                    }

                    insert_columns = ["user_id"]
                    insert_placeholders = ["$1"]
                    insert_values_for_all: dict[str, str | None] = {}

                    for col, section_data in field_map.items():
                        should_update = section_data.get("shouldUpdate", False) if isinstance(section_data, dict) else False
                        if should_update:
                            # Produce a clean JSON value (without shouldUpdate key)
                            clean = {k: v for k, v in section_data.items() if k != "shouldUpdate"}
                            json_val = json.dumps(clean)
                            set_parts.append(f"{col} = ${param_idx}")
                            values.append(json_val)
                            insert_columns.append(col)
                            insert_placeholders.append(f"${param_idx}")
                            insert_values_for_all[col] = json_val
                            param_idx += 1
                        else:
                            # For insert, if it wasn't marked shouldUpdate but has data (e.g. from load),
                            # include the data for the initial insert
                            if isinstance(section_data, dict) and section_data.get("summary"):
                                clean = {k: v for k, v in section_data.items() if k != "shouldUpdate"}
                                json_val = json.dumps(clean)
                                insert_columns.append(col)
                                insert_placeholders.append(f"${param_idx}")
                                values.append(json_val)
                                param_idx += 1

                    # Always update updated_at
                    set_parts.append(f"updated_at = ${param_idx}")
                    insert_columns.append("updated_at")
                    insert_placeholders.append(f"${param_idx}")
                    values.append(now)
                    param_idx += 1

                    if set_parts:
                        conflict_set = ", ".join(set_parts)
                    else:
                        conflict_set = f"updated_at = ${param_idx - 1}"

                    upsert_sql = (
                        f"INSERT INTO user_memory_context ({', '.join(insert_columns)}) "
                        f"VALUES ({', '.join(insert_placeholders)}) "
                        f"ON CONFLICT (user_id) DO UPDATE SET {conflict_set}"
                    )
                    await conn.execute(upsert_sql, *values)

                    # --- Remove facts ---
                    facts_to_remove = memory_data.get("factsToRemove", [])
                    if facts_to_remove:
                        await conn.execute(
                            "DELETE FROM user_memory_fact WHERE user_id = $1 AND id = ANY($2::text[])",
                            user_id,
                            facts_to_remove,
                        )

                    # --- Add new facts ---
                    new_facts = memory_data.get("newFacts", [])
                    for fact in new_facts:
                        content = fact.get("content", "").strip()
                        if not content:
                            continue
                        confidence = fact.get("confidence", 0.7)
                        category = fact.get("category", "context")
                        source = fact.get("source", "")
                        fact_id = fact.get("id", f"fact_{uuid.uuid4().hex[:8]}")

                        embedding = generate_embedding(content)
                        embedding_str = "[" + ",".join(str(v) for v in embedding) + "]"

                        await conn.execute(
                            "INSERT INTO user_memory_fact (id, user_id, content, category, confidence, embedding, source) "
                            "VALUES ($1, $2, $3, $4, $5, $6::vector, $7) "
                            "ON CONFLICT (id) DO NOTHING",
                            fact_id,
                            user_id,
                            content,
                            category,
                            confidence,
                            embedding_str,
                            source,
                        )

            logger.info("Memory saved to Postgres for user %s", user_id)
            return True

        except Exception:
            logger.exception("Failed to save memory to Postgres for user %s", user_id)
            return False

    async def _search_facts_async(self, user_id: str, query_embedding: list[float], limit: int = 10) -> list[dict[str, Any]]:
        pool = await self._get_pool()
        embedding_str = "[" + ",".join(str(v) for v in query_embedding) + "]"

        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, content, category, confidence, source, created_at, "
                "1 - (embedding <=> $2::vector) AS similarity "
                "FROM user_memory_fact "
                "WHERE user_id = $1 "
                "ORDER BY embedding <=> $2::vector "
                "LIMIT $3",
                user_id,
                embedding_str,
                limit,
            )

        return [
            {
                "id": r["id"],
                "content": r["content"],
                "category": r["category"],
                "confidence": r["confidence"],
                "source": r["source"] or "",
                "createdAt": r["created_at"].isoformat() + "Z" if r["created_at"] else "",
                "similarity": float(r["similarity"]),
            }
            for r in rows
        ]
