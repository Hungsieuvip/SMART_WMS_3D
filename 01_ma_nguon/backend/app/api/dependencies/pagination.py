"""Reusable pagination, LIKE escaping, and allow-listed sorting helpers (M1 API Platform Standard)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import Query

from app.domain.exceptions import UnprocessableEntityException


def escape_like(value: str) -> str:
    """Escape SQL LIKE wildcards (%, _, \\) before wrapping in %...%."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def apply_sorting(
    stmt: Any,
    sort_map: Mapping[str, Any],
    *,
    sort_by: str | None,
    sort_dir: str = "desc",
    default_order: Any,
) -> Any:
    """Apply allow-listed sorting or raise 422 INVALID_SORT_FIELD."""
    if not sort_by:
        return stmt.order_by(default_order)
    col = sort_map.get(sort_by)
    if col is None:
        allowed = ", ".join(sorted(sort_map.keys()))
        raise UnprocessableEntityException(
            f"Trường sắp xếp '{sort_by}' không hợp lệ (hỗ trợ: {allowed}).",
            code="INVALID_SORT_FIELD",
            details=[{"field": "sort_by", "issue": f"Must be one of: {allowed}"}],
        )
    return stmt.order_by(col.asc() if sort_dir == "asc" else col.desc())


class PaginationParams:
    """Standard pagination, search, and sorting query parameters."""

    def __init__(
        self,
        page: int = Query(1, ge=1, description="Số trang (bắt đầu từ 1)"),
        page_size: int = Query(20, ge=1, le=100, description="Số bản ghi mỗi trang (tối đa 100)"),
        search: str | None = Query(None, description="Từ khóa tìm kiếm"),
        sort_by: str | None = Query(None, description="Trường sắp xếp"),
        sort_dir: str = Query("desc", pattern="^(asc|desc)$", description="Chiều sắp xếp"),
    ) -> None:
        self.page = page
        self.page_size = page_size
        self.offset = (page - 1) * page_size
        self.search = search.strip() if search and search.strip() else None
        self.sort_by = sort_by.strip() if sort_by and sort_by.strip() else None
        self.sort_dir = sort_dir
