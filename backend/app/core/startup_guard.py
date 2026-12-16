"""Fail-closed guards for startup data writes and schema mutations.

Automatic writes are denied by default. Staging, production, RDS and Baseline N
identities are always denied. Development writes require an explicit opt-in.
"""

from __future__ import annotations

from urllib.parse import urlparse
import logging
import os

from app.core.config import settings

logger = logging.getLogger(__name__)

_OPT_IN = frozenset({"1", "true", "yes", "on"})
_DEV_ENVIRONMENTS = frozenset({"development", "dev", "local"})
_BLOCKED_ENVIRONMENTS = frozenset({"staging", "production", "prod"})
_LOCAL_DB_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_BLOCKED_DB_PORTS = frozenset({55433, 55434, 55435})
_BLOCKED_DB_NAMES = frozenset({
    "ap_slice1_staging",
    "ap_slice1_baseline_n",
    "ap_slice1_baseline_n_verify",
})


def current_environment() -> str:
    env = os.getenv("ENVIRONMENT")
    if env is None:
        env = settings.ENVIRONMENT
    return (env or "").strip().lower()


def current_database_url() -> str:
    return (os.getenv("DATABASE_URL") or settings.DATABASE_URL or "").strip()


def database_identity_allows_startup_write(database_url: str, purpose: str) -> tuple[bool, str]:
    raw = (database_url or "").strip()
    lowered = raw.lower()
    if not raw:
        return False, "DATABASE_URL is empty"
    if "rds.amazonaws.com" in lowered or ".rds." in lowered:
        return False, f"RDS database identity is not allowed for {purpose}"
    if lowered.startswith("sqlite:"):
        return True, "sqlite"
    parsed = urlparse(lowered.replace("postgresql+psycopg2://", "postgresql://", 1))
    host = (parsed.hostname or "").strip().lower()
    db_name = (parsed.path or "").lstrip("/").split("?")[0]
    port = parsed.port
    if port in _BLOCKED_DB_PORTS or db_name in _BLOCKED_DB_NAMES:
        return False, (
            f"database identity {host or 'unknown'}:{port or 'default'}/{db_name or 'unknown'} "
            f"is reserved for AP staging/Baseline N and cannot receive {purpose}"
        )
    if host in _LOCAL_DB_HOSTS:
        return True, host
    return False, f"non-local database host '{host or 'unknown'}'"


def controlled_write_decision(*, opt_in_env: str, purpose: str) -> tuple[bool, str]:
    environment = current_environment()
    database_url = current_database_url()
    opt_in = (os.getenv(opt_in_env) or "").strip().lower() in _OPT_IN

    if environment in _BLOCKED_ENVIRONMENTS:
        return False, f"ENVIRONMENT={environment} cannot invoke {purpose}"
    if environment not in _DEV_ENVIRONMENTS:
        return False, (
            f"ENVIRONMENT={environment or 'unset'} is not an explicit development "
            f"environment; {purpose} stays disabled"
        )
    if not opt_in:
        return False, f"{opt_in_env} is not enabled"
    allowed, identity_reason = database_identity_allows_startup_write(database_url, purpose)
    if not allowed:
        return False, identity_reason
    return True, f"explicit development opt-in for {purpose} ({identity_reason})"


def demo_seed_decision() -> tuple[bool, str]:
    return controlled_write_decision(opt_in_env="ALLOW_DEMO_SEED", purpose="demo seeding")


def reference_seed_decision() -> tuple[bool, str]:
    return controlled_write_decision(
        opt_in_env="ALLOW_REFERENCE_SEED",
        purpose="reference-data seeding",
    )


def schema_mutation_decision() -> tuple[bool, str]:
    return controlled_write_decision(
        opt_in_env="ALLOW_STARTUP_SCHEMA_MUTATION",
        purpose="startup schema mutation",
    )


def skip_unless_allowed(decision: tuple[bool, str], skipped_label: str) -> bool:
    allowed, reason = decision
    if allowed:
        return True
    msg = f"{skipped_label}: {reason}"
    logger.warning(msg)
    print(msg)
    return False
