"""Health check endpoints verifying API liveness and PostgreSQL readiness."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.schemas.common import ok_response
from app.infrastructure.db.models import JobRun
from app.infrastructure.db.session import get_async_session

router = APIRouter(tags=["Health"])


@router.get("/health/live")
async def liveness_check(request: Request) -> dict[str, object]:
    """Lightweight process liveness probe (no database I/O)."""
    return ok_response(
        {"status": "alive", "version": "1.0.0"},
        request=request,
    )


@router.get("/health/ready")
async def readiness_check(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
) -> object:
    """Detailed readiness probe: PostgreSQL, Alembic schema revision & latest wms_worker heartbeat."""
    try:
        await session.execute(text("SELECT 1"))
        alembic_rev = await session.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))
        last_job = await session.scalar(select(JobRun).order_by(JobRun.started_at.desc()).limit(1))
    except SQLAlchemyError:
        request_id = getattr(request.state, "request_id", "req_unknown")
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "error": {
                    "code": "SERVICE_UNAVAILABLE",
                    "message": "PostgreSQL readiness check failed.",
                    "details": [],
                },
                "meta": {"request_id": request_id},
            },
        )
    return ok_response(
        {
            "status": "ready",
            "database": "connected",
            "alembic_revision": alembic_rev,
            "worker_last_job": last_job.job_name if last_job else None,
            "worker_last_status": last_job.status if last_job else "NOT_RUN_YET",
            "worker_last_run_at": last_job.started_at.isoformat() if last_job else None,
            "version": "1.0.0",
        },
        request=request,
    )


@router.get("/health")
async def health_check(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
) -> object:
    """Public readiness check endpoint for Docker & load-balancer monitoring."""
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        request_id = getattr(request.state, "request_id", "req_unknown")
        return JSONResponse(
            status_code=503,
            content={
                "success": False,
                "error": {
                    "code": "SERVICE_UNAVAILABLE",
                    "message": "PostgreSQL connection check failed.",
                    "details": [],
                },
                "meta": {"request_id": request_id},
            },
        )
    return ok_response(
        {"status": "healthy", "database": "connected", "version": "1.0.0"},
        request=request,
    )
