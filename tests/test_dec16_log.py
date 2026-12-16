"""
Agora AI - what Sir's Dec 16 log showed
=======================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

One combined check for Sir's interaction log of Dec 16 (build run 138, voice lab on):
after about thirty lines every reply was one word ("ice", "was", "or"), "ice cream on
my mind" was lost and "do you remember what that one thing was" had no answer, "that's
pronounced sunny" was not taken as teaching his name's sound, "can you hear me talking"
and "can you hear your own voice" got "I don't know much about hear yet", the camera
showed ERROR with no frames and nothing to say why, the microphone's own recording was
off with no reason, and Breed kept turning breath back on.

Bug roster:
  D1 one-word replies  word sounds learned from the voice ("shape:" lexemes) are never
                       said back as replies; a borrowed phrase needs two words, one of
                       them more than a function word, and is not a question
  D2 on my mind        "ice cream on my mind" is kept; "one thing on my mind" asks what
                       it is and keeps the answer; "do you remember what that one thing
                       was", "what that was" and "what was on my mind" hand it back
  D3 pronunciation     "that's pronounced sunny" teaches the owner's name's sound, and
                       the spoken text uses it while the written name stays
  D4 hearing           "can you hear me talking" and "can you hear your own voice" get
                       true answers; a verb ("hear") is never made a topic
  D5 the camera        a lost camera says why (Android's error named) and how far it
                       got, is opened again a few times further apart, and stops trying
                       once it is stopped; the log carries those lines
  D6 the microphone    when its own recording switches off, the log says why
  D7 breeding          a gene that is off (breath 0) stays off in every bred variant
  D8 the log replayed  Sir's 46 lines, with word sounds learned, never get a one-word
                       reply, and the ice cream questions are answered
"""

import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("KIVY_NO_ARGS", "1")

SIR_LINES = [
    "hi I'm",
    "hey what's up",
    'would you like to take some classes',
    "well that's exactly the classes are for",
    "so then how's about",
    'this one',
    'all right did you take that class',
    'try this one',
    'hey just trying to figure out what classes',
    "that's pronounced sunny",
    "yeah it'll be sunny",
    "what you say you say you're listening",
    'I hear me talking',
    'no can you hear me talking',
    'oh why the breath things even after this is stupid',
    "yeah of course told you I would expect you to know that'd be odd",
    "I'm just over here mixing and match skin voices test and s***",
    'anything on my mind',
    'I was asking a question more or less',
    "aren't you curious at all with the question was",
    'months',
    'ice cream',
    'ice cream on my mind',
    "what's on your mind",
    "yeah I'm testing your voice changing it and seeing which one I like",
    'still not sure how I feel about it',
    'why can you hear it',
    'like can you hear your own voice',
    'oh here is what when you listen to whatever process is input',
    'not particularly',
    'I got one thing on my mind',
    'what things were you thinking about',
    'having one thing on my mind do you remember what that one thing was',
    'it was ice cream',
    'telling you',
    'what things',
    'yeah do you remember what that was',
    "what's that one thing was",
    'why what is or',
    'why are you saying one word',
    "I'm confused",
    'the',
    'was or it then to all',
    "are these words you don't know",
    'what one',
    "what do you think we're doing",
]
WORD_SOUNDS = "ice hear up was or it then to all my this".split()


def _companion(root):
    from tests.test_map_in_app import _companion as make
    return make(root)


def _say(ai, text):
    return ai.compose_reply(ai.process_input(text))


def _learn_word_sounds(ai):
    """What the phone had learned: each word sound heard often, under one intent."""
    from engine.offline_ai_expression import PhoneticLexemeTemplate
    lexemes = ai.response_composer.audio.phonetic_lexemes
    for i, word in enumerate(WORD_SOUNDS):
        lex = lexemes[f"shape:T{i}"] = PhoneticLexemeTemplate(f"shape:T{i}")
        lex.associated_text_forms.append(word)
        lex.intent_histogram["INFORM"] += 4
        lex.intent_histogram["INFORM_QUESTION_HYBRID"] += 4


class Dec16LogTest(unittest.TestCase):
    def test_roster(self):
        failed = []

        def check(name, ok, detail=""):
            if not ok:
                failed.append(f"{name}: {detail}")

        from engine.offline_ai_response_composer import usable_phrase

        # D1 one-word replies
        for bad in ("was", "or", "the", "it was", "do you remember", "ice"):
            check("D1 one-word replies", not usable_phrase(bad), f"{bad!r} allowed")
        for good in ("oh nice", "that's cool", "sounds good to me"):
            check("D1 one-word replies", usable_phrase(good), f"{good!r} refused")

        with tempfile.TemporaryDirectory() as root:
            ai, _ = _companion(root)
            _learn_word_sounds(ai)
            phrases = ai.response_composer.user_phrases("INFORM")
            check("D1 one-word replies", not set(phrases) & set(WORD_SOUNDS), f"{phrases}")

            # D2 on my mind
            r = _say(ai, "ice cream on my mind")
            check("D2 on my mind", "ice cream" in r.lower(), f"told: {r!r}")
            r = _say(ai, "having one thing on my mind do you remember what that one thing was")
            check("D2 on my mind", "ice cream" in r.lower(), f"asked: {r!r}")
            r = _say(ai, "yeah do you remember what that was")
            check("D2 on my mind", "ice cream" in r.lower(), f"what that was: {r!r}")
            r = _say(ai, "I got one thing on my mind")
            check("D2 on my mind", "?" in r, f"one thing: {r!r}")
            r = _say(ai, "pizza")
            check("D2 on my mind", "pizza" in r.lower(), f"answer kept: {r!r}")
            r = _say(ai, "what was on my mind")
            check("D2 on my mind", "pizza" in r.lower(), f"newest: {r!r}")

            # D4 hearing
            r = _say(ai, "no can you hear me talking")
            check("D4 hearing", r.startswith("Yes") and "microphone" in r, f"{r!r}")
            r = _say(ai, "like can you hear your own voice")
            check("D4 hearing", r.startswith("No") and "own voice" in r, f"{r!r}")
            topics = ai.response_composer.topics_in("why can you hear it")
            check("D4 hearing", "hear" not in topics, f"topics {topics}")

        # D3 pronunciation
        from engine.agora_voice import apply_pronunciations, find_pronunciation_lesson
        lesson = find_pronunciation_lesson("that's pronounced sunny", "Sunni", "Poedex")
        check("D3 pronunciation", lesson == ("user_name", "sunny", True), f"{lesson}")
        said = apply_pronunciations("Got it, Sunni.", {"Sunni": "sunny"})
        check("D3 pronunciation", said == "Got it, sunny.", f"{said!r}")
        check("D3 pronunciation",
              find_pronunciation_lesson("that's what I said", "Sunni", "Poedex") is None, "")

        # D5 the camera
        from engine import offline_ai_vision_capture as V
        cam = V.AndroidCameraCapture("front")
        check("D5 the camera", cam.last_problem, "no reason when the camera is unavailable")
        posted = []
        real = V.schedule_once
        V.schedule_once = lambda fn, delay=0: posted.append((fn, delay))
        opened = []
        cam.start_preview = lambda surface=None: opened.append(1) or False
        try:
            cam.wanted = True
            cam._on_camera_error(None, 1)
            check("D5 the camera", "in use by another app" in cam.last_problem, cam.last_problem)
            check("D5 the camera", [d for _, d in posted] == [2.0], f"{posted}")
            for fn, _ in list(posted):
                fn(0)
            cam._on_camera_disconnected(None)
            cam._lost("setting up the picture stream failed: test")
            cam._lost("again")
            check("D5 the camera", [d for _, d in posted] == [2.0, 5.0, 15.0] and opened == [1],
                  f"{[d for _, d in posted]} opened {opened}")
            status = cam.get_status()
            check("D5 the camera", status.get("problem") == "again" and "reached" in status,
                  f"{status}")
            cam.wanted, posted[:] = False, []
            cam.reopen_tries = 0
            cam._on_camera_error(None, 4)
            check("D5 the camera", not posted, "reopened a stopped camera")
        finally:
            V.schedule_once = real
        from engine.offline_ai_runtime import OfflineAIRuntime

        class FakeVision:
            def get_summary(self):
                return {"camera": {"state": "ERROR", "frame_count": 0,
                                   "reached": "opened", "problem": "camera error 1: x"}}

            def is_active(self):
                return False

        # D6 the microphone
        from engine.offline_ai_audio_engine import SpeechAudioFeed
        feed = SpeechAudioFeed()
        feed.fail("the recognizer would not take handed audio")

        class FakeRecognizer:
            pass

        class FakeAudio:
            recognizer = FakeRecognizer()
        FakeAudio.recognizer.feed = feed
        fake = OfflineAIRuntime.__new__(OfflineAIRuntime)
        fake.vision = FakeVision()
        fake.audio = FakeAudio()
        fake.scene = None
        lines = OfflineAIRuntime.senses_status(fake)
        check("D5 the camera", any("got as far as: opened" in l and "camera error 1" in l
                                   for l in lines), f"{lines}")
        check("D6 the microphone", any("switched off because the recognizer would not" in l
                                       for l in lines), f"{lines}")

        # D7 breeding
        from engine.agora_voice_lab import VoiceLab
        lab = VoiceLab()
        lab.genes.update({"breath": 0.0, "resonance": 0.0, "warmth": 0.7})
        kids = lab.breed(8, rng=random.Random(5))
        check("D7 breeding", all(k["breath"] == 0.0 and k["resonance"] == 0.0 for k in kids),
              f"{[(k['breath'], k['resonance']) for k in kids]}")
        check("D7 breeding", len({k["warmth"] for k in kids}) > 1, "warmth did not vary")

        # D8 the log replayed
        with tempfile.TemporaryDirectory() as root:
            ai, _ = _companion(root)
            _learn_word_sounds(ai)
            replies = []
            for line in SIR_LINES:
                replies.append(_say(ai, line))
            single = [(SIR_LINES[i], r) for i, r in enumerate(replies)
                      if len(r.split()) == 1 and r.strip(".!?").lower() in WORD_SOUNDS]
            check("D8 the log replayed", not single, f"one-word replies {single}")
            for i in (32, 36, 37):
                check("D8 the log replayed", "ice cream" in replies[i].lower(),
                      f"{SIR_LINES[i]!r} -> {replies[i]!r}")

        if failed:
            self.fail("Bug roster:\n  " + "\n  ".join(failed))


if __name__ == "__main__":
    unittest.main()
