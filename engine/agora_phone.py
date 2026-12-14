"""Agora on the phone: opening apps, searching, and knowing how the phone is doing.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Steps 1 and 2 of the device plan (Dec 12). Agora can be picked as the phone's assistant
(the ASSIST intent filter in android/intent_filters.xml), and on request it acts through
the phone's own front doors: Android intents that open an app, run a web search, set an
alarm or timer, start a calendar reminder, or open a message, mail or the dialer with the
words filled in. Nothing is sent, called or saved by Agora itself: the app that opens is
where the owner presses Send, Call or Save.

It also reads how the phone is doing (battery, storage, network, Bluetooth, volume, the
time) through the phone's own services, and what it reads lands on the concept map as the
phone's qualities, so the next answer can say what changed since it last looked.

Safety tiers (the plan Sir approved):
  alone      read, remind, suggest, open apps: done at once and said
  with a yes change a setting (the volume) or ask the phone for a permission: Agora asks,
             and only the owner's next "yes" does it
  never      passwords, payments, banking: Agora says it leaves those to the owner

Nothing is made up: a reading the device cannot give comes back as None and Agora says it
can't read that here. The device is injectable, so the tests drive a fake phone.
"""

import datetime as _dt
import difflib
import logging
import re
import shutil
import time
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

ALONE, ASK, NEVER = "alone", "with_yes", "never"

# How much a reading must move before the map takes it in again (a fraction of the scale),
# so the map's journal holds what changed, not every look.
MAP_STEP = 0.05
# Readings kept on the map as the phone's qualities.
MAP_DIMS = ("battery", "charging", "storage_free", "online", "wifi", "volume")

NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
           "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
           "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
           "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "half an": 0.5}
UNIT_SECONDS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}

YES = re.compile(r"(yes|yeah|yep|yup|sure|ok|okay|do it|go ahead|please do|please)[.!]*")
NO = re.compile(r"(no|nope|nah|don't|do not|never mind|cancel|leave it|not now)[.!]*")

POLITE = r"(?:(?:hey |ok |okay )?(?:please |can you |could you |would you |will you |" \
         r"i want you to |i'd like you to |go ahead and )*)"
OPEN = re.compile(rf"^{POLITE}(?:open|launch|pull up|bring up)\s+(?:up\s+)?(?:the\s+|my\s+)?"
                  r"(.+?)(?:\s+app)?(?:\s+for me)?(?:\s+please)?[.!?]*$")
SEARCH = re.compile(rf"^{POLITE}(?:search|google|look up|search the web|search online|"
                    r"do a search|find online)\s+(?:the web\s+|online\s+)?(?:for\s+)?(.+?)"
                    r"(?:\s+online|\s+on the web|\s+for me)?(?:\s+please)?[.!?]*$")
ALARM = re.compile(rf"^{POLITE}(?:set|make|create)?\s*(?:an?\s+)?alarm\s+(?:for|at)\s+"
                   r"(.+?)(?:\s+(?:called|saying|labeled|for)\s+(.+?))?[.!?]*$"
                   r"|^" + POLITE + r"wake me(?: up)?\s+(?:at\s+)?(.+?)[.!?]*$")
TIMER = re.compile(rf"^{POLITE}(?:set|start|make)?\s*(?:an?\s+)?timer\s+for\s+(.+?)[.!?]*$"
                   r"|^" + POLITE + r"(?:set|start)?\s*(?:an?\s+)?(.+?)\s+timer[.!?]*$")
REMIND = re.compile(rf"^{POLITE}remind me\s+(?:to\s+|about\s+|that\s+)?(.+?)"
                    r"(?:\s+(at|in|tomorrow at|tonight at|tomorrow morning at)\s+(.+?)"
                    r"|\s+(tomorrow|tonight|tomorrow morning))?[.!?]*$")
TEXT = re.compile(rf"^{POLITE}(?:text|message|send a text to|send a message to|sms)\s+"
                  r"(.+?)(?:\s+(?:saying|that|to say|and say)\s+(.+?))?[.!?]*$")
EMAIL = re.compile(rf"^{POLITE}(?:email|e-mail|send an email to|write an email to|mail)\s+"
                   r"(.+?)(?:\s+(?:about|saying|that|to say)\s+(.+?))?[.!?]*$")
CALL = re.compile(rf"^{POLITE}(?:call|phone|dial|ring)\s+(.+?)[.!?]*$")
VOLUME_SET = re.compile(rf"^{POLITE}(?:(?:turn|set|put)\s+(?:the\s+|my\s+)?volume\s+"
                        r"(up|down|to\s+(\d{1,3})\s*(?:%|percent)?|all the way up|all the way down)"
                        r"|(mute)(?:\s+(?:the\s+|my\s+)?(?:phone|volume|sound))?"
                        r"|(?:turn|make)\s+(?:it|the sound|the phone)\s+(louder|quieter|up|down))[.!?]*$")
# Sir's log (Dec 14): requests came wrapped in other words, "no you don't can you open
# Spotify" and "home can you tell me what my battery life is at" (the recognizer heard the
# wake word as "home"), and neither was understood. Phone assistants find the command
# inside the utterance rather than at its very start: the whole sentence is tried first,
# then the sentence from each point where a request starts ("can you", "please"), then
# the sentence with leading fillers dropped.
LEAD_IN = re.compile(r"\b(?:hey |ok |okay )?(?:can you|could you|would you|will you|please|"
                     r"go ahead and|i want you to|i'd like you to)\b")
FILLER_LEAD = re.compile(r"^(?:(?:no|nope|yeah|yes|yep|ok|okay|so|well|um|uh|oh|hey|and|now|"
                         r"alright|home|ko|come on|hi|hello)[ ,.!]+)+")
# "take a picture": the phone's own camera app opens; the owner presses the shutter and
# the picture stays in their camera app. Agora takes and keeps no picture itself.
CAMERA = re.compile(rf"^{POLITE}(?:take|snap|grab|shoot)\s+(?:me\s+)?(?:a\s+|an\s+)?"
                    r"(picture|photo|pic|selfie|snapshot|video)(?:\s+of\s+.+?)?"
                    r"(?:\s+for me)?(?:\s+please)?[.!?]*$")
NEVER_ASK = re.compile(rf"^{POLITE}(?:pay|buy|purchase|order|send money|transfer money|venmo|"
                       r"zelle|log into|log in to|sign into|sign in to)\b"
                       r"|\b(?:my\s+)?(?:password|passcode|pin number|bank account|banking|"
                       r"credit card|card number)s?\b")
# Banking, payment and password apps Agora never opens: the words such apps carry, and the
# common US banks and payment brands whose app names don't say so.
SENSITIVE_APP = re.compile(r"\b(bank|banking|wallet|pay|paypal|venmo|cash app|zelle|"
                           r"password|passwords|authenticator|crypto|coinbase|robinhood|credit|"
                           r"chase|wells fargo|citi|capital one|amex|american express|discover|"
                           r"usaa|navy federal|chime|sofi|schwab|fidelity|ally|pnc|td|"
                           r"us bank|truist|vanguard|etrade|e\*trade|webull|klarna|afterpay|"
                           r"affirm|1password|lastpass|bitwarden|dashlane|keeper)\b")

ASKING = re.compile(r"^(what|what's|whats|how|how's|hows|is|am|are|do|does|did|can|could|"
                    r"tell|check|show|give|which|any|got)\b")
FACTS = [
    ("time", re.compile(r"\bwhat(?:'s| is) the time\b|\bwhat time is it\b|\bwhat time it is\b|"
                        r"\bgot the time\b")),
    ("date", re.compile(r"\bwhat(?:'s| is) (?:the |today's )?date\b|\bwhat day is (?:it|today)\b|"
                        r"\bwhat(?:'s| is) today\b|\bwhich day is it\b")),
    ("battery", re.compile(r"\b(battery|charge level|charging|charged|percent left|juice left)\b")),
    ("storage", re.compile(r"\b(storage|space left|free space|room left|memory left|disk space)\b")),
    ("network", re.compile(r"\b(wi-?fi|wifi|internet|online|offline|connected|connection|"
                           r"signal|mobile data|cell data|data on)\b")),
    ("bluetooth", re.compile(r"\bbluetooth\b")),
    ("volume", re.compile(r"\b(volume|ringer|on silent|on vibrate)\b")),
    ("device", re.compile(r"\b(what phone|which phone|phone model|android version|"
                          r"what kind of phone|what model)\b")),
    ("status", re.compile(r"\b(how(?:'s| is) (?:my |the )?phone(?: doing)?|phone status|"
                          r"status of (?:my |the )?phone|check (?:on )?(?:my |the )?phone)\b")),
]


def _clock(t: float) -> str:
    """'9:05 AM': the owner's clock, 12-hour as in English."""
    return _dt.datetime.fromtimestamp(t).strftime("%I:%M %p").lstrip("0")


def _pct(x: float) -> str:
    return f"{int(round(x * 100))}%"


def _gb(n: float) -> str:
    g = n / 1e9
    return f"{g:.1f} GB" if g < 100 else f"{g:.0f} GB"


def parse_clock(words: str) -> Optional[Tuple[int, int]]:
    """'7', '7 am', '7:30 pm', 'noon', 'half past six' -> (hour, minute) on a 24-hour clock."""
    w = words.strip().lower().replace(".", "")
    if w in ("noon", "midday"):
        return 12, 0
    if w == "midnight":
        return 0, 0
    m = re.fullmatch(r"(?:half past|half after)\s+(\w+)(?:\s*(am|pm))?", w)
    if m:
        h = NUMBERS.get(m.group(1)) if not m.group(1).isdigit() else int(m.group(1))
        if not h:
            return None
        return parse_clock(f"{int(h)}:30 {m.group(2) or ''}")
    m = re.fullmatch(r"(\d{1,2}|\w+)(?::(\d{2}))?\s*(am|pm|in the morning|in the evening|"
                     r"at night|tonight|o'clock|oclock)?(?:\s+(tomorrow|today|tonight))?", w)
    if not m:
        return None
    h = int(m.group(1)) if m.group(1).isdigit() else NUMBERS.get(m.group(1))
    if h is None or int(h) != h or not 0 <= h <= 23:
        return None
    h, mins = int(h), int(m.group(2) or 0)
    if mins > 59:
        return None
    part = m.group(3) or ""
    if part in ("pm", "in the evening", "at night", "tonight") and h < 12:
        h += 12
    elif part in ("am", "in the morning") and h == 12:
        h = 0
    return h, mins


def parse_length(words: str) -> Optional[int]:
    """'5 minutes', 'an hour', 'one and a half hours', '90 seconds' -> seconds."""
    w = words.strip().lower()
    total = 0.0
    found = False
    for num, unit in re.findall(r"(\d+(?:\.\d+)?|half an|forty five|[a-z]+)\s+"
                                r"(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b", w):
        n = float(num) if re.fullmatch(r"\d+(?:\.\d+)?", num) else NUMBERS.get(num)
        if n is None:
            continue
        total += n * UNIT_SECONDS[unit.rstrip("s") if unit.rstrip("s") in UNIT_SECONDS else unit]
        found = True
    if re.search(r"\band a half\b", w) and found:
        unit = re.search(r"(hour|minute)", w)
        total += 0.5 * UNIT_SECONDS[unit.group(1)] if unit else 0
    return int(total) if found and total > 0 else None


# ---------------------------------------------------------------------- the devices
class DesktopDevice:
    """Off the phone: only what the computer can truly tell (the clock, the disk, and the
    battery where the system reports one). Everything else is None, never made up."""
    on_phone = False

    def __init__(self, home: str = "."):
        self.home = home
        self.started: List[dict] = []

    def battery(self) -> Optional[Tuple[float, Optional[bool]]]:
        try:
            import psutil                        # optional; not installed by the app
            b = psutil.sensors_battery()
            if b is None:
                return None
            return b.percent / 100.0, bool(b.power_plugged)
        except Exception:
            return None

    def storage(self) -> Optional[Tuple[float, float]]:
        try:
            u = shutil.disk_usage(self.home)
            return float(u.free), float(u.total)
        except OSError:
            return None

    def network(self) -> Optional[dict]:
        return None

    def bluetooth(self) -> Optional[bool]:
        return None

    def bluetooth_needs_permission(self) -> bool:
        return False

    def volume(self) -> Optional[Tuple[float, str]]:
        return None

    def model(self) -> Optional[str]:
        return None

    def apps(self) -> Dict[str, str]:
        return {}

    def start(self, spec: dict) -> bool:
        return False                             # no phone apps to open here

    def set_volume(self, fraction: float) -> bool:
        return False

    def request_permission(self, name: str) -> bool:
        return False


class AndroidDevice:
    """The phone, through its own services (pyjnius). Reads need no permission except
    ACCESS_NETWORK_STATE (a normal one, granted at install) and, on Android 12 and later,
    BLUETOOTH_CONNECT, which is asked for only after the owner says yes. Wi-Fi names and
    the full list of installed packages are never read: the first needs location, the
    second a Play declaration; launchable apps come from the launcher query instead."""
    on_phone = True
    APPS_FRESH = 600                             # seconds the app list is reused
    LONG_EXTRAS = ("beginTime", "endTime")       # CalendarContract times, in milliseconds

    def __init__(self):
        from jnius import autoclass
        self.autoclass = autoclass
        self.activity = autoclass("org.kivy.android.PythonActivity").mActivity
        self.Context = autoclass("android.content.Context")
        self.Intent = autoclass("android.content.Intent")
        self.Uri = autoclass("android.net.Uri")
        self.sdk = autoclass("android.os.Build$VERSION").SDK_INT
        self._apps: Dict[str, str] = {}
        self._apps_at = 0.0

    def _service(self, name):
        return self.activity.getSystemService(name)

    def battery(self):
        try:
            bm = self._service(self.Context.BATTERY_SERVICE)
            level = bm.getIntProperty(4)         # BATTERY_PROPERTY_CAPACITY
            if level is None or level < 0 or level > 100:
                return None
            return level / 100.0, bool(bm.isCharging())
        except Exception as e:
            logger.warning(f"[PHONE] battery: {e}")
            return None

    def storage(self):
        try:
            StatFs = self.autoclass("android.os.StatFs")
            Environment = self.autoclass("android.os.Environment")
            st = StatFs(Environment.getDataDirectory().getPath())
            return float(st.getAvailableBytes()), float(st.getTotalBytes())
        except Exception as e:
            logger.warning(f"[PHONE] storage: {e}")
            return None

    def network(self):
        try:
            cm = self._service(self.Context.CONNECTIVITY_SERVICE)
            n = cm.getActiveNetwork()
            if n is None:
                return {"online": False, "wifi": False, "cellular": False}
            caps = cm.getNetworkCapabilities(n)
            if caps is None:
                return {"online": False, "wifi": False, "cellular": False}
            return {"online": bool(caps.hasCapability(16)),     # NET_CAPABILITY_VALIDATED
                    "wifi": bool(caps.hasTransport(1)),          # TRANSPORT_WIFI
                    "cellular": bool(caps.hasTransport(0)),      # TRANSPORT_CELLULAR
                    "ethernet": bool(caps.hasTransport(3))}
        except Exception as e:
            logger.warning(f"[PHONE] network: {e}")
            return None

    def bluetooth_needs_permission(self) -> bool:
        if self.sdk < 31:
            return False
        try:
            return self.activity.checkSelfPermission("android.permission.BLUETOOTH_CONNECT") != 0
        except Exception:
            return True

    def bluetooth(self):
        if self.bluetooth_needs_permission():
            return None
        try:
            bm = self._service("bluetooth")
            adapter = bm.getAdapter() if bm is not None else None
            return None if adapter is None else bool(adapter.isEnabled())
        except Exception as e:
            logger.warning(f"[PHONE] bluetooth: {e}")
            return None

    def volume(self):
        try:
            am = self._service(self.Context.AUDIO_SERVICE)
            cur, top = am.getStreamVolume(3), am.getStreamMaxVolume(3)   # STREAM_MUSIC
            ringer = {0: "silent", 1: "vibrate", 2: "normal"}.get(am.getRingerMode(), "normal")
            return (cur / float(top) if top else 0.0), ringer
        except Exception as e:
            logger.warning(f"[PHONE] volume: {e}")
            return None

    def set_volume(self, fraction: float) -> bool:
        try:
            am = self._service(self.Context.AUDIO_SERVICE)
            top = am.getStreamMaxVolume(3)
            am.setStreamVolume(3, int(round(max(0.0, min(1.0, fraction)) * top)), 1)  # FLAG_SHOW_UI
            return True
        except Exception as e:
            logger.warning(f"[PHONE] set volume: {e}")
            return False

    def model(self):
        try:
            Build = self.autoclass("android.os.Build")
            release = self.autoclass("android.os.Build$VERSION").RELEASE
            maker = str(Build.MANUFACTURER or "").strip()
            model = str(Build.MODEL or "").strip()
            name = model if model.lower().startswith(maker.lower()) else f"{maker.title()} {model}"
            return f"{name.strip()} on Android {release}"
        except Exception:
            return None

    def apps(self) -> Dict[str, str]:
        """Launchable apps, label -> package, from the launcher query (no special
        permission; the <queries> entry in android/extra_manifest.xml makes them visible)."""
        if self._apps and time.time() - self._apps_at < self.APPS_FRESH:
            return self._apps
        try:
            pm = self.activity.getPackageManager()
            probe = self.Intent(self.Intent.ACTION_MAIN)
            probe.addCategory(self.Intent.CATEGORY_LAUNCHER)
            found = pm.queryIntentActivities(probe, 0)
            apps: Dict[str, str] = {}
            for i in range(found.size()):
                ri = found.get(i)
                label = str(ri.loadLabel(pm).toString()).strip()
                pkg = str(ri.activityInfo.packageName)
                if label and pkg != self.activity.getPackageName():
                    apps.setdefault(label, pkg)
            self._apps, self._apps_at = apps, time.time()
        except Exception as e:
            logger.warning(f"[PHONE] apps: {e}")
        return self._apps

    def start(self, spec: dict) -> bool:
        """Open another app with an intent. spec: {"launch": package} or {"action": ...,
        "data": uri, "type": mime, "extras": {...}}. False when no app can take it."""
        try:
            if "launch" in spec:
                intent = self.activity.getPackageManager().getLaunchIntentForPackage(spec["launch"])
                if intent is None:
                    return False
            else:
                intent = self.Intent(spec["action"])
                if spec.get("data"):
                    intent.setData(self.Uri.parse(spec["data"]))
                if spec.get("type"):
                    intent.setType(spec["type"])
                extras = spec.get("extras") or {}
                if extras:
                    # A Bundle's put methods each take one type, so a long stays a long
                    # (Intent.putExtra is overloaded and could take a time as an int).
                    bundle = self.autoclass("android.os.Bundle")()
                    for k, v in extras.items():
                        if isinstance(v, bool):
                            bundle.putBoolean(k, v)
                        elif isinstance(v, int) and k in self.LONG_EXTRAS:
                            bundle.putLong(k, v)
                        elif isinstance(v, int):
                            bundle.putInt(k, v)
                        else:
                            bundle.putString(k, str(v))
                    intent.putExtras(bundle)
            intent.addFlags(self.Intent.FLAG_ACTIVITY_NEW_TASK)
            self.activity.startActivity(intent)
            return True
        except Exception as e:                   # ActivityNotFoundException and the like
            logger.warning(f"[PHONE] start {spec.get('action') or spec.get('launch')}: {e}")
            return False

    def request_permission(self, name: str) -> bool:
        try:
            from android.permissions import request_permissions
            request_permissions([name])
            return True
        except Exception as e:
            logger.warning(f"[PHONE] permission {name}: {e}")
            return False


def default_device(home: str = "."):
    try:
        from kivy.utils import platform
        if platform == "android":
            return AndroidDevice()
    except Exception as e:
        logger.warning(f"[PHONE] no Android device: {e}")
    return DesktopDevice(home)


# ---------------------------------------------------------------------- talk
class PhoneTalk:
    """Understands requests about the phone in talk, does what its tier allows, and keeps
    what it reads about the phone on the concept map."""

    def __init__(self, device=None, language: Optional[Callable] = None,
                 clock: Callable[[], float] = time.time, home: str = "."):
        self.device = device if device is not None else default_device(home)
        self._language = language               # returns the map's Language, or None
        self._clock = clock
        self.pending: Optional[Tuple[str, Callable[[], str]]] = None
        self.done: List[Tuple[str, str]] = []   # (tier, what) this session, for the log
        self._said = ""

    # ------------------------------------------------------------------ the map
    def _lang(self):
        try:
            return self._language() if self._language else None
        except Exception as e:
            logger.error(f"[PHONE] map unavailable: {e}")
            return None

    def remembered(self, dim: str) -> Tuple[Optional[float], Optional[float]]:
        """What the map last took in for this phone quality, and when."""
        L = self._lang()
        if L is None or "phone" not in L.g.concepts:
            return None, None
        dims = L.g.concepts["phone"].dims
        return dims.get(dim), dims.get(dim + "_at")

    def record(self, readings: Dict[str, float]) -> List[str]:
        """Readings onto the map as the phone's qualities. Only what moved by MAP_STEP or
        more (or was never there) is written, with when it was read."""
        L = self._lang()
        if L is None:
            return []
        if "phone" not in L.g.concepts:
            L._add("phone", ["Function"], {}, "thing", "Function")
        now = round(self._clock(), 1)
        dims = L.g.concepts["phone"].dims
        wrote = []
        for d, v in readings.items():
            if d not in MAP_DIMS or v is None:
                continue
            v = round(float(v), 3)
            old = dims.get(d)
            if old is None or abs(old - v) >= MAP_STEP:
                L._dim("phone", d, v)
                L._dim("phone", d + "_at", now)
                wrote.append(d)
        return wrote

    # ------------------------------------------------------------------ talk
    def answer(self, text: str) -> Optional[str]:
        """Agora's reply when the sentence is about the phone, else None."""
        self._said = (text or "").strip()
        low = (text or "").strip().lower()
        low = re.sub(r"\s+", " ", low.replace("’", "'"))
        if not low:
            return None
        if self.pending is not None:
            what, run = self.pending
            self.pending = None
            if YES.fullmatch(low):
                said = run()
                self.done.append((ASK, what))
                return said
            if NO.fullmatch(low):
                return "Okay, I'll leave it as it is."
        if NEVER_ASK.search(low):
            self.done.append((NEVER, "declined"))
            return ("That's one I leave to you. I don't handle passwords, payments or "
                    "banking on your phone.")
        for part in self._requests_in(low):
            for handle in (self._volume_set, self._open, self._search, self._alarm,
                           self._timer, self._remind, self._text, self._email, self._call,
                           self._camera):
                said = handle(part, text)
                if said:
                    return said
            said = self._facts(part)
            if said:
                return said
        return None

    @staticmethod
    def _requests_in(low: str) -> List[str]:
        """The sentence, then the sentence from each point a request starts in it, then
        the sentence without its leading fillers: where a wrapped request can be found."""
        parts = [low]
        for m in LEAD_IN.finditer(low):
            if m.start() > 0:
                parts.append(low[m.start():])
        bare = FILLER_LEAD.sub("", low).strip()
        if bare and bare not in parts:
            parts.append(bare)
        return parts

    def _own(self, words: str) -> str:
        """The owner's own casing for words carried into another app (a search, a text)."""
        if not words:
            return words
        src = re.sub(r"\s+", " ", (self._said or "").replace("\u2019", "'"))
        m = re.search(re.escape(words), src, re.I)
        return m.group(0) if m else words

    def _did(self, what: str, ok: bool, said: str, fail: str) -> str:
        if ok:
            self.done.append((ALONE, what))
            return said
        if not getattr(self.device, "on_phone", False):
            return "I can only do that on your phone."
        return fail

    # ------------------------------------------------------------------ actions
    def _open(self, low: str, text: str) -> Optional[str]:
        m = OPEN.match(low)
        if not m:
            return None
        want = m.group(1).strip()
        if want in ("it", "that", "this", "up", "the door", "the window", "your eyes",
                    "your mouth", "up to me", "my eyes"):
            return None
        if SENSITIVE_APP.search(want):
            self.done.append((NEVER, "banking app"))
            return "I leave banking and payment apps to you, so I won't open that one."
        if not getattr(self.device, "on_phone", False):
            return "I can only open apps on your phone."
        apps = self.device.apps()
        if not apps:
            return "I couldn't see your phone's apps just now."
        by_low = {k.lower(): k for k in apps}
        if want in by_low:
            label = by_low[want]
        else:
            starts = [k for k in by_low if k.startswith(want) or want.startswith(k)]
            contains = [k for k in by_low if re.search(rf"\b{re.escape(want)}\b", k)]
            pool = starts or contains or difflib.get_close_matches(want, list(by_low), n=3,
                                                                   cutoff=0.75)
            if not pool:
                return f"I couldn't find an app called {want} on your phone."
            if len(pool) > 1:
                names = sorted(by_low[k] for k in pool)[:3]
                return f"I found {', '.join(names[:-1])} and {names[-1]}. Which one should I open?"
            label = by_low[pool[0]]
        if SENSITIVE_APP.search(label.lower()):
            self.done.append((NEVER, "banking app"))
            return "I leave banking and payment apps to you, so I won't open that one."
        return self._did(f"opened {label}", self.device.start({"launch": apps[label]}),
                         f"Opening {label}.", f"{label} wouldn't open.")

    def _search(self, low: str, text: str) -> Optional[str]:
        m = SEARCH.match(low)
        if not m:
            return None
        q = m.group(1).strip()
        if not q or q in ("it", "that"):
            return None
        q = self._own(q)
        ok = self.device.start({"action": "android.intent.action.WEB_SEARCH",
                                "extras": {"query": q}})
        if not ok and getattr(self.device, "on_phone", False):
            from urllib.parse import quote_plus
            ok = self.device.start({"action": "android.intent.action.VIEW",
                                    "data": "https://www.google.com/search?q=" + quote_plus(q)})
        return self._did(f"searched {q}", ok, f"Searching for {q}.",
                         "No app on your phone would take the search.")

    def _alarm(self, low: str, text: str) -> Optional[str]:
        m = ALARM.match(low)
        if not m:
            return None
        when, label = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), None)
        hm = parse_clock(when or "")
        if hm is None:
            return "What time should the alarm be for?"
        h, mins = hm
        extras = {"android.intent.extra.alarm.HOUR": h, "android.intent.extra.alarm.MINUTES": mins,
                  "android.intent.extra.alarm.SKIP_UI": False}
        if label:
            extras["android.intent.extra.alarm.MESSAGE"] = label
        shown = _clock(_dt.datetime(2000, 1, 1, h, mins).timestamp())
        return self._did(f"alarm {shown}", self.device.start(
            {"action": "android.intent.action.SET_ALARM", "extras": extras}),
            f"Setting an alarm for {shown}. Your clock app will show it.",
            "Your clock app wouldn't take the alarm.")

    def _timer(self, low: str, text: str) -> Optional[str]:
        m = TIMER.match(low)
        if not m:
            return None
        secs = parse_length(m.group(1) or m.group(2) or "")
        if secs is None:
            m2 = re.fullmatch(r"(\d+|[a-z]+) (second|minute|hour)", (m.group(2) or "").strip())
            if m2:
                secs = parse_length(f"{m2.group(1)} {m2.group(2)}s")
        if secs is None:
            asked = m.group(1) is not None or (m.group(2) or "").strip() in (
                "set a", "set an", "start a", "start an", "make a", "a", "an", "set", "start")
            return "How long should the timer be?" if asked else None
        mins, s = divmod(secs, 60)
        h, mins = divmod(mins, 60)
        parts = [f"{n} {u}{'s' if n != 1 else ''}" for n, u in ((h, "hour"), (mins, "minute"),
                                                               (s, "second")) if n]
        said = " and ".join(parts)
        shown = said
        return self._did(f"timer {said}", self.device.start(
            {"action": "android.intent.action.SET_TIMER",
             "extras": {"android.intent.extra.alarm.LENGTH": secs,
                        "android.intent.extra.alarm.SKIP_UI": False}}),
            f"Starting a timer for {shown}.", "Your clock app wouldn't take the timer.")

    def _remind(self, low: str, text: str) -> Optional[str]:
        m = REMIND.match(low)
        if not m:
            return None
        what, how, when = self._own(m.group(1).strip()), m.group(2), m.group(3)
        if not what or re.match(r"(what|who|where|how|why|which|whether|of)\b", what.lower()):
            return None                          # 'remind me what a blicket is': recall, not a reminder
        if m.group(4):                           # 'tomorrow' or 'tonight' with no time
            how, when = {"tonight": ("tonight at", "8 pm")}.get(m.group(4), ("tomorrow", "9 am"))
        if how == "tomorrow morning at":
            how, when = "tomorrow at", (when or "") + ("" if re.search(r"am|pm", when or "") else " am")
        now = _dt.datetime.fromtimestamp(self._clock())
        at = None
        if how == "in":
            secs = parse_length(when or "")
            at = now + _dt.timedelta(seconds=secs) if secs else None
        elif how in ("at", "tomorrow at", "tonight at"):
            hm = parse_clock((when or "") + (" pm" if how == "tonight at" and
                                             not re.search(r"am|pm", when or "") else ""))
            if hm:
                at = now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
                if how == "tomorrow at" or at <= now:
                    at += _dt.timedelta(days=1)
        elif how == "tomorrow":
            hm = parse_clock(when or "")
            base = now + _dt.timedelta(days=1)
            at = base.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0) if hm else \
                base.replace(hour=9, minute=0, second=0, microsecond=0)
        if at is None:
            return f"When should I remind you to {what}?"
        begin = int(at.timestamp() * 1000)
        day = "today" if at.date() == now.date() else (
            "tomorrow" if at.date() == (now + _dt.timedelta(days=1)).date() else at.strftime("%A"))
        shown = f"{day} at {_clock(at.timestamp())}"
        return self._did(f"reminder {what}", self.device.start(
            {"action": "android.intent.action.INSERT",
             "data": "content://com.android.calendar/events",
             "extras": {"title": what[:1].upper() + what[1:], "beginTime": begin,
                        "endTime": begin + 15 * 60 * 1000}}),
            f"I've opened a reminder to {what} {shown} in your calendar. Tap Save to keep it.",
            "Your calendar app wouldn't open the reminder.")

    def _text(self, low: str, text: str) -> Optional[str]:
        m = TEXT.match(low)
        if not m:
            return None
        who, body = m.group(1).strip(), self._own((m.group(2) or "").strip())
        if who in ("me", "you", "it", "that") or who.startswith(("me ", "you ", "received")):
            return None
        number = re.sub(r"[^\d+]", "", who) if re.fullmatch(r"[\d\s+()-]{7,}", who) else ""
        spec = {"action": "android.intent.action.SENDTO", "data": "smsto:" + number}
        if body:
            spec["extras"] = {"sms_body": body}
        aside = "" if number else f" Pick {who.title()} there, since I can't see your contacts."
        return self._did(f"text draft to {who}", self.device.start(spec),
                         f"I've opened a text{' saying ' + chr(34) + body + chr(34) if body else ''}."
                         f"{aside} It won't go until you press Send.",
                         "Your messages app wouldn't open.")

    def _email(self, low: str, text: str) -> Optional[str]:
        m = EMAIL.match(low)
        if not m:
            return None
        who, about = m.group(1).strip(), self._own((m.group(2) or "").strip())
        to = who if re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", who) else ""
        spec = {"action": "android.intent.action.SENDTO", "data": "mailto:" + to}
        if about:
            spec["extras"] = {"android.intent.extra.SUBJECT": about[:1].upper() + about[1:]}
        aside = "" if to else f" Add {who.title()}'s address there."
        return self._did(f"email draft to {who}", self.device.start(spec),
                         f"I've opened an email{' about ' + about if about else ''}.{aside} "
                         "It won't go until you press Send.", "Your mail app wouldn't open.")

    def _call(self, low: str, text: str) -> Optional[str]:
        m = CALL.match(low)
        if not m:
            return None
        who = m.group(1).strip()
        if who in ("it", "that", "me", "you", "him", "her", "them") or who.startswith(
                ("it ", "me ", "you ")):
            return None
        number = re.sub(r"[^\d+]", "", who) if re.fullmatch(r"[\d\s+()-]{3,}", who) else ""
        aside = "" if number else f" Find {who.title()} there, since I can't see your contacts."
        return self._did(f"dialer for {who}", self.device.start(
            {"action": "android.intent.action.DIAL", "data": "tel:" + number}),
            f"I've opened the dialer.{aside} The call starts only when you press Call.",
            "Your phone app wouldn't open.")

    def _camera(self, low: str, text: str) -> Optional[str]:
        m = CAMERA.match(low)
        if not m:
            return None
        video = m.group(1) == "video"
        action = ("android.media.action.VIDEO_CAMERA" if video
                  else "android.media.action.STILL_IMAGE_CAMERA")
        return self._did("opened the camera", self.device.start({"action": action}),
                         "Opening your camera. " + ("Press record when you're ready."
                                                    if video else
                                                    "Press the shutter when you're ready."),
                         "Your camera wouldn't open.")

    def _volume_set(self, low: str, text: str) -> Optional[str]:
        m = VOLUME_SET.match(low)
        if not m:
            return None
        if not getattr(self.device, "on_phone", False):
            return "I can only change the volume on your phone."
        cur = self.device.volume()
        now = cur[0] if cur else 0.5
        how, to, mute, rel = m.group(1), m.group(2), m.group(3), m.group(4)
        if mute or how == "all the way down":
            want = 0.0
        elif to:
            want = min(100, int(to)) / 100.0
        elif how == "all the way up":
            want = 1.0
        elif how == "up" or rel in ("louder", "up"):
            want = min(1.0, now + 0.2)
        else:
            want = max(0.0, now - 0.2)

        def run() -> str:
            ok = self.device.set_volume(want)
            if ok:
                self.record({"volume": want})
            return f"Media volume is now {_pct(want)}." if ok else "The volume wouldn't change."
        self.pending = (f"volume to {_pct(want)}", run)
        return f"Should I set the media volume to {_pct(want)}?"

    # ------------------------------------------------------------------ facts
    def _facts(self, low: str) -> Optional[str]:
        kinds = [k for k, rx in FACTS if rx.search(low)]
        if not kinds:
            return None
        asking = low.endswith("?") or bool(ASKING.match(low)) or len(low.split()) <= 3
        if not asking:
            return None
        if kinds[0] in ("time", "date", "status", "device"):
            kinds = kinds[:1]
        said = []
        for k in kinds[:2]:
            line = getattr(self, "_fact_" + k)()
            if line:
                said.append(line)
        return " ".join(said) if said else None

    def _fact_time(self) -> str:
        return f"It's {_clock(self._clock())}."

    def _fact_date(self) -> str:
        d = _dt.datetime.fromtimestamp(self._clock())
        return f"It's {d.strftime('%A, %B')} {d.day}."

    def _fact_battery(self) -> str:
        b = self.device.battery()
        if b is None:
            return "I can't read the battery here."
        level, charging = b
        before, at = self.remembered("battery")
        self.record({"battery": level, "charging": 1.0 if charging else 0.0})
        line = f"Your battery is at {_pct(level)}" + (" and charging." if charging else ".")
        if before is not None and at and abs(before - level) >= MAP_STEP \
                and self._clock() - at >= 600:
            line += f" It was {_pct(before)} when I checked at {_clock(at)}."
        return line

    def _fact_storage(self) -> str:
        s = self.device.storage()
        if s is None:
            return "I can't read the storage here."
        free, total = s
        self.record({"storage_free": free / total if total else 0.0})
        return f"You have {_gb(free)} free of {_gb(total)}."

    def _fact_network(self) -> str:
        n = self.device.network()
        if n is None:
            return "I can't see the network from here."
        self.record({"online": 1.0 if n.get("online") else 0.0,
                     "wifi": 1.0 if n.get("wifi") else 0.0})
        if not n.get("online") and not (n.get("wifi") or n.get("cellular")):
            return "You're not connected to the internet right now."
        via = "Wi-Fi" if n.get("wifi") else ("mobile data" if n.get("cellular") else
                                             ("a cable" if n.get("ethernet") else "a network"))
        return f"You're on {via}" + (" and online." if n.get("online") else
                                     ", but the internet isn't getting through.")

    def _fact_bluetooth(self) -> str:
        if self.device.bluetooth_needs_permission():
            def run() -> str:
                ok = self.device.request_permission("android.permission.BLUETOOTH_CONNECT")
                return ("I've asked your phone. Tap Allow, then ask me again." if ok
                        else "Your phone didn't show the permission.")
            self.pending = ("ask for Bluetooth permission", run)
            return "I need your phone's Bluetooth permission to see that. Should I ask for it?"
        b = self.device.bluetooth()
        if b is None:
            return "I can't see Bluetooth from here."
        return "Bluetooth is on." if b else "Bluetooth is off."

    def _fact_volume(self) -> str:
        v = self.device.volume()
        if v is None:
            return "I can't read the volume here."
        level, ringer = v
        self.record({"volume": level})
        ring = {"silent": " Your ringer is on silent.", "vibrate": " Your ringer is on vibrate."}
        return f"Media volume is at {_pct(level)}.{ring.get(ringer, '')}"

    def _fact_device(self) -> str:
        m = self.device.model()
        return f"You're on a {m}." if m else "I can't tell what device this is from here."

    def _fact_status(self) -> str:
        parts = [self._fact_battery(), self._fact_storage(), self._fact_network()]
        known = [p for p in parts if not p.startswith("I can't")]
        return " ".join(known) if known else "I can't read the phone from here."
