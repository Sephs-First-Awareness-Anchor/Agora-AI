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

Sir's next ask the same day: keep parts of what is seen and heard, not recordings, so
Agora can bring a table or a sound to mind, and let those understandings grow:

  G1 the gist probe     - the gist probe (engine/language_exam.py) passes in full, and its
                          first run is on record
  G2 parts, not records - the gist file holds averages, spreads and counts only; with a
                          face in view no layout is kept; talking keeps loudness and pace
                          only (no pitch, tone or notes: those make a voice someone's)
  G3 through the app    - a frame and a sound's features through process_input become a
                          picture Agora brings to mind ("What does the table look like?")
  G4 growth             - one odd reading makes no new kind, two alike do; talking never
                          splits into kinds (that would be telling voices apart)
  G5 in thought         - a thought that lights up a concept takes its sensed qualities
                          into its picture (stage 3 imagery)
  G6 a musician's ear   - a musically inclined Agora tells apart music an ordinary one
                          hears as the same, describes it without contradicting itself,
                          and the app gives each companion the eye and ear its
                          specialization makes (gains, and its focus: a guardian's alarms)
  G7 one map            - the map probe passes in full (an unseen thing pictured from the
                          general kind above it, and never from the most general kinds;
                          finer kinds of sights; what is seen and heard together linked),
                          its first run is on record, a thought about the radio brings
                          music and loudness to mind, and talking is never tied to a sight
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
        if set(ctx.get("sound", {})) != {"kind", "loudness", "rhythm", "features"} or \
                ctx["sound"]["rhythm"] is not True or len(ctx["sound"]["features"]) != 20:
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
                    if "0.31" in text or "features" in text or "labels" in text or "layout" in text:
                        bugs.append("S3 journal holds raw readings")
                    # G3 through the app
                    frame = {"brightness": 0.3, "rgb": [120, 80, 40], "faces": 0,
                             "layout": [0.45] * 24 + [0.15] * 24}
                    _say(ai, "Okay", dict(SCENE, objects=["table"], frame=frame))
                    reply = _say(ai, "What does the table look like?")
                    if "brown" not in reply or "darker at the bottom" not in reply:
                        bugs.append(f"G3 the table not brought to mind: {reply!r}")
                    # G2 parts, not records
                    gpath = Path(root) / "map-01" / "map" / "gist.json"
                    gists = json.loads(gpath.read_text(encoding="utf-8"))["gists"]
                    for c, gd in gists.items():
                        if set(gd) != {"sense", "n", "mean", "m2"}:
                            bugs.append(f"G2 gist {c} keeps more than averages: {sorted(gd)}")
                    talk_keys = set(gists.get("talking_s", {}).get("mean", {}))
                    if talk_keys - {"loudness", "pace"}:
                        bugs.append(f"G2 talking keeps voice features: {sorted(talk_keys)}")
            finally:
                ai.shutdown()
            if not any(b.startswith("S2 no map") for b in bugs):
                ai, _ = _companion(root, committed)
                try:
                    # S5 kept across restart
                    reply = _say(ai, "Have you heard music before?")
                    if "twice" not in reply:   # music in S2 and again with the table
                        bugs.append(f"S5 what was heard is lost after a restart: {reply!r}")
                finally:
                    ai.shutdown()

        # G1 the gist probe
        from engine.language_exam import GIST_PROBE
        with tempfile.TemporaryDirectory() as tmp:
            r = sense_probe(tmp, GIST_PROBE)
        if r["right"] < r["asks"]:
            missed = [f"{x['said']} -> {x['reply']}" for x in r["log"] if not x["right"]]
            bugs.append(f"G1 gist probe {r['right']}/{r['asks']}: {missed}")
        if FIRST_RUNS.get("gist_probe", {}).get("right") != 17:
            bugs.append("G1 first run of the gist probe not on record")

        # G2 (faces) and G4 growth, on a bare map
        from engine.agora_gist import sight_features
        from engine.agora_map_talk import MapTalk
        from engine.language_exam import SLOW, ROCK, TALK, _sound
        if any(k.startswith("layout") for k in sight_features(
                {"brightness": 0.5, "rgb": [1, 2, 3], "layout": [0.5] * 48, "faces": 1})):
            bugs.append("G2 a frame with a face in view keeps its layout")
        with tempfile.TemporaryDirectory() as tmp:
            mt = MapTalk(tmp)
            clock = {"t": 0.0}
            mt._clock = lambda: clock["t"]
            for i, spec in enumerate([ROCK, ROCK, ROCK, SLOW]):
                clock["t"] = 100.0 * (i + 1)
                mt.observe(sound=_sound(**spec))
            if [c for c in mt.L.g.concepts if c.startswith("music_s_")]:
                bugs.append("G4 one odd reading already made a new kind")
            clock["t"] = 600.0
            mt.observe(sound=_sound(**SLOW, jitter=0.005))
            if not [c for c in mt.L.g.concepts if c.startswith("music_s_")]:
                bugs.append("G4 two alike odd readings made no new kind")
            for i in range(6):
                clock["t"] = 700.0 + 100 * i
                spec = dict(TALK, rms=0.02 + 0.1 * (i % 2), centroid=500 + 3000 * (i % 2))
                mt.observe(sound=_sound(**spec))
            if [c for c in mt.L.g.concepts if c.startswith("talking_s_")]:
                bugs.append("G4 talking split into kinds (voices told apart)")
            # G5 in thought
            from engine.agora_thought import Thinker
            from engine.concept_methods import Question
            from engine.map_exams import trained_applicator
            from engine.transient import Mind
            g = mt.L.g
            g.concepts["music_s"].dims["loudness"] = 0.8
            t = Thinker(g, trained_applicator(), Mind(), write_back=False)
            pic = t.picture(Question("inherit", "music_s", "has_property", "calm"))
            if "loud" not in pic:
                bugs.append("G5 a thought about music does not bring its loudness to mind")

        # G6 a musician's ear
        near = dict(ROCK, rms=0.22, onset=0.16, centroid=1900, peak=(2, 9))
        for musical in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                mt = MapTalk(tmp, keen={"audio": 1.3, "focus": ["music_s"]} if musical else
                             {"audio": 1.1})
                clock = {"t": 0.0}
                mt._clock = lambda: clock["t"]
                for i, spec in enumerate([ROCK, ROCK, ROCK, near, near]):
                    clock["t"] = 100.0 * (i + 1)
                    mt.observe(sound=_sound(**spec))
                subs = [c for c in mt.L.g.concepts if c.startswith("music_s_")]
                if bool(subs) != musical:
                    bugs.append(f"G6 musical={musical} grew kinds {subs}")
                if musical:
                    heard = mt.answer("What do you hear?")
                    if "soft kind" in heard and "It's loud" in heard:
                        bugs.append(f"G6 contradicts itself: {heard}")
        src = (ROOT / "engine" / "offline_ai_core.py").read_text()
        if "keen=keen" not in src.split("MapTalk(", 1)[-1][:200]:
            bugs.append("G6 the app does not give a musician companion the keener ear")

        # G6 (other focuses): a guardian is keener about alarms, not about music
        with tempfile.TemporaryDirectory() as tmp:
            mt = MapTalk(tmp, keen={"audio": 1.1, "focus": ["alarm_s"]})
            mt._language()
            sm = mt.senses
            if not (sm._keenness("alarm_s")[1] == 2 and sm._keenness("music_s")[1] == 3):
                bugs.append("G6 a guardian's focus on alarms is not keener than on music")

        # G7 one map
        from engine.agora_thought import Thinker
        from engine.concept_methods import Question
        from engine.language_exam import MAP_PROBE
        from engine.map_exams import trained_applicator
        from engine.transient import Mind
        with tempfile.TemporaryDirectory() as tmp:
            r = sense_probe(tmp, MAP_PROBE)
            if r["right"] < r["asks"]:
                missed = [f"{x['said']} -> {x['reply']}" for x in r["log"] if not x["right"]]
                bugs.append(f"G7 map probe {r['right']}/{r['asks']}: {missed}")
            mt = MapTalk(tmp)
            mt._language()
            g = mt.L.g
            pic = Thinker(g, trained_applicator(), Mind(), write_back=False).picture(
                Question("inherit", "seen_radio", "has_property", "calm"))
            if "music_s" not in pic or "loud" not in pic:
                bugs.append("G7 a thought about the radio does not bring its music to mind")
            if g.edge("seen_table", "sounds_like", "talking_s"):
                bugs.append("G7 talking was tied to a sight")
        if FIRST_RUNS.get("map_probe", {}).get("right") != 18:
            bugs.append("G7 first run of the map probe not on record")

        self.assertEqual(bugs, [], "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
