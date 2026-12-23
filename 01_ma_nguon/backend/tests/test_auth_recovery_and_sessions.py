"""Comprehensive black-box acceptance & security tests for Authentication, Recovery, Sessions & RBAC Scope."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import smtplib
import uuid
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api import ws as ws_mod
from app.application.services import auth_service
from app.core.config import Settings, get_settings
from app.core.feature_flags import is_feature_enabled
from app.core.logging import ConsoleLogFormatter, JsonLogFormatter, SensitiveDataFilter
from app.core.rate_limit import reset_all_rate_limiters
from app.domain.exceptions import UnauthorizedException
from app.infrastructure.db.models import (
    ApprovalRequest,
    ApprovalStep,
    AuditLog,
    Batch,
    BatchRecall,
    InventoryStock,
    OperationalException,
    PasswordResetToken,
    Product,
    RefreshToken,
    StockTransfer,
    User,
    UserSession,
    WarehouseBin,
)
from app.infrastructure.security.jwt_provider import hash_refresh_token

_RESET_URL_RE = re.compile(r"https?://[^\s\"'<>]+/reset-password\?token=([A-Za-z0-9_\-]+)")


def _extract_reset_token_from_email(email_item: dict[str, Any]) -> str:
    """Extract raw reset token from captured DevEmailSink email without relying on internals."""
    match = _RESET_URL_RE.search(email_item["text_body"])
    assert match is not None, f"Reset URL not found in email text_body: {email_item['text_body']}"
    parsed = urlparse(match.group(0))
    token_vals = parse_qs(parsed.query).get("token")
    assert token_vals and len(token_vals[0]) >= 32
    return token_vals[0]


async def _create_test_user(
    client: httpx.AsyncClient,
    admin_hdr: dict[str, str],
    *,
    username: str,
    email: str,
    password: str = "Password123!",
    role_codes: list[str] | None = None,
) -> dict[str, Any]:
    resp = await client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "username": username,
            "email": email,
            "password": password,
            "full_name": f"Test User {username}",
            "role_codes": role_codes or ["RECEIVING_STAFF"],
        },
    )
    assert resp.status_code == 201, resp.text
    return dict(resp.json()["data"])


class _FakeWs:
    """Minimal WebSocket double for testing ws.py authentication and scope close codes."""

    def __init__(self, *, token: str | None = None, ticket: str | None = None, cookies: dict[str, str] | None = None) -> None:
        self.query_params: dict[str, str] = {}
        if token is not None:
            self.query_params["token"] = token
        if ticket is not None:
            self.query_params["ticket"] = ticket
        self.cookies = cookies or {}
        self.closed_code: int | None = None

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        self.closed_code = code
        _ = reason


@pytest.mark.asyncio
async def test_login_username_email_enumeration_parity_and_disabled_account(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    created = await _create_test_user(
        client,
        admin_hdr,
        username="auth_case_u1",
        email="Auth.Case.U1@SmartWMS.vn",
    )

    # 1. Login by exact username
    r_uname = await client.post(
        "/api/v1/auth/login",
        json={"username": "auth_case_u1", "password": "Password123!"},
    )
    assert r_uname.status_code == 200
    assert r_uname.json()["data"]["user"]["username"] == "auth_case_u1"

    # 2. Login by case-insensitive email
    r_email = await client.post(
        "/api/v1/auth/login",
        json={"username": "auth.case.u1@smartwms.vn", "password": "Password123!"},
    )
    assert r_email.status_code == 200
    assert r_email.json()["data"]["user"]["id"] == created["id"]

    # 3. Nonexistent username/email vs wrong password return identical error code & message (no user enumeration)
    r_unknown_user = await client.post(
        "/api/v1/auth/login",
        json={"username": "definitely_nonexistent_user", "password": "Password123!"},
    )
    r_unknown_email = await client.post(
        "/api/v1/auth/login",
        json={"username": "nobody@smartwms.vn", "password": "Password123!"},
    )
    r_wrong_pw = await client.post(
        "/api/v1/auth/login",
        json={"username": "auth_case_u1", "password": "WrongPassword123!"},
    )
    assert r_unknown_user.status_code == 401
    assert r_unknown_email.status_code == 401
    assert r_wrong_pw.status_code == 401
    assert r_unknown_user.json()["error"] == r_unknown_email.json()["error"] == r_wrong_pw.json()["error"]
    assert r_wrong_pw.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # 4. Disable account -> valid password gets ACCOUNT_DISABLED, wrong password still gets INVALID_CREDENTIALS
    deact = await client.patch(
        f"/api/v1/users/{created['id']}",
        headers=admin_hdr,
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["data"]["is_active"] is False

    r_disabled_wrong_pw = await client.post(
        "/api/v1/auth/login",
        json={"username": "auth_case_u1", "password": "WrongPassword123!"},
    )
    assert r_disabled_wrong_pw.status_code == 401
    assert r_disabled_wrong_pw.json()["error"]["code"] == "INVALID_CREDENTIALS"

    r_disabled_valid_pw = await client.post(
        "/api/v1/auth/login",
        json={"username": "auth_case_u1", "password": "Password123!"},
    )
    assert r_disabled_valid_pw.status_code == 401
    assert r_disabled_valid_pw.json()["error"]["code"] == "ACCOUNT_DISABLED"


@pytest.mark.asyncio
async def test_remember_me_cookies_ttl_and_cookie_auth(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
) -> None:
    settings = get_settings()

    # 1. Remember Me = False -> session cookies (no Max-Age), ~12h DB session TTL
    r_short = await client.post(
        "/api/v1/auth/login",
        json={"username": "mgr_kho", "password": "Password123!", "remember_me": False},
        headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/131.0.0.0"},
    )
    assert r_short.status_code == 200
    short_data = r_short.json()["data"]
    assert short_data["remember_me"] is False
    short_set_cookies = r_short.headers.get_list("set-cookie")
    access_cookie_hdr = next(c for c in short_set_cookies if c.startswith(f"{settings.access_cookie_name}="))
    refresh_cookie_hdr = next(c for c in short_set_cookies if c.startswith(f"{settings.refresh_cookie_name}="))
    assert "HttpOnly" in access_cookie_hdr and "SameSite=lax" in access_cookie_hdr
    assert "HttpOnly" in refresh_cookie_hdr and "SameSite=lax" in refresh_cookie_hdr
    assert "Max-Age=" not in access_cookie_hdr
    assert "Max-Age=" not in refresh_cookie_hdr

    short_sess = await db_session.get(UserSession, uuid.UUID(short_data["session_id"]))
    assert short_sess is not None
    assert short_sess.remember_me is False
    delta_hours = (short_sess.expires_at - short_sess.created_at).total_seconds() / 3600
    assert 11.9 <= delta_hours <= 12.1

    # Cookie-only GET /auth/me (without Authorization header) succeeds
    me_cookie = await client.get("/api/v1/auth/me")
    assert me_cookie.status_code == 200
    assert me_cookie.json()["data"]["username"] == "mgr_kho"

    # Cookie-only POST /auth/refresh succeeds and rotates refresh cookie
    ref_cookie = await client.post("/api/v1/auth/refresh", json={})
    assert ref_cookie.status_code == 200
    assert ref_cookie.json()["data"]["remember_me"] is False

    # 2. Remember Me = True -> persistent Max-Age cookies + ~30d DB session TTL
    r_long = await client.post(
        "/api/v1/auth/login",
        json={"username": "mgr_kho", "password": "Password123!", "remember_me": True},
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Firefox/133.0"},
    )
    assert r_long.status_code == 200
    long_data = r_long.json()["data"]
    assert long_data["remember_me"] is True
    long_set_cookies = r_long.headers.get_list("set-cookie")
    long_access_hdr = next(c for c in long_set_cookies if c.startswith(f"{settings.access_cookie_name}="))
    long_refresh_hdr = next(c for c in long_set_cookies if c.startswith(f"{settings.refresh_cookie_name}="))
    assert f"Max-Age={settings.access_token_expire_minutes * 60}" in long_access_hdr
    assert f"Max-Age={settings.remember_me_expire_days * 86400}" in long_refresh_hdr

    long_sess = await db_session.get(UserSession, uuid.UUID(long_data["session_id"]))
    assert long_sess is not None
    assert long_sess.remember_me is True
    delta_days = (long_sess.expires_at - long_sess.created_at).total_seconds() / 86400
    assert 29.9 <= delta_days <= 30.1


@pytest.mark.asyncio
async def test_forgot_password_dev_sink_anti_enumeration_and_log_redaction(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    user_info = await _create_test_user(
        client,
        admin_hdr,
        username="recovery_u1",
        email="recovery_u1@smartwms.vn",
    )

    # Clear dev sink
    del_resp = await client.delete("/api/v1/dev/emails")
    assert del_resp.status_code == 200

    # Attach SensitiveDataFilter to caplog handler to verify redaction invariant
    caplog.handler.addFilter(SensitiveDataFilter())
    with caplog.at_level(logging.DEBUG):
        # 1. Unknown email -> identical 200 generic response, zero emails captured
        r_unknown = await client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "unknown_person@smartwms.vn"},
        )
        assert r_unknown.status_code == 200
        assert r_unknown.json()["data"]["submitted"] is True

        emails_after_unknown = (await client.get("/api/v1/dev/emails")).json()["data"]
        assert emails_after_unknown == []

        # 2. Valid email -> identical 200 response, DevEmailSink captures SmartWMS 3D branded HTML + text email
        r_valid = await client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "RECOVERY_U1@smartwms.vn"},
        )
        assert r_valid.status_code == 200
        assert r_valid.json()["data"] == r_unknown.json()["data"]

    emails = (await client.get("/api/v1/dev/emails?recipient=recovery_u1@smartwms.vn")).json()["data"]
    assert len(emails) == 1
    captured = emails[0]
    assert "SmartWMS 3D" in captured["subject"]
    assert "SmartWMS 3D" in captured["html_body"]
    assert "Đặt lại mật khẩu" in captured["html_body"]
    assert "Password123!" not in captured["html_body"]
    assert "Password123!" not in captured["text_body"]

    raw_token = _extract_reset_token_from_email(captured)

    # Response & captured logs must never leak the raw reset token
    assert raw_token not in r_valid.text
    for rec in caplog.records:
        assert raw_token not in rec.getMessage()

    # DB stores only SHA-256 hash, never raw token
    prt = await db_session.scalar(
        select(PasswordResetToken).where(PasswordResetToken.user_id == uuid.UUID(user_info["id"]))
    )
    assert prt is not None
    assert prt.token_hash == hash_refresh_token(raw_token)
    assert prt.token_hash != raw_token
    assert len(prt.token_hash) == 64


@pytest.mark.asyncio
async def test_smtp_delivery_configuration_and_production_disables_dev_sink(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    await _create_test_user(
        client,
        admin_hdr,
        username="smtp_u1",
        email="smtp_u1@smartwms.vn",
    )

    # 1. Production mode strictly forbids dev email sink in Settings
    with pytest.raises(ValueError, match="Dev email sink cannot be enabled"):
        Settings(
            app_env="production",
            app_debug=False,
            cors_origins="https://wms.example.com",
            jwt_secret_key="prod-very-strong-jwt-secret-key-2026-xyz",
            qr_hmac_secret="prod-very-strong-qr-hmac-secret-2026",
            enable_dev_email_sink=True,
        )

    with pytest.raises(ValueError, match="Dev email sink cannot be enabled"):
        Settings(
            app_env="production",
            app_debug=False,
            cors_origins="https://wms.example.com",
            jwt_secret_key="prod-very-strong-jwt-secret-key-2026-xyz",
            qr_hmac_secret="prod-very-strong-qr-hmac-secret-2026",
            email_delivery_mode="dev_sink",
        )

    # 2. Mock smtplib.SMTP & configure SMTP env settings -> forgot-password delivers via SMTP
    sent_messages: list[Any] = []

    class _FakeSmtp:
        def __init__(self, host: str, port: int, timeout: int = 15) -> None:
            self.host = host
            self.port = port
            self.tls_started = False
            self.logged_in: tuple[str, str] | None = None

        def __enter__(self) -> _FakeSmtp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> None:
            return None

        def starttls(self) -> None:
            self.tls_started = True

        def login(self, user: str, password: str) -> None:
            self.logged_in = (user, password)

        def send_message(self, msg: Any) -> None:
            sent_messages.append((self.host, self.port, self.tls_started, self.logged_in, msg))

    monkeypatch.setattr(smtplib, "SMTP", _FakeSmtp)
    smtp_settings = Settings(
        app_env="development",
        email_delivery_mode="smtp",
        smtp_host="smtp.smartwms.local",
        smtp_port=587,
        smtp_username="mailer",
        smtp_password="smtp-secret-value",
        smtp_use_tls=True,
        smtp_use_ssl=False,
    )
    monkeypatch.setattr("app.infrastructure.email.email_service.get_settings", lambda: smtp_settings)
    monkeypatch.setattr("app.api.v1.routers.dev_emails.get_settings", lambda: smtp_settings)

    resp = await client.post("/api/v1/auth/forgot-password", json={"email": "smtp_u1@smartwms.vn"})
    assert resp.status_code == 200
    assert len(sent_messages) == 1
    host, port, tls_started, logged_in, msg = sent_messages[0]
    assert host == "smtp.smartwms.local"
    assert port == 587
    assert tls_started is True
    assert logged_in == ("mailer", "smtp-secret-value")
    assert msg["To"] == "smtp_u1@smartwms.vn"
    body_part = msg.get_body(preferencelist=("plain", "html"))
    assert body_part is not None
    assert "/reset-password?token=" in body_part.get_content()

    # In smtp/production mode, /api/v1/dev/emails returns 404
    dev_404 = await client.get("/api/v1/dev/emails")
    assert dev_404.status_code == 404


@pytest.mark.asyncio
async def test_reset_password_lifecycle_validation_expiry_reuse_and_session_revocation(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    u = await _create_test_user(
        client,
        admin_hdr,
        username="reset_life_u1",
        email="reset_life_u1@smartwms.vn",
    )

    # Create two active sessions for reset_life_u1
    s1 = await client.post("/api/v1/auth/login", json={"username": "reset_life_u1", "password": "Password123!"})
    s2 = await client.post("/api/v1/auth/login", json={"username": "reset_life_u1", "password": "Password123!"})
    assert s1.status_code == 200 and s2.status_code == 200
    access1 = s1.json()["data"]["access_token"]
    refresh2 = s2.json()["data"]["refresh_token"]

    # Invalid token validation -> 400 RESET_TOKEN_INVALID
    bad_val = await client.get("/api/v1/auth/reset-password/validate?token=nonexistent_reset_token_value_123")
    assert bad_val.status_code == 400
    assert bad_val.json()["error"]["code"] == "RESET_TOKEN_INVALID"

    # Trigger forgot password -> extract raw token
    assert (await client.post("/api/v1/auth/forgot-password", json={"email": "reset_life_u1@smartwms.vn"})).status_code == 200
    emails = (await client.get("/api/v1/dev/emails?recipient=reset_life_u1@smartwms.vn")).json()["data"]
    raw_token = _extract_reset_token_from_email(emails[0])

    # Valid token passes validate
    ok_val = await client.get(f"/api/v1/auth/reset-password/validate?token={raw_token}")
    assert ok_val.status_code == 200
    assert ok_val.json()["data"]["valid"] is True

    # Simulate expired token -> RESET_TOKEN_EXPIRED
    prt = await db_session.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_refresh_token(raw_token))
    )
    assert prt is not None
    prt.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db_session.flush()

    exp_val = await client.get(f"/api/v1/auth/reset-password/validate?token={raw_token}")
    assert exp_val.status_code == 400
    assert exp_val.json()["error"]["code"] == "RESET_TOKEN_EXPIRED"

    exp_post = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "NewStrongPassword#2026"},
    )
    assert exp_post.status_code == 400
    assert exp_post.json()["error"]["code"] == "RESET_TOKEN_EXPIRED"

    # Restore valid expiration
    prt.expires_at = datetime.now(UTC) + timedelta(minutes=15)
    await db_session.flush()

    # Weak password rejected
    weak_post = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "weak"},
    )
    assert weak_post.status_code == 422 or weak_post.status_code == 400

    # Context/reuse password rejected (reusing current password)
    reuse_pw_post = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "Password123!"},
    )
    assert reuse_pw_post.status_code == 400
    assert reuse_pw_post.json()["error"]["code"] == "PASSWORD_REUSE_NOT_ALLOWED"

    # Successful reset
    ok_reset = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "NewStrongPassword#2026"},
    )
    assert ok_reset.status_code == 200
    assert ok_reset.json()["data"]["reset"] is True

    # Reusing the same reset token immediately fails (validate + post)
    reused_val = await client.get(f"/api/v1/auth/reset-password/validate?token={raw_token}")
    assert reused_val.status_code == 400
    assert reused_val.json()["error"]["code"] == "RESET_TOKEN_INVALID"

    reused_post = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherStrongPassword#2026"},
    )
    assert reused_post.status_code == 400
    assert reused_post.json()["error"]["code"] == "RESET_TOKEN_INVALID"

    # Both pre-reset active sessions and refresh tokens are revoked!
    me_old = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access1}"})
    assert me_old.status_code == 401
    assert me_old.json()["error"]["code"] == "TOKEN_REVOKED"

    ref_old = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh2})
    assert ref_old.status_code == 401
    assert ref_old.json()["error"]["code"] == "TOKEN_REVOKED"

    # Audit log records PASSWORD_RESET_COMPLETED without raw token
    audit = await db_session.scalar(
        select(AuditLog)
        .where(AuditLog.entity_id == u["id"], AuditLog.action == "PASSWORD_RESET_COMPLETED")
        .order_by(AuditLog.created_at.desc())
    )
    assert audit is not None
    assert raw_token not in str(audit.new_values)

    # Old password fails; new password succeeds
    assert (
        await client.post("/api/v1/auth/login", json={"username": "reset_life_u1", "password": "Password123!"})
    ).status_code == 401
    assert (
        await client.post("/api/v1/auth/login", json={"username": "reset_life_u1", "password": "NewStrongPassword#2026"})
    ).status_code == 200


@pytest.mark.asyncio
async def test_change_password_history_and_other_session_revocation(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    await _create_test_user(
        client,
        admin_hdr,
        username="chpwd_u1",
        email="chpwd_u1@smartwms.vn",
    )

    # Login on two devices/clients
    dev1 = await client.post("/api/v1/auth/login", json={"username": "chpwd_u1", "password": "Password123!"})
    dev2 = await client.post("/api/v1/auth/login", json={"username": "chpwd_u1", "password": "Password123!"})
    assert dev1.status_code == 200 and dev2.status_code == 200
    d1_access = dev1.json()["data"]["access_token"]
    d2_access = dev2.json()["data"]["access_token"]
    d2_refresh = dev2.json()["data"]["refresh_token"]

    # Wrong current password -> 401 INVALID_CREDENTIALS
    bad_cur = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {d1_access}"},
        json={"current_password": "WrongPassword1!", "new_password": "ChangedPass#2026"},
    )
    assert bad_cur.status_code == 401
    assert bad_cur.json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Weak password -> 400 WEAK_PASSWORD
    weak_new = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {d1_access}"},
        json={"current_password": "Password123!", "new_password": "chpwd_u1_Password1!"},
    )
    assert weak_new.status_code == 400
    assert weak_new.json()["error"]["code"] == "WEAK_PASSWORD"

    # Valid password change on device 1
    ok_ch = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {d1_access}"},
        json={"current_password": "Password123!", "new_password": "ChangedPass#2026"},
    )
    assert ok_ch.status_code == 200
    new_d1_access = ok_ch.json()["data"]["access_token"]

    # Device 1's new token works; Device 2's access & refresh tokens are revoked!
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_d1_access}"})).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {d2_access}"})).status_code == 401
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": d2_refresh})).status_code == 401

    # Reusing previous password ("Password123!") is blocked by password_history
    reuse_old = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {new_d1_access}"},
        json={"current_password": "ChangedPass#2026", "new_password": "Password123!"},
    )
    assert reuse_old.status_code == 400
    assert reuse_old.json()["error"]["code"] == "PASSWORD_REUSE_NOT_ALLOWED"


@pytest.mark.asyncio
async def test_admin_force_password_reset_and_must_change_password_gate(
    client: httpx.AsyncClient,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    u = await _create_test_user(
        client,
        admin_hdr,
        username="force_u1",
        email="force_u1@smartwms.vn",
    )

    # Admin forces require_change + send_reset_link ("both")
    force_resp = await client.post(
        f"/api/v1/users/{u['id']}/force-password-reset",
        headers=admin_hdr,
        json={"mode": "both", "revoke_sessions": True},
    )
    assert force_resp.status_code == 200
    fdata = force_resp.json()["data"]
    assert fdata["must_change_password"] is True
    assert fdata["reset_link_sent"] is True
    assert "password" not in fdata
    assert "token" not in fdata

    # Email link was captured without exposing password
    emails = (await client.get("/api/v1/dev/emails?recipient=force_u1@smartwms.vn")).json()["data"]
    assert len(emails) == 1
    _extract_reset_token_from_email(emails[0])

    # User logs in -> must_change_password=True, /auth/me works, but require_permissions endpoints return 403 PASSWORD_CHANGE_REQUIRED
    login_r = await client.post("/api/v1/auth/login", json={"username": "force_u1", "password": "Password123!"})
    assert login_r.status_code == 200
    assert login_r.json()["data"]["user"]["must_change_password"] is True
    u_access = login_r.json()["data"]["access_token"]

    me_r = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {u_access}"})
    assert me_r.status_code == 200

    blocked_r = await client.get("/api/v1/warehouses", headers={"Authorization": f"Bearer {u_access}"})
    assert blocked_r.status_code == 403
    assert blocked_r.json()["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"

    # Changing password clears must_change_password and unlocks protected endpoints
    ch_r = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {u_access}"},
        json={"current_password": "Password123!", "new_password": "ForceCleared#2026"},
    )
    assert ch_r.status_code == 200
    assert ch_r.json()["data"]["must_change_password"] is False
    fresh_access = ch_r.json()["data"]["access_token"]

    ok_wh = await client.get("/api/v1/warehouses", headers={"Authorization": f"Bearer {fresh_access}"})
    assert ok_wh.status_code == 200

    # Disabled user cannot receive send_reset_link
    assert (
        await client.patch(f"/api/v1/users/{u['id']}", headers=admin_hdr, json={"is_active": False})
    ).status_code == 200
    dis_force = await client.post(
        f"/api/v1/users/{u['id']}/force-password-reset",
        headers=admin_hdr,
        json={"mode": "send_reset_link", "revoke_sessions": True},
    )
    assert dis_force.status_code == 400
    assert dis_force.json()["error"]["code"] == "ACCOUNT_DISABLED"


@pytest.mark.asyncio
async def test_refresh_token_reuse_revokes_family_and_session_management_controls(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    u = await _create_test_user(
        client,
        admin_hdr,
        username="sess_u1",
        email="sess_u1@smartwms.vn",
        role_codes=["WAREHOUSE_MANAGER"],
    )

    # Create 3 distinct sessions
    l1 = await client.post(
        "/api/v1/auth/login",
        json={"username": "sess_u1", "password": "Password123!", "remember_me": True},
        headers={"User-Agent": "Mozilla/5.0 Chrome/131.0 Linux"},
    )
    l2 = await client.post(
        "/api/v1/auth/login",
        json={"username": "sess_u1", "password": "Password123!", "remember_me": False},
        headers={"User-Agent": "Mozilla/5.0 Firefox/133.0 Windows"},
    )
    l3 = await client.post(
        "/api/v1/auth/login",
        json={"username": "sess_u1", "password": "Password123!", "remember_me": False},
        headers={"User-Agent": "Mozilla/5.0 Safari/18.0 Macintosh"},
    )
    d1, d2, d3 = l1.json()["data"], l2.json()["data"], l3.json()["data"]

    # 1. List active sessions from session 1
    list_r = await client.get("/api/v1/auth/sessions", headers={"Authorization": f"Bearer {d1['access_token']}"})
    assert list_r.status_code == 200
    sessions = list_r.json()["data"]
    assert len(sessions) == 3
    cur = next(s for s in sessions if s["is_current"] is True)
    assert cur["id"] == d1["session_id"]
    assert cur["remember_me"] is True

    # 2. Refresh rotation on session 3 -> then replay old token -> revokes session 3 family & UserSession!
    ref3 = await client.post("/api/v1/auth/refresh", json={"refresh_token": d3["refresh_token"]})
    assert ref3.status_code == 200
    rotated_rt3 = ref3.json()["data"]["refresh_token"]

    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": d3["refresh_token"]})
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "TOKEN_REVOKED"

    # The newly rotated token in the compromised family is now also revoked!
    after_replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": rotated_rt3})
    assert after_replay.status_code == 401

    s3_row = await db_session.get(UserSession, uuid.UUID(d3["session_id"]))
    assert s3_row is not None and s3_row.revoke_reason == "TOKEN_REUSE"

    # Idempotent logout still succeeds even after TOKEN_REUSE
    idemp_out = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {d3['access_token']}"},
        json={"refresh_token": rotated_rt3},
    )
    assert idemp_out.status_code == 200

    # 3. Admin views user sessions and revokes session 2
    admin_sess = await client.get(f"/api/v1/users/{u['id']}/sessions", headers=admin_hdr)
    assert admin_sess.status_code == 200
    assert len(admin_sess.json()["data"]) == 2

    admin_rev = await client.delete(f"/api/v1/users/{u['id']}/sessions/{d2['session_id']}", headers=admin_hdr)
    assert admin_rev.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {d2['access_token']}"})).status_code == 401

    # 4. Login session 4, then revoke-others from session 1 -> session 4 revoked, session 1 survives
    l4 = await client.post("/api/v1/auth/login", json={"username": "sess_u1", "password": "Password123!"})
    d4 = l4.json()["data"]
    rev_others = await client.post(
        "/api/v1/auth/sessions/revoke-others",
        headers={"Authorization": f"Bearer {d1['access_token']}"},
        json={},
    )
    assert rev_others.status_code == 200
    assert rev_others.json()["data"]["revoked_count"] == 1
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {d1['access_token']}"})).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {d4['access_token']}"})).status_code == 401

    # 5. Logout-all revokes session 1 too
    out_all = await client.post(
        "/api/v1/auth/logout-all",
        headers={"Authorization": f"Bearer {d1['access_token']}"},
        json={},
    )
    assert out_all.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {d1['access_token']}"})).status_code == 401


@pytest.mark.asyncio
async def test_rate_limiting_login_forgot_and_reset_password(
    client: httpx.AsyncClient,
) -> None:
    reset_all_rate_limiters()

    # 1. Login per-account rate limit (default 10/min) -> 11th request returns 429 RATE_LIMIT_EXCEEDED
    for _ in range(10):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"username": "rate_limit_probe_user", "password": "WrongPassword1!"},
        )
        assert resp.status_code == 401

    blocked_login = await client.post(
        "/api/v1/auth/login",
        json={"username": "rate_limit_probe_user", "password": "WrongPassword1!"},
    )
    assert blocked_login.status_code == 429
    assert blocked_login.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

    # 2. Forgot password rate limit (default 5/min) -> 6th request returns 429
    for _ in range(5):
        fr = await client.post("/api/v1/auth/forgot-password", json={"email": "ratelimit@smartwms.vn"})
        assert fr.status_code == 200

    blocked_forgot = await client.post("/api/v1/auth/forgot-password", json={"email": "ratelimit@smartwms.vn"})
    assert blocked_forgot.status_code == 429
    assert blocked_forgot.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

    # 3. Reset password rate limit (default 10/min) -> 11th request returns 429
    for _ in range(10):
        rr = await client.post(
            "/api/v1/auth/reset-password",
            json={"token": "invalid_token_padding_0123456789", "new_password": "StrongPassword#2026"},
        )
        assert rr.status_code == 400

    blocked_reset = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": "invalid_token_padding_0123456789", "new_password": "StrongPassword#2026"},
    )
    assert blocked_reset.status_code == 429
    assert blocked_reset.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"


@pytest.mark.asyncio
async def test_mid_session_deactivation_rbac_refresh_and_warehouse_scope(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    u = await _create_test_user(
        client,
        admin_hdr,
        username="scope_u1",
        email="scope_u1@smartwms.vn",
        role_codes=["RECEIVING_STAFF"],
    )

    warehouses = (await client.get("/api/v1/warehouses", headers=admin_hdr)).json()["data"]
    assert len(warehouses) >= 2
    wh1_id = warehouses[0]["id"]
    wh2_id = warehouses[1]["id"]

    # Assign user exclusively to wh1
    assign_wh = await client.put(
        f"/api/v1/users/{u['id']}/warehouses",
        headers=admin_hdr,
        json={"warehouse_ids": [wh1_id]},
    )
    assert assign_wh.status_code == 200
    assert assign_wh.json()["data"]["has_global_warehouse_scope"] is False
    assert assign_wh.json()["data"]["warehouse_ids"] == [wh1_id]

    login_r = await client.post("/api/v1/auth/login", json={"username": "scope_u1", "password": "Password123!"})
    assert login_r.status_code == 200
    u_access = login_r.json()["data"]["access_token"]
    u_refresh = login_r.json()["data"]["refresh_token"]
    u_hdr = {"Authorization": f"Bearer {u_access}"}

    # 1. Scoped GET /warehouses returns only wh1
    wh_list = (await client.get("/api/v1/warehouses", headers=u_hdr)).json()["data"]
    assert [w["id"] for w in wh_list] == [wh1_id]

    # 2. In-scope topology succeeds; out-of-scope topology & batch query return 403 SCOPE_FORBIDDEN
    assert (await client.get(f"/api/v1/warehouses/{wh1_id}/topology", headers=u_hdr)).status_code == 200

    out_topo = await client.get(f"/api/v1/warehouses/{wh2_id}/topology", headers=u_hdr)
    assert out_topo.status_code == 403
    assert out_topo.json()["error"]["code"] == "SCOPE_FORBIDDEN"

    out_batches = await client.get(f"/api/v1/batches?warehouse_id={wh2_id}", headers=u_hdr)
    assert out_batches.status_code == 403
    assert out_batches.json()["error"]["code"] == "SCOPE_FORBIDDEN"

    # 3. WebSocket /ws/warehouse/{wh2_id} rejects with 4403 SCOPE_FORBIDDEN, while wh1_id succeeds
    ws_in = _FakeWs(token=u_access)
    assert (
        await ws_mod._authenticate_ws(
            ws_in,  # type: ignore[arg-type]
            required_permission="digital_twin:read",
            expected_channel=f"warehouse:{wh1_id}",
            warehouse_id=uuid.UUID(wh1_id),
        )
        is True
    )
    ws_out = _FakeWs(token=u_access)
    assert (
        await ws_mod._authenticate_ws(
            ws_out,  # type: ignore[arg-type]
            required_permission="digital_twin:read",
            expected_channel=f"warehouse:{wh2_id}",
            warehouse_id=uuid.UUID(wh2_id),
        )
        is False
    )
    assert ws_out.closed_code == 4403

    # 4. Role change bumps token_version -> old token immediately rejected -> new login reflects new permissions
    assert (await client.get("/api/v1/alerts", headers=u_hdr)).status_code == 200
    role_up = await client.post(
        f"/api/v1/users/{u['id']}/roles",
        headers=admin_hdr,
        json={"role_codes": ["VIEWER_AUDITOR"]},
    )
    assert role_up.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=u_hdr)).status_code == 401

    login_r2 = await client.post("/api/v1/auth/login", json={"username": "scope_u1", "password": "Password123!"})
    u_access2 = login_r2.json()["data"]["access_token"]
    u_refresh2 = login_r2.json()["data"]["refresh_token"]
    u_hdr2 = {"Authorization": f"Bearer {u_access2}"}
    # VIEWER_AUDITOR cannot create batches (403 PERMISSION_DENIED)
    assert (
        await client.post(
            "/api/v1/batches",
            headers=u_hdr2,
            json={"product_id": str(uuid.uuid4()), "batch_code": "X", "received_qty": "1"},
        )
    ).status_code == 403

    # 5. Mid-session deactivation immediately revokes both active access token and refresh token
    deact = await client.patch(f"/api/v1/users/{u['id']}", headers=admin_hdr, json={"is_active": False})
    assert deact.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=u_hdr2)).status_code == 401
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": u_refresh})).status_code == 401
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": u_refresh2})).status_code == 401

    # Ensure cleanup of any lingering RefreshToken rows for test clarity
    await db_session.execute(delete(RefreshToken).where(RefreshToken.user_id == uuid.UUID(u["id"])))


@pytest.mark.asyncio
async def test_gate2_warehouse_scope_qc_scan_label_recall_reports_and_workflows(
    client: httpx.AsyncClient,
    db_session: AsyncSession,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
) -> None:
    """Gate 2 regressions: cross-warehouse QC, label.pdf, scan/resolve, recall-audit, scheduled reports, approvals & exceptions."""
    admin_hdr = await auth_headers("admin_sys", "Password123!")
    warehouses = (await client.get("/api/v1/warehouses", headers=admin_hdr)).json()["data"]
    assert len(warehouses) >= 2
    wh1_id = uuid.UUID(warehouses[0]["id"])
    wh2_id = uuid.UUID(warehouses[1]["id"])

    # Create a WH1-scoped manager+QC user (has qc:inspect, report:export, workflow:manage, etc.)
    scoped_user = await _create_test_user(
        client,
        admin_hdr,
        username="gate2_wh1_mgr",
        email="gate2_wh1_mgr@smartwms.vn",
        role_codes=["WAREHOUSE_MANAGER", "QC_INSPECTOR"],
    )
    assert (
        await client.put(
            f"/api/v1/users/{scoped_user['id']}/warehouses",
            headers=admin_hdr,
            json={"warehouse_ids": [str(wh1_id)]},
        )
    ).status_code == 200
    wh1_hdr = await auth_headers("gate2_wh1_mgr", "Password123!")

    # Locate a batch/stock that exists ONLY in wh2 (not in wh1)
    wh1_batch_ids = set(
        (
            await db_session.execute(
                select(InventoryStock.batch_id).where(InventoryStock.warehouse_id == wh1_id)
            )
        )
        .scalars()
        .all()
    )
    wh2_only_row = (
        await db_session.execute(
            select(InventoryStock, Batch, Product)
            .join(Batch, Batch.id == InventoryStock.batch_id)
            .join(Product, Product.id == Batch.product_id)
            .where(
                InventoryStock.warehouse_id == wh2_id,
                InventoryStock.qty_on_hand > 0,
                InventoryStock.batch_id.notin_(wh1_batch_ids) if wh1_batch_ids else True,
            )
            .limit(1)
        )
    ).first()
    assert wh2_only_row is not None
    wh2_stk, wh2_batch, wh2_prod = wh2_only_row

    # 1. Cross-warehouse POST /qc-inspections (WH1 user + WH2 batch) -> 403 SCOPE_FORBIDDEN & WH2 stock untouched
    orig_qty_on_hand = wh2_stk.qty_on_hand
    orig_qty_quarantined = wh2_stk.qty_quarantined
    qc_cross = await client.post(
        "/api/v1/qc-inspections",
        headers=wh1_hdr,
        json={
            "batch_id": str(wh2_batch.id),
            "warehouse_id": str(wh2_id),
            "bin_id": str(wh2_stk.bin_id),
            "reference_type": "INBOUND",
            "inspected_qty": "10",
            "passed_qty": "0",
            "failed_qty": "10",
            "result": "FAIL",
        },
    )
    assert qc_cross.status_code == 403
    assert qc_cross.json()["error"]["code"] == "SCOPE_FORBIDDEN"
    await db_session.refresh(wh2_stk)
    assert wh2_stk.qty_on_hand == orig_qty_on_hand
    assert wh2_stk.qty_quarantined == orig_qty_quarantined

    # 2. GET /batches/{batch_id}/label.pdf out-of-scope -> 403 SCOPE_FORBIDDEN
    lbl_resp = await client.get(f"/api/v1/batches/{wh2_batch.id}/label.pdf", headers=wh1_hdr)
    assert lbl_resp.status_code == 403
    assert lbl_resp.json()["error"]["code"] == "SCOPE_FORBIDDEN"

    # 3. POST /scan/resolve (warehouse_id=None) on WH2-only batch QR/code -> 403 SCOPE_FORBIDDEN
    scan_qr = await client.post(
        "/api/v1/scan/resolve",
        headers=wh1_hdr,
        json={"code": wh2_batch.qr_token, "warehouse_id": None},
    )
    assert scan_qr.status_code == 403
    assert scan_qr.json()["error"]["code"] == "SCOPE_FORBIDDEN"

    scan_code = await client.post(
        "/api/v1/scan/resolve",
        headers=wh1_hdr,
        json={"code": wh2_batch.batch_code, "warehouse_id": None},
    )
    assert scan_code.status_code == 403
    assert scan_code.json()["error"]["code"] == "SCOPE_FORBIDDEN"

    # Product scan totals exclude out-of-scope warehouses
    prod_admin = await client.post(
        "/api/v1/scan/resolve",
        headers=admin_hdr,
        json={"code": wh2_prod.sku, "warehouse_id": None},
    )
    prod_scoped = await client.post(
        "/api/v1/scan/resolve",
        headers=wh1_hdr,
        json={"code": wh2_prod.sku, "warehouse_id": None},
    )
    assert prod_admin.status_code == 200 and prod_scoped.status_code == 200
    assert Decimal(prod_scoped.json()["data"]["entity"]["qty_on_hand"]) < Decimal(
        prod_admin.json()["data"]["entity"]["qty_on_hand"]
    )

    # 4. GET /reports/recall-audit excludes out-of-scope warehouse recalls
    wh2_recall = BatchRecall(
        recall_code=f"RCL-G2-{uuid.uuid4().hex[:8].upper()}",
        batch_id=wh2_batch.id,
        severity="HIGH",
        reason="Gate2 scope test recall",
        initiated_by=uuid.UUID(scoped_user["id"]),
        status="OPEN",
    )
    db_session.add(wh2_recall)
    await db_session.flush()

    admin_recalls = (await client.get("/api/v1/reports/recall-audit", headers=admin_hdr)).json()["data"]
    scoped_recalls = (await client.get("/api/v1/reports/recall-audit", headers=wh1_hdr)).json()["data"]
    assert any(r["recall_code"] == wh2_recall.recall_code for r in admin_recalls)
    assert all(r["recall_code"] != wh2_recall.recall_code for r in scoped_recalls)

    if is_feature_enabled("FEATURE_WORKFLOWS"):
        # 5a. Scheduled reports reject WH2 filter for WH1 user on create, run-now, and download
        sr_forbid = await client.post(
            "/api/v1/scheduled-reports",
            headers=wh1_hdr,
            json={
                "name": "WH2 Scoped Reject",
                "report_type": "BC01_INVENTORY_SUMMARY",
                "format": "xlsx",
                "filters": {"warehouse_id": str(wh2_id)},
            },
        )
        assert sr_forbid.status_code == 403
        assert sr_forbid.json()["error"]["code"] == "SCOPE_FORBIDDEN"

        # Global admin creates a WH2 scheduled report & runs it -> WH1 user blocked on run-now and download
        sr_admin = await client.post(
            "/api/v1/scheduled-reports",
            headers=admin_hdr,
            json={
                "name": "WH2 Admin Report",
                "report_type": "BC01_INVENTORY_SUMMARY",
                "format": "xlsx",
                "filters": {"warehouse_id": str(wh2_id)},
            },
        )
        assert sr_admin.status_code == 201
        sr_id = sr_admin.json()["data"]["id"]
        run_admin = await client.post(f"/api/v1/scheduled-reports/{sr_id}/run-now", headers=admin_hdr)
        assert run_admin.status_code == 200
        run_id = run_admin.json()["data"]["id"]

        assert (await client.post(f"/api/v1/scheduled-reports/{sr_id}/run-now", headers=wh1_hdr)).status_code == 403
        assert (
            await client.get(f"/api/v1/scheduled-reports/runs/{run_id}/download", headers=wh1_hdr)
        ).status_code == 403

        # 5b. Approval scope for STOCK_TRANSFER (out-of-scope) & BATCH_RECALL (WH2-only batch)
        wh2_bin_other = await db_session.scalar(
            select(WarehouseBin).where(WarehouseBin.warehouse_id == wh2_id, WarehouseBin.id != wh2_stk.bin_id).limit(1)
        )
        assert wh2_bin_other is not None
        admin_row = await db_session.scalar(select(User).where(User.username == "admin_sys"))
        assert admin_row is not None

        st_wh2 = StockTransfer(
            transfer_code=f"TRF-G2-{uuid.uuid4().hex[:8].upper()}",
            source_warehouse_id=wh2_id,
            dest_warehouse_id=wh2_id,
            transfer_type="INTRA_WAREHOUSE",
            requested_by=admin_row.id,
            status="DRAFT",
        )
        db_session.add(st_wh2)
        await db_session.flush()

        ap_trf = ApprovalRequest(
            entity_type="STOCK_TRANSFER",
            entity_id=st_wh2.id,
            entity_code=st_wh2.transfer_code,
            requested_by=admin_row.id,
            current_level=1,
            total_levels=1,
            status="PENDING",
        )
        ap_rcl = ApprovalRequest(
            entity_type="BATCH_RECALL",
            entity_id=wh2_recall.id,
            entity_code=wh2_recall.recall_code,
            requested_by=admin_row.id,
            current_level=1,
            total_levels=1,
            status="PENDING",
        )
        db_session.add_all([ap_trf, ap_rcl])
        await db_session.flush()
        db_session.add_all(
            [
                ApprovalStep(request_id=ap_trf.id, step_level=1, required_role_code="WAREHOUSE_MANAGER", status="PENDING"),
                ApprovalStep(request_id=ap_rcl.id, step_level=1, required_role_code="WAREHOUSE_MANAGER", status="PENDING"),
            ]
        )
        await db_session.flush()

        assert (await client.get(f"/api/v1/approvals/{ap_trf.id}", headers=wh1_hdr)).status_code == 403
        assert (await client.post(f"/api/v1/approvals/{ap_trf.id}/approve", headers=wh1_hdr, json={})).status_code == 403
        assert (await client.get(f"/api/v1/approvals/{ap_rcl.id}", headers=wh1_hdr)).status_code == 403
        assert (await client.post(f"/api/v1/approvals/{ap_rcl.id}/approve", headers=wh1_hdr, json={})).status_code == 403

        # 5c. Exception resolution scope (WH2 exception cannot be resolved by WH1 user)
        exc_wh2 = OperationalException(
            exception_code=f"EXC-G2-{uuid.uuid4().hex[:8].upper()}",
            exception_type="QC_FAIL",
            severity="HIGH",
            warehouse_id=wh2_id,
            batch_id=wh2_batch.id,
            bin_id=wh2_stk.bin_id,
            reference_type="MANUAL",
            title="WH2 Scoped Exception",
            created_by=admin_row.id,
        )
        db_session.add(exc_wh2)
        await db_session.flush()

        exc_res = await client.post(
            f"/api/v1/exceptions/{exc_wh2.id}/resolve",
            headers=wh1_hdr,
            json={"disposition": "RECOUNT", "resolution_notes": "Cross-warehouse attempt"},
        )
        assert exc_res.status_code == 403
        assert exc_res.json()["error"]["code"] == "SCOPE_FORBIDDEN"
    else:
        assert (await client.get("/api/v1/approvals/pending", headers=wh1_hdr)).status_code == 404
        assert (await client.get("/api/v1/scheduled-reports", headers=wh1_hdr)).status_code == 404

    # 6. must_change_password=True blocked on core & workflow endpoints -> 403 PASSWORD_CHANGE_REQUIRED
    assert (
        await client.post(
            f"/api/v1/users/{scoped_user['id']}/force-password-reset",
            headers=admin_hdr,
            json={"mode": "require_change", "revoke_sessions": True},
        )
    ).status_code == 200
    forced_hdr = await auth_headers("gate2_wh1_mgr", "Password123!")
    wh_blocked = await client.get("/api/v1/warehouses", headers=forced_hdr)
    assert wh_blocked.status_code == 403
    assert wh_blocked.json()["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"
    if is_feature_enabled("FEATURE_WORKFLOWS"):
        ap_blocked = await client.get("/api/v1/approvals/pending", headers=forced_hdr)
        assert ap_blocked.status_code == 403
        assert ap_blocked.json()["error"]["code"] == "PASSWORD_CHANGE_REQUIRED"


@pytest.mark.asyncio
async def test_gate2_concurrent_change_password_serializes_cleanly(
    test_engine: AsyncEngine,
) -> None:
    """Gate 2 regression: concurrent change_password requests serialize via FOR UPDATE with zero lost updates."""
    from app.api.dependencies.auth import CurrentUser
    from app.infrastructure.db.models import PasswordHistory

    factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as setup_sess:
        user = await setup_sess.scalar(select(User).where(User.username == "auditor_xem"))
        assert user is not None
        uid = user.id
        orig_hash = user.password_hash
        orig_tv = user.token_version
        orig_pw_changed_at = user.password_changed_at
        orig_must_change = user.must_change_password
        existing_hist_ids = set(
            (await setup_sess.execute(select(PasswordHistory.id).where(PasswordHistory.user_id == uid))).scalars().all()
        )
        actor = CurrentUser(
            id=uid,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            roles=["VIEWER_AUDITOR"],
            permissions=set(),
            token_version=orig_tv,
        )

    async def _run_change(new_pw: str) -> Any:
        async with factory() as sess:
            return await auth_service.change_password(
                sess,
                actor=actor,
                current_password="Password123!",
                new_password=new_pw,
            )

    try:
        results = await asyncio.gather(
            _run_change("ConcurrentNew#1A"),
            _run_change("ConcurrentNew#2B"),
            return_exceptions=True,
        )
        successes = [r for r in results if isinstance(r, dict)]
        failures = [r for r in results if isinstance(r, Exception)]
        assert len(successes) == 1
        assert len(failures) == 1
        assert isinstance(failures[0], UnauthorizedException)

        async with factory() as verify_sess:
            refreshed = await verify_sess.get(User, uid)
            assert refreshed is not None
            assert refreshed.token_version == orig_tv + 1
    finally:
        async with factory() as clean_sess:
            u_row = await clean_sess.get(User, uid)
            if u_row is not None:
                u_row.password_hash = orig_hash
                u_row.token_version = orig_tv
                u_row.password_changed_at = orig_pw_changed_at
                u_row.must_change_password = orig_must_change
            if existing_hist_ids:
                await clean_sess.execute(
                    delete(PasswordHistory).where(
                        PasswordHistory.user_id == uid,
                        PasswordHistory.id.notin_(existing_hist_ids),
                    )
                )
            else:
                await clean_sess.execute(delete(PasswordHistory).where(PasswordHistory.user_id == uid))
            await clean_sess.commit()


def test_gate2_sensitive_data_filter_and_formatters_redact_args_json_and_exceptions() -> None:
    """Gate 2 regression: %-args, JSON-quoted secrets, and exc_info reset URLs are safely redacted."""
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.addFilter(SensitiveDataFilter())
    handler.setFormatter(JsonLogFormatter())

    test_logger = logging.getLogger("wms.gate2.redaction_check")
    test_logger.handlers.clear()
    test_logger.propagate = False
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)

    # 1. %-formatted args don't crash and redact JSON-quoted "reset_token" / "password"
    test_logger.info(
        'User %s payload={"reset_token": "tok_secret_999", "password": "MyPassword!1"}',
        "mgr_kho",
    )
    # 2. exc_info with ?token= secret in exception text is redacted in JSON & Console formatters
    try:
        raise RuntimeError("Failed GET https://wms.local/reset-password?token=raw_exc_secret_token_123")
    except RuntimeError:
        test_logger.exception("Reset failure")

    output = buf.getvalue()
    assert "tok_secret_999" not in output
    assert "MyPassword!1" not in output
    assert "raw_exc_secret_token_123" not in output
    assert "[REDACTED]" in output
    for line in output.strip().splitlines():
        parsed = json.loads(line)
        assert "timestamp" in parsed

    # Also verify ConsoleLogFormatter redaction on exc_info
    console_fmt = ConsoleLogFormatter()
    try:
        raise ValueError("https://wms.local/reset-password?token=console_secret_xyz")
    except ValueError as err:
        rec = logging.LogRecord(
            name="wms.test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="Error %s",
            args=("hit",),
            exc_info=(type(err), err, err.__traceback__),
        )
        SensitiveDataFilter().filter(rec)
        formatted = console_fmt.format(rec)
        assert "console_secret_xyz" not in formatted
        assert "[REDACTED]" in formatted


@pytest.mark.asyncio
async def test_gate2_ws_ticket_sid_binding_and_invalid_optimization_uuid_scope(
    client: httpx.AsyncClient,
    test_engine: AsyncEngine,
    auth_headers: Callable[[str, str], Coroutine[Any, Any, dict[str, str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gate 2 regression: single-session revocation invalidates pre-issued WS tickets (4401); invalid opt UUID closes 4403 for scoped user."""
    factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(ws_mod, "async_session_factory", factory)

    admin_hdr = await auth_headers("admin_sys", "Password123!")
    u = await _create_test_user(
        client,
        admin_hdr,
        username="ws_sid_u1",
        email="ws_sid_u1@smartwms.vn",
        role_codes=["WAREHOUSE_MANAGER"],
    )
    warehouses = (await client.get("/api/v1/warehouses", headers=admin_hdr)).json()["data"]
    wh1_id = warehouses[0]["id"]
    assert (
        await client.put(
            f"/api/v1/users/{u['id']}/warehouses",
            headers=admin_hdr,
            json={"warehouse_ids": [wh1_id]},
        )
    ).status_code == 200

    # Login two sessions for ws_sid_u1
    s1 = (await client.post("/api/v1/auth/login", json={"username": "ws_sid_u1", "password": "Password123!"})).json()["data"]
    s2 = (await client.post("/api/v1/auth/login", json={"username": "ws_sid_u1", "password": "Password123!"})).json()["data"]

    # Issue a WS ticket from session 1
    t_resp = await client.post(
        "/api/v1/auth/ws-ticket",
        headers={"Authorization": f"Bearer {s1['access_token']}"},
        json={"channel": "alerts"},
    )
    assert t_resp.status_code == 200
    ticket = t_resp.json()["data"]["ticket"]

    # Ticket works before session 1 is revoked
    ws_before = _FakeWs(ticket=ticket)
    assert (
        await ws_mod._authenticate_ws(
            ws_before,  # type: ignore[arg-type]
            required_permission="alert:read",
            expected_channel="alerts",
        )
        is True
    )

    # Revoke ONLY session 1 via DELETE /auth/sessions/{sid} (session 2 stays alive!)
    del_s1 = await client.delete(
        f"/api/v1/auth/sessions/{s1['session_id']}",
        headers={"Authorization": f"Bearer {s2['access_token']}"},
    )
    assert del_s1.status_code == 200

    # Pre-issued WS ticket bound to session 1 is now rejected with 4401!
    ws_after = _FakeWs(ticket=ticket)
    assert (
        await ws_mod._authenticate_ws(
            ws_after,  # type: ignore[arg-type]
            required_permission="alert:read",
            expected_channel="alerts",
        )
        is False
    )
    assert ws_after.closed_code == 4401

    # optimization_ws closes 4403 for invalid UUID when enabled, or 4404 when FEATURE_OPT_ADVANCED is disabled
    ws_opt_bad = _FakeWs(token=s2["access_token"])
    await ws_mod.optimization_ws(ws_opt_bad, "not-a-valid-uuid")  # type: ignore[arg-type]
    if is_feature_enabled("FEATURE_OPT_ADVANCED"):
        assert ws_opt_bad.closed_code == 4403
    else:
        assert ws_opt_bad.closed_code == 4404
