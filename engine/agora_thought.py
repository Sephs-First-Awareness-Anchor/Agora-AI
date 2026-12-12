"""Agora thinking on its map with transient reasoning and persistent understanding.

Authored by Sunni (Sir) Morningstar and Cael Devo.

The bridge between engine/transient.py (portable: no knowledge of the map) and Agora's
methods, following Sir's spec of Dec 11.

Internal imagery and internal voice (spec section 2). The map is Agora's imagery: a
thought starts by lighting up the part of the map around its question (its kinds,
materials, causes and neighbours at once, not one relation at a time), and that lit
picture is held in the thought's workspace. The methods are the voice: each one moves
across the picture and the map behind it, asks, compares, follows a branch. How much the
picture holds is one of the detail-free cues a shape keeps ("rich" or "sparse").

One thought = one question worked through by the applicator and blackboard. Its steps
and its picture are released when it ends. What stays is the conclusion, the route that
reached it, the source facts it rests on, its confidence and, after a miss, the shape of
that miss. A kept yes/no is written back into the map as a 'concluded' link, so later
reasoning builds on it ("make sure that it can still reason off of that conclusion").

When new information bears on a kept conclusion its confidence drops; below the recheck
line Agora runs the saved route again on what is known now, then confirms or revises.

`transient_experiments()` is the validation the spec asks for: the conventional way (keep
every transcript) against transient reasoning on the stage 2 worlds, for reasoning,
recall, building on conclusions, correcting after the world changes and a restart, and
only after that the storage and work each costs.
"""
from __future__ import annotations

import copy
import json
import random
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from engine.concept_graph import LINK_INFO, ConceptGraph
from engine.concept_methods import PROPOSERS, Answer, Applicator, Blackboard, Question
from engine.concept_sim import build_world, run_applicator
from engine.transient import MARK, Mind, Outcome, Understanding, Workspace

CAUTION = 0.5          # how strong the felt shape of past misses must be to ask a second route
HOLD_BACK = 0.5        # a shape that misses at least this often, with no second route, holds back
TRUSTED = 0.6          # a second route is only asked of methods trusted this much here
RICH = 12              # concepts lit in a picture for it to count as rich


def qkey(q: Question, world: object = None) -> Tuple:
    extra = json.dumps(q.extra, sort_keys=True, default=str) if q.extra else ""
    return (world, q.situation, q.s, q.kind, q.o, extra)


def _facts(a: Answer) -> Tuple[Tuple[str, ...], ...]:
    return tuple(tuple(f) for f in a.support if isinstance(f, tuple) and len(f) == 3)


def _yn(b: bool) -> str:
    return "yes" if b else "no"


class Thinker:
    """Agora's way of thinking in one world: imagery (the map), voice (the methods), a Mind."""

    def __init__(self, g: ConceptGraph, app: Applicator, mind: Mind, world: object = None,
                 write_back: bool = True):
        self.g, self.app, self.mind, self.world = g, app, mind, world
        self.write_back = write_back and mind.keep_conclusions
        self.calls = 0
        self.asked: Dict[Tuple, Question] = {}
        self._ws: Optional[Workspace] = None
        raw = dict(app.methods)

        def counted(name, fn):
            def run(g, q):
                self.calls += 1
                a = fn(g, q)
                if self._ws is not None:
                    self._ws.note(step="method", method=name, q=[q.s, q.kind, q.o],
                                  said=None if a is None else [a.yes, round(a.strength, 3),
                                                               [list(f) for f in _facts(a)]])
                return a
            return run
        app.methods = {n: counted(n, f) for n, f in raw.items()}
        self.board = Blackboard(app)

    # ------------------------------------------------------------------ imagery
    def picture(self, q: Question) -> Dict[str, float]:
        """Light up the map around the question: several relations taken in at once."""
        seeds = {q.s: 1.0}
        if q.o in self.g.concepts:
            seeds[q.o] = 1.0
        pic = {c: a for c, a in self.g.spread(seeds, steps=2, decay=0.5).items() if a >= 0.2}
        # what a lit concept looks or sounds like comes into the picture with it: its
        # sensed qualities (engine/agora_gist.py), as the qualities they stand for
        for c, a in list(pic.items()):
            dims = self.g.concepts[c].dims if c in self.g.concepts else {}
            for d, hi, lo in (("loudness", "loud", "quiet"), ("lightness", "light_p", "dark")):
                v = dims.get(d)
                if v is None:
                    continue
                q_ = hi if v >= 0.6 else lo if v <= 0.25 else None
                if q_ and q_ in self.g.concepts:
                    pic[q_] = max(pic.get(q_, 0.0), round(a * 0.5, 3))
        return pic

    def cues(self, a: Answer, path: Tuple[str, ...], pic: Dict[str, float]) -> Tuple[str, ...]:
        """Detail-free features of how an answer was reached: what a shape is made of."""
        s = a.strength
        facts = _facts(a)
        out = ["sure" if s >= 0.8 else "fair" if s >= 0.65 else "weak",
               "no_facts" if not facts else "one_fact" if len(facts) == 1 else "chain",
               "guessed" if len(path) > 1 else "direct",
               "rich" if len(pic) >= RICH else "sparse"]
        if any((e := self.g.edge(*f)) is not None and e.source in ("concluded", "told") for f in facts):
            out.append("on_conclusion")
        return tuple(out)

    def touches(self, q: Question) -> Tuple[str, ...]:
        return tuple(dict.fromkeys([q.s, q.o] + self.g.ascend(q.s)))

    # ------------------------------------------------------------------ the voice
    def _with_posts(self, q: Question, proposer: str, method: str) -> Optional[Answer]:
        posted = PROPOSERS[proposer](self.g, q)
        added = []
        for e in posted:
            if self.g.edge(*e.key) is None:
                added.append(self.g.link(e.src, e.kind, e.dst, e.f * 0.9, 1.0, f"tentative:{proposer}"))
        if self._ws is not None:
            self._ws.note(step="posted", by=proposer, facts=[list(e.key) for e in added])
        try:
            return self.app.methods[method](self.g, q)
        finally:
            for e in added:
                self.g.out[e.src][e.kind].pop(e.dst, None)
                self.g.inn[e.dst][e.kind].pop(e.src, None)

    def _route(self, q: Question, route: Tuple[str, ...]) -> Optional[Answer]:
        if len(route) == 2 and route[0] in PROPOSERS and route[1] in self.app.methods:
            a = self._with_posts(q, route[0], route[1])
        elif len(route) == 1 and route[0] in self.app.methods:
            a = self.app.methods[route[0]](self.g, q)
        else:
            return None
        return a if a is not None and a.strength >= self.app.floor else None

    def _reason(self, q: Question):
        def run(ws: Workspace, hint: Optional[Tuple[str, ...]]) -> Outcome:
            self._ws = ws
            try:
                ws.picture = self.picture(q)
                a, path = None, ()
                if hint:                      # a route that has worked here before goes first
                    a = self._route(q, tuple(hint))
                    path = tuple(hint) if a is not None else ()
                if a is None:
                    a, path = self.board.solve(self.g, q, explore=False, cooperate=True, combine=False)
                if a is None:
                    return Outcome("unknown", 0.0, (), (), self.touches(q), ("silent",))
                cues = self.cues(a, path, ws.picture)
                felt, rate = self.mind.feeling(q.situation, path, cues)
                if felt >= CAUTION:           # the gut feeling: ask a second route first
                    ws.note(step="wary", felt=round(felt, 3), miss_rate=round(rate, 3))
                    other = None
                    for name in self.app.order(q.situation, explore=False):
                        if self.app.trust(q.situation, name) < TRUSTED:
                            break                 # untrusted voices here are not worth asking
                        if name == a.method:
                            continue
                        b = self.app.methods[name](self.g, q)
                        if b is not None and b.strength >= self.app.floor:
                            other = b
                            break
                    if other is None and rate >= HOLD_BACK:
                        return Outcome("unknown", a.strength, path, _facts(a), self.touches(q),
                                       cues + (MARK + "held_back",), lean=_yn(a.yes))
                    if other is not None and other.yes != a.yes:
                        ta = self.app.trust(q.situation, a.method) * a.strength * (1 - 0.5 * felt)
                        tb = self.app.trust(q.situation, other.method) * other.strength
                        if tb > ta:
                            a, path = other, (other.method,)
                    cues = cues + (MARK + "checked",)
                return Outcome(_yn(a.yes), a.strength, path, _facts(a), self.touches(q), cues)
            finally:
                self._ws = None
        return run

    def _rerun(self, q: Question):
        def run(ws: Workspace, route: Tuple[str, ...]) -> Optional[Outcome]:
            self._ws = ws
            try:
                ws.picture = self.picture(q)
                a = self._route(q, route)
                if a is None:
                    return None
                return Outcome(_yn(a.yes), a.strength, route, _facts(a), self.touches(q),
                               self.cues(a, route, ws.picture))
            finally:
                self._ws = None
        return run

    # ------------------------------------------------------------------ asking and keeping
    def _write(self, q: Question, u: Understanding, source: str) -> None:
        """A conclusion about a kind goes into the map, where its members inherit it.
        One about a single thing or event stays in the kept understanding only: written
        in, it would stand in the map as a shortcut with no trace of what it rests on,
        and imagined changes and analogies would treat it as a source fact."""
        if not self.write_back or u.status not in ("yes", "no") or q.extra or q.kind not in LINK_INFO:
            return
        if not (self.g.incoming(q.s, "is_a") or self.g.incoming(q.s, "instance_of")):
            return
        e = self.g.edge(q.s, q.kind, q.o)
        if e is not None and e.source not in ("concluded", "told"):
            return
        if e is not None:
            self._unlink(q.s, q.kind, q.o)
        self.g.link(q.s, q.kind, q.o, 1.0 if u.status == "yes" else 0.0, 1.0, source)

    def _unlink(self, s, kind, o):
        self.g.out[s][kind].pop(o, None)
        self.g.inn[o][kind].pop(s, None)

    def ask(self, q: Question) -> Understanding:
        key = qkey(q, self.world)
        self.asked[key] = q
        u = self.mind.think(key, q.situation, self._reason(q))
        if u.uses == 0:
            self._write(q, u, "told" if u.route == ("told",) else "concluded")
        return u

    def take_back(self, key) -> None:
        """A reopened conclusion loses its written-back link before it is thought again."""
        _, _, s, kind, o, _ = key
        e = self.g.edge(s, kind, o)
        if e is not None and e.source == "concluded":
            self._unlink(s, kind, o)

    def judged(self, q: Question, truth: bool) -> Optional[bool]:
        key = qkey(q, self.world)
        right = self.mind.judged(key, _yn(truth))
        u = self.mind.conclusions.get(key)
        if u is not None and u.route == ("told",):
            self._write(q, u, "told")
        return right

    def learn(self, fact: Tuple[str, str, str], about, apply) -> Dict[str, int]:
        """New information: put it in the map, let it bear on kept conclusions, recheck
        those it has shaken by rerunning their saved route."""
        apply(self.g)
        mine = lambda key: key[0] == self.world            # noqa: E731
        if self.mind.keep_transcripts:
            due = self.mind.changed_by_transcript(fact, about, scope=mine)
        else:
            up = set(self.g.ascend(fact[0]))

            def bearing(u: Understanding) -> float:
                """A new fact on the same relation, about something this conclusion went
                through or a kind beneath one, clashes with it head on."""
                _, _, s, kind, o, _ = u.key
                if fact[1] != kind or fact[2] != o:
                    return 0.0
                went_through = set(u.touches) | {x for f in u.rests_on for x in (f[0], f[-1])}
                return 0.6 if fact[0] in went_through or went_through & up else 0.0
            due = self.mind.changed(fact, about, bearing=bearing, scope=mine)
        before = dict(self.mind.rechecks)
        for key in due:
            q = self.asked.get(key)
            if q is None:
                continue
            self.take_back(key)
            u = self.mind.recheck(key, self._rerun(q), self._reason(q))
            if u is not None and u.uses == 0:
                self._write(q, u, "concluded")
        return {"due": len(due),
                "confirmed": self.mind.rechecks["confirmed"] - before["confirmed"],
                "revised": self.mind.rechecks["revised"] - before["revised"]}


# ---------------------------------------------------------------------------- the worlds' changes
def _leaf_of(g: ConceptGraph, ind: str) -> Optional[str]:
    up = [e.dst for e in g.edges(ind, "instance_of")]
    return up[0] if up else None


def _stranger_kind(g: ConceptGraph, x: str) -> Optional[str]:
    marks = {e.dst for e in g.edges(x, "has_property")}
    leaves = [e.src for m in marks for e in g.incoming(m, "has_property")
              if g.edges(e.src, "is_a") and e.src != x]
    return max(sorted(set(leaves)), key=leaves.count) if leaves else None


def world_changes(g: ConceptGraph, qs: List[Question], rng: random.Random):
    """Facts that change after the first rounds, and which answers they flip.
    Returns [(kind_of_change, fact, about, flips {question index: new truth}, apply)]."""
    changes = []
    strangers = {q.s: _stranger_kind(g, q.s) for q in qs if q.situation == "unknown"}
    by_leaf = defaultdict(list)          # a kind turns out to be an exception
    for i, q in enumerate(qs):
        if q.situation == "inherit" and q.answer:
            leaf = _leaf_of(g, q.s)
            if leaf is None:
                continue
            mids = [e.dst for e in g.edges(leaf, "is_a")]
            if mids and any(e.dst == q.o for e in g.edges(mids[0], "capable_of")) and \
                    g.edge(leaf, "capable_of", q.o) is None:
                by_leaf[(leaf, q.o)].append(i)
    for (leaf, ab) in rng.sample(sorted(by_leaf), min(3, len(by_leaf))):
        flips = {i: False for i in by_leaf[(leaf, ab)]}
        flips.update({i: False for i, q in enumerate(qs)            # its unnamed members too
                      if q.situation == "unknown" and strangers.get(q.s) == leaf and q.o == ab})
        changes.append(("exception", (leaf, "capable_of", ab), {leaf}, flips,
                        lambda g, leaf=leaf, ab=ab: g.link(leaf, "capable_of", ab, 0.0, 3.0, "told")))
    cut_edges = set()                    # a cause is found not to hold: the chain through it breaks
    for i, q in enumerate(qs):
        if q.situation != "cause" or not q.answer:
            continue
        path = next((c.support for c in g.chain(q.s, "causes") if c.edge.dst == q.o), ())
        if len(path) < 2:
            continue
        cut = path[1]
        if cut in cut_edges or g.imagine(cut, (q.s, "causes", q.o)):
            continue                     # only a link every route depends on
        cut_edges.add(cut)

        def apply(g, a=cut[0], b=cut[2]):
            g.out[a]["causes"].pop(b, None)
            g.inn[b]["causes"].pop(a, None)
        flips = {j: False for j, other in enumerate(qs)
                 if other.situation == "cause" and other.answer and not other.extra
                 and not g.imagine(cut, (other.s, "causes", other.o))}
        changes.append(("retraction", cut, {cut[0], cut[2]}, flips, apply))
        if len(cut_edges) >= 2:
            break
    told = set()                         # a gap filled: something of unknown kind is told its kind
    for q in qs:
        if q.situation != "unknown" or q.s in told or not strangers.get(q.s):
            continue
        leaf = strangers[q.s]
        told.add(q.s)
        changes.append(("gap_filled", (q.s, "instance_of", leaf), {q.s}, {},
                        lambda g, s=q.s, leaf=leaf: g.link(s, "instance_of", leaf, 4.0, 4.0, "told")))
        if len(told) >= 3:
            break
    return changes


# ---------------------------------------------------------------------------- the validation
AGENTS = {
    "keeps_everything": dict(keep_transcripts=True),
    "transient": dict(),
    "transient_no_shapes": dict(keep_shapes=False),
    "transient_no_patterns": dict(keep_patterns=False),
    "conclusions_without_evidence": dict(keep_evidence=False),
    "keeps_nothing": dict(keep_conclusions=False, keep_patterns=False, keep_shapes=False,
                          keep_evidence=False),
}


def _mark(u: Understanding, truth: bool) -> Optional[int]:
    if u.status not in ("yes", "no"):
        return None
    return int((u.status == "yes") == truth)


def _score(rows):
    right = sum(1 for r in rows if r == 1)
    wrong = sum(1 for r in rows if r == 0)
    return {"asked": len(rows), "right": right, "wrong": wrong, "silent": len(rows) - right - wrong,
            "accuracy": round(right / len(rows), 3) if rows else 0.0,
            "precision": round(right / (right + wrong), 3) if right + wrong else 0.0}


def _sig(u: Understanding):
    return (u.situation, u.route, u.shape_cues)


def run_agent(name: str, trained: Applicator, train_seeds, test_seeds, noise: float) -> Dict:
    kw = AGENTS[name]
    mind = Mind(**kw)
    missed = set()               # every miss's shape seen so far, to count repeats for every agent
    # experience before the test: patterns and shapes form, conclusions stay with their world
    for seed in train_seeds:
        g, qs = build_world(seed, noise)
        t = Thinker(g, copy.deepcopy(trained), mind, world=("train", seed))
        for q in qs:
            u = t.ask(q)
            sig = _sig(u)
            right = t.judged(q, q.answer) if mind.keep_conclusions else (
                None if u.said is None else u.said == _yn(q.answer))
            if right is False:
                missed.add(sig)
    mind.conclusions.clear()
    mind.transcripts.clear()
    phases = defaultdict(list)
    calls = defaultdict(int)
    tally = {"misses": 0, "repeat_misses": 0, "held_back": 0, "held_back_would_miss": 0}
    recheck = {"due": 0, "confirmed": 0, "revised": 0, "needed": 0}
    restart_same = None
    for seed in test_seeds:
        g, qs = build_world(seed, noise)
        t = Thinker(g, copy.deepcopy(trained), mind, world=("test", seed))
        rng = random.Random(seed * 31 + 7)
        # P1 reason; told afterwards whether each answer held (and the truth when it did not)
        before = t.calls
        for q in qs:
            u = t.ask(q)
            m = _mark(u, q.answer)
            phases["reason"].append(m)
            sig = _sig(u)
            if any(c == MARK + "held_back" for c in u.cues):
                tally["held_back"] += 1
                tally["held_back_would_miss"] += int(u.lean != _yn(q.answer))
            if m == 0:
                tally["misses"] += 1
                tally["repeat_misses"] += sig in missed
                missed.add(sig)
            t.judged(q, q.answer)
        calls["reason"] += t.calls - before
        # P2 asked again later
        before = t.calls
        for q in reversed(qs):
            phases["recall"].append(_mark(t.ask(q), q.answer))
        calls["recall"] += t.calls - before
        # P3 building on what it concluded: new members of kinds it generalized about
        before = t.calls
        for q in qs:
            if q.situation != "generalize":
                continue
            newcomer = f"new_{q.s}"
            g.add(newcomer, sort="thing")
            g.link(newcomer, "instance_of", q.s, 4.0, 4.0, "told")
            phases["build_on"].append(_mark(t.ask(Question("inherit", newcomer, q.kind, q.o,
                                                            answer=q.answer)), q.answer))
        calls["build_on"] += t.calls - before
        # P4 the world changes; what it shakes is rechecked; then everything is asked again
        truths = [q.answer for q in qs]
        needed = set()
        before = t.calls
        for kind, fact, about, flips, apply in world_changes(g, qs, rng):
            if mind.keep_conclusions:
                got = t.learn(fact, about, apply)
                for k in ("due", "confirmed", "revised"):
                    recheck[k] += got[k]
            else:
                apply(g)
            for i, new in flips.items():
                if truths[i] != new:
                    needed.add(i)
                truths[i] = new
            if kind == "gap_filled":
                needed.update(i for i, q in enumerate(qs) if q.s in about)
        for i, q in enumerate(qs):
            m = _mark(t.ask(q), truths[i])
            phases["after_change"].append(m)
            if i in needed:
                phases["changed_answers"].append(m)
        calls["after_change"] += t.calls - before
        recheck["needed"] += len(needed)
        # P5 a restart: save and load what is kept; asked again, nothing needs re-thinking
        if mind.keep_conclusions and restart_same is not False:
            back = Mind.from_dict(json.loads(json.dumps(mind.to_dict(), default=str)), **kw)
            t2 = Thinker(g, copy.deepcopy(trained), back, world=("test", seed))
            restart_same = all(t2.ask(q).status == t.ask(q).status for q in qs) and back.thoughts == 0
    out = {k: _score(v) for k, v in phases.items()}
    for k, v in calls.items():
        out[k]["method_calls"] = v
    out.update(tally)
    out["recheck"] = recheck
    out["restart_identical"] = restart_same
    out["kept_bytes"] = mind.footprint()
    out["steps_released"] = mind.released
    out["steps_kept"] = sum(len(s) for _, s in mind.transcripts)
    out["shapes"] = len(mind.shapes)
    out["routes"] = len(mind.patterns.routes)
    return out


def transient_experiments(train_seeds=range(1, 9), test_seeds=range(101, 109),
                          noises=(0.0, 0.2), rng_seed=5) -> Dict:
    results = {"spec": "Transient Reasoning and Persistent Understanding (Sir, Dec 11)",
               "agents": dict(AGENTS), "runs": {}}
    for noise in noises:
        app = Applicator(rng=random.Random(rng_seed))
        run_applicator(app, [build_world(s, noise) for s in train_seeds], learn=True,
                       cooperate=True, explore=True)
        results["runs"][f"noise_{noise}"] = {
            name: run_agent(name, app, train_seeds, test_seeds, noise) for name in AGENTS}
    return results
