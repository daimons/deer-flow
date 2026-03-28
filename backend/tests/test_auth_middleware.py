"""Test JWT authentication middleware."""

import time

import jwt as pyjwt
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

TEST_SECRET = "test-secret-for-unit-tests"
TEST_USER_ID = "user_abc123"


def _make_token(payload: dict, secret: str = TEST_SECRET) -> str:
    return pyjwt.encode(payload, secret, algorithm="HS256")


def _create_test_app():
    from app.gateway.middleware.auth import create_auth_middleware

    app = FastAPI()
    app.middleware("http")(create_auth_middleware(secret=TEST_SECRET))

    @app.get("/protected")
    async def protected(request: Request):
        return {"user_id": request.state.user_id, "role": request.state.user_role}

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    return app


def test_health_endpoint_skips_auth():
    client = TestClient(_create_test_app())
    resp = client.get("/health")
    assert resp.status_code == 200


def test_missing_token_returns_401():
    client = TestClient(_create_test_app())
    resp = client.get("/protected")
    assert resp.status_code == 401


def test_invalid_token_returns_401():
    client = TestClient(_create_test_app())
    resp = client.get("/protected", headers={"Authorization": "Bearer invalid"})
    assert resp.status_code == 401


def test_valid_token_passes_user_id():
    client = TestClient(_create_test_app())
    token = _make_token({"sub": TEST_USER_ID})
    resp = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["user_id"] == TEST_USER_ID


def test_valid_token_default_role():
    client = TestClient(_create_test_app())
    token = _make_token({"sub": TEST_USER_ID})
    resp = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert resp.json()["role"] == "user"


def test_token_with_admin_role():
    client = TestClient(_create_test_app())
    token = _make_token({"sub": TEST_USER_ID, "role": "admin"})
    resp = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert resp.json()["role"] == "admin"


def test_expired_token_returns_401():
    token = _make_token({"sub": TEST_USER_ID, "exp": int(time.time()) - 100})
    client = TestClient(_create_test_app())
    resp = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_token_missing_sub_returns_401():
    token = _make_token({"name": "test"})  # no "sub" field
    client = TestClient(_create_test_app())
    resp = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
