"""Control the GoXLR through the GoXLR Utility HTTP API (no mouse automation)."""
import json
import re
import urllib.request
from pathlib import Path

API = "http://localhost:14564/api/command"

# 10-band EQ attribute names used in profile files, low to high, and their API names
EQ_BANDS = ["31.5HZ", "63HZ", "125HZ", "250HZ", "500HZ", "1KHZ", "2KHZ", "4KHZ", "8KHZ", "16KHZ"]
EQ_API = ["Equalizer31Hz", "Equalizer63Hz", "Equalizer125Hz", "Equalizer250Hz", "Equalizer500Hz",
          "Equalizer1KHz", "Equalizer2KHz", "Equalizer4KHz", "Equalizer8KHz", "Equalizer16KHz"]
# ratios are stored as indexes into this table
RATIOS = [1.0, 1.1, 1.2, 1.4, 1.6, 1.8, 2.0, 2.5, 3.2, 4.0, 5.6, 8.0, 16, 32, 64]


def _post(body):
    request = urllib.request.Request(API, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            result = json.loads(response.read())
    except OSError as error:
        raise RuntimeError(f"GoXLR Utility API not reachable at {API}. Start GoXLR Utility.") from error
    if isinstance(result, dict) and "Error" in result:
        raise RuntimeError(f"GoXLR Utility rejected {body}: {result['Error']}")
    return result


def status():
    return _post("GetStatus")["Status"]


def _mixer():
    mixers = status()["mixers"]
    if not mixers:
        raise RuntimeError("GoXLR Utility does not see a GoXLR device.")
    return next(iter(mixers.items()))


_serial = None


def command(name, value):
    global _serial
    _serial = _serial or _mixer()[0]        # asking every time would double the cost of each write
    _post({"Command": [_serial, {name: value}]})


# ---- mixer ----------------------------------------------------------------
def fader(channel):
    return round(_mixer()[1]["levels"]["volumes"][channel] / 2.55)


def set_fader(channel, percent):
    command("SetVolume", [channel, round(min(max(percent, 0), 100) * 2.55)])


def channel_of(device):
    """GoXLR channel behind a Windows playback device, or None."""
    name = device.split(" (")[0]
    return name if "GoXLR" in device and name in ("Game", "Music", "Chat", "System", "Sample") else None


# ---- live mic settings ----------------------------------------------------
def settings():
    """Current settings as shown in the tuner."""
    mixer = _mixer()[1]
    mic = mixer["mic_status"]
    gate, comp = mic["noise_gate"], mic["compressor"]
    values = {
        "GAIN": mic["mic_gains"][mic["mic_type"]],
        "MIC_GATE_THRESOLD": gate["threshold"], "MIC_GATE_ATTEN": gate["attenuation"],
        "MIC_COMP_THRESHOLD": comp["threshold"], "RATIO": RATIOS[comp["ratio"]],
        "MIC_COMP_MAKEUPGAIN": comp["makeup_gain"], "MIC_DEESS_AMOUNT": mixer["levels"]["deess"],
    }
    for band, api_name in zip(EQ_BANDS, EQ_API):
        values[f"MIC_EQ_{band}_GAIN"] = mic["equaliser"]["gain"][api_name]
    return values


def active():
    """What the device is running right now: profile name, EQ view and mic settings."""
    mixer = _mixer()[1]
    return {"profile": mixer["mic_profile_name"], "eq_view": mixer["settings"]["display"]["equaliser"],
            **settings()}


def set_param(name, value):
    """Change one profile attribute live on the device (not saved to any profile)."""
    value = int(value)
    if name == "GAIN":
        command("SetMicrophoneGain", [_mixer()[1]["mic_status"]["mic_type"], value])
        return
    if name.startswith("MIC_EQ_"):
        command("SetEqGain", [EQ_API[EQ_BANDS.index(name[7:-5])], value])
        return
    commands = {"MIC_GATE_THRESOLD": "SetGateThreshold", "MIC_GATE_ATTEN": "SetGateAttenuation",
                "MIC_COMP_THRESHOLD": "SetCompressorThreshold", "MIC_COMP_RATIO": "SetCompressorRatio",
                "MIC_COMP_MAKEUPGAIN": "SetCompressorMakeupGain", "MIC_DEESS_AMOUNT": "SetDeeser"}
    command(commands[name], value)


# ---- mic profiles ---------------------------------------------------------
def profile_dir():
    return Path(status()["paths"]["mic_profile_directory"])


def current_profile():
    return profile_dir() / f"{_mixer()[1]['mic_profile_name']}.goxlrMicProfile"


def read_profile(path):
    return Path(path).read_text(encoding="utf-8")


def get_attr(xml, name):
    return re.search(rf'\b{re.escape(name)}="([^"]*)"', xml).group(1)


def set_attrs(xml, attrs):
    for name, value in attrs.items():
        xml, n = re.subn(rf'\b{re.escape(name)}="[^"]*"', f'{name}="{value}"', xml)
        if n != 1:
            raise KeyError(name)
    return xml


def load_profile(name):
    command("LoadMicProfile", [name, False])


def write_and_load(name, xml):
    (profile_dir() / f"{name}.goxlrMicProfile").write_text(xml, encoding="utf-8")
    load_profile(name)


class Slots:
    """Alternate between two scratch profiles so every change is a fresh load."""

    def __init__(self):
        self.next = "MicTest-A" if current_profile().stem == "MicTest-B" else "MicTest-B"

    def apply(self, xml):
        write_and_load(self.next, xml)
        self.next = "MicTest-A" if self.next.endswith("B") else "MicTest-B"
