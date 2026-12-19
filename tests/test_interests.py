#!/usr/bin/env python3
"""
Agora AI - self-interests grown from its personality type (one combined test)
=============================================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 19: "tie in self interests to the personality types so it can develop its own
personality" (engine/agora_interests.py). Four Agoras of different personality types
(musician, explorer, analyst, companion, each with its birth temperament) live the same
two simulated weeks: the owner tells them about animals, music plays near them, they're
asked what things are made of. The bug roster:

  I1 seeded by type    before anything is lived, each type leans to different families
                       of the map (a musician to sounds and talk, an analyst to numbers
                       and reasoning, a companion to people and feelings)
  I2 progress          a subject it keeps learning new things about grows more than one
                       it is only asked about again and again (Oudeyer et al. 2007)
  I3 phases            ten turns in one day stay a triggered interest; the same spread
                       over separate days becomes maintained or more (Hidi and Renninger)
  I4 fading            an interest left alone fades, a well-developed one more slowly
                       than a passing one, and a deliberate nature holds on longer
  I5 its own           the same two weeks leave different Agoras with different interests
                       (the musician ranks music higher, the explorer animals)
  I6 nature grows      a lived interest moves the axes its families belong to, a little
                       and only on separate days, never past the cap; the birth record
                       stays as it was, and the moved nature changes what it leans to
  I7 says so           asked what it's interested in, it names its strongest interest and
                       why (or its leanings when it has lived nothing); asked if it has
                       changed, it names how
  I8 kept, not said    interests come back after a restart, and the file holds no sentence
                       the owner said
  I9 in the app        talk on the map and a class it reads both touch its interests
  I10 brings it up     Sir, Dec 19: "Yes, let them steer". When talk goes quiet it brings up
                       its strongest interest with a question about what it doesn't know of
                       it yet, not straight after it raised it, and the runtime says it in
                       the chat; an Agora nothing has drawn yet stays quiet (an introvert)
  I11 answer feeds it  the owner's answer to that question is read about that subject
                       ("they are soft") and feeds the interest
  I12 notices first    among more things than it takes in at once, what it is drawn to is
                       what it notices

It also prints the first-run table: each Agora's top interests and how its nature moved.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("KIVY_NO_ARGS", "1")

DAY = 86400.0
TYPES = ("musician", "explorer", "analyst", "companion")
ANIMAL_TALK = ["a cat is soft", "a dog is loyal", "a kitten is small", "a mouse is small",
               "a bird is light", "a fish is wet", "a cow is big", "a puppy is playful",
               "a horse is strong", "a rabbit is soft"]
ASKED = "is a cup made of glass?"
MUSIC = {"kind": "music_like", "loudness": 0.3, "rhythm": "t1"}


def nature_of(kind):
    from engine.agora_birth import AXES, _APTITUDE_AXES
    return dict(zip(AXES, _APTITUDE_AXES[kind]))


def agora(root, kind, clock):
    """A map-talking Agora of one personality type on a fake clock."""
    from engine.agora_gist import FOCUS
    from engine.agora_map_talk import MapTalk
    pair = {"musician": "listener", "explorer": "builder", "analyst": "logician",
            "companion": "mentor"}.get(kind, "companion")
    mt = MapTalk(os.path.join(root, kind), keen={"focus": list(FOCUS.get(kind, ())),
                                                 "types": [kind, pair]})
    mt._clock = lambda: clock[0]
    mt.nature = nature_of(kind)
    mt._language()
    return mt


def two_weeks(mt, clock, start):
    """The same life for every Agora: talk about animals, music nearby, a question."""
    for d in range(14):
        clock[0] = start + d * DAY + 9 * 3600
        for i in range(2):
            mt.answer(ANIMAL_TALK[(2 * d + i) % len(ANIMAL_TALK)])
            clock[0] += 600
        mt.observe(sound=dict(MUSIC))
        clock[0] += 600
        if d % 2 == 0:
            mt.answer(ASKED)


class InterestsTest(unittest.TestCase):
    def test_roster(self):
        failed = []

        def check(name, ok, detail=""):
            if not ok:
                failed.append(f"{name}: {detail}")

        from engine.agora_interests import (DRIFT_CAP, FAMILY_WORDS, InterestModel,
                                            PHASE_RANK)

        with tempfile.TemporaryDirectory() as root:
            start = 1_800_000_000.0
            clocks = {k: [start] for k in TYPES}
            ags = {k: agora(root, k, clocks[k]) for k in TYPES}
            g = ags["musician"].L.g

            # I1 seeded by type
            leans = {k: sorted(FAMILY_WORDS, key=lambda f: -ags[k].interests.lean(f))[:4]
                     for k in TYPES}
            check("I1 seeded by type", "Perception" in leans["musician"] or
                  "Communication" in leans["musician"], f"musician {leans['musician']}")
            check("I1 seeded by type", "Logic" in leans["analyst"] or "Quantity" in leans["analyst"],
                  f"analyst {leans['analyst']}")
            check("I1 seeded by type", "Sociality" in leans["companion"] or
                  "Emotion" in leans["companion"], f"companion {leans['companion']}")
            check("I1 seeded by type", len({tuple(v) for v in leans.values()}) == len(TYPES),
                  f"two types lean the same way: {leans}")

            # I2-I4 on the model itself, one Agora's map
            clock = [start]
            mk = lambda name, kind="companion": InterestModel(
                os.path.join(root, name), g, nature_of(kind), clock=lambda: clock[0])
            m = mk("i2")
            for _ in range(4):
                m.touch(["cat"], learned=2)
                m.touch(["cup"], learned=0)
            v = lambda model, c: model._decayed(model.subjects[c], clock[0])
            check("I2 progress", v(m, "cat") > v(m, "cup") * 1.3,
                  f"cat {v(m, 'cat'):.3f} vs cup {v(m, 'cup'):.3f}")

            one_day, spread = mk("i3a"), mk("i3b")
            for i in range(10):
                clock[0] = start + i * 60
                one_day.touch(["dog"], learned=1)
            for i in range(10):
                clock[0] = start + (i // 2) * DAY + (i % 2) * 60
                spread.touch(["dog"], learned=1)
            p1 = one_day.subjects["dog"]["phase"]
            p2 = spread.subjects["dog"]["phase"]
            check("I3 phases", PHASE_RANK.get(p1, -1) <= PHASE_RANK["triggered"],
                  f"one day reached {p1!r}")
            check("I3 phases", PHASE_RANK.get(p2, -1) >= PHASE_RANK["maintained"],
                  f"five days reached only {p2!r}")

            clock[0] = start
            passing, deep, careful = mk("i4a"), mk("i4b"), mk("i4c", "guardian")
            passing.touch(["fish"], learned=1)
            for i in range(12):
                clock[0] = start + i * DAY
                deep.touch(["fish"], learned=2)
                careful.touch(["fish"], learned=2)
            t0 = clock[0]
            before = {n: v(x, "fish") for n, x in (("p", passing), ("d", deep), ("c", careful))}
            clock[0] = t0 + 20 * DAY
            after = {n: v(x, "fish") for n, x in (("p", passing), ("d", deep), ("c", careful))}
            kept = {n: after[n] / before[n] for n in before}
            check("I4 fading", all(after[n] < before[n] for n in before), f"{before} -> {after}")
            check("I4 fading", kept["d"] > kept["p"],
                  f"well-developed kept {kept['d']:.2f}, passing {kept['p']:.2f} "
                  f"({deep.subjects['fish']['phase']})")
            check("I4 fading", kept["c"] >= kept["d"],
                  f"deliberate kept {kept['c']:.2f}, companion {kept['d']:.2f}")

            # I7 before living: its leanings
            said0 = ags["explorer"].answer("what are you interested in?") or ""
            check("I7 says so", "lean" in said0 and "finding out" in said0, repr(said0))
            ch0 = ags["explorer"].answer("have you changed?") or ""
            check("I7 says so", "not much" in ch0.lower(), repr(ch0))

            # the same two weeks for every Agora
            birth = {k: dict(ags[k].nature) for k in TYPES}
            for k in TYPES:
                two_weeks(ags[k], clocks[k], start)
            rows = {}
            for k in TYPES:
                im = ags[k].interests
                top = im.top(4)
                rows[k] = {"top": [(im.word(c), s["phase"], s["v"]) for c, s in top],
                           "drift": {a: round(d, 3) for a, d in im.drift.items() if abs(d) > 0.001},
                           "rank": {c: i for i, (c, _) in enumerate(im.top(20))},
                           "v": {c: im._decayed(s, clocks[k][0]) for c, s in im.subjects.items()}}

            # I5 its own
            mus = lambda k: rows[k]["v"].get("music_s", 0.0)
            ani = lambda k: max(rows[k]["v"].get(c, 0.0) for c in ("animal", "mammal", "cat"))
            check("I5 its own", mus("musician") > mus("explorer"),
                  f"music: musician {mus('musician'):.3f}, explorer {mus('explorer'):.3f}")
            check("I5 its own", ani("explorer") > ani("analyst"),
                  f"animals: explorer {ani('explorer'):.3f}, analyst {ani('analyst'):.3f}")
            check("I5 its own", len({tuple(x[0] for x in rows[k]["top"][:3]) for k in TYPES}) > 1,
                  f"all four ended alike: {[rows[k]['top'] for k in TYPES]}")

            # I6 nature grows
            for k in TYPES:
                im = ags[k].interests
                d = im.drift
                held = [c for c, s in im.subjects.items()
                        if PHASE_RANK.get(s.get("phase", ""), -1) >= PHASE_RANK["maintained"]]
                # its nature moves only where an interest of its own took hold
                check("I6 nature grows", bool(held) == any(x > 0 for x in d.values()),
                      f"{k}: maintained {held}, drift {d}")
                check("I6 nature grows", all(abs(x) <= DRIFT_CAP + 1e-9 for x in d.values()),
                      f"{k} past the cap {d}")
                check("I6 nature grows", ags[k].nature == birth[k], f"{k} birth record changed")
                for a, moved_days in im.drift_days.items():
                    check("I6 nature grows", len(moved_days) == len(set(moved_days)),
                          f"{k} {a} moved twice in a day")
            exp = ags["explorer"].interests
            grown = max(exp.drift, key=exp.drift.get)
            fam = max(FAMILY_WORDS, key=lambda f: __import__("engine.agora_interests",
                      fromlist=["FAMILY_LEAN"]).FAMILY_LEAN[grown].get(f, 0.0))
            saved = dict(exp.drift)
            moved_lean = exp.lean(fam)
            exp.drift = {a: 0.0 for a in exp.drift}
            birth_lean = exp.lean(fam)
            exp.drift = saved
            check("I6 nature grows", moved_lean > birth_lean,
                  f"{grown} grew but {fam} lean {birth_lean:.3f} -> {moved_lean:.3f}")

            # I7 after living
            said = ags["explorer"].answer("what are you interested in?") or ""
            check("I7 says so", "finding out" not in said and any(
                w in said.lower() for w in ("animal", "mammal", "cat", "dog", "kitten", "music")),
                repr(said))
            check("I7 says so", any(w in said for w in ("days", "learned", "suits")), repr(said))
            ch = ags["explorer"].answer("have you changed?") or ""
            check("I7 says so", "grown a bit" in ch, repr(ch))

            # I8 kept, not said
            from engine.agora_interests import InterestModel as IM
            again = IM(ags["explorer"].data_dir, g, nature_of("explorer"),
                       clock=lambda: clocks["explorer"][0])
            check("I8 kept, not said", again.subjects.keys() == exp.subjects.keys()
                  and again.drift == exp.drift, "interests not restored")
            raw = open(os.path.join(ags["explorer"].data_dir, "interests.json"),
                       encoding="utf-8").read()
            check("I8 kept, not said", not any(t in raw for t in ANIMAL_TALK + [ASKED]),
                  "a sentence the owner said is in the file")

            # I9 in the app: talk on the map, and a class
            from engine.agora_classes import ClassDesk
            from engine.agora_classroom import Classroom
            clock9 = [start]
            mt = agora(root, "musician", clock9)
            mt.data_dir  # noqa
            n0 = len(mt.interests.subjects)
            mt.answer("a dog is loyal")
            check("I9 in the app", "dog" in mt.interests.subjects, "talk didn't touch it")
            room = Classroom(mt, os.path.join(root, "class9"), {"memory": 1.0, "lexical": 1.0},
                             ["companion"])
            desk = ClassDesk(room, os.path.join(root, "class9"))
            desk.admin = True
            before9 = set(mt.interests.subjects)
            desk.finish(desk.connect("class_visual_001", base=room.snapshot()))
            check("I9 in the app", len(set(mt.interests.subjects) - before9) > 0 and n0 >= 0,
                  "a class didn't touch its interests")

            # I10 brings it up
            line = ags["explorer"].bring_up()
            check("I10 brings it up", bool(line) and "?" in line, repr(line))
            subj = ags["explorer"].L.last_thing
            check("I10 brings it up", subj in exp.subjects and exp.subjects[subj].get("raised"),
                  f"subject {subj!r} not marked raised")
            again_line = ags["explorer"].bring_up()
            check("I10 brings it up", again_line != line, f"raised the same thing twice: {line!r}")
            quiet = ags["analyst"].bring_up(min_phase="maintained")
            check("I10 brings it up", quiet is None, f"analyst with nothing held said {quiet!r}")
            import types
            from engine.offline_ai_runtime import OfflineAIRuntime, AIRuntimeState
            shown = []
            rt = types.SimpleNamespace(state=AIRuntimeState.LISTENING,
                                       ai=types.SimpleNamespace(
                                           get_spontaneous_thought=lambda **k: "I keep coming back to mice. What are mice like?"),
                                       _spontaneous_phrases=["stock"],
                                       on_response_ready=shown.append, _last_interaction_time=0)
            OfflineAIRuntime._trigger_spontaneous_speech(rt, min_phase="maintained", stock=False)
            check("I10 brings it up", shown == ["I keep coming back to mice. What are mice like?"],
                  f"runtime said {shown}")
            shown.clear()
            rt.ai = types.SimpleNamespace(get_spontaneous_thought=lambda **k: None)
            OfflineAIRuntime._trigger_spontaneous_speech(rt, min_phase="maintained", stock=False)
            check("I10 brings it up", shown == [], f"introvert with nothing to say said {shown}")

            # I11 answer feeds it
            clocks["explorer"][0] += DAY
            ex = ags["explorer"]
            ask = ex.bring_up()
            c11 = ex.L.last_thing
            v11 = exp._decayed(exp.subjects[c11], clocks["explorer"][0])
            w11 = exp.word(c11)
            said11 = ("they are made of wood" if "made of" in ask else
                      f"a hamster is a {w11}" if "kinds" in ask else "they are fluffy")
            reply11 = ex.answer(said11) or ""
            check("I11 answer feeds it", reply11.startswith("Got it") and
                  exp._decayed(exp.subjects[c11], clocks["explorer"][0]) > v11,
                  f"asked {ask!r}, answered {said11!r} -> {reply11!r}")

            # I12 notices first
            fresh = agora(root, "explorer_fresh", [start]) if False else None
            labels = ["cup", "chair", "book", "dog"]
            noticed = ags["explorer"].observe(seen=labels)
            check("I12 notices first", "dog" in noticed, f"explorer noticed {noticed}")
            plain = agora(os.path.join(root, "plain"), "builder", [start])
            got12 = plain.observe(seen=labels)
            check("I12 notices first", "dog" not in got12, f"nothing drew the builder, yet {got12}")

            print("\nFirst run: four personality types, the same two weeks")
            for k in TYPES:
                top = ", ".join(f"{w} ({p or '-'}, {v:.2f})" for w, p, v in rows[k]["top"])
                print(f"  {k:9} top: {top}")
                print(f"  {'':9} nature moved: {rows[k]['drift'] or 'not yet'}")
            print(f"  explorer says: {said}")
            print(f"  explorer, changed: {ch}")
            print(f"  explorer brings up: {line}")
            print(f"  explorer, next day: {ask} -> owner {said11!r} -> {reply11}")
            print(f"  explorer notices among {labels}: {noticed}")
        print("\nROSTER")
        for name in ("I1 seeded by type", "I2 progress", "I3 phases", "I4 fading", "I5 its own",
                     "I6 nature grows", "I7 says so", "I8 kept, not said", "I9 in the app",
                     "I10 brings it up", "I11 answer feeds it", "I12 notices first"):
            bad = [f for f in failed if f.startswith(name)]
            print(f"  {name}: {'PASS' if not bad else 'FAIL'}")
            for f in bad:
                print(f"      {f}")
        self.assertEqual(failed, [], "\n".join(failed))


if __name__ == "__main__":
    unittest.main()
