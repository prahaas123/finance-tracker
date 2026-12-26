"""Opening, upgrading and backing up the database file."""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path

from .core import FinanceError

KEEP_DAILY = 30

# What a finance database must have, checked before importing one.
COLUMNS = {
    "categories": "id, name, icon, position, keywords",
    "expenses": "id, date, name, amount_cents, category_id, note",
    "budgets": "category_id, start_month, amount_cents",
    "recurring": "id, name, amount_cents, start_month, end_month",
    "months": "month, span, income_cents, term, comment, unitemized_cents",
    "settings": "key, value",
}

# Each entry upgrades the database by one version. Never edit a released entry:
# add a new one after it.
MIGRATIONS = [
    """
    CREATE TABLE categories (
        id        INTEGER PRIMARY KEY,
        name      TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK (trim(name) <> ''),
        icon      TEXT NOT NULL DEFAULT '',
        position  INTEGER NOT NULL DEFAULT 0,
        keywords  TEXT NOT NULL DEFAULT ''   -- comma separated, for quick add
    );

    CREATE TABLE expenses (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        date          TEXT NOT NULL CHECK (date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
        name          TEXT NOT NULL CHECK (trim(name) <> ''),
        amount_cents  INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents <> 0),
        category_id   INTEGER REFERENCES categories(id) ON DELETE SET NULL,
        note          TEXT NOT NULL DEFAULT '',
        source_id     TEXT UNIQUE            -- removed in version 2
    );
    CREATE INDEX expenses_date ON expenses(date);
    CREATE INDEX expenses_category ON expenses(category_id);
    CREATE INDEX expenses_name ON expenses(name COLLATE NOCASE);

    -- A budget applies from start_month until the category's next row.
    CREATE TABLE budgets (
        category_id   INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
        start_month   TEXT NOT NULL CHECK (start_month GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
        amount_cents  INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents >= 0),
        PRIMARY KEY (category_id, start_month)
    ) WITHOUT ROWID;

    -- A price change ends one row and starts another, so past months keep their price.
    CREATE TABLE recurring (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        name          TEXT NOT NULL CHECK (trim(name) <> ''),
        amount_cents  INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents >= 0),
        start_month   TEXT NOT NULL CHECK (start_month GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
        end_month     TEXT CHECK (end_month IS NULL OR end_month >= start_month)  -- last month included
    );

    -- What you type about a month. Spending and savings are never stored here.
    CREATE TABLE months (
        month             TEXT PRIMARY KEY CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
        span              INTEGER NOT NULL DEFAULT 1 CHECK (span BETWEEN 1 AND 12),
        income_cents      INTEGER NOT NULL DEFAULT 0 CHECK (typeof(income_cents) = 'integer'),
        term              TEXT NOT NULL DEFAULT '',
        comment           TEXT NOT NULL DEFAULT '',
        unitemized_cents  INTEGER NOT NULL DEFAULT 0 CHECK (typeof(unitemized_cents) = 'integer')
    ) WITHOUT ROWID;

    CREATE TABLE settings (
        key    TEXT PRIMARY KEY,
        value  TEXT NOT NULL            -- JSON
    ) WITHOUT ROWID;

    INSERT INTO categories (name, icon, position, keywords) VALUES
        ('Groceries & Food', 'basket', 1, 'groceries,grocery,uber eats,lunch,dinner,breakfast,brunch,food,falafel,mels,williams,bowl,biryani,sandwich,costco,loblaws,sobeys,no frills,food basics,freshco,superstore'),
        ('Fast Food', 'pizza', 2, 'pizza,domino,burger,mcdonald,chipotle,shakeshack,milkshake,poutine,fries,subway,taco,kfc,wendy,a&w,starbucks'),
        ('Travel', 'car', 3, 'uber,gas,presto,transit,opus,train,flight,hotel,parking,bus,car rental,airbnb,lyft,ttc,go transit,petro-canada,esso'),
        ('Others', 'dots', 4, 'laundry,ticket,coffee,tea,subscription,membership,cocktail,drinks,cineplex,movie'),
        ('School', 'cap', 5, 'textbook,tuition,lab coat'),
        ('Convenience', 'cup', 6, 'water bottle,snack,chips,bagel'),
        ('Self Care', 'heart', 7, 'haircut,dental,physio,pharmacy,cough,rexall,shoppers'),
        ('Fashion', 'shirt', 8, 'jacket,shirt,shoes,pants,hoodie,uniqlo,zara,h&m,winners'),
        ('Gift', 'gift', 9, 'gift,present,flowers');
    """,
    """
    CREATE TABLE expenses_new (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        date          TEXT NOT NULL CHECK (date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'),
        name          TEXT NOT NULL CHECK (trim(name) <> ''),
        amount_cents  INTEGER NOT NULL CHECK (typeof(amount_cents) = 'integer' AND amount_cents <> 0),
        category_id   INTEGER REFERENCES categories(id) ON DELETE SET NULL,
        note          TEXT NOT NULL DEFAULT ''
    );
    INSERT INTO expenses_new SELECT id, date, name, amount_cents, category_id, note FROM expenses;
    DROP TABLE expenses;
    ALTER TABLE expenses_new RENAME TO expenses;
    CREATE INDEX expenses_date ON expenses(date);
    CREATE INDEX expenses_category ON expenses(category_id);
    CREATE INDEX expenses_name ON expenses(name COLLATE NOCASE);
    """,
]


def default_folder() -> Path:
    """FinanceApp in your user folder. Kept apart from the code, so updating
    or deleting the app never touches your data.

    Not %APPDATA%: Python from the Microsoft Store keeps a private copy of that,
    which other programs can't see and which goes when Python is uninstalled.
    """
    if os.environ.get("FINANCE_APP_DATA"):
        return Path(os.environ["FINANCE_APP_DATA"])
    folder = Path.home() / "FinanceApp"
    if os.environ.get("APPDATA"):
        bring_over(Path(os.environ["APPDATA"]) / "FinanceApp" / "finance.db", folder / "finance.db")
    return folder


def bring_over(old: Path, new: Path) -> None:
    """The first version kept the database in %APPDATA%. Copy it once, and leave the old file alone."""
    if new.exists() or not old.exists():
        return
    try:
        with closing(sqlite3.connect(old)) as con:
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check failed")
            copy_to(con, new)
    except (OSError, sqlite3.DatabaseError) as error:
        raise FinanceError(f"Couldn't copy your data from {old} to {new} ({error}). Nothing was changed.") from error


def open_database(path: str | Path, *, today: str | None = None) -> sqlite3.Connection:
    """Open the file, creating or upgrading it, and take the day's backup."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    existed = path.exists() and path.stat().st_size > 0

    # The window calls the backend from several threads. Ledger holds a lock
    # around every call, which is what makes sharing one connection safe.
    con = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA synchronous = FULL")
        if existed:
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check failed")
            backup(con, path.parent / "backups", today=today)
        _upgrade(con, path.parent / "backups" if existed else None)
    except sqlite3.DatabaseError as error:
        con.close()
        raise FinanceError(
            f"The database file can't be read ({error}). Your backups are in {path.parent / 'backups'}."
        ) from error
    except BaseException:
        con.close()
        raise
    return con


@contextmanager
def opened_copy(source: Path):
    """A checked, upgraded, temporary copy of another finance database.
    The chosen file itself is only read."""
    problem = f"{source.name} isn't a finance database, or it's damaged. Nothing was changed."
    if not source.is_file():
        raise FinanceError(f"Can't find {source}.")
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "copy.db"
        con = None
        try:
            with closing(sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)) as original:
                if original.execute("PRAGMA user_version").fetchone()[0] < 1:
                    raise FinanceError(problem)  # an empty or unrelated file must never replace your data
                copy_to(original, copy)
            con = sqlite3.connect(copy, isolation_level=None)
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise FinanceError(problem)
            _upgrade(con, None)
            for table, columns in COLUMNS.items():
                con.execute(f"SELECT {columns} FROM {table} LIMIT 1")
            yield con
        except sqlite3.DatabaseError as error:
            raise FinanceError(problem) from error
        finally:
            if con:
                con.close()


def _upgrade(con: sqlite3.Connection, backups: Path | None) -> None:
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        raise FinanceError("This database was made by a newer version of the app.")
    if backups and version < len(MIGRATIONS):
        copy_to(con, backups / f"before-upgrade-from-version-{version}.db")
    for number in range(version, len(MIGRATIONS)):
        try:
            # One transaction per version: a failed upgrade leaves the file as it was.
            con.executescript(f"BEGIN IMMEDIATE;{MIGRATIONS[number]};PRAGMA user_version = {number + 1};COMMIT;")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise


def backup(con: sqlite3.Connection, folder: Path, *, today: str | None = None) -> Path:
    """Copy the database to finance-YYYY-MM-DD.db, once per day.

    Keeps the last 30 daily copies, plus the first copy of every month.
    """
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"finance-{today or date.today().isoformat()}.db"
    if not target.exists():
        copy_to(con, target)
        _prune(folder)
    return target


def copy_to(con: sqlite3.Connection, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    with closing(sqlite3.connect(partial)) as copy:
        con.backup(copy)
    os.replace(partial, target)  # never leaves a half-written copy under the real name


def _prune(folder: Path) -> None:
    copies = sorted(p for p in folder.glob("finance-*.db") if re.fullmatch(r"finance-\d{4}-\d{2}-\d{2}\.db", p.name))
    first_of_month: dict[str, Path] = {}
    for copy in copies:
        first_of_month.setdefault(copy.name[8:15], copy)
    keep = set(copies[-KEEP_DAILY:]) | set(first_of_month.values())
    for copy in copies:
        if copy not in keep:
            copy.unlink(missing_ok=True)
