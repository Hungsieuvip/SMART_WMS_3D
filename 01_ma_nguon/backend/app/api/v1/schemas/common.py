"""Common Pydantic v2 response envelopes & pagination schemas."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any, Generic, TypeVar

from fastapi import Request
from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginationMeta(BaseModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int


class ResponseMeta(BaseModel):
    request_id: str = "req_unknown"
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat().replace("+00:00", "Z"))
    pagination: PaginationMeta | None = None


class ApiResponse(BaseModel, Generic[T]):
    success: bool = True
    data: T
    meta: ResponseMeta = Field(default_factory=ResponseMeta)


def ok_response(
    data: Any,
    request: Request | None = None,
    *,
    page: int | None = None,
    page_size: int | None = None,
    total_items: int | None = None,
) -> dict[str, Any]:
    """Build standard JSON envelope matching API_SPECIFICATION.md Section 1.2."""
    req_id = getattr(request.state, "request_id", "req_local") if request else "req_local"
    meta: dict[str, Any] = {
        "request_id": req_id,
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
    if page is not None and page_size is not None and total_items is not None:
        meta["pagination"] = {
            "page": page,
            "page_size": page_size,
            "total_items": total_items,
            "total_pages": math.ceil(total_items / page_size) if page_size > 0 else 0,
        }
    return {"success": True, "data": data, "meta": meta}
