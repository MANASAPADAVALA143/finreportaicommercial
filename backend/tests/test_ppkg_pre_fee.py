"""Latest record per investor and series. No database; synthetic export."""

import io
from datetime import date, datetime

import openpyxl

from app.ppkg.pre_fee_nav import issues, select_latest

HEAD = ["Date", "Investor Code", "Series Code", "Series ISIN", "Net Asset Value"]


def export(rows):
    wb = openpyxl.Workbook()
    wb.active.append(HEAD)
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def day(n):
    return datetime(2026, 11, n)


def test_latest_day_per_line_and_shared_isin_lines_are_kept():
    s = select_latest(export([[day(29), "A", "S1", "ISIN1", 1], [day(30), "A", "S1", "ISIN1", 100],
                              [day(30), "B", "S1", "ISIN1", 200], [day(30), "C", "S2", None, 50]]))
    assert s.period_end == date(2026, 11, 30)
    assert sum(x.values["Net Asset Value"] for x in s.lines) == 350
    assert [x.status for x in s.lines] == ["NO_ISIN", "SELECTED", "SELECTED"]
    assert [x.row for x in s.lines] == [5, 3, 4]


def test_earlier_duplicate_and_out_of_period_records_are_flagged_or_skipped():
    s = select_latest(export([[day(20), "A", "S1", "I", 1], [day(30), "B", "S1", "I", 2],
                              [day(30), "B", "S1", "I", 2], [datetime(2026, 12, 5), "B", "S1", "I", 9],
                              ["", "C", "S1", "I", 3]]), date(2026, 11, 1), date(2026, 11, 30))
    assert sorted(x.status for x in s.lines) == ["DUPLICATE", "DUPLICATE", "EARLIER_DATE"]
    assert sum(severity == "ERROR" for severity, _, _ in issues(s)) == 3
