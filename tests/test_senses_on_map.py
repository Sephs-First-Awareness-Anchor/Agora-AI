"""The senses on the concept map: one combined check with a bug roster.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Dec 11 plan, second part: bring sight and hearing onto the map, voices only with
their own consent, never a recording. This checks it through the app's own path
(the runtime's camera and ear readings, process_input, compose_reply):

  S1 the probe          - the senses probe (engine/language_exam.py) passes in full, and
                          its first run is on record
  S2 through the app    - a turn carrying what the camera and ear delivered is answered
                          from the map: "What do you hear?", "Was it loud?", "What do you
                          see?"
  S3 nothing raw kept   - the runtime hands on only a kind of sound, a loudness and
                          whether it had a beat; the journal holds words and counts, no
                          sound, picture, features or loudness numbers
  S4 voices stay unknown - "Who is talking?" never names anyone
  S5 kept across restart - what was heard is still known when the companion starts again
  S6 the rest untouched  - talk about things still reasons on the map, and other talk
                          ("My dog Deeni loves the park") is not taken by the senses
"""
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from engine.offline_ai_runtime import OfflineAIRuntime
from tests.test_map_in_app import _companion

ROOT = Path(__file__).resolve().parent.parent
SCENE = {"objects": ["red thing", "movement"], "source": "camera", "sounds": ["music"],
         "sound": {"kind": "music_like", "loudness": 0.31, "rhythm": True}}


def _say(ai, text: str, scene=None) -> str:
    analysis = ai.process_input(text, visual_context=scene)
    return ai.compose_reply(analysis)


class TestSensesOnMap(unittest.TestCase):
    def test_senses_on_map_bug_roster(self):
        bugs = []

        # S1 the probe
        from engine.language_exam import sense_probe
        from tools.run_stage4 import FIRST_RUNS
        with tempfile.TemporaryDirectory() as tmp:
            r = sense_probe(tmp)
        if r["right"] < r["asks"]:
            missed = [f"{x['said']} -> {x['reply']}" for x in r["log"] if not x["right"]]
            bugs.append(f"S1 probe {r['right']}/{r['asks']}: {missed}")
        if FIRST_RUNS.get("sense_probe", {}).get("right") != 19:
            bugs.append("S1 first run of the senses probe not on record")

        # S3 (runtime half): only words and two plain readings leave the ear
        reading = SimpleNamespace(kind="music_like", loudness=0.31, rhythm="t3",
                                  features=[0.31] * 20, labels={"music_like": 0.9},
                                  word="music")
        ear = SimpleNamespace(recent_sound=lambda: reading, last_reading=reading,
                              last_heard_at=time.time())
        stub = SimpleNamespace(_visual_genome=lambda: {"focus": 0.5},
                               scene=SimpleNamespace(recent_percepts=lambda focus: ["red thing"]),
                               _hearing=lambda: ear)
        ctx = OfflineAIRuntime._visual_context(stub)
        if ctx.get("sound") != {"kind": "music_like", "loudness": 0.31, "rhythm": True}:
            bugs.append(f"S3 runtime hands on more or less than the plain reading: {ctx}")

        with tempfile.TemporaryDirectory() as root:
            ai, committed = _companion(root)
            try:
                if getattr(ai, "map_talk", None) is None:
                    bugs.append("S2 no map talk on the companion")
                else:
                    # S2 through the app
                    reply = _say(ai, "What do you hear?", SCENE)
                    if "music" not in reply or "loud" not in reply:
                        bugs.append(f"S2 hearing not answered from the map: {reply!r}")
                    reply = _say(ai, "Was it loud?", SCENE)
                    if not reply.startswith("Yes"):
                        bugs.append(f"S2 'was it loud' not answered: {reply!r}")
                    reply = _say(ai, "What do you see?", SCENE)
                    if "red" not in reply or "moving" not in reply:
                        bugs.append(f"S2 sight not answered from the map: {reply!r}")
                    # S4 voices stay unknown
                    talk = dict(SCENE, sound={"kind": "speech_like", "loudness": 0.1,
                                              "rhythm": False}, sounds=["talking"])
                    reply = _say(ai, "Who is talking?", talk)
                    if "don't know whose voice" not in reply:
                        bugs.append(f"S4 'who is talking' answered as if it knew: {reply!r}")
                    # S6 the rest untouched
                    before = ai.map_talk.last_turn
                    reply = _say(ai, "My dog Deeni loves the park", talk)
                    if ai.map_talk.last_turn != before or "deeni" in ai.map_talk.L.coined:
                        bugs.append(f"S6 the senses took other talk: {reply!r}")
                    reply = _say(ai, "Would a cup break if I dropped it?", talk)
                    if "porcelain" not in reply:
                        bugs.append(f"S6 map talk about things lost: {reply!r}")
                    # S3 (journal half): words and counts only
                    path = Path(root) / "map-01" / "map" / "journal.json"
                    ops = json.loads(path.read_text(encoding="utf-8"))["ops"]
                    sensed = [o for o in ops if o[0] == "sensed"]
                    if not sensed:
                        bugs.append("S3 nothing sensed was journaled")
                    for o in sensed:
                        extra = set(o[2]) - {"what", "say", "loud", "beat", "t"}
                        if extra or o[2].get("loud") not in (None, "loud", "soft", "medium"):
                            bugs.append(f"S3 journal keeps more than words: {o}")
                    text = path.read_text(encoding="utf-8")
                    if "0.31" in text or "features" in text or "labels" in text:
                        bugs.append("S3 journal holds raw readings")
            finally:
                ai.shutdown()
            if not any(b.startswith("S2 no map") for b in bugs):
                ai, _ = _companion(root, committed)
                try:
                    # S5 kept across restart
                    reply = _say(ai, "Have you heard music before?")
                    if "once" not in reply:
                        bugs.append(f"S5 what was heard is lost after a restart: {reply!r}")
                finally:
                    ai.shutdown()

        self.assertEqual(bugs, [], "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
