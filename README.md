# Finance app

A local finance tracker: one SQLite file on this computer, a Python backend and its own desktop window. It works offline.

## Install or update

Double-click `Install Finance.bat`. It builds `Finance.exe` from this folder, checks it, installs it in `%LOCALAPPDATA%\Programs\Finance` and adds it to the Start menu. It needs Python 3.11 or newer and the internet; the installed app needs neither. After changing the code, run it again to update.

To remove it, use Settings > Apps > Installed apps. Your data stays.

## Run it without installing

```
python -m pip install -r requirements.txt
python app.py
```

## Run the tests

```
python -m unittest
```

## Where things are

| File | What it does |
|---|---|
| `app.py` | Opens the window |
| `installer/` | Builds, installs and uninstalls the Windows app |
| `ui/` | The screens. `parts.js` has shared pieces, `screens.js` the five screens, `app.js` what's showing |
| `ui/vendor/` | Preact with htm (Apache 2.0 and MIT) and the Geist font (OFL), bundled so nothing loads from the internet |
| `finance/api.py` | What the window can ask Python for |
| `finance/core.py` | Money as whole cents, dates and months |
| `finance/database.py` | Tables, upgrades, daily backups |
| `finance/quickadd.py` | Reads `dominos 18.37 yesterday` |
| `finance/ledger.py` | Everything done with your data: expenses, budgets, recurring, terms, plan, export |
| `tests/` | Tests, using made-up figures |

## Where your data goes

`FinanceApp\finance.db` in your user folder (`%USERPROFILE%`), away from this folder, so replacing the code never touches it. The file is created the first time the app opens.

Each day you use the app, it first copies the file to `FinanceApp\backups`. It keeps the last 30 daily copies and the first copy of every month. To go back to one, choose **Import data** in the app and pick the backup.

**Import data** replaces everything in the app with a copy of the database you pick. The app saves what it had to `backups\before-import-….db` first, and never changes the file you pick.

If an upgrade changes the tables, it makes a separate copy first. Unexpected errors are written to `errors.log` in the same folder.

The file is not encrypted.

## How totals work

- Spending = expenses + recurring + anything not itemized (months entered as one total).
- Savings = income - spending.
- Totals are calculated each time and never saved.
- A new budget or recurring price applies from the month you change it. Earlier months keep the old one.
- A category's typical month is the median of its last six months with expenses, so one large purchase doesn't distort it.

## Changing the tables

Add a new entry to `MIGRATIONS` in `finance/database.py`. Never edit an entry that has already been used on your data.
