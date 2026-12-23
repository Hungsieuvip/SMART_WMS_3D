"""Security infrastructure: Argon2id password hasher with async thread-offload helpers."""

from __future__ import annotations

import asyncio

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_hasher = PasswordHasher()
# Precomputed dummy hash used to equalize login response timing on unknown usernames
_DUMMY_HASH = _hasher.hash("__smartwms_constant_time_dummy_password__")


def hash_password(plain_password: str) -> str:
    """Hash plaintext password using Argon2id."""
    return _hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify plaintext password against Argon2id hash."""
    try:
        return _hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


async def hash_password_async(plain_password: str) -> str:
    """Offload CPU-bound Argon2id hashing to a worker thread so asyncio loop stays responsive."""
    return await asyncio.to_thread(hash_password, plain_password)


async def verify_password_async(plain_password: str, password_hash: str) -> bool:
    """Offload CPU-bound Argon2id verification to a worker thread."""
    return await asyncio.to_thread(verify_password, plain_password, password_hash)


async def verify_dummy_password_async(plain_password: str) -> None:
    """Run constant-time Argon2id check when username is not found to resist timing enumeration."""
    await asyncio.to_thread(verify_password, plain_password, _DUMMY_HASH)
