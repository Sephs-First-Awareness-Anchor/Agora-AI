#!/usr/bin/env python3
"""
Agora AI - Senses
=================
Authored by Sunni (Sir) Morningstar and Cael Devo.

Small, testable pieces that turn what the phone actually picks up into
the signals Agora learns from. Nothing here invents a reading: when a
sense has no real measurement (the speech recognizer gives no pitch, the
camera gives no face position), the value is left out rather than made up.

- Sight. A camera frame is sampled into a small brightness grid and a
  colour average. From that come real brightness, movement (difference
  from the last frame), the main colour near the centre, and a feature
  vector for the vision percept memory. SceneMemory keeps a slow baseline
  of the room, so something new held up to the camera ("a red thing")
  stands out and can be tied to the words said while it is seen.
- Hearing. The recognizer reports loudness (RMS) while the owner talks.
  UtteranceMeter turns that into volume, pace (words per second) and
  emphasis for the turn. Pitch is not measured, so it is not reported.
- Phonetics from words. The recognizer returns words, not sounds, so the
  phonetic shape of what was heard comes from the words themselves: each
  word becomes a short pattern of sound classes (low vowel, high vowel,
  stop, fricative, nasal, approximant). The same thing said again gets
  the same shape, which lets Agora's phonetic memory learn the owner's
  phrases. It is labelled "heard:" so it is never mistaken for a measured
  acoustic signature.
- Personality. The birth traits and the learned expression parameters
  are folded into four behaviour levels for the face: expressiveness,
  playfulness, restlessness and curiosity.
"""

import colorsys
import math
import re
import time
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence, Tuple


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return low
    if math.isnan(value):
        return low
    return max(low, min(high, value))


# ---------------------------------------------------------------------------
# Sight
# ---------------------------------------------------------------------------

FEATURE_COLS = 8
FEATURE_ROWS = 6

# Colours that describe the room's light, not a thing in it.
NEUTRAL_COLORS = ("black", "white", "gray")


def yuv_to_rgb(y: float, u: float, v: float) -> Tuple[int, int, int]:
    """Convert one YUV (BT.601, full range) sample to RGB 0..255."""
    r = y + 1.402 * (v - 128.0)
    g = y - 0.344136 * (u - 128.0) - 0.714136 * (v - 128.0)
    b = y + 1.772 * (u - 128.0)
    return tuple(int(round(_clamp(c, 0.0, 255.0))) for c in (r, g, b))


def color_name(r: float, g: float, b: float) -> str:
    """A plain colour word for an RGB 0..255 colour."""
    h, s, v = colorsys.rgb_to_hsv(_clamp(r / 255.0), _clamp(g / 255.0), _clamp(b / 255.0))
    if v < 0.18:
        return "black"
    if s < 0.2:
        return "white" if v > 0.82 else "gray"
    hue = h * 360.0
    if hue < 15 or hue >= 345:
        return "red"
    if hue < 40:
        return "brown" if v < 0.55 else "orange"
    if hue < 70:
        return "yellow"
    if hue < 165:
        return "green"
    if hue < 255:
        return "blue"
    if hue < 290:
        return "purple"
    return "pink"


@dataclass
class FrameReading:
    """What one camera frame really showed."""
    brightness: float
    motion: float
    sudden_motion: bool
    color: str
    rgb: Tuple[int, int, int]
    features: List[float]
    face_count: int = 0
    timestamp: float = 0.0


def _block_means(luma: Sequence[int], width: int, height: int,
                 cols: int = FEATURE_COLS, rows: int = FEATURE_ROWS) -> List[float]:
    means = []
    for by in range(rows):
        y0, y1 = by * height // rows, max(by * height // rows + 1, (by + 1) * height // rows)
        for bx in range(cols):
            x0, x1 = bx * width // cols, max(bx * width // cols + 1, (bx + 1) * width // cols)
            total, count = 0, 0
            for y in range(y0, min(y1, height)):
                row = y * width
                for x in range(x0, min(x1, width)):
                    total += luma[row + x]
                    count += 1
            means.append(round(total / (255.0 * count), 4) if count else 0.0)
    return means


def _center_mean(values: Sequence[int], width: int, height: int) -> float:
    if not values or width <= 0 or height <= 0:
        return 128.0
    x0, x1 = width // 4, max(width // 4 + 1, 3 * width // 4)
    y0, y1 = height // 4, max(height // 4 + 1, 3 * height // 4)
    total, count = 0, 0
    for y in range(y0, min(y1, height)):
        for x in range(x0, min(x1, width)):
            total += values[y * width + x]
            count += 1
    return total / count if count else 128.0


def read_frame(luma: Sequence[int], width: int, height: int,
               u: Optional[Sequence[int]] = None, v: Optional[Sequence[int]] = None,
               chroma_width: int = 0, chroma_height: int = 0,
               previous: Optional[Sequence[int]] = None,
               motion_sensitivity: float = 0.5, face_count: int = 0,
               timestamp: Optional[float] = None) -> FrameReading:
    """Read a sampled frame.

    luma: brightness samples 0..255, row by row (width x height).
    u, v: colour samples 0..255 on their own grid (chroma_width x chroma_height).
    previous: the last frame's luma samples on the same grid, for movement.
    motion_sensitivity: the vision genome's 0..1 value; higher notices
    smaller sudden movements.
    """
    count = width * height
    if count <= 0 or len(luma) < count:
        raise ValueError("luma grid is smaller than width x height")
    samples = [int(_clamp(s, 0, 255)) for s in luma[:count]]
    brightness = sum(samples) / (255.0 * count)

    motion = 0.0
    if previous is not None and len(previous) >= count:
        diff = sum(abs(a - int(b)) for a, b in zip(samples, previous[:count])) / (255.0 * count)
        # Sensor noise sits near 0.01; a hand moving across the view near 0.09.
        motion = _clamp((diff - 0.012) / 0.08)
    threshold = 0.85 - 0.5 * _clamp(motion_sensitivity)
    sudden = motion >= threshold

    y_center = _center_mean(samples, width, height)
    if u and v and chroma_width > 0 and chroma_height > 0:
        u_center = _center_mean(u, chroma_width, chroma_height)
        v_center = _center_mean(v, chroma_width, chroma_height)
    else:
        u_center = v_center = 128.0
    rgb = yuv_to_rgb(y_center, u_center, v_center)

    features = _block_means(samples, width, height)
    features.extend(round(c / 255.0, 4) for c in rgb)
    return FrameReading(
        brightness=round(brightness, 4), motion=round(motion, 4), sudden_motion=sudden,
        color=color_name(*rgb), rgb=rgb, features=features,
        face_count=max(0, int(face_count or 0)),
        timestamp=time.time() if timestamp is None else timestamp,
    )


class SceneMemory:
    """Keeps a slow picture of the room so new things stand out.

    The baseline colour drifts toward whatever the camera sees, slowly, so
    something held up in front of the camera stands out for a while and
    then becomes part of the room. Recently seen things can then be tied
    to what the owner says.
    """

    BASELINE_RATE = 0.05

    def __init__(self, clock=time.time):
        self._clock = clock
        self.baseline: Optional[List[float]] = None
        self.recent: Dict[str, float] = {}
        self.last: Optional[FrameReading] = None
        self.person_present = False

    def observe(self, reading: FrameReading, detail_orientation: float = 0.5) -> List[str]:
        """Take in one frame. Returns the new things it noticed."""
        now = self._clock()
        self.last = reading
        self.person_present = reading.face_count > 0
        noticed = []
        rgb = [float(c) for c in reading.rgb]
        if self.baseline is None:
            self.baseline = rgb
        else:
            distance = math.sqrt(sum((a - b) ** 2 for a, b in zip(rgb, self.baseline))) / 441.7
            # A more detail-oriented eye notices smaller changes.
            threshold = 0.2 - 0.1 * (_clamp(detail_orientation) - 0.5)
            if distance > threshold and reading.color not in NEUTRAL_COLORS:
                noticed.append(f"{reading.color} thing")
            rate = self.BASELINE_RATE
            self.baseline = [(1 - rate) * b + rate * a for a, b in zip(rgb, self.baseline)]
        if reading.sudden_motion:
            noticed.append("movement")
        for label in noticed:
            self.recent[label] = now
        return noticed

    def recent_percepts(self, focus: float = 0.5) -> List[str]:
        """Things seen in the last few seconds, newest first.

        A more focused eye holds on to what it saw a little longer.
        """
        now = self._clock()
        window = 2.0 + 4.0 * _clamp(focus)
        alive = [(t, label) for label, t in self.recent.items() if now - t <= window]
        for label in [label for label, t in self.recent.items() if now - t > window]:
            del self.recent[label]
        return [label for _, label in sorted(alive, reverse=True)]


# ---------------------------------------------------------------------------
# Hearing
# ---------------------------------------------------------------------------

class UtteranceMeter:
    """Loudness and pace of one spoken turn, from the recognizer's RMS levels."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self._reset()

    def _reset(self):
        self.started: Optional[float] = None
        self.ended: Optional[float] = None
        self.levels: List[float] = []

    def begin(self):
        self._reset()
        self.started = self._clock()

    def level(self, rms_db: float):
        if self.started is None or self.ended is not None:
            return
        try:
            self.levels.append(float(rms_db))
        except (TypeError, ValueError):
            pass

    def end(self):
        if self.started is not None and self.ended is None:
            self.ended = self._clock()

    def finish(self, text: str) -> Optional[Dict[str, object]]:
        """The prosody of the turn that produced text, or None if unmeasured."""
        if self.started is None or not self.levels:
            self._reset()
            return None
        end = self.ended if self.ended is not None else self._clock()
        duration = max(0.0, end - self.started)
        levels = sorted(self.levels)
        loud = levels[len(levels) // 2:] or levels
        mean_loud = sum(loud) / len(loud)
        mean_all = sum(levels) / len(levels)
        words = len(re.findall(r"[A-Za-z0-9']+", text or ""))
        prosody: Dict[str, object] = {
            # Android reports roughly -2 dB (quiet) to 10 dB (loud speech).
            "volume": round(_clamp((mean_loud + 2.0) / 12.0), 3),
            "emphasis": (levels[-1] - mean_all) > 3.5,
            "duration": round(duration, 2),
            "words": words,
            "pitch_measured": False,
        }
        if duration >= 0.3 and words:
            words_per_second = words / duration
            prosody["tempo"] = round(_clamp((words_per_second - 1.0) / 3.5), 3)
        self._reset()
        return prosody


# ---------------------------------------------------------------------------
# Phonetic shape of heard words
# ---------------------------------------------------------------------------

SOUND_CLASSES = {
    "VL": "vowel_low", "VH": "vowel_high", "ST": "consonant_stop",
    "FR": "consonant_fricative", "NA": "nasal", "AP": "approximant",
}
_DIGRAPHS = {"sh": "FR", "ch": "FR", "th": "FR", "ph": "FR", "gh": "", "ng": "NA",
             "ck": "ST", "qu": "ST"}
_LETTERS = {}
_LETTERS.update(dict.fromkeys("ao", "VL"))
_LETTERS.update(dict.fromkeys("eiu", "VH"))
_LETTERS.update(dict.fromkeys("pbtdkgcqx", "ST"))
_LETTERS.update(dict.fromkeys("fvszhj", "FR"))
_LETTERS.update(dict.fromkeys("mn", "NA"))
_LETTERS.update(dict.fromkeys("lrw", "AP"))

HEARD_PREFIX = "heard:"
MAX_SIGNATURE_WORDS = 8


def phonetic_shape(word: str) -> str:
    """Sound-class pattern of a word from its spelling, e.g. sunny -> FR-VH-NA-VH."""
    letters = re.sub(r"[^a-z]", "", (word or "").lower())
    if len(letters) > 3 and letters.endswith("e") and letters[-2] not in "aeiouy":
        letters = letters[:-1]  # silent final e
    classes: List[str] = []
    i = 0
    while i < len(letters):
        pair = letters[i:i + 2]
        if pair in _DIGRAPHS:
            code = _DIGRAPHS[pair]
            i += 2
        else:
            ch = letters[i]
            if ch == "y":
                code = "AP" if i == 0 else "VH"
            else:
                code = _LETTERS.get(ch, "")
            i += 1
        if code and (not classes or classes[-1] != code):
            classes.append(code)
    return "-".join(classes)


def word_shapes(text: str) -> Dict[str, str]:
    words = re.findall(r"[a-z']+", (text or "").lower())
    shapes = {}
    for w in words:
        shape = phonetic_shape(w)
        if shape:
            shapes[w.strip("'")] = shape
    return shapes


def utterance_signature(text: str) -> Optional[str]:
    """One key for the whole heard line: the same words give the same key."""
    words = re.findall(r"[a-z']+", (text or "").lower())[:MAX_SIGNATURE_WORDS]
    shapes = [phonetic_shape(w) for w in words]
    shapes = [s for s in shapes if s]
    if not shapes:
        return None
    return HEARD_PREFIX + "_".join(shapes)


# ---------------------------------------------------------------------------
# Personality for behaviour
# ---------------------------------------------------------------------------

def companion_personality(birth: Optional[Mapping] = None,
                          params: Optional[Mapping] = None,
                          presence: Optional[float] = None) -> Dict[str, float]:
    """Behaviour levels (0..1) from birth traits and learned parameters.

    birth: the immutable birth record (normalized_traits are -1..1).
    params: the governor's personalized parameters (learned, 0..1).
    presence: the energy regulator's conversation presence, if known.
    """
    traits = dict((birth or {}).get("normalized_traits") or {}) if birth else {}
    params = params or {}
    voice = params.get("voice_gnome") or {}
    expr = params.get("expression_style") or {}

    def t(name):
        return _clamp(traits.get(name, 0.0), -1.0, 1.0)

    def p(section, name, default):
        try:
            return float(section.get(name, default))
        except (TypeError, ValueError):
            return default

    expressiveness = (0.55 + 0.25 * t("expressiveness") + 0.1 * t("energy")
                      + 0.3 * (p(voice, "warmth", 0.5) - 0.5) + 0.2 * (p(expr, "creativity", 0.6) - 0.6))
    playfulness = (0.5 + 0.2 * t("energy") + 0.15 * t("sociability") + 0.15 * t("creative_exploration")
                   - 0.1 * t("deliberateness") + 0.25 * (p(expr, "curiosity", 0.6) - 0.6)
                   + 0.2 * (p(voice, "confidence", 0.5) - 0.5))
    restlessness = 0.4 + 0.3 * t("energy") - 0.25 * t("deliberateness")
    if presence is not None:
        restlessness += 0.2 * (_clamp(presence) - 0.5)
    curiosity = (0.5 + 0.25 * t("curiosity") + 0.1 * t("analysis")
                 + 0.4 * (p(expr, "curiosity", 0.6) - 0.6))
    return {
        "expressiveness": round(_clamp(expressiveness), 3),
        "playfulness": round(_clamp(playfulness), 3),
        "restlessness": round(_clamp(restlessness), 3),
        "curiosity": round(_clamp(curiosity), 3),
    }
