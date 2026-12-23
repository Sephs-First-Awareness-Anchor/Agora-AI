#!/usr/bin/env python3
"""
Agora AI Platform - Voice Lab screen (admin account)
====================================================
Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 14: "I'd also like to set gender and add voice mixing or editing options
for my administration account. I want to experiment with developing a native
voice gnome."

The screen over engine/agora_voice_lab.py. Only the admin account sees its card
on Platform Home, and the runtime attaches the lab only for the admin account.

- Gender: no gender (it), female (she), male (he) or nonbinary (they). It moves
  pitch and vocal tract together, and Agora answers "are you a boy or a girl"
  with it.
- Genes: pitch and rate (the phone's own settings), and vocal tract, warmth,
  smoothness, resonance and breath (Agora's mix chain, rendered on the phone).
- Phone voice: any installed offline voice, or the one the birth timbre picks.
- Genome experiments: breed four variants around the current genes, play each,
  keep one. Every keep goes into the lineage, so Undo steps back.
- Lab on or off, mix chain on or off, and Reset to the birth voice (gender stays).

Nothing here touches the birth record.
"""

import logging
from typing import Dict, List, Optional

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.slider import Slider
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.uix.togglebutton import ToggleButton

from app.ui.screens.explore import ExploreScreen, LINK, MUTED, WHITE
from engine.agora_voice_lab import GENDER_WORDS, GENDERS, GENES

logger = logging.getLogger(__name__)

BIRTH_PICK = "Birth pick"
GENDER_LABELS = {"unset": "No gender", "female": "Female", "male": "Male",
                 "nonbinary": "Nonbinary"}


class VoiceLabScreen(ExploreScreen):
    title = "Voice Lab"

    def __init__(self, **kwargs):
        self.variants: List[Dict[str, float]] = []
        self.note = ""
        super().__init__(**kwargs)

    # ------------------------------------------------------------------ what it works on
    def runtime(self):
        return getattr(App.get_running_app(), "ai_runtime", None)

    def lab(self):
        runtime = self.runtime()
        return getattr(runtime, "voice_lab", None) if runtime is not None else None

    def is_admin(self) -> bool:
        app = App.get_running_app()
        check = getattr(app, "is_admin_account", None)
        try:
            return bool(check()) if callable(check) else False
        except Exception:
            return False

    # ------------------------------------------------------------------ actions
    def choose_gender(self, gender: str) -> None:
        lab = self.lab()
        if lab is None or gender not in GENDERS:
            return
        lab.set_gender(gender)
        self._applied(f"Gender set to {GENDER_WORDS[gender]}.")

    def set_gene(self, name: str, value: float, save: bool = False) -> None:
        lab = self.lab()
        if lab is None or name not in GENES:
            return
        lab.genes[name] = round(max(0.0, min(1.0, float(value))), 3)
        if save:
            lab.save()

    def set_switch(self, which: str, on: bool) -> None:
        lab = self.lab()
        if lab is None:
            return
        setattr(lab, which, bool(on))
        lab.save()
        self._applied()

    def choose_voice(self, name: str) -> None:
        lab = self.lab()
        if lab is None:
            return
        lab.set_voice_name(None if name in ("", BIRTH_PICK) else name)
        self._applied()

    def play(self, genes: Optional[Dict[str, float]] = None) -> bool:
        runtime, lab = self.runtime(), self.lab()
        if runtime is None or lab is None:
            return False
        lab.save()
        return runtime.preview_voice(self.sample_text(), genes=genes)

    def breed(self) -> List[Dict[str, float]]:
        lab = self.lab()
        if lab is None:
            return []
        self.variants = lab.breed(4)
        self.note = "Four variants bred from the current voice. Play them and keep one."
        self.refresh()
        return self.variants

    def keep(self, index: int) -> None:
        lab = self.lab()
        if lab is None or not (0 <= index < len(self.variants)):
            return
        lab.keep(self.variants[index], note=f"kept variant {index + 1}")
        self.variants = []
        self._applied(f"Variant {index + 1} kept. Generation {lab.generation}.")

    def undo(self) -> None:
        lab = self.lab()
        if lab is None:
            return
        done = lab.undo()
        self._applied("Stepped back one change." if done else "Nothing to undo yet.")

    def reset(self) -> None:
        lab = self.lab()
        if lab is None:
            return
        lab.reset()
        self.variants = []
        self._applied("Back to the birth voice. Gender kept; Undo brings the genes back.")

    def _applied(self, note: str = "") -> None:
        runtime = self.runtime()
        if runtime is not None and hasattr(runtime, "apply_voice_lab"):
            runtime.apply_voice_lab()
        if note:
            self.note = note
        self.refresh()

    def sample_text(self) -> str:
        box = getattr(self, "sample_box", None)
        text = (box.text if box is not None else "").strip()
        if text:
            return text
        runtime = self.runtime()
        name = getattr(runtime, "ai_name", "") or "your companion"
        return f"Hello, I'm {name}. This is how I sound right now."

    def on_leave(self, *args):
        lab = self.lab()
        if lab is not None:
            lab.save()

    # ------------------------------------------------------------------ the page
    def refresh(self, message: str = ""):
        self.body.clear_widgets()
        app = App.get_running_app()
        ai = self.companion()
        self.connect_btn.opacity = 0 if ai is not None else 1
        self.connect_btn.disabled = ai is not None
        if message:
            self._line(message)
        if not self.is_admin():
            self._line("The voice lab is for the admin account.")
            return
        if ai is None:
            if not message:
                self._line("Wake your companion to open its voice lab.")
            return
        lab = self.lab()
        if lab is None:
            self._line("The voice lab didn't load for this companion.")
            return
        try:
            self._build_controls(lab)
        except Exception as e:
            logger.error(f"[VOICE LAB] Page error: {e}", exc_info=True)
            self._line("The voice lab couldn't be drawn just now.")

    def _row(self, height=44):
        row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(height),
                        spacing=dp(6))
        self.body.add_widget(row)
        return row

    def _button(self, row, text, action, width=None):
        btn = Button(text=text, font_size=dp(13), background_color=(0.25, 0.45, 0.85, 1))
        if width:
            btn.size_hint_x, btn.width = None, dp(width)
        btn.bind(on_release=lambda *_: action())
        row.add_widget(btn)
        return btn

    def _build_controls(self, lab):
        if self.note:
            self._line(self.note)

        self._line("Gender", heading=True)
        row = self._row()
        for key in ("unset", "female", "male", "nonbinary"):
            tb = ToggleButton(text=GENDER_LABELS[key], group="voice_lab_gender",
                              state="down" if lab.gender == key else "normal",
                              font_size=dp(13), allow_no_selection=False)
            tb.bind(on_release=lambda w, k=key: self.choose_gender(k))
            row.add_widget(tb)

        self._line("Lab and mix chain", heading=True)
        row = self._row()
        for which, label in (("enabled", "Lab"), ("mix_on", "Mix chain")):
            on = bool(getattr(lab, which))
            tb = ToggleButton(text=f"{label}: {'on' if on else 'off'}",
                              state="down" if on else "normal", font_size=dp(13))
            tb.bind(on_release=lambda w, k=which: self.set_switch(k, w.state == "down"))
            row.add_widget(tb)

        self._line("Genes", heading=True)
        for name, (_, about) in GENES.items():
            value = float(lab.genes.get(name, 0.5))
            row = self._row(40)
            label = Label(text=f"{name} {value:.2f}", font_size=dp(13), color=WHITE,
                          size_hint_x=None, width=dp(118), halign="left")
            label.bind(size=lambda w, v: setattr(w, "text_size", v))
            slider = Slider(min=0, max=1, value=value, step=0.01)

            def moved(w, v, n=name, lb=label):
                lb.text = f"{n} {v:.2f}"
                self.set_gene(n, v)
            slider.bind(value=moved)
            slider.bind(on_touch_up=lambda w, touch: self.lab() and self.lab().save())
            row.add_widget(label)
            row.add_widget(slider)
            tip = Label(text=about, font_size=dp(11), color=MUTED, size_hint_y=None,
                        halign="left", valign="top")
            tip.bind(width=lambda w, v: setattr(w, "text_size", (v, None)),
                     texture_size=lambda w, v: setattr(w, "height", v[1] + dp(4)))
            self.body.add_widget(tip)

        self._line("Phone voice", heading=True)
        runtime = self.runtime()
        names = []
        audio = getattr(runtime, "audio", None)
        if audio is not None and hasattr(audio, "voice_names"):
            try:
                names = list(audio.voice_names() or [])
            except Exception:
                names = []
        row = self._row()
        spinner = Spinner(text=lab.voice_name or BIRTH_PICK, values=[BIRTH_PICK] + names,
                          font_size=dp(13))
        spinner.bind(text=lambda w, v: self.choose_voice(v))
        row.add_widget(spinner)
        if not names:
            self._line("The phone hasn't listed its voices yet; the birth pick is in use.")

        self._line("Try it", heading=True)
        row = self._row()
        self.sample_box = TextInput(text="", hint_text=self.sample_text(), multiline=False,
                                    font_size=dp(13))
        row.add_widget(self.sample_box)
        row = self._row()
        self._button(row, "Play", lambda: self.play())
        self._button(row, "Breed 4", self.breed)
        self._button(row, "Undo", self.undo)
        self._button(row, "Reset", self.reset)

        if self.variants:
            self._line("Variants", heading=True)
            for i, genes in enumerate(self.variants):
                diff = ", ".join(f"{k} {v:.2f}" for k, v in genes.items()
                                 if abs(v - lab.genes.get(k, v)) >= 0.02)
                self._line(f"Variant {i + 1}: {diff or 'close to the current voice'}")
                row = self._row(40)
                self._button(row, "Play", lambda g=genes: self.play(g))
                self._button(row, "Keep", lambda i=i: self.keep(i))

        self._line("Where it stands", heading=True)
        birth = getattr(runtime, "birth_voice", None) if runtime is not None else None
        for text in lab.summary_lines(birth=birth):
            self._line(text)
        self._line("The phone sets the voice, pitch and rate. Vocal tract, warmth, "
                   "smoothness, resonance and breath are Agora's own mix chain.")
