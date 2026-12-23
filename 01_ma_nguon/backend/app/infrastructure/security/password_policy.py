"""Password strength validation and Argon2id password history reuse enforcement."""

from __future__ import annotations

import re
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.domain.exceptions import BadRequestException
from app.infrastructure.db.models import PasswordHistory, User
from app.infrastructure.security.password_hasher import verify_password_async

_UPPER_RE = re.compile(r"[A-Z]")
_LOWER_RE = re.compile(r"[a-z]")
_DIGIT_RE = re.compile(r"[0-9]")
_SPECIAL_RE = re.compile(r"[^A-Za-z0-9\s]")


def validate_password_strength(
    password: str,
    *,
    username: str | None = None,
    email: str | None = None,
) -> None:
    """Validate enterprise password strength policy (length, complexity, no control chars, no user context)."""
    issues: list[dict[str, str]] = []
    if len(password) < 8 or len(password) > 128:
        issues.append({"field": "new_password", "issue": "Mật khẩu phải từ 8 đến 128 ký tự."})
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in password):
        issues.append({"field": "new_password", "issue": "Mật khẩu không được chứa ký tự điều khiển."})
    if not _UPPER_RE.search(password):
        issues.append({"field": "new_password", "issue": "Phải có ít nhất 1 chữ cái viết hoa (A-Z)."})
    if not _LOWER_RE.search(password):
        issues.append({"field": "new_password", "issue": "Phải có ít nhất 1 chữ cái viết thường (a-z)."})
    if not _DIGIT_RE.search(password):
        issues.append({"field": "new_password", "issue": "Phải có ít nhất 1 chữ số (0-9)."})
    if not _SPECIAL_RE.search(password):
        issues.append({"field": "new_password", "issue": "Phải có ít nhất 1 ký tự đặc biệt (ví dụ !@#$%^&*)."})

    pw_lower = password.lower()
    if username and len(username.strip()) >= 3 and username.strip().lower() in pw_lower:
        issues.append({"field": "new_password", "issue": "Mật khẩu không được chứa tên đăng nhập."})
    if email and "@" in email:
        local_part = email.split("@", 1)[0].strip().lower()
        if len(local_part) >= 3 and local_part in pw_lower:
            issues.append({"field": "new_password", "issue": "Mật khẩu không được chứa phần tên email."})

    if issues:
        raise BadRequestException(
            issues[0]["issue"],
            code="WEAK_PASSWORD",
            details=issues,
        )


async def ensure_password_not_reused(
    session: AsyncSession,
    *,
    user: User,
    new_password: str,
) -> None:
    """Reject password reuse against the user's current password and recent password_history hashes."""
    if await verify_password_async(new_password, user.password_hash):
        raise BadRequestException(
            "Mật khẩu mới không được trùng với mật khẩu hiện tại hoặc mật khẩu đã sử dụng gần đây.",
            code="PASSWORD_REUSE_NOT_ALLOWED",
        )

    history_limit = get_settings().password_history_count
    if history_limit <= 0:
        return

    recent_hashes = (
        await session.execute(
            select(PasswordHistory.password_hash)
            .where(PasswordHistory.user_id == user.id)
            .order_by(PasswordHistory.created_at.desc())
            .limit(history_limit)
        )
    ).scalars().all()

    for old_hash in recent_hashes:
        if await verify_password_async(new_password, old_hash):
            raise BadRequestException(
                f"Mật khẩu mới không được trùng với {history_limit} mật khẩu gần nhất đã sử dụng.",
                code="PASSWORD_REUSE_NOT_ALLOWED",
            )


async def record_password_history(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    old_password_hash: str,
) -> None:
    """Append the superseded password hash to password_history and prune old excess rows."""
    session.add(PasswordHistory(user_id=user_id, password_hash=old_password_hash))
    await session.flush()

    keep_count = max(get_settings().password_history_count, 5)
    keep_ids = (
        await session.execute(
            select(PasswordHistory.id)
            .where(PasswordHistory.user_id == user_id)
            .order_by(PasswordHistory.created_at.desc())
            .limit(keep_count)
        )
    ).scalars().all()
    if keep_ids:
        await session.execute(
            delete(PasswordHistory).where(
                PasswordHistory.user_id == user_id,
                PasswordHistory.id.notin_(keep_ids),
            )
        )
