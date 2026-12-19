#!/usr/bin/env python3
"""
Agora hearing beyond words
==========================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

Agora's audio competency covers every sound, not only words: music,
rhythm, alarms, machines, a quiet room. The phone's speech recognizer
holds the microphone while Agora listens for talk and gives back words
only, so when the room has been quiet for a while Agora takes a short
listening break: it pauses the recognizer, records a few seconds of the
room, reads the sound, and goes back to listening for talk.

The few seconds of sound are read into numbers (loudness, pitch content,
rhythm, tone) by the deterministic audio baseline in
engine/perception/audio_baseline.py and then dropped. Nothing is saved
as a recording.

What it hears is learned the way words are: each kind of sound is known
from birth (speech, music, noise, alarm, machine, silence), and each
particular sound or rhythm is counted until it is stable. A musician
companion takes these breaks more often, keeps rhythm templates and
learns music with lower thresholds.
"""

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BREAK_SECONDS = 3.0          # length of one listening break
BASE_BREAK_INTERVAL = 45.0   # seconds between breaks at audio gain 1.0
QUIET_TURNS_BEFORE_BREAK = 2 # recognizer timeouts with no talk before a break

SOUND_CLASSES = ("speech_like", "music_like", "noise_like", "alarm_like",
                 "silence_like", "mechanical_like")
SOUND_SEEDS = tuple(f"sound:{c}" for c in SOUND_CLASSES)

# Plain words for each kind of sound, used in grounding and the face.
SOUND_WORDS = {
    "speech_like": "talking",
    "music_like": "music",
    "noise_like": "noise",
    "alarm_like": "alarm",
    "silence_like": "quiet",
    "mechanical_like": "machine sound",
}


def pcm16_to_floats(data: bytes) -> List[float]:
    """Little-endian signed 16-bit PCM to floats in -1..1."""
    if not data:
        return []
    try:
        import numpy as np
        return (np.frombuffer(data[: len(data) // 2 * 2], dtype="<i2")
                .astype("float64") / 32768.0).tolist()
    except ImportError:
        import struct
        count = len(data) // 2
        return [v / 32768.0 for v in struct.unpack("<%dh" % count, data[: count * 2])]


def dominant_sound(labels: Dict[str, float]) -> str:
    """The kind of sound that best describes one reading."""
    if not labels:
        return "silence_like"
    if labels.get("silence_like", 0.0) >= 0.5:
        return "silence_like"
    loud = {k: v for k, v in labels.items() if k != "silence_like"}
    if not loud:
        return "silence_like"
    return max(sorted(loud), key=lambda k: loud[k])


@dataclass
class SoundReading:
    """What one listening break heard."""
    kind: str
    labels: Dict[str, float]
    concepts: List[str] = field(default_factory=list)
    rhythm: Optional[str] = None
    loudness: float = 0.0
    seconds: float = 0.0
    features: List[float] = field(default_factory=list)

    @property
    def word(self) -> str:
        return SOUND_WORDS.get(self.kind, "sound")

    @property
    def is_music(self) -> bool:
        return self.kind == "music_like"


class SoundSense:
    """Agora's ear for everything that is not words."""

    def __init__(self, library_root: str, music_specialization: bool = False,
                 audio_gain: float = 1.0, clock=time.time, engine=None):
        self.music_specialization = bool(music_specialization)
        self.audio_gain = max(0.5, float(audio_gain or 1.0))
        self._clock = clock
        self.quiet_turns = 0
        self.last_break = clock()
        self.in_break = False
        self.last_reading: Optional[SoundReading] = None
        self.last_heard_at = 0.0
        if engine is None:
            from .perception.audio_baseline import AudioBaselineEngine
            Path(library_root).mkdir(parents=True, exist_ok=True)
            engine = AudioBaselineEngine(sr=SAMPLE_RATE, library_root=str(library_root),
                                         music_specialization=self.music_specialization)
        self.engine = engine

    # -- when to listen ---------------------------------------------------
    @property
    def interval(self) -> float:
        """Seconds between listening breaks; a keener ear listens more often."""
        interval = BASE_BREAK_INTERVAL / self.audio_gain
        if self.music_specialization:
            interval *= 0.75
        return round(interval, 1)

    def note_quiet(self):
        """The recognizer timed out with nobody talking."""
        self.quiet_turns += 1

    def note_speech(self):
        """Someone talked; talk comes first, so the ear waits."""
        self.quiet_turns = 0

    def due(self) -> bool:
        return (not self.in_break
                and self.quiet_turns >= QUIET_TURNS_BEFORE_BREAK
                and self._clock() - self.last_break >= self.interval)

    def start_break(self):
        self.in_break = True
        self.last_break = self._clock()
        self.quiet_turns = 0

    def end_break(self):
        self.in_break = False

    # -- hearing ----------------------------------------------------------
    def hear(self, samples: List[float], sample_rate: int = SAMPLE_RATE) -> Optional[SoundReading]:
        """Read a few seconds of sound, one second at a time."""
        if not samples:
            return None
        window = int(sample_rate)
        labels: Dict[str, float] = {}
        concepts: List[str] = []
        rhythm = None
        loudness = []
        features_sum: List[float] = []
        windows = 0
        for start in range(0, len(samples), window):
            chunk = samples[start:start + window]
            if len(chunk) < window // 2:
                break
            result = self.engine.process_buffer(chunk)
            windows += 1
            for name, conf in (result.get("labels") or {}).items():
                labels[name] = max(labels.get(name, 0.0), float(conf))
            for cid in result.get("matched_concepts") or []:
                if cid not in concepts:
                    concepts.append(cid)
            rhythm = result.get("rhythm_template") or rhythm
            feats = result.get("features") or []
            if feats:
                loudness.append(float(feats[0]))
                if not features_sum:
                    features_sum = [0.0] * len(feats)
                features_sum = [a + float(b) for a, b in zip(features_sum, feats)]
        if not windows:
            return None
        reading = SoundReading(
            kind=dominant_sound(labels),
            labels={k: round(v, 3) for k, v in labels.items()},
            concepts=concepts,
            rhythm=rhythm,
            loudness=round(sum(loudness) / len(loudness), 4) if loudness else 0.0,
            seconds=round(len(samples) / float(sample_rate), 2),
            features=[round(v / windows, 5) for v in features_sum],
        )
        self.last_reading = reading
        self.last_heard_at = self._clock()
        return reading

    def recent_sound(self, window: float = 30.0) -> Optional[SoundReading]:
        """The last thing heard, if it was recent and not just quiet."""
        r = self.last_reading
        if r is None or r.kind == "silence_like":
            return None
        if self._clock() - self.last_heard_at > window:
            return None
        return r

    def save(self):
        try:
            self.engine.save()
        except Exception as e:
            logger.debug(f"[HEARING] Save skipped: {e}")

    def end_session(self):
        try:
            self.engine.end_session()
        except Exception as e:
            logger.debug(f"[HEARING] End session skipped: {e}")
