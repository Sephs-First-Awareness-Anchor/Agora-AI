"""
Agora AI - what Sir's Poedex log showed (Dec 14)
================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

One combined check for everything Sir's interaction log and his notes after it showed
(Dec 14, build run 134): phone requests wrapped in other words were missed, "take a
picture" wasn't known, "yeah" was taken as a topic, a favourite and its reason weren't
kept, "what other colors do you like" had no answer, the home screen's Explore cards did
nothing, the companion didn't answer from what its camera showed, and the microphone
dropped the start of what was said. The real companion (OfflineAI) answers through its
own conversation path; a fake phone stands in for Android.

Bug roster:
  L1 wrapped requests  "no you don't can you open Spotify", "home can you tell me what
                       my battery life is at" and "can you take a picture" are done;
                       ordinary sentences with "can you" or "open" are left alone
  L2 filler topics     "yeah", "huh" and "because" are never taken as a topic
  L3 favourites        a favourite is kept and asked about; the reason said next is
                       kept with it; it is answered for the owner and for someone
                       they named; "actually ..." corrects it
  L4 its own likes     "what other colors do you like" lists them besides its favourite
  L5 home tabs         every Explore card is pressed anywhere on it and opens its page;
                       the Rewards, Hubs and Library pages read the companion
  L6 what it sees      a steady view (the owner in front of the camera) is seen and
                       answered, without anything having to stand out; with no frame
                       it says its camera has shown it nothing
  L7 the microphone    sound between recognizer sessions is kept (a moment of it) and
                       handed over first; sound while Agora talks is dropped; a final
                       result that lost words the partial had gives the partial
  L8 the log           the exported log has a senses section, from the runtime
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("KIVY_NO_ARGS", "1")

from engine.agora_phone import PhoneTalk  # noqa: E402
from tests.test_phone_help import FakePhone, NOON  # noqa: E402


def _companion(root):
    from tests.test_map_in_app import _companion as make
    return make(root)


def _say(ai, text, visual=None):
    return ai.compose_reply(ai.process_input(text, visual_context=visual))


class FakeOut:
    def __init__(self):
        self.data = bytearray()


class PoedexLogTest(unittest.TestCase):
    def test_roster(self):
        failed = []

        def check(name, ok, detail=""):
            if not ok:
                failed.append(f"{name}: {detail}")

        # L1 wrapped requests
        phone = FakePhone()
        talk = PhoneTalk(phone, clock=lambda: NOON)

        def ask(text):
            n = len(phone.started)
            return talk.answer(text) or "", phone.started[n:]

        r, s = ask("no you don't can you open Spotify")
        check("L1 wrapped requests", s == [{"launch": "com.spotify.music"}], f"{r!r} {s}")
        r, s = ask("home can you tell me what my battery life is at")
        check("L1 wrapped requests", "64" in r, f"battery: {r!r}")
        r, s = ask("can you take a picture")
        check("L1 wrapped requests",
              s == [{"action": "android.media.action.STILL_IMAGE_CAMERA"}] and "shutter" in r,
              f"camera: {r!r} {s}")
        for line in ("I said hi welcome to the world", "you can open the door please",
                     "my favorite color is green", "can you believe it rained"):
            r, s = ask(line)
            check("L1 wrapped requests", not r and not s, f"took {line!r}: {r!r} {s}")

        with tempfile.TemporaryDirectory() as root:
            ai, _ = _companion(root)
            try:
                # L2 filler topics
                for line in ("huh yeah I guess so", "I stayed home because it rained",
                             "yeah my bad"):
                    reply = _say(ai, line)
                    low = reply.lower()
                    check("L2 filler topics",
                          not any(f"about {w}" in low or f"{w}?" in low or f"so {w}." in low
                                  for w in ("yeah", "huh", "because")),
                          f"{line!r} -> {reply!r}")

                # L3 favourites
                reply = _say(ai, "my favorite color is green")
                check("L3 favourites", "green" in reply.lower() and reply.endswith("?"),
                      f"not kept and asked: {reply!r}")
                reply = _say(ai, "because it's the color of life")
                check("L3 favourites", "color of life" in reply, f"reason: {reply!r}")
                reply = _say(ai, "what's my favorite color")
                check("L3 favourites", "green" in reply and "color of life" in reply,
                      f"owner's: {reply!r}")
                _say(ai, "my sister's favorite food is pizza")
                reply = _say(ai, "what is my sister's favorite food")
                check("L3 favourites", "pizza" in reply.lower(), f"sister's: {reply!r}")
                _say(ai, "actually my favorite color is blue")
                reply = _say(ai, "what's my favorite color")
                check("L3 favourites", "blue" in reply and "green" not in reply,
                      f"correction: {reply!r}")

                # L4 its own likes
                reply = _say(ai, "yeah what other colors do you like")
                check("L4 its own likes", reply.startswith("Besides") and "yeah" not in reply,
                      f"{reply!r}")

                # L6 what it sees: no frame yet, then a steady view
                reply = _say(ai, "what do you see now")
                check("L6 what it sees", "camera hasn't shown me" in reply,
                      f"no frame: {reply!r}")
                view = {"frame": {"brightness": 0.3, "rgb": [120, 90, 60], "color": "brown",
                                  "layout": [0.3] * 48, "faces": 1}}
                reply = _say(ai, "what do you see now", visual=view)
                check("L6 what it sees", reply.startswith("I see you.") and "brown" in reply
                      and "dim" in reply, f"steady view: {reply!r}")

                # L5 home tabs
                self._home_tabs(ai, check)
            finally:
                ai.shutdown()

        # L7 the microphone
        self._microphone(check)

        # L8 the log
        from engine.agora_log_export import build_interaction_log
        from engine.offline_ai_runtime import OfflineAIRuntime
        with tempfile.TemporaryDirectory() as root:
            text = build_interaction_log(root, senses=["Camera: PREVIEW, 12 frames"])
            check("L8 the log", "5. Senses at export" in text and "12 frames" in text,
                  "no senses section")
        fake = OfflineAIRuntime.__new__(OfflineAIRuntime)
        fake.vision = None
        fake.audio = None
        lines = OfflineAIRuntime.senses_status(fake)
        check("L8 the log", lines and lines[0].startswith("Camera:"), f"{lines}")

        if failed:
            self.fail("Bug roster:\n  " + "\n  ".join(failed))

    def _home_tabs(self, ai, check):
        from kivy.app import App
        from kivy.uix.behaviors import ButtonBehavior
        from kivy.uix.screenmanager import Screen, ScreenManager
        from app.ui.screens import platform_home
        from app.ui.screens.explore import (hubs_sections, library_sections,
                                            rewards_sections)

        manager = ScreenManager()
        for name in set(platform_home.EXPLORE_SCREENS.values()):
            manager.add_widget(Screen(name=name))

        class Stub:
            screen_manager = manager
            ai_instance = ai

        real = App.get_running_app
        App.get_running_app = staticmethod(lambda: Stub())
        try:
            home = platform_home.PlatformHomeScreen.__new__(platform_home.PlatformHomeScreen)
            Screen.__init__(home)
            for title, name in platform_home.EXPLORE_SCREENS.items():
                card = home._create_action_card(title, "", (1, 1, 1, 1))
                check("L5 home tabs", isinstance(card, ButtonBehavior),
                      f"{title} card is not pressable as a whole")
                manager.current = [n for n in manager.screen_names if n != name][0]
                card.dispatch("on_release")
                check("L5 home tabs", manager.current == name,
                      f"{title} opened {manager.current!r}")
        finally:
            App.get_running_app = real
        source = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
        for name in platform_home.EXPLORE_SCREENS.values():
            check("L5 home tabs", f"(name='{name}')" in source, f"{name} not in the app")
        text = repr(rewards_sections(ai))
        check("L5 home tabs", "Achievement level" in text and "Digital Assistant" in text,
              f"rewards: {text[:200]}")
        text = repr(hubs_sections(ai))
        check("L5 home tabs", "Meeting places" in text and "Meet streak" in text,
              f"hubs: {text[:200]}")
        text = repr(library_sections(ai))
        check("L5 home tabs", "favorite color is blue" in text and "concepts" in text,
              f"library: {text[:300]}")

    def _microphone(self, check):
        from engine.offline_ai_audio_engine import (FEED_PREROLL_SECONDS, SpeechAudioFeed,
                                                    fuller_text)
        feed = SpeechAudioFeed(sample_rate=16000)
        second = b"\x01\x00" * 16000
        with feed._lock:
            out, payload = feed._take_chunk(second, True)     # no session open: kept
            out2, _ = feed._take_chunk(second, True)
        limit = int(FEED_PREROLL_SECONDS * 16000) * 2
        check("L7 the microphone", out is None and out2 is None and len(feed._gap) == limit,
              f"gap kept {len(feed._gap)} bytes, wanted {limit}")
        sink = FakeOut()
        with feed._lock:
            feed._open_session_locked(sink)
            out, payload = feed._take_chunk(b"\x02\x00" * 100, True)
        check("L7 the microphone", out is sink and len(payload) == limit + 200
              and bytes(payload[:2]) == b"\x01\x00" and bytes(payload[-2:]) == b"\x02\x00",
              f"pre-roll not handed over first ({len(payload)} bytes)")
        with feed._lock:
            out, payload = feed._take_chunk(b"\x03\x00" * 100, True)
        check("L7 the microphone", len(payload) == 200, "pre-roll handed over twice")
        feed.pause()
        with feed._lock:
            out, payload = feed._take_chunk(b"\x04\x00" * 100, True)
        check("L7 the microphone", out is None and not payload and not feed._gap,
              "sound kept while Agora talks")
        with feed._lock:
            feed._open_session_locked(FakeOut())
        check("L7 the microphone", not feed.muted and not feed._preroll,
              "a new session after talking is not open, or carries Agora's own voice")
        for final, partial, want in (
                ("open spotify", "no you don't can you open spotify",
                 "no you don't can you open spotify"),
                ("open spotify", "open", "open spotify"),
                ("hello there", "something else entirely here", "hello there"),
                ("", "can you take a picture", "can you take a picture")):
            got = fuller_text(final, partial)
            check("L7 the microphone", got == want, f"{final!r}/{partial!r} -> {got!r}")


if __name__ == "__main__":
    unittest.main()
