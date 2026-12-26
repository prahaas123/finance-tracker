"""What the window asks for, and upgrading a database made by an older version."""

import inspect
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from finance.api import Api
from finance.database import MIGRATIONS, bring_over
from finance.ledger import Ledger


class ApiCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.ledger = Ledger(self.folder / "finance.db", today="2026-12-25")
        self.addCleanup(self.ledger.close)
        self.api = Api(self.ledger, choose_folder=lambda: str(self.folder / "out"))

    def ask(self, name, **arguments):
        answer = json.loads(json.dumps(self.api.call(name, arguments)))
        self.assertTrue(answer["ok"], answer)
        return answer["data"]


class Window(ApiCase):
    def test_an_empty_database_loads(self):
        data = self.ask("load")
        self.assertEqual((data["selected"]["month"], data["pace"], data["inbox"]["count"]), ("2026-12", None, 0))

    def test_all_time_and_month_lists(self):
        for text in ("pizza 12 nov 3", "pizza 10", "zzz 1"):
            self.ask("quick_add", text=text)
        self.assertEqual(self.ask("load", scope="all")["expenses_cents"], 2300)
        self.assertEqual(self.ask("load", scope="month")["expenses_cents"], 1100)
        self.assertEqual(len(self.ask("load", scope="all", category="none")["expenses"]), 1)
        self.assertEqual(self.ask("load", month="1999-01")["selected"]["month"], "2026-12")

    def test_problems_come_back_as_sentences(self):
        self.assertEqual(self.api.call("quick_add", {"text": "pizza"})["ok"], False)
        self.assertIn("no 'close' action", self.api.call("close")["error"])
        self.assertIn("errors.log", self.api.call("quick_add", {"wrong": 1})["error"])
        self.assertTrue((self.folder / "errors.log").exists())

    def test_only_call_is_visible_to_the_page(self):
        self.assertEqual([name for name in dir(self.api) if not name.startswith("_")], ["call"])
        self.assertNotIn("arguments", inspect.signature(self.api.call).parameters)  # it breaks in JavaScript

    def test_accepting_suggestions_can_be_undone(self):
        for name in ("Uber", "Pizza", "Zzz"):
            self.ledger.add_expense("2026-12-01", name, 5)
        ids = self.ask("accept_suggestions")
        self.assertEqual((len(ids), len(self.ledger.uncategorized())), (2, 1))
        self.ask("clear_categories", ids=ids)
        self.assertEqual(len(self.ledger.uncategorized()), 3)

    def test_plan_suggests_figures_from_your_terms(self):
        self.ledger.update_month("2026-08", term="School")
        self.ledger.add_expense("2026-08-02", "Books", 300)
        self.ledger.add_expense("2026-08-03", "Laptop", 900)
        for month in ("2026-09", "2026-10", "2026-11", "2026-12"):
            self.ledger.update_month(month, term="Work", income=250)
        plan = self.ask("save_plan", first_month="2027-01", month_count=4)
        self.assertEqual((plan["start"], plan["spending"], plan["funding"]["term"]), ("1000.00", "300.00", "Work"))
        self.assertEqual(self.ask("save_plan", start="5,000", spending="1000")["end_cents"], 100000)
        self.assertEqual(self.ask("save_plan", start="")["start"], "1000.00")
        self.assertFalse(self.api.call("save_plan", {"start": "lots"})["ok"])

    def test_stopping_a_recurring_expense_can_be_undone(self):
        rent = self.ledger.add_recurring("Rent", 1000, "2026-10")
        for month in ("2026-12", "2026-10"):
            row = self.ask("stop_recurring", id=rent["id"], month=month)
            self.assertEqual(self.ledger.recurring("2026-12"), [])
            self.ask("restore_recurring", row=row)
            self.assertEqual(self.ledger.recurring("2026-12"), [rent])

    def test_export(self):
        self.assertTrue(self.ask("export").endswith("finance-2026-12-25"))
        self.api._choose_folder = lambda: None
        self.assertIsNone(self.ask("export"))


class ImportData(ApiCase):
    def other(self, name="other.db"):
        path = self.folder / "elsewhere" / name
        with Ledger(path, today="2026-12-25") as book:
            book.add_expense("2025-01-02", "Théirs", 7)
            book.save_setting("theme", "dark")
        return path

    def test_replaces_everything_and_can_be_undone(self):
        self.ledger.add_expense("2026-12-01", "Mine", 5)
        self.ledger.update_month("2026-12", income=100)
        path = self.other()
        original = path.read_bytes()
        self.api._choose_file = lambda: str(path)
        seen = self.ask("choose_import")
        self.assertEqual((seen["expenses"], seen["first"], seen["current"], seen["name"]), (1, "2025-01-02", 1, "other.db"))
        self.assertEqual(self.ledger.list_expenses("2026-12")[0]["name"], "Mine")  # looking changes nothing
        done = self.ask("import_data", path=seen["path"])
        self.assertEqual([row["name"] for row in self.ask("load", scope="all")["expenses"]], ["Théirs"])
        self.assertEqual((self.ask("load")["theme"], self.ledger.month("2026-12")["income_cents"]), ("dark", 0))
        self.assertEqual(path.read_bytes(), original)
        self.ask("import_data", path=done["before"])
        self.assertEqual([row["name"] for row in self.ask("load", scope="all")["expenses"]], ["Mine"])
        self.assertEqual(self.ledger.month("2026-12")["income_cents"], 10000)
        self.ledger.close()
        self.ledger = Ledger(self.folder / "finance.db", today="2026-12-25")  # and it's really on disk
        self.addCleanup(self.ledger.close)
        self.assertEqual(self.ledger.list_expenses("2026-12")[0]["name"], "Mine")

    def test_a_version_1_database_is_upgraded_on_the_way_in(self):
        path = self.folder / "old.db"
        with closing(sqlite3.connect(path)) as con:
            con.executescript(MIGRATIONS[0] + ";PRAGMA user_version = 1;INSERT INTO expenses (date, name, amount_cents) VALUES ('2026-01-01', 'Old', 100);")
        self.assertEqual(self.ask("import_data", path=str(path))["expenses"], 1)
        with closing(sqlite3.connect(path)) as con:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_other_files_are_refused_and_nothing_changes(self):
        self.ledger.add_expense("2026-12-01", "Mine", 5)
        files = {name: self.folder / name for name in ("text.db", "empty.db", "nothing.db", "stranger.db", "newer.db")}
        files["text.db"].write_text("hello" * 500)
        files["empty.db"].write_bytes(b"")
        for name, script in {"stranger.db": "CREATE TABLE a (b); PRAGMA user_version = 2;", "newer.db": "CREATE TABLE a (b); PRAGMA user_version = 99;"}.items():
            with closing(sqlite3.connect(files[name])) as con:
                con.executescript(script)
        for path in (*files.values(), self.ledger.path):
            answer = self.api.call("import_data", {"path": str(path)})
            self.assertFalse(answer["ok"], path)
            self.assertNotIn("errors.log", answer["error"])
        self.assertEqual(self.ledger.list_expenses("2026-12")[0]["name"], "Mine")
        self.assertEqual(list((self.folder / "backups").glob("before-import-*")), [])

    def test_cancelling(self):
        self.api._choose_file = lambda: None
        self.assertIsNone(self.ask("choose_import"))


class Upgrade(unittest.TestCase):
    def test_version_1_keeps_every_expense(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "finance.db"
            with closing(sqlite3.connect(path)) as con:
                con.executescript(MIGRATIONS[0] + ";PRAGMA user_version = 1;")
                con.executemany("INSERT INTO expenses (id, date, name, amount_cents, category_id, note, source_id) VALUES (?,?,?,?,?,?,?)",
                                [(5, "2026-12-01", "Café", 450, 2, "n", "a" * 32), (9, "2026-12-02", "Uber", -100, None, "", "b" * 32)])
                con.commit()
            with Ledger(path, today="2026-12-25") as book:
                self.assertEqual(book.list_expenses("2026-12"), [
                    {"id": 9, "date": "2026-12-02", "name": "Uber", "amount_cents": -100, "category_id": None, "note": ""},
                    {"id": 5, "date": "2026-12-01", "name": "Café", "amount_cents": 450, "category_id": 2, "note": "n"}])
                self.assertEqual(book.add_expense("2026-12-03", "New", 1)["id"], 10)
                self.assertEqual(book.delete_category(2), 1)
            self.assertTrue((Path(temp) / "backups" / "before-upgrade-from-version-1.db").exists())

    def test_a_database_in_appdata_is_copied_once(self):
        with tempfile.TemporaryDirectory() as temp:
            old, new = Path(temp) / "AppData" / "finance.db", Path(temp) / "FinanceApp" / "finance.db"
            bring_over(old, new)
            self.assertFalse(new.exists())
            with Ledger(old, today="2026-12-25") as book:
                book.add_expense("2026-12-01", "Kept", 5)
            bring_over(old, new)
            with Ledger(new, today="2026-12-25") as book:
                self.assertEqual(len(book.list_expenses("2026-12")), 1)
                book.add_expense("2026-12-02", "Newer", 6)
            bring_over(old, new)  # must not overwrite newer data
            with Ledger(new, today="2026-12-25") as book:
                self.assertEqual(len(book.list_expenses("2026-12")), 2)
            self.assertTrue(old.exists())


if __name__ == "__main__":
    unittest.main()
