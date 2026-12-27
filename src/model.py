"""Setting names, how to show them, and octave-band analysis."""
import numpy as np
from scipy.signal import butter, sosfilt

import audio
import goxlr

GATE, ATTEN = "MIC_GATE_THRESOLD", "MIC_GATE_ATTEN"
COMP, RATIO, MAKEUP = "MIC_COMP_THRESHOLD", "MIC_COMP_RATIO", "MIC_COMP_MAKEUPGAIN"
GAIN, DEESS = "GAIN", "MIC_DEESS_AMOUNT"
EQS = [f"MIC_EQ_{band}_GAIN" for band in goxlr.EQ_BANDS]
NAMES = [GAIN, GATE, ATTEN, COMP, RATIO, MAKEUP, DEESS, *EQS]

_FILTERS = [butter(2, [f / 2 ** 0.5, min(f * 2 ** 0.5, audio.FS / 2 - 100)], "bandpass", fs=audio.FS,
                   output="sos") for f in audio.BANDS]


def label(name):
    fixed = {GATE: "Gate threshold", ATTEN: "Gate attenuation", COMP: "Comp threshold", RATIO: "Comp ratio",
             MAKEUP: "Make-up gain", GAIN: "Mic gain", DEESS: "De-esser"}
    if name in fixed:
        return fixed[name]
    band = name[7:-5]
    return f"EQ {band[:-3]}k" if "KHZ" in band else f"EQ {band[:-2]}"


def show(name, value):
    if name == RATIO:
        return f"{goxlr.RATIOS[value]:g}:1"
    return f"{value}%" if name == ATTEN else str(value)


def bands(loop):
    """Power per 20 ms frame and octave band for one loop of audio (the loop repeats, so wrap the filters)."""
    twice = np.concatenate([loop, loop])
    out = []
    for sos in _FILTERS:
        y = sosfilt(sos, twice)[len(loop):]
        out.append(np.mean(y[: len(y) // 960 * 960].reshape(-1, 960) ** 2, axis=1))
    return np.array(out).T + 1e-14


