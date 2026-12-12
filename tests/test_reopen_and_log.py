"""
Agora AI - reopening, safe saves, log export and update signing
================================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

One combined check (Dec 12 phone test: the app crashed when reopened after a
session, logs could not be shared, and each update needed an uninstall).
The full reopen in the real app is in tests/meet_flow_check.py (R1 to R5).

Bug roster:
  L1 safe save        a save stopped halfway keeps the previous copy whole
  L2 journal cut      a journal line cut off by a crash is skipped, not fatal
  L3 log export       the log holds the conversation, crash records and the
                      map journal, and no recording or picture data
  L4 camera lost      a camera Android took away is closed and opened again
  L5 one signing key  every CI build signs with the committed debug key and
                      a versionCode above every earlier build's
"""

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.agora_safe_files import write_json, read_json_lines  # noqa: E402
from engine.agora_log_export import build_interaction_log  # noqa: E402
from engine import offline_ai_vision_capture as vc  # noqa: E402


class FakeCamera:
    def __init__(self):
        self.state = vc.CameraState.READY
        self.opened = 0
        self.stopped = 0

    def start_preview(self):
        self.opened += 1
        self.state = vc.CameraState.PREVIEW
        return True

    def stop_preview(self):
        self.stopped += 1
        self.state = vc.CameraState.READY


class ReopenAndLogTest(unittest.TestCase):
    def test_roster(self):
        failed = []

        def check(name, ok, detail=""):
            if not ok:
                failed.append(f"{name}: {detail}")

        tmp = Path(tempfile.mkdtemp(prefix="agora-reopen-"))

        # L1 safe save: json.dump dies halfway through the new copy.
        state = tmp / "state.json"
        write_json(state, {"words": ["table", "chair"]}, indent=2)
        real_dump = json.dump

        def dies_halfway(obj, f, **kw):
            f.write('{"words": ["tab')
            raise OSError("killed while saving")
        with mock.patch("engine.agora_safe_files.json.dump", dies_halfway):
            try:
                write_json(state, {"words": ["new"]})
            except OSError:
                pass
        try:
            kept = json.loads(state.read_text())
            check("L1 safe save", kept == {"words": ["table", "chair"]}, f"kept {kept}")
        except ValueError as e:
            check("L1 safe save", False, f"old copy unreadable: {e}")
        leftovers = [p.name for p in tmp.iterdir() if p.name.endswith(".tmp")]
        check("L1 safe save", not leftovers, f"half copies left: {leftovers}")
        self.assertIs(json.dump, real_dump)

        # L2 journal cut: the last turn was cut off mid-line.
        acct = tmp / "home" / "ai_data" / "user_abc"
        acct.mkdir(parents=True)
        turns = [{"session_id": "s1", "turn_id": 1, "timestamp": "2026-12-12T09:00:00",
                  "user_input": "my dog Deeni loves the park",
                  "ai_response": "Deeni! I'll remember that's your dog.", "intent": "CONNECT"},
                 {"session_id": "s2", "turn_id": 1, "timestamp": "2026-12-12T10:00:00",
                  "user_input": "hi again", "ai_response": "Hi Sunni!", "intent": "CONNECT"}]
        with open(acct / "event_journal.jsonl", "w") as f:
            for t in turns:
                f.write(json.dumps(t) + "\n")
            f.write('{"session_id": "s2", "turn_id": 2, "user_inp')
        read = read_json_lines(acct / "event_journal.jsonl")
        check("L2 journal cut", len(read) == 2, f"read {len(read)} turns")
        from engine.offline_ai_system import JournalManager
        jm = JournalManager(str(tmp / "home" / "ai_data"), "user_abc")
        check("L2 journal cut", len(jm.get_session_entries("s2")) == 1,
              "the session's whole turns were lost to one cut line")

        # L3 log export.
        (acct / "map").mkdir()
        write_json(acct / "map" / "journal.json",
                   {"version": 1, "ops": [{"op": "add", "c": "seen_table"}]})
        crash_dir = tmp / "early"
        crash_dir.mkdir()
        (crash_dir / "native_crash_log.txt").write_text(
            "--- launch 2026-12-12\nFatal Python error: Segmentation fault\n")
        text = build_interaction_log(tmp / "home", ai_name="Poedex", user_name="Sunni",
                                     crash_dirs=[crash_dir])
        for want in ("Sunni: my dog Deeni loves the park",
                     "Poedex: Deeni! I'll remember that's your dog.",
                     "Sunni: hi again", "Segmentation fault", "seen_table",
                     "-- session s1 --", "-- session s2 --"):
            check("L3 log export", want in text, f"missing {want!r}")
        for banned in ("pcm", "wav", "jpeg", "mfcc", "embedding"):
            check("L3 log export", banned not in text.lower(), f"holds {banned!r}")

        # L4 camera lost: Android disconnects the camera; the next start reopens it.
        capture = vc.VisionCapture.__new__(vc.VisionCapture)
        capture.camera = FakeCamera()
        capture._active = False
        capture.start()
        capture.camera.state = vc.CameraState.ERROR      # disconnected
        check("L4 camera lost", not capture.is_active(), "a lost camera reads as active")
        capture.start()
        check("L4 camera lost", capture.camera.opened == 2 and capture.camera.stopped == 1
              and capture.is_active(),
              f"opened {capture.camera.opened}, closed {capture.camera.stopped}")
        android_cam = vc.AndroidCameraCapture.__new__(vc.AndroidCameraCapture)
        closed = []
        android_cam._capture_session = object()
        android_cam._camera_device = object()
        android_cam.state = vc.CameraState.PREVIEW
        android_cam._on_camera_disconnected(mock.Mock(close=lambda: closed.append(1)))
        check("L4 camera lost", closed and android_cam._camera_device is None
              and android_cam.state == vc.CameraState.ERROR,
              "a disconnected camera device was left open")

        # L5 one signing key.
        workflow = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text()
        check("L5 one signing key", (ROOT / "ci" / "debug.keystore").exists(),
              "no committed debug key")
        check("L5 one signing key", "cp ci/debug.keystore ~/.android/debug.keystore" in workflow,
              "the build does not install the committed key")
        check("L5 one signing key", "apksigner" in workflow and "test \"$WANT\" = \"$GOT\"" in workflow,
              "the build does not check the APK's key")
        base = re.search(r"CODE=\$\(\((\d+) \+ GITHUB_RUN_NUMBER\)\)", workflow)
        check("L5 one signing key", base and int(base.group(1)) > 102610101,
              "versionCode not above the earlier builds' 102610101")
        check("L5 one signing key", base and int(base.group(1)) + 100000 < 2100000000,
              "versionCode near Android's ceiling")

        if failed:
            self.fail("Reopen and log roster:\n" + "\n".join(failed))


if __name__ == "__main__":
    unittest.main()
