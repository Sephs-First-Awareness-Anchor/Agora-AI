#!/usr/bin/env python3
"""
Agora reasoning simulator: simulated owners that train and score the reasoning map
==================================================================================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Dec 11 call: test by "trying interactions, conversating, seeing how it
responds, testing that response... it keeps adjusting its parameters until
they get it right. Sort of like that, but we're working from reasoning
rather than response."

Each simulated owner lives in a hidden world: pets of different kinds,
family who live somewhere (and sometimes move), hobbies that belong to one
person, and habits (music calms them, traffic stresses them). The owner
talks and the room is seen and heard; Agora's reasoner picks its tracks,
stacks them, and either claims or asks. The owner answers only from the
hidden world, the way a person would: "yes", "no", or nothing.

Every conclusion is scored against the hidden world, and the credit flows
into the shared reasoning map. Round after round the map's track trust,
track-pair trust, trust per relation and claim threshold settle. The
settled map is frozen and shipped as every Agora's starting base.

Nothing in a world is written into the map: worlds are drawn fresh each
time, so only how to reason carries over, never who owns a dog.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from .agora_reasoning import (EASED_STATES, LOW_STATES, Conclusion, Reasoner,
                              ReasoningMap)

# Kind-level behaviour: true of nearly every member (each world adds exceptions).
KIND_BEHAVIOUR = {
    "dog": ["bark", "fetch", "wag"],
    "cat": ["meow", "purr", "climb"],
    "bird": ["chirp", "fly", "sing"],
    "fish": ["swim", "bubble"],
    "rabbit": ["hop", "nibble"],
    "horse": ["neigh", "gallop"],
}
# Things every animal does: shared, so they make look-alikes that mislead.
ANIMAL_COMMON = ["eat", "sleep"]
PEOPLE_KINDS = ["sister", "brother", "cousin", "friend", "aunt"]
HOBBIES = ["painting", "soccer", "chess", "cooking", "hiking", "gaming", "knitting", "baking"]
PLACES = ["dayton", "troy", "piqua", "columbus", "sidney", "tipp", "vandalia", "xenia"]
PET_NAMES = ["deeni", "max", "bella", "rocky", "luna", "milo", "coco", "zeus", "nala",
             "ollie", "pepper", "biscuit", "shadow", "ginger", "rex", "sunny"]
PEOPLE_NAMES = ["kayla", "devlin", "tasha", "marcus", "jada", "leo", "nina", "omar",
                "rosa", "terrell", "ivy", "andre"]
EASERS = ["music", "walk", "tea", "reading", "bath"]
STRESSORS = ["traffic", "news", "bills", "deadline"]


@dataclass
class World:
    """One simulated owner's hidden truth."""
    pets: Dict[str, str] = field(default_factory=dict)            # term -> kind
    pet_names: Dict[str, str] = field(default_factory=dict)       # "my:dog" -> name
    strays: Dict[str, str] = field(default_factory=dict)          # named animals it isn't told about
    behaviour: Dict[str, Set[str]] = field(default_factory=dict)  # term -> verbs
    people: Dict[str, str] = field(default_factory=dict)          # "my:sister" -> kind
    person_names: Dict[str, str] = field(default_factory=dict)
    lives: Dict[str, str] = field(default_factory=dict)
    hobby: Dict[str, str] = field(default_factory=dict)
    easers: Set[str] = field(default_factory=set)
    stressors: Set[str] = field(default_factory=set)

    @classmethod
    def draw(cls, rng: random.Random) -> "World":
        w = cls()
        names = rng.sample(PET_NAMES, 6)
        for i, kind in enumerate(rng.sample(list(KIND_BEHAVIOUR), 2)):
            term = f"my:{kind}"
            w.pets[term] = kind
            w.pet_names[term] = names[i]
        for name in names[2:5]:
            w.strays[name] = rng.choice(list(KIND_BEHAVIOUR))
        for term, kind in list(w.pets.items()) + list(w.strays.items()):
            verbs = set(KIND_BEHAVIOUR[kind]) | set(ANIMAL_COMMON)
            # About one member in ten breaks a kind's habit.
            for v in KIND_BEHAVIOUR[kind]:
                if rng.random() < 0.1:
                    verbs.discard(v)
            w.behaviour[term] = verbs
        pnames = rng.sample(PEOPLE_NAMES, 3)
        for i, kind in enumerate(rng.sample(PEOPLE_KINDS, 3)):
            term = f"my:{kind}"
            w.people[term] = kind
            w.person_names[term] = pnames[i]
            w.lives[term] = rng.choice(PLACES)
            w.hobby[term] = rng.choice(HOBBIES)
        w.easers = set(rng.sample(EASERS, 2))
        w.stressors = set(rng.sample(STRESSORS, 2))
        return w

    def kind_of(self, term: str) -> Optional[str]:
        return self.pets.get(term) or self.strays.get(term) or self.people.get(term)

    def truth(self, s: str, r: str, o: str) -> Optional[bool]:
        """Is this so in the hidden world? None when the world doesn't say."""
        kinds_animal = set(KIND_BEHAVIOUR)
        if r == "is_a":
            if s in kinds_animal:
                return o == "animal"
            if s in PEOPLE_KINDS:
                return o == "person"
            k = self.kind_of(s)
            if k is None:
                return None
            return o == k or (o == "animal" and k in kinds_animal) or (o == "person" and k in PEOPLE_KINDS)
        if r == "does":
            if s in kinds_animal:
                return o in KIND_BEHAVIOUR[s] or o in ANIMAL_COMMON
            if s == "animal":
                return o in ANIMAL_COMMON
            if s in PEOPLE_KINDS or s == "person":
                return False
            if s in self.behaviour:
                return o in self.behaviour[s]
            return None
        if r == "likes":
            if s in self.hobby:
                return self.hobby[s] == o
            if s in PEOPLE_KINDS or s == "person":
                return False                          # one sister's hobby isn't every sister's
            return None
        if r == "lives":
            return self.lives.get(s) == o if s in self.lives else (False if s in PEOPLE_KINDS else None)
        if r == "name":
            if s in self.pet_names:
                return self.pet_names[s] == o
            if s in self.person_names:
                return self.person_names[s] == o
            return False if s in kinds_animal or s in PEOPLE_KINDS else None
        if r == "then":
            if o == "state:calm":
                return s in self.easers
            if o == "state:stressed":
                return s in self.stressors
            return None
        if r == "try":
            return o in self.easers
        if r == "with":
            # Things that truly go together: a term and its kind, a person and
            # their place or hobby, an easer and calm. Anything else is chance.
            pair = {s, o}
            for term, k in list(self.pets.items()) + list(self.people.items()):
                if pair == {term, k}:
                    return True
            for term in self.people:
                if pair in ({term, self.lives.get(term)}, {term, self.hobby.get(term)}):
                    return True
            return False
        return None


class SimOwner:
    """Talks about its world, shows the room, answers only from the world."""

    def __init__(self, world: World, rng: random.Random):
        self.w = world
        self.rng = rng
        self.mood = "even"
        self.after: Optional[str] = None              # the state that follows last turn's event
        self.revealed: Set[str] = set()
        self.heard: Set[str] = set()                  # what Agora has already told or asked them

    def turn(self, agora: Reasoner):
        """One moment of the owner's day, written to Agora's senses."""
        w, rng = self.w, self.rng
        modality, kind = "talk", "news"
        events: List[tuple] = []
        if self.after:
            state = self.after
            self.after = None
            events.append(("state", state))
            self.mood = "low" if state in LOW_STATES else "up"
        roll = rng.random()
        if roll < 0.28:
            term = rng.choice(list(w.pets))
            events.append(("tell", term, "is_a", w.pets[term]))
            events.append(("tell", term, "does", rng.choice(sorted(w.behaviour[term]))))
        elif roll < 0.42:
            name = rng.choice(list(w.strays))
            events.append(("tell", name, "does", rng.choice(sorted(w.behaviour[name]))))
            events.append(("named", name))
            if name in self.revealed or rng.random() < 0.15:
                events.append(("tell", name, "is_a", w.strays[name]))
                self.revealed.add(name)
        elif roll < 0.58:
            term = rng.choice(list(w.people))
            events.append(("tell", term, "is_a", w.people[term]))
            if rng.random() < 0.08:
                w.lives[term] = rng.choice([p for p in PLACES if p != w.lives[term]])   # they moved
            events.append(("tell", term, rng.choice(["lives", "likes"]),
                           w.lives[term] if rng.random() < 0.5 else w.hobby[term]))
            if events[-1][2] == "likes" and events[-1][3] != w.hobby[term]:
                events[-1] = ("tell", term, "lives", w.lives[term])
            elif events[-1][2] == "lives" and events[-1][3] != w.lives[term]:
                events[-1] = ("tell", term, "likes", w.hobby[term])
        elif roll < 0.72:
            thing = rng.choice(sorted(w.easers | w.stressors))
            modality = "heard" if thing == "music" else "talk"
            events.append(("term", thing))
            self.after = "calm" if thing in w.easers else "stressed"
        elif roll < 0.82:
            term = rng.choice(list(w.pets))
            modality = "seen"
            events.append(("term", w.pets[term]))
            events.append(("tell", term, "is_a", w.pets[term]))
        elif roll < 0.92:
            events.append(("state", rng.choice(["tired", "stressed", "sad"])))
            self.mood = "low"
        else:
            kind = "question"
            k = rng.choice(list(KIND_BEHAVIOUR))
            events.append(("tell", k, "is_a", "animal"))
            p = rng.choice(PEOPLE_KINDS)
            events.append(("tell", p, "is_a", "person"))
        agora.begin_turn(modality, kind, self.mood)
        for e in events:
            if e[0] == "tell":
                agora.observe(e[1], e[2], e[3], modality=modality)
            elif e[0] == "term":
                agora.observe_term(e[1])
            elif e[0] == "state":
                agora.observe_state(e[1])
            elif e[0] == "named":
                agora.note_kind(e[1], False)
        if self.mood != "low" and rng.random() < 0.3:
            self.mood = "even"

    def reply_to(self, c: Conclusion, mode: str) -> Tuple[Optional[bool], Optional[tuple]]:
        """How a person answers: questions get yes/no, claims get corrected when wrong."""
        w = self.w
        if mode == "gap":
            if c.r == "name":
                name = w.pet_names.get(c.s) or w.person_names.get(c.s)
                return None, ((c.s, "name", name) if name else None)
            if c.r == "is_a":
                k = w.kind_of(c.s)
                if k:
                    self.revealed.add(c.s)
                return None, ((c.s, "is_a", k) if k else None)
        if mode == "conflict":
            return True, None                          # in a world, the newest is right
        truth = w.truth(c.s, c.r, c.o)
        if mode == "claim":
            if truth is None:
                return None, None
            if truth:
                return (True if self.rng.random() < 0.3 else None), None
            return (False if self.rng.random() < 0.8 else None), None
        if truth is None:
            return None, None
        return truth, None


# ----------------------------------------------------------------------
# Training and scoring
# ----------------------------------------------------------------------
@dataclass
class RoundScore:
    round: int
    claims: int = 0
    claims_right: int = 0
    questions: int = 0
    questions_right: int = 0
    suggestions: int = 0
    suggestions_right: int = 0
    gaps: int = 0
    conflicts: int = 0
    deep_right: int = 0           # right conclusions that stacked two or more tracks
    repeats: int = 0              # the same thing said again within a session
    quiet: int = 0                # turns it had a hunch too weak to raise
    calib: List[Tuple[float, bool]] = field(default_factory=list)   # (how sure, was it right)
    turns: int = 0

    @property
    def claim_accuracy(self) -> float:
        return self.claims_right / self.claims if self.claims else 0.0

    @property
    def guess_rate(self) -> float:
        return self.questions_right / self.questions if self.questions else 0.0

    @property
    def help_rate(self) -> float:
        return self.suggestions_right / self.suggestions if self.suggestions else 0.0

    @property
    def score(self) -> float:
        """Right claims count most, wrong claims cost the most, good questions count too."""
        wrong = self.claims - self.claims_right
        bad_q = self.questions - self.questions_right
        bad_s = self.suggestions - self.suggestions_right
        gain = (2.0 * self.claims_right + 1.0 * self.questions_right + 1.5 * self.suggestions_right
                + 0.5 * self.gaps + 0.5 * self.conflicts)
        cost = 4.0 * wrong + 0.5 * bad_q + 1.0 * bad_s + 1.0 * self.repeats
        return (gain - cost) / max(1, self.turns) * 100.0

    def row(self) -> dict:
        return {"round": self.round, "score": round(self.score, 2),
                "claim_accuracy": round(self.claim_accuracy, 3), "claims": self.claims,
                "guess_rate": round(self.guess_rate, 3), "questions": self.questions,
                "help_rate": round(self.help_rate, 3), "suggestions": self.suggestions,
                "deep_right": self.deep_right, "repeats": self.repeats, "quiet": self.quiet, "turns": self.turns}


CLAIM_TARGET = 0.95     # a claim should be right at least this often
ASK_TARGET = 0.4        # a question should be worth asking at least this often


def calibrate(calib: List[Tuple[float, bool]], min_count: int = 15):
    """Where should the claim line and the ask line sit, given (sureness, right) pairs?"""
    if len(calib) < min_count:
        return None, None
    ranked = sorted(calib, key=lambda x: -x[0])
    claim_to = None
    right = 0
    for i, (p, ok) in enumerate(ranked, 1):
        right += ok
        if i < min_count:
            continue
        if right / i >= CLAIM_TARGET:
            claim_to = p                      # everything at least this sure holds up
        elif right / i < CLAIM_TARGET - 0.03:
            break                             # below here claims would let it down
    if claim_to is None:
        claim_to = 0.99
    ask_to = None
    edges = [round(0.05 * k, 2) for k in range(20)]
    for lo in edges:                          # lowest band whose hunches still land
        band = [ok for p, ok in calib if lo <= p < lo + 0.1]
        if len(band) >= 8 and sum(band) / len(band) >= ASK_TARGET:
            ask_to = lo
            break
    return max(0.3, min(0.99, claim_to)), ask_to


def converse(agora: Reasoner, owner: SimOwner, turns: int, score: RoundScore,
             transcript: Optional[List[str]] = None):
    """One session: the owner talks, Agora reasons, says or asks one thing, the owner answers."""
    said = owner.heard
    for _ in range(turns):
        owner.turn(agora)
        agora.end_turn()
        conclusions = agora.think()
        score.turns += 1
        if not conclusions:
            continue
        best = conclusions[0]
        mode = agora.speak(best)
        if mode == "quiet":
            score.quiet += 1
            continue
        truth = owner.w.truth(best.s, best.r, best.o)
        if best.key in said and mode in ("claim", "question"):
            score.repeats += 1                        # a repeat earns nothing
            truth = None
        said.add(best.key)
        if mode in ("claim", "question") and truth is not None:
            score.calib.append((best.score, bool(truth)))
        if mode == "claim":
            score.claims += 1
            score.claims_right += int(truth is True)
        elif mode == "question":
            score.questions += 1
            score.questions_right += int(truth is True)
        elif mode == "suggest":
            score.suggestions += 1
            score.suggestions_right += int(truth is True)
        elif mode == "gap":
            score.gaps += 1
        elif mode == "conflict":
            score.conflicts += 1
        if truth is True and len(best.chain) >= 2:
            score.deep_right += 1
        if transcript is not None:
            mark = ("asked" if mode in ("gap", "conflict") else
                    "right" if truth else "wrong" if truth is False else "-")
            transcript.append(f"{mode:9} {'+'.join(best.chain):34} {best.s} {best.r} {best.o}  [{mark}]")
        yes, told = owner.reply_to(best, mode)
        agora.answer(yes, told)


def train(rounds: int = 30, owners: int = 12, sessions: int = 3, turns: int = 50,
          seed: int = 7, start: Optional[ReasoningMap] = None, settle_band: float = 2.0,
          settle_rounds: int = 4, log=None) -> Tuple[ReasoningMap, List[dict]]:
    """Grow the map: each round, fresh owners talk to Agora; credit adjusts the map.

    Stops once the average score of the last `settle_rounds` rounds is
    within `settle_band` points of the rounds before them (the scores have
    settled)."""
    rng = random.Random(seed)
    rmap = start or ReasoningMap()
    history: List[dict] = []
    for rnd in range(1, rounds + 1):
        score = RoundScore(rnd)
        for _ in range(owners):
            world = World.draw(rng)
            owner = SimOwner(world, random.Random(rng.random()))
            agora = Reasoner(rmap, rng=random.Random(rng.random()))
            for _ in range(sessions):
                converse(agora, owner, turns, score)
        # Calibrate the lines from what happened: claim only where at least
        # CLAIM_TARGET of what it was that sure about proved right; ask only
        # where a hunch that sure was right at least ASK_TARGET of the time.
        claim_to, ask_to = calibrate(score.calib)
        if claim_to is not None:
            rmap.claim_threshold += 0.5 * (claim_to - rmap.claim_threshold)
        if ask_to is not None:
            rmap.ask_floor += 0.5 * (ask_to - rmap.ask_floor)
        rmap.ask_floor = max(0.05, min(rmap.ask_floor, rmap.claim_threshold - 0.05))
        row = score.row()
        row["claim_threshold"] = round(rmap.claim_threshold, 3)
        row["ask_floor"] = round(rmap.ask_floor, 3)
        history.append(row)
        # Settled: the average of the last few rounds no longer moves.
        if len(history) >= 2 * settle_rounds:
            now = sum(h["score"] for h in history[-settle_rounds:]) / settle_rounds
            before = sum(h["score"] for h in history[-2 * settle_rounds:-settle_rounds]) / settle_rounds
            if abs(now - before) <= settle_band:
                row["settled"] = True
        if log:
            log(row)
        if row.get("settled"):
            break
    rmap.rounds = history
    return rmap, history


def evaluate(rmap: ReasoningMap, owners: int = 10, sessions: int = 3, turns: int = 50,
             seed: int = 1234, learn: bool = False) -> RoundScore:
    """Score a map on owners it never trained on. With learn=False the map is not changed."""
    rng = random.Random(seed)
    score = RoundScore(0)
    for _ in range(owners):
        world = World.draw(rng)
        owner = SimOwner(world, random.Random(rng.random()))
        m = rmap if learn else ReasoningMap(rmap.to_dict())
        agora = Reasoner(m, rng=random.Random(rng.random()))
        for _ in range(sessions):
            converse(agora, owner, turns, score)
    return score


def growth(rmap: ReasoningMap, sessions: int = 6, owners: int = 8, turns: int = 50,
           seed: int = 99) -> List[dict]:
    """One new Agora per owner, starting from `rmap`, over several sessions.

    For each session: the score, and how many things it had worked out
    rightly (claims, questions and suggestions that held) and wrongly
    claimed, added up from the first session on. A shipped map and a blank
    one can be compared from an owner's first day."""
    rng = random.Random(seed)
    per_session = [RoundScore(i + 1) for i in range(sessions)]
    for _ in range(owners):
        world = World.draw(rng)
        owner = SimOwner(world, random.Random(rng.random()))
        agora = Reasoner(ReasoningMap(rmap.to_dict()), rng=random.Random(rng.random()))
        for i in range(sessions):
            converse(agora, owner, turns, per_session[i])
    out, right, wrong, asked = [], 0, 0, 0
    for sc in per_session:
        right += sc.claims_right + sc.questions_right + sc.suggestions_right
        wrong += sc.claims - sc.claims_right
        asked += sc.questions
        out.append({"session": sc.round, "score": round(sc.score, 1),
                    "worked_out": round(right / owners, 1), "wrong_claims": round(wrong / owners, 1),
                    "questions": round(asked / owners, 1)})
    return out
