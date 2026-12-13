"""Shared Windows styling and small, resolution-independent control glyphs."""

import ctypes
import ctypes.wintypes
import os
import tkinter as tk
import winreg
from functools import lru_cache
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from PIL import Image, ImageDraw, ImageFont, ImageTk


def windows_dark():
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


DARK = windows_dark()
BG = "#f4f6fb"
WHITE = "#ffffff"
INK = "#172239"
SUB = "#596982"
LINE = "#dce3ee"
BLUE = "#3658d9"
PALE = "#edf2ff"
GREEN = "#137354"
SURFACE = WHITE
CANVAS = "#e8edf6"
HEADER = "#f9faff"
HOVER = "#f4f7ff"
PRIMARY = BLUE
SUCCESS = "#e1f6ef"
ERROR = "#be3243"
if DARK:
    BG = "#151922"
    SURFACE = "#202633"
    HEADER = "#252d3d"
    CANVAS = "#111620"
    HOVER = "#293348"
    INK = "#f0f4ff"
    SUB = "#b6c3db"
    LINE = "#384456"
    BLUE = "#9cb6ff"
    PRIMARY = "#4261dc"
    PALE = "#303f65"
    GREEN = "#88ebbe"
    SUCCESS = "#173b34"
    ERROR = "#ffacb6"

SCALE = 1.0
APP_ICON = Path(__file__).with_name("merger.ico")


def apply_title(win):
    if not DARK:
        return

    def title(e):
        if e.widget is win:
            try:
                value = ctypes.c_int(1)
                hwnd = ctypes.wintypes.HWND(int(win.wm_frame(), 16))
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 20, ctypes.byref(value), 4
                )
            except (OSError, ValueError, tk.TclError):
                pass

    win.bind("<Map>", title, add="+")


def mix(a, b, step):
    return "#" + "".join(
        f"{round((1 - step) * int(a[i : i + 2], 16) + step * int(b[i : i + 2], 16)):02x}"
        for i in (1, 3, 5)
    )


def bookmark_option(parent, variable):
    return tk.Checkbutton(
        parent,
        text="File bookmarks",
        variable=variable,
        anchor="w",
        fg=SUB,
        bg=parent["bg"],
        font=face(13),
        cursor="hand2",
        padx=0,
        pady=0,
        bd=0,
        highlightthickness=0,
        activebackground=parent["bg"],
        activeforeground=BLUE,
        selectcolor=SURFACE,
    )


def px(n):
    return round(n * SCALE)


@lru_cache(None)
def face(size=14, strong=False):
    return font.Font(
        family="Segoe UI Semibold" if strong else "Segoe UI", size=-px(size)
    )


def fit(text, max_width, f, end=0):
    if f.measure(text) <= max_width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        n = (lo + hi + 1) // 2
        tail = min(end, n)
        portion = text[: n - tail] + "…" + (text[-tail:] if tail else "")
        if f.measure(portion) <= max_width:
            lo = n
        else:
            hi = n - 1
    tail = min(lo, end)
    return text[: lo - tail] + "…" + (text[-tail:] if tail else "")


def label(parent, text="", size=14, strong=False, fg=INK, **kw):
    return tk.Label(
        parent,
        text=text,
        font=face(size, strong),
        fg=fg,
        bg=parent["bg"],
        bd=0,
        padx=0,
        pady=0,
        **kw,
    )


def frame(parent, bg=None, **kw):
    return tk.Frame(parent, bg=bg or parent["bg"], **kw)


def count(n, noun):
    return f"{n:,} {noun}" + ("" if n == 1 else "s")


def symbol(name, size, colour=BLUE):
    # Draw at a high resolution so sloping strokes stay smooth at every DPI.
    m = max(4, (size * 4 + 23) // 24)
    canvas = Image.new("RGBA", (24 * m, 24 * m))
    d = ImageDraw.Draw(canvas)

    def xy(points):
        return tuple(round(p * m) for p in points)

    def box(points, radius, fill, outline=None, width=1.7):
        d.rounded_rectangle(xy(points), radius * m, fill, outline, round(width * m))

    def line(*pts, c=colour, w=1.9):
        d.line(xy(pts), fill=c, width=round(w * m), joint="curve")
        for x, y in (pts[:2], pts[-2:]):
            d.ellipse(xy((x - w / 2, y - w / 2, x + w / 2, y + w / 2)), fill=c)

    if name == "logo":
        with Image.open(APP_ICON) as logo:
            return logo.resize((size, size), Image.Resampling.LANCZOS)
    elif name in ("pdf", "jpg", "png"):
        red = name == "pdf"
        tint, dark = ("#ffe7e6", "#d43c43") if red else ("#daf6ed", "#13755f")
        box((3, 1, 20.5, 23), 2.5, tint)
        d.polygon(xy((14, 1, 21, 1, 21, 8)), fill=(0, 0, 0, 0))
        d.polygon(xy((14, 1, 14, 7.5, 20.5, 7.5)), fill="#ffacac" if red else "#81d7bd")
        box((0.7, 10, 19, 20.4), 1.9, dark)
        f = ImageFont.truetype("segoeuib.ttf", round(m * 7.3))
        d.text(xy((9.8, 14.6)), name.upper(), font=f, fill=WHITE, anchor="mm")
    elif name in ("plus", "minus"):
        line(4, 12, 20, 12, w=2.2)
        if name == "plus":
            line(12, 4, 12, 20, w=2.2)
    elif name == "merge":
        line(4, 20, 4, 17, 12, 10, 12, 4)
        line(20, 20, 20, 17, 12, 10)
        line(7.5, 8, 12, 3.5, 16.5, 8)
    elif name == "grid":
        for x in (3, 13.5):
            for y in (3, 13.5):
                box((x, y, x + 7.5, y + 7.5), 1.4, None, colour)
    elif name == "check":
        line(4, 12, 9, 17, 20, 6, w=2.4)
    elif name == "lock":
        box((6.6, 2, 17.4, 16), 5, None, colour, 1.8)
        box((3.5, 10, 20.5, 21.5), 2.6, BG, colour, 1.8)
        line(12, 15, 12, 17)
    elif name in ("up", "down", "left", "right"):
        line(5.5, 15, 12, 8.5, 18.5, 15, w=2.1)
        canvas = canvas.rotate({"down": 180, "left": 90, "right": 270, "up": 0}[name])
    elif name == "x":
        line(6, 6, 18, 18)
        line(6, 18, 18, 6)
    elif name == "trash":
        line(3, 6, 21, 6)
        line(9, 5, 9, 3, 15, 3, 15, 5)
        line(5.5, 6, 6.5, 21, 17.5, 21, 18.5, 6)
        line(10, 10, 10, 17, w=1.5)
        line(14, 10, 14, 17, w=1.5)
    elif name in ("undo", "redo"):
        line(8, 4, 3, 9, 8, 14)
        line(3, 9, 14, 9)
        d.arc(xy((9, 9, 20, 20)), 270, 450, fill=colour, width=round(1.9 * m))
        line(14.5, 19.1, 10, 19.1)
        if name == "redo":
            canvas = canvas.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    elif name == "grip":
        for x in (9, 15):
            for y in (5, 12, 19):
                d.ellipse(xy((x - 1.45, y - 1.45, x + 1.45, y + 1.45)), fill=colour)
    elif name == "rotate":
        d.arc(xy((2.5, 2.5, 21.5, 21.5)), 0, 325, fill=colour, width=2 * m)
        line(20, 2, 20, 8, 14, 8)
    elif name == "zoom":
        d.ellipse(xy((2.5, 2.5, 17, 17)), outline=colour, width=round(1.9 * m))
        line(15, 15, 21, 21)
        line(6.8, 9.8, 12.8, 9.8, w=1.5)
        line(9.8, 6.8, 9.8, 12.8, w=1.5)
    elif name == "open":
        line(11, 4, 4, 4, 4, 20, 20, 20, 20, 13)
        line(11, 13, 21, 3)
        line(14, 3, 21, 3, 21, 10)
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(128)
def icon(name, size=18, colour=BLUE):
    return ImageTk.PhotoImage(symbol(name, px(size), colour))


@lru_cache(48)
def rounded(w, h, r, fill, border, width=1):
    image = Image.new("RGBA", (4 * w, 4 * h))
    ImageDraw.Draw(image).rounded_rectangle(
        (1, 1, 4 * w - 2, 4 * h - 2), 4 * r, fill, border, 4 * width
    )
    return ImageTk.PhotoImage(image.resize((w, h), Image.Resampling.LANCZOS))


def drop_icon():
    # Layered file emblems for the empty drop target.
    k = px(4)
    art = Image.new("RGBA", (168 * k, 100 * k))
    for angle, kind, x, y in [
        (14, "jpg", 19, 15),
        (-11, "png", 87, 15),
        (0, "pdf", 53, 6),
    ]:
        sheet = Image.new("RGBA", (62 * k, 80 * k))
        pen = ImageDraw.Draw(sheet)
        pen.rounded_rectangle(
            (0, 0, 62 * k - 1, 80 * k - 1), 8 * k, WHITE, "#b9caf4", k
        )
        sheet.alpha_composite(symbol(kind, 38 * k), (12 * k, 12 * k))
        for line, length in [(57, 36), (64, 24)]:
            pen.rounded_rectangle(
                (13 * k, line * k, (13 + length) * k, (line + 3) * k), k, "#d0dcfa"
            )
        rot = sheet.rotate(angle, Image.Resampling.BICUBIC, expand=True)
        art.alpha_composite(
            rot, (x * k - (rot.width - 62 * k) // 2, y * k - (rot.height - 80 * k) // 2)
        )
    return ImageTk.PhotoImage(art.resize((px(168), px(100)), Image.Resampling.LANCZOS))


class Button(tk.Canvas):
    def __init__(
        self, parent, text, command, glyph=None, style="outline", height=39, width=None
    ):
        self.text, self.command, self.glyph, self.style = text, command, glyph, style
        self.f = face(14, True)
        self.enabled, self.hot, self.pressed = True, False, False
        self.fade = 0
        self.tween = None
        self.content = (
            self.f.measure(text)
            + (px(18) if glyph else 0)
            + (px(8) if glyph and text else 0)
        )
        self.w = (
            px(width) if width else self.content + px(30 if style != "flat" else 18)
        )
        self.h = px(height)
        super().__init__(
            parent,
            width=self.w,
            height=self.h,
            bg=parent["bg"],
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="hand2",
        )
        self.bind("<Enter>", lambda e: self.hover(True))
        self.bind("<Leave>", lambda e: self.hover(False))
        self.bind("<FocusIn>", self.paint)
        self.bind("<FocusOut>", self.paint)
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)
        for seq in ("<Return>", "<space>"):
            self.bind(seq, self.invoke)
        self.paint()

    def set_enabled(self, enabled):
        if self.enabled != bool(enabled):
            self.enabled = bool(enabled)
            self.configure(
                takefocus=int(self.enabled), cursor="hand2" if self.enabled else ""
            )
            self.paint()

    def press(self, e):
        if self.enabled:
            self.pressed = True
            self.paint()

    def release(self, e):
        run = self.pressed and 0 <= e.x < self.w and 0 <= e.y < self.h
        self.pressed = False
        self.paint()
        if run:
            self.invoke()

    def invoke(self, e=None):
        if self.enabled:
            self.command()
        return "break"

    def hover(self, hot):
        self.hot = hot
        if self.tween is None:
            self.transition()

    def transition(self):
        self.tween = None
        target = 4 if self.hot else 0
        if self.fade != target:
            self.fade += 1 if self.hot else -1
            self.paint()
            if self.fade != target:
                self.tween = self.after(19, self.transition)

    def paint(self, e=None):
        self.delete("all")
        amount = self.fade / 4 if self.enabled else 0
        if self.pressed and self.hot:
            amount = 1
        flat = self.style == "flat"
        start = self["bg"] if flat else SURFACE
        fill = mix(
            start, ("#3d507a" if DARK else "#dce6ff") if self.pressed else PALE, amount
        )
        edge = fill if flat else mix(LINE if DARK else "#cbd5e5", BLUE, amount * 0.5)
        fg = mix(SUB if flat else INK, BLUE, amount)
        if self.style == "primary":
            fill = mix(
                PRIMARY,
                "#213fb0" if self.pressed else ("#536fe8" if DARK else "#2848c6"),
                amount,
            )
            edge, fg = fill, WHITE
        if not self.enabled:
            fg = "#8592aa"
            if not flat:
                fill, edge = ("#272e3e", LINE) if DARK else ("#edf0f6", "#e0e6f0")
        focus = self.focus_get() == self and self.enabled
        self.back = rounded(
            self.w,
            self.h,
            px(9),
            fill,
            ("#92bcff" if focus else edge),
            px(2) if focus else 1,
        )
        self.create_image(0, 0, image=self.back, anchor="nw")
        x = (self.w - self.content) // 2
        if self.glyph:
            self.glyph_image = icon(self.glyph, 18, fg)
            self.create_image(x, self.h // 2, image=self.glyph_image, anchor="w")
            x += px(26)
        if self.text:
            self.create_text(
                x, self.h // 2, text=self.text, font=self.f, anchor="w", fill=fg
            )


def setup(root):
    global SCALE
    SCALE = max(1, round(root.winfo_fpixels("1i") / 96, 2))
    root.configure(bg=BG)
    apply_title(root)
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    root.option_add("*TCombobox*Listbox.selectBackground", PRIMARY)
    root.option_add("*TCombobox*Listbox.selectForeground", WHITE)
    root.iconbitmap(default=str(APP_ICON))
    theme = ttk.Style(root)
    theme.theme_use("clam")
    theme.configure(
        "TScrollbar",
        background=LINE if DARK else "#c1cce0",
        troughcolor=BG,
        arrowcolor=SUB,
        borderwidth=0,
        arrowsize=px(13),
        lightcolor=BG,
        darkcolor=BG,
    )
    theme.configure(
        "TCombobox",
        padding=px(6),
        arrowsize=px(14),
        bordercolor=LINE,
        background=SURFACE,
        arrowcolor=INK,
        lightcolor=SURFACE,
        darkcolor=SURFACE,
    )
    theme.map(
        "TCombobox",
        fieldbackground=[("readonly", SURFACE)],
        foreground=[("readonly", INK)],
    )
    theme.configure(
        "TProgressbar",
        background=BLUE,
        troughcolor=LINE,
        borderwidth=0,
        thickness=px(3),
    )


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.wintypes.DWORD),
        ("rcMonitor", ctypes.wintypes.RECT),
        ("rcWork", ctypes.wintypes.RECT),
        ("dwFlags", ctypes.wintypes.DWORD),
    ]


def _work_area(win):
    area = ctypes.wintypes.RECT()
    ref = win.master if isinstance(win, tk.Toplevel) and win.master else win
    try:
        ref.update_idletasks()
        hwnd = ctypes.wintypes.HWND(ref.winfo_id())
        monitor = ctypes.windll.user32.MonitorFromWindow(hwnd, 2)
        if monitor:
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(_MONITORINFO)
            if ctypes.windll.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                return info.rcWork
    except (OSError, ValueError, tk.TclError):
        pass
    ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(area), 0)
    return area


def size_window(win, w, h, min_w, min_h):
    if isinstance(win, tk.Toplevel):
        apply_title(win)
    area = _work_area(win)
    maxw = area.right - area.left - 24
    maxh = area.bottom - area.top - px(54)
    width, height = min(px(w), maxw), min(px(h), maxh)
    win.geometry(
        f"{width}x{height}+{area.left + (maxw - width) // 2 + 12}+{area.top + (maxh - height) // 2 + 6}"
    )
    win.minsize(min(px(min_w), width), min(px(min_h), height))


def destination(parent, folder, stem):
    def next_name(directory, base):
        candidate = base + ".pdf"
        i = 2
        while (directory / candidate).exists():
            candidate = f"{base} ({i}).pdf"
            i += 1
        return candidate

    directory = Path(folder)
    name = next_name(directory, stem)
    while True:
        chosen = filedialog.asksaveasfilename(
            parent=parent,
            title="Save a new PDF",
            initialdir=str(directory),
            initialfile=name,
            defaultextension=".pdf",
            filetypes=[("PDF file", "*.pdf")],
            confirmoverwrite=False,
        )
        if not chosen:
            return None
        path = Path(chosen)
        if path.suffix.lower() != ".pdf":
            path = path.with_name(path.name + ".pdf")
        if not path.exists():
            return str(path)
        messagebox.showwarning(
            "Choose a new name",
            "That file already exists. Please choose a new name to keep both copies.",
            parent=parent,
        )
        directory = path.parent
        name = next_name(directory, path.stem)


def open_saved(parent, path):
    try:
        if Path(path).suffix.lower() != ".pdf" or not Path(path).is_file():
            raise FileNotFoundError("The saved PDF may have been moved or renamed.")
        os.startfile(path)
    except OSError as error:
        messagebox.showerror("Could not open PDF", str(error), parent=parent)
