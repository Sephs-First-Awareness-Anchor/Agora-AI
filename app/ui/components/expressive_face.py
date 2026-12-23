#!/usr/bin/env python3
"""
Agora AI - Expressive Face
==========================
Authored by Sunni (Sir) Morningstar and Cael Devo.

Agora's living face: two glowing eyes, brows and a mouth that bounce,
squash, stretch and rearrange themselves, in Agora's own look (tinted by
the owner's favorite color). It is a big, playful screen character, not
a static icon:

- idle life: blinks, glances around, breathes, and now and then does
  something expressive on its own (wink, grin, peek, bounce, feature
  shuffle), chosen from the AI's current mood
- listens with wide eyes and raised brows, thinks with a sideways look,
  and talks with a mouth driven by the speech's phonemes and a bobbing head
- reacts when the owner sends a message or taps the face
- its personality (from its birth traits and what it has learned) sets how
  often it does something on its own, which expressions it favours and
  how lively its movement is
- reacts to what the camera sees (someone arriving, sudden movement, a
  new thing held up, the room getting dark), to how loudly the owner
  spoke, and to what kind of thing they said (a question, thanks...)
- an introvert companion rests as a small bubble in a corner when idle
  and springs back to full size when the conversation resumes

The face owns its own animation loops; the chat screen tells it what the
conversation is doing (listening, thinking, speaking, idle).
"""

import logging
import math
import random
import time

from engine.agora_senses import companion_personality

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.graphics import (
    Color, Ellipse, Line, PopMatrix, PushMatrix, Rotate, Scale, Translate)
from kivy.properties import BooleanProperty, ListProperty, NumericProperty
from kivy.uix.widget import Widget

logger = logging.getLogger(__name__)

# Mouth shapes for speech: (open, width). Letters approximate phonemes.
_MOUTH_SHAPES = {
    "a": (0.75, 0.75), "e": (0.45, 0.9), "i": (0.35, 0.85), "o": (0.7, 0.5),
    "u": (0.45, 0.4), "y": (0.35, 0.8),
    "m": (0.02, 0.6), "b": (0.02, 0.6), "p": (0.02, 0.6),
    "f": (0.15, 0.7), "v": (0.15, 0.7), "w": (0.35, 0.45),
}
_DEFAULT_SHAPE = (0.4, 0.7)

# Properties that one named expression may animate; cancelled before reuse.
_FEATURES = ("eye_open_l", "eye_open_r", "eye_width", "eye_height", "pupil_dilate",
             "mouth_open", "mouth_width", "mouth_curve", "mouth_skew",
             "brow_raise_l", "brow_raise_r", "lid_droop", "squint",
             "face_scale", "face_rotation", "face_alpha", "eye_separation",
             "stretch_x", "stretch_y", "gaze_x", "gaze_y")


class ExpressiveFace(Widget):
    """Agora's animated face, drawn procedurally to fill its widget."""

    # === Features ===
    eye_open_l = NumericProperty(1.0)
    eye_open_r = NumericProperty(1.0)
    eye_width = NumericProperty(1.0)
    eye_height = NumericProperty(1.0)
    gaze_x = NumericProperty(0.0)
    gaze_y = NumericProperty(0.0)
    pupil_dilate = NumericProperty(1.0)

    mouth_open = NumericProperty(0.1)
    mouth_width = NumericProperty(0.65)
    mouth_curve = NumericProperty(0.3)   # -1 frown to +1 smile
    mouth_skew = NumericProperty(0.0)

    brow_raise_l = NumericProperty(0.0)
    brow_raise_r = NumericProperty(0.0)
    lid_droop = NumericProperty(0.0)
    squint = NumericProperty(0.0)

    # === Position and transform (face_x/face_y are 0-1 within the widget) ===
    face_x = NumericProperty(0.5)
    face_y = NumericProperty(0.5)
    face_scale = NumericProperty(1.0)
    face_rotation = NumericProperty(0.0)
    face_alpha = NumericProperty(1.0)

    # === Morphing ===
    eye_separation = NumericProperty(1.0)
    stretch_x = NumericProperty(1.0)
    stretch_y = NumericProperty(1.0)
    wobble = NumericProperty(0.0)

    # === State ===
    is_bubble = BooleanProperty(False)
    is_speaking = BooleanProperty(False)
    is_listening = BooleanProperty(False)
    is_thinking = BooleanProperty(False)

    # === Colors (Agora's own look; tinted by the owner's theme) ===
    eye_color = ListProperty([0.2, 0.75, 1.0, 1.0])
    glow_color = ListProperty([0.2, 0.55, 1.0, 0.22])
    mouth_color = ListProperty([0.95, 0.97, 1.0, 1.0])

    IDLE_BUBBLE_SCALE = 0.45
    BUBBLE_SPOT = (0.84, 0.24)

    def __init__(self, **kwargs):
        kwargs.setdefault("size_hint", (1, 1))
        super().__init__(**kwargs)
        self.ai = None
        self.theme = None

        now = time.time()
        self._phase = random.uniform(0, 10)
        self._next_blink = now + random.uniform(1.5, 4.0)
        self._next_glance = now + random.uniform(1.0, 3.0)
        self._next_creative = now + random.uniform(5.0, 9.0)
        self._expression_until = 0.0
        self._target_x, self._target_y = 0.5, 0.5
        self._move_speed = 3.0          # fraction of the gap closed per second
        self._last_phoneme_at = 0.0
        self._speak_stop_event = None
        self._idle_after_speech = None
        self._events = []
        self._needs_redraw = True
        # Behaviour levels from birth traits and learning (0..1).
        self.personality = companion_personality()
        self._personality_synced = 0.0
        self._last_seen_reaction = 0.0

        self.bind(pos=self._request_redraw, size=self._request_redraw)
        for prop in _FEATURES + ("face_x", "face_y", "wobble", "is_bubble",
                                 "eye_color", "glow_color", "mouth_color"):
            self.bind(**{prop: self._request_redraw})

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def on_parent(self, widget, parent):
        if parent is not None:
            self.start()
        else:
            self.cleanup()

    def start(self):
        if self._events:
            return
        self._events = [Clock.schedule_interval(self._render_loop, 1 / 60.0),
                        Clock.schedule_interval(self._behavior_loop, 1 / 30.0)]

    def cleanup(self):
        """Cancel scheduled events so a detached face costs nothing."""
        for event in self._events:
            event.cancel()
        self._events = []
        if self._speak_stop_event is not None:
            self._speak_stop_event.cancel()
            self._speak_stop_event = None
        Animation.cancel_all(self)

    def connect_ai(self, ai_instance):
        """Read mood and personality from the AI; the face animates itself."""
        self.ai = ai_instance
        self.sync_personality()

    def sync_personality(self):
        """Fold birth traits and learned parameters into behaviour levels."""
        self._personality_synced = time.time()
        ai = self.ai
        if ai is None:
            return
        birth = getattr(getattr(ai, "onboarding_profile", None), "birth_record", None)
        params = None
        governor = getattr(ai, "governor", None)
        if governor is not None:
            try:
                params = governor.get_personalized_parameters()
            except Exception:
                params = None
        presence = getattr(getattr(ai, "energy", None), "presence", None)
        try:
            self.personality = companion_personality(birth, params, presence)
        except Exception as exc:
            logger.debug(f"[FACE] Personality unavailable: {exc}")

    def set_theme(self, theme):
        """Tint the face with the owner's theme colors."""
        self.theme = theme
        if not theme:
            return
        try:
            colors = theme.get_face_colors()
            self.eye_color = list(colors["eye_color"])[:3] + [1.0]
            self.glow_color = list(colors["glow_color"])[:3] + [0.22]
            self.mouth_color = list(colors["mouth_color"])[:3] + [1.0]
        except Exception as exc:
            logger.debug(f"[FACE] Theme colors unavailable: {exc}")

    def _request_redraw(self, *args):
        self._needs_redraw = True

    # ------------------------------------------------------------------
    # Animation helpers
    # ------------------------------------------------------------------

    def _play(self, anim, hold=0.0):
        """Start an expression, cancelling whatever was moving those features."""
        try:
            props = [p for p in _FEATURES if p in anim.animated_properties]
        except Exception:
            props = []
        if props:
            Animation.cancel_all(self, *props)
        anim.start(self)
        self._expression_until = max(self._expression_until,
                                     time.time() + anim.duration + hold)

    @staticmethod
    def _seq(*steps):
        """Chain (properties, duration[, easing]) steps into one Animation."""
        anim = None
        for step in steps:
            props, duration = step[0], step[1]
            t = step[2] if len(step) > 2 else "out_quad"
            part = Animation(duration=duration, t=t, **props)
            anim = part if anim is None else anim + part
        return anim

    def _mood(self):
        affect = getattr(self.ai, "affect", None) if self.ai else None
        try:
            valence = float(getattr(affect, "valence", 0.2) or 0.0)
            arousal = float(getattr(affect, "arousal", 0.4) or 0.0)
        except (TypeError, ValueError):
            valence, arousal = 0.2, 0.4
        return max(-1.0, min(1.0, valence)), max(0.0, min(1.0, arousal))

    def _busy(self):
        return time.time() < self._expression_until

    # ------------------------------------------------------------------
    # Loops
    # ------------------------------------------------------------------

    def _behavior_loop(self, dt):
        now = time.time()
        self._phase += dt

        # Learned parameters drift, so the personality is re-read now and then.
        if now - self._personality_synced > 20.0:
            self.sync_personality()

        # Glide toward the target spot, with a little overshoot wobble.
        step = min(1.0, self._move_speed * dt)
        self.face_x += (self._target_x - self.face_x) * step
        self.face_y += (self._target_y - self.face_y) * step
        if self.wobble > 0.001:
            self.wobble *= 0.94
        else:
            self.wobble = 0.0

        # Always alive: breathing redraws every tick.
        self._needs_redraw = True

        if not self.is_speaking and now >= self._next_blink:
            self._blink(both=random.random() > 0.08)
            self._next_blink = now + random.uniform(2.2, 5.5)

        if self.is_speaking:
            self._speech_motion(now)
            return
        if self.is_bubble:
            return

        if not self._busy():
            self._follow_mood(dt)
            if now >= self._next_glance and not self.is_listening:
                self._glance()
                self._next_glance = now + random.uniform(1.2, 3.5)
            if (now >= self._next_creative and not self.is_listening
                    and not self.is_thinking):
                self.express(self._pick_expression())
                self._next_creative = now + self._creative_gap()

    def _follow_mood(self, dt):
        """Ease the resting expression toward the AI's current mood."""
        valence, arousal = self._mood()
        rate = min(1.0, 1.5 * dt)
        rest_curve = 0.15 + 0.55 * valence
        rest_open = 0.85 + 0.25 * arousal
        self.mouth_curve += (rest_curve - self.mouth_curve) * rate
        self.mouth_open += (0.08 - self.mouth_open) * rate
        if not self.is_listening:
            self.eye_open_l += (rest_open - self.eye_open_l) * rate
            self.eye_open_r += (rest_open - self.eye_open_r) * rate
        self.pupil_dilate += ((0.9 + 0.3 * arousal) - self.pupil_dilate) * rate

    def _speech_motion(self, now):
        """Talking: phoneme mouth shapes, or a natural chatter between them."""
        if now - self._last_phoneme_at > 0.18:
            beat = math.sin(self._phase * 13.0) * 0.5 + 0.5
            beat2 = math.sin(self._phase * 7.3 + 1.0) * 0.5 + 0.5
            target = 0.15 + 0.5 * beat * beat2
            self.mouth_open += (target - self.mouth_open) * 0.5
            self.mouth_width += ((0.6 + 0.2 * beat2) - self.mouth_width) * 0.3
        # Head bob and sway while talking.
        self.face_rotation = math.sin(self._phase * 2.1) * 4.0
        self.stretch_y = 1.0 + math.sin(self._phase * 4.2) * 0.025
        self.stretch_x = 2.0 - self.stretch_y

    def _glance(self):
        gx = random.choice([-0.55, -0.3, 0.0, 0.0, 0.3, 0.55])
        gy = random.choice([-0.25, 0.0, 0.0, 0.2])
        self._play(Animation(gaze_x=gx, gaze_y=gy, duration=0.18, t="out_quad"))

    def _blink(self, both=True):
        if both:
            anim = self._seq(({"eye_open_l": 0.0, "eye_open_r": 0.0}, 0.06),
                             ({"eye_open_l": 1.0, "eye_open_r": 1.0}, 0.09))
        else:
            eye = random.choice(["eye_open_l", "eye_open_r"])
            anim = self._seq(({eye: 0.0}, 0.08), ({eye: 1.0}, 0.12))
        Animation.cancel_all(self, "eye_open_l", "eye_open_r")
        anim.start(self)

    def _render_loop(self, dt):
        if not self._needs_redraw:
            return
        self._needs_redraw = False
        self.canvas.clear()
        if self.width <= 1 or self.height <= 1:
            return

        breath = 1.0 + math.sin(self._phase * 1.6) * 0.012
        cx = self.x + self.width * self.face_x
        cy = self.y + self.height * self.face_y
        cx += math.sin(self._phase * 9.0) * self.wobble * 14
        cy += math.cos(self._phase * 11.0) * self.wobble * 10

        base = min(self.width, self.height) * 0.62 * self.face_scale
        alpha = self.face_alpha

        with self.canvas:
            PushMatrix()
            Translate(cx, cy)
            Rotate(angle=self.face_rotation, origin=(0, 0))
            Scale(self.stretch_x * breath, self.stretch_y / breath, 1)

            # Soft aura behind the face
            g = self.glow_color
            Color(g[0], g[1], g[2], alpha * g[3] * 0.6)
            aura = base * 1.55
            Ellipse(pos=(-aura / 2, -aura / 2), size=(aura, aura))
            Color(g[0], g[1], g[2], alpha * g[3])
            inner = base * 1.1
            Ellipse(pos=(-inner / 2, -inner / 2), size=(inner, inner))

            sep = base * 0.27 * self.eye_separation
            eye_y = base * 0.12
            eye_size = base * 0.3
            self._draw_eye(-sep, eye_y, eye_size, self.eye_open_l, self.brow_raise_l, True)
            self._draw_eye(sep, eye_y, eye_size, self.eye_open_r, self.brow_raise_r, False)
            self._draw_mouth(0, -base * 0.22, base * 0.5)
            PopMatrix()

    def _draw_eye(self, x, y, size, openness, brow, is_left):
        openness = max(0.04, openness)
        w = size * self.eye_width
        h = size * self.eye_height * 1.15 * openness
        h *= (1.0 - self.lid_droop * 0.35) * (1.0 - self.squint * 0.45)
        alpha = self.face_alpha
        c = self.eye_color

        Color(c[0], c[1], c[2], alpha * 0.35)
        Ellipse(pos=(x - w / 2 - 4, y - h / 2 - 4), size=(w + 8, h + 8))
        Color(c[0], c[1], c[2], alpha)
        Ellipse(pos=(x - w / 2, y - h / 2), size=(w, h))

        if openness > 0.25:
            pw = w * 0.42 * self.pupil_dilate
            ph = min(h * 0.62, pw * 1.15)
            gx = self.gaze_x * (w - pw) * 0.4
            gy = self.gaze_y * max(0.0, h - ph) * 0.4
            Color(0.02, 0.03, 0.08, alpha * 0.92)
            Ellipse(pos=(x - pw / 2 + gx, y - ph / 2 + gy), size=(pw, ph))
            Color(1, 1, 1, alpha * 0.9)
            hl = pw * 0.32
            Ellipse(pos=(x + pw * 0.08 + gx, y + ph * 0.12 + gy), size=(hl, hl))

        # Brows are always drawn; they carry most of the attitude.
        brow_y = y + size * 0.62 + brow * size * 0.32
        tilt = brow * 14 * (-1 if is_left else 1) + self.squint * 10 * (1 if is_left else -1)
        bw = w * 0.85
        Color(c[0], c[1], c[2], alpha * 0.85)
        PushMatrix()
        Translate(x, brow_y)
        Rotate(angle=tilt, origin=(0, 0))
        Line(points=[-bw / 2, 0, bw / 2, 0], width=max(1.5, size * 0.07), cap="round")
        PopMatrix()

    def _draw_mouth(self, x, y, size):
        w = size * self.mouth_width
        opened = max(0.0, self.mouth_open)
        h = size * 0.55 * opened
        curve = self.mouth_curve * size * 0.28
        skew = self.mouth_skew * size * 0.15
        alpha = self.face_alpha
        m = self.mouth_color

        if opened > 0.12:
            # Open mouth: a dark interior with a bright rim, curved by mood.
            Color(0.02, 0.03, 0.08, alpha * 0.9)
            Ellipse(pos=(x - w * 0.4 + skew, y - h / 2 + curve * 0.3), size=(w * 0.8, h))
            Color(m[0], m[1], m[2], alpha)
            Line(ellipse=(x - w * 0.4 + skew, y - h / 2 + curve * 0.3, w * 0.8, h),
                 width=max(1.5, size * 0.035))
        else:
            Color(m[0], m[1], m[2], alpha)
            p0 = (x - w / 2 + skew, y + curve * 0.6)
            p1 = (x - w / 4, y - curve)
            p2 = (x + w / 4, y - curve)
            p3 = (x + w / 2 + skew, y + curve * 0.6)
            Line(bezier=[p0[0], p0[1], p1[0], p1[1], p2[0], p2[1], p3[0], p3[1]],
                 width=max(1.5, size * 0.04), cap="round")

    # ------------------------------------------------------------------
    # Expressions
    # ------------------------------------------------------------------

    def _creative_gap(self):
        """Seconds until the next thing it does on its own.

        An expressive, restless companion acts more often; a calm one less.
        """
        p = self.personality
        liveliness = 0.6 * p.get("expressiveness", 0.5) + 0.4 * p.get("restlessness", 0.4)
        low = 9.0 - 6.0 * liveliness
        return random.uniform(low, low * 2.0)

    def _pick_expression(self):
        """Choose an expression from mood, weighted by personality."""
        valence, arousal = self._mood()
        p = self.personality
        play = p.get("playfulness", 0.5)
        rest = p.get("restlessness", 0.4)
        curious = p.get("curiosity", 0.5)
        weighted = [("head_tilt", 0.6 + curious), ("scanning_look", 0.4 + curious),
                    ("eye_sparkle", 0.5 + 0.5 * p.get("expressiveness", 0.5)),
                    ("feature_shuffle", 0.2 + play)]
        if valence > 0.1:
            weighted += [("big_grin", 0.8), ("happy_bounce", 0.4 + play),
                         ("playful_wink", 0.2 + play), ("side_to_side", 0.3 + rest)]
        if arousal > 0.5:
            weighted += [("eye_widen", 0.6), ("raised_brow", 0.4 + curious),
                         ("peek_from_side", 0.2 + rest), ("bounce_around", 0.1 + rest)]
        if arousal < 0.35:
            weighted += [("slow_blink", 0.8), ("gentle_sway", 0.6), ("dreamy_look", 0.5)]
        if play > 0.55 or random.random() < 0.25:
            weighted += [("sly_smirk", 0.2 + 0.4 * play), ("one_eye_bigger", 0.3 * play),
                         ("wiggly_brows", 0.4 * play), ("squash_pop", 0.4 * play),
                         ("move_to_corner", 0.5 * rest)]
        names = [name for name, _ in weighted]
        weights = [max(0.01, w) for _, w in weighted]
        return random.choices(names, weights=weights)[0]

    def express(self, name):
        """Play a named expression. Unknown names are ignored."""
        handler = getattr(self, f"_x_{name}", None)
        if handler is None:
            return
        try:
            handler()
        except Exception as exc:
            logger.debug(f"[FACE] Expression {name} failed: {exc}")

    def _x_big_grin(self):
        self._play(self._seq(({"mouth_curve": 1.0, "mouth_width": 0.95, "squint": 0.35}, 0.2),
                             ({}, 0.6),
                             ({"mouth_curve": 0.5, "mouth_width": 0.7, "squint": 0.0}, 0.4)))

    def _x_eye_sparkle(self):
        self._play(self._seq(({"pupil_dilate": 1.45, "eye_open_l": 1.15, "eye_open_r": 1.15}, 0.18),
                             ({"pupil_dilate": 1.0, "eye_open_l": 1.0, "eye_open_r": 1.0}, 0.35)))

    def _x_happy_bounce(self):
        self.wobble = 0.35
        self._play(self._seq(({"stretch_y": 1.18, "stretch_x": 0.88}, 0.1),
                             ({"stretch_y": 0.86, "stretch_x": 1.12}, 0.1),
                             ({"stretch_y": 1.06, "stretch_x": 0.96}, 0.1),
                             ({"stretch_y": 1.0, "stretch_x": 1.0}, 0.15, "out_elastic")))

    def _x_squash_pop(self):
        self._play(self._seq(({"stretch_y": 0.7, "stretch_x": 1.3, "eye_open_l": 0.4,
                               "eye_open_r": 0.4}, 0.12),
                             ({"stretch_y": 1.25, "stretch_x": 0.82, "eye_open_l": 1.3,
                               "eye_open_r": 1.3, "mouth_open": 0.6}, 0.12),
                             ({"stretch_y": 1.0, "stretch_x": 1.0, "eye_open_l": 1.0,
                               "eye_open_r": 1.0, "mouth_open": 0.1}, 0.4, "out_elastic")))

    def _x_feature_shuffle(self):
        # The features slide apart and back, like the face rearranging itself.
        self._play(self._seq(({"eye_separation": 1.5, "mouth_width": 1.0}, 0.2),
                             ({"eye_separation": 0.65, "mouth_width": 0.4, "eye_width": 1.25}, 0.2),
                             ({"eye_separation": 1.0, "mouth_width": 0.65, "eye_width": 1.0},
                              0.45, "out_elastic")))

    def _x_playful_wink(self):
        self._play(self._seq(({"eye_open_l": 0.05, "brow_raise_r": 0.4, "mouth_skew": 0.35,
                               "mouth_curve": 0.7}, 0.14),
                             ({}, 0.35),
                             ({"eye_open_l": 1.0, "brow_raise_r": 0.0, "mouth_skew": 0.0}, 0.2)))

    def _x_side_to_side(self):
        self._play(self._seq(({"face_rotation": 10, "gaze_x": 0.5}, 0.25),
                             ({"face_rotation": -10, "gaze_x": -0.5}, 0.4),
                             ({"face_rotation": 0, "gaze_x": 0.0}, 0.25)))

    def _x_head_tilt(self):
        d = random.choice([-1, 1])
        self._play(self._seq(({"face_rotation": 14 * d, "brow_raise_l": 0.25 if d > 0 else 0.0,
                               "brow_raise_r": 0.25 if d < 0 else 0.0}, 0.25),
                             ({}, 0.9),
                             ({"face_rotation": 0, "brow_raise_l": 0.0, "brow_raise_r": 0.0}, 0.3)))

    def _x_eye_widen(self):
        self._play(self._seq(({"eye_open_l": 1.35, "eye_open_r": 1.35,
                               "brow_raise_l": 0.55, "brow_raise_r": 0.55}, 0.15),
                             ({}, 0.5),
                             ({"eye_open_l": 1.0, "eye_open_r": 1.0,
                               "brow_raise_l": 0.0, "brow_raise_r": 0.0}, 0.3)))

    def _x_raised_brow(self):
        side = random.choice(["brow_raise_l", "brow_raise_r"])
        self._play(self._seq(({side: 0.7, "mouth_skew": 0.2}, 0.18), ({}, 0.8),
                             ({side: 0.0, "mouth_skew": 0.0}, 0.25)))

    def _x_scanning_look(self):
        self._play(self._seq(({"gaze_x": -0.8}, 0.3), ({"gaze_x": 0.8}, 0.6),
                             ({"gaze_x": 0.0}, 0.3)))

    def _x_slow_blink(self):
        self._play(self._seq(({"eye_open_l": 0.0, "eye_open_r": 0.0}, 0.3), ({}, 0.25),
                             ({"eye_open_l": 1.0, "eye_open_r": 1.0}, 0.4)))

    def _x_gentle_sway(self):
        self._play(self._seq(({"face_rotation": 6}, 0.9, "in_out_sine"),
                             ({"face_rotation": -6}, 1.6, "in_out_sine"),
                             ({"face_rotation": 0}, 0.9, "in_out_sine")))

    def _x_dreamy_look(self):
        self._play(self._seq(({"gaze_x": 0.4, "gaze_y": 0.5, "lid_droop": 0.4,
                               "mouth_curve": 0.45}, 0.5), ({}, 1.2),
                             ({"gaze_x": 0.0, "gaze_y": 0.0, "lid_droop": 0.0}, 0.5)))

    def _x_sly_smirk(self):
        self._play(self._seq(({"mouth_curve": 0.45, "mouth_skew": 0.55, "eye_open_l": 0.65,
                               "brow_raise_r": 0.35}, 0.25), ({}, 0.9),
                             ({"mouth_skew": 0.0, "eye_open_l": 1.0, "brow_raise_r": 0.0}, 0.3)))

    def _x_one_eye_bigger(self):
        self._play(self._seq(({"eye_open_r": 1.5, "eye_open_l": 0.55}, 0.18), ({}, 0.7),
                             ({"eye_open_r": 1.0, "eye_open_l": 1.0}, 0.25)))

    def _x_wiggly_brows(self):
        steps = []
        for _ in range(3):
            steps.append(({"brow_raise_l": 0.55, "brow_raise_r": -0.15}, 0.12))
            steps.append(({"brow_raise_l": -0.15, "brow_raise_r": 0.55}, 0.12))
        steps.append(({"brow_raise_l": 0.0, "brow_raise_r": 0.0}, 0.2))
        self._play(self._seq(*steps))

    def _x_dramatic_gasp(self):
        self._play(self._seq(({"mouth_open": 0.85, "mouth_width": 0.5, "eye_open_l": 1.45,
                               "eye_open_r": 1.45, "brow_raise_l": 0.75,
                               "brow_raise_r": 0.75, "stretch_y": 1.12}, 0.14),
                             ({}, 0.45),
                             ({"mouth_open": 0.1, "mouth_width": 0.65, "eye_open_l": 1.0,
                               "eye_open_r": 1.0, "brow_raise_l": 0.0, "brow_raise_r": 0.0,
                               "stretch_y": 1.0}, 0.4)))

    def _x_lean_forward(self):
        self._play(self._seq(({"face_scale": 1.12, "eye_open_l": 1.2, "eye_open_r": 1.2,
                               "brow_raise_l": 0.3, "brow_raise_r": 0.3}, 0.22),
                             ({}, 0.5),
                             ({"face_scale": 1.0, "eye_open_l": 1.0, "eye_open_r": 1.0,
                               "brow_raise_l": 0.0, "brow_raise_r": 0.0}, 0.35)))

    def _x_move_to_corner(self):
        self._target_x, self._target_y = random.choice(
            [(0.3, 0.62), (0.7, 0.62), (0.3, 0.4), (0.7, 0.4)])
        self._move_speed = 2.5
        self.wobble = 0.15
        self._expression_until = time.time() + 2.0
        Clock.schedule_once(lambda dt: self._x_move_to_center(), 2.2)

    def _x_move_to_center(self):
        if self.is_bubble:
            return
        self._target_x, self._target_y = 0.5, 0.5
        self._move_speed = 3.0

    def _x_peek_from_side(self):
        left = random.random() < 0.5
        self._target_x = 0.2 if left else 0.8
        self._move_speed = 4.0
        self._play(Animation(face_rotation=18 if left else -18,
                             gaze_x=0.8 if left else -0.8, duration=0.3), hold=1.6)

        def back(dt):
            self._x_move_to_center()
            Animation(face_rotation=0, gaze_x=0.0, duration=0.35).start(self)
        Clock.schedule_once(back, 1.6)

    def _x_bounce_around(self):
        spots = [(0.35, 0.6), (0.65, 0.6), (0.65, 0.42), (0.35, 0.42), (0.5, 0.5)]
        self._move_speed = 6.0
        self._expression_until = time.time() + 0.35 * len(spots) + 0.3

        def hop(i):
            if i < len(spots) and not self.is_speaking and not self.is_bubble:
                self._target_x, self._target_y = spots[i]
                self.wobble = 0.25
                Clock.schedule_once(lambda dt: hop(i + 1), 0.35)
            else:
                self._x_move_to_center()
        hop(0)

    def _x_dramatic_entrance(self):
        self.face_scale = 0.5
        self.wobble = 0.4
        self._play(self._seq(({"face_scale": 1.15, "face_alpha": 1.0, "mouth_curve": 0.6}, 0.25),
                             ({"face_scale": 1.0}, 0.35, "out_elastic")))

    # ------------------------------------------------------------------
    # Conversation states (called by the chat screen)
    # ------------------------------------------------------------------

    def wake(self):
        """Spring back from the resting bubble to the full face."""
        self._idle_after_speech = None
        if self.is_bubble:
            self.is_bubble = False
            self._x_move_to_center()
            self._move_speed = 5.0
            self._x_dramatic_entrance()
        elif self.face_alpha < 1.0 or self.lid_droop > 0.0:
            Animation(face_alpha=1.0, lid_droop=0.0, duration=0.2).start(self)

    def start_listening(self):
        self.wake()
        self.is_thinking = False
        self.is_listening = True
        self._play(Animation(eye_open_l=1.2, eye_open_r=1.2, brow_raise_l=0.25,
                             brow_raise_r=0.25, gaze_x=0.0, gaze_y=0.0,
                             face_scale=1.05, duration=0.25, t="out_back"))

    def stop_listening(self):
        self.is_listening = False
        self._play(Animation(eye_open_l=1.0, eye_open_r=1.0, brow_raise_l=0.0,
                             brow_raise_r=0.0, face_scale=1.0, duration=0.25))

    def start_thinking(self):
        self.wake()
        self.is_listening = False
        self.is_thinking = True
        side = random.choice([-1, 1])
        self._play(Animation(gaze_x=0.6 * side, gaze_y=0.55, eye_open_l=0.85,
                             eye_open_r=0.85, mouth_skew=0.3 * side, mouth_open=0.05,
                             brow_raise_l=0.35 if side < 0 else 0.0,
                             brow_raise_r=0.35 if side > 0 else 0.0,
                             face_rotation=6 * side, duration=0.35, t="out_quad"), hold=0.3)

    def stop_thinking(self):
        if not self.is_thinking:
            return
        self.is_thinking = False
        self._play(Animation(gaze_x=0.0, gaze_y=0.0, eye_open_l=1.0, eye_open_r=1.0,
                             mouth_skew=0.0, brow_raise_l=0.0, brow_raise_r=0.0,
                             face_rotation=0.0, duration=0.25))

    def start_speaking(self, text=""):
        """Talk: mouth and head move until stop_speaking (or a safety timeout)."""
        self.wake()
        self.stop_thinking()
        self.is_listening = False
        self.is_speaking = True
        Animation.cancel_all(self, "mouth_open", "mouth_width", "face_rotation",
                             "stretch_x", "stretch_y")
        text = text or ""
        if "?" in text:
            self._play(Animation(brow_raise_l=0.4, brow_raise_r=0.1, duration=0.2))
        elif "!" in text:
            self._play(Animation(eye_open_l=1.2, eye_open_r=1.2, mouth_curve=0.8,
                                 duration=0.2))
            self.wobble = 0.25
        if self._speak_stop_event is not None:
            self._speak_stop_event.cancel()
        # Safety: stop talking even if the end of speech is never reported.
        estimate = 1.5 + len(text) * 0.075
        self._speak_stop_event = Clock.schedule_once(lambda dt: self.stop_speaking(), estimate)

    def on_phoneme(self, phoneme):
        """Shape the mouth for one speech sound."""
        if not self.is_speaking:
            return
        key = (phoneme or "").lower()[:1]
        opened, width = _MOUTH_SHAPES.get(key, _DEFAULT_SHAPE)
        self._last_phoneme_at = time.time()
        Animation.cancel_all(self, "mouth_open", "mouth_width")
        Animation(mouth_open=opened, mouth_width=width, duration=0.07).start(self)

    def stop_speaking(self):
        if self._speak_stop_event is not None:
            self._speak_stop_event.cancel()
            self._speak_stop_event = None
        if not self.is_speaking:
            return
        self.is_speaking = False
        self._play(Animation(mouth_open=0.08, mouth_width=0.65, face_rotation=0.0,
                             stretch_x=1.0, stretch_y=1.0, brow_raise_l=0.0,
                             brow_raise_r=0.0, eye_open_l=1.0, eye_open_r=1.0,
                             duration=0.25))
        if self._idle_after_speech is not None:
            introvert, self._idle_after_speech = self._idle_after_speech, None
            Clock.schedule_once(lambda dt: self.go_idle(introvert), 0.6)

    def react_to_message(self):
        """The owner just said something: lean in with interest."""
        self.wake()
        self.express("lean_forward")

    # ------------------------------------------------------------------
    # Senses and intent
    # ------------------------------------------------------------------

    def _can_react(self, gap=1.5):
        """True when free to react (not talking, not mid-expression, not resting)."""
        now = time.time()
        if self.is_speaking or self.is_bubble or self._busy():
            return False
        if now - self._last_seen_reaction < gap:
            return False
        self._last_seen_reaction = now
        return True

    def on_person_present(self, present):
        """Someone came into (or left) the camera's view."""
        if present:
            if self._can_react(gap=3.0):
                self.express("eye_sparkle" if self.personality.get("playfulness", 0.5) < 0.6
                             else "happy_bounce")
        elif not self.is_speaking and not self.is_listening:
            self._play(Animation(gaze_x=random.choice([-0.4, 0.4]), duration=0.3))

    def on_seen(self, seen):
        """What the camera showed: sudden movement, a new thing, the light."""
        seen = seen or {}
        if seen.get("sudden_motion") and self._can_react():
            self.express("eye_widen" if self.personality.get("curiosity", 0.5) < 0.6
                         else "dramatic_gasp")
        elif seen.get("noticed") and self._can_react(gap=4.0):
            self.express("lean_forward" if self.personality.get("curiosity", 0.5) >= 0.5
                         else "raised_brow")
        brightness = seen.get("brightness")
        if brightness is not None and not self.is_speaking and not self.is_bubble:
            # A dark room makes the eyes heavy; light opens them again.
            target = 0.35 if brightness < 0.12 else 0.0
            if abs(self.lid_droop - target) > 0.05:
                Animation(lid_droop=target, duration=1.2).start(self)

    def on_heard(self, prosody):
        """How the owner said it: loud or emphatic speech gets a bigger reaction."""
        prosody = prosody or {}
        volume = float(prosody.get("volume", 0.5) or 0.5)
        if prosody.get("emphasis") or volume > 0.75:
            self.wake()
            self.express("eye_widen")

    def on_sound(self, sound):
        """What it heard in the room besides words: music, an alarm, noise.

        A keen ear (high audio gain) and a playful nature move more to
        music; an alarm startles; other sounds get a curious look.
        """
        sound = sound or {}
        if self.is_speaking or not self._can_react(gap=2.0):
            return
        kind = sound.get("kind")
        gain = float(sound.get("gain", 1.0) or 1.0)
        play = self.personality.get("playfulness", 0.5)
        if sound.get("music"):
            if gain >= 1.3 or play >= 0.6:
                self.express(random.choice(["happy_bounce", "side_to_side"]))
            else:
                self.express("gentle_sway")
        elif kind == "alarm_like":
            self.wake()
            self.express("eye_widen")
        elif kind in ("noise_like", "mechanical_like"):
            if float(sound.get("loudness", 0.0) or 0.0) > 0.2:
                self.express("raised_brow")
            else:
                self.express("head_tilt")

    def on_voice(self, voice):
        """Who is talking: a voice it has come to know, or one it does not."""
        voice = voice or {}
        if self.is_speaking:
            return
        if voice.get("became_recognized"):
            self.wake()
            self.express("big_grin")
        elif voice.get("speaker") == "unknown" and voice.get("status") == "unknown" \
                and self._can_react(gap=6.0):
            self.express("head_tilt" if self.personality.get("curiosity", 0.5) >= 0.5
                         else "raised_brow")

    def on_intent(self, intent):
        """React to what kind of thing the owner said."""
        reactions = {
            "QUESTION": "head_tilt", "EXPLORE": "head_tilt", "EVALUATE": "head_tilt",
            "CONNECT": "big_grin", "THANK": "happy_bounce", "APOLOGIZE": "slow_blink",
            "EXPRESS": "lean_forward", "REACT": "eye_widen", "REQUEST": "raised_brow",
            "DIRECT": "raised_brow",
        }
        base = str(intent or "").split("_")[0].split("+")[0].upper()
        name = reactions.get(base)
        if name and not self.is_speaking:
            self.express(name)

    def go_idle(self, introvert=True):
        """Conversation paused: an introvert rests as a bubble, an extrovert relaxes."""
        self.is_listening = False
        self.stop_thinking()
        if self.is_speaking:
            # Rest once the current sentence has been said.
            self._idle_after_speech = introvert
            return
        if introvert:
            self.collapse_to_bubble()
        else:
            self._play(Animation(face_alpha=0.85, lid_droop=0.15, duration=0.6))

    def collapse_to_bubble(self, animate=True):
        if self.is_bubble:
            return
        self.is_bubble = True
        self._target_x, self._target_y = self.BUBBLE_SPOT
        self._move_speed = 2.5
        props = dict(face_scale=self.IDLE_BUBBLE_SCALE, face_alpha=0.85,
                     eye_open_l=0.75, eye_open_r=0.75, mouth_open=0.05,
                     face_rotation=0.0, gaze_x=-0.3, gaze_y=0.0)
        if animate:
            self._play(Animation(duration=0.5, t="in_out_quad", **props))
        else:
            for key, value in props.items():
                setattr(self, key, value)
            self.face_x, self.face_y = self.BUBBLE_SPOT

    def expand_from_bubble(self, animate=True):
        self.wake()

    # ------------------------------------------------------------------
    # Touch
    # ------------------------------------------------------------------

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        if self.is_bubble:
            self.wake()
        else:
            self.express(random.choice(["happy_bounce", "squash_pop", "big_grin",
                                        "playful_wink"]))
        return True
