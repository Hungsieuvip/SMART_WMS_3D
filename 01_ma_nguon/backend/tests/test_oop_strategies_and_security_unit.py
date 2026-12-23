"""Pure non-DB Unit Tests for GoF Strategy/Registry (OCP), Password Policy & HMAC QR Tokens."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from app.domain.exceptions import BadRequestException
from app.domain.solvers.optimization_solvers import (
    DEFAULT_ALLOCATION_REGISTRY,
    AllocationCandidate,
    AllocationStrategy,
    AllocationStrategyRegistry,
    FefoAllocationStrategy,
    FifoAllocationStrategy,
    recommend_fifo_fefo_allocation,
)
from app.infrastructure.exporters import (
    DEFAULT_EXPORT_REGISTRY,
    ExcelExportStrategy,
    PdfExportStrategy,
    ReportExportRegistry,
    ReportExportStrategy,
)
from app.infrastructure.security.password_policy import validate_password_strength
from app.infrastructure.security.qr_tokens import (
    generate_batch_qr_token,
    generate_bin_qr_token,
    verify_batch_qr_token,
    verify_bin_qr_token,
)


def _sample_candidates() -> list[AllocationCandidate]:
    return [
        AllocationCandidate(
            bin_id="bin-1",
            bin_code="HCM-A01-L1-B01",
            batch_id="batch-late-recv-early-exp",
            batch_code="LOT-LATE-RECV",
            batch_status="RELEASED",
            expiry_date=date(2027, 2, 1),
            received_at=datetime(2026, 11, 20, tzinfo=UTC),
            qty_available=Decimal("40"),
        ),
        AllocationCandidate(
            bin_id="bin-2",
            bin_code="HCM-A01-L1-B02",
            batch_id="batch-early-recv-late-exp",
            batch_code="LOT-EARLY-RECV",
            batch_status="RELEASED",
            expiry_date=date(2027, 8, 15),
            received_at=datetime(2026, 10, 1, tzinfo=UTC),
            qty_available=Decimal("60"),
        ),
    ]


def test_allocation_strategy_registry_fefo_and_fifo_polymorphism() -> None:
    """Verify FEFO and FIFO strategies resolve polymorphically and preserve expected priority."""
    assert DEFAULT_ALLOCATION_REGISTRY.supported_codes == ("FEFO", "FIFO")
    assert isinstance(DEFAULT_ALLOCATION_REGISTRY.get("fefo"), FefoAllocationStrategy)
    assert isinstance(DEFAULT_ALLOCATION_REGISTRY.get("FIFO"), FifoAllocationStrategy)

    cands = _sample_candidates()
    fefo_res = recommend_fifo_fefo_allocation(
        requested_qty=Decimal("50"),
        strategy="FEFO",
        candidates=cands,
        as_of=date(2026, 12, 1),
    )
    assert [a["batch_code"] for a in fefo_res["allocations"]] == ["LOT-LATE-RECV", "LOT-EARLY-RECV"]
    assert fefo_res["allocations"][0]["recommended_qty"] == "40"
    assert fefo_res["allocations"][1]["recommended_qty"] == "10"

    fifo_res = recommend_fifo_fefo_allocation(
        requested_qty=Decimal("50"),
        strategy="FIFO",
        candidates=cands,
        as_of=date(2026, 12, 1),
    )
    assert [a["batch_code"] for a in fifo_res["allocations"]] == ["LOT-EARLY-RECV"]
    assert fifo_res["allocations"][0]["recommended_qty"] == "50"


def test_allocation_strategy_open_closed_custom_lifo_registration() -> None:
    """OCP proof: add a new LIFO strategy without modifying recommend_fifo_fefo_allocation or existing classes."""

    class LifoAllocationStrategy(AllocationStrategy):
        @property
        def code(self) -> str:
            return "LIFO"

        def sort_key(self, candidate: AllocationCandidate) -> tuple[Any, ...]:
            return (-candidate.received_at.timestamp(), candidate.bin_code)

    custom_registry = AllocationStrategyRegistry([FefoAllocationStrategy(), FifoAllocationStrategy()])
    custom_registry.register(LifoAllocationStrategy())

    res = recommend_fifo_fefo_allocation(
        requested_qty=Decimal("30"),
        strategy="LIFO",
        candidates=_sample_candidates(),
        as_of=date(2026, 12, 1),
        registry=custom_registry,
    )
    assert res["strategy"] == "LIFO"
    assert res["can_fulfill"] is True
    assert [a["batch_code"] for a in res["allocations"]] == ["LOT-LATE-RECV"]


def test_allocation_strategy_registry_rejects_unknown_strategy() -> None:
    """Unknown strategy code must raise ValueError cleanly."""
    with pytest.raises(ValueError, match="Unsupported allocation strategy"):
        recommend_fifo_fefo_allocation(
            requested_qty=Decimal("10"),
            strategy="RANDOM_INVALID",
            candidates=_sample_candidates(),
            as_of=date(2026, 12, 1),
        )


def test_report_export_strategy_registry_xlsx_and_pdf_polymorphism() -> None:
    """Verify ExcelExportStrategy & PdfExportStrategy produce valid binary magic headers."""
    assert DEFAULT_EXPORT_REGISTRY.supported_formats == ("pdf", "xlsx")

    xlsx_strat = DEFAULT_EXPORT_REGISTRY.get("xlsx")
    pdf_strat = DEFAULT_EXPORT_REGISTRY.get("pdf")
    assert isinstance(xlsx_strat, ExcelExportStrategy)
    assert isinstance(pdf_strat, PdfExportStrategy)

    xlsx_bytes = xlsx_strat.export("BC01_Test", ["SKU", "Qty"], [["SKU-001", "100"]])
    pdf_bytes = pdf_strat.export("Báo cáo Tồn kho", ["Mã SKU", "Số lượng"], [["SKU-001", "100"]])

    assert xlsx_bytes[:2] == b"PK"  # ZIP-based OOXML header
    assert pdf_bytes[:4] == b"%PDF"
    assert DEFAULT_EXPORT_REGISTRY.get("json") is None


def test_report_export_strategy_open_closed_custom_csv_registration() -> None:
    """OCP proof: register a new CsvExportStrategy dynamically without altering existing exporters."""

    class CsvExportStrategy(ReportExportStrategy):
        @property
        def format_code(self) -> str:
            return "csv"

        @property
        def media_type(self) -> str:
            return "text/csv; charset=utf-8"

        @property
        def file_extension(self) -> str:
            return "csv"

        def export(self, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(headers)
            writer.writerows(rows)
            return buf.getvalue().encode("utf-8")

    registry = ReportExportRegistry([ExcelExportStrategy(), PdfExportStrategy()])
    registry.register(CsvExportStrategy())

    strat = registry.get("CSV")
    assert strat is not None
    payload = strat.export("Test", ["Code", "Qty"], [["LOT-01", 50]])
    assert payload.decode("utf-8").splitlines() == ["Code,Qty", "LOT-01,50"]
    assert registry.supported_formats == ("csv", "pdf", "xlsx")


def test_password_policy_accepts_strong_and_rejects_weak_or_context_passwords() -> None:
    """Pure unit test for enterprise password complexity and username/email context checks."""
    validate_password_strength("StrongPass#2026", username="mgr_kho", email="manager@smartwms.vn")

    with pytest.raises(BadRequestException) as exc_short:
        validate_password_strength("Ab1!")
    assert exc_short.value.code == "WEAK_PASSWORD"

    with pytest.raises(BadRequestException) as exc_user:
        validate_password_strength("My_mgr_kho#2026", username="mgr_kho")
    assert exc_user.value.code == "WEAK_PASSWORD"

    with pytest.raises(BadRequestException) as exc_email:
        validate_password_strength("SuperManager#2026", email="manager@smartwms.vn")
    assert exc_email.value.code == "WEAK_PASSWORD"


def test_qr_tokens_batch_hmac_roundtrip_and_tamper_detection() -> None:
    """Verify BR-17 Batch QR HMAC-SHA256 generation, verification, and tamper rejection."""
    token = generate_batch_qr_token("LOT-202609-001", "SKU-PHM-001")
    assert token.startswith("QR-LOT-202609-001-")
    assert verify_batch_qr_token(token, "LOT-202609-001", "SKU-PHM-001") is True
    assert verify_batch_qr_token(token, "LOT-202609-001", "SKU-PHM-999") is False
    assert verify_batch_qr_token(token[:-1] + ("0" if token[-1] != "0" else "1"), "LOT-202609-001", "SKU-PHM-001") is False


def test_qr_tokens_bin_hmac_roundtrip_and_cross_warehouse_rejection() -> None:
    """Verify M1 Location Bin QR HMAC-SHA256 binds bin_code to its warehouse_code."""
    token = generate_bin_qr_token("WH-HCM-01", "HCM-A01-L1-B01")
    assert token.startswith("QR-BIN-HCM-A01-L1-B01-")
    assert verify_bin_qr_token(token, "WH-HCM-01", "HCM-A01-L1-B01") is True
    assert verify_bin_qr_token(token, "WH-HN-02", "HCM-A01-L1-B01") is False

