# Ported from the PPKG NAV application.
"""Structural inspection of an uploaded Excel workbook.

Mirrors the approach used in `local_analysis/scripts/inspect_workbook.py`
during Phase 1B: Excel's own reported dimensions are frequently formatting
bloat (cells formatted far beyond where data actually ends), so this scans
for the real last non-empty row/column instead of trusting `ws.dimensions`.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import openpyxl
from openpyxl.worksheet.worksheet import Worksheet

BLOAT_ROW_THRESHOLD = 200
HEADER_SCAN_ROWS = 15


@dataclass
class SheetStructure:
    sheet_name: str
    declared_last_row: int
    declared_last_col: int
    real_last_row: int
    real_last_col: int
    formatting_bloat: bool
    header_row: int | None
    headers: list[str] = field(default_factory=list)


@dataclass
class WorkbookInspection:
    sheet_names: list[str]
    sheets: list[SheetStructure]
    warnings: list[str] = field(default_factory=list)


def _real_extent(ws: Worksheet) -> tuple[int, int]:
    """Scan for the true last non-empty row/column, ignoring formatting-only cells."""
    real_last_row = 0
    real_last_col = 0
    for row in ws.iter_rows():
        for cell in row:
            if cell.value is not None:
                if cell.row > real_last_row:
                    real_last_row = cell.row
                if cell.column > real_last_col:
                    real_last_col = cell.column
    return real_last_row, real_last_col


def _find_header_row(ws: Worksheet, real_last_row: int, real_last_col: int) -> int | None:
    """Heuristic: the first row, within the first HEADER_SCAN_ROWS, where most
    non-empty cells are text (not numbers/dates) — distinguishes a header row
    from a title block above it or a data row below it."""
    scan_limit = min(real_last_row, HEADER_SCAN_ROWS) if real_last_row else 0
    best_row = None
    best_text_count = 0
    for row_idx in range(1, scan_limit + 1):
        text_count = 0
        non_empty = 0
        for col_idx in range(1, min(real_last_col, 60) + 1):
            value = ws.cell(row=row_idx, column=col_idx).value
            if value is None:
                continue
            non_empty += 1
            if isinstance(value, str) and value.strip():
                text_count += 1
        if non_empty >= 3 and text_count == non_empty and text_count > best_text_count:
            best_row = row_idx
            best_text_count = text_count
    return best_row


def _extract_headers(ws: Worksheet, header_row: int, real_last_col: int) -> list[str]:
    headers = []
    for col_idx in range(1, real_last_col + 1):
        value = ws.cell(row=header_row, column=col_idx).value
        headers.append(str(value) if value is not None else "")
    return headers


def inspect_workbook(content: bytes) -> WorkbookInspection:
    warnings: list[str] = []
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=False)
    sheets: list[SheetStructure] = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        declared_last_row = ws.max_row or 0
        declared_last_col = ws.max_column or 0
        real_last_row, real_last_col = _real_extent(ws)
        bloat = (declared_last_row - real_last_row) > BLOAT_ROW_THRESHOLD if real_last_row else False
        header_row = _find_header_row(ws, real_last_row, real_last_col) if real_last_row else None
        headers = _extract_headers(ws, header_row, real_last_col) if header_row else []

        if real_last_row == 0:
            warnings.append(f"Sheet '{sheet_name}' appears to be empty.")
        elif header_row is None:
            warnings.append(
                f"Sheet '{sheet_name}' has {real_last_row} data row(s) but no header row "
                "could be identified in the first "
                f"{min(real_last_row, HEADER_SCAN_ROWS)} rows."
            )

        sheets.append(
            SheetStructure(
                sheet_name=sheet_name,
                declared_last_row=declared_last_row,
                declared_last_col=declared_last_col,
                real_last_row=real_last_row,
                real_last_col=real_last_col,
                formatting_bloat=bloat,
                header_row=header_row,
                headers=headers,
            )
        )

    return WorkbookInspection(sheet_names=wb.sheetnames, sheets=sheets, warnings=warnings)


def read_cell_value(content: bytes, sheet_name: str, cell_reference: str) -> object:
    """Read a single cell's cached value (data_only=True) from a workbook."""
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=False)
    if sheet_name not in wb.sheetnames:
        raise KeyError(f"Sheet '{sheet_name}' not found")
    ws = wb[sheet_name]
    return ws[cell_reference].value


def find_duplicate_key_values(
    content: bytes, sheet_name: str, header_row: int, key_column_header: str
) -> list[object]:
    """Returns the list of values in `key_column_header`'s column that occur
    more than once below the header row (e.g. duplicate account numbers or
    ISINs). Blank values are ignored."""
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=False)
    ws = wb[sheet_name]
    key_col = None
    for col_idx in range(1, (ws.max_column or 0) + 1):
        if str(ws.cell(row=header_row, column=col_idx).value or "").strip() == key_column_header:
            key_col = col_idx
            break
    if key_col is None:
        return []
    seen: dict[object, int] = {}
    for row_idx in range(header_row + 1, (ws.max_row or 0) + 1):
        value = ws.cell(row=row_idx, column=key_col).value
        if value is None or str(value).strip() == "":
            continue
        seen[value] = seen.get(value, 0) + 1
    return [value for value, count in seen.items() if count > 1]
