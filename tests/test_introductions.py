#!/usr/bin/env python3
"""
Agora AI - learning another person's voice through an introduction
==================================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's rule: when the owner introduces another person, Agora may ask that
person for permission to learn their voice, and it must tell an
introduction apart from someone only being mentioned. Covered here:
- introductions are found; mentions are not
- only the introduced person can say yes, in a voice that is not the
  owner's; the owner's yes and a typed yes do not count
- with permission, six recordings of their name give Agora their voice;
  only sound features are kept
- the person, or the owner, can have the voice forgotten
"""

import tempfile
import unittest

import numpy as np

from engine.agora_enrollment import NameLearningStore
from engine.agora_introductions import (IntroductionSession, find_forget_request,
                                        find_introduction, name_from_answer,
                                        says_no, says_yes)
from tests.test_unified_birth import pcm_for
from tests.test_voice_recurrence import _VoiceAudio, other_voice, seeded_store

AI, OWNER = "Poedex", "Sunni"


def jo_voice(i=0, sr=16000):
    """The introduced person: one steady voice, a little different each time."""
    length = 1.3 + 0.05 * (i % 3)
    t = np.arange(int(length * sr)) / sr
    rng = np.random.default_rng(3)
    env = 0.1 + 0.9 * (np.sin(np.pi * t * 3 / length) ** 2)
    sig = 0.3 * env * (rng.uniform(-1, 1, t.size) * 0.6 + np.sin(2 * np.pi * 300 * t))
    return (sig * 32767).astype("<i2").tobytes()


class TestIntroductionOrMention(unittest.TestCase):
    INTRODUCTIONS = {
        "meet Jo": "Jo",
        "hey Poedex, meet my brother Devlin": "Devlin",
        "this is Jo": "Jo",
        "This is my friend Jo, she's visiting": "Jo",
        "I want you to meet Jo": "Jo",
        "I'd like you to meet Marcus": "Marcus",
        "say hi to Jo": "Jo",
        "come say hi to Marcus": "Marcus",
        "let me introduce you to Jo": "Jo",
        "Jo, meet Poedex": "Jo",
        "this is Jo from work": "Jo",
        "okay so this is Jo and she's my cousin": "Jo",
    }
    WITHOUT_A_NAME = ["here's my sister", "Poedex this is my sister", "I'd like you to meet my mom"]
    MENTIONS = [
        "I met Jo yesterday",
        "Jo said hi",
        "I have to meet Jo at the store tomorrow",
        "meet Jo tomorrow",
        "say hi to Jo for me",
        "tell Jo I said hi",
        "this is Jo's phone",
        "this is my sister's car",
        "you should meet Jo sometime",
        "did you meet Jo",
        "Jo is coming over later",
        "meet my friend at noon",
        "meet me at the park",
        "this is great",
        "this is really cool",
        "this is it",
        "here's the thing",
        "here is what I think",
        "this is my house",
        "this is Sunni",
        "this is Poedex",
    ]

    def test_introductions(self):
        for line, name in self.INTRODUCTIONS.items():
            intro = find_introduction(line, AI, OWNER)
            self.assertIsNotNone(intro, line)
            self.assertEqual(intro.name, name, line)

    def test_introductions_without_a_name(self):
        for line in self.WITHOUT_A_NAME:
            intro = find_introduction(line, AI, OWNER)
            self.assertIsNotNone(intro, line)
            self.assertIsNone(intro.name, line)
            self.assertTrue(intro.relation, line)

    def test_mentions_are_not_introductions(self):
        for line in self.MENTIONS:
            self.assertIsNone(find_introduction(line, AI, OWNER), line)

    def test_answers(self):
        for line in ("yes", "sure, go ahead", "yeah you can", "I don't mind", "no problem"):
            self.assertTrue(says_yes(line), line)
            self.assertFalse(says_no(line), line)
        for line in ("no", "nope", "I'd rather not", "okay but don't", "please don't"):
            self.assertTrue(says_no(line), line)
            self.assertFalse(says_yes(line), line)
        self.assertFalse(says_yes("what do you mean"))
        for line, name in (("I'm Jo", "Jo"), ("my name is Dana", "Dana"),
                           ("hi I'm Marcus", "Marcus"), ("Jo", "Jo")):
            self.assertEqual(name_from_answer(line, AI, OWNER), name)

    def test_forget_requests(self):
        self.assertEqual(find_forget_request("forget my voice"), ("self", None))
        self.assertEqual(find_forget_request("Poedex, delete my voice", AI), ("self", None))
        self.assertEqual(find_forget_request("please forget Jo's voice"), ("name", "Jo"))
        self.assertIsNone(find_forget_request("forget it"))


class TestStore(unittest.TestCase):
    def test_who_spoke_learns_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            store = seeded_store(root)
            before = list(store.data["speakers"]["owner"]["embedding"])
            self.assertEqual(store.who_spoke(pcm_for(190)), "owner")
            self.assertEqual(store.who_spoke(other_voice()), "unknown")
            self.assertIsNone(store.who_spoke(bytes(32000)))
            self.assertEqual(store.data["speakers"]["owner"]["embedding"], before)
            self.assertNotIn("lines_heard", store.data)

    def test_forget_another_voice_keeps_the_owner(self):
        with tempfile.TemporaryDirectory() as root:
            store = seeded_store(root)
            store.add_consented_other_speaker("Jo", [jo_voice(i) for i in range(6)])
            self.assertEqual(store.speaker_label("jo"), "Jo")
            self.assertFalse(store.forget_speaker("owner"))
            self.assertTrue(store.forget_speaker("Jo"))
            self.assertEqual(list(NameLearningStore(root).data["speakers"]), ["owner"])

    def test_recordings_must_sound_like_one_person(self):
        session = IntroductionSession("Jo")
        session.stage = "recording"
        from engine.agora_enrollment import extract_audio_features
        self.assertTrue(session.add_sample(jo_voice(), extract_audio_features(jo_voice())))
        self.assertFalse(session.add_sample(pcm_for(190), extract_audio_features(pcm_for(190))))
        self.assertEqual(len(session.samples), 1)


class TestIntroducingSomeone(unittest.TestCase):
    def setUp(self):
        from tests.test_senses import _real_companion, _runtime_for

        self.root = tempfile.TemporaryDirectory()
        self.ai = _real_companion(self.root.name)
        self.ai.set_mode(extrovert=True)
        runtime = _runtime_for(self.ai)
        runtime.wake_phrases = ["come on", "ko", "hey", "okay"]
        runtime.dismiss_phrases = ["goodbye", "dismiss"]
        runtime.name_store = seeded_store(self.root.name)
        runtime.audio = _VoiceAudio(runtime.audio)
        runtime.ai.user_name = OWNER
        self.said = []
        runtime.on_response_ready = self.said.append
        runtime.disable_listening = lambda discard=False: True
        runtime.enable_listening = lambda: True
        self.runtime = runtime

    def tearDown(self):
        self.ai.shutdown()
        self.root.cleanup()

    def hear(self, text, pcm):
        runtime = self.runtime
        runtime.state = runtime.state.__class__.LISTENING
        runtime.audio.next_pcm = pcm
        runtime._process_text_input(text, heard=True)
        return self.said[-1] if self.said else None

    def type(self, text):
        runtime = self.runtime
        runtime.state = runtime.state.__class__.LISTENING
        runtime._process_text_input(text, heard=False)
        return self.said[-1] if self.said else None

    def test_introduced_person_agrees_and_is_learned(self):
        runtime = self.runtime
        reply = self.hear("Poedex, meet my friend Jo", pcm_for(190))
        self.assertIn("Jo", reply)
        self.assertIn("learn your voice", reply)
        self.assertEqual(runtime._introduction.stage, "consent")

        self.assertIn("from Jo", self.hear("yes", pcm_for(191)), "the owner can't agree for Jo")
        self.assertEqual(runtime._introduction.stage, "consent")
        self.assertIn("out loud", self.type("yes"), "a typed yes isn't Jo's")

        self.assertIn("six times", self.hear("sure, go ahead", jo_voice()).replace("6", "six"))
        self.assertEqual(runtime._introduction.stage, "recording")

        count = len(self.said)
        self.hear("Sunni here, keep going", pcm_for(190))
        self.assertEqual(len(self.said), count, "the owner's line is not a recording")

        for i in range(6):
            reply = self.hear("Jo", jo_voice(i))
        self.assertIn("I'll know your voice", reply)
        self.assertIsNone(runtime._introduction)
        store = runtime.name_store
        self.assertIn("Jo", store.data["speakers"])
        self.assertEqual(store.data["speakers"]["Jo"]["status"], "provisional")
        self.assertFalse(NameLearningStore(self.root.name).data["raw_recordings_saved"])
        self.assertTrue(any(c[0] == "on_voice" and c[1].get("speaker") == "Jo"
                            for c in runtime.screen.calls))

        # Jo is now recognized by recurrence, like the owner.
        heard = store.observe_speaker_pcm(jo_voice(1), threshold=5)
        self.assertEqual(heard["speaker"], "Jo")

        # Jo can take it back.
        self.assertIn("forgotten your voice", self.hear("forget my voice", jo_voice(2)))
        self.assertEqual(list(store.data["speakers"]), ["owner"])

    def test_no_means_no(self):
        self.hear("this is Jo", pcm_for(190))
        self.assertIn("won't learn", self.hear("no thanks", jo_voice()))
        self.assertIsNone(getattr(self.runtime, "_introduction", None))
        self.assertEqual(list(self.runtime.name_store.data["speakers"]), ["owner"])

    def test_a_mention_asks_nothing(self):
        self.hear("I met Jo yesterday at the park", pcm_for(190))
        self.assertIsNone(getattr(self.runtime, "_introduction", None))
        self.assertFalse(any("learn your voice" in s for s in self.said))

    def test_only_the_owner_introduces(self):
        self.hear("this is Sam", other_voice())
        self.assertIsNone(getattr(self.runtime, "_introduction", None))

    def test_name_asked_when_not_given(self):
        self.assertIn("What's your name", self.hear("this is my sister", pcm_for(190)))
        reply = self.hear("I'm Dana", jo_voice())
        self.assertIn("Dana", reply)
        self.assertEqual(self.runtime._introduction.stage, "consent")
        self.assertEqual(self.runtime._introduction.name, "Dana")

    def test_owner_can_have_a_voice_forgotten(self):
        store = self.runtime.name_store
        store.add_consented_other_speaker("Jo", [jo_voice(i) for i in range(6)])
        self.assertIn("forgotten Jo's voice", self.hear("forget Jo's voice", pcm_for(190)))
        self.assertEqual(list(store.data["speakers"]), ["owner"])

    def test_owner_can_call_it_off(self):
        self.hear("meet Jo", pcm_for(190))
        self.assertIn("never mind", self.hear("never mind", pcm_for(190)).lower())
        self.assertIsNone(getattr(self.runtime, "_introduction", None))


if __name__ == "__main__":
    unittest.main()
