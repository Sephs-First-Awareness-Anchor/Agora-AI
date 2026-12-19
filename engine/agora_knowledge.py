#!/usr/bin/env python3
"""
Agora general knowledge: everyday words it knows from birth and builds on
=========================================================================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

A newborn Agora used to know a dozen abstract anchors and asked about
nearly every word it heard. Sir's direction: give it a general knowledge
it can build upon, and infer from when it meets similar words.

Three layers:

    1. Birth vocabulary. A pack of everyday English (engine/data/
       general_knowledge.json, built from WordNet by
       tools/build_general_knowledge.py): what each common word means,
       words that mean much the same, opposites, and what it is a kind
       of. How many of the most common words a companion knows at birth
       follows its lexical gain, so a word-gifted specialty starts with
       more. Closed-class words (the, you, we're) are always known.
    2. Inference. A word it has not met is worked out from words it
       knows: forms of a known word (talking, figured, nicer), and
       words built from one (unkind = not kind, kindly = in a kind way,
       retell = tell again, careless = without care).
       A rarer word from the pack that it cannot build is related to a
       known word it is like, or a kind of, and Agora checks that guess
       with the owner rather than asking from nothing.
    3. Learning. What the owner explains or confirms is kept and used
       from then on, the same as birth knowledge.

Only words with nothing to go on are asked about outright.
"""

import json
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

PACK_PATH = Path(__file__).resolve().parent / "data" / "general_knowledge.json"
BASE_VOCABULARY = 8000
MIN_VOCABULARY = 3000
LEARNED_FILE = "learned_words.json"

_SUFFIXES = (
    # (ending, replacement, how) - "same" keeps the base meaning
    ("'s", "", "same"), ("s'", "s", "same"),
    ("ies", "y", "same"), ("es", "", "same"), ("s", "", "same"),
    ("ied", "y", "same"), ("ed", "e", "same"), ("ed", "", "same"), ("ed", "*", "same"),
    ("ing", "e", "same"), ("ing", "", "same"), ("ing", "*", "same"),
    ("iest", "y", "most"), ("est", "e", "most"), ("est", "", "most"), ("est", "*", "most"),
    ("ier", "y", "more"), ("er", "e", "more"), ("er", "", "more"), ("er", "*", "more"),
    ("ily", "y", "way"), ("ly", "", "way"), ("ly", "le", "way"),
    ("ness", "", "being"), ("iness", "y", "being"),
    ("ful", "", "full"), ("less", "", "without"),
    ("able", "", "can"), ("able", "e", "can"), ("ible", "", "can"),
    ("ment", "", "act"), ("ish", "", "somewhat"), ("ish", "e", "somewhat"),
)
_PREFIXES = (
    ("un", "not"), ("non", "not"), ("dis", "not"), ("in", "not"), ("im", "not"),
    ("il", "not"), ("ir", "not"), ("re", "again"), ("mis", "wrongly"),
    ("pre", "before"), ("over", "too much"), ("under", "too little"),
)
_RELATION_PHRASES = (
    (re.compile(r"\b(?:it's |its |is )?(?:like|kind of like|sort of like|similar to|same as|"
                r"the same as|another word for|means|meaning)\s+(?:a |an |the |being |to )?"
                r"(?P<w>[a-z']+)"), "like"),
    (re.compile(r"\b(?:the )?opposite of\s+(?:a |an |the |being )?(?P<w>[a-z']+)"), "opposite"),
    (re.compile(r"\b(?:a |an )?(?:kind|type|sort) of\s+(?P<w>[a-z']+)"), "kind"),
)


# How an answer to "what's X?" usually opens: "it's ...", "that's ...".
_ANSWER_OPENING = re.compile(
    r"^(?:(?:well|so|oh|um+|uh+|okay|ok)\s+)*(?:it's|its|it is|that's|thats|that is|"
    r"they're|theyre|they are|it means|that means)\s+")


def _head_noun(phrase: str) -> Optional[str]:
    """The last word of a short "a dog breed" answer, else None."""
    m = re.match(r"^(?:a|an)\s+(?:[a-z']+\s+){0,2}(?P<head>[a-z']+)$", phrase.strip())
    return m.group("head") if m else None


@dataclass
class Understanding:
    """What Agora makes of one word."""

    word: str
    base: str
    how: str = "same"                 # same | not | again | way | more | ... | learned
    gloss: str = ""
    known: bool = True
    like: List[str] = field(default_factory=list)
    opposite: List[str] = field(default_factory=list)
    kinds: List[str] = field(default_factory=list)
    also: str = ""                    # its everyday sense as another part of speech

    def meaning(self, max_words: int = 12) -> str:
        """A short spoken meaning: "not kind", "kind again", or the gloss."""
        base = self.base
        phrases = {
            "not": f"not {base}", "again": f"{base} again", "wrongly": f"{base} wrongly",
            "before": f"{base} before", "too much": f"too much {base}",
            "too little": f"too little {base}",
            "way": f"in {'an' if base[:1] in 'aeiou' else 'a'} {base} way",
            "more": f"more {base}", "most": f"the most {base}", "being": f"being {base}",
            "full": f"full of {base}", "without": f"without {base}",
            "can": f"able to be {base}" if not base.endswith("e") else f"able to be {base}d",
            "act": f"the act of {base}", "somewhat": f"somewhat {base}",
        }
        if self.how in phrases:
            return phrases[self.how]
        if not self.gloss:
            return f"like {self.like[0]}" if self.like else ""
        first = _shorten(self.gloss, max_words)
        if self.also:
            return f"{first}, or {_shorten(self.also, max_words)}"
        return first


def _shorten(gloss: str, max_words: int) -> str:
    """A gloss cut to a speakable length at a word boundary."""
    words = gloss.split()
    if len(words) <= max_words:
        return gloss
    cut = words[:max_words]
    # Don't end on a joining word ("... and", "... of the").
    while cut and cut[-1].lower() in ("and", "or", "of", "the", "a", "an", "to", "that",
                                      "which", "by", "in", "for", "with", "especially"):
        cut.pop()
    return " ".join(cut).rstrip(",;:")


class GeneralKnowledge:
    """The shared word pack, read once and kept for every companion."""

    _shared = None
    _lock = threading.Lock()

    def __init__(self, data: dict):
        self.order: List[str] = data.get("order", [])
        self.rank: Dict[str, int] = {w: i for i, w in enumerate(self.order)}
        self.words: Dict[str, list] = data.get("words", {})
        self.forms: Dict[str, str] = data.get("forms", {})
        self.function_words = frozenset(data.get("function_words", []))

    @classmethod
    def shared(cls, path: Optional[Path] = None) -> "GeneralKnowledge":
        with cls._lock:
            if cls._shared is None:
                path = Path(path or PACK_PATH)
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        cls._shared = cls(json.load(f))
                    logger.info(f"[KNOWLEDGE] Loaded {len(cls._shared.words)} words")
                except Exception as e:
                    logger.warning(f"[KNOWLEDGE] Word pack not available ({e})")
                    cls._shared = cls({})
            return cls._shared

    def entry(self, word: str) -> Optional[list]:
        return self.words.get(word)


def _undouble(stem: str) -> Optional[str]:
    """stopp -> stop, for stopped / stopping / bigger."""
    if len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1] not in "aeiouslz":
        return stem[:-1]
    return None


class WordKnowledge:
    """One companion's knowledge of words: birth vocabulary, inference, learning."""

    def __init__(self, storage_dir: Optional[str] = None, lexical_gain: float = 1.0,
                 pack: Optional[GeneralKnowledge] = None):
        self.pack = pack or GeneralKnowledge.shared()
        size = int(round(BASE_VOCABULARY * float(lexical_gain or 1.0)))
        self.vocabulary_size = max(min(MIN_VOCABULARY, len(self.pack.order)),
                                   min(size, len(self.pack.order)))
        self.storage_dir = Path(storage_dir) if storage_dir else None
        self.learned: Dict[str, dict] = {}
        self._load()

    # ---- what it knows ---------------------------------------------------
    def _born_knowing(self, word: str) -> bool:
        if word in self.pack.function_words:
            return True
        rank = self.pack.rank.get(word)
        return rank is not None and rank < self.vocabulary_size

    def _known_base(self, word: str) -> bool:
        return word in self.learned or self._born_knowing(word)

    def _direct(self, word: str, how: str = "same", base: Optional[str] = None) -> Understanding:
        base = base or word
        learned = self.learned.get(base)
        if learned:
            return Understanding(word, base, how if how != "same" else "learned",
                                 learned.get("gloss", ""), True,
                                 list(learned.get("like", [])), list(learned.get("opposite", [])),
                                 list(learned.get("kind", [])))
        entry = self.pack.entry(base)
        if entry:
            _, gloss, like, opposite, kinds = entry[:5]
            also = entry[5][1] if len(entry) > 5 and entry[5] else ""
            return Understanding(word, base, how, gloss, True, list(like), list(opposite),
                                 list(kinds), also if how == "same" else "")
        return Understanding(word, base, how, "", True)

    def _build(self, word: str, depth: int = 0) -> Optional[Tuple[str, str]]:
        """(base, how) for a word made from a known word, else None."""
        if depth > 2 or len(word) < 3:
            return None
        if word in self.pack.forms and self._known_base(self.pack.forms[word]):
            return self.pack.forms[word], "same"
        for ending, repl, how in _SUFFIXES:
            if not word.endswith(ending) or len(word) - len(ending) < 2:
                continue
            stem = word[: -len(ending)]
            if repl == "*":
                stem = _undouble(stem)
                if stem is None:
                    continue
            else:
                stem = stem + repl
            if self._known_base(stem):
                return stem, how
            inner = self._build(stem, depth + 1)
            if inner and how == "same":
                return inner
            if inner and inner[1] == "same":
                return inner[0], how
            if inner:
                return stem, how        # unkindly: in an unkind way
        for prefix, how in _PREFIXES:
            if word.startswith(prefix) and len(word) - len(prefix) >= 3:
                rest = word[len(prefix):]
                if self._known_base(rest):
                    return rest, how
                inner = self._build(rest, depth + 1)
                if inner and inner[1] == "same":
                    return inner[0], how
                if inner:
                    return rest, how
        return None

    def knows(self, word: str) -> bool:
        """Known from birth, learned, or worked out from a known word."""
        word = (word or "").lower().strip("'")
        if not word:
            return False
        return self._known_base(word) or self._build(word) is not None

    def understand(self, word: str) -> Optional[Understanding]:
        """What Agora makes of a word, or None when it has nothing to go on."""
        word = (word or "").lower().strip("'")
        if not word:
            return None
        if self._known_base(word):
            return self._direct(word)
        built = self._build(word)
        if built:
            return self._direct(word, built[1], built[0])
        return None

    def guess(self, word: str) -> Optional[Tuple[str, str]]:
        """For a word it doesn't know: ("like", known) or ("kind", known) to check, else None."""
        word = (word or "").lower()
        entry = self.pack.entry(word)
        if not entry or self.knows(word):
            return None
        _, _, like, _, kinds = entry[:5]
        for other in like:
            if self._known_base(other) and other not in self.pack.function_words:
                return ("like", other)
        for kind in kinds:
            if self._known_base(kind):
                return ("kind", kind)
        return None

    def is_content_word(self, word: str) -> bool:
        if word in self.pack.function_words:
            return False
        u = self.understand(word)
        if u is None:
            return False
        entry = self.pack.entry(u.base)
        return entry is None or entry[0] in ("n", "v", "a")

    def commonness(self, word: str) -> float:
        """1.0 for the most common words, toward 0.0 for rare ones."""
        u = self.understand(word)
        rank = self.pack.rank.get(u.base if u else word)
        if rank is None:
            return 0.0
        return max(0.0, 1.0 - rank / max(1, len(self.pack.order)))

    # ---- learning --------------------------------------------------------
    def learn(self, word: str, gloss: str = "", like=(), opposite=(), kind=(), source: str = "owner") -> bool:
        word = (word or "").lower().strip("'")
        if not word or word in self.pack.function_words:
            return False
        record = self.learned.setdefault(word, {"gloss": "", "like": [], "opposite": [],
                                                "kind": [], "source": source})
        if gloss and not record["gloss"]:
            record["gloss"] = gloss.strip()[:160]
        for key, values in (("like", like), ("opposite", opposite), ("kind", kind)):
            for v in values:
                v = (v or "").lower()
                if v and v != word and v not in record[key]:
                    record[key].append(v)
        self._save()
        return True

    def learn_from_explanation(self, word: str, text: str) -> bool:
        """Keep what the owner said a word means ("kind is like nice")."""
        word = (word or "").lower()
        line = re.sub(r"[^a-z' ]", " ", (text or "").lower())
        line = re.sub(r"\s+", " ", line).strip()
        if not word or not line:
            return False
        like, opposite, kind = [], [], []
        for pattern, relation in _RELATION_PHRASES:
            for m in pattern.finditer(line):
                w = m.group("w")
                if w == word or w in self.pack.function_words or not self.knows(w):
                    continue
                {"like": like, "opposite": opposite, "kind": kind}[relation].append(w)
        # The explanation itself is the meaning, said the owner's way:
        # "a dachshund is a kind of dog" and "it's a kind of dog" both keep
        # "a kind of dog".
        gloss = re.sub(r"^(?:a |an |the )?" + re.escape(word) + r"\s+(?:is|means|are)\s+", "", line)
        answered = gloss != line
        gloss, n = _ANSWER_OPENING.subn("", gloss)
        answered = answered or bool(n)
        if answered and not like and not opposite and not kind:
            head = _head_noun(gloss)
            if head and head != word and self.knows(head) and head not in self.pack.function_words:
                kind.append(head)                  # "a dog breed": a kind of breed
        if not answered and not (like or opposite or kind):
            if word not in line.split() or len(line.split()) < 3:
                return False
        if not gloss.strip():
            return False
        return self.learn(word, gloss=gloss, like=like, opposite=opposite, kind=kind)

    def confirm(self, word: str, relation: str, other: str) -> bool:
        """The owner agreed: word is like / a kind of the other word."""
        if relation == "kind":
            return self.learn(word, kind=[other])
        return self.learn(word, like=[other])

    # ---- persistence -----------------------------------------------------
    def _path(self) -> Optional[Path]:
        return self.storage_dir / LEARNED_FILE if self.storage_dir else None

    def _load(self):
        path = self._path()
        if path is None or not path.exists():
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.learned = {k: v for k, v in (data.get("words") or {}).items() if isinstance(v, dict)}
        except Exception as e:
            logger.warning(f"[KNOWLEDGE] Could not read learned words: {e}")

    def _save(self):
        path = self._path()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"words": self.learned}, f, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except Exception as e:
            logger.warning(f"[KNOWLEDGE] Could not save learned words: {e}")


# ---- reading questions about words ------------------------------------------

_MEANING_QUESTION = re.compile(
    r"\b(?:what (?:does|do|did) (?:the word )?(?:a |an |the )?(?P<a>[a-z']+) mean\b"
    r"|do you know what (?:a |an |the )?(?P<b>[a-z']+) (?:is|means)\b"
    r"|(?:what's|what is) the meaning of (?:the word )?(?:a |an |the )?(?P<c>[a-z']+)"
    r"|(?:define|definition of) (?:the word )?(?:a |an |the )?(?P<d>[a-z']+)"
    r"|(?:what's|whats|what is) (?:the word )?(?P<art>a |an )?(?P<e>[a-z']+)$)")
# "What's X?" that asks how things are, not what a word means.
_NOT_A_MEANING = frozenset("""
wrong new good up next left happening going cooking matter deal plan point problem
story time weather score difference catch rush use name news trouble weird funny
better worse best worst wrong right fun cool
""".split())
_YES = re.compile(r"^(?:yes|yeah|yep|yup|right|exactly|correct|sure|kind of|sort of|pretty much|uh huh|mhm)\b")
_NO = re.compile(r"^(?:no|nope|nah|not really|not quite|not exactly)\b")


def asked_meaning_of(text: str, function_words=frozenset()) -> Optional[str]:
    """The word in "what does kind mean?" / "what is a dog?", else None."""
    line = (text or "").lower().replace("’", "'")
    line = re.sub(r"\s+", " ", re.sub(r"[^a-z' ]", " ", line)).strip()
    m = _MEANING_QUESTION.search(line)
    if not m:
        return None
    word = next(m.group(k) for k in ("a", "b", "c", "d", "e") if m.group(k))
    if word in function_words or word in ("you", "it", "that", "this", "up", "going", "happening"):
        return None
    if m.group("e"):
        # "What's love?" or "what is a dog?" ask; "what's wrong?" doesn't.
        if word in _NOT_A_MEANING:
            return None
        if not m.group("art"):
            entry = GeneralKnowledge.shared().entry(word)
            if entry is not None:
                uses = {entry[0]} | ({entry[5][0]} if len(entry) > 5 and entry[5] else set())
                if "n" not in uses:
                    return None
    return word


def answers_yes(text: str) -> bool:
    return bool(_YES.match((text or "").lower().strip()))


def answers_no(text: str) -> bool:
    return bool(_NO.match((text or "").lower().strip()))
