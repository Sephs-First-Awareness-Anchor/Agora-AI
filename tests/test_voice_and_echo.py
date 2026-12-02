#!/usr/bin/env python3
"""
Agora AI - name pronunciation, own-voice echo, and voice genome wiring
======================================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Third phone test: Agora said the owner's name by its spelling, heard its
own voice as the owner's reply, and the voice genome never reached the
phone voice. Covered here:
- the owner can teach a name's sound, and an introduction that sounds
  like the typed name is learned; speech uses it, the screen does not
- a scheduled recognizer restart cannot reopen the mic after listening
  was stopped for speech, and stopping for speech discards half-heard words
- recognized lines during, just after, or repeating Agora's speech are dropped
- the genome's pitch and rate and the mood reach the phone voice, in range
Then Sir chose that each Agora is given its own voice at birth: pitch,
pace and one of the phone's offline voices, derived from the immutable
birth record so it never changes (and older companions get theirs too).
"""

import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import engine.offline_ai_audio_engine as audio_mod
from engine.agora_enrollment import NameLearningStore
from engine.agora_birth import select_birth
from engine.agora_voice import (
    EchoGuard, apply_pronunciations, birth_voice, find_pronunciation_lesson,
    is_echo, pick_installed_voice, sound_code, voice_settings)
from engine.offline_ai_audio_engine import AndroidSpeechEngine, AudioEngine, AudioEngineState
from engine.offline_ai_runtime import AIRuntimeState, OfflineAIRuntime


class TestPronunciationLessons(unittest.TestCase):
    def test_names_that_sound_alike_share_a_code(self):
        self.assertEqual(sound_code("Sunni"), sound_code("Sunny"))
        self.assertNotEqual(sound_code("Sunni"), sound_code("Bob"))

    def test_explicit_lessons(self):
        cases = {
            "say my name like Sunny": ("user_name", "Sunny", True),
            "my name is pronounced sunny": ("user_name", "sunny", True),
            "it's pronounced Sunny thank you": ("user_name", "Sunny", True),
            "say my name like sunny not soonie": ("user_name", "sunny", True),
            "say your name like Poe dex": ("ai_name", "Poe dex", True),
        }
        for text, expected in cases.items():
            self.assertEqual(find_pronunciation_lesson(text, "Sunni", "Poedex"), expected, text)

    def test_introduction_learned_only_when_it_sounds_like_the_name(self):
        self.assertEqual(find_pronunciation_lesson("my name is Sunny", "Sunni", "Poedex"),
                         ("user_name", "Sunny", False))
        self.assertIsNone(find_pronunciation_lesson("my name is Bob", "Sunni", "Poedex"))
        self.assertIsNone(find_pronunciation_lesson("I'm tired", "Sunni", "Poedex"))
        self.assertIsNone(find_pronunciation_lesson("the park was sunny today", "Sunni", "Poedex"))

    def test_spoken_form_replaces_whole_words_only(self):
        said = apply_pronunciations("Hello Sunni! Sunnis and Sunni.", {"Sunni": "Sunny"})
        self.assertEqual(said, "Hello Sunny! Sunnis and Sunny.")

    def test_store_keeps_spoken_form_beside_typed_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = NameLearningStore(tmp)
            pron = {"spectral_brightness": .2, "stress_position": .3, "rhythm_variation": .4,
                    "voicing": .5, "contour": .5, "confidence": .9}
            store.seed_once({"user_name": "Sunni", "ai_name": "Poedex"},
                            {"user_pronunciation": dict(pron), "ai_pronunciation": dict(pron),
                             "provisional_speaker": {"embedding": [.1, .2, .3, .4]}})
            store.set_spoken_form("user_name", "Sunny")
            again = NameLearningStore(tmp)
            self.assertEqual(again.spoken_forms(), {"Sunni": "Sunny"})
            self.assertEqual(again.data["names"]["user_name"]["typed"], "Sunni")


class TestEchoGuard(unittest.TestCase):
    def test_drops_while_speaking_and_just_after(self):
        now = [100.0]
        guard = EchoGuard(clock=lambda: now[0])
        guard.started("Hello Sunni! It's wonderful to see you!")
        self.assertTrue(guard.should_drop("anything at all"))
        guard.finished()
        now[0] += 0.5
        self.assertTrue(guard.should_drop("the park was sunny"))
        now[0] += 1.0
        self.assertFalse(guard.should_drop("the park was sunny today"))
        self.assertTrue(guard.should_drop("hello Sunni it's wonderful to see you"))
        now[0] += 20
        self.assertFalse(guard.should_drop("hello Sunni it's wonderful to see you"))

    def test_echo_needs_most_words_shared(self):
        self.assertTrue(is_echo("wonderful to see you", "It's wonderful to see you!"))
        self.assertFalse(is_echo("I want to see the park", "It's wonderful to see you!"))

    def test_audio_engine_drops_its_own_voice(self):
        engine = AudioEngine()
        heard = []
        engine.on_speech_result = heard.append
        engine.echo_guard.started("Hello Sunni")
        engine._handle_speech_result("hello sunny")
        engine.echo_guard.speaking = False
        engine.echo_guard.quiet_until = 0
        engine.echo_guard.last_end = time.time() - 30
        engine._handle_speech_result("tell me about the park")
        self.assertEqual(heard, ["tell me about the park"])


def _recognizer():
    with mock.patch.object(audio_mod, "IS_ANDROID", True), \
         mock.patch.object(audio_mod, "JNIUS_AVAILABLE", True):
        engine = AndroidSpeechEngine()
    engine._init_started = True
    engine._state = AudioEngineState.READY
    engine._activity = object()
    engine._recognizer = mock.Mock()
    return engine


class TestRecognizerRestarts(unittest.TestCase):
    def test_scheduled_restart_after_stop_does_not_reopen_mic(self):
        recognizer = _recognizer()
        recognizer._should_listen = False
        recognizer._start_internal()
        recognizer._recognizer.startListening.assert_not_called()
        self.assertFalse(recognizer._is_starting)

    def test_stop_for_speech_discards_half_heard_words(self):
        recognizer = _recognizer()
        with mock.patch.object(audio_mod, "run_on_ui_thread", lambda f: f, create=True):
            recognizer.stop(discard=True)
            recognizer._recognizer.cancel.assert_called_once()
            recognizer._recognizer.stopListening.assert_not_called()
            recognizer.stop()
            recognizer._recognizer.stopListening.assert_called_once()


class _FakeAudio:
    def __init__(self):
        self.spoken = []
        self.stops = []
        self.on_speech_result = None
        self.on_speaking_complete = None
        self.can_speak = self.can_listen = True

    def speak(self, text, params=None, phoneme_cb=None, on_complete=None):
        self.spoken.append((text, params))

    def stop_listening(self, discard=False):
        self.stops.append(discard)

    def start_listening(self, continuous=True):
        return True


def _runtime(name_store=None, genome=None):
    runtime = OfflineAIRuntime.__new__(OfflineAIRuntime)
    governor = types.SimpleNamespace(
        get_personalized_parameters=lambda: {"voice_gnome": genome or {"pitch": .5, "rate": .5}})
    runtime.ai = types.SimpleNamespace(
        user_name="Sunni", affect=types.SimpleNamespace(valence=0.0, arousal=0.4),
        governor=governor)
    runtime.ai_name = "Poedex"
    runtime.audio = _FakeAudio()
    runtime.ui = types.SimpleNamespace(screen=None, set_speaking=lambda text: None)
    runtime.state = AIRuntimeState.LISTENING
    runtime.listening_enabled = True
    runtime.speech_in_progress = False
    runtime.name_store = name_store
    runtime._session_pronunciations = {}
    runtime._pending_voice = None
    runtime._transition_to = lambda state: setattr(runtime, "state", state)
    return runtime


class TestRuntimeVoiceWiring(unittest.TestCase):
    def test_taught_name_is_spoken_but_reply_text_keeps_typed_name(self):
        runtime = _runtime()
        shown = []
        runtime.ui.set_speaking = shown.append
        self.assertTrue(runtime._learn_pronunciation("say my name like Sunny"))
        self.assertEqual(shown, ["Got it, Sunni."])
        self.assertEqual(runtime.audio.spoken[-1][0], "Got it, Sunny.")
        self.assertIn(True, runtime.audio.stops)

    def test_introduction_is_learned_and_conversation_continues(self):
        runtime = _runtime()
        self.assertFalse(runtime._learn_pronunciation("my name is Sunny"))
        self.assertEqual(runtime.spoken_text("Hi Sunni"), "Hi Sunny")

    def test_genome_and_mood_reach_the_phone_voice(self):
        runtime = _runtime(genome={"pitch": 1.0, "rate": 0.0})
        runtime._speak_text("hello there", voice={"pitch": 1.0, "rate": 0.0})
        params = runtime.audio.spoken[-1][1]
        self.assertGreater(params.to_android_pitch(), 1.1)
        self.assertLess(params.to_android_rate(), 0.9)
        default = voice_settings(None)
        self.assertEqual(default, (1.0, 0.92))

    def test_generated_reply_carries_its_voice_modulation(self):
        runtime = _runtime()
        runtime.ai._get_contextual_response = lambda intent, text: "content"
        runtime.ai.generate_response = lambda analysis, content: {
            "text": "Lovely to see you", "voice_modulation": {"pitch": 0.0, "rate": 1.0}}
        runtime._generate_response({"language": {"intent": "GREET"}, "user_input": "hi"})
        text, params = runtime.audio.spoken[-1]
        self.assertEqual(text, "Lovely to see you")
        self.assertLess(params.to_android_pitch(), 0.9)


def _born(name, mode="introvert", color="blue"):
    pron = {"count": 3, "source": "pcm", "stress_position": .4, "confidence": .9,
            "spectral_brightness": .3, "rhythm_variation": .4, "voicing": .6, "contour": .5}
    return select_birth(name, mode, color, "1990-05-04", ai_pronunciation=pron,
                        user_enrollment_complete=True).to_dict()


class TestBirthVoice(unittest.TestCase):
    def test_new_births_carry_a_voice_in_range(self):
        voice = _born("Poedex")["voice"]
        self.assertEqual(set(voice), {"version", "pitch", "rate", "timbre"})
        self.assertTrue(0.12 <= voice["pitch"] <= 0.88)
        self.assertTrue(0.2 <= voice["rate"] <= 0.8)
        self.assertTrue(0.0 <= voice["timbre"] <= 1.0)

    def test_voice_never_changes_and_older_records_get_the_same_one(self):
        record = _born("Poedex")
        self.assertEqual(_born("Poedex")["voice"], record["voice"])
        legacy = dict(record)
        legacy.pop("voice")
        legacy["committed_at"] = "2026-11-30T12:00:00+00:00"
        self.assertEqual(birth_voice(legacy), record["voice"])
        self.assertEqual(birth_voice(record), record["voice"])

    def test_companions_sound_different(self):
        voices = {tuple(sorted(_born(n)["voice"].items())) for n in
                  ("Poedex", "Mira", "Bolt", "Juniper", "Kato", "Lumen")}
        self.assertGreaterEqual(len(voices), 5)

    def test_companion_without_a_birth_record_still_has_a_stable_voice(self):
        self.assertEqual(birth_voice(None, "Poedex"), birth_voice(None, "poedex "))
        self.assertNotEqual(birth_voice(None, "Poedex"), birth_voice(None, "Mira"))

    def test_picks_only_installed_offline_voices_for_the_language(self):
        voices = [
            {"name": "en-us-x-b", "language": "en", "country": "US"},
            {"name": "en-us-x-a", "language": "en", "country": "US"},
            {"name": "en-us-x-net", "language": "en", "country": "US", "network": True},
            {"name": "en-us-x-missing", "language": "en", "country": "US", "installed": False},
            {"name": "en-gb-x-a", "language": "en", "country": "GB"},
            {"name": "fr-fr-x-a", "language": "fr", "country": "FR"},
        ]
        self.assertEqual(pick_installed_voice(voices, 0.0), "en-us-x-a")
        self.assertEqual(pick_installed_voice(voices, 0.99), "en-us-x-b")
        self.assertEqual(pick_installed_voice(voices, 0.5, "en-GB"), "en-gb-x-a")
        self.assertIsNone(pick_installed_voice(voices[2:4], 0.5))

    def test_birth_voice_sets_where_the_voice_sits(self):
        low = voice_settings(None, birth={"pitch": 0.15, "rate": 0.3})
        high = voice_settings(None, birth={"pitch": 0.85, "rate": 0.7})
        self.assertLess(low[0], 0.9)
        self.assertGreater(high[0], 1.1)
        self.assertLess(low[1], high[1])
        # Learned genome values move it from there.
        self.assertGreater(voice_settings({"pitch": .7}, birth={"pitch": .5})[0],
                           voice_settings({"pitch": .5}, birth={"pitch": .5})[0])

    def test_runtime_uses_its_birth_voice(self):
        runtime = _runtime()
        chosen = []
        runtime.audio.choose_voice = chosen.append
        runtime.set_birth_voice({"pitch": 0.85, "rate": 0.5, "timbre": 0.42})
        self.assertEqual(chosen, [0.42])
        runtime._speak_text("hello there")
        self.assertGreater(runtime.audio.spoken[-1][1].to_android_pitch(), 1.1)

    def test_phone_engine_switches_to_the_chosen_voice(self):
        with mock.patch.object(audio_mod, "IS_ANDROID", True), \
             mock.patch.object(audio_mod, "JNIUS_AVAILABLE", True):
            tts = audio_mod.AndroidTTSEngine()

        class Voice:
            def __init__(self, name, network=False):
                self.name, self.network = name, network
            def getName(self): return self.name
            def getLocale(self):
                return types.SimpleNamespace(getLanguage=lambda: "en", getCountry=lambda: "US")
            def getFeatures(self): return None
            def isNetworkConnectionRequired(self): return self.network

        voices = [Voice("en-us-x-c"), Voice("en-us-x-a"), Voice("en-us-x-net", True)]
        picked = []
        tts._tts = types.SimpleNamespace(
            getVoices=lambda: types.SimpleNamespace(toArray=lambda: voices),
            setVoice=lambda v: picked.append(v.getName()) or 0)
        tts._state = AudioEngineState.READY
        tts.choose_voice(0.9)
        self.assertEqual(picked, ["en-us-x-c"])
        self.assertEqual(tts.voice_name, "en-us-x-c")


if __name__ == "__main__":
    unittest.main()
