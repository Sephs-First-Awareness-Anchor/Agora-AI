#!/usr/bin/env python3
"""
Agora introductions: learning another person's voice with their permission
==========================================================================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

Agora learns its owner's voice by hearing it again and again. Another
person's voice is learned only when the owner introduces them and that
person says yes themselves:

    1. The owner introduces someone: "meet Jo", "this is my sister Jo",
       "I want you to meet Jo", "say hi to Jo", "Jo, meet Poedex".
       Only an introduction counts. Mentioning someone does not:
       "I met Jo yesterday", "Jo said hi", "say hi to Jo for me",
       "meet Jo at the store tomorrow", "this is Jo's phone".
    2. Agora greets them and asks them, not the owner, whether it may
       learn their voice. The yes has to come in a voice that is not the
       owner's, because only that person can agree for themselves.
       If the owner introduced them without a name ("this is my sister"),
       Agora asks their name first.
    3. They say their name six times, the way the owner did at birth.
       Each recording is turned into sound features and dropped; no
       recording is kept.
    4. From then on Agora knows their voice provisionally and comes to
       recognize it through recurrence, like the owner's.

Anyone can take it back: the person can say "forget my voice", or the
owner can say "forget Jo's voice".

This module only reads the words. The runtime decides who said them
from the sound.
"""

import math
import re
import time
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

SAMPLES_NEEDED = 6
SESSION_SECONDS = 120.0
SAME_PERSON_DISTANCE = 0.20
VOICE_KEYS = ("spectral_brightness", "voicing", "contour", "rhythm_variation")

_RELATIONS = (
    "friend|best friend|buddy|pal|brother|sister|mom|mum|mother|dad|father|son|"
    "daughter|wife|husband|partner|girlfriend|boyfriend|fiance|fiancee|cousin|aunt|"
    "uncle|grandma|grandmother|grandpa|grandfather|niece|nephew|roommate|neighbor|"
    "neighbour|coworker|co-worker|colleague|boss|kid|child|baby|bro|sis|"
    "little brother|little sister|big brother|big sister|stepmom|stepdad|"
    "stepbrother|stepsister|godmother|godfather|teacher|classmate"
)

# Words that follow "this is", "here's" or "meet" without being a name.
_NOT_A_NAME = set("""
a an the it its it's this that these those there here what who whom whose
how why when where which me you him her them us we they i my your his our
their mine yours ours theirs everyone everybody someone somebody anyone nobody
all some any each every so too very really just only not no yes yeah okay ok
good great fine nice cool awesome amazing bad sad mad crazy weird hard easy fun
funny wrong right true false important interesting beautiful lovely perfect
terrible horrible ridiculous insane wild huge big small little new old
going gonna about over done ready busy home up down out back off again
thing stuff one ones way time day night morning place kind sort lot bit
because if but and or then than also still even
gets got get go goes went come comes came see sees saw look looks
said says say tell tells told call calls called text texted
going why tomorrow today tonight later now soon yesterday
""".split())

# What may follow the name in an introduction ("this is Jo, she's my sister").
_MAY_FOLLOW = (r"^(?:$|,|and\b|from\b|he's\b|she's\b|they're\b|he\b|she\b|they\b|"
               r"who\b|my\b|our\b|everyone\b|everybody\b")


def _may_follow(rest: str, ai: str) -> bool:
    pattern = _MAY_FOLLOW + (r"|" + re.escape(ai) + r"\b" if ai else "") + ")"
    return bool(re.match(pattern, rest))


_FILLER = re.compile(
    r"^(?:(?:hey|hi|hello|okay|ok|so|um+|uh+|oh|well|look|listen|alright|"
    r"all right|guess what)\b[\s,]*)+")

_LEADS = (
    r"(?:i(?:'d| would)? (?:want|like|love) you to meet|"
    r"you (?:have|need|got) to meet|come (?:and )?meet|come say (?:hi|hello) to|"
    r"say (?:hi|hello|hey) to|meet|"
    r"(?:let me |i(?:'d| would) like to |i want to )?introduce(?: you to)?|"
    r"this here is|this is|here(?:'s| is))"
)

_YES = re.compile(
    r"^(?:yes|yeah|yea|yep|yup|sure|okay|ok|of course|go ahead|that's fine|"
    r"thats fine|fine|alright|all right|absolutely|definitely|please do|"
    r"you can|you may|i don't mind|i dont mind|i'm okay with|i'm ok with|"
    r"sounds good|why not|uh huh|mhm)\b")
_NO = re.compile(
    r"\b(?:no|nope|nah|don't|dont|do not|rather not|not now|no thanks|"
    r"not okay|not ok|i'd prefer not|i would prefer not|please don't)\b")
_NO_OBJECTION = re.compile(r"\b(?:don't mind|dont mind|do not mind|no problem|no worries)\b")
_CANCEL = re.compile(r"\b(?:never ?mind|forget it|cancel|stop that|skip it)\b")

_NAME_ANSWER = re.compile(
    r"^(?:(?:hi|hello|hey)[\s,]+)?(?:i'm|i am|im|my name is|my name's|it's|its|"
    r"call me|name's|they call me|you can call me)?\s*(?P<name>[a-z][a-z'-]*)")


@dataclass
class Introduction:
    name: Optional[str]
    relation: Optional[str] = None


def _clean(text: str) -> str:
    text = (text or "").lower().replace("’", "'")
    text = re.sub(r"[^a-z0-9',\s-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_filler(text: str, ai_name: str) -> str:
    previous = None
    while previous != text:
        previous = text
        text = _FILLER.sub("", text).strip()
        if ai_name and text.startswith(ai_name):
            text = text[len(ai_name):].lstrip(" ,")
    return text


def _plain_name(word: Optional[str], ai_name: str = "", owner: str = "") -> Optional[str]:
    if not word:
        return None
    word = word.strip("'-")
    if len(word) < 2 or len(word) > 20 or not word.isalpha():
        return None
    if word in _NOT_A_NAME or word in (ai_name, owner):
        return None
    return word.capitalize()


def find_introduction(text: str, ai_name: str = "", owner_name: str = "") -> Optional[Introduction]:
    """The person being introduced, or None when the line only mentions someone.

    An introduction presents someone to Agora now: a lead such as "meet",
    "this is" or "say hi to" opens the line (after a greeting or Agora's
    name), followed by the name and nothing that sends the meeting
    elsewhere. "I met Jo", "you should meet Jo sometime", "say hi to Jo
    for me" and "this is Jo's phone" are mentions, not introductions.
    """
    ai = _clean(ai_name)
    owner = _clean(owner_name)
    line = _strip_filler(_clean(text), ai)
    if not line:
        return None

    # "Jo, meet Poedex" / "Jo this is Poedex" / "Jo say hi to Poedex".
    if ai:
        m = re.match(r"^(?P<name>[a-z'-]+),?\s+(?:meet|this is|say (?:hi|hello) to)\s+"
                     + re.escape(ai) + r"\b", line)
        if m:
            name = _plain_name(m.group("name"), ai, owner)
            return Introduction(name) if name else None

    m = re.match(_LEADS + r"\s+(?:(?:my|our)\s+(?P<rel>" + _RELATIONS + r")\b\s*)?"
                 r"(?P<name>[a-z][a-z'-]*)?(?P<rest>.*)$", line)
    if not m:
        return None
    relation = m.group("rel")
    word = m.group("name") or ""
    rest = (m.group("rest") or "").strip()
    if word.endswith("'s") or rest.startswith("'s"):
        return None                                   # "this is Jo's phone"
    name = _plain_name(word, ai, owner)
    if name:
        if not _may_follow(rest, ai):
            return None                               # "meet Jo at the store tomorrow"
        return Introduction(name, relation)
    if relation and not word:
        if rest and not _may_follow(rest, ai):
            return None
        return Introduction(None, relation)           # "this is my sister"
    if relation and word and _may_follow((word + " " + rest).strip(), ai):
        return Introduction(None, relation)           # "this is my sister, she's visiting"
    return None


def name_from_answer(text: str, ai_name: str = "", owner_name: str = "") -> Optional[str]:
    """The name in "I'm Jo", "my name is Jo" or just "Jo"."""
    line = _clean(text)
    m = _NAME_ANSWER.match(line)
    if not m:
        return None
    return _plain_name(m.group("name"), _clean(ai_name), _clean(owner_name))


def says_no(text: str) -> bool:
    """A refusal, including "I'd rather not" and "okay, but don't"."""
    line = _clean(text)
    if _NO_OBJECTION.search(line) and not re.search(r"\bbut\b", line):
        return False
    return bool(_NO.search(line))


def says_yes(text: str) -> bool:
    """Agreement such as "yes", "sure, go ahead" or "I don't mind"."""
    if says_no(text):
        return False
    line = _clean(text)
    return bool(_YES.match(line) or _NO_OBJECTION.search(line))


def cancels(text: str) -> bool:
    return bool(_CANCEL.search(_clean(text)))


def find_forget_request(text: str, ai_name: str = "", owner_name: str = "") -> Optional[Tuple[str, Optional[str]]]:
    """("self", None) for "forget my voice"; ("name", "Jo") for "forget Jo's voice"."""
    line = _strip_filler(_clean(text), _clean(ai_name))
    if re.search(r"\b(?:forget|delete|erase|remove|stop (?:learning|knowing))\s+my voice\b", line):
        return ("self", None)
    m = re.search(r"\b(?:forget|delete|erase|remove|stop (?:learning|knowing))\s+"
                  r"(?P<name>[a-z'-]+?)(?:'s|s')\s+voice\b", line)
    if m:
        name = _plain_name(m.group("name"), _clean(ai_name), _clean(owner_name))
        if name:
            return ("name", name)
    return None


def _distance(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)) / max(1, len(a)))


@dataclass
class IntroductionSession:
    """One introduction under way: asking the name, asking permission, recording."""

    name: Optional[str]
    relation: Optional[str] = None
    stage: str = "consent"            # "name" -> "consent" -> "recording"
    samples: List[bytes] = field(default_factory=list)
    vectors: List[List[float]] = field(default_factory=list)
    last_activity: float = field(default_factory=time.monotonic)

    def __post_init__(self):
        if not self.name:
            self.stage = "name"

    def touch(self):
        self.last_activity = time.monotonic()

    def expired(self, now: Optional[float] = None) -> bool:
        return ((now if now is not None else time.monotonic()) - self.last_activity) > SESSION_SECONDS

    def add_sample(self, pcm: bytes, features: dict) -> bool:
        """Keep one recording of the name if it sounds like the same person."""
        vector = [float(features[k]) for k in VOICE_KEYS]
        if self.vectors:
            centre = [sum(col) / len(col) for col in zip(*self.vectors)]
            if _distance(vector, centre) > SAME_PERSON_DISTANCE:
                return False
        self.samples.append(pcm)
        self.vectors.append(vector)
        self.touch()
        return True

    @property
    def complete(self) -> bool:
        return len(self.samples) >= SAMPLES_NEEDED

    def clear_recordings(self):
        self.samples.clear()
        self.vectors.clear()
