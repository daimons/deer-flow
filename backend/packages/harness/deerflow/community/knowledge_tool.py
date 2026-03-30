"""Knowledge base search tool for LangGraph agents."""

from __future__ import annotations

import asyncio
import logging

import asyncpg

logger = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None
_current_user_id: str | None = None


async def _get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        from deerflow.config.app_config import get_app_config
        dsn = get_app_config().database_url
        _pool = await asyncpg.create_pool(dsn, min_size=1, max_size=3)
    return _pool


def _run_async(coro):
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop is not None and loop.is_running():
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, coro).result()
    return asyncio.run(coro)


def set_current_user(user_id: str | None) -> None:
    """Set the current user for knowledge base permission filtering."""
    global _current_user_id
    _current_user_id = user_id


def search_knowledge_tool(query: str, base_ids: str | None = None) -> str:
    """Search the knowledge base for relevant document content.

    Use this tool when the user's question may involve knowledge from uploaded documents
    in the knowledge base. Returns relevant text chunks with source information.

    Args:
        query: The search query. Rephrase the user's question as a clear, standalone search query.
        base_ids: Optional comma-separated list of knowledge base IDs to search. If omitted, searches all accessible bases.

    Returns:
        Formatted search results with content and source citations.
    """
    parsed_base_ids = None
    if base_ids:
        parsed_base_ids = [bid.strip() for bid in base_ids.split(",") if bid.strip()]

    async def _do_search():
        pool = await _get_pool()
        from deerflow.knowledge.retriever import search_knowledge
        return await search_knowledge(
            pool=pool,
            query=query,
            user_id=_current_user_id,
            base_ids=parsed_base_ids,
            top_k=5,
            rrf_k=60,
        )

    results = _run_async(_do_search())

    if not results:
        return "No relevant documents found in the knowledge base."

    parts = [f"Found {len(results)} relevant knowledge base results:\n"]
    for i, r in enumerate(results, 1):
        source = r.document_filename
        heading = r.metadata.get("heading", "")
        page = r.metadata.get("page", "")
        loc = f" (heading: {heading})" if heading else ""
        loc += f" (page: {page})" if page else ""
        parts.append(f"--- Result {i} [Source: {source}{loc}, Relevance: {r.rrf_score:.3f}] ---")
        parts.append(r.content)
        parts.append("")

    return "\n".join(parts)
