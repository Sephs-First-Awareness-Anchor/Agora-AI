"""Language without a language model: Agora hears, learns words and answers from its map.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Stage 4 of the Foundational Intelligence Architecture (directive section 8), first slice.
Everything here runs on the starting map: no language model, no stored replies.

  hearing     a sentence is read onto the map (engine/convergence.py), then sorted by
              what it does: tells Agora something, reports something that happened, or
              asks. "It" and "that" point back to the last thing talked about.
  new words   a word the map has never seen becomes a new concept from how it is used:
              "a blicket is a glass jug" makes it a kind of jug made of glass; "I dropped
              my zorp and it shattered" makes it something that gives way under a drop,
              and from that alone Agora works out how tough it must be.
  answering   the question goes to the map's methods (the same blackboard as stages 2
              and 3), so the answer is reasoned, never looked up in a list of replies.
  saying it   the answer and its reasons are a small meaning (who, what, yes or no, how
              sure, because of which facts). A grammar puts that meaning into words taken
              from the map's own lexicon, and every reason it gives is a fact the map holds.
              When the map has nothing to go on, Agora says so and asks.
  patterns    the base frames above are where Agora's sentences start. Shapes it hears
              grow from them (engine/sentence_patterns.py): a shape heard with different
              words becomes Agora's to use once it reads its own sentence back and finds it
              says what it means. The base frames are never removed; they are the fallback.

The grammar is the scripted part, as Sir allowed for Agora ("purposely scripted and
directed"): rules for articles, tense, modals and joining clauses. What is said is not.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from engine.concept_graph import ConceptGraph
from engine.concept_methods import Applicator, Blackboard, Question
from engine.convergence import Converger, is_under
from engine.word_grounding import WordGrounder
from engine.sentence_patterns import DETS, MODALS, PEOPLE, PatternBook, mood_of, to_statement

# Closed-class words: grammar, not knowledge. They carry no concept of their own here.
GRAMMAR = {
    "a", "an", "the", "this", "that", "these", "those", "my", "your", "his", "her", "its",
    "our", "their", "some", "any", "is", "are", "was", "were", "be", "been", "am", "it",
    "they", "them", "i", "you", "me", "we", "us", "he", "she", "him", "and", "or", "but",
    "if", "when", "then", "so", "because", "of", "in", "on", "at", "to", "for", "with",
    "from", "by", "up", "off", "do", "does", "did", "would", "will", "could", "can", "might",
    "may", "should", "not", "no", "yes", "what", "why", "how", "which", "who", "made",
    "kind", "one", "yesterday", "today", "after", "before", "know", "don't", "doesn't",
    "didn't", "won't", "wouldn't", "can't", "couldn't", "isn't", "aren't", "wasn't", "probably",
    "enough", "too", "much", "for", "word", "yet", "tell", "about", "something", "needs",
    "need", "able", "use", "used", "thing", "got", "get", "just", "still", "very", "really",
    "s", "it's", "let", "went", "be", "go",
}
RESULT_PARTICLES = ("over", "down")       # 'knock it over': it ends up fallen
PRONOUNS = {"it", "they", "them", "that", "this", "one"}
QUESTION_OPENERS = {"would", "will", "could", "can", "is", "are", "does", "do", "did",
                    "what", "why", "might", "may", "should", "how"}
HELD = {"whole_state", "whole"}            # "it was fine", "it stayed whole"
CONTRACTIONS = {"it's": "it is", "what's": "what is", "that's": "that is", "let's": "let us",
                "they're": "they are", "i'm": "i am", "you're": "you are", "there's": "there is"}
# Words that make a force lighter or heavier: 'a light tap', 'a hard hit'.
TEMPER = {"light": 0.5, "gentle": 0.5, "soft": 0.5, "slight": 0.5, "little": 0.6,
          "hard": 1.5, "heavy": 1.5, "big": 1.3, "strong": 1.4}
IRREGULAR_PAST = {"hit": "hit", "throw": "threw", "break": "broke", "make": "made"}
IRREGULAR_PARTICIPLE = {"throw": "thrown", "break": "broken", "hit": "hit", "make": "made",
                        "fall": "fallen", "shake": "shaken", "tear": "torn", "beat": "beaten"}


def _past(verb: str) -> str:
    if verb in IRREGULAR_PAST:
        return IRREGULAR_PAST[verb]
    if verb.endswith("e"):
        return verb + "d"
    if verb.endswith("y") and verb[-2:-1] not in "aeiou":
        return verb[:-1] + "ied"
    if len(verb) >= 3 and verb[-1] not in "aeiouwxy" and verb[-2] in "aeiou" \
            and verb[-3] not in "aeiou":
        return verb + verb[-1] + "ed"              # drop -> dropped, tap -> tapped
    return verb + "ed"


def _participle(verb: str) -> str:
    """'it is thrown', not 'it is threw'."""
    return IRREGULAR_PARTICIPLE.get(verb) or _past(verb)


def _gerund(phrase: str) -> str:
    head, _, rest = phrase.partition(" ")
    if head.endswith("e") and not head.endswith("ee"):
        head = head[:-1]
    elif len(head) >= 3 and head[-1] not in "aeiouwxy" and head[-2] in "aeiou" \
            and head[-3] not in "aeiou":
        head += head[-1]
    return (head + "ing " + rest).strip()


def _article(word: str) -> str:
    return "an" if word[:1] in "aeiou" else "a"


@dataclass
class Meaning:
    """What an utterance does, in concepts. Also what Agora means to say back."""
    act: str                                   # ask, tell, report, gap, unclear
    kind: str = ""                             # breaks, quality, function, material, kind_of, why
    thing: Optional[str] = None
    other: Optional[str] = None                # the act, quality, purpose or kind it is about
    yes: Optional[bool] = None
    strength: float = 0.0
    by: str = ""
    reasons: List[Tuple[str, str, str]] = field(default_factory=list)   # facts on the map
    learned: List[Tuple[str, str, str]] = field(default_factory=list)
    unknown: List[str] = field(default_factory=list)
    said_as: Dict[str, str] = field(default_factory=dict)   # how the person put it


class Language:
    """Agora's talk, done on the map. One per conversation; the map is shared and grows."""

    def __init__(self, g: ConceptGraph, applicator: Optional[Applicator] = None,
                 store: Optional[str] = None):
        self.g = g
        self.conv = Converger(g, applicator)
        self.board = Blackboard(self.conv.app)
        self.grounder = WordGrounder(g, self.conv)
        self.last_thing: Optional[str] = None
        self.last_answer: Optional[Meaning] = None
        self.coined: Dict[str, str] = {}       # new word -> its concept
        self.from_pack: Dict[str, str] = {}    # word -> how the word pack led to the map
        self.pending: Optional[Tuple[str, str, str, str]] = None   # word asked about
        self.pending_report = False            # the word came in a statement, not a question
        # sentence shapes heard, grown from the base frames (engine/sentence_patterns.py)
        self.patterns = PatternBook()
        self.asked_shape: Optional[Tuple[str, Tuple[str, ...]]] = None
        self.last_shape: Optional[Tuple[str, Tuple[str, ...]]] = None
        # Everything Agora adds to the map in talk is written to a journal, so what it
        # learned is still there after a restart: the journal is replayed onto the map.
        self.journal: List[list] = []
        self.store = store
        if store and os.path.exists(store):
            self._replay(store)

    # ------------------------------------------------------------------ the journal
    def _log(self, op: list) -> None:
        self.journal.append(op)
        if self.store:
            tmp = self.store + ".tmp"
            try:
                os.makedirs(os.path.dirname(os.path.abspath(self.store)), exist_ok=True)
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump({"version": 1, "ops": self.journal}, f)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.store)
            except OSError:
                pass

    def _apply(self, op: list) -> None:
        g, kind = self.g, op[0]
        if kind == "add":
            _, name, fams, dims, sort, home = op
            if name not in g.concepts:
                g.add(name, families=set(fams), dims=dict(dims) or None, sort=sort)
            g.home.setdefault(name, home)
        elif kind == "link":
            _, src, rel, dst, pos, total, source = op
            g.link(src, rel, dst, pos, total, source)
        elif kind == "name":
            _, word, concept, coined, how = op
            if concept not in g.lexicon[word]:
                g.lexicon[word].append(concept)
            if word not in g.words[concept]:
                g.words[concept].append(word)
            if coined:
                self.coined[word] = concept
            if how:
                self.from_pack[word] = how
        elif kind == "dim":
            _, concept, d, v = op
            g.concepts[concept].dims[d] = v
        elif kind == "pattern":                 # a sentence shape heard (never the sentence)
            _, key, sk, filler = op
            self.patterns.hear(key, sk, filler)
        elif kind == "pattern_confused":        # talk after it was used showed confusion
            _, key, sk = op
            self.patterns.confused(key, sk)
        elif kind == "pattern_misfit":          # it did not carry this meaning when read back
            _, key, sk, meaning = op
            s = self.patterns.shapes.get((key, tuple(sk)))
            if s is not None:
                s.misfits.add(meaning)
        elif kind == "pattern_used":
            _, key, sk = op
            s = self.patterns.shapes.get((key, tuple(sk)))
            if s is not None:
                s.used += 1

    def _replay(self, path: str) -> None:
        try:
            with open(path, encoding="utf-8") as f:
                ops = json.load(f).get("ops", [])
        except (OSError, ValueError):
            return
        for op in ops:
            try:
                self._apply(op)
                self.journal.append(op)
            except (KeyError, ValueError, TypeError):
                continue

    def _do(self, op: list) -> None:
        self._apply(op)
        self._log(op)

    def _add(self, name: str, families, dims, sort: str, home: str) -> None:
        self._do(["add", name, sorted(families), dict(dims or {}), sort, home])

    def _link(self, src: str, rel: str, dst: str, pos: float, total: float, source: str) -> None:
        self._do(["link", src, rel, dst, pos, total, source])

    def _name(self, word: str, concept: str, coined: bool = True, how: str = "") -> None:
        self._do(["name", word, concept, coined, how])

    def _dim(self, concept: str, d: str, v: float) -> None:
        self._do(["dim", concept, d, v])

    # ------------------------------------------------------------------ words
    def word(self, concept: str) -> str:
        """The map's own word for a concept: its name if that is one of its words, else
        its plainest word (one that names nothing else, shortest first)."""
        if concept in self.coined.values():
            return next(w for w, c in self.coined.items() if c == concept)
        plain = concept.replace("_", " ")
        own = list(self.g.words.get(concept, []))
        if plain in own:
            return plain
        if own:
            return own[0]                       # the head word on the concept's own line
        words = [w for w, cs in self.g.lexicon.items() if concept in cs]
        return words[0] if words else plain

    def np(self, concept: str, definite: bool = False) -> str:
        """A noun phrase: 'a glass cup', 'the blicket'. Composed things say their parts."""
        w = self.word(concept)
        if concept not in self.coined.values() and "_" in concept and w == concept.replace("_", " "):
            mods = [e.dst for e in self.g.edges(concept, "made_of")]
            head = next((p for p in self._parents(concept)), None)
            if mods and head:
                w = f"{self.word(mods[0])} {self.word(head)}"
        if definite:
            return f"the {w}"
        if self.g.concepts.get(concept) and self.g.concepts[concept].sort == "abstract" \
                and concept not in self.coined.values() and not concept.startswith("word_") \
                and not self._parents(concept):
            return w
        # stuff and doings take no article: 'soap is used for washing', 'shouting is rude'
        # (stuff: a material on the starting map itself, not a thing told to be of one)
        if w.endswith("ing") and " " not in w or (
                concept in self.g.concepts and not concept.startswith("word_")
                and any(e.dst == "material" and e.f >= 0.5 for e in self.g.edges(concept, "is_a"))):
            return w
        return f"{_article(w)} {w}"

    def _parents(self, x: str) -> List[str]:
        es = [e for e in self.g.edges(x, "is_a") + self.g.edges(x, "instance_of") if e.f >= 0.5]
        # what was told comes before a guess; 'thing' only holds a place
        es.sort(key=lambda e: (e.dst == "thing", e.source == "pack", e.dst == "act"))
        return [e.dst for e in es]

    def _tokens(self, text: str) -> List[str]:
        return re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower())

    def _unknown(self, text: str) -> List[str]:
        """Words (phrases first) the map cannot place."""
        return [w for w, senses in self.conv.words(text) if not senses and w not in GRAMMAR]

    def _coined_in(self, tokens: List[str]) -> Optional[str]:
        """The new thing a sentence names. A doing word with a sense of its own ('kick')
        is not a thing, and neither is a describing word given its own sense ('loyal' in
        'is a dog loyal': the dog is what is asked about)."""
        for t in tokens:
            for w, c in self.coined.items():
                if t in (w, w + "s", w + "es") and not (c in self.g.concepts
                                                        and self.g.concepts[c].sort in
                                                        ("act", "quality", "state")):
                    return c
        return None

    # ------------------------------------------------------------------ hearing
    def hear(self, text: str) -> List[Meaning]:
        """Split into sentences and take each in turn; what one sentence teaches, the
        next can use."""
        parts = [p.strip() for p in re.split(r"(?<=[.?!])\s+", text.strip()) if p.strip()]
        return [self._hear_one(p) for p in parts]

    def _thing_of(self, tokens: List[str], reading) -> Optional[str]:
        coined = self._coined_in(tokens)
        if coined:
            return coined
        thing = reading.roles.get("thing")
        lead = ("if", "and", "would", "will", "could", "can", "is", "does", "did", "might",
                "should", "was", "may")
        if self.last_thing and any(t == "it" and 0 < k <= 2 and tokens[k - 1] in lead
                                   for k, t in enumerate(tokens)):
            return self.last_thing                      # 'could it...', 'and if it...'
        if any(t in PRONOUNS for t in tokens) and self.last_thing:
            # what is held or used ('with a hammer') is not what 'it' stands for
            tools = {tokens[i + 1 + (tokens[i + 1] in GRAMMAR)] for i, t in enumerate(tokens[:-1])
                     if t in ("with", "using") and i + 1 + (tokens[i + 1] in GRAMMAR) < len(tokens)}
            happens = lambda t: any(is_under(self.g, c, "break_apart") or is_under(self.g, c, "act")
                                    for c in self.conv.lookup(t))     # 'will it crack'
            subj = ("i", "you", "we", "they")
            doing = {tokens[k] for k in range(1, len(tokens)) if tokens[k - 1] in subj}  # 'I drink'
            brought = {tokens[k] for k in range(1, len(tokens)) if tokens[k - 1] in ("a", "an")}
            named = [t for t in tokens if t not in GRAMMAR and t not in tools and self.conv.lookup(t)
                     and not happens(t) and t not in doing
                     # 'would a stone break if I zinged it': what 'a' brings in is named
                     and (t in brought or any(self.g.concepts[c].sort in ("thing", "abstract")
                             and not is_under(self.g, c, "purpose")
                             and not is_under(self.g, c, "quality_c")
                             and not is_under(self.g, c, "material")
                             # whoever does it is not what it is done to ('the cat knocks it')
                             and not is_under(self.g, c, "living_thing")
                             for c in self.conv.lookup(t)))]
            if not named or thing is None or any(t in tools for t in self.g.words.get(thing, [])):
                return self.last_thing
        return thing

    def _hear_one(self, text: str) -> Meaning:
        """Hear one sentence, then keep the shape it was said in."""
        low = text.lower().strip()
        if self.last_answer is not None and self.last_answer.act == "ask" and re.fullmatch(
                r"(what|huh|sorry|come again|what do you mean|i don't understand|"
                r"i do not understand|i don't follow)[?.!]*", low):
            # the answer did not land. If it was said in a learned shape, that counts
            # against the shape; either way Agora says it again in its base frame
            if self.last_shape:
                key, sk = self.last_shape
                self._do(["pattern_confused", key, list(sk)])
            self.last_shape = None
            m = self.last_answer
            m.said_as["plain"] = "yes"
            return m
        self.asked_shape = None
        self.last_shape = None
        m = self._hear_inner(text)
        if m.act in ("unclear", "gap") and not m.learned:
            told = self._read_told(text)
            if told is not None:
                m = told
        self._notice_shape(text, m)
        return m

    def _read_told(self, text: str) -> Optional["Meaning"]:
        """A plain statement the owner makes that talk's own reading couldn't learn from
        ('a kitten is small', 'a pencil is made of wood'), read the way a lesson is read,
        by the one statement reader (engine/agora_statements.py), and kept as the owner's
        word. Not a question, and not the owner's own things ('my kitten is small' is a
        fact about their kitten, which the mind keeps, not about kittens)."""
        if getattr(self, "_reading_told", False):
            return None                                 # the reader asked talk to coin a word
        toks = self._tokens(text.lower())
        if not toks or text.rstrip().endswith("?") or toks[0] in QUESTION_OPENERS:
            return None
        first = next((t for t in toks if t not in ("so", "and", "well", "oh", "okay", "ok")), "")
        if first in ("my", "your", "our", "his", "her", "their", "i", "you", "we", "he",
                     "she", "they", "it", "this", "that", "these", "those", "there", "here"):
            return None
        from engine.agora_statements import BROAD, StatementReader
        self._reading_told = True
        try:
            facts = StatementReader()._statement(self, text, [])
        except Exception:
            facts = []
        finally:
            self._reading_told = False
        facts = [f for f in facts if not (f[1] == "is_a" and f[2] in BROAD)
                 and f[0] in self.g.concepts and f[2] in self.g.concepts]
        if not facts:
            return None
        learned = []
        for s_, r, o, yes in facts:
            self._link(s_, r, o, 4.0 if yes else 0.0, 4.0, "told")
            learned.append((s_, r, o))
        self.last_thing = facts[0][0]
        return Meaning("tell", "kind_of", facts[0][0], learned=learned)

    # ------------------------------------------------------------------ sentence shapes
    def _raw(self, text: str) -> List[str]:
        text = re.sub(r"[a-z]+'[a-z]+", lambda mt: CONTRACTIONS.get(mt.group(0), mt.group(0)),
                      text.lower()).replace("-", " ")
        return re.findall(r"[a-z]+(?:'[a-z]+)?|,", text)

    def _senses_of(self, t: str) -> List[str]:
        out = list(self.conv.lookup(t))
        if t in self.coined:
            out.append(self.coined[t])
        lem = self.grounder.lemma(t)
        if lem != t:
            out += self.conv.lookup(lem)
            if lem in self.coined:
                out.append(self.coined[lem])
        return out

    def _outcome_tok(self, t: str) -> bool:
        return t not in GRAMMAR and any(is_under(self.g, c, "break_apart") or c in HELD
                                        for c in self._senses_of(t))

    @staticmethod
    def _form(t: str, adj: bool = False) -> str:
        if adj:
            return "adj"
        if t.endswith("ing"):
            return "ger"
        if t.endswith("ed") or t in ("broke", "threw", "made", "fell", "tore", "bent", "split"):
            return "past"
        if t.endswith("s") and not t.endswith("ss"):
            return "s"
        return "base"

    def _skeleton(self, text: str, thing: str, act: str, unknown: str = "") -> List[str]:
        """The shape of a sentence: grammar words as said, meaning words as role slots."""
        raw = self._raw(text)
        out: List[str] = []
        i = 0
        while i < len(raw):
            t = raw[i]
            nxt = raw[i + 1] if i + 1 < len(raw) else ""
            if t == unknown:
                out.append("?")
            elif t in PEOPLE:
                out.append(PEOPLE[t])
            elif t in DETS and nxt and nxt != unknown and thing in self._senses_of(nxt):
                out.append(f"<thing:{'a' if t == 'an' else t}>")
                i += 1
            elif t not in GRAMMAR and thing in self._senses_of(t):
                out.append("<thing:bare>")
            elif t not in GRAMMAR and act in self._senses_of(t):
                form = self._form(t)
                if form == "base" and _past(t) == t and any(x in MODALS for x in raw):
                    form = "past"               # 'if I hit it, would it...': hit is past here
                out.append(f"<act:{form}>")
            elif self._outcome_tok(t):
                adj = any(c in HELD for c in self._senses_of(t))
                out.append(f"<outcome:{self._form(t, adj)}>")
            else:
                out.append(t)
            i += 1
        return out

    def _notice_shape(self, text: str, m: Meaning) -> None:
        """Keep the shape of a sentence Agora understood: what happened to a thing, or a
        would-question about it. Only the shape and which concepts filled it are kept."""
        # a question Agora could not answer was still said in a shape
        if m.kind != "breaks" or m.act not in ("ask", "report", "gap") or not (m.thing and m.other):
            return
        if m.said_as.get("plain") or m.said_as.get("direct"):
            return
        sk = self._skeleton(text, m.thing, m.other)
        if not (any(t.startswith("<act") for t in sk) and any(t.startswith("<outcome") for t in sk)
                and (any(t.startswith("<thing") for t in sk) or "it" in sk)):
            return
        asking = m.act != "report"
        key = f"breaks.{'ask' if asking else 'tell'}.{mood_of(tuple(sk))}"
        self._do(["pattern", key, sk, f"{m.thing}|{m.other}"])
        if asking:
            self.asked_shape = (key, tuple(sk))

    def _read_by_shape(self, text: str, toks: List[str], unknown: List[str],
                       asking: bool) -> Optional[Meaning]:
        """One unknown word, in a sentence whose shape Agora has heard with different
        words in it: the slot it sits in says what the word is about."""
        if len(unknown) != 1 or " " in unknown[0]:
            return None
        w = unknown[0]
        known = [t for t in toks if t != w]
        reading = self.conv.read(" ".join(known))
        thing = self._thing_of(known, reading)
        act = reading.roles.get("act")
        if thing is None or act is None or self.g.dim(act, "force") is None:
            return None
        sk = self._skeleton(text, thing, act, unknown=w)
        if "?" not in sk:
            return None
        hit = self.patterns.role_of(sk, sk.index("?"))
        if hit is None or hit[0] != "outcome":
            return None
        self.pending = (w, thing, act, text)
        self.pending_report = not asking
        m = Meaning("gap", "outcome_word", thing, act, unknown=[w])
        m.said_as["by_shape"] = hit[1].text
        if not asking:
            m.said_as["report"] = "yes"
        self.last_answer = m
        return m

    def _hear_inner(self, text: str) -> Meaning:
        g = self.g
        text = re.sub(r"[a-z]+'[a-z]+", lambda mt: CONTRACTIONS.get(mt.group(0), mt.group(0)),
                      text.lower()).replace("-", " ")
        toks = self._tokens(text)
        if toks[:2] in (["what", "if"], ["and", "if"]):   # 'what if I tapped it?' asks on
            toks = toks[2:]
            text = " ".join(toks) + "?"
        if "call" in toks and self.last_thing:          # 'let's call it a morrow': a name
            after = toks[toks.index("call") + 1:]
            new = [w for w, senses in self.conv.words(" ".join(after))
                   if not senses and w not in GRAMMAR]
            if new and any(t in PRONOUNS for t in after):
                self._name(new[0], self.last_thing)
                return Meaning("tell", "name", self.last_thing, learned=[(new[0], "names", self.last_thing)])
        asking = text.rstrip().endswith("?") or (toks and toks[0] in QUESTION_OPENERS)
        unknown = self._unknown(text)
        if toks[:2] == ["how", "come"]:                 # 'how come?' asks why
            toks = ["why"] + toks[2:]
            unknown = [w for w in unknown if w != "come"]
        # where something happens ('on the sink', 'off a shelf') is scenery to a question
        if asking:
            unknown = [w for w in unknown if not self._scenery(w, toks)]
        # a word Agora asked about, answered: 'break' or 'hold up'
        if self.pending and not asking:
            m = self._settle_pending(toks)
            if m is not None:
                return m
        # words off the map that the word pack knows are tied to the map through it
        unknown = self._through_pack(unknown, toks)
        # each word by its own sense when told; asked, a word on a line that has already been
        # split into own senses is read by its own one too ('is a kitten big' once 'a kitten
        # is small' gave small its own sense: big then knows it is small's opposite, Dec 19
        # whole-app drive), and so is the thing a question brings in with 'a' when it only
        # shares another thing's line ('what is a pencil made of' is not about a pen)
        self._own_senses_in(text, asking=asking)
        # the word being defined comes before 'is'; otherwise 'a' brings a new thing into
        # the talk ('my aunt gave me a bonnick'), so that word goes first
        cut = next((i for i, t in enumerate(toks) if t in ("is", "are")), None)
        subject = [w for w in unknown if w in toks[:cut]] if cut is not None else []
        fresh = [w for i, w in enumerate(toks) if w in unknown and i and toks[i - 1] in ("a", "an")]
        lead = subject[:1] or fresh[-1:]
        unknown = lead + [w for w in unknown if w not in lead]
        first = next((t for t in toks if t not in ("a", "an", "the", "my", "your", "our")), "")
        if not asking and unknown and first in PRONOUNS and self.last_thing and cut is not None:
            if len(unknown) == 1:
                m = self._told_modifier(unknown[0], toks)
                if m is not None:
                    return m
            for w in unknown:                           # 'it is a little jug': jug is new too
                self._coin(w, f"word_{w}", [])
                self._link(f"word_{w}", "is_a", "thing", 4.0, 4.0, "told")
            unknown = []
        if unknown:
            m = self._read_by_shape(text, toks, unknown, asking)
            if m is not None:
                return m
        if not asking and unknown:
            return self._learn_word(text, toks, unknown)
        bare_coined = self._coined_in(toks)
        cut_at = next((i for i, t in enumerate(toks) if t in ("is", "are")), None)
        coined_at = [i for i, t in enumerate(toks) if bare_coined and (
            self.coined.get(t) == bare_coined or self.coined.get(t[:-1]) == bare_coined)]
        # the coined word is the one being defined only when it stands before 'is': in 'a
        # dog is loyal' loyal describes the dog, it is not a kind of dog
        if not asking and bare_coined and first not in PRONOUNS and cut_at is not None \
                and coined_at and min(coined_at) < cut_at:
            rest = [t for t in toks if self.coined.get(t) != bare_coined
                    and self.coined.get(t[:-1]) != bare_coined]
            learned = self._place(bare_coined, rest)
            if learned:
                self.last_thing = bare_coined
                return Meaning("tell", "kind_of", bare_coined, learned=learned)
        if asking and unknown:
            m = self._outcome_word(text, toks, unknown)
            if m is not None:
                return m
            self.last_answer = Meaning("gap", unknown=unknown)
            i = toks.index(unknown[0]) if unknown[0] in toks else 0
            if not (i and toks[i - 1] in ("a", "an", "the", "my", "your", "some")):
                self.last_answer.said_as["bare"] = "yes"
            return self.last_answer
        reading = self.conv.read(text)
        thing = self._thing_of(toks, reading)
        if not asking:
            first = next((t for t in toks if t not in ("a", "an", "the", "my", "your", "our")), "")
            if first in PRONOUNS and self.last_thing and any(t in ("is", "are") for t in toks):
                learned = self._place(self.last_thing, toks)
                if learned:
                    return Meaning("tell", "kind_of", self.last_thing, learned=learned)
            m = self._learn_event(toks, reading, thing)
            if m.act == "unclear" and thing:
                self.last_thing = thing                 # still, it is what we talk about now
                cut = next((i for i, t in enumerate(toks) if t in ("is", "are")), None)
                kinds = self._kinds_and_stuff(toks[cut + 1:])[0] if cut is not None else []
                own = ("my", "our", "their", "your", "his", "her")
                if cut and kinds and toks[0] in own and len(toks) > 1:
                    # 'their bond is a kind of friendship': one bond, theirs, not every bond.
                    # Agora keeps it as its own thing under the kind, so a name given to it
                    # later names this one and not the whole kind
                    said = f"{toks[0]} {toks[1]}"
                    inst = f"{toks[0]}_{toks[1]}"
                    n = 2
                    while inst in g.concepts:
                        inst, n = f"{toks[0]}_{toks[1]}_{n}", n + 1
                    k = kinds[0]
                    self._add(inst, g.concepts[k].families or {"Existence"}, {},
                              g.concepts[k].sort, g.home.get(k, "Existence"))
                    self._link(inst, "is_a", k, 4.0, 4.0, "told")
                    if thing != k and thing not in g.ascend(k):
                        self._link(inst, "is_a", thing, 4.0, 4.0, "told")
                    self.last_thing = inst
                    m = Meaning("tell", "kind_of", inst, k, learned=[(inst, "is_a", k)])
                    m.said_as.update(own=said, kind=self.word(k))
                    return m
                if kinds \
                        and all(k == thing or k in g.ascend(thing) for k in kinds):
                    return Meaning("tell", "agree", thing, kinds[0])   # already known: agree
            return m
        m = self._question(text, toks, reading, thing)
        if m.thing:
            self.last_thing = m.thing
        self.last_answer = m
        return m

    # ------------------------------------------------------------------ learning words
    def _told_modifier(self, new: str, toks: List[str]) -> Optional[Meaning]:
        """'It's a stoneware tumbler': the last word names the kind, and the new word
        before it only says something about it. Agora places the thing under the kind and
        asks about the new word, instead of taking the new word for the kind and the
        kind's usual stuff (a tumbler's glass) for what this one is made of."""
        g = self.g
        i = toks.index(new) if new in toks else -1
        head = toks[i + 1] if 0 <= i < len(toks) - 1 else ""
        kinds = self._kinds_and_stuff([head])[0] if head else []
        if not (kinds and self.last_thing):
            return None
        k = kinds[0]
        plain = next(iter(self._parents(k)), k) if any(
            k.endswith("_" + e.dst) for e in g.edges(k, "made_of")) else k
        if plain != self.last_thing:
            self._link(self.last_thing, "is_a", plain, 4.0, 4.0, "told")
        m = Meaning("tell", "kind_of", self.last_thing, plain,
                    learned=[(self.last_thing, "is_a", plain)], unknown=[new])
        m.said_as.update(modifier=new, head=head)
        return m

    def _learn_word(self, text: str, toks: List[str], unknown: List[str]) -> Meaning:
        """'A blicket is a glass jug', 'a blicket is a kind of cup made of glass', 'it is
        made of clay', 'I dropped my zorp and it shattered'. The new word is placed by
        what the sentence says about it, and the sentence's other words are read as usual."""
        g = self.g
        new = unknown[0]
        subj = ("i", "we", "you", "they", "he", "she", "someone")
        doing = next((w for w in unknown if w in toks and toks.index(w)
                      and toks[toks.index(w) - 1] in subj), None)
        if doing is not None:
            # 'I zinged my glimmet and it broke': the word after 'I' is the doing; any
            # other new word after 'my' or 'a' is the thing it was done to
            things = [w for w in unknown if w != doing and w in toks and toks.index(w)
                      and toks[toks.index(w) - 1] in ("a", "an", "my", "the", "your", "our")]
            if len(things) == len(unknown) - 1:
                for w in things:
                    self._coin(w, f"word_{w}", [])
                    self._link(f"word_{w}", "is_a", "thing", 4.0, 4.0, "told")
                m = self._learn_doing(doing, toks)
                if m is not None:
                    return m
        i = toks.index(new) if new in toks else 0
        single = bool(i) and toks[i - 1] in ("a", "an")      # 'a tipus' is one tipus
        stem = new[:-1] if new.endswith("s") and len(new) > 4 and not single else new
        concept = f"word_{stem}"
        rest = [t for t in toks if t != new]
        if any(t in ("is", "are") for t in toks):
            for w in unknown[1:]:                       # 'a ferrin is a hat': hat is new too
                if w in rest and " " not in w:
                    self._coin(w, f"word_{w}", [])
                    self._link(f"word_{w}", "is_a", "thing", 4.0, 4.0, "told")
        reading = self.conv.read(" ".join(rest))
        kinds, mats = self._kinds_and_stuff(rest)
        is_def = any(t in ("is", "are") for t in toks) and (kinds or mats)
        if not is_def and not reading.roles.get("act"):
            if any(t in ("a", "an", "my", "the", "some") for t in toks):
                self._coin(stem, concept, [])
                self._link(concept, "is_a", "thing", 4.0, 4.0, "told")
                self.last_thing = concept
                return Meaning("gap", "new_word", concept, unknown=[stem])
            return Meaning("unclear", unknown=unknown)
        self._coin(stem, concept, kinds)
        if is_def:
            learned = self._place(concept, rest)
            self.last_thing = concept
            return Meaning("tell", "kind_of", concept, kinds[0] if kinds else None,
                           learned=learned)
        self.last_thing = concept
        m = self._learn_event(toks, reading, concept)
        m.learned = [(concept, "is_a", "thing")] + m.learned
        self._link(concept, "is_a", "thing", 4.0, 4.0, "told")
        return m

    # ------------------------------------------------------------------ the word pack
    def _outcome_word(self, text: str, toks: List[str], unknown: List[str]) -> Optional[Meaning]:
        """'Could a morrow florble after a betrayal?': the word is new, but where it
        stands says what it must be about. The map knows the thing and what is done to
        it, and the only thing it can say about that is whether it breaks or holds, so
        the new word is one of those two, and Agora asks which."""
        w = unknown[0]
        if len(unknown) > 1 or " " in w:
            return None
        i = toks.index(w) if w in toks else -1
        if i <= 0 or toks[i - 1] in ("a", "an", "the", "my", "your", "our", "some"):
            return None
        known = [t for t in toks if t != w]
        reading = self.conv.read(" ".join(known))
        thing = self._thing_of(known, reading)
        act = reading.roles.get("act")
        if thing is None or act is None or self.g.dim(act, "force") is None:
            return None
        self.pending = (w, thing, act, text)
        m = Meaning("gap", "outcome_word", thing, act, unknown=[w])
        self.last_answer = m
        return m

    def _poles(self) -> Dict[str, object]:
        g = self.g
        return {"break": lambda c: is_under(g, c, "break_apart"),
                "hold": lambda c: c in ("resistance_q", "whole_state")}

    def _through_pack(self, unknown: List[str], toks: List[str]) -> List[str]:
        """A word not on the map but in the word pack Agora is born with is placed by
        what the pack says it is like, a kind of, or opposite to, walked until a concept
        on the map is reached that fits where the word stands in the sentence."""
        g, G = self.g, self.grounder
        dets = ("a", "an", "the", "my", "your", "our", "his", "her", "their", "some",
                "this", "that", "these", "those")
        is_act = lambda c: is_under(g, c, "act") and g.dim(c, "force") is not None
        # a doing with a force, wherever the map files it ('hit' sits under stress)
        doing = lambda c: g.dim(c, "force") is not None and g.concepts[c].sort in ("act", "event")
        left = []
        for w in unknown:
            if " " in w or w in self.coined:
                left.append(w)
                continue
            if not G.in_pack(w):
                head = G.compound_head(w)
                if head is None:
                    left.append(w)
                    continue
                part, concept = head                   # 'rainwater' is a kind of water
                self._name(G.lemma(w), concept, coined=False,
                           how=f"{w} ends in {part}, and the last part of a joined word names what it is")
                continue
            i = toks.index(w) if w in toks else -1
            pos = G._pos(w)
            nounish = i > 0 and (toks[i - 1] in dets or (i > 1 and toks[i - 2] in dets
                                                         and toks[i - 1] not in GRAMMAR))
            lemma = G.lemma(w)
            if nounish and "n" not in pos:
                left.append(w)                          # 'my quell': a new name, not the verb
                continue
            if nounish and "v" in pos:
                gr = G.ground(w, doing, depth=3, pos="v")
                if gr is not None and not gr.flipped and gr.path[:1] and gr.path[0].startswith("kind:"):
                    # 'a kick' is one kicking: a kind of doing, by the pack's is-a line
                    self._sense(lemma, w, gr)
                    continue
            if (nounish and "n" in pos) or pos == {"n"}:
                kg = G.kind_for(w)
                concept = f"word_{lemma}"
                parent = kg.concept if kg else "thing"
                how = kg.how() if kg else f"{w} (a word I know, not yet on the map)"
                self._add(concept, g.concepts[parent].families or {"Existence"}, {},
                          g.concepts[parent].sort, g.home.get(parent, "Existence"))
                self._name(lemma, concept, coined=True, how=how)
                if w != lemma:
                    self._name(w, concept, coined=False)
                # a first guess from the pack, held lightly: what the person tells or shows
                # about the word later outweighs it (see _place)
                self._link(concept, "is_a", parent, 1.0, 1.0, "pack")
                continue
            if "v" in pos:
                others = any(is_act(c) for t in toks if t != w for c in self.conv.lookup(t))
                tries = ["pole", "act"] if others else ["act", "pole"]
                placed = False
                for how in tries:
                    if how == "act":
                        gr = G.ground(w, is_act, depth=3, pos="v")
                        if gr is None:
                            # last, a doing filed elsewhere ('kick' is a kind of propel, near
                            # 'strike'), only through an is-a step, the line least likely to
                            # wander (Budanitsky and Hirst found is-a paths the most reliable)
                            gr = G.ground(w, doing, depth=3, pos="v")
                            if gr is not None and not (gr.path[:1] and gr.path[0].startswith("kind:")):
                                gr = None
                        if gr is not None and not gr.flipped:
                            self._sense(lemma, w, gr)
                            placed = True
                            break
                    else:
                        pr = G.pole(w, self._poles())
                        if pr is not None:
                            end, gr = pr
                            target = gr.concept if end == "break" and not gr.flipped else (
                                "whole_state" if end == "hold" else "break_apart")
                            self._name(lemma, target, coined=False, how=gr.how())
                            placed = True
                    if placed:
                        if w != lemma:
                            self._name(w, g.lexicon[lemma][-1], coined=False)
                        break
                if placed:
                    continue
            if pos & {"a", "s"}:
                isq = lambda c: c in g.defs or g.concepts[c].sort == "quality"
                gr = G.ground(w, isq, depth=3, pos="a", close=True)
                if gr is not None and not gr.flipped:
                    self._name(lemma, gr.concept, coined=False, how=gr.how())
                    continue
                if not nounish and pos <= {"a", "s"}:
                    # a describing word with nothing close on the map ('rude', 'polite'):
                    # a quality of its own, new to Agora, rather than a far-fetched guess
                    # or a thing; what it is told about the word fills it in later
                    concept = f"word_{lemma}"
                    parent = "quality_c" if "quality_c" in g.concepts else None
                    fams = g.concepts[parent].families if parent else {"Properties"}
                    self._add(concept, fams or {"Properties"}, {}, "quality", "Properties")
                    self._name(lemma, concept, coined=True,
                               how=f"{w} (a describing word I know, new to the map)")
                    if parent:
                        self._link(concept, "is_a", parent, 1.0, 1.0, "pack")
                    continue
            left.append(w)
        return left

    def _sense(self, lemma: str, said: str, gr) -> str:
        """A doing word reached through the pack gets a sense of its own, under the doing
        the pack led to ('kick' under 'hit'). It borrows that doing's strength until use
        shows it differs; then it keeps its own (see _learn_event). So 'kick' and 'hit'
        start alike and can grow apart."""
        g = self.g
        concept = f"word_{lemma}"
        if concept not in g.concepts:
            self._add(concept, g.concepts[gr.concept].families or {"Existence"}, {}, "act",
                      g.home.get(gr.concept, "Existence"))
            self._link(concept, "is_a", gr.concept, 1.0, 1.0, "pack")
            if "act" in g.concepts and gr.concept != "act" and not is_under(g, gr.concept, "act"):
                self._link(concept, "is_a", "act", 4.0, 4.0, "pack")
        self._name(lemma, concept, coined=True, how=gr.how())
        if said != lemma:
            self._name(said, concept, coined=False)
        return concept

    def _settle_pending(self, toks: List[str]) -> Optional[Meaning]:
        """After 'do you mean would it break, or would it hold up?': the answer names
        which end the new word means, and the question asked first is answered."""
        word, thing, act, question = self.pending
        every = {c for t in toks for c in self.conv.lookup(t)} | \
            {c for i in range(len(toks) - 1) for c in self.conv.lookup(" ".join(toks[i:i + 2]))}
        if any(is_under(self.g, c, "break_apart") for c in every):
            end = "break_apart"
        elif every & {"whole_state", "resistance_q", "hold"}:
            end = "whole_state"
        else:
            return None
        self.pending = None
        self._name(word, end, coined=False, how=f"{word} (you told me)")
        if self.pending_report:
            # it was something that happened: now that the word is known, take it in
            self.pending_report = False
            return self._hear_inner(question)
        m = self._breaks(thing, act)
        if end == "whole_state":
            m.said_as["held"] = word
        else:
            m.said_as["outcome"] = word
        m.said_as["direct"] = "yes"
        self.last_thing = thing
        self.last_answer = m
        return m

    def _scenery(self, w: str, toks: List[str]) -> bool:
        i = toks.index(w) if w in toks else -1
        before = [t for t in toks[max(0, i - 2):i] if t not in ("a", "an", "the", "my", "your")]
        return bool(before) and before[-1] in ("on", "off", "in", "at", "into", "onto", "from",
                                               "against", "under", "near", "by")

    def _learn_doing(self, new: str, toks: List[str]) -> Optional[Meaning]:
        """'I zinged my glimmet and it broke': the new word stands where a doing goes,
        between who did it and what it was done to, so it is something done to a thing.
        What happened next says how hard it is: hard enough to break the thing, or not."""
        g = self.g
        rest = [t for t in toks if t != new]
        reading = self.conv.read(" ".join(rest))
        thing = self._thing_of(rest, reading)
        if thing is None:
            return None
        every = {c for t in rest for c in self.conv.lookup(t)}
        breaking = any(is_under(g, c, "break_apart") for c in every)
        broke = breaking and not reading.negated
        held = bool(every & HELD) or (reading.negated and breaking) \
            or ("nothing" in rest and any(t.startswith("happen") for t in rest))
        if not (broke or held):
            return None
        stem = new
        for end in ("ed", "s"):
            if stem.endswith(end) and len(stem) > len(end) + 2:
                stem = stem[: -len(end)]
                if end == "ed" and len(stem) > 3 and stem[-1] == stem[-2] and stem[-1] not in "aeiouls":
                    stem = stem[:-1]                    # 'fopped' is 'fop'
                break
        concept = f"word_{stem}"
        res = g.dim(thing, "resistance")
        dims = {"force": round(min(1.0, res + 0.1), 2) if broke else round(max(0.05, res - 0.1), 2)} \
            if res is not None else {}
        self._add(concept, g.concepts["act"].families if "act" in g.concepts else {"Existence"},
                  dims, "act", g.home.get("act", "Existence"))
        self._name(stem, concept)
        if new != stem:
            self._name(new, concept, coined=False)
        self._link(concept, "is_a", "act", 4.0, 4.0, "told")
        self._link(thing, "breaks_under", concept, 0.0 if held else 1.0, 1.0, "experience")
        self.last_thing = thing
        learned = [(thing, "breaks_under" if broke else "holds_under", concept)]
        if dims:
            learned.append((concept, "force", str(dims["force"])))
        return Meaning("report", "breaks", thing, concept, yes=broke, learned=learned)

    def own_senses(self, word: str, senses: List[str]) -> List[str]:
        """A word's senses, each its own. The starting map keeps some words together on
        one line (size: big, large, small, tiny; pen: pencil, marker; hot: warm), which
        is enough to recognise them but not to learn by: 'a kitten is small' and 'a
        mansion is big' would both be 'has size'. So the first time a lesson or the owner
        says something of a word by such a line, the word gets a sense of its own: under the
        line's sense when it names the kind of thing it is (small is a size; the pack's
        kind lines say a baby is a young one), and beside it otherwise (a pencil is like
        a pen, and a kind of whatever a pen is a kind of). Coverage before compression
        (Sir's foundational spec): finer senses first, merged later only on evidence."""
        g = self.g
        if not senses:
            return []
        head = lambda c: (g.words.get(c) or [""])[0]
        lem = self.grounder.lemma(word) if " " not in word else word
        own = [c for c in senses if c.startswith("word_") or head(c) in (word, lem)
               or c == word.replace(" ", "_") or self.grounder.lemma(head(c)) == lem]
        sort_of = lambda c: "quality" if g.concepts[c].sort in ("quality", "state") else "other"
        mine_sorts = {sort_of(c) for c in own}
        # 'kind' is the kind of a thing (its own line) and also one of the words for
        # right: the second sense, a describing one, still gets a sense of its own
        rest = [c for c in senses if c not in own and sort_of(c) not in mine_sorts]
        if not rest:
            return own + [c for c in senses if c not in own]
        shared = [c for c in rest if sort_of(c) == sort_of(rest[0])]
        c0 = shared[0]
        stem = lem.replace(" ", "_")
        mine = f"word_{stem}" if f"word_{stem}" not in g.concepts or \
            sort_of(f"word_{stem}") == sort_of(c0) else f"word_{stem}_{g.concepts[c0].sort}"
        if mine not in g.concepts:
            sort = g.concepts[c0].sort
            self._add(mine, set(g.concepts[c0].families) or {"Existence"}, {}, sort,
                   g.home.get(c0, "Existence"))
            self._name(lem, mine, coined=False,
                    how=f"{word} (a sense of its own, one of the words for {head(c0) or c0})")
            pos = "a" if sort in ("quality", "state") else "n"
            names_kind = (sort in ("quality", "state") and "a" not in self.grounder._pos(head(c0))) \
                or self.grounder.is_kind_of(lem, g.words.get(c0, [])[:8], pos=pos)
            if sort in ("quality", "state"):
                self._oppose(mine, lem)
            if names_kind:
                self._link(mine, "is_a", c0, 1.0, 1.0, "pack")
            else:
                for c in shared:
                    self._link(mine, "similar_to", c, 1.0, 1.0, "pack")
                for e in g.edges(c0, "is_a"):
                    if e.f >= 0.5 and e.dst != mine:
                        self._link(mine, "is_a", e.dst, 1.0, 1.0, "pack")
        return own + [mine] + [c for c in senses if c not in shared and c not in own]

    def _oppose(self, mine: str, word: str) -> None:
        """A describing word with a sense of its own knows its opposites among the senses
        the map already has ('small' and 'big' once both are its own), from the word
        pack's opposite lines, so 'is a kitten big?' is answered from 'a kitten is small'."""
        g = self.g
        try:
            opposed = self.grounder.opposed_words(word, "a")
        except Exception:
            return
        for y in sorted(opposed):
            for c in self.conv.lookup(y):
                if c != mine and c in g.concepts and g.concepts[c].sort in ("quality", "state") \
                        and (g.words.get(c) or [""])[0] == y and g.edge(mine, "opposite_of", c) is None:
                    self._link(mine, "opposite_of", c, 1.0, 1.0, "pack")

    def _split_line(self, senses: List[str]) -> bool:
        """Has a line these senses share already given one of its words a sense of its own?"""
        g = self.g
        for b in senses:
            if b.startswith("word_") or b not in g.concepts:
                continue
            for rel in ("similar_to", "is_a"):
                if any(e.src.startswith("word_") and e.source == "pack"
                       for e in g.incoming(b, rel)):
                    return True
        return False

    def _own_senses_in(self, text: str, asking: bool = False) -> None:
        """What the owner tells Agora is learned by each word's own sense, as a lesson is:
        'my kitten is small' is not also 'my kitten is big'. Only the words that carry
        meaning (things, describing words). Asked, only a word whose line is already split
        (_split_line), or the thing brought in by 'a'/'an' when its line is another
        thing's ('a pencil' on the pen line): a question doesn't otherwise change the map."""
        g = self.g
        toks = self._tokens(text.lower())
        brought = {toks[i + 1] for i, t in enumerate(toks[:-1]) if t in ("a", "an")}
        for phrase, senses in self.conv.words(text):
            if asking:
                in_map = [c for c in senses if c in g.concepts]
                thing_line = phrase in brought and any(
                    g.concepts[c].sort in ("thing", "agent") for c in in_map)
                if not (self._split_line(in_map) or thing_line):
                    continue
            if not senses or phrase in GRAMMAR or phrase in PRONOUNS or len(phrase) < 3:
                continue
            if not any(g.concepts[c].sort in ("thing", "agent", "abstract", "place", "quality",
                                              "state") for c in senses if c in g.concepts):
                continue
            if " " not in phrase and not (self.grounder._pos(phrase) & {"n", "a", "s"}):
                continue
            try:
                self.own_senses(phrase, [c for c in senses if c in g.concepts])
            except Exception:                           # a sense not made is no harm done
                pass

    def _coin(self, stem: str, concept: str, kinds: List[str]) -> None:
        g = self.g
        fams = set()
        for k in kinds[:1]:
            fams |= set(g.concepts[k].families)
        self._add(concept, fams or {"Existence"}, {},
                  g.concepts[kinds[0]].sort if kinds else "thing",
                  g.home.get(kinds[0], "Existence") if kinds else "Existence")
        self._name(stem, concept)

    def _kinds_and_stuff(self, toks: List[str]) -> Tuple[List[str], List[str]]:
        """The kinds and the materials a sentence names ('a glass cup' names both)."""
        g = self.g
        reading = self.conv.read(" ".join(toks))
        # where it is ('in my kitchen') says where, not what it is
        where = ("in", "on", "at", "near", "inside", "under", "beside", "by", "behind")
        placed = {w for k, w in enumerate(toks) if any(
            toks[j] in where for j in range(max(0, k - 3), k)) and k}
        lit = [c for w, ss in reading.senses.items() if w not in placed for c in ss]
        kinds = [c for c in lit if g.concepts[c].sort in ("thing", "abstract")
                 and not is_under(g, c, "material") and not is_under(g, c, "food")
                 and not is_under(g, c, "purpose") and c not in ("referent", "kind_of")
                 and g.home.get(c) not in ("Logic", "Knowledge", "Possibility", "Quantity", "Time")]
        mats = [c for c in lit if is_under(g, c, "material") or is_under(g, c, "food")]
        for c in list(kinds):
            for e in g.edges(c, "made_of"):
                if c.startswith(e.dst + "_") or c.endswith("_" + e.dst):
                    kinds[kinds.index(c)] = next(iter(self._parents(c)), c)
                    mats.append(e.dst)
        return kinds, mats

    def _place(self, concept: str, toks: List[str]) -> List[Tuple[str, str, str]]:
        """Put what a sentence says a thing is, or is made of, onto the map as told."""
        kinds, mats = self._kinds_and_stuff(toks)
        learned = []
        g = self.g
        for k in kinds[:1]:
            if k != concept:
                self._link(concept, "is_a", k, 4.0, 4.0, "told")
                learned.append((concept, "is_a", k))
                # a kind the pack guessed that does not fit what was told gives way
                for e in list(g.edges(concept, "is_a")):
                    if e.source == "pack" and e.dst != k and e.f >= 0.5 \
                            and e.dst not in g.ascend(k) and k not in g.ascend(e.dst):
                        self._link(concept, "is_a", e.dst, 0.0, 3.0, "told")
                        learned.append((concept, "was_taken_for", e.dst))
        for mm in mats[:1]:
            # made of stuff: not a living thing or a body part, whatever the pack guessed
            for e in list(g.edges(concept, "is_a")):
                if e.source == "pack" and e.f >= 0.5 and any(
                        is_under(g, e.dst, x) for x in ("living_thing", "body_part", "body")
                        if x in g.concepts):
                    self._link(concept, "is_a", e.dst, 0.0, 3.0, "told")
                    learned.append((concept, "was_taken_for", e.dst))
        for mm in mats[:1]:
            self._link(concept, "made_of", mm, 4.0, 4.0, "told")
            learned.append((concept, "made_of", mm))
        # what it is like, said along the way ('a soft kind of toy'): a physical quality
        reading = self.conv.read(" ".join(toks))
        for w, ss in reading.senses.items():
            q = next((c for c in ss if c in g.concepts and g.concepts[c].sort == "quality"
                      and g.home.get(c) == "Properties"), None)
            if q and q != concept:
                self._link(concept, "has_property", q, 4.0, 4.0, "told")
                learned.append((concept, "has_property", q))
        return learned

    def _learn_event(self, toks: List[str], reading, thing: Optional[str]) -> Meaning:
        """Something happened to a thing: it broke, or held. One experience is evidence;
        for a thing with no known toughness, it also bounds how tough it can be."""
        g = self.g
        act = reading.roles.get("act")
        lit = {c for ss in reading.senses.values() for c in ss}
        every = {c for t in toks for c in self.conv.lookup(t)}     # 'fine' may mean whole
        breaking = any(is_under(g, c, "break_apart") for c in lit | every)
        broke = breaking and not reading.negated
        held = bool(every & HELD) or (reading.negated and breaking) \
            or ("nothing" in toks and any(t.startswith("happen") for t in toks))
        if held:
            broke = False
        if not (thing and act and (broke or held)):
            return Meaning("unclear", thing=thing)
        act = self._resultative(act, toks)              # 'knocked it off the table': it fell
        force = g.dim(act, "force")
        self._link(thing, "breaks_under", act, 1.0 if broke else 0.0, 1.0, "experience")
        learned = [(thing, "breaks_under" if broke else "holds_under", act)]
        res = g.dim(thing, "resistance")
        if force is None and res is not None and act in self.coined.values():
            # a doing Agora learned with no strength yet: what it did to a thing whose
            # toughness is known says how hard it is
            self._dim(act, "force", round(min(1.0, res + 0.1), 2) if broke else round(max(0.05, res - 0.1), 2))
            learned.append((act, "force", str(g.dim(act, "force"))))
            force = None                                # the thing's toughness is not changed by it
        elif force is not None and res is not None and act in self.coined.values() \
                and g.concepts[act].dims.get("force") is None \
                and ((broke and force <= res) or (held and force >= res)):
            # the strength it borrowed from the doing it was read as does not fit what
            # happened: a kick that left a vase whole is softer than a hit. From now on
            # it keeps a strength of its own, and the two are told apart
            was = next((e.dst for e in g.edges(act, "is_a") if e.dst != "act"), None)
            self._dim(act, "force", round(min(1.0, res + 0.1), 2) if broke else round(max(0.05, res - 0.1), 2))
            learned.append((act, "force", str(g.dim(act, "force"))))
            if was:
                learned.append((act, "differs_from", was))
            force = None
        own = g.concepts[thing].dims
        if force is not None and g.dim(thing, "resistance") is None:
            self._dim(thing, "resistance",
                      round(max(0.05, force - 0.15) if broke else min(1.0, force + 0.2), 2))
            learned.append((thing, "resistance", str(own["resistance"])))
        self.last_thing = thing
        return Meaning("report", "breaks", thing, act, yes=broke, learned=learned)

    # ------------------------------------------------------------------ questions
    def _question(self, text: str, toks: List[str], reading, thing: Optional[str]) -> Meaning:
        g = self.g
        if toks and toks[0] == "why":
            last = self.last_answer
            if last is None or last.yes is None:
                return Meaning("gap", "why")
            return Meaning("ask", "why", last.thing, last.other, last.yes, last.strength,
                           last.by, list(last.reasons))
        if "made" in toks and ("of" in toks or "from" in toks) and toks[0] == "what":
            return self._material(thing)
        if toks[:1] == ["what"] and thing:
            return self._kind_of(thing)
        if thing is None:
            return Meaning("gap", unknown=[])
        lit = {c: w for w, ss in reading.senses.items() for c in ss}
        act = reading.roles.get("act")
        outcome = reading.roles.get("outcome")
        every = [c for t in toks for c in self.conv.lookup(t)]
        aux = any(t in ("do", "does", "did") and act in self.conv.lookup(t) for t in toks)
        if act and (aux or g.dim(act, "force") is None):  # 'do you think...': not the doing asked about
            act = next((c for c in every if g.dim(c, "force") is not None
                        and c != act and c != thing), None if aux else act)
        if not act:
            # a doing word the map holds with no force ('shove' is only 'push' there):
            # what the pack says it is like reaches a doing the map can weigh
            is_act = lambda c: g.dim(c, "force") is not None and g.concepts[c].sort in ("act", "event")
            in_phrase = {t for n in (2, 3) for k in range(len(toks) - n + 1)
                         if self.conv.lookup(" ".join(toks[k:k + n])) for t in toks[k:k + n]}
            for t in toks:
                if t in in_phrase:                      # 'see through' is one word: clear
                    continue
                if any(g.concepts[c].sort in ("event", "act") and g.dim(c, "force") is None
                       and not is_under(g, c, "break_apart") for c in self.conv.lookup(t)):
                    gr = self.grounder.ground(t, is_act, depth=3, pos="v")
                    if gr is not None and not gr.flipped:
                        act = gr.concept
                        self._act_word = t              # the person's own word for it
                        break
        if not act:
            for c in every:
                causes = [e.src for e in g.incoming(c, "causes")
                          if g.dim(e.src, "force") is not None and is_under(g, e.src, "act")]
                if causes:
                    act = causes[0]
                    break
        if act and not outcome and any(is_under(g, c, "break_apart") for c in every):
            outcome = next(c for c in every if is_under(g, c, "break_apart"))
        held = next((t for t in toks if {"whole_state", "resistance_q"} & set(self.conv.lookup(t))
                     and not any(is_under(g, c, "quality_c") and c not in ("resistance_q",)
                                 for c in self.conv.lookup(t) if c in g.defs)), None)
        by_held = bool(act and not outcome and held)
        if by_held:
            outcome = "break_apart"                     # 'would it survive', 'would it be fine'
        if act and not outcome and any(c == "fear" or is_under(g, c, "fear") for c in every):
            outcome = "break_apart"                     # 'should I worry if...': will it be harmed
        if act:
            act = self._tempered(act, toks)
            act = self._resultative(act, toks)
        forceful = bool(act) and g.dim(act, "force") is not None
        if forceful and not outcome and self.last_answer is not None \
                and self.last_answer.kind in ("breaks", "quality") and thing == self.last_thing:
            outcome = "break_apart"                     # carrying on the same talk
        if act and not outcome:
            # in a question the verb comes after its subject ('will it crack'), so look at
            # every sense of the words, not only the one the sentence first favoured
            outcome = next((c for t in toks for c in self.conv.lookup(t)
                            if is_under(g, c, "break_apart")), None)
        if act and outcome and is_under(g, outcome, "break_apart"):
            m = self._breaks(thing, act)
            if by_held:
                m.said_as["held"] = self.grounder.lemma(held)
            # answer in the person's own frame: 'fall apart after a betrayal', 'if you hit it'
            for i, (w, senses) in enumerate(self.conv.words(text)):
                if outcome in senses and not w.endswith(("ed", "s")):
                    m.said_as["outcome"] = w
                if act in senses:
                    before = self.conv.words(text)[i - 1][0] if i else ""
                    if before in ("i", "you", "we", "they", "someone"):
                        m.said_as["verbal"] = "yes"
                    elif before in ("after", "under", "from", "by", "with"):
                        m.said_as["prep"] = before
                    elif i > 1 and self.conv.words(text)[i - 2][0] in ("after", "under", "from", "by"):
                        m.said_as["prep"] = self.conv.words(text)[i - 2][0]
            return m
        # purposes: read again without the person words ('keep you dry' -> 'keep dry')
        own = set(g.words.get(thing, []))
        mine = lambda t: t in own or t.rstrip("s") in own
        people = ("you", "me", "us", "i", "someone", "my", "your", "our")
        bare = " ".join(t for t in toks if t not in people)
        purposes = [c for ss in self.conv.read(bare).senses.values() for c in ss
                    if is_under(g, c, "purpose")]
        if purposes:
            return self._function(thing, purposes[0])
        # and, last, without the thing itself: 'wear a tarvel on my feet' -> 'wear on feet'
        bare = " ".join(t for i, t in enumerate(toks)
                        if t not in people and not mine(t)
                        and not (t in ("a", "an", "the") and i + 1 < len(toks) and mine(toks[i + 1])))
        later = [c for ss in self.conv.read(bare).senses.values() for c in ss
                 if is_under(g, c, "purpose")]
        # a quality is said of the thing after it is named: 'can light pass through' is not 'light'
        at = next((k for k, t in enumerate(toks) if t in PRONOUNS or mine(t)), 0)
        after = set(toks[at:])
        lit = {c: w for c, w in lit.items() if any(p in after for p in w.split())}
        quals = [c for c in lit if g.concepts[c].sort == "quality" and c not in ("possible", "likely")
                 and (c in g.defs or g.incoming(c, "has_property") or g.incoming(c, "requires")
                      or self._opposite(c))]
        # every sense of the words, so 'fragile' reaches the defined quality too
        quals += [c for t in toks[at:] for c in self.conv.lookup(t) if c in g.defs and c not in quals]
        # the sense of the very word they said comes first once it knows something
        # ('is a mug warm?' asks about warm, not hot), then a defined quality
        quals.sort(key=lambda c: ((g.words.get(c) or [""])[0] != lit.get(c), c not in g.defs))
        if quals:
            m = self._quality(thing, quals[0])
            said = lit.get(quals[0])
            if said and " " not in said and said not in g.words.get(quals[0], [])[:1]:
                m.said_as["quality"] = said             # answer in their word: 'flimsy'
            return m
        if later:
            return self._function(thing, later[0])
        # nothing named outright: which purpose or quality do the words' meanings point to
        content = [t for t in toks if t not in GRAMMAR and t not in QUESTION_OPENERS
                   and t not in people and not mine(t)]
        pool = [c for c in g.concepts if (is_under(g, c, "purpose") and c != "purpose")
                or (g.concepts[c].sort == "quality" and (c in g.defs or g.incoming(c, "has_property")))]
        hit = self.grounder.overlap(content, pool)
        if hit:
            c = hit[0]
            m = self._function(thing, c) if is_under(g, c, "purpose") else self._quality(thing, c)
            m.said_as["meant"] = ", ".join(f"{k}: {v}" for k, v in hit[2].items())
            return m
        if act and g.dim(act, "force") is not None:     # 'and if it fell off a shelf?'
            return self._breaks(thing, act)
        return Meaning("gap", thing=thing)

    def _resultative(self, act: str, toks: List[str]) -> str:
        """'knocks it over', 'pushed it down': a forceful verb with a particle of falling
        says what happened to the thing, not how it was touched (the resultative reading,
        as in Goldberg's construction grammar). The thing fell, so the act that matters
        is the fall."""
        g = self.g
        words = set(g.words.get(act, [])) | {act, getattr(self, "_act_word", None)}
        self._act_word = None
        for i, t in enumerate(toks):
            if act in self.conv.lookup(t) or t in words:
                tail = toks[i + 1:i + 5]
                off = any(a == "off" and b in ("the", "a", "my", "your", "its", "his", "her", "their")
                          for a, b in zip(tail, tail[1:]))     # 'shoved it off the table'
                if (off or any(p in RESULT_PARTICLES for p in tail)) and g.dim(act, "force") is not None:
                    fall = next((c for c in ("drop", "fall") if c in g.concepts
                                 and g.dim(c, "force") is not None), None)
                    if fall and fall != act:
                        return fall
        return act

    def _tempered(self, act: str, toks: List[str]) -> str:
        """'a light tap' is a smaller force than a tap: a new act under the old one."""
        g = self.g
        words = g.words.get(act, [])
        for i, t in enumerate(toks[1:], 1):
            if toks[i - 1] in TEMPER and (t in words or act in self.conv.lookup(t)):
                force = g.dim(act, "force")
                if force is None:
                    return act
                name = f"{act}_{toks[i - 1]}"
                if name not in g.concepts:
                    self._add(name, g.concepts[act].families,
                              {"force": round(min(1.0, force * TEMPER[toks[i - 1]]), 3)},
                              g.concepts[act].sort, g.home.get(act, "Existence"))
                    self._link(name, "is_a", act, 4.0, 4.0, "told")
                    self._name(f"{toks[i - 1]} {t}", name, coined=False)
                return name
        return act

    def _solve(self, q: Question):
        a, _ = self.board.solve(self.g, q, explore=False, cooperate=True, combine=False)
        return a

    def _quality_reason(self, x: str, qual: str) -> List[Tuple[str, str, str]]:
        """Why x has (or lacks) a quality, as facts on the map: its material and the
        material's standing on that quality."""
        g = self.g
        out = []
        mats = g.materials(x)
        holder = x
        if mats and mats[0] != x:
            out.append((x, "made_of", mats[0]))
            holder = mats[0]
        if holder == x:
            for e in g.edges(x, "breaks_under"):
                if e.source == "experience":
                    out.append((x, "breaks_under" if e.f >= 0.5 else "holds_under", e.dst))
            return out
        if qual in g.defs:
            got = g.defined(holder, qual)
            if got is not None:
                out.append((holder, "is" if got[0] else "is_not", qual))
        else:
            e = g.edge(holder, "has_property", qual) if hasattr(g, "edge") else None
            ok = None
            for ed in g.edges(holder, "has_property"):
                if ed.dst == qual:
                    ok = ed.f >= 0.5
            if ok is None and e is not None:
                ok = e.f >= 0.5
            if ok is not None:
                out.append((holder, "is" if ok else "is_not", qual))
        return out

    def _breaks(self, thing: str, act: str) -> Meaning:
        g = self.g
        a = self._solve(Question("reading", thing, "breaks_under", act))
        if a is None:
            return Meaning("gap", "breaks", thing, act)
        reasons = []
        lived = [e for e in g.edges(thing, "breaks_under") if e.source == "experience"]
        same = [e for e in lived if e.dst == act]
        if same:
            reasons.append((thing, "breaks_under" if same[0].f >= 0.5 else "holds_under", act))
        else:
            why = self._quality_reason(thing, "fragile" if a.yes else "sturdy")
            if any(r[1] == "is" for r in why):
                reasons += why
            for e in [e for e in lived if (e.f >= 0.5) == bool(a.yes)][:1]:   # what it went through
                reasons.append((thing, "breaks_under" if e.f >= 0.5 else "holds_under", e.dst))
            force, res = g.dim(act, "force"), g.dim(thing, "resistance")
            if force is not None and res is not None:
                reasons.append((act, "too_much_for" if force > res else "not_enough_for", thing))
        return Meaning("ask", "breaks", thing, act, a.yes, a.strength, a.method, reasons)

    def _opposites(self, qual: str) -> List[str]:
        """The qualities a bare one is the opposite of ('weak' is the opposite of 'sturdy'),
        those the map knows something by, so a question about the bare one can be answered
        the other way round."""
        g = self.g
        out = []
        for e in list(g.edges(qual, "opposite_of")) + list(g.incoming(qual, "opposite_of")):
            other = e.dst if e.src == qual else e.src
            if other != qual and other not in out and (other in g.defs
                                                       or g.incoming(other, "has_property")):
                out.append(other)
        return out

    def _opposite(self, qual: str) -> Optional[str]:
        got = self._opposites(qual)
        return got[0] if got else None

    def _quality(self, thing: str, qual: str) -> Meaning:
        a = self._solve(Question("inherit", thing, "has_property", qual))
        if a is None:
            b, other = None, None
            for other in self._opposites(qual):         # the first opposite it knows about
                b = self._solve(Question("inherit", thing, "has_property", other))
                if b is not None:
                    break
            if b is not None:                           # 'is it flimsy': not sturdy
                why = self._quality_reason(thing, other)
                return Meaning("ask", "quality", thing, qual, not b.yes, b.strength, b.method,
                               [(qual, "opposite_of", other)] + why)
            return Meaning("gap", "quality", thing, qual)
        return Meaning("ask", "quality", thing, qual, a.yes, a.strength, a.method,
                       self._quality_reason(thing, qual))

    def _function(self, thing: str, purpose: str) -> Meaning:
        g = self.g
        a = self._solve(Question("function", thing, "used_for", purpose))
        if a is None:
            return Meaning("gap", "function", thing, purpose)
        reasons = []
        for e in g.edges(purpose, "requires"):
            why = self._quality_reason(thing, e.dst)
            holds = any(r[1] == "is" for r in why)
            if a.yes and holds:
                reasons += [(purpose, "needs", e.dst)] + why
            elif not a.yes and not holds and why:
                reasons += [(purpose, "needs", e.dst)] + why
                break
        return Meaning("ask", "function", thing, purpose, a.yes, a.strength, a.method, reasons)

    def _material(self, thing: Optional[str]) -> Meaning:
        if thing is None:
            return Meaning("gap", "material")
        mats = self.g.materials(thing)
        if not mats:
            return Meaning("gap", "material", thing)
        own = any(e.dst == mats[0] for e in self.g.edges(thing, "made_of"))
        return Meaning("ask", "material", thing, mats[0], True, 1.0 if own else 0.7, "materials",
                       [(thing, "made_of", mats[0])])

    def _kind_of(self, thing: str) -> Meaning:
        ps = self._parents(thing)
        if not ps:
            return Meaning("gap", "kind_of", thing)
        return Meaning("ask", "kind_of", thing, ps[0], True, 1.0, "ascend", [(thing, "is_a", ps[0])])

    # ------------------------------------------------------------------ saying it
    def _clause(self, fact: Tuple[str, str, str], subject_said: Optional[str]) -> str:
        s, rel, o = fact
        subj = "it" if s == subject_said else self.word(s)
        be = "is"
        if rel == "made_of":
            return f"{subj} {be} made of {self.word(o)}"
        if rel == "is":
            return f"{subj} {be} {self.word(o)}"
        if rel == "is_not":
            return f"{subj} {be} not {self.word(o)}"
        if rel == "is_a":
            return f"{subj} {be} {self.np(o)}"
        if rel == "needs":
            return f"{_gerund(self.word(s))} needs something {self.word(o)}"
        if rel == "opposite_of":
            said = getattr(self, "_said_for", {}).get(s, self.word(s))
            return f"{said} is the opposite of {self.word(o)}"
        if rel == "too_much_for":
            return f"{self.np(s)} is too much for it" if o == subject_said else \
                f"{self.np(s)} is too much for {self.np(o)}"
        if rel == "not_enough_for":
            return f"{self.np(s)} is not enough to break it"
        if rel in ("breaks_under", "holds_under"):
            verb = self.word(o)
            if self.g.concepts[o].sort == "act":
                return f"it {'broke' if rel == 'breaks_under' else 'held'} when you {_past(verb)} it"
            return f"it {'broke' if rel == 'breaks_under' else 'held'} under {self.np(o)}"
        return f"{self.word(s)} {rel.replace('_', ' ')} {self.word(o)}"

    def say(self, m: Meaning) -> str:
        """Put a meaning into words from the map's lexicon."""
        g = self.g
        if m.act == "tell" and m.kind == "agree":
            return f"Yes, {self.np(m.thing, True)} is {self.np(m.other)}."
        if m.act == "tell" and m.kind == "name":
            return f"Got it: I'll call it {_article(m.learned[0][0])} {m.learned[0][0]}."
        if m.act == "gap" and m.kind == "outcome_word":
            w = m.unknown[0]
            if g.concepts[m.other].sort == "act":
                cond = f"if you {_past(self.word(m.other))} it"
            else:
                cond = f"under {self.np(m.other)}"
            if m.said_as.get("report"):         # it was told as something that happened
                return (f"I don't know the word {w} yet. Did {self.np(m.thing, True)} break "
                        f"when you {_past(self.word(m.other))} it, or did it hold up?")
            return (f"I don't know the word {w} yet. Do you mean would {self.np(m.thing)} "
                    f"break {cond}, or would it hold up?")
        if m.act == "gap" and m.kind == "new_word":
            w = m.unknown[0]
            return f"{_article(w).capitalize()} {w}? What is {_article(w)} {w}?"
        if m.act == "gap":
            if m.unknown:
                w = m.unknown[0]
                if m.said_as.get("bare"):               # not brought in by 'a': a doing word
                    return f"I don't know the word {w} yet. What does {w} mean?"
                return f"I don't know the word {w} yet. What is {_article(w)} {w}?"
            if m.kind == "breaks" and m.other and g.materials(m.thing):
                force, res = g.dim(m.other, "force"), g.dim(m.thing, "resistance")
                if force is not None and res is not None:
                    return (f"That's a close call. {self.word(g.materials(m.thing)[0]).capitalize()} "
                            f"might or might not break under {self.np(m.other)}.")
            if m.thing and m.kind == "quality" and m.other and m.other in g.concepts:
                # asked what a thing is like, it asks that back, not what it is made of
                return f"I don't know yet whether {self.np(m.thing)} is {self.word(m.other)}. Is it?"
            if m.thing and m.kind:
                return f"I don't know enough about {self.np(m.thing)} to say. What is it made of?"
            return "I'm not sure what you mean. Can you tell me more?"
        if m.act == "unclear":
            return "I'm not sure what you mean. Can you tell me more?"
        if m.act == "tell" and m.said_as.get("own"):
            return f"Got it: {m.said_as['own']} is {_article(m.said_as['kind'])} {m.said_as['kind']}."
        if m.act == "tell" and m.said_as.get("modifier"):
            w, head = m.said_as["modifier"], m.said_as["head"]
            return (f"Got it: {self.np(m.thing)} is {_article(head)} {head}. "
                    f"I don't know the word {w} yet. What is {w}?")
        if m.act == "tell" and any(r == "was_taken_for" for _, r, _ in m.learned):
            old = next(o for _, r, o in m.learned if r == "was_taken_for")
            kind = next(iter(self._parents(m.thing)), None)
            mats = [e.dst for e in g.edges(m.thing, "made_of")]
            desc = self.word(kind) if kind else "thing"
            if mats:
                desc = f"{self.word(mats[0])} {desc}"
            return (f"Got it: {self.np(m.thing)} is {_article(desc)} {desc}. "
                    f"I had taken it for {_article(self.word(old))} {self.word(old)}.")
        if m.act == "tell" and m.learned and all(r == "has_property" for _, r, _ in m.learned):
            # told what it is like, it says that back: 'a kitten is small', not 'a kitten is
            # a small young' built with the kind it already sat under
            quals = [self.word(q) for _, r, q in m.learned]
            said = quals[0] if len(quals) == 1 else ", ".join(quals[:-1]) + " and " + quals[-1]
            return f"Got it: {self.np(m.thing)} is {said}."
        if m.act == "tell":
            kind = next(iter(self._parents(m.thing)), None)
            mats = [e.dst for e in g.edges(m.thing, "made_of")]
            mat = mats[0] if mats else None
            desc = self.word(kind) if kind else "thing"
            if mat:
                desc = f"{self.word(mat)} {desc}"
            for _, r, q in m.learned:                   # 'a soft toy': what it is like
                if r == "has_property":
                    desc = f"{self.word(q)} {desc}"
            return f"Got it: {self.np(m.thing)} is {_article(desc)} {desc}."
        if m.act == "report":
            verb = self.word(m.other)
            if g.concepts[m.other].sort == "act":
                when = f"when it is {_participle(verb)}" if m.yes else f"being {_participle(verb)}"
            else:
                when = f"under {self.np(m.other)}" if m.yes else self.np(m.other)
            apart = next((o for s_, r, o in m.learned if r == "differs_from"), None)
            note = (f" So {_article(verb)} {verb} is {'harder' if m.yes else 'softer'} than "
                    f"{_article(self.word(apart))} {self.word(apart)}.") if apart else ""
            if m.yes:
                return f"Oh no. So {self.np(m.thing, True)} breaks {when}.{note} I'll remember that."
            return f"Good. So {self.np(m.thing, True)} can take {when}.{note} I'll remember that."
        subj = self.np(m.thing)
        if m.kind == "material":
            sure = "" if m.strength >= 0.9 else "usually "
            return f"{subj[0].upper() + subj[1:]} is {sure}made of {self.word(m.other)}."
        if m.kind == "kind_of":
            return f"{subj[0].upper() + subj[1:]} is a kind of {self.word(m.other)}."
        yes = "Yes" if m.yes else "No"
        if m.kind == "breaks":
            verb = self.word(m.other)
            modal = "would" if m.strength >= 0.85 else "would probably" if m.strength >= 0.65 else "might"
            if not m.yes:
                modal = "wouldn't" if m.strength >= 0.65 else "might not"
            if g.concepts[m.other].sort == "act" or m.said_as.get("verbal"):
                cond = f"if you {_past(verb)} it"
            else:
                cond = f"{m.said_as.get('prep', 'under')} {self.np(m.other)}"
            if m.said_as.get("direct") and not (g.concepts[m.other].sort == "act"):
                cond = self.np(m.other)
            main = f"{yes}, {subj} {modal} {m.said_as.get('outcome', 'break')} {cond}"
            if m.said_as.get("held"):                   # 'would it survive': the other way up
                hold = not m.yes
                modal = "would" if m.strength >= 0.85 else "would probably" if m.strength >= 0.65 else "might"
                if not hold:
                    modal = "wouldn't" if m.strength >= 0.65 else "might not"
                if not (g.concepts[m.other].sort == "act" or m.said_as.get("verbal")) \
                        and not m.said_as.get("prep"):
                    cond = self.np(m.other)
                held = m.said_as["held"]
                if any(c in HELD for c in self.conv.lookup(held)):
                    held = f"be {held}"                 # 'would it be fine': fine is not a doing
                main = f"{'Yes' if hold else 'No'}, {subj} {modal} {held} {cond}"
            shaped = self._in_shape(m)
            if shaped:
                why = self._because(m)
                return f"{shaped}{', because ' + why if why else ''}."
        elif m.kind == "quality":
            q = m.said_as.get("quality") or self.word(m.other)
            self._said_for = {m.other: q}
            main = f"{yes}, {subj} is {'' if m.yes else 'not '}{q}"
            if m.strength < 0.65:
                main = f"{yes}, {subj} is probably {'' if m.yes else 'not '}{q}"
        elif m.kind == "function":
            p = self.word(m.other)
            main = (f"{yes}, {subj} is good for {_gerund(p)}" if m.yes
                    else f"{yes}, {subj} is no good for {_gerund(p)}")
        elif m.kind == "why":
            m2 = Meaning("ask", self._kind_from(m), m.thing, m.other, m.yes, m.strength, m.by, m.reasons)
            why = self._because(m2)
            return f"Because {why}." if why else "I can't say why yet."
        else:
            main = f"{yes}"
        why = self._because(m)
        return f"{main}{', because ' + why if why else ''}."

    def _breaks_words(self, m: Meaning) -> Tuple[str, str, str, bool]:
        """Yes or no, the modal, and the outcome word, as the base frame says them."""
        held = m.said_as.get("held")
        claim = (not m.yes) if held else bool(m.yes)
        modal = "would" if m.strength >= 0.85 else "would probably" if m.strength >= 0.65 else "might"
        if not claim:
            modal = "wouldn't" if m.strength >= 0.65 else "might not"
        word = held or m.said_as.get("outcome", "break")
        adj = any(c in HELD for c in self.conv.lookup(word))
        return ("Yes" if claim else "No"), modal, word, adj

    def _fill(self, sk: Tuple[str, ...], m: Meaning) -> Optional[str]:
        yes, modal, word, adj = self._breaks_words(m)
        verb = self.word(m.other)
        out: List[str] = []
        for i, t in enumerate(sk):
            if t == "<yes>":
                out.append(yes)
            elif t == "<modal>":
                out.append(modal)
            elif t == "<you>":
                out.append("you")
            elif t.startswith("<thing:"):
                det = t[7:-1]
                if det == "the":
                    out.append(self.np(m.thing, True))
                elif det in ("my", "your", "our"):
                    out.append({"my": "your", "your": "my", "our": "your"}[det] + " " + self.word(m.thing))
                else:
                    out.append(self.np(m.thing))
            elif t.startswith("<act:"):
                form = t[5:-1]
                out.append(_past(verb) if form == "past" else _gerund(verb) if form == "ger"
                           else verb + "s" if form == "s" else verb)
            elif t.startswith("<outcome:"):
                form = t[9:-1]
                if (form == "adj") != adj:
                    return None                         # 'be <fine>' cannot carry 'break'
                if adj or (i and sk[i - 1] == "<modal>"):
                    out.append(word)
                else:
                    out.append(_past(word) if form == "past" else _gerund(word) if form == "ger"
                               else word + "s" if form == "s" else word)
            else:
                out.append(t)
        text = " ".join(out).replace(" ,", ",")
        return text[:1].upper() + text[1:]

    def _reads_back(self, sentence: str, m: Meaning) -> bool:
        """Agora reads its own sentence with its own reader: does it say what it means?
        The same thing, the same doing, and the same end (breaks or holds)."""
        clause = sentence.split(",", 1)[1] if sentence.split(" ")[0] in ("Yes,", "No,") else sentence
        toks = self._tokens(clause)
        reading = self.conv.read(clause)
        act_ok = reading.roles.get("act") == m.other or \
            any(m.other in self._senses_of(t) for t in toks if t not in GRAMMAR)
        thing_ok = any(m.thing in self._senses_of(t) for t in toks if t not in GRAMMAR)
        every = {c for t in toks for c in self._senses_of(t)}
        breaking = any(is_under(self.g, c, "break_apart") for c in every)
        holding = bool(every & HELD) or any(c in ("whole_state", "resistance_q", "hold") for c in every)
        neg = reading.negated
        reads_break = (breaking and not neg) or (holding and neg and not breaking)
        reads_hold = (holding and not neg) or (breaking and neg)
        meant_break = bool(m.yes)
        return act_ok and thing_ok and (reads_break if meant_break else reads_hold)

    def _in_shape(self, m: Meaning) -> Optional[str]:
        """The answer to a would-question in a shape learned from the person, when the
        reasoning allows it; None keeps the base frame."""
        if m.said_as.get("plain") or m.act != "ask" or m.kind != "breaks" or m.yes is None:
            return None
        key = "breaks.ask.hyp"
        asked = self.asked_shape[1] if self.asked_shape and self.asked_shape[0] == key else None
        meaning = f"{m.thing}|{m.other}|{m.said_as.get('held') or m.said_as.get('outcome', 'break')}"
        shape = self.patterns.for_answer(key, asked, meaning)
        if shape is None:
            return None
        statement = to_statement(shape.skeleton)
        sentence = self._fill(statement, m) if statement else None
        if sentence is None or not self._reads_back(sentence, m):
            self._do(["pattern_misfit", key, list(shape.skeleton), meaning])
            return None
        self._do(["pattern_used", key, list(shape.skeleton)])
        self.last_shape = (key, shape.skeleton)
        return sentence

    def _kind_from(self, m: Meaning) -> str:
        last = self.last_answer
        return last.kind if last is not None else "quality"

    def _because(self, m: Meaning) -> str:
        clauses = [self._clause(f, m.thing) for f in m.reasons]
        clauses = [c for i, c in enumerate(clauses) if c not in clauses[:i]]
        if not clauses:
            return ""
        if len(clauses) == 1:
            return clauses[0]
        return ", ".join(clauses[:-1]) + " and " + clauses[-1]

    def respond(self, text: str) -> Tuple[str, List[Meaning]]:
        """Hear each sentence and answer it before taking the next. Two sentences that
        teach the same thing get one answer."""
        parts = [p.strip() for p in re.split(r"(?<=[.?!])\s+", text.strip()) if p.strip()]
        ms, said = [], []
        for p in parts:
            m = self._hear_one(p)
            ms.append(m)
            line = self.say(m)
            if m.act == "tell" and said and ms[-2].thing == m.thing \
                    and (ms[-2].act == "tell" or (ms[-2].act == "gap" and ms[-2].kind == "new_word")):
                said[-1] = line                 # 'A bonnick? ... It's a vase.': the next
                                                # sentence already answered the question
            else:
                said.append(line)
        return " ".join(said), ms

    # ------------------------------------------------------------------ checks
    def own_words(self, reply: str, heard: str = "") -> Tuple[int, List[str]]:
        """How many words a reply has, and which content words in it are not Agora's own:
        not on the map (phrases count whole: 'see through'), not learned in this talk, and
        not the person's own new word that Agora is asking about."""
        theirs = {w for w, senses in self.conv.words(heard) if not senses}

        def base(w: str) -> str:            # 'seeing through' is still 'see through'
            if not w.endswith("ing") or len(w) < 5:
                return w
            for b in (w[:-3], w[:-3] + "e", w[:-4]):
                if self.conv.lookup(b):
                    return b
            return w
        found = self.conv.words(" ".join(base(w) for w in self._tokens(reply)))
        outside = [w for w, senses in found if not senses and w not in GRAMMAR
                   and w not in self.coined and w not in theirs
                   and w not in ("oh", "got", "remember", "i'll", "sure", "mean", "more", "say",
                                 "i'm")]
        return len(self._tokens(reply)), outside

    def grounded(self, m: Meaning) -> Tuple[int, int]:
        """How many of the reasons given are facts the map holds right now."""
        g = self.g
        ok = 0
        for s, rel, o in m.reasons:
            if rel == "made_of":
                ok += o in g.materials(s)
            elif rel in ("is", "is_not"):
                if o in g.defs:
                    got = g.defined(s, o)
                    ok += got is not None and got[0] == (rel == "is")
                else:
                    ok += any(e.dst == o and (e.f >= 0.5) == (rel == "is")
                              for e in g.edges(s, "has_property"))
            elif rel == "is_a":
                ok += o in self._parents(s)
            elif rel == "needs":
                ok += any(e.dst == o for e in g.edges(s, "requires"))
            elif rel in ("too_much_for", "not_enough_for"):
                f, r = g.dim(s, "force"), g.dim(o, "resistance")
                ok += f is not None and r is not None and (f > r) == (rel == "too_much_for")
            elif rel in ("breaks_under", "holds_under"):
                ok += any(e.dst == o and (e.f >= 0.5) == (rel == "breaks_under")
                          for e in g.edges(s, "breaks_under"))
        return ok, len(m.reasons)
