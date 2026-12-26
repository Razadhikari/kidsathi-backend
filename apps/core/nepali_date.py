"""Bikram Sambat (BS) helpers. Dates are stored in AD and shown in BS."""

import datetime
import re

from django.utils import timezone

try:
    import nepali_datetime
except ImportError:  # pragma: no cover - dependency is in requirements.txt
    nepali_datetime = None

BS_MONTHS_EN = [
    "Baisakh",
    "Jestha",
    "Asar",
    "Shrawan",
    "Bhadra",
    "Ashwin",
    "Kartik",
    "Mangsir",
    "Poush",
    "Magh",
    "Falgun",
    "Chaitra",
]
BS_MONTHS_NE = ["बैशाख", "जेठ", "असार", "साउन", "भदौ", "असोज", "कात्तिक", "मंसिर", "पुस", "माघ", "फागुन", "चैत"]

_NEPALI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def to_bs(value: datetime.date | None) -> str | None:
    """Return the BS date as YYYY-MM-DD, or None if it can't be converted."""
    if value is None or nepali_datetime is None:
        return None
    try:
        return nepali_datetime.date.from_datetime_date(value).strftime("%Y-%m-%d")
    except (ValueError, OverflowError):
        return None


def from_bs(text: str) -> datetime.date:
    """'2079-05-14', '2079/05/14' or '२०७९-०५-१४' (BS) → AD date. Raises ValueError if invalid."""
    parts = [p for p in re.split(r"[^0-9]+", text.strip().translate(_NEPALI_DIGITS)) if p]
    if len(parts) != 3:
        raise ValueError("expected YYYY-MM-DD")
    year, month, day = (int(p) for p in parts)
    try:
        return nepali_datetime.date(year, month, day).to_datetime_date()
    except (OverflowError, KeyError, IndexError) as exc:
        raise ValueError(str(exc)) from exc


def bs_month_start(year: int, month: int) -> datetime.date:
    """The AD date of the 1st day of a BS month."""
    return nepali_datetime.date(year, month, 1).to_datetime_date()


def today_bs() -> tuple[int, int]:
    """(year, month) of today in BS, Nepal time."""
    d = nepali_datetime.date.from_datetime_date(timezone.localdate())
    return d.year, d.month


def bs_period(year: int, month: int, lang: str = "en") -> str:
    """e.g. "Mangsir 2083" or "मंसिर 2083"."""
    names = BS_MONTHS_NE if lang == "ne" else BS_MONTHS_EN
    return f"{names[month - 1]} {year}"


def bs_month_days(year: int, month: int) -> list[datetime.date]:
    """Every AD date in a BS month, in order (29–32 days)."""
    nxt = (year + 1, 1) if month == 12 else (year, month + 1)
    start, end = bs_month_start(year, month), bs_month_start(*nxt)
    return [start + datetime.timedelta(days=i) for i in range((end - start).days)]
