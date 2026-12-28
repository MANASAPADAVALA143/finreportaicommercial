"""Backs up the production database's own tables and proves that the backup can be restored.

    python scripts/release_backup.py [folder]

Asks for the Supabase connection string without showing it (Dashboard > Connect > Session pooler). It is kept in
memory only. Reads production; writes nothing to it. Then restores the file into a throwaway local copy and compares
every table. Needs Docker Desktop. The file holds real financial data: store it encrypted and never in git.
It covers the `public` schema. Sign-in accounts and stored files are only in Supabase's own backup.
"""
from __future__ import annotations

import getpass
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

IMAGE = "public.ecr.aws/supabase/postgres:17.11.0.006"
RELEASE = Path(__file__).resolve().parents[1] / "release" / "038_039"
VERIFY = "finreport-backup-check"
PW = "synthetic-local-only"


def docker(*args: str, env: dict | None = None, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], env={**os.environ, **(env or {})}, capture_output="stdout" not in kw, **kw)


def start(name: str, *extra: str) -> None:
    """A local PostgreSQL exactly as Supabase ships it, reachable from this computer only."""
    docker("rm", "-f", "-v", name)
    docker("run", "-d", "--name", name, "-e", f"POSTGRES_PASSWORD={PW}", *extra, IMAGE, check=True)
    ready = 0
    for _ in range(120):  # the image restarts once while it sets itself up
        ready = ready + 1 if docker("exec", "-e", f"PGPASSWORD={PW}", name, "psql", "-h", "127.0.0.1", "-U", "postgres", "-c", "select 1").returncode == 0 else 0
        if ready >= 4:
            return
        time.sleep(0.5)
    raise SystemExit("The local database did not start")


def psql(name: str, sql: str, user: str = "postgres") -> subprocess.CompletedProcess:
    return docker("exec", "-i", "-e", f"PGPASSWORD={PW}", name, "psql", "-h", "127.0.0.1", "-U", user, "-d", "postgres",
                  "-v", "ON_ERROR_STOP=1", "-qAt", "-F", "|", input=sql.encode())


def dump(path: Path, host: str, port: int, user: str, password: str, db: str, network: str = "bridge") -> None:
    with path.open("wb") as f:
        r = docker("run", "--rm", "--network", network, "-e", "PGPASSWORD", "-e", "PGSSLMODE=prefer", "--entrypoint", "pg_dump", IMAGE,
                   "-h", host, "-p", str(port), "-U", user, "-d", db, "-n", "public", "-Fc", env={"PGPASSWORD": password},
                   stdout=f, stderr=subprocess.PIPE)
    if r.returncode:
        path.unlink(missing_ok=True)
        raise SystemExit("Backup failed: " + r.stderr.decode(errors="replace").replace(password, "***")[-600:])


def fingerprint_of(host: str, port: int, user: str, password: str, db: str, network: str = "bridge") -> dict[str, str]:
    r = docker("run", "--rm", "-i", "--network", network, "-e", "PGPASSWORD", "--entrypoint", "psql", IMAGE, "-h", host, "-p", str(port),
               "-U", user, "-d", db, "-v", "ON_ERROR_STOP=1", "-qAt", "-F", "|", env={"PGPASSWORD": password},
               input=(RELEASE / "3_fingerprint.sql").read_bytes())
    if r.returncode:
        raise SystemExit("Could not read the database: " + r.stderr.decode(errors="replace").replace(password, "***")[-600:])
    return dict(line.split("|", 1) for line in r.stdout.decode().split("\n") if "|" in line)


def restore(path: Path, name: str) -> list[str]:
    r = docker("exec", "-i", "-e", f"PGPASSWORD={PW}", name, "pg_restore", "-h", "127.0.0.1", "-U", "postgres", "-d", "postgres", "--no-owner",
               input=path.read_bytes())
    return [x for x in r.stderr.decode(errors="replace").splitlines() if "error:" in x]


def verify(path: Path, expected: dict[str, str]) -> list[str]:
    """Differences between the restored copy and the original; empty means every table came back."""
    start(VERIFY)
    try:
        for e in restore(path, VERIFY):
            print("  restore note:", e[:200])
        psql(VERIFY, "ANALYZE")
        got = fingerprint_of("127.0.0.1", 5432, "postgres", PW, "postgres", f"container:{VERIFY}")
        skip = "Writes since statistics began"
        return [f"{k}: {v} became {got.get(k)}" for k, v in expected.items() if k != skip and got.get(k) != v]
    finally:
        docker("rm", "-f", "-v", VERIFY)


def main() -> None:
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    u = urlparse(getpass.getpass("Connection string (hidden): ").strip())
    if not (u.hostname and u.username and u.password):
        raise SystemExit("That is not a full connection string: postgresql://user:password@host:5432/postgres")
    if u.port == 6543:
        raise SystemExit("This is the transaction pooler. Use the session pooler or the direct connection (port 5432)")
    where = (u.hostname, u.port or 5432, unquote(u.username), unquote(u.password), u.path.lstrip("/") or "postgres")
    before = fingerprint_of(*where)
    path = folder / f"before-038-039-{datetime.now():%Y%m%d-%H%M}.dump"
    dump(path, *where)
    print(f"Saved {path} ({path.stat().st_size / 1e6:.1f} MB). Restoring it into a local copy to check it...")
    diff = verify(path, before)
    for k, v in before.items():
        print(f"  {k}: {v}")
    if diff:
        raise SystemExit("NOT VERIFIED. If anyone was working meanwhile, freeze and repeat:\n  " + "\n  ".join(diff))
    print("VERIFIED: every table was restored with the same rows and the same ledger checksum.")


if __name__ == "__main__":
    main()
