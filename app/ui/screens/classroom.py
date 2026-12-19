#!/usr/bin/env python3
"""
Agora AI Platform - Classroom Screen
====================================
Authored by Sunni (Sir) Morningstar and Cael Devo.

The platform's Classes tab (Platform Home, Classes card; Sir, Dec 13): the owner unlocks
class packs with credits and connects the companion to the classroom to learn them
(engine/agora_classes.py). Below the classes, the admin account can also feed it datasets
of its own (Dec 13; other owners learn from class packs). Each dataset is a path: a file picked with the phone's document picker (kept readable across restarts), or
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
    """The platform's Classes tab: class packs to unlock with credits and learn, connecting
    the companion when it isn't awake, the owner's own datasets, and the last results."""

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
        header.add_widget(Label(text="Classes", font_size=dp(20), bold=True,
                                color=(1, 1, 1, 1)))
        self.credits_label = Label(text="", font_size=dp(13), color=LINK,
                                   size_hint_x=None, width=dp(96))
        header.add_widget(self.credits_label)
        root.add_widget(header)

        self.connect_btn = Button(text="Connect your companion", size_hint_y=None,
                                  height=dp(44), background_color=(0.3, 0.5, 0.9, 1))
        self.connect_btn.bind(on_release=lambda *_: self.connect_companion())
        root.add_widget(self.connect_btn)

        scroll = ScrollView(do_scroll_x=False, size_hint_y=0.68)
        self.body = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        self.body.bind(minimum_height=self.body.setter("height"))
        scroll.add_widget(self.body)
        root.add_widget(scroll)

        self.class_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        self.class_box.bind(minimum_height=self.class_box.setter("height"))
        self.body.add_widget(self.class_box)

        # The admin account's own datasets (Sir, Dec 13: "for my admin account allow custom
        # datasets I can put mine through"); other owners learn from class packs.
        self.own_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        self.own_box.bind(minimum_height=self.own_box.setter("height"))
        self.body.add_widget(self.own_box)
        self.own_box.add_widget(Label(
            text="Your own datasets: text, CSV or JSON files.", font_size=dp(13),
            color=MUTED, size_hint_y=None, height=dp(32)))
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
        self.own_box.add_widget(add_row)

        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        self.own_box.add_widget(self.list_box)
        self._own_shown = True

        self.result_label = Label(text="", font_size=dp(13), color=(1, 1, 1, 0.9),
                                  size_hint_y=0.32, halign="left", valign="top")
        self.result_label.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        root.add_widget(self.result_label)

        self.add_widget(root)

    def _sync_head(self, w, *_):
        self._head_bg.pos, self._head_bg.size = w.pos, w.size

    # ------------------------------------------------------------------ the companion
    def companion(self):
        return getattr(App.get_running_app(), "ai_instance", None)

    def classroom(self):
        return getattr(self.companion(), "classroom", None)

    def desk(self):
        return getattr(self.companion(), "class_desk", None)

    def on_enter(self, *args):
        self.refresh()
        room = self.classroom()
        if room is None:
            self.result_label.text = ("Connect your companion to the classroom to unlock "
                                      "and learn classes.")
        elif room.lessons and not self.result_label.text:
            from engine.agora_classroom import describe
            last = room.lessons[-1]
            self.result_label.text = f"Last lesson ({last.get('name', '')}): {describe(last)}"

    def connect_companion(self):
        """Wake the companion (the same activation the companion screen does) and come back
        to the classroom once it is awake."""
        app = App.get_running_app()
        if self.classroom() is not None:
            self.refresh()
            return
        if not getattr(app, "serial_code", "") or not getattr(app, "is_onboarded", False):
            self.result_label.text = "Meet your companion first, then bring it to class."
            return
        self.result_label.text = "Connecting your companion..."
        if not getattr(app, "_ai_activated", False):
            first = getattr(app, "_first_boot_pending", False)
            app._first_boot_pending = False
            app._activate_ai(first_boot=first)
        self._wait_for_companion(0)

    def _wait_for_companion(self, tries):
        if self.classroom() is not None:
            self.result_label.text = "Your companion is in class."
            self.refresh()
        elif tries < 60:
            Clock.schedule_once(lambda *_: self._wait_for_companion(tries + 1), 0.5)
        else:
            self.result_label.text = "Your companion didn't wake. Try again from its screen."

    def is_admin(self) -> bool:
        app = App.get_running_app()
        check = getattr(app, "is_admin_account", None)
        return bool(check()) if callable(check) else False

    def _show_own(self, show: bool):
        """The own-datasets section is there for the admin account only."""
        if show == self._own_shown:
            return
        self._own_shown = show
        if show:
            self.body.add_widget(self.own_box)
        else:
            self.body.remove_widget(self.own_box)

    def refresh(self):
        desk = self.desk()
        if desk is not None:
            desk.admin = self.is_admin()            # admin: every class open, no credits
        self.connect_btn.opacity = 0 if self.classroom() is not None else 1
        self.connect_btn.disabled = self.classroom() is not None
        self.connect_btn.height = 0 if self.classroom() is not None else dp(44)
        self._show_own(self.is_admin())
        self._refresh_classes()
        self._refresh_datasets()

    def _refresh_classes(self):
        self.class_box.clear_widgets()
        desk = self.desk()
        if desk is None:
            from engine.agora_classes import load_packs
            items = [{"class_id": k, "name": p.get("name", k), "cost": p.get("cost", 0),
                      "description": p.get("description", ""), "unlocked": False,
                      "finished": False, "needs": ""} for k, p in load_packs().items()]
            self.credits_label.text = ""
        else:
            items = desk.catalog()
            self.credits_label.text = ("Admin: every class open" if desk.admin
                                       else f"{desk.balance()} credits")
        for c in items:
            card = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(96),
                             padding=[dp(10), dp(6)], spacing=dp(2))
            with card.canvas.before:
                Color(1, 1, 1, 0.05)
                bg = RoundedRectangle(pos=card.pos, size=card.size, radius=[dp(14)])
            card.bind(pos=lambda w, v, bg=bg: setattr(bg, "pos", v),
                      size=lambda w, v, bg=bg: setattr(bg, "size", v))
            top = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(34))
            title = Label(text=c["name"], bold=True, color=(1, 1, 1, 1), halign="left",
                          valign="middle", shorten=True)
            title.bind(size=lambda w, v: setattr(w, "text_size", v))
            top.add_widget(title)
            if c["needs"]:
                btn = Button(text="Locked", size_hint_x=None, width=dp(110), disabled=True)
            elif c["unlocked"]:
                btn = Button(text="Learn again" if c["finished"] else "Learn",
                             size_hint_x=None, width=dp(110))
                btn.bind(on_release=lambda _b, cid=c["class_id"]: self.learn_class(cid))
            else:
                btn = Button(text=f"Unlock {c['cost']}", size_hint_x=None, width=dp(110),
                             disabled=desk is None)
                btn.bind(on_release=lambda _b, cid=c["class_id"]: self.unlock(cid))
            top.add_widget(btn)
            card.add_widget(top)
            note = c["description"]
            if c["needs"]:
                note = f"Opens after {c['needs']}. " + note
            elif c["finished"]:
                note = "Finished. " + note
            text = Label(text=note, font_size=dp(12), color=MUTED, halign="left",
                         valign="top")
            text.bind(size=lambda w, v: setattr(w, "text_size", v))
            card.add_widget(text)
            self.class_box.add_widget(card)

    def _refresh_datasets(self):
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

    # ------------------------------------------------------------------ classes
    def unlock(self, class_id: str) -> bool:
        desk = self.desk()
        if desk is None:
            return False
        ok, msg = desk.unlock(class_id)
        self.result_label.text = msg
        self.refresh()
        return ok

    def learn_class(self, class_id: str, background: bool = True):
        desk, room = self.desk(), self.classroom()
        if desk is None or self._busy:
            return
        name = desk.packs.get(class_id, {}).get("name", class_id)
        base = room.snapshot()                      # taken here, where the talk runs
        self._run(name, lambda: desk.connect(class_id, base=base), desk.finish, background)

    # ------------------------------------------------------------------ adding
    def add_path(self, path: str, name: str = "") -> bool:
        room = self.classroom()
        if room is None or not path or not self.is_admin():
            return False
        if not path.startswith("content://") and not os.path.isfile(path):
            self.result_label.text = "I couldn't find a file at that path."
            return False
        room.add_dataset(path, name)
        self._refresh_datasets()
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
            self._refresh_datasets()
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
        if room is None or self._busy or not self.is_admin():
            return
        base = room.snapshot()                      # taken here, where the talk runs
        self._run(d.get("name", ""),
                  lambda: room.study(d.get("path", ""), d.get("name", ""), base=base),
                  room.apply, background)

    def _run(self, name, read, keep, background):
        """Read in the background, then keep the lesson where the conversation runs."""
        self._busy = True
        self.result_label.text = f"Reading {name}..."

        def work():
            try:
                plan = read()
                Clock.schedule_once(lambda *_: self._finish(name, keep, plan, None), 0)
            except Exception as exc:
                logger.error(f"[CLASSROOM] Lesson failed: {exc}", exc_info=True)
                Clock.schedule_once(lambda *_, e=exc: self._finish(name, keep, None, e), 0)

        if background:
            threading.Thread(target=work, daemon=True).start()
        else:
            work()

    def _finish(self, name, keep, plan, error):
        self._busy = False
        if error is not None:
            self.result_label.text = f"I couldn't read {name}: {error}"
            return
        from engine.agora_classroom import describe
        try:
            report = keep(plan)                      # the live map changes only here
        except Exception as exc:
            logger.error(f"[CLASSROOM] Lesson not kept: {exc}", exc_info=True)
            self.result_label.text = f"The lesson couldn't be kept: {exc}"
            return
        done = " Class finished." if report.get("class_finished") else ""
        for a in report.get("achievements", []):
            done += f" Achievement: {a['name']} (+{a['credits']} credits)."
        self.result_label.text = f"{name}: {describe(report)}{done}"
        self.refresh()

    def _go_back(self, *args):
        App.get_running_app().screen_manager.current = "platform_home"
