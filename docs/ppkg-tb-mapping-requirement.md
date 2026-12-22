# PPKG additional requirement: hidden sheets and TB mapping

Added by the product owner. Applies before the TB mapping engine is changed or extended.

## Inspect first
1. Every worksheet in all reference workbooks: visible, hidden, very hidden, supporting and lookup sheets, named ranges, and formulas that refer to hidden sheets.
2. How Trial Balance account numbers, names and classifications reach the month's NAV working sheet.
3. How that supports assets, liabilities, sources of funds, income, expenses, equity investments, mutual funds, bank balances, tax ledgers, performance fee, and other payables and receivables.
4. All formula references between the NAV sheet, TB, DPR, Summary Taxation and hidden sheets.
5. Whether mapping rests on account number, name, fund accounting type, classification, or lookup / manual tables.

## Build
6. Reproduce only verified logic, as configurable mapping master data (central and version-controlled).
7. Never discard hidden sheets or their logic when processing a workbook.
8. For a new TB version: map with the approved account mapping; flag new and missing accounts and changed names or classifications; compare opening, debit, credit and closing balances with the previous version; require authorised review of mapping changes.
9. Keep a full audit trail of mapping changes and approvals.

## Deliverable
A TB mapping register: account number, account name, fund accounting type, NAV sheet line, calculation field, mapping source (sheet, formula or lookup), mapping status, validation evidence.

**No guessed mappings.** The goal is that TB version 2, 3 and later months map automatically by account code, without manual remapping.
