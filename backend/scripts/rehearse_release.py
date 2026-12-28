"""Rehearses release/038_039 on a throwaway copy of the staging database, using Supabase's own PostgreSQL and API images.

    python scripts/rehearse_release.py

Reads staging (55434) once with pg_dump; everything else happens in containers that are removed at the end.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from local_supabase_test_stack import IMAGES, SECRET, token  # noqa: E402
from release_backup import IMAGE, PW, RELEASE, docker, dump, fingerprint_of, psql, restore, start, verify  # noqa: E402

DB, API, STAGING = "finreport-rehearsal-db", "finreport-rehearsal-api", "ap-slice1-baseline-n-build"
BACKEND = Path(__file__).resolve().parents[1]
NEW = ["uae_cash_allocations", "agent_configs", "agent_executions", "agent_execution_tools", "agent_findings", "agent_approvals", "agent_triggers"]
failed = 0


def check(what: str, ok: bool, detail: object = "") -> None:
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}" + (f"  [{str(detail)[:300]}]" if detail != "" and not ok else ""), flush=True)


def step(name: str) -> subprocess.CompletedProcess:
    return psql(DB, (RELEASE / name).read_text(encoding="utf-8"))


def sql(text: str, user: str = "postgres") -> str:
    r = psql(DB, text, user)
    return r.stdout.decode().strip() if r.returncode == 0 else "ERROR " + r.stderr.decode(errors="replace").strip()


def alembic(*args: str) -> str:
    """Empty on success, otherwise the error."""
    env = {**os.environ, "DATABASE_URL": f"postgresql+psycopg2://postgres:{PW}@127.0.0.1:55442/postgres", "ENVIRONMENT": "staging"}
    r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env, capture_output=True)
    return "" if r.returncode == 0 else r.stderr.decode(errors="replace")[-2000:]


def api(role: str, method: str, path: str, body: dict | None = None) -> int:
    req = urllib.request.Request(f"http://127.0.0.1:55443/{path}", method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {token(role)}", "Content-Type": "application/json"})
    try:
        return urllib.request.urlopen(req, timeout=10).status
    except urllib.error.HTTPError as e:
        return e.code


def prints() -> dict[str, str]:
    time.sleep(1.2)  # write counters are reported with a short delay
    return dict(x.split("|", 1) for x in step("3_fingerprint.sql").stdout.decode().split("\n") if "|" in x)


def level() -> str:
    return sql("select string_agg(version_num, ',') from alembic_version")


def new_tables() -> int:
    return int(sql(f"select count(*) from pg_tables where schemaname='public' and tablename = any(array{NEW})"))


def customer(n: int) -> dict:
    return {"id": f"REH-{n}", "tenant_id": "REH", "name": "Rehearsal"}


def main() -> None:
    t0 = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "staging.dump"
        # Staging's own pg_dump: its catalogue holds a non-standard column option that newer versions export and no server accepts.
        with src.open("wb") as f:
            docker("exec", STAGING, "pg_dump", "-U", "baselinen", "-d", "ap_slice1_baseline_n", "-n", "public", "-Fc", stdout=f, check=True)
        start(DB, "-p", "127.0.0.1:55442:5432", "-p", "127.0.0.1:55443:3000")
        notes = [e for e in restore(src, DB) if 'schema "public" already exists' not in e]
        check("staging copy restored", not notes, notes[:3])
        sql(f"alter role authenticator password '{PW}'", "supabase_admin")
        docker("run", "-d", "--name", API, "--network", f"container:{DB}", "-e", f"PGRST_DB_URI=postgres://authenticator:{PW}@127.0.0.1:5432/postgres",
               "-e", "PGRST_DB_SCHEMAS=public", "-e", "PGRST_DB_ANON_ROLE=anon", "-e", f"PGRST_JWT_SECRET={SECRET}", IMAGES[1])
        # Put the copy where production should be: at 037, with the browser lockdown of supabase/migrations/068.
        check("copy moved back to 037", alembic("downgrade", "037_ap_settlement_je_uniqueness") == "" and level().startswith("037"))
        sql("do $$ declare t text; begin for t in select tablename from pg_tables where schemaname='public' loop "
            "execute format('alter table public.%I enable row level security', t); execute format('revoke all on public.%I from anon, authenticated', t); end loop; end $$")

        rows = [x.split("|") for x in step("1_check.sql").stdout.decode().strip().split("\n")]
        check("check script: nothing says STOP on a ready database", len(rows) == 11 and all(r[2] != "STOP" for r in rows), rows)
        sql("alter table alembic_version rename to av_hidden")
        r = step("1_check.sql").stdout.decode()
        check("check script: reports a missing migration history", "1|Migration level|STOP|No migration history" in r, r)
        sql("alter table av_hidden rename to alembic_version")
        check("apply refuses while writes are not frozen", b"not frozen" in step("4_apply.sql").stderr and level().startswith("037") and new_tables() == 0)

        for _ in range(40):
            if api("service_role", "GET", "uae_customers?limit=1") == 200:
                break
            time.sleep(0.5)
        check("before the freeze the API can write", api("service_role", "POST", "uae_customers", customer(1)) == 201)
        old = subprocess.Popen(["docker", "exec", "-i", "-e", f"PGPASSWORD={PW}", DB, "psql", "-h", "127.0.0.1", "-U", "postgres", "-v", "ON_ERROR_STOP=1"],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        old.stdin.write(b"select 1;\n"); old.stdin.flush(); time.sleep(0.7)
        access = sql("select nspacl::text from pg_namespace where nspname='public'")

        check("freeze runs", step("2_freeze.sql").returncode == 0)
        out = old.communicate(b"insert into uae_customers(id,tenant_id,name) values('REH-old','REH','x');\n", timeout=20)[0]
        check("frozen: a connection opened earlier cannot write", b"INSERT 0 1" not in out, out)
        check("frozen: the backend's login cannot write", "read-only" in sql("insert into uae_customers(id,tenant_id,name) values('REH-2','REH','x')"))
        codes = {role: api(role, "POST", "uae_customers", customer(3)) for role in ("anon", "authenticated", "service_role")}
        check("frozen: the Supabase API cannot write for any role", all(c >= 400 for c in codes.values()), codes)
        before = prints()
        check("ledger can still be read and compared", int(before["Journal lines"]) > 10000 and before["Total debits"] == before["Total credits"], before)

        # Failure of the last step of 039, after 038 has already run.
        clash = 'relation "agent_triggers" already exists'
        rw = "set default_transaction_read_only = off; "
        sql(rw + "create table agent_triggers(x int)")
        r = step("4_apply.sql")
        check("039 fails after 038: the release script undoes both", clash.encode() in r.stderr and level().startswith("037") and new_tables() == 1, r.stderr[-200:])
        sql(rw + "alter database postgres reset default_transaction_read_only")
        check("039 fails after 038: one Alembic command undoes both", clash in alembic("upgrade", "039_agent_framework") and level().startswith("037") and new_tables() == 1)
        ok = alembic("upgrade", "038_ar_cash_allocations") == "" and clash in alembic("upgrade", "039_agent_framework")
        check("039 fails after 038 as separate commands: stops cleanly at 038", ok and level().startswith("038") and new_tables() == 2)
        sql("drop table agent_triggers")
        check("...and 039 can simply be run again", alembic("upgrade", "039_agent_framework") == "" and level().startswith("039") and new_tables() == 7)
        alembic("downgrade", "037_ap_settlement_je_uniqueness")
        step("2_freeze.sql")
        check("nothing in the existing tables changed through all of this", prints() == before, [before, prints()])

        started = time.time()
        r = step("4_apply.sql")
        check("release applies: at 039, 7 tables, closed to browsers", b"039_agent_framework|7|t" in r.stdout, r.stdout + r.stderr)
        took = time.time() - started
        check("fingerprint identical after applying", prints() == before)
        step("6_unfreeze.sql")
        seen = {t: (api("anon", "GET", t), api("authenticated", "GET", t)) for t in NEW}
        check("browsers cannot read any new table", all(c >= 400 for pair in seen.values() for c in pair), seen)
        sql("create table reh_open(id int)")
        time.sleep(0.5); sql("notify pgrst, 'reload schema'"); time.sleep(1.5)
        print(f"INFO  without that protection a new table answers a browser with HTTP {api('anon', 'GET', 'reh_open')}")
        sql("drop table reh_open")
        step("2_freeze.sql")
        r = step("5_rollback.sql")
        check("rollback returns to 037 and removes the 7 tables", r.returncode == 0 and level().startswith("037") and new_tables() == 0, r.stderr)
        check("fingerprint identical after rollback", prints() == before)
        step("4_apply.sql")
        sql(rw + "insert into agent_configs(workspace_id,company_id,agent_key) values('REH','REH','x')")
        r = step("5_rollback.sql")
        check("rollback refuses once records exist", b"would be lost" in r.stderr and new_tables() == 7, r.stderr)
        step("6_unfreeze.sql")
        check("unfreeze restores the original access", set(re.findall(r"[\w]*=[UC*]+/\w+", sql("select nspacl::text from pg_namespace where nspname='public'"))) == set(re.findall(r"[\w]*=[UC*]+/\w+", access)),
              [access, sql("select nspacl::text from pg_namespace where nspname='public'")])
        check("after the unfreeze the API and the backend can write", api("service_role", "POST", "uae_customers", customer(4)) == 201
              and "ERROR" not in sql("insert into uae_customers(id,tenant_id,name) values('REH-5','REH','x')"))

        where = ("127.0.0.1", 5432, "postgres", PW, "postgres", f"container:{DB}")
        expected, path = fingerprint_of(*where), Path(tmp) / "backup.dump"
        dump(path, *where)
        diff = verify(path, expected)
        check("backup restores into a new Supabase database with every row and checksum", diff == [], diff)
        print(f"INFO  apply took {took:.1f}s; rehearsal took {time.time() - t0:.0f}s; image {IMAGE.rsplit('/', 1)[1]}")


if __name__ == "__main__":
    try:
        main()
    finally:
        docker("rm", "-f", "-v", API, DB)
    sys.exit(1 if failed else 0)
