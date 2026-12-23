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
  L8 words off the map   - Sir's Dec 11 note: base knowledge and the map should carry words
                           the map lacks. A real word ('endure', 'rainwater') is read through
                           the general knowledge pack; a made-up doing ('zinged') gets its
                           strength from what it did to a thing of known toughness; a made-up
                           outcome ('flonk') is narrowed to break-or-hold and asked; and words
                           learned in a talk are still known after a restart
  L9 meaning through use - Sir's Dec 11 note: the map gives a new word its first meaning,
                           use sharpens it. A kick read as a hit, then seen to leave a vase
                           whole, becomes softer than a hit; a tank first taken for a car
                           is corrected by being told it is a glass container; and the
                           fourth probe (use) stays at its level
  L10 sentence shapes    - Sir's Dec 11 notes: the base templates stay, and its own sentence
                           structuring evolves from them through use, with reasoning. A
                           shape heard with different words is answered in; one heard once
                           is not; a question in the base frame gets the base frame; "huh?"
                           sends it back to the base frame; a learned shape reads a word it
                           has never heard; shapes survive a restart; and the pattern probe
                           stays at its level
"""
import copy
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from engine.agora_language import Language  # noqa: E402
from engine.language_exam import (OFF_TEMPLATE, OFF_TEMPLATE_2, OFF_TEMPLATE_3,  # noqa: E402
                                  OFF_TEMPLATE_4, PATTERN_PROBE, load_map,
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
        p3 = off_template_exam(app, OFF_TEMPLATE_3)
        if p1["right"] < 19:
            bugs.append(f"L6 probe 1 {p1['right']}/{p1['turns']}")
        if p2["right"] < 14:
            bugs.append(f"L6 probe 2 {p2['right']}/{p2['turns']}")
        if p3["right"] < 8:
            bugs.append(f"L6 probe 3 {p3['right']}/{p3['turns']}")

        # L7 frozen results
        path = os.path.join(ROOT, "docs", "stage4_results.json")
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            fr = d["first_runs"]
            if fr["template_exam_seed_1"]["right"] != 202 or fr["off_template_probe_1"]["right"] != 11 \
                    or fr["off_template_probe_2"]["right"] != 2 or fr["off_template_probe_3"]["right"] != 4 \
                    or fr["off_template_probe_4"]["right"] != 12 or fr["pattern_probe"]["right"] != 10:
                bugs.append("L7 first runs changed")
            tot = d["template_exam"]["total"]
            if tot["grounded"] != tot["reasons"] or tot["right"] != tot["turns"]:
                bugs.append(f"L7 frozen totals {tot}")
        except (OSError, KeyError, ValueError) as e:
            bugs.append(f"L7 results unreadable: {e}")

        # L8 words off the map
        store = os.path.join(tempfile.mkdtemp(), "words.json")
        L = Language(load_map(), copy.deepcopy(app), store=store)
        L.respond("A garrow is a bucket made of tin.")
        reply, ms = L.respond("Would it endure a kick?")
        if ms[-1].kind != "breaks" or ms[-1].yes is not False or "endure" not in reply:
            bugs.append(f"L8 'endure a kick' not read through the pack: {reply!r}")
        reply, ms = L.respond("Could it hold rainwater?")
        if ms[-1].other != "hold_liquid" or ms[-1].yes is not True:
            bugs.append(f"L8 'rainwater' not read as water: {reply!r}")
        L.respond("I zinged my cup and it broke.")
        z = L.coined.get("zing")
        if z is None or L.g.dim(z, "force") is None or L.g.dim(z, "force") <= L.g.dim("cup", "resistance"):
            bugs.append("L8 'zinged' got no strength from breaking a cup")
        reply, ms = L.respond("Would a hammer break if I zinged it?")
        if ms[-1].yes is not False:
            bugs.append(f"L8 learned doing not used: {reply!r}")
        reply, ms = L.respond("Would a garrow flonk if I dropped it?")
        if ms[-1].kind != "outcome_word" or "hold up" not in reply:
            bugs.append(f"L8 'flonk' not narrowed to break or hold: {reply!r}")
        reply, ms = L.respond("It would break.")
        if ms[-1].kind != "breaks" or ms[-1].yes is not False:
            bugs.append(f"L8 'flonk' answer not used: {reply!r}")
        L2 = Language(load_map(), copy.deepcopy(app), store=store)
        reply, ms = L2.respond("Would a garrow flonk if I hit it?")
        if ms[-1].act != "ask" or ms[-1].yes is not False or "flonk" not in reply:
            bugs.append(f"L8 words lost after a restart: {reply!r}")

        # L9 meaning through use
        L = Language(load_map(), copy.deepcopy(app))
        L.respond("I kicked my vase and nothing happened.")
        kick = L.coined.get("kick")
        if kick is None or L.g.dim(kick, "force") is None \
                or L.g.dim(kick, "force") >= L.g.dim("hit", "force"):
            bugs.append("L9 a kick that left a vase whole did not become softer than a hit")
        reply, ms = L.respond("Would a cup break if I hit it?")
        reply2, ms2 = L.respond("Would a cup break if I kicked it?")
        if ms[-1].yes is not True or ms2[-1].yes is not False:
            bugs.append(f"L9 kick and hit not told apart: {reply!r} / {reply2!r}")
        L.respond("The tank is a glass container.")
        tank = L.coined.get("tank") or "tank"
        if "car" in L._parents(tank) or "container" not in " ".join(L._parents(tank)):
            bugs.append(f"L9 tank's first guess not corrected: {L._parents(tank)}")
        p4 = off_template_exam(app, OFF_TEMPLATE_4)
        if p4["right"] < 11:
            bugs.append(f"L9 probe 4 {p4['right']}/{p4['turns']}")

        # L10 sentence shapes
        store = os.path.join(tempfile.mkdtemp(), "shapes.json")
        L = Language(load_map(), copy.deepcopy(app), store=store)
        L.respond("If I dropped a cup, would it break?")
        if L.last_shape is not None:
            bugs.append("L10 a shape heard once was answered in")
        reply, ms = L.respond("If I tapped a plate, would it crack?")
        if L.last_shape is None or not reply.startswith("No, if you tapped a plate, it"):
            bugs.append(f"L10 a shape heard with different words not used: {reply!r}")
        reply, ms = L.respond("Would a vase break if you dropped it?")
        if L.last_shape is not None or not reply.startswith("Yes, a vase would"):
            bugs.append(f"L10 a base-frame question not answered in the base frame: {reply!r}")
        reply, ms = L.respond("Huh?")
        if not reply.startswith("Yes, a vase would"):
            bugs.append(f"L10 'huh' not answered in the base frame: {reply!r}")
        L.respond("When I dropped my bowl, it broke.")
        L.respond("When I tapped my plate, it cracked.")
        reply, ms = L.respond("When I dropped my vase, it glorped.")
        if ms[-1].kind != "outcome_word" or "hold up" not in reply:
            bugs.append(f"L10 unknown word not read by its place in a shape: {reply!r}")
        L2 = Language(load_map(), copy.deepcopy(app), store=store)
        reply, ms = L2.respond("If I squeezed a cup, would it break?")
        if L2.last_shape is None or not reply.startswith("Yes, if you squeezed a cup, it"):
            bugs.append(f"L10 shapes lost after a restart: {reply!r}")
        pp = off_template_exam(app, PATTERN_PROBE)
        if pp["right"] < 13:
            bugs.append(f"L10 pattern probe {pp['right']}/{pp['turns']}")

        self.assertEqual(bugs, [], "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
