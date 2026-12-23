"""Reading a plain statement into the facts it states, for lessons and for talk alike.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 17: fixes should "attack the broader scope of the problem", "No shortcuts".
The classroom had grown a careful reader of statements ('a kitten is small', 'a cup is
used for holding water', 'a bike has wheels'), while talk's own reading could not learn
the same sentence from its owner ('a kitten is small' came back unclear). There should be
one reader. This is it: the Classroom reads lessons with it on a scratch map, and
Language reads what its owner tells it with it on the live map, when its own reading
finds nothing to learn.

How it reads (each step researched, see the classroom's notes):
  - a statement's shape says the relation (Hearst-style lexical patterns: 'X is made of
    Y', 'X is used for Y', 'X has Y', 'X is Y');
  - each side's words are looked up by their own senses first; a word that only shares
    a line of the starting map gets a sense of its own (Language.own_senses);
  - a word the map lacks is placed through the word pack only along a close path
    (Grounding.close: Hirst and St-Onge, Budanitsky and Hirst), or coined the way talk
    coins words, and the shape read again with it.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

# kinds too broad to draw a rule about from a lesson
BROAD = {"thing", "entity", "artifact", "abstract_thing", "object", "living_thing", "tool",
         "substance", "material", "event", "agent", "person", "place", "piece", "part"}

ARTICLES = {"a", "an", "the", "some", "any", "all", "every", "most", "many"}
PRONOUNS = {"i", "you", "me", "it", "they", "them", "we", "us", "he", "she", "him", "her",
            "this", "that", "these", "those", "one", "something", "someone"}
NOT = re.compile(r"\b(not|never|no longer|isn't|aren't|can't|cannot|doesn't|don't)\b")
# statement shapes, read in order; X and Y are noun phrases, Q a list of qualities
SHAPES = [
    (re.compile(r"^(?P<x>.+?) (?:is|are) (?:not )?(?:made of|made from|built from|built of) (?P<y>.+)$"), "made_of"),
    (re.compile(r"^(?P<x>.+?) (?:is|are) (?:not )?(?:used for|good for|for) (?P<y>.+)$"), "used_for"),
    (re.compile(r"^(?P<x>.+?) (?:is|are) (?:not )?part of (?P<y>.+)$"), "part_of"),
    (re.compile(r"^(?P<x>.+?) (?:is|are) (?:not )?(?:the )?opposite of (?P<y>.+)$"), "opposite_of"),
    (re.compile(r"^(?P<x>.+?) (?:is|are) (?:not )?(?:similar to|like) (?P<y>.+)$"), "similar_to"),
    (re.compile(r"^(?P<x>.+?) (?:has|have|has no|have no) (?P<y>.+)$"), "has_part"),
    (re.compile(r"^(?P<x>.+?) (?:can|cannot|can't|can not) be (?P<y>.+)$"), "can_be"),
    (re.compile(r"^(?P<x>.+?) (?:can|cannot|can't|can not) (?P<y>.+)$"), "capable_of"),
    (re.compile(r"^(?P<x>.+?) (?:needs?|need|requires?|doesn't need|don't need) (?P<y>.+)$"), "needs"),
    (re.compile(r"^(?P<x>.+?) (?:causes?|leads? to) (?P<y>.+)$"), "causes"),
    (re.compile(r"^(?P<x>.+?) (?:is|are) (?:not )?(?:a kind of|a type of|kinds of|types of|a sort of|an? |)(?P<y>.+)$"), "is"),
]


class StatementReader:
    """Reads one statement on a language map S into (subject, relation, object, yes)."""

    def _statement(self, S, text: str, coined: List[list]) -> List[Tuple[str, str, str, bool]]:
        """One statement read on the scratch map: the facts it states, or [] if it could
        not be read. A word the map does not know is learned the way talk teaches it."""
        S._hops_used = 0
        low = re.sub(r"\s+", " ", text.strip().lower().rstrip(".!;")).strip()
        low = re.sub(r"[\"()\[\]]", "", low)
        if not low or low.endswith("?") or len(low.split()) > 25:
            return []
        neg = bool(NOT.search(low))
        flat = NOT.sub("", low).replace("  ", " ").strip()
        flat = re.sub(r"\b(do|does)\b ", "", flat)
        for pat, rel in SHAPES:
            m = pat.match(flat if rel not in ("can_be", "capable_of", "needs") else low)
            if not m:
                continue
            x, y = m.group("x").strip(), m.group("y").strip()
            if rel in ("can_be", "capable_of", "needs"):
                neg = bool(re.search(r"cannot|can't|can not|doesn't|don't", low[: m.end("x") + 12]))
                x = NOT.sub("", x).strip()
            if rel in ("opposite_of", "similar_to"):   # 'hot is the opposite of cold'
                qa, qb = self._quality(S, x), self._quality(S, y)
                if qa and qb and qa != qb:
                    return [(qa, rel, qb, not neg)]
            subjects = self._things(S, x)
            shaped = self._shaped(S, rel, subjects, x, y, low, neg) if subjects else []
            if shaped:
                return shaped
            # a word the map lacks, on either side: talk's reading coins it the way talk
            # learns words, and the statement's shape is read again with it, so 'a hug is
            # warm' keeps the warmth and a second read gets what the first did
            got = self._by_talk(S, text, coined)
            again = self._things(S, x)
            shaped = self._shaped(S, rel, again, x, y, low, neg) if again else []
            if not shaped:
                return got
            # the statement's own shape is what it says; of talk's looser reading keep only
            # what the shape didn't say and that says it the same way ('a kitten is a kind
            # of cat' is not also 'a kitten is not a young')
            # of talk's looser reading keep only what says the same kind of thing the shape
            # does ('is' says what a thing is or is like), the same way round, and not
            # already said ('a kitten is a kind of cat' is not also 'a kitten is not a
            # young'; 'a greeting is used for starting a talk' is not 'a greeting is talking')
            kinds = {"is": ("is_a", "has_property")}.get(rel, (rel,))
            said = {(f[0], f[1]) for f in shaped} | {(f[0], f[2]) for f in shaped}
            return [f for f in got if f[2] not in BROAD and f[3] == (not neg) and f[1] in kinds
                    and (f[0], f[1]) not in said and (f[0], f[2]) not in said] + shaped
        return []

    def _by_talk(self, S, text: str, coined: List[list]) -> List[Tuple[str, str, str, bool]]:
        n = len(S.journal)
        try:
            S.hear(text)
        except Exception:
            return []
        S.pending, S.pending_report = None, False
        ops = S.journal[n:]
        coined.extend(ops)
        return [(op[1], op[2], op[3], op[4] >= op[5] / 2) for op in ops
                if op[0] == "link" and op[6] == "told"]

    def _shaped(self, S, rel: str, subjects: List[str], x: str, y: str, low: str,
                neg: bool) -> List[Tuple[str, str, str, bool]]:
        """The facts a statement of this shape states, its subject known on the map."""
        subj = subjects[0]
        if rel == "has_part":                           # 'a bike has wheels': wheel part_of bike
            neg = neg or bool(re.search(r"\bhave no\b|\bhas no\b", low))
            parts = [self._thing(S, p) for p in re.split(r",| and ", y)]
            return [(pt, "part_of", subj, not neg) for pt in parts if pt and pt != subj]
        if True:
            if rel == "is":
                qs = [q.strip() for q in re.split(r",| and | or ", y) if q.strip()]
                quals = [self._quality(S, q) for q in qs]
                if quals and all(quals):
                    subj = self._pick(S.g, subjects, "has_property", quals[0])
                    return [(subj, "has_property", q, not neg) for q in quals]
                kind = self._thing(S, y)
                if kind is not None and kind != subj:
                    return [(subj, "is_a", kind, not neg)]
                return []
            if rel == "made_of":
                mats = [self._thing(S, p, under="material") for p in re.split(r",| and ", y)]
                mats = [mt for mt in mats if mt]
                if mats:
                    subj = self._pick(S.g, subjects, rel, mats[0])
                return [(subj, rel, mt, not neg) for mt in mats]
            if rel == "used_for":
                p = self._purpose(S, y) or self._far(S, y)
                return [(subj, rel, p, not neg)] if p and p != subj else []
            if rel in ("can_be", "capable_of"):
                act = self._act(S, y) or (self._quality(S, y) if rel == "can_be" else None)
                return [(subj, rel, act, not neg)] if act else []
            other = self._far(S, y)
            return [(subj, rel, other, not neg)] if other and other != subj else []
        return []

    def _far(self, S, phrase: str) -> Optional[str]:
        """The far side of 'needs', 'causes' and the like: the word's own senses on the map,
        of any sort, before any guess ('care' is the act of caring, not a handle)."""
        g = S.g
        senses = self._senses(S, phrase)
        for c in senses:
            if g.concepts[c].sort in ("thing", "abstract", "agent", "place", "event", "act",
                                      "state", "time"):
                return c
        # what a thing needs or causes is a thing or a doing before it is a quality ('a
        # plant needs light' is the light, not lightness)
        found = self._thing(S, phrase) or self._act(S, phrase)
        if found:
            return found
        quals = [c for c in senses if g.concepts[c].sort == "quality"]
        words = [w for w in re.findall(r"[a-z]+", phrase.lower()) if w not in ARTICLES]
        if quals and len(words) == 1 and "n" in S.grounder._pos(words[0]):
            return self._noun_sense(S, words[0])
        return quals[0] if quals else None

    def _noun_sense(self, S, word: str) -> str:
        """A word the map knows only as a describing word, used as a thing ('a plant
        needs light'): the thing gets a sense of its own, placed by the pack's kind lines
        where they reach the map, else as a thing."""
        g = S.g
        lem = S.grounder.lemma(word)
        mine = f"word_{lem}" if f"word_{lem}" not in g.concepts or \
            g.concepts[f"word_{lem}"].sort != "quality" else f"word_{lem}_thing"
        if mine in g.concepts:
            return mine
        fits = lambda c: g.concepts[c].sort in ("thing", "abstract") and c != "thing"
        hits = [h for h in S.grounder.grounds(lem, fits, depth=3, pos="n", only="kind")
                if not h.flipped and h.path]
        parent = hits[0].concept if hits else "thing"
        n = len(S.journal)
        S._add(mine, set(g.concepts[parent].families) or {"Existence"}, {},
               g.concepts[parent].sort, g.home.get(parent, "Existence"))
        S._name(lem, mine, coined=False, how=f"{word} (the thing, a sense of its own)")
        S._link(mine, "is_a", parent, 1.0, 1.0, "pack")
        sink = getattr(S, "_coined_sink", None)
        if sink is not None:
            sink.extend(S.journal[n:])
        return mine

    # ------------------------------------------------------------------ words to concepts
    def _senses(self, S, phrase: str) -> List[str]:
        words = [w for w in re.findall(r"[a-z][a-z'_-]*", phrase.lower()) if w not in ARTICLES]
        if not words:
            return []
        if "of" in words[1:-1]:                         # 'a pool of water' is a pool
            words = words[:words.index("of", 1)]
        lex = S.g.lexicon
        cands = [" ".join(words), "_".join(words)]
        # 'a red ball' is a ball; 'thank you' is not 'you': the last word stands for the
        # phrase only when it heads it and the words before it describe it
        if len(words) == 1 or (words[-1] not in PRONOUNS
                               and not any(w in PRONOUNS for w in words[:-1])):
            cands.append(words[-1])
        else:                                           # 'a thank you': the thanking
            own = [w for w in words if w not in PRONOUNS]
            if own and own != words:
                cands.append(" ".join(own))
        for cand in cands:
            base = S.grounder.lemma(cand) if " " not in cand and "_" not in cand else cand
            for form in (cand, cand[:-1] if cand.endswith("s") else cand,
                         cand[:-2] if cand.endswith("es") else cand, base):
                if lex.get(form):
                    return self._own_senses(S, form, S.conv.lookup(form))
                if form in S.g.concepts:
                    return [form]
        return []

    def _own_senses(self, S, word: str, senses: List[str]) -> List[str]:
        """A word's senses, each its own: the language's own step (Language.own_senses),
        which talk takes too. What it adds to the scratch map is kept with the lesson."""
        n = len(S.journal)
        out = S.own_senses(word, senses)
        sink = getattr(S, "_coined_sink", None)
        if sink is not None and len(S.journal) > n:
            sink.extend(S.journal[n:])
        return out

    def _things(self, S, phrase: str, under: str = "") -> List[str]:
        from engine.convergence import is_under
        g = S.g
        return [c for c in self._senses(S, phrase)
                if g.concepts[c].sort in ("thing", "abstract", "agent", "place", "event")
                and (not under or is_under(g, c, under))]

    def _thing(self, S, phrase: str, under: str = "") -> Optional[str]:
        """A thing named on the far side of a statement; a word the map lacks is placed
        by way of the word pack ('brass' -> metal), the way talk places it."""
        ss = self._things(S, phrase, under)
        if ss:
            return ss[0]
        from engine.convergence import is_under
        g = S.g
        fits = lambda c: g.concepts[c].sort in ("thing", "abstract") and \
            (not under or is_under(g, c, under))
        return self._grounded(S, phrase, fits, pos="n")

    @staticmethod
    def _grounded(S, phrase: str, fits, pos: Optional[str] = None) -> Optional[str]:
        """A word the map lacks, placed by way of the word pack, the way Hirst and St-Onge
        relate words by short paths: only a path that keeps to the word's own part of
        speech counts ('care' the noun is not 'handle' the noun), and only a close path
        (see Grounding.close: one sideways step at most, two steps in all). Anything
        farther is no reading at all, and talk's reading learns the word as new.
        How far it went is kept, so a fact resting on it starts less sure."""
        words = [w for w in re.findall(r"[a-z]+", phrase.lower()) if w not in ARTICLES]
        if not words:
            return None
        try:
            hits = S.grounder.grounds(words[-1], fits, depth=2, pos=pos)
        except Exception:
            return None
        for h in hits:
            if not h.flipped and h.close():
                S._hops_used = max(getattr(S, "_hops_used", 0), len(h.path))
                return h.concept
        return None

    @staticmethod
    def _pick(g, subjects: List[str], r: str, o: str) -> str:
        """Of a word's senses, the one the map already has a view on for this fact
        ('glass is brittle': the material, not the drinking glass)."""
        from engine.agora_classroom import view
        for c in subjects:
            if view(g, c, r, o) is not None:
                return c
        return subjects[0]

    def _quality(self, S, phrase: str) -> Optional[str]:
        g = S.g
        ok = lambda c: g.concepts[c].sort in ("quality", "state") or g.home.get(c) == "Properties"
        ss = [c for c in self._senses(S, phrase) if ok(c)]
        if ss:
            # the sense the word names most nearly ('warm': hot before insulating)
            rank = lambda c: (g.words.get(c, []).index(phrase)
                              if phrase in g.words.get(c, []) else 99)
            return min(ss, key=lambda c: (rank(c), ss.index(c)))
        if len(phrase.split()) == 1 and not self._senses(S, phrase):
            return self._grounded(S, phrase, ok, pos="a")  # 'squishy' -> soft
        return None

    def _act(self, S, phrase: str) -> Optional[str]:
        g = S.g
        w = phrase.split()[0] if phrase.split() else phrase
        for form in (w, re.sub(r"(ing|ed|s)$", "", w), re.sub(r"(ing|ed)$", "e", w)):
            ss = [c for c in g.lexicon.get(form, []) if g.concepts[c].sort == "act"]
            if ss:
                return ss[0]
        return None

    def _purpose(self, S, phrase: str) -> Optional[str]:
        from engine.convergence import is_under
        g = S.g
        words = [w for w in re.findall(r"[a-z]+", phrase.lower()) if w not in ARTICLES]
        joined = "_".join(words)
        if joined in g.concepts and is_under(g, joined, "purpose"):
            return joined
        cands = [c for c in g.concepts if is_under(g, c, "purpose")]
        for c in cands:                                 # 'holding liquids' -> hold_liquid
            parts = c.split("_")
            if all(any(w.startswith(p[:4]) for w in words) for p in parts):
                return c
        return self._act(S, phrase)

