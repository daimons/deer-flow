"""Token usage reporting endpoints."""

import logging
import os
from datetime import datetime

import asyncpg
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/usage", tags=["usage"])

_DSN = os.environ.get("DATABASE_URL", "postgresql://deerflow:deerflow@localhost:5432/deerflow")


class UsageSummary(BaseModel):
    total_tokens: int
    input_tokens: int
    output_tokens: int
    request_count: int
    period: str


@router.get("/me")
async def get_my_usage(request: Request) -> dict:
    user_id = request.state.user_id
    conn = await asyncpg.connect(_DSN)
    try:
        today = datetime.utcnow().date()
        month_start = today.replace(day=1)

        daily = await conn.fetchrow(
            "SELECT COALESCE(SUM(total_tokens), 0) as total, COALESCE(SUM(input_tokens), 0) as input, COALESCE(SUM(output_tokens), 0) as output, COUNT(*) as count FROM token_usage WHERE user_id = $1 AND created_at >= $2",
            user_id,
            today,
        )
        monthly = await conn.fetchrow(
            "SELECT COALESCE(SUM(total_tokens), 0) as total, COALESCE(SUM(input_tokens), 0) as input, COALESCE(SUM(output_tokens), 0) as output, COUNT(*) as count FROM token_usage WHERE user_id = $1 AND created_at >= $2",
            user_id,
            month_start,
        )

        return {
            "daily": {"total_tokens": daily["total"], "input_tokens": daily["input"], "output_tokens": daily["output"], "request_count": daily["count"], "period": "today"},
            "monthly": {"total_tokens": monthly["total"], "input_tokens": monthly["input"], "output_tokens": monthly["output"], "request_count": monthly["count"], "period": "month"},
        }
    finally:
        await conn.close()


@router.get("/admin/all")
async def get_all_usage(request: Request) -> dict:
    if getattr(request.state, "user_role", "") != "admin":
        raise HTTPException(403, "Admin only")
    conn = await asyncpg.connect(_DSN)
    try:
        rows = await conn.fetch(
            "SELECT user_id, COALESCE(SUM(total_tokens), 0) as total, COUNT(*) as count FROM token_usage WHERE created_at >= (NOW() - INTERVAL '30 days') GROUP BY user_id ORDER BY total DESC",
        )
        return {"users": [{"user_id": r["user_id"], "total_tokens": r["total"], "request_count": r["count"]} for r in rows]}
    finally:
        await conn.close()
