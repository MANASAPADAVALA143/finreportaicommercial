"""Trial Balance by account number: parsing, the versioned account master, checks, comparison.

Rows move between monthly exports, so a ledger is identified by its account number only.
Account name and fund accounting type are checked as secondary evidence.
"""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter

MASTER_PATH = Path(__file__).with_name("tb_account_master_9bark.json")
ACCOUNT = re.compile(r"\d{6}")
AMOUNTS = {"opening": "opening balance", "debit": "debit amount", "credit": "credit amount",
           "closing": "closing balance"}


@dataclass
class Ledger:
    account: str
    name: str
    type: str
    row: int
    amounts: dict  # opening / debit / credit / closing -> number or None
    sides: dict    # opening / closing -> "Dr" / "Cr" / ""


@dataclass
class TrialBalance:
    sheet: str
    header_row: int
    closing_column: str
    ledgers: list[Ledger]

    @property
    def duplicates(self) -> list[str]:
        seen: set[str] = set()
        return sorted({x.account for x in self.ledgers if x.account in seen or seen.add(x.account)})

    def by_account(self) -> dict[str, Ledger]:
        return {x.account: x for x in self.ledgers}


def load_master() -> dict:
    return json.loads(MASTER_PATH.read_text(encoding="utf-8"))


def account_number(value) -> str | None:
    text = str(value if value is not None else "").strip()
    text = text[:-2] if text.endswith(".0") else text
    return text if ACCOUNT.fullmatch(text) else None


def _clean(value) -> str:
    return " ".join(str(value or "").split())


def parse(content: bytes) -> TrialBalance:
    """Raises ValueError when no sheet has a Trial Balance header."""
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    for ws in wb.worksheets:
        for row in ws.iter_rows(max_row=20):
            cols = {_clean(c.value).lower(): c.column for c in row if c.value is not None}
            if "account no." not in cols or "closing balance" not in cols:
                continue

            def cell(r: int, header: str, offset: int = 0):
                return ws.cell(r, cols[header] + offset).value if header in cols else None

            ledgers = []
            for r in range(row[0].row + 1, ws.max_row + 1):
                number = account_number(cell(r, "account no."))
                if not number:
                    continue
                ledgers.append(Ledger(
                    account=number, name=_clean(cell(r, "account name")),
                    type=_clean(cell(r, "fund accounting type")), row=r,
                    amounts={k: cell(r, h) for k, h in AMOUNTS.items()},
                    sides={k: _clean(cell(r, AMOUNTS[k], 1)) if _clean(cell(r, AMOUNTS[k], 1)) in ("Dr", "Cr") else ""
                           for k in ("opening", "closing")}))
            return TrialBalance(ws.title, row[0].row, get_column_letter(cols["closing balance"]), ledgers)
    raise ValueError("No Trial Balance header ('Account No.' and 'Closing Balance') found.")


def validate(tb: TrialBalance, master: dict) -> list[tuple[str, str, str | None]]:
    """(severity, message, cell) for everything that needs a person's attention."""
    known = {a["account"]: a for a in master["accounts"]}
    found = tb.by_account()
    issues = [("ERROR", f"Duplicate account number {a} in the Trial Balance.", None) for a in tb.duplicates]
    for x in tb.ledgers:
        entry = known.get(x.account)
        where = f"A{x.row}"
        if entry is None:
            issues.append(("ERROR", f"New account {x.account} '{x.name}' has no approved mapping and is "
                                    "not included in the NAV.", where))
            continue
        severity = "ERROR" if entry["field_key"] else "WARNING"
        for label, now, was in (("name", x.name, entry["name"]), ("fund accounting type", x.type, entry["type"])):
            if now and _clean(now).lower() != _clean(was).lower():
                issues.append((severity, f"Account {x.account} {label} changed from '{was}' to '{now}'.", where))
    for number, entry in known.items():
        if number not in found:
            issues.append(("ERROR" if entry["field_key"] else "WARNING",
                           f"Account {number} '{entry['name']}' is missing from the Trial Balance.", None))
    unresolved = sum(1 for x in tb.ledgers if x.account in known and not known[x.account]["field_key"])
    if unresolved:
        issues.append(("INFO", f"{unresolved} accounts have no NAV line in the reference workbook and are not "
                               "included in the NAV (awaiting review).", None))
    pending = sum(1 for a in master["accounts"] if a["field_key"] and a["approval_status"] != "APPROVED")
    if pending:
        issues.append(("INFO", f"{pending} account mappings (master version {master['version']}) are not yet "
                               "approved by an authorised reviewer.", None))
    return issues


def field_value(tb: TrialBalance, master: dict, field_key: str, sign: int):
    """(value, cells, accounts, problem). `problem` is None only when the value can be used."""
    entries = [a for a in master["accounts"] if a["field_key"] == field_key]
    found, duplicates = tb.by_account(), set(tb.duplicates)
    total, cells, problems = 0.0, [], []
    for entry in entries:
        number, x = entry["account"], found.get(entry["account"])
        if x is None:
            problems.append(f"account {number} is missing")
            continue
        cells.append(f"{tb.closing_column}{x.row}")
        amount = x.amounts["closing"]
        if number in duplicates:
            problems.append(f"account {number} appears more than once")
        elif not isinstance(amount, (int, float)):
            problems.append(f"account {number} has a blank or non-numeric closing balance")
        elif amount and entry["side"] and x.sides["closing"] != entry["side"]:
            problems.append(f"account {number} has a {x.sides['closing'] or 'missing'} balance; the mapping "
                            f"was verified for {entry['side']}")
        else:
            total += amount
    if not entries:
        problems.append("no account is mapped to this line")
    return (None if problems else total * sign), cells, [e["account"] for e in entries], "; ".join(problems) or None


def compare(previous: TrialBalance, current: TrialBalance) -> list[dict]:
    """One row per account number that is new, missing or different."""
    old, new = previous.by_account(), current.by_account()
    rows = []
    for number in sorted(old.keys() | new.keys()):
        a, b = old.get(number), new.get(number)

        def shown(x: Ledger | None, key: str) -> str:
            if x is None or x.amounts[key] is None:
                return ""
            return f"{x.amounts[key]} {x.sides.get(key, '')}".strip()

        amounts = {k: {"previous": shown(a, k), "current": shown(b, k)} for k in AMOUNTS}
        changes = [k for k, v in amounts.items() if a and b and v["previous"] != v["current"]]
        if a and b:
            changes += [k for k in ("name", "type") if getattr(a, k) != getattr(b, k)]
        status = "NEW" if a is None else "MISSING" if b is None else "CHANGED" if changes else None
        if status:
            rows.append({"account": number, "name": (b or a).name, "status": status, "changes": changes,
                         "amounts": amounts, "previous_row": a.row if a else None,
                         "current_row": b.row if b else None})
    return rows
