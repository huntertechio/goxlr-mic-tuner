"""Custom widgets: layered cards, animated buttons, toggle switch, status pills and the logo."""
import math
import tkinter as tk
from tkinter import font as tkfont

import theme


class Card(tk.Canvas):
    """Rounded panel with a soft shadow and a title. Put content in `.body`."""

    def __init__(self, parent, scale, title, hint=""):
        super().__init__(parent, bg=theme.BG, highlightthickness=0, width=1, height=1)
        self.s, self.title, self.hint = scale, title, hint
        self.body = tk.Frame(self, bg=theme.CARD)
        self.item = self.create_window(16 * scale, 34 * scale, anchor="nw", window=self.body)
        self.body.bind("<Configure>", self._fit)
        self.bind("<Configure>", self._draw)
        self.after_idle(self._fit)       # an unmapped body never gets <Configure>, so size the card once

    def _fit(self, _=None):
        self.body.update_idletasks()
        self.configure(height=self.body.winfo_reqheight() + int(50 * self.s))

    def set_hint(self, text):
        self.hint = text
        self._draw()

    def _draw(self, _=None):
        s, w, h = self.s, self.winfo_width(), self.winfo_height()
        self.itemconfigure(self.item, width=max(w - 32 * s, 1))
        self.delete("bg")
        for offset, strength in ((5, 0.25), (3, 0.45)):        # two steps fake a soft shadow
            theme.round_rect(self, 1, offset * s, w - 1, h - 6 * s + offset * s, 12 * s,
                             fill=theme.blend(theme.BG, "#000000", strength), outline="", tags="bg")
        theme.round_rect(self, 1, 1, w - 2, h - 6 * s, 12 * s, fill=theme.CARD, outline=theme.BORDER, tags="bg")
        theme.round_rect(self, 16 * s, 13 * s, 19 * s, 25 * s, 1.5 * s, fill=theme.ACCENT, outline="", tags="bg")
        self.create_text(27 * s, 19 * s, text=self.title, anchor="w", fill=theme.TEXT, font=theme.HEADING, tags="bg")
        self.create_text(w - 17 * s, 19 * s, text=self.hint, anchor="e", fill=theme.MUTED, font=theme.SMALL,
                         tags="bg")


class Button(tk.Canvas):
    """Rounded button with an animated hover. `kind` is primary, secondary or ghost."""

    def __init__(self, parent, scale, text, command, kind="secondary", surface=theme.BG):
        super().__init__(parent, bg=surface, highlightthickness=0, cursor="hand2", takefocus=1)
        self.s, self.text, self.command, self.kind = scale, text, command, kind
        self.enabled, self.hover, self.pressed, self.glow, self.job = True, False, False, 0.0, None
        self.font = tkfont.Font(font=theme.BOLD)
        self._resize()
        self.bind("<Enter>", lambda _: self._hover(True))
        self.bind("<Leave>", lambda _: self._hover(False))
        self.bind("<ButtonPress-1>", lambda _: self._press(True))
        self.bind("<ButtonRelease-1>", self._release)
        for key in ("<Return>", "<space>"):
            self.bind(key, lambda _: self.enabled and self.command())
        self.bind("<FocusIn>", lambda _: self._draw())
        self.bind("<FocusOut>", lambda _: self._draw())

    def config(self, text=None, state=None):
        if text is not None:
            self.text = text
            self._resize()
        if state is not None:
            self.enabled = state != "disabled"
            self.configure(cursor="hand2" if self.enabled else "arrow")
        self._draw()

    def _resize(self):
        self.configure(width=self.font.measure(self.text) + int(36 * self.s), height=int(36 * self.s))
        self._draw()

    def _hover(self, on):
        self.hover = on
        if not on:
            self.pressed = False
        if not self.job:
            self._animate()

    def _animate(self):
        target = 1.0 if self.hover and self.enabled else 0.0
        self.glow += max(-0.2, min(0.2, target - self.glow))
        self._draw()
        self.job = self.after(16, self._animate) if abs(target - self.glow) > 0.01 else None

    def _press(self, down):
        self.pressed = down
        self._draw()

    def _release(self, event):
        fire = self.pressed and 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height()
        self._press(False)
        if fire and self.enabled:
            self.command()

    def _draw(self):
        s, w, h = self.s, int(self["width"]), int(self["height"])
        base, over, ink = {"primary": (theme.ACCENT, theme.ACCENT_HOVER, theme.BG),
                           "secondary": (theme.FIELD, theme.BORDER, theme.TEXT),
                           "ghost": (self["bg"], theme.FIELD, theme.MUTED)}[self.kind]
        fill = theme.blend(base, over, self.glow)
        if not self.enabled:
            fill, ink = theme.FIELD, theme.blend(theme.FIELD, theme.MUTED, 0.6)
        dy = 1 * s if self.pressed else 0
        self.delete("all")
        outline = theme.ACCENT if self.focus_get() is self else (theme.BORDER if self.kind == "secondary" else fill)
        theme.round_rect(self, 1, 1 + dy, w - 2, h - 3 + dy, 9 * s, fill=fill, outline=outline)
        self.create_text(w / 2, h / 2 - 1 + dy, text=self.text, fill=ink, font=theme.BOLD)


class Toggle(tk.Canvas):
    """Sliding switch bound to a BooleanVar."""

    def __init__(self, parent, scale, text, variable, command, surface=theme.BG):
        width = tkfont.Font(font=theme.FONT).measure(text) + int(56 * scale)
        super().__init__(parent, bg=surface, highlightthickness=0, cursor="hand2", takefocus=1,
                         width=width, height=int(32 * scale))
        self.s, self.text, self.var, self.command, self.knob = scale, text, variable, command, 0.0
        for event in ("<ButtonRelease-1>", "<space>"):
            self.bind(event, self._flip)
        self._draw()

    def _flip(self, _):
        self.set(not self.var.get())

    def set(self, value):
        self.var.set(value)
        self.command()
        self._animate()

    def _animate(self):
        target = 1.0 if self.var.get() else 0.0
        self.knob += max(-0.2, min(0.2, target - self.knob))
        self._draw()
        if abs(target - self.knob) > 0.01:
            self.after(16, self._animate)

    def _draw(self):
        s, k = self.s, self.knob
        self.delete("all")
        theme.round_rect(self, 2 * s, 6 * s, 40 * s, 26 * s, 10 * s,
                         fill=theme.blend(theme.FIELD, theme.ACCENT, k), outline=theme.BORDER)
        x = (12 + 18 * k) * s
        self.create_oval(x - 7 * s, 9 * s, x + 7 * s, 23 * s, fill=theme.TEXT, width=0)
        self.create_text(48 * s, 16 * s, text=self.text, anchor="w", fill=theme.TEXT, font=theme.FONT)


class Pill(tk.Canvas):
    """Status chip with a dot that breathes while healthy."""

    def __init__(self, parent, scale, surface=theme.BG):
        super().__init__(parent, bg=surface, highlightthickness=0, width=1, height=int(30 * scale))
        self.s, self.text, self.ok, self.phase = scale, "Checking...", None, 0.0
        self.font = tkfont.Font(font=theme.SMALL_BOLD)
        self._tick()

    def set(self, text, ok):
        self.text, self.ok = text, ok
        self._draw()

    def _tick(self):
        self.phase += 0.16
        self._draw()
        self.after(80, self._tick)

    def _draw(self):
        s = self.s
        width = self.font.measure(self.text) + int(36 * s)
        if int(self["width"]) != width:
            self.configure(width=width)
        colour = theme.MUTED if self.ok is None else theme.GOOD if self.ok else theme.BAD
        fill = theme.blend(theme.CARD, colour, 0.12)
        self.delete("all")
        theme.round_rect(self, 1, 2 * s, width - 2, 28 * s, 13 * s, fill=fill,
                         outline=theme.blend(theme.CARD, colour, 0.45))
        halo = 0.2 + 0.25 * (1 + math.sin(self.phase)) / 2 if self.ok else 0.3
        self.create_oval(8 * s, 9 * s, 20 * s, 21 * s, fill=theme.blend(fill, colour, halo), width=0)
        self.create_oval(11 * s, 12 * s, 17 * s, 18 * s, fill=colour, width=0)
        self.create_text(26 * s, 15 * s, text=self.text, anchor="w", fill=theme.TEXT, font=theme.SMALL_BOLD)


def results_window(parent, scale, summary):
    """Post-tune summary: problems and their fixes, then what was left alone."""
    window = tk.Toplevel(parent, bg=theme.BG)
    window.title("Tune results")
    window.transient(parent)
    width = int(680 * scale)
    wrap = width - int(72 * scale)

    def text(master, value, colour=theme.TEXT, font=theme.FONT, bg=theme.CARD, **pack):
        tk.Label(master, text=value, fg=colour, bg=bg, font=font, wraplength=wrap, justify="left",
                 anchor="w").pack(fill="x", **pack)

    top = tk.Frame(window, bg=theme.BG)
    top.pack(fill="x", padx=theme.PAD, pady=(12, 8))
    text(top, summary["headline"], theme.GOOD if summary["ok"] else theme.AMBER, theme.TITLE, theme.BG)
    text(top, summary["note"], theme.MUTED, bg=theme.BG)

    found = Card(window, scale, "PROBLEMS FOUND AND WHAT CHANGED")
    found.configure(width=width)
    found.pack(fill="x", padx=theme.PAD)
    colours = {"good": theme.GOOD, "bad": theme.BAD, "unverified": theme.MUTED}
    for i, item in enumerate(summary["items"]):
        text(found.body, item["problem"], font=theme.BOLD, pady=(10 if i else 0, 0))
        text(found.body, item["fix"])
        text(found.body, item["result"], colours[item["status"]])

    left = Card(window, scale, "LEFT ALONE, AND WHY")
    left.configure(width=width)
    left.pack(fill="x", padx=theme.PAD, pady=(8, 0))
    for line in summary["unchanged"]:
        text(left.body, f"\u203a  {line}", theme.MUTED)

    Button(window, scale, "Close", window.destroy, "primary").pack(anchor="e", padx=theme.PAD, pady=10)
    window.bind("<Escape>", lambda _: window.destroy())
    theme.dark_title_bar(window)
    window.lift()
    window.focus_set()
    return window


def _mark(c, x, y, s):
    """The app icon (a microphone on an accent tile), 40 units square at scale s."""
    theme.round_rect(c, x + 1, y + 1, x + 39 * s, y + 39 * s, 11 * s, fill=theme.ACCENT, outline="")
    theme.round_rect(c, x + 15 * s, y + 8 * s, x + 25 * s, y + 24 * s, 5 * s, fill=theme.BG, outline="")
    c.create_arc(x + 11 * s, y + 11 * s, x + 29 * s, y + 29 * s, start=180, extent=180, style="arc",
                 outline=theme.BG, width=2 * s)
    c.create_line(x + 20 * s, y + 29 * s, x + 20 * s, y + 33 * s, fill=theme.BG, width=2 * s)
    c.create_line(x + 15 * s, y + 33 * s, x + 25 * s, y + 33 * s, fill=theme.BG, width=2 * s)


def logo(parent, scale):
    c = tk.Canvas(parent, width=int(40 * scale), height=int(40 * scale), bg=theme.BG, highlightthickness=0)
    _mark(c, 0, 0, scale)
    return c


def badge(parent, scale, text="Powered by Huntertech"):
    """Quiet maker's chip carrying the Huntertech logo."""
    s = scale
    width = tkfont.Font(font=theme.SMALL).measure(text) + int(36 * s)
    c = tk.Canvas(parent, width=width, height=int(22 * s), bg=theme.BG, highlightthickness=0)
    theme.round_rect(c, 1, 1, width - 2, 21 * s, 10 * s, fill=theme.CARD, outline=theme.BORDER)
    size = 32 if s >= 1.75 else 24 if s >= 1.25 else 16        # pre-scaled, Tk resizes poorly
    c.icon = tk.PhotoImage(file=theme.ICON.with_name(f"huntertech-{size}.png"))   # keep a reference
    c.create_image(14 * s, 11 * s, image=c.icon)
    c.create_text(26 * s, 11 * s, text=text, anchor="w", fill=theme.MUTED, font=theme.SMALL)
    return c
