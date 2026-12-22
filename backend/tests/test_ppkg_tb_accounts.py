"""Account-number Trial Balance mapping. No database; synthetic ledgers on the master's accounts."""

import io

import openpyxl

from app.ppkg import tb_accounts as t
from app.ppkg.mapping_9bark_nov2026 import NOVEMBER_2026_MAPPING

MASTER = t.load_master()
FIELDS = {m["field_key"]: m["sign"] for m in NOVEMBER_2026_MAPPING if "cells" not in m}


def rows():
    return [[a["account"], a["type"], a["name"], None, a["name"], 0, "Dr", 0, 0, None, 100 + i, a["side"] or "Dr"]
            for i, a in enumerate(MASTER["accounts"])]


def build(data):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Account No.", "Fund Accounting Type", None, None, "Account Name", "Opening Balance", None,
               "Debit Amount", "Credit Amount", None, "Closing Balance"])
    for r in data:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return t.parse(buf.getvalue())


def values(tb):
    return {key: t.field_value(tb, MASTER, key, sign)[0] for key, sign in FIELDS.items()}


def errors(tb):
    return " | ".join(m for severity, m, _ in t.validate(tb, MASTER) if severity == "ERROR")


def test_master_covers_every_field_and_approves_nothing_by_itself():
    assert {a["field_key"] for a in MASTER["accounts"] if a["field_key"]} == set(FIELDS)
    assert len(MASTER["accounts"]) == 36
    assert all(a["approval_status"] == "PENDING" for a in MASTER["accounts"])


def test_row_order_does_not_change_values():
    original = values(build(rows()))
    assert None not in original.values()
    assert values(build(rows()[::-1])) == original
    assert errors(build(rows()[::-1])) == ""


def test_new_missing_duplicate_renamed_and_flipped_accounts():
    base = rows()
    new = build(base + [["999999", "Expenses", None, None, "Surprise", 0, "Dr", 0, 0, None, 5000, "Dr"]])
    assert "New account 999999" in errors(new) and values(new) == values(build(base))

    dividend = next(r for r in base if r[0] == "310600")
    missing = build([r for r in base if r is not dividend])
    assert "310600" in errors(missing) and values(missing)["dividend"] is None
    twice = build(base + [dividend])
    assert "Duplicate account number 310600" in errors(twice) and values(twice)["dividend"] is None

    changed = [list(r) for r in base]
    row = next(r for r in changed if r[0] == "310600")
    row[4], row[11] = "Something else", "Dr"
    tb = build(changed)
    assert "name changed" in errors(tb) and values(tb)["dividend"] is None


def test_comparison_is_by_account():
    base = rows()
    after = [list(r) for r in base[::-1]]
    after[0][10] += 1
    result = t.compare(build(base), build(after[:-1]))
    assert sorted(r["status"] for r in result) == ["CHANGED", "MISSING"]
    assert t.compare(build(base), build(base[::-1])) == []
