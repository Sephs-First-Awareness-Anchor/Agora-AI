"""Agora's concept graph: one map, shared operations, ways of moving through it.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Stage 2 of the Foundational Intelligence Architecture. The map is the reasoning: every
reasoning method is a way of moving through this one graph, built from the shared
operations listed in engine/foundations.py (activate, spread, ascend, descend, cross,
bind, compose, decompose, compare, map, chain, generalize, hypothesize, intervene,
imagine, constrain, weigh, record_pathway, inhibit). Each operation is implemented once,
here, and every method uses the same ones.

Every link carries its evidence (how often it held, out of how many times it was
tested), so any conclusion can be weighed the NARS way. Concepts can also sit on
quality dimensions (resistance, size, warmth, ...), after Gardenfors' conceptual
spaces, so likeness is closeness and analogy can keep differences.
"""
from __future__ import annotations

import itertools
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from engine.agora_reasoning import (abduction_tv, deduction_tv, induction_tv,  # noqa: F401
                                    K_EVIDENCE)
from engine.foundations import LINKS, LinkKind

LINK_INFO: Dict[str, LinkKind] = {l.name: l for l in LINKS}
# Links that only describe how a thing looks or is made: they belong to the thing and
# should not ride along in an analogy unless both sides are the same sort of thing.
SURFACE_LINKS = {"made_of", "looks_like", "sounds_like", "named", "located_at", "has_property"}
# Links that are relational structure: they say how things act on each other. These are
# what an analogy carries over (Gentner's systematicity).
RELATIONAL_LINKS = {"causes", "enables", "prevents", "requires", "breaks_under", "resists",
                    "becomes", "used_for", "capable_of", "can_be", "leads_to", "needs",
                    "helps", "opposes", "contains", "acts_on", "gives", "moves_to"}


def truth(pos: float, total: float) -> Tuple[float, float]:
    """Frequency and confidence from evidence counts."""
    if total <= 0:
        return 0.0, 0.0
    return pos / total, total / (total + K_EVIDENCE)


def expectation(f: float, c: float) -> float:
    """How much to expect it to hold: confidence pulls frequency away from a coin toss."""
    return c * (f - 0.5) + 0.5


@dataclass
class Edge:
    src: str
    kind: str
    dst: str
    pos: float = 1.0
    total: float = 1.0
    source: str = "given"           # given, told, derived:<method>
    family: str = ""

    @property
    def f(self) -> float:
        return truth(self.pos, self.total)[0]

    @property
    def c(self) -> float:
        return truth(self.pos, self.total)[1]

    @property
    def key(self) -> Tuple[str, str, str]:
        return (self.src, self.kind, self.dst)


@dataclass
class Concept:
    name: str
    families: Set[str] = field(default_factory=set)
    dims: Dict[str, float] = field(default_factory=dict)    # quality dimensions, 0..1
    sort: str = ""                                          # thing, event, abstract, agent...


@dataclass
class Conclusion:
    edge: Edge
    method: str
    support: Tuple[Tuple[str, str, str], ...] = ()
    f: float = 0.0
    c: float = 0.0

    @property
    def strength(self) -> float:
        return expectation(self.f, self.c)


class ConceptGraph:
    """The map. Concepts, typed links with evidence, quality dimensions, pathways."""

    def __init__(self):
        self.concepts: Dict[str, Concept] = {}
        self.out: Dict[str, Dict[str, Dict[str, Edge]]] = defaultdict(lambda: defaultdict(dict))
        self.inn: Dict[str, Dict[str, Dict[str, Edge]]] = defaultdict(lambda: defaultdict(dict))
        self.pathways: Counter = Counter()          # recorded derivations that worked
        self.library: Dict[str, Tuple[str, ...]] = {}   # recurring pathways promoted to named moves
        self.defs: Dict[str, Tuple[str, str, float]] = {}  # quality defined by a dimension
        self.lexicon: Dict[str, List[str]] = defaultdict(list)  # word -> concepts it can name
        self.words: Dict[str, List[str]] = defaultdict(list)    # concept -> its words
        self.home: Dict[str, str] = {}                  # concept -> the family it lives in
        self.when: Dict[Tuple[str, str, str], str] = {}  # link -> the condition it holds under

    # ------------------------------------------------------------------ building
    def add(self, name: str, families: Iterable[str] = (), dims: Optional[Dict[str, float]] = None,
            sort: str = "") -> Concept:
        c = self.concepts.get(name)
        if c is None:
            c = self.concepts[name] = Concept(name)
        c.families.update(families)
        if dims:
            c.dims.update(dims)
        if sort:
            c.sort = sort
        return c

    def link(self, src: str, kind: str, dst: str, pos: float = 1.0, total: float = 1.0,
             source: str = "given") -> Edge:
        if kind not in LINK_INFO:
            raise KeyError(f"unknown link kind {kind}")
        self.add(src)
        self.add(dst)
        e = self.out[src][kind].get(dst)
        if e is None:
            e = Edge(src, kind, dst, pos, total, source)
            self.out[src][kind][dst] = e
            self.inn[dst][kind][src] = e
        else:
            e.pos += pos
            e.total += total
        return e

    def edge(self, src: str, kind: str, dst: str) -> Optional[Edge]:
        return self.out.get(src, {}).get(kind, {}).get(dst)

    def edges(self, src: str, kind: Optional[str] = None) -> List[Edge]:
        kinds = [kind] if kind else sorted(self.out.get(src, {}))
        return [self.out[src][k][d] for k in kinds for d in sorted(self.out.get(src, {}).get(k, {}))]

    def incoming(self, dst: str, kind: Optional[str] = None) -> List[Edge]:
        kinds = [kind] if kind else sorted(self.inn.get(dst, {}))
        return [self.inn[dst][k][s] for k in kinds for s in sorted(self.inn.get(dst, {}).get(k, {}))]

    def holds(self, src: str, kind: str, dst: str, floor: float = 0.5) -> bool:
        e = self.edge(src, kind, dst)
        return bool(e) and e.f >= floor

    # ------------------------------------------------------------------ shared operations
    def activate(self, terms: Iterable[str]) -> Dict[str, float]:
        """Light up the concepts an input touches."""
        return {t: 1.0 for t in terms if t in self.concepts}

    def spread(self, act: Dict[str, float], steps: int = 2, decay: float = 0.5,
               kinds: Optional[Set[str]] = None) -> Dict[str, float]:
        """Pass activation along links (both ways), fading with each step."""
        level = dict(act)
        frontier = dict(act)
        for _ in range(steps):
            nxt: Dict[str, float] = {}
            for node, a in frontier.items():
                for e in self.edges(node) + self.incoming(node):
                    if kinds and e.kind not in kinds:
                        continue
                    other = e.dst if e.src == node else e.src
                    gain = a * decay * e.f
                    if gain > level.get(other, 0.0):
                        nxt[other] = max(nxt.get(other, 0.0), gain)
            for n, a in nxt.items():
                level[n] = max(level.get(n, 0.0), a)
            frontier = nxt
        return level

    def ascend(self, x: str) -> List[str]:
        """More general kinds of x, nearest first."""
        seen, order, frontier = {x}, [], [x]
        while frontier:
            nxt = []
            for n in frontier:
                for e in self.edges(n, "is_a") + self.edges(n, "instance_of"):
                    if e.dst not in seen and e.f >= 0.5:
                        seen.add(e.dst)
                        order.append(e.dst)
                        nxt.append(e.dst)
            frontier = nxt
        return order

    def descend(self, x: str) -> List[str]:
        """More specific kinds and members of x."""
        seen, order, frontier = {x}, [], [x]
        while frontier:
            nxt = []
            for n in frontier:
                for e in self.incoming(n, "is_a") + self.incoming(n, "instance_of"):
                    if e.src not in seen and e.f >= 0.5:
                        seen.add(e.src)
                        order.append(e.src)
                        nxt.append(e.src)
            frontier = nxt
        return order

    def cross(self, x: str, kind: str) -> List[Edge]:
        """Follow one kind of link out of x into whatever family it leads to."""
        return self.edges(x, kind)

    def chain(self, x: str, kind, depth: int = 6) -> List[Conclusion]:
        """Follow a transitive link several steps, weighing each step by deduction.
        `kind` may be one link kind or several (causes and leads_to chain together)."""
        kinds = (kind,) if isinstance(kind, str) else tuple(kind)
        label = kinds[0]
        out: List[Conclusion] = []
        frontier = [(x, 1.0, 0.9, ())]
        seen = {x}
        for _ in range(depth):
            nxt = []
            for node, f, c, path in frontier:
                for k in kinds:
                    for e in self.edges(node, k):
                        if e.dst in seen or e.f < 0.5:
                            continue
                        seen.add(e.dst)
                        nf, nc = (e.f, e.c) if not path else deduction_tv(f, c, e.f, e.c)
                        p = path + (e.key,)
                        if len(p) > 1:
                            out.append(Conclusion(Edge(x, label, e.dst, nf, 1.0, "derived:chain"),
                                                  "chain", p, nf, nc))
                        nxt.append((e.dst, nf, nc, p))
            frontier = nxt
        return out

    def inherit(self, x: str, kind: str) -> List[Conclusion]:
        """What x gets from its kinds for one link kind. What x itself says comes first,
        and the nearest kind wins a clash (a penguin's 'does not fly' blocks the bird's)."""
        got: Dict[str, Conclusion] = {}
        blocked: Set[str] = {e.dst for e in self.edges(x, kind)}
        for anc in self.ascend(x):
            step = self.edge(x, "is_a", anc) or self.edge(x, "instance_of", anc)
            f_up, c_up = (step.f, step.c) if step else (1.0, 0.9)
            for e in self.edges(anc, kind):
                if e.dst in blocked or e.dst in got:
                    continue
                if e.f < 0.5:
                    blocked.add(e.dst)
                    continue
                f, c = deduction_tv(f_up, c_up, e.f, e.c)
                got[e.dst] = Conclusion(Edge(x, kind, e.dst, f, 1.0, "derived:inherit"),
                                        "inherit", ((x, "is_a", anc), e.key), f, c)
        return list(got.values())

    def denied_by_kind(self, x: str, kind: str, dst: str) -> Optional[Conclusion]:
        """The nearest kind of x that says the link does NOT hold, if it comes first."""
        for anc in [x] + self.ascend(x):
            e = self.edge(anc, kind, dst)
            if e is None:
                continue
            if e.f < 0.5:
                return Conclusion(Edge(x, kind, dst, e.f, 1.0, "derived:inherit"), "inherit",
                                  (e.key,), e.f, e.c)
            return None
        return None

    def bind(self, roles: Sequence[str], fillers: Dict[str, str]) -> Tuple[Dict[str, str], List[str]]:
        """Fill a scene's roles; report the ones left empty."""
        bound = {r: fillers[r] for r in roles if r in fillers}
        return bound, [r for r in roles if r not in fillers]

    def compose(self, head: str, modifier: str, name: Optional[str] = None) -> str:
        """A new concept: the head kind, narrowed by a modifier (a 'glass cup')."""
        name = name or f"{modifier}_{head}"
        h, m = self.add(head), self.add(modifier)
        c = self.add(name, families=h.families | m.families, sort=h.sort)
        c.dims.update(h.dims)
        c.dims.update(m.dims)          # the modifier's qualities override the head's
        self.link(name, "is_a", head, source="derived:compose")
        for e in self.edges(modifier, "has_property") + self.edges(modifier, "made_of"):
            self.link(name, e.kind, e.dst, e.pos, e.total, "derived:compose")
        ups = set(self.ascend(modifier))
        if ups & {"material", "food"}:
            # a material modifier says what it is made of ('a glass hammer')
            self.link(name, "made_of", modifier, 4.0, 4.0, "derived:compose")
        rule = self.defs.get(modifier)
        if rule:
            # a defined quality modifier puts it on that side of its line ('a fragile truce')
            d, op, v = rule
            c.dims[d] = round(max(0.0, v - 0.1) if op in ("<", "<=") else min(1.0, v + 0.15), 2)
        return name

    def decompose(self, x: str, primes: Set[str]) -> List[str]:
        """Break a concept down along kinds and meanings until primes are reached."""
        reached, frontier, seen = [], [x], {x}
        while frontier:
            nxt = []
            for n in frontier:
                if n in primes:
                    reached.append(n)
                    continue
                for e in self.edges(n, "is_a") + self.edges(n, "means") + self.edges(n, "part_of"):
                    if e.dst not in seen:
                        seen.add(e.dst)
                        nxt.append(e.dst)
            frontier = nxt
        return reached

    def relational_signature(self, x: str) -> Set[Tuple[str, str]]:
        return {(e.kind, e.dst) for e in self.edges(x) if e.f >= 0.5}

    def compare(self, a: str, b: str) -> Dict[str, object]:
        """Line two concepts up: shared links, links only one has, distance on shared dims."""
        sa, sb = self.relational_signature(a), self.relational_signature(b)
        da, db = self.concepts[a].dims, self.concepts[b].dims
        dims = sorted(set(da) & set(db))
        dist = {d: abs(da[d] - db[d]) for d in dims}
        closeness = 1.0 - (sum(dist.values()) / len(dims)) if dims else 0.0
        return {"shared": sa & sb, "only_a": sa - sb, "only_b": sb - sa,
                "dims": dist, "closeness": closeness,
                "same_sort": self.concepts[a].sort == self.concepts[b].sort}

    def map(self, base: str, target: str) -> Tuple[Dict[str, str], float]:
        """Structure mapping: pair up what base and target link to, by the same link kinds.

        Returns the correspondences (base side to target side) and a systematicity score:
        pairs count more when they are relational and when the paired concepts are
        themselves alike on their own links.
        """
        pairs: Dict[str, str] = {base: target}
        score = 0.0
        for e in self.edges(base):
            if e.f < 0.5:
                continue
            for t in self.edges(target, e.kind):
                if t.f < 0.5:
                    continue
                if e.dst == t.dst:
                    score += 1.0 if e.kind in RELATIONAL_LINKS else 0.25
                    pairs.setdefault(e.dst, t.dst)
                elif e.kind in RELATIONAL_LINKS:
                    # different fillers in the same relational slot: align them if their
                    # own relations match (one level deeper)
                    deep = len(self.relational_signature(e.dst) & self.relational_signature(t.dst))
                    if deep:
                        pairs.setdefault(e.dst, t.dst)
                        score += 0.5 + 0.5 * deep
        return pairs, score

    def generalize(self, kind_name: str, link_kind: str, dst: str) -> Optional[Conclusion]:
        """From members of a kind, draw a rule about the kind (induction)."""
        members = [m for m in self.descend(kind_name) if not self.incoming(m, "is_a")]
        if len(members) < 2:
            return None
        pos = sum(1 for m in members if self.holds(m, link_kind, dst))
        neg = sum(1 for m in members if (e := self.edge(m, link_kind, dst)) and e.f < 0.5)
        tested = pos + neg
        if tested < 2:
            return None
        f, c = truth(pos, tested)
        return Conclusion(Edge(kind_name, link_kind, dst, f, 1.0, "derived:generalize"),
                          "generalize", tuple((m, link_kind, dst) for m in members), f, c * 0.8)

    def hypothesize(self, x: str) -> List[Conclusion]:
        """Guess what kind x is from what it does (abduction)."""
        out = []
        sig = {(e.kind, e.dst) for e in self.edges(x) if e.kind != "is_a"}
        for kind in sorted(self.concepts):
            if kind == x or self.edge(x, "is_a", kind):
                continue
            ks = {(e.kind, e.dst) for e in self.edges(kind) if e.kind != "is_a" and e.f >= 0.5}
            shared = sig & ks
            if len(shared) >= 2 and (self.incoming(kind, "is_a") or self.incoming(kind, "instance_of")):
                f, c = abduction_tv(1.0, 0.9, len(shared) / max(1, len(ks)), 0.9)
                out.append(Conclusion(Edge(x, "is_a", kind, f, 1.0, "derived:hypothesize"),
                                      "hypothesize", tuple(sorted(shared)), f, c))
        return sorted(out, key=lambda c: -c.strength)

    def intervene(self, x: str, depth: int = 5) -> List[Conclusion]:
        """Set x on its own and see what follows (causes and leads_to, chained together)."""
        out = [Conclusion(Edge(x, e.kind, e.dst, e.f, 1.0, "given"), "intervene", (e.key,), e.f, e.c)
               for k in ("causes", "leads_to") for e in self.edges(x, k) if e.f >= 0.5]
        out.extend(self.chain(x, ("causes", "leads_to"), depth))
        return out

    def imagine(self, removed: Tuple[str, str, str], ask: Tuple[str, str, str]) -> bool:
        """Counterfactual: take one link away and see whether the asked one still follows."""
        s, k, d = removed
        e = self.out.get(s, {}).get(k, {}).pop(d, None)
        if e:
            self.inn[d][k].pop(s, None)
        try:
            a, ak, ad = ask
            return any(c.edge.dst == ad for c in self.chain(a, ak)) or self.holds(a, ak, ad)
        finally:
            if e:
                self.out[s][k][d] = e
                self.inn[d][k][s] = e

    def constrain(self, src: str, kind: str, dst: str) -> List[str]:
        """Reasons the link cannot hold: a contradiction, a clash with a known one-of, or a
        category clash (a quality on the wrong sort of thing)."""
        why = []
        for e in self.edges(dst, "contradicts") + self.incoming(dst, "contradicts"):
            other = e.dst if e.src == dst else e.src
            if self.holds(src, kind, other):
                why.append(f"{src} {kind} {other} contradicts it")
        known = self.edge(src, kind, dst)
        if known and known.f < 0.5:
            why.append("already known not to hold")
        if kind == "is_a":
            for e in self.edges(src, "is_a"):
                if self.holds(e.dst, "distinct_from", dst) or self.holds(dst, "distinct_from", e.dst):
                    why.append(f"{e.dst} and {dst} exclude each other")
        return why

    def weigh(self, conclusions: Sequence[Conclusion]) -> Optional[Conclusion]:
        """Several conclusions on the same link pool their evidence; return the strongest."""
        if not conclusions:
            return None
        by: Dict[Tuple[str, str, str], List[Conclusion]] = defaultdict(list)
        for c in conclusions:
            by[c.edge.key].append(c)
        pooled = []
        for key, group in by.items():
            w = sum(c.c / (1 - c.c) * K_EVIDENCE if c.c < 1 else 99 for c in group)
            f = sum(c.f * (c.c / (1 - c.c) if c.c < 1 else 99) for c in group) / w if w else 0.0
            best = max(group, key=lambda c: c.strength)
            pooled.append(Conclusion(best.edge, best.method, best.support, f, w / (w + K_EVIDENCE)))
        return max(pooled, key=lambda c: c.strength)

    def record_pathway(self, steps: Tuple[str, ...]) -> int:
        """Keep a derivation that worked. Recurring ones are promoted to named moves."""
        self.pathways[steps] += 1
        n = self.pathways[steps]
        if n >= 3 and steps not in self.library.values():
            self.library["+".join(steps)] = steps
        return n

    def inhibit(self, act: Dict[str, float], winner: str, rivals: Iterable[str],
                factor: float = 0.3) -> Dict[str, float]:
        """Quiet readings that compete with a stronger one."""
        out = dict(act)
        for r in rivals:
            if r != winner and r in out:
                out[r] *= factor
        return out

    # ------------------------------------------------------------------ force dynamics
    def contest(self, force: float, x: str, dim: str = "resistance") -> Tuple[bool, float]:
        """Talmy: a force meets x's resistance; the stronger wins. Returns (gives way, margin)."""
        r = self.dim(x, dim)
        if r is None:
            return False, 0.0
        return force > r, force - r

    def materials(self, x: str) -> List[str]:
        """What x is made of: its own material first, else its nearest kind's usual one."""
        for node in [x] + self.ascend(x):
            mats = sorted((e for e in self.edges(node, "made_of") if e.f >= 0.5),
                          key=lambda e: -e.f)
            if mats:
                return [e.dst for e in mats]
        return []

    def dim(self, x: str, d: str) -> Optional[float]:
        """A quality value: x's own, else its material's, else the nearest kind's (and that
        kind's usual material). A glass cup takes its resistance from glass, not from cups."""
        if x not in self.concepts:
            return None
        for node in [x] + self.ascend(x):
            v = self.concepts[node].dims.get(d)
            if v is not None:
                return v
            # a quality it has, placed on that dimension: a ball takes its roundness from
            # the sphere it is shaped as, grass its hue from the green it is
            for e in sorted(self.edges(node, "has_property"), key=lambda e: -e.f):
                if e.f < 0.5 or e.dst not in self.concepts:
                    continue
                for q in [e.dst] + self.ascend(e.dst):
                    v = self.concepts[q].dims.get(d)
                    if v is not None:
                        return v
            for e in sorted(self.edges(node, "made_of"), key=lambda e: -e.f):
                if e.f < 0.5:
                    continue
                for m in [e.dst] + self.ascend(e.dst):
                    v = self.concepts[m].dims.get(d)
                    if v is not None:
                        return v
        return None

    def defined(self, x: str, quality: str) -> Optional[Tuple[bool, float]]:
        """A quality defined by a dimension (fragile: resistance below 0.35), worked out
        rather than stored. Returns (holds, margin) or None when x has no value on it."""
        rule = self.defs.get(quality)
        if not rule:
            return None
        d, op, v = rule
        val = self.dim(x, d)
        if val is None:
            return None
        holds = {"<": val < v, "<=": val <= v, ">": val > v, ">=": val >= v}[op]
        return holds, abs(val - v)

    def stats(self) -> Dict[str, int]:
        n_edges = sum(len(ds) for ks in self.out.values() for ds in ks.values())
        return {"concepts": len(self.concepts), "links": n_edges,
                "pathways": len(self.pathways), "library": len(self.library)}
