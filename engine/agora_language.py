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

The grammar is the scripted part, as Sir allowed for Agora ("purposely scripted and
directed"): rules for articles, tense, modals and joining clauses. What is said is not.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from engine.concept_graph import ConceptGraph
from engine.concept_methods import Applicator, Blackboard, Question
from engine.convergence import Converger, is_under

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

    def __init__(self, g: ConceptGraph, applicator: Optional[Applicator] = None):
        self.g = g
        self.conv = Converger(g, applicator)
        self.board = Blackboard(self.conv.app)
        self.last_thing: Optional[str] = None
        self.last_answer: Optional[Meaning] = None
        self.coined: Dict[str, str] = {}       # new word -> its concept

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
                and concept not in self.coined.values() and not self._parents(concept):
            return w
        return f"{_article(w)} {w}"

    def _parents(self, x: str) -> List[str]:
        ps = [e.dst for e in self.g.edges(x, "is_a")] + [e.dst for e in self.g.edges(x, "instance_of")]
        return sorted(ps, key=lambda p: p == "thing")     # 'thing' only holds a place

    def _tokens(self, text: str) -> List[str]:
        return re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower())

    def _unknown(self, text: str) -> List[str]:
        """Words (phrases first) the map cannot place."""
        return [w for w, senses in self.conv.words(text) if not senses and w not in GRAMMAR]

    def _coined_in(self, tokens: List[str]) -> Optional[str]:
        for t in tokens:
            for w, c in self.coined.items():
                if t in (w, w + "s", w + "es"):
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
        if any(t in PRONOUNS for t in tokens) and self.last_thing:
            # what is held or used ('with a hammer') is not what 'it' stands for
            tools = {tokens[i + 1 + (tokens[i + 1] in GRAMMAR)] for i, t in enumerate(tokens[:-1])
                     if t in ("with", "using") and i + 1 + (tokens[i + 1] in GRAMMAR) < len(tokens)}
            happens = lambda t: any(is_under(self.g, c, "break_apart") or is_under(self.g, c, "act")
                                    for c in self.conv.lookup(t))     # 'will it crack'
            named = [t for t in tokens if t not in GRAMMAR and t not in tools and self.conv.lookup(t)
                     and not happens(t)
                     and any(self.g.concepts[c].sort in ("thing", "abstract")
                             and not is_under(self.g, c, "purpose")
                             and not is_under(self.g, c, "quality_c")
                             and not is_under(self.g, c, "material")
                             # whoever does it is not what it is done to ('the cat knocks it')
                             and not is_under(self.g, c, "living_thing")
                             for c in self.conv.lookup(t))]
            if not named or thing is None or any(t in tools for t in self.g.words.get(thing, [])):
                return self.last_thing
        return thing

    def _hear_one(self, text: str) -> Meaning:
        g = self.g
        text = re.sub(r"[a-z]+'[a-z]+", lambda mt: CONTRACTIONS.get(mt.group(0), mt.group(0)),
                      text.lower()).replace("-", " ")
        toks = self._tokens(text)
        if toks[:2] == ["what", "if"]:                  # 'what if I tapped it?' asks on
            toks = toks[2:]
            text = " ".join(toks) + "?"
        if "call" in toks and self.last_thing:          # 'let's call it a morrow': a name
            after = toks[toks.index("call") + 1:]
            new = [w for w, senses in self.conv.words(" ".join(after))
                   if not senses and w not in GRAMMAR]
            if new and any(t in PRONOUNS for t in after):
                self.g.lexicon[new[0]].append(self.last_thing)
                self.g.words[self.last_thing].append(new[0])
                self.coined[new[0]] = self.last_thing
                return Meaning("tell", "name", self.last_thing, learned=[(new[0], "names", self.last_thing)])
        asking = text.rstrip().endswith("?") or (toks and toks[0] in QUESTION_OPENERS)
        unknown = self._unknown(text)
        if toks[:2] == ["how", "come"]:                 # 'how come?' asks why
            toks = ["why"] + toks[2:]
            unknown = [w for w in unknown if w != "come"]
        # where something happens ('on the sink', 'off a shelf') is scenery to a question
        if asking:
            unknown = [w for w in unknown if not self._scenery(w, toks)]
        # the word being defined comes before 'is'; otherwise 'a' brings a new thing into
        # the talk ('my aunt gave me a bonnick'), so that word goes first
        cut = next((i for i, t in enumerate(toks) if t in ("is", "are")), None)
        subject = [w for w in unknown if w in toks[:cut]] if cut is not None else []
        fresh = [w for i, w in enumerate(toks) if w in unknown and i and toks[i - 1] in ("a", "an")]
        lead = subject[:1] or fresh[-1:]
        unknown = lead + [w for w in unknown if w not in lead]
        first = next((t for t in toks if t not in ("a", "an", "the", "my", "your", "our")), "")
        if not asking and unknown and first in PRONOUNS and self.last_thing and cut is not None:
            for w in unknown:                           # 'it is a little jug': jug is new too
                self._coin(w, f"word_{w}", [])
                self.g.link(f"word_{w}", "is_a", "thing", 4.0, 4.0, "told")
            unknown = []
        if not asking and unknown:
            return self._learn_word(text, toks, unknown)
        bare_coined = self._coined_in(toks)
        if not asking and bare_coined and first not in PRONOUNS and any(t in ("is", "are") for t in toks):
            rest = [t for t in toks if self.coined.get(t) != bare_coined
                    and self.coined.get(t[:-1]) != bare_coined]
            learned = self._place(bare_coined, rest)
            if learned:
                self.last_thing = bare_coined
                return Meaning("tell", "kind_of", bare_coined, learned=learned)
        if asking and unknown:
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
    def _learn_word(self, text: str, toks: List[str], unknown: List[str]) -> Meaning:
        """'A blicket is a glass jug', 'a blicket is a kind of cup made of glass', 'it is
        made of clay', 'I dropped my zorp and it shattered'. The new word is placed by
        what the sentence says about it, and the sentence's other words are read as usual."""
        g = self.g
        new = unknown[0]
        i = toks.index(new) if new in toks else 0
        single = bool(i) and toks[i - 1] in ("a", "an")      # 'a tipus' is one tipus
        stem = new[:-1] if new.endswith("s") and len(new) > 4 and not single else new
        concept = f"word_{stem}"
        rest = [t for t in toks if t != new]
        if any(t in ("is", "are") for t in toks):
            for w in unknown[1:]:                       # 'a ferrin is a hat': hat is new too
                if w in rest and " " not in w:
                    self._coin(w, f"word_{w}", [])
                    g.link(f"word_{w}", "is_a", "thing", 4.0, 4.0, "told")
        reading = self.conv.read(" ".join(rest))
        kinds, mats = self._kinds_and_stuff(rest)
        is_def = any(t in ("is", "are") for t in toks) and (kinds or mats)
        if not is_def and not reading.roles.get("act"):
            if any(t in ("a", "an", "my", "the", "some") for t in toks):
                self._coin(stem, concept, [])
                g.link(concept, "is_a", "thing", 4.0, 4.0, "told")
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
        g.link(concept, "is_a", "thing", 4.0, 4.0, "told")
        return m

    def _scenery(self, w: str, toks: List[str]) -> bool:
        i = toks.index(w) if w in toks else -1
        before = [t for t in toks[max(0, i - 2):i] if t not in ("a", "an", "the", "my", "your")]
        return bool(before) and before[-1] in ("on", "off", "in", "at", "into", "onto", "from",
                                               "against", "under", "near", "by")

    def _coin(self, stem: str, concept: str, kinds: List[str]) -> None:
        g = self.g
        fams = set()
        for k in kinds[:1]:
            fams |= set(g.concepts[k].families)
        g.add(concept, families=fams or {"Existence"},
              sort=g.concepts[kinds[0]].sort if kinds else "thing")
        if concept not in g.home:
            g.home[concept] = g.home.get(kinds[0], "Existence") if kinds else "Existence"
        if concept not in g.lexicon[stem]:
            g.lexicon[stem].append(concept)
            g.words[concept].append(stem)
        self.coined[stem] = concept

    def _kinds_and_stuff(self, toks: List[str]) -> Tuple[List[str], List[str]]:
        """The kinds and the materials a sentence names ('a glass cup' names both)."""
        g = self.g
        reading = self.conv.read(" ".join(toks))
        lit = [c for ss in reading.senses.values() for c in ss]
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
        for k in kinds[:1]:
            if k != concept:
                self.g.link(concept, "is_a", k, 4.0, 4.0, "told")
                learned.append((concept, "is_a", k))
        for mm in mats[:1]:
            self.g.link(concept, "made_of", mm, 4.0, 4.0, "told")
            learned.append((concept, "made_of", mm))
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
        force = g.dim(act, "force")
        g.link(thing, "breaks_under", act, 1.0 if broke else 0.0, 1.0, "experience")
        learned = [(thing, "breaks_under" if broke else "holds_under", act)]
        own = g.concepts[thing].dims
        if force is not None and g.dim(thing, "resistance") is None:
            own["resistance"] = round(max(0.05, force - 0.15) if broke else min(1.0, force + 0.2), 2)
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
        if not act:
            for c in every:
                causes = [e.src for e in g.incoming(c, "causes")
                          if g.dim(e.src, "force") is not None and is_under(g, e.src, "act")]
                if causes:
                    act = causes[0]
                    break
        if act and not outcome and any(is_under(g, c, "break_apart") for c in every):
            outcome = next(c for c in every if is_under(g, c, "break_apart"))
        if act and not outcome and any(c == "fear" or is_under(g, c, "fear") for c in every):
            outcome = "break_apart"                     # 'should I worry if...': will it be harmed
        if act:
            act = self._tempered(act, toks)
        if act and not outcome and self.last_answer is not None \
                and self.last_answer.kind in ("breaks", "quality") and thing == self.last_thing:
            outcome = "break_apart"                     # carrying on the same talk
        if act and not outcome:
            # in a question the verb comes after its subject ('will it crack'), so look at
            # every sense of the words, not only the one the sentence first favoured
            outcome = next((c for t in toks for c in self.conv.lookup(t)
                            if is_under(g, c, "break_apart")), None)
        if act and outcome and is_under(g, outcome, "break_apart"):
            m = self._breaks(thing, act)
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
        quals = [c for c in lit if g.concepts[c].sort == "quality" and c not in ("possible", "likely")
                 and (c in g.defs or g.incoming(c, "has_property") or g.incoming(c, "requires"))]
        # every sense of the words, so 'fragile' reaches the defined quality too
        quals += [c for t in toks for c in self.conv.lookup(t) if c in g.defs and c not in quals]
        quals.sort(key=lambda c: c not in g.defs)
        if quals:
            return self._quality(thing, quals[0])
        if later:
            return self._function(thing, later[0])
        return Meaning("gap", thing=thing)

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
                    g.add(name, families=set(g.concepts[act].families),
                          dims={"force": round(min(1.0, force * TEMPER[toks[i - 1]]), 3)},
                          sort=g.concepts[act].sort)
                    g.home[name] = g.home.get(act, "Existence")
                    g.link(name, "is_a", act, 4.0, 4.0, "told")
                    g.words[name].append(f"{toks[i - 1]} {t}")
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
            for e in lived[:1]:                 # what it went through before
                reasons.append((thing, "breaks_under" if e.f >= 0.5 else "holds_under", e.dst))
            force, res = g.dim(act, "force"), g.dim(thing, "resistance")
            if force is not None and res is not None:
                reasons.append((act, "too_much_for" if force > res else "not_enough_for", thing))
        return Meaning("ask", "breaks", thing, act, a.yes, a.strength, a.method, reasons)

    def _quality(self, thing: str, qual: str) -> Meaning:
        a = self._solve(Question("inherit", thing, "has_property", qual))
        if a is None:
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
            if m.thing and m.kind:
                return f"I don't know enough about {self.np(m.thing)} to say. What is it made of?"
            return "I'm not sure what you mean. Can you tell me more?"
        if m.act == "unclear":
            return "I'm not sure what you mean. Can you tell me more?"
        if m.act == "tell":
            kind = next(iter(self._parents(m.thing)), None)
            mats = [e.dst for e in g.edges(m.thing, "made_of")]
            mat = mats[0] if mats else None
            desc = self.word(kind) if kind else "thing"
            if mat:
                desc = f"{self.word(mat)} {desc}"
            return f"Got it: {self.np(m.thing)} is {_article(desc)} {desc}."
        if m.act == "report":
            verb = self.word(m.other)
            if g.concepts[m.other].sort == "act":
                when = f"when it is {_past(verb)}" if m.yes else f"being {_past(verb)}"
            else:
                when = f"under {self.np(m.other)}" if m.yes else self.np(m.other)
            if m.yes:
                return f"Oh no. So {self.np(m.thing, True)} breaks {when}. I'll remember that."
            return f"Good. So {self.np(m.thing, True)} can take {when}. I'll remember that."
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
            main = f"{yes}, {subj} {modal} {m.said_as.get('outcome', 'break')} {cond}"
        elif m.kind == "quality":
            q = self.word(m.other)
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
            if m.act == "tell" and said and ms[-2].act == "tell" and ms[-2].thing == m.thing:
                said[-1] = line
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
