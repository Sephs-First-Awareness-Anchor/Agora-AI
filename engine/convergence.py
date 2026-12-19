"""Understanding by convergence: words light up the map, families meet, a reading forms.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Stage 3 of the Foundational Intelligence Architecture (directive section 7). A sentence's
words activate every concept they can name, in every family, instead of being forced
into one category. Activation spreads a little along the map's links; competing senses
of a word are settled by which one the rest of the sentence supports; and the concepts
that end up lit fill the roles of a small scene (who acts, on what, what might follow,
under what condition). The reading is then checked by asking the map's methods the
questions it raises: would that thing give way under that act?

This is a word-to-map reader, not yet a language system: stage 4 builds grammar,
reference and expression on top of it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from engine.concept_graph import ConceptGraph
from engine.concept_methods import Applicator, Answer, Blackboard, Question

_TOKEN = re.compile(r"[a-z]+(?:['-][a-z]+)*")
_SUFFIXES = (("ies", "y"), ("es", ""), ("s", ""), ("ied", "y"), ("ed", "e"), ("ed", ""),
             ("ing", "e"), ("ing", ""), ("'s", ""), ("ly", ""))
DETERMINERS = {"the", "a", "an", "this", "that", "these", "those", "my", "your", "his", "her",
               "its", "our", "their", "every", "each", "some"}
MODALS = {"will", "won't", "wont", "would", "wouldn't", "can", "can't", "cannot", "could",
          "couldn't", "might", "may", "must", "should", "shouldn't", "to", "did", "didn't",
          "does", "doesn't", "do", "don't", "not", "never"}
NEGATIONS = {"not", "no", "never", "won't", "wont", "can't", "cannot", "don't", "doesn't",
             "didn't", "isn't", "wouldn't", "couldn't", "shouldn't"}


def is_under(g: ConceptGraph, x: str, kind: str) -> bool:
    return x == kind or kind in g.ascend(x)


@dataclass
class Reading:
    text: str
    senses: Dict[str, List[str]] = field(default_factory=dict)      # word -> chosen concepts
    activation: Dict[str, float] = field(default_factory=dict)
    families: Dict[str, float] = field(default_factory=dict)
    roles: Dict[str, str] = field(default_factory=dict)
    negated: bool = False
    derived: List[Dict[str, object]] = field(default_factory=list)

    def active_families(self, floor: float = 0.25) -> List[str]:
        return sorted(f for f, a in self.families.items() if a >= floor)


class Converger:
    """Reads a sentence onto the map and checks what it implies."""

    def __init__(self, g: ConceptGraph, applicator: Optional[Applicator] = None):
        self.g = g
        self.app = applicator or Applicator()
        self.board = Blackboard(self.app)

    # ------------------------------------------------------------------ words to concepts
    def lookup(self, word: str) -> List[str]:
        lex = self.g.lexicon
        if word in lex:
            return self._own_first(word, lex[word])
        for end, rep in _SUFFIXES:
            if word.endswith(end) and len(word) > len(end) + 2:
                base = word[: -len(end)] + rep
                if base in lex:
                    return self._own_first(base, lex[base])
                if end in ("ed", "ing") and len(base) > 2 and base[-1] == base[-2]:
                    if base[:-1] in lex:            # dropped -> dropp -> drop
                        return self._own_first(base[:-1], lex[base[:-1]])
        return []

    def _own_first(self, word: str, senses) -> List[str]:
        """A word's own senses before the ones it only shares: 'food' is the food first
        and only then one of the words for edible; 'small', once it has a sense of its
        own, is that before it is one of the words for size."""
        words = self.g.words
        own = lambda c: c == word.replace(" ", "_") or c == f"word_{word.replace(' ', '_')}" \
            or (words.get(c) or [""])[0] in (word, word + "s", word + "es")
        cs = list(senses)
        return [c for c in cs if own(c)] + [c for c in cs if not own(c)]

    def words(self, text: str) -> List[Tuple[str, List[str]]]:
        """Longest phrases first (up to four words), then single words."""
        toks = _TOKEN.findall(text.lower())
        out, i = [], 0
        while i < len(toks):
            for n in (4, 3, 2, 1):
                phrase = " ".join(toks[i:i + n])
                if n > 1 and phrase not in self.g.lexicon:
                    continue
                out.append((phrase, self.lookup(phrase)))
                i += n
                break
        return out

    # ------------------------------------------------------------------ reading
    def read(self, text: str) -> Reading:
        g = self.g
        r = Reading(text)
        found = self.words(text)
        r.negated = any(w in NEGATIONS for w, _ in found)
        # after an article or a possessive, a word that names both a stuff and a thing names
        # the thing ('the glass' is a drinking glass; 'glass' alone, or 'glass bowl', the stuff)
        fixed = []
        for i, (w, senses) in enumerate(found):
            prev = found[i - 1][0] if i else ""
            nxt = found[i + 1][1] if i + 1 < len(found) else []
            modifies = any(is_under(g, s, "artifact") for s in nxt)   # 'a glass helmet'
            if prev in DETERMINERS and len(senses) > 1 and not modifies:
                things = [s for s in senses if not (is_under(g, s, "material") or is_under(g, s, "food"))]
                if things:
                    senses = things
            elif prev in MODALS and len(senses) > 1:
                # after 'won't', 'might', 'to': the word is something that happens or is done
                doings = [s for s in senses if g.concepts[s].sort in ("event", "act")]
                if doings:
                    senses = doings
            fixed.append((w, senses))
        found = fixed
        # a material word right before a made thing narrows it: 'steel bowl', 'paper umbrella'
        merged: List[Tuple[str, List[str]]] = []
        for w, senses in found:
            if merged and senses:
                pw, ps = merged[-1]
                mat = next((s for s in ps if is_under(g, s, "material") or is_under(g, s, "food")), None)
                head = next((s for s in senses if is_under(g, s, "artifact")), None)
                if mat and head:
                    merged[-1] = (f"{pw} {w}", [g.compose(head, mat)])
                    continue
            merged.append((w, senses))
        # every sense lights up; the sentence as a whole decides between rival senses
        lit: Dict[str, float] = {}
        for _, senses in merged:
            for s in senses:
                lit[s] = 1.0
        support = g.spread(lit, steps=2, decay=0.5)
        for w, senses in merged:
            if not senses:
                continue
            if len(senses) == 1:
                r.senses[w] = senses
                continue
            others = {s: 1.0 for ow, os_ in merged if ow != w for s in os_}
            ctx = g.spread(others, steps=2, decay=0.5)
            score = {s: ctx.get(s, 0.0) + sum(ctx.get(a, 0.0) * 0.5 for a in g.ascend(s)[:2])
                     for s in senses}
            best = max(senses, key=lambda s: (score[s], -senses.index(s)))
            keep = [best] + [s for s in senses if s != best and score[best] > 0
                             and score[s] >= 0.8 * score[best]
                             and g.home.get(s) != g.home.get(best)]
            r.senses[w] = keep
        chosen = {s: 1.0 for ss in r.senses.values() for s in ss}
        r.activation = g.spread(chosen, steps=1, decay=0.5)
        # families: each lit concept's own families, its kinds' (fading), and its links'
        for c, a in r.activation.items():
            if c not in g.concepts:
                continue
            for f in g.concepts[c].families:
                r.families[f] = max(r.families.get(f, 0.0), a)
            for depth, anc in enumerate(g.ascend(c)[:3], 1):
                for f in g.concepts[anc].families:
                    r.families[f] = max(r.families.get(f, 0.0), a * 0.6 ** depth)
        self._roles(r, merged)
        if "act" in r.roles and "outcome" in r.roles:
            # an act and what it leads to come in an order: the scene has a before and after
            r.roles["order"] = f"{r.roles['act']} before {r.roles['outcome']}"
            r.families["Time"] = max(r.families.get("Time", 0.0), 0.5)
        self._derive(r)
        return r

    def _roles(self, r: Reading, merged) -> None:
        """Fill a small scene from what lit up: who acts, what is done or suffered, on what,
        with what outcome, how likely, under what condition."""
        g = self.g
        order = [s for w, ss in merged for s in r.senses.get(w, [])]
        for s in order:
            if s == "referent":
                continue
            sort = g.concepts[s].sort
            if sort == "agent" and "agent" not in r.roles:
                r.roles["agent"] = s
            elif is_under(g, s, "change") and "outcome" not in r.roles:
                r.roles["outcome"] = s
            elif (is_under(g, s, "act") or is_under(g, s, "stress_c")) and s != "care_act" \
                    and "act" not in r.roles:
                r.roles["act"] = s
            elif s in ("possible", "unsure", "likely", "unlikely", "certain"):
                r.roles.setdefault("modality", s)
            elif is_under(g, s, "condition_c"):
                r.roles["condition"] = "if"
        # the thing: the first thing-like concept named (what 'it' points back to)
        for s in order:
            if g.concepts[s].sort in ("thing", "abstract", "state") and s != "referent" \
                    and not is_under(g, s, "purpose") and not is_under(g, s, "condition_c") \
                    and g.home.get(s) not in ("Logic", "Knowledge", "Possibility", "Quantity", "Time"):
                r.roles["thing"] = s
                break

    def _derive(self, r: Reading) -> None:
        """Ask the questions the reading raises and keep the answers with their routes."""
        thing, act, outcome = r.roles.get("thing"), r.roles.get("act"), r.roles.get("outcome")
        if thing and act and outcome and is_under(self.g, outcome, "break_apart"):
            q = Question("reading", thing, "breaks_under", act)
            a, path = self.board.solve(self.g, q, explore=False, cooperate=True, combine=False)
            heard = [(n, b.yes, round(b.strength, 2)) for n in self.app.methods
                     if (b := self.app.methods[n](self.g, q)) is not None and b.strength >= self.app.floor]
            if a is not None:
                r.derived.append({"question": f"{thing} breaks under {act}", "yes": a.yes,
                                  "strength": round(a.strength, 2), "by": a.method,
                                  "routes": heard, "certain": r.roles.get("modality") is None})
        if thing:
            # fragility is worked out, not looked up: susceptibility from what it is made of
            # against the stress it meets (Sir's directive, section 7)
            q = Question("reading", thing, "has_property", "fragile")
            a, _ = self.board.solve(self.g, q, explore=False, cooperate=True, combine=False)
            if a is not None:
                r.derived.append({"question": f"{thing} is fragile", "yes": a.yes,
                                  "strength": round(a.strength, 2), "by": a.method})
                if a.yes:
                    for f in self.g.concepts["fragile"].families:
                        r.families[f] = max(r.families.get(f, 0.0), 0.5)
        if act:
            follows = [c.edge.dst for c in self.g.intervene(act)]
            if follows:
                r.derived.append({"question": f"what {act} sets off", "follows": follows[:6]})
