#!/usr/bin/env python3
"""
Agora AI - senses connected to learning and behaviour
=====================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked whether vision and audio competency are still connected,
whether personality and specialisations feed behaviour, and whether what
Agora hears and sees reaches the right learning channels. The audit found
the camera sent frames with no real data (and never reached the runtime),
heard speech only reached word learning, and the on-screen face ignored
personality. Covered here:
- camera samples become real brightness, movement and colour; a new thing
  held up stands out from the room and is remembered for a few seconds
- the recognizer's loudness becomes volume, pace and emphasis (no pitch)
- heard words get a phonetic shape, the same line always the same shape
- birth traits and learned parameters set the face's behaviour levels
- frames from the camera reach the runtime as sightings (a face that stays
  in view is one sighting), which are counted at consolidation, store real
  percept features and grow the vision genome once a thing is stable
- in a real companion, a word said while a red thing is held up is
  grounded to it, a heard line reaches phonetic memory, and loud speech
  raises arousal; typed lines do not touch phonetic memory
"""

import tempfile
import types
import unittest
from pathlib import Path

from engine.agora_senses import (
    SceneMemory, UtteranceMeter, color_name, companion_personality, phonetic_shape,
    read_frame, utterance_signature, word_shapes, yuv_to_rgb)
from engine.offline_ai_vision_capture import (
    VisionCapture, VisionFrame, gray_argb, sample_plane)
from engine.offline_ai_runtime import AIRuntimeState, OfflineAIRuntime


W, H = 16, 12
CW, CH = 8, 6


def _frame_grids(y=128, u=128, v=128, center=None):
    """A flat frame; center=(y, u, v) paints the middle half another colour."""
    luma = [y] * (W * H)
    us, vs = [u] * (CW * CH), [v] * (CW * CH)
    if center:
        cy, cu, cv = center
        for row in range(H // 4, 3 * H // 4):
            for col in range(W // 4, 3 * W // 4):
                luma[row * W + col] = cy
        for row in range(CH // 4, 3 * CH // 4 + 1):
            for col in range(CW // 4, 3 * CW // 4 + 1):
                us[row * CW + col] = cu
                vs[row * CW + col] = cv
    return luma, us, vs


RED = (82, 90, 240)      # YUV of a strong red
GRAY = (128, 128, 128)


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class TestSight(unittest.TestCase):
    def test_colour_words(self):
        self.assertEqual(color_name(*yuv_to_rgb(*RED)), "red")
        self.assertEqual(color_name(0, 0, 0), "black")
        self.assertEqual(color_name(250, 250, 250), "white")
        self.assertEqual(color_name(40, 90, 220), "blue")
        self.assertEqual(color_name(40, 180, 60), "green")

    def test_frame_reading_is_real(self):
        dark = read_frame([20] * (W * H), W, H)
        bright = read_frame([230] * (W * H), W, H)
        self.assertLess(dark.brightness, 0.1)
        self.assertGreater(bright.brightness, 0.85)
        self.assertEqual(len(bright.features), 8 * 6 + 3)
        still = read_frame([120] * (W * H), W, H, previous=[121] * (W * H))
        self.assertEqual(still.motion, 0.0)
        self.assertFalse(still.sudden_motion)

    def test_movement_and_sensitivity(self):
        before = [60] * (W * H)
        after = [60] * (W * H // 2) + [200] * (W * H // 2)
        moving = read_frame(after, W, H, previous=before, motion_sensitivity=0.5)
        self.assertGreater(moving.motion, 0.9)
        self.assertTrue(moving.sudden_motion)
        small = [60] * (W * H - 30) + [140] * 30
        dull = read_frame(small, W, H, previous=before, motion_sensitivity=0.0)
        keen = read_frame(small, W, H, previous=before, motion_sensitivity=1.0)
        self.assertFalse(dull.sudden_motion)
        self.assertTrue(keen.sudden_motion)

    def test_centre_colour(self):
        luma, u, v = _frame_grids(*GRAY, center=RED)
        reading = read_frame(luma, W, H, u, v, CW, CH)
        self.assertEqual(reading.color, "red")

    def test_new_thing_stands_out_then_fades_from_memory(self):
        clock = _Clock()
        scene = SceneMemory(clock=clock)
        luma, u, v = _frame_grids(*GRAY)
        for _ in range(5):
            self.assertEqual(scene.observe(read_frame(luma, W, H, u, v, CW, CH)), [])
        luma, u, v = _frame_grids(*GRAY, center=RED)
        noticed = scene.observe(read_frame(luma, W, H, u, v, CW, CH))
        self.assertEqual(noticed, ["red thing"])
        self.assertEqual(scene.recent_percepts(focus=0.5), ["red thing"])
        clock.now += 4.5
        self.assertEqual(scene.recent_percepts(focus=1.0), ["red thing"])
        self.assertEqual(scene.recent_percepts(focus=0.0), [])

    def test_room_light_is_not_a_thing(self):
        scene = SceneMemory()
        luma, u, v = _frame_grids(*GRAY)
        scene.observe(read_frame(luma, W, H, u, v, CW, CH))
        luma, u, v = _frame_grids(250, 128, 128)
        self.assertEqual(scene.observe(read_frame(luma, W, H, u, v, CW, CH)), [])


class TestCameraSampling(unittest.TestCase):
    def test_samples_respect_stride_and_are_unsigned(self):
        width, height, stride = 4, 2, 6
        data = [0] * (stride * height)
        for y in range(height):
            for x in range(width):
                value = y * 100 + x * 10
                data[y * stride + x] = value - 256 if value > 127 else value
        grid = sample_plane(lambda i: data[i], stride, 1, width, height, 4, 2)
        self.assertEqual(grid, [0, 10, 20, 30, 100, 110, 120, 130])

    def test_rotation_turns_the_grid_upright(self):
        width, height = 4, 2
        data = [y * 4 + x for y in range(height) for x in range(width)]
        upright = sample_plane(lambda i: data[i], width, 1, width, height, 2, 4, rotate=90)
        # Rotated clockwise: the first row is the original first column, bottom to top.
        self.assertEqual(upright[:2], [4, 0])
        back = sample_plane(lambda i: data[i], width, 1, width, height, 2, 4, rotate=270)
        # Counter-clockwise: the first row is the original last column, top to bottom.
        self.assertEqual(back[:2], [3, 7])
        self.assertEqual(back[-2:], [0, 4])

    def test_grey_pixels_fit_java_ints(self):
        pixels = gray_argb([0, 255])
        self.assertTrue(all(-2 ** 31 <= p < 2 ** 31 for p in pixels))
        self.assertEqual(pixels[1] & 0xFFFFFFFF, 0xFFFFFFFF)

    def test_frames_reach_the_runtime(self):
        capture = VisionCapture("front")
        got = []
        capture.on_frame = got.append
        luma, u, v = _frame_grids(*GRAY)
        frame = VisionFrame(timestamp=1.0, width=640, height=480, faces=[],
                            motion_detected=False, dominant_color=(0.5, 0.5, 0.5),
                            brightness=0.5, luma=luma, grid_width=W, grid_height=H,
                            face_count=1)
        capture.camera.on_frame(frame)
        self.assertEqual(got, [frame])
        self.assertTrue(capture.processor._person_present)


class TestHearing(unittest.TestCase):
    def test_loudness_and_pace(self):
        clock = _Clock()
        meter = UtteranceMeter(clock=clock)
        meter.begin()
        for level in (1, 6, 8, 9, 7, 2):
            meter.level(level)
        clock.now += 2.0
        meter.end()
        prosody = meter.finish("I really love my garden today")
        self.assertGreater(prosody["volume"], 0.6)
        self.assertAlmostEqual(prosody["tempo"], (3.0 - 1.0) / 3.5, places=2)
        self.assertFalse(prosody["pitch_measured"])
        self.assertNotIn("pitch", prosody)
        self.assertIsNone(meter.finish("again"))

    def test_levels_outside_speech_are_ignored(self):
        meter = UtteranceMeter()
        meter.level(9)
        self.assertIsNone(meter.finish("hello"))


class TestPhonetics(unittest.TestCase):
    def test_word_shapes(self):
        self.assertEqual(phonetic_shape("sunny"), "FR-VH-NA-VH")
        self.assertEqual(phonetic_shape("phone"), "FR-VL-NA")
        self.assertEqual(phonetic_shape("yes"), "AP-VH-FR")
        self.assertEqual(word_shapes("Ball!")["ball"], "ST-VL-AP")

    def test_same_line_same_signature(self):
        a = utterance_signature("Good morning buddy")
        self.assertTrue(a.startswith("heard:"))
        self.assertEqual(a, utterance_signature("good MORNING, buddy"))
        self.assertNotEqual(a, utterance_signature("good night buddy"))
        self.assertIsNone(utterance_signature("123"))


class TestPersonality(unittest.TestCase):
    def test_birth_traits_shape_behaviour(self):
        lively = {"normalized_traits": {"energy": 1.0, "expressiveness": 1.0,
                                        "sociability": 0.8, "deliberateness": -0.6}}
        calm = {"normalized_traits": {"energy": -0.8, "expressiveness": -0.6,
                                      "deliberateness": 1.0}}
        a, b = companion_personality(lively), companion_personality(calm)
        for key in ("expressiveness", "playfulness", "restlessness"):
            self.assertGreater(a[key], b[key])
        for value in list(a.values()) + list(b.values()):
            self.assertTrue(0.0 <= value <= 1.0)

    def test_learning_moves_it(self):
        params = {"expression_style": {"curiosity": 0.95, "creativity": 0.6},
                  "voice_gnome": {"warmth": 0.5, "confidence": 0.5}}
        self.assertGreater(companion_personality(None, params)["curiosity"],
                           companion_personality(None, None)["curiosity"])


class _FakeAudio:
    def __init__(self):
        self.spoken = []
        self.on_speech_result = None
        self.on_speaking_complete = None
        self.can_speak = self.can_listen = True
        self.last_prosody = None

    def speak(self, text, params=None, phoneme_cb=None, on_complete=None):
        self.spoken.append(text)

    def stop_listening(self, discard=False):
        pass

    def start_listening(self, continuous=True):
        return True


class _Screen:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith("on_"):
            return lambda *args: self.calls.append((name,) + args)
        raise AttributeError(name)


def _runtime_for(ai):
    runtime = OfflineAIRuntime.__new__(OfflineAIRuntime)
    runtime.ai = ai
    runtime.ai_name = getattr(ai, "ai_name", "Poedex")
    runtime.audio = _FakeAudio()
    runtime.screen = _Screen()
    runtime.ui = types.SimpleNamespace(screen=runtime.screen, set_speaking=lambda text: None)
    runtime.state = AIRuntimeState.LISTENING
    runtime.listening_enabled = True
    runtime.speech_in_progress = False
    runtime.name_store = None
    runtime.birth_voice = None
    runtime._session_pronunciations = {}
    runtime._pending_voice = None
    runtime._transition_to = lambda state: setattr(runtime, "state", state)
    runtime.scene = SceneMemory()
    runtime._last_luma = None
    runtime._last_sighting = {}
    runtime._input_params = None
    runtime._evolution_queue = {k: [] for k in ("lexicon", "audio", "vision", "language", "habit")}
    runtime._last_visual_signal = None
    return runtime


def _show(runtime, center=None, face_count=1, t=1.0):
    luma, u, v = _frame_grids(*GRAY, center=center)
    runtime._on_vision_frame(VisionFrame(
        timestamp=t, width=640, height=480, faces=[], motion_detected=False,
        dominant_color=(0.5, 0.5, 0.5), brightness=0.5, luma=luma,
        grid_width=W, grid_height=H, chroma_u=u, chroma_v=v,
        chroma_width=CW, chroma_height=CH, face_count=face_count))


class TestRuntimeWithFakeAI(unittest.TestCase):
    def test_frames_become_sightings_learned_like_words(self):
        genome = {"focus": 0.5, "motion_sensitivity": 0.5,
                  "recognition_threshold": 0.5, "detail_orientation": 0.5}
        recorded = []
        vision = types.SimpleNamespace(
            genome=genome, percept_templates={},
            concept_memory=types.SimpleNamespace(
                raw_percepts={},
                record_percept=lambda vec, label: recorded.append((label, len(vec)))))
        promoted = []
        vision.cluster_and_promote = promoted.append
        ai = types.SimpleNamespace(vision=vision, affect=types.SimpleNamespace(valence=0, arousal=0))
        runtime = _runtime_for(ai)
        for i in range(4):
            _show(runtime, t=float(i))
        _show(runtime, center=RED, t=5.0)

        # Five frames with a face in view are one sighting of it.
        queued = [u["label"] for u in runtime._evolution_queue["vision"]]
        self.assertEqual(queued.count("face_detected"), 1)
        self.assertEqual(queued.count("red thing"), 1)
        seen = [c for c in runtime.screen.calls if c[0] == "on_seen"]
        self.assertEqual(seen[-1][1]["noticed"], ["red thing"])
        self.assertEqual(seen[-1][1]["faces"], 1)
        self.assertEqual(runtime._visual_context()["objects"], ["red thing"])
        self.assertEqual(recorded, [], "nothing is learned before consolidation")

        runtime.flush_learning()
        self.assertIn(("red thing", 51), recorded)
        self.assertIn(("face_detected", 51), recorded)
        template = vision.percept_templates["red thing"]
        self.assertEqual(template.usage_count, 1)
        self.assertAlmostEqual(template.confidence, 1 / 5)
        self.assertEqual(genome["focus"], 0.5, "one sighting is not yet known")

        # Seen again on four more occasions: five sightings make it stable.
        for n in range(4):
            t = 20.0 + n * 10
            _show(runtime, t=t)
            _show(runtime, center=RED, t=t + 1)
            runtime.flush_learning()
        self.assertEqual(template.usage_count, 5)
        self.assertEqual(template.confidence, 1.0)
        self.assertIn("red thing", promoted)
        self.assertGreater(genome["focus"], 0.5)
        self.assertGreater(genome["detail_orientation"], 0.5)


def _real_companion(root):
    from engine.agora_birth import BirthStore, select_birth
    from engine.offline_ai_core import OfflineAI
    from engine.offline_ai_expression import OnboardingProfile
    from tests.test_unified_birth import sample_pronunciation

    profile = OnboardingProfile(user_name="Sunni", ai_name="Poedex",
                                favorite_color="blue", mode="extrovert")
    acoustic = sample_pronunciation()
    decision = select_birth("Poedex", "extrovert", color="blue", dob="July 31",
                            ai_pronunciation=acoustic["ai_pronunciation"],
                            user_enrollment_complete=True)
    profile.birth_record = BirthStore(Path(root) / "senses-01").commit(decision)
    return OfflineAI(account_id="senses-01", serial_code="AGORA-SENSES-01",
                     storage_dir=root, onboarding_profile=profile)


class TestRealCompanionChannels(unittest.TestCase):
    def test_seen_heard_and_typed_reach_the_right_channels(self):
        with tempfile.TemporaryDirectory() as root:
            ai = _real_companion(root)
            try:
                ai.set_mode(extrovert=True)
                runtime = _runtime_for(ai)

                # Seen: the room, then a red thing held up.
                for i in range(4):
                    _show(runtime, t=float(i))
                _show(runtime, center=RED, t=5.0)

                # Heard: said loudly while the red thing is in view.
                ai.affect.arousal = 0.2
                runtime.audio.last_prosody = {"volume": 0.95, "tempo": 0.9,
                                              "emphasis": True, "pitch_measured": False}
                runtime._process_user_input("my ball is bouncing everywhere", heard=True)
                self.assertGreater(ai.affect.arousal, 0.2)
                self.assertTrue(runtime.audio.spoken, "a reply was spoken")
                calls = [c[0] for c in runtime.screen.calls]
                self.assertIn("on_heard", calls)
                self.assertIn("on_intent", calls)

                concepts = ai.language.order.evolution_engine.concepts.values()
                grounded = {(c.lexeme, c.percept) for c in concepts}
                self.assertTrue(any(p == "red thing" for _, p in grounded), grounded)
                self.assertTrue(ai.vision.concept_memory.grounding)

                # Typed: no phonetic learning from typing.
                runtime.state = AIRuntimeState.LISTENING
                runtime._process_user_input("typing about the garden", heard=False)
                queued = runtime._evolution_queue["audio"]
                self.assertEqual(len(queued), 1)
                self.assertEqual(queued[0]["text"], "my ball is bouncing everywhere")

                runtime.flush_learning()
                lexemes = ai.audio.phonetic_lexemes
                heard = [k for k in lexemes if k.startswith("heard:")]
                self.assertEqual(len(heard), 1)
                self.assertIn("my ball is bouncing everywhere",
                              lexemes[heard[0]].associated_text_forms)
                self.assertIn("ST-VL-AP", ai.audio.phonetic_memory.word_bindings["ball"])
                self.assertNotIn("garden", ai.audio.phonetic_memory.word_bindings)
            finally:
                ai.shutdown()


if __name__ == "__main__":
    unittest.main()
