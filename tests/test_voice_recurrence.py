#!/usr/bin/env python3
"""
Agora AI - knowing the owner's voice through recurrence
=======================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked that the audio competency and phonetics make voice recognition a
capability through recurrence. What the repo already had: the owner's
provisional voice reference from the six name recordings at birth
(agora_enrollment), a tri-state matcher, and VoiceProfileManager counting
interactions per voice; none of it was ever fed in conversation, because
the phone's recognizer held the microphone. Covered here:
- on Android 13+ Agora records the microphone itself and hands the sound
  to the recognizer, and switches that off if the recognizer does not
  take it
- each line heard is matched against the owner's reference; matches are
  counted and draw the reference toward the conversational voice, and at
  the competency threshold the voice is recognized, not provisional
- a different voice is not learned (only consented enrollment adds one)
- the voice is counted in the audio competency and voice profiles, the
  measured pitch replaces the neutral placeholder, and how the line
  sounded joins the sound concepts bound to its words
"""

import tempfile
import unittest

import numpy as np

from engine.agora_enrollment import NameLearningStore, extract_audio_features
from engine.offline_ai_audio_engine import SpeechAudioFeed, pcm16_rms
from tests.test_unified_birth import pcm_for, sample_pronunciation


def other_voice(sr=16000, length=1.4):
    t = np.arange(int(length * sr)) / sr
    rng = np.random.default_rng(3)
    env = 0.1 + 0.9 * (np.sin(np.pi * t * 3 / length) ** 2)
    sig = 0.3 * env * (rng.uniform(-1, 1, t.size) * 0.6 + np.sin(2 * np.pi * 300 * t))
    return (sig * 32767).astype("<i2").tobytes()


def seeded_store(root):
    store = NameLearningStore(root)
    store.seed_once({"user_name": "Sunni", "ai_name": "Poedex"}, sample_pronunciation())
    return store


class TestOwnerVoiceByRecurrence(unittest.TestCase):
    def test_pitch_is_measured(self):
        self.assertAlmostEqual(extract_audio_features(pcm_for(190))["pitch_hz"], 190, delta=8)

    def test_owner_recognized_after_enough_hearings(self):
        with tempfile.TemporaryDirectory() as root:
            store = seeded_store(root)
            before = list(store.data["speakers"]["owner"]["embedding"])
            became = []
            for i in range(4):
                heard = store.observe_speaker_pcm(pcm_for(186 + 2 * i), threshold=5)
                self.assertEqual(heard["speaker"], "owner")
                self.assertEqual(heard["status"], "provisional")
                became.append(heard["became_recognized"])
            heard = store.observe_speaker_pcm(pcm_for(190), threshold=5)
            self.assertEqual(heard["status"], "validated")
            self.assertTrue(heard["became_recognized"])
            self.assertFalse(any(became))
            again = store.observe_speaker_pcm(pcm_for(192), threshold=5)
            self.assertFalse(again["became_recognized"], "recognized once")
            self.assertNotEqual(store.data["speakers"]["owner"]["embedding"], before,
                                "the reference moves toward how the owner talks")
            self.assertEqual(store.classify_speaker_pcm(pcm_for(190))[0], "recognized_owner")
            # Kept across restarts, as features only.
            reloaded = NameLearningStore(root)
            self.assertEqual(reloaded.data["speakers"]["owner"]["status"], "validated")
            self.assertFalse(reloaded.data["raw_recordings_saved"])

    def test_other_voices_are_not_learned(self):
        with tempfile.TemporaryDirectory() as root:
            store = seeded_store(root)
            before = list(store.data["speakers"]["owner"]["embedding"])
            for _ in range(6):
                heard = store.observe_speaker_pcm(other_voice(), threshold=5)
                self.assertEqual(heard["speaker"], "unknown")
                self.assertEqual(heard["status"], "unknown")
            self.assertEqual(list(store.data["speakers"]), ["owner"])
            self.assertEqual(store.data["speakers"]["owner"]["embedding"], before)
            self.assertEqual(store.data["speakers"]["owner"].get("matches", 0), 0)

    def test_silence_is_not_a_voice(self):
        with tempfile.TemporaryDirectory() as root:
            store = seeded_store(root)
            self.assertIsNone(store.observe_speaker_pcm(bytes(32000)))


class TestOwnAudioFeed(unittest.TestCase):
    def test_off_the_phone_it_is_not_used(self):
        feed = SpeechAudioFeed()
        self.assertFalse(feed.supported())
        self.assertFalse(feed.usable)
        self.assertIsNone(feed.take_session())

    def test_switches_off_when_the_recognizer_misses_speech(self):
        feed = SpeechAudioFeed()
        feed._loud_seconds = 0.0
        for _ in range(5):
            self.assertFalse(feed.note_quiet(), "a quiet room is not a miss")
        feed._loud_seconds = 1.2
        self.assertFalse(feed.note_quiet())
        self.assertFalse(feed.note_quiet())
        self.assertTrue(feed.note_quiet())
        self.assertTrue(feed.failed)

    def test_switches_off_when_the_recognizer_refuses_it(self):
        feed = SpeechAudioFeed()
        self.assertFalse(feed.note_error())
        self.assertTrue(feed.note_error())
        self.assertTrue(feed.failed)
        working = SpeechAudioFeed()
        working.note_result()
        self.assertFalse(working.note_error())
        self.assertFalse(working.note_error(), "errors after it worked are ordinary")
        self.assertFalse(working.failed)

    def test_rms(self):
        self.assertEqual(pcm16_rms(b""), 0.0)
        self.assertAlmostEqual(pcm16_rms(np.full(100, 16384, "<i2").tobytes()), 0.5, places=3)


class _VoiceAudio:
    """Fake phone audio that hands over the sound of each line."""

    def __init__(self, base):
        self.base = base
        self.next_pcm = None

    def __getattr__(self, name):
        return getattr(self.base, name)

    def take_utterance_pcm(self):
        pcm, self.next_pcm = self.next_pcm, None
        return pcm


class TestRealCompanion(unittest.TestCase):
    def test_voice_reaches_learning(self):
        from tests.test_senses import _real_companion, _runtime_for

        with tempfile.TemporaryDirectory() as root:
            ai = _real_companion(root)
            try:
                ai.set_mode(extrovert=True)
                runtime = _runtime_for(ai)
                runtime.wake_phrases = ["come on", "ko", "hey", "okay"]
                runtime.dismiss_phrases = ["goodbye", "dismiss"]
                runtime.name_store = seeded_store(root)
                runtime.audio = _VoiceAudio(runtime.audio)
                ledger = ai.competency
                need = ledger["audio"].threshold

                pitches = []
                original = runtime._call_process_input

                def spy(text, extra):
                    pitches.append((extra.get("audio_metadata") or {}).get("pitch"))
                    return original(text, extra)
                runtime._call_process_input = spy

                for i in range(need):
                    runtime.state = runtime.state.__class__.LISTENING
                    runtime.audio.next_pcm = pcm_for(188 + i)
                    runtime._process_text_input("the garden looks lovely", heard=True)
                runtime.flush_learning()

                owner = runtime.name_store.data["speakers"]["owner"]
                self.assertEqual(owner["status"], "validated")
                self.assertTrue(ledger["audio"].is_known("voice:owner"))
                self.assertGreaterEqual(ai.voice_profiles.profiles["owner"].interaction_count, need)
                self.assertTrue(all(p is not None for p in pitches), "pitch measured")
                self.assertTrue(any(c[0] == "on_voice" and c[1].get("became_recognized")
                                    for c in runtime.screen.calls))
                bound = [c for c in ai.audio.sound_concept_memory.concepts.values()
                         if c.category_hypothesis == "speech_like"]
                self.assertTrue(bound, "how the line sounded is a sound concept")

                # Another person's voice: noticed, not learned or counted.
                runtime.state = runtime.state.__class__.LISTENING
                runtime.audio.next_pcm = other_voice()
                runtime._process_text_input("what are you", heard=True)
                runtime.flush_learning()
                self.assertEqual(list(runtime.name_store.data["speakers"]), ["owner"])
                self.assertNotIn("voice:unknown", ledger["audio"].counts)

                # Typed lines carry no voice.
                runtime.state = runtime.state.__class__.LISTENING
                runtime.audio.next_pcm = pcm_for(190)
                runtime._process_text_input("typed words", heard=False)
                self.assertIsNotNone(runtime.audio.next_pcm)
            finally:
                ai.shutdown()


if __name__ == "__main__":
    unittest.main()
