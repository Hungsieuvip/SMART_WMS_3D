"""Authentication upgrade: user_sessions, password_reset_tokens, password_history, user_warehouses & user/refresh_token columns.

Revision ID: 20261209_06
Revises: 20261208_05
Create Date: 2026-12-09 00:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261209_06"
down_revision = "20261208_05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Extend users non-destructively (preserving all existing accounts)
    # ------------------------------------------------------------------
    op.add_column(
        "users",
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
    )
    op.add_column(
        "users",
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ------------------------------------------------------------------
    # 2. user_sessions (logical client sessions paired 1-to-1 with token families)
    # ------------------------------------------------------------------
    op.create_table(
        "user_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("device_label", sa.String(length=160), nullable=True),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("remember_me", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoke_reason", sa.String(length=40), nullable=True),
        sa.CheckConstraint(
            "revoke_reason IS NULL OR revoke_reason IN "
            "('LOGOUT','LOGOUT_ALL','USER_REVOKED','USER_REVOKED_OTHERS',"
            "'ADMIN_REVOKED','ADMIN_FORCED_RESET','TOKEN_REUSE',"
            "'PASSWORD_RESET','PASSWORD_CHANGE','ACCOUNT_DISABLED','EXPIRED')",
            name="ck_user_sessions_revoke_reason_enum",
        ),
    )
    op.create_index(
        "ix_user_sessions_user_active",
        "user_sessions",
        ["user_id", "expires_at"],
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index(
        "ix_user_sessions_user_activity",
        "user_sessions",
        ["user_id", sa.text("last_activity_at DESC")],
    )

    # ------------------------------------------------------------------
    # 3. password_reset_tokens (SHA-256 hashed single-use recovery tokens)
    # ------------------------------------------------------------------
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_ip", sa.String(length=45), nullable=True),
        sa.Column("used_ip", sa.String(length=45), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("token_hash", name="uq_password_reset_tokens_token_hash"),
    )
    op.create_index(
        "ix_pwd_reset_tokens_user_active",
        "password_reset_tokens",
        ["user_id", "expires_at"],
        postgresql_where=sa.text("used_at IS NULL AND revoked_at IS NULL"),
    )

    # ------------------------------------------------------------------
    # 4. password_history (previous Argon2id hashes to prevent reuse)
    # ------------------------------------------------------------------
    op.create_table(
        "password_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_password_history_user_created",
        "password_history",
        ["user_id", sa.text("created_at DESC")],
    )

    # ------------------------------------------------------------------
    # 5. user_warehouses (server-side warehouse data scope)
    # ------------------------------------------------------------------
    op.create_table(
        "user_warehouses",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "warehouse_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("warehouses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "assigned_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("user_id", "warehouse_id", name="pk_user_warehouses"),
    )
    op.create_index("ix_user_warehouses_warehouse_id", "user_warehouses", ["warehouse_id"])

    # ------------------------------------------------------------------
    # 6. Extend refresh_tokens non-destructively (preserving existing tokens)
    # ------------------------------------------------------------------
    op.add_column(
        "refresh_tokens",
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("user_sessions.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.add_column(
        "refresh_tokens",
        sa.Column("remember_me", sa.Boolean(), nullable=False, server_default=sa.text("FALSE")),
    )
    op.create_index("ix_refresh_tokens_session_id", "refresh_tokens", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_refresh_tokens_session_id", table_name="refresh_tokens")
    op.drop_column("refresh_tokens", "remember_me")
    op.drop_column("refresh_tokens", "session_id")

    op.drop_index("ix_user_warehouses_warehouse_id", table_name="user_warehouses")
    op.drop_table("user_warehouses")

    op.drop_index("ix_password_history_user_created", table_name="password_history")
    op.drop_table("password_history")

    op.drop_index("ix_pwd_reset_tokens_user_active", table_name="password_reset_tokens")
    op.drop_table("password_reset_tokens")

    op.drop_index("ix_user_sessions_user_activity", table_name="user_sessions")
    op.drop_index("ix_user_sessions_user_active", table_name="user_sessions")
    op.drop_table("user_sessions")

    op.drop_column("users", "password_changed_at")
    op.drop_column("users", "must_change_password")
