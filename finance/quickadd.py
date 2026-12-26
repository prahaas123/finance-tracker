"""Reads 'dominos 18.37 yesterday' as a name, an amount and a day."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from .core import MONTH_NAMES, to_cents

DAY_NAMES = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DAY_SHORT = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4, "sat": 5, "sun": 6}

_AMOUNT = r"-?\$?-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?|-?\$?\.\d{1,2}"
_MONTH = "|".join(sorted({m.lower() for m in MONTH_NAMES} | {m[:3].lower() for m in MONTH_NAMES} | {"sept"}, key=len, reverse=True))

_ISO = re.compile(r"(?<!\S)(?:on )?(\d{4}-\d{2}-\d{2})(?!\S)", re.I)
_WORD = re.compile(r"(?<!\S)(today|yesterday)(?!\S)", re.I)
_MONTH_DAY = re.compile(rf"(?<!\S)(?:on )?({_MONTH})\.? (\d{{1,2}})(?:st|nd|rd|th)?(?!\S)", re.I)
_WEEKDAY = re.compile(
    rf"(?<!\S)(?:on |last )?({'|'.join(DAY_NAMES)}|{'|'.join(sorted(DAY_SHORT, key=len, reverse=True))})(?!\S)", re.I)
_IS_AMOUNT = re.compile(rf"(?:{_AMOUNT})")
_FIND_AMOUNT = re.compile(rf"(?<!\S)(?:{_AMOUNT})(?!\S)")


@dataclass
class QuickAdd:
    name: str
    amount_cents: int | None
    date: str


def parse(text: str, today: str) -> QuickAdd:
    now = date.fromisoformat(today)
    text = re.sub(r"\s+", " ", text.replace("\u2212", "-")).strip()
    day, text = _take_day(text, now)

    amount = None
    found = list(_FIND_AMOUNT.finditer(text))
    if found:
        # A '$' marks the amount. Otherwise it is the last number, so '7 eleven 4.50' works.
        marked = [m for m in found if "$" in m[0]]
        match = (marked or found)[-1]
        amount = to_cents(match[0])
        text = text[:match.start()] + " " + text[match.end():]

    name = re.sub(r"\s+", " ", text).strip()
    return QuickAdd(name[:1].upper() + name[1:], amount, day.isoformat())


def _take_day(text: str, now: date) -> tuple[date, str]:
    def without(match: re.Match) -> str:
        return (text[:match.start()] + " " + text[match.end():]).strip()

    for match in _ISO.finditer(text):
        try:
            return date.fromisoformat(match[1]), without(match)
        except ValueError:
            pass
    for match in _WORD.finditer(text):
        return now - timedelta(days=match[1].lower() == "yesterday"), without(match)
    for match in reversed(list(_MONTH_DAY.finditer(text))):
        day = _latest(match[1][:3].lower(), int(match[2]), now)
        if day:
            return day, without(match)
    for match in reversed(list(_WEEKDAY.finditer(text))):
        # Only where a day belongs: last, or beside the amount. 'Sun screen 14'
        # and 'mon ami gabi 60' keep their names. A full day name may also come first.
        word = match[1].lower()
        before = text[:match.start()].strip().split(" ")[-1]
        after = text[match.end():].strip().split(" ")[0]
        first, last = not before, not after
        beside = bool(_IS_AMOUNT.fullmatch(before) or _IS_AMOUNT.fullmatch(after))
        if (last and not first) or (beside and not first) or (first and word in DAY_NAMES and after):
            wanted = DAY_NAMES.index(word) if word in DAY_NAMES else DAY_SHORT[word]
            return now - timedelta(days=(now.weekday() - wanted) % 7), without(match)
    return now, text


def _latest(month: str, day: int, now: date) -> date | None:
    """The most recent such day, so 'dec 20' typed in January means last year."""
    number = [m[:3].lower() for m in MONTH_NAMES].index(month) + 1
    for year in range(now.year, now.year - 5, -1):
        try:
            found = date(year, number, day)
        except ValueError:
            continue  # Feb 29
        if found <= now:
            return found
    return None
