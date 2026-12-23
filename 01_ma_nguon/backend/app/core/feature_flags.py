"""Centralized backend feature flags for SmartWMS 3D scope management.

All optional ERP/BI/BPM and advanced flags default to False (practical WMS core).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from fastapi import HTTPException, status

from app.core.config import Settings, get_settings

FeatureFlagName = Literal[
    "FEATURE_PROCUREMENT",
    "FEATURE_SALES_ORDERS",
    "FEATURE_WORKFLOWS",
    "FEATURE_INTELLIGENCE",
    "FEATURE_TWIN_PLAYBACK",
    "FEATURE_TWIN_WHATIF",
    "FEATURE_OPT_ADVANCED",
]

FEATURE_FLAG_ATTRS: dict[FeatureFlagName, str] = {
    "FEATURE_PROCUREMENT": "feature_procurement",
    "FEATURE_SALES_ORDERS": "feature_sales_orders",
    "FEATURE_WORKFLOWS": "feature_workflows",
    "FEATURE_INTELLIGENCE": "feature_intelligence",
    "FEATURE_TWIN_PLAYBACK": "feature_twin_playback",
    "FEATURE_TWIN_WHATIF": "feature_twin_whatif",
    "FEATURE_OPT_ADVANCED": "feature_opt_advanced",
}


def is_feature_enabled(flag: FeatureFlagName, settings: Settings | None = None) -> bool:
    """Return True when the given feature flag is enabled in current Settings."""
    s = settings if settings is not None else get_settings()
    attr = FEATURE_FLAG_ATTRS[flag]
    return bool(getattr(s, attr, False))


def get_feature_flags_map(settings: Settings | None = None) -> dict[FeatureFlagName, bool]:
    """Return a snapshot dictionary of all 7 centralized feature flags."""
    s = settings if settings is not None else get_settings()
    return {flag: bool(getattr(s, attr, False)) for flag, attr in FEATURE_FLAG_ATTRS.items()}


def require_feature(flag: FeatureFlagName) -> Callable[[], None]:
    """FastAPI dependency returning 404 Not Found when the given feature flag is disabled."""

    def _guard() -> None:
        if not is_feature_enabled(flag):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "FEATURE_DISABLED",
                    "message": f"Tính năng {flag} hiện đang tắt trong cấu hình hệ thống.",
                },
            )

    return _guard

