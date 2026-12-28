"""Throwaway copy of the Supabase data API for tests: PostgreSQL + PostgREST, loaded with this repository's own
invoice schema. Loopback only, synthetic data only, own container names.

    python scripts/local_supabase_test_stack.py up      prints the settings the tests need
    python scripts/local_supabase_test_stack.py down    removes the two containers and their data
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NET, DB, REST = "finreport-sbtest", "finreport-sbtest-db", "finreport-sbtest-rest"
PORT = 55441
SECRET = "synthetic-test-stack-secret-with-32-plus-characters"  # this throwaway stack only
IMAGES = ("postgres:16", "public.ecr.aws/supabase/postgrest:v16.5")
SCHEMA = ["ap_invoice_full_schema.sql"]  # then every numbered migration, in order
PRELUDE = """
CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; CREATE ROLE service_role NOLOGIN BYPASSRLS;
CREATE SCHEMA auth;
CREATE TABLE auth.users (id uuid PRIMARY KEY, email text, raw_user_meta_data jsonb, raw_app_meta_data jsonb, created_at timestamptz);
CREATE FUNCTION auth.jwt() RETURNS jsonb LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('request.jwt.claims', true), '')::jsonb $$;
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$ SELECT (auth.jwt() ->> 'sub')::uuid $$;
CREATE SCHEMA storage;
CREATE TABLE storage.buckets (id text PRIMARY KEY, name text, public boolean);
CREATE TABLE storage.objects (id uuid, bucket_id text, name text);
"""
GRANTS = """
GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role;
NOTIFY pgrst, 'reload schema';
"""


def docker(*args: str, data: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], input=data, capture_output=True, text=True, encoding="utf-8", check=check)


def token(role: str) -> str:
    enc = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")  # noqa: E731
    body = enc(b'{"alg":"HS256","typ":"JWT"}') + b"." + enc(json.dumps({"role": role, "iss": "supabase", "exp": 4102444800}).encode())
    return (body + b"." + enc(hmac.new(SECRET.encode(), body, hashlib.sha256).digest())).decode()


def psql(sql: str) -> list[str]:
    r = docker("exec", "-i", DB, "psql", "-U", "postgres", "-q", "-f", "-", data=sql, check=False)
    return [x for x in r.stderr.splitlines() if "ERROR" in x]


def down() -> None:
    docker("rm", "-f", "-v", REST, DB, check=False)
    docker("network", "rm", NET, check=False)


def up() -> None:
    down()
    docker("network", "create", NET)
    docker("run", "-d", "--name", DB, "--network", NET, "-e", "POSTGRES_PASSWORD=synthetic", IMAGES[0])
    for _ in range(60):
        if docker("exec", DB, "pg_isready", "-h", "127.0.0.1", "-U", "postgres", check=False).returncode == 0:
            break
        time.sleep(0.5)
    errors = {"prelude": psql(PRELUDE)}
    numbered = sorted(p.name for p in (ROOT / "supabase" / "migrations").glob("[0-9]*.sql"))
    for name in SCHEMA + numbered:
        errors[name] = psql((ROOT / "supabase" / "migrations" / name).read_text(encoding="utf-8-sig"))
    psql(GRANTS)
    docker("run", "-d", "--name", REST, "--network", NET, "-p", f"127.0.0.1:{PORT}:3000",
           "-e", f"PGRST_DB_URI=postgres://postgres:synthetic@{DB}:5432/postgres", "-e", "PGRST_DB_SCHEMAS=public",
           "-e", "PGRST_DB_ANON_ROLE=anon", "-e", f"PGRST_JWT_SECRET={SECRET}", "-e", "PGRST_DB_MAX_ROWS=1000", IMAGES[1])
    for name, e in errors.items():
        for line in e:
            print(f"schema {name}: {line}", file=sys.stderr)
    print(f"SUPABASE_TEST_URL=http://127.0.0.1:{PORT}")
    print(f"SUPABASE_TEST_SERVICE_KEY={token('service_role')}")


if __name__ == "__main__":
    {"up": up, "down": down}[sys.argv[1]]()
