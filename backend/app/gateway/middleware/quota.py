"""Per-user token quota enforcement middleware."""

import logging
import os
from collections.abc import Callable

import asyncpg
from fastapi import Request, Response
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

_DSN = os.environ.get("DATABASE_URL", "postgresql://deerflow:deerflow@localhost:5432/deerflow")


async def _get_daily_usage(user_id: str) -> int:
    try:
        conn = await asyncpg.connect(_DSN)
        try:
            from datetime import datetime

            today = datetime.utcnow().date()
            row = await conn.fetchrow("SELECT COALESCE(SUM(total_tokens), 0) as total FROM token_usage WHERE user_id = $1 AND created_at >= $2", user_id, today)
            return row["total"] if row else 0
        finally:
            await conn.close()
    except Exception:
        return 0


async def _get_user_quota(user_id: str) -> int:
    try:
        conn = await asyncpg.connect(_DSN)
        try:
            row = await conn.fetchrow("SELECT quota_daily FROM user_profile WHERE user_id = $1", user_id)
            return row["quota_daily"] if row else 100000
        finally:
            await conn.close()
    except Exception:
        return 100000


def create_quota_middleware() -> Callable:
    async def quota_middleware(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if "/runs/" not in request.url.path:
            return await call_next(request)

        user_id = getattr(request.state, "user_id", None)
        if not user_id:
            return await call_next(request)

        if getattr(request.state, "user_role", "") == "admin":
            return await call_next(request)

        try:
            usage = await _get_daily_usage(user_id)
            quota = await _get_user_quota(user_id)
            if usage >= quota:
                return JSONResponse(status_code=429, content={"detail": f"Daily token quota exceeded ({usage}/{quota})"})
        except Exception:
            logger.debug("Quota check failed, allowing request", exc_info=True)

        return await call_next(request)

    return quota_middleware
