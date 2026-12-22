"""Pre-fee roll-forward with synthetic figures. No database."""

import io
from datetime import date, datetime

import openpyxl

from app.ppkg.nav_rollforward import roll_forward

MASTER = {"accounts": [{"account": a} for a in ("310600", "400110", "400700", "400909")]}
HEAD = ["Date", "Investor Code", "Series Code", "Series ISIN", "Capital Amount", "Un-Realized Income",
        "Net Asset Value", "Tax Amount"]


def book(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export(day, unrealised, nav, capital=100):
    return book([HEAD, [day, "A", "S1", "I", capital, unrealised, nav, 3]])


def tb(extra=()):
    head = ["Account No.", "Account Name", "Fund Accounting Type", "Opening Balance", "", "Debit Amount",
            "Credit Amount", "Closing Balance", ""]
    return book([head,
                 ["310600", "Dividend", "Income", 50, "Cr", 0, 7, 57, "Cr"],
                 ["400110", "Performance Fee", "Expenses", 4, "Dr", 9, 0, 13, "Dr"],
                 ["400700", "Custody", "Expenses", 10, "Dr", 2, 0, 12, "Dr"],
                 ["400909", "Tax account", "Expenses", 20, "Dr", 8, 0, 28, "Dr"], *extra])


def run(trial_balance=None, capital=100, unrealised=30.0):
    return roll_forward(export(datetime(2026, 10, 31), 10, 1000), trial_balance or tb(),
                        export(datetime(2026, 11, 30), 30, 1029, capital), unrealised, MASTER,
                        date(2026, 11, 1), date(2026, 11, 30))


def test_only_the_periods_movements_are_added_and_fee_and_tax_are_left_out():
    r = run()
    assert r["problems"] == []
    assert [s["amount"] for s in r["steps"]] == [1000, 20, 7, -2, 4]
    assert (r["calculated"], r["registrar"], r["status"]) == (1029, 1029, "MATCHED")


def test_no_total_when_inputs_are_doubtful():
    new = tb([["499999", "Surprise", "Expenses", 0, "", 5, 0, 5, "Dr"]])
    for r in (run(new), run(capital=200), run(unrealised=None)):
        assert r["status"] == "BLOCKED" and r["steps"] == [] and "calculated" not in r
