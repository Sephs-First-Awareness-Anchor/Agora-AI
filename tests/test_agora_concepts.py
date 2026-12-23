#!/usr/bin/env python3
"""
Agora AI - the concept graph, its ways of moving, and the applicator (stage 2)
==============================================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Dec 11 directive and calls: the map is the reasoning; the frameworks are ways to
move through it; test which ways suit which situations and ship that as an applicator,
while Agora still finds its own steps for what it was not given. This checks
engine/concept_graph.py, engine/concept_methods.py and engine/concept_sim.py, and the
frozen run in docs/stage2_results.json (made by tools/run_stage2.py).

One combined test. Its bug roster names each check:
  C1 one set of moves    - every shared operation in the inventory is on the graph, and
                           every runnable method is one the inventory names
  C2 kinds and exceptions - a thing gets what its kind has, unless it or a nearer kind
                           says otherwise
  C3 force against give  - glass gives under a hammer, not under a tap; rock holds
  C4 analogy keeps differences - structure mapping carries relations, refuses to carry
                           looks across sorts, and beats the old shared-links analogy
  C5 applicator learns   - after training on some worlds it makes fewer wrong answers on
                           unseen ones than before training
  C6 methods cooperate   - a thing of unstated kind is answered only when guessing its kind
                           and climbing the kind ladder work together, and that pathway is
                           promoted once it recurs
  C7 survives a restart  - what the applicator learned saves and loads unchanged
  C8 frozen run sane     - the frozen results exist, are from this inventory of methods and
                           meet the floors reported to Sir
"""

import json
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import foundations as F  # noqa: E402
from engine.concept_graph import ConceptGraph  # noqa: E402
from engine.concept_methods import (METHODS, Applicator, Blackboard, Question,  # noqa: E402
                                    m_association_hops, m_force_dynamics, m_kind_ladder,
                                    m_structure_mapping)
from engine.concept_sim import build_world, run_applicator  # noqa: E402

RESULTS = ROOT / "docs" / "stage2_results.json"


class TestAgoraConcepts(unittest.TestCase):

    def test_concept_roster(self):
        roster = []

        def check(name, ok, detail=""):
            roster.append((name, bool(ok), detail))

        # C1 ---------------------------------------------------------------------------
        missing_ops = [op for op in F.OPERATIONS if not callable(getattr(ConceptGraph, op, None))]
        runnable = set(METHODS) - {"hypothesize", "generalize"}     # these two are operations
        unknown = sorted(runnable - {m.name for m in F.METHODS})
        check("C1 one set of moves", not missing_ops and not unknown, (missing_ops, unknown))

        # C2 ---------------------------------------------------------------------------
        g = ConceptGraph()
        g.link("bird", "capable_of", "fly")
        g.link("penguin", "is_a", "bird")
        g.link("penguin", "capable_of", "fly", pos=0.0, total=3.0)
        g.link("robin", "is_a", "bird")
        g.link("pingu", "instance_of", "penguin")
        g.link("rob", "instance_of", "robin")
        rob = m_kind_ladder(g, Question("inherit", "rob", "capable_of", "fly"))
        pingu = m_kind_ladder(g, Question("inherit", "pingu", "capable_of", "fly"))
        check("C2 kinds and exceptions",
              rob is not None and rob.yes and pingu is not None and not pingu.yes,
              (rob, pingu))

        # C3 ---------------------------------------------------------------------------
        g = ConceptGraph()
        g.add("glass", sort="thing", dims={"resistance": 0.2})
        g.add("rock", sort="thing", dims={"resistance": 0.9})
        g.add("tap", sort="event", dims={"force": 0.1})
        g.add("hammer", sort="event", dims={"force": 0.8})
        g.link("cup", "is_a", "glass")
        got = {(s, o): m_force_dynamics(g, Question("breaks", s, "breaks_under", o))
               for s in ("cup", "rock") for o in ("tap", "hammer")}
        want = {("cup", "tap"): False, ("cup", "hammer"): True,
                ("rock", "tap"): False, ("rock", "hammer"): False}
        check("C3 force against give",
              all(got[k] is not None and got[k].yes == v for k, v in want.items()),
              {k: (a.yes if a else None) for k, a in got.items()})

        # C4 ---------------------------------------------------------------------------
        worlds = [build_world(s) for s in (101, 102)]
        tally = {"old": [0, 0], "new": [0, 0]}
        for wg, qs in worlds:
            for q in qs:
                if q.situation != "analogy":
                    continue
                for label, fn in (("old", m_association_hops), ("new", m_structure_mapping)):
                    a = fn(wg, q)
                    if a is not None and a.strength >= 0.55:
                        tally[label][0 if a.yes == q.answer else 1] += 1
        g = ConceptGraph()
        g.add("vase", sort="thing")
        g.add("promise", sort="abstract")
        for x in ("vase", "promise"):
            g.link(x, "leads_to", "loss")
            g.link(x, "needs", "care")
        g.link("vase", "has_property", "shiny")
        looks = m_structure_mapping(g, Question("analogy", "promise", "has_property", "shiny"))
        check("C4 analogy keeps differences",
              tally["new"][1] < tally["old"][1] and tally["new"][0] > tally["old"][0]
              and looks is not None and not looks.yes,
              (tally, looks))

        # C5 ---------------------------------------------------------------------------
        test = [build_world(s) for s in (103, 104)]
        before = run_applicator(Applicator(rng=random.Random(5)), test, learn=False,
                                cooperate=False)
        app = Applicator(rng=random.Random(5))
        run_applicator(app, [build_world(s) for s in (1, 2)], learn=True, combine=True)
        after = run_applicator(app, [build_world(s) for s in (103, 104)], learn=False,
                               cooperate=False, explore=False)
        check("C5 applicator learns", after["wrong"] < before["wrong"],
              (before["wrong"], after["wrong"]))

        # C6 ---------------------------------------------------------------------------
        wg, qs = build_world(105)
        unknown = [q for q in qs if q.situation == "unknown"]
        board = Blackboard(app)
        alone = sum(1 for q in unknown
                    if (board.solve(wg, q, explore=False, cooperate=False)[0] or None) is not None)
        together = 0
        for q in unknown:
            a, path = board.solve(wg, q, explore=False, cooperate=True)
            if a is not None and a.yes == q.answer:
                together += 1
                if len(path) > 1:
                    wg.record_pathway(path)
        check("C6 methods cooperate",
              alone == 0 and together == len(unknown) and "hypothesize+kind_ladder" in wg.library,
              (alone, together, len(unknown), sorted(wg.library)))

        # C7 ---------------------------------------------------------------------------
        back = Applicator.from_dict(json.loads(json.dumps(app.to_dict())))
        check("C7 survives a restart", back.table() == app.table() and back.record == app.record,
              len(app.record))

        # C8 ---------------------------------------------------------------------------
        ok8, detail8 = False, "missing"
        if RESULTS.exists():
            res = json.loads(RESULTS.read_text(encoding="utf-8"))
            clean = res["runs"]["noise_0.0"]
            noisy = res["runs"]["noise_0.2"]
            names = set(clean["methods_by_situation"])
            ex = clean["analogy_exam"]
            ok8 = (names == set(METHODS)
                   and clean["trained_first_answer_cooperating"]["accuracy"] >= 0.95
                   and noisy["trained_first_answer_cooperating"]["accuracy"] >= 0.8
                   and ex["structure_mapping"]["accuracy"] > ex["old_shared_links"]["accuracy"]
                   and "hypothesize+kind_ladder" in clean["pathways_promoted"])
            detail8 = (sorted(names ^ set(METHODS)),
                       clean["trained_first_answer_cooperating"]["accuracy"],
                       noisy["trained_first_answer_cooperating"]["accuracy"])
        check("C8 frozen run sane", ok8, detail8)

        failed = [(n, d) for n, ok, d in roster if not ok]
        report = "\n".join(f"  {'ok  ' if ok else 'FAIL'} {n}  {d}" for n, ok, d in roster)
        if "-v" in sys.argv or failed:
            print("\nConcept bug roster:\n" + report)
        self.assertFalse(failed, "Concept bug roster:\n" + report)


if __name__ == "__main__":
    unittest.main()
