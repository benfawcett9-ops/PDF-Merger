# <img src="icon.png" width="42" alt=""> PDF Merger

[![Latest release](https://img.shields.io/github/v/release/benfawcett9-ops/PDF-Merger?color=3458d9)](https://github.com/benfawcett9-ops/PDF-Merger/releases/latest)
[![Release downloads](https://img.shields.io/github/downloads/benfawcett9-ops/PDF-Merger/total?color=137354)](https://github.com/benfawcett9-ops/PDF-Merger/releases)
[![Windows build](https://github.com/benfawcett9-ops/PDF-Merger/actions/workflows/windows.yml/badge.svg)](https://github.com/benfawcett9-ops/PDF-Merger/actions/workflows/windows.yml)
[![MIT licence](https://img.shields.io/badge/licence-MIT-43536b)](LICENSE)
![Windows x64](https://img.shields.io/badge/Windows-x64-0078d4)

**Drop in your files. Put them in order. Save one PDF.**

Combine PDFs, photos and screenshots offline on Windows. Free and open source, with no adverts or watermarks.

[**Download PDF Merger for Windows x64**](https://github.com/benfawcett9-ops/PDF-Merger/releases/latest/download/PDF-Merger-Windows-x64.zip) · [Release notes](https://github.com/benfawcett9-ops/PDF-Merger/releases/latest) · [User guide](Guide.txt)

Extract the ZIP and double-click **PDF Merger.exe**. No installer, Python, account or internet connection required. The Windows build is unsigned.

![File list with two PDFs and a picture ready to merge](file-list.png)

## Make a PDF

1. Drop PDFs, JPGs or PNGs into the window. You can also paste a screenshot with **Ctrl+V**.
2. Drag files into order. Double-click to preview a file, or click its page count to choose a range such as `1-3, 5`.
3. Choose **Merge PDF** and give the result a new name. Tick **File bookmarks** if you want a shortcut to each document inside the PDF.

## Working with individual pages

Open **Arrange pages** to rotate, remove, reverse or reorder pages. Ctrl-click to select several or Shift-click for a range. Choose **Save selected** to extract those pages into a separate PDF.

![Page editor with two pages selected for extraction](page-view.png)

## Privacy and limitations

Files are processed on your PC. The app checks the output page count and leaves original files untouched. Page view uses a temporary PDF that is removed on normal close. The last successful save folder is stored in `%LOCALAPPDATA%\PDF Merger\last-folder.txt`.

Unlock password-protected files first. Keep signed originals for verification. Check complex forms after merging. The app can rename form fields to avoid collisions.

## Run or build from source

With 64-bit Python 3.14 including Tk installed, open PowerShell in the downloaded source folder.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe pdf_merger.py
```

To build the standalone executable in a local dist folder, run

```powershell
.\.venv\Scripts\python.exe build.py build dist
```

### Tests and automated builds

Run `.\.venv\Scripts\python.exe -m unittest -v` on Windows. The tests generate their own sample files.

[GitHub Actions](https://github.com/benfawcett9-ops/PDF-Merger/actions) tests and builds the app on Windows for changes to main and version tags. Each successful run provides a ZIP and a SHA-256 checksum for review. Public releases are published separately. The original 1.0.0 download was built locally.

## Feedback and licence

[See what changed in each release](CHANGELOG.md).

[Report a problem or suggest an improvement](https://github.com/benfawcett9-ops/PDF-Merger/issues). Please use sample files and remove personal information from screenshots.

PDF Merger is released under the [MIT licence](LICENSE). Bundled components retain their own [licences and notices](THIRD-PARTY-NOTICES.txt).
