#!/usr/bin/env python3
"""
Agora AI - end-to-end Meet flow check
=====================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Runs the real app headless (under xvfb) through the path a new owner
takes: six name recordings, the Meet button, activation of the born AI,
and four typed messages, one long enough to wrap. Exits non-zero if anything raises, activation
fails, no reply reaches the chat, the face is off its stage, or a chat
bubble spills or clips its text. Mock audio stands in for the phone's
microphone and speech engines, and hard links are refused as on Android.

Then it closes the app and opens it again on the same saved data, as an
owner does the next day (Dec 12: reopening after a session crashed on the
phone). The reopen roster:
  R1 reopen activates   the saved companion comes back without an error
  R2 reopen replies     it answers in the chat after the reopen
  R3 pause releases     going to the background lets go of camera and mic
  R4 resume retakes     coming back takes the camera and mic again
  R5 log export         the exported log holds both sessions' conversation

Usage: KIVY_NO_ARGS=1 xvfb-run -a python tests/meet_flow_check.py
"""

import math
import os
import random
import struct
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("KIVY_NO_ARGS", "1")
# The reopen phase runs in a second process on the same saved data.
os.environ["HOME"] = os.environ.get("AGORA_MEET_HOME") or tempfile.mkdtemp(prefix="agora-meet-")

from kivy.base import ExceptionHandler, ExceptionManager  # noqa: E402
from kivy.clock import Clock  # noqa: E402

import engine.agora_birth  # noqa: E402
from app.main import KOCompanionApp  # noqa: E402


def _android_refuses_hard_links(*args, **kwargs):
    raise PermissionError(13, "Permission denied")


# Behave like the phone: Android's app sandbox refuses hard links.
engine.agora_birth.os.link = _android_refuses_hard_links

MESSAGES = ["how are you doing today, I wanted to tell you a long story "
            "about my dog Deeni and the park we went to this morning",
            "hi, my dog Deeni loves the park",
            "the park was sunny today",
            "thanks for listening"]
UI_TEXT = ("Send", "Tap to Speak", "Export interaction log",
           "Delete local voice-learning data")
problems = []


def voiced_pcm(seed, seconds=1.8, rate=16000):
    """A short voiced tone with an envelope, shaped like a spoken name."""
    rnd = random.Random(seed)
    f0 = 120 + 40 * rnd.random()
    out = bytearray()
    for i in range(int(seconds * rate)):
        t = i / rate
        env = 0.0 if t < .25 or t > 1.5 else math.sin(math.pi * (t - .25) / 1.25)
        f = f0 * (1 + .1 * math.sin(2 * math.pi * 3 * t))
        v = env * (.5 * math.sin(2 * math.pi * f * t) + .25 * math.sin(4 * math.pi * f * t))
        v += .01 * rnd.uniform(-1, 1)
        out += struct.pack("<h", max(-32767, min(32767, int(v * 20000))))
    return bytes(out)


class RecordEverything(ExceptionHandler):
    def handle_exception(self, exception):
        problems.append("".join(traceback.format_exception(exception)))
        return ExceptionManager.PASS


class MeetFlow(KOCompanionApp):
    def on_start(self):
        super().on_start()
        ExceptionManager.add_handler(RecordEverything())
        Clock.schedule_once(self.enroll_and_meet, 1.0)

    def _show_error_popup(self, message, title="Error"):
        problems.append(f"popup [{title}]: {message}")

    def enroll_and_meet(self, dt):
        try:
            self.begin_name_enrollment(user_name="Sunni", ai_name="Poedex",
                                       favorite_color="blue", mode="introvert",
                                       birthday="03/28/1990")
            session = self.get_pending_enrollment()
            for i in range(6):
                session.add_pcm(session.next_target(), voiced_pcm(i))
            self.screen_manager.current = "onboarding"
            self.screen_manager.get_screen("onboarding")._complete_onboarding()
        except Exception:
            problems.append(traceback.format_exc())
        Clock.schedule_once(self.chat, 3.0)

    def chat(self, dt):
        if not getattr(self, "_ai_activated", False):
            problems.append("AI was not activated after Meet")
        companion = self.screen_manager.get_screen("companion")
        for message in MESSAGES:
            companion.text_input.text = message
            companion._send_message()
        Clock.schedule_once(self.finish, 6.0)

    def finish(self, dt):
        companion = self.screen_manager.get_screen("companion")
        texts = [w.text for w in companion.walk()
                 if isinstance(getattr(w, "text", None), str) and w.text]
        last_sent = texts.index(MESSAGES[-1]) if MESSAGES[-1] in texts else -1
        replies = [t for t in texts[last_sent + 1:] if t not in UI_TEXT]
        print("Chat after Meet:", texts)
        if last_sent < 0 or not replies:
            problems.append("No AI reply reached the chat")
        self.check_face_and_bubbles(companion)
        self.stop()

    def check_face_and_bubbles(self, companion):
        stage = companion.face_container
        face = getattr(companion, "face", None)
        if face is None or face.parent is not stage:
            problems.append("Agora's expressive face is not on the chat screen's stage")
        elif not stage.collide_point(*face.center):
            problems.append(f"The face sits outside its stage: {face.pos} vs {stage.pos}")
        elif not face._events:
            problems.append("The face is on screen but its animation loops are not running")
        for bubble in companion._bubbles:
            row = bubble.parent
            if bubble.width > row.width + 1 or bubble.right > row.right + 1:
                problems.append(f"A chat bubble spills past the chat: {bubble.text[:30]!r}")
            if bubble.texture_size[1] > bubble.height + 1:
                problems.append(f"A chat bubble clips its text: {bubble.text[:30]!r}")


REOPEN_MESSAGES = ["hi again", "do you remember Deeni"]


class ReopenFlow(KOCompanionApp):
    """The next day: open the app on yesterday's saved companion."""

    def on_start(self):
        super().on_start()
        ExceptionManager.add_handler(RecordEverything())
        Clock.schedule_once(self.reopen, 1.0)

    def _show_error_popup(self, message, title="Error"):
        problems.append(f"popup [{title}]: {message}")

    def _show_activation_error(self, message):
        problems.append(f"R1 reopen activates: {message}")

    def reopen(self, dt):
        try:
            self.screen_manager.current = "platform_home"
            self.screen_manager.get_screen("platform_home")._launch_ai()
        except Exception:
            problems.append("R1 reopen activates: " + traceback.format_exc())
        Clock.schedule_once(self.chat, 3.0)

    def chat(self, dt):
        if not getattr(self, "_ai_activated", False) or self.ai_runtime is None:
            problems.append("R1 reopen activates: the saved companion did not come back")
            self.stop()
            return
        companion = self.screen_manager.get_screen("companion")
        for message in REOPEN_MESSAGES:
            companion.text_input.text = message
            companion._send_message()
        Clock.schedule_once(self.pause_and_resume, 4.0)

    def pause_and_resume(self, dt):
        companion = self.screen_manager.get_screen("companion")
        texts = [w.text for w in companion.walk()
                 if isinstance(getattr(w, "text", None), str) and w.text]
        last = texts.index(REOPEN_MESSAGES[-1]) if REOPEN_MESSAGES[-1] in texts else -1
        replies = [t for t in texts[last + 1:] if t not in UI_TEXT]
        if last < 0 or not replies:
            problems.append("R2 reopen replies: no reply reached the chat after reopening")
        runtime = self.ai_runtime
        vision = runtime.vision
        self.ai_runtime.enable_listening()
        if self.on_pause() is not True:
            problems.append("R3 pause releases: on_pause did not answer True")
        if runtime.listening_enabled or (vision and vision.is_active()):
            problems.append("R3 pause releases: camera or microphone still held while paused")
        self.on_resume()
        Clock.schedule_once(self.after_resume, 1.0)

    def after_resume(self, dt):
        runtime = self.ai_runtime
        if runtime.vision and not runtime.vision.is_active():
            problems.append("R4 resume retakes: the camera did not come back")
        if not runtime.listening_enabled:
            problems.append("R4 resume retakes: listening did not come back")
        try:
            where = self.export_interaction_log(share=False)
            text = open(where, encoding="utf-8").read()
            for said in (MESSAGES[1], REOPEN_MESSAGES[-1]):
                if said not in text:
                    problems.append(f"R5 log export: {said!r} missing from the log")
            if "Crash records" not in text:
                problems.append("R5 log export: no crash-record section")
        except Exception:
            problems.append("R5 log export: " + traceback.format_exc())
        self.stop()


def _report(label):
    if problems:
        print(f"{label} FAILED")
        for problem in problems:
            print(problem)
        sys.exit(1)
    print(f"{label} OK")


if __name__ == "__main__":
    if "--reopen" in sys.argv:
        try:
            ReopenFlow().run()
        except Exception:
            problems.append(traceback.format_exc())
        _report("REOPEN FLOW")
        sys.exit(0)
    try:
        MeetFlow().run()
    except Exception:
        problems.append(traceback.format_exc())
    _report("MEET FLOW")
    # Close the app and open it again on the same saved data.
    import subprocess
    env = dict(os.environ, AGORA_MEET_HOME=os.environ["HOME"])
    done = subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "--reopen"],
                          env=env, capture_output=True, text=True)
    tail = [l for l in done.stdout.splitlines() if not l.startswith("[")]
    print("\n".join(tail[-12:]))
    sys.exit(done.returncode)
