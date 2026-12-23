"""JWT Access Token, WS Ticket, and Refresh Token provider with token_version revocation."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from app.core.config import get_settings
from app.domain.exceptions import UnauthorizedException


def create_access_token(
    *,
    user_id: uuid.UUID,
    username: str,
    token_version: int,
    roles: list[str],
    session_id: uuid.UUID | None = None,
) -> tuple[str, int]:
    """Create signed JWT access token and return (token, expires_in_seconds)."""
    settings = get_settings()
    expires_delta = timedelta(minutes=settings.access_token_expire_minutes)
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "jti": uuid.uuid4().hex,
        "sub": str(user_id),
        "username": username,
        "tv": token_version,
        "roles": roles,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "type": "access",
    }
    if session_id is not None:
        payload["sid"] = str(session_id)
    encoded = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded, int(expires_delta.total_seconds())


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate JWT access token."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedException("Access token đã hết hạn.", code="AUTH_TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedException("Access token không hợp lệ.", code="AUTH_TOKEN_INVALID") from exc

    if payload.get("type") != "access" or not payload.get("sub"):
        raise UnauthorizedException("Access token không hợp lệ.", code="AUTH_TOKEN_INVALID")
    return payload


def decode_access_token_for_logout(token: str) -> dict[str, Any]:
    """Decode validly signed JWT access token for idempotent logout (allows expired tokens)."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"verify_exp": False},
        )
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedException("Access token không hợp lệ.", code="AUTH_TOKEN_INVALID") from exc

    if payload.get("type") != "access" or not payload.get("sub"):
        raise UnauthorizedException("Access token không hợp lệ.", code="AUTH_TOKEN_INVALID")
    return payload


def create_ws_ticket(
    *,
    user_id: uuid.UUID,
    token_version: int,
    channel: str,
    session_id: uuid.UUID | None = None,
) -> tuple[str, int]:
    """Create a short-lived (default 30s) channel-scoped WebSocket handshake ticket.

    Prevents leaking long-lived Bearer access JWTs in URL query strings / proxy logs.
    """
    settings = get_settings()
    ttl_seconds = max(10, settings.ws_ticket_ttl_seconds)
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "jti": uuid.uuid4().hex,
        "sub": str(user_id),
        "tv": token_version,
        "ch": channel,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
        "type": "ws_ticket",
    }
    if session_id is not None:
        payload["sid"] = str(session_id)
    encoded = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded, ttl_seconds


def decode_ws_ticket(ticket: str, *, expected_channel: str | None = None) -> dict[str, Any]:
    """Decode and validate a short-lived WebSocket handshake ticket."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            ticket,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedException("WebSocket ticket đã hết hạn.", code="WS_TICKET_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedException("WebSocket ticket không hợp lệ.", code="WS_TICKET_INVALID") from exc

    if payload.get("type") != "ws_ticket" or not payload.get("sub"):
        raise UnauthorizedException("WebSocket ticket không hợp lệ.", code="WS_TICKET_INVALID")
    if expected_channel and payload.get("ch") not in (expected_channel, "*"):
        raise UnauthorizedException("WebSocket ticket không khớp kênh kết nối.", code="WS_TICKET_SCOPE_MISMATCH")
    return payload


def generate_refresh_token() -> tuple[str, str]:
    """Generate opaque refresh token and its SHA-256 hash for DB storage."""
    raw = f"rt_{secrets.token_urlsafe(48)}"
    token_hash = hash_refresh_token(raw)
    return raw, token_hash


def hash_refresh_token(raw_token: str) -> str:
    """Compute SHA-256 hash of a raw refresh token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
