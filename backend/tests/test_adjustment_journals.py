"""Phase 2 — adjustment journals, Adjusted Trial Balance, and their wiring
into the IFRS statement engine."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.models.adjustment_journal import AdjustmentJournal, AdjustmentJournalLine, AdjustmentStatus
from app.models.ifrs_statement import (
    AccountTypeEnum,
    GLMapping,
    IFRSLink,
    IFRSStatementKind,
    MappingSourceEnum,
    GeneratedStatement,
    StatementLineItem,
    TrialBalance,
    TrialBalanceLine,
)
from app.services.adjustment_journal_service import (
    AdjustmentSeparationOfDutiesError,
    AdjustmentStateError,
    AdjustmentValidationError,
    JournalLineInput,
    approve_journal,
    compute_adjusted_trial_balance,
    create_draft_journal,
    reject_journal,
    reverse_journal,
    submit_journal,
)
from app.services.statement_generator import generate_all_statements


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            TrialBalance.__table__,
            TrialBalanceLine.__table__,
            GLMapping.__table__,
            GeneratedStatement.__table__,
            StatementLineItem.__table__,
            IFRSLink.__table__,
            AdjustmentJournal.__table__,
            AdjustmentJournalLine.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


def _build_tb(db: Session) -> TrialBalance:
    tb = TrialBalance(
        tenant_id="co-1",
        company_name="Test Co",
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        currency="AED",
        file_name="tb.csv",
    )
    db.add(tb)
    db.flush()

    def add_line(code, desc, net, acct, stmt, line, section):
        ln = TrialBalanceLine(
            trial_balance_id=tb.id,
            tenant_id="co-1",
            gl_code=code,
            gl_description=desc,
            debit_amount=max(net, 0),
            credit_amount=max(-net, 0),
            net_amount=net,
            account_type=acct,
        )
        db.add(ln)
        db.flush()
        db.add(
            GLMapping(
                tenant_id="co-1",
                trial_balance_id=tb.id,
                trial_balance_line_id=ln.id,
                gl_code=code,
                gl_description=desc,
                ifrs_statement=stmt,
                ifrs_line_item=line,
                ifrs_section=section,
                mapping_source=MappingSourceEnum.user_confirmed,
                ai_confidence_score=1.0,
                is_confirmed=True,
                locked=True,
                validator_checked=True,
                validator_passed=True,
            )
        )

    add_line("1000", "Cash", 500, AccountTypeEnum.asset, IFRSStatementKind.financial_position, "Cash and cash equivalents", "Current Assets")
    add_line("2000", "AP", -200, AccountTypeEnum.liability, IFRSStatementKind.financial_position, "Trade and other payables", "Current Liabilities")
    add_line("3000", "Capital", -300, AccountTypeEnum.equity, IFRSStatementKind.financial_position, "Share capital", "Equity")
    add_line("4000", "Sales", -100, AccountTypeEnum.revenue, IFRSStatementKind.profit_loss, "Revenue from contracts with customers", "Revenue")
    db.commit()
    return tb


def _generate(tb_id: int, db: Session, monkeypatch) -> dict:
    monkeypatch.setattr(
        "app.services.mapping_validator.assert_ready_for_statement_generation",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "app.services.ifrs_module_bridge.inject_ifrs_module_adjustments",
        lambda *a, **k: {"applied_count": 0, "message": "none", "adjustments": [], "skipped": []},
    )
    monkeypatch.setattr(
        "app.services.board_pack_seed.seed_commentary_and_risks_for_trial_balance",
        lambda *a, **k: None,
    )
    return generate_all_statements(tb_id, db, apply_ifrs16=False, apply_ifrs15=False, apply_ifrs9=False)


def _balanced_lines() -> list[JournalLineInput]:
    # Depreciation accrual: Dr Depreciation expense 50, Cr Accumulated depreciation 50.
    return [
        JournalLineInput(
            gl_code="DEP-EXP",
            debit_amount=50,
            ifrs_statement="profit_loss",
            ifrs_line_item="Depreciation — PPE",
            ifrs_section="Operating Expenses",
        ),
        JournalLineInput(
            gl_code="ACC-DEP",
            credit_amount=50,
            ifrs_statement="financial_position",
            ifrs_line_item="Accumulated depreciation — PPE",
            ifrs_section="Non-current Assets",
        ),
    ]


def test_unbalanced_journal_is_rejected():
    db = _session()
    tb = _build_tb(db)
    lines = [
        JournalLineInput(gl_code="DEP-EXP", debit_amount=50, ifrs_statement="profit_loss", ifrs_line_item="Depreciation — PPE", ifrs_section="Operating Expenses"),
        JournalLineInput(gl_code="ACC-DEP", credit_amount=40, ifrs_statement="financial_position", ifrs_line_item="Accumulated depreciation — PPE", ifrs_section="Non-current Assets"),
    ]
    try:
        create_draft_journal(
            tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
            description="x", prepared_by="alice", lines=lines, db=db,
        )
        assert False, "expected AdjustmentValidationError"
    except AdjustmentValidationError:
        pass


def test_new_account_requires_explicit_mapping():
    db = _session()
    tb = _build_tb(db)
    lines = [
        JournalLineInput(gl_code="NEW-ACCT", debit_amount=10),  # no mapping info
        JournalLineInput(gl_code="2000", credit_amount=10),  # existing mapped account
    ]
    try:
        create_draft_journal(
            tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="other",
            description="x", prepared_by="alice", lines=lines, db=db,
        )
        assert False, "expected AdjustmentValidationError for unmapped new account"
    except AdjustmentValidationError:
        pass


def test_unrecognised_line_item_is_rejected():
    db = _session()
    tb = _build_tb(db)
    lines = [
        JournalLineInput(gl_code="NEW-ACCT", debit_amount=10, ifrs_statement="profit_loss", ifrs_line_item="Not A Real Line Item", ifrs_section="Operating Expenses"),
        JournalLineInput(gl_code="2000", credit_amount=10),
    ]
    try:
        create_draft_journal(
            tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="other",
            description="x", prepared_by="alice", lines=lines, db=db,
        )
        assert False, "expected AdjustmentValidationError for unrecognised line item"
    except AdjustmentValidationError:
        pass


def test_full_workflow_draft_to_approved():
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="Depreciation accrual", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    assert j.status == AdjustmentStatus.draft

    j = submit_journal(j.id, "alice", db)
    assert j.status == AdjustmentStatus.submitted

    j = approve_journal(j.id, "bob", db)
    assert j.status == AdjustmentStatus.approved
    assert j.approved_by == "bob"


def test_cannot_approve_own_submission():
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="x", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    j = submit_journal(j.id, "alice", db)
    try:
        approve_journal(j.id, "alice", db)
        assert False, "expected AdjustmentSeparationOfDutiesError"
    except AdjustmentSeparationOfDutiesError:
        pass
    # A different approver works.
    j = approve_journal(j.id, "bob", db)
    assert j.status == AdjustmentStatus.approved


def test_cannot_approve_a_draft_or_already_approved_journal():
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="x", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    try:
        approve_journal(j.id, "bob", db)
        assert False, "expected AdjustmentStateError (still draft)"
    except AdjustmentStateError:
        pass

    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)
    try:
        approve_journal(j.id, "carol", db)
        assert False, "expected AdjustmentStateError (already approved)"
    except AdjustmentStateError:
        pass


def test_rejected_journal_does_not_affect_adjusted_tb():
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="x", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    submit_journal(j.id, "alice", db)
    reject_journal(j.id, "bob", "not enough evidence", db)

    atb = compute_adjusted_trial_balance(tb.id, db)
    assert atb["totals"]["adjustment_debit"] == 0.0
    assert atb["totals"]["adjustment_credit"] == 0.0


def test_duplicate_reference_rejected():
    db = _session()
    tb = _build_tb(db)
    create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="x", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    try:
        create_draft_journal(
            tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
            description="y", prepared_by="alice", lines=_balanced_lines(), db=db,
        )
        assert False, "expected IntegrityError on duplicate reference"
    except IntegrityError:
        db.rollback()


def test_adjusted_trial_balance_matches_illustrative_example(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="Depreciation accrual", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    atb = compute_adjusted_trial_balance(tb.id, db)
    totals = atb["totals"]
    # The journal itself is balanced (debit == credit), so it must not change
    # the TB's overall debit/credit imbalance — whatever that was originally.
    original_gap = round(totals["original_debit"] - totals["original_credit"], 2)
    adjusted_gap = round(totals["adjusted_debit"] - totals["adjusted_credit"], 2)
    assert adjusted_gap == original_gap
    assert totals["adjustment_debit"] == 50.0
    assert totals["adjustment_credit"] == 50.0

    row_by_code = {r["account_code"]: r for r in atb["rows"]}
    assert row_by_code["DEP-EXP"]["adjusted_debit"] == 50.0
    assert row_by_code["ACC-DEP"]["adjusted_credit"] == 50.0
    # Original lines untouched.
    assert row_by_code["1000"]["original_debit"] == 500.0
    assert row_by_code["1000"]["adjustment_debit"] == 0.0


def test_approved_adjustment_flows_into_generated_statements(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="Depreciation accrual", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    result = _generate(tb.id, db, monkeypatch)
    pl_rows = result["statements"]["profit_loss"]
    dep = next((r for r in pl_rows if r["line_item"] == "Depreciation — PPE"), None)
    assert dep is not None
    assert float(dep["amount"]) == 50.0

    fp_rows = result["statements"]["financial_position"]
    acc_dep = next((r for r in fp_rows if r["line_item"] == "Accumulated depreciation — PPE"), None)
    assert acc_dep is not None
    # Credit-normal presentation: contra-asset shown as negative/positive per existing convention.
    assert abs(float(acc_dep["amount"])) == 50.0


def test_reversal_nets_to_zero_and_preserves_audit_trail(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="Depreciation accrual", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    reversal = reverse_journal(j.id, "carol", "ADJ-1-REV", db)
    assert reversal.status == AdjustmentStatus.approved
    assert reversal.reversal_of_id == j.id

    original = db.query(AdjustmentJournal).filter(AdjustmentJournal.id == j.id).first()
    # Real double-entry semantics: the original stays "approved" (its lines
    # still count), only is_reversed flips — the reversal is an offsetting
    # entry, not a retroactive erasure.
    assert original.status == AdjustmentStatus.approved
    assert original.is_reversed is True
    assert original.reversed_by == "carol"
    # Original is retained, not deleted — audit trail intact.
    assert db.query(AdjustmentJournal).filter(AdjustmentJournal.id == j.id).first() is not None

    atb = compute_adjusted_trial_balance(tb.id, db)
    totals = atb["totals"]
    # original (+50 debit DEP-EXP / +50 credit ACC-DEP) is still counted
    # (status stays "approved"), and the reversal (-50/+50) is counted too —
    # per-account deltas net to zero before being split back into debit/
    # credit presentation, so adjusted == original again.
    assert totals["adjustment_debit"] == 0.0
    assert totals["adjustment_credit"] == 0.0


def test_cannot_reverse_a_non_approved_journal():
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="x", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    try:
        reverse_journal(j.id, "carol", "ADJ-1-REV", db)
        assert False, "expected AdjustmentStateError"
    except AdjustmentStateError:
        pass


def test_workspace_isolation_not_crossed_by_adjusted_tb(monkeypatch):
    db = _session()
    tb1 = _build_tb(db)
    # Second, independent trial balance/tenant.
    tb2 = TrialBalance(
        tenant_id="co-2", company_name="Other Co", period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31), currency="USD", file_name="tb2.csv",
    )
    db.add(tb2)
    db.commit()

    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb1.id, reference="ADJ-1", category="depreciation",
        description="x", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    atb2 = compute_adjusted_trial_balance(tb2.id, db)
    assert atb2["rows"] == []
    assert atb2["totals"]["adjustment_debit"] == 0.0


def test_reserved_module_prefix_gl_code_is_rejected():
    db = _session()
    tb = _build_tb(db)
    lines = [
        JournalLineInput(gl_code="IFRS16-DEP", debit_amount=50, ifrs_statement="profit_loss", ifrs_line_item="Depreciation — right-of-use assets", ifrs_section="Operating Expenses"),
        JournalLineInput(gl_code="2000", credit_amount=50),
    ]
    try:
        create_draft_journal(
            tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
            description="x", prepared_by="alice", lines=lines, db=db,
        )
        assert False, "expected AdjustmentValidationError for reserved module gl_code"
    except AdjustmentValidationError:
        pass


def test_cash_flow_limitation_flagged_for_untracked_balance_sheet_line(monkeypatch):
    from app.services.adjustment_journal_service import cash_flow_limitations

    db = _session()
    tb = _build_tb(db)
    # Accrual booked to "Accruals and other payables", which the CF engine's
    # working-capital section does not track (only "Trade and other
    # payables" is tracked) — this should be flagged, not silently ignored.
    lines = [
        JournalLineInput(gl_code="EXP-ACCR", debit_amount=100, ifrs_statement="profit_loss", ifrs_line_item="Other operating expenses", ifrs_section="Operating Expenses"),
        JournalLineInput(gl_code="ACCR-OTH", credit_amount=100, ifrs_statement="financial_position", ifrs_line_item="Accruals and other payables", ifrs_section="Current Liabilities"),
    ]
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="accrual",
        description="Expense accrual", prepared_by="alice", lines=lines, db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    warnings = cash_flow_limitations(tb.id, db)
    assert any("Accruals and other payables" in w for w in warnings)

    result = _generate(tb.id, db, monkeypatch)
    assert any("Accruals and other payables" in w for w in result["cash_flow_reconciliation"]["limitations"])


def test_cash_flow_limitation_not_flagged_for_tracked_line(monkeypatch):
    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="Depreciation accrual", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    result = _generate(tb.id, db, monkeypatch)
    # Depreciation's cash effect is already handled correctly by the CF
    # engine's P&L expense add-back, not by tracking the contra-asset's BS
    # movement — so it must NOT be flagged as a limitation.
    limitations = result["cash_flow_reconciliation"]["limitations"]
    assert not any("Accumulated depreciation" in w for w in limitations)


def test_drilldown_returns_contributing_journal_lines():
    from app.services.adjustment_journal_service import get_journal_lines_for_account

    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="Depreciation accrual", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    lines = get_journal_lines_for_account(tb.id, "ACC-DEP", db)
    assert len(lines) == 1
    assert lines[0]["reference"] == "ADJ-1"
    assert lines[0]["credit_amount"] == 50.0
    assert lines[0]["status"] == "approved"

    # An account nothing touched returns nothing.
    assert get_journal_lines_for_account(tb.id, "9999-NOPE", db) == []


def test_excel_export_produces_valid_workbook():
    from app.services.adjustment_journal_service import export_adjusted_trial_balance_to_excel

    db = _session()
    tb = _build_tb(db)
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="depreciation",
        description="Depreciation accrual", prepared_by="alice", lines=_balanced_lines(), db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)

    data = export_adjusted_trial_balance_to_excel(tb.id, db)
    assert isinstance(data, bytes)
    assert len(data) > 1000  # non-trivial xlsx

    import io
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb.active
    header_row = [c.value for c in ws[4]]
    assert header_row[0] == "Account Code"
    assert "Adjusted Debit" in header_row


def test_refresh_safe_statements_endpoint_also_carries_cash_flow_limitations(monkeypatch):
    """Regression: GET /trial-balance/{id}/statements (the refresh-safe path used
    on page reload / tab switch) rebuilds cash_flow_reconciliation from persisted
    line items via integrity_from_grouped_statements, which has no way to know
    about approved adjustments on its own -- it must have limitations merged
    back in, or the frontend's warning banner silently disappears on refresh
    even though the original generate-statements response had it."""
    from app.api.routes.ifrs_week1 import get_statements_for_trial_balance

    db = _session()
    tb = _build_tb(db)
    lines = [
        JournalLineInput(
            gl_code="EXP-ACCR",
            debit_amount=100,
            ifrs_statement="profit_loss",
            ifrs_line_item="Other operating expenses",
            ifrs_section="Operating Expenses",
        ),
        JournalLineInput(
            gl_code="ACCR-OTH",
            credit_amount=100,
            ifrs_statement="financial_position",
            ifrs_line_item="Accruals and other payables",
            ifrs_section="Current Liabilities",
        ),
    ]
    j = create_draft_journal(
        tenant_id="co-1", trial_balance_id=tb.id, reference="ADJ-1", category="accrual",
        description="Expense accrual", prepared_by="alice", lines=lines, db=db,
    )
    submit_journal(j.id, "alice", db)
    approve_journal(j.id, "bob", db)
    _generate(tb.id, db, monkeypatch)

    result = get_statements_for_trial_balance(tb.id, "co-1", db)
    limitations = result["cash_flow_reconciliation"]["limitations"]
    assert any("Accruals and other payables" in w for w in limitations)
