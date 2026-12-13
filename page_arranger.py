"""Separate page workspace. PDFium lives exclusively on one rendering thread."""

import queue
import shutil
import threading
import tkinter as tk
from collections import OrderedDict
from pathlib import Path
from tkinter import messagebox, ttk

import pypdfium2 as pdfium
from merge_core import inspect_pdf, merge_documents, source_bookmarks
from PIL import ImageTk
from ui import (
    BG,
    BLUE,
    CANVAS,
    GREEN,
    INK,
    LINE,
    PALE,
    PRIMARY,
    SUB,
    SURFACE,
    WHITE,
    Button,
    bookmark_option,
    count,
    destination,
    face,
    fit,
    frame,
    label,
    open_saved,
    px,
    size_window,
)

pdfium_lock = threading.Lock()


class PageArranger:
    def __init__(self, parent, folder, labels, owner, quick=None, first=0):
        self.owner = owner
        self.quick = quick is not None
        self.folder = folder
        self.snapshot = quick if self.quick else str(Path(folder) / "pages.pdf")
        self.labels = labels
        self.order = list(range(len(labels)))
        self.rotations = {}
        self.saved_state = self.state()
        self.selected = set()
        self.anchor = None
        self.collapse_on_release = None
        self.history = []
        self.future = []
        self.dirty = False
        self.saving = False
        self.closed = False
        self.cache = OrderedDict()
        self.pending = set()
        self.failed = set()
        self.requests = queue.Queue()
        self.results = queue.Queue()
        self.stop = threading.Event()
        self.preview = None
        self.thumb_size = px(194)
        self.row_height = round(self.thumb_size * 1.28) + px(74)
        if self.quick:
            self.window = parent
            self.open_preview(first)
            self.start_renderer(self.preview)
            return
        self.output = None
        self.window = tk.Toplevel(parent)
        self.window.title("Arrange pages · PDF Merger")
        size_window(self.window, 1040, 760, 810, 510)
        self.window.configure(bg=BG)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        outer = frame(self.window)
        outer.pack(fill="both", expand=True, padx=px(22), pady=px(20))
        top = frame(outer)
        top.pack(fill="x")
        Button(top, "Files", self.close, "left", height=36).pack(
            side="left", padx=(0, px(18))
        )
        label(top, "Arrange pages", 23, True).pack(side="left")
        bookmark_option(top, self.owner.bookmarks).pack(side="left", padx=(px(18), 0))
        self.size_choice = ttk.Combobox(
            top,
            values=("Small", "Medium", "Large"),
            state="readonly",
            width=9,
            font=face(13),
        )
        self.size_choice.set("Small")
        self.size_choice.pack(side="right")
        label(top, "Thumbnails", 13, fg=SUB).pack(side="right", padx=px(10))
        self.size_choice.bind("<<ComboboxSelected>>", self.resize_pages)
        bar = frame(outer)
        bar.pack(fill="x", pady=(px(15), px(10)))
        self.reverse_button = Button(bar, "Reverse", self.reverse, height=36)
        self.undo_button = Button(bar, "Undo", self.undo, "undo", "flat", 36)
        self.redo_button = Button(bar, "Redo", self.redo, "redo", "flat", 36)
        self.rotate_button = Button(bar, "Rotate", self.rotate, "rotate", height=36)
        self.remove_button = Button(bar, "Remove", self.remove, "trash", height=36)
        self.preview_button = Button(
            bar, "Preview", self.preview_selected, "zoom", height=36
        )
        for b in (
            self.rotate_button,
            self.remove_button,
            self.preview_button,
            self.reverse_button,
            self.undo_button,
            self.redo_button,
        ):
            b.pack(side="left", padx=(0, px(8)))
        self.count = tk.StringVar()
        label(bar, textvariable=self.count, size=14, strong=True).pack(side="right")
        footer = frame(outer)
        footer.pack(side="bottom", fill="x", pady=(px(14), 0))
        self.save_button = Button(
            footer, "Save all pages", self.save, None, "primary", 42
        )
        self.save_button.pack(side="right")
        self.save_selected_button = Button(
            footer, "Save selected", lambda: self.save(True), height=42
        )
        self.save_selected_button.pack(side="right", padx=px(9))
        self.open_button = Button(
            footer,
            "Open PDF",
            lambda: open_saved(self.window, self.output),
            "open",
            "flat",
            38,
        )
        self.status = tk.StringVar(
            value="Ctrl-click to select more pages  ·  Shift-click for a range"
        )
        self.note = label(footer, textvariable=self.status, size=13, fg=SUB)
        self.note.pack(side="left")
        body = frame(
            outer,
            CANVAS,
            highlightthickness=1,
            highlightbackground=LINE,
            highlightcolor=LINE,
        )
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, bg=body["bg"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=self.scroll)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Button-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Double-Button-1>", self.enlarge)
        self.window.bind("<Delete>", lambda e: self.remove())
        self.window.bind("<Control-z>", lambda e: self.undo())
        self.window.bind("<Control-y>", lambda e: self.redo())
        self.window.bind("<Control-s>", lambda e: self.save())
        self.window.bind("<Control-a>", self.select_all)
        self.window.bind("<Control-r>", lambda e: self.rotate())
        self.window.bind("<Alt-Left>", lambda e: self.shift(-1))
        self.window.bind("<Alt-Right>", lambda e: self.shift(1))
        self.drag_start = None
        self.drag_target = None
        self.draw()
        self.window.grab_set()
        self.canvas.focus_set()
        self.start_renderer(self.window)

    def start_renderer(self, target):
        self.target = target
        self.renderer = threading.Thread(target=self.render_worker, daemon=False)
        self.renderer.start()
        self.target.after(70, self.poll)

    def render_worker(self):
        # A previous workspace can still be closing its PDFium handles.
        with pdfium_lock:
            self.render_pages()

    def render_pages(self):
        pdf = None
        try:
            pdf = pdfium.PdfDocument(self.snapshot)
            pdf.init_forms()
            while not self.stop.is_set():
                key = self.requests.get()
                if key is None or self.stop.is_set():
                    break
                number, rotation, size, *height_limit = key
                page = bitmap = None
                try:
                    page = pdf[number]
                    width, height = page.get_size()
                    if rotation in (90, 270):
                        width, height = height, width
                    scale = min(
                        size / width,
                        (height_limit[0] if height_limit else size * 1.28) / height,
                    )
                    bitmap = page.render(
                        scale=scale, rotation=rotation, draw_annots=True
                    )
                    self.results.put(("image", key, bitmap.to_pil().copy()))
                except Exception as error:
                    self.results.put(("render_error", key, str(error)))
                finally:
                    if bitmap is not None:
                        bitmap.close()
                    if page is not None:
                        page.close()
        except Exception as error:
            self.results.put(("fatal", None, str(error)))
        finally:
            if pdf is not None:
                pdf.close()
            if self.quick:
                self.snapshot = None
            elif self.stop.is_set():
                shutil.rmtree(self.folder, ignore_errors=True)

    def request(self, key):
        if None in self.failed:
            self.failed.add(key)
            return
        if key not in self.cache and key not in self.pending and key not in self.failed:
            self.pending.add(key)
            self.requests.put(key)

    def draw(self):
        if self.closed or self.quick:
            return
        self.dirty = self.state() != self.saved_state
        self.canvas.delete("all")
        self.columns = max(1, self.canvas.winfo_width() // (self.thumb_size + px(32)))
        self.cell = self.canvas.winfo_width() / self.columns
        self.canvas.configure(
            scrollregion=(
                0,
                0,
                self.canvas.winfo_width(),
                max(1, (len(self.order) + self.columns - 1) // self.columns)
                * self.row_height,
            )
        )
        top = self.canvas.canvasy(0)
        bottom = top + self.canvas.winfo_height()
        first = max(0, int(top // self.row_height) * self.columns)
        last = min(len(self.order), (int(bottom // self.row_height) + 1) * self.columns)
        self.visible_photos = []
        if not self.order:
            self.canvas.create_text(
                self.canvas.winfo_width() / 2,
                self.canvas.winfo_height() / 2,
                text="No pages left. Use Undo to restore them.",
                fill=SUB,
                font=face(16, True),
            )
        for position in range(first, last):
            number = self.order[position]
            x = round((position % self.columns + 0.5) * self.cell)
            y = (position // self.columns) * self.row_height + px(12)
            image_height = round(self.thumb_size * 1.28)
            half_width = self.thumb_size // 2 + px(9)
            active = number in self.selected
            self.canvas.create_rectangle(
                x - half_width,
                y,
                x + half_width,
                y + self.row_height - px(24),
                fill=SURFACE,
                outline=BLUE if active else LINE,
                width=px(2) if active else 1,
            )
            rotation = self.rotations.get(number, 0)
            key = (number, rotation, self.thumb_size)
            cy = y + px(40) + image_height / 2
            if key in self.cache:
                photo = self.cache[key]
                self.cache.move_to_end(key)
                self.visible_photos.append(photo)
                self.canvas.create_image(x, cy, image=photo)
            else:
                self.canvas.create_text(
                    x,
                    cy,
                    text="Preview unavailable"
                    if key in self.failed
                    else "Loading preview…",
                    font=face(13),
                    fill=SUB,
                )
                self.request(key)
            name, page, _ = self.labels[number]
            l = x - half_width + px(9)
            self.canvas.create_rectangle(
                l,
                y + px(7),
                l + px(32),
                y + px(31),
                outline="",
                fill=PRIMARY if active else PALE,
            )
            self.canvas.create_text(
                l + px(16),
                y + px(19),
                text=str(position + 1),
                font=face(12, True),
                fill=WHITE if active else BLUE,
            )
            right = f" · {page}"
            caption = (
                fit(
                    name,
                    self.thumb_size - px(43) - face(12).measure(right),
                    face(12),
                    5,
                )
                + right
            )
            self.canvas.create_text(
                l + px(40),
                y + px(19),
                anchor="w",
                text=caption,
                font=face(12),
                fill=SUB,
            )
        self.count.set(
            count(len(self.order), "page")
            + (f"  ·  {len(self.selected)} selected" if self.selected else "")
        )
        for btn, ok in (
            (self.reverse_button, len(self.order) > 1),
            (self.remove_button, self.selected),
            (self.rotate_button, self.selected),
            (self.undo_button, self.history),
            (self.redo_button, self.future),
            (self.save_button, self.order),
            (self.save_selected_button, self.selected),
            (self.preview_button, self.selected),
        ):
            btn.set_enabled(ok and not self.saving)

    def state(self):
        return tuple((n, self.rotations.get(n, 0)) for n in self.order)

    def select_all(self, event):
        if not self.saving:
            self.selected = set(self.order)
            self.draw()
        return "break"

    def rotate(self):
        if not self.selected or self.saving:
            return
        self.remember()
        for n in self.selected:
            self.rotations[n] = (self.rotations.get(n, 0) + 90) % 360
        self.draw()

    def resize_pages(self, event=None):
        first = int(self.canvas.canvasy(0) // self.row_height) * self.columns
        self.thumb_size = px(
            {"Small": 194, "Medium": 300, "Large": 465}[self.size_choice.get()]
        )
        self.row_height = round(self.thumb_size * 1.28) + px(74)
        self.draw()
        rows = max(1, (len(self.order) + self.columns - 1) // self.columns)
        self.canvas.yview_moveto((first // self.columns) / rows)
        self.draw()

    def scroll(self, *args):
        self.canvas.yview(*args)
        self.draw()

    def wheel(self, event):
        self.scroll("scroll", -1 if event.delta > 0 else 1, "units")
        return "break"

    def hit(self, event):
        if not 0 <= event.x < self.canvas.winfo_width():
            return None
        position = int(
            self.canvas.canvasy(event.y) // self.row_height
        ) * self.columns + int(event.x // self.cell)
        return position if 0 <= position < len(self.order) else None

    def press(self, event):
        if self.saving:
            return
        index = self.hit(event)
        state = getattr(event, "state", 0)
        ctrl, shift = bool(state & 0x0004), bool(state & 0x0001)
        self.drag_start = (
            (event.x, event.y) if index is not None and not (ctrl or shift) else None
        )
        self.drag_target = None
        self.collapse_on_release = None
        if index is None:
            self.selected.clear()
            self.anchor = None
        else:
            number = self.order[index]
            if shift:
                start = (
                    self.order.index(self.anchor)
                    if self.anchor in self.order
                    else index
                )
                pages = set(self.order[min(start, index) : max(start, index) + 1])
                self.selected = self.selected | pages if ctrl else pages
                if self.anchor not in self.order:
                    self.anchor = number
            elif ctrl:
                self.selected.symmetric_difference_update({number})
                self.anchor = number
            else:
                if number in self.selected:
                    self.collapse_on_release = number
                else:
                    self.selected = {number}
                self.anchor = number
        self.canvas.focus_set()
        self.draw()

    def motion(self, event):
        if not self.drag_start or self.saving:
            return
        if abs(event.x - self.drag_start[0]) + abs(event.y - self.drag_start[1]) < 10:
            return
        self.collapse_on_release = None
        if event.y < 25:
            self.scroll("scroll", -1, "units")
        elif event.y > self.canvas.winfo_height() - 25:
            self.scroll("scroll", 1, "units")
        self.drag_target = self.hit(event)
        self.canvas.delete("target")
        if self.drag_target is not None:
            x = (self.drag_target % self.columns) * self.cell + 5
            y = (self.drag_target // self.columns) * self.row_height + 8
            self.canvas.create_rectangle(
                x,
                y,
                x + self.cell - 10,
                y + self.row_height - 18,
                outline=BLUE,
                width=4,
                dash=(6, 4),
                tags="target",
            )

    def remember(self):
        self.history.append(self.snapshot_state())
        self.future.clear()
        self.reset_status()
        self.history = self.history[-50:]
        self.dirty = True

    def release(self, event):
        if self.drag_target is not None and self.selected and not self.saving:
            moving = [number for number in self.order if number in self.selected]
            remaining = [number for number in self.order if number not in self.selected]
            first = self.order.index(moving[0])
            boundary = self.drag_target + (1 if self.drag_target > first else 0)
            target = sum(
                number not in self.selected for number in self.order[:boundary]
            )
            order = remaining[:target] + moving + remaining[target:]
            if order != self.order:
                self.remember()
                self.order = order
        elif self.collapse_on_release is not None and not self.saving:
            self.selected = {self.collapse_on_release}
        self.collapse_on_release = None
        self.drag_start = self.drag_target = None
        self.draw()

    def shift(self, delta):
        if not self.selected or self.saving:
            return
        order = self.order.copy()
        positions = range(1, len(order)) if delta < 0 else range(len(order) - 2, -1, -1)
        for position in positions:
            neighbour = position + delta
            if (
                order[position] in self.selected
                and order[neighbour] not in self.selected
            ):
                order[position], order[neighbour] = order[neighbour], order[position]
        if order != self.order:
            self.remember()
            self.order = order
            self.draw()

    def reverse(self):
        if not self.saving and len(self.order) > 1:
            self.remember()
            self.order.reverse()
            self.canvas.yview_moveto(0)
            self.draw()
            self.status.set("Reversed all pages  ·  Ctrl+Z to undo")

    def remove(self):
        if self.selected and not self.saving:
            self.remember()
            self.order = [
                number for number in self.order if number not in self.selected
            ]
            self.selected.clear()
            self.anchor = None
            self.drag_start = self.drag_target = self.collapse_on_release = None
            self.draw()

    def snapshot_state(self):
        return (
            self.order.copy(),
            self.selected.copy(),
            self.anchor,
            self.rotations.copy(),
        )

    def restore(self, source, target):
        if source and not self.saving:
            target.append(self.snapshot_state())
            self.order, self.selected, self.anchor, self.rotations = source.pop()
            self.reset_status()
            self.draw()
            if self.selected:
                position = next(
                    i for i, n in enumerate(self.order) if n in self.selected
                )
                y = (position // self.columns) * self.row_height
                top = self.canvas.canvasy(0)
                if y < top or y > top + self.canvas.winfo_height() - px(60):
                    rows = (len(self.order) + self.columns - 1) // self.columns
                    self.scroll("moveto", (position // self.columns) / rows)

    def undo(self):
        self.restore(self.history, self.future)

    def redo(self):
        self.restore(self.future, self.history)

    def reset_status(self):
        self.open_button.pack_forget()
        self.note.configure(fg=SUB)
        self.status.set("Drag to reorder  ·  Double-click a page to preview")

    def enlarge(self, event):
        index = self.hit(event)
        if index is None:
            return
        self.open_preview(self.order[index])

    def preview_selected(self):
        number = next(
            (number for number in self.order if number in self.selected), None
        )
        if number is not None:
            self.open_preview(number)

    def open_preview(self, number):
        if self.preview is not None and self.preview.winfo_exists():
            self.close_preview()
        self.preview = tk.Toplevel(self.window)
        self.preview.title(self.labels[number][0])
        size_window(self.preview, 980, 840, 610, 400)
        self.preview.configure(bg=BG)
        self.preview_zoom = 1.0
        self.preview_after = None
        self.preview_key = None
        self.preview_number = number
        bar = frame(self.preview)
        bar.pack(fill="x", padx=px(12), pady=px(10))
        Button(bar, "", lambda: self.browse(-1), "left", width=36).pack(side="left")
        self.page_index = label(bar, "", 14, True)
        self.page_index.pack(side="left", padx=px(8))
        Button(bar, "", lambda: self.browse(1), "right", width=36).pack(side="left")
        Button(bar, "", lambda: self.zoom_preview(1 / 1.25), "minus", width=36).pack(
            side="left", padx=(px(16), px(5))
        )
        Button(bar, "", lambda: self.zoom_preview(1.25), "plus", width=36).pack(
            side="left"
        )
        Button(bar, "Fit page", self.fit_preview).pack(side="left", padx=px(6))
        self.preview_scale = tk.StringVar(value="100%")
        label(bar, textvariable=self.preview_scale).pack(side="left", padx=px(6))
        Button(bar, "Close", self.close_preview, "x", "flat").pack(side="right")
        self.preview.bind("<Left>", lambda e: self.browse(-1))
        self.preview.bind("<Right>", lambda e: self.browse(1))
        body = frame(self.preview)
        body.pack(fill="both", expand=True)
        self.preview_canvas = tk.Canvas(body, bg=CANVAS, highlightthickness=0)
        vertical = ttk.Scrollbar(
            body, orient="vertical", command=self.preview_canvas.yview
        )
        horizontal = ttk.Scrollbar(
            body, orient="horizontal", command=self.preview_canvas.xview
        )
        self.preview_canvas.configure(
            yscrollcommand=vertical.set, xscrollcommand=horizontal.set
        )
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.preview_canvas.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.preview_canvas.bind("<Configure>", self.schedule_preview)
        self.preview_canvas.bind(
            "<MouseWheel>",
            lambda e: self.preview_canvas.yview_scroll(
                -1 if e.delta > 0 else 1, "units"
            ),
        )
        self.preview.bind("<Escape>", lambda e: self.close_preview())
        self.preview.protocol("WM_DELETE_WINDOW", self.close_preview)
        self.preview.grab_set()
        self.preview.focus_set()

    def browse(self, delta):
        pos = self.order.index(self.preview_number) + delta
        if 0 <= pos < len(self.order):
            self.preview_number = self.order[pos]
            self.preview_canvas.xview_moveto(0)
            self.preview_canvas.yview_moveto(0)
            self.refresh_preview()

    def close_preview(self):
        if self.preview is not None and self.preview.winfo_exists():
            if self.preview_after is not None:
                self.preview.after_cancel(self.preview_after)
            self.preview.destroy()
        self.preview = None
        if self.quick:
            self.closed = True
            self.stop.set()
            self.requests.put(None)
            self.cache.clear()
            self.owner.rows.focus_set()
            self.owner.arranger = None
        elif not self.closed:
            self.window.grab_set()
            self.canvas.focus_set()

    def zoom_preview(self, factor):
        self.preview_zoom = max(1.0, min(3.0, self.preview_zoom * factor))
        self.schedule_preview()

    def fit_preview(self):
        self.preview_zoom = 1.0
        self.preview_canvas.xview_moveto(0)
        self.preview_canvas.yview_moveto(0)
        self.schedule_preview()

    def schedule_preview(self, event=None):
        if self.preview_after is not None:
            self.preview.after_cancel(self.preview_after)
        self.preview_after = self.preview.after(120, self.refresh_preview)

    def refresh_preview(self):
        self.preview_after = None
        width = max(100, self.preview_canvas.winfo_width() - 24)
        height = max(100, self.preview_canvas.winfo_height() - 24)
        name, p, _ = self.labels[self.preview_number]
        self.preview.title(f"{name} · Page {p}")
        self.page_index.configure(
            text=f"{self.order.index(self.preview_number) + 1} / {len(self.order)}"
        )
        self.preview_key = (
            self.preview_number,
            self.rotations.get(self.preview_number, 0),
            min(3000, round(width * self.preview_zoom)),
            min(3000, round(height * self.preview_zoom)),
        )
        self.preview_scale.set(f"{round(self.preview_zoom * 100)}%")
        self.request(self.preview_key)
        self.show_preview()

    def show_preview(self):
        if self.preview is None or not self.preview.winfo_exists():
            return
        photo = self.cache.get(self.preview_key)
        self.preview_canvas.delete("all")
        if photo:
            width = max(self.preview_canvas.winfo_width(), photo.width() + 24)
            height = max(self.preview_canvas.winfo_height(), photo.height() + 24)
            self.preview_canvas.configure(scrollregion=(0, 0, width, height))
            self.preview_canvas.create_image(width / 2, height / 2, image=photo)
            self.preview_canvas.image = photo
        else:
            text = (
                "Preview unavailable"
                if self.preview_key in self.failed or None in self.failed
                else "Loading page…"
            )
            self.preview_canvas.create_text(
                24, 24, anchor="nw", text=text, font=face(14), fill=INK
            )

    def save(self, selected_only=False):
        order = [
            number
            for number in self.order
            if not selected_only or number in self.selected
        ]
        if self.saving or not order:
            return
        output = destination(
            self.window,
            self.owner.folders.initial(self.owner.docs),
            "Selected pages" if selected_only else "Arranged",
        )
        if not output:
            return
        marks = (
            source_bookmarks(self.labels, order) if self.owner.bookmarks.get() else ()
        )
        angles = [self.rotations.get(n, 0) for n in order]
        self.saving = True
        self.draw()
        self.reset_status()
        self.status.set(f"Saving {count(len(order), 'page')}…")

        def work():
            try:
                merge_documents(
                    [inspect_pdf(self.snapshot)],
                    output,
                    page_order=order,
                    rotations=angles,
                    bookmarks=marks,
                )
                self.results.put(
                    ("exported" if selected_only else "saved", None, output)
                )
            except Exception as error:
                self.results.put(("save_error", None, str(error)))

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        if self.closed:
            return
        changed = False
        try:
            for _ in range(16):
                kind, key, value = self.results.get_nowait()
                if kind == "image":
                    self.pending.discard(key)
                    self.cache[key] = ImageTk.PhotoImage(value)
                    while len(self.cache) > 64 or (
                        len(self.cache) > 1
                        and sum(
                            photo.width() * photo.height()
                            for photo in self.cache.values()
                        )
                        > 24000000
                    ):
                        self.cache.popitem(last=False)
                    changed = True
                    if len(key) == 4 and key == self.preview_key:
                        self.show_preview()
                elif kind in ("render_error", "fatal"):
                    self.pending.discard(key)
                    self.failed.add(key)
                    if kind == "fatal":
                        self.failed.update(self.pending)
                        self.pending.clear()
                    if not self.quick:
                        self.status.set("Some pages could not be previewed.")
                    if (
                        self.preview is not None
                        and self.preview.winfo_exists()
                        and (key is None or key == self.preview_key)
                    ):
                        self.show_preview()
                    changed = True
                else:
                    self.saving = False
                    if kind in ("saved", "exported"):
                        stored = self.owner.folders.remember(value)
                        if kind == "saved":
                            self.saved_state = self.state()
                            self.dirty = False
                        self.output = value
                        self.status.set(
                            "✓   Saved  ·  "
                            + fit(Path(value).name, px(202), face(13), 10)
                            if stored
                            else "Saved. Folder remembered for this session."
                        )
                        self.note.configure(fg=GREEN)
                        self.open_button.pack(side="left", padx=px(6))
                    else:
                        self.status.set("Could not save. Original files unchanged.")
                        messagebox.showerror(
                            "Could not save", value, parent=self.window
                        )
                    changed = True
        except queue.Empty:
            pass
        if changed:
            self.draw()
        self.target.after(70, self.poll)

    def close(self):
        if self.saving:
            return
        if self.preview is not None:
            self.close_preview()
            return
        if self.dirty and not messagebox.askyesno(
            "Leave page view?",
            "Discard the unsaved page arrangement and return to the file list?",
            parent=self.window,
        ):
            return
        self.closed = True
        self.stop.set()
        self.requests.put(None)
        self.window.grab_release()
        self.window.destroy()
        self.owner.arranger = None
        self.cache.clear()
        self.visible_photos.clear()
        if not self.renderer.is_alive():
            shutil.rmtree(self.folder, ignore_errors=True)
