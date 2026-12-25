import asyncio

import pytest
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import Response

from rahl.agent import api
from rahl.agent import intelligence_router


class FakeLocalIntelligence:
    def __init__(self, **kwargs):
        self.chat_calls = []
        self.health_calls = 0

    def chat(self, *args, **kwargs):
        self.chat_calls.append((args, kwargs))
        return "local response"

    def health(self):
        self.health_calls += 1
        return True


def make_request(path="/api/health", method="GET", headers=None):
    encoded_headers = [
        (key.lower().encode(), value.encode())
        for key, value in (headers or {}).items()
    ]

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": encoded_headers,
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }

    return Request(scope)


def test_cloud_mode_forbids_explicit_local_fallback(monkeypatch):
    monkeypatch.setenv("RAHL_CLOUD_MODE", "true")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(
        intelligence_router,
        "RAHLIntelligence",
        FakeLocalIntelligence,
    )

    router = intelligence_router.RAHLIntelligenceRouter(
        allow_local_fallback=True
    )

    assert router.cloud_mode is True
    assert router.allow_local_fallback is False

    with pytest.raises(
        intelligence_router.IntelligenceError,
        match="Gemini is not configured",
    ):
        router.chat([{"role": "user", "content": "Hello"}])

    assert router.local.chat_calls == []


def test_cloud_health_reports_missing_gemini_configuration(monkeypatch):
    monkeypatch.setenv("RAHL_CLOUD_MODE", "true")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(
        intelligence_router,
        "RAHLIntelligence",
        FakeLocalIntelligence,
    )

    router = intelligence_router.RAHLIntelligenceRouter()

    assert router.health() is False
    assert router.local.health_calls == 0


def test_invalid_api_token_returns_401(monkeypatch):
    monkeypatch.setenv("RAHL_API_TOKEN", "correct-secret")
    monkeypatch.delenv("RENDER", raising=False)

    async def call_next(request):
        return Response("unexpected access", status_code=200)

    response = asyncio.run(
        api.enforce_api_auth(
            make_request(headers={"Authorization": "Bearer wrong-secret"}),
            call_next,
        )
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_valid_api_token_passes_authentication(monkeypatch):
    monkeypatch.setenv("RAHL_API_TOKEN", "correct-secret")
    monkeypatch.delenv("RENDER", raising=False)

    async def call_next(request):
        return Response("authorized", status_code=200)

    response = asyncio.run(
        api.enforce_api_auth(
            make_request(
                headers={"Authorization": "Bearer correct-secret"}
            ),
            call_next,
        )
    )

    assert response.status_code == 200
    assert response.body == b"authorized"


def test_cloud_without_api_token_returns_503(monkeypatch):
    monkeypatch.delenv("RAHL_API_TOKEN", raising=False)
    monkeypatch.setenv("RENDER", "true")

    async def call_next(request):
        return Response("unexpected access", status_code=200)

    response = asyncio.run(
        api.enforce_api_auth(make_request(), call_next)
    )

    assert response.status_code == 503
    assert b"authentication is not configured" in response.body.lower()


def test_options_preflight_bypasses_api_token_check(monkeypatch):
    monkeypatch.delenv("RAHL_API_TOKEN", raising=False)
    monkeypatch.setenv("RENDER", "true")

    async def call_next(request):
        return Response("preflight passed", status_code=200)

    response = asyncio.run(
        api.enforce_api_auth(
            make_request(method="OPTIONS"),
            call_next,
        )
    )

    assert response.status_code == 200


def test_cors_allows_configured_frontend_origins():
    cors = next(
        middleware
        for middleware in api.app.user_middleware
        if middleware.cls is CORSMiddleware
    )

    origins = cors.kwargs["allow_origins"]

    assert "http://localhost:5173" in origins
    assert "http://127.0.0.1:5173" in origins
    assert "http://localhost:5174" in origins
    assert "http://127.0.0.1:5174" in origins
