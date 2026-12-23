#!/usr/bin/env python3
"""
Agora AI - conversation flow on Sir's phone lines (Dec 11)
==========================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's phone test showed canned lines on a loop: "How are you today" got a
greeting, "Care to share" got "Thanks for letting me know!", "Really?
That's so interesting! Tell me more!" came three times, and "Why" got
"Let me think..." with nothing after it.

One combined test replays his lines on a real companion. Its bug roster
names each check, so a failure says exactly which stage broke:
  R1 cues       - questions, questions aimed at it and corrections are spotted
  R2 wellbeing  - "how are you" is answered as a question about it
  R3 topic      - "anything you want to talk about" gets an offer, not thanks
  R4 thinking   - "what are you thinking about" answers from what it heard
  R5 repair     - "no I said what things" is answered as the question again
  R6 knows      - "what things you know" answers with what it really knows
  R7 share      - "care to share" follows its last answer about itself
  R8 why        - a bare "why" gets a reason
  R9 no loop    - no line repeats within five replies
  R10 honest    - no reply promises a thought that never comes
"""

import logging
import random
import tempfile
import unittest

from engine.agora_dialogue import is_question, reflect, repair, self_question

# Sir's lines from the screenshots, in order, with the check each one feeds.
PHONE_LINES = [
    ("thank you", None),
    ("How are you today", "R2"),
    ("Yeah is there anything you want to talk about", "R3"),
    ("I'm walking back to my sisters", None),
    ("I just went to go pick up a pack of cigarettes", None),
    ("Why", "R8"),
    ("How long do you need to think about it", None),
    ("what are you thinking about", "R4"),
    ("No I said what things", "R5"),
    ("I was asking what things you were thinking about", "R5"),
    ("I'm just curious about what things you know", "R6"),
    ("Care to share", "R7"),
    ("it's the opposite of bad", None),
    ("well we'll get there you'll figure it out as we go", None),
]

# Lines from the phone that must never come back the way they did.
CANNED = ("Thanks for letting me know! I'm taking note of that.",
          "Hey there! Ready to hang out?")
EMPTY_PROMISES = ("let me think", "here's what i think", "processing that",
                  "from every angle")


def _roster_cues(failures):
    expect = {
        "How are you today": "wellbeing",
        "Yeah is there anything you want to talk about": "topic_offer",
        "what are you thinking about": "thinking",
        "No I said what things": "thinking",
        "I was asking what things you were thinking about": "thinking",
        "I'm just curious about what things you know": "knows",
        "Care to share": "share",
        "Why": "why",
        "How long do you need to think about it": "how_long",
    }
    for line, kind in expect.items():
        got = self_question(line)
        if got != kind:
            failures.append(f"R1 cues: {line!r} read as {got!r}, expected {kind!r}")
    for line in ("Yeah is there anything you want to talk about", "Care to share",
                 "do you like music", "what does kind mean"):
        if not is_question(line):
            failures.append(f"R1 cues: {line!r} not spotted as a question")
    for line in ("I'm walking back to my sisters", "it's the opposite of bad"):
        if is_question(line):
            failures.append(f"R1 cues: {line!r} taken for a question")
    if repair("No I said what things") != "what things":
        failures.append("R1 cues: the correction 'no I said what things' was missed")
    if reflect("I'm walking back to my sisters") != "you're walking back to your sisters":
        failures.append("R1 cues: first-person statement not handed back")
    if reflect("I was asking what things you were thinking about") is not None:
        failures.append("R1 cues: a statement about 'you' was handed back wrongly")


def _replay(seed):
    from tests.test_senses import _real_companion
    turns = []
    with tempfile.TemporaryDirectory() as root:
        ai = _real_companion(root)
        ai.set_mode(extrovert=True)
        ai.response_composer.rng = random.Random(seed)
        for line, check in PHONE_LINES:
            analysis = ai.process_input(line)
            intent = analysis.get("language", {}).get("intent", "INFORM")
            text = ai._get_contextual_response(intent, line)
            last = getattr(ai.response_composer, "_last", None) or {}
            turns.append((line, check, text or "", last.get("move"),
                          (last.get("slots") or {}).get("kind")))
        ai.shutdown()
    return turns


class TestConversationFlow(unittest.TestCase):
    def test_phone_lines_bug_roster(self):
        logging.disable(logging.CRITICAL)
        failures = []
        try:
            _roster_cues(failures)
            for seed in (1, 7, 42):
                turns = _replay(seed)
                said = []
                for line, check, text, move, kind in turns:
                    where = f"[seed {seed}] {line!r} -> {text!r}"
                    low = text.lower()
                    if check == "R2" and (move != "self_answer" or kind != "wellbeing"):
                        failures.append(f"R2 wellbeing: {where}")
                    if check == "R3" and (move != "self_answer" or text in CANNED):
                        failures.append(f"R3 topic: {where}")
                    if check == "R4" and not ("cigarettes" in low or "sisters" in low):
                        failures.append(f"R4 thinking: {where}")
                    if check == "R5" and kind != "thinking":
                        failures.append(f"R5 repair: {where}")
                    if check == "R6" and not any(ch.isdigit() for ch in text):
                        failures.append(f"R6 knows: {where}")
                    if check == "R7" and (move != "self_answer" or kind != "knows"):
                        failures.append(f"R7 share: {where}")
                    if check == "R8" and (move != "self_answer" or not text):
                        failures.append(f"R8 why: {where}")
                    if text in said[-5:]:
                        failures.append(f"R9 no loop: {where} repeats a recent reply")
                    if any(p in low for p in EMPTY_PROMISES) or text.endswith("..."):
                        failures.append(f"R10 honest: {where}")
                    said.append(text)
            # The directed baseline itself promises nothing it can't give.
            from engine.offline_ai_core import OfflineAI
            lines = OfflineAI._directed_lines(type("Stub", (), {"user_name": "Sunni"})())
            for line in lines["QUESTION"] + lines["INFORM"]:
                if line.endswith("...") or any(p in line.lower() for p in EMPTY_PROMISES):
                    failures.append(f"R10 honest: directed line {line!r}")
        finally:
            logging.disable(logging.NOTSET)
        self.assertFalse(failures, "Bug roster:\n" + "\n".join(failures))


if __name__ == "__main__":
    unittest.main()
