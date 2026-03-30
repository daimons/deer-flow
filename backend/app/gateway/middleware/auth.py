"""JWT/Session authentication middleware for Gateway API."""

import logging
import os
from collections.abc import Callable

import jwt as pyjwt
from fastapi import Request, Response
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

# Paths that skip authentication entirely
_PUBLIC_PATHS = frozenset({"/health", "/docs", "/redoc", "/openapi.json"})

# Paths that require authentication (return 401 if no token)
# All other paths allow anonymous access (user_id=None) for backward compat
_AUTH_REQUIRED_PREFIXES = ("/api/langgraph/", "/api/usage/", "/api/users/", "/api/knowledge/")


def _set_anonymous(request: Request) -> None:
    request.state.user_id = None
    request.state.user_role = "anonymous"


def create_auth_middleware(secret: str | None = None, jwks_url: str | None = None) -> Callable:
    """Create an auth middleware that supports multiple auth methods.

    Auth methods tried in order:
    1. Bearer JWT token (via JWKS or shared secret)
    2. Session token validation (via better-auth API)
    """
    _secret = secret or os.environ.get("BETTER_AUTH_SECRET", "")
    _jwks_url = jwks_url or os.environ.get(
        "BETTER_AUTH_JWKS_URL",
        "http://localhost:3000/api/auth/jwks",
    )
    _auth_base = os.environ.get("BETTER_AUTH_URL", "http://localhost:3000")

    _jwks_client: pyjwt.PyJWKClient | None = None

    def _get_jwks_client() -> pyjwt.PyJWKClient:
        nonlocal _jwks_client
        if _jwks_client is None:
            _jwks_client = pyjwt.PyJWKClient(_jwks_url, cache_keys=True, lifespan=300)
        return _jwks_client

    def _decode_jwt(token: str) -> dict | None:
        """Try to decode a JWT token via JWKS then HS256."""
        # Try JWKS (EdDSA/RS256)
        try:
            client = _get_jwks_client()
            signing_key = client.get_signing_key_from_jwt(token)
            return pyjwt.decode(token, signing_key.key, algorithms=["EdDSA", "RS256", "ES256"])
        except Exception as e:
            logger.debug("JWKS decode failed: %s", e)

        # Fall back to HS256
        if _secret:
            try:
                return pyjwt.decode(token, _secret, algorithms=["HS256"])
            except pyjwt.InvalidTokenError as e:
                logger.debug("HS256 decode failed: %s", e)

        return None

    async def _validate_session(session_token: str) -> dict | None:
        """Validate session token via better-auth API."""
        import httpx
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    f"{_auth_base}/api/auth/get-session",
                    headers={"Cookie": f"better-auth.session_token={session_token}"},
                    timeout=5,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    user = data.get("user", {})
                    if user.get("id"):
                        return {"sub": user["id"], "email": user.get("email"), "role": "user"}
        except Exception as e:
            logger.debug("Session validation failed: %s", e)
        return None

    async def _get_user_role(user_id: str) -> str:
        """Fetch actual role from user_profile table."""
        import asyncpg as _asyncpg
        try:
            conn = await _asyncpg.connect(_DSN)
            try:
                row = await conn.fetchrow("SELECT role FROM user_profile WHERE user_id = $1", user_id)
                return row["role"] if row else "user"
            finally:
                await conn.close()
        except Exception:
            return "user"

    _DSN = os.environ.get("DATABASE_URL", "postgresql://linjiaqian@localhost:5432/deerflow")

    async def auth_middleware(request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Skip auth for public paths
        if request.url.path in _PUBLIC_PATHS:
            return await call_next(request)

        auth_required = any(request.url.path.startswith(p) for p in _AUTH_REQUIRED_PREFIXES)

        user_id = None

        # Method 1: Bearer JWT token
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
            payload = _decode_jwt(token)
            if payload and payload.get("sub"):
                user_id = payload["sub"]

        # Method 2: Session cookie
        if not user_id:
            session_token = (
                request.cookies.get("better-auth.session_token")
                or request.cookies.get("__Secure-better-auth.session_token")
            )
            if session_token:
                payload = await _validate_session(session_token)
                if payload and payload.get("sub"):
                    user_id = payload["sub"]

        if user_id:
            request.state.user_id = user_id
            request.state.user_role = await _get_user_role(user_id)
            return await call_next(request)

        # No valid auth found
        if auth_required:
            return JSONResponse(status_code=401, content={"detail": "Authentication required"})

        _set_anonymous(request)
        return await call_next(request)

    return auth_middleware
