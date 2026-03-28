"""Admin user management endpoints."""

import logging
import os

import asyncpg
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/users", tags=["users"])

_DSN = os.environ.get("DATABASE_URL", "postgresql://deerflow:deerflow@localhost:5432/deerflow")


class UpdateUserRequest(BaseModel):
    role: str | None = None
    display_name: str | None = None
    quota_daily: int | None = None
    quota_monthly: int | None = None
    is_active: bool | None = None


def _require_admin(request: Request):
    if getattr(request.state, "user_role", "") != "admin":
        raise HTTPException(403, "Admin only")


@router.get("/")
async def list_users(request: Request) -> dict:
    _require_admin(request)
    conn = await asyncpg.connect(_DSN)
    try:
        rows = await conn.fetch("SELECT * FROM user_profile ORDER BY created_at DESC")
        return {"users": [dict(r) for r in rows]}
    finally:
        await conn.close()


@router.get("/me/profile")
async def get_my_profile(request: Request) -> dict:
    user_id = request.state.user_id
    conn = await asyncpg.connect(_DSN)
    try:
        row = await conn.fetchrow("SELECT * FROM user_profile WHERE user_id = $1", user_id)
        if not row:
            await conn.execute("INSERT INTO user_profile (user_id) VALUES ($1) ON CONFLICT DO NOTHING", user_id)
            row = await conn.fetchrow("SELECT * FROM user_profile WHERE user_id = $1", user_id)
        return dict(row) if row else {"user_id": user_id, "role": "user"}
    finally:
        await conn.close()


@router.get("/{user_id}")
async def get_user(request: Request, user_id: str) -> dict:
    _require_admin(request)
    conn = await asyncpg.connect(_DSN)
    try:
        row = await conn.fetchrow("SELECT * FROM user_profile WHERE user_id = $1", user_id)
        if not row:
            raise HTTPException(404, "User not found")
        return dict(row)
    finally:
        await conn.close()


@router.patch("/{user_id}")
async def update_user(request: Request, user_id: str, body: UpdateUserRequest) -> dict:
    _require_admin(request)
    conn = await asyncpg.connect(_DSN)
    try:
        updates = {k: v for k, v in body.model_dump().items() if v is not None}
        if not updates:
            raise HTTPException(400, "No fields to update")
        set_clauses = ", ".join(f"{k} = ${i+2}" for i, k in enumerate(updates))
        values = [user_id, *updates.values()]
        await conn.execute(f"UPDATE user_profile SET {set_clauses}, updated_at = NOW() WHERE user_id = $1", *values)
        row = await conn.fetchrow("SELECT * FROM user_profile WHERE user_id = $1", user_id)
        return dict(row) if row else {}
    finally:
        await conn.close()
