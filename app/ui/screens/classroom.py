#!/usr/bin/env python3
"""
Agora AI Platform - Classroom Screen
====================================
Authored by Sunni (Sir) Morningstar and Cael Devo.

Where the owner feeds the companion datasets to learn from (Dec 13). Each dataset is a
path: a file picked with the phone's document picker (kept readable across restarts), or
on a computer a file chosen or typed. "Learn" reads the next lesson of it: the companion
reads it on a still copy of its map in the background, weighs every fact by its own
abilities and by the data's quality, and only then writes what it took in onto its map.
The screen shows what each lesson came to in plain words. The dataset itself is never
copied into the companion's folders; only the path and the lesson figures are kept
(engine/agora_classroom.py).
"""

import logging
import os
import threading

from kivy.app import App
from kivy.clock import Clock
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.screenmanager import Screen
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.utils import platform as kivy_platform

logger = logging.getLogger(__name__)

PICK_REQUEST = 5213                 # the document picker's request code
MIME_TYPES = ["text/plain", "text/csv", "text/tab-separated-values",
              "text/comma-separated-values", "application/json", "text/*"]
LINK = (0.6, 0.8, 1, 1)
MUTED = (0.7, 0.7, 0.8, 1)


class ClassroomScreen(Screen):
    """Dataset paths, a Learn and Remove for each, Add dataset, and the last results."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._busy = False
        self._picker_bound = False
        self._build()

    # ------------------------------------------------------------------ layout
    def _build(self):
        root = BoxLayout(orientation="vertical", padding=[dp(14), dp(10)], spacing=dp(8))

        header = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(48))
        with header.canvas.before:
            Color(1, 1, 1, 0.06)
            self._head_bg = RoundedRectangle(pos=header.pos, size=header.size,
                                             radius=[dp(15)])
        header.bind(pos=self._sync_head, size=self._sync_head)
        back = Button(text="Back", font_size=dp(14), background_color=(0, 0, 0, 0),
                      color=LINK, size_hint_x=None, width=dp(60))
        back.bind(on_release=self._go_back)
        header.add_widget(back)
        header.add_widget(Label(text="Classroom", font_size=dp(20), bold=True,
                                color=(1, 1, 1, 1)))
        header.add_widget(Label(size_hint_x=None, width=dp(60)))
        root.add_widget(header)

        root.add_widget(Label(
            text="Give your companion datasets to learn from: text, CSV or JSON files. "
                 "What it takes in depends on its own strengths and on the data.",
            font_size=dp(13), color=MUTED, size_hint_y=None, height=dp(44),
            text_size=(None, None), halign="center", valign="middle"))

        add_row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44),
                            spacing=dp(6))
        self.path_input = TextInput(hint_text="Path to a dataset file", multiline=False,
                                    font_size=dp(13))
        add_typed = Button(text="Add", size_hint_x=None, width=dp(64))
        add_typed.bind(on_release=lambda *_: self._add_typed())
        pick = Button(text="Pick a file", size_hint_x=None, width=dp(96))
        pick.bind(on_release=lambda *_: self.pick_file())
        add_row.add_widget(self.path_input)
        add_row.add_widget(add_typed)
        add_row.add_widget(pick)
        root.add_widget(add_row)

        scroll = ScrollView(do_scroll_x=False, size_hint_y=0.55)
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        scroll.add_widget(self.list_box)
        root.add_widget(scroll)

        self.result_label = Label(text="", font_size=dp(13), color=(1, 1, 1, 0.9),
                                  size_hint_y=0.45, halign="left", valign="top")
        self.result_label.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        root.add_widget(self.result_label)

        self.add_widget(root)

    def _sync_head(self, w, *_):
        self._head_bg.pos, self._head_bg.size = w.pos, w.size

    # ------------------------------------------------------------------ the companion
    def classroom(self):
        ai = getattr(App.get_running_app(), "ai_instance", None)
        return getattr(ai, "classroom", None)

    def on_enter(self, *args):
        self.refresh()
        room = self.classroom()
        if room is None:
            self.result_label.text = "The classroom opens once your companion is awake."
        elif room.lessons and not self.result_label.text:
            from engine.agora_classroom import describe
            last = room.lessons[-1]
            self.result_label.text = f"Last lesson ({last.get('name', '')}): {describe(last)}"

    def refresh(self):
        self.list_box.clear_widgets()
        room = self.classroom()
        sets = list(room.datasets) if room is not None else []
        if not sets:
            self.list_box.add_widget(Label(text="No datasets yet.", color=MUTED,
                                           size_hint_y=None, height=dp(36)))
            return
        for d in sets:
            row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(44),
                            spacing=dp(6))
            name = Label(text=d.get("name", ""), color=(1, 1, 1, 1), halign="left",
                         valign="middle", shorten=True)
            name.bind(size=lambda w, s: setattr(w, "text_size", s))
            learn = Button(text="Learn", size_hint_x=None, width=dp(72))
            learn.bind(on_release=lambda _b, d=d: self.learn(d))
            drop = Button(text="Remove", size_hint_x=None, width=dp(80),
                          background_color=(0, 0, 0, 0), color=MUTED)
            drop.bind(on_release=lambda _b, d=d: self.remove(d))
            row.add_widget(name)
            row.add_widget(learn)
            row.add_widget(drop)
            self.list_box.add_widget(row)

    # ------------------------------------------------------------------ adding
    def add_path(self, path: str, name: str = "") -> bool:
        room = self.classroom()
        if room is None or not path:
            return False
        if not path.startswith("content://") and not os.path.isfile(path):
            self.result_label.text = "I couldn't find a file at that path."
            return False
        room.add_dataset(path, name)
        self.refresh()
        self.result_label.text = f"Added {name or os.path.basename(path)}. Tap Learn to start."
        return True

    def _add_typed(self):
        path = self.path_input.text.strip().strip('"')
        if self.add_path(os.path.expanduser(path)):
            self.path_input.text = ""

    def remove(self, d):
        room = self.classroom()
        if room is not None:
            room.remove_dataset(d.get("path", ""))
            self._release_android(d.get("path", ""))
            self.refresh()
            self.result_label.text = (f"Removed {d.get('name', '')}. What it learned from "
                                      "it stays on its map.")

    def pick_file(self):
        if kivy_platform == "android":
            self._pick_android()
        else:
            self._pick_desktop()

    def _pick_desktop(self):
        from kivy.uix.filechooser import FileChooserListView
        from kivy.uix.popup import Popup
        box = BoxLayout(orientation="vertical", spacing=dp(6))
        chooser = FileChooserListView(path=os.path.expanduser("~"),
                                      filters=["*.txt", "*.csv", "*.tsv", "*.json",
                                               "*.jsonl", "*.md"])
        actions = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        cancel, choose = Button(text="Cancel"), Button(text="Add")
        actions.add_widget(cancel)
        actions.add_widget(choose)
        box.add_widget(chooser)
        box.add_widget(actions)
        popup = Popup(title="Pick a dataset", content=box, size_hint=(.95, .9))
        cancel.bind(on_release=lambda *_: popup.dismiss())

        def chosen(*_):
            if chooser.selection:
                self.add_path(chooser.selection[0])
            popup.dismiss()
        choose.bind(on_release=chosen)
        popup.open()

    # Android: the system document picker, with read access kept across restarts
    def _pick_android(self):
        try:
            from android import activity
            from jnius import autoclass
            Intent = autoclass("android.content.Intent")
            String = autoclass("java.lang.String")
            if not self._picker_bound:
                activity.bind(on_activity_result=self._on_picked)
                self._picker_bound = True
            intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
            intent.addCategory(Intent.CATEGORY_OPENABLE)
            intent.setType("*/*")
            intent.putExtra(Intent.EXTRA_MIME_TYPES, [String(m) for m in MIME_TYPES])
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION |
                            Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)
            autoclass("org.kivy.android.PythonActivity").mActivity \
                .startActivityForResult(intent, PICK_REQUEST)
        except Exception as exc:
            logger.error(f"[CLASSROOM] Picker unavailable: {exc}", exc_info=True)
            self.result_label.text = f"The file picker didn't open: {exc}"

    def _on_picked(self, request_code, result_code, intent):
        if request_code != PICK_REQUEST:
            return
        try:
            from jnius import autoclass
            if result_code != -1 or intent is None or intent.getData() is None:
                return                                   # cancelled
            Intent = autoclass("android.content.Intent")
            uri = intent.getData()
            resolver = autoclass("org.kivy.android.PythonActivity").mActivity \
                .getContentResolver()
            try:
                resolver.takePersistableUriPermission(
                    uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            except Exception as exc:                     # still readable this session
                logger.warning(f"[CLASSROOM] Read access not kept: {exc}")
            name = self._display_name(resolver, uri) or uri.getLastPathSegment() or ""
            text = uri.toString()
            Clock.schedule_once(lambda *_: self.add_path(text, name), 0)
        except Exception as exc:
            logger.error(f"[CLASSROOM] Picked file unreadable: {exc}", exc_info=True)

    @staticmethod
    def _display_name(resolver, uri) -> str:
        try:
            from jnius import autoclass
            cols = autoclass("android.provider.OpenableColumns")
            cursor = resolver.query(uri, None, None, None, None)
            if cursor is None:
                return ""
            try:
                if cursor.moveToFirst():
                    i = cursor.getColumnIndex(cols.DISPLAY_NAME)
                    return cursor.getString(i) if i >= 0 else ""
            finally:
                cursor.close()
        except Exception:
            return ""
        return ""

    @staticmethod
    def _release_android(path: str):
        if not path.startswith("content://") or kivy_platform != "android":
            return
        try:
            from jnius import autoclass
            Uri = autoclass("android.net.Uri")
            Intent = autoclass("android.content.Intent")
            autoclass("org.kivy.android.PythonActivity").mActivity.getContentResolver() \
                .releasePersistableUriPermission(Uri.parse(path),
                                                 Intent.FLAG_GRANT_READ_URI_PERMISSION)
        except Exception:
            pass

    # ------------------------------------------------------------------ learning
    def learn(self, d, background: bool = True):
        room = self.classroom()
        if room is None or self._busy:
            return
        self._busy = True
        self.result_label.text = f"Reading {d.get('name', '')}..."
        base = room.snapshot()                      # taken here, where the talk runs

        def work():
            try:
                plan = room.study(d.get("path", ""), d.get("name", ""), base=base)
                Clock.schedule_once(lambda *_: self._finish(room, plan, None), 0)
            except Exception as exc:
                logger.error(f"[CLASSROOM] Lesson failed: {exc}", exc_info=True)
                Clock.schedule_once(lambda *_, e=exc: self._finish(room, None, e), 0)

        if background:
            threading.Thread(target=work, daemon=True).start()
        else:
            work()

    def _finish(self, room, plan, error):
        self._busy = False
        if error is not None:
            self.result_label.text = f"I couldn't read that dataset: {error}"
            return
        from engine.agora_classroom import describe
        try:
            report = room.apply(plan)                # the live map changes only here
        except Exception as exc:
            logger.error(f"[CLASSROOM] Lesson not kept: {exc}", exc_info=True)
            self.result_label.text = f"The lesson couldn't be kept: {exc}"
            return
        self.result_label.text = f"{plan.get('name', '')}: {describe(report)}"

    def _go_back(self, *args):
        App.get_running_app().screen_manager.current = "companion"
