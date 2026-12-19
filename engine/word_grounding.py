#!/usr/bin/env python3
"""
Agora word grounding: reaching words that are not on the map yet
==================================================================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 11: "that is where the base level of knowledge is suppose to help. Also if
its reasoning like we want it should be able to infer about a words meaning hence the
map right". The map knows 1,845 words; the general knowledge pack Agora is born with
(engine/data/general_knowledge.json, from WordNet) knows 16,524, each with a short
meaning, words like it, opposites and what it is a kind of. This joins the two, in
three ways, each a method others have used before us:

  1. Spreading out through the pack (WordNet relation walks, as in Budanitsky and
     Hirst's path-based word relatedness): from an unknown word, follow its synonyms,
     the words that list it as a synonym, what it is a kind of, and its opposites, until
     a word on the map is reached. An opposite flips the meaning on the way, so
     "survive" reaches "collapse" through "succumb" and comes back as its opposite.
  2. The slot decides (selectional restrictions, Katz and Fodor; Resnik): a word is
     only grounded to a concept that fits the place it stands in the sentence. In
     "could it survive a betrayal" the word stands where the outcome goes, so only
     outcomes count: breaking, or holding.
  3. Meanings that overlap (the Lesk algorithm, 1986): when a phrase like "keep my head
     safe" names no purpose on the map, each purpose and quality is scored by how much
     the meanings of the person's words share with the meanings of its own words.

The pack is a guide to the map, not a store of answers: what comes back is always a
concept on the map, with the path that led there, so Agora can say how it knew.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from engine.agora_knowledge import GeneralKnowledge
from engine.concept_graph import ConceptGraph
from engine.convergence import Converger, is_under

# Past forms the pack lists as words of their own ('fell' is also 'to fell a tree').
IRREGULAR_BASE = {"fell": "fall", "broke": "break", "knew": "know", "threw": "throw",
                  "hit": "hit", "held": "hold", "kept": "keep", "took": "take", "wore": "wear",
                  "sat": "sit", "ran": "run", "went": "go", "came": "come", "gave": "give",
                  "stood": "stand", "bore": "bear", "tore": "tear", "shook": "shake",
                  "struck": "strike", "bent": "bend", "spilt": "spill", "froze": "freeze"}

# Words too common in meanings to say anything about overlap.
_GLOSS_STOP = frozenset("""
a an the of or and to in on at for with by from as is be that this which who what
something someone one ones its it their his her your our used use being having
make made do does done not no very more most much many some any other such
way thing things kind sort part state act activity quality person people
""".split())


@dataclass
class Grounding:
    word: str
    concept: str
    path: List[str] = field(default_factory=list)   # ['opposite:succumb', 'like:collapse']
    flipped: bool = False                            # reached through an odd number of opposites

    def how(self) -> str:
        return " -> ".join([self.word] + [p.split(":", 1)[1] for p in self.path])

    def close(self) -> bool:
        """Near enough to trust as the word's meaning. Hirst and St-Onge allowed a
        relation path to turn sideways only once, and Budanitsky and Hirst found the
        is-a line the most reliable: a chain of like-words wanders ('polite' -> refined
        -> polished -> smooth; 'rude' -> raw -> unfair). So at most one step to a like
        or opposite word, and at most two steps in all (Sir, Dec 17: lessons and talk
        were learning junk meanings from such chains)."""
        sideways = sum(1 for p in self.path if p.startswith(("like:", "opposite:")))
        return sideways <= 1 and len(self.path) <= 2


class WordGrounder:
    """Finds where a word the map lacks belongs on the map, by way of the word pack."""

    def __init__(self, g: ConceptGraph, conv: Converger, pack: Optional[GeneralKnowledge] = None):
        self.g = g
        self.conv = conv
        self.pack = pack or GeneralKnowledge.shared()
        self._listed_by: Dict[str, Set[str]] = defaultdict(set)
        for w, e in self.pack.words.items():
            for s in self._senses(e):
                for y in s[2]:
                    self._listed_by[y].add(w)

    # ------------------------------------------------------------------ the pack
    @staticmethod
    def _senses(e: list) -> List[list]:
        out = [e[:5]] if len(e) >= 5 else []
        if len(e) > 5 and isinstance(e[5], list):
            out.append((list(e[5]) + [[], [], [], [], []])[:5])
        return out

    def lemma(self, word: str) -> str:
        word = IRREGULAR_BASE.get(word, word)
        if word in self.pack.words:
            return word
        if word in self.pack.forms:
            return self.pack.forms[word]
        for end, rep in (("ies", "y"), ("es", ""), ("s", ""), ("ied", "y"), ("ed", "e"),
                         ("ed", ""), ("ing", "e"), ("ing", "")):
            if word.endswith(end) and len(word) > len(end) + 2:
                base = word[: -len(end)] + rep
                if base in self.pack.words:
                    return base
                if base[-1:] == base[-2:-1] and base[:-1] in self.pack.words:
                    return base[:-1]
        return word

    def in_pack(self, word: str) -> bool:
        return self.lemma(word) in self.pack.words

    def gloss(self, word: str) -> str:
        e = self.pack.entry(self.lemma(word))
        return " ".join(s[1] for s in self._senses(e)) if e else ""

    def _pos(self, w: str) -> Set[str]:
        e = self.pack.entry(self.lemma(w))
        return {s[0] for s in self._senses(e)} if e else set()

    def _neighbours(self, w: str, pos: Optional[str] = None,
                    only: Optional[str] = None) -> Iterable[Tuple[str, str, bool]]:
        """One step out in the pack. With pos, only the senses of that part of speech are
        followed, and only words that can be that part of speech are stepped to, so a
        verb is not walked into a noun that happens to share its spelling."""
        e = self.pack.entry(self.lemma(w))
        ok = lambda y: pos is None or pos in self._pos(y)
        if e:
            for s in self._senses(e):
                if pos is not None and s[0] != pos:
                    continue
                for y in s[2]:
                    if ok(y) and only is None:
                        yield y, "like", False
                for y in s[4]:
                    if ok(y):
                        yield y, "kind", False
                for y in s[3]:
                    if ok(y) and only is None:
                        yield y, "opposite", True
        if only is not None:
            return
        for y in sorted(self._listed_by.get(self.lemma(w), ())):
            if ok(y):
                yield y, "like", False

    # ------------------------------------------------------------------ grounding
    def grounds(self, word: str, fits: Callable[[str], bool], depth: int = 4,
                pos: Optional[str] = None, only: Optional[str] = None) -> List[Grounding]:
        """Every concept on the map that fits the slot and can be reached from the word
        through the pack within depth steps, nearest first. The word's own map senses,
        when they fit, are the whole answer."""
        own = [c for c in self.conv.lookup(word) if fits(c)]
        if own:
            return [Grounding(word, own[0])]
        base = IRREGULAR_BASE.get(word)
        if base:
            own = [c for c in self.conv.lookup(base) if fits(c)]
            if own:
                return [Grounding(word, own[0], [f"form:{base}"])]
        start = self.lemma(word)
        if start not in self.pack.words:
            return []
        hits: List[Grounding] = []
        seen = {start, word}
        frontier: List[Tuple[str, List[str], bool]] = [(start, [], False)]
        for _ in range(depth):
            nxt = []
            for x, path, flip in frontier:
                for y, how, flips in self._neighbours(x, pos, only):
                    if y in seen:
                        continue
                    seen.add(y)
                    step = path + [f"{how}:{y}"]
                    for c in self.conv.lookup(y):
                        if fits(c):
                            hits.append(Grounding(word, c, step, flip ^ flips))
                            break
                    else:
                        nxt.append((y, step, flip ^ flips))
            frontier = nxt
        return hits

    def is_kind_of(self, word: str, others: Iterable[str], depth: int = 3,
                   pos: Optional[str] = None) -> bool:
        """Whether the pack's kind lines alone lead from word to one of others ('a baby'
        to 'child', 'a kettle' to 'pot'); like-words don't count, since a pencil is
        like a pen without being one."""
        want = {self.lemma(o) for o in others if o} | {o for o in others if o}
        frontier, seen = [self.lemma(word)], {self.lemma(word)}
        for _ in range(depth):
            nxt = []
            for x in frontier:
                for y, _, _ in self._neighbours(x, pos, only="kind"):
                    if y in want:
                        return True
                    if y not in seen:
                        seen.add(y)
                        nxt.append(y)
            frontier = nxt
        return False

    def _lines(self, word: str, pos: Optional[str], col: int) -> Set[str]:
        e = self.pack.entry(self.lemma(word))
        out: Set[str] = set()
        for sn in (self._senses(e) if e else []):
            if pos is None or sn[0] == pos:
                out |= set(sn[col])
        return out

    def opposed_words(self, word: str, pos: Optional[str] = "a") -> Set[str]:
        """The words opposite to this one, directly or through a like-word on either
        side, the way WordNet's adjective clusters hold them (Gross and Miller 1990:
        'big' is opposite 'little' directly, and 'small' through little's like-words)."""
        likes = lambda w: self._lines(w, pos, 2)
        opp = lambda w: self._lines(w, pos, 3)
        near = {word} | likes(word)
        far: Set[str] = set()
        for w in near:
            far |= opp(w)
        out = set(far)
        for w in far:
            out |= likes(w)
        return out - near

    def ground(self, word: str, fits: Callable[[str], bool], depth: int = 4,
               pos: Optional[str] = None, close: bool = False) -> Optional[Grounding]:
        hits = self.grounds(word, fits, depth, pos)
        if close:
            hits = [h for h in hits if h.close()]
        return hits[0] if hits else None

    def pole(self, word: str, poles: Dict[str, Callable[[str], bool]], depth: int = 4,
             pos: Optional[str] = "v", _top: bool = True) -> Optional[Tuple[str, Grounding]]:
        """Which of two opposite ends a word sits nearer to ('survive': holding, not
        breaking). Each path the pack offers votes, nearer paths louder; a path through
        an opposite votes for the other end. A close vote gives nothing."""
        names = list(poles)
        either = lambda c: any(f(c) for f in poles.values())
        votes = {n: 0.0 for n in names}
        best: Dict[str, Grounding] = {}
        for h in self.grounds(word, either, depth, pos):
            end = next(n for n in names if poles[n](h.concept))
            if h.flipped and len(names) == 2:
                end = names[1 - names.index(end)]
            w = 1.0 / (1 + len(h.path))
            votes[end] += w
            if end not in best or len(h.path) < len(best[end].path):
                best[end] = h
        ranked = sorted(names, key=lambda n: -votes[n])
        if not votes[ranked[0]] or votes[ranked[0]] < 1.5 * votes[ranked[1]]:
            return self._pole_by_synonyms(word, poles, depth, pos) if _top else None
        return ranked[0], best[ranked[0]]

    def _pole_by_synonyms(self, word, poles, depth, pos):
        """No clear answer from the word's own paths: ask the words listed alongside it
        ('endure' sits with 'survive', 'persist' and 'suffer') and let them vote, as Hu and
        Liu (2004) grew a word's leaning from its WordNet synonyms. Each neighbour's own
        answer counts once; a clear majority decides."""
        lem = self.lemma(word)
        e = self.pack.entry(lem) if self.pack else None
        near = set(self._listed_by.get(lem, set()))
        for sense in self._senses(e) if e else []:
            if pos is None or sense[0] == pos:
                near |= set(sense[2])
        votes: Dict[str, List[Tuple[str, Grounding]]] = {}
        for n in sorted(near - {lem}):
            r = self.pole(n, poles, depth, pos, _top=False)
            if r is not None:
                votes.setdefault(r[0], []).append((n, r[1]))
        if not votes:
            return None
        ranked = sorted(votes, key=lambda k: -len(votes[k]))
        if len(ranked) > 1 and len(votes[ranked[0]]) < 2 * len(votes[ranked[1]]):
            return None
        n, gr = votes[ranked[0]][0]
        return ranked[0], Grounding(word, gr.concept, [f"like:{n}"] + gr.path, gr.flipped)

    def kind_for(self, word: str) -> Optional[Grounding]:
        """For a noun the map lacks: the nearest thing on the map it is a kind of, or
        like, walking the noun senses only ('jug' -> bottle, 'hat' -> lid -> ...).
        Materials, foods, purposes and qualities are not kinds."""
        g = self.g
        fits = lambda c: g.concepts[c].sort in ("thing", "abstract") and not is_under(g, c, "material") \
            and not is_under(g, c, "food") and not is_under(g, c, "purpose") \
            and not is_under(g, c, "quality_c")
        hits = self.grounds(word, fits, depth=4, pos="n", only="kind") \
            or self.grounds(word, fits, depth=2, pos="n")
        hits = [h for h in hits if not h.flipped]
        return hits[0] if hits else None

    # ------------------------------------------------------------------ overlap
    def _content(self, text: str) -> Set[str]:
        out = set()
        for t in text.lower().replace(",", " ").replace(";", " ").split():
            t = self.lemma(t.strip("()'\".:"))
            if len(t) > 2 and t not in _GLOSS_STOP:
                out.add(t)
        return out

    def _first_gloss(self, word: str) -> Set[str]:
        e = self.pack.entry(self.lemma(word))
        return self._content(e[1]) if e and len(e) > 1 else set()

    def _alike(self, word: str) -> Set[str]:
        e = self.pack.entry(self.lemma(word))
        out = {self.lemma(word)}
        if e:
            for s in self._senses(e):
                out |= {self.lemma(y) for y in s[2]}
        # a word the map already holds ('rainwater', placed as water) brings its concept's words
        for c in self.g.lexicon.get(word, []) + self.g.lexicon.get(self.lemma(word), []):
            for w in self.g.words.get(c, []):
                if " " not in w:
                    out.add(self.lemma(w))
        return out

    def compound_head(self, word: str) -> Optional[Tuple[str, str]]:
        """English joined words name their kind in the last part ('rainwater' is water,
        'teacup' is a cup): the right-hand head rule (Williams 1981). Returns the last part
        and the map concept it names, when the first part is a real word too."""
        w = word.lower()
        for k in range(3, len(w) - 2):
            first, last = w[:k], w[k:]
            if len(last) < 3:
                break
            senses = [c for c in self.g.lexicon.get(last, []) if c in self.g.concepts]
            known_first = bool(self.g.lexicon.get(first)) or self.in_pack(first)
            if senses and known_first:
                return last, senses[0]
        return None

    def overlap(self, words: List[str], candidates: Iterable[str]) -> Optional[Tuple[str, int, Dict[str, str]]]:
        """Simplified Lesk: each of the person's words that connects to a candidate adds
        to its score: two when the word (or a word like it) is one of the candidate's
        own words, one or two when the word's meaning and the meaning of one of the
        candidate's words share words. At least two words must connect; the best score
        must be three or more, with no tie."""
        words = [w for w in words if self.lemma(w) not in _GLOSS_STOP]
        scored = []
        for c in candidates:
            own = set(c.split("_"))
            for w in self.g.words.get(c, []):
                own |= {self.lemma(p) for p in w.split()}
            own -= _GLOSS_STOP
            own_gloss = set()
            for w in own:
                own_gloss |= self._first_gloss(w)
            why: Dict[str, str] = {}
            score = 0
            for w in words:
                same = self._alike(w) & own
                if same:
                    why[w] = self.lemma(w) if self.lemma(w) in same else sorted(same)[0]
                    score += 2                  # the word itself, or one like it
                    continue
                shared = self._first_gloss(w) & own_gloss
                if shared:
                    why[w] = "meaning:" + ",".join(sorted(shared))
                    score += min(2, len(shared))
                    continue
                # either way round: the person's word inside the candidate's meaning, or the
                # candidate's word inside the meaning of the person's word ('light' in
                # 'transparent: transmitting light')
                cross = (self._alike(w) & own_gloss) | (self._first_gloss(w) & own)
                if cross:
                    why[w] = "meaning:" + ",".join(sorted(cross))
                    score += 1
            enough = len(why) >= 2 or (len(words) == 1 and why and score >= 2)
            scored.append((score if enough else 0, c, why))
        scored.sort(key=lambda t: (-t[0], t[1]))
        need = 2 if len(words) == 1 else 3     # 'can I drink from it': one word, said outright
        if not scored or scored[0][0] < need:
            return None
        top = [t for t in scored if t[0] == scored[0][0]]
        if len(top) > 1:
            # first, the one that holds more of the person's own words as they said them
            # ('hold' itself, not 'keep', which is only like it)
            exact = lambda t: sum(1 for w, v in t[2].items() if v == self.lemma(w))
            most = max(exact(t) for t in top)
            if most and sum(1 for t in top if exact(t) == most) == 1:
                t = next(t for t in top if exact(t) == most)
                return t[1], t[0], t[2]
            # a tie goes to the candidate the last word (the object) names outright:
            # 'carry water' is about water, so holding liquid, not carrying things
            last = next((w for w in reversed(words) if w in top[0][2] or any(w in t[2] for t in top)), None)
            plain = [t for t in top if last and last in t[2] and not t[2][last].startswith("meaning:")]
            if len(plain) != 1:
                return None
            return plain[0][1], plain[0][0], plain[0][2]
        return scored[0][1], scored[0][0], scored[0][2]
