#!/usr/bin/env python3
"""
Agora AI - Voice Lab (admin account)
====================================
Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 14: "I'd also like to set gender and add voice mixing or editing
options for my administration account. I want to experiment with developing
a native voice gnome."

The lab is a layer over the companion's voice, for the admin account only.
It never touches the immutable birth record: the birth voice stays where it
is, and the lab's genes move the voice from there. Turning the lab off gives
the birth voice back exactly.

What sets the sound, honestly:
- The phone's text-to-speech honors three things: which installed voice,
  pitch and rate. Those come from the birth voice, the learned voice genome,
  the mood, and the lab's pitch and rate genes.
- Everything else is Agora's own mix chain, rendered on the phone after the
  text-to-speech writes the line to a temporary file: vocal tract length,
  warmth, smoothness, resonance and breath. This is the start of a native
  voice: the genome's genes shape the sound itself, not only the phone's
  presets. The temporary files are its own synthetic speech and are deleted
  as soon as the line has played.

Vocal tract length is how voices read as female, male or a child more than
pitch alone. Praat's "Change gender" shifts formants by resampling and then
restores pitch with PSOLA. Here the text-to-speech engine does the restoring
instead: the line is asked for at pitch / f and rate / f, then resampled by f,
so the formants move by f while pitch and pace land where the genes put them.

Gender is set here and nowhere else. Until it is set Agora is "it" (Sir,
Dec 11: no gender "until the user claims" one). A gender also moves the
voice: pitch and vocal tract shift together, and every gene can still be
tuned on top.

Genome experiments: breed() makes variants around the current genes, the
admin listens and keeps one, and keep() records it in a lineage, so every
step can be undone and the path that led to a voice is kept.
"""

from __future__ import annotations

import io
import json
import logging
import math
import os
import random
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

LAB_VERSION = "voice-lab-v1"

# gene: (default, what it does). All genes run 0..1.
GENES: Dict[str, Tuple[float, str]] = {
    "pitch": (0.5, "How high the voice sits. 0.5 keeps the birth pitch."),
    "rate": (0.5, "How fast it talks. 0.5 keeps the birth pace."),
    "tract": (0.5, "Vocal tract length. Higher is a shorter tract: lighter, younger. "
                   "Lower is longer: deeper, fuller."),
    "warmth": (0.5, "Body against brightness. Higher adds low body and softens the top."),
    "smoothness": (0.5, "Higher smooths the edges; lower adds crisp presence."),
    "resonance": (0.0, "Room around the voice, from dry to a small hall."),
    "breath": (0.0, "Air in the voice."),
}
MIX_GENES = ("tract", "warmth", "smoothness", "resonance", "breath")

# gender: (pronoun, pitch offset, tract offset)
GENDERS: Dict[str, Tuple[str, float, float]] = {
    "unset": ("it", 0.0, 0.0),
    "female": ("she", 0.22, 0.18),
    "male": ("he", -0.22, -0.18),
    "nonbinary": ("they", 0.04, 0.02),
}
GENDER_WORDS = {"unset": "no gender", "female": "female", "male": "male",
                "nonbinary": "nonbinary"}

TRACT_MIN, TRACT_MAX = 0.8, 1.25   # resample factor range
ANDROID_MIN, ANDROID_MAX = 0.5, 2.0
LINEAGE_KEEP = 40


def _clamp(value, low=0.0, high=1.0) -> float:
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return low


def default_genes() -> Dict[str, float]:
    return {name: default for name, (default, _) in GENES.items()}


@dataclass
class VoicePlan:
    """What one line is spoken with: phone settings, plus the mix chain if any."""
    pitch: float                      # Android pitch multiplier, already tract-compensated
    rate: float                       # Android rate multiplier, already tract-compensated
    tract: float = 1.0                # resample factor (formants move by this)
    mix: Optional[Dict[str, float]] = None   # None: no mix chain, plain speech

    def to_dict(self) -> Dict[str, object]:
        return {"pitch": self.pitch, "rate": self.rate, "tract": self.tract,
                "mix": dict(self.mix) if self.mix else None}


def tract_factor(level: float) -> float:
    """Resample factor from a 0..1 tract level (0.5 is 1.0, no change)."""
    f = 2 ** ((_clamp(level) - 0.5) * 0.64)
    return round(max(TRACT_MIN, min(TRACT_MAX, f)), 4)


def plan_voice(genes: Mapping[str, float], gender: str = "unset",
               birth: Optional[Mapping] = None, modulation: Optional[Mapping] = None,
               valence: float = 0.0, arousal: float = 0.4, mix_on: bool = True) -> VoicePlan:
    """The phone settings and mix for the lab's genes, over the birth voice.

    pitch level = birth pitch + learned genome shift + (lab pitch - 0.5) + gender.
    The lab range is wider than everyday speech (multiplier about 0.66 to 1.52)
    so a gender or an experiment can really be heard.
    """
    genes = {**default_genes(), **{k: _clamp(v) for k, v in (genes or {}).items() if k in GENES}}
    birth = birth or {}
    modulation = modulation or {}
    _, g_pitch, g_tract = GENDERS.get(gender, GENDERS["unset"])
    pitch_level = _clamp(_clamp(birth.get("pitch", 0.5)) + (_clamp(modulation.get("pitch", 0.5)) - 0.5)
                         + (genes["pitch"] - 0.5) + g_pitch)
    rate_level = _clamp(_clamp(birth.get("rate", 0.5)) + (_clamp(modulation.get("rate", 0.5)) - 0.5)
                        + (genes["rate"] - 0.5))
    valence = max(-1.0, min(1.0, float(valence or 0.0)))
    arousal = max(0.0, min(1.0, float(arousal or 0.0)))
    pitch = 2 ** ((pitch_level - 0.5) * 1.2) * (1 + 0.05 * valence)
    rate = 0.92 * 2 ** ((rate_level - 0.5) * 0.8) * (1 + 0.06 * (arousal - 0.4))

    tract_level = _clamp(genes["tract"] + g_tract)
    mix = {k: round(genes[k], 3) for k in MIX_GENES}
    mix["tract"] = round(tract_level, 3)
    neutral = (abs(tract_level - 0.5) < 0.01 and abs(mix["warmth"] - 0.5) < 0.01
               and abs(mix["smoothness"] - 0.5) < 0.01 and mix["resonance"] < 0.01
               and mix["breath"] < 0.01)
    if not mix_on or neutral:
        return VoicePlan(pitch=round(_clamp(pitch, ANDROID_MIN, ANDROID_MAX), 3),
                         rate=round(_clamp(rate, ANDROID_MIN, ANDROID_MAX), 3))
    f = tract_factor(tract_level)
    # the text-to-speech speaks at pitch / f and rate / f; resampling by f restores both
    return VoicePlan(pitch=round(_clamp(pitch / f, ANDROID_MIN, ANDROID_MAX), 3),
                     rate=round(_clamp(rate / f, ANDROID_MIN, ANDROID_MAX), 3),
                     tract=f, mix=mix)


# ---------------------------------------------------------------------------
# The mix chain (numpy; vectorized so a phone renders a line in a blink)
# ---------------------------------------------------------------------------

def _lowpass_kernel(cutoff_hz: float, rate: int, taps: int = 63):
    import numpy as np
    fc = max(20.0, min(cutoff_hz, rate * 0.45)) / rate
    n = np.arange(taps) - (taps - 1) / 2
    kernel = np.sinc(2 * fc * n) * np.hamming(taps)
    return kernel / kernel.sum()


def _lowpass(x, cutoff_hz: float, rate: int):
    """Zero-phase windowed-sinc lowpass; longer kernels for lower cutoffs, so a
    300 Hz shelf is really at 300 Hz."""
    import numpy as np
    taps = int(4 * rate / max(cutoff_hz, 20.0)) | 1
    taps = max(63, min(401, taps))
    return np.convolve(x, _lowpass_kernel(cutoff_hz, rate, taps), mode="same")


def render_mix(samples, rate: int, mix: Mapping[str, float], seed: int = 7):
    """Shape mono float samples (-1..1) with the mix genes; returns new samples.

    Order: vocal tract (resample), warmth, smoothness, breath, resonance, level.
    """
    import numpy as np
    x = np.asarray(samples, dtype=np.float64)
    if x.size == 0:
        return x.astype(np.float32)
    peak_in = float(np.max(np.abs(x))) or 1.0

    f = tract_factor(mix.get("tract", 0.5))
    if abs(f - 1.0) > 1e-3:
        x = np.interp(np.arange(0, x.size - 1, f), np.arange(x.size), x)

    warmth = _clamp(mix.get("warmth", 0.5)) - 0.5           # -0.5..0.5
    if abs(warmth) > 1e-3:
        low = _lowpass(x, 350.0, rate)
        top = x - _lowpass(x, 2200.0, rate)
        x = x + 1.6 * warmth * low - 1.2 * warmth * top

    smooth = _clamp(mix.get("smoothness", 0.5)) - 0.5       # -0.5..0.5
    if smooth > 1e-3:
        soft = _lowpass(x, 7000.0 - 9000.0 * smooth, rate)  # 7 kHz down to 2.5 kHz
        x = (1 - 1.8 * smooth) * x + 1.8 * smooth * soft
    elif smooth < -1e-3:
        presence = x - _lowpass(x, 2500.0, rate)
        x = x + (-smooth) * 1.2 * presence

    breath = _clamp(mix.get("breath", 0.0))
    if breath > 1e-3:
        rng = np.random.default_rng(seed)
        noise = rng.standard_normal(x.size)
        noise = noise - _lowpass(noise, 1800.0, rate)        # airy, not rumbly
        envelope = _lowpass(np.abs(x), 30.0, rate)
        x = x + breath * 0.9 * noise * envelope

    resonance = _clamp(mix.get("resonance", 0.0))
    if resonance > 1e-3:
        wet = np.zeros(x.size + int(rate * 0.25))
        # early reflections of a small room, longer as resonance grows
        stretch = 0.6 + 0.8 * resonance
        for ms, gain in ((11, 0.62), (17, 0.52), (23, 0.45), (31, 0.38), (41, 0.31),
                         (53, 0.25), (67, 0.19), (83, 0.14), (101, 0.10), (127, 0.07)):
            d = int(rate * ms * stretch / 1000.0)
            wet[d:d + x.size] += gain * x
        wet = _lowpass(wet, 5000.0, rate)
        dry = np.zeros_like(wet)
        dry[:x.size] = x
        x = dry + 0.55 * resonance * wet
        # trim the silent tail
        tail = np.nonzero(np.abs(x) > 1e-4)[0]
        x = x[:tail[-1] + 1] if tail.size else x

    peak_out = float(np.max(np.abs(x))) or 1.0
    x = x * (min(0.97, peak_in) / peak_out)
    return x.astype(np.float32)


def read_wav(path) -> Tuple[object, int]:
    """Mono float samples and sample rate from a 16-bit PCM WAV file."""
    import numpy as np
    with wave.open(str(path), "rb") as w:
        channels, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"unsupported sample width {width}")
    data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def write_wav(path, samples, rate: int) -> None:
    import numpy as np
    pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(pcm.tobytes())


def mix_file(src, dst, mix: Mapping[str, float]) -> float:
    """Render src WAV through the mix chain into dst; returns seconds of audio."""
    samples, rate = read_wav(src)
    out = render_mix(samples, rate, mix)
    write_wav(dst, out, rate)
    return len(out) / float(rate or 1)


# ---------------------------------------------------------------------------
# The lab itself: genes, gender, phone voice, lineage, saved as JSON
# ---------------------------------------------------------------------------

@dataclass
class VoiceLab:
    path: Optional[str] = None
    enabled: bool = True              # the lab's layer is applied
    mix_on: bool = True               # the mix chain renders (off: phone settings only)
    gender: str = "unset"
    genes: Dict[str, float] = field(default_factory=default_genes)
    voice_name: Optional[str] = None  # an installed phone voice; None keeps the birth pick
    generation: int = 0
    lineage: List[Dict[str, object]] = field(default_factory=list)

    # ---------------------------------------------------------------- storage
    @classmethod
    def load(cls, path) -> "VoiceLab":
        lab = cls(path=str(path) if path else None)
        if path and os.path.exists(str(path)):
            try:
                with open(str(path), encoding="utf-8") as fd:
                    data = json.load(fd)
                lab.enabled = bool(data.get("enabled", True))
                lab.mix_on = bool(data.get("mix_on", True))
                lab.gender = data.get("gender", "unset") if data.get("gender") in GENDERS else "unset"
                lab.genes = {**default_genes(),
                             **{k: _clamp(v) for k, v in (data.get("genes") or {}).items() if k in GENES}}
                lab.voice_name = data.get("voice_name") or None
                lab.generation = int(data.get("generation", 0))
                lab.lineage = list(data.get("lineage") or [])[-LINEAGE_KEEP:]
            except Exception as exc:
                logger.warning(f"[VOICE LAB] Could not read {path}: {exc}")
        return lab

    def to_dict(self) -> Dict[str, object]:
        return {"version": LAB_VERSION, "enabled": self.enabled, "mix_on": self.mix_on,
                "gender": self.gender, "genes": dict(self.genes),
                "voice_name": self.voice_name, "generation": self.generation,
                "lineage": list(self.lineage)}

    def save(self) -> None:
        if not self.path:
            return
        try:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            tmp = f"{self.path}.tmp"
            with open(tmp, "w", encoding="utf-8") as fd:
                json.dump(self.to_dict(), fd, indent=1)
            os.replace(tmp, self.path)
        except Exception as exc:
            logger.warning(f"[VOICE LAB] Could not save {self.path}: {exc}")

    # ---------------------------------------------------------------- edits
    @property
    def pronoun(self) -> str:
        return GENDERS.get(self.gender, GENDERS["unset"])[0]

    def set_gene(self, name: str, value: float) -> None:
        if name in GENES:
            self.genes[name] = round(_clamp(value), 3)
            self.save()

    def set_gender(self, gender: str) -> None:
        if gender in GENDERS:
            self.gender = gender
            self.save()

    def set_voice_name(self, name: Optional[str]) -> None:
        self.voice_name = name or None
        self.save()

    def reset(self) -> None:
        """Back to the birth voice: neutral genes, birth phone voice. Gender stays."""
        self._remember("reset")
        self.genes = default_genes()
        self.voice_name = None
        self.save()

    def _remember(self, note: str) -> None:
        self.lineage.append({"generation": self.generation, "genes": dict(self.genes),
                             "gender": self.gender, "voice_name": self.voice_name,
                             "note": note, "t": round(time.time())})
        self.lineage = self.lineage[-LINEAGE_KEEP:]

    # ---------------------------------------------------------------- genome experiments
    def breed(self, count: int = 4, spread: float = 0.1,
              rng: Optional[random.Random] = None) -> List[Dict[str, float]]:
        """Variants around the current genes, each a small mutation of every gene."""
        rng = rng or random.Random()
        variants = []
        for _ in range(max(1, count)):
            child = {}
            for name, value in self.genes.items():
                if GENES[name][0] == 0.0 and value < 0.005:
                    # A gene that is off (breath, resonance at 0) stays off: Breed only
                    # varies what is in use (Sir's Dec 16 log: breath kept coming back).
                    child[name] = 0.0
                    continue
                step = rng.gauss(0.0, spread)
                child[name] = round(_clamp(value + step), 3)
            variants.append(child)
        return variants

    def keep(self, genes: Mapping[str, float], note: str = "kept a variant") -> None:
        """Make a variant the voice; the previous genes stay in the lineage."""
        self._remember(note)
        self.genes = {**default_genes(), **{k: _clamp(v) for k, v in genes.items() if k in GENES}}
        self.generation += 1
        self.save()

    def undo(self) -> bool:
        """Step back to the genes before the last keep or reset."""
        if not self.lineage:
            return False
        last = self.lineage.pop()
        self.genes = {**default_genes(), **dict(last.get("genes") or {})}
        self.voice_name = last.get("voice_name")
        self.generation = int(last.get("generation", self.generation))
        self.save()
        return True

    # ---------------------------------------------------------------- speaking
    def plan(self, birth=None, modulation=None, valence=0.0, arousal=0.4,
             genes: Optional[Mapping[str, float]] = None) -> VoicePlan:
        return plan_voice(genes if genes is not None else self.genes, self.gender,
                          birth=birth, modulation=modulation, valence=valence,
                          arousal=arousal, mix_on=self.mix_on)

    def summary_lines(self, birth=None, modulation=None) -> List[str]:
        """Plain lines for the screen and the exported log."""
        plan = self.plan(birth=birth, modulation=modulation)
        genes = ", ".join(f"{k} {v:.2f}" for k, v in self.genes.items())
        return [
            f"Voice lab: {'on' if self.enabled else 'off'}; mix chain "
            f"{'on' if self.mix_on else 'off'}; generation {self.generation}.",
            f"Gender: {GENDER_WORDS.get(self.gender, self.gender)} ({self.pronoun}).",
            f"Genes: {genes}.",
            f"Phone voice: {self.voice_name or 'the one its birth timbre picks'}.",
            f"Speaks at pitch {plan.pitch}, rate {plan.rate}"
            + (f", vocal tract x{plan.tract}." if plan.mix else ", no mix chain."),
        ]


def gender_answer(gender: str) -> str:
    """How Agora answers 'are you a boy or a girl' and the like."""
    if gender == "female":
        return "I'm female. You can call me she."
    if gender == "male":
        return "I'm male. You can call me he."
    if gender == "nonbinary":
        return "I'm nonbinary. You can call me they."
    return "I don't have a gender. You can call me it."
