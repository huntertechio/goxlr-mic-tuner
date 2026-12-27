"""The two tests as tabs, each with its own start button; Podcast voice also has styles and playback."""
import tkinter as tk

import sounddevice as sd

import audio
import podcast
import theme
from ui import Button, Card

ABOUT = {
    "block": "Finds the loudest speaker volume your gate can block without cutting your quiet words, then sets "
             "both. You talk for about 20 seconds in total and stay silent in between. It can get loud.",
    "podcast": "Tunes EQ, compressor, de-esser and mic gain to your voice. You read a short text three times. "
               "Speakers stay silent. Run this one first."}


class TestTabs(tk.Frame):
    def __init__(self, parent, app, scale):
        super().__init__(parent, bg=theme.BG)
        self.app, self.takes, self.style = app, None, "Natural"
        bar = self.bar = tk.Frame(self, bg=theme.BG)
        bar.pack(fill="x", pady=(0, 6))
        self.tabs = {key: Button(bar, scale, text, lambda k=key: self.show(k)) for key, text in
                     (("podcast", "Podcast voice"), ("block", "Block my speakers"))}
        for tab in self.tabs.values():
            tab.pack(side="left", padx=(0, 6))
        self.card = Card(self, scale, "TEST")
        self.card.pack(fill="x")
        self.about = tk.Label(self.card.body, bg=theme.CARD, fg=theme.MUTED, font=theme.FONT, anchor="w",
                              justify="left", wraplength=int(840 * scale))
        self.about.pack(fill="x", pady=(0, 6))

        def button(parent, text, command, kind="secondary"):
            made = Button(parent, scale, text, command, kind, theme.CARD)
            made.pack(side="left", padx=(0, 8))
            return made

        self.pages = {key: tk.Frame(self.card.body, bg=theme.CARD) for key in self.tabs}
        start_block = button(self.pages["block"], "Start speaker test", app.start_block, "primary")
        start_voice = button(self.pages["podcast"], "Start voice test", app.start_podcast, "primary")
        self.styles = {name: button(self.pages["podcast"], name, lambda n=name: self.pick(n))
                       for name in podcast.STYLES}
        self.play_buttons = [button(self.pages["podcast"], "Play before", lambda: self.play("before")),
                             button(self.pages["podcast"], "Play after", lambda: self.play("after")),
                             button(self.pages["podcast"], "Stop", sd.stop, "ghost")]
        self.buttons = [start_block, start_voice, *self.styles.values()]
        self.note = tk.Label(self.card.body, bg=theme.CARD, fg=theme.MUTED, font=theme.SMALL, anchor="w")
        self.note.pack(side="bottom", fill="x", pady=(4, 0))
        self.mark()
        self.enable(True)
        self.show("podcast")

    def show(self, key):
        for name, tab in self.tabs.items():
            tab.kind = "primary" if name == key else "secondary"
            tab.config()
            self.pages[name].pack_forget()
        self.pages[key].pack(fill="x")
        self.about.config(text=ABOUT[key])
        self.note.config(text="" if key == "block" else self.describe())

    def describe(self):
        if not self.takes:
            return "Pick a style, then start. Before and after can be played once the test has run."
        if self.style == self.takes["tested"]:
            return "Before and after are real recordings, matched in loudness."
        return f"After is a software preview for {self.style}; the test recorded {self.takes['tested']}."

    def mark(self):
        for name, choice in self.styles.items():
            choice.text = f"\u2713 {name}" if name == self.style else name
            choice.config(text=choice.text)

    def enable(self, on):
        for b in self.buttons:
            b.config(state="normal" if on else "disabled")
        for b in self.play_buttons:
            b.config(state="normal" if on and self.takes else "disabled")

    def pick(self, style):
        """Before a run this sets the goal; afterwards it switches NoBleed to that style's settings."""
        self.style = style
        self.mark()
        self.note.config(text=self.describe())
        if self.takes:
            self.app.use_style(self.takes, style)

    def set_takes(self, takes):
        self.takes = takes
        self.note.config(text=self.describe())

    def play(self, which):
        takes = self.takes
        if which == "after" and self.style != takes["tested"]:
            x = podcast.render(takes["flat"], takes["settings"][self.style], takes["gain_change"])
        else:
            x = takes[which]
        self.app.meter.stop_noise()
        try:
            sd.play(podcast.matched(x)[:, None].repeat(2, axis=1), audio.FS,
                    device=self.app.outs[self.app.out.get()])
        except sd.PortAudioError as error:
            self.app.log(f"Could not play the recording: {error}")
