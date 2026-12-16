"""Staging/Baseline N startup must not seed reference data or mutate schema."""

from __future__ import annotations

import os
from pathlib import Path
import sys

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import startup_guard
from app.models.ifrs_statement import IFRSLineItemMaster, MappingTemplate
from app.models.internal_audit import AuditCaroClause
from app.models.users import Company, User
from app.models.workspace import Workspace
from app.seed.caro_2020_clauses import seed_caro_clauses
from app.services.seed_ifrs_master import seed_if_empty, upsert_missing_master_lines
from app.services.seed_industry_templates import seed_industry_templates


BASELINE_N_URL = "postgresql+psycopg2://baselinen:x@127.0.0.1:55434/ap_slice1_baseline_n"


@pytest.fixture()
def sqlite_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in (
        Company.__table__,
        User.__table__,
        Workspace.__table__,
        IFRSLineItemMaster.__table__,
        MappingTemplate.__table__,
        AuditCaroClause.__table__,
    ):
        table.create(engine)
    return sessionmaker(bind=engine)


def _reference_counts(Session) -> dict[str, int]:
    db = Session()
    try:
        return {
            "ifrs": db.query(IFRSLineItemMaster).count(),
            "templates": db.query(MappingTemplate).count(),
            "caro": db.query(AuditCaroClause).count(),
            "companies": db.query(Company).count(),
            "users": db.query(User).count(),
            "abc": db.query(Workspace).filter(Workspace.name == "ABC Trading LLC").count(),
        }
    finally:
        db.close()


@pytest.mark.parametrize(
    "environment,ref_opt,schema_opt,database_url",
    [
        ("staging", "true", "true", BASELINE_N_URL),
        ("production", "true", "true", "sqlite:///:memory:"),
        ("development", None, None, "sqlite:///:memory:"),
        ("development", "true", "true", BASELINE_N_URL),
        ("development", "true", "true", "postgresql+psycopg2://u:p@prod.abc123.eu-west-1.rds.amazonaws.com:5432/finance"),
    ],
)
def test_reference_and_schema_decisions_deny_unsafe_startup(
    monkeypatch, environment, ref_opt, schema_opt, database_url
):
    monkeypatch.setenv("ENVIRONMENT", environment)
    monkeypatch.setenv("DATABASE_URL", database_url)
    if ref_opt is None:
        monkeypatch.delenv("ALLOW_REFERENCE_SEED", raising=False)
    else:
        monkeypatch.setenv("ALLOW_REFERENCE_SEED", ref_opt)
    if schema_opt is None:
        monkeypatch.delenv("ALLOW_STARTUP_SCHEMA_MUTATION", raising=False)
    else:
        monkeypatch.setenv("ALLOW_STARTUP_SCHEMA_MUTATION", schema_opt)

    assert startup_guard.reference_seed_decision()[0] is False
    assert startup_guard.schema_mutation_decision()[0] is False


def test_staging_reference_seeds_write_nothing(monkeypatch, sqlite_session):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("DATABASE_URL", BASELINE_N_URL)
    monkeypatch.setenv("ALLOW_REFERENCE_SEED", "true")
    monkeypatch.setenv("ALLOW_DEMO_SEED", "true")

    db = sqlite_session()
    try:
        assert seed_if_empty(db) == 0
        assert upsert_missing_master_lines(db) == 0
        assert seed_industry_templates(db) == 0
        seed_caro_clauses(db)
    finally:
        db.close()

    assert _reference_counts(sqlite_session) == {
        "ifrs": 0,
        "templates": 0,
        "caro": 0,
        "companies": 0,
        "users": 0,
        "abc": 0,
    }


def test_init_db_staging_skips_schema_and_reference_writes(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("DATABASE_URL", BASELINE_N_URL)
    monkeypatch.setenv("ALLOW_DEMO_SEED", "true")
    monkeypatch.setenv("ALLOW_REFERENCE_SEED", "true")
    monkeypatch.setenv("ALLOW_STARTUP_SCHEMA_MUTATION", "true")

    import app.db as db_mod

    called = {"create_all": 0, "ifrs": 0, "upsert": 0, "templates": 0, "demo": 0}

    monkeypatch.setattr(
        db_mod.Base.metadata,
        "create_all",
        lambda **_kwargs: called.__setitem__("create_all", called["create_all"] + 1),
    )
    monkeypatch.setattr(
        "app.services.seed_ifrs_master.seed_if_empty",
        lambda _db: called.__setitem__("ifrs", called["ifrs"] + 1),
    )
    monkeypatch.setattr(
        "app.services.seed_ifrs_master.upsert_missing_master_lines",
        lambda _db: called.__setitem__("upsert", called["upsert"] + 1),
    )
    monkeypatch.setattr(
        "app.services.seed_industry_templates.seed_industry_templates",
        lambda _db: called.__setitem__("templates", called["templates"] + 1),
    )
    monkeypatch.setattr(
        "app.services.auth_service.ensure_seed_data",
        lambda: called.__setitem__("demo", called["demo"] + 1),
    )

    class _DummySession:
        def close(self):
            return None

    monkeypatch.setattr(db_mod, "SessionLocal", lambda: _DummySession())

    def _schema_touch(*_args, **_kwargs):
        raise AssertionError("init_db executed a startup ALTER/schema operation")

    monkeypatch.setattr(db_mod.engine, "connect", _schema_touch)
    monkeypatch.setattr(db_mod.engine, "begin", _schema_touch)
    db_mod.init_db()
    assert called == {"create_all": 0, "ifrs": 0, "upsert": 0, "templates": 0, "demo": 0}


def test_critical_migrations_staging_skip_before_schema_work(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("DATABASE_URL", BASELINE_N_URL)
    monkeypatch.setenv("ALLOW_STARTUP_SCHEMA_MUTATION", "true")

    import app.main as main_mod

    called = {"engine": 0}

    def _boom():
        called["engine"] += 1
        raise AssertionError("critical migrations touched the engine")

    monkeypatch.setattr(main_mod, "inspect", _boom)
    main_mod._run_critical_migrations()
    assert called["engine"] == 0


def test_caro_startup_seed_staging_writes_nothing(monkeypatch, sqlite_session):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("DATABASE_URL", BASELINE_N_URL)
    monkeypatch.setenv("ALLOW_REFERENCE_SEED", "true")

    import app.main as main_mod

    monkeypatch.setattr(main_mod, "SessionLocal", sqlite_session, raising=False)
    # _seed_reference_data imports SessionLocal from app.core.database
    monkeypatch.setattr("app.core.database.SessionLocal", sqlite_session)
    main_mod._seed_reference_data()
    assert _reference_counts(sqlite_session)["caro"] == 0


def test_development_explicit_reference_seed_writes(monkeypatch, sqlite_session):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("ALLOW_REFERENCE_SEED", "true")

    assert startup_guard.reference_seed_decision()[0] is True
    db = sqlite_session()
    try:
        added = seed_if_empty(db)
        seed_caro_clauses(db)
        templates = seed_industry_templates(db)
        assert added > 0
        assert templates > 0
        assert db.query(IFRSLineItemMaster).count() == added
        assert db.query(AuditCaroClause).count() > 0
        assert db.query(MappingTemplate).count() == templates
    finally:
        db.close()


def test_development_schema_mutation_requires_opt_in(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.delenv("ALLOW_STARTUP_SCHEMA_MUTATION", raising=False)
    assert startup_guard.schema_mutation_decision()[0] is False
    monkeypatch.setenv("ALLOW_STARTUP_SCHEMA_MUTATION", "true")
    assert startup_guard.schema_mutation_decision()[0] is True


def test_gulftax_startup_migrations_skip_baseline_n(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("DATABASE_URL", BASELINE_N_URL)
    monkeypatch.setenv("ALLOW_STARTUP_SCHEMA_MUTATION", "true")

    from app.modules.gulftax import ported_mount

    called = {"create_all": 0, "connect": 0}

    class _DummyBase:
        class metadata:
            @staticmethod
            def create_all(**_kwargs):
                called["create_all"] += 1

    class _DummyEngine:
        def connect(self):
            called["connect"] += 1
            raise AssertionError("GulfTax startup ALTER ran against Baseline N")

    monkeypatch.setattr(ported_mount, "_alias_ported_orm_modules", lambda: None)
    monkeypatch.setattr(ported_mount, "_ensure_database_url", lambda: None)
    monkeypatch.setitem(__import__("sys").modules, "database", type("database", (), {"engine": _DummyEngine(), "Base": _DummyBase})())
    ported_mount._run_migrations()
    assert called == {"create_all": 0, "connect": 0}
