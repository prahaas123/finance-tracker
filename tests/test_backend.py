"""Run from the project folder with:  python -m unittest

The figures here are made up. Your real data never goes in this folder's tests.
"""

import csv
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from finance import database, quickadd  # noqa: E402
from finance.core import FinanceError, add_months, divide, format_cents, median, to_cents  # noqa: E402
from finance.ledger import Ledger, matches  # noqa: E402

TODAY = "2026-12-25"  # a Friday


class LedgerCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.ledger = Ledger(self.folder / "finance.db", today=TODAY)
        self.addCleanup(self.ledger.close)
        self.cat = {c["name"]: c["id"] for c in self.ledger.categories()}

    def add(self, date, amount, name="Thing", category=None):
        return self.ledger.add_expense(date, name, amount, self.cat[category] if category else None)


class Money(unittest.TestCase):
    def test_reads_amounts(self):
        for text, cents in {"18.37": 1837, "$1,049.00": 104900, "-41.58": -4158, "0.29": 29, ".5": 50,
                            "1.005": 101, 1.1: 110, 7: 700, "\u22125": -500}.items():
            self.assertEqual(to_cents(text), cents, text)

    def test_refuses_what_is_not_an_amount(self):
        for bad in ("", "abc", None, True, "nan", "inf", "1.2.3", "999999999999"):
            with self.assertRaises(FinanceError, msg=repr(bad)):
                to_cents(bad)

    def test_cents_never_drift(self):
        self.assertEqual(sum(to_cents("0.10") for _ in range(1000)), 10000)

    def test_rounding(self):
        self.assertEqual([divide(5, 2), divide(-5, 2), divide(10, 3), divide(0, 4)], [3, -3, 3, 0])
        self.assertEqual([median([3, 1, 2]), median([1, 2, 4, 9]), median([])], [2, 3, 0])
        self.assertEqual([format_cents(-123456), format_cents(5)], ["-$1,234.56", "$0.05"])

    def test_months_cross_years(self):
        self.assertEqual([add_months("2026-12", 1), add_months("2026-01", -1), add_months("2026-05", -17)],
                         ["2027-01", "2025-12", "2024-12"])


class QuickAdd(unittest.TestCase):
    def check(self, text, name, cents, day, today=TODAY):
        found = quickadd.parse(text, today)
        self.assertEqual((found.name, found.amount_cents, found.date), (name, cents, day), text)

    def test_days(self):
        self.check("dominos 18.37 yesterday", "Dominos", 1837, "2026-12-24")
        self.check("pizza 12", "Pizza", 1200, TODAY)
        self.check("groceries 41.2 tuesday", "Groceries", 4120, "2026-12-22")
        self.check("groceries tue 41.20", "Groceries", 4120, "2026-12-22")
        self.check("coffee 4 friday", "Coffee", 400, TODAY)
        self.check("uber to work $20 dec 23", "Uber to work", 2000, "2026-12-23")
        self.check("dec 23 uber 20", "Uber", 2000, "2026-12-23")
        self.check("haircut 45.99 on October 1st", "Haircut", 4599, "2026-10-01")
        self.check("rent 1,049.00 2026-12-01", "Rent", 104900, "2026-12-01")

    def test_a_past_year_when_the_day_has_not_come_yet(self):
        self.check("pizza 12 dec 20", "Pizza", 1200, "2026-12-20", today="2027-01-03")
        self.check("cake 9 feb 29", "Cake", 900, "2024-02-29")

    def test_numbers_and_days_inside_names(self):
        self.check("7 eleven snack 4.50", "7 eleven snack", 450, TODAY)
        self.check("$14 dune 3 ticket", "Dune 3 ticket", 1400, TODAY)
        self.check("Sun screen 14", "Sun screen", 1400, TODAY)
        self.check("mon ami gabi 60", "Mon ami gabi", 6000, TODAY)
        self.check("sat prep book 40 yesterday", "Sat prep book", 4000, "2026-12-24")

    def test_refunds_and_missing_parts(self):
        self.check("temu refund -41.58", "Temu refund", -4158, TODAY)
        self.check("pizza", "Pizza", None, TODAY)
        self.check("12.50", "", 1250, TODAY)
        self.check("", "", None, TODAY)


class Expenses(LedgerCase):
    def test_add_change_delete_undo(self):
        row = self.add("2026-12-20", "18.00", "  Burger   Combo ", "Fast Food")
        self.assertEqual((row["name"], row["amount_cents"]), ("Burger Combo", 1800))
        changed = self.ledger.update_expense(row["id"], amount="19.50", note="with fries", category_id=None)
        self.assertEqual((changed["amount_cents"], changed["note"], changed["category_id"]), (1950, "with fries", None))
        deleted = self.ledger.delete_expense(row["id"])
        self.assertEqual(self.ledger.list_expenses("2026-12"), [])
        self.assertEqual(self.ledger.restore_expense(deleted), changed)

    def test_refuses_bad_input_and_saves_nothing(self):
        for date, name, amount in [("2026-02-30", "X", 1), ("Dec 20", "X", 1), ("2026-12-20", " ", 1),
                                   ("2026-12-20", "X", 0), ("2026-12-20", "X", "lots")]:
            with self.assertRaises(FinanceError):
                self.ledger.add_expense(date, name, amount)
        with self.assertRaises(FinanceError):
            self.ledger.add_expense("2026-12-20", "X", 1, 999)
        self.assertEqual(self.ledger.list_expenses("2020-01", "2030-01"), [])

    def test_quick_add_and_category_guess(self):
        row = self.ledger.quick_add("dominos 18.37 yesterday")
        self.assertEqual((row["date"], row["category_id"]), ("2026-12-24", self.cat["Fast Food"]))
        self.assertEqual(self.ledger.guess_category("Uber Eats"), self.cat["Groceries & Food"])
        self.assertEqual(self.ledger.guess_category("Uber to airport"), self.cat["Travel"])
        self.assertIsNone(self.ledger.guess_category("Zzz"))
        self.ledger.quick_add("dominos 5", category_id=self.cat["Gift"])  # your own choice wins from now on
        self.assertEqual(self.ledger.guess_category("DOMINOS"), self.cat["Gift"])
        for text in ("pizza", "12.50", ""):
            with self.assertRaises(FinanceError):
                self.ledger.quick_add(text)

    def test_filing_many_is_all_or_nothing(self):
        a, b = self.add("2026-12-01", 5, "Hotel"), self.add("2026-12-02", 6, "Burger")
        inbox = {row["name"]: row["suggested_category_id"] for row in self.ledger.uncategorized()}
        self.assertEqual(inbox, {"Hotel": self.cat["Travel"], "Burger": self.cat["Fast Food"]})
        with self.assertRaises(FinanceError):
            self.ledger.set_categories({a["id"]: self.cat["Travel"], b["id"]: 999})
        self.assertEqual(len(self.ledger.uncategorized()), 2)
        self.ledger.set_categories({a["id"]: self.cat["Travel"], b["id"]: self.cat["Fast Food"]})
        self.assertEqual(self.ledger.uncategorized(), [])

    def test_search_and_filters(self):
        self.add("2026-12-01", 5, "Pizza", "Fast Food")
        self.add("2026-12-31", 6, "100% juice")
        self.add("2027-01-01", 7, "Pizza")
        self.assertEqual(len(self.ledger.list_expenses("2026-12")), 2)
        self.assertEqual(len(self.ledger.list_expenses("2026-12", "2027-01", search="PIZZA")), 2)
        self.assertEqual(len(self.ledger.list_expenses("2026-12", search="%")), 1)
        self.assertEqual(len(self.ledger.list_expenses("2026-12", uncategorized=True)), 1)

    def test_deleting_a_category_keeps_its_expenses(self):
        row = self.add("2026-12-01", 5, "Pizza", "Fast Food")
        deleted = self.ledger.delete_expense(self.add("2026-12-02", 5, "Pizza", "Fast Food")["id"])
        self.assertEqual(self.ledger.delete_category(self.cat["Fast Food"]), 1)
        self.assertIsNone(self.ledger.get_expense(row["id"])["category_id"])
        self.assertIsNone(self.ledger.restore_expense(deleted)["category_id"])
        with self.assertRaises(FinanceError):
            self.ledger.save_category("travel")

    def test_word_matching(self):
        self.assertTrue(matches("Dominos", ["domino"]) and matches("Iced Tea", ["tea"]))
        self.assertFalse(matches("Team dinner", ["tea"]) or matches("Steak", ["tea"]) or matches("Las Vegas", ["gas"]))


class Totals(LedgerCase):
    def test_a_month_adds_up(self):
        self.ledger.update_month("2026-12", income="3000", term="Work")
        self.ledger.add_recurring("Rent", 1000, "2026-12")
        self.add("2026-12-05", "100.10")
        self.add("2026-12-06", "-20.05")
        month = self.ledger.month("2026-12")
        self.assertEqual((month["expenses_cents"], month["recurring_cents"], month["spending_cents"], month["savings_cents"]),
                         (8005, 100000, 108005, 191995))

    def test_recurring_price_changes_leave_the_past_alone(self):
        rent = self.ledger.add_recurring("Rent", 1000, "2026-10")
        new = self.ledger.change_recurring(rent["id"], 1100, "2026-12")
        self.ledger.change_recurring(new["id"], 1150, "2026-12")  # typed again in the same month
        self.assertEqual([self.ledger.month(m)["recurring_cents"] for m in ("2026-10", "2026-11", "2026-12")],
                         [100000, 100000, 115000])
        self.ledger.stop_recurring(new["id"], "2027-02")
        self.assertEqual((len(self.ledger.recurring("2027-01")), len(self.ledger.recurring("2027-02"))), (1, 0))
        self.ledger.stop_recurring(new["id"], "2026-12")
        self.assertEqual(self.ledger.month("2026-12")["recurring_cents"], 0)
        self.assertEqual(self.ledger.month("2026-11")["recurring_cents"], 100000)
        with self.assertRaises(FinanceError):
            self.ledger.change_recurring(rent["id"], 5, "2027-01")

    def test_budget_changes_leave_the_past_alone(self):
        food = self.cat["Fast Food"]
        self.ledger.set_budget(food, 100, "2026-10")
        self.ledger.set_budget(food, 125, "2026-12")
        self.assertEqual([self.ledger.budgets(m).get(food) for m in ("2026-09", "2026-10", "2026-11", "2026-12", "2027-05")],
                         [None, 10000, 10000, 12500, 12500])

    def test_one_entry_covering_four_months(self):
        self.ledger.update_month("2025-01", span=4, unitemized="2500", term="Abroad")
        self.add("2025-02-10", 10)
        self.ledger.add_recurring("Phone", 5, "2025-03", "2025-04")
        months = self.ledger.months()
        self.assertEqual((months[0]["spending_cents"], months[0]["span"], months[1]["month"]), (252000, 4, "2025-05"))
        self.ledger.update_month("2025-03", comment="same entry")
        self.assertEqual(self.ledger.month("2025-01")["comment"], "same entry")
        self.assertEqual(self.ledger.terms()[0]["spending_per_month_cents"], 63000)
        with self.assertRaises(FinanceError):
            self.ledger.update_month("2024-12", span=2)
        self.assertNotIn("2024-12", [m["month"] for m in self.ledger.months()])

    def test_months_without_entries_are_not_skipped(self):
        self.add("2026-09-01", 1)
        self.assertEqual([m["month"] for m in self.ledger.months()], ["2026-09", "2026-10", "2026-11", "2026-12"])

    def test_terms_group_by_run_and_leave_out_large_expenses(self):
        for month, term, income in [("2026-08", "Work", 100), ("2026-09", "School", 0), ("2026-10", "School", 0),
                                    ("2026-11", "Work", 100), ("2026-12", "Work", 100)]:
            self.ledger.update_month(month, term=term, income=income)
        self.add("2026-09-03", 500)
        self.add("2026-10-03", "500.01")
        self.assertEqual([(t["term"], t["month_count"], t["savings_cents"]) for t in self.ledger.terms()],
                         [("Work", 1, 10000), ("School", 2, -100001), ("Work", 2, 20000)])
        school = self.ledger.terms(leave_out_over=500)[1]
        self.assertEqual((school["spending_cents"], school["left_out_cents"]), (50000, 50001))

    def test_category_report(self):
        food = self.cat["Fast Food"]
        for month, amount in [("2026-08", 10), ("2026-09", 20), ("2026-10", 900), ("2026-11", 40)]:
            self.add(f"{month}-03", amount, "Pizza", "Fast Food")
        self.add("2026-12-03", 150, "Pizza", "Fast Food")
        self.add("2026-12-04", 7)
        self.ledger.set_budget(food, 100, "2026-12")
        report = self.ledger.category_report("2026-12")
        row = next(c for c in report["categories"] if c["category_id"] == food)
        self.assertEqual((row["spent_cents"], row["remaining_cents"], row["over"]), (15000, -5000, True))
        self.assertEqual(row["typical_cents"], 3000)  # one $900 month doesn't distort it
        self.assertEqual(len(row["history"]), 5)
        self.assertEqual(report["uncategorized_cents"], 700)
        self.assertEqual(report["spent_cents"], sum(c["spent_cents"] for c in report["categories"]) + 700)

    def test_pace(self):
        self.ledger.set_budget(self.cat["Travel"], 100, "2026-01")
        self.add("2026-11-30", 80)
        self.add("2026-12-05", 100)
        self.add("2026-12-20", 1)
        pace = self.ledger.pace("2026-12")
        self.assertEqual((pace["crossed_on"], len(pace["running"]), pace["running"][-1]), ("2026-12-20", 25, 10100))
        self.assertEqual(pace["previous_running"][-1], 8000)
        self.assertIsNone(self.ledger.pace("2026-11")["crossed_on"])


class Plan(unittest.TestCase):
    def test_runs_out_part_way(self):
        plan = Ledger.plan(4500, 3000, first_month="2027-01")
        self.assertEqual([m["end_cents"] for m in plan["months"]], [150000, -150000, -450000, -750000])
        self.assertEqual(plan["runs_out"], "2027-02-15")
        self.assertEqual(plan["months"][1]["covered"], 0.5)

    def test_exactly_enough_never_runs_out(self):
        plan = Ledger.plan(12000, 3000, first_month="2027-01")
        self.assertEqual((plan["runs_out"], plan["end_cents"]), (None, 0))

    def test_income_and_one_time_costs(self):
        self.assertIsNone(Ledger.plan(100, 500, 600, first_month="2027-01")["runs_out"])
        self.assertEqual(Ledger.plan(1000, 500, 0, 5000, first_month="2027-01")["runs_out"], "2027-01-01")
        self.assertEqual(Ledger.plan(1000, 1000, first_month="2027-01")["runs_out"], "2027-02-01")


class Safety(LedgerCase):
    def test_data_survives_closing(self):
        self.add("2026-12-01", 5, "Café")
        self.ledger.close()
        with Ledger(self.folder / "finance.db", today=TODAY) as again:
            self.assertEqual(again.list_expenses("2026-12")[0]["name"], "Café")
            self.assertEqual(len(again.categories()), 9)

    def test_daily_backup_can_be_opened(self):
        self.add("2026-12-01", 5)
        self.ledger.close()
        Ledger(self.folder / "finance.db", today="2026-12-26").close()
        copies = list((self.folder / "backups").iterdir())
        self.assertEqual([c.name for c in copies], ["finance-2026-12-26.db"])
        with Ledger(copies[0], today=TODAY) as copy:
            self.assertEqual(len(copy.list_expenses("2026-12")), 1)

    def test_old_backups_are_thinned(self):
        folder = self.folder / "many"
        with sqlite3.connect(":memory:") as con:
            for month in ("2026-10", "2026-11", "2026-12"):
                for day in range(1, 29):
                    database.backup(con, folder, today=f"{month}-{day:02d}")
        con.close()
        names = sorted(p.name[8:18] for p in folder.iterdir())
        # 30 daily copies reach back to Nov 27, plus the first of October and November.
        self.assertEqual((len(names), names[:3]), (32, ["2026-10-01", "2026-11-01", "2026-11-27"]))
        self.assertIn("2026-12-28", names)

    def test_a_damaged_file_is_reported_not_replaced(self):
        path = self.folder / "bad.db"
        path.write_bytes(b"not a database" * 500)
        with self.assertRaises(FinanceError):
            Ledger(path, today=TODAY)
        self.assertTrue(path.read_bytes().startswith(b"not a database"))

    def test_a_newer_database_is_refused(self):
        self.ledger._con.execute("PRAGMA user_version = 99")
        self.ledger.close()
        with self.assertRaises(FinanceError):
            Ledger(self.folder / "finance.db", today=TODAY)

    def test_many_threads(self):
        errors = []

        def work(n):
            try:
                for i in range(25):
                    self.ledger.add_expense("2026-12-01", f"T{n}-{i}", "0.10")
                    with self.ledger.transaction():
                        self.ledger.months()
            except Exception as error:  # noqa: BLE001
                errors.append(error)

        threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        self.assertEqual(self.ledger.month("2026-12")["expenses_cents"], 2000)

    def test_settings(self):
        self.assertEqual(self.ledger.settings()["theme"], "light")
        self.ledger.save_setting("theme", "dark")
        self.assertEqual(self.ledger.settings()["theme"], "dark")
        for key, value in [("theme", "blue"), ("habits", [{"name": "X", "words": []}]), ("other", 1)]:
            with self.assertRaises(FinanceError):
                self.ledger.save_setting(key, value)
        self.ledger.save_setting("habits", [{"name": "Laundry", "words": ["laundry"]}])
        self.add("2026-11-01", 10, "Laundry Reload")
        habit = self.ledger.habits("2026-11", "2026-12")[0]
        self.assertEqual((habit["count"], habit["total_cents"], [m["count"] for m in habit["months"]]), (1, 1000, [1, 0]))

    def test_export(self):
        self.add("2026-12-01", "-41.58", "Crêpe, \"large\"", "Fast Food")
        files = self.ledger.export_csv(self.folder / "csv")
        self.assertEqual(sorted(f.name for f in files), ["budgets.csv", "expenses.csv", "months.csv", "recurring.csv"])
        with (self.folder / "csv" / "expenses.csv").open(encoding="utf-8-sig", newline="") as file:
            self.assertEqual(list(csv.reader(file))[1], ["2026-12-01", "Crêpe, \"large\"", "-41.58", "Fast Food", ""])


if __name__ == "__main__":
    unittest.main()
