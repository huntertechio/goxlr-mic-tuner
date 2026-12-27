"""Fader rows: the read-only mixer (live from the Utility API) and the draggable mic chain."""
import threading
import time
import tkinter as tk

import goxlr
import theme

# API channel name -> label; these are the GoXLR's inputs
CHANNELS = [("Mic", "Mic"), ("Chat", "Chat"), ("Music", "Music"), ("Game", "Game"), ("Console", "Console"),
            ("LineIn", "Line In"), ("System", "System"), ("Sample", "Samples")]
POLL_MS, FRAME_MS = 300, 30
FLASH_SECONDS = 1.6


def read():
    """Return ({channel: percent}, mic gain in dB)."""
    mixer = next(iter(goxlr.status()["mixers"].values()))
    volumes = mixer["levels"]["volumes"]
    mic = mixer["mic_status"]
    return {name: volumes[name] / 2.55 for name, _ in CHANNELS}, mic["mic_gains"][mic["mic_type"]]


def draw_fader(canvas, x, top, bottom, s, fraction, colour, origin=0.0):
    """One vertical fader. `fraction` and `origin` run from 0 (bottom) to 1; None draws an empty track."""
    theme.round_rect(canvas, x - 3 * s, top, x + 3 * s, bottom, 3 * s, fill=theme.FIELD, outline="")
    for tick in range(5):
        y = bottom - (bottom - top) * tick / 4
        canvas.create_line(x - 16 * s, y, x - 10 * s, y, fill=theme.BORDER)
    if fraction is None:
        return
    y, base = bottom - (bottom - top) * fraction, bottom - (bottom - top) * origin
    if abs(y - base) > s:
        theme.round_rect(canvas, x - 3 * s, min(y, base), x + 3 * s, max(y, base), 3 * s, fill=colour, outline="")
    theme.round_rect(canvas, x - 13 * s, y - 7 * s, x + 13 * s, y + 7 * s, 5 * s, fill=theme.TEXT, outline="")
    canvas.create_line(x - 8 * s, y, x + 8 * s, y, fill=colour, width=2 * s)


class FaderRow(tk.Canvas):
    def __init__(self, parent, scale):
        super().__init__(parent, height=int(138 * scale), bg=theme.CARD, width=1, highlightthickness=0)
        self.scale_factor = scale
        self.target = {}
        self.shown = {}
        self.gain = None
        self.reading = False
        self.after(0, self._poll)
        self.after(FRAME_MS, self._animate)

    def _poll(self):
        if not self.reading:
            self.reading = True
            threading.Thread(target=self._read, daemon=True).start()
        self.after(POLL_MS, self._poll)

    def _read(self):
        try:
            self.target, self.gain = read()
        except (RuntimeError, StopIteration, KeyError, ValueError):
            self.target, self.gain = {}, None      # the health strip explains why
        finally:
            self.reading = False

    def _animate(self):
        for name, value in self.target.items():
            current = self.shown.get(name, value)
            self.shown[name] = value if abs(value - current) < 0.5 else current + (value - current) * 0.3
        self._draw()
        self.after(FRAME_MS, self._animate)

    def _draw(self):
        s, width = self.scale_factor, self.winfo_width()
        step = width / len(CHANNELS)
        self.delete("all")
        for i, (name, label) in enumerate(CHANNELS):
            x = step * (i + 0.5)
            known = name in self.target
            value = self.shown.get(name, 0)
            moving = known and abs(self.target[name] - value) >= 0.5
            colour = theme.AMBER if moving else theme.ACCENT
            self.create_text(x, 15 * s, text=label, fill=theme.TEXT, font=theme.BOLD)
            if name == "Mic" and self.gain is not None:
                self.create_text(x, 30 * s, text=f"gain {self.gain} dB", fill=theme.MUTED, font=theme.SMALL)
            draw_fader(self, x, 46 * s, 106 * s, s, value / 100 if known else None, colour)
            self.create_text(x, 124 * s, text=f"{value:.0f}%" if known else "--",
                             fill=colour if known else theme.MUTED, font=theme.BOLD)


class ControlRow(tk.Canvas):
    """Draggable faders in the mixer's style.

    `items` is a list of (key, label, lowest, highest, formatter). While a tune runs each fader also marks
    where it started and flashes + (score went up) or - (score went down) when it moves.
    """

    def __init__(self, parent, scale, items, on_change):
        super().__init__(parent, height=int(126 * scale), bg=theme.CARD, width=1, highlightthickness=0,
                         cursor="hand2")
        self.s, self.items, self.on_change = scale, items, on_change
        self.target, self.shown, self.baseline, self.flashes = {}, {}, {}, {}
        self.enabled, self.dragging = True, None
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.after(FRAME_MS, self._animate)

    def set(self, values):
        self.target.update({item[0]: values[item[0]] for item in self.items if item[0] in values})

    def flash(self, keys, good):
        for key in keys:
            self.flashes[key] = (good, time.time() + FLASH_SECONDS)

    def _value_at(self, y):
        _, _, low, high, _ = self.items[self.dragging]
        fraction = min(max((96 * self.s - y) / (50 * self.s), 0), 1)
        return round(low + fraction * (high - low))

    def _press(self, event):
        if not self.enabled or not self.target:
            return
        index = int(event.x / (self.winfo_width() / len(self.items)))
        self.dragging = min(max(index, 0), len(self.items) - 1)
        self._drag(event)

    def _drag(self, event):
        if self.dragging is not None:
            key = self.items[self.dragging][0]
            self.target[key] = self.shown[key] = self._value_at(event.y)

    def _release(self, _):
        if self.dragging is not None:
            key = self.items[self.dragging][0]
            self.dragging = None
            self.on_change(key, int(self.target[key]))

    def _animate(self):
        for key, value in self.target.items():
            current = self.shown.get(key, value)
            self.shown[key] = value if abs(value - current) < 0.3 else current + (value - current) * 0.35
        self._draw()
        self.after(FRAME_MS, self._animate)

    def _draw(self):
        s, width = self.s, self.winfo_width()
        step = width / len(self.items)
        top, bottom = 46 * s, 96 * s
        self.delete("all")
        for i, (key, label, low, high, fmt) in enumerate(self.items):
            x = step * (i + 0.5)
            known = key in self.target
            value = self.shown.get(key, low)
            moving = known and (self.dragging == i or abs(self.target[key] - value) >= 0.3)
            colour = theme.AMBER if moving else theme.ACCENT
            fraction = lambda v: min(max((v - low) / (high - low), 0), 1)
            self.create_text(x, 12 * s, text=label, fill=theme.TEXT, font=theme.BOLD)
            was = self.baseline.get(key)
            changed = was is not None and known and round(value) != was
            if changed:
                self.create_text(x, 28 * s, text=f"was {fmt(was)}", fill=theme.AMBER, font=theme.SMALL)
            draw_fader(self, x, top, bottom, s, fraction(value) if known else None, colour, fraction(0))
            if was is not None:
                y = bottom - (bottom - top) * fraction(was)
                self.create_line(x + 15 * s, y, x + 22 * s, y, fill=theme.AMBER, width=2 * s)
            flash = self.flashes.get(key)
            if flash and flash[1] > time.time():
                good = flash[0]
                self.create_text(x - 22 * s, 46 * s, text="+" if good else "\u2212",
                                 fill=theme.GOOD if good else theme.BAD, font=theme.TITLE)
            self.create_text(x, 114 * s, text=fmt(round(value)) if known else "--",
                             fill=colour if known else theme.MUTED, font=theme.BOLD)
