"""Pre-fee NAV roll-forward for one period.

Opening NAV (registrar, last day of the previous period) plus this period's movements only:
change in unrealised gain, Trial Balance income and expenses (closing less opening), and the
opening performance fee added back. Performance fee and tax are not part of pre-fee NAV.
Nothing is totalled while any input is missing or doubtful.
"""

from __future__ import annotations

from datetime import date, timedelta

from app.ppkg import pre_fee_nav, tb_accounts

PERF_FEE_ACCOUNT = "400110"
TAX_ACCOUNT = "400909"
TOLERANCE = 10  # rupees


def _number(value) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0


def _signed(ledger: tb_accounts.Ledger, key: str, problems: list[str]) -> float:
    """Debit balances positive. A non-zero amount without Dr/Cr is a problem, not a guess."""
    amount = _number(ledger.amounts[key])
    if amount and ledger.sides[key] not in ("Dr", "Cr"):
        problems.append(f"Account {ledger.account} has no Dr/Cr on its {key} balance.")
    return amount if ledger.sides[key] == "Dr" else -amount


def _total(selection: pre_fee_nav.Selection, header: str) -> float:
    return sum(_number(x.values.get(header)) for x in selection.lines)


def roll_forward(opening: bytes, trial_balance: bytes, pre_fee: bytes, unrealised_closing: float | None,
                 master: dict, period_start: date, period_end: date) -> dict:
    """Raises ValueError when a file cannot be read."""
    opening_date = period_start - timedelta(days=1)
    start = pre_fee_nav.select_latest(opening, None, opening_date)
    end = pre_fee_nav.select_latest(pre_fee, period_start, period_end)
    tb = tb_accounts.parse(trial_balance)
    problems: list[str] = []

    if start.period_end != opening_date or any(x.date != opening_date or x.status == "DUPLICATE"
                                               for x in start.lines):
        problems.append(f"The opening file must have exactly one record per investor and series dated {opening_date}.")
    if end.period_end != period_end or any(x.status == "DUPLICATE" for x in end.lines):
        problems.append(f"The Pre-fee NAV must have one record per investor and series up to {period_end}.")
    before = {(x.investor_code, x.series_code): x for x in start.lines}
    after = {(x.investor_code, x.series_code): x for x in end.lines}
    for key in sorted(before.keys() ^ after.keys()):
        where = "opening file" if key in before else "Pre-fee NAV"
        problems.append(f"{key[0]} / {key[1]} is only in the {where}.")
    changed = [k for k in sorted(before.keys() & after.keys())
               if abs(_number(before[k].values.get("Capital Amount"))
                      - _number(after[k].values.get("Capital Amount"))) > 1]
    if changed:
        problems.append(f"Capital changed for {len(changed)} investor lines; a contribution and redemption "
                        "schedule is needed.")
    if unrealised_closing is None:
        problems.append("Unrealised gain from the DPR is not available. Run processing first.")

    known = {a["account"] for a in master["accounts"]}
    problems += [f"Account {a} appears more than once in the Trial Balance." for a in tb.duplicates]
    movements = []
    addback = 0.0
    for x in tb.ledgers:
        if x.account[0] not in "34":
            continue
        opening_balance = _signed(x, "opening", problems)
        moved = _signed(x, "closing", problems) - opening_balance
        if x.account == PERF_FEE_ACCOUNT:
            addback = opening_balance
        elif x.account != TAX_ACCOUNT and abs(moved) > 0.005:
            if x.account not in known:
                problems.append(f"New account {x.account} '{x.name}' has no approved mapping.")
            movements.append({"account": x.account, "name": x.name, "row": x.row, "amount": -moved})
    found = tb.by_account()
    problems += [f"Account {a} is missing from the Trial Balance." for a in (PERF_FEE_ACCOUNT,) if a not in found]

    result = {"opening_date": opening_date, "closing_date": period_end, "problems": problems,
              "status": "BLOCKED", "steps": [], "movements": movements, "lines": []}
    result["lines"] = [{
        "investor_code": k[0], "series_code": k[1],
        "isin": (after.get(k) or before[k]).isin,
        "opening_nav": before[k].values.get("Net Asset Value") if k in before else None,
        "closing_nav": after[k].values.get("Net Asset Value") if k in after else None,
    } for k in sorted(before.keys() | after.keys())]
    if problems:
        return result

    steps = [
        ("Opening NAV, before tax", _total(start, "Net Asset Value")),
        ("Change in unrealised gain", unrealised_closing - _total(start, "Un-Realized Income")),
        ("Income (Trial Balance 3xxxxx)", sum(m["amount"] for m in movements if m["account"][0] == "3")),
        ("Expenses, excluding performance fee and tax",
         sum(m["amount"] for m in movements if m["account"][0] == "4")),
        ("Opening performance fee added back", addback),
    ]
    calculated = sum(v for _, v in steps)
    registrar = _total(end, "Net Asset Value")
    result.update(
        steps=[{"label": label, "amount": round(value, 2)} for label, value in steps],
        calculated=round(calculated, 2), registrar=round(registrar, 2),
        difference=round(calculated - registrar, 2),
        opening_tax_provision=round(_total(start, "Tax Amount"), 2),
        status="MATCHED" if abs(calculated - registrar) <= TOLERANCE else "REVIEW")
    return result
