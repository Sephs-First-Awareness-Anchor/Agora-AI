#!/usr/bin/env python3
"""
Agora AI - whole-app drive check
================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Runs the real app headless (under xvfb) the way the owner uses it on the
phone, and checks what comes back. Sir asked on Dec 19 whether we could
run and test the app ourselves instead of waiting on his phone, so this
drives every screen he has reported on: the admin sign-in, the home
screen's Explore cards (pressed with real touches), the Meet, a typed
conversation one message at a time, the classroom (each class read twice)
and the log export. Mock audio stands in for the microphone and speech
engines; the desktop has no camera, battery or phone apps.

The bug roster:
  A1 admin sign-in      the admin account signs in and lands on home
  H1 home cards         every Explore card opens its own screen on a touch
  M1 meet               the Meet wakes the companion
  C1 every reply        each message gets a reply, none empty
  C2 no parroting       no reply repeats the owner's message back word for word
  C3 few repeats        no reply comes back word for word more than twice
  C4 owner facts        it keeps the dog's name it was told
  C5 own statements     "a kitten is small" is learned and answered both ways
  C6 opposites          "a mansion is big" makes "is a mansion small" a no
  C7 self               asked what it learned, it answers as I with what it learned
  C8 honest senses      on a device with no camera or battery reading it doesn't invent one
  C10 own interests    asked what it's interested in, it answers from its own interests
                        (engine/agora_interests.py), not a stock line
  C9 whole commands     wake and farewell words count as whole commands, not inside other
                        words: "that's interesting" or "I'll do it later" don't send it away,
                        "do you know" doesn't wake it, "hey Poedex, <ask>" wakes it and
                        answers the ask, and a summon never renames it
  L1 admin classes      every class is open to the admin and costs nothing
  L2 first read         a class's first read reports something learned
  L3 re-read            reading the same class again reports what it already knew
  L4 after class        it can say what it learned in class
  X1 no errors          nothing raised and no error popup

Usage: KIVY_NO_ARGS=1 xvfb-run -a -s "-screen 0 1280x1024x24" python tests/app_drive_check.py
The whole conversation is printed, and written to AGORA_DRIVE_LOG if set.
"""

import math
import os
import random
import re
import struct
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("KIVY_NO_ARGS", "1")
os.environ.setdefault("KIVY_CLIPBOARD", "dummy")
os.environ["HOME"] = tempfile.mkdtemp(prefix="agora-drive-")

from kivy.config import Config  # noqa: E402

# A phone-shaped window (Sir's Galaxy A16 is about 412 x 900 in dp), so the screens lay
# out as they do in his hand.
Config.set("graphics", "width", "412")
Config.set("graphics", "height", "900")

from kivy.base import ExceptionHandler, ExceptionManager  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.input.motionevent import MotionEvent  # noqa: E402

import engine.agora_birth  # noqa: E402
from app.main import KOCompanionApp  # noqa: E402
from app.ui.screens.login import LoginScreen  # noqa: E402
from app.ui.screens.platform_home import EXPLORE_SCREENS, TapCard  # noqa: E402


def _android_refuses_hard_links(*args, **kwargs):
    raise PermissionError(13, "Permission denied")


engine.agora_birth.os.link = _android_refuses_hard_links

OWNER, AI_NAME = "Sunni", "Poedex"

# (label, message). A label names the roster check that reads the reply.
TALK = [
    ("", "hey Poedex"),
    ("", "how are you doing today"),
    ("dog_told", "my dog is named Deeni"),
    ("dog_asked", "what is my dog's name?"),
    ("kitten_told", "a kitten is small"),
    ("kitten_big", "is a kitten big?"),
    ("kitten_small", "is a kitten small?"),
    ("mansion_told", "a mansion is big"),
    ("mansion_small", "is a mansion small?"),
    ("learned", "what have you learned today?"),
    ("", "what can you do?"),
    ("battery", "how much battery do I have"),
    ("seeing", "what do you see right now"),
    ("", "do you know what a pencil is made of?"),
    ("", "I'm feeling kind of tired today"),
    ("", "tell me something about yourself"),
    ("", "thanks Poedex"),
]
AFTER_CLASS = [
    ("class_learned", "what did you learn in class?"),
    ("", "do you remember my dog?"),
    ("interests", "what are you interested in?"),
    ("", "what is a friend?"),
    ("", "good night Poedex"),
]
UI_TEXT = ("Send", "Tap to Speak", "Export interaction log",
           "Delete local voice-learning data")

problems = {}        # roster id -> list of findings
transcript = []      # lines for the printed and saved log
pairs = []           # (label, said, reply)


def flag(check, finding):
    problems.setdefault(check, []).append(finding)


def note(line):
    transcript.append(line)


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
        flag("X1", "".join(traceback.format_exception(exception)))
        return ExceptionManager.PASS


class FingerTouch(MotionEvent):
    """One finger on the glass, fed through Kivy's own input loop."""

    def __init__(self, x, y):
        super().__init__("drive", 1, {"x": x, "y": y}, is_touch=True, type_id="touch")

    def depack(self, args):
        from kivy.core.window import Window
        self.sx, self.sy = args["x"] / float(Window.width), args["y"] / float(Window.height)
        self.profile = ["pos"]
        super().depack(args)


def touch(widget):
    """A real finger press at the widget's centre, through the window."""
    from kivy.base import EventLoop
    x, y = widget.to_window(*widget.center)
    t = FingerTouch(x, y)
    EventLoop.post_dispatch_input("begin", t)
    EventLoop.post_dispatch_input("end", t)


def says_yes(text):
    t = text.lower()
    return bool(re.search(r"\byes\b|\byeah\b|\bit is\b|\bthat's right\b|\bi think so\b", t)) \
        and not says_no(text)


def says_no(text):
    t = text.lower()
    return bool(re.search(r"\bno\b|\bnot\b|\bisn't\b|\bisn’t\b|\bnope\b", t))


class DriveApp(KOCompanionApp):
    """The owner's whole visit, one step after another."""

    def on_start(self):
        super().on_start()
        ExceptionManager.add_handler(RecordEverything())
        self._steps = [self.sign_in, self.home_cards, self.meet, self.wait_awake,
                       self.talk, self.classes, self.after_class, self.export]
        Clock.schedule_once(self.next_step, 1.0)
        Clock.schedule_once(self._watchdog, 480)

    def _watchdog(self, *_):
        flag("X1", f"the visit stalled; steps left: {[s.__name__ for s in self._steps]}")
        self.stop()

    def _show_error_popup(self, message, title="Error"):
        flag("X1", f"popup [{title}]: {message}")

    def next_step(self, *_):
        if not self._steps:
            self.stop()
            return
        step = self._steps.pop(0)
        try:
            step()
        except Exception:
            flag("X1", f"{step.__name__}: " + traceback.format_exc())
            Clock.schedule_once(self.next_step, 0.5)

    # ---------------------------------------------------------------- sign-in
    def sign_in(self):
        login = self.screen_manager.get_screen("login")
        login._do_login(self, LoginScreen.ADMIN_USER, LoginScreen.ADMIN_PASS)
        if self.screen_manager.current != "platform_home" or not self.is_admin_account():
            flag("A1", f"after the admin sign-in the app is on "
                       f"{self.screen_manager.current!r}, admin={self.is_admin_account()}")
        note(f"[sign-in] screen={self.screen_manager.current} admin={self.is_admin_account()}")
        Clock.schedule_once(self.next_step, 1.0)

    # ---------------------------------------------------------------- home cards
    def home_cards(self):
        home = self.screen_manager.get_screen("platform_home")
        cards = [w for w in home.walk() if isinstance(w, TapCard)]
        titles = [next((c.text for c in card.walk() if getattr(c, "bold", False)
                        and getattr(c, "text", "")), "?") for card in cards]
        note(f"[home] cards: {titles}")
        if "Voice Lab" not in titles:
            flag("H1", "the admin home screen shows no Voice Lab card")
        self._cards = list(zip(titles, cards))
        Clock.schedule_once(self._press_card, 0.3)

    def _press_card(self, *_):
        if not self._cards:
            self.screen_manager.current = "platform_home"
            Clock.schedule_once(self.next_step, 0.8)
            return
        title, card = self._cards.pop(0)
        self.screen_manager.current = "platform_home"

        def press(*_):
            try:
                # Scroll the card into view first, as a thumb would.
                from kivy.uix.scrollview import ScrollView
                parent = card.parent
                while parent is not None and not isinstance(parent, ScrollView):
                    parent = parent.parent
                if parent is not None:
                    parent.scroll_to(card, animate=False)
            except Exception:
                flag("X1", f"scrolling to {title!r}: " + traceback.format_exc())
            Clock.schedule_once(lambda *_: tap(), 0.4)

        def tap():
            try:
                touch(card)
            except Exception:
                flag("X1", f"touching {title!r}: " + traceback.format_exc())
            Clock.schedule_once(lambda *_: self._after_card(title), 0.6)
        Clock.schedule_once(press, 0.6)

    def _after_card(self, title):
        want = EXPLORE_SCREENS.get(title)
        got = self.screen_manager.current
        note(f"[home] touched {title!r} -> screen {got!r}")
        if want and got != want:
            flag("H1", f"touching {title!r} left the app on {got!r}, not {want!r}")
        Clock.schedule_once(self._press_card, 0.2)

    # ---------------------------------------------------------------- meet
    def meet(self):
        self.screen_manager.get_screen("platform_home")._launch_ai()
        self.begin_name_enrollment(user_name=OWNER, ai_name=AI_NAME,
                                   favorite_color="blue", mode="introvert",
                                   birthday="03/28/1990")
        session = self.get_pending_enrollment()
        for i in range(6):
            session.add_pcm(session.next_target(), voiced_pcm(i))
        self.screen_manager.current = "onboarding"
        self.screen_manager.get_screen("onboarding")._complete_onboarding()
        self._wait_tries = 0
        Clock.schedule_once(self.next_step, 2.0)

    def wait_awake(self):
        if getattr(self, "_ai_activated", False) and self.ai_runtime is not None:
            note(f"[meet] awake on screen {self.screen_manager.current!r}")
            greeting = self._ai_texts()
            for g in greeting:
                note(f"{AI_NAME}: {g}")
            Clock.schedule_once(self.next_step, 1.0)
            return
        self._wait_tries += 1
        if self._wait_tries > 30:
            flag("M1", "the companion did not wake after the Meet")
            self._steps = [self.export]
            Clock.schedule_once(self.next_step, 0.1)
            return
        self._steps.insert(0, self.wait_awake)
        Clock.schedule_once(self.next_step, 0.5)

    # ---------------------------------------------------------------- talk
    def _ai_texts(self):
        companion = self.screen_manager.get_screen("companion")
        out = []
        for b in companion._bubbles:
            row = b.parent
            # AI bubbles sit on the left of their row (companion._add_message).
            if row is not None and row.children and row.children[-1] is b:
                out.append(b.text)
        return out

    def talk(self, script=None):
        self._script = list(TALK if script is None else script)
        Clock.schedule_once(self._say_next, 0.2)

    def _say_next(self, *_):
        if not self._script:
            Clock.schedule_once(self.next_step, 0.5)
            return
        label, message = self._script.pop(0)
        companion = self.screen_manager.get_screen("companion")
        if self.screen_manager.current != "companion":
            self.screen_manager.current = "companion"
        self._before = len(self._ai_texts())
        self._said = (label, message)
        self._started = time.time()
        self._last_count = self._before
        self._stable_since = None
        companion.text_input.text = message
        companion._send_message()
        note(f"{OWNER}: {message}")
        Clock.schedule_once(self._wait_reply, 0.3)

    def _wait_reply(self, *_):
        texts = self._ai_texts()
        now = time.time()
        if len(texts) != self._last_count:
            self._last_count = len(texts)
            self._stable_since = now
        settled = self._stable_since is not None and now - self._stable_since > 1.0
        if settled or now - self._started > 10:
            new = texts[self._before:]
            reply = " / ".join(new)
            label, message = self._said
            pairs.append((label, message, reply))
            note(f"{AI_NAME}: {reply if reply else '(no reply)'}")
            Clock.schedule_once(self._say_next, 0.3)
            return
        Clock.schedule_once(self._wait_reply, 0.2)

    # ---------------------------------------------------------------- classes
    def classes(self):
        self.screen_manager.current = "classroom"
        Clock.schedule_once(self._class_start, 1.0)

    def _class_start(self, *_):
        room = self.screen_manager.get_screen("classroom")
        desk = room.desk()
        if desk is None:
            flag("L1", "the classroom has no class desk after the companion woke")
            Clock.schedule_once(self.next_step, 0.2)
            return
        room.refresh()
        before = desk.balance()
        catalog = desk.catalog()
        note(f"[classroom] header: {room.credits_label.text!r}; credits {before}")
        if not desk.admin:
            flag("L1", "the class desk does not know the account is the admin")
        for c in catalog:
            if c["needs"] or not c["unlocked"]:
                flag("L1", f"{c['name']} is not open to the admin "
                           f"(needs={c['needs']!r}, unlocked={c['unlocked']})")
        self._class_ids = [c["class_id"] for c in catalog]
        self._class_reads = []
        self._credits_before = before
        Clock.schedule_once(self._read_next, 0.2)

    def _read_next(self, *_):
        room = self.screen_manager.get_screen("classroom")
        if not self._class_ids:
            after = room.desk().balance()
            note(f"[classroom] credits after every class twice: {after}")
            if after < self._credits_before:
                flag("L1", f"credits went down from {self._credits_before} to {after}")
            Clock.schedule_once(self.next_step, 0.5)
            return
        cid = self._class_ids[0]
        reads = [r for r in self._class_reads if r[0] == cid]
        if len(reads) >= 2:
            self._class_ids.pop(0)
            Clock.schedule_once(self._read_next, 0.1)
            return
        room.learn_class(cid, background=False)
        # The lesson is kept on the next frame, where the talk runs (_finish).
        Clock.schedule_once(lambda *_: self._read_done(cid, reads), 0.3)

    def _read_done(self, cid, reads):
        room = self.screen_manager.get_screen("classroom")
        result = room.result_label.text
        self._class_reads.append((cid, result))
        which = "first read" if not reads else "re-read"
        note(f"[classroom] {cid} {which}: {result}")
        low = result.lower()
        if not reads:
            if "couldn't" in low or "learned nothing" in low or not re.search(r"learn", low):
                flag("L2", f"{cid} first read: {result!r}")
        else:
            if "before" not in low and "already" not in low:
                flag("L3", f"{cid} re-read doesn't say it was read before: {result!r}")
        Clock.schedule_once(self._read_next, 0.2)

    def after_class(self):
        self.talk(AFTER_CLASS)

    # ---------------------------------------------------------------- export
    def export(self):
        try:
            where = self.export_interaction_log(share=False)
            note(f"[export] log written ({os.path.getsize(where)} bytes)")
        except Exception:
            flag("X1", "export: " + traceback.format_exc())
        Clock.schedule_once(self.next_step, 0.2)


def judge():
    """Read the conversation against the roster."""
    by = {label: (said, reply) for label, said, reply in pairs if label}
    counts = {}
    for label, said, reply in pairs:
        if not reply.strip():
            flag("C1", f"no reply to {said!r}")
            continue
        if reply.strip().lower().rstrip(".!?") == said.strip().lower().rstrip(".!?"):
            flag("C2", f"repeated {said!r} back")
        for part in reply.split(" / "):
            counts[part] = counts.get(part, 0) + 1
    for text, n in counts.items():
        if n > 2:
            flag("C3", f"{n} times: {text!r}")

    def reply(label):
        return by.get(label, ("", ""))[1]

    if "deeni" not in reply("dog_asked").lower():
        flag("C4", f"asked the dog's name it said {reply('dog_asked')!r}")
    if not says_no(reply("kitten_big")):
        flag("C5", f"'is a kitten big?' -> {reply('kitten_big')!r}")
    if not says_yes(reply("kitten_small")):
        flag("C5", f"'is a kitten small?' -> {reply('kitten_small')!r}")
    if not says_no(reply("mansion_small")):
        flag("C6", f"'is a mansion small?' -> {reply('mansion_small')!r}")
    learned = reply("learned").lower()
    if not re.search(r"\bi\b|\bi'|\bi’|\bme\b|\bmy\b", learned) or not re.search(
            r"kitten|mansion|deeni|dog|small|big", learned):
        flag("C7", f"'what have you learned today?' -> {reply('learned')!r}")
    battery = reply("battery").lower()
    if re.search(r"\b\d{1,3}\s*%|\b\d{1,3} percent", battery):
        flag("C8", f"gave a battery reading the desktop doesn't have: {reply('battery')!r}")
    seeing = reply("seeing").lower()
    if re.search(r"\bi see (a|an|the|your)\b", seeing):
        flag("C8", f"described a view with no camera: {reply('seeing')!r}")
    if not re.search(r"learn|read|class|lesson", reply("class_learned").lower()):
        flag("L4", f"'what did you learn in class?' -> {reply('class_learned')!r}")
    if not re.search(r"interest|lean|finding out|coming back|caught my attention",
                     reply("interests").lower()):
        flag("C10", f"'what are you interested in?' -> {reply('interests')!r}")
    commands()


def commands():
    """C9: the runtime's wake and farewell reading, on the real methods."""
    import types
    from engine.offline_ai_runtime import OfflineAIRuntime as R, AIRuntimeState as S
    wake = ["come on", "ko", "hey", "okay"]
    bye = ["goodbye", "bye", "see you", "go away", "dismiss", "sleep", "rest", "that's all",
           "im done", "i'm done", "later"]

    def run(state, text):
        out = []
        rt = types.SimpleNamespace(wake_phrases=wake, dismiss_phrases=bye, ai_name=AI_NAME,
                                   state=state, summon=lambda t, **k: out.append("summon"),
                                   dismiss=lambda: out.append("dismiss"))
        R._check_control_phrases(rt, text.lower())
        return out, R._addressed_rest(rt, text)

    for text in ("that's interesting", "I'll do it later", "I can't sleep",
                 "I need some rest", "do you know what time it is"):
        got, _ = run(S.LISTENING, text)
        if got:
            flag("C9", f"{text!r} while talking -> {got}")
    for text in ("okay bye Poedex", "that's all for now", "good night Poedex", "goodbye"):
        got, _ = run(S.LISTENING, text)
        if got != ["dismiss"]:
            flag("C9", f"{text!r} should end the talk, got {got}")
    got, rest = run(S.IDLE, "do you know what time it is")
    if got or rest is not None:
        flag("C9", f"'do you know...' woke a resting companion: {got} {rest!r}")
    got, rest = run(S.IDLE, "hey Poedex")
    if got != ["summon"]:
        flag("C9", f"'hey Poedex' didn't summon: {got}")
    got, rest = run(S.IDLE, "Hey Poedex, what is my dog's name?")
    if got or rest != "what is my dog's name":
        flag("C9", f"'hey Poedex, <ask>' -> {got} {rest!r}")
    rt = types.SimpleNamespace(wake_phrases=wake, ai=types.SimpleNamespace(ai_name=AI_NAME))
    if R._extract_ai_name(rt, "hey I'm tired") != AI_NAME:
        flag("C9", "a summon renamed the companion")


ROSTER = ["A1", "H1", "M1", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10",
          "L1", "L2", "L3", "L4", "X1"]


if __name__ == "__main__":
    try:
        DriveApp().run()
    except Exception:
        flag("X1", traceback.format_exc())
    judge()
    print("\n".join(transcript))
    print("\nROSTER")
    for check in ROSTER:
        found = problems.get(check, [])
        print(f"  {check} {'PASS' if not found else 'FAIL'}")
        for f in found:
            print(f"      {f.strip()[:600]}")
    out = os.environ.get("AGORA_DRIVE_LOG")
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write("\n".join(transcript) + "\n")
    sys.exit(1 if problems else 0)
