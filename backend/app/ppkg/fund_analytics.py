# Ported from the PPKG NAV application.
"""Fund-level financial analytics for a NAV task: aggregates verified mapped
values and the real figures already present in the uploaded Pre-fee NAV and
DPR Holdings reports. Nothing here recomputes NAV, performance fee or any
PPKG formula — every number is either a verified mapped value (already
extracted during processing, cited back to its TB cell), a straight sum of a
real column in the Pre-fee NAV report, or a labelled section/summary total
read directly off the DPR Holdings export (e.g. the "Equity" section's own
"Total" row, or the "Investment Summary" block's "Realized Gain/(Loss) on
Investments" row). A field with no verified source is reported as
unavailable rather than guessed at or shown as zero.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ppkg.models import DocumentCategory, NavDocument, NavDocumentVersion, NavTask
from app.ppkg.pre_fee_nav import select_latest
from app.ppkg.models import (
    ExceptionStatus,
    MappedValueStatus,
    NavMappedValue,
    NavValidationException,
)
from app.ppkg.storage import nav_document_storage

# Column headers as they appear in PPKG's own Pre-fee NAV export (per Phase 1B
# report 02_sheet_by_sheet_analysis.md, "Nov26 Pre fee NAV" sheet description).
# Matched case-insensitively, substring, against whatever header text a given
# upload actually has — a header that doesn't match is reported missing, not
# guessed at.
PRE_FEE_NAV_COLUMNS: dict[str, list[str]] = {
    "total_aum_gav": ["AUM / GAV", "AUM/GAV", "AUM"],
    "total_net_asset_value": ["Net Asset Value"],
    "total_performance_fee": ["Performance Fee"],
    "total_management_fee": ["Management Fee"],
    "total_tax_amount": ["Tax Amount"],
    "total_post_tax_nav": ["Post Tax NAV"],
}

HEADER_SCAN_ROWS = 15

# PPKG's DPR Holdings export lists holdings grouped by asset-class section
# (Equity, Mutual Fund, Bank Balance, Accruals), each closed by its own
# labelled "Total" row, followed by a "Grand Total" row and an "Investment
# Summary" block with its own labelled single-value rows. Every figure here
# is read directly off one of those labelled rows — nothing is computed from
# individual holdings. A column header spans two merged cells in this export
# (e.g. "Total Cost" / "Market Value"); the numeric value sits one column to
# the right of where the header text itself is found.
DPR_ASSET_CLASS_SECTIONS = ["Equity", "Mutual Fund", "Bank Balance", "Accruals"]
DPR_SUMMARY_ROW_LABELS: dict[str, str] = {
    "cost_of_current_portfolio": "Cost of Current Portfolio",
    "realized_gain_loss_on_investments": "Realized Gain/(Loss) on Investments",
    "account_related_income_expenses": "Account Related Income/(Expenses)",
    "mtm_on_derivative_trades": "MTM on Derivative Trades",
    "total_cost_of_investment": "Total Cost of Investment",
    "current_value_of_investment": "Current Value of Investment",
}


@dataclass
class DprSectionTotal:
    section: str
    total_cost: float | None
    market_value: float | None
    unrealised_gain: float | None


@dataclass
class DprSummaryValue:
    field_key: str
    label: str
    value: float | None


@dataclass
class DprHoldingsResult:
    found: bool
    section_totals: list[DprSectionTotal] = field(default_factory=list)
    grand_total: DprSectionTotal | None = None
    summary_values: list[DprSummaryValue] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class AggregatedColumn:
    field_key: str
    label: str
    matched_header: str | None
    total: float | None
    row_count: int


@dataclass
class VerifiedField:
    field_key: str
    label: str
    value: float | None
    status: str
    sheet_name: str | None
    cell_reference: str | None


@dataclass
class FundOverviewResult:
    pre_fee_nav_document_found: bool
    pre_fee_nav_columns: list[AggregatedColumn] = field(default_factory=list)
    verified_fields: list[VerifiedField] = field(default_factory=list)
    total_income: float | None = None
    total_unrealised_gain: float | None = None
    total_expenses: float | None = None
    performance_fee_tb_sourced: float | None = None
    performance_fee_prefee_nav_sourced: float | None = None
    performance_fee_mismatch: bool = False
    open_exception_count: int = 0
    dpr_holdings_document_found: bool = False
    portfolio_allocation: list[DprSectionTotal] = field(default_factory=list)
    total_investments: float | None = None
    total_liabilities: float | None = None
    realised_gain_loss: float | None = None
    warnings: list[str] = field(default_factory=list)


def _latest_version(document: NavDocument) -> NavDocumentVersion | None:
    if not document.versions:
        return None
    return max(document.versions, key=lambda v: v.version_number)


def _find_header_row_and_cols(ws) -> tuple[int | None, dict[int, str]]:
    """Reuse the same heuristic as excel_inspection: the first mostly-text row
    within the first HEADER_SCAN_ROWS is the header row."""
    max_row = ws.max_row or 0
    max_col = ws.max_column or 0
    best_row = None
    best_text_count = 0
    for row_idx in range(1, min(max_row, HEADER_SCAN_ROWS) + 1):
        text_count = 0
        non_empty = 0
        for col_idx in range(1, max_col + 1):
            value = ws.cell(row=row_idx, column=col_idx).value
            if value is None:
                continue
            non_empty += 1
            if isinstance(value, str) and value.strip():
                text_count += 1
        if non_empty >= 3 and text_count == non_empty and text_count > best_text_count:
            best_row = row_idx
            best_text_count = text_count
    if best_row is None:
        return None, {}
    headers = {}
    for col_idx in range(1, max_col + 1):
        value = ws.cell(row=best_row, column=col_idx).value
        if isinstance(value, str) and value.strip():
            headers[col_idx] = value.strip()
    return best_row, headers


def _aggregate_pre_fee_nav(content: bytes, period) -> list[AggregatedColumn]:
    """Totals of the latest record per investor and series; earlier days are never added."""
    selection = select_latest(content, period.period_start_date, period.period_end_date)
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    ws = wb[wb.sheetnames[0]]
    header_row, headers = _find_header_row_and_cols(ws)
    results: list[AggregatedColumn] = []

    if header_row is None:
        for field_key, candidates in PRE_FEE_NAV_COLUMNS.items():
            results.append(
                AggregatedColumn(
                    field_key=field_key,
                    label=candidates[0],
                    matched_header=None,
                    total=None,
                    row_count=0,
                )
            )
        return results

    for field_key, candidates in PRE_FEE_NAV_COLUMNS.items():
        matched_col = None
        matched_header = None
        for col_idx, header_text in headers.items():
            if any(c.lower() in header_text.lower() for c in candidates):
                matched_col = col_idx
                matched_header = header_text
                break
        if matched_col is None:
            results.append(
                AggregatedColumn(
                    field_key=field_key,
                    label=candidates[0],
                    matched_header=None,
                    total=None,
                    row_count=0,
                )
            )
            continue

        total = 0.0
        row_count = 0
        for line in selection.lines:
            value = line.values.get(" ".join(matched_header.split()))
            if isinstance(value, (int, float)):
                total += float(value)
                row_count += 1
        results.append(
            AggregatedColumn(
                field_key=field_key,
                label=candidates[0],
                matched_header=matched_header,
                total=total if row_count > 0 else None,
                row_count=row_count,
            )
        )
    return results


def _header_value_column(headers: dict[int, str], *candidates: str) -> int | None:
    """The DPR export merges each numeric header across two columns; the
    figure itself is one column to the right of the header text."""
    for col_idx, header_text in headers.items():
        if any(c.lower() in header_text.lower() for c in candidates):
            return col_idx + 1
    return None


def _parse_dpr_holdings(content: bytes) -> DprHoldingsResult:
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    ws = wb[wb.sheetnames[0]]
    result = DprHoldingsResult(found=True)

    header_row, headers = _find_header_row_and_cols(ws)
    if header_row is None:
        result.found = False
        result.warnings.append("Could not locate the holdings header row in the DPR export.")
        return result

    cost_col = _header_value_column(headers, "Total Cost")
    market_value_col = _header_value_column(headers, "Market Value")
    gain_col = _header_value_column(headers, "Unrealized Gain", "Unrealised Gain")

    def numeric_at(row_idx: int, col_idx: int | None) -> float | None:
        if col_idx is None:
            return None
        value = ws.cell(row=row_idx, column=col_idx).value
        return float(value) if isinstance(value, (int, float)) else None

    def last_numeric_in_row(row_idx: int, max_col: int) -> float | None:
        for c in range(max_col, 1, -1):
            value = ws.cell(row=row_idx, column=c).value
            if isinstance(value, (int, float)):
                return float(value)
        return None

    max_col = ws.max_column or 1
    current_section: str | None = None
    in_summary_section = False

    section_by_lower = {s.lower(): s for s in DPR_ASSET_CLASS_SECTIONS}
    summary_label_by_lower = {lbl.lower(): (key, lbl) for key, lbl in DPR_SUMMARY_ROW_LABELS.items()}

    for row_idx in range(header_row + 1, (ws.max_row or header_row) + 1):
        label = ws.cell(row=row_idx, column=1).value
        if not isinstance(label, str) or not label.strip():
            continue
        label = label.strip()
        label_lower = label.lower()

        if label_lower == "investment summary":
            in_summary_section = True
            current_section = None
            continue

        if in_summary_section:
            match = summary_label_by_lower.get(label_lower)
            if match is not None:
                field_key, summary_label = match
                result.summary_values.append(
                    DprSummaryValue(
                        field_key=field_key,
                        label=summary_label,
                        value=last_numeric_in_row(row_idx, max_col),
                    )
                )
            continue

        if label_lower in section_by_lower:
            current_section = section_by_lower[label_lower]
            continue

        if label_lower == "grand total":
            result.grand_total = DprSectionTotal(
                section="Grand Total",
                total_cost=numeric_at(row_idx, cost_col),
                market_value=numeric_at(row_idx, market_value_col),
                unrealised_gain=numeric_at(row_idx, gain_col),
            )
            current_section = None
            continue

        if label_lower == "total" and current_section is not None:
            result.section_totals.append(
                DprSectionTotal(
                    section=current_section,
                    total_cost=numeric_at(row_idx, cost_col),
                    market_value=numeric_at(row_idx, market_value_col),
                    unrealised_gain=numeric_at(row_idx, gain_col),
                )
            )
            current_section = None
            continue

    if not result.section_totals and result.grand_total is None:
        result.warnings.append(
            "Recognised the DPR export's layout but found none of the expected section totals."
        )
    return result


def compute_fund_overview(db: Session, nav_task_id) -> FundOverviewResult:
    result = FundOverviewResult(pre_fee_nav_document_found=False)

    pre_fee_doc = db.execute(
        select(NavDocument).where(
            NavDocument.nav_task_id == nav_task_id,
            NavDocument.category == DocumentCategory.PRE_FEE_NAV,
        )
    ).scalar_one_or_none()

    if pre_fee_doc is not None:
        version = _latest_version(pre_fee_doc)
        if version is not None:
            try:
                content = nav_document_storage.read(version.storage_key)
                result.pre_fee_nav_document_found = True
                result.pre_fee_nav_columns = _aggregate_pre_fee_nav(content, db.get(NavTask, str(nav_task_id)).nav_period)
            except Exception:  # noqa: BLE001 - surfaced as a warning, not a 500
                result.warnings.append(
                    "Pre-fee NAV document could not be read for fund-level aggregation."
                )
        else:
            result.warnings.append("Pre-fee NAV document has no uploaded version yet.")
    else:
        result.warnings.append("No Pre-fee NAV document uploaded for this NAV task yet.")

    mapped_values = db.execute(
        select(NavMappedValue).where(NavMappedValue.nav_task_id == nav_task_id)
    ).scalars().all()
    by_key = {mv.field_key: mv for mv in mapped_values}

    def verified_numeric(key: str) -> float | None:
        mv = by_key.get(key)
        if mv is None or mv.status != MappedValueStatus.EXTRACTED or mv.raw_value is None:
            return None
        try:
            return float(mv.raw_value) * mv.sign
        except (TypeError, ValueError):
            return None

    for mv in mapped_values:
        value = verified_numeric(mv.field_key)
        result.verified_fields.append(
            VerifiedField(
                field_key=mv.field_key,
                label=mv.field_label,
                value=value,
                status=mv.status.value,
                sheet_name=mv.sheet_name,
                cell_reference=mv.cell_reference,
            )
        )

    income_keys = ["dividend", "capital_gains_equity_stcg", "capital_gains_equity_ltcg", "misc_income"]
    income_values = [verified_numeric(k) for k in income_keys]
    if all(v is not None for v in income_values):
        result.total_income = sum(income_values)  # type: ignore[arg-type]

    gain_keys = ["unrealised_gain_mf", "unrealised_gain_equity"]
    gain_values = [verified_numeric(k) for k in gain_keys]
    if all(v is not None for v in gain_values):
        result.total_unrealised_gain = sum(gain_values)  # type: ignore[arg-type]

    expense_keys = ["other_expenses", "custodian", "auditor_and_others", "trustee", "broker"]
    expense_values = [verified_numeric(k) for k in expense_keys]
    if all(v is not None for v in expense_values):
        result.total_expenses = sum(expense_values)  # type: ignore[arg-type]

    result.performance_fee_tb_sourced = verified_numeric("performance_fees")
    for col in result.pre_fee_nav_columns:
        if col.field_key == "total_performance_fee":
            result.performance_fee_prefee_nav_sourced = col.total

    if (
        result.performance_fee_tb_sourced is not None
        and result.performance_fee_prefee_nav_sourced is not None
    ):
        diff = abs(result.performance_fee_tb_sourced - result.performance_fee_prefee_nav_sourced)
        base = max(abs(result.performance_fee_tb_sourced), 1.0)
        result.performance_fee_mismatch = (diff / base) > 0.01

    result.open_exception_count = len(
        db.execute(
            select(NavValidationException.id).where(
                NavValidationException.nav_task_id == nav_task_id,
                NavValidationException.status == ExceptionStatus.OPEN,
            )
        ).all()
    )

    dpr_doc = db.execute(
        select(NavDocument).where(
            NavDocument.nav_task_id == nav_task_id,
            NavDocument.category == DocumentCategory.DPR_HOLDINGS,
        )
    ).scalar_one_or_none()

    if dpr_doc is not None:
        version = _latest_version(dpr_doc)
        if version is not None:
            try:
                dpr_content = nav_document_storage.read(version.storage_key)
                dpr = _parse_dpr_holdings(dpr_content)
                result.dpr_holdings_document_found = dpr.found
                result.warnings.extend(dpr.warnings)
                result.portfolio_allocation = [
                    s for s in dpr.section_totals if s.section != "Accruals"
                ]
                accruals = next((s for s in dpr.section_totals if s.section == "Accruals"), None)
                if accruals is not None:
                    result.total_liabilities = accruals.market_value
                # "Total Investments" means the asset-class sections only
                # (Equity + Mutual Fund + Bank Balance) - the export's own
                # Grand Total also folds in the Accruals section, which
                # would overstate this figure by the liabilities amount.
                if result.portfolio_allocation and all(
                    s.market_value is not None for s in result.portfolio_allocation
                ):
                    result.total_investments = sum(
                        s.market_value for s in result.portfolio_allocation  # type: ignore[misc]
                    )
                realised = next(
                    (
                        v.value
                        for v in dpr.summary_values
                        if v.field_key == "realized_gain_loss_on_investments"
                    ),
                    None,
                )
                result.realised_gain_loss = realised
            except Exception:  # noqa: BLE001 - surfaced as a warning, not a 500
                result.warnings.append("DPR Holdings document could not be read for portfolio analytics.")
        else:
            result.warnings.append("DPR Holdings document has no uploaded version yet.")
    else:
        result.warnings.append("No DPR Holdings document uploaded for this NAV task yet.")

    return result
