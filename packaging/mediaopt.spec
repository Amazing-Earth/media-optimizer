# PyInstaller build: one folder with its own Python, the app and the built web pages.
# Run through scripts/build-installer.ps1.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

root = Path(SPECPATH).parent

# The app's own OpenSubtitles key, if the builder has one (docs/OPENSUBTITLES.md). Git ignores the file.
keys = [(str(f), ".") for f in [root / "packaging" / "opensubtitles.key"] if f.is_file()]

# The programs that keep Dolby Vision and HDR10+, fetched by build-installer.ps1. Beside vcruntime140.dll, which they need.
tools = [(str(f), ".") for f in sorted((root / "build" / "tools").glob("*.exe"))]

a = Analysis(
    [str(root / "packaging" / "launcher.py")],
    pathex=[str(root / "backend")],
    datas=[(str(root / "frontend" / "dist"), "web"), *copy_metadata("ffsubsync"), *keys, *tools],
    hiddenimports=[
        *collect_submodules("uvicorn"), *collect_submodules("ffsubsync"),
        "keyring.backends.Windows", "mediaopt.service", "mediaopt.tray", "win32timezone",
    ],
    excludes=["tkinter", "pytest", "ruff", "IPython", "matplotlib"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, exclude_binaries=True, name="MediaOptimizer", console=True, upx=False,
    icon=str(root / "packaging" / "mediaopt.ico"), version=str(root / "build" / "version_info.txt"),
)
# The same program without a console window, for the icon next to the clock (tray.py).
tray = EXE(
    pyz, a.scripts, exclude_binaries=True, name="MediaOptimizerTray", console=False, upx=False,
    icon=str(root / "packaging" / "mediaopt.ico"), version=str(root / "build" / "version_info.txt"),
)
COLLECT(exe, tray, a.binaries, a.datas, name="MediaOptimizer", upx=False)
