"""Status strip: is the GoXLR Utility running, its API answering and the device connected."""
import subprocess
import threading
import tkinter as tk

import goxlr
import theme
from ui import Button, Card, Pill, badge, logo

PROCESS = "goxlr-daemon.exe"
INTERVAL_MS = 4000


def check():
    """Return (process running, API reachable, device connected)."""
    listing = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {PROCESS}", "/NH"], capture_output=True,
                             text=True, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    running = PROCESS in listing.lower()
    try:
        status = goxlr.status()
    except (RuntimeError, ValueError, KeyError):
        return running, False, False
    return running, True, bool(status["mixers"])


class HealthStrip(tk.Frame):
    def __init__(self, parent, scale, on_recovered, panel_parent):
        super().__init__(parent, bg=theme.BG, padx=theme.PAD, pady=14)
        self.on_recovered = on_recovered
        self.result = None
        self.checking = False
        self.healthy = None
        hero = tk.Frame(self, bg=theme.BG)
        hero.pack(fill="x", pady=(6, 18))
        badge(hero, scale).pack(side="right", anchor="n")                       # top-right corner
        logo(hero, scale * 1.4).pack(side="left", anchor="n", padx=(0, 16))
        titles = tk.Frame(hero, bg=theme.BG)
        titles.pack(side="left", anchor="n")
        tk.Label(titles, text="GoXLR Mic Tuner", bg=theme.BG, fg=theme.TEXT, font=theme.HERO).pack(anchor="w")
        tk.Label(titles, text="Keep your mic open, keep your speakers out.", bg=theme.BG, fg=theme.TEXT,
                 font=theme.FONT).pack(anchor="w", pady=(2, 4))
        tk.Label(titles, text="Measures speaker bleed against your voice, then tunes gate, EQ, compressor and gain.",
                 bg=theme.BG, fg=theme.MUTED, font=theme.FONT).pack(anchor="w")

        self.panel = Card(panel_parent, scale, "SYSTEM HEALTH", "checked every few seconds")   # the app places it
        row = tk.Frame(self.panel.body, bg=theme.CARD)
        row.pack(fill="x", pady=6)
        self.lights = [Pill(row, scale, theme.CARD) for _ in range(3)]
        for light in self.lights:
            light.pack(side="left", padx=(0, 14))
        Button(row, scale, "Check now", self.refresh, "secondary", theme.CARD).pack(side="right")
        self.warning = tk.Label(self, fg=theme.TEXT, bg=theme.BAD_DIM, font=theme.BOLD, pady=8)
        self.refresh()
        self.after(200, self._poll)
        self.after(INTERVAL_MS, self._tick)

    def refresh(self):
        """Run the checks off the UI thread."""
        if self.checking:
            return
        self.checking = True

        def work():
            try:
                self.result = check()
            finally:
                self.checking = False

        threading.Thread(target=work, daemon=True).start()

    def _tick(self):
        self.refresh()
        self.after(INTERVAL_MS, self._tick)

    def _poll(self):
        if self.result:
            self._show(*self.result)
            self.result = None
        self.after(200, self._poll)

    def _show(self, running, api, device):
        states = [(running, "Utility running", "Utility stopped"), (api, "API :14564", "API unreachable"),
                  (device, "Device connected", "No device")]
        for light, (ok, good, bad) in zip(self.lights, states):
            light.set(good if ok else bad, ok)
        if not api:
            message = ("GoXLR Utility is not answering. Restart it." if running else
                       "GoXLR Utility is DOWN. Start 'GoXLR Utility' from the Start menu.")
        elif not device:
            message = "No GoXLR detected. Check the USB cable, and quit the official GoXLR App."
        else:
            message = ""
        if message:
            self.warning.config(text=message)
            self.warning.pack(fill="x", pady=(4, 0))
        else:
            self.warning.pack_forget()
        healthy = api and device
        if healthy and self.healthy is False:
            self.on_recovered()
        self.healthy = healthy
