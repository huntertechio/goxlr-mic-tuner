"""Devices, meter test noise and level analysis."""
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import sounddevice as sd
from scipy.io import wavfile
from scipy.signal import resample_poly

FS = 48000
BANDS = [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]


def devices(kind):
    key = "max_input_channels" if kind == "in" else "max_output_channels"
    return {
        d["name"]: i
        for i, d in enumerate(sd.query_devices())
        if d[key] > 0 and "WASAPI" in sd.query_hostapis(d["hostapi"])["name"]
    }


def stimulus(seconds=5):
    """Synthetic speech + pink noise + bass-heavy tones: stands in for calls, games and music."""
    rng = np.random.default_rng(7)
    n = int(seconds * FS)
    spec = np.fft.rfft(rng.standard_normal(n))
    spec /= np.sqrt(np.maximum(np.fft.rfftfreq(n, 1 / FS), 20))
    pink = np.fft.irfft(spec, n)
    pink /= pink.std()
    t = np.arange(n) / FS
    tones = sum(np.sin(2 * np.pi * f * t) for f in (55, 110, 220, 440)) * (np.sin(2 * np.pi * 2 * t) > 0)
    speech = np.zeros(n)
    wav = Path(tempfile.gettempdir()) / "micmon_tts.wav"
    text = ("This is a speaker bleed test. The quick brown fox jumps over the lazy dog. "
            "She sells sea shells by the sea shore. Peter Piper picked a peck of pickled peppers. ") * 3
    script = (f"Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
              f"$s.SetOutputToWaveFile('{wav}'); $s.Speak('{text}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    rate, data = wavfile.read(wav)
    data = resample_poly(data.astype(float), FS, rate)
    speech = np.resize(data / (data.std() + 1e-9), n)
    # first 60% speech, then pink noise, then tones
    a, b = int(n * 0.6), int(n * 0.8)
    out = np.concatenate([speech[:a], pink[a:b], tones[b:] / tones.std()])
    out *= 10 ** (-18 / 20)
    return np.clip(out, -0.9, 0.9).astype("float32")


def db(power):
    return float(10 * np.log10(power + 1e-12))


def band_levels(x, mask_db=None):
    size = 4096
    frames = x[FS // 2:]
    frames = frames[: len(frames) - len(frames) % size].reshape(-1, size)
    if mask_db is not None:
        keep = np.array([db(np.mean(f ** 2)) > mask_db for f in frames])
        frames = frames[keep] if keep.any() else frames
    power = np.mean(np.abs(np.fft.rfft(frames * np.hanning(size), axis=1)) ** 2, axis=0) / size
    freqs = np.fft.rfftfreq(size, 1 / FS)
    return [db(power[(freqs >= f / 2 ** 0.5) & (freqs < f * 2 ** 0.5)].sum() / size) for f in BANDS]
