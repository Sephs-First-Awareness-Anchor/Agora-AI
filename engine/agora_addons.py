"""Agora's add-ons: capabilities an owner adds to their companion, not shipped by default.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir (Dec 13): "I'd like to set up the digital assistant capabilities to be an additional
add on not shipped with the Ai by default maintaining the voice recognition and response
to name summons." And: "Maintain the current build and all that access to my
administration account tho."

So the companion every owner gets keeps its voice recognition and answers when its name
is called (engine/offline_ai_runtime.py), and the Digital Assistant add-on carries what
makes it the phone's assistant (engine/agora_phone.py): opening apps, web searches,
alarms, timers, reminders, drafting texts, mails and calls, reading how the phone is
doing and changing its volume, and opening from the phone's assist button or gesture.
The admin account has every add-on, as the build had before.

Only which add-ons were added is kept here (addons.json); nothing the owner says is.
"""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

FILE_NAME = "addons.json"
ASSISTANT = "assistant"
CATALOG: Dict[str, Dict[str, str]] = {
    ASSISTANT: {
        "name": "Digital Assistant",
        "description": ("Your companion as your phone's assistant: it opens apps, searches "
                        "the web, sets alarms, timers and reminders, drafts texts, mails and "
                        "calls for you to send, tells you how the phone is doing, and opens "
                        "from the phone's assist button."),
    },
}
NOT_ADDED = {
    ASSISTANT: ("That's part of the Digital Assistant add-on, which isn't on this companion "
                "yet. I can still hear you and come when you call my name."),
}


class AddOns:
    """Which add-ons this companion has. The admin account has them all."""

    def __init__(self, data_dir: str, admin: bool = False,
                 clock: Callable[[], float] = time.time):
        self.data_dir = data_dir
        self.admin = bool(admin)
        self._clock = clock
        self.added: Dict[str, Dict] = {}
        self._load()

    def _path(self) -> str:
        return os.path.join(self.data_dir, FILE_NAME)

    def _load(self):
        try:
            with open(self._path(), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        self.added = {k: dict(v) for k, v in dict(d.get("added", {})).items()
                      if k in CATALOG}

    def save(self):
        os.makedirs(self.data_dir, exist_ok=True)
        tmp = self._path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"added": self.added}, f, indent=1)
        os.replace(tmp, self._path())

    def has(self, addon_id: str) -> bool:
        return addon_id in CATALOG and (self.admin or addon_id in self.added)

    def add(self, addon_id: str, how: str) -> bool:
        """Add an add-on to this companion; how records the way it was obtained."""
        if addon_id not in CATALOG:
            return False
        if addon_id not in self.added:
            self.added[addon_id] = {"when": round(self._clock()), "how": str(how)}
            self.save()
        return True

    def remove(self, addon_id: str) -> bool:
        if self.added.pop(addon_id, None) is None:
            return False
        self.save()
        return True

    def catalog(self) -> List[Dict]:
        return [{"addon_id": k, "name": v["name"], "description": v["description"],
                 "added": self.has(k)} for k, v in CATALOG.items()]


class _DryDevice:
    """A phone that reads nothing and does nothing, to tell whether a sentence is a phone
    request without acting on it."""
    on_phone = False

    def battery(self):
        return None

    def storage(self):
        return None

    def network(self):
        return None

    def bluetooth(self):
        return None

    def bluetooth_needs_permission(self):
        return False

    def volume(self):
        return None

    def model(self):
        return None

    def apps(self):
        return {}

    def start(self, spec):
        return False

    def set_volume(self, fraction):
        return False

    def request_permission(self, name):
        return False


def asks_assistant(text: str) -> bool:
    """True when a sentence asks for something only the Digital Assistant add-on does."""
    try:
        from .agora_phone import PhoneTalk
        return PhoneTalk(device=_DryDevice(), language=None).answer(text) is not None
    except Exception as exc:
        logger.warning(f"[ADDONS] Could not check a phone request: {exc}")
        return False
