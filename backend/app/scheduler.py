import json
from datetime import datetime
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import inspect, text

from app.core.config import settings
from app.core.database import SessionLocal

scheduler = AsyncIOScheduler()
_ses_scheduler_started = False


async def run_ses_email_intake_job():
    """Poll SES S3 bucket for new invoice emails."""
    try:
        from app.services.ap_ses_intake_service import process_pending_emails

        result = await process_pending_emails(limit=20)
        print(
            f"[{datetime.now()}] SES email intake: "
            f"processed={result.get('processed')} invoices={result.get('invoices_created')}"
        )
    except Exception as exc:
        print(f"SES email intake job error: {exc}")


def setup_ses_intake_scheduler():
    """Start SES poll every N minutes (independent of CFO scheduler flag)."""
    global _ses_scheduler_started
    if not settings.ENABLE_SES_EMAIL_INTAKE:
        return None
    from app.core.aws_config import aws_configured

    if not aws_configured():
        print("SES email intake scheduler not started: AWS credentials not configured")
        return None
    minutes = max(1, int(settings.SES_EMAIL_INTAKE_INTERVAL_MINUTES or 5))
    if not scheduler.running:
        scheduler.configure(timezone=settings.CFO_SCHEDULER_TZ)
        scheduler.start()
    scheduler.add_job(
        run_ses_email_intake_job,
        IntervalTrigger(minutes=minutes),
        id="ses_email_intake",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    _ses_scheduler_started = True
    print(f"SES email intake scheduler started (every {minutes} min)")
    return scheduler


async def run_close_schedules_job():
    """Start any scheduled month-end closes that are due (each month is claimed once across instances)."""
    import asyncio

    from app.services.ai_close.scheduling import run_due_schedules

    try:
        started = await asyncio.to_thread(run_due_schedules, SessionLocal)
        if started:
            print(f"[{datetime.now()}] Scheduled month-end closes started: runs {started}")
    except Exception as exc:
        print(f"Scheduled close job error: {exc}")


def setup_close_scheduler():
    """Check close schedules every 15 minutes (independent of the CFO scheduler flag)."""
    if not settings.ENABLE_CLOSE_SCHEDULER:
        return None
    if not scheduler.running:
        scheduler.configure(timezone=settings.CFO_SCHEDULER_TZ)
        scheduler.start()
    scheduler.add_job(
        run_close_schedules_job,
        IntervalTrigger(minutes=15),
        id="ai_close_schedules",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    print("Month-end close scheduler started (every 15 min)")
    return scheduler


async def run_agent_schedules_job():
    """Start scheduled finance agents that are due (each time is claimed once across instances)."""
    import asyncio

    from app.services.agent_framework.triggers import run_due

    try:
        started = await asyncio.to_thread(run_due, SessionLocal)
        if started:
            print(f"[{datetime.now()}] Scheduled agents started: runs {started}")
    except Exception as exc:
        print(f"Scheduled agents job error: {exc}")


def setup_agent_scheduler():
    if not settings.ENABLE_AGENT_SCHEDULER:
        return None
    if not scheduler.running:
        scheduler.configure(timezone=settings.CFO_SCHEDULER_TZ)
        scheduler.start()
    scheduler.add_job(run_agent_schedules_job, IntervalTrigger(minutes=5), id="agent_schedules",
                      replace_existing=True, max_instances=1, coalesce=True)
    return scheduler


async def run_erp_gl_sync_job():
    """Phase 4 Step 2 — tick for the recurring live GL sync (Tally / Zoho).
    Claims and runs whatever connections are due; a no-op tick (nothing due,
    or the feature is on but no connection has auto_sync enabled) is the
    common case and logs nothing."""
    from app.services.erp_gl_scheduler_service import run_due_erp_gl_syncs

    db = SessionLocal()
    try:
        result = await run_due_erp_gl_syncs(db)
        if result["synced"]:
            print(f"[{datetime.now()}] Scheduled GL sync: {result['synced']} connection(s) synced")
    except Exception as exc:
        print(f"Scheduled GL sync job error: {exc}")
    finally:
        db.close()


def setup_erp_gl_scheduler():
    """Off by default (settings.ENABLE_ERP_GL_SCHEDULER); even when on, a
    given connection only syncs if its own auto_sync flag is set."""
    if not settings.ENABLE_ERP_GL_SCHEDULER:
        return None
    if not scheduler.running:
        scheduler.configure(timezone=settings.CFO_SCHEDULER_TZ)
        scheduler.start()
    minutes = max(1, int(settings.ERP_GL_SCHEDULER_TICK_MINUTES or 15))
    scheduler.add_job(
        run_erp_gl_sync_job,
        IntervalTrigger(minutes=minutes),
        id="erp_gl_sync",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    print(f"ERP GL sync scheduler started (checking every {minutes} min)")
    return scheduler


def _row_to_dict(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    if mapping is not None:
        return dict(mapping)
    if isinstance(row, dict):
        return row
    return {}


def _table_exists(db, table_name: str) -> bool:
    try:
        return bool(db.bind and inspect(db.bind).has_table(table_name))
    except Exception:
        return False


def _has_agentic_runs_schema(db) -> bool:
    try:
        cols = {c.get("name") for c in inspect(db.bind).get_columns("agent_runs")}
        required = {"agent_name", "insight", "urgency", "created_at", "tenant_id"}
        return required.issubset(cols)
    except Exception:
        return False


_WORKSPACE_COLUMNS = ("workspace_id", "tenant_id")


def _latest_row_per_workspace(db, table: str) -> dict[str, dict[str, Any]]:
    """Newest row for each workspace. Tables without a workspace column yield nothing."""
    try:
        cols = {c.get("name") for c in inspect(db.bind).get_columns(table)}
    except Exception:
        return {}
    ws_col = next((c for c in _WORKSPACE_COLUMNS if c in cols), None)
    if ws_col is None or "created_at" not in cols:
        print(f"{table}: no workspace column; scheduled agent skipped")
        return {}
    rows = db.execute(
        text(f"SELECT * FROM {table} WHERE {ws_col} IS NOT NULL AND {ws_col} <> '' ORDER BY created_at DESC")
    ).fetchall()
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        data = _row_to_dict(row)
        latest.setdefault(str(data[ws_col]), data)
    return latest


async def _run_daily_agent(db, agent: str, table: str) -> list[dict[str, Any]]:
    """Run `agent` once per workspace on that workspace's newest `table` row, with per-workspace memory."""
    if not _table_exists(db, table):
        print(f"{agent} agent skipped: {table} table not found")
        return []
    insights: list[dict[str, Any]] = []
    for workspace_id, current_data in _latest_row_per_workspace(db, table).items():
        key = f"{agent}:{workspace_id}"
        try:
            from app.agents.intelligence import generate_insight
            from app.agents.memory import read_agent_memory, store_agent_run, update_agent_memory
            history = await read_agent_memory(key, db)
            insight = await generate_insight(agent, current_data, history)
            await update_agent_memory(key, current_data, db)
            await store_agent_run(key, current_data, current_data, insight, db, tenant_id=workspace_id)
            insights.append(insight)
        except Exception as exc:
            print(f"{agent} agent error for workspace {workspace_id}: {exc}")
    return insights


async def run_variance_agent(db) -> list[dict[str, Any]]:
    """Autonomous variance analysis on each workspace's latest FP&A result.

    Red insights surface in that workspace's brief; the global WhatsApp/email
    alert channel is not used because it reaches a single recipient for all tenants.
    """
    try:
        return await _run_daily_agent(db, "fpa_variance", "fpa_results")
    except Exception as exc:
        print(f"Variance agent error: {exc}")
        return []


async def run_forecast_agent(db) -> list[dict[str, Any]]:
    """Forecast update on each workspace's latest forecast output."""
    try:
        return await _run_daily_agent(db, "fpa_forecast", "forecast_results")
    except Exception as exc:
        print(f"Forecast agent error: {exc}")
        return []


async def run_recurring_invoices_job():
    """Generate draft AR invoices from due recurring templates (all tenants)."""
    from datetime import date

    from app.services.recurring_invoice_service import generate_due_invoices_all_tenants

    db = SessionLocal()
    try:
        result = generate_due_invoices_all_tenants(db, date.today())
        print(
            f"[{datetime.now()}] Recurring invoices: "
            f"{result.get('generated_count', 0)} generated across "
            f"{result.get('tenant_count', 0)} tenant(s)"
        )
    except Exception as exc:
        print(f"Recurring invoices job error: {exc}")
    finally:
        db.close()


async def run_daily_watchdog():
    """Master orchestrator for scheduled daily runs."""
    db = SessionLocal()
    try:
        print(f"[{datetime.now()}] Daily watchdog started")
        alerts = await run_variance_agent(db) + await run_forecast_agent(db)
        red_alerts = [a for a in alerts if a.get("urgency") == "red"]
        if red_alerts:
            print(f"RED ALERTS: {len(red_alerts)}")
        print(f"[{datetime.now()}] Daily watchdog complete")
    except Exception as exc:
        print(f"Watchdog error: {exc}")
    finally:
        db.close()


def _runs_by_workspace(db, days: int = 30) -> dict[str, dict[str, Any]]:
    """Latest insight per agent for each workspace. Runs without a tenant_id are never included."""
    since = f"datetime('now', '-{int(days)} day')" if db.bind.dialect.name == "sqlite" else f"NOW() - INTERVAL '{int(days)} days'"
    runs = db.execute(
        text(
            f"""
            SELECT tenant_id, agent_name, insight
            FROM agent_runs
            WHERE tenant_id IS NOT NULL AND tenant_id <> '' AND created_at > {since}
            ORDER BY created_at DESC
            """
        )
    ).fetchall()

    by_workspace: dict[str, dict[str, Any]] = {}
    for run in runs:
        row = _row_to_dict(run)
        name = str(row.get("agent_name") or "").split(":")[0]
        results = by_workspace.setdefault(row["tenant_id"], {})
        if not name or name in results:
            continue
        insight_value = row.get("insight")
        if isinstance(insight_value, str):
            try:
                insight_value = json.loads(insight_value)
            except json.JSONDecodeError:
                insight_value = {"note": insight_value}
        results[name] = insight_value
    return by_workspace


async def run_board_pack_agent() -> list[str]:
    """Generate one monthly board pack per workspace from that workspace's runs only."""
    db = SessionLocal()
    generated: list[str] = []
    try:
        if not _has_agentic_runs_schema(db):
            print("Board pack agent skipped: agent_runs schema not ready")
            return generated
        by_workspace = _runs_by_workspace(db)
    except Exception as exc:
        print(f"Board pack error: {exc}")
        return generated
    finally:
        db.close()

    stamp = datetime.now().strftime("%Y_%m")
    for workspace_id, all_results in by_workspace.items():
        try:
            from app.agents.intelligence import generate_board_pack_content
            from app.board_pack_generator import generate_pdf
            content = await generate_board_pack_content(all_results)
            pdf_path = await generate_pdf(content, f"board_pack_{workspace_id}_{stamp}.pdf")
            generated.append(pdf_path)
            print(f"Board pack generated for workspace {workspace_id}: {pdf_path}")
        except Exception as exc:
            print(f"Board pack error for workspace {workspace_id}: {exc}")
    return generated


def setup_scheduler():
    """Configure all scheduled jobs."""
    if not scheduler.running:
        scheduler.configure(timezone=settings.CFO_SCHEDULER_TZ)

    scheduler.add_job(
        run_daily_watchdog,
        CronTrigger(hour=6, minute=0),
        id="daily_watchdog",
        replace_existing=True,
    )
    scheduler.add_job(
        run_daily_watchdog,
        CronTrigger(day_of_week="mon", hour=7, minute=0),
        id="weekly_forecast",
        replace_existing=True,
    )
    scheduler.add_job(
        run_board_pack_agent,
        CronTrigger(day=1, hour=8, minute=0),
        id="monthly_board_pack",
        replace_existing=True,
    )
    scheduler.add_job(
        run_recurring_invoices_job,
        CronTrigger(hour=4, minute=0, timezone="UTC"),
        id="recurring_ar_invoices",
        replace_existing=True,
    )
    return scheduler
