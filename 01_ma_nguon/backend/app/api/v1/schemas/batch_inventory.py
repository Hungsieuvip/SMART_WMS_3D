"""Pydantic v2 schemas for Batch, Traceability, Recall & Inventory Management."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class BatchCreateRequest(BaseModel):
    batch_code: str = Field(..., min_length=3, max_length=64)
    product_id: uuid.UUID
    supplier_id: uuid.UUID
    supplier_lot_code: str | None = Field(default=None, max_length=64)
    manufactured_date: date | None = None
    expiry_date: date | None = None
    unit_cost: Decimal = Field(default=Decimal("0.00"), ge=0)
    initial_qty: Decimal = Field(..., gt=0)
    notes: str | None = None

    @model_validator(mode="after")
    def validate_dates(self) -> BatchCreateRequest:
        if (
            self.manufactured_date is not None
            and self.expiry_date is not None
            and self.expiry_date <= self.manufactured_date
        ):
            raise ValueError("expiry_date phải lớn hơn manufactured_date (BR-21).")
        return self


class RecallInitiateRequest(BaseModel):
    batch_id: uuid.UUID
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "CRITICAL"
    reason: str = Field(..., min_length=10)


class AdjustmentCreateRequest(BaseModel):
    bin_id: uuid.UUID
    batch_id: uuid.UUID
    adjustment_type: Literal["CYCLE_COUNT", "DAMAGE", "LOSS", "CORRECTION"] = "CYCLE_COUNT"
    counted_qty: Decimal = Field(..., ge=0)
    reason: str = Field(..., min_length=5)


class AdjustmentRejectRequest(BaseModel):
    reason: str = Field(..., min_length=5)
