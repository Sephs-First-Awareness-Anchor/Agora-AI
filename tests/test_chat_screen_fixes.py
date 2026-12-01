#!/usr/bin/env python3
"""
Agora AI - chat screen regressions (mic, voice, face, bubbles)
==============================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

On the phone the chat screen showed "Microphone unavailable", no face,
no audible voice, and chat text that spilled out of its bubbles. Causes
covered here:
- Android 11+ hides the speech recognizer and TTS services from an app
  that does not declare <queries> for them
- the TTS listener tried to implement an abstract class, which PyJNIus
  cannot do, so the voice engine ended in ERROR
- speaking waited on the microphone and listening waited on the voice,
  and both were refused while the engines were still starting
- bubbles took their height before the text was measured
- the face sat at (0, 0) instead of inside its stage
Second phone test: the voice was fast and high (pitch and rate were
mapped to 2.0), and the face felt stiff. The chat screen now shows
Agora's expressive face, which listens, thinks, talks and reacts.
"""

import time
import types
import unittest
from pathlib import Path
from unittest import mock

from kivy.clock import Clock

import engine.offline_ai_audio_engine as audio_mod
from engine.offline_ai_audio_engine import (
    AndroidSpeechEngine, AndroidTTSEngine, AudioEngineState, MockAudioEngine)
from engine.offline_ai_runtime import OfflineAIRuntime

ROOT = Path(__file__).resolve().parents[1]


def _run_clock(seconds):
    end = time.time() + seconds
    while time.time() < end:
        Clock.tick()
        time.sleep(0.02)


class TestManifestQueries(unittest.TestCase):
    def test_speech_and_tts_services_are_visible(self):
        xml = (ROOT / "android" / "extra_manifest.xml").read_text()
        self.assertIn("android.speech.RecognitionService", xml)
        self.assertIn("android.intent.action.TTS_SERVICE", xml)
        spec = (ROOT / "buildozer.spec").read_text()
        self.assertIn("android.extra_manifest_xml = ./android/extra_manifest.xml", spec)
        self.assertIn("RECORD_AUDIO", spec)


def _android_engine(cls):
    """Build an engine as if on Android, without touching Java."""
    with mock.patch.object(audio_mod, "IS_ANDROID", True), \
         mock.patch.object(audio_mod, "JNIUS_AVAILABLE", True):
        engine = cls()
    engine._init_started = True
    engine._state = AudioEngineState.INITIALIZING
    return engine


class TestVoiceEngine(unittest.TestCase):
    def test_no_abstract_class_listener(self):
        source = (ROOT / "engine" / "offline_ai_audio_engine.py").read_text()
        self.assertNotIn("android/speech/tts/UtteranceProgressListener", source)
        self.assertNotIn("putString(TextToSpeech.Engine", source)
        self.assertIn("TextToSpeech$OnUtteranceCompletedListener", source)
        self.assertIn("USAGE_MEDIA", source)

    def test_speech_waits_for_the_engine_to_start(self):
        tts = _android_engine(AndroidTTSEngine)
        self.assertTrue(tts.available)
        done = []
        tts.speak("first", on_complete=lambda: done.append("first"))
        tts.speak("second", on_complete=lambda: done.append("second"))
        self.assertEqual(tts._pending[0], "second")
        _run_clock(0.1)
        # The superseded line is released; the newest waits for the engine.
        self.assertEqual(done, ["first"])

    def test_utterance_ends_when_android_stops_speaking(self):
        tts = _android_engine(AndroidTTSEngine)
        tts._state = AudioEngineState.READY
        answers = iter([True, True, False])
        tts._tts = types.SimpleNamespace(isSpeaking=lambda: next(answers, False))
        done = []
        tts._current_callback = lambda: done.append("done")
        tts._watch_until_done("hello there")
        _run_clock(1.6)
        self.assertEqual(done, ["done"])

    def test_completion_runs_once(self):
        tts = _android_engine(AndroidTTSEngine)
        done = []
        tts._current_callback = lambda: done.append("done")
        tts._finish_utterance()
        tts._finish_utterance()
        _run_clock(0.1)
        self.assertEqual(done, ["done"])


class TestRecognizer(unittest.TestCase):
    def test_start_while_starting_listens_when_ready(self):
        recognizer = _android_engine(AndroidSpeechEngine)
        self.assertTrue(recognizer.start(continuous=True))
        self.assertTrue(recognizer._start_when_ready)

    def test_start_while_listening_is_accepted(self):
        recognizer = _android_engine(AndroidSpeechEngine)
        recognizer._state = AudioEngineState.LISTENING
        self.assertTrue(recognizer.start(continuous=True))

    def test_failed_engine_says_why(self):
        recognizer = _android_engine(AndroidSpeechEngine)
        recognizer._state = AudioEngineState.ERROR
        recognizer._last_error = "No speech recognition service on this phone."
        self.assertFalse(recognizer.start())
        self.assertIn("speech recognition", recognizer.last_error)


class TestRuntimeReadiness(unittest.TestCase):
    def _fake_runtime(self, audio):
        fake = types.SimpleNamespace(audio=audio, listening_enabled=False)
        fake._audio_can = lambda ability: OfflineAIRuntime._audio_can(fake, ability)
        return fake

    def test_listening_does_not_wait_on_the_voice(self):
        audio = types.SimpleNamespace(is_ready=False, can_listen=True, can_speak=False,
                                      start_listening=lambda continuous=True: True)
        fake = self._fake_runtime(audio)
        self.assertTrue(OfflineAIRuntime.enable_listening(fake))
        self.assertTrue(fake.listening_enabled)

    def test_refused_start_is_reported(self):
        audio = types.SimpleNamespace(is_ready=True, can_listen=True,
                                      start_listening=lambda continuous=True: False)
        fake = self._fake_runtime(audio)
        self.assertFalse(OfflineAIRuntime.enable_listening(fake))
        self.assertFalse(fake.listening_enabled)

    def test_mock_engine_offers_both(self):
        audio = MockAudioEngine()
        self.assertTrue(audio.can_speak)
        self.assertTrue(audio.can_listen)


class TestChatBubbles(unittest.TestCase):
    def test_short_text_hugs_and_long_text_wraps(self):
        from app.ui.screens.companion import ChatBubble
        short = ChatBubble("how are", is_ai=False)
        short.fit(280)
        self.assertLess(short.width, 280)
        self.assertGreater(short.height, 0)

        long_text = ("how are you doing today, I wanted to tell you a long story "
                     "about my dog Deeni and the park we went to this morning")
        wrapped = ChatBubble(long_text, is_ai=True)
        wrapped.fit(280)
        self.assertLessEqual(wrapped.width, 280)
        self.assertGreater(wrapped.height, short.height * 1.8)

    def test_refit_follows_a_wider_screen(self):
        from app.ui.screens.companion import ChatBubble
        bubble = ChatBubble("a sentence that is long enough to wrap on a narrow phone",
                            is_ai=True)
        bubble.fit(160)
        narrow_height = bubble.height
        bubble.fit(900)
        self.assertLess(bubble.height, narrow_height)


class TestNaturalVoice(unittest.TestCase):
    def test_default_voice_is_normal_pitch_and_unhurried(self):
        from engine.offline_ai_audio_engine import VoiceParams
        params = VoiceParams()
        self.assertAlmostEqual(params.to_android_pitch(), 1.0, delta=0.05)
        self.assertLessEqual(params.to_android_rate(), 1.0)
        self.assertGreaterEqual(params.to_android_rate(), 0.8)

    def test_extremes_stay_in_android_range(self):
        from engine.offline_ai_audio_engine import VoiceParams
        self.assertEqual(VoiceParams(pitch=9, rate=9).to_android_pitch(), 2.0)
        self.assertEqual(VoiceParams(pitch=0, rate=0).to_android_rate(), 0.5)


class TestExpressiveFace(unittest.TestCase):
    def setUp(self):
        from app.ui.components.expressive_face import ExpressiveFace
        self.face = ExpressiveFace(size=(400, 300))
        self.face.start()

    def tearDown(self):
        self.face.cleanup()

    def test_every_picked_expression_exists(self):
        import random as _random
        names = set()
        for _ in range(400):
            names.add(self.face._pick_expression())
        for name in names | {"dramatic_gasp", "lean_forward", "move_to_center",
                             "dramatic_entrance"}:
            self.assertTrue(hasattr(self.face, f"_x_{name}"), name)
            self.face.express(name)
        _run_clock(0.3)

    def test_introvert_rests_as_bubble_and_wakes_to_talk(self):
        self.face.go_idle(introvert=True)
        self.assertTrue(self.face.is_bubble)
        self.face.start_speaking("Hello there!")
        self.assertFalse(self.face.is_bubble)
        self.assertTrue(self.face.is_speaking)
        self.face.stop_speaking()
        self.assertFalse(self.face.is_speaking)

    def test_rest_waits_for_the_sentence_to_finish(self):
        self.face.start_speaking("A sentence still being said.")
        self.face.go_idle(introvert=True)
        self.assertFalse(self.face.is_bubble)
        self.face.stop_speaking()
        _run_clock(0.8)
        self.assertTrue(self.face.is_bubble)

    def test_phonemes_shape_the_mouth(self):
        self.face.start_speaking("ma")
        self.face.on_phoneme("m")
        _run_clock(0.15)
        closed = self.face.mouth_open
        self.face.on_phoneme("a")
        _run_clock(0.15)
        self.assertGreater(self.face.mouth_open, closed + 0.3)
        self.face.stop_speaking()

    def test_safety_stop_ends_speech(self):
        self.face.start_speaking("")
        self.assertTrue(self.face.is_speaking)
        _run_clock(1.7)
        self.assertFalse(self.face.is_speaking)

    def test_frames_draw_without_errors(self):
        for state in ("start_listening", "start_thinking", "stop_thinking"):
            getattr(self.face, state)()
            self.face._render_loop(1 / 60.0)
        self.assertTrue(len(self.face.canvas.children) > 0)


if __name__ == "__main__":
    unittest.main()
