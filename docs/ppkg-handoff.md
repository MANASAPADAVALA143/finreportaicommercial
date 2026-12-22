# PPKG NAV: where the work stands (22 December 2026)

PPKG NAV is in this repository and **switched off** in the live app (`PPKG_ENABLED`, `VITE_PPKG_ENABLED`).

## Built
- Funds, periods, tasks, uploads with versions, roles, review, approval, audit trail.
- Trial Balance mapping by account number, partner approval, version comparison.
- Pre-fee NAV: latest record per **investor + series** (not per ISIN; investors share ISINs).
- November pre-fee roll-forward: previous month-end registrar NAV plus this month's movements only.
  It matched the registrar's November pre-fee NAV with TB versions 1 and 2.
- Output workbook filling (not verified against an approved workbook).

## Business decisions
- Calculation starts from 31 October 2026 closing balances. April to September are not reconstructed.
- Differences from the client workbook stay visible; nothing is adjusted to force agreement.
- The roll-forward does not follow the workbook's year-to-date formulas.

## Not built
Tax, performance fee, investor/series allocation of the closing NAV, investor and ISIN masters,
contributions, final reconciliation.

## Waiting on the client or accountant
1. Tax method: November's gains only, or year to date.
2. Performance fee terms (PPM).
3. Rule for splitting the month's movement between investor lines.
4. ISINs for the five lines that have none.
5. Contribution and redemption schedule, if any.
6. Confirmation of the registrar NAV as the 31 October opening.

## To switch on in production (each needs approval)
Private bucket `ppkg-nav`, `PPKG_STORAGE_BACKEND=supabase`, PPKG migrations (`backend/ppkg_migrations`),
reference workbook upload and `PPKG_REFERENCE_*` settings, then the two enable flags.

## Code and tests
`backend/app/ppkg/`, `frontend/src/pages/ppkg/`, `backend/tests/test_ppkg_*.py` (database tests need a
throwaway PostgreSQL given in `DATABASE_URL`).

## Not in Git
Client workbooks and the analysis reports hold investor data. They are only on the original computer:
the `PPKG 1` folder on the Desktop and `backend/storage/ppkg/analysis/`. Copy them separately.
