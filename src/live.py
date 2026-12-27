"""Side panel shown during a tune: every change with its verdict, and before against now."""
import tkinter as tk

import model
import theme
from ui import Button, Card

WIDTH = 460


class LivePanel(tk.Frame):
    def __init__(self, parent, scale, on_close):
        super().__init__(parent, bg=theme.BG, width=int(WIDTH * scale))
        self.s, self.tries, self.better = scale, 0, 0

        status = Card(self, scale, "LIVE TUNE", "+ better    \u2212 worse")
        status.pack(fill="x")
        self.stage = self._label(status.body, "Starting...", theme.TEXT, theme.BOLD)
        self.count = self._label(status.body, "", theme.MUTED, theme.SMALL)
        self.passage = self._label(status.body, "", theme.ACCENT, theme.TITLE)

        compare = Card(self, scale, "BEFORE  \u2192  NOW", "changed values are highlighted")
        compare.pack(fill="x", pady=(8, 0))
        self.headline = self._label(compare.body, "Measuring...", theme.TEXT, theme.BOLD)
        tables = tk.Frame(compare.body, bg=theme.CARD)
        tables.pack(fill="x", pady=(4, 4))
        self.cells = {}
        for column, names in enumerate((model.NAMES[:7], model.NAMES[7:])):
            table = tk.Frame(tables, bg=theme.CARD)
            table.pack(side="left", anchor="n", expand=True, fill="x")
            for row, name in enumerate(names):
                tk.Label(table, text=model.label(name), bg=theme.CARD, fg=theme.MUTED, font=theme.SMALL,
                         anchor="w").grid(row=row, column=0, sticky="w")
                before = tk.Label(table, text="-", bg=theme.CARD, fg=theme.MUTED, font=theme.SMALL, width=6)
                now = tk.Label(table, text="-", bg=theme.CARD, fg=theme.TEXT, font=theme.SMALL_BOLD, width=6)
                before.grid(row=row, column=1)
                now.grid(row=row, column=2)
                self.cells[name] = (before, now)
        self._label(compare.body, "What each area adds to the voice score (estimate):", theme.MUTED, theme.SMALL)
        areas = tk.Frame(compare.body, bg=theme.CARD)
        areas.pack(fill="x")
        self.areas = {}
        for name in ("EQ", "Compressor", "De-esser"):
            self.areas[name] = tk.Label(areas, text=f"{name}\n-", bg=theme.FIELD, fg=theme.MUTED,
                                        font=theme.SMALL_BOLD, pady=3)
            self.areas[name].pack(side="left", expand=True, fill="x", padx=2)

        changes = Card(self, scale, "CHANGES", "newest first")
        changes.pack(fill="x", pady=(8, 0))
        self.feed = tk.Text(changes.body, width=10, height=14, wrap="word", font=theme.SMALL, bg=theme.CARD,
                            fg=theme.TEXT, relief="flat", highlightthickness=0, state="disabled")
        self.feed.pack(fill="x")
        self.feed.tag_configure("good", foreground=theme.GOOD)
        self.feed.tag_configure("bad", foreground=theme.BAD)
        self.close = Button(self, scale, "Close live view", on_close, "ghost")
        self.close.pack(anchor="e", pady=(4, 0))

    def _label(self, parent, text, colour, font):
        label = tk.Label(parent, text=text, bg=theme.CARD, fg=colour, font=font, anchor="w", justify="left",
                         wraplength=int((WIDTH - 40) * self.s))
        label.pack(fill="x")
        return label

    def reset(self):
        self.tries = self.better = 0
        self.stage.config(text="Starting...")
        self.count.config(text="")
        self.headline.config(text="Measuring...")
        self.passage.config(text="")
        for before, now in self.cells.values():
            before.config(text="-")
            now.config(text="-", fg=theme.TEXT, bg=theme.CARD)
        for name, chip in self.areas.items():
            chip.config(text=f"{name}\n-", fg=theme.MUTED)
        self.feed.config(state="normal")
        self.feed.delete("1.0", "end")
        self.feed.config(state="disabled")

    def set_stage(self, text):
        self.stage.config(text=text)

    def set_headline(self, text):
        self.headline.config(text=text)

    def set_passage(self, text):
        self.passage.config(text=text)

    def add(self, good, text, score):
        self.tries += 1
        self.better += good
        self.count.config(text=f"{self.tries} changes tried on the GoXLR, {self.better} passed")
        mark, tag = ("+", "good") if good else ("\u2212", "bad")
        points = "" if score is None or score < -1000 else f"  [{score:.1f}]"
        self.feed.config(state="normal")
        self.feed.insert("1.0", f"{mark}  {text}{points}\n", tag)
        self.feed.delete("60.0", "end")
        self.feed.config(state="disabled")

    def compare(self, data):
        start, now = data["start"], data["now"]
        for name, (before, after) in self.cells.items():
            changed = now[name] != start[name]
            before.config(text=model.show(name, start[name]))
            after.config(text=model.show(name, now[name]), fg=theme.BG if changed else theme.TEXT,
                         bg=theme.GOOD if changed else theme.CARD)

        self.headline.config(text=data["headline"])
        for name, gain in data["areas"].items():
            gain = max(min(gain, 99), -99)
            colour = theme.GOOD if gain >= 0.5 else theme.BAD if gain <= -0.5 else theme.MUTED
            self.areas[name].config(text=f"{name}\n{gain:+.1f}", fg=colour)
