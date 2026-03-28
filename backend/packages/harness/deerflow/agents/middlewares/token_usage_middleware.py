"""Middleware for logging LLM token usage."""

import logging
import os
import threading
from typing import override

from langchain.agents import AgentState
from langchain.agents.middleware import AgentMiddleware
from langgraph.runtime import Runtime

logger = logging.getLogger(__name__)

_DSN = os.environ.get("DATABASE_URL", "postgresql://deerflow:deerflow@localhost:5432/deerflow")


class TokenUsageMiddleware(AgentMiddleware):
    """Logs token usage from model response usage_metadata."""

    @override
    def after_model(self, state: AgentState, runtime: Runtime) -> dict | None:
        return self._log_usage(state, runtime)

    @override
    async def aafter_model(self, state: AgentState, runtime: Runtime) -> dict | None:
        return self._log_usage(state, runtime)

    def _log_usage(self, state: AgentState, runtime: Runtime) -> None:
        messages = state.get("messages", [])
        if not messages:
            return None
        last = messages[-1]
        usage = getattr(last, "usage_metadata", None)
        if usage:
            input_tokens = usage.get("input_tokens", 0) or 0
            output_tokens = usage.get("output_tokens", 0) or 0
            total_tokens = usage.get("total_tokens", 0) or 0
            logger.info(
                "LLM token usage: input=%s output=%s total=%s",
                input_tokens,
                output_tokens,
                total_tokens,
            )
            configurable = getattr(runtime, "context", {})
            if callable(getattr(configurable, "get", None)):
                configurable = configurable.get("configurable", {})
            else:
                configurable = {}
            user_id = configurable.get("user_id")
            thread_id = configurable.get("thread_id")
            if user_id:
                t = threading.Thread(
                    target=self._record_usage_to_db,
                    args=(user_id, thread_id, input_tokens, output_tokens, total_tokens),
                    daemon=True,
                )
                t.start()
        return None

    def _record_usage_to_db(self, user_id: str, thread_id: str | None, input_tokens: int, output_tokens: int, total_tokens: int) -> None:
        """Insert token usage record into Postgres (fire-and-forget)."""
        try:
            import asyncio

            import asyncpg

            async def _insert() -> None:
                try:
                    conn = await asyncpg.connect(_DSN)
                    try:
                        await conn.execute(
                            "INSERT INTO token_usage (user_id, thread_id, input_tokens, output_tokens, total_tokens) VALUES ($1, $2, $3, $4, $5)",
                            user_id,
                            thread_id,
                            input_tokens,
                            output_tokens,
                            total_tokens,
                        )
                    finally:
                        await conn.close()
                except Exception:
                    logger.debug("Failed to record token usage to DB", exc_info=True)

            asyncio.run(_insert())
        except Exception:
            logger.debug("Failed to record token usage to DB", exc_info=True)
