"""What both tests share: live settings, spoken lines, progress in the app, saving, and undoing on failure."""
import json
import time
from pathlib import Path

import numpy as np

import goxlr
import model
import probe
from model import ATTEN, DEESS, EQS, GAIN, GATE, MAKEUP, NAMES, RATIO

FINAL_NAME = "NoBleed"
NOISY_ROOM = -38.0              # with the gate open, a louder "silent" room is talking or other audio
QUIET_WAIT = 60.0
GAIN_ATTRS = ["DYNAMIC_MIC_GAIN", "CONDENSER_MIC_GAIN", "TRS_MIC_GAIN"]      # indexed by MIC_TYPE


def live_values():
    """The settings on the device right now, by profile attribute name."""
    values = goxlr.settings()
    values[RATIO] = goxlr.RATIOS.index(values.pop("RATIO"))
    return {name: int(values[name]) for name in NAMES}


def with_values(xml, values):
    """Profile text with `values` filled in and the 10-band EQ switched on."""
    attrs = {n: v for n, v in values.items() if n != GAIN}
    attrs[GAIN_ATTRS[int(goxlr.get_attr(xml, "MIC_TYPE"))]] = values[GAIN] * 65536
    return goxlr.set_attrs(xml, {**attrs, "eqAdvanced": 1})


def save_profile(xml, values):
    """Save `values` as NoBleed, load it and read it back."""
    goxlr.write_and_load(FINAL_NAME, with_values(xml, values))
    time.sleep(0.4)
    now = live_values()
    wrong = [f"{model.label(n)} is {now[n]}, expected {v}" for n, v in values.items() if now[n] != v]
    if goxlr.active()["profile"] != FINAL_NAME:
        wrong.append("another profile is active")
    if wrong:
        raise RuntimeError(f"{FINAL_NAME} did not load correctly: " + "; ".join(wrong))


def active_frames(levels, floor):
    """Which 20 ms slices contain speech."""
    return levels > max(floor + 10, np.percentile(levels, 95) - 25)


class Session:
    LINES = {}                  # key -> what the program says out loud

    def __init__(self, ui, mic, speaker, root):
        self.ui, self.mic, self.speaker = ui, mic, speaker
        self.dir = Path(root) / "runs" / time.strftime("%Y%m%d-%H%M%S")
        self.dir.mkdir(parents=True)
        self.results = {"test": type(self).__name__}

    # ---- device -------------------------------------------------------------
    def apply(self, values):
        """Send only what differs, straight to the device."""
        for name, value in values.items():
            if self.current[name] != value:
                goxlr.set_param(name, int(value))
                self.current[name] = int(value)

    def flat(self):
        """Gate open and all processing off, so levels are the plain microphone."""
        return {**self.start, ATTEN: 0, RATIO: 0, MAKEUP: 0, DEESS: 0, **{n: 0 for n in EQS}}

    # ---- what the app shows and says ----------------------------------------
    def stage(self, text):
        self.ui.log(text)
        self.ui.live("stage", text)

    def change(self, values, good, note):
        changed = [n for n in NAMES if values[n] != self.current[n]]
        self.ui.live("change", {"good": good, "text": note, "score": None, "values": values, "changed": changed})

    def say(self, key):
        self.stage(self.LINES[key])
        playing, self.probe.playing = self.probe.playing, False
        self.probe.say(self.spoken[key])
        self.probe.playing = playing

    def hear(self, key, seconds):
        """Say a line, then record you. Asks once more if nothing was heard."""
        for _ in range(2):
            self.say(key)
            x = self.probe.read(seconds, 0.6)
            levels = probe.frames(x)
            if np.mean(active_frames(levels, self.floor)) >= 0.25 and np.percentile(levels, 95) > self.floor + 12:
                return x
            self.ui.log("  no voice heard")
        raise RuntimeError("Your voice was not heard, so nothing was changed. Check the mic and run it again.")

    def quiet_room(self):
        """Room noise with the gate open and nothing playing. Waits for talking and other audio to stop."""
        deadline, quiet = time.time() + QUIET_WAIT, 0
        while time.time() < deadline:
            floor = probe.measure(self.probe.read(settle=0.3))["rms"]
            quiet = quiet + 1 if floor < NOISY_ROOM else 0
            if quiet == 2:
                return floor
            if not quiet:
                self.stage(f"Waiting for quiet ({floor:.0f} dBFS). Pause audio and stop talking.")
        raise RuntimeError("Too much noise to start. Stop talking and any other audio, then run it again.")

    # ---- full run -----------------------------------------------------------
    def run(self):
        started = time.time()
        self.stage("Preparing...")
        profile = goxlr.active()["profile"]
        self.xml = goxlr.read_profile(goxlr.current_profile())
        self.start = live_values()
        try:
            self.spoken = {key: probe.spoken_line(key, text) for key, text in self.LINES.items()}
            self.prepare()
            goxlr.Slots().apply(with_values(self.xml, self.start))
            self.current = dict(self.start)
            with probe.Probe(self.mic, self.speaker, self.loop) as self.probe:
                self.apply(self.flat())
                self.stage("Checking the room is quiet...")
                self.floor = self.quiet_room()
                summary = self.test()
        except BaseException as error:
            self.stage(f"Stopped, your settings are back. {error}")
            goxlr.load_profile(profile)
            for name, value in self.start.items():
                goxlr.set_param(name, value)
            self.undo()
            raise
        finally:
            (self.dir / "results.json").write_text(json.dumps(self.results, indent=2, default=float),
                                                   encoding="utf-8")
        self.results["seconds"] = time.time() - started
        summary["note"] += f" Took {self.results['seconds']:.0f} s."
        lines = [summary["headline"], summary["note"]]
        lines += [f"{i['problem']} {i['fix']} {i['result']}" for i in summary["items"]] + summary["unchanged"]
        (self.dir / "report.txt").write_text("\n".join(lines), encoding="utf-8")
        self.ui.log("\n".join(lines))
        self.ui.live("stage", summary["headline"])
        self.ui.show_report(summary)

    loop = np.zeros(960, "float32")      # silence unless a test sets a signal

    def prepare(self):
        """Work to do before the audio devices open."""

    def undo(self):
        """Put back anything besides mic settings."""
