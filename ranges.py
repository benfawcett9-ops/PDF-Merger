"""A small modal editor for one file's included pages."""

import tkinter as tk
from pathlib import Path

from merge_core import format_pages, parse_pages
from ui import (
    BG,
    BLUE,
    ERROR,
    INK,
    LINE,
    SUB,
    SURFACE,
    Button,
    count,
    face,
    fit,
    frame,
    label,
    px,
    size_window,
)


def edit_range(parent, doc, apply):
    win = tk.Toplevel(parent)
    win.withdraw()
    win.transient(parent)
    win.title("Choose pages")
    win.configure(bg=BG)
    size_window(win, 468, 268, 450, 265)
    win.resizable(False, False)
    panel = frame(win)
    panel.pack(fill="both", expand=True, padx=px(24), pady=px(19))
    label(panel, fit(Path(doc.path).name, px(408), face(18, True), 12), 18, True).pack(
        anchor="w"
    )
    label(
        panel,
        f"{count(doc.pages, 'page')}   ·   Enter a range like 1-3, 5 or leave blank for all.",
        13,
        fg=SUB,
    ).pack(anchor="w", pady=(px(6), px(14)))
    value = tk.StringVar(value=format_pages(doc.selected))
    box = frame(
        panel,
        SURFACE,
        highlightthickness=1,
        highlightbackground=LINE,
        highlightcolor=BLUE,
    )
    box.pack(fill="x")
    entry = tk.Entry(
        box,
        textvariable=value,
        bg=SURFACE,
        fg=INK,
        insertbackground=INK,
        relief="flat",
        font=face(16),
        highlightthickness=0,
    )
    entry.pack(fill="x", padx=px(10), pady=px(8))
    feedback = label(panel, "", 13, fg=SUB)
    feedback.pack(anchor="w", pady=px(7))
    bar = frame(panel)
    bar.pack(side="bottom", fill="x")

    def submit(event=None):
        try:
            selection = parse_pages(value.get(), doc.pages)
        except ValueError:
            win.bell()
            return
        win.destroy()
        apply(selection)

    def change(*args):
        try:
            pages = parse_pages(value.get(), doc.pages)
            n = len(pages) if pages is not None else doc.pages
            feedback.configure(text=f"{count(n, 'page')} included", fg=SUB)
            ok.set_enabled(True)
        except ValueError as error:
            feedback.configure(text=str(error), fg=ERROR)
            ok.set_enabled(False)

    ok = Button(bar, "Apply", submit, "check", "primary")
    ok.pack(side="right")
    Button(bar, "Cancel", win.destroy, style="flat").pack(side="right", padx=px(10))
    Button(bar, "All pages", lambda: value.set("")).pack(side="left")
    value.trace_add("write", change)
    change()
    entry.selection_range(0, "end")
    win.bind("<Escape>", lambda e: win.destroy())
    win.bind("<Return>", submit)
    win.deiconify()
    win.grab_set()
    entry.focus_set()
    parent.wait_window(win)
