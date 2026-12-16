"""Startup demo seeding must stay off unless explicitly opted in for local development."""

from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.users import Company, User
from app.models.workspace import Workspace
from app.services import auth_service


@pytest.fixture()
def sqlite_session(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Company.__table__.create(engine)
    User.__table__.create(engine)
    Workspace.__table__.create(engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr(auth_service, "SessionLocal", Session)
    return Session


def _counts(Session) -> dict[str, int]:
    db = Session()
    try:
        return {
            "companies": db.query(Company).count(),
            "users": db.query(User).count(),
            "workspaces": db.query(Workspace).count(),
            "abc": db.query(Workspace).filter(Workspace.name == "ABC Trading LLC").count(),
        }
    finally:
        db.close()


@pytest.mark.parametrize(
    "environment,opt_in,database_url",
    [
        ("staging", None, "postgresql+psycopg2://baselinen:x@127.0.0.1:55434/ap_slice1_baseline_n"),
        ("staging", "true", "postgresql+psycopg2://baselinen:x@127.0.0.1:55434/ap_slice1_baseline_n"),
        ("production", "true", "sqlite:///:memory:"),
        ("prod", "true", "sqlite:///:memory:"),
        ("development", None, "sqlite:///:memory:"),
        ("development", "true", "postgresql+psycopg2://u:p@prod.abc123.eu-west-1.rds.amazonaws.com:5432/finance"),
        ("development", "true", "postgresql+psycopg2://baselinen:x@127.0.0.1:55434/ap_slice1_baseline_n"),
        ("development", "true", "postgresql+psycopg2://baselinen:x@127.0.0.1:55435/ap_slice1_baseline_n_verify"),
        ("development", "true", "postgresql+psycopg2://apstaging:x@127.0.0.1:55433/ap_slice1_staging"),
        ("demo", "true", "sqlite:///:memory:"),
        ("", "true", "sqlite:///:memory:"),
    ],
)
def test_ensure_seed_data_rejects_unsafe_environments(
    monkeypatch, sqlite_session, environment, opt_in, database_url
):
    monkeypatch.setenv("ENVIRONMENT", environment)
    monkeypatch.setenv("DATABASE_URL", database_url)
    if opt_in is None:
        monkeypatch.delenv("ALLOW_DEMO_SEED", raising=False)
    else:
        monkeypatch.setenv("ALLOW_DEMO_SEED", opt_in)

    allowed, _reason = auth_service.demo_seed_decision()
    assert allowed is False

    auth_service.ensure_seed_data()
    assert _counts(sqlite_session) == {
        "companies": 0,
        "users": 0,
        "workspaces": 0,
        "abc": 0,
    }


def test_ensure_seed_data_allows_explicit_local_development(monkeypatch, sqlite_session):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("ALLOW_DEMO_SEED", "true")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")

    allowed, reason = auth_service.demo_seed_decision()
    assert allowed is True
    assert "development opt-in" in reason

    auth_service.ensure_seed_data()
    counts = _counts(sqlite_session)
    assert counts["companies"] == 1
    assert counts["users"] == 1
    # ABC Trading seed needs the full accounting schema; auth rows still prove the opt-in path.
    db = sqlite_session()
    try:
        assert db.query(Company).filter(Company.name == "Gnanova Demo").count() == 1
        assert db.execute(text("SELECT email FROM rbac_users")).scalar() == "admin@gnanova.com"
    finally:
        db.close()


def test_init_db_startup_path_honours_seed_guard(monkeypatch):
    called = {"seed": 0}

    def _seed():
        called["seed"] += 1

    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg2://baselinen:x@127.0.0.1:55434/ap_slice1_baseline_n",
    )
    monkeypatch.setenv("ALLOW_DEMO_SEED", "true")
    monkeypatch.setattr("app.services.auth_service.ensure_seed_data", _seed)

    import app.db as db_mod

    class _DummySession:
        def close(self):
            return None

    monkeypatch.setattr(db_mod.Base.metadata, "create_all", lambda **_kwargs: None)
    monkeypatch.setattr(db_mod, "SessionLocal", lambda: _DummySession())
    monkeypatch.setattr("app.services.seed_ifrs_master.seed_if_empty", lambda _db: 0)
    monkeypatch.setattr("app.services.seed_ifrs_master.upsert_missing_master_lines", lambda _db: 0)
    monkeypatch.setattr("app.services.seed_industry_templates.seed_industry_templates", lambda _db: 0)

    db_mod.init_db()
    assert called["seed"] == 0


def test_seed_abc_trading_workspace_rejects_staging(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("ALLOW_DEMO_SEED", "true")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg2://baselinen:x@127.0.0.1:55434/ap_slice1_baseline_n",
    )
    from app.services.workspace_service import seed_abc_trading_workspace

    class _User:
        id = "user-1"

    with pytest.raises(PermissionError, match="DEMO SEED BLOCKED"):
        seed_abc_trading_workspace(None, _User())
