#!/usr/bin/env python3
"""
Agora dialogue cues: questions, questions aimed at it, and corrections
======================================================================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's phone test (Dec 11) showed the companion answering "How are you
today" with a greeting, "Care to share" with "Thanks for letting me
know!", and "Why" with "Let me think..." and then nothing. The intent
classifier called most of those questions INFORM, so the reply came from
the wrong set of directed lines.

How others handle it (researched, not invented here):
- Question detection from word cues: a wh-word at the start, an inverted
  auxiliary ("is there", "do you"), or a question mark (Liscombe et al.
  2006; Boyer et al.). Speech-to-text drops the "?", so the word cues carry
  the weight.
- ChatScript rejoinders and AIML's <that>: what the bot said last decides
  how a short follow-up ("why", "care to share") is read.
- AIML's <srai>: a reformulation ("no, I said what things") is rerouted
  and answered as the question it restates.
- ELIZA's reflection: "I'm walking back to my sister's" is handed back as
  "you're walking back to your sister's", so a reply can stay on what the
  owner actually said.

Everything here is a pure function of the text, so the composer decides
what to say with it.
"""

import re
from typing import Optional

WH_WORDS = frozenset("what why how when where who which whose whom".split())
AUXILIARIES = frozenset(
    "is are am was were do does did can could will would should shall "
    "have has had may might must".split())

# Words people open with before the real sentence ("yeah is there...").
FILLERS = frozenset(
    "yeah yes yep yup no nah nope so well ok okay oh hey um uh umm hmm and "
    "but alright right like".split())

_WORD = re.compile(r"[a-z0-9']+")

# Questions aimed at the companion itself, checked in this order.
SELF_QUESTIONS = (
    ("how_long", re.compile(r"\bhow long\b.*\b(think|thinking|need|take|takes)\b")),
    ("wellbeing", re.compile(
        r"\bhow (are|r) (you|u)\b(?! (thinking|going to|gonna))"
        r"|\bhow('s| is) (it going|everything|your day)\b"
        r"|\bhow (have|you) (you )?been\b"
        r"|\bhow do (you|u) feel\b"
        r"|\bhow (are|r) (you|u) feeling\b"
        r"|\bhow you doing\b")),
    ("knows", re.compile(
        r"\bwhat (kind of )?(things|stuff) (do )?(you|u) know\b"
        r"|\bwhat do (you|u) know\b"
        r"|\bwhat (things|stuff) (do )?(you|u) (understand|like)\b")),
    ("opinion", re.compile(
        r"\bwhat (do|did) (you|u) (think|make) (about|of) (that|it|this|them|him|her)\b"
        r"|\bwhat('s| is) your (take|opinion)\b"
        r"|\bhow (do|does) (you|u|that) (feel|sound) (about|to) (that|it|this)\b"
        r"|^(any )?thoughts$")),
    ("thinking", re.compile(
        r"\bwhat (things |stuff )?(are |were )?(you|u) (thinking|think)( about| of)?\b"
        r"|\bwhat (things |stuff )?(you|u) (are |were |'re )?(thinking|think)\b"
        r"|\bwhat('s| is) on your mind\b"
        r"|\bwhat (are|were) (you|u) (thinking|wondering)\b")),
    ("topic_offer", re.compile(
        r"\b(anything|something) (that )?(you|u) (want|wanna|would like|'d like) to (talk|chat) about\b"
        r"|\bwhat (do )?(you|u) (want|wanna) to (talk|chat) about\b"
        r"|\bwhat should we (talk|chat) about\b")),
    ("share", re.compile(r"\b(care|want|wanna|like) to share\b|^share\b|^do tell\b")),
)

# A bare "what things" restates the last question about it.
_BARE_THINGS = re.compile(r"^what (things|stuff)$")
_WHY = re.compile(r"^(why|why not|how come|but why|why's that|why is that)$")
_REPAIR = re.compile(
    r"^(?:no,? |nah,? )?(?:i said|i was asking|i asked|i meant|i mean|i was saying)"
    r"(?: you)?[, ]+(.+)$")

# ELIZA-style reflection of first-person statements.
_REFLECT = {
    "i": "you", "i'm": "you're", "im": "you're", "i've": "you've", "ive": "you've",
    "i'll": "you'll", "i'd": "you'd", "me": "you", "my": "your", "mine": "yours",
    "myself": "yourself", "am": "are", "was": "were",
}
_FIRST_PERSON_START = frozenset(
    "i i'm im i've ive i'll i'd i was my".split())


def words(text: str):
    return _WORD.findall((text or "").lower())


def strip_fillers(text: str) -> str:
    """Drop opening fillers: "Yeah is there anything" -> "is there anything"."""
    ws = words(text)
    while len(ws) > 1 and ws[0] in FILLERS:
        ws = ws[1:]
    return " ".join(ws)


def is_question(text: str) -> bool:
    """True when the line asks something, from word cues as much as "?"."""
    raw = (text or "").strip()
    if not raw:
        return False
    if raw.endswith("?"):
        return True
    ws = strip_fillers(raw).split()
    if not ws:
        return False
    first = ws[0].split("'")[0]
    if first in WH_WORDS:
        return True
    if first in AUXILIARIES and len(ws) >= 2:
        return True
    joined = " ".join(ws)
    if re.match(r"^(care to|mind if|wanna|tell me (what|why|how|about))\b", joined):
        return True
    # Speech comes without a "?", and a question can follow a lead-in: "having one
    # thing on my mind do you remember what that one thing was" (Sir's log, Dec 16).
    return bool(re.search(r"\b(?:do|did|can|could|would|will) you (?:remember|know|hear|see|"
                          r"think|recall)\b", joined.lower()))


def repair(text: str) -> Optional[str]:
    """ "No I said what things" -> "what things": the question it restates."""
    m = _REPAIR.match(strip_fillers(text))
    if not m:
        return None
    rest = m.group(1).strip()
    return rest or None


def self_question(text: str, last_kind: Optional[str] = None) -> Optional[str]:
    """Which question about itself this is, if any.

    Kinds: wellbeing, opinion, thinking, knows, topic_offer, share, how_long, why.
    `last_kind` is the kind it answered last, so a bare "what things" or
    "care to share" is read against it (ChatScript's rejoinder idea).
    """
    restated = repair(text)
    line = strip_fillers(restated or text)
    if not line:
        return None
    if _WHY.match(line):
        return "why"
    if _BARE_THINGS.match(line):
        return last_kind if last_kind in ("thinking", "knows") else "thinking"
    for kind, pattern in SELF_QUESTIONS:
        if pattern.search(line):
            return kind
    return None


def reflect(text: str, max_words: int = 12) -> Optional[str]:
    """Hand a short first-person statement back: "I'm out" -> "you're out"."""
    if is_question(text) or repair(text):
        return None
    # Keep the owner's own spelling ("Deeni" stays "Deeni").
    raw = re.findall(r"[A-Za-z0-9']+", text or "")
    while len(raw) > 1 and raw[0].lower() in FILLERS:
        raw = raw[1:]
    ws = [w.lower() for w in raw]
    if not ws or len(ws) > max_words:
        return None
    if ws[0] not in _FIRST_PERSON_START:
        return None
    # "you" could turn back into "I" or "me"; a wrong guess reads worse
    # than leaving the line alone, so those statements aren't handed back.
    if any(w in ("you", "your", "you're", "yours", "u") for w in ws):
        return None
    out = [_REFLECT.get(low, orig) for low, orig in zip(ws, raw)]
    return " ".join(out)
