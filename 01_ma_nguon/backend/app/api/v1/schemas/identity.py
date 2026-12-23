"""Pydantic v2 schemas for MOD-17 Authentication, Recovery, Sessions, Users, Roles & Permissions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    remember_me: bool = False
    device_info: str | None = Field(default=None, max_length=255)


class RefreshRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: str | None = None
    all_sessions: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=6, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)


class ForcePasswordResetRequest(BaseModel):
    mode: Literal["require_change", "send_reset_link", "both"] = "require_change"
    revoke_sessions: bool = True


class AssignUserWarehousesRequest(BaseModel):
    warehouse_ids: list[uuid.UUID] = Field(default_factory=list)


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=30)
    role_codes: list[str] = Field(..., min_length=1)


class UserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    is_active: bool | None = None


class AssignRolesRequest(BaseModel):
    role_codes: list[str] = Field(..., min_length=1)


class UserSummaryOut(BaseModel):
    id: uuid.UUID
    username: str
    email: str
    full_name: str
    phone: str | None
    is_active: bool
    must_change_password: bool = False
    roles: list[str]
    warehouse_ids: list[str] = Field(default_factory=list)
    has_global_warehouse_scope: bool = True
    last_login_at: datetime | None
    created_at: datetime
