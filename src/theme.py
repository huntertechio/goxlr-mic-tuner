"""One dark palette, type scale and ttk style shared by every widget."""
import ctypes
import sys
from pathlib import Path
from tkinter import ttk

ICON = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent)) / "assets" / "icon.ico"

BG = "#0b0e13"
CARD = "#151a23"
FIELD = "#212836"
BORDER = "#2d3647"
TEXT = "#e8ecf2"
MUTED = "#8b95a7"
ACCENT = "#35d0d6"
ACCENT_HOVER = "#5fe0e5"
GOOD = "#34d399"
GOOD_DIM = "#14523f"
BAD = "#f87171"
BAD_DIM = "#6b2a2f"
AMBER = "#fbbf24"

FONT = ("Segoe UI Variable Text", 10)
SMALL = ("Segoe UI Variable Small", 8)
SMALL_BOLD = ("Segoe UI Variable Small Semibold", 9)
BOLD = ("Segoe UI Variable Text Semibold", 10)
HEADING = ("Segoe UI Variable Display Semibold", 10)
TITLE = ("Segoe UI Variable Display Semibold", 15)
HERO = ("Segoe UI Variable Display Semibold", 21)
PAD = 18


def blend(a, b, t):
    """Colour between a and b, t from 0 to 1."""
    ca, cb = (int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def round_rect(canvas, x1, y1, x2, y2, r, **options):
    r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
    points = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
              x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(points, smooth=True, **options)


def dark_title_bar(window):
    window.update_idletasks()
    hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
    on = ctypes.c_int(1)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on))


def apply(root):
    root.configure(bg=BG)
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", BG)
    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, font=FONT, bordercolor=BORDER,
                lightcolor=BORDER, darkcolor=BORDER, focuscolor=ACCENT, troughcolor=CARD)
    s.configure("Muted.TLabel", foreground=MUTED, font=SMALL)
    s.configure("Card.TLabel", background=CARD, foreground=MUTED, font=SMALL)
    s.configure("TButton", background=FIELD, padding=(14, 6), borderwidth=0, relief="flat")
    s.map("TButton", background=[("disabled", CARD), ("active", BORDER)], foreground=[("disabled", MUTED)])
    s.configure("Accent.TButton", background=ACCENT, foreground=BG, font=BOLD)
    s.map("Accent.TButton", background=[("disabled", CARD), ("active", ACCENT_HOVER)],
          foreground=[("disabled", MUTED)])
    for name in ("TEntry", "TCombobox"):
        s.configure(name, fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT, padding=5,
                    arrowcolor=TEXT, background=FIELD)
        s.map(name, fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
              bordercolor=[("focus", ACCENT)], selectbackground=[("readonly", FIELD)],
              selectforeground=[("readonly", TEXT)])
    s.configure("TCheckbutton", indicatorbackground=FIELD, indicatorforeground=BG, padding=4,
                indicatorsize=16, indicatormargin=(0, 0, 8, 0))
    s.map("TCheckbutton", background=[("active", BG)], indicatorbackground=[("selected", ACCENT)])
    s.configure("Vertical.TScrollbar", background=FIELD, arrowcolor=MUTED, troughcolor=CARD)
