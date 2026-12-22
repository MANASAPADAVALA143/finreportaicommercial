"""Pre-fee NAV: the latest record of each investor and series within the NAV period.

The export holds one row per investor, series and day. Several investors share an ISIN, so
the line is (Investor Code, Series Code), never the ISIN alone. Earlier days are never added.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date, datetime

import openpyxl

KEY_HEADERS = ("Date", "Investor Code", "Series Code")


@dataclass
class Line:
    row: int
    investor_code: str
    series_code: str
    isin: str
    date: date
    values: dict
    status: str = "SELECTED"  # SELECTED | NO_ISIN | EARLIER_DATE | DUPLICATE


@dataclass
class Selection:
    sheet: str
    period_end: date | None
    lines: list[Line]
    undated_rows: list[int]


def _text(value) -> str:
    return " ".join(str(value if value is not None else "").split())


def select_latest(content: bytes, period_start: date | None = None, period_end: date | None = None) -> Selection:
    """Raises ValueError when the export lacks the date, investor or series columns."""
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    ws = wb[wb.sheetnames[0]]
    rows = ws.iter_rows(values_only=True)
    headers = [_text(h) for h in next(rows, ())]
    missing = [h for h in KEY_HEADERS if h not in headers]
    if missing:
        raise ValueError(f"Pre-fee NAV columns not found: {', '.join(missing)}.")
    latest: dict[tuple[str, str], list[Line]] = {}
    undated: list[int] = []
    for number, row in enumerate(rows, start=2):
        values = dict(zip(headers, row))
        investor, series = _text(values.get("Investor Code")), _text(values.get("Series Code"))
        if not investor:
            continue
        day = values.get("Date")
        if not isinstance(day, (datetime, date)):
            undated.append(number)
            continue
        day = day.date() if isinstance(day, datetime) else day
        if (period_start and day < period_start) or (period_end and day > period_end):
            continue
        line = Line(number, investor, series, _text(values.get("Series ISIN")), day, values)
        held = latest.get((investor, series))
        if held is None or day > held[0].date:
            latest[(investor, series)] = [line]
        elif day == held[0].date:
            held.append(line)
    month_end = max((v[0].date for v in latest.values()), default=None)
    lines = []
    for held in latest.values():
        for line in held:
            if len(held) > 1:
                line.status = "DUPLICATE"
            elif line.date != month_end:
                line.status = "EARLIER_DATE"
            elif not line.isin:
                line.status = "NO_ISIN"
            lines.append(line)
    return Selection(ws.title, month_end, sorted(lines, key=lambda x: (x.isin, x.investor_code)), undated)


def issues(selection: Selection) -> list[tuple[str, str, str | None]]:
    out = []
    if not selection.lines:
        out.append(("ERROR", "The Pre-fee NAV has no records dated inside the NAV period.", None))
    for x in selection.lines:
        who = f"{x.investor_code} / {x.series_code}"
        if x.status == "DUPLICATE":
            out.append(("ERROR", f"More than one Pre-fee NAV record for {who} on {x.date}.", f"A{x.row}"))
        elif x.status == "EARLIER_DATE":
            out.append(("WARNING", f"Please review: latest Pre-fee NAV record for {who} is {x.date}, "
                                   f"before {selection.period_end}. It is included in the total.", f"A{x.row}"))
    without = sum(x.status == "NO_ISIN" for x in selection.lines)
    if without:
        out.append(("WARNING", f"{without} Pre-fee NAV lines have no ISIN.", None))
    if selection.undated_rows:
        out.append(("ERROR", f"{len(selection.undated_rows)} Pre-fee NAV records have no valid date.",
                    f"A{selection.undated_rows[0]}"))
    return out
