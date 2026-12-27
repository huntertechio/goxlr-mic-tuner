"""GoXLR Mic Tuner GUI."""
import ctypes
import queue
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
from pathlib import Path
from tkinter import scrolledtext, ttk

import sounddevice as sd

import audio
import goxlr
import podcast
import speakers
import theme
from ui import Button, Card, results_window
from health import HealthStrip
from live import WIDTH, LivePanel
from meter import Meter
from tabs import TestTabs

UTILITY_URL = "https://github.com/GoXLR-on-Linux/goxlr-utility"

if getattr(sys, "frozen", False):
    exe_dir = Path(sys.executable).parent
    ROOT = exe_dir.parent if exe_dir.name == "dist" else exe_dir
else:
    ROOT = Path(__file__).parent.parent


def backup_original():
    """Keep a copy of whatever mic profile was loaded the first time the app ran."""
    target = ROOT / "backup" / "Original.goxlrMicProfile"
    if not target.exists():
        target.parent.mkdir(exist_ok=True)
        target.write_text(goxlr.read_profile(goxlr.current_profile()), encoding="utf-8")


class App:
    def __init__(self, root):
        self.root, self.events, self.busy = root, queue.Queue(), False
        root.title("GoXLR Mic Tuner - Powered by Huntertech")
        self.tick = 0
        theme.apply(root)
        scale = self.scale = root.winfo_fpixels("1i") / 96
        root.iconbitmap(default=theme.ICON)
        main = self.main = tk.Frame(root, bg=theme.BG)         # everything below the header
        health = HealthStrip(root, scale, self.recovered, main)      # header and warning banner
        health.pack(fill="x")
        main.pack(side="left", fill="both", expand=True)
        self.live_panel = LivePanel(root, scale, self.hide_live)      # beside it during a tune
        self.tabs = TestTabs(main, self, scale)
        self.tabs.pack(fill="x", padx=theme.PAD, pady=(4, 8))
        actions = tk.Frame(self.tabs.bar, bg=theme.BG)         # profile buttons, noise and talking toggle
        actions.pack(side="right")
        card = Card(main, scale, "AUDIO DEVICES")              # one row, directly above the bleed bar
        card.pack(fill="x", padx=theme.PAD)
        devices = tk.Frame(card.body, bg=theme.CARD)
        devices.pack(fill="x")
        ins, outs = audio.devices("in"), audio.devices("out")
        self.ins, self.outs = ins, outs
        self.mic = self._combo(devices, "Record from", ins, "Broadcast Stream Mix")
        self.out = self._combo(devices, "Play test audio to", outs, "Game")
        self.meter = Meter(main, self, ROOT, scale, actions)
        self.meter.pack(fill="x")
        health.panel.pack(fill="x", padx=theme.PAD, pady=(8, 0))      # below Suggestions
        self.buttons = [Button(self.meter.actions, scale, text, command, kind) for text, command, kind in [
            ("Load NoBleed", lambda: self.load("NoBleed"), "secondary"),
            ("Restore original", self.restore, "secondary")]]
        for b in self.buttons:
            b.pack(side="left", padx=(0, 8))
        for box in (self.mic, self.out):
            box.bind("<<ComboboxSelected>>", lambda _: self.meter.start())
        link = tk.Label(main, text="Requires GoXLR Utility", fg=theme.ACCENT, bg=theme.BG, cursor="hand2",
                        font=("Segoe UI", 9, "underline"))
        link.pack(side="bottom", pady=(0, 6))
        link.bind("<Button-1>", lambda _: webbrowser.open(UTILITY_URL))
        footer = tk.Frame(main, bg=theme.BG)
        footer.pack(fill="x", padx=theme.PAD, pady=(4, 6))
        self.log_button = Button(footer, scale, "Show Logs", self.toggle_logs, "ghost")
        self.log_button.pack(side="left")
        self.text = scrolledtext.ScrolledText(main, wrap="word", font=("Cascadia Mono", 9), height=10,
                                              bg=theme.CARD, fg=theme.MUTED, relief="flat", padx=10, pady=8)
        self.log("Needs GoXLR Utility running (not the official GoXLR App).\n"
                 "Two tests: Podcast voice first, then Block my speakers. The program's voice tells you when to talk.")
        self.recovered()
        root.after(100, self.pump)

    def _combo(self, parent, label, choices, prefer):
        ttk.Label(parent, text=label, style="Card.TLabel").pack(side="left", padx=(0, 6))
        box = ttk.Combobox(parent, values=list(choices), width=30, state="readonly")
        box.set(next((c for c in choices if c.startswith(prefer)), next(iter(choices), "")))
        box.pack(side="left", fill="x", expand=True, padx=(0, 10))
        return box

    def toggle_logs(self, show=None):
        visible = bool(self.text.frame.winfo_manager())   # ScrolledText packs its wrapper frame
        if show is None:
            show = not visible
        if show and not visible:
            self.text.pack(fill="both", expand=True, padx=8, pady=(0, 4), after=self.log_button.master)
        elif not show and visible:
            self.text.pack_forget()
        self.log_button.config(text="Hide Logs" if show else "Show Logs")

    def recovered(self):
        """(Re)read everything that needs the GoXLR; the health strip calls this when it comes back."""
        try:
            backup_original()
        except (RuntimeError, OSError) as error:
            self.log(str(error))
            return
        self.meter.reload()
        self.ins.update(audio.devices("in"))
        self.outs.update(audio.devices("out"))
        if self.mic.get() in self.ins:
            self.meter.start()

    def show_live(self):
        self.live_panel.reset()
        self.root.minsize(int((920 + WIDTH + theme.PAD) * self.scale), 0)
        self.live_panel.pack(side="right", fill="y", padx=(0, theme.PAD), before=self.main)
        self.root.geometry("")

    def hide_live(self):
        self.live_panel.pack_forget()
        self.meter.show_baseline({})
        self.root.minsize(int(920 * self.scale), 0)
        self.root.geometry("")

    def on_live(self, kind, data):
        if kind == "stage":
            self.live_panel.set_stage(data)
        elif kind == "headline":
            self.live_panel.set_headline(data)
        elif kind == "passage":
            self.live_panel.set_passage(data)
        elif kind == "change":
            self.live_panel.add(data["good"], data["text"], data["score"])
            if data["values"]:
                self.meter.show_change(data["values"], data["changed"], data["good"])
        else:
            self.live_panel.compare(data)
            self.meter.show_baseline(data["start"])
            self.meter.show_values(data["now"])

    # thread-safe UI used by the tests
    def log(self, message):
        self.events.put(("log", message))

    def live(self, kind, data):
        self.events.put(("live", (kind, data)))

    def takes(self, takes):
        self.events.put(("takes", takes))

    def show_report(self, summary):
        self.events.put(("report", summary))

    def pump(self):
        while not self.events.empty():
            kind, data = self.events.get()
            if kind == "log":
                self.text.insert("end", data + "\n")
                self.text.see("end")
                with open(ROOT / "tuner.log", "a", encoding="utf-8") as f:
                    f.write(data + "\n")
            elif kind == "report":
                window = results_window(self.root, self.scale, data)
                window.after(30000, window.destroy)      # nothing to click: it closes by itself
            elif kind == "takes":
                self.tabs.set_takes(data)
            elif kind == "live":
                self.on_live(*data)
            elif kind == "error":
                self.toggle_logs(True)
            elif kind == "reload":
                self.meter.reload()
            elif kind == "noise":
                self.meter.toggle_noise()
            else:
                self.busy = False
                self.meter.lock(False)
                self.meter.reload()
                self.tabs.enable(True)
                for b in self.buttons:
                    b.config(state="normal")
        self.tick += 1
        self.meter.refresh(self.tick)
        self.root.after(50, self.pump)

    def work(self, job):
        if self.busy:
            return
        self.busy = True
        self.tabs.enable(False)
        for b in self.buttons:
            b.config(state="disabled")

        def run():
            try:
                job()
            except Exception:
                self.log(traceback.format_exc())
                self.events.put(("error", None))
            self.events.put(("done", None))

        threading.Thread(target=run, daemon=True).start()

    def begin(self, make):
        """Start one of the tests; `make` builds it on the worker thread."""
        if self.busy:
            return
        self.meter.stop_noise()
        sd.stop()
        self.meter.lock(True)
        self.show_live()
        self.work(lambda: make().run())

    def start_block(self):
        mic, out, channel = self.ins[self.mic.get()], self.outs[self.out.get()], goxlr.channel_of(self.out.get())
        if not channel:
            self.toggle_logs(True)
            self.log("Pick a GoXLR channel under Play test audio to; other devices have no fader to set.")
            return
        self.begin(lambda: speakers.BlockSpeakers(self, mic, out, ROOT, channel))

    def start_podcast(self):
        mic, out, style = self.ins[self.mic.get()], self.outs[self.out.get()], self.tabs.style
        self.begin(lambda: podcast.PodcastVoice(self, mic, out, ROOT, style))

    def use_style(self, takes, style):
        self.work(lambda: (podcast.save_style(takes, style), self.log(f"NoBleed now uses the {style} voice")))

    def load(self, name):
        self.work(lambda: (goxlr.load_profile(name), self.log(f"Loaded {name}")))

    def restore(self):
        def job():
            original = ROOT / "backup" / "Original.goxlrMicProfile"
            goxlr.Slots().apply(goxlr.read_profile(original))
            self.log("Original settings restored.")

        self.work(job)


if __name__ == "__main__":
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    window = tk.Tk()
    scale = window.winfo_fpixels("1i") / 96
    window.tk.call("tk", "scaling", scale * 96 / 72)
    App(window)
    theme.dark_title_bar(window)
    window.minsize(int(920 * scale), 0)      # height follows the content, so logs can expand
    window.mainloop()
