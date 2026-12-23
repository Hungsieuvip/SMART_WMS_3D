"""FastAPI application entrypoint with hardened CORS, structured logging, security headers & graceful shutdown."""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import build_api_router
from app.api.ws import ws_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.core.metrics import metrics_registry
from app.infrastructure.db.session import engine
from app.infrastructure.websocket.connection_manager import ws_manager

access_logger = logging.getLogger("wms.access")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _sanitize_request_id(raw: str | None) -> str:
    if raw and _REQUEST_ID_RE.fullmatch(raw.strip()):
        return raw.strip()
    return f"req_{uuid.uuid4().hex[:16]}"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Manage clean application startup, PG LISTEN/NOTIFY WS fan-out, and graceful DB pool disposal."""
    settings = get_settings()
    logging.getLogger("wms.app").info(
        "WMS Backend starting (env=%s, debug=%s, docs=%s, log_format=%s)",
        settings.app_env,
        settings.app_debug and not settings.is_production,
        settings.docs_enabled,
        settings.log_format,
    )
    await ws_manager.start_pg_listener()
    yield
    await ws_manager.stop_pg_listener()
    await engine.dispose()
    logging.getLogger("wms.app").info("WMS Backend shutdown complete; PostgreSQL pool disposed.")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)

    app = FastAPI(
        title="Smart Warehouse Management & Batch Traceability System with 3D Digital Twin",
        version="1.0.0",
        description="Enterprise WMS, Append-Only Batch Traceability, 3D Digital Twin & Optimization API",
        debug=settings.app_debug and not settings.is_production,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-Process-Time"],
    )

    @app.middleware("http")
    async def attach_observability_and_security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        req_id = _sanitize_request_id(request.headers.get("X-Request-ID"))
        request.state.request_id = req_id
        started = time.perf_counter()
        response: Response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        metrics_registry.record_http_request(request.method, request.url.path, response.status_code, duration_ms)

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Process-Time"] = f"{duration_ms:.2f}ms"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        if not request.url.path.startswith("/api/v1/health"):
            access_logger.info(
                "%s %s -> %s (%.2fms)",
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
                extra={
                    "request_id": req_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                    "client_ip": request.client.host if request.client else None,
                },
            )
        return response

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics() -> Response:
        pool = engine.pool
        pool_size = int(getattr(pool, "size", lambda: 0)()) if hasattr(pool, "size") else 0
        checked_out = int(getattr(pool, "checkedout", lambda: 0)()) if hasattr(pool, "checkedout") else 0
        payload = metrics_registry.render_prometheus(
            active_ws=ws_manager.active_connection_count(),
            db_pool_size=pool_size,
            db_checked_out=checked_out,
        )
        return Response(content=payload, media_type="text/plain; version=0.0.4; charset=utf-8")

    register_exception_handlers(app)
    app.include_router(build_api_router(settings), prefix="/api/v1")
    app.include_router(ws_router)
    return app


app = create_app()
