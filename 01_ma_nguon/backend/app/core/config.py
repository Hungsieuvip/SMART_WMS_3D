"""Centralized application settings loaded from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
_WEAK_SECRET_MARKERS = ("change-me", "dev-local", "secret-key-here", "example")


class Settings(BaseSettings):
    """Pydantic v2 settings backed by root .env file (NFR-MAINT-02)."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_debug: bool = True
    enable_api_docs: bool | None = None
    log_level: str = "INFO"
    log_format: str = "console"
    auto_migrate: bool = False

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "wms_user"
    postgres_password: str = "wms_password"
    postgres_db: str = "wms_db"
    postgres_test_db: str = "wms_test_db"

    database_url: str = "postgresql+asyncpg://wms_user:wms_password@localhost:5432/wms_db"
    database_sync_url: str = "postgresql+psycopg://wms_user:wms_password@localhost:5432/wms_db"
    test_database_url: str = "postgresql+asyncpg://wms_user:wms_password@localhost:5432/wms_test_db"

    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_lock_timeout_ms: int = 5000
    db_statement_timeout_ms: int = 30000

    jwt_secret_key: str = "change-me-in-production-min-32-chars-secret-key"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    qr_hmac_secret: str = "change-me-qr-hmac-secret-key"
    login_rate_limit_per_minute: int = 30
    login_account_rate_limit_per_minute: int = 10
    ws_ticket_ttl_seconds: int = 30
    trusted_proxy_ips: str = "127.0.0.1,172.16.0.0/12,10.0.0.0/8"

    normal_session_expire_hours: int = Field(default=12, ge=1, le=720)
    remember_me_expire_days: int = Field(default=30, ge=1, le=365)
    access_cookie_name: str = "wms_access_token"
    refresh_cookie_name: str = "wms_refresh_token"
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_secure: bool | None = None

    password_reset_expire_minutes: int = Field(default=20, ge=15, le=30)
    password_history_count: int = Field(default=5, ge=0, le=24)
    forgot_password_rate_limit_per_minute: int = 5
    reset_password_rate_limit_per_minute: int = 10

    frontend_base_url: str = "http://localhost:5173"
    email_delivery_mode: Literal["auto", "smtp", "dev_sink", "disabled"] = "auto"
    enable_dev_email_sink: bool | None = None
    dev_email_sink_dir: str = ""
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_from_email: str = "no-reply@smartwms.local"
    smtp_from_name: str = "SmartWMS 3D Security"

    # --- Centralized Feature Flags (all default False for lean WMS scope) ---
    feature_procurement: bool = False
    feature_sales_orders: bool = False
    feature_workflows: bool = False
    feature_intelligence: bool = False
    feature_twin_playback: bool = False
    feature_twin_whatif: bool = False
    feature_opt_advanced: bool = False

    @property
    def is_production(self) -> bool:
        """Return True when running in production environment."""
        return self.app_env.strip().lower() == "production"

    @property
    def effective_cookie_secure(self) -> bool:
        """Return Secure cookie flag: True in production unless explicitly overridden."""
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.is_production

    @property
    def effective_dev_email_sink(self) -> bool:
        """Return True when dev email capture sink is active (strictly False in production)."""
        if self.is_production:
            return False
        mode = self.email_delivery_mode.strip().lower()
        if mode == "dev_sink":
            return True
        if mode in ("smtp", "disabled"):
            return False
        if self.enable_dev_email_sink is not None:
            return self.enable_dev_email_sink
        return True

    @property
    def effective_dev_email_sink_dir(self) -> str:
        """Return filesystem directory for DevEmailSink, or '' when disabled/production."""
        if self.is_production or not self.effective_dev_email_sink:
            return ""
        if self.dev_email_sink_dir.strip():
            return self.dev_email_sink_dir.strip()
        return str(PROJECT_ROOT / "backend" / ".dev_emails")

    @property
    def docs_enabled(self) -> bool:
        """Swagger/OpenAPI disabled in production unless explicitly opted-in via runtime env var."""
        if self.is_production:
            return os.environ.get("ENABLE_API_DOCS", "").strip().lower() in ("1", "true", "yes")
        if self.enable_api_docs is not None:
            return self.enable_api_docs
        return True

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins cleanly."""
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_security_posture(self) -> Settings:
        """Enforce zero-wildcard CORS and strict production security invariants."""
        origins = self.cors_origins_list
        if "*" in origins:
            raise ValueError("CORS_ORIGINS cannot contain wildcard '*' when allow_credentials=True.")

        if self.is_production:
            if self.app_debug:
                raise ValueError("APP_DEBUG must be false when APP_ENV=production.")
            if not origins:
                raise ValueError("CORS_ORIGINS must define explicit allowed origins in production.")
            if self.enable_dev_email_sink is True or self.email_delivery_mode.strip().lower() == "dev_sink":
                raise ValueError("Dev email sink cannot be enabled when APP_ENV=production.")
            jwt_lower = self.jwt_secret_key.lower()
            if len(self.jwt_secret_key) < 32 or any(m in jwt_lower for m in _WEAK_SECRET_MARKERS):
                raise ValueError(
                    "JWT_SECRET_KEY must be >= 32 chars and must not use placeholder/dev values in production."
                )
            qr_lower = self.qr_hmac_secret.lower()
            if len(self.qr_hmac_secret) < 16 or any(m in qr_lower for m in _WEAK_SECRET_MARKERS):
                raise ValueError(
                    "QR_HMAC_SECRET must be >= 16 chars and must not use placeholder/dev values in production."
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
