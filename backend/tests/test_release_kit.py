"""The release SQL must match the migrations, and both must keep new tables closed to browsers."""
import re
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
KIT = BACKEND / "release" / "038_039"


def test_apply_script_is_generated_from_the_current_migrations():
    r = subprocess.run([sys.executable, "scripts/build_release_sql.py", "--check"], cwd=BACKEND, capture_output=True, text=True, errors="replace")
    assert r.returncode == 0, r.stderr[-500:]


def test_apply_is_one_transaction_and_protects_every_new_table():
    sql = (KIT / "4_apply.sql").read_text(encoding="utf-8")
    statements = re.findall(r"^(BEGIN|COMMIT|ROLLBACK);", sql, re.M)
    assert statements == ["BEGIN", "COMMIT"]
    created = set(re.findall(r"CREATE TABLE (\w+)", sql))
    protected = {n for block in re.findall(r"FOREACH t IN ARRAY ARRAY\[(.*?)\]", sql, re.S) for n in re.findall(r"'(\w+)'", block)}
    assert len(created) == 7 and created == protected
    assert not re.search(r"\b(DELETE FROM|TRUNCATE|DROP|INSERT INTO)\b", sql)
    assert set(re.findall(r"^UPDATE (\w+)", sql, re.M)) == {"alembic_version"}


def test_read_only_scripts_only_read():
    for name in ("1_check.sql", "3_fingerprint.sql"):
        sql = re.sub(r"--.*", "", (KIT / name).read_text(encoding="utf-8"))
        assert not re.search(r"\b(INSERT INTO|UPDATE \w|DELETE FROM|ALTER|CREATE|DROP|TRUNCATE|GRANT|REVOKE)\b", re.sub(r"'[^']*'", "", sql)), name
