"""Opens the finance app:  python app.py"""

import os
import sys
import tempfile
import traceback
from pathlib import Path

try:
    import webview
except ModuleNotFoundError:
    sys.exit("The window library is missing. Run this once, then try again:\n\n    python -m pip install -r requirements.txt\n")

from finance.api import Api
from finance.core import FinanceError
from finance.ledger import Ledger

UI = Path(__file__).resolve().parent / "ui" / "index.html"


def main() -> None:
    try:
        ledger = Ledger()
    except FinanceError as error:
        webview.create_window("Finance", html=f"<body style='font:16px sans-serif;padding:40px'><h1>Can't open your data</h1><p>{error}</p>")
        webview.start()
        sys.exit(1)

    def choose_folder():
        chosen = window.create_file_dialog(webview.FileDialog.FOLDER)
        return chosen[0] if chosen else None

    def choose_file():
        chosen = window.create_file_dialog(webview.FileDialog.OPEN, directory=str(ledger.path.parent),
                                           file_types=("Finance database (*.db)", "All files (*.*)"))
        return chosen[0] if chosen else None

    window = webview.create_window(
        "Finance", str(UI), js_api=Api(ledger, choose_folder=choose_folder, choose_file=choose_file), width=1440, height=940, min_size=(480, 600),
        background_color="#0d1118" if ledger.settings()["theme"] == "dark" else "#e7ecf2", text_select=True)
    # Edge draws the page. Without this, Windows could fall back to Internet Explorer.
    webview.start(gui="edgechromium" if sys.platform == "win32" else None)
    ledger.close()


def check(report: str) -> None:
    """The installer runs this on a new build, before replacing the old one. It never opens your data."""
    try:
        if not UI.is_file():
            raise FileNotFoundError(UI)
        if sys.platform == "win32":
            import webview.platforms.winforms  # noqa: F401 - loads .NET and Edge, the parts most likely to be missing
        with tempfile.TemporaryDirectory() as folder:
            os.environ["FINANCE_APP_DATA"] = folder
            with Ledger() as ledger:
                answer = Api(ledger).call("quick_add", {"text": "pizza 12"})
                if not answer["ok"] or not Api(ledger).call("load")["ok"]:
                    raise RuntimeError("The database code didn't answer.")
        said = "ok"
    except Exception:  # noqa: BLE001
        said = traceback.format_exc()
    Path(report).write_text(said, encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]:
        check(sys.argv[2])
    else:
        main()
