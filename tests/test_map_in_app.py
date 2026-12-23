"""The concept map in the app: one combined check with a bug roster.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Dec 11 plan: put the map into the app, then bring the senses onto it. This checks
the first part through the app's own path (process_input, then compose_reply):

  A1 map talk answered  - "Would a cup break if I dropped it?" is answered by reasoning on
                          the map, with its reasons
  A2 other talk left    - "My dog Deeni loves the garden today" is not taken by the map (no
                          new word "deeni" for a thing); the rest of the app answers it
  A3 kept across restart - a word taught in talk ("a blicket is a glass jug") is still
                          known when the companion starts again
  A4 packed in the app  - the map file is in the app build (buildozer takes .txt files)
"""
import tempfile
import unittest
from pathlib import Path

from engine.agora_birth import BirthStore, select_birth
from engine.offline_ai_core import OfflineAI
from engine.offline_ai_expression import OnboardingProfile
from tests.test_unified_birth import sample_pronunciation

ROOT = Path(__file__).resolve().parent.parent


def _companion(root: str, committed=None):
    birth = OnboardingProfile(user_name="Tester", ai_name="Sunni", favorite_color="green",
                              mode="extrovert")
    if committed is None:
        acoustic = sample_pronunciation()
        decision = select_birth("Sunni", "extrovert", color="green", dob="July 31",
                                ai_pronunciation=acoustic["ai_pronunciation"],
                                user_enrollment_complete=True)
        committed = BirthStore(Path(root) / "map-01").commit(decision)
    birth.birth_record = committed
    ai = OfflineAI(account_id="map-01", serial_code="AGORA-MAP-01", storage_dir=root,
                   onboarding_profile=birth)
    return ai, committed


def _say(ai, text: str) -> str:
    analysis = ai.process_input(text)
    return ai.compose_reply(analysis)


class TestMapInApp(unittest.TestCase):
    def test_map_in_app_bug_roster(self):
        bugs = []
        with tempfile.TemporaryDirectory() as root:
            ai, committed = _companion(root)
            try:
                if getattr(ai, "map_talk", None) is None:
                    bugs.append("A1 no map talk on the companion")
                else:
                    # A1 map talk answered
                    reply = _say(ai, "Would a cup break if I dropped it?")
                    if "porcelain" not in reply or not reply.startswith("Yes"):
                        bugs.append(f"A1 not answered from the map: {reply!r}")
                    # A2 other talk left
                    before = ai.map_talk.last_turn
                    reply = _say(ai, "My dog Deeni loves the garden today")
                    if ai.map_talk.last_turn != before or "deeni" in ai.map_talk.L.coined:
                        bugs.append(f"A2 the map took other talk: {reply!r}")
                    if not reply.strip():
                        bugs.append("A2 no reply to other talk")
                    # A3 kept across restart (first half)
                    reply = _say(ai, "A blicket is a glass jug.")
                    if "blicket" not in reply:
                        bugs.append(f"A3 blicket not learned: {reply!r}")
            finally:
                ai.shutdown()
            if not bugs:
                ai, _ = _companion(root, committed)
                try:
                    reply = _say(ai, "Would a blicket break if I hit it?")
                    if "glass" not in reply:
                        bugs.append(f"A3 blicket lost after a restart: {reply!r}")
                finally:
                    ai.shutdown()

        # A4 packed in the app
        spec = (ROOT / "buildozer.spec").read_text(encoding="utf-8")
        exts = next((l.split("=", 1)[1] for l in spec.splitlines()
                     if l.startswith("source.include_exts")), "")
        if "txt" not in [e.strip() for e in exts.split(",")]:
            bugs.append("A4 buildozer leaves out .txt, so the map file is not in the app")
        if not (ROOT / "engine" / "data" / "starting_map.txt").exists():
            bugs.append("A4 map file missing")

        self.assertEqual(bugs, [], "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
