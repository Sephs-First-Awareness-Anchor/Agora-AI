"""Stage 3 exams: does the starting map understand by convergence, and does it transfer?

Authored by Sunni (Sir) Morningstar and Cael Devo.

Five exams on engine/data/starting_map.txt, each scored against answers fixed before the
run (written by the same authors as the map: see the limits in docs/STARTING_MAP.md).

  A  convergence   sentences read onto the map: sense, scene roles, the families reached,
                   and what follows (does that thing give way under that act?)
  B  fragility     things never in the map, given only a kind or a material, physical and
                   abstract: fragility has to be worked out and carried across, keeping
                   differences (a ceasefire breaks but is not transparent)
  C  combinations  unfamiliar material + made-thing pairs: can a paper umbrella keep you dry?
  D  generalizing  new things known only by their kind, and causes several steps away
  E  hearsay       B-D again on copies of the map where each fact was heard three times
                   and each hearing is wrong one time in five; Agora thinks with transient
                   reasoning and learns the shape of its misses on the first copies, then
                   is tested on the rest

The applicator is the one trained on the stage 2 worlds, so what it learned there about
which methods suit which kind of question is what it brings to the map.
"""
from __future__ import annotations

import copy
import random
from typing import Dict, List, Optional, Tuple

from engine.concept_graph import ConceptGraph
from engine.concept_methods import Applicator, Blackboard, Question
from engine.concept_sim import add_noise, build_world, run_applicator
from engine.convergence import Converger
from engine.starting_map import load_map

# kind of question -> the stage 2 situation the applicator learned it under
SITUATION = {"breaks_under": "breaks", "has_property": "inherit", "can_be": "inherit",
             "needs": "inherit", "made_of": "inherit", "capable_of": "inherit",
             "permitted": "deontic", "causes": "cause", "used_for": "function"}

DIRECTIVE_FAMILIES = ["Existence", "Properties", "Agency", "Space", "Time", "Interaction",
                      "Change", "Causality", "Possibility"]

# ---------------------------------------------------------------------------- exam A
SENTENCES = [
    # text, the thing, the act, does it give way (expected), note
    ("The glass might break if I drop it", "drinking_glass", "drop", True),
    ("A steel bowl won't break if you drop it", "steel_bowl", "drop", False),
    ("A stone won't crack if you drop it", "stone", "drop", False),
    ("If you hit the window with a hammer it will shatter", "window", "hit", True),
    ("The agreement could fall apart after the betrayal", "agreement", "betrayal", True),
    ("Our friendship might break after a slight", "friendship", "slight", False),
    ("The truce could collapse after a provocation", "truce", "provocation", True),
    ("The vase could break if the cat knocks it off the shelf", "vase", "fall_down", True),
]


def exam_a(app: Applicator) -> Dict[str, object]:
    g = load_map()
    conv = Converger(g, copy.deepcopy(app))
    rows = []
    for text, thing, act, gives in SENTENCES:
        r = conv.read(text)
        brk = next((d for d in r.derived if str(d.get("question", "")).endswith(f"breaks under {r.roles.get('act')}")), None)
        said = None if brk is None else brk["yes"]
        rows.append({"text": text, "roles": dict(r.roles), "negated": r.negated,
                     "thing_right": r.roles.get("thing") == thing,
                     "act_right": r.roles.get("act") == act,
                     "gives_way": said, "expected": gives,
                     "right": said == gives and r.roles.get("act") == act,
                     "routes": brk["routes"] if brk else [],
                     "families": r.active_families(),
                     "derived": [{k: v for k, v in d.items() if k != "routes"} for d in r.derived]})
    first = conv.read(SENTENCES[0][0])
    fams = first.active_families()
    ranked = sorted(first.families.items(), key=lambda kv: -kv[1])
    return {"sentences": rows,
            "right": sum(r["right"] for r in rows), "asked": len(rows),
            "glass_sentence": {"families_reached": fams,
                               "directive_families_reached": [f for f in DIRECTIVE_FAMILIES if f in fams],
                               "directive_families_missing": [f for f in DIRECTIVE_FAMILIES if f not in fams],
                               "other_families": [f for f in fams if f not in DIRECTIVE_FAMILIES],
                               "ranked": [(f, round(a, 2)) for f, a in ranked]}}


# ---------------------------------------------------------------------------- exam B
def _add_things(g: ConceptGraph) -> None:
    """Things the map has never seen, each given only a kind and/or a material."""
    for name, kind, mat in (("goblet", "cup", "glass"), ("thermos", "bottle", "steel"),
                            ("ornament", None, "glass"), ("flowerpot", "container", "clay"),
                            ("anvil", None, "iron"), ("snow_globe", "container", "glass")):
        g.add(name, sort="thing")
        if kind:
            g.link(name, "is_a", kind, 4.0, 4.0, "told")
        g.link(name, "made_of", mat, 4.0, 4.0, "told")
    for name, kind in (("ceasefire", "truce"), ("coalition", "alliance")):
        g.add(name, sort="abstract")
        g.link(name, "is_a", kind, 4.0, 4.0, "told")
    g.compose("agreement", "fragile", "fragile_agreement")
    g.compose("friendship", "sturdy", "sturdy_friendship")
    g.compose("trust", "fragile", "fragile_trust")


FRAGILITY = [
    # physical, held out
    ("goblet", "breaks_under", "drop", True), ("goblet", "has_property", "fragile", True),
    ("goblet", "has_property", "transparent", True), ("goblet", "can_be", "repair", False),
    ("thermos", "breaks_under", "drop", False), ("thermos", "has_property", "fragile", False),
    ("thermos", "has_property", "transparent", False),
    ("ornament", "breaks_under", "drop", True), ("ornament", "has_property", "fragile", True),
    ("flowerpot", "breaks_under", "drop", True), ("flowerpot", "has_property", "fragile", True),
    ("anvil", "breaks_under", "hammer_blow", False), ("anvil", "has_property", "fragile", False),
    ("snow_globe", "breaks_under", "drop", True), ("snow_globe", "has_property", "transparent", True),
    # abstract, held out: fragility carried across, differences kept
    ("ceasefire", "breaks_under", "provocation", True), ("ceasefire", "breaks_under", "slight", False),
    ("ceasefire", "needs", "care_act", True), ("ceasefire", "can_be", "repair", True),
    ("ceasefire", "has_property", "transparent", False), ("ceasefire", "made_of", "glass", False),
    ("ceasefire", "has_property", "fragile", True),
    ("coalition", "breaks_under", "betrayal", True), ("coalition", "breaks_under", "slight", False),
    ("fragile_agreement", "breaks_under", "argument", True),
    ("agreement", "breaks_under", "argument", False),
    ("fragile_agreement", "has_property", "fragile", True),
    ("sturdy_friendship", "breaks_under", "argument", False),
    ("sturdy_friendship", "breaks_under", "betrayal", True),
    ("fragile_trust", "breaks_under", "argument", True),
]

# ---------------------------------------------------------------------------- exam C
COMBINATIONS = [
    ("steel", "hammer", "strike", True), ("wood", "chair", "sit_on", True),
    ("glass", "window", "see_through", True), ("rubber", "boot", "walk_in", True),
    ("porcelain", "teapot", "brew_tea", True), ("stone", "bridge", "cross_gap", True),
    ("steel", "helmet", "protect_head", True), ("plastic", "umbrella", "keep_dry", True),
    ("cloth", "pillow", "rest_head", True), ("wood", "ladder", "climb_up", True),
    ("glass", "bottle", "hold_liquid", True), ("iron", "key", "open_lock", True),
    ("paper", "umbrella", "keep_dry", False), ("chocolate", "teapot", "brew_tea", False),
    ("glass", "hammer", "strike", False), ("steel", "pillow", "rest_head", False),
    ("paper", "bridge", "cross_gap", False), ("ice", "teapot", "brew_tea", False),
    ("wax", "key", "open_lock", False), ("rubber", "knife", "cut", False),
    ("glass", "helmet", "protect_head", False), ("paper", "boot", "walk_in", False),
    ("cloth", "window", "see_through", False), ("glass", "slipper", "walk_in", False),
    ("paper", "ladder", "climb_up", False), ("wood", "window", "see_through", False),
]

# ---------------------------------------------------------------------------- exam D
def _add_young(g: ConceptGraph) -> None:
    for name, kind, sort in (("kitten", "cat", "thing"), ("puppy", "dog", "thing"),
                             ("toddler", "child", "agent"), ("sapling", "tree", "thing"),
                             ("penguin_chick", "penguin", "thing")):
        g.add(name, sort=sort)
        g.link(name, "is_a", kind, 4.0, 4.0, "told")


GENERALIZING = [
    ("kitten", "capable_of", "climb_up", True), ("kitten", "capable_of", "hunt", True),
    ("puppy", "capable_of", "swim", True), ("puppy", "capable_of", "bark", True),
    ("toddler", "permitted", "drive", False), ("toddler", "permitted", "play", True),
    ("toddler", "needs", "care_act", True), ("sapling", "made_of", "wood", True),
    ("penguin_chick", "capable_of", "fly", False), ("penguin_chick", "capable_of", "swim", True),
    ("storm", "causes", "wet", True), ("drop", "causes", "impact", True),
    ("storm", "causes", "slippery", True), ("drop", "causes", "rain", False),
]


def exam_world() -> Tuple[ConceptGraph, List[Question], Dict[str, List[Question]]]:
    """The map with the held-out things added, and every B-D question."""
    g = load_map()
    _add_things(g)
    _add_young(g)
    groups: Dict[str, List[Question]] = {"B_fragility": [], "C_combinations": [], "D_generalizing": []}
    for s, k, o, t in FRAGILITY:
        groups["B_fragility"].append(Question(SITUATION[k], s, k, o, answer=t))
    for mat, head, purpose, t in COMBINATIONS:
        name = g.compose(head, mat, f"{mat}_{head}")
        groups["C_combinations"].append(Question("function", name, "used_for", purpose, answer=t))
    for s, k, o, t in GENERALIZING:
        groups["D_generalizing"].append(Question(SITUATION[k], s, k, o, answer=t))
    return g, [q for qs in groups.values() for q in qs], groups


def _ask_all(g: ConceptGraph, app: Applicator, qs: List[Question]) -> Dict[str, object]:
    board = Blackboard(copy.deepcopy(app))
    rows, right, wrong = [], 0, 0
    for q in qs:
        a, path = board.solve(g, q, explore=False, cooperate=True, combine=False)
        voices = []
        for name, fn in board.app.methods.items():
            b = fn(g, q)
            if b is not None and b.strength >= board.app.floor:
                voices.append((name, b.yes))
        said = None if a is None else a.yes
        right += said is True and q.answer or said is False and not q.answer
        wrong += said is not None and said != q.answer
        rows.append({"q": f"{q.s} {q.kind} {q.o}", "expected": q.answer, "said": said,
                     "by": "+".join(path) if path else None,
                     "routes_agreeing": sum(1 for _, y in voices if said is not None and y == said),
                     "routes_disagreeing": sum(1 for _, y in voices if said is not None and y != said)})
    return {"asked": len(qs), "right": right, "wrong": wrong, "silent": len(qs) - right - wrong,
            "several_routes": sum(1 for r in rows if r["routes_agreeing"] >= 2), "rows": rows}


def learn_on(app: Applicator, g: ConceptGraph, qs: List[Question]) -> None:
    """Told the answers to some questions, credit every method that spoke on each."""
    for q in qs:
        for name, fn in app.methods.items():
            b = fn(g, q)
            if b is not None and b.strength >= app.floor:
                app.credit(q.situation, name, b.yes == q.answer)


def exam_c(app: Applicator) -> Dict[str, object]:
    """Combinations, first with what the applicator brings, then after being told the
    answers for half of them (alternate yes and no items) and tested on the other half."""
    g, _, groups = exam_world()
    qs = groups["C_combinations"]
    yes = [q for q in qs if q.answer]
    no = [q for q in qs if not q.answer]
    learn = yes[0::2] + no[0::2]
    test = yes[1::2] + no[1::2]
    before = _ask_all(g, app, test)
    taught = copy.deepcopy(app)
    learn_on(taught, g, learn)
    after = _ask_all(g, taught, test)
    return {"all_untaught": _ask_all(g, app, qs), "held_out_before_teaching": before,
            "held_out_after_teaching": after, "taught_on": len(learn),
            "trust_after": {m: round(taught.trust("function", m), 2) for m in
                            ("constraint_propagation", "kind_ladder", "structure_mapping",
                             "association_hops", "evidence_weight")}}


# ---------------------------------------------------------------------------- exam E
def exam_e(app: Applicator, learn_copies=range(1, 7), test_copies=range(7, 13), noise=0.2) -> Dict:
    """Hearsay on the map: the plain applicator against Agora thinking with transient
    reasoning (shapes of misses learned on the first copies, never their details)."""
    from engine.agora_thought import Thinker, _mark
    from engine.transient import MARK, Mind
    out = {}
    for label, kw in (("first_answer", None), ("first_answer_taught", None),
                      ("transient_with_shapes", dict()),
                      ("transient_no_shapes", dict(keep_shapes=False))):
        mind = Mind(**kw) if kw is not None else None
        taught = copy.deepcopy(app)
        tally = {"asked": 0, "right": 0, "wrong": 0, "silent": 0, "held_back": 0,
                 "held_back_would_miss": 0}
        for copy_no in list(learn_copies) + list(test_copies):
            g, qs, _ = exam_world()
            add_noise(g, noise, copy_no)
            testing = copy_no in test_copies
            if mind is None:
                if not testing and label == "first_answer_taught":
                    learn_on(taught, g, qs)       # the applicator itself told the answers
                if testing:
                    got = _ask_all(g, taught, qs)
                    for k in ("asked", "right", "wrong", "silent"):
                        tally[k] += got[k]
                continue
            t = Thinker(g, copy.deepcopy(app), mind, world=("map", copy_no))
            for q in qs:
                u = t.ask(q)
                if testing:
                    m = _mark(u, q.answer)
                    tally["asked"] += 1
                    tally["right" if m == 1 else "wrong" if m == 0 else "silent"] += 1
                    if MARK + "held_back" in u.cues:
                        tally["held_back"] += 1
                        tally["held_back_would_miss"] += int(u.lean != ("yes" if q.answer else "no"))
                t.judged(q, q.answer)
            mind.conclusions.clear()           # each copy is its own life; shapes and routes carry
        if mind is not None:
            tally["shapes_kept"] = len(mind.shapes)
            tally["shape_bytes"] = mind.footprint()["shapes"]
        out[label] = tally
    return out


# ---------------------------------------------------------------------------- all of it
def trained_applicator(seed: int = 5) -> Applicator:
    app = Applicator(rng=random.Random(seed))
    run_applicator(app, [build_world(s, 0.0) for s in range(1, 9)], learn=True,
                   cooperate=True, explore=True)
    return app


def stage3_exams() -> Dict[str, object]:
    app = trained_applicator()
    g, qs, groups = exam_world()
    res: Dict[str, object] = {"A_convergence": exam_a(app)}
    for name, group in groups.items():
        res[name] = exam_c(app) if name == "C_combinations" else _ask_all(g, app, group)
    res["E_hearsay"] = exam_e(app)
    return res


def word_coverage(sizes=(500, 1000, 2000, 4000, 8000)) -> Dict[str, object]:
    """How much of everyday English the map's own words reach, measured against the
    commonness order of the WordNet pack Agora carries now (engine/data/general_knowledge.json).
    Function words are left out; a word counts when the map's reader can look it up
    (with its simple endings stripped)."""
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parent / "data" / "general_knowledge.json")
                      .read_text(encoding="utf-8"))
    order, fw = data["order"], set(data["function_words"])
    conv = Converger(load_map())
    out = {"map_words": len(conv.g.lexicon)}
    for n in sizes:
        top = [w for w in order[:n] if w not in fw]
        hit = sum(1 for w in top if conv.lookup(w))
        out[f"top_{n}"] = {"content_words": len(top), "map_knows": hit,
                           "share": round(hit / len(top), 3)}
    return out
