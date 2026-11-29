"""Benchmark comparison and report maths, checked by hand."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core.errors import AppError
from app.modules.benchmarks.service import parse_csv
from app.modules.reports.service import to_csv
from engines.analytics import reports
from engines.benchmarks.compare import compare_rate

D = Decimal


@pytest.mark.parametrize(
    ("value", "position", "difference", "pct"),
    [
        ("499.99", "below", "-150.01", "-23.08"),
        ("500", "within", "-150.00", "-23.08"),  # limits count as within
        ("650", "within", "0.00", "0.00"),
        ("800", "within", "150.00", "23.08"),
        ("800.01", "above", "150.01", "23.08"),
    ],
)
def test_compare_rate(value, position, difference, pct):
    result = compare_rate(value, "500", "650", "800")
    assert (result.position, result.difference, result.difference_pct) == (position, D(difference), D(pct))


def test_compare_rate_with_zero_typical_and_bad_range():
    assert compare_rate("1", "0", "0", "2").difference_pct is None
    with pytest.raises(ValueError):
        compare_rate("1", "5", "4", "6")


def quote(number, revision, status, value, month=11, customer="c1"):
    return reports.SentQuote(number, revision, "r", customer, status, datetime(2026, month, 5, tzinfo=UTC), D(value))


def test_only_the_latest_sent_revision_of_each_quote_counts():
    latest = reports.latest_sent(
        [quote("Q1", 0, "superseded", "100"), quote("Q1", 1, "accepted", "90"), quote("Q2", 0, "rejected", "50")]
    )
    result = reports.outcome(latest)
    assert (result.quoted, result.won, result.lost, result.open) == (2, 1, 1, 0)
    assert result.quoted_value == D("140.00") and result.won_value == D("90.00")
    assert result.win_rate_pct == D("50.00")


def test_open_and_expired_quotes_do_not_lower_the_win_rate():
    result = reports.outcome(
        [quote("a", 0, "accepted", "1"), quote("b", 0, "sent", "2"), quote("c", 0, "expired", "3")]
    )
    assert result.win_rate_pct == D("100.00") and (result.open, result.expired) == (1, 1)
    assert reports.outcome([quote("d", 0, "sent", "1")]).win_rate_pct is None
    assert reports.outcome([]).quoted_value == D("0.00")


def test_grouping_by_month_uses_utc():
    ist = timezone(timedelta(hours=5, minutes=30))
    late = reports.SentQuote("x", 0, "r", "c", "sent", datetime(2026, 12, 1, 2, 0, tzinfo=ist), D("1"))
    assert reports.month_of(late) == "2026-11"
    grouped = reports.group_outcomes([late, quote("y", 0, "sent", "2", month=10)], reports.month_of)
    assert [(k, v.quoted_value) for k, v in grouped] == [("2026-10", D("2.00")), ("2026-11", D("1.00"))]


def test_turnaround_spread():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    assert reports.days_between(start, start + timedelta(days=2, hours=6)) == D("2.25")
    odd = reports.spread([D("5"), D("1"), D("2")])
    assert (odd.median, odd.average, odd.minimum, odd.maximum) == (D("2.00"), D("2.67"), D("1"), D("5"))
    assert reports.spread([D("1"), D("2"), D("3"), D("10")]).median == D("2.50")
    assert reports.spread([]).average is None


def test_csv_export_neutralises_formulas_but_keeps_negative_numbers():
    text = to_csv([{"customer": '=cmd|"x"', "value": "-12.50", "note": "@SUM(A1)", "n": 3}])
    header, row = text.strip().split("\r\n")
    assert header == "customer,value,note,n"
    assert row == '"\'=cmd|""x""",-12.50,\'@SUM(A1),3'
    assert to_csv([]) == ""


CSV = "category,city,item,route,unit,low,typical,high\n"


def test_benchmark_csv_parsing():
    rows = parse_csv((CSV + "machine,Pune,CNC turning centre,series,per_hour,500,650,800\n").encode("utf-8-sig"))
    assert rows[0].typical == D("650")


@pytest.mark.parametrize(
    "line",
    [
        "machine,Pune,Lathe,,per_hour,1,2,3",  # machine rows need a route
        "material,Pune,EN8,series,per_kg,1,2,3",  # only machines have a route
        "material,Pune,EN8,,per_hour,1,2,3",  # wrong unit
        "material,Pune,EN8,,per_kg,3,2,1",  # range out of order
        "material,Pune,EN8,,per_kg,a,2,3",
        "gauge,Pune,x,,per_kg,1,2,3",
    ],
)
def test_benchmark_csv_rejects_bad_rows(line):
    with pytest.raises(AppError) as exc:
        parse_csv((CSV + line + "\n").encode())
    assert exc.value.details["problems"][0].startswith("Row 2")


def test_benchmark_csv_requires_columns_and_utf8():
    for content in (b"category,city\n", b"\xff\xfe\x00bad", CSV.encode()):
        with pytest.raises(AppError):
            parse_csv(content)
