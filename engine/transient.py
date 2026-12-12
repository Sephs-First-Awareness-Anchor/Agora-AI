"""Transient reasoning, persistent understanding.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's spec of Dec 11, "Transient Reasoning and Persistent Understanding": retain the
ability to reason, retain what reasoning produces, release the individual process of
reasoning once it has served its purpose. Three layers:

    reasoning activity   (each step tried, compared, dropped,      -> Workspace, released
                          and the thought's picture of the map)
    reasoning patterns   (which route got there, how often it held) -> PatternBook, kept
    conclusions          (what was found, including "unresolved")   -> Understanding, kept

Kept beside a conclusion, and not part of any transcript:
  * the source facts it rests on and what it is about (the spec keeps source information
    and needed evidence distinct from reasoning transcripts);
  * a confidence. New information that bears on a conclusion lowers it; once it falls
    below RECHECK the saved route is run again on what is known now, to confirm or revise
    the conclusion, and that rerun's scratch work is released like any other (Sir, Dec 11);
  * after a miss, the *shape* of that miss (Sir: "the shape of the incident rather than
    the incident itself", "almost like the feeling"): the kind of question, the route,
    detail-free cues, how sure it had been, what it cost, and how that shape has fared
    since. No names, no particulars. A route that has left shapes behind is used with
    care in like situations: a second route is asked, and where the shape's own record
    says it is usually wrong and nothing else speaks, the thought holds back and keeps
    "not sure" as its conclusion. Care, never a ban: what it would have said is still
    judged, so the feeling fades when the shape starts coming out right.

This module knows nothing about Agora's map; a caller supplies `reason(workspace, hint)`.
Scope (Sir, Dec 11): Agora first; Aurora and Dilegit's learner later.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

STATUSES = ("yes", "no", "contradiction", "unknown")
RECHECK = 0.5          # below this confidence a kept conclusion is checked again
MARK = "~"             # cues that start with this describe what care did, not the situation


class Workspace:
    """The activity of one thought: its steps and its picture. Lives only while it runs."""

    def __init__(self):
        self.steps: List[Dict[str, object]] = []
        self.picture: Dict[str, float] = {}

    def note(self, **step) -> None:
        self.steps.append(step)

    def release(self) -> int:
        n = len(self.steps) + (1 if self.picture else 0)
        self.steps.clear()
        self.picture = {}
        return n


@dataclass
class Outcome:
    """What a finished thought hands back to be kept."""
    status: str                                   # yes, no, contradiction, unknown
    strength: float
    route: Tuple[str, ...]                        # which ways of reasoning got there
    rests_on: Tuple[Tuple[str, ...], ...] = ()    # the source facts it depends on
    touches: Tuple[str, ...] = ()                 # what it is about: new facts here bear on it
    cues: Tuple[str, ...] = ()                    # detail-free features, for shapes
    lean: Optional[str] = None                    # what it would have said, when it held back


@dataclass
class Understanding:
    """A kept conclusion. A gap or a contradiction is a conclusion too."""
    key: Tuple
    situation: str
    status: str
    strength: float
    route: Tuple[str, ...]
    rests_on: Tuple[Tuple[str, ...], ...] = ()
    touches: Tuple[str, ...] = ()
    cues: Tuple[str, ...] = ()
    lean: Optional[str] = None
    confidence: float = 0.0
    stale: bool = False
    uses: int = 0

    @property
    def said(self) -> Optional[str]:
        return self.status if self.status in ("yes", "no") else self.lean

    @property
    def shape_cues(self) -> Tuple[str, ...]:
        return tuple(c for c in self.cues if not c.startswith(MARK))


@dataclass
class Shape:
    """The felt shape of a miss: no names, no details, only what kind of miss it was."""
    situation: str
    route: Tuple[str, ...]
    cues: Tuple[str, ...]
    surprise: float          # how sure it had been
    cost: float              # what being wrong cost
    count: int = 1           # misses of this shape
    held: int = 0            # times this shape has since come out right

    @property
    def miss_rate(self) -> float:
        return self.count / (self.count + self.held + 1)


class PatternBook:
    """Routes that reached conclusions, per kind of question, with how often they held."""

    def __init__(self):
        self.routes: Dict[Tuple[str, Tuple[str, ...]], List[float]] = {}   # uses, held, failed

    def record(self, situation: str, route: Tuple[str, ...]) -> None:
        if route and route != ("told",):
            self.routes.setdefault((situation, tuple(route)), [0.0, 0.0, 0.0])[0] += 1

    def judged(self, situation: str, route: Tuple[str, ...], held: bool) -> None:
        if route and route != ("told",):
            self.routes.setdefault((situation, tuple(route)), [0.0, 0.0, 0.0])[1 if held else 2] += 1

    def best(self, situation: str, min_uses: int = 3) -> Optional[Tuple[str, ...]]:
        """The route most worth trying first here: used often, and holding when judged."""
        best, score = None, 0.0
        for (sit, route), (uses, held, failed) in self.routes.items():
            if sit != situation or uses < min_uses:
                continue
            s = uses * (held + 1) / (held + failed + 2)
            if s > score:
                best, score = route, s
        return best

    def to_dict(self):
        return {f"{s}|{'+'.join(r)}": v for (s, r), v in sorted(self.routes.items())}

    @classmethod
    def from_dict(cls, d):
        b = cls()
        for k, v in d.items():
            s, r = k.split("|", 1)
            b.routes[(s, tuple(r.split("+")))] = list(v)
        return b


Reasoner = Callable[[Workspace, Optional[Tuple[str, ...]]], Outcome]


class Mind:
    """Thinks with a caller's reasoner, keeps understanding, lets the steps go.

    keep_transcripts: the conventional baseline that keeps every thought's steps.
    keep_evidence:    keep the source facts a conclusion rests on (the spec keeps these).
    keep_patterns:    keep the routes that worked and offer them as hints.
    keep_shapes:      keep the shape of misses and take care on those routes.
    keep_conclusions: False keeps nothing at all and re-reasons every time.
    """

    def __init__(self, keep_transcripts=False, keep_evidence=True, keep_patterns=True,
                 keep_shapes=True, keep_conclusions=True):
        self.keep_transcripts = keep_transcripts
        self.keep_evidence = keep_evidence
        self.keep_patterns = keep_patterns
        self.keep_shapes = keep_shapes
        self.keep_conclusions = keep_conclusions
        self.conclusions: Dict[Tuple, Understanding] = {}
        self.patterns = PatternBook()
        self.shapes: Dict[Tuple, Shape] = {}
        self.transcripts: List[Tuple[Tuple, List[Dict[str, object]]]] = []
        self.released = 0
        self.thoughts = 0
        self.recalls = 0
        self.rechecks = {"confirmed": 0, "revised": 0}

    # ------------------------------------------------------------------ thinking
    def _keep(self, key, situation, out: Outcome, ws: Workspace) -> Understanding:
        u = Understanding(key, situation, out.status, round(out.strength, 4), tuple(out.route),
                          tuple(out.rests_on) if self.keep_evidence else (),
                          tuple(out.touches) if self.keep_evidence else (), tuple(out.cues),
                          out.lean, round(out.strength if out.status in ("yes", "no") else 0.0, 4))
        if self.keep_conclusions:
            self.conclusions[key] = u
        if self.keep_patterns:
            self.patterns.record(situation, u.route)
        if self.keep_transcripts:
            self.transcripts.append((key, list(ws.steps) + [{"picture": dict(ws.picture)}]))
        self.released += ws.release()          # the activity is let go here
        return u

    def think(self, key: Tuple, situation: str, reason: Reasoner) -> Understanding:
        if self.keep_conclusions:
            u = self.conclusions.get(key)
            if u is not None and not u.stale:
                u.uses += 1
                self.recalls += 1
                return u
        ws = Workspace()
        hint = self.patterns.best(situation) if self.keep_patterns else None
        out = reason(ws, hint)
        self.thoughts += 1
        return self._keep(key, situation, out, ws)

    def recheck(self, key: Tuple, rerun: Callable[[Workspace, Tuple[str, ...]], Optional[Outcome]],
                reason: Reasoner) -> Optional[Understanding]:
        """Run the saved route again on what is known now. Same answer: confirmed, and the
        confidence is what the route says now. Otherwise think it through afresh."""
        u = self.conclusions.get(key)
        if u is None:
            return None
        ws = Workspace()
        out = rerun(ws, u.route) if u.route and u.route != ("told",) else None
        if out is not None and out.status == u.status and u.status in ("yes", "no"):
            u.confidence = round(out.strength, 4)
            u.strength = round(out.strength, 4)
            if self.keep_evidence:
                u.rests_on, u.touches = tuple(out.rests_on), tuple(out.touches)
            self.rechecks["confirmed"] += 1
            if self.keep_transcripts:
                self.transcripts.append((key, list(ws.steps) + [{"picture": dict(ws.picture)}]))
            self.released += ws.release()
            return u
        self.released += ws.release()
        self.rechecks["revised"] += 1
        u.stale = True
        return self.think(key, u.situation, reason)

    # ------------------------------------------------------------------ the gut feeling
    def feeling(self, situation: str, route: Sequence[str], cues: Sequence[str]) -> Tuple[float, float]:
        """(wariness 0..1, the matching shape's miss rate). Matches on the kind of
        question and route, and on how many detail-free cues it shares. The miss rate is
        only reported once the shape has missed more than once; one miss is a feeling,
        not yet a record."""
        if not self.keep_shapes or not route:
            return 0.0, 0.0
        best, rate_of_best = 0.0, 0.0
        cue_set = {c for c in cues if not c.startswith(MARK)}
        for sh in self.shapes.values():
            if sh.situation != situation or sh.route != tuple(route):
                continue
            overlap = len(cue_set & set(sh.cues)) / max(1, len(set(sh.cues)))
            if overlap < 0.5:
                continue
            rate = sh.miss_rate
            felt = overlap * min(1.0, 2.0 * rate) * (0.5 + 0.5 * sh.surprise) * sh.cost
            if felt > best:
                # only the very same shape, missed more than once, speaks with its record
                best, rate_of_best = felt, rate if sh.count >= 2 and overlap == 1.0 else 0.0
        return min(1.0, best), rate_of_best

    def judged(self, key: Tuple, truth: str, cost: float = 1.0) -> Optional[bool]:
        """Learn the truth about a kept conclusion. A miss leaves its shape, and what was
        told is kept as the conclusion from now on (knowledge acquired, route 'told').
        Returns whether what it said (or leaned toward) was right, None if it said nothing."""
        u = self.conclusions.get(key)
        if u is None:
            return None
        said = u.said
        if said is None:
            right = None
        else:
            right = said == truth
            if self.keep_patterns:
                self.patterns.judged(u.situation, u.route, right)
            if self.keep_shapes:
                sig = (u.situation, u.route, u.shape_cues)
                sh = self.shapes.get(sig)
                if right:
                    if sh is not None:
                        sh.held += 1
                elif sh is None:
                    self.shapes[sig] = Shape(u.situation, u.route, u.shape_cues, u.strength, cost)
                else:
                    sh.count += 1
                    sh.surprise = max(sh.surprise, u.strength)
                    sh.cost = max(sh.cost, cost)
        if u.status != truth:
            u.status, u.route, u.strength, u.confidence = truth, ("told",), 0.9, 0.9
            u.lean, u.cues, u.stale = None, (), False
            if self.keep_evidence:
                u.rests_on = ()
        return right

    # ------------------------------------------------------------------ revising
    def changed(self, fact: Tuple[str, ...], about: Iterable[str],
                bearing: Optional[Callable[[Understanding], float]] = None,
                scope: Optional[Callable[[Tuple], bool]] = None) -> List[Tuple]:
        """New or changed information arrived. Each kept conclusion it bears on loses
        confidence (0.6 if it rested on that very fact, 0.3 if it is about the same things,
        or what `bearing` says). Returns the keys that fell below RECHECK; a gap ("unknown")
        is due as soon as anything bears on it. Works from kept evidence, never a transcript."""
        about = set(about)
        due = []
        if not self.keep_evidence:
            return due
        for key, u in self.conclusions.items():
            if u.stale or (scope is not None and not scope(key)):
                continue
            w = bearing(u) if bearing else 0.0
            if not w:
                if fact in u.rests_on:
                    w = 0.6
                elif about & set(u.touches) or any(about & {f[0], f[-1]} for f in u.rests_on):
                    w = 0.3
            if not w:
                continue
            u.confidence = round(max(0.0, u.confidence - w), 4)
            if u.confidence < RECHECK or u.status not in ("yes", "no"):
                due.append(key)
        return due

    def changed_by_transcript(self, fact: Tuple[str, ...], about: Iterable[str],
                              scope: Optional[Callable[[Tuple], bool]] = None) -> List[Tuple]:
        """The conventional way: search every kept transcript for steps that touched it,
        and treat each as due for a recheck."""
        about = set(about)
        due = []
        for key, steps in self.transcripts:
            u = self.conclusions.get(key)
            if u is None or u.stale or key in due or (scope is not None and not scope(key)):
                continue
            text = json.dumps(steps, default=str)
            if any(f'"{a}"' in text for a in about) or json.dumps(list(fact)) in text:
                due.append(key)
        return due

    # ------------------------------------------------------------------ keeping
    def to_dict(self) -> Dict[str, object]:
        d = {"conclusions": [_u_dict(u) for u in self.conclusions.values()],
             "patterns": self.patterns.to_dict() if self.keep_patterns else {},
             "shapes": [asdict(s) for s in self.shapes.values()]}
        if self.keep_transcripts:
            d["transcripts"] = [[list(k), s] for k, s in self.transcripts]
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, object], **kw) -> "Mind":
        m = cls(**kw)
        for row in d.get("conclusions", []):
            u = Understanding(_tup(row["key"]), row["situation"], row["status"], row["strength"],
                              tuple(row["route"]), tuple(tuple(f) for f in row["rests_on"]),
                              tuple(row["touches"]), tuple(row["cues"]), row.get("lean"),
                              row.get("confidence", row["strength"]), row["stale"], row["uses"])
            m.conclusions[u.key] = u
        m.patterns = PatternBook.from_dict(d.get("patterns", {}))
        for s in d.get("shapes", []):
            sh = Shape(s["situation"], tuple(s["route"]), tuple(s["cues"]), s["surprise"],
                       s["cost"], s["count"], s.get("held", 0))
            m.shapes[(sh.situation, sh.route, sh.cues)] = sh
        for k, steps in d.get("transcripts", []):
            m.transcripts.append((_tup(k), steps))
        return m

    def footprint(self) -> Dict[str, int]:
        """Bytes kept, by layer, as they would be saved."""
        d = self.to_dict()
        out = {k: len(json.dumps(v, separators=(",", ":"), default=str)) for k, v in d.items()}
        out["total"] = sum(out.values())
        return out


def _u_dict(u: Understanding) -> Dict[str, object]:
    d = asdict(u)
    d["key"] = list(u.key)
    return d


def _tup(x):
    return tuple(_tup(i) if isinstance(i, list) else i for i in x)
