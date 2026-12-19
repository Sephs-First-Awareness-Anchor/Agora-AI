#!/usr/bin/env python3
"""
Agora AI Platform - Explore screens (Hubs, Rewards, Library)
============================================================
Authored by Sunni (Sir) Morningstar and Cael Devo.

Platform Home's Explore cards (Sir, Dec 14: "nothing happens when I select any of the
tabs"). Classes has its own screen (screens/classroom.py); these are the other three:

- Rewards: the achievement level, credits, the add-ons (what each needs) and every
  achievement, earned or with its progress.
- Hubs: meeting places for companion meets, and how the companion's meets are going.
- Library: what the companion has learned so far: words and concepts on its map, what it
  keeps about the owner and the people they mentioned, things it has seen and named, and
  the classes it finished.

Each reads the awake companion. When it isn't awake yet, the screen offers to wake it,
the same activation the companion screen and the classroom use. Nothing here changes the
companion; these screens only show what it already keeps.
"""

import logging
from typing import List, Optional, Tuple

from kivy.app import App
from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.screenmanager import Screen
from kivy.uix.scrollview import ScrollView

logger = logging.getLogger(__name__)

LINK = (0.6, 0.8, 1, 1)
MUTED = (0.7, 0.7, 0.8, 1)
WHITE = (1, 1, 1, 0.95)

# A section is a heading and its lines.
Section = Tuple[str, List[str]]


def rewards_sections(ai) -> List[Section]:
    """Level, credits, add-ons and achievements, from the companion's own records."""
    ach = getattr(ai, "achievements", None)
    if ach is None:
        return [("Rewards", ["Achievements aren't available on this companion yet."])]
    stats = ach.get_stats()
    desk = getattr(ai, "class_desk", None)
    credits = desk.balance() if desk is not None else None
    top = [f"Achievement level {stats.get('level', 0)}"]
    if credits is not None:
        top.append(f"{credits} credits")
    top.append(f"{stats.get('talk_days', 0)} days talking together")
    out: List[Section] = [("Your companion", top)]

    addons = getattr(ai, "addons", None)
    if addons is not None:
        lines = []
        for item in addons.catalog():
            if item["added"]:
                lines.append(f"{item['name']}: added")
            elif item.get("level"):
                lines.append(f"{item['name']}: comes at achievement level {item['level']}")
            else:
                lines.append(f"{item['name']}: not added")
        out.append(("Add-ons", lines))

    earned = sorted(ach.achievements, key=lambda a: a.earned_at, reverse=True)
    out.append(("Earned", [f"{a.icon} {a.name}: {a.description}" for a in earned]
                or ["None yet. Talking together on three days earns the first."]))
    locked = []
    for item in ach.get_locked_achievements():
        prog = item.get("progress") or {}
        bit = (f" ({prog['current']} of {prog['target']})"
               if "current" in prog and "target" in prog else "")
        locked.append(f"{item['icon']} {item['name']}: {item['description']}{bit}")
    if locked:
        out.append(("Still to earn", locked))
    return out


def hubs_sections(ai, hubs=None) -> List[Section]:
    """Meeting places, and how the companion's meets are going."""
    out: List[Section] = []
    places = []
    if hubs is not None:
        try:
            for hub in hubs.list_hubs():
                places.append(f"{hub.name}" + (f", {hub.address}" if getattr(hub, "address", "")
                                               else ""))
        except Exception as e:
            logger.warning(f"[EXPLORE] Hubs unreadable: {e}")
    out.append(("Meeting places", places or [
        "No meeting places are listed near you yet. When hubs open in your area, "
        "they'll show here, and your companion can meet others there."]))
    ach = getattr(ai, "achievements", None)
    if ach is not None:
        stats = ach.get_stats()
        out.append(("Meets", [
            f"Companions met: {stats.get('unique_partners', 0)}",
            f"Meet streak: {stats.get('current_streak', 0)} days "
            f"(longest {stats.get('longest_streak', 0)})"]))
    return out


def library_sections(ai) -> List[Section]:
    """What the companion has learned so far, in plain words."""
    out: List[Section] = []
    map_talk = getattr(ai, "map_talk", None)
    lang = getattr(map_talk, "L", None) if map_talk is not None else None
    g = getattr(lang, "g", None) if lang is not None else None
    if g is not None:
        learned = len(getattr(lang, "journal", []) or [])
        out.append(("Its map", [f"{len(g.concepts)} concepts and {len(g.lexicon)} words",
                                f"{learned} things added from talking with you"]))
    mind = getattr(ai, "mind", None)
    if mind is not None:
        kept = []
        for key, fact in list(getattr(mind, "facts", {}).items()):
            if getattr(fact, "superseded", False):
                continue
            try:
                said = mind.realize(key)
            except Exception:
                said = None
            if said:
                kept.append(said[:1].upper() + said[1:])
        out.append(("What it keeps from you", kept[-12:] or [
            "Nothing yet. Tell it about your day, your favourites and the people you know."]))
    namer = getattr(ai, "namer", None)
    names = dict(getattr(namer, "names", {}) or {}) if namer is not None else {}
    if names:
        out.append(("Things it has seen and named", sorted(set(names.values()))[:20]))
    desk = getattr(ai, "class_desk", None)
    if desk is not None:
        done = [desk.packs[c].get("name", c) for c in desk.finished if c in desk.packs]
        out.append(("Classes finished", done or ["None yet. Classes are on the home screen."]))
    return out or [("Library", ["Its library isn't available yet."])]


class ExploreScreen(Screen):
    """A page of sections read from the awake companion, with a way to wake it."""

    title = "Explore"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._build()

    def sections(self, ai) -> List[Section]:
        return []

    def _build(self):
        root = BoxLayout(orientation="vertical", padding=[dp(14), dp(10)], spacing=dp(8))
        header = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(48))
        with header.canvas.before:
            Color(1, 1, 1, 0.06)
            self._head_bg = RoundedRectangle(pos=header.pos, size=header.size, radius=[dp(15)])
        header.bind(pos=self._sync_head, size=self._sync_head)
        back = Button(text="Back", font_size=dp(14), background_color=(0, 0, 0, 0),
                      color=LINK, size_hint_x=None, width=dp(60))
        back.bind(on_release=self._go_back)
        header.add_widget(back)
        header.add_widget(Label(text=self.title, font_size=dp(20), bold=True,
                                color=(1, 1, 1, 1)))
        header.add_widget(BoxLayout(size_hint_x=None, width=dp(60)))
        root.add_widget(header)

        self.connect_btn = Button(text="Wake your companion", size_hint_y=None,
                                  height=dp(44), background_color=(0.3, 0.5, 0.9, 1))
        self.connect_btn.bind(on_release=lambda *_: self.connect_companion())
        root.add_widget(self.connect_btn)

        scroll = ScrollView(do_scroll_x=False)
        self.body = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4),
                              padding=[dp(4), dp(4)])
        self.body.bind(minimum_height=self.body.setter("height"))
        scroll.add_widget(self.body)
        root.add_widget(scroll)
        self.add_widget(root)

    def _sync_head(self, w, *_):
        self._head_bg.pos, self._head_bg.size = w.pos, w.size

    def _line(self, text: str, heading: bool = False):
        label = Label(text=text, font_size=dp(16 if heading else 14), bold=heading,
                      color=LINK if heading else WHITE, size_hint_y=None,
                      halign="left", valign="middle")
        label.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
                   texture_size=lambda w, v: setattr(w, "height", max(dp(26), v[1] + dp(6))))
        self.body.add_widget(label)

    # ------------------------------------------------------------------ the companion
    def companion(self):
        return getattr(App.get_running_app(), "ai_instance", None)

    def on_enter(self, *args):
        self.refresh()

    def refresh(self, message: str = ""):
        self.body.clear_widgets()
        ai = self.companion()
        self.connect_btn.opacity = 0 if ai is not None else 1
        self.connect_btn.disabled = ai is not None
        if message:
            self._line(message)
        if ai is None:
            if not message:
                self._line("Wake your companion to see this.")
            return
        try:
            sections = self.sections(ai)
        except Exception as e:
            logger.error(f"[EXPLORE] {self.title} unreadable: {e}", exc_info=True)
            sections = [(self.title, ["This page couldn't be read just now."])]
        for heading, lines in sections:
            self._line(heading, heading=True)
            for text in lines:
                self._line(text)

    def connect_companion(self):
        """Wake the companion, as the classroom does, then show this page."""
        app = App.get_running_app()
        if self.companion() is not None:
            self.refresh()
            return
        if not getattr(app, "serial_code", "") or not getattr(app, "is_onboarded", False):
            self.refresh("Meet your companion first. Launch AI on the home screen.")
            return
        self.refresh("Waking your companion...")
        if not getattr(app, "_ai_activated", False):
            first = getattr(app, "_first_boot_pending", False)
            app._first_boot_pending = False
            app._activate_ai(first_boot=first)
        self._wait(0)

    def _wait(self, tries: int):
        if self.companion() is not None:
            self.refresh()
        elif tries < 60:
            Clock.schedule_once(lambda *_: self._wait(tries + 1), 0.5)
        else:
            self.refresh("Your companion didn't wake. Try again from its screen.")

    def _go_back(self, *args):
        App.get_running_app().screen_manager.current = "platform_home"


class RewardsScreen(ExploreScreen):
    title = "Rewards"

    def sections(self, ai):
        return rewards_sections(ai)


class HubsScreen(ExploreScreen):
    title = "Hubs"
    _hubs = None

    def hub_manager(self):
        if self._hubs is None:
            try:
                from engine.offline_ai_hub_discovery import HubManager
                app = App.get_running_app()
                base = getattr(app, "storage_path", None)
                if base is not None:
                    from pathlib import Path
                    self._hubs = HubManager(str(Path(base) / "hubs"))
            except Exception as e:
                logger.warning(f"[EXPLORE] Hub list unavailable: {e}")
        return self._hubs

    def sections(self, ai):
        return hubs_sections(ai, self.hub_manager())


class LibraryScreen(ExploreScreen):
    title = "Library"

    def sections(self, ai):
        return library_sections(ai)
