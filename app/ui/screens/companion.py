#!/usr/bin/env python3
"""
Agora AI Platform - Companion Screen
====================================
Authored by Sunni (Sir) Morningstar and Cael Devo.

The live chat screen: Agora's expressive face on a clipped stage (it
listens, thinks, talks and reacts as the conversation moves), a status line, chat bubbles that size to their text and wrap, typed
input, a microphone toggle, a way into the Classroom, and the snapshots Agora shares when it asks
what something is (the part it means is marked). Everything the AI says comes from the
one Runtime Authority; this screen only shows it.
"""

import logging

from kivy.uix.screenmanager import Screen
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.scrollview import ScrollView
from kivy.uix.stencilview import StencilView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.graphics import Color, RoundedRectangle, Ellipse, Line
from kivy.graphics.texture import Texture
from kivy.uix.image import Image
from kivy.metrics import dp
from kivy.app import App
from kivy.clock import Clock

from app.ui.components.expressive_face import ExpressiveFace


logger = logging.getLogger(__name__)

AI_BUBBLE = (0.15, 0.25, 0.4, 0.9)
USER_BUBBLE = (0.2, 0.5, 0.9, 0.9)
MIC_IDLE = (0.9, 0.3, 0.4, 1)
MIC_ON = (0.3, 0.7, 0.4, 1)
BUBBLE_SHARE = 0.78  # widest a bubble may be, as a share of the chat width


class FaceStage(FloatLayout, StencilView):
    """Holds the AI's face and clips it, so moves stay inside the stage."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(1, 1, 1, 0.04)
            self._panel = RoundedRectangle(pos=self.pos, size=self.size,
                                           radius=[dp(24)])
            Color(0.2, 0.6, 1.0, 0.08)
            self._glow = Ellipse(pos=self.pos, size=(0, 0))
        self.bind(pos=self._redraw, size=self._redraw)

    def _redraw(self, *args):
        self._panel.pos = self.pos
        self._panel.size = self.size
        side = min(self.width, self.height) * 0.9
        self._glow.size = (side, side)
        self._glow.pos = (self.center_x - side / 2, self.center_y - side / 2)


class ChatBubble(Label):
    """One message: a rounded bubble that hugs short text and wraps long text."""

    def __init__(self, text, is_ai, **kwargs):
        super().__init__(
            text=text,
            font_size=dp(15),
            color=(1, 1, 1, 1),
            halign='left',
            valign='middle',
            size_hint=(None, None),
            padding=[dp(14), dp(10), dp(14), dp(10)],
            **kwargs
        )
        self.is_ai = is_ai
        with self.canvas.before:
            Color(*(AI_BUBBLE if is_ai else USER_BUBBLE))
            self._bg = RoundedRectangle(pos=self.pos, size=self.size,
                                        radius=[dp(16)])
        self.bind(pos=self._redraw, size=self._redraw)

    def _redraw(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size

    def fit(self, max_width):
        """Size to the text's natural width, wrapping once it reaches max_width."""
        pad_x = self.padding[0] + self.padding[2]
        self.text_size = (None, None)
        self.texture_update()
        if self.texture_size[0] > max_width:
            self.text_size = (max(dp(40), max_width - pad_x), None)
            self.texture_update()
        self.size = self.texture_size


class SnapshotBubble(BoxLayout):
    """A picture Agora took, with the part it is asking about marked."""

    def __init__(self, snapshot, box, **kwargs):
        super().__init__(orientation="vertical", size_hint=(None, None),
                         padding=[dp(6), dp(6), dp(6), dp(6)], **kwargs)
        self.box = box
        texture = Texture.create(size=(snapshot.width, snapshot.height), colorfmt="rgb")
        texture.blit_buffer(snapshot.rgb, colorfmt="rgb", bufferfmt="ubyte")
        texture.flip_vertical()   # rows arrive top first
        texture.mag_filter = "linear"
        self.image = Image(texture=texture, allow_stretch=True, keep_ratio=True)
        self.add_widget(self.image)
        self.aspect = snapshot.width / float(snapshot.height or 1)
        with self.canvas.before:
            Color(*AI_BUBBLE)
            self._bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
        with self.canvas.after:
            Color(1.0, 0.85, 0.2, 1)
            self._mark = Line(rectangle=(0, 0, 0, 0), width=dp(1.6))
        self.bind(pos=self._redraw, size=self._redraw)
        self.image.bind(pos=self._redraw, size=self._redraw)

    def fit(self, max_width):
        height = dp(170)
        width = min(max_width, height * self.aspect)
        self.size = (width + dp(12), width / self.aspect + dp(12))

    def _redraw(self, *args):
        self._bg.pos = self.pos
        self._bg.size = self.size
        shown_w, shown_h = self.image.norm_image_size
        x0 = self.image.center_x - shown_w / 2
        y0 = self.image.center_y - shown_h / 2
        left, top, w, h = self.box
        self._mark.rectangle = (x0 + left * shown_w,
                                y0 + (1.0 - top - h) * shown_h,
                                w * shown_w, h * shown_h)


class CompanionScreen(Screen):
    """Active Agora companion UI, connected through the one Runtime Authority."""

    is_listening = False

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ai_instance = None
        self.runtime = None
        self.face = None
        self._bubbles = []
        Clock.schedule_once(self._build_ui, 0)

    def _build_ui(self, *args):
        self.clear_widgets()

        root = FloatLayout()

        # Background
        with root.canvas.before:
            Color(0.015, 0.015, 0.06, 1)
            self.bg = RoundedRectangle(pos=root.pos, size=root.size)

            Color(0.3, 0.1, 0.4, 0.3)
            Ellipse(pos=(dp(-80), dp(500)), size=(dp(350), dp(350)))

            Color(0.1, 0.3, 0.4, 0.25)
            Ellipse(pos=(dp(200), dp(-80)), size=(dp(300), dp(300)))

        root.bind(pos=self._update_bg, size=self._update_bg)

        # Content
        content = BoxLayout(
            orientation='vertical',
            padding=[dp(12), dp(10)],
            spacing=dp(10),
            pos_hint={'center_x': 0.5, 'center_y': 0.5},
            size_hint=(1, 1)
        )

        # Header
        header = BoxLayout(
            orientation='horizontal',
            size_hint_y=None,
            height=dp(52),
            padding=[dp(10), 0]
        )

        with header.canvas.before:
            Color(1, 1, 1, 0.06)
            RoundedRectangle(
                pos=header.pos,
                size=header.size,
                radius=[dp(15)]
            )

        header.bind(pos=self._update_header, size=self._update_header)

        self.title_label = Label(
            text='AI Companion',
            font_size=dp(20),
            bold=True,
            color=(1, 1, 1, 1)
        )
        header.add_widget(self.title_label)

        back_btn = Button(
            text='Back',
            font_size=dp(14),
            background_color=(0, 0, 0, 0),
            color=(0.6, 0.8, 1, 1),
            size_hint_x=None,
            width=dp(60)
        )
        back_btn.bind(on_release=self._go_back)
        header.add_widget(back_btn)

        content.add_widget(header)

        # The AI's own procedural face (owned by the AI, not a placeholder),
        # on a stage that keeps its moves from drawing over the chat.
        self.face_container = FaceStage(size_hint_y=0.38)
        content.add_widget(self.face_container)
        self.status_label = Label(
            text="Connecting...", font_size=dp(13),
            color=(0.6, 0.8, 1, 0.9),
            size_hint_y=None, height=dp(22)
        )
        content.add_widget(self.status_label)

        # Chat area
        self.chat_scroll = ScrollView(
            size_hint_y=0.62,
            do_scroll_x=False,
            bar_width=dp(3)
        )

        self.chat_container = BoxLayout(
            orientation='vertical',
            padding=[dp(6), dp(6)],
            spacing=dp(8),
            size_hint_y=None
        )
        self.chat_container.bind(minimum_height=self.chat_container.setter('height'))
        self.chat_container.bind(width=self._refit_bubbles)

        self.chat_scroll.add_widget(self.chat_container)
        content.add_widget(self.chat_scroll)

        # The AI owns its greeting and all subsequent response text.

        # Input area
        input_box = BoxLayout(
            orientation='horizontal',
            size_hint_y=None,
            height=dp(56),
            padding=[dp(8), dp(6)],
            spacing=dp(8)
        )

        with input_box.canvas.before:
            Color(1, 1, 1, 0.06)
            RoundedRectangle(
                pos=input_box.pos,
                size=input_box.size,
                radius=[dp(20)]
            )

        input_box.bind(pos=self._update_input_box, size=self._update_input_box)

        self.text_input = TextInput(
            hint_text='Type a message...',
            font_size=dp(16),
            background_color=(0, 0, 0, 0),
            foreground_color=(1, 1, 1, 1),
            hint_text_color=(0.5, 0.5, 0.6, 1),
            cursor_color=(0.5, 0.8, 1, 1),
            multiline=False,
            size_hint_x=0.75
        )
        self.text_input.bind(on_text_validate=self._send_message)
        input_box.add_widget(self.text_input)

        send_btn = Button(
            text='Send',
            font_size=dp(14),
            bold=True,
            background_color=(0.2, 0.5, 0.9, 1),
            color=(1, 1, 1, 1),
            size_hint_x=0.25
        )
        send_btn.bind(on_release=self._send_message)
        input_box.add_widget(send_btn)

        content.add_widget(input_box)

        # Mic button: tap once to start listening, tap again to stop.
        self.mic_btn = Button(
            text='Tap to Speak',
            font_size=dp(14),
            bold=True,
            background_color=MIC_IDLE,
            color=(1, 1, 1, 1),
            size_hint_y=None,
            height=dp(48)
        )
        self.mic_btn.bind(on_release=self._toggle_listening)
        content.add_widget(self.mic_btn)

        tools_row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(30))
        export_log = Button(text="Export interaction log",
                            font_size=dp(12), background_color=(0,0,0,0),
                            color=(0.7,0.7,0.8,1))
        export_log.bind(on_release=self._export_log)
        erase_voice = Button(text="Delete local voice-learning data",
                             font_size=dp(12), background_color=(0,0,0,0),
                             color=(0.7,0.7,0.8,1))
        erase_voice.bind(on_release=self._confirm_voice_erase)
        classroom = Button(text="Classroom", font_size=dp(12), background_color=(0,0,0,0),
                           color=(0.6,0.8,1,1), size_hint_x=0.5)
        classroom.bind(on_release=self._open_classroom)
        tools_row.add_widget(classroom)
        tools_row.add_widget(export_log)
        tools_row.add_widget(erase_voice)
        content.add_widget(tools_row)

        root.add_widget(content)
        self.add_widget(root)

    def _open_classroom(self, *args):
        """Datasets the owner feeds the companion to learn from (screens/classroom.py)."""
        App.get_running_app().screen_manager.current = 'classroom'

    def _export_log(self, *args):
        """Save the whole conversation, journal and any crash records to a file."""
        try:
            where = App.get_running_app().export_interaction_log()
            self.status_label.text = f"Log saved to {where}"
        except Exception as exc:
            logger.error(f"[COMPANION] Log export failed: {exc}", exc_info=True)
            self.status_label.text = f"Could not export the log: {exc}"

    def _confirm_voice_erase(self, *args):
        """Owner-confirmed deletion; birth and its specialization stay frozen."""
        from kivy.uix.popup import Popup
        box = BoxLayout(orientation="vertical",padding=16,spacing=12)
        box.add_widget(Label(
            text="Remove locally learned name pronunciations and speaker features? "
                 "Your companion's birth identity and memories stay intact.",
            text_size=(dp(270),None),halign="center"))
        actions=BoxLayout(orientation="horizontal",size_hint_y=None,height=dp(48))
        cancel=Button(text="Keep")
        erase=Button(text="Erase Voice Data")
        actions.add_widget(cancel)
        actions.add_widget(erase)
        box.add_widget(actions)
        popup=Popup(title="Voice-data privacy",content=box,
                    size_hint=(.9,.45),auto_dismiss=True)
        cancel.bind(on_release=lambda *_:popup.dismiss())

        def confirm(*_):
            try:
                App.get_running_app().delete_companion_voice_data()
                self.status_label.text="Local voice data erased. Birth unchanged."
            except Exception as exc:
                self.status_label.text=f"Could not erase voice data: {exc}"
            popup.dismiss()
        erase.bind(on_release=confirm)
        popup.open()

    # ------------------------------------------------------------------
    # Chat bubbles
    # ------------------------------------------------------------------

    def _bubble_max_width(self):
        width = self.chat_container.width - dp(12)
        if width <= dp(150):
            # Before the first layout pass the container is still 100px wide.
            width = max(width, dp(300))
        return width * BUBBLE_SHARE

    def _add_message(self, text, is_ai=False):
        if not hasattr(self, "chat_container"):
            return
        bubble = ChatBubble(text, is_ai)
        bubble.fit(self._bubble_max_width())

        row = BoxLayout(orientation='horizontal', size_hint_y=None,
                        height=bubble.height)
        bubble.bind(height=row.setter('height'))
        if is_ai:
            row.add_widget(bubble)
            row.add_widget(Widget())
        else:
            row.add_widget(Widget())
            row.add_widget(bubble)

        self._bubbles.append(bubble)
        self.chat_container.add_widget(row)
        Clock.schedule_once(self._scroll_to_latest, 0)

    def _refit_bubbles(self, *args):
        max_width = self._bubble_max_width()
        for bubble in self._bubbles:
            bubble.fit(max_width)
        Clock.schedule_once(self._scroll_to_latest, 0)

    def _scroll_to_latest(self, *args):
        if hasattr(self, "chat_scroll"):
            self.chat_scroll.scroll_y = 0

    def show_heard_text(self, text):
        """Show words the microphone heard as the owner's message."""
        if text and text.strip():
            self._add_message(text.strip(), is_ai=False)
            self._face("react_to_message")

    def _update_bg(self, instance, value):
        if hasattr(self, 'bg'):
            self.bg.pos = instance.pos
            self.bg.size = instance.size

    def _update_header(self, instance, value):
        instance.canvas.before.clear()
        with instance.canvas.before:
            Color(1, 1, 1, 0.06)
            RoundedRectangle(
                pos=instance.pos,
                size=instance.size,
                radius=[dp(15)]
            )

    def _update_input_box(self, instance, value):
        instance.canvas.before.clear()
        with instance.canvas.before:
            Color(1, 1, 1, 0.06)
            RoundedRectangle(
                pos=instance.pos,
                size=instance.size,
                radius=[dp(20)]
            )

    # ------------------------------------------------------------------
    # Runtime connection
    # ------------------------------------------------------------------

    def on_enter(self, *args):
        """One activation after onboarding, then reuse the persisted instance."""
        app = App.get_running_app()
        if not getattr(app, "serial_code", ""):
            self._show_speech("Complete onboarding to activate your companion.", False)
            return
        if not getattr(app, "_ai_activated", False):
            first_boot = getattr(app, "_first_boot_pending", False)
            app._first_boot_pending = False
            app._activate_ai(first_boot=first_boot)
        elif getattr(app, "ai_instance", None) and self.ai_instance is None:
            self.connect_ai(app.ai_instance, getattr(app, "ai_runtime", None))

    def connect_ai(self, ai_instance, runtime=None):
        """Connect the original face and runtime authority without cloning them."""
        self.ai_instance = ai_instance
        self.runtime = runtime

        audio = getattr(runtime, "audio", None) if runtime is not None else None
        if audio is not None and hasattr(audio, "warm_up"):
            try:
                audio.warm_up()
            except Exception as exc:
                logger.warning(f"[COMPANION] Audio warm-up failed: {exc}")

        def attach(dt):
            if not hasattr(self, "face_container"):
                Clock.schedule_once(attach, 0.05)
                return
            self.face_container.clear_widgets()
            # The chat face is Agora's expressive character. The AI's own
            # face rig keeps running its logic off screen.
            if self.face is None:
                self.face = ExpressiveFace()
            self.face.connect_ai(ai_instance)
            theme = getattr(App.get_running_app(), "theme", None)
            if theme is not None:
                self.face.set_theme(theme)
            if self.face.parent is not None:
                self.face.parent.remove_widget(self.face)
            self.face.size_hint = (1, 1)
            self.face.pos_hint = {'center_x': 0.5, 'center_y': 0.5}
            self.face_container.add_widget(self.face)
            self.face.express("dramatic_entrance")
            name = getattr(ai_instance, "ai_name", None) or getattr(ai_instance, "name", None)
            if isinstance(name, str) and name.strip():
                self.title_label.text = name.strip()
            self.status_label.text = "Ready" if runtime is not None else "Connecting..."
        Clock.schedule_once(attach, 0)

    def _show_speech(self, text, is_ai=True):
        """The runtime adapter supplies actual text from text/ASR processing."""
        if not hasattr(self, "status_label"):
            return
        if text in ("Listening...", "Thinking...", "Consolidating..."):
            self.status_label.text = text
            if text == "Listening...":
                self._face("start_listening")
            else:
                self._face("start_thinking")
        elif is_ai and text:
            self.status_label.text = "Speaking"
            self._add_message(text, is_ai=True)
            self._face("start_speaking", text)
        elif text:
            self.status_label.text = text

    def _hide_speech(self):
        if hasattr(self, "status_label"):
            self.status_label.text = "Ready"
        self._face("go_idle", self._is_introvert())

    # ------------------------------------------------------------------
    # Face hooks (the runtime calls the two on_* methods)
    # ------------------------------------------------------------------

    def _face(self, method, *args):
        face = getattr(self, "face", None)
        hook = getattr(face, method, None) if face is not None else None
        if callable(hook):
            try:
                hook(*args)
            except Exception as exc:
                logger.debug(f"[COMPANION] Face {method} failed: {exc}")

    def _is_introvert(self):
        mode = getattr(self.runtime, "mode", None) if self.runtime is not None else None
        return getattr(mode, "value", mode) != "extrovert"

    def on_tts_phoneme(self, phoneme):
        self._face("on_phoneme", phoneme)

    def on_ai_speaking_end(self):
        self._face("stop_speaking")

    # What the companion sees and hears, passed on by the runtime.
    def on_seen(self, seen):
        self._face("on_seen", seen)

    def on_person_present(self, present):
        self._face("on_person_present", present)

    def on_heard(self, prosody):
        self._face("on_heard", prosody)

    def on_intent(self, intent):
        self._face("on_intent", intent)

    def on_sound(self, sound):
        self._face("on_sound", sound)

    def on_voice(self, voice):
        self._face("on_voice", voice)

    def on_snapshot_question(self, info):
        """Show the picture Agora is asking about; the question follows as speech."""
        snapshot = (info or {}).get("snapshot")
        if snapshot is None or not hasattr(self, "chat_container"):
            return
        try:
            bubble = SnapshotBubble(snapshot, info.get("box") or (0.25, 0.25, 0.5, 0.5))
        except Exception as e:
            logger.warning(f"[COMPANION] Could not show snapshot: {e}")
            return
        bubble.fit(self._bubble_max_width())
        row = BoxLayout(orientation='horizontal', size_hint_y=None, height=bubble.height)
        bubble.bind(height=row.setter('height'))
        row.add_widget(bubble)
        row.add_widget(Widget())
        self._bubbles.append(bubble)
        self.chat_container.add_widget(row)
        Clock.schedule_once(self._scroll_to_latest, 0)

    def _send_message(self, *args):
        if not hasattr(self, "text_input"):
            return
        message = self.text_input.text.strip()
        if not message:
            return
        if self.runtime is None:
            self.status_label.text = "Companion is still connecting"
            return
        self.text_input.text = ""
        self._add_message(message, is_ai=False)
        self._face("react_to_message")
        # Typed messages follow the same Runtime path as recognized voice.
        Clock.schedule_once(lambda dt: self.runtime._process_text_input(message), 0)

    # ------------------------------------------------------------------
    # Microphone
    # ------------------------------------------------------------------

    def _toggle_listening(self, *args):
        if self.is_listening:
            self._stop_listening()
        else:
            self._start_listening()

    def listen_for_assist(self, tries: int = 20):
        """Called from the phone's assist button or gesture: start listening as soon as
        Agora is connected (it may still be waking up), unless it already is."""
        if self.is_listening:
            return
        if self.runtime is None:
            if tries > 0:
                Clock.schedule_once(lambda *_: self.listen_for_assist(tries - 1), 0.5)
            return
        self._start_listening()

    def _start_listening(self, *args):
        if self.runtime is None:
            self.status_label.text = "Microphone not connected"
            return
        self.is_listening = bool(self.runtime.enable_listening())
        if self.is_listening:
            self.mic_btn.text = "Listening... tap to stop"
            self.mic_btn.background_color = MIC_ON
            return
        self.mic_btn.text = "Microphone unavailable"
        self.mic_btn.background_color = MIC_IDLE
        problem = getattr(self.runtime, "listen_problem", None)
        if problem:
            self.status_label.text = problem
        Clock.schedule_once(self._reset_mic_label, 4.0)

    def _stop_listening(self, *args):
        # Runtime manages continuous ASR and the introvert/extrovert policy.
        if self.runtime is not None and hasattr(self.runtime, "disable_listening"):
            try:
                self.runtime.disable_listening()
            except Exception as exc:
                logger.warning(f"[COMPANION] Could not stop listening: {exc}")
        self.is_listening = False
        self._reset_mic_label()

    def _reset_mic_label(self, *args):
        if not self.is_listening and hasattr(self, "mic_btn"):
            self.mic_btn.text = "Tap to Speak"
            self.mic_btn.background_color = MIC_IDLE

    def _go_back(self, *args):
        app = App.get_running_app()
        app.screen_manager.current = 'platform_home'
