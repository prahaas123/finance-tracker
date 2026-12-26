"""Money, dates and months.

Money is always a whole number of cents. Months are 'YYYY-MM' text, so they
sort and compare correctly as plain strings.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
]
MAX_CENTS = 100_000_000_00  # $100 million: anything larger is a typo


class FinanceError(ValueError):
    """A problem to show to the user as written."""


# --- money -----------------------------------------------------------------

def to_cents(value: object, *, allow_zero: bool = True, allow_negative: bool = True) -> int:
    """Turn 18.37, '18.37' or '$1,049.00' into cents, rounding half a cent up."""
    if isinstance(value, bool) or value is None:
        raise FinanceError("Enter an amount.")
    text = str(value).strip().replace("\u2212", "-").replace("$", "").replace(",", "").replace(" ", "")
    if not text:
        raise FinanceError("Enter an amount.")
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise FinanceError(f"'{value}' is not an amount.") from None
    if not number.is_finite():
        raise FinanceError(f"'{value}' is not an amount.")
    if abs(number) > MAX_CENTS / 100:
        raise FinanceError("That amount is too large.")
    cents = int((number * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if cents == 0 and not allow_zero:
        raise FinanceError("The amount can't be zero.")
    if cents < 0 and not allow_negative:
        raise FinanceError("The amount can't be negative.")
    return cents


def format_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def cents_to_text(cents: int) -> str:
    """Plain number for CSV files: -4158 becomes '-41.58'."""
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def divide(cents: int, by: int) -> int:
    """Divide cents, rounding half a cent away from zero. No floats involved."""
    if by <= 0:
        raise ValueError("by must be positive")
    whole = (2 * abs(cents) + by) // (2 * by)
    return -whole if cents < 0 else whole


def median(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    half = len(ordered) // 2
    return ordered[half] if len(ordered) % 2 else divide(ordered[half - 1] + ordered[half], 2)


# --- dates and months ------------------------------------------------------

def check_date(value: object) -> str:
    text = str(value or "").strip()
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError
        date.fromisoformat(text)
    except ValueError:
        raise FinanceError(f"'{text}' is not a date. Use a date like 2026-12-20.") from None
    return text


def check_month(value: object) -> str:
    text = str(value or "").strip()
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", text):
        raise FinanceError(f"'{text}' is not a month. Use a month like 2026-12.")
    return text


def month_of(day: str) -> str:
    return day[:7]


def add_months(month: str, count: int) -> str:
    index = int(month[:4]) * 12 + int(month[5:7]) - 1 + count
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def months_between(first: str, last: str) -> list[str]:
    """Every month from first to last, both included."""
    out, month = [], first
    while month <= last:
        out.append(month)
        month = add_months(month, 1)
    return out


def days_in_month(month: str) -> int:
    return calendar.monthrange(int(month[:4]), int(month[5:7]))[1]


def month_title(month: str) -> str:
    return f"{MONTH_NAMES[int(month[5:7]) - 1]} {month[:4]}"


def add_days(day: str, count: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=count)).isoformat()


def clean_name(value: object, what: str = "name") -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not text:
        raise FinanceError(f"Enter a {what}.")
    if len(text) > 200:
        raise FinanceError(f"That {what} is too long.")
    return text
