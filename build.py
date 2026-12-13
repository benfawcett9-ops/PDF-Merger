"""Build the portable x64 application. Run with python build.py."""

import sys
import tkinter
from pathlib import Path

import PyInstaller.__main__
import tkinterdnd2

source = Path(__file__).resolve().parent
build = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else source / "build"
out = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else source.parent
arch = "win-x64" + ("-tcl9" if tkinter.TclVersion >= 9 else "")
dnd = Path(tkinterdnd2.__file__).parent / "tkdnd" / arch
PyInstaller.__main__.run(
    [
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--name",
        "PDF Merger",
        "--workpath",
        str(build),
        "--specpath",
        str(build),
        "--distpath",
        str(out),
        "--icon",
        str(source / "merger.ico"),
        "--add-data",
        f"{source / 'merger.ico'};.",
        "--add-data",
        f"{dnd};tkinterdnd2/tkdnd/{arch}",
        "--exclude-module",
        "numpy",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "pytest",
        "--log-level",
        "WARN",
        str(source / "pdf_merger.py"),
    ]
)
