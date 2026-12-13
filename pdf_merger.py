"""Small, local-only Windows file merger."""

import ctypes
import os
import queue
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from merge_core import (
    clipboard_document,
    format_pages,
    inspect_document,
    merge_documents,
    page_labels,
    preview_bytes,
    source_bookmarks,
)
from PIL import Image, ImageGrab
from ranges import edit_range
from save_folder import SaveFolder
from tkinterdnd2 import COPY, DND_FILES, REFUSE_DROP, TkinterDnD
from ui import (
    BLUE,
    DARK,
    ERROR,
    GREEN,
    HEADER,
    HOVER,
    INK,
    LINE,
    PALE,
    SUB,
    SUCCESS,
    SURFACE,
    WHITE,
    Button,
    bookmark_option,
    count,
    destination,
    drop_icon,
    face,
    fit,
    frame,
    icon,
    label,
    open_saved,
    px,
    rounded,
    setup,
    size_window,
)


def _pid_alive(pid):
    if pid <= 0 or os.name != "nt":
        return False
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def cleanup_stale_temp():
    """Remove leftover Arrange-pages temp folders from crashed prior sessions."""
    now = time.time()
    for folder in Path(tempfile.gettempdir()).glob("pdf-merger-pages-*"):
        if not folder.is_dir():
            continue
        pid_file = folder / ".pid"
        try:
            if pid_file.is_file():
                pid = int(pid_file.read_text(encoding="ascii").strip())
                if pid == os.getpid() or _pid_alive(pid):
                    continue
            elif now - folder.stat().st_mtime < 3600:
                continue
        except (OSError, ValueError):
            continue
        shutil.rmtree(folder, ignore_errors=True)


def format_size(n):
    for unit in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024 or unit == "GB":
            return f"{max(0.1, n):.1f} {unit}" if n < 10 else f"{n:.0f} {unit}"


class Merger:
    def __init__(self, root):
        self.root = root
        self.docs = []
        self.history, self.future = [], []
        self.selected = self.hover = self.press_info = None
        self.events = queue.Queue()
        self.busy = False
        self.saved = None
        self.folders = SaveFolder()
        self.bookmarks = tk.BooleanVar(root, False)
        self.paste_count = 0
        self.drop_over = False
        self.arranger = None
        root.title("PDF Merger")
        setup(root)
        self.row = px(68)
        size_window(root, 850, 600, 665, 455)
        outer = frame(root)
        outer.pack(fill="both", expand=True, padx=px(28), pady=px(24))
        top = frame(outer)
        top.pack(fill="x", pady=(0, px(21)))
        label(top, image=icon("logo", 42)).pack(side="left", padx=(0, px(13)))
        label(top, "PDF Merger", 26, True).pack(side="left")
        self.privacy = label(
            top,
            "  Files stay on this PC",
            13,
            fg=SUB,
            image=icon("lock", 16, SUB),
            compound="left",
        )
        self.add = Button(top, "Add files", self.choose, "plus")
        self.undo = Button(top, "Undo", lambda: self.restore(False), "undo", "flat")
        self.redo = Button(top, "Redo", lambda: self.restore(True), "redo", "flat")
        self.clear = Button(top, "Clear all", self.clear_all, "trash", "flat")

        self.foot = frame(outer)
        totals = frame(self.foot)
        totals.pack(side="left")
        self.summary = label(totals, "", 15, True)
        self.summary.pack(anchor="w")
        self.bookmark_option = bookmark_option(totals, self.bookmarks)
        self.bookmark_option.pack(anchor="w")
        self.merge_button = Button(
            self.foot, "Merge PDF", self.merge, "merge", "primary", 44
        )
        self.merge_button.pack(side="right")
        self.arrange_button = Button(
            self.foot, "Arrange pages", self.arrange, "grid", "outline", 44
        )
        self.arrange_button.pack(side="right", padx=px(10))
        self.progress = ttk.Progressbar(outer, mode="indeterminate")
        self.notice = frame(outer)
        self.tick = label(self.notice, image=icon("check", 18, GREEN))
        self.message = label(self.notice, size=13, fg=SUB)
        self.open_button = Button(
            self.notice,
            "Open PDF",
            lambda: open_saved(root, self.saved),
            "open",
            "flat",
            32,
        )
        self.message.pack(side="left")
        self.notice.bind("<Configure>", lambda e: self.status_text())
        self.body = frame(
            outer,
            SURFACE,
            highlightthickness=1,
            highlightbackground=LINE,
            highlightcolor=LINE,
        )
        self.empty = tk.Canvas(
            self.body, bd=0, highlightthickness=0, bg=SURFACE, cursor="hand2"
        )
        self.empty.bind("<Configure>", self.draw_empty)
        self.empty.bind("<Button-1>", lambda e: self.choose())
        self.art = drop_icon()
        self.browse = Button(
            self.empty, "Add files", self.choose, "plus", "primary", 44, 146
        )
        self.browse.place(relx=0.5, rely=0.5, y=px(88), anchor="center")
        self.listing = frame(self.body)
        head = frame(self.listing, HEADER)
        head.pack(fill="x")
        label(head, "File order", 14, True).pack(
            side="left", padx=(px(19), px(14)), pady=px(12)
        )
        label(head, "Drag to reorder   ·   Double-click to preview", 13, fg=SUB).pack(
            side="left"
        )
        self.title_count = label(head, "", 13, fg=SUB)
        self.title_count.pack(side="right", padx=px(21))
        frame(self.listing, LINE, height=1).pack(fill="x")
        self.rows = tk.Canvas(
            self.listing, bd=0, highlightthickness=0, bg=SURFACE, takefocus=1
        )
        self.scrollbar = ttk.Scrollbar(self.listing, command=self.scroll)
        self.rows.configure(yscrollcommand=self.scrollbar.set, yscrollincrement=px(18))
        self.rows.pack(side="left", fill="both", expand=True)
        self.rows.bind("<Configure>", self.draw)
        self.rows.bind(
            "<MouseWheel>",
            lambda e: self.scroll("scroll", -3 if e.delta > 0 else 3, "units"),
        )
        self.rows.bind("<Button-1>", self.press)
        self.rows.bind("<Double-Button-1>", self.double_click)
        self.rows.bind("<Button-3>", self.context)
        self.rows.bind("<Return>", lambda e: self.quick_preview())
        self.rows.bind("<space>", lambda e: self.quick_preview())
        self.rows.bind("<B1-Motion>", self.drag)
        self.rows.bind("<ButtonRelease-1>", self.release)
        self.rows.bind("<Motion>", self.motion)
        self.rows.bind("<Leave>", lambda e: self.motion(None))
        self.rows.bind("<FocusIn>", self.focus_row)
        for seq, fn in {
            "<Control-o>": self.choose,
            "<Control-v>": self.paste,
            "<Control-g>": self.choose_pages,
            "<Control-s>": self.merge,
            "<Control-z>": lambda: self.restore(False),
            "<Control-y>": lambda: self.restore(True),
            "<Delete>": self.remove,
            "<Alt-Up>": lambda: self.move(-1),
            "<Alt-Down>": lambda: self.move(1),
            "<Up>": lambda: self.navigate(-1),
            "<Down>": lambda: self.navigate(1),
        }.items():
            root.bind(seq, lambda e, action=fn: self.shortcut(action))
        for widget in (root, self.empty, self.rows, self.browse):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self.drop)
            widget.dnd_bind("<<DropEnter>>", lambda e: self.highlight(True))
            widget.dnd_bind("<<DropLeave>>", lambda e: self.highlight(False))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()
        self.root.after(60, self.poll)

    def blocked(self):
        return self.busy or (self.arranger and not self.arranger.closed)

    def shortcut(self, action):
        if not self.blocked():
            action()
        return "break"

    def draw_empty(self, e=None):
        c = self.empty
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if min(w, h) < px(48):
            return
        c.create_rectangle(
            px(10),
            px(10),
            w - px(10),
            h - px(10),
            outline=BLUE if self.drop_over else (LINE if DARK else "#c3d0ed"),
            width=px(2) if self.drop_over else 1,
            dash=(px(5), px(4)),
        )
        x, y = w // 2, h // 2
        if h >= px(270):
            c.create_image(x, y - px(66), image=self.art)
        else:
            y -= px(47)
        c.create_text(
            x,
            y + px(9),
            text="Release to add files" if self.drop_over else "Drop files here",
            font=face(23, True),
            fill=INK,
        )
        c.create_text(
            x,
            y + px(41),
            text="Combine PDFs, JPGs and PNGs into one PDF",
            font=face(14),
            fill=SUB,
        )
        self.browse.place_configure(y=y - h // 2 + px(94))
        if h >= px(335):
            c.create_text(
                x, y + px(142), text="Ctrl+V to paste an image", font=face(13), fill=SUB
            )

    def highlight(self, on):
        if self.blocked():
            return REFUSE_DROP
        self.body.configure(
            highlightbackground=BLUE if on else LINE,
            highlightcolor=BLUE if on else LINE,
        )
        self.drop_over = on
        self.empty.configure(bg=PALE if on else SURFACE)
        self.browse.configure(bg=self.empty["bg"])
        self.browse.paint()
        self.rows.configure(bg=PALE if on else SURFACE)
        self.title_count.configure(
            text="Release to add files" if on else self.size_text,
            fg=BLUE if on else SUB,
        )
        self.draw_empty()
        return COPY

    def drop(self, event):
        self.highlight(False)
        if self.blocked():
            return REFUSE_DROP
        self.add_paths(self.root.tk.splitlist(event.data))
        return COPY

    def choose(self):
        if not self.blocked():
            self.add_paths(
                filedialog.askopenfilenames(
                    parent=self.root,
                    title="Add PDFs or pictures",
                    filetypes=[
                        ("PDFs and pictures", "*.pdf *.jpg *.jpeg *.png"),
                        ("PDF files", "*.pdf"),
                        ("Pictures", "*.jpg *.jpeg *.png"),
                    ],
                )
            )

    def status_text(self):
        available = self.notice.winfo_width() - (px(177) if self.saved else 0)
        self.message.configure(
            text=fit(self.info, max(px(80), available), face(13), 18),
            fg=GREEN if self.saved else SUB,
        )

    def refresh(self, info="", saved=None):
        self.info, self.saved = info, saved
        self.size_text = format_size(sum(d.size for d in self.docs)) + " total"
        self.tick.pack_forget()
        shade = SUCCESS if saved else self.notice.master["bg"]
        for part in (self.notice, self.message, self.open_button, self.tick):
            part.configure(bg=shade)
        self.open_button.paint()
        if saved:
            self.tick.pack(side="left", before=self.message, padx=(px(10), px(6)))
        self.bookmark_option.configure(state="disabled" if self.busy else "normal")
        loaded = bool(self.docs)
        for widget in (
            self.privacy,
            self.add,
            self.clear,
            self.redo,
            self.undo,
            self.body,
            self.foot,
            self.notice,
            self.progress,
            self.empty,
            self.listing,
            self.open_button,
        ):
            widget.pack_forget()
        if loaded:
            self.add.pack(side="right", padx=(px(12), 0))
            self.clear.pack(side="right")
        elif not (self.history or self.future):
            self.privacy.pack(side="right")
        if loaded or self.history or self.future:
            self.redo.pack(side="right")
            self.undo.pack(side="right")
        if loaded:
            self.foot.pack(side="bottom", fill="x", pady=(px(18), 0))
            self.listing.pack(expand=True, fill="both")
            pages = sum(len(d.indices) for d in self.docs)
            self.summary.configure(
                text=f"{count(len(self.docs), 'file')}  ·  {count(pages, 'page')}"
            )
            self.title_count.configure(text=self.size_text)
        else:
            self.empty.pack(expand=True, fill="both")
        if self.info:
            self.notice.pack(side="bottom", fill="x", pady=(px(9), 0))
            if self.saved:
                self.open_button.pack(side="right")
            self.status_text()
        if self.busy:
            self.progress.pack(side="bottom", fill="x")
        self.body.pack(expand=True, fill="both")
        for btn, ok in (
            (self.undo, self.history),
            (self.redo, self.future),
            (self.clear, loaded),
            (self.add, True),
            (self.browse, True),
            (self.merge_button, loaded),
            (self.arrange_button, loaded),
        ):
            btn.set_enabled(ok and not self.busy)
        self.draw()

    def draw(self, event=None):
        c = self.rows
        w, h = c.winfo_width(), c.winfo_height()
        total = len(self.docs) * self.row
        if total > h:
            if not self.scrollbar.winfo_manager():
                self.scrollbar.pack(side="right", fill="y", before=c)
        else:
            self.scrollbar.pack_forget()
        c.configure(scrollregion=(0, 0, w, max(h, total)))
        c.delete("all")
        self._chips = []
        top = max(0, int(c.canvasy(0) // self.row))
        for i in range(top, min(len(self.docs), top + h // self.row + 2)):
            doc = self.docs[i]
            path = Path(doc.path)
            y = i * self.row
            cy = y + self.row // 2
            hot = self.hover and self.hover[0] == i
            active = i == self.selected
            if hot or active:
                c.create_rectangle(
                    0,
                    y,
                    w,
                    y + self.row,
                    fill=PALE if active else HOVER,
                    outline="",
                )
            if active:
                c.create_rectangle(0, y, px(3), y + self.row, fill=BLUE, outline="")
            c.create_image(px(20), cy, image=icon("grip", 18, "#99a8bf"))
            c.create_text(
                px(48),
                cy,
                text=str(i + 1),
                font=face(13, True),
                fill=BLUE if active else SUB,
            )
            ext = path.suffix.lower()[1:]
            c.create_image(px(87), cy, image=icon("jpg" if ext == "jpeg" else ext, 36))
            space = max(1, w - px(365))
            name = fit(path.name, space, face(15, True), 11)
            location = "Clipboard" if doc.image_data is not None else str(path.parent)
            if doc.selected is not None:
                location = "Pages " + format_pages(doc.selected)
            detail = fit(
                f"{format_size(doc.size)}   ·   {location}", space, face(12), 16
            )
            c.create_text(
                px(117),
                cy - px(11),
                anchor="w",
                text=name,
                font=face(15, True),
                fill=INK,
            )
            c.create_text(
                px(117), cy + px(11), anchor="w", text=detail, font=face(12), fill=SUB
            )
            chip = w - px(183)
            if doc.pages > 1:
                over = self.hover == (i, "pages")
                shade = LINE if over else (SURFACE if active else PALE)
                self.chip = rounded(px(104), px(30), px(8), shade, shade)
                self._chips.append(self.chip)
                c.create_image(chip, cy, image=self.chip)
                total = (
                    f"{len(doc.indices)} of {doc.pages}"
                    if doc.selected is not None
                    else count(doc.pages, "page")
                )
                c.create_text(
                    chip - px(8),
                    cy,
                    text=fit(total, px(79), face(13, True)),
                    font=face(13, True),
                    fill=BLUE,
                )
                c.create_image(chip + px(40), cy, image=icon("down", 14, BLUE))
            else:
                c.create_text(chip, cy, text="1 page", font=face(13), fill=SUB)
            for glyph, dist, ok in self.actions(i):
                fg = SUB if ok and not self.busy else ("#505c73" if DARK else "#c7d0df")
                if ok and self.hover == (i, glyph) and not self.busy:
                    fg = ERROR if glyph == "x" else BLUE
                    r = px(15)
                    c.create_oval(
                        w - px(dist) - r,
                        cy - r,
                        w - px(dist) + r,
                        cy + r,
                        outline="",
                        fill=("#593644" if DARK else "#ffe4e5")
                        if glyph == "x"
                        else (LINE if DARK else "#dce6ff"),
                    )
                c.create_image(w - px(dist), cy, image=icon(glyph, 18, fg))
            c.create_line(0, y + self.row - 1, w, y + self.row - 1, fill=LINE)

    def actions(self, i):
        return [
            ("up", 101, i > 0),
            ("down", 66, i < len(self.docs) - 1),
            ("x", 29, True),
        ]

    def hit(self, e):
        i = int(self.rows.canvasy(e.y) // self.row)
        if not 0 <= i < len(self.docs):
            return None
        if (
            self.docs[i].pages > 1
            and abs(self.rows.winfo_width() - e.x - px(183)) <= px(52)
            and abs(self.rows.canvasy(e.y) - (i + 0.5) * self.row) <= px(16)
        ):
            return i, "pages"
        for glyph, dist, ok in self.actions(i):
            if abs(self.rows.winfo_width() - e.x - px(dist)) <= px(16) and abs(
                self.rows.canvasy(e.y) - (i + 0.5) * self.row
            ) < px(18):
                return i, glyph if ok else "disabled"
        return i, None

    def motion(self, e):
        hit = self.hit(e) if e and not self.busy else None
        if hit != self.hover:
            self.hover = hit
            self.rows.configure(
                cursor=("hand2" if hit[1] else "hand1")
                if hit and hit[1] != "disabled"
                else ""
            )
            self.hide_tip()
            if hit and hit[1] != "disabled":
                self.tip_timer = self.root.after(650, lambda: self.show_tip(hit))
            self.draw()

    def hide_tip(self):
        if getattr(self, "tip_timer", None):
            self.root.after_cancel(self.tip_timer)
            self.tip_timer = None
        if getattr(self, "tip", None):
            self.tip.destroy()
            self.tip = None

    def show_tip(self, hit):
        self.tip_timer = None
        if self.hover != hit or self.press_info or self.blocked():
            return
        text = {
            "pages": "Choose pages  ·  Ctrl+G",
            "up": "Move up",
            "down": "Move down",
            "x": "Remove from list",
        }.get(
            hit[1],
            "Pasted from the clipboard"
            if self.docs[hit[0]].image_data is not None
            else self.docs[hit[0]].path,
        )
        self.tip = tk.Toplevel(self.root)
        self.tip.overrideredirect(True)
        tk.Label(
            self.tip,
            text=text,
            font=face(12),
            fg=SURFACE if DARK else WHITE,
            bg=INK,
            padx=px(10),
            pady=px(5),
            wraplength=px(460),
            justify="left",
        ).pack()
        self.tip.update_idletasks()
        x, y = self.root.winfo_pointerxy()
        x = min(
            x,
            self.root.winfo_rootx()
            + self.root.winfo_width()
            - self.tip.winfo_reqwidth()
            - px(8),
        )
        self.tip.geometry(f"+{x}+{y + px(19)}")

    def scroll(self, *args):
        self.hide_tip()
        self.rows.yview(*args)
        self.hover = None
        self.draw()

    def see(self):
        if self.selected is None or not self.docs:
            return
        y = self.selected * self.row
        top = self.rows.canvasy(0)
        height = self.rows.winfo_height()
        if height > 1 and (y < top or y + self.row > top + height):
            new_top = y if y < top else y + self.row - height + px(9)
            self.scroll("moveto", new_top / (len(self.docs) * self.row))

    def focus_row(self, e):
        if self.selected is None and self.docs:
            self.selected = 0
            self.draw()

    def navigate(self, delta):
        if self.docs:
            self.selected = (
                max(0, min(len(self.docs) - 1, self.selected + delta))
                if self.selected is not None
                else 0
            )
            self.rows.focus_set()
            self.see()
            self.draw()

    def press(self, e):
        self.hide_tip()
        hit = self.hit(e)
        if self.busy or not hit:
            return
        self.rows.focus_set()
        self.selected = hit[0]
        self.press_info = hit
        self.draw()

    def drag_index(self, e):
        if not self.docs or not (0 <= e.x <= self.rows.winfo_width()):
            return None
        i = int(self.rows.canvasy(e.y) // self.row)
        return max(0, min(len(self.docs) - 1, i))

    def drag(self, e):
        if self.busy or not self.press_info or self.press_info[1]:
            return
        if e.y < px(16) or e.y > self.rows.winfo_height() - px(16):
            self.scroll("scroll", -1 if e.y < px(16) else 1, "units")
        target = self.drag_index(e)
        self.rows.delete("drop")
        if target is not None and target != self.selected:
            y = (target + int(target > self.selected)) * self.row
            self.rows.create_line(
                0,
                max(1, y - 1),
                self.rows.winfo_width(),
                max(1, y - 1),
                fill=BLUE,
                width=px(3),
                tags="drop",
            )

    def release(self, e):
        start, self.press_info = self.press_info, None
        self.rows.delete("drop")
        if not start or self.busy:
            return
        if start[1] is None:
            target = self.drag_index(e)
            if target is not None:
                self.move(target - start[0])
            return
        end = self.hit(e)
        if not end:
            return
        if start == end:
            if start[1] == "pages":
                self.choose_pages()
            elif start[1] == "x":
                self.remove()
            elif start[1] != "disabled":
                self.move(-1 if start[1] == "up" else 1)

    def double_click(self, event):
        if self.blocked():
            return
        hit = self.hit(event)
        if hit and not hit[1]:
            self.selected = hit[0]
            self.press_info = None
            self.quick_preview()
        else:
            self.press(event)

    def context(self, event):
        if self.blocked():
            return
        hit = self.hit(event)
        if not hit:
            return
        self.selected = hit[0]
        self.motion(None)
        self.draw()
        if hasattr(self, "file_menu"):
            self.file_menu.destroy()
        menu = self.file_menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(
            label="Preview", accelerator="Space", command=self.quick_preview
        )
        if self.docs[self.selected].pages > 1:
            menu.add_command(
                label="Choose pages…", accelerator="Ctrl+G", command=self.choose_pages
            )
        menu.add_separator()
        menu.add_command(
            label="Remove from list", accelerator="Delete", command=self.remove
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def choose_pages(self):
        if self.blocked() or self.selected is None:
            return
        self.hide_tip()
        index = self.selected
        doc = self.docs[index]
        if doc.pages < 2:
            return

        def apply(selection):
            if doc.selected != selection:
                self.remember()
                self.docs[index] = replace(doc, selected=selection)
                self.refresh()

        edit_range(self.root, doc, apply)

    def quick_preview(self):
        if self.blocked() or self.selected is None:
            return
        doc = self.docs[self.selected]

        def work():
            labels = [(Path(doc.path).name, i + 1, 0) for i in range(doc.pages)]
            return "quick", (preview_bytes(doc), labels, doc.indices[0])

        self.start("Opening preview…", work)

    def paste(self):
        if self.blocked():
            return
        try:
            content = ImageGrab.grabclipboard()
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not paste", str(error), parent=self.root)
            return
        if isinstance(content, list):
            self.add_paths(content)
        elif isinstance(content, Image.Image):
            self.paste_count += 1
            number = self.paste_count

            def work():
                with content:
                    doc = clipboard_document(content, number)
                return "added", ([doc], [], 0)

            self.start("Adding image…", work)
        else:
            self.refresh("Copy an image or files first, then press Ctrl+V.")

    def remember(self):
        self.hide_tip()
        self.history.append((self.docs.copy(), self.selected))
        self.history = self.history[-50:]
        self.future.clear()
        self.hover = self.press_info = None

    def restore(self, redo):
        source, target = (
            (self.future, self.history) if redo else (self.history, self.future)
        )
        if source and not self.busy:
            self.hide_tip()
            target.append((self.docs.copy(), self.selected))
            self.docs, self.selected = source.pop()
            self.hover = self.press_info = None
            self.refresh()
            self.root.after_idle(self.see)

    def move(self, delta):
        if self.selected is None or self.busy:
            return
        new = self.selected + delta
        if delta and 0 <= new < len(self.docs):
            self.remember()
            self.docs.insert(new, self.docs.pop(self.selected))
            self.selected = new
            self.refresh()
            self.see()

    def remove(self):
        if self.selected is not None and not self.busy:
            self.remember()
            self.docs.pop(self.selected)
            self.selected = (
                min(self.selected, len(self.docs) - 1) if self.docs else None
            )
            self.refresh()

    def clear_all(self):
        if self.docs and not self.busy:
            self.remember()
            self.docs.clear()
            self.selected = None
            self.refresh()

    def start(self, message, task):
        self.hide_tip()
        self.busy = True
        self.press_info = self.hover = None
        self.refresh(message)
        self.progress.start(13)

        def work():
            try:
                self.events.put(task())
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=work, daemon=True).start()

    def add_paths(self, paths):
        if self.blocked() or not paths:
            return
        existing = {d.path.casefold() for d in self.docs}

        def work():
            added, errors, skipped = [], [], 0
            for path in paths:
                try:
                    resolved = str(Path(path).resolve())
                    if resolved.casefold() in existing:
                        skipped += 1
                        continue
                    added.append(inspect_document(resolved))
                    existing.add(resolved.casefold())
                except Exception as error:
                    errors.append(f"{Path(path).name}: {error}")
            return "added", (added, errors, skipped)

        self.start("Reading files…", work)

    def merge(self):
        if self.blocked() or not self.docs:
            return
        path = destination(self.root, self.folders.initial(self.docs), "Merged")
        if path:
            docs = self.docs.copy()
            marks = source_bookmarks(page_labels(docs)) if self.bookmarks.get() else ()
            self.start(
                "Merging…",
                lambda: (
                    "saved",
                    merge_documents(
                        docs,
                        path,
                        lambda msg: self.events.put(("progress", msg)),
                        bookmarks=marks,
                    ),
                ),
            )

    def arrange(self):
        if self.blocked() or not self.docs:
            return
        docs = self.docs.copy()

        def work():
            folder = tempfile.mkdtemp(prefix="pdf-merger-pages-")
            try:
                (Path(folder) / ".pid").write_text(str(os.getpid()), encoding="ascii")
                merge_documents(docs, Path(folder) / "pages.pdf")
                labels = page_labels(docs)
                return "arrange", (folder, labels)
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise

        self.start("Preparing page previews…", work)

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "progress":
                    self.info = value
                    self.status_text()
                    continue
                self.busy = False
                self.progress.stop()
                if kind in ("quick", "arrange"):
                    self.refresh()
                    try:
                        from page_arranger import PageArranger

                        if kind == "quick":
                            self.arranger = PageArranger(
                                self.root,
                                None,
                                value[1],
                                self,
                                quick=value[0],
                                first=value[2],
                            )
                        else:
                            self.arranger = PageArranger(self.root, *value, self)
                    except Exception as error:
                        if kind == "arrange":
                            shutil.rmtree(value[0], ignore_errors=True)
                        messagebox.showerror(
                            "Could not open page view", str(error), parent=self.root
                        )
                elif kind == "added":
                    added, errors, skipped = value
                    if added:
                        self.remember()
                        self.selected = len(self.docs)
                        self.docs.extend(added)
                    self.refresh(
                        f"Skipped {count(skipped, 'duplicate')} already in the list."
                        if skipped
                        else ""
                    )
                    self.root.after_idle(self.see)
                    if errors:
                        details = "\n\n".join(errors[:5])
                        if len(errors) > 5:
                            details += f"\n\n… and {len(errors) - 5} more."
                        messagebox.showerror(
                            "Could not add some files", details, parent=self.root
                        )
                elif kind == "saved":
                    stored = self.folders.remember(value)
                    self.refresh(
                        f"Saved  ·  {value}"
                        if stored
                        else "Saved PDF. Folder remembered for this session only.",
                        value,
                    )
                else:
                    self.refresh()
                    messagebox.showerror(
                        "Could not prepare PDF", value, parent=self.root
                    )
        except queue.Empty:
            pass
        self.root.after(60, self.poll)

    def close(self):
        if self.busy:
            messagebox.showinfo(
                "Please wait",
                "Wait for the current operation to finish before closing.",
                parent=self.root,
            )
        elif self.arranger and not self.arranger.closed:
            (self.arranger.preview or self.arranger.window).lift()
        else:
            self.root.destroy()


if __name__ == "__main__":
    cleanup_stale_temp()
    if hasattr(ctypes.windll, "shcore"):
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    app = TkinterDnD.Tk()
    merger = Merger(app)
    if len(sys.argv) > 1:
        app.after_idle(lambda: merger.add_paths(sys.argv[1:]))
    app.mainloop()
