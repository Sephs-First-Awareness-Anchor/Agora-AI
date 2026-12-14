"""
Agora AI - interaction log export
=================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Gathers everything an owner may want to share about how their companion has
been doing into one plain text file:

1. The conversation, turn by turn, as it was said and answered.
2. Any crash records (errors the app caught, and native faults that closed it).
3. The full event journal (every turn's details, one JSON line each).
4. What the concept map learned (its own journal of additions and links).
5. The senses at export: how the camera and microphone are doing (states and counts).

It holds only text the companion already keeps. No recordings, pictures or
voice features are kept anywhere, so none can be exported.

On Android the file is saved to Downloads/Agora, where the Files app and any
share target can reach it, and the share sheet opens with it. Elsewhere it is
written to an ``exports`` folder beside the companion's data.
"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Optional

from .agora_safe_files import read_json_lines

logger = logging.getLogger(__name__)

CRASH_LOGS = ("crash_log.txt", "native_crash_log.txt")
RULE = "=" * 64


def _build_info() -> dict:
    """Which build this is (written by the CI build), if known."""
    path = Path(__file__).resolve().parent.parent / "app" / "build_info.json"
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _account_dirs(storage_path: Path) -> List[Path]:
    root = storage_path / "ai_data"
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir()
                  if p.is_dir() and (p / "event_journal.jsonl").exists())


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def build_interaction_log(storage_path, ai_name: str = "", user_name: str = "",
                          crash_dirs: Iterable = (), senses: Iterable = (),
                          voice: Iterable = ()) -> str:
    """Return the full interaction log as one text document."""
    storage_path = Path(storage_path)
    ai_label = ai_name or "Agora"
    you = user_name or "You"
    info = _build_info()
    out = [
        "Agora interaction log",
        f"Exported: {datetime.now().isoformat(timespec='seconds')}",
        f"Companion: {ai_label}",
    ]
    if info:
        out.append("Build: " + ", ".join(f"{k} {v}" for k, v in sorted(info.items())))
    out.append("Holds text only: no recordings, pictures or voice features are kept or exported.")

    accounts = _account_dirs(storage_path)
    turns_total = 0
    for acct in accounts:
        entries = read_json_lines(acct / "event_journal.jsonl")
        turns_total += len(entries)
        out += ["", RULE, f"1. Conversation ({len(entries)} turns)", RULE]
        session = None
        for e in entries:
            if e.get("session_id") != session:
                session = e.get("session_id")
                out.append(f"\n-- session {session} --")
            when = str(e.get("timestamp", ""))[:19].replace("T", " ")
            out.append(f"[{when}] {you}: {e.get('user_input', '')}")
            reply = e.get("ai_response", "")
            intent = e.get("intent")
            out.append(f"[{when}] {ai_label}: {reply}" + (f"   ({intent})" if intent else ""))

    seen = set()
    crash_text = []
    for d in [storage_path, *crash_dirs]:
        for name in CRASH_LOGS:
            path = Path(d) / name
            key = str(path.resolve()) if path.exists() else None
            if key and key not in seen:
                seen.add(key)
                text = _read_text(path).strip()
                if text:
                    crash_text += [f"\n-- {name} --", text]
    out += ["", RULE, "2. Crash records", RULE]
    out += crash_text or ["None recorded."]

    for acct in accounts:
        out += ["", RULE, "3. Event journal (one JSON line per turn)", RULE]
        out.append(_read_text(acct / "event_journal.jsonl").rstrip())

        map_journal = acct / "map" / "journal.json"
        out += ["", RULE, "4. What the concept map learned", RULE]
        try:
            with open(map_journal, "r", encoding="utf-8") as f:
                ops = json.load(f).get("ops", [])
            out.append(f"{len(ops)} entries")
            out += [json.dumps(op, ensure_ascii=False) for op in ops]
        except FileNotFoundError:
            out.append("Nothing new learned on the map yet.")
        except Exception as e:
            out.append(f"Could not read the map journal: {e}")

    if not accounts:
        out += ["", "No conversation has been saved yet."]
    senses = list(senses or [])
    out += ["", RULE, "5. Senses at export", RULE]
    out += senses or ["The companion wasn't awake, so its camera and microphone weren't read."]
    voice = list(voice or [])
    out += ["", RULE, "6. Voice at export", RULE]
    out += voice or ["The companion wasn't awake, so its voice wasn't read."]
    logger.info(f"[LOG EXPORT] Built log: {turns_total} turns, {len(crash_text) // 2} crash files")
    return "\n".join(out) + "\n"


def export_file_name(now: Optional[datetime] = None) -> str:
    return f"agora_log_{(now or datetime.now()).strftime('%Y-%m-%d_%H%M%S')}.txt"


def save_and_share(text: str, storage_path, share: bool = True) -> str:
    """Save the log where the owner can reach it; returns where it went."""
    name = export_file_name()
    try:
        from kivy.utils import platform
    except Exception:
        platform = ""
    if platform == "android":
        try:
            return _android_save(text, name, share)
        except Exception as e:
            logger.error(f"[LOG EXPORT] Android save failed, keeping a private copy: {e}")
    folder = Path(storage_path) / "exports"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def _android_save(text: str, name: str, share: bool) -> str:
    """Downloads/Agora through MediaStore (no storage permission needed)."""
    from jnius import autoclass
    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    Build = autoclass("android.os.Build$VERSION")
    activity = PythonActivity.mActivity
    data = text.encode("utf-8")
    if Build.SDK_INT >= 29:
        ContentValues = autoclass("android.content.ContentValues")
        Downloads = autoclass("android.provider.MediaStore$Downloads")
        values = ContentValues()
        values.put("_display_name", name)
        values.put("mime_type", "text/plain")
        values.put("relative_path", "Download/Agora")
        resolver = activity.getContentResolver()
        uri = resolver.insert(Downloads.EXTERNAL_CONTENT_URI, values)
        stream = resolver.openOutputStream(uri)
        try:
            stream.write(data)
            stream.flush()
        finally:
            stream.close()
        if share:
            _android_share(activity, uri)
        return f"Downloads/Agora/{name}"
    # Android 8 and 9: the app's own folder on shared storage, which the
    # Files app shows under Android/data without any permission.
    folder = activity.getExternalFilesDir(None).getAbsolutePath()
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def _android_share(activity, uri) -> None:
    from jnius import autoclass, cast
    Intent = autoclass("android.content.Intent")
    send = Intent(Intent.ACTION_SEND)
    send.setType("text/plain")
    send.putExtra(Intent.EXTRA_STREAM, cast("android.os.Parcelable", uri))
    send.putExtra(Intent.EXTRA_SUBJECT, "Agora interaction log")
    send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    chooser = Intent.createChooser(send, "Share Agora log")
    chooser.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    try:
        from android.runnable import run_on_ui_thread
    except Exception:
        activity.startActivity(chooser)
        return

    @run_on_ui_thread
    def _open():
        activity.startActivity(chooser)
    _open()
