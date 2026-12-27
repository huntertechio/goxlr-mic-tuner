"""Live meter: one bar, optimal zones, current settings, suggestions and looping test noise."""
import collections
import threading
import tkinter as tk
from tkinter import ttk

import numpy as np
import sounddevice as sd

import audio
import goxlr
import model
import theme
from faders import ControlRow, FaderRow
from ui import Button, Card, Toggle

LOW, HIGH = -80.0, 0.0
REJECTED = -55.0          # below this the speaker bleed is effectively gone
VOICE = (-30.0, -10.0)    # target voice zone

def _plain(unit):
    return lambda v: f"{v:+d}{unit}" if unit == "" else f"{v}{unit}"


CHAIN = [(model.GAIN, "Mic gain", 0, 72, _plain(" dB")), (model.GATE, "Gate", -59, 0, _plain(" dB")),
         (model.ATTEN, "Atten", 0, 100, _plain("%")), (model.COMP, "Comp", -40, 0, _plain(" dB")),
         (model.RATIO, "Ratio", 0, 14, lambda v: model.show(model.RATIO, v)),
         (model.MAKEUP, "Make-up", -4, 24, _plain(" dB")), (model.DEESS, "De-ess", 0, 100, str)]
EQ_ROW = [(name, model.label(name)[3:], -9, 9, _plain("")) for name in model.EQS]


def suggest(level, peak, bands, talking, noise, values, voice_zone):
    """Plain-language advice from the last few seconds of signal."""
    gate, atten = values["MIC_GATE_THRESOLD"], values["MIC_GATE_ATTEN"]
    makeup, deess = values["MIC_COMP_MAKEUPGAIN"], values["MIC_DEESS_AMOUNT"]
    tips = []
    if peak > -3:
        tips.append("Too hot, clipping risk: lower mic gain by 4-6 dB.")
    if not talking:
        if level > REJECTED:
            source = "Speaker bleed" if noise else "Room noise"
            if atten < 100:
                tips.append(f"{source} is getting through: set gate attenuation to 100%.")
            if gate < -18:
                tips.append(f"{source} is getting through: raise the gate threshold by 3 dB.")
            if makeup > 3:
                tips.append("Lower compressor make-up gain, it lifts the bleed.")
            if np.mean(bands[:2]) > max(bands[2:]) - 6:
                tips.append("Lots of low rumble: cut 31.5 and 63 Hz.")
            if gate >= -18:
                tips.append("Gate is already high: turn the speakers down or move the mic closer.")
        return tips or ["Good: the signal is rejected. Now tick 'I'm talking' and speak."]
    if level < REJECTED:
        tips.append("Your voice is being gated: lower the gate threshold by 3 dB.")
    elif level < voice_zone[0]:
        tips.append("Voice is quiet: raise mic gain by 3 dB or move closer.")
    elif level > voice_zone[1]:
        tips.append("Voice is loud: lower mic gain by 3 dB.")
    if level >= REJECTED:
        mid = np.mean(bands[4:7])
        if bands[8] - mid > -8 and deess < 70:
            tips.append("Sharp 'S' sounds: increase the de-esser by 10.")
        if bands[6] - bands[4] < -18:
            tips.append("Voice sounds dull: boost the 2-4 kHz EQ by 2 dB.")
        if np.mean(bands[2:4]) - mid > 12:
            tips.append("Voice sounds boomy: cut 125-250 Hz by 2 dB.")
    return tips or ["Good: your voice is in the optimal zone."]


class Meter(ttk.Frame):
    def __init__(self, parent, app, root_dir, scale, actions):
        super().__init__(parent, padding=(theme.PAD, 4))
        self.app, self.root_dir, self.scale = app, root_dir, scale
        self.stream = self.noise = None
        self.blocks = collections.deque(maxlen=150)   # 3 s of 20 ms blocks
        self.position = 0
        self.stim = None
        self.zone = VOICE
        self.level, self.peak = LOW, LOW

        level = Card(self, scale, "SPEAKER BLEED  /  VOICE LEVEL", "dBFS, live")
        level.pack(fill="x")
        self.canvas = tk.Canvas(level.body, height=int(96 * scale), width=1, bg=theme.CARD, highlightthickness=0)
        self.canvas.pack(fill="x")
        mixer = Card(self, scale, "MIXER", "read-only  -  amber while moving")
        mixer.pack(fill="x", pady=(8, 0))
        FaderRow(mixer.body, scale).pack(fill="x")

        self.actions = actions          # row above the device card; the app adds the tune buttons
        self.talking = tk.BooleanVar()
        self.talk_toggle = Toggle(self.actions, scale, "I'm talking", self.talking, self.blocks.clear)
        self.talk_toggle.pack(side="right")
        self.noise_button = Button(self.actions, scale, "Play test noise", self.toggle_noise)
        self.noise_button.pack(side="right", padx=(0, 14))

        chain = Card(self, scale, "MIC CHAIN", "drag to change  -  amber while moving")
        chain.pack(fill="x", pady=(8, 0))
        self.rows = [ControlRow(chain.body, scale, items, self.change) for items in (CHAIN, EQ_ROW)]
        for row in self.rows:
            row.pack(fill="x")
        Button(chain.body, scale, "Reload values", self.reload, "ghost", theme.CARD).pack(anchor="w")

        advice = Card(self, scale, "SUGGESTIONS")
        advice.pack(fill="x", pady=(8, 0))
        self.tips = tk.Label(advice.body, justify="left", anchor="nw", height=3, font=theme.FONT, bg=theme.CARD,
                             fg=theme.MUTED, text="Listening...")
        self.tips.pack(fill="x")
        self.values = {}
        self.reload()

    # ---- settings ------------------------------------------------------------
    def reload(self):
        try:
            self.values = goxlr.settings()
        except RuntimeError as error:
            self.app.log(str(error))
            return
        self.show_values({**self.values, model.RATIO: goxlr.RATIOS.index(self.values["RATIO"])})

    def show_values(self, values):
        for row in self.rows:
            row.set(values)

    def show_change(self, values, changed, good):
        self.show_values(values)
        for row in self.rows:
            row.flash(changed, good)

    def show_baseline(self, start):
        for row in self.rows:
            row.baseline = dict(start)

    def lock(self, locked):
        """No dragging and no test noise while a tune is driving the device."""
        for row in self.rows:
            row.enabled = not locked
        self.noise_button.config(state="disabled" if locked else "normal")

    def change(self, key, value):
        """A fader was released: send that one setting to the device."""
        def send():
            try:
                goxlr.set_param(key, value)
                self.app.log(f"Set {model.label(key)} to {model.show(key, value)}")
            except RuntimeError as error:
                self.app.log(str(error))
            self.app.events.put(("reload", None))

        threading.Thread(target=send, daemon=True).start()

    # ---- audio ---------------------------------------------------------------
    def start(self):
        self.stop()

        def capture(data, frames, time_info, status):
            self.blocks.append(data.mean(axis=1).copy())

        self.stream = sd.InputStream(device=self.app.ins[self.app.mic.get()], samplerate=audio.FS,
                                     channels=2, blocksize=960, dtype="float32", callback=capture)
        self.stream.start()

    def stop(self):
        self.stop_noise()
        if self.stream:
            self.stream.close()
            self.stream = None

    def toggle_noise(self):
        if self.noise:
            self.stop_noise()
            return
        if self.stim is None:
            self.noise_button.config(text="Preparing...", state="disabled")

            def prepare():
                self.stim = audio.stimulus()
                self.app.events.put(("noise", None))

            threading.Thread(target=prepare, daemon=True).start()
            return

        def play(out, frames, time_info, status):
            index = (self.position + np.arange(frames)) % len(self.stim)
            out[:] = self.stim[index, None]
            self.position = (self.position + frames) % len(self.stim)

        self.noise = sd.OutputStream(device=self.app.outs[self.app.out.get()], samplerate=audio.FS,
                                     channels=2, dtype="float32", callback=play)
        self.noise.start()
        self.talk_toggle.set(True)          # follows the test noise; also clears the old blocks
        self.noise_button.config(text="Stop test noise", state="normal")

    def stop_noise(self):
        if self.noise:
            self.noise.close()
            self.noise = None
            self.talk_toggle.set(False)
        self.noise_button.config(text="Play test noise", state="normal")

    # ---- drawing -------------------------------------------------------------
    def refresh(self, tick):
        if not self.stream or len(self.blocks) < 10:
            return
        x = np.concatenate(list(self.blocks))
        recent = x[-audio.FS // 4:]
        now = audio.db(np.mean(recent ** 2))
        power = np.mean(x[: len(x) // 960 * 960].reshape(-1, 960) ** 2, axis=1)
        talking = self.talking.get()
        # while talking judge the louder (speech) blocks, otherwise the typical leak peaks
        judged = audio.db(np.percentile(power, 90 if talking else 95))
        low, high = self.zone
        good = judged < REJECTED if not talking else low <= judged <= high

        self._draw_bar(now, talking)

        if tick % 10 == 0 and len(x) > audio.FS and self.values:
            bands = audio.band_levels(x, judged - 20)
            tips = suggest(judged, 20 * np.log10(np.abs(x).max() + 1e-12), bands, talking,
                           bool(self.noise), self.values, self.zone)
            self.tips.config(text="\n".join(f"\u203a  {t}" for t in tips[:3]), fg=theme.GOOD if good else theme.BAD)

    def _draw_bar(self, now, talking):
        c, s, width = self.canvas, self.scale, self.canvas.winfo_width()
        low, high = self.zone
        pos = lambda v: (min(max(v, LOW), HIGH) - LOW) / (HIGH - LOW) * (width - 4) + 2
        self.level += (now - self.level) * (0.7 if now > self.level else 0.25)   # fast attack, slow release
        self.peak = max(self.level, self.peak - 0.6)
        top, bottom = 24 * s, 60 * s
        in_zone = low <= self.level <= high if talking else self.level < REJECTED
        bright, dim = (theme.GOOD, theme.GOOD_DIM) if in_zone else (theme.BAD, theme.BAD_DIM)
        c.delete("all")
        theme.round_rect(c, 0, top, width, bottom, 9 * s, fill=theme.BG, outline=theme.BORDER)
        for start, end, text, colour in [(LOW, REJECTED, "BLEED REJECTED", theme.ACCENT),
                                         (low, high, "VOICE OPTIMAL", theme.GOOD)]:
            c.create_rectangle(pos(start), top + 2, pos(end), bottom - 2,
                               fill=theme.blend(theme.BG, colour, 0.16), width=0)
            c.create_line(pos(start) + 2, 19 * s, pos(end) - 2, 19 * s, fill=colour, width=2 * s, capstyle="round")
            c.create_text((pos(start) + pos(end)) / 2, 8 * s, text=text, fill=colour, font=theme.SMALL_BOLD)
        # gradient in thin segments, with a lighter top edge for depth
        end, x, step = pos(self.level), 4.0, max(int(5 * s), 3)
        while x < end - 2:
            colour = theme.blend(dim, bright, x / end)
            right = min(x + step - 2, end)
            c.create_rectangle(x, top + 7 * s, right, bottom - 7 * s, fill=colour, width=0)
            c.create_rectangle(x, top + 7 * s, right, top + 12 * s, fill=theme.blend(colour, "#ffffff", 0.22), width=0)
            x += step
        c.create_line(pos(self.peak), top + 4 * s, pos(self.peak), bottom - 4 * s, fill=theme.TEXT, width=2 * s)
        for value in range(int(LOW), int(HIGH) + 1, 10):
            anchor = "w" if value == LOW else "e" if value == HIGH else "center"
            c.create_line(pos(value), bottom + 3 * s, pos(value), bottom + 6 * s, fill=theme.BORDER)
            c.create_text(pos(value), 71 * s, text=str(value), anchor=anchor, fill=theme.MUTED, font=theme.SMALL)
        c.create_text(width, 87 * s, anchor="e", text=f"{self.level:.0f} dBFS", fill=bright, font=theme.TITLE)
        c.create_text(0, 87 * s, anchor="w", fill=theme.MUTED, font=theme.SMALL,
                      text="Judging your voice" if talking else "Judging bleed and room noise")
