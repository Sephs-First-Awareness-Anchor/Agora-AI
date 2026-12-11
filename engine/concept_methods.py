"""Ways of moving through Agora's concept graph, and the applicator that picks them.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Stage 2 of the Foundational Intelligence Architecture. Each method here is a traversal
of the one concept graph, built from the shared operations in engine/concept_graph.py.
No method has its own store of facts.

- The applicator learns, per kind of situation, which methods tend to answer rightly
  (Thompson sampling over each method's record), and tries them in that order. This is
  Sir's "applicator": tested methods ship with what they are good for, while Agora keeps
  choosing for itself and keeps learning which suits what.
- The blackboard lets methods cooperate: when no method can answer directly, methods
  that propose side facts (what kind of thing this is, what a whole kind does) post them
  as tentative, and the others try again on top of them. A cooperation that keeps working
  is recorded as a pathway and, once it recurs, promoted to a named move of its own.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from engine.concept_graph import (LINK_INFO, RELATIONAL_LINKS, SURFACE_LINKS, Conclusion,
                                  ConceptGraph, Edge, expectation, truth)


@dataclass
class Question:
    situation: str                 # kind of question: inherit, order, cause, compare, ...
    s: str
    kind: str
    o: str
    extra: Dict[str, object] = field(default_factory=dict)
    answer: Optional[bool] = None  # the hidden truth, for scoring only


@dataclass
class Answer:
    yes: bool
    strength: float
    method: str
    support: Tuple = ()


Method = Callable[[ConceptGraph, Question], Optional[Answer]]

# Which quality dimension a link kind depends on, so an analogy only carries it across
# when the two sides are alike on that dimension.
LINK_DIMS = {"breaks_under": "resistance", "resists": "resistance", "can_be": "resistance"}


def _yes(c: Conclusion, method: str) -> Answer:
    return Answer(True, c.strength, method, c.support)


def _no(strength: float, method: str, support=()) -> Answer:
    return Answer(False, strength, method, support)


# ---------------------------------------------------------------------------- methods
def m_evidence_weight(g: ConceptGraph, q: Question) -> Optional[Answer]:
    e = g.edge(q.s, q.kind, q.o)
    if e is None:
        return None
    return Answer(e.f >= 0.5, expectation(e.f, e.c) if e.f >= 0.5 else expectation(1 - e.f, e.c),
                  "evidence_weight", (e.key,))


def _leads_to(g: ConceptGraph, a: str, b: str) -> bool:
    """Is b the same as a, a kind above a, or something a sets off?"""
    if a == b or b in g.ascend(a):
        return True
    return any(c.edge.dst == b for c in g.intervene(a))


def m_kind_ladder(g: ConceptGraph, q: Question) -> Optional[Answer]:
    deny = g.denied_by_kind(q.s, q.kind, q.o)
    if deny is not None:
        return _no(expectation(1 - deny.f, deny.c), "kind_ladder", deny.support)
    for c in g.inherit(q.s, q.kind):
        if c.edge.dst == q.o:
            return _yes(c, "kind_ladder")
    if q.kind == "breaks_under":
        for c in g.inherit(q.s, q.kind) + [
                _given(e) for e in g.edges(q.s, q.kind) if e.f >= 0.5]:
            if _leads_to(g, q.o, c.edge.dst):
                return Answer(True, c.strength * 0.95, "kind_ladder", c.support)
    return None


def _given(e) -> Conclusion:
    return Conclusion(e, "given", (e.key,), e.f, e.c)


def quality(g: ConceptGraph, x: str, qual: str, _seen=None) -> Optional[Tuple[bool, float, str]]:
    """Does x have this quality? Worked out by the first route that knows:
    a definition on a dimension, x's own word, its material, its kinds, or a quality it
    has that rules this one out. Returns (holds, strength, route) or None."""
    seen = (_seen or set()) | {qual}
    d = g.defined(x, qual)
    if d is not None:
        return d[0], 0.6 + min(0.35, d[1]), "definition"
    own = g.edge(x, "has_property", qual)
    if own is not None:
        return own.f >= 0.5, expectation(max(own.f, 1 - own.f), own.c), "own"
    for m in g.materials(x):
        for node in [m] + g.ascend(m):
            e = g.edge(node, "has_property", qual)
            if e is not None:
                return e.f >= 0.5, expectation(max(e.f, 1 - e.f), e.c) * 0.95, "material"
    deny = g.denied_by_kind(x, "has_property", qual)
    if deny is not None:
        return False, expectation(1 - deny.f, deny.c), "kind"
    for c in g.inherit(x, "has_property"):
        if c.edge.dst == qual:
            return True, c.strength, "kind"
    for other in [e.dst for e in g.edges(qual, "contradicts")] + [
            e.src for e in g.incoming(qual, "contradicts")]:
        r = quality(g, x, other, seen) if other not in seen else None
        if r and r[0]:
            return False, r[1] * 0.9, "rules_out"
    return None


def m_material_ladder(g: ConceptGraph, q: Question) -> Optional[Answer]:
    """What a thing is made of decides how it behaves (DOLCE's constitution)."""
    if q.kind not in ("has_property", "breaks_under", "can_be"):
        return None
    for m in g.materials(q.s):
        for node in [m] + g.ascend(m):
            e = g.edge(node, q.kind, q.o)
            if e is not None:
                yes = e.f >= 0.5
                return Answer(yes, expectation(max(e.f, 1 - e.f), e.c) * 0.95, "material_ladder",
                              ((q.s, "made_of", m), e.key))
            if q.kind == "breaks_under":
                for e in g.edges(node, "breaks_under"):
                    if e.f >= 0.5 and _leads_to(g, q.o, e.dst):
                        return Answer(True, expectation(e.f, e.c) * 0.9, "material_ladder",
                                      ((q.s, "made_of", m), e.key))
    return None


def m_constraint_propagation(g: ConceptGraph, q: Question) -> Optional[Answer]:
    """Can x serve a purpose? The purpose's needs are constraints; one the thing cannot
    meet rules it out (a paper umbrella cannot keep you dry: paper soaks up water)."""
    if q.kind != "used_for":
        return None
    needs = []
    for node in [q.o] + g.ascend(q.o):
        for e in g.edges(node, "requires"):
            if e.f >= 0.5 and e.dst not in [n for n, _ in needs]:
                needs.append((e.dst, e))
    if not needs:
        return None
    met, unknown = [], []
    for need, e in needs:
        r = quality(g, q.s, need)
        if r is None:
            unknown.append(need)
            continue
        holds, strength, route = r
        if not holds:
            return _no(min(0.95, strength * expectation(e.f, e.c) + 0.15), "constraint_propagation",
                       ((q.o, "requires", need), (q.s, "lacks", need)))
        met.append(need)
    if unknown:
        return None
    return Answer(True, 0.6 + 0.1 * min(3, len(met)), "constraint_propagation",
                  tuple((q.o, "requires", n) for n in met))


def m_rule_chaining(g: ConceptGraph, q: Question) -> Optional[Answer]:
    info = LINK_INFO.get(q.kind)
    if not info or not info.transitive:
        return None
    for c in g.chain(q.s, q.kind):
        if c.edge.dst == q.o:
            return _yes(c, "rule_chaining")
    return None


def _weakest_step(g: ConceptGraph, support) -> float:
    """An order composes exactly (Allen): a chain is as sure as its weakest step."""
    vals = []
    for key in support:
        e = g.edge(*key)
        if e is not None:
            vals.append(expectation(e.f, e.c))
    return min(vals) if vals else 0.5


def m_interval_logic(g: ConceptGraph, q: Question) -> Optional[Answer]:
    if q.kind not in ("before", "after"):
        return None
    a, b = (q.s, q.o) if q.kind == "before" else (q.o, q.s)
    for c in g.chain(a, "before"):
        if c.edge.dst == b:
            return Answer(True, _weakest_step(g, c.support), "interval_logic", c.support)
    for c in g.chain(b, "before"):
        if c.edge.dst == a:
            return _no(_weakest_step(g, c.support), "interval_logic", c.support)
    return None


def m_causal_model(g: ConceptGraph, q: Question) -> Optional[Answer]:
    if q.kind not in ("causes", "leads_to"):
        return None
    for c in g.intervene(q.s):
        if c.edge.dst == q.o:
            return Answer(True, c.strength, "causal_model", c.support)
    # nothing it sets off reaches o, and its effects are known: say no, weakly
    if g.edges(q.s, "causes"):
        return _no(0.6, "causal_model")
    return None


def m_counterfactual(g: ConceptGraph, q: Question) -> Optional[Answer]:
    removed = q.extra.get("without")
    if not removed:
        return None
    still = g.imagine(tuple(removed), (q.s, q.kind, q.o))
    return Answer(still, 0.75, "counterfactual", (tuple(removed),))


def m_quality_spaces(g: ConceptGraph, q: Question) -> Optional[Answer]:
    if q.kind == "has_property" and q.o in g.defs:
        d = g.defined(q.s, q.o)
        if d is None:
            return None
        return Answer(d[0], 0.6 + min(0.35, d[1]), "quality_spaces", ((q.s, "dim", q.o),))
    if q.kind != "more_than" or "dim" not in q.extra:
        return None
    a, b = g.dim(q.s, q.extra["dim"]), g.dim(q.o, q.extra["dim"])
    if a is None or b is None:
        return None
    return Answer(a > b, 0.5 + min(0.45, abs(a - b)), "quality_spaces")


def m_force_dynamics(g: ConceptGraph, q: Question) -> Optional[Answer]:
    if q.kind != "breaks_under":
        return None
    force = g.dim(q.o, "force")
    if force is None:
        return None
    gives, margin = g.contest(force, q.s)
    if g.dim(q.s, "resistance") is None:
        return None
    return Answer(gives, 0.5 + min(0.45, abs(margin)), "force_dynamics")


def m_category_guard(g: ConceptGraph, q: Question) -> Optional[Answer]:
    why = g.constrain(q.s, q.kind, q.o)
    if why:
        return _no(0.8, "category_guard", tuple(why))
    return None


def m_hypothesize(g: ConceptGraph, q: Question) -> Optional[Answer]:
    if q.kind != "is_a":
        return None
    for c in g.hypothesize(q.s):
        if c.edge.dst == q.o:
            return _yes(c, "hypothesize")
    return None


def m_generalize(g: ConceptGraph, q: Question) -> Optional[Answer]:
    if not g.incoming(q.s, "is_a") and not g.incoming(q.s, "instance_of"):
        return None
    c = g.generalize(q.s, q.kind, q.o)
    if c is None:
        return None
    return Answer(c.f >= 0.5, c.strength if c.f >= 0.5 else expectation(1 - c.f, c.c), "generalize",
                  c.support)


def m_deontic(g: ConceptGraph, q: Question) -> Optional[Answer]:
    if q.kind not in ("permitted", "forbidden", "obliged_to"):
        return None
    # what the nearest kind of the act says, for this doer or any kind of doer above it
    doers = [q.s] + g.ascend(q.s)
    for act in [q.o] + g.ascend(q.o):
        for d in doers:
            for k in ("forbidden", "permitted", "obliged_to"):
                e = g.edge(d, k, act)
                if e is None or e.f < 0.5:
                    continue
                if k == q.kind:
                    return Answer(True, expectation(e.f, e.c), "deontic_logic", (e.key,))
                if {k, q.kind} == {"forbidden", "permitted"}:
                    return _no(expectation(e.f, e.c), "deontic_logic", (e.key,))
                if k == "obliged_to" and q.kind == "permitted":
                    return Answer(True, expectation(e.f, e.c), "deontic_logic", (e.key,))
    return None


def _bases(g: ConceptGraph, q: Question) -> List[str]:
    return [b for b in sorted(g.concepts) if b != q.s and g.holds(b, q.kind, q.o)]


def m_association_hops(g: ConceptGraph, q: Question) -> Optional[Answer]:
    """The old analogy track: anything sharing two links with s lends it the rest."""
    mine = g.relational_signature(q.s)
    best, best_sim = None, 0.0
    for b in _bases(g, q):
        theirs = g.relational_signature(b)
        shared = mine & theirs
        if len(shared) < 2:
            continue
        sim = len(shared) / len(mine | theirs)
        if sim > best_sim:
            best, best_sim = b, sim
    if best is None:
        return None
    return Answer(True, 0.5 + 0.45 * best_sim, "association_hops", (best,))


def m_structure_mapping(g: ConceptGraph, q: Question) -> Optional[Answer]:
    """Analogy that carries relations, not looks, and keeps differences.

    A base that has the asked link is mapped onto s by relational structure. Only
    relational links carry over; a surface link (what it is made of, how it looks) carries
    only between things of the same sort. A link that depends on a quality dimension
    (breaking depends on resistance) carries only when the two are close on it.
    """
    if g.denied_by_kind(q.s, q.kind, q.o) is not None:
        return None          # a known exception is a difference an analogy must keep
    if q.kind in SURFACE_LINKS and q.kind not in RELATIONAL_LINKS:
        same_sort = [b for b in _bases(g, q) if g.concepts[b].sort == g.concepts[q.s].sort]
        if not same_sort:
            # the only bases are of another sort: a looks-link does not carry across
            return _no(0.65, "structure_mapping") if _bases(g, q) else None
    best, best_score, best_close = None, 0.0, 1.0
    dim = LINK_DIMS.get(q.kind)
    for b in _bases(g, q):
        if q.kind in SURFACE_LINKS and g.concepts[b].sort != g.concepts[q.s].sort:
            continue
        _, score = g.map(b, q.s)
        close = 1.0
        if dim:
            vb, vs = g.dim(b, dim), g.dim(q.s, dim)
            if vb is None or vs is None:
                continue
            close = 1.0 - abs(vb - vs)
        weighted = score * close
        if weighted > best_score:
            best, best_score, best_close = b, weighted, close
    if best is None or best_score < 1.0:
        return None
    if dim and best_close < 0.7:
        return _no(0.6, "structure_mapping", (best,))
    return Answer(True, min(0.95, 0.55 + 0.08 * best_score), "structure_mapping", (best,))


METHODS: Dict[str, Method] = {
    "evidence_weight": m_evidence_weight,
    "kind_ladder": m_kind_ladder,
    "rule_chaining": m_rule_chaining,
    "interval_logic": m_interval_logic,
    "causal_model": m_causal_model,
    "counterfactual": m_counterfactual,
    "quality_spaces": m_quality_spaces,
    "force_dynamics": m_force_dynamics,
    "category_guard": m_category_guard,
    "hypothesize": m_hypothesize,
    "generalize": m_generalize,
    "deontic_logic": m_deontic,
    "association_hops": m_association_hops,
    "structure_mapping": m_structure_mapping,
    "material_ladder": m_material_ladder,
    "constraint_propagation": m_constraint_propagation,
}


# ---------------------------------------------------------------------------- proposers
def propose_kind(g: ConceptGraph, q: Question) -> List[Edge]:
    """If s has no known kind, guess one from what it does (abduction)."""
    if g.edges(q.s, "is_a") or g.edges(q.s, "instance_of"):
        return []
    guesses = g.hypothesize(q.s)
    return [guesses[0].edge] if guesses and guesses[0].strength >= 0.55 else []


def propose_rule(g: ConceptGraph, q: Question) -> List[Edge]:
    """If a kind of s has members that all do it, guess the kind does (induction)."""
    out = []
    for anc in g.ascend(q.s):
        c = g.generalize(anc, q.kind, q.o)
        if c and c.f >= 0.75:
            out.append(c.edge)
    return out


PROPOSERS = {"hypothesize": propose_kind, "generalize": propose_rule}


# ---------------------------------------------------------------------------- applicator
class Applicator:
    """Learns which methods suit which situations, and keeps choosing for itself."""

    def __init__(self, methods: Optional[Dict[str, Method]] = None, rng=None, floor: float = 0.55):
        self.methods = dict(methods or METHODS)
        self.rng = rng or random.Random(0)
        self.floor = floor
        self.record: Dict[Tuple[str, str], List[float]] = {}   # (situation, method) -> [right, wrong]

    def trust(self, situation: str, method: str) -> float:
        r, w = self.record.get((situation, method), [0.0, 0.0])
        return (r + 1) / (r + w + 2)

    def order(self, situation: str, explore: bool = True) -> List[str]:
        def draw(m):
            r, w = self.record.get((situation, m), [0.0, 0.0])
            return self.rng.betavariate(r + 1, w + 1) if explore else (r + 1) / (r + w + 2)
        return sorted(self.methods, key=lambda m: -draw(m))

    def answer(self, g: ConceptGraph, q: Question, explore: bool = True) -> Optional[Answer]:
        for name in self.order(q.situation, explore):
            a = self.methods[name](g, q)
            if a is not None and a.strength >= self.floor:
                return a
        return None

    def answers(self, g: ConceptGraph, q: Question) -> List[Answer]:
        """Every method's answer that clears the floor."""
        out = []
        for name in sorted(self.methods):
            a = self.methods[name](g, q)
            if a is not None and a.strength >= self.floor:
                out.append(a)
        return out

    def combine(self, situation: str, answers: List[Answer]) -> Optional[Answer]:
        """Reasons on reasons: each answer votes, weighted by how far this method has
        earned trust in this situation (log-odds above even) and how sure it is. A method
        not yet trusted here gets no vote; if nobody trusted speaks, it stays silent so
        other methods can cooperate on the question."""
        if not answers:
            return None
        tally = {True: 0.0, False: 0.0}
        for a in answers:
            t = min(0.99, max(0.01, self.trust(situation, a.method)))
            w = max(0.0, math.log(t / (1 - t))) * (2 * a.strength - 1)
            tally[a.yes] += w
        if tally[True] == tally[False]:
            return None
        yes = tally[True] > tally[False]
        margin = abs(tally[True] - tally[False])
        lead = max((a for a in answers if a.yes == yes),
                   key=lambda a: self.trust(situation, a.method) * a.strength)
        strength = 1 / (1 + math.exp(-margin))
        return Answer(yes, max(self.floor, min(0.99, strength)), lead.method,
                      tuple(a.method for a in answers))

    def credit(self, situation: str, method: str, right: bool):
        rec = self.record.setdefault((situation, method), [0.0, 0.0])
        rec[0 if right else 1] += 1.0

    def table(self) -> Dict[str, List[Tuple[str, float]]]:
        """What it has learned: for each situation, methods by trust."""
        out: Dict[str, List[Tuple[str, float]]] = {}
        for (sit, m), (r, w) in sorted(self.record.items()):
            if r + w >= 3:
                out.setdefault(sit, []).append((m, round((r + 1) / (r + w + 2), 2)))
        for sit in out:
            out[sit].sort(key=lambda t: -t[1])
        return out

    def to_dict(self) -> Dict[str, object]:
        return {"floor": self.floor,
                "record": {f"{s}|{m}": v for (s, m), v in sorted(self.record.items())}}

    @classmethod
    def from_dict(cls, d: Dict[str, object], rng=None) -> "Applicator":
        a = cls(rng=rng, floor=float(d.get("floor", 0.55)))
        for k, v in dict(d.get("record", {})).items():
            s, m = k.split("|", 1)
            if m in a.methods:
                a.record[(s, m)] = list(v)
        return a


class Blackboard:
    """Methods cooperating on one question: answer directly, else post side facts and retry."""

    def __init__(self, applicator: Applicator):
        self.app = applicator
        self.spoken: List[Answer] = []      # every answer heard on the last question, for credit

    def ask(self, g: ConceptGraph, q: Question, explore: bool, combine: bool) -> Optional[Answer]:
        if combine:
            heard = self.app.answers(g, q)
            self.spoken.extend(heard)
            return self.app.combine(q.situation, heard)
        a = self.app.answer(g, q, explore)
        if a is not None:
            self.spoken.append(a)
        return a

    def solve(self, g: ConceptGraph, q: Question, explore: bool = True,
              cooperate: bool = True, combine: bool = False) -> Tuple[Optional[Answer], Tuple[str, ...]]:
        self.spoken = []
        a = self.ask(g, q, explore, combine)
        if a is not None or not cooperate:
            return a, ((a.method,) if a else ())
        for pname, proposer in PROPOSERS.items():
            posted = proposer(g, q)
            if not posted:
                continue
            added = []
            for e in posted:
                if g.edge(*e.key) is None:
                    added.append(g.link(e.src, e.kind, e.dst, e.f * 0.9, 1.0, f"tentative:{pname}"))
            try:
                a = self.ask(g, q, explore, combine)
            finally:
                for e in added:
                    g.out[e.src][e.kind].pop(e.dst, None)
                    g.inn[e.dst][e.kind].pop(e.src, None)
            if a is not None:
                return a, (pname, a.method)
        return None, ()
