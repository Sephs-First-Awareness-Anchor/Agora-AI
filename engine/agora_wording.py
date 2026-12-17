"""Agora's own way of saying things: stock lines said its way, not the same way every time.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir (Dec 12): "I don't mind stock lines so long as the system doesn't default to the use
of those stock lines repetitively and it learns to adjust those stock replies into its own
voice ya know it's own way of saying things."

Agora is scripted and directed, so its stock lines stay. What changes is how each one is
said. (Its spoken voice, pitch and pace, is engine/agora_voice.py; this is its wording.)
Ideas from others, fitted to a small offline companion:

  a way of talking set at birth
                    PERSONAGE (Mairesse and Walker 2007, 2011) shows that a handful of
                    generation choices (which acknowledgement, whether to use the
                    listener's name, exclamations, how much to say) carry a recognisable
                    personality. Each Agora's choices come from the variation profile it
                    was born with, so two Agoras say the same stock line differently, and
                    one Agora sounds like itself over time.
  the owner's words lexical entrainment (Brennan and Clark 1996): people in conversation
                    come to share words. When the owner keeps saying "gotcha" or "cool",
                    those words join Agora's acknowledgements.
  what lands        a phrasing the owner carried the talk on from is kept as one of
                    Agora's own lines; one that drew "huh?" loses ground.
  not again soon    ChatScript's rule that a line used is not used again soon, kept
                    across sessions: how often each stock line has been said is
                    remembered, and a worn line gives way to the rest.

Nothing here invents content: a stock line keeps its meaning; only its acknowledgement,
the name, its punctuation and its length change.
"""
from __future__ import annotations

import random
import re
from typing import Dict, List, Optional, Tuple

# Agora's palette of acknowledgements. Each Agora ranks them differently at birth.
ACKS = ["Mm-hm.", "Got it.", "Okay.", "I see.", "Right.", "Ah.", "Oh?", "Huh.", "Sure.",
        "Yeah.", "Oh, okay.", "Noted."]
# What the owner says that is an acknowledgement worth taking up as a word of its own.
OWNER_ACKS = {"gotcha": "Gotcha.", "cool": "Cool.", "nice": "Nice.", "yep": "Yep.",
              "makes sense": "Makes sense.", "fair enough": "Fair enough.",
              "for sure": "For sure.", "true": "True.", "bet": "Bet.",
              "alright": "Alright.", "neat": "Neat.", "same": "Same."}
# Openers the stock lines start with: these are the part its way of talking rewrites.
_STOCK_ACK = re.compile(
    r"^(?:i see!?|oh,? really\??|i hear you|got it|okay!?|ok|mm-hm|oh yeah\??|nice|hmm|"
    r"good question|sure|right|yeah|of course|anytime|my pleasure)[,.!?]*$", re.IGNORECASE)
# a hesitation that opens a sentence: 'Hmm, I don't know yet.'
_HESITATION = re.compile(r"^(hmm|well),\s+(.+)$", re.IGNORECASE)
# A closing sentence that only fills space: a terse Agora drops it.
_FILLER = re.compile(r"^(?:that makes sense|i'm listening|i'm here|i hear you)[.!]*$",
                     re.IGNORECASE)
# acknowledgements that can open a sentence: 'Right, you fixed the sink'
# (none that judges: 'Cool, you're tired' would be wrong)
LEADS = {"Mm-hm.", "Got it.", "Okay.", "I see.", "Right.", "Ah.", "Yeah.", "Gotcha.",
         "Alright."}
KEPT_MAX = 12          # own lines kept per intent
WORN = 3               # uses after which a stock line clearly steps back


def _sentences(text: str) -> List[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


class OwnWording:
    """How this Agora says its stock lines, born with it and shaped by use."""

    def __init__(self, seed: int = 0, traits: Optional[Dict[str, float]] = None):
        traits = traits or {}
        rng = random.Random(f"wording-{seed}")

        def t(k: str) -> float:              # birth offsets are +-0.1; spread to +-0.5
            return max(-1.0, min(1.0, 5.0 * float(traits.get(k, 0.0))))
        # PERSONAGE-like choices, fixed at birth
        self.name_rate = round(0.15 + 0.12 * (t("warmth") + 1) + rng.uniform(-0.05, 0.05), 3)
        self.exclaim = round(0.1 + 0.15 * (t("assertiveness") + 1) + rng.uniform(-0.05, 0.05), 3)
        self.terse = round(0.3 + 0.15 * (t("precision") + 1) - 0.1 * (t("empathy") + 1)
                           + rng.uniform(-0.05, 0.05), 3)
        ranked = ACKS[:]
        rng.shuffle(ranked)
        # its born favourites lead; the rest stay possible
        self.acks: Dict[str, float] = {a: round(2.0 - 1.5 * i / len(ranked), 3)
                                       for i, a in enumerate(ranked)}
        self.uses: Dict[str, int] = {}               # stock line (as written) -> times said
        self.own: Dict[str, Dict[str, float]] = {}   # intent -> its own phrasings -> standing
        self.turn = 0
        self._last_ack = ""
        self._recent_acks: List[str] = []
        self._last_named = -10
        self._pending: Optional[Tuple[str, str, str, str]] = None  # intent, base, said, ack
        self.last_used: Dict[str, int] = {}          # stock line (as written) -> turn last said
        self._rng = rng

    # ---------------------------------------------------------------- saying
    @property
    def recent(self) -> List[str]:
        """The stock lines used in the last few turns, oldest first, read off when each
        was last used (a fact about its repertoire, not a record of what was said)."""
        near = [(t, b) for b, t in self.last_used.items() if t > self.turn - 8]
        return [b for _, b in sorted(near)]

    def wear(self, line: str) -> float:
        """How fresh a stock line still is (1 unused, falling toward 0 with use)."""
        return 1.0 / (1.0 + self.uses.get(line, 0) / WORN)

    def say(self, line: str, name: str) -> str:
        """A stock line in this Agora's own way: same meaning, its own wording."""
        name = name or "friend"
        parts = _sentences(line)
        if not parts:
            return line
        named_before = any(name in p for p in parts)
        parts = [re.sub(rf",\s*{re.escape(name)}(?=[.!?])", "", p) for p in parts]
        parts = [re.sub(rf"^{re.escape(name)},?\s*", "", p) for p in parts]
        parts = [p for p in parts if p.strip(" ,.!?")]
        ack = ""
        if parts and _STOCK_ACK.match(parts[0]):
            parts = parts[1:]
            ack = self.nod()
        if len(parts) > 1 and self.terse > 0.45:
            parts = [p for p in parts if not _FILLER.match(p)] or parts[:1]
        if ack and parts and _FILLER.match(parts[0]) and self.terse > 0.35:
            parts = parts[1:]
        if not ack and not parts:
            ack = self.nod()
        # A hesitation leading the first sentence ("Hmm, I don't know yet") is said its
        # way too: a terse Agora drops it, the rest trade it for the other one.
        if not ack and parts:
            m = _HESITATION.match(parts[0])
            if m:
                if self.terse > 0.35:
                    parts[0] = m.group(2)[:1].upper() + m.group(2)[1:]
                else:
                    other = "Well" if m.group(1).lower() == "hmm" else "Hmm"
                    parts[0] = f"{other}, {m.group(2)}"
        # the name: some Agoras use it often, none every time
        use_name = named_before and (self.turn - self._last_named >= 3) \
            and self._rng.random() < self.name_rate * 2
        out = []
        if ack:
            a = ack
            if use_name and a.endswith("."):
                a = a[:-1] + f", {name}."
                self._last_named, use_name = self.turn, False
            out.append(self._punct(a))
        for i, p in enumerate(parts):
            if use_name and i == len(parts) - 1 and p.endswith((".", "!")):
                p = p[:-1] + f", {name}" + p[-1]
                self._last_named, use_name = self.turn, False
            out.append(p)
        said = " ".join(out).strip()
        return said or line

    def nod(self, leading: bool = False) -> str:
        """Its own favourites most often; one it just used steps back for a while.
        leading: only ones that can start a sentence ('Right, you fixed the sink')."""
        # a nod said in the last three steps out, the way people vary 'okay' and 'got
        # it'; older ones only weigh less (Sir, Dec 12: stock lines not leaned on)
        fresh = [(a, s / (1.0 + 1.5 * self._recent_acks.count(a)))
                 for a, s in self.acks.items()
                 if s > 0 and (not leading or a in LEADS)]
        pool = [(a, w) for a, w in fresh if a not in self._recent_acks[-3:]] or \
            [(a, w) for a, w in fresh if a != self._last_ack]
        if not pool:
            pool = list(self.acks.items())
        top = sorted(pool, key=lambda kv: kv[1], reverse=True)[:4]
        a = self._rng.choices([x for x, _ in top], weights=[max(0.05, s) for _, s in top])[0]
        self._last_ack = a
        self._recent_acks = (self._recent_acks + [a])[-6:]
        return a

    def opener(self, text: str) -> str:
        """'Got it, you fixed the sink' or 'So you fixed the sink': the opening word
        in its own way, so a line handed back doesn't open the same way every time."""
        m = re.match(r"^(?:got it,|so|oh,)\s+(.+)$", text, re.IGNORECASE)
        if not m:
            return text
        if self._rng.random() < 0.25:
            self._last_ack = "So"
            return "So " + m.group(1)
        a = self.nod(leading=True).rstrip(".!?")
        return f"{a}, {m.group(1)}"

    def _punct(self, s: str) -> str:
        if s.endswith(".") and len(s.split()) <= 3 and self._rng.random() < self.exclaim:
            return s[:-1] + "!"
        return s

    # ---------------------------------------------------------------- learning
    def said(self, intent: str, base: str, text: str):
        """A stock line went out, said as text."""
        self.turn += 1
        self.uses[base] = self.uses.get(base, 0) + 1
        self.last_used[base] = self.turn
        ack = next((a for a in self.acks if text.startswith(a.rstrip(".!?"))), "")
        self._pending = (intent, base, text, ack)

    def tick(self):
        """A turn that used no stock line."""
        self.turn += 1
        self._pending = None

    def heard(self, user_text: str):
        """The owner's own acknowledgements join its words as they come up (entrainment)."""
        low = re.sub(r"[^a-z' ]", "", (user_text or "").lower()).strip()
        if not low or len(low.split()) > 3:
            return
        for word, ack in OWNER_ACKS.items():
            if low == word or low.startswith(word + " ") or low.endswith(" " + word):
                self.acks[ack] = round(min(2.5, self.acks.get(ack, 0.6) + 0.5), 3)

    def landed(self, how_well: Optional[float]):
        """How the last stock line went: the talk carried on from it, or it drew 'huh?'."""
        pending, self._pending = self._pending, None
        if pending is None or how_well is None:
            return
        intent, base, text, ack = pending
        if ack:
            self.acks[ack] = round(max(0.1, min(2.5, self.acks[ack] + (how_well - 0.5))), 3)
        book = self.own.setdefault(intent, {})
        if text != base and how_well >= 0.75:
            book[text] = round(book.get(text, 0.0) + 1.0, 3)
            if len(book) > KEPT_MAX:
                del book[min(book, key=book.get)]
        elif how_well <= 0.35 and text in book:
            book[text] = round(book[text] - 1.0, 3)
            if book[text] <= 0:
                del book[text]

    def own_lines(self, intent: str) -> List[str]:
        return [t for t, s in self.own.get(intent, {}).items() if s > 0]

    # ---------------------------------------------------------------- keeping
    def to_dict(self) -> Dict:
        # what is kept is the pattern: how often and when each line of its repertoire was
        # used, and which acks and own phrasings landed. Nothing said to it or by it is
        # kept as said (Sir's transient reasoning rule, Dec 11)
        return {"acks": self.acks, "uses": self.uses, "own": self.own, "turn": self.turn,
                "last_used": self.last_used}

    def load(self, data: Optional[Dict]):
        if not data:
            return
        self.acks.update({k: float(v) for k, v in (data.get("acks") or {}).items()})
        self.uses = {k: int(v) for k, v in (data.get("uses") or {}).items()}
        self.own = {k: dict(v) for k, v in (data.get("own") or {}).items()}
        self.turn = int(data.get("turn", 0))
        self.last_used = {k: int(v) for k, v in (data.get("last_used") or {}).items()}
