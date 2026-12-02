#!/usr/bin/env python3
"""
Agora naming what it sees
=========================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

Seeing a thing many times only tells Agora that it is the same thing it
saw before ("the red thing again"). It does not say what the thing is.
A name comes from outside, the way a child learns one:

    1. Agora asks. It takes a snapshot, marks the part of the picture it
       means, shows it in the chat and asks what it is. The owner's
       answer (said or typed) becomes the thing's name.
    2. Agora looks it up first. The free on-device labeler (Google ML
       Kit, no account or key, works offline, the picture stays on the
       phone) gives a general name; an online service can be added to the
       lookup and is used only while the phone is online. A looked-up name
       is only a guess, so Agora shows the snapshot and asks the owner to
       confirm it ("Is that a cup?"). With no sure guess it asks "What is
       this?".

A name is tied to the thing like any word is tied to what is seen, so
Agora then talks about "the ball" rather than "the red thing".

Snapshots stay in memory for the question and are not saved.
"""

import logging
import re
import struct
import time
import zlib
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

# Where Agora noticed a thing: it compares the middle of the picture with
# the room, so the mark covers the middle half (left, top, width, height).
NOTICE_BOX = (0.25, 0.25, 0.5, 0.5)

ASK_COOLDOWN = 600.0       # seconds before asking again about the same thing
ANY_ASK_COOLDOWN = 90.0    # seconds between any two questions
ANSWER_WINDOW = 45.0       # an answer must come within this many seconds
MAX_NAME_WORDS = 3

_LEADS = re.compile(
    r"^(?:(?:um+|uh+|oh|well|so|okay|ok|yeah|that's|that is|thats|it's|it is|its|"
    r"this is|those are|these are|they're|they are|that would be|it would be|"
    r"i think it's|i think that's|i think|maybe|probably|just|called|"
    r"we call it|i call it|it's called|that's called|that's my|it's my)\s+)+")
_ARTICLES = re.compile(r"^(?:a|an|the|my|our|your|his|her|their|some)\s+")
_YES = {"yes", "yeah", "yep", "yup", "correct", "right", "that's right", "it is",
        "sure", "exactly", "uh huh", "mhm", "y"}
_NO = {"no", "nope", "nah", "not really", "wrong", "it isn't", "it's not", "n"}
# Lines that are talk, not a name: questions, greetings, goodbyes, thanks.
_NOT_AN_ANSWER = re.compile(
    r"^(?:what|why|how|who|where|when|which|can|could|would|will|do|does|did|"
    r"are|should|hey|hi|hello|bye|goodbye|good night|go away|see you|later|"
    r"thanks|thank you|stop|dismiss|sleep|rest|that's all|i'm done|im done)\b")
_DECLINE = re.compile(r"\b(?:don't know|dont know|not sure|no idea|never ?mind|"
                      r"forget it|nothing|skip|doesn't matter)\b")


def clean_name(text: str) -> Optional[str]:
    """The name in an answer such as "it's my red ball" -> "red ball"."""
    if not text:
        return None
    t = text.lower().strip()
    t = re.sub(r"[^a-z0-9' -]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(?:no|nope|nah)\s+", "", t)
    for _ in range(3):
        t = _LEADS.sub("", t).strip()
        t = _ARTICLES.sub("", t).strip()
    t = t.strip(" '-")
    if not t:
        return None
    words = t.split()
    if len(words) > MAX_NAME_WORDS:
        return None
    return " ".join(words)


def with_article(name: str) -> str:
    """'a ball', 'an apple' (names that look plural keep no article)."""
    if not name:
        return name
    if name.endswith("s") and not name.endswith("ss"):
        return name
    return ("an " if name[0] in "aeiou" else "a ") + name


@dataclass
class Snapshot:
    """A small upright picture from the camera, RGB rows top to bottom."""
    rgb: bytes
    width: int
    height: int
    box: Tuple[float, float, float, float] = NOTICE_BOX
    taken_at: float = 0.0

    def png(self) -> bytes:
        return encode_png(self.rgb, self.width, self.height)


def encode_png(rgb: bytes, width: int, height: int) -> bytes:
    """Encode RGB rows as a PNG (for a lookup service)."""
    if len(rgb) != width * height * 3:
        raise ValueError("RGB data does not match the size")
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))


def yuv_planes_to_rgb(y: Sequence[int], u: Sequence[int], v: Sequence[int],
                      width: int, height: int) -> bytes:
    """Same-size Y, U, V grids (0..255) to RGB rows."""
    out = bytearray()
    for i in range(width * height):
        yy = y[i]
        uu = u[i] - 128
        vv = v[i] - 128
        r = yy + 1.402 * vv
        g = yy - 0.344136 * uu - 0.714136 * vv
        b = yy + 1.772 * uu
        out.extend((max(0, min(255, int(r))), max(0, min(255, int(g))),
                    max(0, min(255, int(b)))))
    return bytes(out)


@dataclass
class Question:
    """A question Agora has put to the owner about a thing it saw."""
    label: str
    snapshot: Optional[Snapshot]
    guess: Optional[str] = None
    guess_source: str = ""
    asked_at: float = 0.0

    @property
    def text(self) -> str:
        if self.guess:
            return f"Is that {with_article(self.guess)}?"
        return "What is this?"


@dataclass
class Answer:
    """What the owner's reply settled."""
    label: str
    name: Optional[str] = None
    declined: bool = False
    source: str = "owner"


class VisualNamer:
    """Decides when to ask about a thing, and reads the owner's answer."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self.names: Dict[str, str] = {}
        self.pending: Optional[Question] = None
        self._asked: Dict[str, float] = {}
        self._last_ask = -1e9

    # -- names ------------------------------------------------------------
    def load(self, concepts: Dict[str, dict]):
        """Read names already given (kept on the vision concepts)."""
        for label, concept in (concepts or {}).items():
            name = (concept or {}).get("name")
            if name:
                self.names[label] = name

    def name_of(self, label: str) -> Optional[str]:
        return self.names.get(label)

    def display(self, label: str) -> str:
        """How Agora speaks of a seen thing: its name when it has one."""
        return self.names.get(label) or label

    # -- asking -----------------------------------------------------------
    def should_ask(self, label: str, known: bool, someone_there: bool) -> bool:
        """Ask only about a thing Agora recognises but cannot name yet."""
        if not label or not known or not someone_there:
            return False
        if label in self.names or self.pending is not None:
            return False
        if label in ("face_detected", "motion_detected", "movement"):
            return False
        now = self._clock()
        if now - self._last_ask < ANY_ASK_COOLDOWN:
            return False
        if now - self._asked.get(label, -1e9) < ASK_COOLDOWN:
            return False
        return True

    def ask(self, label: str, snapshot: Optional[Snapshot],
            guess: Optional[str] = None, guess_source: str = "") -> Question:
        now = self._clock()
        self.pending = Question(label, snapshot, guess=guess,
                                guess_source=guess_source, asked_at=now)
        self._asked[label] = now
        self._last_ask = now
        return self.pending

    # -- answering --------------------------------------------------------
    def answer(self, text: str) -> Optional[Answer]:
        """Read the owner's reply to the pending question.

        Returns None when the line does not answer it (the conversation
        goes on as usual and the question is dropped).
        """
        q = self.pending
        if q is None:
            return None
        if self._clock() - q.asked_at > ANSWER_WINDOW:
            self.pending = None
            return None
        said = (text or "").lower().strip(" .!?")
        if _DECLINE.search(said):
            self.pending = None
            return Answer(q.label, declined=True)
        if q.guess:
            first = said.split(" ", 1)[0].strip(",") if said else ""
            if said in _YES or first in ("yes", "yeah", "yep", "yup"):
                rest = clean_name(said[len(first):].strip(" ,")) if first in said else None
                self.pending = None
                if rest and rest not in (q.guess, "it", "it is", "that"):
                    return self._named(q, rest, "owner")
                return self._named(q, q.guess, f"{q.guess_source or 'lookup'}+owner")
            if said in _NO:
                # Not that, and no better name given.
                self.pending = None
                return Answer(q.label, declined=True)
        if _NOT_AN_ANSWER.search(said):
            # The owner moved on; the question is dropped.
            self.pending = None
            return None
        name = clean_name(said)
        self.pending = None
        if not name or name in _YES or name in _NO:
            return None
        return self._named(q, name, "owner")

    def _named(self, q: Question, name: str, source: str) -> Answer:
        self.names[q.label] = name
        return Answer(q.label, name=name, source=source)


# ---------------------------------------------------------------------------
# Looking things up
# ---------------------------------------------------------------------------

class LookupProvider:
    """A service that names what is in a picture.

    identify() gets the snapshot (its marked box says which thing) and
    returns (name, score) guesses, best first. needs_network says whether
    the provider can only be used while the phone is online.
    """

    name = "provider"
    needs_network = True

    def identify(self, snapshot: Snapshot) -> List[Tuple[str, float]]:
        raise NotImplementedError


def crop_box(snapshot: Snapshot) -> Tuple[bytes, int, int]:
    """The marked part of a snapshot, as RGB rows and its size."""
    left, top, bw, bh = snapshot.box
    x0 = max(0, min(snapshot.width - 1, int(left * snapshot.width)))
    y0 = max(0, min(snapshot.height - 1, int(top * snapshot.height)))
    w = max(1, min(snapshot.width - x0, int(round(bw * snapshot.width))))
    h = max(1, min(snapshot.height - y0, int(round(bh * snapshot.height))))
    stride = snapshot.width * 3
    rows = [snapshot.rgb[(y0 + y) * stride + x0 * 3:(y0 + y) * stride + (x0 + w) * 3]
            for y in range(h)]
    return b"".join(rows), w, h


def rgb_to_argb_ints(rgb: bytes) -> List[int]:
    """RGB rows as opaque ARGB pixels in Java's signed int form."""
    out = []
    for i in range(0, len(rgb) - 2, 3):
        value = 0xFF000000 | (rgb[i] << 16) | (rgb[i + 1] << 8) | rgb[i + 2]
        out.append(value - (1 << 32))
    return out


class OnDeviceLabeler(LookupProvider):
    """Google ML Kit image labeling, running on the phone.

    Free, needs no account or key, works without a network, and the
    picture never leaves the phone. Its names are general ("Cup",
    "Flower", "Musical instrument"), so they are guesses Agora checks with
    the owner, never facts.
    """

    name = "on-device"
    needs_network = False
    INPUT_SIZE = 224        # the labeler reads pictures at about this size
    TIMEOUT_SECONDS = 5
    # Labels about the person or the scene, not the thing held up.
    SKIP = {"hand", "skin", "flesh", "smile", "selfie", "room", "eyelash",
            "beard", "ear", "nail", "team", "crowd", "fun", "cool", "event",
            "pattern", "darkness", "sky", "interior design", "musical"}

    def __init__(self):
        from jnius import autoclass
        options = autoclass("com.google.mlkit.vision.label.defaults.ImageLabelerOptions")
        labeling = autoclass("com.google.mlkit.vision.label.ImageLabeling")
        self._labeler = labeling.getClient(options.DEFAULT_OPTIONS)
        self._InputImage = autoclass("com.google.mlkit.vision.common.InputImage")
        self._Tasks = autoclass("com.google.android.gms.tasks.Tasks")
        self._TimeUnit = autoclass("java.util.concurrent.TimeUnit")
        self._Bitmap = autoclass("android.graphics.Bitmap")
        self._ARGB = autoclass("android.graphics.Bitmap$Config").ARGB_8888

    def identify(self, snapshot: Snapshot) -> List[Tuple[str, float]]:
        rgb, w, h = crop_box(snapshot)
        bitmap = self._Bitmap.createBitmap(rgb_to_argb_ints(rgb), w, h, self._ARGB)
        scale = self.INPUT_SIZE / float(max(w, h))
        if scale > 1.0:
            bitmap = self._Bitmap.createScaledBitmap(
                bitmap, max(1, int(w * scale)), max(1, int(h * scale)), True)
        task = self._labeler.process(self._InputImage.fromBitmap(bitmap, 0))
        # "await" is a Python keyword, so the Java method is fetched by name.
        labels = getattr(self._Tasks, "await")(task, self.TIMEOUT_SECONDS,
                                                self._TimeUnit.SECONDS)
        guesses = []
        for i in range(labels.size()):
            label = labels.get(i)
            text = str(label.getText())
            if text.lower() in self.SKIP:
                continue
            guesses.append((text, float(label.getConfidence())))
        guesses.sort(key=lambda g: -g[1])
        logger.info(f"[NAMING] On-device labels: {guesses[:4]}")
        return guesses


def default_providers() -> List[LookupProvider]:
    """Lookup services that are free and need no account: the on-device
    labeler where the phone has it. An online service would go first in
    this list when one is set up."""
    providers: List[LookupProvider] = []
    try:
        providers.append(OnDeviceLabeler())
    except Exception as e:
        logger.info(f"[NAMING] On-device labeler not available: {e}")
    return providers


def network_available() -> bool:
    """True when Android reports a working internet connection."""
    try:
        from jnius import autoclass
    except Exception:
        return False
    try:
        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        manager = activity.getSystemService("connectivity")
        network = manager.getActiveNetwork()
        if network is None:
            return False
        caps = manager.getNetworkCapabilities(network)
        Caps = autoclass("android.net.NetworkCapabilities")
        return bool(caps is not None
                    and caps.hasCapability(Caps.NET_CAPABILITY_INTERNET)
                    and caps.hasCapability(Caps.NET_CAPABILITY_VALIDATED))
    except Exception as e:
        logger.debug(f"[NAMING] Network check failed: {e}")
        return False


class ObjectLookup:
    """Guesses what a snapshot shows before Agora asks the owner.

    Online services are used only while the phone is online; the
    on-device labeler works any time. A guess below MIN_SCORE is not
    used, and Agora asks "What is this?" instead.
    """

    MIN_SCORE = 0.55

    def __init__(self, providers: Optional[List[LookupProvider]] = None,
                 online: Callable[[], bool] = network_available):
        self.providers = list(providers or [])
        self._online = online

    @property
    def configured(self) -> bool:
        return bool(self.providers)

    def usable(self) -> List[LookupProvider]:
        """Providers that can run now (online ones only with a network)."""
        if not self.providers:
            return []
        online = None
        out = []
        for provider in self.providers:
            if getattr(provider, "needs_network", True):
                if online is None:
                    online = bool(self._online())
                if not online:
                    continue
            out.append(provider)
        return out

    def available(self) -> bool:
        return bool(self.usable())

    def identify(self, snapshot: Snapshot) -> Optional[Tuple[str, float, str]]:
        """Best guess (name, score, provider) or None."""
        if snapshot is None:
            return None
        for provider in self.usable():
            try:
                guesses = provider.identify(snapshot) or []
            except Exception as e:
                logger.warning(f"[NAMING] Lookup with {provider.name} failed: {e}")
                continue
            for label, score in guesses:
                name = clean_name(str(label))
                if name and float(score) >= self.MIN_SCORE:
                    return name, float(score), provider.name
        return None
