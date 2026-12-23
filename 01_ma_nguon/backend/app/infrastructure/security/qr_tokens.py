"""Tamper-evident HMAC-SHA256 QR token signing & constant-time verification for Batches & Bins."""

from __future__ import annotations

import hashlib
import hmac

from app.core.config import get_settings


def generate_batch_qr_token(batch_code: str, sku: str) -> str:
    """Create tamper-evident HMAC QR token for a Batch (BR-17)."""
    secret = get_settings().qr_hmac_secret.encode("utf-8")
    digest = hmac.new(secret, f"{batch_code}:{sku}".encode(), hashlib.sha256).hexdigest()
    return f"QR-{batch_code}-{digest[:16].upper()}"


def verify_batch_qr_token(qr_token: str, batch_code: str, sku: str) -> bool:
    """Verify Batch QR HMAC signature in constant time (BR-17)."""
    expected = generate_batch_qr_token(batch_code, sku)
    return hmac.compare_digest(qr_token, expected)


def generate_bin_qr_token(warehouse_code: str, bin_code: str) -> str:
    """Create tamper-evident HMAC Location QR token for a WarehouseBin (M1 ENH-B.1)."""
    secret = get_settings().qr_hmac_secret.encode("utf-8")
    digest = hmac.new(secret, f"BIN:{warehouse_code}:{bin_code}".encode(), hashlib.sha256).hexdigest()
    return f"QR-BIN-{bin_code}-{digest[:16].upper()}"


def verify_bin_qr_token(qr_token: str, warehouse_code: str, bin_code: str) -> bool:
    """Verify Location Bin QR HMAC signature in constant time."""
    expected = generate_bin_qr_token(warehouse_code, bin_code)
    return hmac.compare_digest(qr_token, expected)

