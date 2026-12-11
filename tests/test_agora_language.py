#!/usr/bin/env python3
"""
Agora AI - language without a language model (stage 4)
======================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Section 8 of Sir's Dec 11 directive asks Agora to learn words, ground them on its map,
work out what a sentence means in context, keep track of what "it" is, and say what it
understood in its own words, built from what it established and not from a reply list.
This checks engine/agora_language.py and engine/language_exam.py, with small runs, and
the frozen results in docs/stage4_results.json (made by tools/run_stage4.py).

One combined test. Its bug roster names each check:
  L1 new word placed     - "A blicket is a glass cup." puts the made-up word on the map
                           as a cup made of glass, and says so in its own words
  L2 reference           - "it" in the next question means the blicket, not the last
                           thing named; a tool held "with a hammer" is not "it"
  L3 lived experience    - "I dropped my zorp and it shattered." alone is enough to say a
                           zorp is fragile, and the reason given is that experience
  L4 gap then ask        - a question with a word it has never met is answered with what
                           it doesn't know and a question back, then answered once taught
  L5 grounded, own words - over a template exam, every reason it gives is a fact on its
                           map and every content word it says is its own or the person's
  L6 off template        - phrasings it was not built around: contractions, "what if",
                           naming ("let's call it..."), "how come?", scenery words
  L7 frozen results      - docs/stage4_results.json keeps the first runs and the measured
                           totals the write-up reports
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from engine.agora_language import Language  # noqa: E402
from engine.language_exam import (OFF_TEMPLATE, OFF_TEMPLATE_2, load_map,  # noqa: E402
                                  off_template_exam, run_exam, taught_applicator)


class TestAgoraLanguage(unittest.TestCase):
    def test_language_bug_roster(self):
        bugs = []
        app = taught_applicator()

        # L1 new word placed
        L = Language(load_map(), app)
        reply, ms = L.respond("A blicket is a glass cup.")
        c = L.coined.get("blicket")
        if not c or "glass" not in L.g.materials(c) or "cup" not in L._parents(c):
            bugs.append(f"L1 blicket not placed as a glass cup: {reply!r}")
        elif reply != "Got it: a blicket is a glass cup.":
            bugs.append(f"L1 reply: {reply!r}")

        # L2 reference
        reply, ms = L.respond("Would it break if I hit it with a hammer?")
        if ms[-1].thing != c or ms[-1].yes is not True:
            bugs.append(f"L2 'it' not the blicket, or wrong answer: {reply!r}")

        # L3 lived experience
        L = Language(load_map(), app)
        L.respond("I dropped my zorp and it shattered.")
        reply, ms = L.respond("Is a zorp fragile?")
        z = L.coined.get("zorp")
        if ms[-1].yes is not True or not any(r[1] == "breaks_under" for r in ms[-1].reasons) \
                or L.grounded(ms[-1])[0] != len(ms[-1].reasons):
            bugs.append(f"L3 fragile from experience: {reply!r}")
        if z is None:
            bugs.append("L3 zorp not learned")

        # L4 gap then ask
        L = Language(load_map(), app)
        reply, ms = L.respond("Is a florp waterproof?")
        if ms[-1].act != "gap" or "florp" not in reply or not reply.endswith("?"):
            bugs.append(f"L4 no honest gap: {reply!r}")
        L.respond("A florp is a rubber boot.")
        reply, ms = L.respond("Is a florp waterproof?")
        if ms[-1].act != "ask" or ms[-1].yes is not True:
            bugs.append(f"L4 not answered once taught: {reply!r}")

        # L5 grounded, own words (one seed, light)
        ex = run_exam(app, 2)
        t = ex["total"]
        if t["grounded"] != t["reasons"]:
            bugs.append(f"L5 ungrounded reasons {t['reasons'] - t['grounded']}")
        if t["own_words"] != t["turns"]:
            bugs.append(f"L5 replies with outside words {t['turns'] - t['own_words']}")
        if t["right"] < t["turns"] - 2:
            bugs.append(f"L5 template exam {t['right']}/{t['turns']}")

        # L6 off template
        p1 = off_template_exam(app, OFF_TEMPLATE)
        p2 = off_template_exam(app, OFF_TEMPLATE_2)
        if p1["right"] < 18:
            bugs.append(f"L6 probe 1 {p1['right']}/{p1['turns']}")
        if p2["right"] < 11:
            bugs.append(f"L6 probe 2 {p2['right']}/{p2['turns']}")

        # L7 frozen results
        path = os.path.join(ROOT, "docs", "stage4_results.json")
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            fr = d["first_runs"]
            if fr["template_exam_seed_1"]["right"] != 202 or fr["off_template_probe_1"]["right"] != 11 \
                    or fr["off_template_probe_2"]["right"] != 2:
                bugs.append("L7 first runs changed")
            tot = d["template_exam"]["total"]
            if tot["grounded"] != tot["reasons"] or tot["right"] != tot["turns"]:
                bugs.append(f"L7 frozen totals {tot}")
        except (OSError, KeyError, ValueError) as e:
            bugs.append(f"L7 results unreadable: {e}")

        self.assertEqual(bugs, [], "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
