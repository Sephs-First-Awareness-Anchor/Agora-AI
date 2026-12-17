#!/usr/bin/env python3
"""
Agora mind: one shared place where every sense keeps what it learns and reasons
===============================================================================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's word after the Dec 11 phone test: the talk "isn't genuine", what is
said "isn't getting fed back into what can be said later", and there is no
reasoning behind how it learns. He asked for all four parts at once, with
reasoning first: "it needs to reason across all of them... subsystems
communicating with other subsystems".

So this is one hub. Speech, sight, hearing and mood all write facts into it,
and reasoning reads across all of them:

1. Memory of what it is told. Simple constructions ("my X is Y", "X loves Y",
   "I'm building Y", "my dog Deeni") become facts about people and things,
   kept in the owner's own words and dated. This is the persona memory that
   long-running companions keep (Xu et al. 2022, "Beyond Goldfish Memory";
   "Long Time No See"), and ELIZA's MEMORY of "my ..." lines (Weizenbaum 1966).
2. Reasoning. Small forward rules over every fact, whatever sense it came
   from: kind chains from its word knowledge (Deeni is a dog, a dog is an
   animal), joins ("I took Deeni to the park" + "Deeni loves the park"),
   recognition across senses (a dog seen + "Deeni is my dog"), mood (a long
   day + "music helps me relax"), contradictions, and what it doesn't know
   yet (a sister with no name).
3. Constructions from the owner. The owner's own predicates are how it says
   facts back; the owner's questions and short reactions, once used twice,
   become lines it can use itself (usage-based, item-based constructions,
   Tomasello; Chang 2004). No thumbs-up is needed.
4. Word meaning across situations. A new word's kind is the one that keeps
   turning up with it: "my dog Deeni", "Deeni barked", "dinner was spaghetti"
   (cross-situational learning, Yu & Smith 2007; Siskind 1996).

Agora stays directed: the frames that speak these facts are authored. What
fills them comes from its owner and its own senses.
"""

import json
import logging
import re
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Word classes the constructions need
# ---------------------------------------------------------------------------
BE = frozenset("is are was were am be".split())
HAVE = frozenset("has have had got gets".split())
LIKE_VERBS = {"like": "likes", "likes": "likes", "liked": "likes", "enjoy": "likes",
              "enjoys": "likes", "enjoyed": "likes", "love": "loves", "loves": "loves",
              "loved": "loves", "adore": "loves", "adores": "loves", "hate": "hates",
              "hates": "hates", "hated": "hates", "dislike": "hates", "dislikes": "hates",
              "prefer": "likes", "prefers": "likes"}
LIVE_VERBS = frozenset("live lives lived stay stays".split())
WORK_VERBS = frozenset("work works worked".split())
FEEL_VERBS = frozenset("help helps helped make makes made".split())
DOING_WORDS = frozenset(
    "building making working learning reading writing watching playing studying "
    "planning fixing cooking coding drawing painting training".split())
IRREGULAR_PAST = frozenset(
    "went took ate made saw had got came called bought did gave told met ran drove "
    "rode left found brought sent sat slept woke wrote read heard felt kept lost "
    "paid spent won thought caught taught fed walked".split())
SUBJECT_PRONOUNS = frozenset("he she they it him her them".split())
FILLERS = frozenset("so well yeah yes ok okay oh um uh and but hey also anyway like actually "
                     "no nope alright".split())
NAME_STOP = frozenset(
    "i i'm im you me my your we our he she they it the a an to and but or so "
    "this that these those there here today tonight tomorrow yesterday".split())
TIME_TAILS = ("today", "tonight", "yesterday", "this morning", "this afternoon",
              "this evening", "last night", "again", "too", "earlier", "right now",
              "at night", "every day")
# "my favorite color is green", "my sister's favourite food is pizza"
OWNER_FAVORITE_Q = re.compile(r"^what (?:is|are|was) (my|[\w ]+?'s) (?:favou?rite|fave) (\w+(?: \w+)?)$")
FAVORITE = re.compile(r"^(my|my \w+'s|\w+'s) (?:favou?rite|fave) (\w+(?: \w+)?) "
                      r"(?:is|are|was|has always been|would be) (.+)$")
# "... because it's the color of life", or that alone right after a fact
REASON = re.compile(r"(^|\s)(?:because|'cause|cuz|^cause)\s+(.+)$", re.I)
# What's on the owner's mind (Sir's log, Dec 16): "ice cream on my mind" was lost. It is
# one relation the mind reads, like a favourite. What happens when the owner names only
# "one thing" or "something" is not about minds (Sir, Dec 17: fix the broader problem):
# any statement whose object is a stand-in waits for the thing (see _store, _fill), and
# any "do you remember" is answered by recall over everything said (see _recall).
ON_MIND = re.compile(r"^(?:i(?:'ve| have)? (?:got |had )?|i'm |im |got |have |had )?(.+?) on my mind$")
THINKING_OF = re.compile(r"^i(?:'m| am|'ve been| have been| was)? thinking (?:about|of) (.+)$")
MIND_PLACEHOLDERS = frozenset([
    "one thing", "just one thing", "only one thing", "something", "a thing", "a lot",
    "lots", "stuff", "things", "some things", "a few things", "anything", "one",
    "that", "this", "it", "nothing", "a lot of things", "so much", "much"])
# a stand-in that names no thing at all: nothing waits for it, and it isn't kept
NO_THING = frozenset(["nothing", "anything", "that", "this", "it", "much", "so much"])
# "do you remember what that one thing was", "what did I tell you about Deeni", "what was
# on my mind": one kind of question, answered by recall
RECALL = re.compile(
    r"\b(?:do|did|can|could) you (?:still )?(?:remember|recall)\b(?P<x>.*)$"
    r"|\bwhat (?:did|have|was it) i (?:say|said|tell you|told you|mention|mentioned)\b(?P<y>.*)$"
    r"|^(?:so )?what (?:was|is|were) (?P<z>.*\b(?:i said|on my mind|one thing|that thing|i told you)\b.*)$"
    r"|^what(?:'s| is) (?P<w>that one thing)(?: was)?$")
RECALL_REFERS = frozenset("that it this thing one".split())
RECALL_STOP = frozenset("""what that it this was is were the a an one thing things about on
    i me my you your said say told tell mention mentioned remember recall do did can
    could still of to again earlier before having had have got""".split())
MIND_TOLD = re.compile(r"^(?:it was|it's|its|it is|that was|that's|thats|the thing was) (.+)$")
MIND_TURNS = 5               # "what that was" means the thing on its mind this many turns on
ADJ_BEFORE_NOUN = frozenset("best little big older younger old new baby step".split())

# Who in a life gets a name (asked for when missing).
NAMED_KINDS = frozenset(
    "sister brother mom mother dad father wife husband son daughter friend boss "
    "girlfriend boyfriend partner cousin aunt uncle grandma grandpa grandmother "
    "grandfather niece nephew dog cat puppy kitten pet bird horse fish roommate "
    "neighbor coworker teacher kid baby".split())
LIVING_KINDS = frozenset("person relative animal organism juvenile".split())

# Owner words that say a turn went badly or well (mood evidence from words).
LOW_WORDS = frozenset(
    "tired sad stressed exhausted rough bad sick upset lonely angry worried "
    "anxious hurt down".split())
HIGH_WORDS = frozenset("great awesome happy excited good amazing fun nice glad".split())
POSITIVE_REACTIONS = frozenset(
    "nice cool awesome great good sweet dope lol haha yay love wow perfect "
    "yes yeah right exactly true".split())
NEGATIVE_REACTIONS = frozenset("damn dang ugh sucks bad sad oof yikes rip awful terrible shoot".split())

# Words that put a thing among food (for "what do I like to eat").
FOOD_HINTS = frozenset(
    "eat ate eating food dinner lunch breakfast meal snack cook cooked cooking "
    "made dish tasty delicious hungry".split())
FOOD_KINDS = frozenset("food meal dish nourishment foodstuff fruit vegetable dessert".split())

# Relations where a new value replaces the old one (a change worth asking about).
FUNCTIONAL = frozenset(["name", "lives", "works"])
NOT_WORDS = frozenset(["don't", "dont", "doesn't", "doesnt", "never", "didn't", "didnt"])
STALE_WORDS = frozenset(["anymore", "now", "any", "longer", "the", "a", "an", "at", "in",
                         "for", "as", "to", "on", "with"])

RECENT_SENSE_TURNS = 2       # sight/sound counts as "now" for this many turns
RECALL_COOLDOWN = 6          # a fact recalled is not recalled again for this many turns
PLACE_WORDS = frozenset("in at to from near around downtown".split())
PROMOTE_COUNT = 2            # owner constructions used this often become its own
KIND_EVIDENCE_MIN = 2.0      # evidence needed to settle a new word's kind


def _now_day() -> str:
    return time.strftime("%Y-%m-%d")


_TOKEN = re.compile(r"[A-Za-z0-9']+")


def _expand(token: str) -> List[str]:
    """Split contractions the constructions read: I'm -> I am, it's -> it is."""
    low = token.lower()
    if low in ("i'm", "im"):
        return ["I", "am"]
    if low.endswith("'re"):
        return [token[:-3], "are"]
    if low.endswith("'ve"):
        return [token[:-3], "have"]
    if low.endswith("'ll"):
        return [token[:-3], "will"]
    if low in ("it's", "that's", "he's", "she's", "there's", "what's", "who's", "where's"):
        return [token[:-2], "is"]
    return [token]


def tokens(text: str) -> List[str]:
    out = []
    for t in _TOKEN.findall(text or ""):
        out.extend(_expand(t))
    return out


def _reflect(words: List[str]) -> str:
    """The owner's words handed back: my -> your, me -> you, am -> are, and what they
    said of Agora back to Agora: you -> me, your -> my ('something to tell you')."""
    swap = {"my": "your", "me": "you", "myself": "yourself", "mine": "yours",
            "i": "you", "am": "are", "our": "your", "us": "you",
            "you": "me", "your": "my", "yours": "mine", "yourself": "myself"}
    return " ".join(swap.get(w.lower(), w) for w in words)


def _strip_tails(words: List[str]) -> List[str]:
    low = " ".join(w.lower() for w in words)
    changed = True
    while changed and words:
        changed = False
        for tail in TIME_TAILS:
            if low.endswith(" " + tail) or low == tail:
                n = len(tail.split())
                words = words[:-n]
                low = " ".join(w.lower() for w in words)
                changed = True
                break
    return words


@dataclass
class Fact:
    subject: str                 # entity key: "user", "my:sister", "deeni"
    relation: str                # is_a, name, is, has, likes, loves, hates, lives, works,
                                 # doing, did, does, makes_feel, seen, heard
    value: str                   # lower-case value words
    surface: str = ""            # the owner's own predicate, handed back ("loves the park")
    modality: str = "said"       # said | seen | heard | felt
    day: str = ""
    turn: int = 0
    count: int = 1
    superseded: bool = False
    why: str = ""                # the owner's reason, when they gave one ("because ...")

    def key(self) -> str:
        return f"{self.subject}|{self.relation}|{self.value}"


@dataclass
class Thought:
    kind: str                    # recall | join | recognize | sound | mood | missing |
                                 # contradiction | ask_like
    priority: float
    slots: Dict[str, str] = field(default_factory=dict)
    facts: List[str] = field(default_factory=list)   # fact keys it draws on


@dataclass
class Answer:
    kind: str                    # about | unknown | likes | today | is_a | name | none_yet
    slots: Dict[str, str] = field(default_factory=dict)
    facts: List[str] = field(default_factory=list)


class Mind:
    """The shared fact hub every sense writes into and reasoning reads from."""

    FILE_NAME = "mind.json"

    def __init__(self, storage_dir: Optional[str] = None, knowledge=None, owner_name: str = ""):
        self.storage_dir = Path(storage_dir) if storage_dir else None
        self.knowledge = knowledge
        self.owner_name = (owner_name or "").lower()
        self.self_name = ""                      # its own name is never someone new
        self.last_news: Optional[Tuple[str, float]] = None
        self.turn_reason: Optional[str] = None   # the fact a "because ..." just explained
        self.entities: Dict[str, dict] = {}      # key -> {"name", "kinds", "owned"}
        self.aliases: Dict[str, str] = {}        # "my:dog" -> "deeni"
        self.facts: Dict[str, Fact] = {}
        self.turn = 0
        self.last_entity: Optional[str] = None
        self.asked: List[str] = []               # missing-slot questions already asked
        self.said: Dict[str, int] = {}           # fact key -> turn it was last spoken
        # Cross-situational word evidence
        self.kind_evidence: Dict[str, Dict[str, float]] = defaultdict(dict)
        self.cooccur: Dict[str, Dict[str, int]] = defaultdict(dict)
        self.verb_agents: Dict[str, Dict[str, int]] = defaultdict(dict)
        # Owner constructions
        self.owner_questions: Dict[str, dict] = {}
        self.reactions: Dict[str, dict] = {}
        # This turn and the senses
        self.turn_facts: List[str] = []
        self.turn_contradictions: List[Tuple[str, str]] = []
        self.turn_entities: List[str] = []
        self.turn_named: List[Tuple[str, str]] = []   # (entity key, old alias) named this turn
        self.turn_updates: List[str] = []   # facts the owner said are no longer so
        self.turn_new_names: List[str] = []           # names met for the first time this turn
        self.turn_text = ""
        self.senses: List[dict] = []             # {"modality", "what", "turn"}
        self.valence = 0.0
        self.mind_turn = -99                     # last turn the owner's mind was spoken of
        self.mind_waiting = False                # told "one thing", not yet what it is
        self.mind_asked = -99                    # turn it asked what the one thing was
        # a statement whose object was a stand-in ("I got one thing on my mind", "my
        # sister told me something"): what it was about, waiting for the thing
        self.pending: Optional[Dict[str, object]] = None
        self.last_filled: Optional[str] = None   # the fact the last wait was filled with
        self.filled_now: Optional[str] = None    # filled this turn
        self._load()

    # ------------------------------------------------------------------
    # Entities
    # ------------------------------------------------------------------
    def _entity(self, key: str, name: str = "", kind: str = "", owned: bool = False) -> str:
        ent = self.entities.setdefault(key, {"name": name or key, "kinds": [], "owned": owned})
        if name and ent["name"] in (key, "") or (name and name[:1].isupper()):
            ent["name"] = name
        if name[:1].isupper():
            ent.pop("generic", None)     # said as a name: no longer a plain word
        if kind and kind not in ent["kinds"]:
            ent["kinds"].append(kind)
        ent["owned"] = ent.get("owned") or owned
        return key

    def resolve(self, phrase: str) -> Optional[str]:
        """'my dog' -> 'deeni', 'Deeni' -> 'deeni', 'me' -> 'user'."""
        words = [w.lower() for w in tokens(phrase)]
        words = [w for w in words if w not in ("the", "about", "a", "an")]
        if not words:
            return None
        if words in (["me"], ["i"], ["myself"]):
            return "user"
        if words[0] == "my" and len(words) >= 2:
            noun = words[-1].rstrip("s") if words[-1] not in self.entities else words[-1]
            for key in (f"my:{words[-1]}", f"my:{noun}"):
                if key in self.aliases:
                    return self.aliases[key]
                if key in self.entities:
                    return key
            return None
        joined = " ".join(words)
        if joined in self.entities:
            return joined
        if words[-1] in self.entities:
            return words[-1]
        if f"my:{words[-1]}" in self.aliases:
            return self.aliases[f"my:{words[-1]}"]
        return None

    def display(self, key: str) -> str:
        if key == "user":
            return "you"
        ent = self.entities.get(key)
        if not ent:
            return key
        if key.startswith("my:"):
            return "your " + key[3:]
        if ent.get("generic"):
            return ent["name"]       # "music" stays a plain word, only names get a capital
        return ent["name"][:1].upper() + ent["name"][1:]

    def display_for_word(self, word: str) -> Optional[str]:
        key = self.resolve(word) or (f"my:{word}" if f"my:{word}" in self.entities else None)
        return self.display(key) if key else None

    def kinds_of(self, key: str) -> List[str]:
        """An entity's kinds and what its word knowledge says they are kinds of."""
        ent = self.entities.get(key) or {}
        out = list(ent.get("kinds", []))
        if key.startswith("my:"):
            out.insert(0, key[3:])
        return self._chain(out)

    def _chain(self, kinds: List[str], depth: int = 5) -> List[str]:
        out, frontier = list(dict.fromkeys(kinds)), list(kinds)
        pack = getattr(self.knowledge, "pack", None)

        def is_noun(word):
            if len(word) < 3 or word in NAME_STOP:
                return False
            e = pack.entry(word) if pack is not None else None
            return bool(e and e[0] == "n")

        for hop in range(depth):
            nxt = []
            for k in frontier:
                entry = pack.entry(k) if pack is not None else None
                taught = ((getattr(self.knowledge, "learned", None) or {}).get(k) or {}).get("kind", [])
                for parent in taught:                 # what the owner taught it counts too
                    if parent not in out:
                        out.append(parent)
                        nxt.append(parent)
                parents = [p for p in (entry[4] if entry and len(entry) > 4 and entry[4] else [])
                           if is_noun(p)]
                if not parents and hop == 0 and entry and entry[0] == "n":
                    # "cat: feline mammal usually having..." - the definition names
                    # what it is even when the word list doesn't.
                    parents = [w for w in re.findall(r"[a-z]+", entry[1].lower())[:4]
                               if w != k and is_noun(w)][:1]
                for parent in parents:
                    if parent not in out:
                        out.append(parent)
                        nxt.append(parent)
            frontier = nxt
        return out

    def _is_named_kind(self, key: str) -> bool:
        if (self.entities.get(key) or {}).get("generic"):
            return False
        kinds = self.kinds_of(key)
        return any(k in NAMED_KINDS for k in kinds[:2]) or any(k in LIVING_KINDS for k in kinds)

    def _known_word(self, word: str) -> bool:
        k = self.knowledge
        return bool(k is not None and k.knows(word))

    def _is_name(self, token: str, position: int) -> bool:
        low = token.lower()
        if low in NAME_STOP or low in BE or low in HAVE or low in LIKE_VERBS:
            return False
        if low in self.entities and not low.startswith("my:"):
            return True
        if token[:1].isupper() and position > 0:
            return True
        # An everyday word is not a name; one it has never met may be.
        return len(low) >= 3 and not self._known_word(low) and low.isalpha()

    # ------------------------------------------------------------------
    # Writing: speech
    # ------------------------------------------------------------------
    def observe_utterance(self, text: str, is_question: bool = False,
                          agora_last: str = "") -> List[str]:
        """Read what the owner said into facts. Returns the keys it stored."""
        self.turn += 1
        self.turn_facts, self.turn_contradictions, self.turn_entities = [], [], []
        self.turn_named = []
        self.turn_updates = []
        self.turn_new_names: List[str] = []
        self.turn_text = text or ""
        self.mind_waiting = False
        self.filled_now = None
        low_words = [w.lower() for w in tokens(text)]
        self.valence *= 0.6          # a mood fades unless the owner keeps showing it
        self._observe_mood_words(low_words)
        self._learn_constructions(text, is_question, low_words)
        self.turn_reason = None
        if is_question:
            self._mention_entities(text)
            self._save()
            return []
        if self._fill(text) or self._read_mind(text):
            news = [k for k in self.turn_facts if not k.startswith("surroundings|")]
            if news:
                self.last_news = (news[-1], self.valence)
            self._save()
            return list(self.turn_facts)
        # Sir's log (Dec 14): "my favorite color is green", then "because it's the color
        # of life", was acknowledged and then lost. A reason is kept with the fact it
        # explains, said in the same sentence or as the very next thing.
        reason = None
        m = REASON.search(text or "")
        if m:
            reason = _reflect(_TOKEN.findall(m.group(2)))
            text = (text or "")[:m.start()].strip()
            if not text:
                last = self.facts.get(self.last_news[0]) if self.last_news else None
                if last is not None and last.turn == self.turn - 1 and reason:
                    last.why = f"because {reason}"
                    self.turn_reason = last.key()
                self._save()
                return []
        # 'I love blue and my sister likes green' is two facts about two people: 'and'
        # starts a new clause when a new subject follows it
        for clause in re.split(r"[.!?;]+|\s+(?:and then|but|because|so)\s+|"
                               r",?\s+and\s+(?=(?i:my|his|her|their|our|i|he|she|they|we)\s)|"
                               r",\s+(?=(?i:i|my|he|she|they|we)\s)|"
                               r",?\s+and\s+(?=[A-Z][a-z]+\s+(?:%s|is|has|was)\b)"
                               % "|".join(LIKE_VERBS), text or ""):
            if clause.strip():
                self._read_clause(clause.strip())
        self._mention_entities(text)
        news = [k for k in self.turn_facts if not k.startswith("surroundings|")]
        if news and reason:
            self.facts[news[-1]].why = f"because {reason}"
        if news:
            # What "what do you think about that?" will be about, and how it felt.
            self.last_news = (news[-1], self.valence)
        self._save()
        return list(self.turn_facts)

    def _read_mind(self, text: str) -> bool:
        """'X on my mind' and 'I'm thinking about X': one relation, kept like any other.
        A stand-in for X ('one thing') is handled by _store, as for every relation."""
        line = self._question_line(text)
        line = re.sub(r"^(?:just|only|really)\s+", "", line)
        m = ON_MIND.match(line) or THINKING_OF.match(line)
        if not m:
            return False
        value = re.sub(r"^(?:got|have|had|just|only)\s+", "", m.group(1).strip())
        value = " ".join(_strip_tails(value.split())[:6])
        if not value:
            return False
        self.mind_turn = self.turn
        if value not in MIND_PLACEHOLDERS:
            for old in self.facts.values():
                if old.subject == "user" and old.relation == "on_mind" and old.value != value:
                    old.superseded = True
        self._store(Fact("user", "on_mind", value, f"had {value} on your mind",
                         "said", _now_day(), self.turn))
        return True

    @staticmethod
    def _stand_in(value: str) -> Optional[Tuple[str, str]]:
        """The stand-in a value starts with ('one thing', 'something') and what follows
        it ('to tell you'), or None when the value names a thing."""
        low = (value or "").lower().strip()
        for ph in sorted(MIND_PLACEHOLDERS, key=len, reverse=True):
            if low == ph or low.startswith(ph + " "):
                return ph, low[len(ph):].strip()
        return None

    def _fill(self, text: str) -> bool:
        """The thing a stand-in waited for: "it was ice cream", or a short answer right
        after Agora asked what it was. Kept as the fact the first statement meant."""
        p = self.pending
        if not p or self.turn - int(p["turn"]) > MIND_TURNS:
            return False
        line = self._question_line(text)
        m = MIND_TOLD.match(line)
        if m:
            value = m.group(1).strip()
        elif self.mind_asked == self.turn - 1 and 0 < len(line.split()) <= 4:
            value = line
        else:
            return False
        value = " ".join(_strip_tails(value.split())[:6])
        if not value or self._stand_in(value):
            return False
        ph = str(p["stand_in"])
        surface = str(p["surface"])
        surface = re.sub(r"\b" + re.escape(ph) + r"\b", value, surface, count=1) \
            if re.search(r"\b" + re.escape(ph) + r"\b", surface) else f"{surface} {value}".strip()
        rel = str(p["relation"])
        if rel in FUNCTIONAL or rel == "on_mind":
            for old in self.facts.values():
                if old.subject == p["subject"] and old.relation == rel and old.value != value:
                    old.superseded = True
        self.pending = None
        self.mind_turn = self.turn
        fact = Fact(str(p["subject"]), rel, value, surface, "said", _now_day(), self.turn)
        self._store(fact)
        self.last_filled = self.filled_now = fact.key()
        return True

    def _mention_entities(self, text: str):
        toks = tokens(text)
        lows = [t.lower() for t in toks]
        for i, low in enumerate(lows):
            key = None
            if low == "my" and i + 1 < len(lows):
                key = self.resolve("my " + lows[i + 1])
            elif low in self.entities and not low.startswith("my:"):
                key = low
            if key and key != "user" and key not in self.turn_entities:
                self.turn_entities.append(key)
                self.last_entity = key

    def _read_clause(self, clause: str):
        toks = tokens(clause)
        while len(toks) > 1 and toks[0].lower() in FILLERS \
                and not (toks[0].lower() == "no" and toks[1].lower() in ("one", "body", "longer")):
            toks = toks[1:]
        if len(toks) < 2:
            return
        lows = [t.lower() for t in toks]
        self._learn_word_evidence(toks, lows)

        # "my favorite color is green" / "my sister's favourite food is pizza"
        m = FAVORITE.match(" ".join(lows))
        if m:
            owner = m.group(1)
            key = "user" if owner == "my" else self._subject_key(owner[:-2].split())
            thing = m.group(2)
            value = " ".join(_strip_tails(m.group(3).split())[:5])
            if key and value:
                self._store(Fact(key, f"favorite {thing}", value, f"favorite {thing} is {value}",
                                 "said", _now_day(), self.turn))
            return

        # "my sister's name is Kayla" / "Deeni's name is ..."
        m = re.match(r"^(my \w+|\w+)'s name (?:is|was) (\w+)", " ".join(t for t in _TOKEN.findall(clause)), re.I)
        if m:
            owner_phrase, name = m.group(1), m.group(2)
            key = self._subject_key(owner_phrase.split())
            if key:
                self._name_entity(key, name)
            return

        # "... my dog Deeni ..." anywhere in the clause names the dog.
        for i in range(1, len(lows) - 2):
            if lows[i] == "my" and lows[i + 1] not in BE and self._is_name(toks[i + 2], i + 2) \
                    and lows[i + 2] not in BE and self._known_word(lows[i + 1]):
                owned = self.aliases.get(f"my:{lows[i + 1]}") or f"my:{lows[i + 1]}"
                if owned.startswith("my:"):
                    self._entity(owned, lows[i + 1], owned=True)
                    self._name_entity(owned, toks[i + 2])

        # "I saw Bruno at the store": a name it has never met is someone new.
        for i, tok in enumerate(toks):
            low = lows[i]
            if low in self.entities or (i > 0 and lows[i - 1] == "my"):
                continue
            named = tok[:1].isupper() and (i > 0 or not self._known_word(low))
            if named and self._is_name(tok, max(i, 1)) and low.isalpha() \
                    and low not in (self.owner_name, self.self_name):
                if i > 0 and lows[i - 1] in PLACE_WORDS:
                    self._entity(low, tok, kind="place")   # "lives in Dayton": a place
                    continue
                if i > 1 and lows[i - 1] in ("called", "named"):
                    # "an app called Aurora": the sentence already says what it is.
                    self._entity(low, tok, kind=lows[i - 2] if lows[i - 2] not in NAME_STOP else "")
                    continue
                self._entity(low, tok)
                self.turn_new_names.append(low)

        subj, rest = self._split_subject(toks, lows)
        if subj is None or not rest:
            return
        self._read_predicate(subj, rest)

    def _subject_key(self, words: List[str]) -> Optional[str]:
        lows = [w.lower() for w in words]
        if lows[0] == "my" and len(lows) >= 2:
            noun = lows[-1]
            key = self.aliases.get(f"my:{noun}") or f"my:{noun}"
            if key not in self.entities:
                self._entity(key, noun, owned=True)
            return key
        if lows == ["i"]:
            return "user"
        return self.resolve(" ".join(words))

    def _split_subject(self, toks: List[str], lows: List[str]) -> Tuple[Optional[str], List[str]]:
        first = lows[0]
        if first == "i":
            return "user", toks[1:]
        if first == "my" and len(lows) >= 2:
            i = 1
            if lows[i] in ADJ_BEFORE_NOUN and len(lows) > i + 1:
                i += 1
            noun = lows[i]
            key = self.aliases.get(f"my:{noun}") or f"my:{noun}"
            if key == f"my:{noun}":
                self._entity(key, noun, owned=True)
            j = i + 1
            # "my dog Deeni ..." names the dog in passing
            if j < len(toks) and self._is_name(toks[j], j) and lows[j] not in BE:
                key = self._name_entity(key, toks[j])
                j += 1
            self.last_entity = key
            return key, toks[j:]
        if first in SUBJECT_PRONOUNS and self.last_entity:
            return self.last_entity, toks[1:]
        if first in ("the",) and len(lows) >= 2:
            key = self.resolve(lows[1]) or self._generic(lows[1])
            if key:
                return key, toks[2:]
            return None, []
        if self._starts_with_name(toks[0]) and len(toks) >= 2:
            name = toks[0]
            key = name.lower()
            if key == self.owner_name:
                return "user", toks[1:]
            self._entity(key, name)
            self.last_entity = key
            return key, toks[1:]
        generic = self._generic(first)
        if generic and len(lows) >= 2 and (lows[1] in BE or lows[1] in FEEL_VERBS
                                           or lows[1] in LIKE_VERBS or lows[1] in HAVE):
            return generic, toks[1:]
        return None, []

    def _starts_with_name(self, token: str) -> bool:
        """A sentence's first word: its capital says nothing, so it must be new
        to it or already a name it holds."""
        low = token.lower()
        if low in self.entities and not low.startswith("my:") and not self.entities[low].get("generic"):
            return True
        return self._is_name(token, 0) and not self._known_word(low)

    def _generic(self, word: str) -> Optional[str]:
        """An everyday thing spoken of on its own: "music helps me relax"."""
        pack = getattr(self.knowledge, "pack", None)
        entry = pack.entry(word) if pack is not None else None
        if word in NAME_STOP or word in FILLERS or not entry or entry[0] != "n":
            return None
        if word not in self.entities:
            self.entities[word] = {"name": word, "kinds": [], "owned": False, "generic": True}
        return word

    def _name_entity(self, key: str, name: str) -> str:
        """Give an owned entity its name: my:dog + Deeni -> entity deeni, alias my:dog."""
        name_key = name.lower()
        old = self.entities.get(key) or {}
        kinds = list(old.get("kinds", []))
        if key.startswith("my:"):
            kinds.insert(0, key[3:])
            alias = key
        else:
            alias = None
        self._entity(name_key, name, owned=True)
        for k in kinds:
            if k not in self.entities[name_key]["kinds"]:
                self.entities[name_key]["kinds"].append(k)
            self._kind_evidence(name_key, k, 3.0)
        if alias:
            previous = self.aliases.get(alias)
            if previous and previous != name_key and previous in self.entities:
                self.turn_contradictions.append((f"{alias}|name|{previous}", f"{alias}|name|{name_key}"))
            self.aliases[alias] = name_key
            if not previous or previous != name_key:
                self.turn_named.append((name_key, alias))
            # What was said of "my dog" is now said of Deeni.
            for f in list(self.facts.values()):
                if f.subject == key:
                    self._store(Fact(name_key, f.relation, f.value, f.surface, f.modality,
                                     f.day, f.turn, f.count), quiet=True)
                    del self.facts[f.key()]
            if key in self.entities and key != name_key:
                self.entities.pop(key, None)
            self._store(Fact(name_key, "is_a", key[3:], f"is your {key[3:]}", "said",
                             _now_day(), self.turn))
        self.last_entity = name_key
        return name_key

    def _read_predicate(self, subj: str, rest: List[str]):
        lows = [w.lower() for w in rest]
        verb = lows[0]
        # "I don't work at the bakery anymore": what was true is no longer
        if verb in NOT_WORDS or lows[:2] == ["no", "longer"] or lows[:2] == ["do", "not"]:
            skip = 2 if lows[:2] in (["no", "longer"], ["do", "not"]) else 1
            if len(lows) > skip:
                self._unsay(subj, lows[skip], lows[skip + 1:])
            return
        tail = _strip_tails(rest[1:])
        tail_low = [w.lower() for w in tail]
        surface_all = _reflect(_strip_tails(rest))
        day = _now_day()

        if verb in BE and tail_low:
            if tail_low[0] in ("named", "called") and len(tail) >= 2:
                self._name_or_fact(subj, tail[1])
                return
            if tail_low[0] in ("a", "an") and len(tail_low) >= 2:
                kind = tail_low[-1]
                self._add_kind(subj, kind)
                self._store(Fact(subj, "is_a", " ".join(tail_low[1:]), surface_all, "said", day, self.turn))
                return
            if tail_low[0] == "my" and len(tail_low) >= 2 and subj != "user":
                noun = tail_low[-1]
                alias = f"my:{noun}"
                if subj.startswith("my:"):
                    return
                self._add_kind(subj, noun)
                prev = self.aliases.get(alias)
                if prev and prev != subj and prev in self.entities and not prev.startswith("my:"):
                    self.turn_contradictions.append((f"{alias}|name|{prev}", f"{alias}|name|{subj}"))
                if alias in self.entities and alias != subj:
                    self._name_entity(alias, self.entities[subj]["name"])
                else:
                    self.aliases[alias] = subj
                    self.entities[subj]["owned"] = True
                    self._store(Fact(subj, "is_a", noun, f"is your {noun}", "said", day, self.turn))
                return
            if tail_low[0] in DOING_WORDS:
                value = " ".join(tail_low[1:] if tail_low[1:2] != ["on"] else tail_low[2:]) or tail_low[0]
                self._store(Fact(subj, "doing", value, surface_all, "said", day, self.turn))
                return
            if tail_low[0] in ("at", "in", "home", "out", "outside", "inside"):
                self._store(Fact(subj, "at", " ".join(tail_low), surface_all, "said", day, self.turn))
                return
            if len(tail_low) <= 6:
                self._store(Fact(subj, "is", " ".join(tail_low), surface_all, "said", day, self.turn))
            return

        if verb == "had" and tail_low and tail_low[0] in ("a", "an", "the", "some", "fun", "lunch",
                                                           "dinner", "breakfast"):
            self._store(Fact(subj, "did", " ".join(["had"] + tail_low), surface_all, "said", day, self.turn))
            return
        if verb in HAVE and tail_low:
            self._store(Fact(subj, "has", " ".join(tail_low), surface_all, "said", day, self.turn))
            return
        if verb in LIKE_VERBS and tail_low:
            self._store(Fact(subj, LIKE_VERBS[verb], " ".join(tail_low), surface_all, "said", day, self.turn))
            return
        if verb in LIVE_VERBS and tail_low:
            self._store(Fact(subj, "lives", " ".join(tail_low), surface_all, "said", day, self.turn))
            return
        if verb in WORK_VERBS and tail_low and tail_low[0] in ("at", "as", "in", "for"):
            self._store(Fact(subj, "works", " ".join(tail_low), surface_all, "said", day, self.turn))
            return
        if verb in FEEL_VERBS and len(tail_low) >= 2 and tail_low[0] in ("me", "you", "us"):
            feel = [w for w in tail_low[1:] if w != "feel"]
            if feel:
                self._store(Fact(subj, "makes_feel", " ".join(feel), surface_all, "said", day, self.turn))
                return
        if verb in ("want", "wants", "need", "needs", "plan", "plans") and tail_low:
            self._store(Fact(subj, "wants", " ".join(tail_low), surface_all, "said", day, self.turn))
            return
        if verb.isalpha() and len(verb) >= 3:
            past = verb.endswith("ed") or verb in IRREGULAR_PAST
            relation = "did" if past else "does"
            value = " ".join([verb] + tail_low)
            self._store(Fact(subj, relation, value, surface_all, "said", day, self.turn))
            # Which kinds of things do this (for words it meets later)
            for kind in self.entities.get(subj, {}).get("kinds", [])[:1]:
                row = self.verb_agents[verb]
                row[kind] = row.get(kind, 0) + 1

    def _unsay(self, subj: str, verb: str, tail: List[str]):
        """A fact told as no longer so stops counting; nothing new is stored from it."""
        rel = (LIKE_VERBS.get(verb) or ("lives" if verb in LIVE_VERBS else None)
               or ("works" if verb in WORK_VERBS else None))
        words = {w for w in tail if w not in STALE_WORDS}
        for f in self.facts.values():
            if f.subject == subj and not f.superseded and (rel is None or f.relation == rel) \
                    and words & set(f.value.split()):
                f.superseded = True
                self.turn_updates.append(f.key())

    def _name_or_fact(self, subj: str, name: str):
        if subj.startswith("my:"):
            self._name_entity(subj, name)
        else:
            self._store(Fact(subj, "name", name.lower(), f"is called {name}", "said", _now_day(), self.turn))

    def _add_kind(self, key: str, kind: str):
        if key in self.entities and kind not in self.entities[key]["kinds"]:
            self.entities[key]["kinds"].append(kind)
        self._kind_evidence(key, kind, 3.0)

    def _fact_values(self, subject: str, relation: str) -> List[str]:
        return [f.value for f in self.facts.values()
                if f.subject == subject and f.relation == relation and not f.superseded]

    def _store(self, fact: Fact, quiet: bool = False):
        stand = self._stand_in(fact.value) if fact.subject != "surroundings" else None
        if stand is not None:
            # "I got one thing on my mind", "my sister told me something": the thing is
            # still to come. Nothing is kept yet; Agora asks, and the answer fills it in.
            if stand[0] not in NO_THING and not quiet:
                self.pending = {"subject": fact.subject, "relation": fact.relation,
                                "stand_in": stand[0], "surface": fact.surface or "",
                                "turn": self.turn}
                self.mind_waiting = True
                self.mind_asked = self.turn
            return
        if fact.relation in FUNCTIONAL or fact.relation.startswith("favorite "):
            for old in list(self.facts.values()):
                if (old.subject == fact.subject and old.relation == fact.relation
                        and old.value != fact.value and not old.superseded):
                    old.superseded = True
                    if not quiet:
                        self.turn_contradictions.append((old.key(), fact.key()))
        key = fact.key()
        if key in self.facts:
            old = self.facts[key]
            old.count += 1
            old.turn = fact.turn
            old.day = fact.day or old.day
            old.superseded = False
            if fact.surface:
                old.surface = fact.surface
        else:
            self.facts[key] = fact
        if not quiet and key not in self.turn_facts:
            self.turn_facts.append(key)
        if fact.subject != "user":
            self.last_entity = fact.subject

    # ------------------------------------------------------------------
    # Writing: the other senses
    # ------------------------------------------------------------------
    def observe_senses(self, seen: Optional[List[str]] = None, heard: Optional[List[str]] = None):
        for label in seen or []:
            if label:
                self._sense("seen", str(label).replace("_", " ").lower())
        for sound in heard or []:
            if sound:
                self._sense("heard", str(sound).replace("_", " ").lower())

    def _sense(self, modality: str, what: str):
        fresh = [s for s in self.senses if self.turn - s["turn"] <= RECENT_SENSE_TURNS]
        if not any(s["modality"] == modality and s["what"] == what for s in fresh):
            # It came back into view: it may ask "Is that Deeni?" again.
            self.asked = [a for a in self.asked if not (a.startswith("recognize:")
                                                         and a.endswith(":" + what))]
        self.senses = [s for s in fresh if not (s["modality"] == modality and s["what"] == what)]
        self.senses.append({"modality": modality, "what": what, "turn": self.turn})
        self._store(Fact("surroundings", modality, what, f"{modality} {what}", modality,
                         _now_day(), self.turn), quiet=True)

    def observe_named_sight(self, name: str, label: str):
        """The owner named a thing it saw: the name points at that sight."""
        if not name:
            return
        key = name.lower()
        self._entity(key, name)
        self._store(Fact(key, "looks_like", str(label).replace("_", " ").lower(),
                         f"looks like {label}", "seen", _now_day(), self.turn), quiet=True)
        self._save()

    def observe_person(self, name: str, relation: str = ""):
        """Someone the owner introduced."""
        if not name:
            return
        if relation:
            alias = f"my:{relation.lower()}"
            if alias in self.entities and alias not in self.aliases:
                self._name_entity(alias, name)
            else:
                key = name.lower()
                self._entity(key, name, kind=relation.lower(), owned=True)
                self.aliases.setdefault(alias, key)
                self._store(Fact(key, "is_a", relation.lower(), f"is your {relation.lower()}",
                                 "heard", _now_day(), self.turn), quiet=True)
        else:
            self._entity(name.lower(), name, kind="person")
        self._save()

    def observe_mood(self, valence: float):
        try:
            self.valence = 0.7 * self.valence + 0.3 * float(valence)
        except (TypeError, ValueError):
            pass

    def _observe_mood_words(self, low_words: List[str]):
        if any(w in LOW_WORDS for w in low_words) or "long day" in " ".join(low_words):
            self.valence = min(self.valence, -0.4)
        elif any(w in HIGH_WORDS for w in low_words):
            self.valence = max(self.valence, 0.3)

    # ------------------------------------------------------------------
    # Word meaning across situations
    # ------------------------------------------------------------------
    def _kind_evidence(self, word: str, kind: str, weight: float):
        row = self.kind_evidence[word]
        row[kind] = row.get(kind, 0.0) + weight

    def _learn_word_evidence(self, toks: List[str], lows: List[str]):
        content = [w for w in lows if len(w) >= 3 and w not in NAME_STOP and w not in FILLERS]
        unknown = [w for w in content if not self._known_word(w)]
        known = [w for w in content if self._known_word(w)]
        for u in unknown:
            for k in known:
                row = self.cooccur[u]
                row[k] = row.get(k, 0) + 1
                pack = getattr(self.knowledge, "pack", None)
                entry = pack.entry(k) if pack is not None else None
                if entry and entry[0] == "n" and k not in BE:
                    self._kind_evidence(u, k, 0.5)
        # "Max barked": a verb this owner says of dogs points Max at dog
        for i, w in enumerate(lows[:-1]):
            if w in unknown and lows[i + 1] in self.verb_agents:
                agents = self.verb_agents[lows[i + 1]]
                sure = 2.0 if len(agents) == 1 else 1.0   # only dogs have barked so far
                for kind, n in agents.items():
                    self._kind_evidence(w, kind, sure * min(n, 2))

    def guess_kind(self, word: str) -> Optional[Tuple[str, float]]:
        """The kind that keeps turning up with a word, if the evidence settles it."""
        key = (word or "").lower()
        ent = self.entities.get(key)
        if ent and ent.get("kinds"):
            return ent["kinds"][0], 1.0
        row = sorted(self.kind_evidence.get(key, {}).items(), key=lambda kv: -kv[1])
        if not row or row[0][1] < KIND_EVIDENCE_MIN:
            return None
        if len(row) > 1 and row[0][1] < 2 * row[1][1]:
            return None
        return row[0][0], min(1.0, row[0][1] / 6.0)

    def answer_who(self, word: str, text: str) -> Optional[str]:
        """The owner's answer to "Who's Deeni?": "my dog", "she's my sister", "a cat"."""
        line = " ".join(w.lower() for w in tokens(text))
        m = re.match(r"^(?:(?:she|he|it|they|that|this) (?:is|are) |(?:\w+) is )?(my|a|an|our) (?:\w+ )?(\w+)$",
                     line)
        if not m:
            return None
        kind = m.group(2)
        key = word.lower()
        self._entity(key, word[:1].upper() + word[1:] if word.islower() else word, kind=kind,
                     owned=m.group(1) in ("my", "our"))
        self._kind_evidence(key, kind, 3.0)
        if m.group(1) in ("my", "our"):
            alias = f"my:{kind}"
            if alias in self.entities and alias != key:
                self._name_entity(alias, self.entities[key]["name"])
            else:
                self.aliases[alias] = key
                self._store(Fact(key, "is_a", kind, f"is your {kind}", "said", _now_day(), self.turn))
        else:
            self._store(Fact(key, "is_a", kind, f"is a {kind}", "said", _now_day(), self.turn))
        self.last_entity = key
        self._save()
        return kind

    def focus_on(self, word: str):
        """What it just asked about: a following "she's my dog" is about this."""
        key = (word or "").lower()
        if key:
            if key not in self.entities:
                self._entity(key, word)
                if not word[:1].isupper():
                    self.entities[key]["generic"] = True   # a plain word until it is named
            self.last_entity = key

    def knows_word(self, word: str) -> bool:
        key = (word or "").lower()
        return key in self.entities or self.guess_kind(key) is not None

    def confirm_kind(self, word: str, kind: str):
        key = word.lower()
        new = key not in self.entities
        self._entity(key, word, kind=kind)
        if new and not word[:1].isupper():
            self.entities[key]["generic"] = True
        self._kind_evidence(key, kind, 3.0)
        self._save()

    def _is_food(self, value: str) -> bool:
        words = value.split()
        for w in words:
            if any(k in FOOD_KINDS for k in self._chain([w])[1:]):
                return True
            if any(c in FOOD_HINTS for c in self.cooccur.get(w, {})):
                return True
        return False

    # ------------------------------------------------------------------
    # Owner constructions (part 3)
    # ------------------------------------------------------------------
    def _learn_constructions(self, text: str, is_question: bool, low_words: List[str]):
        line = (text or "").strip()
        if not line:
            return
        norm = " ".join(low_words)
        if is_question and any(w in ("you", "your", "u") for w in low_words) and len(low_words) <= 8:
            if not re.search(r"\b(remember|know about|my|i)\b", norm):
                rec = self.owner_questions.setdefault(norm, {"text": line.rstrip("?. ") + "?", "count": 0})
                rec["count"] += 1
            return
        if not is_question and 1 <= len(low_words) <= 4:
            pos = any(w in POSITIVE_REACTIONS for w in low_words)
            neg = any(w in NEGATIVE_REACTIONS for w in low_words) or "oh no" in norm
            if pos or neg:
                rec = self.reactions.setdefault(norm, {"text": line.rstrip(".! "), "count": 0,
                                                       "valence": 1 if pos and not neg else -1})
                rec["count"] += 1

    def promoted_questions(self) -> List[str]:
        return [r["text"][:1].upper() + r["text"][1:]
                for r in self.owner_questions.values() if r["count"] >= PROMOTE_COUNT]

    def promoted_reactions(self, valence: int) -> List[str]:
        return [r["text"][:1].upper() + r["text"][1:]
                for r in self.reactions.values()
                if r["count"] >= PROMOTE_COUNT and r["valence"] == valence]

    # ------------------------------------------------------------------
    # Reading: saying facts back
    # ------------------------------------------------------------------
    def realize(self, fact_key: str) -> str:
        f = self.facts.get(fact_key)
        if not f:
            return ""
        subject = self.display(f.subject)
        surface = f.surface or f"{f.relation} {f.value}"
        if f.relation.startswith("favorite "):
            owner = "your" if f.subject == "user" else subject + "'s"
            text = f"{owner} {surface}"
        else:
            if f.subject != "user":
                surface = re.sub(r"^are\b", "is", surface)
            text = f"{subject} {surface}".strip()
            text = re.sub(r"^you are\b", "you're", text)
        if f.why:
            text += f", {f.why}"
        return text

    def note_spoken(self, fact_keys: List[str]):
        for k in fact_keys or []:
            fact = self.facts.get(k)
            if fact is not None and fact.turn >= self.turn:
                continue             # echoing what was just said doesn't use the fact up
            self.said[k] = self.turn

    def _fresh(self, key: str, cooldown: int = RECALL_COOLDOWN) -> bool:
        last = self.said.get(key)
        return last is None or self.turn - last > cooldown

    def facts_about(self, key: str) -> List[Fact]:
        out = [f for f in self.facts.values() if f.subject == key and not f.superseded
               and f.modality in ("said", "heard")]
        order = {"is_a": 0, "name": 0, "lives": 1, "works": 1, "doing": 1, "loves": 2,
                 "likes": 2, "has": 2, "is": 3, "makes_feel": 3, "wants": 3, "does": 4, "did": 5}
        return sorted(out, key=lambda f: (order.get(f.relation, 6), -f.count, -f.turn))

    # ------------------------------------------------------------------
    # Reading: questions about what it was told
    # ------------------------------------------------------------------
    @staticmethod
    def _question_line(text: str) -> str:
        line = " ".join(w.lower() for w in tokens(text))
        while True:
            m = re.match(r"^(\w+)\s+(.+)$", line)
            if not m or m.group(1) not in FILLERS:
                return line
            line = m.group(2)

    def asks_owner_favorite(self, text: str) -> bool:
        """'what's my favorite color', 'what is my sister's favourite food': a question
        about a favourite the owner told it, answered from what it kept (Sir's log, Dec 14),
        not from the concept map's own favourites."""
        return bool(OWNER_FAVORITE_Q.match(self._question_line(text)))

    def _recall(self, about: str) -> Optional[Answer]:
        """What the owner said that a 'do you remember' asks for. 'That' or 'it' is what
        was filled in last, or the last news; otherwise everything the owner said is
        scored by how many of the question's words it shares (in its value, its relation
        and its wording), the newest first on a tie. Nothing close: not this question."""
        words = [w for w in re.findall(r"[a-z']+", about.lower())]
        content = [w for w in words if w not in RECALL_STOP]
        if self.pending and set(words) & RECALL_REFERS and not content:
            p = self.pending
            # what the owner said before in the same way is the likeliest answer: offered
            # as a guess, never kept as the answer until they say so
            before = sorted((f for f in self.facts.values() if f.subject == p["subject"]
                             and f.relation == p["relation"] and not f.superseded),
                            key=lambda f: f.turn)
            if before:
                self.mind_asked = self.turn
                return Answer("maybe", {"value": before[-1].value}, [before[-1].key()])
            return Answer("none_yet", {"what": f"what the {p['stand_in']} was"
                                       if "thing" in str(p["stand_in"]) else "what it was"})
        if not content:
            for key in (self.last_filled, self.last_news[0] if self.last_news else None):
                f = self.facts.get(key) if key else None
                if f is not None and not f.superseded:
                    self.mind_turn = self.turn
                    return Answer("about", {"who": "you" if f.subject == "user" else
                                            self.display(f.subject)}, [key])
            if set(words) & RECALL_REFERS:
                return Answer("none_yet", {"what": "what that was"})
            return None
        best, score = None, 0.0
        for f in self.facts.values():
            if f.superseded or f.subject == "surroundings":
                continue
            bag = set(re.findall(r"[a-z']+", f"{f.relation.replace('_', ' ')} {f.value} "
                                             f"{f.surface} {self.display(f.subject)}".lower()))
            hit = sum(1 for w in content if w in bag or (len(w) > 3 and w.rstrip("s") in bag))
            sc = hit / len(content) + f.turn * 1e-6
            if hit and sc > score:
                best, score = f, sc
        if best is None:
            return None
        self.mind_turn = self.turn
        return Answer("about", {"who": "you" if best.subject == "user" else
                                self.display(best.subject)}, [best.key()])

    def answer(self, text: str) -> Optional[Answer]:
        """A question to the mind. 'Do you remember' questions are one kind (RECALL):
        one that points back ('what that one thing was') is answered first; one that
        names what to recall goes to the questions that know that subject (a person, a
        favourite), and to recall over everything said when none of them does."""
        line = self._question_line(text)
        m = RECALL.search(line)
        about = (next((g for g in m.groups() if g is not None), "") or "") \
            if m and "your mind" not in line else None
        pointing = about is not None and not [
            w for w in re.findall(r"[a-z']+", about.lower()) if w not in RECALL_STOP]
        if pointing:
            got = self._recall(about)
            if got is not None:
                return got
        got = self._answer_named(text, line)
        if about is not None and not pointing and (got is None or got.kind in ("none_yet", "unknown")):
            got = self._recall(about) or got
        return got

    def _answer_named(self, text: str, line: str) -> Optional[Answer]:
        # "what's my favorite color" / "what is my sister's favourite food"
        m = OWNER_FAVORITE_Q.match(line)
        if m:
            owner, thing = m.group(1), m.group(2)
            key = "user" if owner == "my" else self.resolve(owner[:-2])
            who = "your" if owner == "my" else owner.replace("my ", "your ")
            found = [f for f in self.facts.values() if key and f.subject == key
                     and f.relation == f"favorite {thing}" and not f.superseded]
            if not found:
                return Answer("none_yet", {"what": f"{who} favorite {thing}"})
            return Answer("about", {"who": who}, [found[-1].key()])

        m = re.match(r"^what (?:do|did|does) i (like|love|enjoy|hate)(?: to)? ?(\w*)", line)
        if m:
            rel = LIKE_VERBS.get(m.group(1), "likes")
            rels = ("likes", "loves") if rel != "hates" else ("hates",)
            likes = [f for f in self.facts.values() if f.subject == "user"
                     and f.relation in rels and not f.superseded]
            if m.group(2) in ("eat", "cook", "have"):
                foods = [f for f in likes if self._is_food(f.value)]
                if not foods:
                    # "spaghetti" isn't in its word list: a word it has never met
                    # may be a food, so it checks rather than guess or go blank.
                    maybe = [f for f in likes if f.value.split()
                             and not self._known_word(f.value.split()[-1])]
                    if maybe:
                        return Answer("food_check", {"word": maybe[0].value.split()[-1]},
                                      [maybe[0].key()])
                likes = foods
            if not likes:
                return Answer("none_yet", {"what": "what you " + m.group(1)
                                           + (" to " + m.group(2) if m.group(2) else "")})
            likes.sort(key=lambda f: -f.count)
            return Answer("likes", {}, [f.key() for f in likes[:2]])

        # what someone likes, where someone works or lives: any person it knows of
        m = re.match(r"^(?:what|where|who) (?:do|does|did) (.+?) (like|love|enjoy|hate|work|live)"
                     r"(?: at| in| for)?$", line)
        if m and m.group(1) not in ("i", "you"):
            key = self.resolve(m.group(1))
            if key is None:
                return Answer("unknown", {"who": m.group(1).replace("my ", "your ")})
            rel = {"work": ("works",), "live": ("lives",), "hate": ("hates",)}.get(
                m.group(2), ("likes", "loves"))
            found = [f for f in self.facts.values() if f.subject == key
                     and f.relation in rel and not f.superseded]
            if not found:
                return Answer("none_yet", {"what": f"what {m.group(1).replace('my ', 'your ')} "
                                                   f"{m.group(2)}s"})
            return Answer("about", {"who": self.display(key)}, [f.key() for f in found[:2]])
        m = re.match(r"^where do i (work|live)$", line)
        if m:
            rel = "works" if m.group(1) == "work" else "lives"
            found = [f for f in self.facts.values() if f.subject == "user"
                     and f.relation == rel and not f.superseded]
            if not found:
                return Answer("none_yet", {"what": f"where you {m.group(1)}"})
            return Answer("about", {"who": "you"}, [f.key() for f in found[:1]])

        if re.match(r"^what did i do( today| this morning)?$", line) or "what did i do today" in line:
            today = _now_day()
            done = [f for f in self.facts.values() if f.relation in ("did", "at")
                    and f.day == today and f.subject in ("user",) + tuple(self.turn_entities or ())]
            done.sort(key=lambda f: f.turn)
            if not done:
                return Answer("none_yet", {"what": "what you did today"})
            return Answer("today", {}, [f.key() for f in done[-3:]])

        m = re.match(r"^is (.+?) (?:a|an) (\w+)$", line)
        if m:
            key = self.resolve(m.group(1))
            if key:
                kind = m.group(2)
                chain = self.kinds_of(key)
                verdict = "yes" if kind in chain else "unsure"
                via = chain[0] if chain else ""
                return Answer("is_a", {"who": self.display(key), "kind": kind,
                                       "verdict": verdict, "via": via})

        m = re.match(r"^what(?: is|'s) (.+?)(?:'s| is) name$|^what(?: is|'s) (.+?) name$", line)
        if m:
            phrase = (m.group(1) or m.group(2) or "").replace("my ", "my ").strip()
            key = self.resolve(phrase.replace("s name", ""))
            if key and not key.startswith("my:"):
                return Answer("name", {"who": phrase.replace("my ", "your "),
                                       "name": self.display(key)})
            return Answer("none_yet", {"what": phrase.replace("my ", "your ") + "'s name"})

        target = None
        for pattern in (r"^what do you (?:remember|know) about (.+)$",
                        r"^do you (?:remember|know) (?:anything )?about (.+)$",
                        r"^tell me about (.+)$",
                        r"^(?:who|what) (?:is|was|are) (.+)$",
                        r"^do you remember (?:who|what) (.+?) is$",
                        r"^do you know who (.+?) is$"):
            m = re.match(pattern, line)
            if m:
                target = m.group(1).strip()
                break
        if target is None:
            m = re.match(r"^do you remember (?:what|where) i (\w+)", line)
            if m:
                verb = m.group(1)
                rel = {"do": ("works", "doing"), "work": ("works",), "live": ("lives",),
                       "like": ("likes", "loves")}.get(verb, ("does", "doing"))
                found = [f for f in self.facts.values() if f.subject == "user"
                         and f.relation in rel and not f.superseded]
                if "work" in line:
                    found += [f for f in self.facts.values() if f.subject == "user"
                              and "work" in f.value and f not in found]
                if not found:
                    return Answer("none_yet", {"what": "that"})
                return Answer("about", {"who": "you"}, [f.key() for f in found[:2]])
            return None
        if target in ("you", "yourself", "u") or target.startswith("you "):
            return None
        if target.split()[0] in ("a", "an", "the") and self.resolve(target) is None:
            return None              # "what is a dachshund" asks what a word means
        key = self.resolve(target)
        if key is None:
            pretty = target.replace("my ", "your ")
            last = target.split()[-1]
            said_as_name = any(t.lower() == last and t[:1].isupper() for t in tokens(text)[1:])
            if target.split()[0] == "my" or said_as_name:
                return Answer("unknown", {"who": pretty})
            return None
        facts = self.facts_about(key)
        if not facts:
            return Answer("name_only", {"who": self.display(key)})
        return Answer("about", {"who": self.display(key)}, [f.key() for f in facts[:3]])

    # ------------------------------------------------------------------
    # Reasoning across everything it holds
    # ------------------------------------------------------------------
    def think(self) -> List[Thought]:
        thoughts: List[Thought] = []
        turn_facts = [self.facts[k] for k in self.turn_facts if k in self.facts]

        # Something it was told before doesn't match what it was told now.
        for old_key, new_key in self.turn_contradictions:
            old = self.facts.get(old_key)
            subject = old_key.split("|")[0]
            if old is None and subject.startswith("my:"):
                prev = old_key.split("|")[2]
                thoughts.append(Thought("contradiction", 3.0,
                                        {"old": f"{self.display(prev)} was your {subject[3:]}"}))
            elif old is not None:
                thoughts.append(Thought("contradiction", 3.0, {"old": self.realize(old_key)},
                                        [old_key]))

        # Something the owner said is no longer so, and what holds now if they said it.
        for old_key in self.turn_updates:
            old = self.facts.get(old_key)
            if old is None:
                continue
            now_true = [self.facts[k] for k in self.turn_facts if k in self.facts
                        and self.facts[k].subject == old.subject
                        and self.facts[k].relation == old.relation
                        and not self.facts[k].superseded]
            if now_true:
                thoughts.append(Thought("updated", 3.1, {"new": self.realize(now_true[0].key()),
                                                         "old": old.value},
                                        [now_true[0].key()]))
            else:
                thoughts.append(Thought("no_longer", 3.1, {"old": self.realize(old_key)}))

        # A name it just learned is said back, so the owner knows it stuck.
        for key, alias in self.turn_named:
            thoughts.append(Thought("named", 2.6, {"name": self.display(key),
                                                   "who": "your " + alias[3:]}))

        # What it sees or hears now, against what it was told.
        now = [s for s in self.senses if self.turn - s["turn"] <= RECENT_SENSE_TURNS]
        for s in now:
            what = s["what"]
            if s["modality"] == "seen":
                for key in self.entities:
                    if key in ("user", "surroundings") or self.entities[key].get("generic"):
                        continue
                    kinds = self.kinds_of(key)
                    looks = self._fact_values(key, "looks_like")
                    if f"recognize:{key}:{what}" in self.asked:
                        continue
                    if what in looks or (kinds and (what == kinds[0] or what in kinds[:3])):
                        thoughts.append(Thought("recognize", 2.6,
                                                {"who": self.display(key), "what": what}))
                        break
            heard_words = set(what.split())
            for f in self.facts.values():
                if f.subject == "surroundings" or f.superseded or not self._fresh(f.key()):
                    continue
                if heard_words & (set(f.value.split()) | {f.subject}) and f.relation in (
                        "likes", "loves", "makes_feel", "does", "hates"):
                    kind = "sound" if s["modality"] == "heard" else "sight"
                    thoughts.append(Thought(kind, 2.2, {"what": what, "fact": self.realize(f.key())},
                                            [f.key()]))
                    break

        # This turn's news joined with something it already knew.
        for tf in turn_facts:
            tf_words = set(tf.value.split()) - NAME_STOP
            people = {tf.subject} | {self.resolve(w) for w in tf.value.split()} - {None}
            for f in self.facts.values():
                if f.key() in self.turn_facts or f.superseded or not self._fresh(f.key(), 2):
                    continue
                if f.subject not in people or f.relation not in ("likes", "loves", "hates"):
                    continue
                if tf_words & set(f.value.split()):
                    who = self.display(f.subject)
                    thoughts.append(Thought("join", 2.5,
                                            {"who": who, "fact": self.realize(f.key()),
                                             "feeling": "hated" if f.relation == "hates" else "loved"},
                                            [f.key()]))
                    break

        # A rough day, and something it was told helps.
        if self.valence < -0.2:
            for f in self.facts.values():
                if f.superseded or not self._fresh(f.key()):
                    continue
                if f.relation == "makes_feel" and set(f.value.split()) & {
                        "relax", "relaxed", "better", "happy", "calm", "good"}:
                    thoughts.append(Thought("mood", 2.4, {"thing": self.display(f.subject),
                                                          "fact": self.realize(f.key())}, [f.key()]))
                    break

        # Someone mentioned now that it already knows something about.
        for key in self.turn_entities:
            for f in self.facts_about(key):
                if f.key() in self.turn_facts or not self._fresh(f.key()) or f.turn >= self.turn:
                    continue
                if f.relation in ("is_a", "name", "looks_like"):
                    continue
                thoughts.append(Thought("recall", 1.6, {"fact": self.realize(f.key())}, [f.key()]))
                break

        # A new name: a settled guess is checked, otherwise it asks who.
        for key in self.turn_new_names:
            ent = self.entities.get(key) or {}
            if ent.get("kinds") or f"who:{key}" in self.asked:
                continue
            guess = self.guess_kind(key)
            if guess:
                thoughts.append(Thought("guess", 2.45, {"word": ent.get("name", key),
                                                        "other": guess[0], "key": key}))
            else:
                thoughts.append(Thought("who", 2.45, {"word": ent.get("name", key), "key": key}))
            break

        # What it doesn't know yet about someone in the owner's life.
        for key in self.turn_entities:
            if key.startswith("my:") and key not in self.asked and self._is_named_kind(key):
                thoughts.append(Thought("missing", 2.4, {"who": self.display(key)}))
                break

        # A question shaped like the owner's own: "X loves Y" said of one,
        # asked of another.
        lovers = {f.subject for f in self.facts.values() if f.relation in ("loves", "likes")}
        if len(lovers) >= 1:
            for key in self.turn_entities:
                if key not in lovers and self._is_named_kind(key) and f"ask_like:{key}" not in self.asked:
                    thoughts.append(Thought("ask_like", 1.2, {"who": self.display(key),
                                                              "key": key}))
                    break

        thoughts.sort(key=lambda t: -t.priority)
        return thoughts

    def mark_asked(self, thought: Thought):
        if thought.kind == "missing":
            key = self.resolve(thought.slots["who"].replace("your ", "my "))
            if key:
                self.asked.append(key)
        elif thought.kind in ("who", "guess"):
            self.asked.append(f"who:{thought.slots.get('key', '')}")
        elif thought.kind == "recognize":
            key = self.resolve(thought.slots.get("who", ""))
            self.asked.append(f"recognize:{key}:{thought.slots.get('what', '')}")
        elif thought.kind == "ask_like":
            self.asked.append(f"ask_like:{thought.slots.get('key', '')}")

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _path(self) -> Optional[Path]:
        return self.storage_dir / self.FILE_NAME if self.storage_dir else None

    def _load(self):
        path = self._path()
        if not path or not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.error(f"[MIND] Could not read {path}: {e}")
            return
        self.entities = data.get("entities", {})
        self.aliases = data.get("aliases", {})
        self.facts = {}
        for raw in data.get("facts", []):
            try:
                f = Fact(**raw)
                self.facts[f.key()] = f
            except TypeError:
                continue
        self.turn = int(data.get("turn", 0))
        self.last_entity = data.get("last_entity")
        self.asked = list(data.get("asked", []))
        self.said = dict(data.get("said", {}))
        self.kind_evidence = defaultdict(dict, data.get("kind_evidence", {}))
        self.cooccur = defaultdict(dict, data.get("cooccur", {}))
        self.verb_agents = defaultdict(dict, data.get("verb_agents", {}))
        self.owner_questions = data.get("owner_questions", {})
        self.reactions = data.get("reactions", {})

    def _save(self):
        path = self._path()
        if not path:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "entities": self.entities, "aliases": self.aliases,
                "facts": [asdict(f) for f in self.facts.values()],
                "turn": self.turn, "last_entity": self.last_entity,
                "asked": self.asked[-200:], "said": self.said,
                "kind_evidence": self.kind_evidence, "cooccur": self.cooccur,
                "verb_agents": self.verb_agents,
                "owner_questions": self.owner_questions, "reactions": self.reactions,
            }
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            tmp.replace(path)
        except Exception as e:
            logger.error(f"[MIND] Could not save {path}: {e}")

    def save(self):
        self._save()
