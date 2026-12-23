"""Development/Test-only email capture sink inspection endpoints (strictly disabled in production)."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.api.v1.schemas.common import ok_response
from app.core.config import get_settings
from app.domain.exceptions import NotFoundException
from app.infrastructure.email import dev_email_sink

router = APIRouter(prefix="/dev", tags=["Dev Email Sink"])


def _ensure_dev_sink_enabled() -> None:
    settings = get_settings()
    if settings.is_production or not settings.effective_dev_email_sink:
        raise NotFoundException("Endpoint không khả dụng.")


@router.get("/emails")
async def list_dev_emails(
    request: Request,
    recipient: str | None = Query(None),
) -> dict[str, object]:
    _ensure_dev_sink_enabled()
    items = dev_email_sink.list_emails(recipient=recipient)
    return ok_response(items, request=request)


@router.delete("/emails")
async def clear_dev_emails(request: Request) -> dict[str, object]:
    _ensure_dev_sink_enabled()
    cleared = dev_email_sink.clear()
    return ok_response({"cleared": cleared}, request=request)
