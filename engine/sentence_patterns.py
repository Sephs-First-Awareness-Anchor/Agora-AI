"""Agora sentence patterns: the base frames, and the shapes that grow from them through use.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 11: the map helps settle what a new word means and use sharpens it; "this should
also play into the template creation and developmental evolution for its own sentence
structuring", and "I don't wanna forgo the already established base templates it evolves
from currently, just wanna adopt the reasoning into development".

So the base frames stay where they are (Language.say writes them) and are the root every
learned shape grows from. What is added here:

1. Shapes from what Agora hears. A sentence it understood is turned into a skeleton: the
   grammar words stay as they were said, and the words that carried the meaning become
   slots for their role (<thing:a>, <act:past>, <outcome:base>, <you>). Only the shape is
   kept, never the sentence: the same idea as Sir's transient reasoning spec, which keeps
   "the shape of the incident rather than the incident itself". Each shape counts how
   often it was heard and with how many different fillers, and records which base frame
   it belongs to (its provenance, the "where did this habit come from" rule of Dec 6).
   This is usage-based construction learning: item-based lines first, then a shape
   heard with different words in it becomes abstract (Tomasello 2003; Goldberg 2006).

2. Reasoning before a shape is used. A shape is Agora's to use only when
   - it was heard at least twice, with at least two different fillers (so it is a shape
     and not one memorized sentence);
   - its mood fits the meaning (a past-event shape can't carry a would-question answer);
   - Agora turns the question shape into its statement form (undoing the question order,
     swapping I and you), says the answer in it, reads its own sentence back with its own
     reader, and the reading says what it means (the same thing, the same doing, the same
     outcome). A shape that fails that check is kept but marked as not fitting that
     meaning; it is never deleted (Dec 6: acknowledge it doesn't apply, don't forget it).
   - talk after it was used did not show confusion; a "what?" counts against it.
   When the person asks in an adopted shape, Agora answers in that shape (people answer in
   the structure they were asked in: structural priming, Bock 1986; interactive alignment,
   Pickering & Garrod 2004). When one adopted shape is what the person uses most for that
   kind of meaning, it becomes Agora's own default for it. The base frame stays the
   fallback for everything else.

3. Shapes help reading. A sentence with one unknown word that sits where a learned shape
   has its outcome slot ("When I dropped my vase, it glorped.") tells Agora what the word
   is about, so it asks the right question instead of taking the word for a thing.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

MODALS = ("would", "could", "will", "can", "might", "should", "may")
PEOPLE = {"i": "<you>", "me": "<you>", "you": "<you>", "we": "<you>"}
DETS = ("a", "an", "the", "my", "your", "our", "some", "his", "her", "their")

# The base frames, written as skeletons. They are what Language.say already says; here
# they are the roots that learned shapes hang from, and what a question in the base form
# counts toward.
BASE = {
    "breaks.ask.hyp": "would <thing:a> <outcome:base> if <you> <act:past> it",
    "breaks.tell.event": "<thing:the> <outcome:past> when <you> <act:past> it",
}
ADOPT_HEARD = 2          # heard at least this often
ADOPT_FILLERS = 2        # with at least this many different fillers
OWN_DEFAULT = 3          # heard this often, and more than the base: Agora's own default


@dataclass
class Shape:
    key: str                         # kind.mode.mood
    skeleton: Tuple[str, ...]
    parent: str                      # the base frame it grew from
    heard: int = 0
    fillers: Set[str] = field(default_factory=set)
    confused: int = 0
    used: int = 0
    misfits: Set[str] = field(default_factory=set)   # meanings it failed to carry

    @property
    def text(self) -> str:
        return " ".join(self.skeleton)

    def abstract(self) -> bool:
        return self.heard - 2 * self.confused >= ADOPT_HEARD and len(self.fillers) >= ADOPT_FILLERS


def mood_of(skeleton: Tuple[str, ...]) -> str:
    """What kind of claim a shape makes, read off its form: 'would' and 'if' make it
    hypothetical; a past outcome with no modal is something that happened; otherwise it
    is a general rule."""
    if any(t in MODALS for t in skeleton):
        return "hyp"
    if any(t == "<outcome:past>" for t in skeleton):
        return "event"
    return "general"


def to_statement(skeleton: Tuple[str, ...]) -> Optional[Tuple[str, ...]]:
    """A question shape turned into the shape of its answer: the modal goes back after
    its subject ('would it break' -> 'it <modal> break'), and the answer opens with yes or
    no. Returns None when the shape has no question order to undo."""
    toks = list(skeleton)
    k = next((i for i, t in enumerate(toks) if t in MODALS and (i == 0 or toks[i - 1] == ",")), None)
    if k is None:
        return None
    # the subject runs up to the verb: the outcome, or 'be' before it ('would it be fine')
    end = next((i for i in range(k + 1, len(toks)) if toks[i].startswith("<outcome")
                or toks[i] == "be"), None)
    if end is None or end == k + 1:
        return None
    subject = toks[k + 1:end]
    out = toks[:k] + subject + ["<modal>"] + toks[end:]
    return tuple(["<yes>", ","] + out)


class PatternBook:
    """The shapes Agora has heard, by the base frame each grew from."""

    def __init__(self):
        self.shapes: Dict[Tuple[str, Tuple[str, ...]], Shape] = {}
        for key, text in BASE.items():
            sk = tuple(text.split())
            self.shapes[(key, sk)] = Shape(key, sk, parent="base")

    # ------------------------------------------------------------------ hearing
    def hear(self, key: str, skeleton: List[str], filler: str) -> Shape:
        sk = tuple(skeleton)
        s = self.shapes.get((key, sk))
        if s is None:
            parent = next((k for k in BASE if k.split(".")[0] == key.split(".")[0]
                           and k.split(".")[1] == key.split(".")[1]), "base")
            s = self.shapes[(key, sk)] = Shape(key, sk, parent=parent)
        s.heard += 1
        s.fillers.add(filler)
        return s

    def confused(self, key: str, skeleton: List[str]) -> None:
        s = self.shapes.get((key, tuple(skeleton)))
        if s is not None:
            s.confused += 1

    def base(self, key: str) -> Optional[Shape]:
        sk = BASE.get(key)
        return self.shapes.get((key, tuple(sk.split()))) if sk else None

    def is_base(self, s: Shape) -> bool:
        return s.parent == "base"

    # ------------------------------------------------------------------ choosing
    def for_answer(self, key: str, asked: Optional[Tuple[str, ...]], meaning: str) -> Optional[Shape]:
        """The learned shape to answer in, or None for the base frame. The shape the
        question was asked in comes first; otherwise the person's most used shape, once it
        is used more than the base."""
        if asked is not None:
            s = self.shapes.get((key, asked))
            if s is not None and self.is_base(s):
                return None                  # asked in the base frame: answered in it
            if s is not None and not self.is_base(s) and s.abstract() and meaning not in s.misfits:
                return s
        b = self.base(key)
        floor = max(OWN_DEFAULT - 1, b.heard if b else 0)
        best = [s for s in self.shapes.values() if s.key == key and not self.is_base(s)
                and s.abstract() and meaning not in s.misfits and s.heard > floor]
        best.sort(key=lambda s: (-s.heard, -len(s.fillers)))
        return best[0] if best else None

    def learned(self) -> List[Shape]:
        return [s for s in self.shapes.values() if not self.is_base(s)]

    # ------------------------------------------------------------------ reading
    def role_of(self, skeleton: List[str], unknown_at: int) -> Optional[Tuple[str, Shape]]:
        """Where an unknown word sits in a shape that was heard as abstract: the role of
        that slot. The rest of the sentence must match the shape token for token."""
        for s in self.shapes.values():
            if not s.abstract() or len(s.skeleton) != len(skeleton):
                continue
            slot = s.skeleton[unknown_at]
            if not slot.startswith("<"):
                continue
            if all(a == b for i, (a, b) in enumerate(zip(s.skeleton, skeleton)) if i != unknown_at):
                return slot[1:-1].split(":")[0], s
        return None

    # ------------------------------------------------------------------ the journal
    def dump(self) -> List[dict]:
        return [{"key": s.key, "shape": s.text, "parent": s.parent, "heard": s.heard,
                 "fillers": len(s.fillers), "confused": s.confused, "used": s.used,
                 "abstract": s.abstract()} for s in self.shapes.values()]
