"""LangGraph streaming proxy with user_id injection.

Proxies all /api/langgraph/* requests to the LangGraph server,
injecting user_id into thread metadata and config.configurable.
"""

import logging
import os

import httpx
from fastapi import APIRouter, Request
from starlette.responses import Response, StreamingResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/langgraph", tags=["langgraph"])

_LANGGRAPH_URL = os.environ.get("LANGGRAPH_URL", "http://localhost:2024")
_TIMEOUT = 300.0

# Shared httpx client — created lazily
_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(base_url=_LANGGRAPH_URL, timeout=_TIMEOUT)
    return _client


def _inject_user_context(body: dict, user_id: str, path: str) -> dict:
    """Inject user_id into request body for LangGraph."""
    body = dict(body)  # shallow copy

    # Always inject metadata.user_id
    metadata = dict(body.get("metadata") or {})
    metadata["user_id"] = user_id
    body["metadata"] = metadata

    # For run/stream requests, also inject config.configurable.user_id
    if "/runs/" in path or path.endswith("/runs"):
        config = dict(body.get("config") or {})
        configurable = dict(config.get("configurable") or {})
        configurable["user_id"] = user_id
        config["configurable"] = configurable
        body["config"] = config

    return body


@router.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy_langgraph(request: Request, path: str) -> Response:
    """Proxy requests to LangGraph server with user_id injection."""
    user_id = request.state.user_id
    target_path = f"/{path}"
    client = _get_client()

    # Build headers (forward content-type, exclude host/auth)
    headers = {"Accept": request.headers.get("Accept", "*/*")}
    if "content-type" in request.headers:
        headers["Content-Type"] = request.headers["content-type"]

    if request.method in ("POST", "PUT", "PATCH"):
        try:
            body = await request.json()
        except Exception:
            body = {}

        body = _inject_user_context(body, user_id, target_path)

        # Check if this is a streaming request (SSE)
        is_stream = "/stream" in target_path or request.headers.get("Accept") == "text/event-stream"

        if is_stream:
            req = client.build_request(request.method, target_path, json=body, headers=headers)
            resp = await client.send(req, stream=True)
            return StreamingResponse(
                resp.aiter_bytes(),
                status_code=resp.status_code,
                media_type=resp.headers.get("content-type", "text/event-stream"),
                background=resp.aclose,
            )
        else:
            resp = await client.request(request.method, target_path, json=body, headers=headers)
            return Response(content=resp.content, status_code=resp.status_code, media_type=resp.headers.get("content-type"))
    else:
        # GET / DELETE — forward query params
        params = dict(request.query_params)
        resp = await client.request(request.method, target_path, params=params, headers=headers)
        return Response(content=resp.content, status_code=resp.status_code, media_type=resp.headers.get("content-type"))
