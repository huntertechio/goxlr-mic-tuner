"""Continuous test signal (looping music plus a short synthetic voice), recorded while it plays."""
import collections
import ctypes
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
from scipy.io import wavfile
from scipy.signal import butter, lfilter, resample_poly, sosfilt

import audio

LOOP = 0.8          # seconds; every measurement covers exactly one loop, so readings are comparable
SETTLE = 0.25       # seconds skipped after a change: write latency plus the gate's release
LOUDNESS = -14        # dBFS; the level streaming services aim for
SPEECH = butter(4, [300, 3400], "bandpass", fs=audio.FS, output="sos")
CLIP_TEXT = "Six seashells."       # part of the test signal; never an instruction
CHORDS = [(110, 220, 262, 330, 440), (131, 196, 262, 330, 392)]


def synthesize(name, text, rate=0):
    """Windows speech synthesis, returned as mono audio at our sample rate with the silence trimmed."""
    wav = Path(tempfile.gettempdir()) / f"micmon_{name}.wav"
    script = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
              f"$s.Rate={rate}; $s.SetOutputToWaveFile('{wav}'); $s.Speak('{text}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    hz, data = wavfile.read(wav)
    data = resample_poly(data.astype(float) / 32768, audio.FS, hz)
    loud = np.flatnonzero(np.abs(data) > 0.02 * np.abs(data).max())
    return data[loud[0]:loud[-1] + 1]


def spoken_line(name, text):
    line = synthesize(f"line_{name}", text)
    return (line * (10 ** (-18 / 20) / line.std())).clip(-0.9, 0.9).astype("float32")


def _pluck(freq, seconds, rng):
    """Karplus-Strong string: a noise burst circulating through a damped delay line."""
    period = int(audio.FS / freq)
    burst = np.zeros(int(seconds * audio.FS))
    burst[:period] = rng.uniform(-1, 1, period)
    feedback = np.zeros(period + 2)
    feedback[0], feedback[period], feedback[period + 1] = 1, -0.498, -0.498
    return lfilter([1], feedback, burst)


def signal(voice, variant=0):
    """A strum, a soft noise bed and the voice clip, repeating every LOOP seconds."""
    rng = np.random.default_rng(7 + variant)
    n = int(LOOP * audio.FS)
    music = np.zeros(n)
    for string, freq in enumerate(CHORDS[variant]):
        music += np.roll(_pluck(freq, LOOP, rng), int(string * 0.012 * audio.FS))     # tails wrap: no seam
    spectrum = np.fft.rfft(rng.standard_normal(n))
    spectrum /= np.sqrt(np.maximum(np.fft.rfftfreq(n, 1 / audio.FS), 30))
    bed = np.fft.irfft(spectrum, n)                                    # pink: every EQ band gets some signal
    clip = np.zeros(n)
    clip[:min(n, len(voice))] = voice[:n]
    out = music / music.std() + 0.4 * bed / bed.std() + 1.2 * clip / clip.std()
    out = np.tanh(0.8 * out / out.std())                # tame the peaks so it can be as loud as streamed music
    out *= 10 ** (LOUDNESS / 20) / out.std()
    return np.clip(out, -0.9, 0.9).astype("float32")


class Probe:
    """Plays the loop without stopping and hands out what the mic hears."""

    def __init__(self, mic, speaker, loop):
        self.mic, self.speaker, self.loop = mic, speaker, loop
        self.position, self.playing = 0, False
        self.once, self.once_at = None, 0
        self.blocks, self.total, self.lock = collections.deque(maxlen=1500), 0, threading.Lock()
        self.streams = []

    def __enter__(self):
        ctypes.windll.ole32.CoInitializeEx(None, 0)      # WASAPI needs COM on a worker thread

        def capture(data, frames, time_info, status):
            with self.lock:
                self.blocks.append(data.mean(axis=1).copy())
                self.total += frames

        def play(out, frames, time_info, status):
            out[:] = 0
            if self.once is not None:
                part = self.once[self.once_at:self.once_at + frames]
                out[:len(part)] = part[:, None]
                self.once_at += frames
                if self.once_at >= len(self.once):
                    self.once = None
            elif self.playing:
                out[:] = self.loop[(self.position + np.arange(frames)) % len(self.loop), None]
                self.position = (self.position + frames) % len(self.loop)

        for attempt in range(3):
            try:
                self.streams = [
                    sd.InputStream(device=self.mic, samplerate=audio.FS, channels=2, blocksize=960,
                                   dtype="float32", callback=capture),
                    sd.OutputStream(device=self.speaker, samplerate=audio.FS, channels=2, dtype="float32",
                                    callback=play)]
                for stream in self.streams:
                    stream.start()
                return self
            except sd.PortAudioError as error:
                self.__exit__()
                if attempt == 2:
                    raise RuntimeError(f"Could not open the audio devices. {error}") from error
                time.sleep(1)

    def __exit__(self, *_):
        for stream in self.streams:
            stream.close()
        self.streams = []

    def say(self, clip):
        """Play `clip` once in place of the loop and wait until it has been heard."""
        self.once_at, self.once = 0, clip
        time.sleep(len(clip) / audio.FS + 0.3)

    def read(self, seconds=LOOP, settle=SETTLE):
        """Audio from after `settle` seconds, `seconds` long."""
        wanted = int(seconds * audio.FS)
        time.sleep(settle)
        start = self.total
        deadline = time.time() + seconds + 5
        while self.total - start < wanted:
            if time.time() > deadline:
                raise RuntimeError("The microphone stopped delivering audio.")
            time.sleep(0.02)
        with self.lock:
            x = np.concatenate(list(self.blocks))
        return x[len(x) - (self.total - start):][:wanted]


def frames(x):
    """Level of each 20 ms slice, in dB."""
    return 10 * np.log10(np.mean(x[: len(x) // 960 * 960].reshape(-1, 960) ** 2, axis=1) + 1e-12)


def measure(x):
    """What the mic picked up. `level` mixes overall and speech-band loudness (how audible it is)."""
    speech = np.mean(sosfilt(SPEECH, x) ** 2)
    rms, speech_db = audio.db(np.mean(x ** 2)), audio.db(speech)
    return {"level": (rms + speech_db) / 2, "rms": rms, "p95": float(np.percentile(frames(x), 95)),
            "peak": float(20 * np.log10(np.abs(x).max() + 1e-12))}
