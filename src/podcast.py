"""Test 2, Podcast voice: EQ, compressor, de-esser and mic gain searched against a recording of you.

You read the same text three times: with your current settings, with processing off, and with the winner.
The search runs in software on the second take; the third take shows what the GoXLR really does with it.
The gate stays open throughout: it belongs to the speaker test and would only chop the recordings.
"""
import numpy as np
from scipy.signal import freqz, lfilter

import audio
import goxlr
import model
import probe
from model import ATTEN, COMP, DEESS, EQS, GAIN, GATE, MAKEUP, RATIO
from session import Session, active_frames, save_profile

PASSAGE = ("Welcome back to the show. Tonight we are looking at six surprising stories, from a quiet fishing "
           "village to the biggest match of the season. Stay with me, because the last one changes everything.")
TAKE = 15.0
PEAK_TARGET = -12.0             # loudest speech with processing off
LOUDNESS = -18.0                # speech level after processing
# Average speech by octave band (31.5 Hz to 16 kHz), and how each style departs from it. The styles are taste.
SPEECH = np.array([30, 42, 61, 64.5, 66, 59.5, 55, 51.5, 49, 42.0])
STYLES = {"Natural": np.array([0, 0, 1, -1, -1, 0, 2, 3, 2, 1.0]),
          "Warm": np.array([0, 0, 3, 1, -1, 0, 1, 1.5, 1, 0.0]),
          "Clear": np.array([0, 0, 0, -2, -1, 1, 3, 5, 3, 2.0])}
WEIGHT = np.array([0, 0, .6, 1, 1, 1, 1, 1, .7, 0])
COLUMNS = [COMP, RATIO, MAKEUP, DEESS, *EQS]
DEESS_EFFECT = np.array([0] * 7 + [-6, -6, -3]) / 100         # dB per point; an estimate


def _peaking(freq, gain):
    """One octave-wide EQ band as filter coefficients."""
    a, w = 10 ** (gain / 40), 2 * np.pi * freq / audio.FS
    alpha = np.sin(w) / (2 * 1.41)
    b = np.array([1 + alpha * a, -2 * np.cos(w), 1 - alpha * a])
    c = np.array([1 + alpha / a, -2 * np.cos(w), 1 - alpha / a])
    return b / c[0], c / c[0]


def _spread():
    """dB seen in each octave band per dB of each EQ slider."""
    out = np.zeros((10, 10))
    for i, freq in enumerate(audio.BANDS):
        for j, centre in enumerate(audio.BANDS):
            points = np.linspace(centre / 2 ** 0.5, min(centre * 2 ** 0.5, 23000), 24)
            out[i, j] = np.mean(20 * np.log10(np.abs(freqz(*_peaking(freq, 6), points, fs=audio.FS)[1]))) / 6
    return out


SPREAD = _spread()


def _db(power):
    return 10 * np.log10(power + 1e-14)


def _loss(tone, levels, style):
    """How far speech is from the style: tone balance, steadiness, loudness and sharp S sounds. 0 is ideal."""
    target = SPEECH + STYLES[style]
    difference = tone - target
    difference = difference - (difference @ WEIGHT / WEIGHT.sum())[:, None]
    error = np.sqrt(difference ** 2 @ WEIGHT / WEIGHT.sum())
    spread = np.percentile(levels, 90, axis=1) - np.percentile(levels, 15, axis=1)
    loud = _db(np.mean(10 ** (levels / 10), axis=1))
    sharp = np.maximum(0, difference[:, 8] - 2)
    return error + 0.3 * np.maximum(0, spread - 10) + 0.25 * np.abs(loud - LOUDNESS) + 0.3 * sharp


def points(loss):
    return float(np.clip(100 - 8 * loss, 0, 100))


def speech_bands(x, floor):
    """Octave-band power of the frames that contain speech."""
    power = model.bands(x)
    return power[active_frames(probe.frames(x)[: len(power)], floor)]


def grade(x, floor, style):
    power = speech_bands(x, floor)
    return points(_loss(_db(power.mean(axis=0))[None, :], _db(power.sum(axis=1))[None, :], style)[0])


def predict(power, rows, style):
    """Loss for each row of settings (COLUMNS order) applied to a processing-off recording."""
    gains = 10 ** ((rows[:, 4:] @ SPREAD + rows[:, 3, None] * DEESS_EFFECT) / 10)
    level = _db(gains @ power.T)                                       # settings x frames
    ratio = np.array(goxlr.RATIOS)[rows[:, 1].astype(int)][:, None]
    reduced = np.maximum(0, level - rows[:, 0, None]) * (1 - 1 / ratio)
    after = level - reduced + rows[:, 2, None]
    tone = _db((10 ** ((rows[:, 2, None] - reduced) / 10) @ power) / power.shape[0] * gains)
    eq = rows[:, 4:]
    loss = _loss(tone, after, style)
    loss += 0.5 * np.maximum(0, reduced.mean(axis=1) - 6)              # squashed
    loss += 0.5 * np.maximum(0, np.percentile(after, 98, axis=1) + 9)  # close to clipping
    return loss + 0.02 * np.abs(eq[:, 2:]).sum(axis=1) + 0.03 * np.abs(np.diff(eq[:, 2:])).sum(axis=1)


def search(power, style, total=120_000, batch=3000):
    """Random combinations, then variations of the best. Returns ({setting: value}, predicted loss, count)."""
    rng = np.random.default_rng(3)
    power = power[rng.permutation(len(power))[:160]]
    middle = np.arange(-6, 7)
    options = [np.arange(-36, -5), np.arange(3, 11), np.arange(0, 13), np.arange(0, 71, 5),
               np.arange(-9, -2), np.arange(-9, 1), *[middle] * 7, np.arange(-3, 4)]
    best, losses = None, None
    for done in range(0, total, batch):
        rows = np.stack([rng.choice(o, batch) for o in options], axis=1).astype(float)
        if best is not None and done >= total // 5:
            rows = np.where(rng.random(rows.shape) < 0.2, rows, best[rng.integers(0, len(best), batch)])
        loss = predict(power, rows, style)
        if best is not None:
            rows, loss = np.vstack([best, rows]), np.r_[losses, loss]
        top = np.argsort(loss)[:200]
        best, losses = rows[top], loss[top]
    return {n: int(v) for n, v in zip(COLUMNS, best[0])}, float(losses[0]), total


def render(x, values, gain_change):
    """Software preview of `values` on a processing-off recording."""
    y = x * 10 ** (gain_change / 20)
    for freq, name in zip(audio.BANDS, EQS):
        y = lfilter(*_peaking(freq, values[name] + 1e-6), y)
    levels = np.repeat(probe.frames(y), 960)
    reduce = np.maximum(0, levels - values[COMP]) * (1 - 1 / goxlr.RATIOS[values[RATIO]])
    reduce = lfilter([0.0005], [1, -0.9995], reduce)                   # about 40 ms smoothing
    return (y[: len(reduce)] * 10 ** ((values[MAKEUP] - reduce) / 20)).astype("float32")


def matched(x):
    """Same speech loudness for every take, so louder does not pass for better."""
    levels = probe.frames(x)
    loud = _db(np.mean(10 ** (levels[levels > np.percentile(levels, 95) - 25] / 10)))
    return np.clip(x * 10 ** ((-20 - loud) / 20), -0.95, 0.95).astype("float32")


class PodcastVoice(Session):
    LINES = {"before": "Please read the text on screen in your normal voice.",
             "flat": "Thank you. Now read the same text again.",
             "after": "Last time. Read the same text once more.",
             "done": "Done. Thank you."}

    def __init__(self, ui, mic, speaker, root, style):
        super().__init__(ui, mic, speaker, root)
        self.style = style

    def test(self):
        self.ui.live("passage", PASSAGE)
        self.apply({**self.start, ATTEN: 0})
        before = self.hear("before", TAKE)
        self.apply(self.flat())
        flat = self.hear("flat", TAKE)

        self.stage("Searching combinations against your voice...")
        peak = float(np.percentile(probe.frames(flat), 99)) + 6         # speech peaks sit above the frame level
        gain = int(np.clip(self.start[GAIN] + np.clip(round(PEAK_TARGET - peak), -12, 12), 0, 72))
        change = gain - self.start[GAIN]
        power = speech_bands(flat, self.floor) * 10 ** (change / 10)
        settings, searched = {}, 0
        for style in STYLES:
            found, loss, count = search(power, style)
            searched += count
            # the gate moves with the mic gain, so it treats you and the speakers exactly as before
            gate = int(np.clip(self.start[GATE] + change, -59, 0))
            settings[style] = {**self.start, **found, GAIN: gain, GATE: gate}
            self.ui.log(f"  {style}: predicted {points(loss):.0f} of 100")
        final = settings[self.style]

        self.change(final, True, f"Best {self.style} settings from {searched:,} combinations")
        self.apply({**final, ATTEN: 0})
        after = self.hear("after", TAKE)
        self.say("done")
        score_before, score_after = (grade(x, self.floor, self.style) for x in (before, after))
        better = score_after > score_before
        kept = final if better else self.start

        areas = {}
        reference = predict(power, np.array([[final[n] for n in COLUMNS]], float), self.style)[0]
        for area, names in {"EQ": EQS, "Compressor": [COMP, RATIO, MAKEUP], "De-esser": [DEESS]}.items():
            row = {**final, **{n: 0 for n in names}}
            areas[area] = points(reference) - points(predict(power, np.array([[row[n] for n in COLUMNS]], float),
                                                             self.style)[0])
        self.ui.live("compare", {"start": self.start, "now": kept, "areas": areas,
                                 "headline": f"Voice score {score_before:.0f} \u2192 {score_after:.0f} of 100"})
        self.stage("Saving NoBleed..." if better else "Putting your settings back...")
        save_profile(self.xml, kept)
        self.results.update(style=self.style, start=self.start, settings=settings, saved=better, floor=self.floor,
                            score_before=score_before, score_after=score_after, searched=searched)
        self.ui.takes({"before": before, "after": after, "flat": flat, "gain_change": change, "xml": self.xml,
                       "settings": settings, "tested": self.style, "saved": better})

        changed = "; ".join(f"{model.label(n)} {model.show(n, self.start[n])} to {model.show(n, final[n])}"
                            for n in model.NAMES if final[n] != self.start[n])
        items = [{"problem": f"{self.style} voice", "fix": f"{changed}.", "status": "good" if better else "bad",
                  "result": f"Measured {score_before:.0f} before, {score_after:.0f} after, of 100."}]
        notes = ["Use Play before and Play after to compare. Recordings are gone when the app closes.",
                 "Speaker volume and gate attenuation: not changed by this test."]
        if better:
            notes.insert(1, "Levels changed, so run Block my speakers next to set the gate and volume for them.")
        return {"ok": better,
                "headline": f"{self.style} voice saved" if better else "Your old settings scored better, so they stay",
                "note": f"Searched {searched:,} combinations on your recording.", "items": items, "unchanged": notes}


def save_style(takes, style):
    """Switch NoBleed to another style found in the same run."""
    save_profile(takes["xml"], takes["settings"][style])
