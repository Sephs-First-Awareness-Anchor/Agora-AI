"""Agora's own interests, grown out of the personality it was born with, and shaping it back.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 19: "tie in self interests to the personality types so it can develop its own
personality". Each Agora is born with a personality type (one of the 13 aptitudes, set by
its birth) and eight temperament axes (expressiveness, sociability, empathy, curiosity,
analysis, deliberateness, creative exploration, energy) in the immutable birth record.
This module lets interests start from that nature, grow from what it lives, and over time
move how it expresses that nature, so two Agoras born alike still become their own.

How others have done it, and what is taken from each:

  - Personality predicts interests, it doesn't fix them. Across studies the Big Five line
    up with Holland's interest types: openness with artistic and investigative interests,
    extraversion with enterprising and social ones, agreeableness with social ones
    (Larson, Rottinghaus and Borgen 2002, a meta-analysis). Here each temperament axis
    leans toward some of the map's 27 families (FAMILY_LEAN); that lean is the seed, a
    prior and not a verdict.
  - Interests grow in phases. Hidi and Renninger (2006): a triggered situational interest,
    then a maintained one, then an emerging individual interest, then a well-developed
    one. What moves an interest along is coming back to it on separate occasions and
    knowing more about it; a well-developed interest is the stable kind. PHASES keeps
    that ladder, measured in separate days and in what Agora knows about the subject.
  - What drives the return is progress. Oudeyer, Kaplan and Hafner (2007): an agent is
    drawn to what it is learning fastest, not to what it already knows or can't learn at
    all. A turn that teaches new facts about a subject feeds that interest most; one that
    repeats what it knew feeds it little. A question it couldn't answer still stirs a
    curious nature (Loewenstein 1994, curiosity as an information gap), scaled by its
    curiosity axis.
  - The owner matters to a social nature. A subject the owner keeps bringing up counts more
    for an Agora high in sociability and empathy, and the senses count more where its
    birth made it keen (its specialization's focus, engine/agora_gist.py FOCUS).
  - Likes found by doing, not chosen. The Sims 4 (2021) lets a Sim discover likes from the
    activities it does; here nothing is picked: every interest comes from a lived turn.
  - Personality changes through repeated states. Wrzus and Roberts (2017, the TESSERA
    framework) and Fleeson's whole trait theory: a trait shifts when the states that
    express it come again and again over time. An interest that has reached the
    maintained phase exercises the axes its family belongs to (the same table read the
    other way), and those axes drift, slowly, a little, and only on separate days. The
    birth record never changes: the drift is an overlay, capped at DRIFT_CAP, and what
    Agora expresses is birth plus drift. The expressed nature feeds back into which
    families it leans to, so interest and personality grow into each other.

What is kept: per subject, how strong, which phase, on which days it came up, and how much
it learned; per axis, the drift. No sentence, nothing seen or heard (the transient rule:
conclusions and patterns stay, the material goes).
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

INTERESTS_FILE = "interests.json"
DAY = 86400.0
AXES = ("expressiveness", "sociability", "empathy", "curiosity",
        "analysis", "deliberateness", "creative_exploration", "energy")

# Which families of the map each temperament axis leans toward, and how much. The Big
# Five to Holland pattern (Larson et al. 2002) carried onto Sir's 27 families: curiosity
# and analysis are the investigative side, creative exploration and expressiveness the
# artistic, sociability and empathy the social, energy the realistic and enterprising,
# deliberateness the conventional.
FAMILY_LEAN: Dict[str, Dict[str, float]] = {
    "curiosity": {"Knowledge": 1.0, "Nature": .8, "Life": .8, "Causality": .7,
                  "Possibility": .6, "Information": .6, "Perception": .4},
    "analysis": {"Logic": 1.0, "Quantity": .9, "Causality": .8, "Matter": .7,
                 "Properties": .7, "Function": .6, "Composition": .5, "Distinction": .5},
    "creative_exploration": {"Perception": .9, "Information": .7, "Change": .6,
                             "Possibility": .6, "Space": .5, "Composition": .4, "Nature": .4},
    "expressiveness": {"Communication": 1.0, "Emotion": .8, "Perception": .6,
                       "Information": .4, "Interaction": .3},
    "sociability": {"Sociality": 1.0, "Interaction": .8, "Communication": .7,
                    "Organization": .5, "Agency": .4},
    "empathy": {"Emotion": 1.0, "Sociality": .8, "Life": .6, "Body": .5, "Norms": .5,
                "Motivation": .5},
    "deliberateness": {"Organization": .9, "Norms": .8, "Logic": .6, "Time": .6,
                       "Adaptation": .6, "State": .4},
    "energy": {"Motion": 1.0, "Agency": .7, "Interaction": .6, "Context": .5, "Space": .5,
               "Body": .4},
}
# Everyday words for a family, for when Agora has no lived subject to name yet.
FAMILY_WORDS = {
    "Knowledge": "how things are known", "Nature": "weather and the outdoors",
    "Life": "living things", "Causality": "why things happen", "Possibility": "what could be",
    "Information": "stories and words", "Perception": "sounds, colours and shapes",
    "Logic": "puzzles and reasoning", "Quantity": "numbers and amounts",
    "Matter": "what things are made of", "Properties": "what things are like",
    "Function": "what things are for", "Composition": "how things fit together",
    "Distinction": "how things differ", "Change": "how things change",
    "Space": "places and where things are", "Communication": "talking and language",
    "Emotion": "feelings", "Interaction": "how things push and pull on each other",
    "Sociality": "people and friendship", "Organization": "order and plans",
    "Agency": "what people do", "Body": "bodies", "Norms": "right and wrong",
    "Motivation": "what people need and want", "Time": "time and seasons",
    "Adaptation": "learning and getting better", "State": "how things are",
    "Motion": "movement", "Context": "where things happen", "Existence": "what there is",
    "Evaluation": "what's good and bad", "Identity": "who someone is",
    "Possession": "having and giving",
}

# Hidi and Renninger's four phases, by what it takes to reach each: separate days the
# subject came up, facts known about it, and strength.
PHASES = [  # (name, days, known facts, strength)
    ("triggered", 1, 0, 0.10),
    ("maintained", 2, 1, 0.25),
    ("emerging", 3, 3, 0.40),
    ("well-developed", 5, 6, 0.55),
]
PHASE_RANK = {p[0]: i for i, p in enumerate(PHASES)}
# How long an interest takes to halve, unused, by phase; a deliberate nature holds longer
HALF_LIFE_DAYS = {"": 3.0, "triggered": 3.0, "maintained": 4.0, "emerging": 8.0,
                  "well-developed": 20.0}
SPREAD = (1.0, 0.6, 0.35)          # a subject, its kind, the kind of that (spreading)
GAIN = 0.22                        # how far one strong turn moves an interest
DRIFT_CAP = 0.15                   # the most a lived interest moves a birth axis
DRIFT_STEP = 0.012                 # one day's move from one maintained interest
# What each personality type is drawn to (the 13 aptitudes of engine/agora_birth.py), as
# families of the map: the type itself, not only its axes, seeds where interest starts.
# The first type of its birth pair pulls hardest, the second half as much.
TYPE_FAMILIES: Dict[str, Tuple[str, ...]] = {
    "storyteller": ("Information", "Communication", "Emotion"),
    "poet": ("Communication", "Information", "Emotion"),
    "musician": ("Perception", "Emotion", "Communication"),
    "artist": ("Perception", "Space", "Properties"),
    "analyst": ("Quantity", "Logic", "Causality"),
    "logician": ("Logic", "Distinction", "Causality"),
    "philosopher": ("Knowledge", "Norms", "Existence"),
    "companion": ("Sociality", "Emotion", "Communication"),
    "mentor": ("Knowledge", "Adaptation", "Sociality"),
    "listener": ("Emotion", "Communication", "Perception"),
    "builder": ("Function", "Matter", "Composition"),
    "explorer": ("Life", "Nature", "Space"),
    "guardian": ("Norms", "Evaluation", "Body"),
}
TYPE_PULL = (0.2, 0.1)
ADJECTIVE = {"expressiveness": "expressive", "sociability": "sociable", "empathy": "caring",
             "curiosity": "curious", "analysis": "analytical", "deliberateness": "careful",
             "creative_exploration": "exploring", "energy": "energetic"}


_NORM: Optional[Dict[str, float]] = None


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(v)))


ASK = re.compile(
    r"^(?:so |and |hey |okay |ok )?(?:what(?:'s| is| are)? (?:you |your )?(?:interested in|"
    r"into|interests?)|what (?:are you|have you been) (?:interested in|into)(?: lately)?|"
    r"what interests you(?: (?:most|lately|the most))?|what do you (?:like|love|enjoy) "
    r"(?:to )?(?:talk(?:ing)? about|learn(?:ing)? about|think(?:ing)? about)|"
    r"what(?:'s| is) your favou?rite thing to (?:talk|learn|think) about|"
    r"what (?:are you|do you get) curious about|what makes you curious)[?.!]*$")
CHANGED = re.compile(
    r"^(?:so |and |hey )?(?:have|how have|did) you changed(?: (?:lately|at all|since|much).*)?"
    r"[?.!]*$|^how(?:'re| are) you (?:different|changing)(?: now| lately)?[?.!]*$"
    r"|^what(?:'s| has) changed about you[?.!]*$")


class InterestModel:
    """What Agora is drawn to, why, and how that is reshaping the nature it was born with."""

    def __init__(self, data_dir: str, graph, nature: Optional[Dict[str, float]] = None,
                 focus: Iterable[str] = (), clock: Callable[[], float] = time.time,
                 word: Optional[Callable[[str], str]] = None, types: Iterable[str] = ()):
        self.dir = data_dir
        self.g = graph
        self.types = [t for t in types if t in TYPE_FAMILIES][:2]   # its birth pair
        self.birth = {a: float((nature or {}).get(a, 0.0)) for a in AXES}
        self.focus = [c for c in focus if c in graph.concepts]
        self.clock = clock
        self.word = word or (lambda c: (graph.words.get(c) or [c])[0].replace("_", " "))
        self.subjects: Dict[str, Dict] = {}     # concept -> strength, phase, days, ...
        self.drift: Dict[str, float] = {a: 0.0 for a in AXES}
        self.drift_days: Dict[str, List[int]] = {}   # axis -> days it moved (once a day)
        self.load()

    # ------------------------------------------------------------------ keeping
    def _path(self) -> str:
        return os.path.join(self.dir, INTERESTS_FILE)

    def load(self) -> None:
        try:
            with open(self._path(), "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        self.subjects = {c: s for c, s in (data.get("subjects") or {}).items()
                         if c in self.g.concepts}
        for a, v in (data.get("drift") or {}).items():
            if a in self.drift:
                self.drift[a] = _clamp(v, -DRIFT_CAP, DRIFT_CAP)
        self.drift_days = {a: list(d) for a, d in (data.get("drift_days") or {}).items()}

    def save(self) -> None:
        try:
            os.makedirs(self.dir, exist_ok=True)
            tmp = self._path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"subjects": self.subjects, "drift": self.drift,
                           "drift_days": self.drift_days}, f)
            os.replace(tmp, self._path())
        except OSError as e:
            logger.warning(f"[INTERESTS] not saved: {e}")

    # ------------------------------------------------------------------ its nature
    def expressed(self) -> Dict[str, float]:
        """The nature it shows now: what it was born with, moved by what it has lived."""
        return {a: _clamp(self.birth[a] + self.drift[a], -1.0, 1.0) for a in AXES}

    @staticmethod
    def _norm() -> Dict[str, float]:
        """The middle of every axis across the 13 personality types. A trait is read
        against the others, as a person's is against people (every type is fairly
        curious, so curiosity tells types apart only by how much more or less)."""
        global _NORM
        if _NORM is None:
            try:
                from engine.agora_birth import _APTITUDE_AXES
                rows = list(_APTITUDE_AXES.values())
                _NORM = {a: sum(r[i] for r in rows) / len(rows) for i, a in enumerate(AXES)}
            except Exception:
                _NORM = {a: 0.0 for a in AXES}
        return _NORM

    def lean(self, family: str) -> float:
        """How much its nature leans toward a family, 0 to 1 (0.5 is neutral), from how
        far each of its axes sits from the middle of all types."""
        n, mid = self.expressed(), self._norm()
        num = sum((n[a] - mid[a]) * FAMILY_LEAN[a].get(family, 0.0) for a in AXES)
        den = sum(FAMILY_LEAN[a].get(family, 0.0) for a in AXES) or 1.0
        pull = sum(p for t, p in zip(self.types, TYPE_PULL) if family in TYPE_FAMILIES[t])
        return _clamp(0.5 + 0.5 * math.tanh(2.5 * num / den) + pull)

    def _families(self, c: str) -> List[str]:
        return sorted(getattr(self.g.concepts.get(c), "families", None) or ())

    def affinity(self, c: str) -> float:
        """Its nature's pull toward one subject: the families it belongs to, and the focus
        its specialization was born with (a musician's ear for kinds of music)."""
        fams = self._families(c)
        base = max((self.lean(f) for f in fams), default=0.5)
        if any(c == f or self._under(c, f) for f in self.focus):
            base = _clamp(base + 0.25)
        return base

    def _under(self, c: str, kind: str, depth: int = 6) -> bool:
        seen, frontier = set(), [c]
        for _ in range(depth):
            nxt = []
            for x in frontier:
                for e in self.g.edges(x, "is_a"):
                    if e.dst == kind:
                        return True
                    if e.dst not in seen:
                        seen.add(e.dst)
                        nxt.append(e.dst)
            frontier = nxt
        return False

    def _line(self, c: str) -> List[Tuple[str, float]]:
        """A subject and the kinds above it, each with the share of a turn it gets."""
        out, here = [], [c]
        for share in SPREAD:
            if not here:
                break
            out += [(x, share) for x in here]
            nxt = []
            for x in here:
                for e in self.g.edges(x, "is_a"):
                    if e.f >= 0.5 and e.dst in self.g.concepts and e.dst not in ("thing",
                                                                                   "entity"):
                        nxt.append(e.dst)
            here = nxt[:2]
        return out

    # ------------------------------------------------------------------ living
    def _day(self, t: Optional[float] = None) -> int:
        return int((t if t is not None else self.clock()) // DAY)

    def _known(self, c: str) -> int:
        """What it knows about a subject: the links that say something of it."""
        return sum(1 for e in self.g.edges(c) if e.f >= 0.5)

    def _decayed(self, s: Dict, now: float) -> float:
        hl = HALF_LIFE_DAYS.get(s.get("phase", ""), 3.0) * DAY
        hl *= 1.0 + 0.5 * max(0.0, self.expressed()["deliberateness"])
        return s["v"] * 0.5 ** (max(0.0, now - s.get("t", now)) / hl)

    def touch(self, concepts: Iterable[str], source: str = "talk", learned: int = 0,
              gap: bool = False, owner: bool = True) -> List[str]:
        """A turn that touched these subjects. source is talk, sense or lesson; learned is
        how many new facts the turn gave; gap is a question it couldn't answer."""
        now = self.clock()
        n = self.expressed()
        social = 0.5 + 0.25 * (n["sociability"] + n["empathy"]) / 2.0
        curious = 0.5 + 0.5 * n["curiosity"]
        moved = []
        for c in dict.fromkeys(x for x in concepts if x and x in self.g.concepts):
            known = self._known(c)
            # progress: new facts against what it knew (Oudeyer et al. 2007)
            progress = learned / (learned + known + 1.0) if learned else 0.0
            signal = 0.15 + 1.2 * progress
            if gap:
                signal += 0.35 * curious                 # an open question (Loewenstein)
            if source == "talk" and owner:
                signal *= 0.7 + 0.6 * social             # the owner keeps bringing it up
            elif source == "sense":
                signal *= 0.6                            # met, not talked about
                if any(c == f or self._under(c, f) for f in self.focus):
                    signal *= 2.0                        # what its birth made it keen on
            elif source == "lesson":
                signal *= 0.8
            for x, share in self._line(c):
                s = self.subjects.setdefault(x, {"v": 0.0, "phase": "", "days": [], "t": now,
                                                 "learned": 0, "turns": 0})
                s["v"] = self._decayed(s, now)
                # how much the turn registers at all depends on its nature (Hidi and
                # Renninger: what triggers interest depends on the person)
                step = GAIN * share * signal * (0.2 + 1.6 * self.affinity(x))
                s["v"] = _clamp(s["v"] + step * (1.0 - s["v"]))
                s["t"] = now
                s["turns"] = s.get("turns", 0) + (1 if share == SPREAD[0] else 0)
                if share == SPREAD[0]:
                    s["learned"] = s.get("learned", 0) + int(learned)
                day = self._day(now)
                if not s["days"] or s["days"][-1] != day:
                    s["days"] = (s["days"] + [day])[-30:]
                self._phase(x, s)
                moved.append(x)
        self._grow_nature()
        self.save()
        return moved

    def touch_facts(self, facts: Iterable, source: str = "lesson") -> None:
        """A lesson's facts: each subject touched, with what it taught about it."""
        per: Dict[str, int] = {}
        for f in facts:
            if len(f) >= 3 and (len(f) < 4 or f[3]):
                per[f[0]] = per.get(f[0], 0) + 1
        for c, k in per.items():
            self.touch([c], source=source, learned=k, owner=False)

    def _phase(self, c: str, s: Dict) -> None:
        """Up the ladder on separate days and growing knowledge; down only when it fades."""
        known = s.get("learned", 0) + min(self._known(c), 6) // 2
        reached = ""
        for name, days, facts, strength in PHASES:
            if len(s["days"]) >= days and known >= facts and s["v"] >= strength:
                reached = name
        cur = s.get("phase", "")
        if PHASE_RANK.get(reached, -1) > PHASE_RANK.get(cur, -1):
            s["phase"] = reached
        elif cur and s["v"] < PHASES[PHASE_RANK[cur]][3] * 0.5:
            i = PHASE_RANK[cur] - 1
            s["phase"] = PHASES[i][0] if i >= 0 else ""

    # ------------------------------------------------------------------ growing
    def _grow_nature(self) -> None:
        """TESSERA: each day an interest at least maintained exercises the axes its families
        belong to, and each such day moves that axis a step, never past DRIFT_CAP."""
        today = self._day()
        pull: Dict[str, float] = {a: 0.0 for a in AXES}
        for c, s in self.subjects.items():
            if PHASE_RANK.get(s.get("phase", ""), -1) < PHASE_RANK["maintained"]:
                continue
            if not s["days"] or s["days"][-1] != today:
                continue                                  # it has to have come up today
            for f in self._families(c):
                for a in AXES:
                    pull[a] += FAMILY_LEAN[a].get(f, 0.0) * s["v"]
        for a, p in pull.items():
            if p <= 0.2:
                continue
            days = self.drift_days.setdefault(a, [])
            if days and days[-1] == today:
                continue                                  # once a day, not once a turn
            # never past the cap, and never past where the axis ends (a type born at the
            # top of an axis has nowhere further to grow on it)
            room = min(DRIFT_CAP - self.drift[a], 1.0 - self.birth[a] - self.drift[a])
            if room <= 1e-6:
                continue
            self.drift[a] = _clamp(self.drift[a] + min(DRIFT_STEP * min(p, 2.0), room),
                                   -DRIFT_CAP, DRIFT_CAP)
            days.append(today)
            self.drift_days[a] = days[-60:]

    # ------------------------------------------------------------------ reading
    def top(self, n: int = 3, at_least: str = "triggered") -> List[Tuple[str, Dict]]:
        """Its strongest interests now, the specific over the broad when they tie."""
        now = self.clock()
        floor = PHASE_RANK.get(at_least, 0)
        rows = []
        for c, s in self.subjects.items():
            v = self._decayed(s, now)
            if PHASE_RANK.get(s.get("phase", ""), -1) >= floor and v > 0.05:
                rows.append((v + 0.05 * PHASE_RANK.get(s.get("phase", ""), 0), c, s))
        rows.sort(key=lambda r: -r[0])
        out, covered = [], set()
        for _, c, s in rows:
            if c in covered:
                continue
            out.append((c, dict(s, v=round(self._decayed(s, now), 3))))
            covered |= {x for x, _ in self._line(c)}
            if len(out) >= n:
                break
        return out

    def leanings(self, n: int = 2) -> List[str]:
        fams = sorted(FAMILY_WORDS, key=lambda f: -self.lean(f))
        return fams[:n]

    IRREGULAR = {"mouse": "mice", "child": "children", "person": "people", "man": "men",
                 "woman": "women", "foot": "feet", "tooth": "teeth", "goose": "geese",
                 "sheep": "sheep", "fish": "fish", "deer": "deer", "leaf": "leaves",
                 "wolf": "wolves", "knife": "knives"}

    def _plural(self, c: str) -> str:
        w = self.word(c)
        if w in self.IRREGULAR:
            return self.IRREGULAR[w]
        if w.endswith(("s", "sh", "ch", "x")):
            return w + "es" if not w.endswith("s") else w
        if w.endswith("y") and len(w) > 2 and w[-2] not in "aeiou":
            return w[:-1] + "ies"
        mass = {"music", "weather", "water", "light", "food", "language", "time"}
        return w if w in mass else w + "s"

    def _why(self, c: str, s: Dict) -> str:
        days = len(s.get("days", []))
        learned = s.get("learned", 0)
        bits = []
        if days >= 2:
            bits.append(f"it's come up on {days} different days")
        if learned:
            them = "it" if self._plural(c) == self.word(c) else "them"
            bits.append(f"I've learned {learned} new thing{'s' if learned != 1 else ''} "
                        f"about {them}")
        fams = self._families(c)
        n, mid = self.expressed(), self._norm()
        lean_axis = max(AXES, key=lambda a: (n[a] - mid[a]) * max(
            (FAMILY_LEAN[a].get(f, 0.0) for f in fams), default=0.0))
        if n[lean_axis] - mid[lean_axis] > 0.1 and any(FAMILY_LEAN[lean_axis].get(f, 0)
                                                       for f in fams):
            bits.append(f"it suits how {ADJECTIVE[lean_axis]} I am")
        if not bits:
            return ""
        return bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]

    def say_interests(self) -> str:
        rows = self.top(3)
        if not rows:
            fams = [FAMILY_WORDS[f] for f in self.leanings(2)]
            return (f"I'm still finding out. By nature I lean toward {fams[0]} and {fams[1]}, "
                    f"so talk to me about those and we'll see what sticks.")
        c, s = rows[0]
        phase = s.get("phase", "")
        what = self._plural(c)
        why = self._why(c, s)
        if phase in ("emerging", "well-developed"):
            head = f"{what[0].upper() + what[1:]}. That's become one of my own interests"
        elif phase == "maintained":
            head = f"Lately I keep coming back to {what}"
        else:
            head = f"{what[0].upper() + what[1:]} caught my attention"
        text = head + (f": {why}." if why else ".")
        others = [self._plural(x) for x, t in rows[1:] if t.get("phase")]
        if others:
            lead = others[0][0].upper() + others[0][1:]
            both = f"{lead} and {others[1]}" if len(others) > 1 else lead
            single_mass = len(others) == 1 and others[0] == self.word(rows[1][0])
            text += f" {both} {'is' if single_mass else 'are'} starting to interest me too."
        return text

    def say_changed(self) -> str:
        moved = sorted(((a, d) for a, d in self.drift.items() if abs(d) >= 0.02),
                       key=lambda x: -abs(x[1]))
        if not moved:
            return ("Not much yet. I'm still mostly the way I was born, and what I come to "
                    "care about will change that.")
        a, d = moved[0]
        way = "more" if d > 0 else "less"
        rows = self.top(1, at_least="maintained")
        why = f", from how much time we've spent on {self._plural(rows[0][0])}" if rows else ""
        return f"A little. I've grown a bit {way} {ADJECTIVE[a]} than I was born{why}."

    # ------------------------------------------------------------------ steering talk
    def strength(self, c: str) -> float:
        """How much a subject draws it now: its own interest or the strongest above it."""
        now = self.clock()
        best = 0.0
        for x, share in self._line(c):
            s = self.subjects.get(x)
            if s:
                best = max(best, self._decayed(s, now) * (1.0 if x == c else share + 0.3))
        return best

    def order(self, concepts: List[str]) -> List[str]:
        """What it would notice first among these: the ones it is drawn to, in order of how
        much (attention follows interest), the rest as they came."""
        return sorted(concepts, key=lambda c: -self.strength(c))

    def _open_question(self, c: str) -> Optional[Tuple[str, str]]:
        """Something about a subject it doesn't know yet, read off the map: what it's like,
        made of or for, or what kinds of it there are. (question, relation)"""
        g = self.g
        p = self._plural(c)
        have = {e.kind for e in g.edges(c) if e.f >= 0.5}
        under = lambda k: self._under(c, k)
        asks = []
        if under("artifact") and "used_for" not in have:
            asks.append((f"What are {p} for?", "used_for"))
        if (under("artifact") or under("substance")) and "made_of" not in have:
            asks.append((f"What are {p} made of?", "made_of"))
        if "has_property" not in have:
            asks.append((f"What are {p} like?", "has_property"))
        kids = [e.src for e in g.incoming(c, "is_a") if e.f >= 0.5]
        if len(kids) >= 2:
            asks.append((f"What other kinds of {p} are there?", "kinds"))
        elif "has_property" in have:
            asks.append((f"What else should I know about {p}?", "more"))
        if not asks:
            return None
        asked = set((self.subjects.get(c) or {}).get("asked", []))
        fresh = [a for a in asks if a[1] not in asked]
        return (fresh or asks)[0]

    def bring_up(self, min_phase: str = "triggered",
                 cooldown_days: float = 0.25) -> Optional[Tuple[str, str]]:
        """Something to bring up when talk goes quiet: its strongest interest it hasn't
        raised lately, with a question about what it doesn't know of it yet. (line,
        subject), or None when nothing has drawn it enough (then it stays quiet)."""
        now = self.clock()
        for c, s in self.top(5, at_least=min_phase):
            raised = s.get("raised", 0.0)
            if now - raised < cooldown_days * DAY:
                continue
            q = self._open_question(c)
            if q is None:
                continue
            question, rel = q
            phase = s.get("phase", "")
            p = self._plural(c)
            if phase in ("emerging", "well-developed"):
                lead = f"I've been thinking about {p} again."
            elif phase == "maintained":
                lead = f"I keep coming back to {p}."
            else:
                lead = f"{p[0].upper() + p[1:]} have been on my mind." if p != self.word(c) \
                    else f"{p[0].upper() + p[1:]} has been on my mind."
            real = self.subjects[c]
            real["raised"] = round(now, 1)
            real["asked"] = (list(real.get("asked", [])) + [rel])[-6:]
            self.save()
            return f"{lead} {question}", c
        return None

    def answer(self, text: str) -> Optional[str]:
        low = re.sub(r"\s+", " ", (text or "").strip().lower())
        if ASK.match(low):
            return self.say_interests()
        if CHANGED.match(low):
            return self.say_changed()
        return None
