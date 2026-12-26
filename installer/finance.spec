# How PyInstaller builds Finance.exe. install.ps1 runs this.
from pathlib import Path

root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "app.py")],
    pathex=[str(root)],
    datas=[(str(root / "ui"), "ui")],
    excludes=["tkinter"],
)
exe = EXE(
    PYZ(a.pure), a.scripts, [],
    exclude_binaries=True,
    name="Finance",
    icon=str(root / "installer" / "finance.ico"),
    console=False,
    upx=False,
)
COLLECT(exe, a.binaries, a.datas, name="Finance", upx=False)
