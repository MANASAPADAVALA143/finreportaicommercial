# Ported from the PPKG NAV application.
"""Verified TB/DPR -> November NAV field mapping for NINEBARK INDIA EQUITY FUND (AIF),
NAV period November 2026.

Every mapping below is transcribed, not invented: it is the exact cell-formula
lineage confirmed by reading `2026-27 9BARK AIF v2.xlsx` (the PPKG-approved
final reference) with openpyxl during Phase 1B, as documented in
`local_analysis/reports/03_data_lineage_and_mapping.md` section 2. The
`november26_row` field is that report's row-label reference, kept here so the
mapping can be audited against the source report by a human at any time.

This is the *complete* confirmed mapping set from that report — eleven fields.
It is NOT the full November26 NAV calculation (that sheet has 826 formulas,
including a tax-calculation block whose business rules have not been
confirmed by PPKG — see report 05, outstanding question 2). Do not add fields
here without a corresponding verified formula citation.

Trial Balance lines are read by account number: which accounts feed each field
is defined in `tb_account_master_9bark.json`, never by row position. DPR lines
still use `cells`. `sign` is applied after summing (the source formulas negate
accounts 300200, 300300 and 400853).

`sheet_role` is CURRENT_TRIAL_BALANCE or DPR_HOLDINGS — the DocumentCategory
of the uploaded document the cells are read from. The embedded workbook sheet
names (`Nov26 TB`, `Nov26 DPR`) do not apply to a standalone upload (e.g. the
real `TB V21.xlsx` client file uses sheet name `Sheet1`), so mapping is by
document category and cell reference, not by literal sheet name.
"""

from app.ppkg.models import DocumentCategory

NOVEMBER_2026_MAPPING = [
    {
        "field_key": "dividend",
        "field_label": "Dividend",
        "november26_row": "17",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": 1,
    },
    {
        "field_key": "capital_gains_equity_stcg",
        "field_label": "Capital Gains - Equity STCG",
        "november26_row": "18",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": -1,
    },
    {
        "field_key": "capital_gains_equity_ltcg",
        "field_label": "Capital Gains - Equity LTCG",
        "november26_row": "19",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": -1,
    },
    {
        "field_key": "unrealised_gain_mf",
        "field_label": "Unrealised gain on MF",
        "november26_row": "22",
        "sheet_role": DocumentCategory.DPR_HOLDINGS,
        "cells": ["W46"],
        "sign": 1,
        "source_note": "DPR row 46 — Total row, Mutual Fund section",
    },
    {
        "field_key": "unrealised_gain_equity",
        "field_label": "Unrealised gain on Equity",
        "november26_row": "23",
        "sheet_role": DocumentCategory.DPR_HOLDINGS,
        "cells": ["W43"],
        "sign": 1,
        "source_note": "DPR row 43 — Total row, Equity section",
    },
    {
        "field_key": "misc_income",
        "field_label": "Miscellaneous income (Interest from Income Tax Refund)",
        "november26_row": "25",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": 1,
    },
    {
        "field_key": "other_expenses",
        "field_label": "Other Expenses",
        "november26_row": "29",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": 1,
    },
    {
        "field_key": "custodian",
        "field_label": "Custodian",
        "november26_row": "30",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": 1,
    },
    {
        "field_key": "auditor_and_others",
        "field_label": "Auditor & Others",
        "november26_row": "31",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": -1,
    },
    {
        "field_key": "trustee",
        "field_label": "Trustee",
        "november26_row": "32",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": 1,
    },
    {
        "field_key": "broker",
        "field_label": "Broker",
        "november26_row": "33",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": 1,
    },
    {
        "field_key": "performance_fees",
        "field_label": "Performance fees",
        "november26_row": "40",
        "sheet_role": DocumentCategory.CURRENT_TRIAL_BALANCE,
        "sign": 1,
        # Documented historical discrepancy (Phase 1B decision log, 2026-12-21):
        # v2's embedded TB shows a different performance-fee figure from the
        # earlier standalone AIF workbook. This mapping reads whatever value
        # is in the *uploaded* TB — it does not assume either historical
        # figure, and the processing engine surfaces both as reference
        # context rather than reconciling them automatically.
    },
]

# Rows that exist on the November26 NAV sheet but whose calculation (the tax
# block, rows 43-81, and the two "NAV" rows 51/54) is not a confirmed,
# PPKG-approved business rule per report 02/05. Listed here only so the
# output generator can show them as explicitly pending, never silently
# omitted or guessed at.
UNCONFIRMED_CALCULATION_ROWS = [
    {"row": "51", "label": "NAV (pre-tax, unverified)"},
    {"row": "54", "label": "NAV (post-tax, unverified)"},
]

HISTORICAL_PERFORMANCE_FEE_REFERENCE = {
    "v2_embedded_tb": 147725.38,
    "standalone_tb_and_earlier_aif_workbook": 74813.85,
    "note": (
        "Historical reference only, per Phase 1B decision log "
        "(local_analysis/reports/00_decision_log.md, 2026-12-21). The "
        "application does not reconcile these automatically."
    ),
}
