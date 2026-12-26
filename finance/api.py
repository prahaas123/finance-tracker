"""What the window can ask for.

The page calls one method, call(name, values), and always gets back
{"ok": true, "data": ...} or {"ok": false, "error": "a sentence to show"}.
"""

from __future__ import annotations

import traceback
from datetime import datetime

from .core import FinanceError, add_months, cents_to_text, check_month, clean_name, divide, month_of, to_cents
from .ledger import Ledger

LARGE = 500  # dollars: "leave out expenses over $500"


class Api:
    """Names starting with _ are hidden from the page."""

    def __init__(self, ledger: Ledger, *, choose_folder=None, choose_file=None):
        self._ledger = ledger
        self._choose_file = choose_file
        self._choose_folder = choose_folder

    def call(self, name: str, values: dict | None = None) -> dict:
        # Not "arguments": pywebview copies these names into JavaScript, where that one is taken.
        try:
            action = getattr(self, f"_do_{name}", None)
            if action is None:
                raise FinanceError(f"The app has no '{name}' action.")
            return {"ok": True, "data": action(**(values or {}))}
        except FinanceError as error:
            return {"ok": False, "error": str(error)}
        except Exception:  # noqa: BLE001 - the window must always get an answer
            log = self._ledger.path.parent / "errors.log"
            with log.open("a", encoding="utf-8") as file:
                file.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {name}\n{traceback.format_exc()}\n")
            return {"ok": False, "error": f"Something went wrong. The details are in {log}"}

    # --- everything on screen ----------------------------------------------

    def _do_load(self, month: str | None = None, scope: str = "month", search: str = "", category: object = "all",
                 leave_out: bool = False) -> dict:
        book = self._ledger
        book.backup_today()
        current = month_of(book.today)
        months = book.months()
        try:
            selected = book.month(month or current)
        except FinanceError:
            selected = book.month(current)
        month = selected["month"]
        last = add_months(month, selected["span"] - 1)
        terms = book.terms(leave_out_over=LARGE if leave_out else None)
        term = next(t for t in terms if month in t["entries"])

        first = {"month": month, "term": term["first_month"], "all": months[0]["month"]}[scope]
        final = {"month": last, "term": term["last_month"], "all": "9998-12"}[scope]
        listed = book.list_expenses(first, final, search=search, uncategorized=category == "none",
                                    category_id=None if category in ("all", "none") else int(category))
        unfiled = book.uncategorized()
        return {
            "today": book.today, "current": current, "months": months, "selected": selected,
            "terms": terms, "term": term, "categories": book.categories(), "report": book.category_report(month),
            "pace": book.pace(month) if selected["expense_count"] and selected["span"] == 1 else None,
            "expenses": listed, "expenses_cents": sum(row["amount_cents"] for row in listed),
            "inbox": {"count": len(unfiled), "suggested": sum(row["suggested_category_id"] is not None for row in unfiled),
                      "rows": unfiled[:5]},
            "habits": book.habits(add_months(last, -3), last), "latest": book.latest_expenses(),
            "recurring": book.recurring(last), "upcoming": book.upcoming_recurring(last),
            "plan": self._plan(), "theme": book.settings()["theme"],
        }

    def _plan(self) -> dict:
        """The next term. Blank boxes use what your own terms say."""
        book = self._ledger
        saved = book.settings()["plan"]
        first = saved["first_month"]
        before = [t for t in book.terms() if t["first_month"] < first]
        funding = before[-1] if before else None
        start = max(0, funding["savings_cents"]) if funding else 0
        # The last term that cost more than it earned is the best guide to the next one.
        guide = next((t for t in reversed(book.terms(leave_out_over=LARGE)) if t["last_month"] < first and t["savings_cents"] < 0), None)
        spending = divide(guide["spending_per_month_cents"], 100) * 100 if guide else 0
        values = {
            "start": saved.get("start") or cents_to_text(start), "income": saved.get("income") or "0",
            "spending": saved.get("spending") or cents_to_text(spending), "one_time": saved.get("one_time") or "0",
        }
        result = book.plan(values["start"], values["spending"], values["income"], values["one_time"],
                           first_month=first, month_count=saved["month_count"])
        return {
            **result, **values, "name": saved["name"], "first_month": first, "month_count": saved["month_count"],
            "one_time_cents": to_cents(values["one_time"]), "spending_cents": to_cents(values["spending"]),
            "funding": {"term": funding["term"], "savings_cents": funding["savings_cents"], "first_month": funding["first_month"]} if funding else None,
        }

    def _do_save_plan(self, **changes) -> dict:
        plan = dict(self._ledger.settings()["plan"])
        for key, value in changes.items():
            if key == "name":
                plan[key] = clean_name(value)
            elif key == "first_month":
                plan[key] = check_month(value)
            elif key == "month_count":
                if type(value) is not int or not 1 <= value <= 12:
                    raise FinanceError("A plan can cover 1 to 12 months.")
                plan[key] = value
            elif key in ("start", "income", "spending", "one_time"):
                if str(value or "").strip():
                    plan[key] = cents_to_text(to_cents(value, allow_negative=key == "start"))
                else:
                    plan.pop(key, None)  # back to the suggested figure
            else:
                raise FinanceError(f"A plan has no {key}.")
        self._ledger.save_setting("plan", plan)
        return self._plan()

    # --- expenses ----------------------------------------------------------

    def _do_read_quick_add(self, text: str) -> dict:
        return self._ledger.parse_quick_add(text)

    def _do_quick_add(self, text: str, **chosen) -> dict:
        return self._ledger.quick_add(text, **chosen)

    def _do_update_expense(self, id: int, changes: dict) -> dict:
        return self._ledger.update_expense(id, **changes)

    def _do_delete_expense(self, id: int) -> dict:
        return self._ledger.delete_expense(id)

    def _do_restore_expense(self, row: dict) -> dict:
        return self._ledger.restore_expense(row)

    def _do_accept_suggestions(self) -> list[int]:
        chosen = {row["id"]: row["suggested_category_id"] for row in self._ledger.uncategorized()
                  if row["suggested_category_id"] is not None}
        self._ledger.set_categories(chosen)
        return list(chosen)

    def _do_clear_categories(self, ids: list[int]) -> int:
        return self._ledger.set_categories({expense_id: None for expense_id in ids})

    # --- the rest ----------------------------------------------------------

    def _do_update_month(self, month: str, changes: dict) -> None:
        self._ledger.update_month(month, **{key: value for key, value in changes.items() if key in ("income", "term", "comment")})

    def _do_set_budget(self, category_id: int, amount: object, month: str) -> None:
        self._ledger.set_budget(category_id, amount, month)

    def _do_save_category(self, name: str, category_id: int | None = None, keywords: str | None = None) -> dict:
        return self._ledger.save_category(name, category_id=category_id, keywords=keywords)

    def _do_delete_category(self, category_id: int) -> int:
        return self._ledger.delete_category(category_id)

    def _do_add_recurring(self, name: str, amount: object, month: str) -> dict:
        return self._ledger.add_recurring(name, amount, month)

    def _do_change_recurring(self, id: int, amount: object, month: str) -> dict:
        return self._ledger.change_recurring(id, amount, month)

    def _do_stop_recurring(self, id: int, month: str) -> dict:
        return self._ledger.stop_recurring(id, month)

    def _do_restore_recurring(self, row: dict) -> dict:
        return self._ledger.restore_recurring(row)

    def _do_add_habit(self, word: str) -> None:
        word = clean_name(word, "word to track")
        habits = self._ledger.settings()["habits"]
        if any(habit["name"].casefold() == word.casefold() for habit in habits):
            raise FinanceError(f"You already track {word}.")
        self._ledger.save_setting("habits", [*habits, {"name": word[:1].upper() + word[1:], "words": [word]}])

    def _do_remove_habit(self, name: str) -> dict:
        habits = self._ledger.settings()["habits"]
        self._ledger.save_setting("habits", [habit for habit in habits if habit["name"] != name])
        return {"habits": habits}

    def _do_restore_habits(self, habits: list) -> None:
        self._ledger.save_setting("habits", habits)

    def _do_set_theme(self, theme: str) -> None:
        self._ledger.save_setting("theme", theme)

    def _do_choose_import(self) -> dict | None:
        """Asks for a database and says what's in it. Nothing changes until import_data."""
        path = self._choose_file() if self._choose_file else None
        if not path:
            return None
        return {**self._ledger.look_inside(path), "current": self._ledger.count_expenses()}

    def _do_import_data(self, path: str) -> dict:
        return self._ledger.import_database(path)

    def _do_export(self) -> str | None:
        """Asks for a folder, then writes the CSV files into a dated folder inside it."""
        folder = self._choose_folder() if self._choose_folder else None
        if not folder:
            return None
        target = f"{folder}/finance-{self._ledger.today}"
        try:
            written = self._ledger.export_csv(target)
        except OSError as error:
            raise FinanceError(f"Couldn't write the files: {error.strerror}. Close them if they're open in Excel.") from None
        return str(written[0].parent)
