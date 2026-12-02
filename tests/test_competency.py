#!/usr/bin/env python3
"""
Agora AI - every domain learns the way speech does
==================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked that Agora learn everything through the same means it learns to
speak, with a basic level of competency across all its domains from
birth. Covered here:
- one rule for every domain: count observations, confidence is
  count / threshold, stable at the threshold, threshold max(3, round(5/gain))
  (the lexicon's own rule for words)
- each domain starts at a basic level scaled by its specialization gain,
  with its seed forms known at birth
- progress is saved and reloaded; a later gain keeps what was learned
- in a real companion: literacy follows the lexicon, a heard word's sound
  shape becomes stable after enough hearings, a word tied to a thing seen
  is counted as grounding, and the composer weighs replies by competency
"""

import tempfile
import types
import unittest

from engine.agora_competency import (
    BASIC_LEVEL_RANGE, CompetencyLedger, DomainCompetency, basic_level,
    stability_threshold)


class TestOneRule(unittest.TestCase):
    def test_threshold_is_the_lexicon_rule(self):
        self.assertEqual(stability_threshold(1.0), 5)
        self.assertEqual(stability_threshold(1.6), 3)
        self.assertEqual(stability_threshold(0.8), 6)
        self.assertEqual(stability_threshold(0.1), 10)
        self.assertEqual(stability_threshold(None), 5)

    def test_counting_to_stable(self):
        d = DomainCompetency("visual", gain=1.0)
        for i in range(4):
            self.assertFalse(d.observe("red thing"))
        self.assertAlmostEqual(d.confidence("red thing"), 0.8)
        self.assertTrue(d.observe("red thing"))
        self.assertTrue(d.is_known("red thing"))
        self.assertFalse(d.observe("red thing"), "stable only once")
        self.assertEqual(d.confidence("red thing"), 1.0)

    def test_basic_level_from_birth(self):
        low, high = BASIC_LEVEL_RANGE
        self.assertEqual(basic_level(1.0), 0.2)
        self.assertEqual(basic_level(0.1), low)
        self.assertEqual(basic_level(5.0), high)
        d = DomainCompetency("audio", gain=1.2, seeds=["nasal", "vowel_low"])
        self.assertTrue(d.is_known("nasal"))
        self.assertEqual(d.learned, 0)
        self.assertEqual(d.level, basic_level(1.2))

    def test_level_grows_with_what_is_learned(self):
        d = DomainCompetency("visual", gain=1.0)
        start = d.level
        for thing in ("red thing", "blue thing", "green thing"):
            d.observe(thing, times=5)
        self.assertGreater(d.level, start)
        self.assertLess(d.level, 1.0)

    def test_saved_and_reloaded(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = CompetencyLedger({"visual": 1.0}, {"visual": ["face_detected"]}, root)
            ledger.observe("visual", "red thing", times=3)
            ledger.save()
            again = CompetencyLedger.load(root, {"visual": 1.6}, {"visual": ["face_detected"]})
            self.assertEqual(again["visual"].counts["red thing"], 3)
            self.assertEqual(again["visual"].threshold, 3, "current gain wins")
            self.assertTrue(again["visual"].is_known("face_detected"))
            self.assertTrue(again.observe("visual", "red thing") or
                            again["visual"].is_known("red thing"))


class TestRealCompanion(unittest.TestCase):
    def test_every_domain_has_a_basic_level_and_learns(self):
        from tests.test_senses import _real_companion, _runtime_for

        with tempfile.TemporaryDirectory() as root:
            ai = _real_companion(root)
            try:
                ledger = ai.competency
                gains = ai.response_composer.profile.gain_vector()
                for name, d in ledger.domains.items():
                    self.assertGreaterEqual(d.level, BASIC_LEVEL_RANGE[0], name)
                self.assertEqual(ledger["literacy"].threshold, ai.lexicon.STABILITY_THRESHOLD)
                self.assertEqual(ledger["audio"].threshold, stability_threshold(gains["audio"]))
                self.assertIn("face_detected", ledger["visual"].stable)
                self.assertIn("nasal", ledger["audio"].stable)

                # Literacy follows the lexicon: a typed word repeated becomes known.
                ai.set_mode(extrovert=True)
                for _ in range(ai.lexicon.STABILITY_THRESHOLD):
                    ai.process_input("the garden looks lovely")
                self.assertIn("garden", ai.lexicon.entries)
                self.assertTrue(ledger["literacy"].is_known("garden"))

                # Audio: a heard word's sound shape is counted like a word.
                runtime = _runtime_for(ai)
                need = ledger["audio"].threshold
                for _ in range(need):
                    runtime._learn_heard_line("my ball", "INFORM", None)
                runtime.flush_learning()
                shape = ai.audio.phonetic_lexemes["shape:ST-VL-AP"]
                self.assertIn("ball", shape.associated_text_forms)
                self.assertEqual(shape.confidence, 1.0)
                self.assertTrue(ledger["audio"].is_known("shape:ST-VL-AP"))

                # Grounding: a word said while a thing is in view is counted.
                ai._process_multimodal_grounding("INFORM", "look at the ball",
                                                 {"objects": ["red thing"]})
                self.assertTrue(any(k.endswith("~red thing")
                                    for k in ledger["grounding"].counts))

                # Replies lean on how competent each domain is.
                factor = ai.response_composer._competency_factor("visual")
                self.assertAlmostEqual(factor, 0.6 + 0.8 * ledger.level("visual"))
                self.assertEqual(ai.response_composer._competency_factor("voice"), 1.0)
                self.assertIn("competency", ai.get_genome_state())
            finally:
                ai.shutdown()


if __name__ == "__main__":
    unittest.main()
