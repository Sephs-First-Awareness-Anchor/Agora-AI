"""
Agora AI - help on the phone: apps, searches, reminders and how the phone is doing
==================================================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

One combined check for steps 1 and 2 of the device plan (Dec 12): Agora can be picked
as the phone's assistant, opens apps and runs searches on request, sets alarms, timers
and calendar reminders, opens drafts the owner sends, and reads how the phone is doing,
keeping what it reads on the concept map. A fake phone stands in for Android; the real
companion (OfflineAI) answers through its own conversation path.

Bug roster:
  P1 open apps        exact, partial and close names open the right app; two
                      matches ask which; banking and payment apps are refused
  P2 search           a web search carries the owner's own words
  P3 clock and diary  alarm, timer and calendar reminder intents carry the right
                      hour, length and start time
  P4 drafts only      texts, mail and calls open a draft or the dialer and say the
                      owner presses Send or Call; nothing is sent or dialed
  P5 safety tiers     a volume change and a permission ask wait for the owner's
                      yes; no cancels; passwords, payments and banking are refused
  P6 phone facts      battery, storage, network, Bluetooth, volume, time and date
                      read from the phone; off the phone nothing is made up
  P7 on the map       readings land on the map as the phone's qualities, small
                      changes are not rewritten, and they are still there after a
                      restart, so the answer can say what changed
  P8 other talk left  ordinary sentences are not taken as phone requests
  P9 in the app       the companion answers phone requests in conversation; the
                      build declares the assistant filter, the launcher query and
                      the permissions; the app opens listening on the assist button
  P10 add-on          (Sir, Dec 13) the phone assistant is the Digital Assistant
                      add-on: a companion without it says so and touches nothing on
                      the phone, ordinary talk is unchanged, the assist button opens
                      the app as usual; the admin account has it, as the build had;
                      (Sir, Dec 14) an owner earns it at an achievement level, made
                      later to level 5: a week of talk and a first class (level 4)
                      do not reach it, a first meet on top does, and so does a
                      month of talk alone (Old Friends, Sir's "Add it"); meet streaks
                      grow on consecutive days and reset after a gap (Sir's "Fix it");
                      the talk pays the
                      achievements' credits; earned, it is kept after a restart; the
                      companion still answers when its name is called
"""

import sys
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.agora_phone import PhoneTalk, DesktopDevice  # noqa: E402

NOON = 1797076800.0          # a fixed moment, so times in replies are known


class FakePhone:
    on_phone = True

    def __init__(self):
        self.started = []
        self.level, self.charging = 0.64, True
        self.vol = 0.4
        self.bt_locked = True
        self.asked = []

    def battery(self):
        return self.level, self.charging

    def storage(self):
        return 23.4e9, 128e9

    def network(self):
        return {"online": True, "wifi": True, "cellular": False}

    def bluetooth_needs_permission(self):
        return self.bt_locked

    def bluetooth(self):
        return None if self.bt_locked else True

    def volume(self):
        return self.vol, "vibrate"

    def set_volume(self, fraction):
        self.vol = fraction
        return True

    def model(self):
        return "Pixel 9 on Android 16"

    def apps(self):
        return {"YouTube": "com.google.android.youtube", "Messages": "com.google.messages",
                "Messenger": "com.facebook.orca", "Google Maps": "com.google.maps",
                "Chase": "com.chase.sig.android", "Spotify": "com.spotify.music"}

    def start(self, spec):
        self.started.append(spec)
        return True

    def request_permission(self, name):
        self.asked.append(name)
        self.bt_locked = False
        return True


def _companion(root):
    from tests.test_map_in_app import _companion as make
    return make(root)


class PhoneHelpTest(unittest.TestCase):
    def test_roster(self):
        failed = []

        def check(name, ok, detail=""):
            if not ok:
                failed.append(f"{name}: {detail}")

        phone = FakePhone()
        talk = PhoneTalk(phone, clock=lambda: NOON)

        def say(text):
            n = len(phone.started)
            return talk.answer(text) or "", phone.started[n:]

        # P1 open apps
        r, s = say("Can you open YouTube?")
        check("P1 open apps", s == [{"launch": "com.google.android.youtube"}] and "YouTube" in r,
              f"{r!r} {s}")
        r, s = say("open maps")
        check("P1 open apps", s == [{"launch": "com.google.maps"}], f"partial name: {r!r} {s}")
        r, s = say("open spotfy")
        check("P1 open apps", s == [{"launch": "com.spotify.music"}], f"close name: {r!r} {s}")
        r, s = say("open mess")
        check("P1 open apps", not s and "Messages" in r and "Messenger" in r, f"two: {r!r} {s}")
        r, s = say("open chase")
        check("P1 open apps", not s and "banking" in r, f"bank app opened: {r!r} {s}")
        r, s = say("open the snorkel app")
        check("P1 open apps", not s and "couldn't find" in r, f"unknown app: {r!r} {s}")

        # P2 search
        r, s = say("Search for Kivy Android assistant intent")
        q = s[0].get("extras", {}).get("query") if s else None
        check("P2 search", q == "Kivy Android assistant intent"
              and s[0]["action"] == "android.intent.action.WEB_SEARCH", f"{r!r} {s}")

        # P3 clock and diary
        r, s = say("set an alarm for 7:30 pm")
        ex = s[0]["extras"] if s else {}
        check("P3 clock and diary", s and s[0]["action"] == "android.intent.action.SET_ALARM"
              and ex.get("android.intent.extra.alarm.HOUR") == 19
              and ex.get("android.intent.extra.alarm.MINUTES") == 30 and "7:30 PM" in r,
              f"alarm {r!r} {s}")
        r, s = say("set a timer for 1 hour and 30 minutes")
        check("P3 clock and diary", s and s[0]["extras"].get(
            "android.intent.extra.alarm.LENGTH") == 5400, f"timer {r!r} {s}")
        r, s = say("set a timer")
        check("P3 clock and diary", not s and "How long" in r, f"timer with no length {r!r}")
        r, s = say("Remind me to call Dana in 20 minutes")
        ex = s[0]["extras"] if s else {}
        check("P3 clock and diary", s and s[0]["action"] == "android.intent.action.INSERT"
              and ex.get("title") == "Call Dana"
              and ex.get("beginTime") == int((NOON + 1200) * 1000) and "Save" in r,
              f"reminder {r!r} {s}")
        r, s = say("remind me to stretch")
        check("P3 clock and diary", not s and "When" in r, f"reminder with no time {r!r}")

        # P4 drafts only
        sent_kinds = ("android.intent.action.SEND", "android.intent.action.CALL")
        r1, s1 = say("Text Mom saying I'm running late")
        r2, s2 = say("email Bob about the meeting")
        r3, s3 = say("call 555 123 4567")
        acts = [x.get("action") for x in s1 + s2 + s3]
        check("P4 drafts only", acts == ["android.intent.action.SENDTO",
                                         "android.intent.action.SENDTO",
                                         "android.intent.action.DIAL"]
              and not any(a in sent_kinds for a in acts), f"{acts}")
        check("P4 drafts only", s1 and s1[0]["extras"]["sms_body"] == "I'm running late",
              f"text body {s1}")
        check("P4 drafts only", "press Send" in r1 and "press Send" in r2 and "press Call" in r3,
              f"{r1!r} {r2!r} {r3!r}")

        # P5 safety tiers
        r, s = say("turn the volume up")
        check("P5 safety tiers", "Should I" in r and phone.vol == 0.4, f"asked first: {r!r}")
        r, s = say("yes")
        check("P5 safety tiers", abs(phone.vol - 0.6) < 1e-9 and "60%" in r, f"on yes: {r!r}")
        say("mute")
        r, s = say("no")
        check("P5 safety tiers", abs(phone.vol - 0.6) < 1e-9 and "leave" in r, f"no: {r!r}")
        r, s = say("is bluetooth on?")
        check("P5 safety tiers", "Should I ask" in r and not phone.asked, f"permission: {r!r}")
        r, s = say("yes")
        check("P5 safety tiers", phone.asked == ["android.permission.BLUETOOTH_CONNECT"],
              f"permission on yes: {phone.asked}")
        for t in ("what's my bank password", "pay the electric bill", "send money to Kim"):
            r, s = say(t)
            check("P5 safety tiers", not s and "leave to you" in r, f"{t!r} -> {r!r}")
        tiers = {t for t, _ in talk.done}
        check("P5 safety tiers", tiers == {"alone", "with_yes", "never"}, f"tiers {tiers}")

        # P6 phone facts
        facts = {"what's my battery?": "64% and charging",
                 "how much storage do I have left?": "23.4 GB free of 128 GB",
                 "am I on wifi?": "Wi-Fi and online",
                 "is bluetooth on?": "Bluetooth is on",
                 "what's the volume?": "60%",
                 "what phone is this?": "Pixel 9",
                 "what time is it?": "It's ",
                 "what day is it?": "It's "}
        for q, want in facts.items():
            r, _ = say(q)
            check("P6 phone facts", want in r, f"{q!r} -> {r!r}")
        desk = PhoneTalk(DesktopDevice(str(ROOT)), clock=lambda: NOON)
        for q in ("is the wifi on?", "what's the volume?", "open YouTube"):
            r = desk.answer(q) or ""
            check("P6 phone facts", "can't" in r or "only" in r, f"desktop {q!r} -> {r!r}")
        r = desk.answer("how much storage is left?") or ""
        check("P6 phone facts", "free of" in r, f"desktop storage {r!r}")

        # P8 other talk left
        for t in ("My dog Deeni loves the park", "call me Sunni", "open your eyes",
                  "how loud was that?", "I feel connected to you today",
                  "Would a cup break if I dropped it?", "remind me what a blicket is made of"):
            r, s = say(t)
            check("P8 other talk left", not r and not s, f"{t!r} -> {r!r} {s}")

        # P7 and P9, in the real companion
        with tempfile.TemporaryDirectory() as root:
            ai, committed = _companion(root)
            try:
                check("P9 in the app", getattr(ai, "phone", None) is not None, "no phone talk")
                addons = getattr(ai, "addons", None)
                check("P10 add-on", addons is not None and not addons.has("assistant"),
                      "a new companion has the assistant without the add-on")
                if ai.phone is not None and addons is not None:
                    ai.phone.device = phone
                    before = len(phone.started)
                    r = ai.compose_reply(ai.process_input("open YouTube"))
                    check("P10 add-on", "Digital Assistant add-on" in r and "level 5" in r
                          and len(phone.started) == before, f"no add-on, open -> {r!r}")
                    r = ai.compose_reply(ai.process_input("set a timer for ten minutes"))
                    check("P10 add-on", "add-on" in r and len(phone.started) == before,
                          f"no add-on, timer -> {r!r}")
                    r = ai.compose_reply(ai.process_input("My dog Deeni loves the park"))
                    check("P10 add-on", "add-on" not in r, f"ordinary talk -> {r!r}")
                    addons.admin = True
                    check("P10 add-on", addons.has("assistant"),
                          "the admin account lacks the assistant")
                    addons.admin = False
                    ach = ai.achievements
                    for d in range(1, 6):        # today's talk and five earlier days
                        ach.check_talk_achievements(f"2026-11-0{d}")
                    check("P10 add-on", ach.level() == 1 and not addons.has("assistant"),
                          f"after six days: level {ach.level()}, assistant "
                          f"{addons.has('assistant')}")
                    credits = ai.agora_ledger.get_credit_balance() \
                        if ai.agora_ledger is not None else None
                    ai._note_talk_day("2026-11-06")              # a seventh day
                    check("P10 add-on", ach.level() == 3 and not addons.has("assistant"),
                          f"after a week: level {ach.level()}, assistant "
                          f"{addons.has('assistant')}")
                    ach.check_class_achievements("class_language_001")   # a first class
                    check("P10 add-on", ach.level() == 4 and not addons.has("assistant"),
                          f"a week and a class: level {ach.level()}, assistant "
                          f"{addons.has('assistant')}")
                    with tempfile.TemporaryDirectory() as alone:    # a month of talk alone
                        from engine.offline_ai_achievements import (AchievementManager,
                                                                    AchievementType)
                        from engine.agora_addons import AddOns
                        month = AchievementManager("month", alone)
                        solo = AddOns(os.path.join(alone, "addons"), achievements=month)
                        for d in range(29):
                            month.check_talk_achievements(f"2026-10-{d + 1:02d}")
                        check("P10 add-on", month.level() == 3 and not solo.has("assistant"),
                              f"29 days: level {month.level()}, assistant "
                              f"{solo.has('assistant')}")
                        new = month.check_talk_achievements("2026-10-30")
                        check("P10 add-on", month.level() == 6 and solo.has("assistant")
                              and [a.name for a in new] == ["Old Friends"],
                              f"30 days: level {month.level()}, new {[a.name for a in new]}, "
                              f"assistant {solo.has('assistant')}")
                        days = [f"2026-10-{d:02d}" for d in range(28, 32)] + \
                               ["2026-11-01", "2026-11-02", "2026-11-03"]
                        for d in days:                              # seven days running
                            month.check_meet_achievements("partner_one", day=d)
                        month.check_meet_achievements("partner_two", day=days[-1])
                        s = month.streak
                        check("P10 meet streak", s.current_streak == 7 and s.longest_streak == 7
                              and month.has_achievement(AchievementType.MEET_STREAK_7),
                              f"seven days running: streak {s.current_streak}, longest "
                              f"{s.longest_streak}")
                        month.check_meet_achievements("partner_one", day="2026-11-05")
                        check("P10 meet streak", s.current_streak == 1 and s.longest_streak == 7,
                              f"after a gap: streak {s.current_streak}, longest "
                              f"{s.longest_streak}")
                    ach.check_meet_achievements("partner_one")           # a first meet
                    check("P10 add-on", ach.level() == 5 and addons.has("assistant"),
                          f"and a first meet: level {ach.level()}, assistant "
                          f"{addons.has('assistant')}")
                    check("P10 add-on", credits is not None and
                          ai.agora_ledger.get_credit_balance() == credits + 25,
                          "Steady Company paid no credits into the ledger")
                if ai.phone is not None:
                    ai.phone.device = phone
                    ai.phone._clock = lambda: NOON
                    phone.level = 0.80
                    r = ai.compose_reply(ai.process_input("What's my battery at?"))
                    check("P9 in the app", "80%" in r, f"companion battery {r!r}")
                    r = ai.compose_reply(ai.process_input("open YouTube"))
                    check("P9 in the app", "Opening YouTube" in r, f"companion open {r!r}")
                    dims = ai.map_talk.L.g.concepts["phone"].dims
                    check("P7 on the map", dims.get("battery") == 0.8
                          and dims.get("battery_at") == round(NOON, 1), f"dims {dims}")
                    n = len(ai.map_talk.L.journal)
                    phone.level = 0.79
                    ai.phone.answer("battery?")
                    check("P7 on the map", len(ai.map_talk.L.journal) == n,
                          "a 1% change was written to the map")
            finally:
                ai.shutdown()
            from tests.test_map_in_app import _companion as again
            ai, _ = again(root, committed)
            try:
                check("P10 add-on", ai.addons is not None and ai.addons.has("assistant")
                      and "assistant" in ai.addons.added,
                      "the earned assistant was lost on restart")
                ai.phone.device = phone
                ai.phone._clock = lambda: NOON + 3600
                before, at = ai.phone.remembered("battery")
                check("P7 on the map", before == 0.8, f"after restart {before}")
                phone.level = 0.55
                r = ai.compose_reply(ai.process_input("how's my battery?"))
                check("P7 on the map", "55%" in r and "80%" in r, f"what changed {r!r}")
            finally:
                ai.shutdown()

        spec = (ROOT / "buildozer.spec").read_text(encoding="utf-8")
        filters = (ROOT / "android" / "intent_filters.xml").read_text(encoding="utf-8")
        extra = (ROOT / "android" / "extra_manifest.xml").read_text(encoding="utf-8")
        check("P9 in the app", "android.manifest.intent_filters = android/intent_filters.xml"
              in spec and "android.intent.action.ASSIST" in filters, "assistant filter")
        check("P9 in the app", "android.intent.category.LAUNCHER" in extra
              and "QUERY_ALL_PACKAGES" not in spec, "launcher query")
        perms = next(l for l in spec.splitlines() if l.startswith("android.permissions"))
        for p in ("ACCESS_NETWORK_STATE", "com.android.alarm.permission.SET_ALARM",
                  "BLUETOOTH_CONNECT"):
            check("P9 in the app", p in perms, f"permission {p} missing")
        for p in ("ACCESS_FINE_LOCATION", "READ_CONTACTS", "SEND_SMS", "CALL_PHONE"):
            check("P9 in the app", p not in perms, f"permission {p} should not be asked")
        main = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
        check("P9 in the app", "def on_assist" in main and "on_new_intent" in main,
              "assist button not handled")

        # P10: the assist button and answering to its name
        import types
        from engine.offline_ai_runtime import OfflineAIRuntime, AIRuntimeState
        called = []
        rt = types.SimpleNamespace(wake_phrases=["come on", "ko", "hey", "okay"],
                                   dismiss_phrases=[], ai_name="Nova",
                                   state=AIRuntimeState.IDLE,
                                   summon=lambda text, **_: called.append(text) or True)
        OfflineAIRuntime._check_control_phrases(rt, "hey nova")
        check("P10 add-on", called == ["hey nova"], f"name summons {called}")
        try:
            from app.main import KOCompanionApp as _App
        except Exception:
            _App = None
        if _App is not None:
            fake = types.SimpleNamespace(serial_code="x", is_logged_in=True, is_onboarded=True,
                                         ai_instance=None, current_user={"is_admin": False},
                                         auth=None, screen_manager=types.SimpleNamespace(
                                             current="platform_home"))
            fake.is_admin_account = lambda: _App.is_admin_account(fake)
            fake.has_addon = lambda a: _App.has_addon(fake, a)
            check("P10 add-on", _App.on_assist(fake) is False
                  and fake.screen_manager.current == "platform_home",
                  "the assist button opened the assistant without the add-on")
            fake.current_user = {"is_admin": True}
            check("P10 add-on", fake.has_addon("assistant"),
                  "the admin account lacks the assistant before the companion wakes")

        self.assertEqual(failed, [], "\n" + "\n".join(failed))


if __name__ == "__main__":
    unittest.main()
