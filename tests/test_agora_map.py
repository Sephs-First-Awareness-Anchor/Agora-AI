#!/usr/bin/env python3
"""
Agora AI - the starting map, the sentence reader and transient reasoning (stage 3)
==================================================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Dec 11 directive asks for understanding by convergence on a map Agora authors
itself, carried across to things it has never seen. His spec "Transient Reasoning and
Persistent Understanding" (Dec 11) asks Agora to keep the route and the conclusion, let
the steps go, and prove it still reasons, recalls, builds on what it concluded, adapts
and corrects itself before any saving is counted. On his calls he added the shape of a
miss (no details, only the feeling of it) and asked that the map be the internal imagery
and that kept conclusions lose confidence and be rechecked when facts clash.

This checks engine/data/starting_map.txt, engine/starting_map.py, engine/convergence.py,
engine/transient.py, engine/agora_thought.py and engine/map_exams.py, with small runs,
and the frozen results in docs/stage3_results.json and docs/transient_results.json
(made by tools/run_stage3.py).

One combined test. Its bug roster names each check:
  M1 map loads clean       - every link names a known concept, every family is reached,
                             the file stays phone sized
  M2 glass sentence        - "The glass might break if I drop it" reads the glass as a
                             drinking glass, reaches all nine families the directive names
                             and concludes it gives way, by more than one route
  M3 fragility carries     - things never in the map, physical and abstract, are judged
                             fragile or not with no wrong answers
  M4 combinations learned  - unfamiliar material + made-thing pairs are answered better
                             on held-out items after being told half of them
  M5 generalizing          - new things known only by kind, and causes several steps away,
                             answered with no wrong answers
  M6 transient matches     - keeping only routes and conclusions answers exactly as keeping
                             everything does (reason, recall, build on, after changes, after
                             a restart) while keeping no steps and far fewer bytes
  M7 steps and picture go  - the portable Mind keeps the conclusion and route, releases the
                             steps and the picture, and a clashing fact lowers confidence
                             until the saved route is rerun and the conclusion revised
  M8 routes save work      - without kept routes, the same answers cost more method calls
  M9 evidence is needed    - conclusions kept without what they rest on miss changes that
                             transient reasoning catches
  M10 shapes cut misses    - with heard-wrong facts, the shapes of past misses cut wrong
                             and repeat answers, and most of what they hold back would
                             have missed
  M11 frozen run sane      - the frozen results exist and meet the floors reported to Sir
"""

import json
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.agora_thought import run_agent  # noqa: E402
from engine.concept_methods import Applicator  # noqa: E402
from engine.concept_sim import build_world, run_applicator  # noqa: E402
from engine.foundations import FAMILY_NAMES  # noqa: E402
from engine.map_exams import (DIRECTIVE_FAMILIES, _ask_all, exam_a, exam_c,  # noqa: E402
                              exam_world, trained_applicator)
from engine.starting_map import map_report  # noqa: E402
from engine.transient import RECHECK, Mind, Outcome  # noqa: E402

RESULTS = ROOT / "docs" / "stage3_results.json"
TRANSIENT = ROOT / "docs" / "transient_results.json"
PHASES = ("reason", "recall", "build_on", "changed_answers")


def _same(a, b):
    return all((a[p]["right"], a[p]["wrong"], a[p]["silent"]) ==
               (b[p]["right"], b[p]["wrong"], b[p]["silent"]) for p in PHASES)


def _calls(r):
    return sum(r[p].get("method_calls", 0) for p in ("reason", "recall", "build_on", "after_change"))


class TestAgoraMap(unittest.TestCase):

    def test_map_roster(self):
        roster = []

        def check(name, ok, detail=""):
            roster.append((name, bool(ok), detail))

        # M1 ---------------------------------------------------------------------------
        rep = map_report()
        check("M1 map loads clean",
              not rep["dangling"] and not rep["families_missing"]
              and rep["families_reached"] == len(FAMILY_NAMES) and rep["bytes"] < 100_000,
              f"dangling {rep['dangling'][:3]}, missing families {rep['families_missing']}, "
              f"{rep['bytes']} bytes")

        app = trained_applicator()

        # M2 ---------------------------------------------------------------------------
        a = exam_a(app)
        glass = a["sentences"][0]
        check("M2 glass sentence",
              glass["thing_right"] and glass["gives_way"] is True
              and not a["glass_sentence"]["directive_families_missing"]
              and len(glass["routes"]) >= 2 and a["right"] >= 7,
              f"thing {glass['roles'].get('thing')}, gives way {glass['gives_way']}, "
              f"missing {a['glass_sentence']['directive_families_missing']}, "
              f"routes {glass['routes']}, sentences right {a['right']}/{a['asked']}")

        g, _, groups = exam_world()

        # M3 ---------------------------------------------------------------------------
        b = _ask_all(g, app, groups["B_fragility"])
        check("M3 fragility carries", b["wrong"] == 0 and b["right"] >= 28,
              f"{b['right']} right, {b['wrong']} wrong of {b['asked']}: "
              f"{[r['q'] for r in b['rows'] if r['said'] is not None and r['said'] != r['expected']]}")

        # M4 ---------------------------------------------------------------------------
        c = exam_c(app)
        before, after = c["held_out_before_teaching"], c["held_out_after_teaching"]
        check("M4 combinations learned",
              after["right"] >= before["right"] + 4 and after["right"] >= 11,
              f"held out {before['right']}/{before['asked']} before, "
              f"{after['right']}/{after['asked']} after")

        # M5 ---------------------------------------------------------------------------
        d = _ask_all(g, app, groups["D_generalizing"])
        check("M5 generalizing", d["wrong"] == 0 and d["right"] >= 12,
              f"{d['right']} right, {d['wrong']} wrong of {d['asked']}")

        # M6, M8, M9 on small clean runs ------------------------------------------------
        small = Applicator(rng=random.Random(5))
        run_applicator(small, [build_world(s, 0.0) for s in range(1, 4)], learn=True,
                       cooperate=True, explore=True)
        runs = {n: run_agent(n, small, range(1, 3), range(101, 103), 0.0)
                for n in ("keeps_everything", "transient", "transient_no_patterns",
                          "conclusions_without_evidence")}
        ke, tr = runs["keeps_everything"], runs["transient"]
        check("M6 transient matches",
              _same(ke, tr) and tr["restart_identical"] is True and tr["steps_kept"] == 0
              and tr["steps_released"] > 0
              and tr["kept_bytes"]["total"] < 0.5 * ke["kept_bytes"]["total"],
              f"keep-all {[(p, ke[p]['right']) for p in PHASES]}, "
              f"transient {[(p, tr[p]['right']) for p in PHASES]}, restart {tr['restart_identical']}, "
              f"bytes {tr['kept_bytes']['total']} vs {ke['kept_bytes']['total']}")
        check("M8 routes save work",
              _same(runs["transient_no_patterns"], tr)
              and _calls(runs["transient_no_patterns"]) > 1.5 * _calls(tr),
              f"calls {_calls(runs['transient_no_patterns'])} without routes, {_calls(tr)} with")
        ce = runs["conclusions_without_evidence"]
        check("M9 evidence is needed",
              ce["changed_answers"]["right"] < tr["changed_answers"]["right"]
              and tr["changed_answers"]["wrong"] == 0,
              f"changed answers right: {ce['changed_answers']['right']} without evidence, "
              f"{tr['changed_answers']['right']} with, of {tr['changed_answers']['asked']}")

        # M7 the portable Mind by itself --------------------------------------------------
        mind = Mind()
        world = {"fact": ("cup", "made_of", "glass")}

        def reason(ws, hint):
            ws.note(step="look", at="cup")
            ws.note(step="climb", to="glass")
            ws.picture = {"cup": 1.0, "glass": 0.6}
            yes = world["fact"] == ("cup", "made_of", "glass")
            return Outcome("yes" if yes else "no", 0.8, ("material_ladder",),
                           rests_on=(("cup", "made_of", "glass"),), touches=("cup",))

        def rerun(ws, route):
            return reason(ws, None)

        key = ("cup", "fragile")
        u = mind.think(key, "inherit", reason)
        released_first = mind.released
        kept = json.dumps(mind.to_dict(), default=str)
        recalled = mind.think(key, "inherit", reason)
        thoughts_first = mind.thoughts
        world["fact"] = ("cup", "made_of", "steel")
        due = mind.changed(("cup", "made_of", "glass"), ["cup"])
        conf_after = mind.conclusions[key].confidence
        revised = mind.recheck(key, rerun, reason)
        check("M7 steps and picture go",
              u.status == "yes" and u.route == ("material_ladder",) and released_first == 3
              and not mind.transcripts and '"picture"' not in kept and '"look"' not in kept
              and recalled is u and thoughts_first == 1
              and key in due and conf_after < RECHECK
              and revised is not None and revised.status == "no" and mind.rechecks["revised"] == 1,
              f"status {u.status}, released {released_first}, kept steps {len(mind.transcripts)}, "
              f"due {due}, confidence {conf_after}, after recheck "
              f"{None if revised is None else revised.status}")

        # M10 shapes under hearsay -----------------------------------------------------
        noisy = {n: run_agent(n, small, range(1, 5), range(101, 104), 0.2)
                 for n in ("transient", "transient_no_shapes")}
        ws_, ns = noisy["transient"], noisy["transient_no_shapes"]
        check("M10 shapes cut misses",
              ws_["reason"]["wrong"] < 0.5 * ns["reason"]["wrong"]
              and ws_["repeat_misses"] < 0.5 * ns["repeat_misses"]
              and ws_["held_back"] > 0
              and ws_["held_back_would_miss"] >= 0.5 * ws_["held_back"],
              f"wrong {ws_['reason']['wrong']} with shapes vs {ns['reason']['wrong']} without; "
              f"repeats {ws_['repeat_misses']} vs {ns['repeat_misses']}; held back "
              f"{ws_['held_back']}, of which {ws_['held_back_would_miss']} would have missed")

        # M11 ----------------------------------------------------------------------------
        try:
            fr = json.loads(RESULTS.read_text(encoding="utf-8"))
            ft = json.loads(TRANSIENT.read_text(encoding="utf-8"))
            ex = fr["exams"]
            clean, noisy20 = ft["runs"]["noise_0.0"], ft["runs"]["noise_0.2"]
            ok = (ex["A_convergence"]["right"] >= 7
                  and not ex["A_convergence"]["glass_sentence"]["directive_families_missing"]
                  and ex["B_fragility"]["wrong"] == 0
                  and ex["C_combinations"]["held_out_after_teaching"]["right"] >= 11
                  and ex["D_generalizing"]["wrong"] == 0
                  and _same(clean["keeps_everything"], clean["transient"])
                  and clean["transient"]["kept_bytes"]["total"]
                  < 0.5 * clean["keeps_everything"]["kept_bytes"]["total"]
                  and noisy20["transient"]["reason"]["wrong"]
                  < 0.5 * noisy20["transient_no_shapes"]["reason"]["wrong"]
                  and fr["word_coverage"]["top_1000"]["share"] > 0.3
                  and len(DIRECTIVE_FAMILIES) == 9)
            detail = (f"A {ex['A_convergence']['right']}/8, B wrong {ex['B_fragility']['wrong']}, "
                      f"C after {ex['C_combinations']['held_out_after_teaching']['right']}, "
                      f"D wrong {ex['D_generalizing']['wrong']}")
        except (OSError, KeyError, ValueError) as err:
            ok, detail = False, f"could not read the frozen results: {err}"
        check("M11 frozen run sane", ok, detail)

        failed = [f"{n}: {d}" for n, ok_, d in roster if not ok_]
        self.assertFalse(failed, "Bug roster:\n" + "\n".join(failed))


if __name__ == "__main__":
    unittest.main()
