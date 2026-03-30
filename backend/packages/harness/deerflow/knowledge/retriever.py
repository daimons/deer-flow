"""Four-layer knowledge base retrieval engine.

L1: Vector search (pgvector cosine similarity)
L2: Full-text search (PostgreSQL tsvector)
L3: Metadata filtering (user permissions, base_id)
L4: Agent orchestration (handled at tool level)
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field

import asyncpg

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    chunk_id: str
    content: str
    score: float
    metadata: dict
    is_public: bool = False
    rrf_score: float = 0.0
    document_filename: str = ""
    document_id: str = ""


def rrf_fusion(
    vector_results: list[SearchResult],
    fts_results: list[SearchResult],
    k: int = 60,
    top_k: int = 5,
    public_boost: float = 1.1,
) -> list[SearchResult]:
    """Reciprocal Rank Fusion to merge vector and full-text results."""
    scores: dict[str, float] = {}
    result_map: dict[str, SearchResult] = {}

    for rank, r in enumerate(vector_results, start=1):
        scores[r.chunk_id] = scores.get(r.chunk_id, 0) + 1.0 / (k + rank)
        result_map[r.chunk_id] = r

    for rank, r in enumerate(fts_results, start=1):
        scores[r.chunk_id] = scores.get(r.chunk_id, 0) + 1.0 / (k + rank)
        if r.chunk_id not in result_map:
            result_map[r.chunk_id] = r

    for chunk_id, score in scores.items():
        if result_map[chunk_id].is_public:
            scores[chunk_id] = score * public_boost

    sorted_ids = sorted(scores.keys(), key=lambda cid: scores[cid], reverse=True)

    results: list[SearchResult] = []
    for cid in sorted_ids[:top_k]:
        r = result_map[cid]
        r.rrf_score = scores[cid]
        results.append(r)

    return results


async def search_knowledge(
    pool: asyncpg.Pool,
    query: str,
    user_id: str | None,
    base_ids: list[str] | None = None,
    top_k: int = 5,
    vector_top_n: int = 20,
    fts_top_n: int = 20,
    rrf_k: int = 60,
    public_boost: float = 1.1,
) -> list[SearchResult]:
    """Hybrid search: L1 vector + L2 full-text + L3 metadata filter."""
    from deerflow.agents.memory.embedding import generate_embedding

    query_embedding = generate_embedding(query)

    async with pool.acquire() as conn:
        if base_ids:
            visible_base_ids = [uuid.UUID(bid) for bid in base_ids]
        else:
            rows = await conn.fetch(
                "SELECT id, is_public FROM knowledge_base WHERE is_public = TRUE OR owner_id = $1",
                user_id,
            )
            visible_base_ids = [row["id"] for row in rows]

        if not visible_base_ids:
            return []

        public_base_ids = set()
        pub_rows = await conn.fetch(
            "SELECT id FROM knowledge_base WHERE id = ANY($1) AND is_public = TRUE",
            visible_base_ids,
        )
        public_base_ids = {row["id"] for row in pub_rows}

        doc_rows = await conn.fetch(
            "SELECT d.id, d.base_id, d.filename FROM knowledge_document d WHERE d.base_id = ANY($1) AND d.status = 'ready'",
            visible_base_ids,
        )
        if not doc_rows:
            return []

        doc_ids = [row["id"] for row in doc_rows]
        doc_info = {row["id"]: {"base_id": row["base_id"], "filename": row["filename"]} for row in doc_rows}

        # L1: Vector search
        vector_rows = await conn.fetch(
            """SELECT c.id, c.content, c.metadata, c.document_id,
                      1 - (c.embedding <=> $1::vector) AS similarity
               FROM knowledge_chunk c
               WHERE c.document_id = ANY($2)
                 AND c.embedding IS NOT NULL
               ORDER BY c.embedding <=> $1::vector
               LIMIT $3""",
            str(query_embedding),
            doc_ids,
            vector_top_n,
        )

        vector_results: list[SearchResult] = []
        for row in vector_rows:
            info = doc_info.get(row["document_id"], {})
            base_id = info.get("base_id")
            vector_results.append(
                SearchResult(
                    chunk_id=str(row["id"]),
                    content=row["content"],
                    score=float(row["similarity"]),
                    metadata=json.loads(row["metadata"]) if row["metadata"] else {},
                    is_public=base_id in public_base_ids,
                    document_filename=info.get("filename", ""),
                    document_id=str(row["document_id"]),
                )
            )

        # L2: Full-text search
        fts_rows = await conn.fetch(
            """SELECT c.id, c.content, c.metadata, c.document_id,
                      ts_rank(c.tsv, plainto_tsquery('simple', $1)) AS rank
               FROM knowledge_chunk c
               WHERE c.document_id = ANY($2)
                 AND c.tsv @@ plainto_tsquery('simple', $1)
               ORDER BY rank DESC
               LIMIT $3""",
            query,
            doc_ids,
            fts_top_n,
        )

        fts_results: list[SearchResult] = []
        for row in fts_rows:
            info = doc_info.get(row["document_id"], {})
            base_id = info.get("base_id")
            fts_results.append(
                SearchResult(
                    chunk_id=str(row["id"]),
                    content=row["content"],
                    score=float(row["rank"]),
                    metadata=json.loads(row["metadata"]) if row["metadata"] else {},
                    is_public=base_id in public_base_ids,
                    document_filename=info.get("filename", ""),
                    document_id=str(row["document_id"]),
                )
            )

        return rrf_fusion(vector_results, fts_results, k=rrf_k, top_k=top_k, public_boost=public_boost)
