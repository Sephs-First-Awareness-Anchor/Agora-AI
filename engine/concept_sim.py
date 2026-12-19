"""Stage 2 experiments: worlds with a hidden truth, questions about them, and scoring.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Each world is generated from a seed. Agora is given part of it as a concept graph and
asked about the rest. The hidden truth only scores the answers; nothing from it is
added to the graph. These worlds are test benches for the ways of moving, not Agora's
knowledge: the real starting map is stage 3.

Situations asked about:
  inherit     does this one have what its kind has (with exceptions)?
  unknown     same, for a thing whose kind is never stated (needs a guess at its kind)
  generalize  does the whole kind do what all its known members do?
  order       which came first, several steps apart?
  cause       does this lead to that, several steps on?
  what_if     without this cause, would that still follow?
  compare     which is bigger on some quality?
  breaks      does this give way under that force?
  analogy     does what holds for one case hold for an unfamiliar one?
  deontic     may this kind of doer do this kind of act?
"""
from __future__ import annotations

import random
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from engine.concept_graph import ConceptGraph
from engine.concept_methods import (METHODS, Applicator, Blackboard, Question,
                                    m_association_hops, m_structure_mapping)

SITUATIONS = ("inherit", "unknown", "generalize", "order", "cause", "what_if", "compare",
              "breaks", "analogy", "deontic")

SYL = ["ka", "lo", "mi", "ru", "te", "zo", "bi", "na", "ve", "pu", "shi", "do", "ri", "fa"]


def _name(rng, used):
    while True:
        n = "".join(rng.choice(SYL) for _ in range(rng.choice((2, 3))))
        if n not in used:
            used.add(n)
            return n


STRUCTURAL = {"is_a", "instance_of"}


def add_noise(g: ConceptGraph, noise: float, seed: int, looks: int = 3) -> None:
    """Hearsay instead of clean facts: every stated fact (kind links aside) is seen
    `looks` times, and each look is wrong with chance `noise`. The question's truth stays
    the same; only what Agora was told gets muddied."""
    if noise <= 0:
        return
    rng = random.Random(seed * 7919 + 17)
    for src in sorted(g.out):
        for kind in sorted(g.out[src]):
            if kind in STRUCTURAL:
                continue
            for dst in sorted(g.out[src][kind]):
                e = g.out[src][kind][dst]
                true_val = e.f >= 0.5
                said = sum(1 for _ in range(looks) if (rng.random() >= noise) == true_val)
                e.pos, e.total = float(said), float(looks)


def build_world(seed: int, noise: float = 0.0) -> Tuple[ConceptGraph, List[Question]]:
    rng = random.Random(seed)
    g = ConceptGraph()
    qs: List[Question] = []
    used = set()

    # --- kinds with properties and exceptions --------------------------------------
    tops = []
    for _ in range(2):
        top = _name(rng, used)
        g.add(top, sort="thing")
        tops.append(top)
        abilities = [_name(rng, used) for _ in range(3)]
        for a in abilities:
            g.add(a, sort="act")
        g.link(top, "capable_of", abilities[0])
        for _ in range(3):
            mid = _name(rng, used)
            g.add(mid, sort="thing")
            g.link(mid, "is_a", top)
            mid_ab = _name(rng, used)
            g.link(mid, "capable_of", mid_ab)
            for _ in range(3):
                leaf = _name(rng, used)
                g.add(leaf, sort="thing")
                g.link(leaf, "is_a", mid)
                exception = rng.random() < 0.3
                if exception:
                    g.link(leaf, "capable_of", mid_ab, pos=0.0, total=3.0)
                members = []
                for _ in range(3):
                    ind = _name(rng, used)
                    g.add(ind, sort="thing")
                    g.link(ind, "instance_of", leaf)
                    members.append(ind)
                    truth_ab = not exception
                    qs.append(Question("inherit", ind, "capable_of", mid_ab, answer=truth_ab))
                    qs.append(Question("inherit", ind, "capable_of", abilities[0], answer=True))
                # kind-level fact withheld; members' own facts given (induction)
                trait = _name(rng, used)
                holds_for_kind = rng.random() < 0.6
                for m in members:
                    g.link(m, "has_property", trait, pos=1.0 if holds_for_kind else 0.0, total=1.0)
                qs.append(Question("generalize", leaf, "has_property", trait, answer=holds_for_kind))
                # a thing of this kind whose kind is never stated: only two marks it shares
                # with its kind, so answering needs a guess at its kind first
                stranger = _name(rng, used)
                g.add(stranger, sort="thing")
                for _ in range(2):
                    mark = _name(rng, used)
                    g.link(leaf, "has_property", mark)
                    g.link(stranger, "has_property", mark)
                    for m in members:
                        g.link(m, "has_property", mark)
                qs.append(Question("unknown", stranger, "capable_of", abilities[0], answer=True))
                qs.append(Question("unknown", stranger, "capable_of", mid_ab, answer=not exception))

    # --- time order -------------------------------------------------------------------
    for _ in range(3):
        evs = [_name(rng, used) for _ in range(6)]
        for e in evs:
            g.add(e, sort="event")
        for a, b in zip(evs, evs[1:]):
            g.link(a, "before", b)
        for _ in range(4):
            i, j = sorted(rng.sample(range(6), 2))
            if j - i < 2:
                continue
            if rng.random() < 0.5:
                qs.append(Question("order", evs[i], "before", evs[j], answer=True))
            else:
                qs.append(Question("order", evs[j], "before", evs[i], answer=False))

    # --- causes and what-ifs ------------------------------------------------------------
    for _ in range(3):
        ch = [_name(rng, used) for _ in range(5)]
        for e in ch:
            g.add(e, sort="event")
        for a, b in zip(ch, ch[1:]):
            g.link(a, "causes", b)
        other = _name(rng, used)
        g.add(other, sort="event")
        g.link(ch[0], "causes", other)
        qs.append(Question("cause", ch[0], "causes", ch[3], answer=True))
        qs.append(Question("cause", ch[2], "causes", other, answer=False))
        qs.append(Question("what_if", ch[0], "causes", ch[4], extra={"without": (ch[1], "causes", ch[2])},
                           answer=False))
        qs.append(Question("what_if", ch[0], "causes", other, extra={"without": (ch[1], "causes", ch[2])},
                           answer=True))

    # --- comparison on a quality ----------------------------------------------------------
    things = [n for n, c in g.concepts.items() if c.sort == "thing"][:12]
    for t in things:
        g.concepts[t].dims["size"] = round(rng.random(), 2)
    for _ in range(6):
        a, b = rng.sample(things, 2)
        if abs(g.concepts[a].dims["size"] - g.concepts[b].dims["size"]) < 0.08:
            continue
        qs.append(Question("compare", a, "more_than", b, extra={"dim": "size"},
                           answer=g.concepts[a].dims["size"] > g.concepts[b].dims["size"]))

    # --- breaking: materials resist, forces push ---------------------------------------
    mats = {}
    for _ in range(4):
        m = _name(rng, used)
        g.add(m, sort="thing", dims={"resistance": round(rng.uniform(0.1, 0.9), 2)})
        mats[m] = g.concepts[m].dims["resistance"]
    forces = {}
    for _ in range(3):
        f = _name(rng, used)
        g.add(f, sort="event", dims={"force": round(rng.uniform(0.15, 0.85), 2)})
        forces[f] = g.concepts[f].dims["force"]
    for m, r in mats.items():
        for _ in range(2):
            obj = _name(rng, used)
            g.add(obj, sort="thing")
            g.link(obj, "is_a", m)          # an object of that material inherits its resistance
            f = rng.choice(sorted(forces))
            if abs(forces[f] - r) < 0.05:
                continue
            qs.append(Question("breaks", obj, "breaks_under", f, answer=forces[f] > r))

    # --- analogy: shared structure across sorts, surface stays home --------------------
    stress, loss, care = (_name(rng, used) for _ in range(3))
    for n in (stress, loss, care):
        g.add(n, sort="event")
    g.add(stress, dims={"force": 0.6})
    roles_fragile = [("breaks_under", stress), ("leads_to", loss), ("needs", care)]
    hold, fill = _name(rng, used), _name(rng, used)
    g.add(hold, sort="event")
    g.add(fill, sort="event")
    roles_container = [("contains", fill), ("used_for", hold), ("needs", care)]
    cases = []
    for sort in ("thing", "abstract", "thing", "abstract", "thing", "abstract"):
        for schema, roles, res in (("fragile", roles_fragile, 0.2), ("container", roles_container, 0.8)):
            c = _name(rng, used)
            g.add(c, sort=sort, dims={"resistance": round(res + rng.uniform(-0.1, 0.1), 2)})
            look = _name(rng, used)
            g.add(look, sort="quality")
            g.link(c, "has_property", look)
            cases.append((c, schema, roles, sort, look))
    # the known cases: all their roles given
    known = cases[:4]
    for c, schema, roles, sort, look in known:
        for k, o in roles:
            g.link(c, k, o)
    # distractors share a known case's looks but not its structure
    for c, schema, roles, sort, look in known[:2]:
        d = _name(rng, used)
        g.add(d, sort=sort, dims={"resistance": 0.85 if schema == "fragile" else 0.15})
        g.link(d, "has_property", look)
        g.link(d, "has_property", _name(rng, used))
        g.link(d, "needs", care)
        other_roles = roles_container if schema == "fragile" else roles_fragile
        g.link(d, other_roles[0][0], other_roles[0][1])
        qs.append(Question("analogy", d, roles[0][0], roles[0][1], answer=False))
    # unfamiliar cases: two roles given, the third asked; plus a known case's looks asked
    for c, schema, roles, sort, look in cases[4:]:
        for k, o in roles[1:]:
            g.link(c, k, o)
        qs.append(Question("analogy", c, roles[0][0], roles[0][1], answer=True))
        donor = next(k for k in known if k[1] == schema and k[3] != sort)
        qs.append(Question("analogy", c, "has_property", donor[4], answer=False))

    # --- what may be done -----------------------------------------------------------------
    person, child = _name(rng, used), _name(rng, used)
    g.add(person, sort="agent")
    g.add(child, sort="agent")
    g.link(child, "is_a", person)
    harm, aid = _name(rng, used), _name(rng, used)
    g.link(person, "forbidden", harm)
    g.link(person, "permitted", aid)
    for parent, verdict in ((harm, "forbidden"), (aid, "permitted")):
        for _ in range(3):
            act = _name(rng, used)
            g.link(act, "is_a", parent)
            asker = rng.choice((person, child))
            qs.append(Question("deontic", asker, "permitted", act, answer=(verdict == "permitted")))
    rng.shuffle(qs)
    add_noise(g, noise, seed)
    return g, qs


# ---------------------------------------------------------------------------- scoring
def score_method(name: str, worlds: List[Tuple[ConceptGraph, List[Question]]]) -> Dict[str, Dict[str, int]]:
    """Per situation: how often this method answered, and how often rightly."""
    out: Dict[str, Dict[str, int]] = defaultdict(lambda: {"asked": 0, "answered": 0, "right": 0})
    fn = METHODS[name]
    for g, qs in worlds:
        for q in qs:
            row = out[q.situation]
            row["asked"] += 1
            a = fn(g, q)
            if a is None or a.strength < 0.55:
                continue
            row["answered"] += 1
            row["right"] += int(a.yes == q.answer)
    return dict(out)


def run_applicator(app: Applicator, worlds, learn: bool, cooperate: bool = True,
                   explore: bool = True, combine: bool = False) -> Dict[str, object]:
    board = Blackboard(app)
    tally: Dict[str, List[int]] = defaultdict(lambda: [0, 0, 0])     # asked, right, wrong
    cooperations = 0
    for g, qs in worlds:
        for q in qs:
            a, path = board.solve(g, q, explore=explore, cooperate=cooperate, combine=combine)
            row = tally[q.situation]
            row[0] += 1
            if a is not None:
                right = a.yes == q.answer
                row[1 if right else 2] += 1
                if len(path) > 1:
                    cooperations += 1
                    if right:
                        g.record_pathway(path)
            if learn:
                # every method that spoke is credited on its own answer, not only the winner
                best = {}
                for each in board.spoken:           # one credit per method, its surest answer
                    if each.method not in best or each.strength > best[each.method].strength:
                        best[each.method] = each
                for each in best.values():
                    app.credit(q.situation, each.method, each.yes == q.answer)
    asked = sum(r[0] for r in tally.values())
    right = sum(r[1] for r in tally.values())
    wrong = sum(r[2] for r in tally.values())
    per = {s: round(r[1] / r[0], 3) for s, r in tally.items() if r[0]}
    return {"asked": asked, "right": right, "wrong": wrong, "silent": asked - right - wrong,
            "accuracy": round(right / asked, 3) if asked else 0.0,
            "precision": round(right / (right + wrong), 3) if right + wrong else 0.0,
            "mean_over_situations": round(sum(per.values()) / len(per), 3) if per else 0.0,
            "cooperations": cooperations,
            "by_situation": {s: {"asked": r[0], "right": r[1], "wrong": r[2]} for s, r in sorted(tally.items())}}


class FixedOrder(Applicator):
    """A baseline that always tries the methods in one fixed order and never learns."""

    def __init__(self, order: List[str], **kw):
        super().__init__(**kw)
        self._fixed = order

    def order(self, situation: str, explore: bool = True) -> List[str]:
        return list(self._fixed)


class SingleMethod(Applicator):
    def __init__(self, name: str, **kw):
        super().__init__(methods={name: METHODS[name]}, **kw)


def analogy_exam(worlds) -> Dict[str, Dict[str, int]]:
    """Old analogy (shared links) against structure mapping, on analogy questions only."""
    out = {}
    for label, fn in (("old_shared_links", m_association_hops), ("structure_mapping", m_structure_mapping)):
        asked = answered = right = 0
        for g, qs in worlds:
            for q in qs:
                if q.situation != "analogy":
                    continue
                asked += 1
                a = fn(g, q)
                if a is None or a.strength < 0.55:
                    continue
                answered += 1
                right += int(a.yes == q.answer)
        out[label] = {"asked": asked, "answered": answered, "right": right,
                      "wrong": answered - right,
                      "accuracy": round(right / asked, 3) if asked else 0.0}
    return out


def _short(r: Dict[str, object]) -> Dict[str, object]:
    keep = ("asked", "right", "wrong", "silent", "accuracy", "precision", "mean_over_situations",
            "cooperations")
    out = {k: r[k] for k in keep}
    out["by_situation"] = {s: f"{v['right']}/{v['asked']} right, {v['wrong']} wrong"
                           for s, v in r["by_situation"].items()}
    return out


def stage2_experiments(train_seeds=range(1, 9), test_seeds=range(101, 109), rng_seed=5,
                       noise_levels=(0.0, 0.1, 0.2)) -> Dict[str, object]:
    """Train on some worlds, test on unseen ones, at several levels of hearsay."""
    res: Dict[str, object] = {"train_worlds": len(train_seeds), "test_worlds": len(test_seeds),
                              "noise_levels": list(noise_levels), "runs": {}}
    trained = {}
    for noise in noise_levels:
        test = lambda: [build_world(s, noise) for s in test_seeds]      # noqa: E731
        train = lambda: [build_world(s, noise) for s in train_seeds]    # noqa: E731
        run: Dict[str, object] = {}

        run["methods_by_situation"] = {}
        for name in METHODS:
            sc = score_method(name, test())
            run["methods_by_situation"][name] = {
                s: f"{v['right']}/{v['asked']} right, {v['answered'] - v['right']} wrong"
                for s, v in sorted(sc.items()) if v["answered"]}

        singles = {name: run_applicator(SingleMethod(name, rng=random.Random(rng_seed)), test(),
                                        learn=False, cooperate=False)["accuracy"] for name in METHODS}
        best = max(singles, key=singles.get)
        run["best_single_method"] = {"name": best, "accuracy": singles[best]}

        order = sorted(METHODS)
        random.Random(rng_seed).shuffle(order)
        run["fixed_order_no_learning"] = _short(run_applicator(
            FixedOrder(order, rng=random.Random(rng_seed)), test(), learn=False, cooperate=False))
        run["untrained_first_answer"] = _short(run_applicator(
            Applicator(rng=random.Random(rng_seed)), test(), learn=False, cooperate=False))

        app = Applicator(rng=random.Random(rng_seed))
        for _ in range(3):
            run_applicator(app, train(), learn=True, combine=True)
        run["trained_first_answer"] = _short(run_applicator(app, test(), learn=False,
                                                            cooperate=False, explore=False))
        run["trained_first_answer_cooperating"] = _short(run_applicator(
            app, test(), learn=False, cooperate=True, explore=False))
        fresh = test()
        run["trained_combined_cooperating"] = _short(run_applicator(
            app, fresh, learn=False, cooperate=True, explore=False, combine=True))
        lib = set()
        for g, _ in fresh:
            lib.update(g.library)
        run["pathways_promoted"] = sorted(lib)
        run["learned_table"] = app.table()
        run["analogy_exam"] = analogy_exam(test())
        res["runs"][f"noise_{noise}"] = run
        trained[noise] = app
    res["applicator"] = trained[noise_levels[0]].to_dict()
    return res
