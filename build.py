"""Build the portable x64 application. Run with python build.py."""

import _tkinter
import sys
import tkinter
import zipfile
from pathlib import Path

import PyInstaller.__main__
import tkinterdnd2


def ensure_tcl_tk_data(staging: Path):
    """Extract Tcl/Tk 9 embedded zipfs libraries when disk folders are absent."""
    tcl_lib = tkinter.Tcl().eval("info library")
    if Path(tcl_lib).is_dir():
        return []
    search_dirs = []
    for candidate in (
        Path(getattr(_tkinter, "__file__", "")).parent,
        Path(sys.base_prefix) / "DLLs",
        Path(sys.base_prefix),
        Path(sys.base_prefix) / "Library" / "bin",
    ):
        if candidate.is_dir() and candidate not in search_dirs:
            search_dirs.append(candidate)

    tcl_out = staging / "_tcl_data"
    tk_out = staging / "_tk_data"
    seen_dlls = set()
    for folder in search_dirs:
        for pattern in ("*tcl9*.dll", "*tk9*.dll"):
            for dll in folder.glob(pattern):
                if dll in seen_dlls or not zipfile.is_zipfile(dll):
                    continue
                seen_dlls.add(dll)
                with zipfile.ZipFile(dll) as zf:
                    names = zf.namelist()
                    if any(n.startswith("tcl_library/") for n in names) and not (tcl_out / "init.tcl").is_file():
                        for member in names:
                            if member.startswith("tcl_library/") and not member.endswith("/"):
                                rel = member[len("tcl_library/") :]
                                if not rel.startswith("demos/") and not rel.endswith(".lib"):
                                    dest = tcl_out / rel
                                    dest.parent.mkdir(parents=True, exist_ok=True)
                                    dest.write_bytes(zf.read(member))
                    if any(n.startswith("tk_library/") for n in names) and not (tk_out / "tk.tcl").is_file():
                        for member in names:
                            if member.startswith("tk_library/") and not member.endswith("/"):
                                rel = member[len("tk_library/") :]
                                if not rel.startswith("demos/") and not rel.endswith(".lib"):
                                    dest = tk_out / rel
                                    dest.parent.mkdir(parents=True, exist_ok=True)
                                    dest.write_bytes(zf.read(member))

    if not (tcl_out / "init.tcl").is_file() or not (tk_out / "tk.tcl").is_file():
        raise RuntimeError(
            f"Tcl/Tk data not found on disk ({tcl_lib!r}) and could not extract zipfs from Tcl 9 DLLs."
        )
    return ["--add-data", f"{tcl_out};_tcl_data", "--add-data", f"{tk_out};_tk_data"]


source = Path(__file__).resolve().parent
build = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else source / "build"
out = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else source.parent
build.mkdir(parents=True, exist_ok=True)
arch = "win-x64" + ("-tcl9" if tkinter.TclVersion >= 9 else "")
dnd = Path(tkinterdnd2.__file__).parent / "tkdnd" / arch
extra_tcl_data = ensure_tcl_tk_data(build)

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
        *extra_tcl_data,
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
