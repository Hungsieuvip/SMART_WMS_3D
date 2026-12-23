"""Centralized FastAPI exception handlers returning the canonical JSON error envelope."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.config import get_settings
from app.domain.exceptions import AppException

logger = logging.getLogger("wms.exceptions")


def _build_meta(request: Request) -> dict[str, Any]:
    request_id = getattr(request.state, "request_id", "req_unknown")
    return {
        "request_id": request_id,
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }


def _extract_pg_sqlstate(exc: DBAPIError) -> str | None:
    orig = getattr(exc, "orig", None)
    if orig is None:
        return None
    for attr in ("sqlstate", "pgcode"):
        val = getattr(orig, attr, None)
        if val:
            return str(val)
    return None


def register_exception_handlers(app: FastAPI) -> None:
    """Attach global handlers for AppException, Validation, Integrity/DBAPI errors, and 500."""

    @app.exception_handler(AppException)
    async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                },
                "meta": _build_meta(request),
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(loc) for loc in err.get("loc", [])),
                "issue": err.get("msg", "Invalid input"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "success": False,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Dữ liệu đầu vào không hợp lệ.",
                    "details": details,
                },
                "meta": _build_meta(request),
            },
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
        sqlstate = _extract_pg_sqlstate(exc)
        raw = str(exc.orig) if exc.orig else str(exc)
        logger.warning(
            "Database integrity violation (sqlstate=%s, path=%s)",
            sqlstate,
            request.url.path,
            extra={"request_id": getattr(request.state, "request_id", None)},
        )
        if sqlstate == "23505" or "unique" in raw.lower() or "duplicate" in raw.lower():
            status_code = 409
            code = "CONFLICT_DUPLICATE"
            message = "Dữ liệu bị trùng lặp với bản ghi đã tồn tại."
        elif sqlstate == "23514":
            status_code = 422
            code = "CONSTRAINT_VIOLATION"
            message = "Dữ liệu vi phạm ràng buộc nghiệp vụ cơ sở dữ liệu."
        else:
            status_code = 409
            code = "RESOURCE_IN_USE"
            message = "Xung đột toàn vẹn tham chiếu cơ sở dữ liệu."

        settings = get_settings()
        details = [] if settings.is_production else [{"issue": f"SQLSTATE={sqlstate or 'INTEGRITY'}"}]
        return JSONResponse(
            status_code=status_code,
            content={
                "success": False,
                "error": {"code": code, "message": message, "details": details},
                "meta": _build_meta(request),
            },
        )

    @app.exception_handler(DBAPIError)
    async def dbapi_error_handler(request: Request, exc: DBAPIError) -> JSONResponse:
        sqlstate = _extract_pg_sqlstate(exc)
        req_id = getattr(request.state, "request_id", None)
        if sqlstate == "40P01":
            logger.warning("PostgreSQL deadlock detected on %s", request.url.path, extra={"request_id": req_id})
            return JSONResponse(
                status_code=503,
                headers={"Retry-After": "1"},
                content={
                    "success": False,
                    "error": {
                        "code": "CONCURRENCY_CONFLICT",
                        "message": "Xung đột khóa đồng thời, vui lòng thử lại.",
                        "details": [],
                    },
                    "meta": _build_meta(request),
                },
            )
        if sqlstate == "55P03":
            logger.warning("PostgreSQL lock timeout on %s", request.url.path, extra={"request_id": req_id})
            return JSONResponse(
                status_code=503,
                headers={"Retry-After": "1"},
                content={
                    "success": False,
                    "error": {
                        "code": "RESOURCE_LOCKED",
                        "message": "Tài nguyên đang được giao dịch khác xử lý, vui lòng thử lại.",
                        "details": [],
                    },
                    "meta": _build_meta(request),
                },
            )
        if sqlstate == "57014":
            logger.warning("PostgreSQL statement timeout on %s", request.url.path, extra={"request_id": req_id})
            return JSONResponse(
                status_code=504,
                content={
                    "success": False,
                    "error": {
                        "code": "QUERY_TIMEOUT",
                        "message": "Truy vấn vượt thời gian xử lý cho phép.",
                        "details": [],
                    },
                    "meta": _build_meta(request),
                },
            )
        if sqlstate == "42501":
            logger.warning("PostgreSQL immutability trigger rejected mutation on %s", request.url.path, extra={"request_id": req_id})
            return JSONResponse(
                status_code=403,
                content={
                    "success": False,
                    "error": {
                        "code": "IMMUTABLE_RECORD",
                        "message": "Bản ghi bất biến không được phép sửa hoặc xóa.",
                        "details": [],
                    },
                    "meta": _build_meta(request),
                },
            )

        logger.exception("Unhandled DBAPIError (sqlstate=%s) on %s", sqlstate, request.url.path, extra={"request_id": req_id})
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "Lỗi cơ sở dữ liệu nội bộ.",
                    "details": [],
                },
                "meta": _build_meta(request),
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled server exception on %s %s",
            request.method,
            request.url.path,
            exc_info=exc,
            extra={"request_id": getattr(request.state, "request_id", None)},
        )
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "Lỗi hệ thống nội bộ không mong muốn.",
                    "details": [],
                },
                "meta": _build_meta(request),
            },
        )
