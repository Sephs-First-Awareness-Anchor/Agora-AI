"""
Agora AI - the admin voice lab (Dec 14)
=======================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

One combined check for the voice lab Sir asked for on his admin account (Dec 14: "set
gender and add voice mixing or editing options ... I want to experiment with developing
a native voice gnome"). The real companion answers about its gender; the real runtime
plans each line; a fake phone text-to-speech and player stand in for Android.

Bug roster:
  V1 gender          female, male and nonbinary move pitch and vocal tract the right way,
                     no gender leaves the birth voice alone; Agora answers "are you a boy
                     or a girl" with the lab's gender, and "it" when none is set
  V2 genes           a neutral lab is the birth voice exactly; the phone is asked for
                     pitch and rate so that, after the vocal tract resample, the line
                     lands where the genes put it; mix chain off gives plain speech
  V3 mix chain       vocal tract shifts the sound's frequencies by its factor; warmth
                     adds low body; smoothness softens the top; resonance adds a room
                     tail; breath adds air; nothing clips; a WAV goes in and out; a
                     3-second line renders fast enough for a phone
  V4 genome          breeding gives four different variants inside 0..1; keeping one
                     moves a generation on and records the lineage; undo steps back;
                     reset keeps gender; everything survives a save and reload
  V5 runtime         only the admin account gets the lab; its lines carry the mix; a
                     preview speaks trial genes without changing the lab; the phone
                     voice choice is passed on; the lab off is the birth voice again
  V6 on the phone    a mixed line is written to a file, shaped, played and finished
                     once, with both files deleted; if the phone can't write the file
                     the line is spoken plainly and still finishes once
  V7 the app         the Voice Lab card shows only for the admin account and opens its
                     page; the page's gender and keep buttons change the lab; the
                     exported log has a voice section
"""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("KIVY_NO_ARGS", "1")

import numpy as np  # noqa: E402

from engine.agora_voice_lab import (GENES, VoiceLab, gender_answer, mix_file,  # noqa: E402
                                    plan_voice, read_wav, render_mix, tract_factor,
                                    write_wav)

RATE = 22050


def _tone(seconds=3.0, hz=200.0):
    t = np.arange(int(RATE * seconds)) / RATE
    return (0.5 * np.sin(2 * np.pi * hz * t) * (1 + 0.3 * np.sin(2 * np.pi * 3 * t))
            + 0.1 * np.sin(2 * np.pi * 2600 * t)).astype(np.float32)


def _band(x, low, high):
    spec = np.abs(np.fft.rfft(x))
    freqs = np.fft.rfftfreq(len(x), 1 / RATE)
    return float(spec[(freqs >= low) & (freqs < high)].sum())


def _final(plan):
    """Where a line lands after the resample: phone setting times the tract factor."""
    return plan.pitch * plan.tract, plan.rate * plan.tract


class VoiceLabTest(unittest.TestCase):
    def test_roster(self):
        failed = []

        def check(name, ok, detail=""):
            if not ok:
                failed.append(f"{name}: {detail}")

        birth = {"pitch": 0.5, "rate": 0.5, "timbre": 0.3}

        # V1 gender
        plans = {g: plan_voice({}, g, birth=birth) for g in ("female", "nonbinary", "unset", "male")}
        lands = {g: _final(p)[0] for g, p in plans.items()}
        check("V1 gender", lands["female"] > lands["nonbinary"] > lands["unset"] > lands["male"],
              f"pitch order {lands}")
        check("V1 gender", plans["female"].tract > 1 > plans["male"].tract,
              f"tract female {plans['female'].tract}, male {plans['male'].tract}")
        check("V1 gender", plans["unset"].mix is None and plans["unset"].pitch == 1.0,
              f"no gender: {plans['unset'].to_dict()}")
        check("V1 gender", gender_answer("unset").endswith("call me it.")
              and "she" in gender_answer("female"), "answers")
        self._gender_talk(check)

        # V2 genes
        neutral = plan_voice({}, "unset", birth=birth)
        check("V2 genes", neutral.mix is None and (neutral.pitch, neutral.rate) == (1.0, 0.92),
              f"neutral lab: {neutral.to_dict()}")
        for genes in ({"tract": 0.8, "pitch": 0.6}, {"tract": 0.25, "rate": 0.3},
                      {"warmth": 0.8, "pitch": 0.4}):
            mixed = plan_voice(genes, "unset", birth=birth)
            plain = plan_voice(genes, "unset", birth=birth, mix_on=False)
            got, want = _final(mixed), (plain.pitch, plain.rate)
            check("V2 genes", mixed.mix is not None and abs(got[0] - want[0]) < 0.01
                  and abs(got[1] - want[1]) < 0.01, f"{genes}: lands {got}, wanted {want}")
            check("V2 genes", plain.mix is None, "mix chain off still mixed")

        # V3 mix chain
        x = _tone()
        f = tract_factor(0.85)
        y = render_mix(x, RATE, {"tract": 0.85})
        spec = np.abs(np.fft.rfft(y[:RATE]))
        peak = np.fft.rfftfreq(RATE, 1 / RATE)[spec.argmax()]
        check("V3 mix chain", abs(peak - 200 * f) < 4 and abs(len(y) - len(x) / f) < 3,
              f"peak {peak}, wanted {200 * f}; length {len(y)}")
        warm = render_mix(x, RATE, {"warmth": 0.9})
        check("V3 mix chain", _band(warm, 0, 400) / _band(warm, 2000, 4000)
              > 1.3 * _band(x, 0, 400) / _band(x, 2000, 4000), "warmth adds no body")
        smooth = render_mix(x, RATE, {"smoothness": 1.0})
        check("V3 mix chain", _band(smooth, 2000, 4000) / _band(smooth, 0, 400)
              < 0.8 * _band(x, 2000, 4000) / _band(x, 0, 400), "smoothness leaves the top")
        room = render_mix(x, RATE, {"resonance": 0.8})
        check("V3 mix chain", len(room) > len(x) + RATE * 0.05, f"room tail {len(room) - len(x)}")
        airy = render_mix(x, RATE, {"breath": 0.8})
        check("V3 mix chain", _band(airy, 6000, 10000) > 3 * _band(x, 6000, 10000) + 1,
              "breath adds no air")
        loud = render_mix(x, RATE, {"tract": 0.2, "warmth": 1.0, "smoothness": 0.0,
                                    "resonance": 1.0, "breath": 1.0})
        check("V3 mix chain", float(np.max(np.abs(loud))) <= 0.97 + 1e-6, "clips")
        start = time.time()
        render_mix(x, RATE, {"tract": 0.3, "warmth": 0.7, "smoothness": 0.7,
                             "resonance": 0.5, "breath": 0.3})
        took = time.time() - start
        check("V3 mix chain", took < 0.5, f"3 s line took {took:.2f} s")
        with tempfile.TemporaryDirectory() as d:
            write_wav(Path(d) / "in.wav", x, RATE)
            seconds = mix_file(Path(d) / "in.wav", Path(d) / "out.wav", {"tract": 0.7})
            back, rate = read_wav(Path(d) / "out.wav")
            check("V3 mix chain", rate == RATE and abs(seconds - len(back) / RATE) < 1e-3
                  and len(back) > 0, "wav round trip")

        # V4 genome
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "voice_lab.json"
            lab = VoiceLab.load(path)
            lab.set_gender("female")
            lab.set_gene("warmth", 0.7)
            import random
            variants = lab.breed(4, rng=random.Random(3))
            check("V4 genome", len(variants) == 4 and len({tuple(v.items()) for v in variants}) == 4
                  and all(0 <= v[k] <= 1 for v in variants for k in GENES),
                  f"variants {variants}")
            lab.keep(variants[2])
            check("V4 genome", lab.generation == 1 and len(lab.lineage) == 1
                  and lab.genes == {**lab.genes, **variants[2]}, "keep")
            check("V4 genome", lab.undo() and lab.genes["warmth"] == 0.7 and lab.generation == 0,
                  f"undo: {lab.genes}")
            lab.keep(variants[0])
            lab.reset()
            check("V4 genome", lab.gender == "female" and lab.genes["warmth"] == 0.5
                  and lab.voice_name is None, "reset")
            lab.set_voice_name("en-us-x-iol-local")
            again = VoiceLab.load(path)
            check("V4 genome", again.to_dict() == lab.to_dict(), "reload differs")

        # V5 runtime
        self._runtime(check)

        # V6 on the phone
        self._phone(check)

        # V7 the app
        self._app(check)

        if failed:
            self.fail("Bug roster:\n  " + "\n  ".join(failed))

    # ------------------------------------------------------------------ parts
    def _gender_talk(self, check):
        from tests.test_map_in_app import _companion
        with tempfile.TemporaryDirectory() as root:
            ai, _ = _companion(root)
            try:
                say = lambda t: ai.compose_reply(ai.process_input(t))  # noqa: E731
                reply = say("are you a boy or a girl")
                check("V1 gender", "call me it" in reply, f"no gender: {reply!r}")
                ai.map_talk.gender = "male"
                reply = say("what's your gender")
                check("V1 gender", reply.startswith("I'm male"), f"male: {reply!r}")
                reply = say("what pronouns do you use")
                check("V1 gender", "call me he" in reply, f"pronouns: {reply!r}")
            finally:
                ai.shutdown()

    def _runtime(self, check):
        from engine.offline_ai_audio_engine import MockAudioEngine
        from engine.offline_ai_runtime import OfflineAIRuntime
        rt = OfflineAIRuntime.__new__(OfflineAIRuntime)
        rt.ai = None
        rt.audio = MockAudioEngine()
        rt.birth_voice = {"pitch": 0.5, "rate": 0.5, "timbre": 0.3}
        rt.name_store = None
        with tempfile.TemporaryDirectory() as d:
            lab = VoiceLab.load(Path(d) / "voice_lab.json")
            lab.set_gender("male")
            lab.set_voice_name("voice-b")
            rt.set_voice_lab(lab, admin=False)
            plain = rt._voice_params()
            check("V5 runtime", rt.voice_lab is None and plain.mix is None,
                  "a non-admin account got the lab")
            rt.set_voice_lab(lab, admin=True)
            params = rt._voice_params()
            check("V5 runtime", params.mix is not None and params.mix["tract"] < 0.5,
                  f"admin params {params}")
            check("V5 runtime", getattr(rt.audio, "voice_choice", None) == "voice-b",
                  "phone voice not passed on")
            before = dict(lab.genes)
            spoke = rt.preview_voice("testing", genes={**lab.genes, "breath": 0.6})
            sent = getattr(rt.audio, "last_params", None)
            check("V5 runtime", spoke and sent is not None and sent.mix["breath"] == 0.6
                  and lab.genes == before, f"preview {sent}")
            lab.enabled = False
            rt.apply_voice_lab()
            off = rt._voice_params()
            check("V5 runtime", off.mix is None and getattr(rt.audio, "voice_choice", 1) is None
                  and (off.pitch, off.rate) == (plain.pitch, plain.rate),
                  f"lab off: {off}, plain {plain}")
            lab.enabled = True
            lines = rt.voice_status()
            check("V5 runtime", lines[0].startswith("Birth voice") and
                  any("Gender: male" in t for t in lines), f"{lines}")

    def _phone(self, check):
        from kivy.clock import Clock
        import engine.offline_ai_audio_engine as m

        tone = _tone(1.0)

        class Bundle:
            def putString(self, *a): pass
            def putFloat(self, *a): pass

        class File:
            def __init__(self, path): self.path = path

        class Player:
            made = []

            def __init__(self):
                self.polls, self.path, self.released = 0, None, False
                Player.made.append(self)
            def setAudioAttributes(self, a): pass
            def setDataSource(self, p): self.path = p
            def prepare(self): pass
            def start(self): pass
            def isPlaying(self):
                self.polls += 1
                return self.polls < 3
            def stop(self): pass
            def release(self): self.released = True

        def autoclass(name):
            if name == "java.io.File":
                return File
            if name == "android.media.MediaPlayer":
                return Player
            raise RuntimeError(name)

        class Activity:
            class mActivity:
                @staticmethod
                def getCacheDir():
                    class D:
                        @staticmethod
                        def getAbsolutePath(): return cache
                    return D

        class TTS:
            def __init__(self, engine, fail=False):
                self.engine, self.fail, self.spoken, self.files = engine, fail, [], []
            def setPitch(self, p): self.pitch = p
            def setSpeechRate(self, r): self.rate = r
            def isSpeaking(self): return False
            def speak(self, text, mode, bundle, uid):
                self.spoken.append(text)
                Clock.schedule_once(lambda dt: self.engine._utterance_done(uid), 0.05)
                return 0
            def synthesizeToFile(self, text, bundle, file, uid):
                if self.fail:
                    return -1
                write_wav(file.path, tone, RATE)
                self.files.append(file.path)
                Clock.schedule_once(lambda dt: self.engine._utterance_done(uid), 0.05)
                return 0

        def run(engine, params):
            done = []
            # Kivy times a new event from the clock's last tick; after a long suite
            # that tick is stale and the 7 s write watchdog would fire at once.
            Clock.tick()
            engine.speak("hello there", params, on_complete=lambda: done.append(1))
            end = time.time() + 5
            while time.time() < end and not done:
                Clock.tick()
                time.sleep(0.02)
            for _ in range(10):       # anything late would show as a second finish
                Clock.tick()
                time.sleep(0.02)
            return done

        cache = tempfile.mkdtemp()
        patches = [mock.patch.object(m, name, value, create=True) for name, value in (
            ("run_on_ui_thread", lambda f: f), ("Bundle", Bundle), ("JavaString", str),
            ("autoclass", autoclass), ("PythonActivity", Activity))]
        for p in patches:
            p.start()
        try:
            engine = m.AndroidTTSEngine()
            engine._state = m.AudioEngineState.READY
            engine._tts = TTS(engine)
            mix = plan_voice({"tract": 0.8, "warmth": 0.7}, "unset").mix
            done = run(engine, m.VoiceParams(pitch=0.9, rate=0.8, mix=mix))
            player = Player.made[-1] if Player.made else None
            check("V6 on the phone", done == [1] and engine.mixed_lines == 1,
                  f"finished {done}, mixed {engine.mixed_lines}")
            check("V6 on the phone", player is not None and player.released
                  and "agora_mixed_" in (player.path or ""), "player")
            check("V6 on the phone", os.listdir(cache) == [], f"left files {os.listdir(cache)}")
            check("V6 on the phone", engine._tts.spoken == [], "spoke plainly too")

            engine._tts = TTS(engine, fail=True)
            done = run(engine, m.VoiceParams(pitch=0.9, rate=0.8, mix=mix))
            check("V6 on the phone", done == [1] and engine._tts.spoken == ["hello there"],
                  f"fallback finished {done}, spoke {engine._tts.spoken}")
        finally:
            for p in patches:
                p.stop()

    def _app(self, check):
        from kivy.app import App
        from kivy.uix.screenmanager import Screen, ScreenManager
        from app.ui.screens import platform_home
        from app.ui.screens.voice_lab import VoiceLabScreen
        from engine.agora_log_export import build_interaction_log
        from engine.offline_ai_audio_engine import MockAudioEngine
        from engine.offline_ai_runtime import OfflineAIRuntime

        manager = ScreenManager()
        for name in set(platform_home.EXPLORE_SCREENS.values()):
            manager.add_widget(Screen(name=name))
        rt = OfflineAIRuntime.__new__(OfflineAIRuntime)
        rt.ai = None
        rt.audio = MockAudioEngine()
        rt.birth_voice = {"pitch": 0.5, "rate": 0.5, "timbre": 0.3}
        rt.name_store = None
        rt.ai_name = "Poedex"
        d = tempfile.mkdtemp()
        lab = VoiceLab.load(Path(d) / "voice_lab.json")
        rt.set_voice_lab(lab, admin=True)

        class Stub:
            screen_manager = manager
            ai_instance = object()
            ai_runtime = rt
            admin = True

            def is_admin_account(self):
                return Stub.admin

        real = App.get_running_app
        App.get_running_app = staticmethod(lambda: Stub())
        try:
            def cards():
                home = platform_home.PlatformHomeScreen.__new__(platform_home.PlatformHomeScreen)
                Screen.__init__(home)
                home.public_handle, home.is_ai_purchased = "Sir", True
                home._build_ui()
                found = []

                def walk(w):
                    for c in w.children:
                        if isinstance(c, platform_home.TapCard):
                            found.append(c)
                        walk(c)
                walk(home)
                return found, home

            found, _ = cards()
            labs = [c for c in found if any(getattr(k, "text", "") == "Voice Lab" for k in c.children)]
            check("V7 the app", len(labs) == 1, f"admin sees {len(labs)} Voice Lab cards")
            if labs:
                labs[0].dispatch("on_release")
                check("V7 the app", manager.current == "voice_lab", f"opened {manager.current}")
            Stub.admin = False
            found, _ = cards()
            check("V7 the app", not any(any(getattr(k, "text", "") == "Voice Lab" for k in c.children)
                                        for c in found), "a non-admin sees the Voice Lab")
            Stub.admin = True

            page = VoiceLabScreen(name="voice_lab_page")
            page.refresh()
            texts = []

            def walk(w):
                texts.append(getattr(w, "text", ""))
                for c in w.children:
                    walk(c)
            walk(page)
            check("V7 the app", "Female" in texts and "Breed 4" in texts
                  and any(t.startswith("tract ") for t in texts), "page controls missing")
            page.choose_gender("female")
            page.breed()
            page.keep(1)
            check("V7 the app", lab.gender == "female" and lab.generation == 1
                  and VoiceLab.load(lab.path).gender == "female", "page actions")
            check("V7 the app", page.play(), "page play")
            Stub.admin = False
            page.refresh()
            texts = []
            walk(page)
            check("V7 the app", "Breed 4" not in texts, "a non-admin gets the controls")
        finally:
            App.get_running_app = real
        source = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
        check("V7 the app", "(name='voice_lab')" in source and "set_voice_lab(" in source,
              "lab not wired into the app")
        text = build_interaction_log(d, voice=rt.voice_status())
        check("V7 the app", "6. Voice at export" in text and "Gender: female" in text,
              "no voice section in the log")


if __name__ == "__main__":
    unittest.main()
