#!/usr/bin/env python3
"""
Agora AI - the reasoning map and its scored training loop
=========================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Dec 11 call: give Agora many ways to reason, let it choose which track
to follow and stack them ("reasons on reasons on reasons"), grow that ahead
of time in scored simulated conversations, and ship the grown map as every
Agora's base. Proven in code, not on the phone.

One combined test. Its bug roster names each check, so a failure says
exactly which part broke:
  R1  deduction    - Deeni is a dog, dogs bark: Deeni barks
  R2  induction    - members pooled by sub-kind: two barking dogs make "dogs
                     bark" likely but not "animals bark"
  R3  abduction    - Max barks like a dog: maybe Max is a dog
  R4  stacking     - that guess is built on: Max fetches (abduction, then deduction)
  R5  analogy      - two things alike in two ways: the third may carry over
  R6  together     - what keeps turning up together is noticed
  R7  before-after - music, then calm, twice: music then calm
  R8  needs        - a rough moment brings back what eased it before
  R9  conflict     - a new home for the same person is asked about
  R10 gaps         - a pet with no name, a name with no kind: asked
  R11 names        - a name or home never generalizes to a kind
  R12 credit       - a yes raises the track's trust, a no lowers it
  R13 decide       - sure enough to claim, unsure enough to ask, too weak to raise
  R14 no repeat    - what it already said is not said again
  R15 map file     - save, load, birth-trait tilt; the shipped map has its history
  R16 persistence  - beliefs and what it said survive a restart
  R17 grown map    - on owners it never trained on, the shipped map beats a blank one
"""

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.agora_reasoning import (DEFAULT_MAP_PATH, Conclusion,  # noqa: E402
                                    Reasoner, ReasoningMap)
from engine.agora_sim import evaluate, growth, train  # noqa: E402


def fresh(budget: int = 9, rmap=None) -> Reasoner:
    r = Reasoner(rmap or ReasoningMap(), rng=random.Random(3), budget=budget)
    r.begin_turn("talk", "news", "even")
    return r


def keys(conclusions):
    return {c.key for c in conclusions}


class TestAgoraReasoning(unittest.TestCase):

    def test_reasoning_map(self):
        roster = []

        def check(name, ok, detail=""):
            roster.append((name, bool(ok), detail))

        # R1 deduction
        r = fresh()
        r.observe("deeni", "is_a", "dog")
        r.observe("dog", "does", "bark")
        out = r.run_deduction(set(r.turn_terms))
        check("R1 deduction", "deeni|does|bark" in keys(out), keys(out))

        # R2 induction, pooled by sub-kind
        r = fresh()
        for name, kind, verb in (("deeni", "dog", "bark"), ("rex", "dog", "bark"),
                                 ("luna", "cat", "purr")):
            r.observe(name, "is_a", kind)
            r.observe(name, "does", verb)
        r.observe("dog", "is_a", "animal")
        r.observe("cat", "is_a", "animal")
        r.observe("deeni", "is_a", "animal")
        r.observe("rex", "is_a", "animal")
        r.observe("luna", "is_a", "animal")
        out = {c.key: c for c in r.run_induction(set(r.turn_terms))}
        dog_bark = out.get("dog|does|bark")
        animal_bark = out.get("animal|does|bark")
        check("R2 induction",
              dog_bark is not None and dog_bark.f == 1.0 and animal_bark is not None
              and animal_bark.f <= 0.5 and dog_bark.c > out.get("cat|does|purr").c,
              {k: (round(c.f, 2), round(c.c, 2)) for k, c in out.items()})

        # R3 abduction and R4 stacking (abduction, then deduction on the guess)
        r = fresh()
        r.observe("dog", "does", "bark")
        r.observe("dog", "does", "fetch")
        r.note_kind("dog", True)
        r.begin_turn("talk", "news", "even")
        r.observe("max", "does", "bark")
        r.note_kind("max", False)
        found = {c.key: c for c in r.think()}
        guess = found.get("max|is_a|dog")
        stacked = found.get("max|does|fetch")
        check("R3 abduction", guess is not None and guess.track == "abduction", list(found))
        check("R4 stacking", stacked is not None and stacked.chain[:2] == ("abduction", "deduction")
              and stacked.depth == 2, stacked and stacked.chain)

        # R5 analogy
        r = fresh()
        for verb in ("swim", "bubble", "hide"):
            r.observe("goldie", "does", verb)
        r.observe("finn", "does", "swim")
        r.observe("finn", "does", "bubble")
        out = r.run_analogy({"finn"})
        check("R5 analogy", "finn|does|hide" in keys(out), keys(out))

        # R6 together and R7 before-after
        r = fresh()
        for _ in range(3):
            r.begin_turn("heard", "news", "even")
            r.observe_term("music")
            r.observe_term("guitar")
            r.end_turn()
            r.begin_turn("talk", "news", "up")
            r.observe_state("calm")
            r.end_turn()
            r.begin_turn("talk", "news", "even")
            r.observe_term("work")
            r.end_turn()
        r.begin_turn("heard", "news", "even")
        r.observe_term("music")
        tog = keys(r.run_together({"music"}))
        seq = keys(r.run_before_after({"music"}))
        check("R6 together", "guitar|with|music" in tog or "music|with|guitar" in tog, tog)
        check("R7 before-after", "music|then|state:calm" in seq, seq)

        # R8 needs: a low moment brings back what eased it (music then calm, above)
        r.begin_turn("talk", "news", "low")
        r.observe_state("stressed")
        r.observe("music", "then", "state:calm")          # what it had worked out, now on the board
        needs = r.run_needs(set(r.turn_terms))
        check("R8 needs", any(c.kind == "suggest" and c.o == "music" for c in needs),
              [(c.kind, c.key) for c in needs])

        # R9 conflict
        r = fresh()
        r.observe("my:sister", "lives", "dayton")
        r.begin_turn("talk", "news", "even")
        r.observe("my:sister", "lives", "troy")
        conf = r.run_conflict(set(r.turn_terms))
        check("R9 conflict", any(c.kind == "conflict" and c.extra.get("old") == "dayton" for c in conf),
              [(c.kind, c.key, c.extra) for c in conf])

        # R10 gaps
        r = fresh()
        r.observe("my:dog", "is_a", "dog")
        r.note_kind("zeus", False)
        r.observe("zeus", "does", "neigh")
        gaps = keys(r.run_gaps(set(r.turn_terms)))
        check("R10 gaps", {"my:dog|name|?", "zeus|is_a|?"} <= gaps, gaps)

        # R11 names and homes never generalize to a kind
        r = fresh()
        r.observe("my:dog", "is_a", "dog")
        r.observe("my:dog", "name", "deeni")
        r.observe("my:sister", "is_a", "sister")
        r.observe("my:sister", "lives", "dayton")
        r.begin_turn("talk", "news", "even")
        r.observe("my:dog", "is_a", "dog")
        r.observe("my:sister", "is_a", "sister")
        bad = {"dog|name|deeni", "sister|lives|dayton"} & keys(r.think())
        check("R11 names", not bad, bad)

        # R12 credit: a yes raises, a no lowers
        m = ReasoningMap()
        r = fresh(rmap=m)
        r.observe("dog", "does", "bark")
        r.note_kind("dog", True)
        r.begin_turn("talk", "news", "even")
        r.observe("max", "does", "bark")
        r.note_kind("max", False)
        before = m.trust("abduction")
        guess = next(c for c in r.think() if c.key == "max|is_a|dog")
        r.pending = guess
        guess.kind = "question"
        r.answer(True)
        up = m.trust("abduction")
        r2 = fresh(rmap=m)
        r2.observe("cat", "does", "purr")
        r2.note_kind("cat", True)
        r2.begin_turn("talk", "news", "even")
        r2.observe("rex", "does", "purr")
        r2.note_kind("rex", False)
        g2 = next(c for c in r2.think() if c.key == "rex|is_a|cat")
        r2.pending = g2
        g2.kind = "question"
        r2.answer(False)
        down = m.trust("abduction")
        check("R12 credit", up > before and down < up, (before, up, down))

        # R13 decide: claim, question or quiet by the map's lines
        m = ReasoningMap()
        m.claim_threshold, m.ask_floor, m.explore = 0.7, 0.3, 0.0
        r = fresh(rmap=m)
        modes = []
        for p in (0.9, 0.5, 0.1):
            c = Conclusion("deduction", "x", "does", "y", 1.0, 0.9, 1, chain=("deduction",))
            c.score = p
            modes.append(r.decide(c))
        check("R13 decide", modes == ["claim", "question", "quiet"], modes)

        # R14 no repeat: once said outright, it isn't raised again
        r = fresh()
        r.observe("deeni", "is_a", "dog")
        r.observe("dog", "does", "bark")
        first = next(c for c in r.think() if c.key == "deeni|does|bark")
        first.score = 1.0
        r.map.claim_threshold = 0.5
        said = r.speak(first)
        r.begin_turn("talk", "news", "even")
        r.observe("deeni", "is_a", "dog")
        again = "deeni|does|bark" in keys(r.think())
        check("R14 no repeat", said == "claim" and not again, (said, again))

        # R15 map file: save, load, tilt; the shipped map carries its history
        with tempfile.TemporaryDirectory() as tmp:
            m = ReasoningMap()
            m.credit(["deduction"], "is_a", "talk|news|even", True)
            p = Path(tmp) / "map.json"
            m.save(p)
            back = ReasoningMap.load(p)
            tilted = back.tilted({"creative_exploration": 1.0, "expressiveness": 1.0})
            shipped = json.loads(DEFAULT_MAP_PATH.read_text(encoding="utf-8")) \
                if DEFAULT_MAP_PATH.exists() else {}
            history = shipped.get("rounds", [])
            check("R15 map file",
                  back.trust("deduction") == m.trust("deduction")
                  and tilted.trust("analogy") > back.trust("analogy")
                  and len(history) >= 4 and history[-1].get("settled")
                  and shipped.get("evaluation", {}).get("grown", {}).get("claim_accuracy", 0) >= 0.9,
                  (len(history), shipped.get("evaluation", {}).get("grown")))

        # R16 persistence
        with tempfile.TemporaryDirectory() as tmp:
            r = Reasoner(ReasoningMap(), rng=random.Random(1), storage=Path(tmp))
            r.begin_turn()
            r.observe("deeni", "is_a", "dog")
            r.claimed.add("deeni|does|bark")
            r.save()
            back = Reasoner(ReasoningMap(), rng=random.Random(1), storage=Path(tmp))
            check("R16 persistence", "deeni|is_a|dog" in back.beliefs
                  and "deeni|does|bark" in back.claimed, list(back.beliefs))

        # R17 grown map beats blank, on owners it never trained on
        shipped_map = ReasoningMap.load()
        blank = evaluate(ReasoningMap(), owners=4, sessions=2, seed=555)
        grown = evaluate(shipped_map, owners=4, sessions=2, seed=555)
        g_grown = growth(shipped_map, sessions=3, owners=4, seed=556)[-1]
        g_blank = growth(ReasoningMap(), sessions=3, owners=4, seed=556)[-1]
        check("R17 grown map",
              grown.score > blank.score and grown.deep_right > blank.deep_right
              and grown.claim_accuracy >= 0.85
              and g_grown["questions"] < g_blank["questions"] / 2,
              (round(blank.score, 1), round(grown.score, 1), grown.claim_accuracy,
               g_grown, g_blank))

        failed = [(n, d) for n, ok, d in roster if not ok]
        report = "\n".join(f"  {'ok  ' if ok else 'FAIL'} {n}  {d}"
                           for n, ok, d in roster)
        if "-v" in sys.argv or failed:
            print("\nReasoning bug roster:\n" + report)
        self.assertFalse(failed, "Reasoning bug roster:\n" + report)


class TestTrainingLoopMoves(unittest.TestCase):
    """A short training run from blank must lift the score and keep its history."""

    def test_short_training(self):
        start = evaluate(ReasoningMap(), owners=4, sessions=2, seed=777)
        rmap, history = train(rounds=4, owners=4, sessions=2, seed=11)
        after = evaluate(rmap, owners=4, sessions=2, seed=777)
        self.assertEqual(len(history), len(rmap.rounds))
        self.assertGreater(after.score, start.score,
                           f"training did not help: {start.row()} -> {after.row()}")


if __name__ == "__main__":
    unittest.main()
