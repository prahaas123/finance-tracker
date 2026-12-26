"""Everything the app can do with your data.

Totals are worked out from the rows each time they are asked for and are never
saved, so they can't disagree with the expenses behind them.
"""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import threading
from collections import defaultdict
from contextlib import contextmanager
from datetime import date, datetime
from functools import wraps
from pathlib import Path

from . import quickadd
from .core import (
    FinanceError, add_days, add_months, cents_to_text, check_date, check_month, clean_name,
    days_in_month, divide, median, month_of, month_title, months_between, to_cents,
)
from .database import backup, copy_to, default_folder, open_database, opened_copy

DEFAULT_SETTINGS = {
    "theme": "light",
    "habits": [
        {"name": "Pizza", "words": ["pizza", "domino"]},
        {"name": "Uber Eats", "words": ["uber eats"]},
        {"name": "Groceries", "words": ["groceries"]},
        {"name": "Coffee and tea", "words": ["coffee", "tea", "starbucks", "tims"]},
    ],
    "plan": {"name": "3B", "first_month": "2027-01", "month_count": 4},
}


def _locked(method):
    @wraps(method)
    def run(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return run


def matches(name: str, words: list[str]) -> int:
    """Length of the longest word or phrase that starts a word in name, or 0.

    'domino' finds 'Dominos'. Words of three letters or fewer must match
    whole, so 'tea' doesn't find 'Team dinner'.
    """
    best = 0
    for word in words:
        word = word.strip()
        if word:
            end = r"(?!\w)" if len(word) <= 3 else ""
            if re.search(rf"(?<!\w){re.escape(word)}{end}", name, re.I):
                best = max(best, len(word))
    return best


class Ledger:
    def __init__(self, path: str | Path | None = None, *, today: str | None = None):
        self.path = Path(path) if path else default_folder() / "finance.db"
        self._today = today
        self._lock = threading.RLock()
        self._con = open_database(self.path, today=self.today)

    @property
    def today(self) -> str:
        return self._today or date.today().isoformat()

    def backup_today(self) -> None:
        """For when the window stays open past midnight."""
        with self._lock:
            backup(self._con, self.path.parent / "backups", today=self.today)

    def close(self) -> None:
        with self._lock:
            self._con.close()

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    @contextmanager
    def transaction(self):
        """All of the changes inside are saved, or none are."""
        with self._lock:
            if self._con.in_transaction:
                yield
                return
            self._con.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._con.execute("ROLLBACK")
                raise
            self._con.execute("COMMIT")

    def _rows(self, sql: str, args: tuple = ()) -> list[dict]:
        return [dict(row) for row in self._con.execute(sql, args)]

    def _one(self, sql: str, args: tuple = ()) -> dict | None:
        row = self._con.execute(sql, args).fetchone()
        return dict(row) if row else None

    # --- expenses ----------------------------------------------------------

    _EXPENSE = "SELECT id, date, name, amount_cents, category_id, note FROM expenses"

    @_locked
    def add_expense(self, date: str, name: str, amount: object, category_id: int | None = None,
                    note: str = "") -> dict:
        values = (check_date(date), clean_name(name), to_cents(amount, allow_zero=False),
                  self._category(category_id), str(note or "").strip())
        cursor = self._con.execute(
            "INSERT INTO expenses (date, name, amount_cents, category_id, note) VALUES (?,?,?,?,?)", values)
        return self.get_expense(cursor.lastrowid)

    @_locked
    def get_expense(self, expense_id: int) -> dict:
        row = self._one(f"{self._EXPENSE} WHERE id = ?", (expense_id,))
        if not row:
            raise FinanceError("That expense no longer exists.")
        return row

    @_locked
    def count_expenses(self) -> int:
        return self._one("SELECT count(*) AS n FROM expenses")["n"]

    @_locked
    def update_expense(self, expense_id: int, **changes) -> dict:
        self.get_expense(expense_id)
        read = {
            "date": lambda v: ("date", check_date(v)),
            "name": lambda v: ("name", clean_name(v)),
            "amount": lambda v: ("amount_cents", to_cents(v, allow_zero=False)),
            "category_id": lambda v: ("category_id", self._category(v)),
            "note": lambda v: ("note", str(v or "").strip()),
        }
        unknown = set(changes) - set(read)
        if unknown:
            raise FinanceError(f"An expense has no {', '.join(sorted(unknown))}.")
        if changes:
            pairs = [read[key](value) for key, value in changes.items()]
            self._con.execute(f"UPDATE expenses SET {', '.join(f'{column} = ?' for column, _ in pairs)} WHERE id = ?",
                              (*[value for _, value in pairs], expense_id))
        return self.get_expense(expense_id)

    @_locked
    def delete_expense(self, expense_id: int) -> dict:
        """Returns the deleted expense, which restore_expense takes to undo it."""
        row = self.get_expense(expense_id)
        self._con.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        return row

    @_locked
    def restore_expense(self, row: dict) -> dict:
        category = row.get("category_id")
        if category is not None and not self._one("SELECT 1 FROM categories WHERE id = ?", (category,)):
            category = None  # the category was deleted in between
        amount = row.get("amount_cents")
        if type(amount) is not int or not amount:
            raise FinanceError("That expense can't be restored.")
        try:
            self._con.execute(
                "INSERT INTO expenses (id, date, name, amount_cents, category_id, note) VALUES (?,?,?,?,?,?)",
                (row["id"], check_date(row["date"]), clean_name(row["name"]), amount, category,
                 row.get("note") or ""))
        except (KeyError, sqlite3.IntegrityError):
            raise FinanceError("That expense can't be restored.") from None
        return self.get_expense(row["id"])

    @_locked
    def list_expenses(self, first: str, last: str | None = None, *, search: str = "",
                      category_id: int | None = None, uncategorized: bool = False) -> list[dict]:
        """Expenses from month first to month last, newest first."""
        first, last = check_month(first), check_month(last or first)
        sql, args = f"{self._EXPENSE} WHERE date >= ? AND date < ?", [f"{first}-01", f"{add_months(last, 1)}-01"]
        if uncategorized:
            sql += " AND category_id IS NULL"
        elif category_id is not None:
            sql += " AND category_id = ?"
            args.append(category_id)
        if search.strip():
            sql += " AND (instr(lower(name), lower(?)) OR instr(lower(note), lower(?)))"
            args += [search.strip()] * 2
        return self._rows(sql + " ORDER BY date DESC, id DESC", tuple(args))

    @_locked
    def latest_expenses(self, count: int = 7) -> list[dict]:
        return self._rows(f"{self._EXPENSE} WHERE date <= ? ORDER BY date DESC, id DESC LIMIT ?", (self.today, count))

    # --- quick add and categories ------------------------------------------

    @_locked
    def parse_quick_add(self, text: str) -> dict:
        found = quickadd.parse(text, self.today)
        return {"name": found.name, "amount_cents": found.amount_cents, "date": found.date,
                "category_id": self.guess_category(found.name)}

    @_locked
    def quick_add(self, text: str, **chosen) -> dict:
        """Adds what the text says. Pass category_id to overrule the guess."""
        found = self.parse_quick_add(text)
        if not found["name"]:
            raise FinanceError("Add a name, like: dominos 18.37 yesterday.")
        if found["amount_cents"] is None:
            raise FinanceError("Add an amount, like: dominos 18.37 yesterday.")
        category = chosen.get("category_id", found["category_id"])
        return self.add_expense(found["date"], found["name"], cents_to_text(found["amount_cents"]), category)

    @_locked
    def guess_category(self, name: str) -> int | None:
        """How you last filed this exact name, else the best keyword match."""
        name = name.strip()
        if not name:
            return None
        last = self._one("SELECT category_id FROM expenses WHERE name = ? COLLATE NOCASE AND category_id IS NOT NULL "
                         "ORDER BY date DESC, id DESC LIMIT 1", (name,))
        if last:
            return last["category_id"]
        scored = [(matches(name, c["keywords"].split(",")), -c["position"], c["id"]) for c in self.categories()]
        best = max(scored, default=(0, 0, None))
        return best[2] if best[0] else None

    @_locked
    def uncategorized(self) -> list[dict]:
        rows = self._rows(f"{self._EXPENSE} WHERE category_id IS NULL ORDER BY date DESC, id DESC")
        return [{**row, "suggested_category_id": self.guess_category(row["name"])} for row in rows]

    @_locked
    def set_categories(self, chosen: dict) -> int:
        """File many expenses at once: {expense id: category id}."""
        with self.transaction():
            for expense_id, category_id in chosen.items():
                self.update_expense(int(expense_id), category_id=category_id)
        return len(chosen)

    @_locked
    def categories(self) -> list[dict]:
        return self._rows("SELECT id, name, icon, position, keywords FROM categories ORDER BY position, id")

    @_locked
    def save_category(self, name: str, *, category_id: int | None = None, icon: str | None = None,
                      keywords: str | None = None, position: int | None = None) -> dict:
        name = clean_name(name, "category name")
        try:
            if category_id is None:
                if position is None:
                    position = self._one("SELECT coalesce(max(position), 0) + 1 AS n FROM categories")["n"]
                category_id = self._con.execute(
                    "INSERT INTO categories (name, icon, keywords, position) VALUES (?,?,?,?)",
                    (name, icon or "dots", keywords or "", position)).lastrowid
            else:
                self._category(category_id)
                self._con.execute(
                    "UPDATE categories SET name = ?, icon = coalesce(?, icon), keywords = coalesce(?, keywords), "
                    "position = coalesce(?, position) WHERE id = ?", (name, icon, keywords, position, category_id))
        except sqlite3.IntegrityError:
            raise FinanceError(f"You already have a category called {name}.") from None
        return self._one("SELECT id, name, icon, position, keywords FROM categories WHERE id = ?", (category_id,))

    @_locked
    def delete_category(self, category_id: int) -> int:
        """Its expenses are kept, without a category. Returns how many."""
        self._category(category_id)
        count = self._one("SELECT count(*) AS n FROM expenses WHERE category_id = ?", (category_id,))["n"]
        self._con.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        return count

    def _category(self, category_id: int | None) -> int | None:
        if category_id in (None, ""):
            return None
        if not self._one("SELECT 1 FROM categories WHERE id = ?", (category_id,)):
            raise FinanceError("That category no longer exists.")
        return int(category_id)

    # --- budgets -----------------------------------------------------------

    @_locked
    def set_budget(self, category_id: int, amount: object, month: str) -> None:
        """Applies from this month on. Earlier months keep the budget they had."""
        month = check_month(month)
        cents = to_cents(amount, allow_negative=False)
        if self._category(category_id) is None:
            raise FinanceError("Choose a category.")
        self._con.execute("INSERT INTO budgets VALUES (?,?,?) ON CONFLICT DO UPDATE SET amount_cents = excluded.amount_cents",
                          (category_id, month, cents))

    @_locked
    def budgets(self, month: str) -> dict[int, int]:
        month = check_month(month)
        rows = self._rows("SELECT category_id, amount_cents FROM budgets b WHERE start_month = "
                          "(SELECT max(start_month) FROM budgets WHERE category_id = b.category_id AND start_month <= ?)", (month,))
        return {row["category_id"]: row["amount_cents"] for row in rows}

    # --- recurring ---------------------------------------------------------

    _RECURRING = "SELECT id, name, amount_cents, start_month, end_month FROM recurring"

    @_locked
    def add_recurring(self, name: str, amount: object, start_month: str, end_month: str | None = None) -> dict:
        start = check_month(start_month)
        end = check_month(end_month) if end_month else None
        if end and end < start:
            raise FinanceError("The last month can't be before the first.")
        new = self._con.execute("INSERT INTO recurring (name, amount_cents, start_month, end_month) VALUES (?,?,?,?)",
                                (clean_name(name), to_cents(amount, allow_negative=False), start, end)).lastrowid
        return self._recurring_row(new)

    @_locked
    def change_recurring(self, recurring_id: int, amount: object, from_month: str) -> dict:
        """A new price from a month on. Months before it keep the old price."""
        month, cents, row = check_month(from_month), to_cents(amount, allow_negative=False), self._recurring_row(recurring_id)
        if row["end_month"] and month > row["end_month"]:
            raise FinanceError(f"{row['name']} already ended in {month_title(row['end_month'])}.")
        if month <= row["start_month"]:
            self._con.execute("UPDATE recurring SET amount_cents = ? WHERE id = ?", (cents, recurring_id))
            return self._recurring_row(recurring_id)
        if cents == row["amount_cents"]:
            return row
        with self.transaction():
            self._con.execute("UPDATE recurring SET end_month = ? WHERE id = ?", (add_months(month, -1), recurring_id))
            new = self._con.execute("INSERT INTO recurring (name, amount_cents, start_month, end_month) VALUES (?,?,?,?)",
                                    (row["name"], cents, month, row["end_month"])).lastrowid
        return self._recurring_row(new)

    @_locked
    def rename_recurring(self, recurring_id: int, name: str) -> dict:
        old = self._recurring_row(recurring_id)
        self._con.execute("UPDATE recurring SET name = ? WHERE name = ?", (clean_name(name), old["name"]))
        return self._recurring_row(recurring_id)

    @_locked
    def stop_recurring(self, recurring_id: int, from_month: str) -> dict:
        """No longer charged from this month on. Earlier months keep it.
        Returns the row as it was, which restore_recurring takes to undo it."""
        month, row = check_month(from_month), self._recurring_row(recurring_id)
        if month <= row["start_month"]:
            self._con.execute("DELETE FROM recurring WHERE id = ?", (recurring_id,))
        elif not row["end_month"] or row["end_month"] >= month:
            self._con.execute("UPDATE recurring SET end_month = ? WHERE id = ?", (add_months(month, -1), recurring_id))
        return row

    @_locked
    def recurring(self, month: str) -> list[dict]:
        month = check_month(month)
        return self._rows(f"{self._RECURRING} WHERE start_month <= ? AND (end_month IS NULL OR end_month >= ?) "
                          "ORDER BY amount_cents DESC, id", (month, month))

    @_locked
    def upcoming_recurring(self, month: str) -> list[dict]:
        return self._rows(f"{self._RECURRING} WHERE start_month > ? ORDER BY start_month, id", (check_month(month),))

    @_locked
    def restore_recurring(self, row: dict) -> dict:
        """Puts a recurring expense back as it was before stop_recurring."""
        name, cents = clean_name(row.get("name")), row.get("amount_cents")
        start, end = check_month(row.get("start_month")), row.get("end_month")
        if type(cents) is not int or type(row.get("id")) is not int:
            raise FinanceError("That recurring expense can't be restored.")
        self._con.execute("INSERT OR REPLACE INTO recurring (id, name, amount_cents, start_month, end_month) VALUES (?,?,?,?,?)",
                          (row["id"], name, cents, start, check_month(end) if end else None))
        return self._recurring_row(row["id"])

    def _recurring_row(self, recurring_id: int) -> dict:
        row = self._one(f"{self._RECURRING} WHERE id = ?", (recurring_id,))
        if not row:
            raise FinanceError("That recurring expense no longer exists.")
        return row

    # --- months ------------------------------------------------------------

    @_locked
    def update_month(self, month: str, **changes) -> None:
        """Set income, term, comment, span or unitemized (spending with no expenses listed)."""
        month = self._period_start(check_month(month))
        read = {
            "income": lambda v: ("income_cents", to_cents(v)),
            "unitemized": lambda v: ("unitemized_cents", to_cents(v)),
            "term": lambda v: ("term", re.sub(r"\s+", " ", str(v or "")).strip()),
            "comment": lambda v: ("comment", str(v or "").strip()),
            "span": lambda v: ("span", self._span(month, v)),
        }
        unknown = set(changes) - set(read)
        if unknown:
            raise FinanceError(f"A month has no {', '.join(sorted(unknown))}.")
        pairs = [read[key](value) for key, value in changes.items()]
        with self.transaction():
            self._con.execute("INSERT INTO months (month) VALUES (?) ON CONFLICT DO NOTHING", (month,))
            for column, value in pairs:
                self._con.execute(f"UPDATE months SET {column} = ? WHERE month = ?", (value, month))

    def _span(self, month: str, value: object) -> int:
        if type(value) is not int or not 1 <= value <= 12:
            raise FinanceError("An entry can cover 1 to 12 months.")
        inside = self._one("SELECT month FROM months WHERE month > ? AND month < ?", (month, add_months(month, value)))
        if inside:
            raise FinanceError(f"{month_title(inside['month'])} already has its own entry.")
        return value

    def _period_start(self, month: str) -> str:
        """February belongs to 'January to April' when that was logged as one entry."""
        row = self._one("SELECT month, span FROM months WHERE month <= ? ORDER BY month DESC LIMIT 1", (month,))
        return row["month"] if row and month < add_months(row["month"], row["span"]) else month

    @_locked
    def months(self) -> list[dict]:
        """Every month from your first entry to now, oldest first, with its totals."""
        typed = {row["month"]: row for row in self._rows("SELECT * FROM months")}
        spent, count = defaultdict(int), defaultdict(int)
        for row in self._rows("SELECT substr(date, 1, 7) AS month, sum(amount_cents) AS cents, count(*) AS n FROM expenses GROUP BY 1"):
            spent[row["month"]], count[row["month"]] = row["cents"], row["n"]
        recurring = self._rows(self._RECURRING)
        current = month_of(self.today)
        started = {r["start_month"] for r in recurring if r["start_month"] <= current}
        used = sorted({current, *typed, *spent, *started})

        out, month = [], used[0]
        while month <= max(used[-1], current):
            row = typed.get(month) or {"span": 1, "income_cents": 0, "term": "", "comment": "", "unitemized_cents": 0}
            covered = months_between(month, add_months(month, row["span"] - 1))
            itemized = sum(spent[m] for m in covered)
            fixed = sum(r["amount_cents"] for m in covered for r in recurring
                        if r["start_month"] <= m and (r["end_month"] is None or r["end_month"] >= m))
            spending = itemized + fixed + row["unitemized_cents"]
            out.append({
                "month": month, "span": row["span"], "term": row["term"], "comment": row["comment"],
                "income_cents": row["income_cents"], "expenses_cents": itemized, "recurring_cents": fixed,
                "unitemized_cents": row["unitemized_cents"], "spending_cents": spending,
                "savings_cents": row["income_cents"] - spending, "expense_count": sum(count[m] for m in covered),
            })
            month = add_months(month, row["span"])
        return out

    @_locked
    def month(self, month: str) -> dict:
        month = self._period_start(check_month(month))
        for row in self.months():
            if row["month"] == month:
                return row
        raise FinanceError(f"There is nothing logged for {month_title(month)}.")

    @_locked
    def category_report(self, month: str, *, history: int = 6) -> dict:
        """Each category against its budget, with its typical (median) month."""
        rows = self.months()
        month = self.month(month)["month"]
        here = next(i for i, row in enumerate(rows) if row["month"] == month)
        # Months with no expenses listed say nothing about a category, so they are skipped.
        past = [row for row in rows[:here] if row["expense_count"] and row["span"] == 1][-history:]
        periods = past + [rows[here]]
        totals: dict[str, dict] = {}
        for row in periods:
            last = add_months(row["month"], row["span"])
            totals[row["month"]] = {r["category_id"]: r["cents"] for r in self._rows(
                "SELECT category_id, sum(amount_cents) AS cents FROM expenses WHERE date >= ? AND date < ? GROUP BY 1",
                (f"{row['month']}-01", f"{last}-01"))}
        budgets = self.budgets(month)
        out = []
        for category in self.categories():
            key = category["id"]
            spent, budget = totals[month].get(key, 0), budgets.get(key, 0)
            out.append({
                "category_id": key, "name": category["name"], "icon": category["icon"],
                "spent_cents": spent, "budget_cents": budget, "remaining_cents": budget - spent,
                "over": budget > 0 and spent > budget,
                "typical_cents": median([totals[row["month"]].get(key, 0) for row in past]),
                "history": [{"month": row["month"], "spent_cents": totals[row["month"]].get(key, 0)} for row in periods],
            })
        total_budget = sum(row["budget_cents"] for row in out)
        summary = rows[here]
        return {
            "month": month, "categories": out, "uncategorized_cents": totals[month].get(None, 0),
            "budget_cents": total_budget, "spent_cents": summary["expenses_cents"],
            "savings_on_budget_cents": summary["income_cents"] - summary["recurring_cents"] - total_budget,
        }

    @_locked
    def pace(self, month: str) -> dict:
        """Running total of expenses by day, against last month and the budget."""
        month = check_month(month)
        budget = sum(self.budgets(month).values())

        def running(which: str) -> tuple[list[int], list[int]]:
            days = [0] * days_in_month(which)
            for row in self.list_expenses(which):
                days[int(row["date"][8:]) - 1] += row["amount_cents"]
            total, out = 0, []
            for cents in days:
                total += cents
                out.append(total)
            return days, out

        days, total = running(month)
        # The current month's line stops today, or later if something is already logged ahead.
        last = len(days)
        if month == month_of(self.today):
            last = max([int(self.today[8:])] + [i + 1 for i, cents in enumerate(days) if cents])
        crossed = next((i + 1 for i, cents in enumerate(total) if budget and cents > budget), None)
        previous = add_months(month, -1)
        return {
            "month": month, "days": days[:last], "running": total[:last], "days_in_month": len(days), "budget_cents": budget,
            "crossed_on": f"{month}-{crossed:02d}" if crossed else None,
            "previous_month": previous, "previous_running": running(previous)[1] if self.list_expenses(previous) else None,
        }

    # --- terms and planning ------------------------------------------------

    @_locked
    def terms(self, *, leave_out_over: object = None) -> list[dict]:
        """Months grouped into terms, oldest first. The same name after a gap is a new term."""
        limit = to_cents(leave_out_over, allow_negative=False) if leave_out_over is not None else None
        out: list[dict] = []
        for row in self.months():
            left_out = 0
            if limit is not None:
                left_out = self._one(
                    "SELECT coalesce(sum(amount_cents), 0) AS cents FROM expenses WHERE date >= ? AND date < ? AND amount_cents > ?",
                    (f"{row['month']}-01", f"{add_months(row['month'], row['span'])}-01", limit))["cents"]
            if not out or out[-1]["term"] != row["term"]:
                out.append({"term": row["term"], "first_month": row["month"], "entries": [], "month_count": 0,
                            "income_cents": 0, "spending_cents": 0, "left_out_cents": 0})
            term = out[-1]
            term["entries"].append(row["month"])
            term["last_month"] = add_months(row["month"], row["span"] - 1)
            term["month_count"] += row["span"]
            term["income_cents"] += row["income_cents"]
            term["spending_cents"] += row["spending_cents"] - left_out
            term["left_out_cents"] += left_out
        for term in out:
            term["savings_cents"] = term["income_cents"] - term["spending_cents"]
            term["spending_per_month_cents"] = divide(term["spending_cents"], term["month_count"])
        return out

    @staticmethod
    def plan(start: object, spending: object, income: object = 0, one_time: object = 0, *,
             first_month: str, month_count: int = 4) -> dict:
        """How long money lasts. One-time costs are paid on day one."""
        first_month = check_month(first_month)
        start_cents, one_time_cents = to_cents(start), to_cents(one_time, allow_negative=False)
        burn = to_cents(spending, allow_negative=False) - to_cents(income, allow_negative=False)
        balance, runs_out, months = start_cents - one_time_cents, None, []
        if balance < 0 or (balance == 0 and burn > 0):
            runs_out = f"{first_month}-01"
        for month in months_between(first_month, add_months(first_month, month_count - 1)):
            before, balance = balance, balance - burn
            covered = 1.0 if burn <= 0 and before >= 0 else max(0.0, min(1.0, before / burn)) if burn > 0 else 0.0
            if runs_out is None and balance < 0:
                # The first day that isn't fully paid for.
                day = before * days_in_month(month) // burn
                runs_out = add_days(f"{month}-01", day)
            months.append({"month": month, "end_cents": balance, "covered": covered})
        return {"months": months, "runs_out": runs_out, "end_cents": balance, "burn_cents": burn}

    # --- habits, settings, export ------------------------------------------

    @_locked
    def habits(self, first: str, last: str) -> list[dict]:
        rows, months = self.list_expenses(first, last), months_between(check_month(first), check_month(last))
        out = []
        for habit in self.settings()["habits"]:
            hits = [row for row in rows if matches(row["name"], habit["words"])]
            out.append({"name": habit["name"], "words": habit["words"], "count": len(hits),
                        "total_cents": sum(row["amount_cents"] for row in hits),
                        "months": [{"month": m, "count": sum(month_of(row["date"]) == m for row in hits)} for m in months]})
        return out

    @_locked
    def settings(self) -> dict:
        saved = {row["key"]: json.loads(row["value"]) for row in self._rows("SELECT key, value FROM settings")}
        return {**json.loads(json.dumps(DEFAULT_SETTINGS)), **saved}

    @_locked
    def save_setting(self, key: str, value: object) -> None:
        valid = {
            "theme": lambda v: v in ("light", "dark"),
            "plan": lambda v: isinstance(v, dict),
            "habits": lambda v: isinstance(v, list) and all(
                isinstance(h, dict) and str(h.get("name") or "").strip() and isinstance(h.get("words"), list)
                and h["words"] and all(isinstance(w, str) and w.strip() for w in h["words"]) for h in v),
        }
        if key not in valid or not valid[key](value):
            raise FinanceError(f"That isn't a valid {key} setting.")
        self._con.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT DO UPDATE SET value = excluded.value",
                          (key, json.dumps(value)))

    def look_inside(self, path: str | Path) -> dict:
        """What importing this database would bring in. Changes nothing."""
        with opened_copy(Path(path)) as con:
            count, first, last = con.execute("SELECT count(*), min(date), max(date) FROM expenses").fetchone()
            return {"path": str(path), "name": Path(path).name, "expenses": count, "first": first, "last": last}

    @_locked
    def import_database(self, path: str | Path) -> dict:
        """Replaces everything with a copy of another finance database.
        Returns where the data from before was saved, which can be imported to undo it."""
        source = Path(path)
        if source.exists() and self.path.exists() and source.samefile(self.path):
            raise FinanceError("That is the database the app is already using.")
        with opened_copy(source) as con:
            before = self.path.parent / "backups" / f"before-import-{datetime.now():%Y-%m-%d-%H%M%S-%f}.db"
            copy_to(self._con, before)
            con.backup(self._con)  # one transaction: it all changes, or none of it does
        return {"expenses": self.count_expenses(), "before": str(before)}

    @_locked
    def export_csv(self, folder: str | Path) -> list[Path]:
        """Everything as CSV files that Excel opens correctly, accents included."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        names = {c["id"]: c["name"] for c in self.categories()}
        money = cents_to_text
        tables = {
            "expenses": (["Date", "Name", "Amount", "Category", "Note"], [
                [r["date"], r["name"], money(r["amount_cents"]), names.get(r["category_id"], ""), r["note"]]
                for r in self._rows(f"{self._EXPENSE} ORDER BY date, id")]),
            "months": (["Month", "Months covered", "Term", "Income", "Expenses", "Recurring", "Not itemized", "Spending", "Savings", "Comment"], [
                [r["month"], r["span"], r["term"], *(money(r[f"{k}_cents"]) for k in
                 ("income", "expenses", "recurring", "unitemized", "spending", "savings")), r["comment"]] for r in self.months()]),
            "recurring": (["Name", "Amount", "First month", "Last month"], [
                [r["name"], money(r["amount_cents"]), r["start_month"], r["end_month"] or ""]
                for r in self._rows(f"{self._RECURRING} ORDER BY start_month, id")]),
            "budgets": (["Category", "From month", "Amount"], [
                [names[r["category_id"]], r["start_month"], money(r["amount_cents"])]
                for r in self._rows("SELECT * FROM budgets ORDER BY category_id, start_month")]),
        }
        written = []
        for name, (header, rows) in tables.items():
            path = folder / f"{name}.csv"
            with path.open("w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                writer.writerow(header)
                writer.writerows(rows)
            written.append(path)
        return written
