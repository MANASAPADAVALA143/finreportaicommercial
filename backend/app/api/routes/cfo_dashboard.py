from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session
from typing import Optional, Dict, Any
from datetime import datetime, timedelta
import random
import os
import pandas as pd
import json
import tempfile
from pathlib import Path
from app.core.company_access import require_company_access, require_workspace_level
from app.core.database import get_db
from app.core.tenant_scope import platform_admin, workspace_reader
from app.middleware.workspace import WorkspaceContext, validate_workspace
from app.services.cfo_metrics_calculator import CFOMetricsCalculator
from app.services.accounting_integrations import AccountingIntegrationFactory
from app.services.trial_balance_parser import TrialBalanceParser

router = APIRouter(prefix="/api/cfo", tags=["cfo-dashboard"], dependencies=[Depends(workspace_reader)])


def _private_copy(content: bytes, filename: str | None) -> str:
    """Write an upload to a private temp file (never a path derived from the client's filename)."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in (".csv", ".xlsx", ".xls"):
        suffix = ".csv"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(content)
        return tmp.name

# Path to financial data files (legacy sample-file path — not the posted UAE ledger)
JOURNAL_ENTRIES_PATH = "sample_journal_entries.csv"
TRIAL_BALANCE_PATH = "trial_balance.csv"

_NO_LIVE_DATA_DETAIL = (
    "CFO dashboard has no live data source. "
    "Upload a trial balance or journal file, or connect the posted ledger. "
    "Fabricated metrics are never returned."
)


def _load_dashboard_data(time_range: str) -> Dict[str, Any]:
    """There is no file-based source: sample files on disk are never served as company figures."""
    raise HTTPException(status_code=501, detail=_NO_LIVE_DATA_DETAIL)


def _live_dashboard(db: Session, ctx: WorkspaceContext, company_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """Posted-ledger dashboard for this workspace, or None when it has no records."""
    from app.services.cfo_live_statements_service import build_cfo_kpis
    from app.services.working_capital_service import build_working_capital

    cid = (company_id or "").strip() or None
    if cid:
        cid = require_company_access(db, ctx, cid, "read")
    wc = build_working_capital(db, tenant_id=ctx.workspace_id, company_id=cid)
    if not wc["data_quality"]["has_live_data"]:
        return None
    k = build_cfo_kpis(db, tenant_id=ctx.workspace_id, company_id=cid)
    return {
        "source": "LIVE_GL",
        "period": k["period"],
        "company_id": k["company_id"],
        **{key: k[key] for key in ("revenue", "expenses", "net_profit", "total_assets",
                                   "total_liabilities", "total_equity",
                                   "unmapped_balance", "balance_check")},
        "gross_margin": k["gross_margin_pct"],
        "cash_position": wc["cash_position"]["gl_balance"],
        "ar_outstanding": wc["ar"]["total"],
        "ap_outstanding": wc["ap"]["total"],
        "net_working_capital": wc["net_working_capital"],
        "nwc_ratio": wc["nwc_ratio"],
        "cash_runway_weeks": wc["cash_runway_weeks"],
        "alerts": wc["alerts"],
        "data_quality": wc["data_quality"],
    }


@router.get("/dashboard")
async def get_dashboard_data(
    time_range: str = Query("month", json_schema_extra={"enum": ["week", "month", "quarter", "year"]}),
    company_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(workspace_reader),
):
    """CFO dashboard from the posted ledger. 501 when there is nothing to show."""
    return _live_dashboard(db, ctx, company_id) or _load_dashboard_data(time_range)


_EXPORT_FIELDS = (
    ("Revenue", "revenue"), ("Expenses", "expenses"), ("Net profit", "net_profit"),
    ("Total assets", "total_assets"), ("Total liabilities", "total_liabilities"),
    ("Total equity", "total_equity"), ("Cash", "cash_position"), ("Receivables", "ar_outstanding"),
    ("Payables", "ap_outstanding"), ("Net working capital", "net_working_capital"),
)


@router.post("/export")
async def export_dashboard(
    format: str = Query(..., json_schema_extra={"enum": ["pdf", "excel", "csv"]}),
    time_range: str = Query("month"),
    company_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    ctx: WorkspaceContext = Depends(workspace_reader),
):
    """Export the posted-ledger dashboard. Fails closed when there is nothing to export."""
    if format not in ("csv", "excel", "pdf"):
        raise HTTPException(status_code=400, detail=f"Unsupported export format: {format}")
    data = _live_dashboard(db, ctx, company_id) or _load_dashboard_data(time_range)
    rows = [("Period", data["period"]), ("Source", "Posted ledger (AED)")]
    rows += [(label, data[key]) for label, key in _EXPORT_FIELDS]
    name = f"cfo-dashboard-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

    if format == "excel":
        import io
        from openpyxl import Workbook
        book = Workbook()
        for row in rows:
            book.active.append(list(row))
        book.active.column_dimensions["A"].width = 24
        book.active.column_dimensions["B"].width = 20
        buf = io.BytesIO()
        book.save(buf)
        body, ext = buf.getvalue(), "xlsx"
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        sep, ext, media = (",", "csv", "text/csv") if format == "csv" else (": ", "txt", "text/plain")
        body = "\n".join(f"{label}{sep}{value}" for label, value in rows)
    return Response(content=body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{name}.{ext}"'})


@router.get("/insights")
async def get_ai_insights():
    """AI insights require a live ledger-backed source — never return fabricated figures."""
    raise HTTPException(status_code=501, detail=_NO_LIVE_DATA_DETAIL)

@router.post("/forecast")
async def generate_forecast(
    period: str = Query("quarter", json_schema_extra={"enum": ["month", "quarter", "year"]}),
    type: str = Query("cash_flow", json_schema_extra={"enum": ["cash_flow", "revenue", "expenses"]}),
    ctx: WorkspaceContext = Depends(validate_workspace),
    db: Session = Depends(get_db),
):
    """
    Generate financial forecast using AI/ML models
    
    This would use:
    - Historical data analysis
    - Time series forecasting (ARIMA, Prophet)
    - Amazon Nova for insights
    """
    
    require_workspace_level(db, ctx, "write")
    # Generate mock forecast data
    base_value = 328000 if type == "revenue" else 234000
    forecast_periods = {
        "month": 1,
        "quarter": 3,
        "year": 12
    }
    
    periods = forecast_periods[period]
    forecast_data = []
    
    for i in range(periods):
        # Simulate trend
        growth_rate = random.uniform(0.02, 0.08)
        value = base_value * (1 + growth_rate * (i + 1))
        
        forecast_data.append({
            "period": i + 1,
            "value": round(value, 2),
            "lower_bound": round(value * 0.9, 2),
            "upper_bound": round(value * 1.1, 2),
            "confidence": random.uniform(0.75, 0.95)
        })
    
    # The figures above are random placeholders, so they are labelled as demo data and
    # are not written to agent memory, where the Command Center brief would present them
    # as a real forecast. Ledger-based projections live in /api/ai-cfo (forecast_impact).
    return {
        "success": True,
        "demo": True,
        "data_notice": "Illustrative demo figures generated at random, not a forecast of your ledger.",
        "forecast_type": type,
        "period": period,
        "data": forecast_data,
        "overall_confidence": 0.85,
        "trend": "increasing" if type == "revenue" else "stable",
        "generated_at": datetime.now().isoformat()
    }

@router.get("/metrics")
async def get_key_metrics():
    """Key metrics require a live data source — never return fabricated figures."""
    raise HTTPException(status_code=501, detail=_NO_LIVE_DATA_DETAIL)

@router.post("/chat")
async def cfo_ai_chat(query: str):
    """CFO chat requires a ledger-backed assistant — never invent monetary answers."""
    raise HTTPException(status_code=501, detail=_NO_LIVE_DATA_DETAIL)

@router.post("/upload/trial-balance")
async def upload_trial_balance(file: UploadFile = File(...)):
    """
    Upload Trial Balance (CSV or Excel) to calculate CFO dashboard metrics
    
    Accepts: CSV, XLSX, XLS files
    Returns: Calculated dashboard metrics
    
    Expected columns:
    - Account Code (or Account_Code)
    - Account Name (or Account_Name)
    - Account Type (or Account_Type): Asset, Liability, Equity, Revenue, Expense
    - Debit
    - Credit
    """
    
    try:
        content = await file.read()
        temp_path = _private_copy(content, file.filename)
        try:
            from app.core.aws_config import upload_to_s3
            upload_to_s3(content, file.filename, folder="trial-balance", country="UAE")
        except Exception:
            pass  # S3 save is non-critical — processing continues from memory

        # Calculate metrics from uploaded trial balance
        parser = TrialBalanceParser(temp_path)
        metrics = parser.calculate_dashboard_metrics()

        os.remove(temp_path)
        
        return {
            "success": True,
            "message": f"Successfully processed Trial Balance: {file.filename}",
            "data": metrics,
            "file_type": "trial_balance"
        }
    
    except Exception as e:
        # Clean up temp file if it exists
        if 'temp_path' in locals() and os.path.exists(temp_path):
            os.remove(temp_path)
        
        raise HTTPException(status_code=400, detail=f"Error processing Trial Balance: {str(e)}")

@router.post("/upload/journal-entries")
async def upload_journal_entries(file: UploadFile = File(...)):
    """
    Upload journal entries (CSV or Excel) to calculate CFO dashboard metrics
    
    Accepts: CSV, XLSX, XLS files
    Returns: Calculated dashboard metrics
    """
    
    try:
        content = await file.read()
        temp_path = _private_copy(content, file.filename)
        try:
            from app.core.aws_config import upload_to_s3
            upload_to_s3(content, file.filename, folder="trial-balance", country="UAE")
        except Exception:
            pass  # S3 save is non-critical — processing continues from memory

        # Calculate metrics from uploaded file
        calculator = CFOMetricsCalculator(temp_path)
        metrics = calculator.calculate_all_metrics(time_range="month")
        
        # Clean up temp file
        os.remove(temp_path)
        
        return {
            "success": True,
            "message": f"Successfully processed {file.filename}",
            "data": metrics,
            "file_type": "journal_entries"
        }
    
    except Exception as e:
        # Clean up temp file if it exists
        if 'temp_path' in locals() and os.path.exists(temp_path):
            os.remove(temp_path)
        
        raise HTTPException(status_code=400, detail=f"Error processing file: {str(e)}")

@router.post("/upload/financial-summary")
async def upload_financial_summary(file: UploadFile = File(...)):
    """
    Upload financial summary (JSON, CSV, or Excel)
    
    Expected format:
    - JSON: Complete dashboard data structure
    - CSV/Excel: Financial summary with columns: metric, value, date
    """
    
    try:
        content = await file.read()
        try:
            from app.core.aws_config import upload_to_s3
            upload_to_s3(content, file.filename, folder="trial-balance", country="UAE")
        except Exception:
            pass  # S3 save is non-critical — processing continues from memory

        if file.filename.endswith('.json'):
            # Parse JSON directly
            data = json.loads(content)
            return {
                "success": True,
                "message": "Financial summary uploaded successfully",
                "data": data
            }
        
        elif file.filename.endswith(('.csv', '.xlsx', '.xls')):
            temp_path = _private_copy(content, file.filename)

            # Read with pandas
            if file.filename.endswith('.csv'):
                df = pd.read_csv(temp_path)
            else:
                df = pd.read_excel(temp_path)
            
            # Convert to dashboard format
            # Expected columns: metric, value, date
            dashboard_data = _convert_summary_to_dashboard(df)
            
            os.remove(temp_path)
            
            return {
                "success": True,
                "message": "Financial summary processed successfully",
                "data": dashboard_data
            }
        
        else:
            raise HTTPException(status_code=400, detail="Unsupported file format. Use JSON, CSV, or Excel")
    
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error processing file: {str(e)}")

@router.post("/connect/accounting-software")
async def connect_accounting_software(
    platform: str = Query(..., json_schema_extra={"enum": ["quickbooks", "xero"]}),
    access_token: str = Query(...),
    company_id: Optional[str] = Query(None),
    _admin: WorkspaceContext = Depends(platform_admin),
):
    """
    Connect to accounting software (QuickBooks, Xero, etc.)
    
    Parameters:
    - platform: "quickbooks" or "xero"
    - access_token: OAuth access token
    - company_id: Company/Tenant ID (required for QuickBooks)
    """
    
    try:
        # Set environment variables for the integration
        if platform == "quickbooks":
            os.environ["QUICKBOOKS_ACCESS_TOKEN"] = access_token
            os.environ["QUICKBOOKS_COMPANY_ID"] = company_id or ""
        elif platform == "xero":
            os.environ["XERO_ACCESS_TOKEN"] = access_token
            os.environ["XERO_TENANT_ID"] = company_id or ""
        
        # Get integration
        integration = AccountingIntegrationFactory.get_integration(platform)
        
        # Fetch data
        dashboard_data = integration.get_dashboard_data(time_range="month")
        
        return {
            "success": True,
            "message": f"Successfully connected to {platform.title()}",
            "data": dashboard_data
        }
    
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Connection failed: {str(e)}")

@router.get("/data-sources")
async def get_available_data_sources():
    """
    Get list of available data sources and their status
    """
    
    sources = []
    
    # Check journal entries file
    if os.path.exists(JOURNAL_ENTRIES_PATH):
        sources.append({
            "type": "journal_entries",
            "name": "Journal Entries CSV",
            "status": "connected",
            "file": JOURNAL_ENTRIES_PATH,
            "last_updated": datetime.fromtimestamp(os.path.getmtime(JOURNAL_ENTRIES_PATH)).isoformat()
        })
    
    # Check QuickBooks connection
    if os.getenv("QUICKBOOKS_ACCESS_TOKEN"):
        sources.append({
            "type": "quickbooks",
            "name": "QuickBooks Online",
            "status": "connected",
            "company_id": os.getenv("QUICKBOOKS_COMPANY_ID")
        })
    
    # Check Xero connection
    if os.getenv("XERO_ACCESS_TOKEN"):
        sources.append({
            "type": "xero",
            "name": "Xero",
            "status": "connected",
            "tenant_id": os.getenv("XERO_TENANT_ID")
        })
    
    return {
        "sources": sources,
        "primary_source": sources[0]["type"] if sources else None,
        "data_notice": (
            None
            if sources
            else "No connected data source. Fabricated demo metrics are disabled."
        ),
    }

def _convert_summary_to_dashboard(df: pd.DataFrame) -> Dict[str, Any]:
    """Convert financial summary DataFrame to dashboard format"""
    
    # This is a helper function to convert uploaded CSV/Excel to dashboard format
    # Expected columns: metric, value, date (optional)
    
    dashboard_data = {
        "healthScore": {"overall": 0, "trend": 0, "breakdown": {}},
        "cash": {"current": 0, "trend": 0, "runway": 0, "history": []},
        "revenue": {"monthly": 0, "arr": 0, "growth": 0, "history": []},
        "expenses": {"monthly": 0, "trend": 0, "categories": []},
        "insights": [],
        "alerts": [],
        "recentActivity": [],
        "recommendations": [],
        "ratios": {}
    }
    
    # Parse DataFrame and populate dashboard_data
    for _, row in df.iterrows():
        metric = row.get('metric', '').lower()
        value = row.get('value', 0)
        
        if 'cash' in metric:
            dashboard_data['cash']['current'] = float(value)
        elif 'revenue' in metric:
            dashboard_data['revenue']['monthly'] = float(value)
        elif 'expense' in metric:
            dashboard_data['expenses']['monthly'] = float(value)
    
    return dashboard_data
