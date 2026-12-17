#!/usr/bin/env python3
"""
Agora AI - Voice Helpers
========================
Authored by Sunni (Sir) Morningstar and Cael Devo.

Three small pieces that sit between what Agora means to say and what the
phone's text-to-speech actually says:

- Name pronunciation. The phone's voice reads a typed name by its spelling
  ("Sunni" can come out as "Soo-nee"). The owner can teach the sound in
  plain words ("say my name like Sunny", "my name is pronounced Sunny"),
  and Agora also picks it up when the speech recognizer hears the owner
  introduce themselves with a spelling that sounds the same as the typed
  name ("my name is Sunny"). The learned spelling is used only for speech;
  the typed name stays on screen.
- Echo guard. Agora's speaker can reach its own microphone. A recognized
  line that arrives while Agora is talking, just after, or that repeats
  what Agora just said is its own voice, not the owner's.
- Voice settings. Each Agora is given its own voice at birth: a pitch,
  a pace and a "timbre" that picks one of the phone's installed offline
  voices. It is derived only from the immutable birth record, so it never
  changes, and companions born before this existed get theirs the same
  way. The voice genome (learned 0..1 pitch and rate) and the current
  mood then move it a little, within a natural range.
"""

import hashlib
import json
import re
import time
from typing import Iterable, Mapping, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Name pronunciation
# ---------------------------------------------------------------------------

_SOUND_GROUPS = {
    **dict.fromkeys("bfpv", "1"), **dict.fromkeys("cgjkqsxz", "2"),
    **dict.fromkeys("dt", "3"), "l": "4", **dict.fromkeys("mn", "5"), "r": "6",
}


def sound_code(word: str) -> str:
    """A Soundex-style code: names that sound alike share it (Sunni, Sunny)."""
    letters = [c for c in (word or "").lower() if c.isalpha()]
    if not letters:
        return ""
    first = letters[0]
    code = first.upper()
    last = _SOUND_GROUPS.get(first, "")
    for c in letters[1:]:
        digit = _SOUND_GROUPS.get(c, "")
        if digit and digit != last:
            code += digit
        if c not in "hw":
            last = digit
    return (code + "000")[:4]


def sounds_like(a: str, b: str) -> bool:
    return bool(a and b) and sound_code(a) == sound_code(b)


_WORD = r"([A-Za-z][A-Za-z'\-]*(?:\s+[A-Za-z][A-Za-z'\-]*)?)"

# Explicit teaching: the owner says how a name sounds.
_TEACH_PATTERNS = [
    (re.compile(r"\b(?:say|pronounce)\s+(my|your)\s+name\s+(?:like|as)\s+" + _WORD, re.I), None),
    (re.compile(r"\b(my|your)\s+name\s+is\s+(?:pronounced|said)\s+(?:like\s+|as\s+)?" + _WORD, re.I), None),
    # "it's pronounced Sunny", "that's pronounced sunny" (Sir's log, Dec 16): whose name
    # "it" is, is read from the sound itself (see _closest_name), not assumed
    (re.compile(r"\b(?:it|that)(?:'?s|\s+is)\s+(?:pronounced|said)\s+(?:like\s+|as\s+)?" + _WORD, re.I),
     "it"),
]


def _name_closeness(heard: str, name: str) -> float:
    """How near a heard spelling is to a name, 0 to 1: the same sound code counts most
    (Soundex, as above), then how many letters the two share in order."""
    if not heard or not name:
        return 0.0
    from difflib import SequenceMatcher
    a, b = heard.lower().replace(" ", ""), name.lower().replace(" ", "")
    letters = SequenceMatcher(None, a, b).ratio()
    return max(letters, 0.8 + 0.2 * letters if sounds_like(heard, name) else 0.0)


def _closest_name(spelling: str, owner_name: str, ai_name: str) -> Optional[str]:
    """Which name 'it' is, when the owner says only "it's pronounced X": the one X sounds
    closest to, if it is close at all. Neither close: nothing is learned."""
    scores = {"user_name": _name_closeness(spelling, owner_name),
              "ai_name": _name_closeness(spelling, ai_name)}
    best = max(scores, key=scores.get)
    if scores[best] < 0.5 or abs(scores["user_name"] - scores["ai_name"]) < 0.05:
        return None
    return best

# Introductions: only learned when the heard word sounds like the typed name.
_INTRO_PATTERN = re.compile(r"\b(?:my\s+name\s+is|my\s+name's|call\s+me|i\s+am|i'm)\s+([A-Za-z][A-Za-z'\-]*)", re.I)

_STOP_WORDS = {"the", "a", "an", "it", "that", "this", "please", "okay", "ok",
               "not", "so", "just", "really", "like", "as", "thanks", "thank",
               "you", "again", "instead", "from", "now", "on", "and", "but",
               "to", "is", "with", "for", "please", "right", "then"}


def _clean_spelling(raw: str) -> Optional[str]:
    words = [w.strip(" .,!?'\"") for w in (raw or "").split()]
    words = [w for w in words if w]
    if not words or words[0].lower() in _STOP_WORDS:
        return None
    # A second word counts only when it is part of the name ("Poe Dex"),
    # not the rest of the sentence ("Sunny not Soonie", "Sunny please").
    if len(words) > 1 and words[1].lower() not in _STOP_WORDS:
        return " ".join(words[:2])
    return words[0]


def find_pronunciation_lesson(text: str, owner_name: str, ai_name: str
                              ) -> Optional[Tuple[str, str, bool]]:
    """Return (target, spelling, explicit) if the text teaches a name's sound.

    target is "user_name" or "ai_name". explicit is True when the owner
    asked directly (Agora should acknowledge it), False for a learned
    introduction (Agora carries on with the conversation as normal).
    """
    if not text:
        return None
    for pattern, default_whose in _TEACH_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        if default_whose is None:
            whose, raw = match.group(1).lower(), match.group(2)
        else:
            whose, raw = default_whose, match.group(1)
        spelling = _clean_spelling(raw)
        if not spelling:
            continue
        if whose == "it":
            target = _closest_name(spelling, owner_name, ai_name)
            if target is None:
                continue
            return target, spelling, True
        target = "ai_name" if whose == "your" else "user_name"
        return target, spelling, True

    match = _INTRO_PATTERN.search(text)
    if match and owner_name:
        heard = _clean_spelling(match.group(1))
        if (heard and heard.lower() != owner_name.lower()
                and sounds_like(heard, owner_name)):
            return "user_name", heard, False
    return None


def apply_pronunciations(text: str, names: Mapping[str, str]) -> str:
    """Replace each typed name with its spoken spelling, whole words only."""
    spoken = text or ""
    for typed, said in names.items():
        if not typed or not said or typed.lower() == said.lower():
            continue
        spoken = re.sub(r"\b" + re.escape(typed) + r"\b", said, spoken, flags=re.I)
    return spoken


# ---------------------------------------------------------------------------
# Echo guard
# ---------------------------------------------------------------------------

ECHO_TAIL_SECONDS = 0.9     # speaker audio still playing after TTS says done
ECHO_MEMORY_SECONDS = 12.0  # how long a spoken line can come back as echo


def _words(text: str):
    return [w for w in re.findall(r"[a-z0-9']+", (text or "").lower()) if w]


def is_echo(heard: str, spoken: str) -> bool:
    """True when most of what was heard is words Agora itself just said."""
    heard_words = _words(heard)
    spoken_words = set(_words(spoken))
    if not heard_words or not spoken_words:
        return False
    shared = sum(1 for w in heard_words if w in spoken_words)
    if len(heard_words) <= 2:
        return shared == len(heard_words) and len(spoken_words) <= 6
    return shared / len(heard_words) >= 0.6


class EchoGuard:
    """Remembers what Agora said and when, to drop its own voice coming back."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self.speaking = False
        self.quiet_until = 0.0
        self.last_text = ""
        self.last_end = 0.0

    def started(self, text: str):
        self.speaking = True
        self.last_text = text or ""

    def finished(self):
        self.speaking = False
        now = self._clock()
        self.last_end = now
        self.quiet_until = now + ECHO_TAIL_SECONDS

    def should_drop(self, heard: str) -> bool:
        now = self._clock()
        if self.speaking or now < self.quiet_until:
            return True
        if self.last_text and now - self.last_end < ECHO_MEMORY_SECONDS:
            return is_echo(heard, self.last_text)
        return False


# ---------------------------------------------------------------------------
# Voice settings
# ---------------------------------------------------------------------------

VOICE_VERSION = "birth-voice-v1"
_BIRTH_FIELDS = ("selector_version", "mode", "primary", "secondary", "persona_key",
                 "normalized_traits")


def _unit(digest: str, index: int) -> float:
    """A stable 0..1 value from 8 hex digits of a digest."""
    chunk = digest[index * 8:(index + 1) * 8]
    return int(chunk, 16) / 0xFFFFFFFF


def birth_voice(record: Optional[Mapping], fallback_key: str = "") -> dict:
    """The voice an Agora was born with: pitch, rate and timbre (all 0..1).

    A record that already carries a voice keeps it. Otherwise the voice is
    derived from the record's immutable fields only, so the same companion
    always gets the same voice. Without a record (a legacy companion) the
    fallback key, such as the AI's name, seeds it.
    """
    if record and isinstance(record.get("voice"), Mapping) and record["voice"]:
        return dict(record["voice"])
    traits = {}
    if record:
        basis = {k: record.get(k) for k in _BIRTH_FIELDS}
        traits = dict(record.get("normalized_traits") or {})
    else:
        basis = {"legacy": (fallback_key or "").strip().lower()}
    digest = hashlib.sha256((VOICE_VERSION + "|" + json.dumps(
        basis, sort_keys=True, default=str)).encode("utf-8")).hexdigest()

    def trait(name):
        try:
            return max(-1.0, min(1.0, float(traits.get(name, 0.0))))
        except (TypeError, ValueError):
            return 0.0

    lift = (0.5 * trait("energy") + 0.4 * trait("expressiveness")
            - 0.3 * trait("deliberateness") - 0.2 * trait("analysis"))
    pace = 0.6 * trait("energy") + 0.3 * trait("sociability") - 0.5 * trait("deliberateness")
    pitch = 0.5 + 0.18 * max(-1.0, min(1.0, lift)) + 0.17 * (2 * _unit(digest, 0) - 1)
    rate = 0.5 + 0.2 * max(-1.0, min(1.0, pace)) + 0.1 * (2 * _unit(digest, 1) - 1)
    return {
        "version": VOICE_VERSION,
        "pitch": round(max(0.12, min(0.88, pitch)), 4),
        "rate": round(max(0.2, min(0.8, rate)), 4),
        "timbre": round(_unit(digest, 2), 4),
    }


def pick_installed_voice(voices: Iterable[Mapping], timbre: float,
                         language: str = "en-US") -> Optional[str]:
    """Choose one of the phone's voices for a birth timbre.

    voices: dicts with name, language, country, network (bool) and
    installed (bool). Only installed, offline voices are considered; ones
    matching the country come first. The list is sorted by name, so the
    same phone always gives the same companion the same voice.
    """
    lang, _, country = (language or "en-US").replace("_", "-").partition("-")
    lang, country = lang.lower(), country.upper()
    usable = [v for v in voices
              if v.get("name") and v.get("installed", True) and not v.get("network", False)
              and str(v.get("language", "")).lower().startswith(lang)]
    if not usable:
        return None
    local = [v for v in usable if str(v.get("country", "")).upper() == country]
    pool = sorted(local or usable, key=lambda v: v["name"])
    index = min(len(pool) - 1, int(max(0.0, min(1.0, float(timbre))) * len(pool)))
    return pool[index]["name"]


def voice_settings(modulation: Optional[Mapping] = None, valence: float = 0.0,
                   arousal: float = 0.4, birth: Optional[Mapping] = None) -> Tuple[float, float]:
    """Android pitch and rate multipliers from birth voice, genome and mood.

    The birth voice sets where this companion's voice sits (0.5 neutral).
    The genome's learned values move it from there (their 0.5 is no change).
    The result stays in a natural range: pitch 0.78..1.22, rate 0.82..1.05.
    """
    modulation = modulation or {}
    birth = birth or {}
    try:
        g_pitch = float(modulation.get("pitch", 0.5))
        g_rate = float(modulation.get("rate", 0.5))
        b_pitch = float(birth.get("pitch", 0.5))
        b_rate = float(birth.get("rate", 0.5))
    except (TypeError, ValueError):
        g_pitch = g_rate = b_pitch = b_rate = 0.5
    pitch_level = max(0.0, min(1.0, b_pitch + (g_pitch - 0.5)))
    rate_level = max(0.0, min(1.0, b_rate + (g_rate - 0.5)))
    valence = max(-1.0, min(1.0, float(valence or 0.0)))
    arousal = max(0.0, min(1.0, float(arousal or 0.0)))
    pitch = 0.8 + 0.4 * pitch_level + 0.06 * valence
    rate = 0.82 + 0.2 * rate_level + 0.06 * (arousal - 0.4)
    return round(max(0.78, min(1.22, pitch)), 3), round(max(0.82, min(1.05, rate)), 3)
