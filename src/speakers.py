"""Test 1, Block my speakers: the loudest speaker volume the gate can block without cutting quiet words.

Your voice comes first and sets the highest usable gate. Then the test signal plays while the fader is
searched. Changes the gate and the fader of the chosen output, nothing else.
"""
import time

import numpy as np

import goxlr
import probe
from model import ATTEN, GATE
from session import Session, active_frames, save_profile

GATE_FLOOR, GATE_TOP = -59, -10
MARGIN = 2                      # dB of gate kept in reserve when judging whether a volume is blocked
OTHER_SOUND = -36.0             # with the test signal off and the gate open, louder than this is not the speakers
NOISE_RETRIES = 6
LOWEST_VOLUME = 5


def word_peaks(levels, floor):
    """Loudest 20 ms of each 300 ms that contains speech: what has to get over the gate."""
    usable = levels[: len(levels) // 15 * 15].reshape(-1, 15)
    return usable.max(axis=1)[active_frames(levels, floor)[: usable.size].reshape(-1, 15).mean(axis=1) > 0.3]


def show(db):
    return "silent" if db <= -90 else f"{db:.0f} dBFS"


class BlockSpeakers(Session):
    LINES = {"normal": "Please talk at your normal level until I speak again.",
             "quiet": "Now keep talking, but quietly.",
             "silent": "Thank you. Now stay silent until I speak again.",
             "check": "Please talk normally once more.",
             "done": "Done. Thank you."}

    def __init__(self, ui, mic, speaker, root, channel):
        super().__init__(ui, mic, speaker, root)
        self.channel, self.volume = channel, goxlr.fader(channel)

    def prepare(self):
        voice = probe.synthesize("clip", probe.CLIP_TEXT, 3)
        self.clips = [probe.signal(voice, 0), probe.signal(voice, 1)]
        self.loop = self.clips[0]

    def undo(self):
        goxlr.set_fader(self.channel, self.volume)

    # ---- measuring ----------------------------------------------------------
    def silent_at(self, gate, volume):
        """Do both test clips stay out of the mic? If not, make sure it is the speakers and not something else."""
        values = {**self.start, GATE: gate, ATTEN: 100}
        for _ in range(NOISE_RETRIES):
            goxlr.set_fader(self.channel, volume)
            self.apply(values)
            worst, quiet = -120.0, True
            for clip in self.clips:
                self.probe.loop = clip
                reading = probe.measure(self.probe.read(settle=0.6))
                worst = max(worst, reading["rms"])
                quiet = quiet and reading["p95"] < max(self.floor + 6, -70)
            if quiet or not self.other_sound():
                self.ui.log(f"  {self.channel} {volume}%, gate {gate} dB: {show(worst)}")
                self.change(values, quiet, f"{self.channel} {volume}%, gate {gate} dB: {show(worst)}")
                self.ui.live("headline", f"{self.channel} {volume}%   gate {gate} dB   {show(worst)}")
                return quiet, worst
            self.stage("Other sound is reaching the mic. Please stay silent; measuring again...")
            time.sleep(3)
        raise RuntimeError("Talking or other audio kept reaching the mic.")

    def other_sound(self):
        self.probe.playing = False
        self.apply({ATTEN: 0})
        reading = probe.measure(self.probe.read(1.6, 0.5))
        self.probe.playing = True
        return reading["p95"] > OTHER_SOUND

    def lowest_gate(self, volume):
        """Lowest threshold that silences the speakers at `volume`, or None."""
        if not self.silent_at(GATE_TOP, volume)[0]:
            return None
        low, high = GATE_FLOOR, GATE_TOP
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (low, middle) if self.silent_at(middle, volume)[0] else (middle, high)
        return high

    def loudest_volume(self, gate):
        """Highest fader position that stays silent. Starts at your volume and only goes louder if that passes."""
        low, high, level = 0, 101, max(self.volume, LOWEST_VOLUME)
        while high - low > 1:
            low, high = (level, high) if self.silent_at(gate, level)[0] else (low, level)
            level = (low + high) // 2
        return low

    # ---- the test -----------------------------------------------------------
    def test(self):
        normal = probe.frames(self.hear("normal", 8))
        quiet = probe.frames(self.hear("quiet", 6))
        self.say("silent")
        time.sleep(0.8)

        self.stage("Finding how the gate reacts to your speakers...")
        self.probe.playing = True
        for level in (self.volume, self.volume * 6 // 10, self.volume * 3 // 10):
            level = max(level, LOWEST_VOLUME)
            goxlr.set_fader(self.channel, level)
            self.apply(self.flat())
            leak = probe.frames(self.probe.read(1.6, 0.6))
            needed = self.lowest_gate(level)
            if needed is not None:
                break
        else:
            raise RuntimeError("No gate blocked the speakers even at low volume. Move the mic closer to you.")
        if np.percentile(leak, 95) < self.floor + 6:
            raise RuntimeError(f"The {self.channel} speakers were not heard. Is that channel muted or turned down?")

        # gate thresholds and measured levels are on different scales; the leak tells how far apart they are
        offset = needed - float(leak.max())
        quiet_word = float(np.percentile(word_peaks(quiet, self.floor), 20))
        gate = int(np.clip(np.floor(quiet_word + offset - 1), GATE_FLOOR + MARGIN, GATE_TOP))
        self.stage(f"Your quiet words allow a gate up to {gate} dB. Finding the loudest volume it blocks...")
        volume = self.loudest_volume(gate - MARGIN)
        if volume < LOWEST_VOLUME:
            raise RuntimeError("Your quiet words are no louder than the speakers at any volume. "
                               "Move the mic closer to you or the speakers further away.")
        if volume == 100:                                    # room to spare: use a gentler gate
            gate = min(gate, (self.lowest_gate(100) or gate) + MARGIN)
        final = {**self.start, GATE: gate, ATTEN: 100}
        _, leak_after = self.silent_at(gate, volume)

        self.probe.playing = False
        self.apply(final)
        heard = probe.frames(self.hear("check", 6))
        share = float(np.mean(active_frames(heard, self.floor)) / np.mean(active_frames(normal, self.floor)))
        kept = float(np.mean(word_peaks(quiet, self.floor) + offset > gate))
        passed = share >= 0.7
        self.say("done")

        self.stage("Saving NoBleed and setting the volume...")
        save_profile(self.xml, final)
        goxlr.set_fader(self.channel, volume)
        self.ui.live("compare", {"start": self.start, "now": final, "areas": {},
                                 "headline": f"{self.channel} volume {self.volume}% \u2192 {volume}%"})
        self.results.update(channel=self.channel, volume_before=self.volume, volume=volume, gate=gate,
                            needed_at_start=needed, offset=offset, quiet_word=quiet_word, floor=self.floor,
                            voice_share=share, quiet_words_kept=kept, leak_after=leak_after, start=self.start)
        return {
            "ok": passed,
            "headline": f"Max {self.channel} volume {volume}%, gate {gate} dB",
            "note": "Your fader is set and NoBleed is loaded.",
            "items": [
                {"problem": f"Speakers through {self.channel}", "status": "good", "result": show(leak_after) + ".",
                 "fix": f"Volume {self.volume}% to {volume}%. Gate {self.start[GATE]} to {gate} dB, "
                        f"attenuation {self.start[ATTEN]}% to 100%."},
                {"problem": "Your normal voice", "status": "good" if passed else "bad",
                 "fix": f"{min(share, 1):.0%} as much speech came through as with the gate open.",
                 "result": "Passed." if passed else "Failed: the gate is cutting you. Lower it a few dB."},
                {"problem": "Your quiet voice", "status": "unverified", "result": "Estimated, not tested live.",
                 "fix": f"About {kept:.0%} of your quiet words are loud enough to open the gate."}],
            "unchanged": [f"Only {self.channel} was tested. Other channels playing louder can still leak.",
                          "While you talk the gate is open, so some speaker sound still gets in.",
                          "EQ, compressor, de-esser and mic gain: not changed by this test."]}
