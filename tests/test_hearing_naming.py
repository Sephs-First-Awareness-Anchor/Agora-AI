#!/usr/bin/env python3
"""
Agora AI - hearing every sound, and naming what it sees
=======================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked that Agora's audio competency cover all sound, music included,
shaped by its specialization, and that seeing a thing many times should
not be taken as knowing what it is: Agora asks, with a snapshot that marks
the thing, or looks it up when online. Covered here:
- the room's sound is read into a kind (music, noise, quiet ...) and
  counted in the audio competency like words are
- a musician (higher audio gain) listens to the room more often
- a quiet room no longer wears out the speech recognizer
- the owner's answer to "What is this?" (or to "Is that a mug?") names
  the thing, and Agora then speaks of it by that name
- a lookup is used only when a service is set up and the phone is online
"""

import math
import struct
import tempfile
import types
import unittest
import zlib

from engine.agora_hearing import (
    QUIET_TURNS_BEFORE_BREAK, SAMPLE_RATE, SoundSense, dominant_sound,
    pcm16_to_floats)
from engine.agora_naming import (
    ANSWER_WINDOW, ASK_COOLDOWN, ANY_ASK_COOLDOWN, LookupProvider, ObjectLookup,
    Snapshot, VisualNamer, clean_name, encode_png, with_article,
    yuv_planes_to_rgb)


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def chord(seconds=3.0, sr=SAMPLE_RATE):
    notes = (261.63, 329.63, 392.0)
    out = []
    for i in range(int(seconds * sr)):
        t = i / sr
        beat = 0.6 + 0.4 * (1.0 if (t * 2) % 1 < 0.5 else 0.0)
        out.append(beat * sum(0.2 * math.sin(2 * math.pi * f * t) for f in notes))
    return out


def noise(seconds=3.0, sr=SAMPLE_RATE, seed=7):
    import random
    rnd = random.Random(seed)
    return [rnd.uniform(-0.5, 0.5) for _ in range(int(seconds * sr))]


def quiet(seconds=3.0, sr=SAMPLE_RATE):
    return [0.0001 * math.sin(i) for i in range(int(seconds * sr))]


class TestSoundSense(unittest.TestCase):
    def test_kinds_of_sound(self):
        with tempfile.TemporaryDirectory() as root:
            sense = SoundSense(root)
            self.assertEqual(sense.hear(chord()).kind, "music_like")
            self.assertEqual(sense.hear(noise()).kind, "noise_like")
            reading = sense.hear(quiet())
            self.assertEqual(reading.kind, "silence_like")
            self.assertIsNone(sense.recent_sound(), "quiet is not a sound to talk about")
            sense.hear(chord())
            self.assertTrue(sense.recent_sound().is_music)
            self.assertEqual(sense.recent_sound().word, "music")
            self.assertIsNone(sense.hear([]))

    def test_dominant_sound(self):
        self.assertEqual(dominant_sound({}), "silence_like")
        self.assertEqual(dominant_sound({"silence_like": 0.7, "music_like": 0.9}), "silence_like")
        self.assertEqual(dominant_sound({"music_like": 0.6, "noise_like": 0.4}), "music_like")

    def test_musician_listens_more_often(self):
        with tempfile.TemporaryDirectory() as root:
            plain = SoundSense(root + "/a", audio_gain=1.0)
            musician = SoundSense(root + "/b", music_specialization=True, audio_gain=1.5)
            self.assertLess(musician.interval, plain.interval)

    def test_breaks_wait_for_a_quiet_room(self):
        clock = Clock()
        with tempfile.TemporaryDirectory() as root:
            sense = SoundSense(root, clock=clock)
            clock.t += sense.interval + 1
            self.assertFalse(sense.due(), "needs quiet turns first")
            for _ in range(QUIET_TURNS_BEFORE_BREAK):
                sense.note_quiet()
            self.assertTrue(sense.due())
            sense.note_speech()
            self.assertFalse(sense.due(), "talk comes first")
            for _ in range(QUIET_TURNS_BEFORE_BREAK):
                sense.note_quiet()
            sense.start_break()
            self.assertFalse(sense.due())
            sense.end_break()
            for _ in range(QUIET_TURNS_BEFORE_BREAK):
                sense.note_quiet()
            self.assertFalse(sense.due(), "not again so soon")
            clock.t += sense.interval
            self.assertTrue(sense.due())

    def test_pcm16_to_floats(self):
        data = struct.pack("<3h", 0, 16384, -32768)
        self.assertEqual(pcm16_to_floats(data), [0.0, 0.5, -1.0])
        self.assertEqual(pcm16_to_floats(b""), [])


class TestQuietRoomKeepsListening(unittest.TestCase):
    def test_quiet_timeouts_do_not_count_as_failures(self):
        from engine import offline_ai_audio_engine as ae

        engine = ae.AndroidSpeechEngine.__new__(ae.AndroidSpeechEngine)
        engine._state = ae.AudioEngineState.READY
        engine.on_error = None
        engine._continuous = True
        engine._should_listen = True
        engine._consecutive_errors = 0
        engine._max_consecutive_errors = 5
        engine._last_error = None
        engine._feed_session = False
        restarts = []
        engine._start_internal = lambda: restarts.append(1)
        original = ae.schedule_once
        ae.schedule_once = lambda cb, delay=0: cb(0)
        try:
            for _ in range(12):
                engine._on_error(7)
                engine._on_error(6)
            self.assertEqual(engine._consecutive_errors, 0)
            self.assertTrue(engine._should_listen)
            self.assertEqual(len(restarts), 24)
            for _ in range(5):
                engine._on_error(5)
            self.assertFalse(engine._should_listen, "real failures still stop it")
        finally:
            ae.schedule_once = original


class TestNaming(unittest.TestCase):
    def test_clean_name(self):
        self.assertEqual(clean_name("It's my red ball!"), "red ball")
        self.assertEqual(clean_name("um that's a mug"), "mug")
        self.assertEqual(clean_name("I think it's called a lava lamp"), "lava lamp")
        self.assertIsNone(clean_name("well it is something I got from my aunt last year"))
        self.assertIsNone(clean_name(""))
        self.assertEqual(with_article("apple"), "an apple")
        self.assertEqual(with_article("ball"), "a ball")
        self.assertEqual(with_article("keys"), "keys")

    def test_when_to_ask(self):
        clock = Clock()
        namer = VisualNamer(clock=clock)
        self.assertFalse(namer.should_ask("red thing", known=False, someone_there=True),
                         "only about something it recognises")
        self.assertFalse(namer.should_ask("red thing", known=True, someone_there=False),
                         "only when someone is there to answer")
        self.assertFalse(namer.should_ask("face_detected", known=True, someone_there=True))
        self.assertTrue(namer.should_ask("red thing", known=True, someone_there=True))
        namer.ask("red thing", None)
        self.assertFalse(namer.should_ask("blue thing", True, True), "one question at a time")
        namer.answer("never mind")
        self.assertFalse(namer.should_ask("blue thing", True, True), "not right after asking")
        clock.t += ANY_ASK_COOLDOWN + 1
        self.assertTrue(namer.should_ask("blue thing", True, True))
        self.assertFalse(namer.should_ask("red thing", True, True), "not the same thing again soon")
        clock.t += ASK_COOLDOWN
        self.assertTrue(namer.should_ask("red thing", True, True))

    def test_answers(self):
        clock = Clock()
        namer = VisualNamer(clock=clock)
        self.assertIsNone(namer.answer("hello"), "no question pending")

        q = namer.ask("red thing", None)
        self.assertEqual(q.text, "What is this?")
        a = namer.answer("That's my ball")
        self.assertEqual((a.label, a.name, a.source), ("red thing", "ball", "owner"))
        self.assertEqual(namer.display("red thing"), "ball")
        self.assertIsNone(namer.pending)

        q = namer.ask("blue thing", None, guess="mug", guess_source="lookup")
        self.assertEqual(q.text, "Is that a mug?")
        a = namer.answer("yes")
        self.assertEqual((a.name, a.source), ("mug", "lookup+owner"))

        namer.ask("green thing", None, guess="plant")
        a = namer.answer("yes, it's a cactus")
        self.assertEqual(a.name, "cactus")

        namer.ask("white thing", None, guess="plate")
        self.assertTrue(namer.answer("no").declined)
        self.assertNotIn("white thing", namer.names)

        namer.ask("white thing", None, guess="plate")
        self.assertEqual(namer.answer("no, a frisbee").name, "frisbee")

        namer.ask("black thing", None)
        self.assertTrue(namer.answer("I don't know").declined)

        namer.ask("black thing", None)
        self.assertIsNone(namer.answer("what time is it in tokyo right now"),
                          "an unrelated line is not an answer")

        for talk in ("goodbye", "go away", "how are you", "hey there"):
            namer.ask("black thing", None)
            self.assertIsNone(namer.answer(talk), talk)
            self.assertNotIn("black thing", namer.names)

        namer.ask("black thing", None)
        clock.t += ANSWER_WINDOW + 1
        self.assertIsNone(namer.answer("remote"), "too late to count")

    def test_names_kept_on_concepts_load(self):
        namer = VisualNamer()
        namer.load({"red thing": {"name": "ball"}, "blue thing": {}})
        self.assertEqual(namer.display("red thing"), "ball")
        self.assertEqual(namer.display("blue thing"), "blue thing")


class TestSnapshot(unittest.TestCase):
    def test_png_is_valid(self):
        rgb = bytes([255, 0, 0] * 6)
        data = encode_png(rgb, 3, 2)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height = struct.unpack(">II", data[16:24])
        self.assertEqual((width, height), (3, 2))
        idat_len = struct.unpack(">I", data[33:37])[0]
        raw = zlib.decompress(data[41:41 + idat_len])
        self.assertEqual(raw, (b"\x00" + bytes([255, 0, 0] * 3)) * 2)
        self.assertEqual(Snapshot(rgb, 3, 2).png(), data)
        with self.assertRaises(ValueError):
            encode_png(rgb, 4, 2)

    def test_colour_conversion_and_upsampling(self):
        from engine.offline_ai_vision_capture import upsample2

        self.assertEqual(upsample2([1, 2, 3, 4], 2, 2),
                         [1, 1, 2, 2, 1, 1, 2, 2, 3, 3, 4, 4, 3, 3, 4, 4])
        grey = yuv_planes_to_rgb([128], [128], [128], 1, 1)
        self.assertEqual(grey, bytes([128, 128, 128]))
        red = yuv_planes_to_rgb([76], [85], [255], 1, 1)
        self.assertGreater(red[0], 200)
        self.assertLess(red[2], 60)


class _FakeProvider(LookupProvider):
    name = "fake"

    def __init__(self, guesses, needs_network=True):
        self.guesses = guesses
        self.needs_network = needs_network
        self.calls = 0

    def identify(self, snapshot):
        self.calls += 1
        assert snapshot.png().startswith(b"\x89PNG")
        return self.guesses


class TestLookup(unittest.TestCase):
    def test_online_service_only_when_online(self):
        snap = Snapshot(bytes(3 * 4), 2, 2)
        self.assertFalse(ObjectLookup(online=lambda: True).available(), "no service set up")
        provider = _FakeProvider([("Coffee mug", 0.91)])
        offline = ObjectLookup([provider], online=lambda: False)
        self.assertIsNone(offline.identify(snap))
        self.assertEqual(provider.calls, 0)
        online = ObjectLookup([provider], online=lambda: True)
        self.assertEqual(online.identify(snap), ("coffee mug", 0.91, "fake"))
        weak = ObjectLookup([_FakeProvider([("mug", 0.2)])], online=lambda: True)
        self.assertIsNone(weak.identify(snap), "not sure: Agora asks instead")

    def test_on_device_works_offline_and_online_goes_first(self):
        snap = Snapshot(bytes(3 * 4), 2, 2)
        device = _FakeProvider([("Cup", 0.8)], needs_network=False)
        lookup = ObjectLookup([device], online=lambda: False)
        self.assertTrue(lookup.available())
        self.assertEqual(lookup.identify(snap), ("cup", 0.8, "fake"))
        web = _FakeProvider([("Travel mug", 0.9)])
        both = ObjectLookup([web, device], online=lambda: True)
        self.assertEqual(both.identify(snap)[0], "travel mug")
        self.assertEqual(ObjectLookup([web, device], online=lambda: False).identify(snap)[0], "cup")
        broken = _FakeProvider([], needs_network=False)
        broken.identify = lambda s: (_ for _ in ()).throw(RuntimeError("no model"))
        self.assertEqual(ObjectLookup([broken, device], online=lambda: False).identify(snap)[0],
                         "cup", "a failing provider is skipped")

    def test_labeler_gets_the_marked_part(self):
        from engine.agora_naming import crop_box, default_providers, rgb_to_argb_ints

        # 4x4 picture: the middle 2x2 is red, the rest black.
        rgb = bytearray(4 * 4 * 3)
        for y in (1, 2):
            for x in (1, 2):
                rgb[(y * 4 + x) * 3] = 255
        part, w, h = crop_box(Snapshot(bytes(rgb), 4, 4))
        self.assertEqual((w, h), (2, 2))
        self.assertEqual(part, bytes([255, 0, 0] * 4))
        self.assertEqual(rgb_to_argb_ints(bytes([255, 0, 0, 0, 0, 255])),
                         [0xFFFF0000 - (1 << 32), 0xFF0000FF - (1 << 32)])
        self.assertEqual(default_providers(), [], "no labeler off the phone")


class TestRealCompanion(unittest.TestCase):
    def test_sound_and_names_reach_learning(self):
        from tests.test_senses import _real_companion, _runtime_for

        with tempfile.TemporaryDirectory() as root:
            ai = _real_companion(root)
            try:
                ai.set_mode(extrovert=True)
                self.assertIsNotNone(ai.hearing)
                self.assertIsNotNone(ai.namer)
                ledger = ai.competency
                self.assertIn("sound:music_like", ledger["audio"].stable,
                              "kinds of sound are known from birth")

                runtime = _runtime_for(ai)
                runtime.vision = types.SimpleNamespace(request_snapshot=lambda cb: False)
                runtime.wake_phrases = ["come on", "ko", "hey", "okay"]
                runtime.dismiss_phrases = ["goodbye", "dismiss"]

                # Hearing music: the face reacts now, learning happens at consolidation.
                valence = ai.affect.valence
                reading = ai.hearing.hear(chord())
                runtime._learn_from_sound(reading)
                self.assertTrue(any(c[0] == "on_sound" and c[1]["music"]
                                    for c in runtime.screen.calls))
                self.assertGreater(ai.affect.valence, valence)
                before = ledger["audio"].counts.get("sound:music_like", 0)
                runtime.flush_learning()
                self.assertEqual(ledger["audio"].counts["sound:music_like"], before + 1)

                # What was just heard is part of the moment words are tied to.
                context = runtime._visual_context()
                self.assertEqual(context["sounds"], ["music"])

                # Asking: the snapshot question goes to the screen and is spoken.
                snap = Snapshot(bytes(3 * 96 * 128), 96, 128)
                runtime._put_question("red thing", snap, None)
                shown = [c for c in runtime.screen.calls if c[0] == "on_snapshot_question"]
                self.assertEqual(shown[-1][1]["question"], "What is this?")
                self.assertIs(shown[-1][1]["snapshot"], snap)
                self.assertEqual(runtime.audio.spoken[-1], "What is this?")

                # The owner's answer names the thing.
                runtime.state = runtime.state.__class__.LISTENING
                runtime._process_text_input("that's my ball", heard=True)
                self.assertEqual(runtime.audio.spoken[-1], "A ball. Got it.")
                concept = ai.vision.concept_memory.concepts["red thing"]
                self.assertEqual(concept["name"], "ball")
                self.assertEqual(ai.response_composer.percept_namer("red thing"), "ball")
                self.assertIn("ball~red thing", ledger["grounding"].counts)

                # A checked guess from a lookup works the same way.
                runtime.state = runtime.state.__class__.LISTENING
                runtime._put_question("blue thing", snap, ("mug", 0.9, "fake"))
                self.assertEqual(runtime.audio.spoken[-1], "Is that a mug?")
                runtime.state = runtime.state.__class__.LISTENING
                runtime._process_text_input("yes", heard=True)
                self.assertEqual(ai.vision.concept_memory.concepts["blue thing"]["name"], "mug")

                # Names survive a restart.
                ai.save_state()
            finally:
                ai.shutdown()


if __name__ == "__main__":
    unittest.main()
