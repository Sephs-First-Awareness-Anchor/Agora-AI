"""
Agora AI - what Sir asked for on Dec 17
=======================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 17: a lesson read again reported the same results; the admin account was held to
credits and unlocks; Agora showed "a huge lack of self awareness" and didn't speak as one
that had learned; and fixes should "attack the broader scope of the problem not just
scripted responses ... No shortcuts". One combined check, each stage on the general
mechanism rather than the lines from his log.

Bug roster:
  S1 reading again   a second read says it read this before and what it already knew,
                     counts the same source once, and a third read learns nothing new;
                     every statement is still readable on the later reads
  S2 admin           the admin account has every class open and pays nothing
  S3 reading words   a word reached only by a long or sideways chain is not taken for a
                     meaning (care is not a handle, polite is not smooth); a describing
                     word it can't place is a new quality, not a thing; 'thank you' is
                     not read as 'you'; a word that shares a line of the starting map
                     gets its own sense (small is not big)
  S4 self-model      after classes it says, as "I", from the map's own words (no lesson
                     text is kept), what it learned, from which class and
                     when; how it knows a fact; what it knows about a thing; asked again,
                     it tells other facts
  S5 its body        "can you X" is answered from the ability and the organ's state now,
                     for any doing it has and any object (you, yourself); a broken organ
                     says why; 'do you remember' is not taken as an ability
  S6 stand-ins       any statement with 'something' or 'one thing' waits for the thing
                     and keeps the answer as the whole fact; 'do you remember what that
                     was' and 'what did I say about X' are recall over what was said;
                     a repeated stand-in is offered the earlier answer as a guess
  S7 names' sounds   "it's pronounced X" is the owner's or Agora's name by which X sounds
                     like, and teaches nothing when it sounds like neither
  S8 lessons in talk what it learned comes up when the talk comes near it, once a day
  S9 talk's reading  (Sir, Dec 17: "fix that layer") the owner's plain statement is read by
                     the same reader as a lesson: 'a kitten is small' is learned, small and
                     big are their own senses and opposite, so 'is a kitten big?' is no;
                     'is a mug warm?' asks about warm, not hot; 'my kitten is small' is the
                     owner's own and not a fact about kittens
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("KIVY_NO_ARGS", "1")


class Dec17SelfTest(unittest.TestCase):
    def test_roster(self):
        failed = []

        def check(name, ok, detail=""):
            if not ok:
                failed.append(f"{name}: {detail}")

        from engine.agora_map_talk import MapTalk
        from engine.agora_classroom import Classroom, describe
        from engine.agora_classes import ClassDesk

        with tempfile.TemporaryDirectory() as root:
            clock = [1_800_000_000.0]
            MapTalk._clock = None
            mt = MapTalk(os.path.join(root, "map"))
            room = Classroom(mt, os.path.join(root, "classroom"),
                             {"memory": 1.0, "lexical": 1.0}, ["companion"])
            desk = ClassDesk(room, os.path.join(root, "classroom"))
            L = mt._language()
            mt.self_model.clock = lambda: clock[0]

            # S2 admin
            desk.admin = True
            locked = [c for c in desk.catalog() if not c["unlocked"]]
            check("S2 admin", not locked, f"locked: {[c['class_id'] for c in locked]}")
            before = desk.balance()
            ok, _ = desk.unlock("class_visual_001")
            check("S2 admin", ok and desk.balance() == before, f"balance {before} -> {desk.balance()}")

            # S1 reading again
            first = desk.learn("class_balance_001")
            totals = {(e.src, e.kind, e.dst): e.total for c in list(L.g.concepts)
                      for e in L.g.edges(c)}
            second = desk.learn("class_balance_001")
            third = desk.learn("class_balance_001")
            check("S1 reading again", first["taken_in"] >= 15, f"first took {first['taken_in']}")
            check("S1 reading again", second.get("read_before") and second["known_before"] >= 15,
                  f"second {second.get('read_before')} knew {second.get('known_before')}")
            check("S1 reading again", third["taken_in"] == 0, f"third took {third['taken_in']}")
            for r in (first, second, third):
                check("S1 reading again", r["clarity"] >= 0.99, f"readable {r['clarity']}")
            said = describe(second)
            check("S1 reading again", "read this before" in said and "already knew" in said, said)

            # S3 reading words
            S = room._scratch(L)
            got = room._statement(S, "a baby needs care", [])
            check("S3 reading words", got and got[0][2] == "care_act", f"care: {got}")
            got = room._statement(S, "a thank you is polite", [])
            check("S3 reading words", got and all("listener" not in f[0] and f[2] != "smooth"
                                                  for f in got), f"polite: {got}")
            got = room._statement(S, "shouting is rude", [])
            check("S3 reading words", got and got[-1][1] == "has_property"
                  and L.g.concepts.get(got[-1][2]) is not None, f"rude: {got}")
            small = room._statement(S, "a kitten is small", [])
            big = room._statement(S, "a mansion is big", [])
            check("S3 reading words", small and big and small[-1][2] != big[-1][2],
                  f"small and big read as one meaning: {small} {big}")
            isq = lambda c: c in L.g.defs or L.g.concepts[c].sort == "quality"
            far = L.grounder.ground("polite", isq, depth=3, pos="a", close=True)
            check("S3 reading words", far is None or far.concept != "smooth", f"{far}")

            # S4 self-model
            desk.learn("class_conversation_001")
            me = mt.self_model
            a1 = mt.answer("what have you learned?")
            check("S4 self-model", a1 and a1.startswith("Today I read") and "learned" in a1
                  and "Conversational Flow" in a1 and "Social Balance Training" in a1, f"{a1!r}")
            a2 = mt.answer("what did you learn today?")
            check("S4 self-model", a2 and a2 != a1, f"asked twice: {a2!r}")
            a3 = mt.answer("what have you learned about trust?")
            check("S4 self-model", a3 and "Social Balance Training" in a3 and "trust" in a3, f"{a3!r}")
            a4 = mt.answer("how do you know that?")
            check("S4 self-model", a4 and "Social Balance Training" in a4, f"{a4!r}")
            a5 = mt.answer("what do you know about a promise?")
            check("S4 self-model", a5 and a5.startswith("I know") and "trust" in a5, f"{a5!r}")
            a6 = mt.answer("what do you know?")
            check("S4 self-model", a6 and "2 classes" in a6, f"{a6!r}")
            clock[0] += 86400 * 2
            a7 = mt.answer("did you learn anything today?")
            check("S4 self-model", a7 and a7.startswith("Nothing") and "2 days ago" in a7, f"{a7!r}")

            # S5 its body
            q = lambda t: mt.answer(t)
            r = q("no can you hear me talking")
            check("S5 its body", r and r.startswith("Yes") and "microphone" in r, f"{r!r}")
            for t in ("like can you hear your own voice", "can you listen to yourself"):
                r = q(t)
                check("S5 its body", r and r.startswith("No") and "own voice" in r, f"{t}: {r!r}")
            r = q("could you see yourself?")
            check("S5 its body", r and r.startswith("No") and "camera" in r, f"{r!r}")
            mt.body = lambda: {"hear": {"on": False, "why": "another app has the microphone"},
                               "see": {"on": True, "faces": 0}}
            r = q("can you hear me?")
            check("S5 its body", r and r.startswith("Not right now") and "another app" in r, f"{r!r}")
            r = q("can you see me?")
            check("S5 its body", r and "don't see a face" in r, f"{r!r}")
            mt.body = None
            check("S5 its body", me.answer("do you remember what that was") is None,
                  "remembering taken as an ability")

        # S6 stand-ins
        from engine.agora_mind import Mind
        with tempfile.TemporaryDirectory() as d:
            m = Mind(d, owner_name="sunni")
            m.observe_utterance("my dog has something on his nose")
            check("S6 stand-ins", m.mind_waiting and m.pending, "no wait for 'something'")
            ks = m.observe_utterance("it was a bug")
            said = [m.realize(k) for k in ks]
            check("S6 stand-ins", said == ["your dog has a bug on his nose"], f"{said}")
            a = m.answer("do you remember what that was")
            check("S6 stand-ins", a and a.facts and "bug" in m.realize(a.facts[0]), f"{a}")
            m.observe_utterance("I have something to tell you")
            m.observe_utterance("it's a new job")
            a = m.answer("what did I tell you about the job")
            check("S6 stand-ins", a and a.facts and "new job" in m.realize(a.facts[0]), f"{a}")
            a = m.answer("what did I tell you about my dog")
            check("S6 stand-ins", a and a.facts and "bug" in m.realize(a.facts[0]), f"{a}")
            m.observe_utterance("I got one thing on my mind")
            m.observe_utterance("pizza")
            m.observe_utterance("I got one thing on my mind")
            a = m.answer("do you remember what that one thing was")
            check("S6 stand-ins", a and a.kind == "maybe" and a.slots.get("value") == "pizza", f"{a}")

        # S7 names' sounds
        from engine.agora_voice import find_pronunciation_lesson as lesson
        check("S7 names' sounds", lesson("that's pronounced sunny", "Sunni", "Agora")
              == ("user_name", "sunny", True), "owner")
        check("S7 names' sounds", lesson("it's pronounced Ah-gora", "Sunni", "Agora")
              == ("ai_name", "Ah-gora", True), "agora")
        check("S7 names' sounds", lesson("it's pronounced banana", "Sunni", "Agora") is None, "neither")

        # S8 lessons in talk
        with tempfile.TemporaryDirectory() as root:
            clock = [1_800_000_000.0]
            mt = MapTalk(os.path.join(root, "map"))
            room = Classroom(mt, os.path.join(root, "classroom"),
                             {"memory": 1.0, "lexical": 1.0}, ["companion"])
            desk = ClassDesk(room, os.path.join(root, "classroom"))
            desk.admin = True
            mt._language()
            mt.self_model.clock = lambda: clock[0]
            desk.learn("class_balance_001")
            got = mt.self_model.share("my friend made a promise to me")
            check("S8 lessons in talk", got and got[0].startswith("I learned in Social Balance Training"),
                  f"{got}")
            if got:
                mt.self_model.told(got[1])
                again = mt.self_model.share("my friend made a promise to me")
                check("S8 lessons in talk", again is None or again[1] != got[1], "same fact twice in a day")

        # S9 talk's reading
        with tempfile.TemporaryDirectory() as root:
            mt = MapTalk(os.path.join(root, "map"))
            L = mt._language()
            hear = lambda t: L.hear(t)[0]
            m1, m2 = hear("a kitten is small"), hear("a mansion is big")
            check("S9 talk's reading", m1.act == "tell" and m1.learned and m2.learned
                  and m1.learned[0][2] != m2.learned[0][2], f"{m1.learned} {m2.learned}")
            a = hear("is a kitten big?")
            check("S9 talk's reading", a.act == "ask" and a.yes is False, f"kitten big: {a.act} {a.yes}")
            a = hear("is a mansion big?")
            check("S9 talk's reading", a.act == "ask" and a.yes is True, f"mansion big: {a.act} {a.yes}")
            hear("a mug is warm")
            a = hear("is a mug warm?")
            check("S9 talk's reading", a.yes is True and L.word(a.other) == "warm",
                  f"mug warm: {a.yes} {a.other}")
            hear("a pencil is made of wood")
            check("S9 talk's reading", not L.g.holds("pen", "made_of", "wood"),
                  "a pencil's wood was given to pens")
            m = hear("my kitten is small")
            check("S9 talk's reading", not m.learned or all(f[0] != "word_kitten" for f in m.learned),
                  f"the owner's kitten taught kittens: {m.learned}")

        if failed:
            self.fail("Bug roster:\n  " + "\n  ".join(failed))


if __name__ == "__main__":
    unittest.main()
