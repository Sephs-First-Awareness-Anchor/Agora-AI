#!/usr/bin/env python3
"""
Agora reasoning: many ways to reason, chosen and stacked, grown into a starting map
===================================================================================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Dec 11 direction: flip the usual approach. Don't fill Agora with
data and let it predict; give it many reasoning mechanisms that work across
every input (talk, sight, hearing, music), let it choose which track to
follow and combine them - "reasons on reasons on reasons". Then grow a map
of how well each track works, offline, through simulated conversations,
and ship that map as the base every Agora starts from, so no Agora learns
to reason from scratch. "We're working from reasoning rather than response."

Where the ideas come from, and what is ours:
  - Beliefs carry evidence, not certainty (NARS, Pei Wang): frequency and
    confidence from positive and total evidence, revised as evidence comes
    in. Deduction, induction, abduction and analogy use NAL-style truth
    functions, so a long chain is always weaker than its links.
  - One shared board every track reads from and writes to (the blackboard
    design of Hearsay-II): a track's conclusion is a belief the next track
    can reason on. That is the stacking.
  - Many small competing reasoners with urgency (Hofstadter's Copycat):
    every turn the chooser runs only some tracks, the promising ones.
  - Which track to trust is learned from how it paid off, per situation
    (Lieder & Griffiths, "Strategy selection as rational metareasoning",
    2017): each track keeps a success record by context, sampled each turn
    (Thompson sampling) so weaker tracks still get tried now and then.
  - Ours: track-pair trust ("abduction then deduction pays off"), trust per
    relation ("names never generalize to a kind"), and the shipped map that
    holds all of it, tilted at birth by each Agora's traits.

The map holds reasoning settings only, never facts about anyone.
"""

from __future__ import annotations

import json
import logging
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

K_EVIDENCE = 1.0            # NARS evidential horizon: c = w / (w + k)
MAX_DEPTH = 3               # reasons on reasons on reasons, and no further
REPEAT_WINDOW = 200         # turns before the same conclusion may be raised again
MAP_VERSION = "reasoning-map-v1"
DEFAULT_MAP_PATH = Path(__file__).resolve().parent / "data" / "reasoning_map.json"

TRACKS = ("deduction", "induction", "abduction", "analogy", "together",
          "before_after", "conflict", "needs", "gaps")

# Relations where one value replaces another: a new one is a change.
FUNCTIONAL = frozenset(["name", "lives", "works"])
# Kinds whose members usually have a name worth knowing.
NAMED_KINDS = frozenset(
    "sister brother mom mother dad father wife husband son daughter friend boss "
    "girlfriend boyfriend partner cousin aunt uncle grandma grandpa niece nephew "
    "dog cat puppy kitten pet bird horse fish rabbit roommate".split())
# Owner states that mean a hard moment, and ones that mean it eased.
LOW_STATES = frozenset("tired sad stressed exhausted rough upset lonely angry worried anxious down".split())
EASED_STATES = frozenset("calm relaxed better happy good rested okay".split())

# Birth traits (agora_birth.AXES) that tilt which tracks an Agora favours.
TRAIT_TILT = {
    "deduction": ("analysis", "deliberateness"),
    "induction": ("analysis", "curiosity"),
    "abduction": ("creative_exploration", "curiosity"),
    "analogy": ("creative_exploration", "expressiveness"),
    "together": ("sociability", "expressiveness"),
    "before_after": ("deliberateness", "analysis"),
    "conflict": ("deliberateness", "analysis"),
    "needs": ("empathy", "sociability"),
    "gaps": ("curiosity", "sociability"),
}


# ----------------------------------------------------------------------
# Truth values (NAL style)
# ----------------------------------------------------------------------
def _c_from_w(w: float) -> float:
    return w / (w + K_EVIDENCE) if w > 0 else 0.0


def _w_from_c(c: float) -> float:
    c = min(c, 0.99)
    return K_EVIDENCE * c / (1.0 - c)


def deduction_tv(f1, c1, f2, c2):
    f = f1 * f2
    return f, f1 * f2 * c1 * c2


def induction_tv(f1, c1, f2, c2):
    # From "A is a B" (f1,c1) and "A does C" (f2,c2): "B does C" gets f2,
    # with only as much evidence as one instance can give.
    return f2, _c_from_w(f1 * c1 * c2)


def abduction_tv(f1, c1, f2, c2):
    # From "X does C" (f1,c1) and "B does C" (f2,c2): "X is a B".
    return f1, _c_from_w(f2 * c1 * c2)


def analogy_tv(f1, c1, sim, csim):
    return f1 * sim, f1 * sim * c1 * csim


# ----------------------------------------------------------------------
# Beliefs and conclusions
# ----------------------------------------------------------------------
@dataclass
class Belief:
    s: str
    r: str
    o: str
    pos: float = 0.0
    total: float = 0.0
    derived: bool = False
    track: str = ""
    premises: Tuple[str, ...] = ()
    depth: int = 0
    context: str = ""
    turn: int = 0
    settled: bool = False       # its track was already credited for it

    @property
    def key(self) -> str:
        return f"{self.s}|{self.r}|{self.o}"

    @property
    def f(self) -> float:
        return self.pos / self.total if self.total else 0.5

    @property
    def c(self) -> float:
        return _c_from_w(self.total)

    def add(self, positive: bool, weight: float = 1.0):
        self.total += weight
        if positive:
            self.pos += weight

    def to_dict(self):
        return {"s": self.s, "r": self.r, "o": self.o, "pos": round(self.pos, 4),
                "total": round(self.total, 4), "derived": self.derived, "track": self.track,
                "premises": list(self.premises), "depth": self.depth,
                "context": self.context, "turn": self.turn, "settled": self.settled}

    @classmethod
    def from_dict(cls, d):
        b = cls(d["s"], d["r"], d["o"], d.get("pos", 0.0), d.get("total", 0.0),
                d.get("derived", False), d.get("track", ""), tuple(d.get("premises", ())),
                d.get("depth", 0), d.get("context", ""), d.get("turn", 0), d.get("settled", False))
        return b


@dataclass
class Conclusion:
    """Something a track worked out this turn, ready to be said or asked."""
    track: str
    s: str
    r: str
    o: str
    f: float
    c: float
    depth: int
    premises: Tuple[str, ...] = ()
    chain: Tuple[str, ...] = ()           # tracks along the way, oldest first
    kind: str = "claim"                   # claim | question | suggest | conflict | gap
    score: float = 0.0
    extra: Dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.s}|{self.r}|{self.o}"


# ----------------------------------------------------------------------
# The map: reasoning settings grown offline, shipped as every Agora's base
# ----------------------------------------------------------------------
class ReasoningMap:
    """Track trust by situation, track-pair trust, trust per relation, thresholds."""

    def __init__(self, data: Optional[dict] = None):
        data = data or {}
        self.version = data.get("version", MAP_VERSION)
        self.tracks: Dict[str, Dict[str, List[float]]] = {
            t: {k: list(v) for k, v in (data.get("tracks", {}).get(t) or {}).items()} for t in TRACKS}
        for t in TRACKS:
            self.tracks[t].setdefault("*", [1.0, 1.0])
        self.pairs: Dict[str, List[float]] = {k: list(v) for k, v in data.get("pairs", {}).items()}
        self.relations: Dict[str, List[float]] = {k: list(v) for k, v in data.get("relations", {}).items()}
        self.claim_threshold = float(data.get("claim_threshold", 0.6))   # sure enough to say
        self.ask_floor = float(data.get("ask_floor", 0.25))              # sure enough to ask
        self.explore = float(data.get("explore", 0.08))                  # ask a long shot now and then
        self.rounds = list(data.get("rounds", []))          # how the scores moved in training
        self.evaluation = dict(data.get("evaluation", {}))  # blank vs grown on unseen owners

    # Beta(success+1, failure+1) mean with a fallback to the track's overall record
    @staticmethod
    def _mean(sf: Sequence[float]) -> float:
        return (sf[0] + 1.0) / (sf[0] + sf[1] + 2.0)

    def trust(self, track: str, context: str = "*") -> float:
        row = self.tracks[track]
        if context in row and sum(row[context]) >= 2:
            return self._mean(row[context])
        return self._mean(row["*"])

    def sample(self, track: str, context: str, rng: random.Random) -> float:
        row = self.tracks[track]
        sf = row.get(context) if context in row and sum(row[context]) >= 2 else row["*"]
        return rng.betavariate(sf[0] + 1.0, sf[1] + 1.0)

    def pair_trust(self, first: str, then: str) -> float:
        sf = self.pairs.get(f"{first}>{then}")
        return self._mean(sf) if sf else 0.5

    def relation_trust(self, track: str, relation: str) -> float:
        sf = self.relations.get(f"{track}|{relation}")
        return self._mean(sf) if sf else 0.5

    def credit(self, conclusion_tracks: Sequence[str], relation: str, context: str,
               success: bool, weight: float = 1.0):
        """A conclusion was proved right or wrong: every track on its path learns."""
        idx = 0 if success else 1
        for t in dict.fromkeys(conclusion_tracks):
            if t not in self.tracks:
                continue
            for ctx in ("*", context):
                row = self.tracks[t].setdefault(ctx, [0.0, 0.0])
                row[idx] += weight
            rel = self.relations.setdefault(f"{t}|{relation}", [0.0, 0.0])
            rel[idx] += weight
        for a, b in zip(conclusion_tracks, conclusion_tracks[1:]):
            row = self.pairs.setdefault(f"{a}>{b}", [0.0, 0.0])
            row[idx] += weight

    def tilted(self, traits: Optional[Dict[str, float]]) -> "ReasoningMap":
        """A copy leaning toward the tracks this Agora's birth traits favour."""
        copy = ReasoningMap(self.to_dict())
        if not traits:
            return copy
        for t, axes in TRAIT_TILT.items():
            lean = sum(float(traits.get(a, 0.0)) for a in axes) / len(axes)
            # A lean is a nudge worth a few experiences, never a verdict.
            row = copy.tracks[t]["*"]
            row[0] += max(0.0, lean) * 2.0
            row[1] += max(0.0, -lean) * 2.0
        return copy

    def to_dict(self) -> dict:
        r4 = lambda v: [round(x, 3) for x in v]
        return {"version": self.version,
                "tracks": {t: {k: r4(v) for k, v in row.items()} for t, row in self.tracks.items()},
                "pairs": {k: r4(v) for k, v in self.pairs.items()},
                "relations": {k: r4(v) for k, v in self.relations.items()},
                "claim_threshold": round(self.claim_threshold, 3),
                "ask_floor": round(self.ask_floor, 3), "explore": round(self.explore, 3),
                "rounds": self.rounds, "evaluation": self.evaluation}

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "ReasoningMap":
        path = Path(path) if path else DEFAULT_MAP_PATH
        try:
            return cls(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return cls()

    def save(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=1, sort_keys=True), encoding="utf-8")


# ----------------------------------------------------------------------
# The reasoner: the shared board and the tracks
# ----------------------------------------------------------------------
class Reasoner:
    """Beliefs from every sense on one board; tracks chosen, run and stacked."""

    def __init__(self, rmap: Optional[ReasoningMap] = None, rng: Optional[random.Random] = None,
                 budget: int = 6, storage: Optional[Path] = None):
        self.map = rmap or ReasoningMap.load()
        self.rng = rng or random.Random()
        self.budget = budget                          # tracks run per turn
        self.storage = Path(storage) if storage else None
        self.beliefs: Dict[str, Belief] = {}
        self.kinds: Dict[str, str] = {}               # term -> "kind" | "thing" (named)
        self.turn = 0
        self.context = "talk|news|even"
        self.turn_terms: List[str] = []
        self.prev_terms: List[str] = []
        self.pair_counts: Dict[str, float] = {}       # "a&b" co-occurrence
        self.term_counts: Dict[str, float] = {}
        self.seq_counts: Dict[str, float] = {}        # "a>b" a then b
        self.turns_seen = 0
        self.state: Dict[str, float] = {}             # owner states this turn
        self.asked: Dict[str, int] = {}               # conclusion key -> turn asked
        self.claimed: set = set()                     # what it has already said outright
        self.pending: Optional[Conclusion] = None     # the question awaiting a yes or no
        self.last_ran: List[str] = []
        self.stats = {"claims": 0, "questions": 0, "confirmed": 0, "denied": 0}
        self._load()

    # ------------------------------------------------------------------
    # Writing to the board
    # ------------------------------------------------------------------
    def begin_turn(self, modality: str = "talk", turn_kind: str = "news", mood: str = "even"):
        """A new moment: what it notices next is reasoned about in this situation."""
        self.turn += 1
        self.prev_terms, self.turn_terms = self.turn_terms, []
        self.state = {}
        self.context = f"{modality}|{turn_kind}|{mood}"

    def note_kind(self, term: str, is_kind: bool):
        """Kinds ("dog") generalize; named things ("Deeni") are instances."""
        if term and (is_kind or term not in self.kinds):
            self.kinds[term] = "kind" if is_kind else "thing"

    def observe(self, s: str, r: str, o: str, positive: bool = True, weight: float = 1.0,
                modality: str = "talk"):
        """Evidence from talk, sight or hearing. Settles any guess it bears on."""
        if not s or not r or not o:
            return
        key = f"{s}|{r}|{o}"
        b = self.beliefs.get(key)
        if b is None:
            b = self.beliefs[key] = Belief(s, r, o, turn=self.turn)
        if b.derived and not b.settled:
            # It had reasoned its way here before being told: that track paid off (or not).
            self._settle(b, positive)
        b.derived = False                             # told or shown: now it knows first-hand
        b.add(positive, weight)
        b.turn = self.turn
        if r in FUNCTIONAL and positive:
            for other in list(self.beliefs.values()):
                if other.s == s and other.r == r and other.o != o and other.f > 0.5:
                    if other.derived and not other.settled:
                        self._settle(other, False)
                    other.add(False, weight * 0.5)   # weakened, kept for the conflict track
        if r == "is_a":
            self.note_kind(o, True)
            self.note_kind(s, False)
        self._touch(s)
        self._touch(o)

    def observe_term(self, term: str):
        """Something present now (seen, heard, said): feeds together and before-after."""
        self._touch(term)

    def observe_state(self, state: str, strength: float = 1.0):
        """How the owner is: "tired", "calm"."""
        self.state[state] = strength
        self._touch("state:" + state)

    def _touch(self, term: str):
        if term and term not in self.turn_terms:
            self.turn_terms.append(term)

    def end_turn(self):
        """Count what turned up together and what followed what."""
        terms = [t for t in self.turn_terms if not t.startswith("user")]
        self.turns_seen += 1
        for t in terms:
            self.term_counts[t] = self.term_counts.get(t, 0) + 1
        for i, a in enumerate(terms):
            for b in terms[i + 1:]:
                k = "&".join(sorted((a, b)))
                self.pair_counts[k] = self.pair_counts.get(k, 0) + 1
        for a in self.prev_terms:
            for b in terms:
                if a != b and b.startswith("state:"):
                    k = f"{a}>{b}"
                    self.seq_counts[k] = self.seq_counts.get(k, 0) + 1

    # ------------------------------------------------------------------
    # Credit
    # ------------------------------------------------------------------
    def _chain_of(self, b: Belief, depth: int = 0) -> List[str]:
        if not b.derived or depth > MAX_DEPTH:
            return []
        chain: List[str] = []
        for p in b.premises:
            pb = self.beliefs.get(p)
            if pb is not None:
                for t in self._chain_of(pb, depth + 1):
                    if t not in chain:
                        chain.append(t)
        chain.append(b.track)
        return chain

    def _settle(self, b: Belief, success: bool):
        b.settled = True
        self.map.credit(self._chain_of(b), b.r, b.context or self.context, success)
        self.stats["confirmed" if success else "denied"] += 1

    def answer(self, yes: Optional[bool], told: Optional[Tuple[str, str, str]] = None):
        """The owner's reply to its last question: a yes, a no, or the missing piece."""
        c = self.pending
        self.pending = None
        if c is None:
            return
        if c.kind == "gap" and told:
            self.observe(*told)
            self.map.credit(["gaps"], c.r, self.context, True)
            return
        if yes is None:
            return
        if c.kind in ("question", "claim"):
            b = self.beliefs.get(c.key)
            if b is not None and b.derived and not b.settled:
                self._settle(b, yes)
            self.observe(c.s, c.r, c.o, positive=yes)
        elif c.kind == "conflict":
            # "Did that change?" - yes keeps the new value, no restores the old.
            self.map.credit(["conflict"], c.r, self.context, True)
            if not yes and c.extra.get("old"):
                self.observe(c.s, c.r, c.extra["old"])
        elif c.kind == "suggest":
            self.map.credit(c.chain or ("needs",), c.r, self.context, yes)

    # ------------------------------------------------------------------
    # Reading the board
    # ------------------------------------------------------------------
    def _known(self, min_c: float = 0.2) -> List[Belief]:
        return [b for b in self.beliefs.values() if b.c >= min_c and b.f > 0.5]

    def _is_kind(self, term: str) -> bool:
        return self.kinds.get(term) == "kind"

    def _post(self, out: List[Conclusion], track: str, s: str, r: str, o: str,
              f: float, c: float, premises: Sequence[Belief], kind: str = "claim", **extra):
        if not s or not o or s == o or c <= 0.01:
            return
        depth = max((p.depth for p in premises), default=0) + 1
        if depth > MAX_DEPTH:
            return
        chain: List[str] = []
        for p in premises:
            for t in self._chain_of(p):
                if t not in chain:
                    chain.append(t)
        chain.append(track)
        out.append(Conclusion(track, s, r, o, f, c, depth, tuple(p.key for p in premises),
                              tuple(chain), kind, extra={k: str(v) for k, v in extra.items()}))

    def _focus(self) -> set:
        return set(self.turn_terms)

    def run_deduction(self, focus):
        out = []
        known = self._known()
        by_s: Dict[str, List[Belief]] = {}
        for b in known:
            by_s.setdefault(b.s, []).append(b)
        for a in known:
            if a.r != "is_a" or (a.s not in focus and a.o not in focus):
                continue
            for b in by_s.get(a.o, []):
                if b.r in FUNCTIONAL or b.o == a.s:
                    continue
                f, c = deduction_tv(a.f, a.c, b.f, b.c)
                self._post(out, "deduction", a.s, b.r, b.o, f, c, (a, b))
        return out

    def run_induction(self, focus):
        """From members to their kind, pooling every member it knows (NAL revision).

        "B does C" gets f = members that do C / members it knows anything of
        that kind about, so one barking dog makes "dogs bark" a hunch, and
        five animals of which two bark keeps "animals bark" low. What belongs
        to one subject (a name, a home) is never generalized."""
        out = []
        known = self._known()
        members: Dict[str, List[Belief]] = {}
        for a in known:
            if a.r == "is_a" and self._is_kind(a.o) and a.s != a.o:
                members.setdefault(a.o, []).append(a)
        facts: Dict[str, Dict[str, Dict[str, Belief]]] = {}
        for b in known:
            if b.r == "is_a" or b.r in FUNCTIONAL or b.derived and b.track == "deduction":
                continue
            facts.setdefault(b.s, {}).setdefault(b.r, {})[b.o] = b
        for kind, links in members.items():
            if kind not in focus and not any(a.s in focus for a in links):
                continue
            # Members of one sub-kind are one piece of evidence about the
            # wider kind: two barking dogs say nothing new about animals.
            groups: Dict[str, List[Belief]] = {}
            for a in links:
                sub = None
                for g in known:
                    if (g.s == a.s and g.r == "is_a" and g.o != kind and self._is_kind(g.o)
                            and any(x.s == g.o and x.o == kind for x in links)):
                        sub = g.o
                        break
                groups.setdefault(sub or a.s, []).append(a)
            by_rel: Dict[str, Dict[str, Dict[str, Tuple[Belief, Belief]]]] = {}
            for g, group in groups.items():
                for a in group:
                    for r, objs in facts.get(a.s, {}).items():
                        row = by_rel.setdefault(r, {}).setdefault(g, {})
                        for o, b in objs.items():
                            row.setdefault(o, (a, b))
            for r, per_group in by_rel.items():
                seen = len(per_group)
                values = sorted({o for objs in per_group.values() for o in objs})
                for o in values:
                    having = [objs[o] for objs in per_group.values() if o in objs]
                    f = len(having) / seen
                    w = sum(a.f * a.c * b.c for a, b in having) + 0.5 * (seen - len(having))
                    a0, b0 = having[0]
                    self._post(out, "induction", kind, r, o, f, _c_from_w(w), (a0, b0),
                               groups=len(having), of=seen)
        return out

    def run_abduction(self, focus):
        out = []
        known = self._known()
        kind_props = [b for b in known if self._is_kind(b.s) and b.r != "is_a"]
        for x in known:
            if x.r == "is_a" or self._is_kind(x.s) or x.s not in focus or x.s.startswith("user"):
                continue
            for k in kind_props:
                if k.r != x.r or k.o != x.o or k.s == x.s:
                    continue
                if any(b.s == x.s and b.r == "is_a" and b.f > 0.5 for b in self.beliefs.values()
                       if not b.derived):
                    continue                          # it was already told what x is
                f, c = abduction_tv(x.f, x.c, k.f, k.c)
                self._post(out, "abduction", x.s, "is_a", k.s, f, c, (x, k))
        return out

    def run_analogy(self, focus):
        out = []
        known = [b for b in self._known() if not self._is_kind(b.s) and not b.s.startswith("user")]
        props: Dict[str, Dict[Tuple[str, str], Belief]] = {}
        for b in known:
            if b.r in FUNCTIONAL:
                continue
            props.setdefault(b.s, {})[(b.r, b.o)] = b
        for x in sorted(focus):
            px = props.get(x)
            if not px:
                continue
            for y, py in props.items():
                if y == x:
                    continue
                shared = set(px) & set(py)
                if len(shared) < 2:
                    continue
                sim = len(shared) / len(set(px) | set(py))
                for (r, o), b in py.items():
                    if (r, o) in px:
                        continue
                    f, c = analogy_tv(b.f, b.c, sim, 0.8)
                    self._post(out, "analogy", x, r, o, f, c, (b,) + tuple(py[k] for k in sorted(shared)[:1]),
                               like=y)
        return out

    def run_together(self, focus):
        out = []
        n = max(1, self.turns_seen)
        for k, count in self.pair_counts.items():
            if count < 2:
                continue
            a, b = k.split("&")
            if a not in focus and b not in focus:
                continue
            lift = (count / n) / max(1e-6, (self.term_counts.get(a, 1) / n) * (self.term_counts.get(b, 1) / n))
            if lift < 1.5:
                continue
            f = min(1.0, count / max(self.term_counts.get(a, 1), self.term_counts.get(b, 1)))
            self._post(out, "together", a, "with", b, f, _c_from_w(count * 0.5), ())
        return out

    def run_before_after(self, focus):
        out = []
        for k, count in self.seq_counts.items():
            if count < 2:
                continue
            a, b = k.split(">")
            if a not in focus and b not in focus:
                continue
            f = min(1.0, count / max(1, self.term_counts.get(a, 1)))
            if f < 0.5:
                continue
            self._post(out, "before_after", a, "then", b, f, _c_from_w(count * 0.5), ())
        return out

    def run_conflict(self, focus):
        out = []
        for b in self.beliefs.values():
            if b.r not in FUNCTIONAL or b.s not in focus or b.derived:
                continue
            for other in self.beliefs.values():
                if (other.s == b.s and other.r == b.r and other.o != b.o and not other.derived
                        and other.pos > 0 and b.f > 0.5 and b.turn == self.turn and other.turn < self.turn):
                    self._post(out, "conflict", b.s, b.r, b.o, b.f, b.c, (b, other),
                               kind="conflict", old=other.o)
                    break
        return out

    def run_needs(self, focus):
        out = []
        low = [s for s in self.state if s in LOW_STATES]
        if not low:
            return out
        for b in self._known(0.1):
            # Told it helps, or reasoned it: "music then state:calm".
            helps = (b.r == "helps" and b.o in EASED_STATES) or \
                    (b.r == "then" and b.o.startswith("state:") and b.o[6:] in EASED_STATES)
            if helps and b.s != "user":
                self._post(out, "needs", "user", "try", b.s, b.f, b.c * 0.9, (b,),
                           kind="suggest", eases=b.o.replace("state:", ""))
        return out

    def run_gaps(self, focus):
        out = []
        for term in sorted(focus):
            if self._is_kind(term) or term.startswith(("user", "state:")):
                continue
            kinds = [b.o for b in self.beliefs.values() if b.s == term and b.r == "is_a" and b.f > 0.5]
            has_name = any(b.s == term and b.r == "name" for b in self.beliefs.values())
            if kinds and any(k in NAMED_KINDS for k in kinds) and not has_name and term.startswith("my:"):
                self._post(out, "gaps", term, "name", "?", 1.0, 0.9, (), kind="gap")
            elif not kinds and self.kinds.get(term) == "thing":
                self._post(out, "gaps", term, "is_a", "?", 1.0, 0.9, (), kind="gap")
        return out

    # ------------------------------------------------------------------
    # Choosing, stacking, speaking
    # ------------------------------------------------------------------
    def choose_tracks(self) -> List[str]:
        """Thompson sampling over each track's record in this situation."""
        scored = [(self.map.sample(t, self.context, self.rng), t) for t in TRACKS]
        scored.sort(reverse=True)
        self.last_ran = [t for _, t in scored[:self.budget]]
        return self.last_ran

    def think(self) -> List[Conclusion]:
        """Run the chosen tracks; their conclusions go back on the board for the next pass."""
        focus = self._focus()
        chosen = self.choose_tracks()
        found: Dict[str, Conclusion] = {}
        for _pass in range(MAX_DEPTH):
            new = []
            for t in chosen:
                for c in getattr(self, "run_" + t)(focus):
                    if c.key in found:
                        continue
                    if c.key in self.claimed or self.turn - self.asked.get(c.key, -10 ** 6) < REPEAT_WINDOW:
                        continue                      # already said, or asked lately: don't repeat it
                    existing = self.beliefs.get(c.key)
                    if existing is not None and not existing.derived and c.kind == "claim":
                        continue                      # it already knows this first-hand
                    if existing is not None and existing.derived and existing.c >= c.c:
                        found[c.key] = c              # already on the board: may be said, not re-posted
                        continue
                    new.append(c)
                    found[c.key] = c
            if not new:
                break
            for c in new:                             # on the board: the next pass reasons on it
                if c.kind == "claim":
                    b = Belief(c.s, c.r, c.o, derived=True, track=c.track, premises=c.premises,
                               depth=c.depth, context=self.context, turn=self.turn)
                    b.total = _w_from_c(c.c)
                    b.pos = b.total * c.f
                    self.beliefs[c.key] = b
                    focus.add(c.s)
        for c in found.values():
            c.score = self.estimate(c)
        return sorted(found.values(), key=lambda c: -c.score)

    def estimate(self, c: Conclusion) -> float:
        """How likely this conclusion is right, from the map's record.

        The final track's record on this relation, the conclusion's own
        strength, and how well each step of its chain has followed the one
        before it."""
        rt = self.map.relation_trust(c.track, c.r)
        ctx = self.map.trust(c.track, self.context) / max(0.05, self.map.trust(c.track))
        pair = 1.0
        for a, b in zip(c.chain, c.chain[1:]):
            pair *= 0.5 + self.map.pair_trust(a, b)
        return max(0.0, min(1.0, rt * min(1.25, ctx) * c.f * (0.5 + 0.5 * c.c) * min(1.0, pair)))

    def decide(self, c: Conclusion) -> str:
        """Claim it, ask it, or keep quiet: the map's thresholds set the lines."""
        if c.kind in ("conflict", "gap"):
            return c.kind
        p = c.score or self.estimate(c)
        if c.kind == "suggest":
            return "suggest" if p >= self.map.ask_floor else "quiet"
        if p >= self.map.claim_threshold:
            return "claim"
        # A long shot is asked now and then; the more often it has been told
        # no, the less it gambles.
        gamble = self.map.explore / (1.0 + self.stats["denied"] / 10.0)
        if p >= self.map.ask_floor or self.rng.random() < gamble:
            return "question"                         # an unsure hunch is asked, not said
        return "quiet"

    def speak(self, c: Conclusion) -> str:
        mode = self.decide(c)
        if mode == "quiet":
            return mode
        c.kind = mode if mode in ("claim", "question") else c.kind
        self.asked[c.key] = self.turn
        if mode == "claim":
            self.claimed.add(c.key)
        self.stats["claims" if mode == "claim" else "questions"] += 1
        if mode != "claim":
            self.pending = c
        return mode

    # ------------------------------------------------------------------
    # Persistence (an owner's Agora keeps learning on top of the base map)
    # ------------------------------------------------------------------
    FILE_NAME = "reasoning.json"

    def _path(self) -> Optional[Path]:
        return self.storage / self.FILE_NAME if self.storage else None

    def _load(self):
        path = self._path()
        if not path or not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.map = ReasoningMap(data.get("map")) if data.get("map") else self.map
        self.beliefs = {k: Belief.from_dict(v) for k, v in data.get("beliefs", {}).items()}
        self.kinds = dict(data.get("kinds", {}))
        self.turn = int(data.get("turn", 0))
        self.pair_counts = dict(data.get("pair_counts", {}))
        self.term_counts = dict(data.get("term_counts", {}))
        self.seq_counts = dict(data.get("seq_counts", {}))
        self.turns_seen = int(data.get("turns_seen", 0))
        self.asked = dict(data.get("asked", {}))
        self.claimed = set(data.get("claimed", []))

    def save(self):
        path = self._path()
        if not path:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({
                "map": self.map.to_dict(), "beliefs": {k: b.to_dict() for k, b in self.beliefs.items()},
                "kinds": self.kinds, "turn": self.turn, "pair_counts": self.pair_counts,
                "term_counts": self.term_counts, "seq_counts": self.seq_counts,
                "turns_seen": self.turns_seen, "asked": dict(list(self.asked.items())[-300:]),
                "claimed": sorted(self.claimed)[-500:],
            }), encoding="utf-8")
            tmp.replace(path)
        except OSError as e:
            logger.debug(f"[REASONING] could not save: {e}")
