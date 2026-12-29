"""Phase 5 — supporting schedules: net movement (opening, closing, net
movement) per category, computed only from a trial balance and its linked
comparative period. No gross additions/disposals/repayments breakdown is
ever claimed -- a trial balance has no transaction-level detail to support
one, so each schedule row says so explicitly rather than presenting a
fabricated figure as verified."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import Base
from app.models.ifrs_statement import (
    AccountTypeEnum,
    GLMapping,
    IFRSStatementKind,
    MappingSourceEnum,
    TBStatus,
    TrialBalance,
    TrialBalanceLine,
)
from app.services.disclosure_generator import generate_n2_fixed_assets, generate_n6_borrowings, generate_n7_tax
from app.services.statement_generator import SUPPORTING_SCHEDULE_CATEGORIES, build_net_movement_schedules, build_tb_data_from_db
from app.services.board_pack_generator import BoardPackGenerator

TENANT = "tenant-schedules"


def _session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[TrialBalance.__table__, TrialBalanceLine.__table__, GLMapping.__table__])
    return sessionmaker(bind=engine)()


def _make_tb(db: Session, period_start: date, period_end: date, ppe_amount: float) -> TrialBalance:
    tb = TrialBalance(
        tenant_id=TENANT, company_name="Acme LLC", period_start=period_start, period_end=period_end,
        currency="AED", status=TBStatus.mapped, file_name="tb.xlsx",
    )
    db.add(tb)
    db.flush()
    line = TrialBalanceLine(
        trial_balance_id=tb.id, tenant_id=TENANT, gl_code="1500", gl_description="PPE",
        debit_amount=ppe_amount, credit_amount=0, net_amount=ppe_amount, account_type=AccountTypeEnum.asset,
    )
    db.add(line)
    db.flush()
    db.add(
        GLMapping(
            tenant_id=TENANT, trial_balance_id=tb.id, trial_balance_line_id=line.id,
            gl_code="1500", gl_description="PPE", ifrs_statement=IFRSStatementKind.financial_position,
            ifrs_line_item="Property plant and equipment", ifrs_section="Non-current Assets",
            mapping_source=MappingSourceEnum.user_confirmed, ai_confidence_score=1.0, is_confirmed=True,
        )
    )
    db.commit()
    db.refresh(tb)
    return tb


# ── build_net_movement_schedules (pure function) ────────────────────────────


def test_board_pack_supporting_schedules_section_renders_with_comparative(tmp_path):
    data = {
        "company_name": "Acme LLC",
        "period_end": "2025-12-31",
        "currency": "AED",
        "supporting_schedules_has_comparative": True,
        "supporting_schedules": [
            {
                "category": "Property, plant and equipment",
                "currency": "AED",
                "opening_balance": 100000.0,
                "closing_balance": 150000.0,
                "net_movement": 50000.0,
                "movement_type": "net",
                "note": "Net movement only ...",
            }
        ],
    }
    story = BoardPackGenerator()._build_supporting_schedules(data)
    assert len(story) > 0
    rendered_text = " ".join(
        getattr(f, "text", "") for f in story if hasattr(f, "text")
    )
    assert "SUPPORTING SCHEDULES" in rendered_text


def test_board_pack_supporting_schedules_section_states_no_comparative():
    data = {
        "company_name": "Acme LLC",
        "period_end": "2025-12-31",
        "currency": "AED",
        "supporting_schedules_has_comparative": False,
        "supporting_schedules": [],
    }
    story = BoardPackGenerator()._build_supporting_schedules(data)
    rendered_text = " ".join(getattr(f, "text", "") for f in story if hasattr(f, "text"))
    assert "no comparative" in rendered_text.lower() or "No comparative" in rendered_text


def test_board_pack_generate_includes_schedules_section_end_to_end(tmp_path):
    data = {
        "company_name": "Acme LLC",
        "period_end": "2025-12-31",
        "currency": "AED",
        "revenue": 500000.0,
        "gross_profit": 200000.0,
        "gross_margin_pct": 40.0,
        "ebit": 100000.0,
        "ebit_margin_pct": 20.0,
        "profit_after_tax": 80000.0,
        "net_margin_pct": 16.0,
        "revenue_vs_prior_pct": None,
        "cash": 50000.0,
        "total_assets": 1000000.0,
        "total_equity": 600000.0,
        "total_current_assets": 350000.0,
        "total_current_liabilities": 200000.0,
        "total_non_current_assets": 650000.0,
        "total_non_current_liabilities": 200000.0,
        "prior_current_assets": None,
        "prior_non_current_assets": None,
        "prior_total_assets": None,
        "current_ratio": 1.75,
        "debt_to_equity": 0.3,
        "gearing_pct": 25.0,
        "roa_pct": 8.0,
        "executive_summary": "Test summary.",
        "pl_commentary": "Test P&L commentary.",
        "balance_sheet_commentary": "Test balance sheet commentary.",
        "profit_loss_lines": [],
        "risk_flags": [],
        "compliance_score": 90,
        "material_variances": [],
        "supporting_schedules_has_comparative": True,
        "supporting_schedules": [
            {
                "category": "Property, plant and equipment",
                "currency": "AED",
                "opening_balance": 100000.0,
                "closing_balance": 150000.0,
                "net_movement": 50000.0,
                "movement_type": "net",
                "note": "Net movement only ...",
            }
        ],
    }
    out_path = str(tmp_path / "board_pack.pdf")
    BoardPackGenerator().generate(data, out_path)
    with open(out_path, "rb") as f:
        pdf_bytes = f.read()
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000


def test_no_comparative_returns_empty_schedule_not_zero_rows():
    assert build_net_movement_schedules({"has_comparative": False}) == []


def test_movement_schedule_reports_real_net_movement():
    tb_data = {
        "has_comparative": True,
        "currency": "AED",
        "ppe_cost": 150000.0,
        "prior_ppe_cost": 100000.0,
        "total_equity": 0.0,
        "prior_total_equity": 0.0,
    }
    rows = build_net_movement_schedules(tb_data)
    ppe_row = next(r for r in rows if r["category"] == "Property, plant and equipment")
    assert ppe_row["opening_balance"] == 100000.0
    assert ppe_row["closing_balance"] == 150000.0
    assert ppe_row["net_movement"] == 50000.0
    assert ppe_row["movement_type"] == "net"
    assert "not" in ppe_row["note"].lower()  # states the limitation, doesn't hide it


def test_movement_schedule_skips_categories_with_no_activity_at_all():
    tb_data = {"has_comparative": True, "currency": "AED", "ppe_cost": 0.0, "prior_ppe_cost": 0.0}
    rows = build_net_movement_schedules(tb_data)
    assert all(r["category"] != "Property, plant and equipment" for r in rows)


def test_every_declared_category_is_covered_when_all_are_nonzero():
    tb_data = {"has_comparative": True, "currency": "AED"}
    for key, _label in SUPPORTING_SCHEDULE_CATEGORIES:
        tb_data[key] = 100.0
        tb_data[f"prior_{key}"] = 80.0
    rows = build_net_movement_schedules(tb_data)
    assert len(rows) == len(SUPPORTING_SCHEDULE_CATEGORIES)
    assert all(r["net_movement"] == 20.0 for r in rows)


# ── build_tb_data_from_db wiring ─────────────────────────────────────────────


def _add_mapped_line(db: Session, tb: TrialBalance, gl_code: str, amount: float, ifrs_line_item: str, section: str) -> None:
    line = TrialBalanceLine(
        trial_balance_id=tb.id, tenant_id=TENANT, gl_code=gl_code, gl_description=ifrs_line_item,
        debit_amount=amount, credit_amount=0, net_amount=amount, account_type=AccountTypeEnum.asset,
    )
    db.add(line)
    db.flush()
    db.add(
        GLMapping(
            tenant_id=TENANT, trial_balance_id=tb.id, trial_balance_line_id=line.id,
            gl_code=gl_code, gl_description=ifrs_line_item, ifrs_statement=IFRSStatementKind.financial_position,
            ifrs_line_item=ifrs_line_item, ifrs_section=section,
            mapping_source=MappingSourceEnum.user_confirmed, ai_confidence_score=1.0, is_confirmed=True,
        )
    )
    db.commit()


def test_build_tb_data_from_db_computes_inventories_and_provisions_movement():
    db = _session()
    prior_tb = _make_tb(db, date(2024, 1, 1), date(2024, 12, 31), 100000.0)
    _add_mapped_line(db, prior_tb, "1600", 20000.0, "Inventories", "Current Assets")
    _add_mapped_line(db, prior_tb, "3100", 5000.0, "Provisions", "Non-current Liabilities")

    current_tb = _make_tb(db, date(2025, 1, 1), date(2025, 12, 31), 150000.0)
    _add_mapped_line(db, current_tb, "1600", 35000.0, "Inventories", "Current Assets")
    _add_mapped_line(db, current_tb, "3100", 7000.0, "Provisions", "Non-current Liabilities")

    tb_data = build_tb_data_from_db(current_tb.id, db, prior_trial_balance_id=prior_tb.id)
    assert tb_data["inventories"] == 35000.0
    assert tb_data["provisions"] == 7000.0

    inv_row = next(r for r in tb_data["supporting_schedules"] if r["category"] == "Inventories")
    assert inv_row["opening_balance"] == 20000.0
    assert inv_row["net_movement"] == 15000.0
    prov_row = next(r for r in tb_data["supporting_schedules"] if r["category"] == "Provisions")
    assert prov_row["net_movement"] == 2000.0


def test_build_tb_data_from_db_has_no_schedules_for_a_first_period_tb():
    db = _session()
    tb = _make_tb(db, date(2025, 1, 1), date(2025, 12, 31), 150000.0)
    tb_data = build_tb_data_from_db(tb.id, db)
    assert tb_data["has_comparative"] is False
    assert tb_data["supporting_schedules"] == []
    assert tb_data["ppe_net_movement"] == 0.0


def test_build_tb_data_from_db_computes_real_ppe_movement_with_a_prior_tb():
    db = _session()
    prior_tb = _make_tb(db, date(2024, 1, 1), date(2024, 12, 31), 100000.0)
    current_tb = _make_tb(db, date(2025, 1, 1), date(2025, 12, 31), 150000.0)

    tb_data = build_tb_data_from_db(current_tb.id, db, prior_trial_balance_id=prior_tb.id)
    assert tb_data["has_comparative"] is True
    assert tb_data["ppe_net_movement"] == 50000.0
    ppe_row = next(r for r in tb_data["supporting_schedules"] if r["category"] == "Property, plant and equipment")
    assert ppe_row["net_movement"] == 50000.0

    # The previous hardcoded placeholders stay at 0 -- never inferred from
    # the net movement, since that would itself be an unverified figure.
    assert tb_data["ppe_additions"] == 0.0
    assert tb_data["ppe_disposals"] == 0.0


# ── the note itself no longer claims a fabricated gross rollforward ─────────


def test_fixed_assets_note_prompt_states_the_limitation_without_comparative(monkeypatch):
    captured = {}

    def _fake_invoke(*, prompt, system, max_tokens):
        captured["prompt"] = prompt
        return "note text"

    monkeypatch.setattr("app.services.disclosure_generator.invoke", _fake_invoke)
    generate_n2_fixed_assets({"company_name": "Acme", "period_end": "2025-12-31", "ppe_cost": 150000.0, "has_comparative": False})
    assert "no comparative (prior period) trial balance is on file" in captured["prompt"].lower()
    assert "additions" not in captured["prompt"].split("Numbers")[1].split("Generate:")[0].lower()


def test_fixed_assets_note_prompt_shows_real_net_movement_with_comparative(monkeypatch):
    captured = {}

    def _fake_invoke(*, prompt, system, max_tokens):
        captured["prompt"] = prompt
        return "note text"

    monkeypatch.setattr("app.services.disclosure_generator.invoke", _fake_invoke)
    generate_n2_fixed_assets({
        "company_name": "Acme", "period_end": "2025-12-31", "currency": "AED",
        "ppe_cost": 150000.0, "prior_ppe_cost": 100000.0, "ppe_net_movement": 50000.0,
        "has_comparative": True,
    })
    prompt = captured["prompt"]
    assert "50,000.00" in prompt
    assert "100,000.00" in prompt


# ── N6 borrowings and N7 tax notes also no longer invent an opening/cause
#    breakdown for a movement they have no data for ──────────────────────────


def test_borrowings_note_prompt_states_the_limitation_without_comparative(monkeypatch):
    captured = {}

    def _fake_invoke(*, prompt, system, max_tokens):
        captured["prompt"] = prompt
        return "note text"

    monkeypatch.setattr("app.services.disclosure_generator.invoke", _fake_invoke)
    generate_n6_borrowings({
        "company_name": "Acme", "period_end": "2025-12-31", "currency": "AED",
        "has_borrowings": True, "total_borrowings": 200000.0, "has_comparative": False,
    })
    prompt = captured["prompt"].lower()
    assert "no comparative (prior period) trial balance is on file" in prompt
    assert "cash drawdowns" not in prompt.split("generate:")[0]


def test_borrowings_note_prompt_shows_real_net_movement_and_forbids_cash_flow_split(monkeypatch):
    captured = {}

    def _fake_invoke(*, prompt, system, max_tokens):
        captured["prompt"] = prompt
        return "note text"

    monkeypatch.setattr("app.services.disclosure_generator.invoke", _fake_invoke)
    generate_n6_borrowings({
        "company_name": "Acme", "period_end": "2025-12-31", "currency": "AED",
        "has_borrowings": True, "total_borrowings": 200000.0, "prior_total_borrowings": 150000.0,
        "has_comparative": True,
    })
    prompt = captured["prompt"]
    assert "50,000.00" in prompt
    assert "150,000.00" in prompt
    assert "Do NOT present an IAS 7.44A-style" in prompt


def test_deferred_tax_note_prompt_states_the_limitation_without_comparative(monkeypatch):
    captured = {}

    def _fake_invoke(*, prompt, system, max_tokens):
        captured["prompt"] = prompt
        return "note text"

    monkeypatch.setattr("app.services.disclosure_generator.invoke", _fake_invoke)
    generate_n7_tax({
        "company_name": "Acme", "period_end": "2025-12-31", "currency": "AED",
        "deferred_tax_liability": 30000.0, "has_comparative": False,
    })
    prompt = captured["prompt"].lower()
    assert "no comparative (prior period) trial balance is on file" in prompt


def test_deferred_tax_note_prompt_shows_real_net_movement_and_forbids_cause_breakdown(monkeypatch):
    captured = {}

    def _fake_invoke(*, prompt, system, max_tokens):
        captured["prompt"] = prompt
        return "note text"

    monkeypatch.setattr("app.services.disclosure_generator.invoke", _fake_invoke)
    generate_n7_tax({
        "company_name": "Acme", "period_end": "2025-12-31", "currency": "AED",
        "deferred_tax_liability": 30000.0, "prior_deferred_tax_liability": 20000.0,
        "has_comparative": True,
    })
    prompt = captured["prompt"]
    assert "10,000.00" in prompt
    assert "20,000.00" in prompt
    assert "do not" in prompt.lower() and "breakdown by cause" in prompt.lower()
