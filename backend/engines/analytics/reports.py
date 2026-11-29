"""Report maths over plain records. Pure Python + Decimal; no I/O.

Definitions (also shown in the UI):
- A *quotation* is one quote number. Its reported state is that of its latest revision that was actually sent;
  drafts and never-sent revisions are ignored.
- Quoted value is that revision's headline value: the accepted option if accepted, otherwise the smallest
  quantity option (price breaks are alternatives, so they are never added together). Values include tax.
- Win rate = accepted ÷ (accepted + rejected). Open and expired quotations are not counted as lost.
- Turnaround is the time from RFQ creation to the first time any of its quotations was sent.
- Months are calendar months in UTC.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from engines.money import round_money

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class SentQuote:
    quote_number: str
    revision: int
    rfq_id: str
    customer_id: str
    status: str  # sent | accepted | rejected | expired | superseded
    sent_at: datetime
    value: Decimal


def latest_sent(quotes: Iterable[SentQuote]) -> list[SentQuote]:
    latest: dict[str, SentQuote] = {}
    for q in quotes:
        if q.quote_number not in latest or q.revision > latest[q.quote_number].revision:
            latest[q.quote_number] = q
    return sorted(latest.values(), key=lambda q: (q.sent_at, q.quote_number))


def percentage(part: int, whole: int) -> Decimal | None:
    return None if whole == 0 else round_money(Decimal(part) * 100 / whole)


@dataclass(frozen=True)
class Outcome:
    quoted: int
    won: int
    lost: int
    open: int
    expired: int
    win_rate_pct: Decimal | None
    quoted_value: Decimal
    won_value: Decimal


def outcome(quotes: Iterable[SentQuote]) -> Outcome:
    items = list(quotes)
    count = {s: sum(1 for q in items if q.status == s) for s in ("accepted", "rejected", "sent", "expired")}
    return Outcome(
        quoted=len(items),
        won=count["accepted"],
        lost=count["rejected"],
        open=count["sent"],
        expired=count["expired"],
        win_rate_pct=percentage(count["accepted"], count["accepted"] + count["rejected"]),
        quoted_value=sum((q.value for q in items), ZERO),
        won_value=sum((q.value for q in items if q.status == "accepted"), ZERO),
    )


def group_outcomes(quotes: Iterable[SentQuote], key: Callable[[SentQuote], str]) -> list[tuple[str, Outcome]]:
    groups: dict[str, list[SentQuote]] = {}
    for q in quotes:
        groups.setdefault(key(q), []).append(q)
    return [(k, outcome(v)) for k, v in sorted(groups.items())]


def month_of(quote: SentQuote) -> str:
    return quote.sent_at.astimezone(UTC).strftime("%Y-%m")


def days_between(start: datetime, end: datetime) -> Decimal:
    return round_money(Decimal(int((end - start).total_seconds())) / Decimal(86400))


@dataclass(frozen=True)
class Spread:
    count: int
    average: Decimal | None
    median: Decimal | None
    minimum: Decimal | None
    maximum: Decimal | None


def spread(values: Iterable[Decimal]) -> Spread:
    data = sorted(values)
    n = len(data)
    if n == 0:
        return Spread(0, None, None, None, None)
    middle = data[n // 2] if n % 2 else (data[n // 2 - 1] + data[n // 2]) / 2
    return Spread(n, round_money(sum(data, Decimal(0)) / n), round_money(middle), data[0], data[-1])
