from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    # App
    APP_NAME: str = "FinReport AI"
    VERSION: str = "1.0.0"
    DEBUG: bool = True
    ENVIRONMENT: str = "production"  # production | demo
    DEMO_TENANT_ID: str = "00000000-0000-4000-8000-000000000001"
    
    # Database — sqlite default so `uvicorn` starts without Postgres; override in .env for production
    DATABASE_URL: str = "sqlite:///./finreportai.db"

    # Supabase (optional for local; auth routes need real values)
    SUPABASE_URL: str = ""
    SUPABASE_KEY: str = ""
    # Prefer service role for backend writes (bypasses RLS). Falls back to SUPABASE_KEY.
    SUPABASE_SERVICE_ROLE_KEY: str = ""

    # Security — change in production
    SECRET_KEY: str = "dev-local-secret-key-replace-in-production-min-32-chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    
    # CORS — browser origins allowed to call the API (see main.py CORSMiddleware)
    BACKEND_CORS_ORIGINS: list = [
        "https://finreportai.com",
        "https://www.finreportai.com",
        "https://finreportaicommercial.vercel.app",
        "http://localhost:5173",
        "http://localhost:3000",
    ]
    # Production Vercel URL — appended to CORS in main.py (e.g. https://finreportai.vercel.app)
    FRONTEND_URL: str = ""

    # Expose FastAPI routes as MCP tools at /mcp (requires `fastapi-mcp` package)
    ENABLE_FASTAPI_MCP: bool = True

    # If set, only /mcp* requests must send header X-API-Key matching this value (other routes unchanged)
    CLIENT_API_KEY: str = ""

    # VAPI outbound (POST /api/voice/inbound-lead) — see https://docs.vapi.ai/calls/outbound-calling
    VAPI_API_KEY: str = ""
    NOVA_ASSISTANT_ID: str = ""
    VAPI_PHONE_NUMBER_ID: str = ""
    # Optional: n8n webhook URL to alert when VAPI call creation fails (e.g. email Manasa)
    INBOUND_LEAD_VAPI_FAILURE_WEBHOOK: str = ""

    # CFO Command Center — optional morning briefing (APScheduler)
    ENABLE_CFO_SCHEDULER: bool = False
    # Scheduled month-end closes (AI close command centre) — checks every 15 minutes
    ENABLE_CLOSE_SCHEDULER: bool = True
    # Finance agents: schedules are checked every 5 minutes. Agents stay off until enabled per company.
    ENABLE_AGENT_SCHEDULER: bool = True
    # SES email intake — poll S3 every N minutes (independent of CFO scheduler)
    ENABLE_SES_EMAIL_INTAKE: bool = False  # AWS decommissioned; opt in explicitly
    SES_EMAIL_INTAKE_INTERVAL_MINUTES: int = 5
    # Phase 4 Step 2 — recurring live GL sync (Tally / Zoho). Global kill
    # switch: off by default everywhere, including production, until
    # explicitly enabled. Even when on, nothing syncs for a given
    # connection unless that connection's own auto_sync flag is also set.
    ENABLE_ERP_GL_SCHEDULER: bool = False
    ERP_GL_SCHEDULER_TICK_MINUTES: int = 15
    CFO_BRIEFING_HOUR_LOCAL: int = 7
    CFO_BRIEFING_MINUTE: int = 0
    CFO_SCHEDULER_TZ: str = "UTC"
    CFO_BRIEFING_TENANT_IDS: str = "default"


settings = Settings()
