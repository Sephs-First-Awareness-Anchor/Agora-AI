"""One combined check of Sir's Unified Intelligence Directive (Dec 12), with a bug roster.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Each roster line names the stage of the directive it checks and says exactly what went wrong.
The scenarios are worded fresh for this test (none of them is a line the exams or the map
were tuned on): a colour Agora has never seen, a shape that can't roll, a sound it has never
heard, a scene it has to imagine, a change it has to think through, its own taste told apart
from its owner's and from someone else's, and plain everyday talk that used to get an empty
"what's next?". It also measures what the directive asks to be measured: how long a reply
takes, and that imagining grows nothing on the map.
"""
import re
import statistics
import tempfile
import time
import unittest

from engine import agora_grounding as G
from engine.offline_ai_response_composer import _strip_empty_prompts
from engine.starting_map import load_map
from tests.test_map_in_app import _companion, _say

REPLY_BUDGET_MS = 400          # average time a reply may take on the test machine


class TestUnifiedIntelligence(unittest.TestCase):
    def test_unified_intelligence_bug_roster(self):
        bugs = []

        def check(ok, line):
            if not ok:
                bugs.append(line)

        # ---- 2, 4, 5: one map, grounded on each sense's dimensions ----------------
        g = load_map()
        for rgb, want in (((0.92, 0.18, 0.12), "red_c"), ((0.15, 0.3, 0.88), "blue_c"),
                          ((0.98, 0.85, 0.1), "yellow_c"), ((0.05, 0.05, 0.05), "black_c")):
            got = G.recognise(g, G.colour_point(rgb), "colour", 1)
            check(got and got[0][0] == want, f"grounding: rgb {rgb} read as {got[:1]}, not {want}")
        tri = {"corners": 3, "roundness": 0.0, "dimension": 2, "elongation": 0.1}
        got = G.recognise(g, tri, "shape_c", 1)
        check(got and got[0][0] == "triangle", f"grounding: three straight corners read as {got[:1]}")
        loud_high = {"loudness": 0.9, "pitch": 0.6, "pace": 0.7, "tone": 0.8}
        got = G.recognise(g, loud_high, "sound_c", 1)
        check(got and got[0][0] == "alarm_s", f"grounding: a loud high fast tone read as {got[:1]}")
        check(G.distance(G.point(g, "red_c"), G.point(g, "orange_c"))
              < G.distance(G.point(g, "red_c"), G.point(g, "blue_c")),
              "grounding: red sits nearer blue than orange")
        check(G.wheel_neighbours(g, "green_c") == ["yellow_c", "blue_c"],
              f"grounding: green's neighbours are {G.wheel_neighbours(g, 'green_c')}")

        # ---- 6: rebuilding from a concept, never seen ----------------------------
        inst = G.rebuild(g, "purple_c")
        check(inst is not None and inst.source == "rebuilt" and inst.sure < 0.8,
              f"reconstruction: purple rebuilt as {inst}")
        check(inst is not None and "purple" in G.describe(inst, g),
              f"reconstruction: purple described as {inst and G.describe(inst, g)!r}")
        hz = G.frequency(G.point(g, "birdsong"))
        check(1500 < hz < 4000, f"reconstruction: birdsong rebuilt at {hz} vibrations a second")
        check(not G.rolls(G.point(g, "cube")) and G.rolls(G.point(g, "sphere")),
              "reconstruction: a cube rolls or a sphere doesn't")
        check(abs(G.measure(G.outline(G.point(g, "circle")))["compact"] - 1) < 0.05,
              "reconstruction: a rebuilt circle isn't round")

        # ---- 8: experience refines what was born, without erasing it -------------
        born = dict(g.concepts["green_c"].dims)
        seen = G.colour_point((0.1, 0.55, 0.2))
        once = G.refine(g, "green_c", seen, 1, born)
        many = G.refine(g, "green_c", seen, 40, born)
        check(abs(once["hue"] - born["hue"]) < abs(many["hue"] - born["hue"]),
              "refinement: forty looks moved green no further than one")
        check(g.concepts["green_c"].dims == born, "refinement: refining wrote over the map")

        with tempfile.TemporaryDirectory() as root:
            ai, _ = _companion(root)
            try:
                mt = ai.map_talk
                mt._language()
                gg = mt.L.g
                size_before = (len(gg.concepts), sum(1 for c in gg.concepts for _ in gg.edges(c)))
                print(f"\nmap at start: {size_before[0]} concepts, {size_before[1]} links")
                times = []

                def say(text):
                    t = time.perf_counter()
                    out = _say(ai, text) or ""
                    times.append((time.perf_counter() - t) * 1000)
                    return out

                # ---- 6, 7: a scene put together and run forward, kept as imagined
                r = say("Imagine a purple cube rolling across a table")
                check("picturing it, not remembering" in r,
                      f"imagination: the scene wasn't marked as imagined: {r!r}")
                check("wouldn't roll" in r, f"imagination: a cube was let roll: {r!r}")
                r = say("What if it was made of glass and fell off the edge?")
                check("break" in r, f"imagination: glass falling off didn't break: {r!r}")
                r = say("What if it was orange?")
                check(r.startswith("Nothing would change"),
                      f"imagination: a colour change was run as if it mattered: {r!r}")
                r = say("Picture a rubber ball rolling across a table")
                r2 = say("What happens next?")
                check("bounce" in r2 or "bounce" in r,
                      f"imagination: a rubber ball off the edge didn't bounce: {r2!r}")
                # ---- 3: the same cause links, with no scene in mind
                r = say("What happens if it snows?")
                check("wet" in r or "slippery" in r, f"consequence: snow led nowhere: {r!r}")
                r = say("What does fire do?")
                check("burn" in r, f"consequence: fire led nowhere: {r!r}")
                # ---- 5: the scales themselves can be talked about
                r = say("What is saturation?")
                check("vivid" in r, f"scales: saturation explained as {r!r}")
                r = say("What is pitch?")
                check("low" in r and "high" in r, f"scales: pitch explained as {r!r}")
                r = say("What does a drum sound like?")
                check("haven't heard" in r,
                      f"provenance: a sound never heard was told as heard: {r!r}")

                # ---- 12: its own taste, steady, told apart from the owner's and others'
                fav = say("What's your favourite colour?")
                fav2 = say("Which colour do you like best?")
                check(fav and fav.split(",")[0].split()[0] == fav2.split(",")[0].split()[0],
                      f"self: favourite colour changed between asks: {fav!r} / {fav2!r}")
                check("?" not in fav, f"self: the favourite was turned back to the owner: {fav!r}")
                say("I love the colour pink and my cousin likes squares")
                mind = ai.mind
                facts = [f for f in mind.facts.values() if not f.superseded]
                check(any(f.subject == "user" and "pink" in f.value for f in facts),
                      "self: the owner's liking for pink wasn't kept as the owner's")
                check(any(f.subject.startswith("my:cousin") and "square" in f.value for f in facts),
                      "self: the cousin's liking was lost or given to the owner")
                check(not any(f.subject == "user" and "square" in f.value for f in facts),
                      "self: the cousin's squares were filed as the owner's")
                r = say("What's your favourite shape?")
                res = mt.self_view.prefer("shape_c")
                check(res["state"] in ("formed", "lean", "developing"),
                      f"self: preference state {res['state']!r}")
                check(r and "?" not in r, f"self: the favourite shape was asked back: {r!r}")

                # ---- 11: everyday talk gets no empty prompt
                for line in ("Okay", "I went to the market this morning", "It's windy today",
                             "I'm going to make soup now"):
                    r = say(line)
                    # an empty prompt asks for more with nothing in it ("What's next?",
                    # "Tell me more"); a plain nod back ("Okay.") asks nothing
                    check(r and (_strip_empty_prompts(r) == r
                                 or not re.search(r"\?|tell me", r, re.IGNORECASE)),
                          f"talk: {line!r} got an empty prompt: {r!r}")

                # ---- 9, 10, 16: imagining grew nothing; replies are quick
                after = (len(gg.concepts), sum(1 for c in gg.concepts for _ in gg.edges(c)))
                check(after[0] == size_before[0],
                      f"storage: imagining added concepts ({size_before[0]} to {after[0]})")
                avg = statistics.mean(times)
                print(f"map at end: {after[0]} concepts, {after[1]} links; "
                      f"replies: {len(times)}, average {avg:.0f} ms, slowest {max(times):.0f} ms")
                check(avg < REPLY_BUDGET_MS, f"latency: replies took {avg:.0f} ms on average")
            finally:
                ai.shutdown()
        self.assertEqual(bugs, [], "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
