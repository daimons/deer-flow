"""JWT authentication middleware for Gateway API."""

import logging
import os
from collections.abc import Callable

import jwt as pyjwt
from fastapi import Request, Response
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

# Paths that skip authentication
_PUBLIC_PATHS = frozenset({"/health", "/docs", "/redoc", "/openapi.json"})


def create_auth_middleware(secret: str | None = None) -> Callable:
    """Create a JWT auth middleware closure.

    Args:
        secret: JWT secret. If None, reads from BETTER_AUTH_SECRET env var.
    """
    _secret = secret or os.environ.get("BETTER_AUTH_SECRET", "")

    async def auth_middleware(request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Skip auth for public paths
        if request.url.path in _PUBLIC_PATHS:
            return await call_next(request)

        # Extract bearer token
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(status_code=401, content={"detail": "Missing auth token"})

        token = auth_header[7:]  # Remove "Bearer " prefix

        try:
            payload = pyjwt.decode(token, _secret, algorithms=["HS256"])
        except pyjwt.InvalidTokenError:
            return JSONResponse(status_code=401, content={"detail": "Invalid or expired token"})

        user_id = payload.get("sub")
        if not user_id:
            return JSONResponse(status_code=401, content={"detail": "Token missing user ID"})

        # Attach user info to request state
        request.state.user_id = user_id
        request.state.user_role = payload.get("role", "user")

        return await call_next(request)

    return auth_middleware
