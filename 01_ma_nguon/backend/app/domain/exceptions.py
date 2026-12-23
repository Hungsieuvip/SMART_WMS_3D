"""Unified domain exception hierarchy matching API_SPECIFICATION.md Section 1.4."""

from __future__ import annotations

from typing import Any


class AppException(Exception):
    """Base application/domain exception mapped to HTTP JSON error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or []


class BadRequestException(AppException):
    def __init__(self, message: str, code: str = "BAD_REQUEST", details: list[dict[str, Any]] | None = None) -> None:
        super().__init__(code=code, message=message, status_code=400, details=details)


class UnauthorizedException(AppException):
    def __init__(self, message: str, code: str = "AUTH_TOKEN_INVALID") -> None:
        super().__init__(code=code, message=message, status_code=401)


class ForbiddenException(AppException):
    def __init__(self, message: str, code: str = "PERMISSION_DENIED") -> None:
        super().__init__(code=code, message=message, status_code=403)


class MakerCheckerViolationException(ForbiddenException):
    def __init__(
        self, message: str = "Vi phạm quy tắc Maker–Checker: người tạo không được tự phê duyệt (BR-15)."
    ) -> None:
        super().__init__(message=message, code="MAKER_CHECKER_VIOLATION")


class NotFoundException(AppException):
    def __init__(self, message: str = "Không tìm thấy tài nguyên yêu cầu.") -> None:
        super().__init__(code="RESOURCE_NOT_FOUND", message=message, status_code=404)


class ConflictException(AppException):
    def __init__(
        self, message: str, code: str = "CONFLICT_DUPLICATE", details: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(code=code, message=message, status_code=409, details=details)


class InsufficientStockException(ConflictException):
    def __init__(self, message: str, code: str = "INVENTORY_INSUFFICIENT_STOCK") -> None:
        super().__init__(message=message, code=code)


class BinCapacityExceededException(ConflictException):
    def __init__(self, message: str, details: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message=message, code="BIN_CAPACITY_EXCEEDED", details=details)


class InvalidStateTransitionException(ConflictException):
    def __init__(self, message: str) -> None:
        super().__init__(message=message, code="INVALID_STATE_TRANSITION")


class ResourceInUseException(ConflictException):
    def __init__(self, message: str) -> None:
        super().__init__(message=message, code="RESOURCE_IN_USE")


class UnprocessableEntityException(AppException):
    def __init__(
        self, message: str, code: str = "VALIDATION_ERROR", details: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(code=code, message=message, status_code=422, details=details)
