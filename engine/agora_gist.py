"""Agora's gist of what it sees and hears: the picture it can bring to mind.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 11: "I don't remember every table but I can bring to mind the image of a table
when I think about it. Same with sounds." So Agora keeps no picture and no recording, and
no single moment either, but it keeps the gist: for each thing it has seen and each kind
of sound it has heard, a running average of the few plain features the senses already
read, and how much they vary. Each new sighting or hearing folds into that average and is
then let go. What stays is close to how people keep a prototype: a typical table no one
ever saw exactly, remembered better than any one table (Posner and Keele 1968; Rosch
1975).

The features (0 to 1, from engine/agora_senses.py and engine/perception/audio_baseline.py):

- sight: lightness, the colour (red, green, blue) and a coarse 8 by 6 layout of light and
  dark, the kind of blurred "gist of a scene" people take in at a glance (Oliva and
  Torralba 2001). With a face in view the layout is not kept, only the colour, because
  a face is someone's likeness and that needs their own consent.
- sound: loudness, pitch (how high the sound sits), pace (how often new sounds start),
  tone (how clearly it has notes) and the spread of its notes over the twelve pitch
  classes. Talking keeps loudness and pace only: pitch, tone and notes are what make a
  voice someone's, and voices are learned only with their own consent, never here.

How the gist is used:

- On the map. Each gist's averages are written onto its concept as quality dimensions
  (loudness, pitch, pace, tone, lightness), the conceptual-space way the map already
  holds size, weight and hardness (Gardenfors 2000). So anything that lights a concept up
  in a thought, or compares two concepts, has its sensed qualities with it: the perceptual
  part of a thought, as in Barsalou's perceptual symbols (1999), re-enacted from a schema
  rather than replayed from a record.
- Bringing to mind. "What does a table look like?" is answered from the gist: its colour,
  how light, where it is darker, how much it varies.
- Recognising. A new sighting close enough to a gist is taken as looking like that thing.
- Comparing. "Which is louder, music or talking?" and "Does the mug look like the table?"
  are read off two gists.

How the understanding grows (Sir: "giving the ability to evolve and grow those
understandings"): a reading that sits far from a kind's gist is held aside for a while.
When a second one like it comes, the two become a new, finer kind under the first (a
second kind of music), with a gist of its own, which the owner can name ("that's jazz").
This follows adaptive resonance theory, where a category that does not match well enough
makes room for a new one (Carpenter and Grossberg 1987). Our change to it: one odd
reading never makes a kind, two alike do, and the odd readings themselves are only held
in memory, never written down. Running averages and spreads use Welford's method (1962).
"""

import json
import math
import os
from typing import Dict, List, Optional, Tuple

SOUND_CORE = ["loudness", "pitch", "pace", "tone"]
NOTES = [f"note_{i}" for i in range(12)]
SIGHT_CORE = ["lightness"]
COLOUR = ["red", "green", "blue"]
LAYOUT = [f"layout_{i}" for i in range(48)]
VOICE_SAFE = ["loudness", "pace"]       # all that talking keeps
VIGIL = 0.2                             # farther than this from a gist: not quite that kind
RECOGNISE = 0.12                        # this close to a thing's gist: looks like that thing
MIN_FOR_SPLIT = 3                       # a kind needs this many before it can split
HELD_ASIDE = 3                          # odd readings held in memory per kind, never saved
# Keenness (adaptive resonance's vigilance): an Agora whose specialization gives it a
# keener eye or ear (its visual or audio gain) tells finer differences apart, within
# these bounds; within its specialization's own focus (music for a musician, alarms for
# a guardian) it is keener still, and a kind there can split after fewer readings.
VIGIL_BOUNDS = (0.12, 0.26)
FOCUS_SHARPEN = 0.85
FOCUS_MIN_FOR_SPLIT = 2
# What each specialization's senses lean toward: concepts on the map whose finer kinds it
# notices sooner. Specializations not listed differ only by their eye and ear gains.
FOCUS = {
    "musician": ("music_s",),                     # kinds of music
    "guardian": ("alarm_s",),                     # kinds of alarm
    "listener": ("noise_s", "machine_s"),         # the everyday sounds of a room
    "builder": ("artifact",),                     # made things
    "explorer": ("living_thing",),                # animals and plants
    "artist": ("thing",),                         # everything it sees
}


def _clamp(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


def sound_features(raw: List[float], talking: bool = False) -> Dict[str, float]:
    """audio.features.v1 (20 numbers) -> the gist's features, each 0 to 1."""
    if not raw or len(raw) < 8:
        return {}
    f = {"loudness": _clamp(raw[0] / 0.4), "pace": _clamp(raw[7] / 0.3)}
    if talking:
        return f
    f.update({"pitch": _clamp(raw[2] / 4000.0), "tone": _clamp(raw[6])})
    if len(raw) >= 20:
        total = sum(max(0.0, x) for x in raw[8:20]) or 1.0
        f.update({n: _clamp(max(0.0, x) / total) for n, x in zip(NOTES, raw[8:20])})
    return f


def sight_features(frame: Optional[dict], colour_only: bool = False) -> Dict[str, float]:
    """A camera reading -> the gist's features. No layout with a face in view."""
    if not frame:
        return {}
    f = {}
    if frame.get("brightness") is not None:
        f["lightness"] = _clamp(frame["brightness"])
    rgb = frame.get("rgb")
    if rgb and len(rgb) == 3:
        f.update({n: _clamp(c / 255.0) for n, c in zip(COLOUR, rgb)})
    layout = frame.get("layout") or []
    if not colour_only and not frame.get("faces") and len(layout) >= 48:
        f.update({n: _clamp(v) for n, v in zip(LAYOUT, layout[:48])})
    return f


def _groups(names) -> List[List[str]]:
    """Features compared as groups: each core feature alone, the colour, the notes and the
    layout as one each, so 48 layout cells do not outweigh lightness."""
    out = [[n] for n in names if n in SOUND_CORE or n in SIGHT_CORE]
    for group in (COLOUR, NOTES, LAYOUT):
        g = [n for n in group if n in names]
        if g:
            out.append(g)
    return out


class Gist:
    """One prototype: how many times, the running average, and how much it varies."""

    def __init__(self, concept: str, sense: str, n: int = 0, mean=None, m2=None):
        self.concept, self.sense, self.n = concept, sense, n
        self.mean: Dict[str, float] = dict(mean or {})
        self.m2: Dict[str, float] = dict(m2 or {})

    def fold(self, x: Dict[str, float]) -> None:
        """Fold one reading in (Welford), then it is let go."""
        self.n += 1
        for k, v in x.items():
            m = self.mean.get(k)
            if m is None:                   # a feature first seen now starts here
                self.mean[k], self.m2[k] = v, 0.0
                continue
            d = v - m
            m += d / self.n
            self.m2[k] = self.m2.get(k, 0.0) + d * (v - m)
            self.mean[k] = m

    def spread(self, k: str) -> float:
        return math.sqrt(self.m2.get(k, 0.0) / self.n) if self.n > 1 else 0.0

    def distance(self, x: Dict[str, float]) -> Optional[float]:
        shared = [k for k in x if k in self.mean]
        if not shared:
            return None
        gs = _groups(shared)
        return sum(sum(abs(x[k] - self.mean[k]) for k in g) / len(g) for g in gs) / len(gs)

    def varies(self) -> float:
        core = [k for k in self.mean if k in SOUND_CORE or k in SIGHT_CORE or k in COLOUR]
        return sum(self.spread(k) for k in core) / len(core) if core else 0.0

    def to_json(self) -> dict:
        return {"sense": self.sense, "n": self.n,
                "mean": {k: round(v, 4) for k, v in self.mean.items()},
                "m2": {k: round(v, 5) for k, v in self.m2.items()}}


def gist_distance(a: Gist, b: Gist) -> Optional[float]:
    return a.distance(b.mean)


class GistStore:
    """All of Agora's gists, kept in one small file beside the map's journal. The file is
    rewritten whole each time, so it holds only the current averages, never a history."""

    def __init__(self, path: Optional[str] = None):
        self.path = path
        self.gists: Dict[str, Gist] = {}
        self.said: Dict[str, str] = {}          # concept -> the owner's word for what it saw
        self.aside: Dict[str, List[Dict[str, float]]] = {}   # in memory only
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                self.said = dict(data.get("said", {}))
                for c, d in data.get("gists", {}).items():
                    self.gists[c] = Gist(c, d.get("sense", ""), int(d.get("n", 0)),
                                         d.get("mean"), d.get("m2"))
            except (OSError, ValueError, TypeError):
                self.gists = {}

    def save(self) -> None:
        if not self.path:
            return
        tmp = self.path + ".tmp"
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "said": self.said,
                           "gists": {c: g.to_json() for c, g in sorted(self.gists.items())}}, f)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def get(self, concept: str) -> Optional[Gist]:
        g = self.gists.get(concept)
        return g if g is not None and g.n > 0 else None

    def fold(self, concept: str, sense: str, x: Dict[str, float]) -> Gist:
        g = self.gists.get(concept)
        if g is None:
            g = self.gists[concept] = Gist(concept, sense)
        g.fold(x)
        return g

    def odd_one(self, concept: str, x: Dict[str, float], vigil: float = VIGIL,
                hold: bool = True) -> Optional[Dict[str, float]]:
        """x sits far from concept's gist. Hold it aside; if one already held is like it,
        hand back the pair's average: a new, finer kind has shown itself."""
        held = self.aside.setdefault(concept, [])
        for i, y in enumerate(held):
            shared = [k for k in x if k in y]
            gs = _groups(shared)
            d = sum(sum(abs(x[k] - y[k]) for k in g) / len(g) for g in gs) / len(gs) if gs else 1
            if d <= vigil:
                held.pop(i)
                return {k: (x[k] + y[k]) / 2.0 for k in shared}
        if hold:
            held.append(x)
            del held[:-HELD_ASIDE]
        return None

    def nearest(self, x: Dict[str, float], among) -> Tuple[Optional[str], float]:
        best, dist = None, 9.0
        for c in among:
            g = self.get(c)
            if g is None:
                continue
            d = g.distance(x)
            if d is not None and d < dist:
                best, dist = c, d
        return best, dist
