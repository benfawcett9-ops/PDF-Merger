# Changelog

## [1.0.1](https://github.com/benfawcett9-ops/PDF-Merger/releases/tag/v1.0.1) · 13 December 2026

Maintenance release built by GitHub Actions for 64-bit Windows.

- Embed JPEG photos directly (`/DCTDecode`) so merged phone photos stay compact instead of expanding into raw RGB streams, while preserving EXIF orientation.
- Fix the off-by-one page number shown when a page range repeats a page.
- Step past `(2)` when suggesting a new filename after an existing-file warning.
- Sweep leftover `pdf-merger-pages-*` temp folders on startup if a previous session crashed or closed unexpectedly.

## [1.0.0](https://github.com/benfawcett9-ops/PDF-Merger/releases/tag/v1.0.0) · 13 December 2026

First public release for 64-bit Windows.

- Combine PDFs, JPGs, PNGs and pasted images into a single PDF offline.
- Preview files, choose page ranges and add bookmarks named after source files.
- Drag pages into order, reverse the document, rotate pages or export a selection.
- Undo and redo changes in both views.
- Remember the last successful save folder and follow the Windows light or dark theme on launch.
- Check the output page count and protect existing files from being overwritten.

The portable Windows download is unsigned. It includes the user guide and licence notices.
