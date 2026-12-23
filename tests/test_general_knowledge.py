#!/usr/bin/env python3
"""
Agora AI - general knowledge of words from birth
================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's ask: Agora asked about nearly every word he said ("What's talking?",
"What does kind mean to you?"). It needs general knowledge it can build
on, and it should infer when it meets words like ones it knows. Covered
here:
- it is born knowing everyday English, sized by its lexical gain
- it works out words built from ones it knows (unkindly, retold, kindness)
- it relates a word it doesn't know to one it does, and checks the guess
- it answers "what does X mean?" and learns from the owner's answers
- in a real conversation it no longer asks about common words
"""

import tempfile
import unittest

from engine.agora_knowledge import (GeneralKnowledge, WordKnowledge, answers_no,
                                    answers_yes, asked_meaning_of)

# What Sir said in the screenshots that it asked about.
SCREENSHOT_WORDS = ["talking", "kind", "good", "opposite", "figure", "describe",
                    "doing", "name", "think", "word", "somebody", "nice", "bad"]


class TestPack(unittest.TestCase):
    def test_pack_loads_with_everyday_words(self):
        pack = GeneralKnowledge.shared()
        self.assertGreater(len(pack.words), 15000)
        self.assertIn("the", pack.function_words)
        pos, gloss, like, opposite, kinds = pack.entry("good")[:5]
        self.assertEqual(pos, "a")
        self.assertIn("bad", opposite)
        self.assertTrue(gloss)
        self.assertIn("dog", pack.entry("puppy")[4] + pack.entry("puppy")[2])

    def test_screenshot_words_are_known_from_birth(self):
        with tempfile.TemporaryDirectory() as root:
            knowledge = WordKnowledge(root)
            for word in SCREENSHOT_WORDS:
                self.assertTrue(knowledge.knows(word), word)

    def test_vocabulary_follows_lexical_gain(self):
        with tempfile.TemporaryDirectory() as root:
            small = WordKnowledge(root, lexical_gain=0.4)
            large = WordKnowledge(root, lexical_gain=1.5)
            self.assertLess(small.vocabulary_size, large.vocabulary_size)
            self.assertGreaterEqual(small.vocabulary_size, 3000)
            for word in ("talking", "kind", "good"):
                self.assertTrue(small.knows(word), word)


class TestInference(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.knowledge = WordKnowledge(self.root.name)

    def tearDown(self):
        self.root.cleanup()

    def test_built_words(self):
        cases = {"unkindly": "in an unkind way", "retold": "tell again",
                 "kindness": "being kind", "unkind": "not kind"}
        for word, meaning in cases.items():
            understood = self.knowledge.understand(word)
            self.assertIsNotNone(understood, word)
            self.assertEqual(understood.meaning(), meaning, word)

    def test_two_everyday_senses_are_both_given(self):
        meaning = self.knowledge.understand("kind").meaning()
        self.assertIn("category", meaning)
        self.assertIn("considerate", meaning)

    def test_guess_relates_an_unknown_word_to_a_known_one(self):
        small = WordKnowledge(self.root.name, lexical_gain=0.4)
        unknown = [w for w in GeneralKnowledge.shared().order[9000:12000]
                   if not small.knows(w) and small.guess(w)]
        self.assertTrue(unknown)
        relation, other = small.guess(unknown[0])
        self.assertIn(relation, ("like", "kind"))
        self.assertTrue(small.knows(other))
        self.assertIsNone(small.guess("kind"), "a known word needs no guess")

    def test_nonsense_has_no_guess(self):
        self.assertFalse(self.knowledge.knows("zorblat"))
        self.assertIsNone(self.knowledge.guess("zorblat"))
        self.assertIsNone(self.knowledge.understand("zorblat"))


class TestLearning(unittest.TestCase):
    def test_learn_from_explanations_and_keep_them(self):
        with tempfile.TemporaryDirectory() as root:
            knowledge = WordKnowledge(root)
            self.assertTrue(knowledge.learn_from_explanation("dachshund", "it's a kind of dog"))
            self.assertTrue(knowledge.learn_from_explanation("poedexy", "poedexy is like nice"))
            self.assertTrue(knowledge.learn_from_explanation("beagle", "it's a dog breed"))
            self.assertFalse(knowledge.learn_from_explanation("zorblat", "hmm"))

            again = WordKnowledge(root)
            self.assertEqual(again.learned["dachshund"]["kind"], ["dog"])
            self.assertEqual(again.learned["dachshund"]["gloss"], "a kind of dog")
            self.assertEqual(again.learned["poedexy"]["like"], ["nice"])
            self.assertEqual(again.learned["beagle"]["kind"], ["breed"])
            self.assertTrue(again.knows("dachshund"))
            self.assertEqual(again.understand("dachshund").meaning(), "a kind of dog")

    def test_confirm(self):
        with tempfile.TemporaryDirectory() as root:
            knowledge = WordKnowledge(root, lexical_gain=0.4)
            self.assertTrue(knowledge.confirm("zorblat", "like", "nice"))
            self.assertTrue(knowledge.knows("zorblat"))
            self.assertEqual(knowledge.understand("zorblat").like, ["nice"])


class TestQuestions(unittest.TestCase):
    def test_meaning_questions(self):
        asked = {
            "what does kind mean": "kind",
            "Poedex what does sunny mean?": "sunny",
            "what is a dachshund": "dachshund",
            "what's love": "love",
            "define feline": "feline",
            "do you know what a beagle is": "beagle",
            "what is the meaning of life": "life",
        }
        for line, word in asked.items():
            self.assertEqual(asked_meaning_of(line), word, line)
        for line in ("what's wrong", "what's new", "what do dogs eat", "what do you think",
                     "what does that mean", "what is your name", "what's the matter",
                     "what is going on", "what's up"):
            self.assertIsNone(asked_meaning_of(line, frozenset({"your"})), line)

    def test_answers(self):
        self.assertTrue(answers_yes("yeah kind of"))
        self.assertTrue(answers_no("not really"))
        self.assertFalse(answers_yes("it's a kind of dog"))


class TestConversation(unittest.TestCase):
    """Sir's own lines from the screenshots, through a real companion."""

    def setUp(self):
        from tests.test_senses import _real_companion

        self.root = tempfile.TemporaryDirectory()
        self.ai = _real_companion(self.root.name)
        self.ai.set_mode(extrovert=True)

    def tearDown(self):
        self.ai.shutdown()
        self.root.cleanup()

    def say(self, line):
        analysis = self.ai.process_input(line)
        intent = analysis.get("language", {}).get("intent", "INFORM")
        content = self.ai._get_contextual_response(intent, line)
        reply = self.ai.generate_response(analysis, content)
        return reply.get("text", content) if isinstance(reply, dict) else str(reply)

    def test_common_words_are_not_asked_about(self):
        lines = ["what are you talking about", "talking is what we're doing",
                 "you're so kind", "good",
                 "it's like that's a good I don't know how to describe the word good it's the opposite of bad",
                 "well we'll get there you'll figure it out as we go", "it's sunny today"]
        composer = self.ai.response_composer
        for line in lines:
            self.assertEqual(composer.unknown_words(line, ("sunni",)), [], line)
            reply = self.say(line)
            for frame in ("haven't heard that one", "Tell me what that is", "mean to you"):
                self.assertNotIn(frame, reply, line)

    def test_a_misheard_name_is_not_a_new_word(self):
        composer = self.ai.response_composer
        self.assertEqual(composer.unknown_words("hi it's suny", ("sunni",)), [])

    def test_answers_what_a_word_means(self):
        reply = self.say("what does kind mean")
        self.assertIn("Kind means", reply)
        self.assertIn("considerate", reply)
        self.assertIn("unkind way", self.say("what does unkindly mean"))

    def test_learns_from_the_owners_answer(self):
        self.assertIn("don't know dachshund", self.say("what is a dachshund"))
        self.assertIn("kind of dog", self.say("it's a kind of dog"))
        self.assertIn("a kind of dog", self.say("what is a dachshund"))
        self.assertEqual(self.ai.knowledge.learned["dachshund"]["kind"], ["dog"])

    def test_an_unknown_word_it_can_place_is_checked_not_asked(self):
        small = WordKnowledge(self.root.name + "/small", lexical_gain=0.4)
        composer = self.ai.response_composer
        composer.knowledge = small
        word = next(w for w in GeneralKnowledge.shared().order[9000:12000]
                    if len(w) >= 5 and not small.knows(w) and small.guess(w))
        relation, other = small.guess(word)
        reply = self.say(f"what is a {word}")
        self.assertIn(other, reply)
        self.assertIn("not sure", reply)
        self.assertIn(self.say("yes"), (f"Got it. {word.capitalize()} is like {other}.",
                                         f"{word.capitalize()}, like {other}. I'll remember that.",
                                         f"Got it. {word.capitalize()} is a kind of {other}.",
                                         f"So {word} is a kind of {other}. I'll remember that."))
        self.assertTrue(small.knows(word))


if __name__ == "__main__":
    unittest.main()
