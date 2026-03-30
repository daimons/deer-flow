"""Knowledge base management and search API."""

import asyncio
import logging
import uuid
from pathlib import Path

import asyncpg
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

from deerflow.config.app_config import get_app_config
from deerflow.knowledge.storage import LocalStorageBackend

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])

_storage = LocalStorageBackend()
_pool: asyncpg.Pool | None = None


async def _get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        dsn = get_app_config().database_url
        _pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5)
    return _pool


def _require_role(request: Request, allowed: set[str]) -> str:
    user_id = getattr(request.state, "user_id", None)
    role = getattr(request.state, "user_role", "anonymous")
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required")
    if role not in allowed:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return user_id


class CreateBaseRequest(BaseModel):
    name: str
    description: str = ""
    is_public: bool = False


class UpdateBaseRequest(BaseModel):
    name: str | None = None
    description: str | None = None


class SearchRequest(BaseModel):
    query: str
    base_ids: list[str] | None = None
    top_k: int = 5


@router.post("/bases")
async def create_base(request: Request, body: CreateBaseRequest) -> dict:
    user_id = _require_role(request, {"admin", "editor"})
    role = request.state.user_role
    if body.is_public and role != "admin":
        raise HTTPException(status_code=403, detail="Only admin can create public knowledge bases")
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO knowledge_base (name, description, owner_id, is_public) VALUES ($1, $2, $3, $4) RETURNING id, created_at",
            body.name, body.description, None if body.is_public else user_id, body.is_public,
        )
    return {"id": str(row["id"]), "name": body.name, "created_at": row["created_at"].isoformat()}


@router.get("/bases")
async def list_bases(request: Request) -> dict:
    user_id = getattr(request.state, "user_id", None)
    pool = await _get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT kb.id, kb.name, kb.description, kb.owner_id, kb.is_public,
                      kb.created_at, kb.updated_at,
                      COUNT(kd.id) AS doc_count,
                      COUNT(CASE WHEN kd.status = 'ready' THEN 1 END) AS ready_count
               FROM knowledge_base kb
               LEFT JOIN knowledge_document kd ON kd.base_id = kb.id
               WHERE kb.is_public = TRUE OR kb.owner_id = $1
               GROUP BY kb.id
               ORDER BY kb.is_public DESC, kb.created_at DESC""",
            user_id,
        )
    return {
        "bases": [
            {
                "id": str(r["id"]), "name": r["name"], "description": r["description"] or "",
                "owner_id": r["owner_id"], "is_public": r["is_public"],
                "doc_count": r["doc_count"], "ready_count": r["ready_count"],
                "created_at": r["created_at"].isoformat(), "updated_at": r["updated_at"].isoformat(),
            }
            for r in rows
        ]
    }


@router.put("/bases/{base_id}")
async def update_base(request: Request, base_id: str, body: UpdateBaseRequest) -> dict:
    user_id = _require_role(request, {"admin", "editor"})
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT owner_id, is_public FROM knowledge_base WHERE id = $1", uuid.UUID(base_id))
        if not row:
            raise HTTPException(status_code=404, detail="Knowledge base not found")
        role = request.state.user_role
        if row["is_public"] and role != "admin":
            raise HTTPException(status_code=403, detail="Only admin can modify public knowledge bases")
        if not row["is_public"] and row["owner_id"] != user_id and role != "admin":
            raise HTTPException(status_code=403, detail="Not your knowledge base")
        updates = {}
        if body.name is not None:
            updates["name"] = body.name
        if body.description is not None:
            updates["description"] = body.description
        if updates:
            set_clause = ", ".join(f"{k} = ${i+2}" for i, k in enumerate(updates.keys()))
            await conn.execute(
                f"UPDATE knowledge_base SET {set_clause}, updated_at = NOW() WHERE id = $1",
                uuid.UUID(base_id), *updates.values(),
            )
    return {"success": True}


@router.delete("/bases/{base_id}")
async def delete_base(request: Request, base_id: str) -> dict:
    user_id = _require_role(request, {"admin", "editor"})
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT owner_id, is_public FROM knowledge_base WHERE id = $1", uuid.UUID(base_id))
        if not row:
            raise HTTPException(status_code=404, detail="Knowledge base not found")
        role = request.state.user_role
        if row["is_public"] and role != "admin":
            raise HTTPException(status_code=403, detail="Only admin can delete public knowledge bases")
        if not row["is_public"] and row["owner_id"] != user_id and role != "admin":
            raise HTTPException(status_code=403, detail="Not your knowledge base")
        await conn.execute("DELETE FROM knowledge_base WHERE id = $1", uuid.UUID(base_id))
    return {"success": True}


@router.post("/bases/{base_id}/documents")
async def upload_documents(request: Request, base_id: str, files: list[UploadFile] = File(...)) -> dict:
    user_id = _require_role(request, {"admin", "editor"})
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT owner_id, is_public FROM knowledge_base WHERE id = $1", uuid.UUID(base_id))
        if not row:
            raise HTTPException(status_code=404, detail="Knowledge base not found")
        role = request.state.user_role
        if row["is_public"] and role != "admin":
            raise HTTPException(status_code=403, detail="Only admin can upload to public knowledge bases")
        if not row["is_public"] and row["owner_id"] != user_id and role != "admin":
            raise HTTPException(status_code=403, detail="Not your knowledge base")

    uploaded = []
    for file in files:
        if not file.filename:
            continue
        doc_id = str(uuid.uuid4())
        content = await file.read()
        file_size = len(content)
        file_ext = Path(file.filename).suffix.lower().lstrip(".")
        file_path = _storage.save(base_id, doc_id, file.filename, content)
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO knowledge_document (id, base_id, filename, file_type, file_size, uploaded_by) VALUES ($1, $2, $3, $4, $5, $6)",
                uuid.UUID(doc_id), uuid.UUID(base_id), file.filename, file_ext, file_size, user_id,
            )
        # Lazy import to avoid import chain
        from deerflow.knowledge.processor import process_document
        asyncio.create_task(process_document(pool, doc_id, file_path, file.filename))
        uploaded.append({"id": doc_id, "filename": file.filename, "file_type": file_ext, "file_size": file_size, "status": "pending"})

    return {"success": True, "documents": uploaded}


@router.get("/bases/{base_id}/documents")
async def list_documents(request: Request, base_id: str) -> dict:
    user_id = getattr(request.state, "user_id", None)
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT owner_id, is_public FROM knowledge_base WHERE id = $1", uuid.UUID(base_id))
        if not row:
            raise HTTPException(status_code=404, detail="Knowledge base not found")
        if not row["is_public"] and row["owner_id"] != user_id:
            role = getattr(request.state, "user_role", "anonymous")
            if role != "admin":
                raise HTTPException(status_code=403, detail="Access denied")
        rows = await conn.fetch(
            "SELECT id, filename, file_type, file_size, status, chunk_count, error_message, uploaded_by, created_at, updated_at FROM knowledge_document WHERE base_id = $1 ORDER BY created_at DESC",
            uuid.UUID(base_id),
        )
    return {
        "documents": [
            {
                "id": str(r["id"]), "filename": r["filename"], "file_type": r["file_type"],
                "file_size": r["file_size"], "status": r["status"], "chunk_count": r["chunk_count"],
                "error_message": r["error_message"], "uploaded_by": r["uploaded_by"],
                "created_at": r["created_at"].isoformat(), "updated_at": r["updated_at"].isoformat(),
            }
            for r in rows
        ]
    }


@router.get("/documents/{document_id}")
async def get_document(request: Request, document_id: str) -> dict:
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT d.*, kb.owner_id AS base_owner, kb.is_public FROM knowledge_document d JOIN knowledge_base kb ON kb.id = d.base_id WHERE d.id = $1",
            uuid.UUID(document_id),
        )
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")
    user_id = getattr(request.state, "user_id", None)
    role = getattr(request.state, "user_role", "anonymous")
    if not row["is_public"] and row["base_owner"] != user_id and role != "admin":
        raise HTTPException(status_code=403, detail="Access denied")
    return {
        "id": str(row["id"]), "base_id": str(row["base_id"]), "filename": row["filename"],
        "file_type": row["file_type"], "file_size": row["file_size"], "status": row["status"],
        "chunk_count": row["chunk_count"], "error_message": row["error_message"],
        "uploaded_by": row["uploaded_by"],
        "created_at": row["created_at"].isoformat(), "updated_at": row["updated_at"].isoformat(),
    }


@router.delete("/documents/{document_id}")
async def delete_document(request: Request, document_id: str) -> dict:
    user_id = _require_role(request, {"admin", "editor"})
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT d.base_id, d.filename, kb.owner_id AS base_owner, kb.is_public FROM knowledge_document d JOIN knowledge_base kb ON kb.id = d.base_id WHERE d.id = $1",
            uuid.UUID(document_id),
        )
        if not row:
            raise HTTPException(status_code=404, detail="Document not found")
        role = request.state.user_role
        if row["is_public"] and role != "admin":
            raise HTTPException(status_code=403, detail="Only admin can delete from public knowledge bases")
        if not row["is_public"] and row["base_owner"] != user_id and role != "admin":
            raise HTTPException(status_code=403, detail="Not your knowledge base")
        await conn.execute("DELETE FROM knowledge_document WHERE id = $1", uuid.UUID(document_id))
    _storage.delete(str(row["base_id"]), document_id, row["filename"])
    return {"success": True}


@router.post("/quick-upload")
async def quick_upload(request: Request, files: list[UploadFile] = File(...)) -> dict:
    user_id = _require_role(request, {"admin", "editor"})
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id FROM knowledge_base WHERE owner_id = $1 AND is_public = FALSE ORDER BY created_at LIMIT 1",
            user_id,
        )
        if row:
            base_id = str(row["id"])
        else:
            new_row = await conn.fetchrow(
                "INSERT INTO knowledge_base (name, description, owner_id, is_public) VALUES ('My Knowledge Base', 'Auto-created personal knowledge base', $1, FALSE) RETURNING id",
                user_id,
            )
            base_id = str(new_row["id"])

    uploaded = []
    for file in files:
        if not file.filename:
            continue
        doc_id = str(uuid.uuid4())
        content = await file.read()
        file_size = len(content)
        file_ext = Path(file.filename).suffix.lower().lstrip(".")
        file_path = _storage.save(base_id, doc_id, file.filename, content)
        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO knowledge_document (id, base_id, filename, file_type, file_size, uploaded_by) VALUES ($1, $2, $3, $4, $5, $6)",
                uuid.UUID(doc_id), uuid.UUID(base_id), file.filename, file_ext, file_size, user_id,
            )
        from deerflow.knowledge.processor import process_document
        asyncio.create_task(process_document(pool, doc_id, file_path, file.filename))
        uploaded.append({"id": doc_id, "filename": file.filename, "status": "pending"})

    return {"success": True, "base_id": base_id, "documents": uploaded}


@router.post("/search")
async def search(request: Request, body: SearchRequest) -> dict:
    user_id = getattr(request.state, "user_id", None)
    pool = await _get_pool()
    from deerflow.knowledge.retriever import search_knowledge as _search_knowledge
    results = await _search_knowledge(
        pool=pool, query=body.query, user_id=user_id,
        base_ids=body.base_ids, top_k=body.top_k,
    )
    return {
        "results": [
            {
                "chunk_id": r.chunk_id, "content": r.content,
                "score": round(r.rrf_score, 4), "metadata": r.metadata,
                "document_filename": r.document_filename, "document_id": r.document_id,
            }
            for r in results
        ]
    }
