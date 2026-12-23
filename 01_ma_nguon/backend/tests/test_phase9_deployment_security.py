"""Phase 9 Deployment Hardening, Config Security, CORS, Logging & Health Probe Tests."""

from __future__ import annotations

import logging

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import SensitiveDataFilter
from app.main import create_app


def test_settings_rejects_debug_and_weak_secrets_in_production() -> None:
    """Production must fail-fast when APP_DEBUG=true or default secrets are present."""
    valid_prod = {
        "app_env": "production",
        "app_debug": False,
        "jwt_secret_key": "a" * 40,
        "qr_hmac_secret": "b" * 24,
        "cors_origins": "https://wms.example.com",
    }
    cfg = Settings(**valid_prod)  # type: ignore[arg-type]
    assert cfg.is_production is True
    assert cfg.docs_enabled is False
    assert cfg.cors_origins_list == ["https://wms.example.com"]

    with pytest.raises(ValidationError, match="APP_DEBUG must be false"):
        Settings(**{**valid_prod, "app_debug": True})  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(**{**valid_prod, "jwt_secret_key": "change-me-in-production-min-32-chars-secret-key"})  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="QR_HMAC_SECRET"):
        Settings(**{**valid_prod, "qr_hmac_secret": "dev-local-qr-hmac-secret"})  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="wildcard"):
        Settings(**{**valid_prod, "cors_origins": "*"})  # type: ignore[arg-type]


def test_production_app_disables_swagger_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    """When APP_ENV=production and ENABLE_API_DOCS is unset/false, Swagger & OpenAPI are disabled."""
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 48)
    monkeypatch.setenv("QR_HMAC_SECRET", "y" * 32)
    monkeypatch.setenv("CORS_ORIGINS", "https://wms.example.com")
    monkeypatch.delenv("ENABLE_API_DOCS", raising=False)

    try:
        prod_app = create_app()
        assert prod_app.docs_url is None
        assert prod_app.redoc_url is None
        assert prod_app.openapi_url is None
        assert prod_app.debug is False
    finally:
        config_mod.get_settings.cache_clear()


def test_sensitive_data_log_filter_redacts_secrets() -> None:
    """Log filter strips Bearer JWTs and password/secret key-value pairs."""
    filt = SensitiveDataFilter()
    rec = logging.LogRecord(
        name="wms.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secret password=SuperSecret123",
        args=(),
        exc_info=None,
    )
    assert filt.filter(rec) is True
    assert "eyJhbGciOiJIUzI1NiJ9" not in rec.msg
    assert "SuperSecret123" not in rec.msg
    assert "[REDACTED]" in rec.msg


async def test_health_probes_security_headers_and_cors(client: AsyncClient) -> None:
    """Verify /health/live, /health, security headers, and strict CORS enforcement."""
    live = await client.get("/api/v1/health/live")
    assert live.status_code == 200
    assert live.json()["data"]["status"] == "alive"
    assert live.headers["X-Content-Type-Options"] == "nosniff"
    assert live.headers["X-Frame-Options"] == "DENY"
    assert "X-Process-Time" in live.headers
    assert "X-Request-ID" in live.headers

    ready = await client.get("/api/v1/health")
    assert ready.status_code == 200
    assert ready.json()["data"]["database"] == "connected"

    bad_cors = await client.options(
        "/api/v1/health",
        headers={
            "Origin": "https://evil-attacker.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in {k.lower() for k in bad_cors.headers}

    good_cors = await client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert good_cors.headers.get("access-control-allow-origin") == "http://localhost:3000"

