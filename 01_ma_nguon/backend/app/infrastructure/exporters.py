"""Excel (.xlsx) & PDF (.pdf) report exporters (MOD-15, NFR-SEC, BR-23)."""

from __future__ import annotations

import io
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import qrcode
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_FORMULA_PREFIXES = ("=", "+", "-", "@")
_CONTROL_PREFIXES = ("\t", "\r", "\n")
_SAFE_NEGATIVE_NUM = re.compile(r"^-\d+(?:\.\d+)?$")

_FONT_CANDIDATES: list[tuple[Path, Path]] = [
    (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ),
    (
        Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
        Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
    ),
    (
        Path("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf"),
        Path("/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf"),
    ),
    (
        Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    ),
]

_PDF_FONTS_REGISTERED: tuple[str, str, bool] | None = None


def _ensure_pdf_fonts() -> tuple[str, str, bool]:
    """Register Unicode TTF fonts (DejaVuSans) once for full Vietnamese PDF rendering."""
    global _PDF_FONTS_REGISTERED
    if _PDF_FONTS_REGISTERED is not None:
        return _PDF_FONTS_REGISTERED

    for regular_path, bold_path in _FONT_CANDIDATES:
        if regular_path.is_file():
            pdfmetrics.registerFont(TTFont("DejaVuSans", str(regular_path)))
            bold_name = "DejaVuSans"
            if bold_path.is_file():
                pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", str(bold_path)))
                bold_name = "DejaVuSans-Bold"
            _PDF_FONTS_REGISTERED = ("DejaVuSans", bold_name, True)
            return _PDF_FONTS_REGISTERED

    _PDF_FONTS_REGISTERED = ("Helvetica", "Helvetica-Bold", False)
    return _PDF_FONTS_REGISTERED


def _safe_excel_cell(value: Any) -> Any:
    """Prevent CSV/Excel Formula Injection (OWASP), including leading whitespace/control bypasses."""
    if not isinstance(value, str) or not value:
        return value
    if value[0] in _CONTROL_PREFIXES:
        return f"'{value}"
    stripped = value.lstrip(" \t\r\n")
    if stripped and stripped[0] in _FORMULA_PREFIXES:
        if _SAFE_NEGATIVE_NUM.match(value):
            return value
        return f"'{value}"
    return value


def export_rows_to_xlsx(title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    """Generate a formatted .xlsx workbook in memory."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = title[:31]
    ws.append([_safe_excel_cell(h) for h in headers])
    for row in rows:
        ws.append([_safe_excel_cell(v) for v in row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _fit_text(c: canvas.Canvas, text: str, font_name: str, font_size: float, max_width: float) -> str:
    """Truncate cell text cleanly with ellipsis so it never bleeds into adjacent columns."""
    if c.stringWidth(text, font_name, font_size) <= max_width:
        return text
    ellipsis = "…"
    ell_w = c.stringWidth(ellipsis, font_name, font_size)
    target = max(0.0, max_width - ell_w)
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if c.stringWidth(text[:mid], font_name, font_size) <= target:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + ellipsis if lo > 0 else ""


def export_rows_to_pdf(title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    """Generate a multi-page UTF-8 ReportLab PDF document with repeated headers and no row cap."""
    regular_font, bold_font, unicode_ok = _ensure_pdf_fonts()

    def _norm(val: Any) -> str:
        s = "" if val is None else str(val).replace("\r", " ").replace("\n", " ")
        if unicode_ok:
            return s
        return s.encode("latin-1", "replace").decode("latin-1")

    buf = io.BytesIO()
    page_size = landscape(A4) if len(headers) >= 6 else A4
    c = canvas.Canvas(buf, pagesize=page_size)
    width, height = page_size
    margin_x = 36.0
    usable_w = width - 2 * margin_x
    col_count = max(1, len(headers))
    col_w = usable_w / col_count
    row_h = 16.0
    header_h = 20.0

    def _draw_page_chrome(page_num: int) -> float:
        y = height - 40.0
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(bold_font, 13)
        c.drawString(margin_x, y, _fit_text(c, _norm(title), bold_font, 13, usable_w))
        y -= 18.0

        # Header band
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.rect(margin_x, y - header_h + 4, usable_w, header_h, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(bold_font, 8.5)
        for idx, h in enumerate(headers):
            cell_x = margin_x + idx * col_w + 4
            c.drawString(cell_x, y - 10, _fit_text(c, _norm(h), bold_font, 8.5, col_w - 8))
        y -= header_h + 2

        # Footer page number
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont(regular_font, 8)
        c.drawRightString(width - margin_x, 22.0, _norm(f"Trang {page_num} • Tổng {len(rows)} dòng"))
        return y

    page_num = 1
    y = _draw_page_chrome(page_num)
    c.setFont(regular_font, 8)

    for row_idx, row in enumerate(rows):
        if y < 44.0:
            c.showPage()
            page_num += 1
            y = _draw_page_chrome(page_num)
            c.setFont(regular_font, 8)

        if row_idx % 2 == 1:
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.rect(margin_x, y - row_h + 4, usable_w, row_h, fill=1, stroke=0)

        c.setFillColor(colors.HexColor("#1E293B"))
        for col_idx in range(col_count):
            val = row[col_idx] if col_idx < len(row) else ""
            cell_x = margin_x + col_idx * col_w + 4
            c.drawString(cell_x, y - 8, _fit_text(c, _norm(val), regular_font, 8, col_w - 8))
        y -= row_h

    c.save()
    return buf.getvalue()


class ReportExportStrategy(ABC):
    """Abstract GoF Strategy for exporting tabular reports into binary formats (OCP)."""

    @property
    @abstractmethod
    def format_code(self) -> str:
        """Query format code (e.g. 'xlsx', 'pdf')."""

    @property
    @abstractmethod
    def media_type(self) -> str:
        """HTTP Content-Type MIME string."""

    @property
    @abstractmethod
    def file_extension(self) -> str:
        """File extension without leading dot."""

    @abstractmethod
    def export(self, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
        """Render tabular rows to binary document bytes."""


class ExcelExportStrategy(ReportExportStrategy):
    """Concrete Strategy rendering OWASP-sanitized .xlsx workbooks via openpyxl."""

    @property
    def format_code(self) -> str:
        return "xlsx"

    @property
    def media_type(self) -> str:
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    @property
    def file_extension(self) -> str:
        return "xlsx"

    def export(self, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
        return export_rows_to_xlsx(title, headers, rows)


class PdfExportStrategy(ReportExportStrategy):
    """Concrete Strategy rendering multi-page UTF-8 DejaVuSans .pdf reports via ReportLab."""

    @property
    def format_code(self) -> str:
        return "pdf"

    @property
    def media_type(self) -> str:
        return "application/pdf"

    @property
    def file_extension(self) -> str:
        return "pdf"

    def export(self, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
        return export_rows_to_pdf(title, headers, rows)


class ReportExportRegistry:
    """Open/Closed registry mapping format codes to polymorphic ReportExportStrategy instances."""

    def __init__(self, strategies: list[ReportExportStrategy] | None = None) -> None:
        self._strategies: dict[str, ReportExportStrategy] = {}
        for strat in strategies or []:
            self.register(strat)

    def register(self, strategy: ReportExportStrategy) -> None:
        self._strategies[strategy.format_code.lower()] = strategy

    def get(self, fmt: str) -> ReportExportStrategy | None:
        return self._strategies.get(fmt.lower())

    @property
    def supported_formats(self) -> tuple[str, ...]:
        return tuple(sorted(self._strategies))


DEFAULT_EXPORT_REGISTRY = ReportExportRegistry(
    [ExcelExportStrategy(), PdfExportStrategy()]
)


def _qr_image_reader(payload: str) -> ImageReader:
    img = qrcode.make(payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def export_bin_labels_pdf(warehouse_code: str, bins: list[dict[str, Any]]) -> bytes:
    """Generate an A4 printable 3x5 sheet of Location QR labels for WarehouseBins (M1 ENH-B.1)."""
    regular_font, bold_font, unicode_ok = _ensure_pdf_fonts()

    def _norm(val: Any) -> str:
        s = "" if val is None else str(val)
        return s if unicode_ok else s.encode("latin-1", "replace").decode("latin-1")

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    margin_x, margin_y = 28.0, 32.0
    cols, rows_per_page = 3, 5
    gap_x, gap_y = 10.0, 10.0
    card_w = (width - 2 * margin_x - (cols - 1) * gap_x) / cols
    card_h = (height - 2 * margin_y - 24.0 - (rows_per_page - 1) * gap_y) / rows_per_page
    per_page = cols * rows_per_page

    def _draw_header(page_num: int) -> None:
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(bold_font, 11)
        c.drawString(margin_x, height - 26.0, _norm(f"Tem vị trí QR — Kho {warehouse_code} ({len(bins)} Bin)"))
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont(regular_font, 8)
        c.drawRightString(width - margin_x, height - 26.0, _norm(f"Trang {page_num}"))

    if not bins:
        _draw_header(1)
        c.setFont(regular_font, 10)
        c.drawString(margin_x, height - 60.0, _norm("Không có Bin nào phù hợp bộ lọc."))
        c.save()
        return buf.getvalue()

    for idx, b in enumerate(bins):
        page_idx = idx // per_page
        slot = idx % per_page
        if slot == 0:
            if page_idx > 0:
                c.showPage()
            _draw_header(page_idx + 1)

        col = slot % cols
        row = slot // cols
        x = margin_x + col * (card_w + gap_x)
        y_top = height - margin_y - 16.0 - row * (card_h + gap_y)
        y = y_top - card_h

        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setFillColor(colors.white)
        c.roundRect(x, y, card_w, card_h, 6, stroke=1, fill=1)

        qr_size = min(card_h - 16.0, 74.0)
        qr_reader = _qr_image_reader(str(b["location_qr_token"]))
        c.drawImage(qr_reader, x + 8.0, y + (card_h - qr_size) / 2.0, width=qr_size, height=qr_size)

        tx = x + qr_size + 14.0
        tw = card_w - qr_size - 20.0
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(bold_font, 9)
        c.drawString(tx, y_top - 22.0, _fit_text(c, _norm(b["code"]), bold_font, 9, tw))

        c.setFillColor(colors.HexColor("#334155"))
        c.setFont(regular_font, 7.5)
        loc_meta = f"{b.get('zone_code') or ''} / {b.get('rack_code') or ''}".strip(" /")
        if loc_meta:
            c.drawString(tx, y_top - 36.0, _fit_text(c, _norm(loc_meta), regular_font, 7.5, tw))
        c.drawString(tx, y_top - 49.0, _fit_text(c, _norm(f"Loại: {b.get('bin_type', 'STANDARD')}"), regular_font, 7.5, tw))
        if b.get("barcode"):
            c.setFillColor(colors.HexColor("#475569"))
            c.setFont(regular_font, 6.8)
            c.drawString(tx, y + 12.0, _fit_text(c, _norm(b["barcode"]), regular_font, 6.8, tw))

    c.save()
    return buf.getvalue()


def export_batch_label_pdf(batch_info: dict[str, Any]) -> bytes:
    """Generate a printable Batch QR Label PDF (A6 card layout on A4) with UTF-8 details."""
    regular_font, bold_font, unicode_ok = _ensure_pdf_fonts()

    def _norm(val: Any) -> str:
        s = "" if val is None else str(val)
        return s if unicode_ok else s.encode("latin-1", "replace").decode("latin-1")

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _w, height = A4
    x, y, card_w, card_h = 48.0, height - 270.0, 498.0, 220.0

    c.setStrokeColor(colors.HexColor("#0F172A"))
    c.setLineWidth(1.2)
    c.roundRect(x, y, card_w, card_h, 10, stroke=1, fill=0)

    # Top brand header
    c.setFillColor(colors.HexColor("#0F172A"))
    c.roundRect(x, y + card_h - 36.0, card_w, 36.0, 8, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont(bold_font, 12)
    c.drawString(x + 16.0, y + card_h - 23.0, _norm("SMARTWMS 3D — TEM TRUY XUẤT LÔ HÀNG (BATCH QR)"))

    # QR code
    qr_size = 148.0
    qr_reader = _qr_image_reader(str(batch_info["qr_token"]))
    c.drawImage(qr_reader, x + 16.0, y + 18.0, width=qr_size, height=qr_size)

    # Metadata block
    tx = x + qr_size + 30.0
    tw = card_w - qr_size - 46.0
    cy = y + card_h - 58.0
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(bold_font, 13)
    c.drawString(tx, cy, _fit_text(c, _norm(batch_info["batch_code"]), bold_font, 13, tw))
    cy -= 22.0

    fields = [
        ("SKU", batch_info.get("sku", "")),
        ("Sản phẩm", batch_info.get("product_name", "")),
        ("Nhà cung cấp", batch_info.get("supplier_name", "")),
        ("Lưu trữ / Trạng thái", f"{batch_info.get('storage_type', '')} • {batch_info.get('status', '')}"),
        ("NSX / HSD", f"{batch_info.get('manufactured_date') or '—'} / {batch_info.get('expiry_date') or 'Không HSD'}"),
        ("Mã QR", batch_info.get("qr_token", "")),
    ]
    for label, val in fields:
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont(bold_font, 8.5)
        c.drawString(tx, cy, _norm(f"{label}:"))
        c.setFillColor(colors.HexColor("#1E293B"))
        c.setFont(regular_font, 8.5)
        c.drawString(tx + 96.0, cy, _fit_text(c, _norm(val), regular_font, 8.5, tw - 96.0))
        cy -= 19.0

    c.save()
    return buf.getvalue()
