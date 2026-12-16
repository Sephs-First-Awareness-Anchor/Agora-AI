"""Agora's view of itself: questions about Agora, and preferences it reasons its way to.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Unified Intelligence Directive (Dec 12), sections 11 to 13. A question is about
someone: the person talking (I, my), someone else (my sister, Deeni) or Agora itself
(you, your). "What's your favourite colour?" is about Agora, so it is answered from what
Agora knows and has lived, never by handing back what the owner said they like, and never
by inventing a favourite it has no grounds for.

How a preference is reached (one way for every kind of thing, not a colour feature):

  1. The candidates are the members of the kind asked about, read off the map (the
     colours, the shapes, the kinds of sound, the animals).
  2. Each is weighed on what Agora actually has:
     - what it goes with. The things Agora knows to be that colour or shape, and how
       those things sit with it: good for playing, good for plants, dangerous. People's
       colour preferences follow how they feel about the things of that colour (Palmer
       and Schloss 2010, the ecological valence theory); here the feelings are the map's
       own evaluation links.
     - what it is like. The candidate rebuilt as a sensory instance
       (engine/agora_grounding.py): a colour's brightness and saturation bear on how
       pleasant it feels (Valdez and Mehrabian 1994); people lean toward curved shapes
       over sharp corners (Bar and Neta 2006); sounds with clear notes over noise.
     - its own nature. The temperament it was born with (energy, expressiveness,
       deliberateness from the immutable birth record) sets how stirring a thing it
       leans toward.
     - what it has lived. How often it has seen or heard the candidate itself (people
       come to like what they meet more often: Zajonc 1968).
  3. The result is a favourite only when one candidate stands clear of the rest on
     enough grounds. Otherwise it is a lean, or still developing, and Agora says which
     and why. Every reason it gives is a link or a dimension on the map.
  4. The conclusion is kept (a 'feels' link from Agora to the candidate, with how sure),
     not the weighing. Asked again it weighs afresh; when what it has lived has moved the
     answer, it says it changed its mind and why.

Sir's transient reasoning rule holds: the weighing is let go, the conclusion and how sure
it is are kept.
"""
from __future__ import annotations

import math
import re
from typing import Callable, Dict, List, Optional, Tuple

from engine import agora_grounding as G
from engine.convergence import is_under

FAV = re.compile(r"\byour (?:favou?rite|fave|most favou?rite) (\w+(?: \w+)?)\b")
BEST = re.compile(r"^(?:what|which) (\w+(?: \w+)?) (?:do|would) you (?:like|love|prefer|"
                  r"enjoy)(?: the)? (?:best|most)\b")
PICK = re.compile(r"^(?:do|would) you (?:prefer|like|rather have|rather) (.+?) or (.+?)"
                  r"(?: better| more)?[?.!]*$")
WHAT_IS = re.compile(r"^(?:what(?:'s| is)|what does) (a |an |the )?(\w+(?: \w+)??)(?: mean)?\??$")
LIKE = re.compile(r"^do you (?:like|love|enjoy) (.+?)[?.!]*$")
# "what other colors do you like", "what are the colors you like" (Sir's log, Dec 14)
LIKED = re.compile(r"^(?:what|which)(?: are| were)?(?: the| some)?( other)? (\w+?)s? (?:do |that )?"
                   r"you (?:like|love|enjoy)(?: too| also| besides)?[?.!]*$")
LEAD_FILLER = re.compile(r"^(?:(?:yeah|yes|so|ok|okay|well|and|um|uh|oh|hey|no|alright) )+")
GENDER_Q = re.compile(r"^(?:so |and |hey )?(?:are you (?:a )?(?:boy|girl|man|woman|guy|male|female|he|she)"
                      r"(?: or (?:a )?(?:boy|girl|man|woman|guy|male|female|he|she|something else))?"
                      r"|what(?:'s| is) your gender|do you have a gender|what are your pronouns"
                      r"|what pronouns do you (?:use|go by)|are you a he or a she)[?.!]*$")
# Questions about its hearing (Sir's log, Dec 16): "can you hear me talking" and "can you
# hear your own voice" got "I don't know much about hear yet". Both have true answers:
# it hears the owner through the phone's microphone as words, and it does not listen
# while it talks, so it never hears itself.
HEAR_ME = re.compile(r"^(?:can|do|did|could) you (?:hear|understand) me(?: talking| speaking| now| ok| okay)?[?.!]*$"
                     r"|^are you (?:hearing|listening to) me[?.!]*$")
HEAR_SELF = re.compile(r"^(?:can|do|did|could) you (?:hear|listen to) (?:your own voice|yourself|"
                       r"your voice|you talking|yourself talking)[?.!]*$")
THINK = re.compile(r"^what do you (?:think|feel) (?:about|of) (.+?)[?.!]*$")
NOTICED = re.compile(r"^(?:tell me |what's |what is |name )?(?:something|anything|one thing)"
                     r" you(?:'ve)? (noticed|saw|seen|heard|learned|learnt|imagined)\b")
TOLD = re.compile(r"\b(i|my \w+|\w+) (love|loves|like|likes|prefer|prefers|adore|adores)"
                  r" (?:the colou?r |the shape |the sound of )?(\w+)")
# what a link on the map says about how a thing sits with Agora, and how strongly
VALENCE = {"good_for": 0.6, "helps": 0.5, "benefit": 0.5, "means": None, "causes": None}
BAD_ENDS = {"dangerous": -0.8, "damage": -0.6, "burn": -0.6, "harm": -0.7, "loss": -0.5,
            "sadness": -0.5, "pain": -0.6}
GOOD_ENDS = {"calm": 0.4, "play": 0.5, "plant": 0.4, "eat": 0.3, "joy": 0.6, "comfort": 0.4}
FORMED_MARGIN = 0.1
LEAN_MARGIN = 0.035
FORMED_GROUNDS = 4


class SelfView:
    def __init__(self, language, senses=None, nature: Optional[Dict[str, float]] = None,
                 mind=None):
        self.L = language
        self.g = language.g
        self.senses = senses
        self.nature = dict(nature or {})        # birth traits, -1..1
        self.mind = mind                        # what the owner said (others' facts)
        self.gender = "unset"                   # set only in the admin voice lab

    # ------------------------------------------------------------------ whose
    @staticmethod
    def whose(text: str) -> str:
        """Who a sentence is about: 'self' (Agora), 'user' or 'other'."""
        toks = re.findall(r"[a-z']+", (text or "").lower())
        you = sum(t in ("you", "your", "yours", "yourself") for t in toks)
        me = sum(t in ("i", "my", "me", "mine", "myself", "i'm") for t in toks)
        if you and you >= me:
            return "self"
        if me:
            return "user"
        return "other"

    # ------------------------------------------------------------------ the kind asked
    def _concept(self, phrase: str, kinds_only: bool = False) -> Optional[str]:
        found = [c for _, ss in self.L.conv.words(phrase) for c in ss if c in self.g.concepts]
        if phrase.endswith("s") and not found:
            found = [c for _, ss in self.L.conv.words(phrase[:-1]) for c in ss if c in self.g.concepts]
        if kinds_only:
            found = [c for c in found if self._candidates(c)]
            found.sort(key=lambda c: (c not in G.ROOTS, self.g.concepts[c].sort not in
                                      ("thing", "quality")))
        return found[0] if found else None

    def _candidates(self, kind: str) -> List[str]:
        g = self.g
        out = []
        for c in g.descend(kind):
            if c in g.defs or not self.g.words.get(c):
                continue
            if g.descend(c) and kind not in ("sound_c",):
                continue                         # finer kinds stand in for their parent
            out.append(c)
        return out

    # ------------------------------------------------------------------ the grounds
    def _valence_of(self, t: str, seen=None) -> Tuple[float, List[str]]:
        """How a thing sits with Agora, from its own links and its kinds' (good for
        playing, dangerous): a value -1..1 and the ends it was read from."""
        g = self.g
        total, ends = 0.0, []
        for node in [t] + g.ascend(t)[:3]:
            for e in g.edges(node):
                if e.f < 0.5:
                    continue
                end = e.dst
                v = None
                if e.kind in ("means", "causes", "has_property", "leads_to") and end in BAD_ENDS:
                    v = BAD_ENDS[end]
                elif e.kind in ("good_for", "used_for") and end in GOOD_ENDS:
                    v = GOOD_ENDS[end]
                elif e.kind in ("good_for", "helps"):
                    v = 0.3
                elif e.kind == "has_property" and end in ("good", "benefit", "safe"):
                    v = 0.4
                if v is not None and (e.kind, end) not in [(k, x) for k, x in (seen or [])]:
                    total += v * e.f
                    ends.append((e.kind, end))
            if ends:
                break                            # the nearest kind that says anything
        return max(-1.0, min(1.0, total)), ends

    def _goes_with(self, c: str) -> List[Tuple[str, float, float, List]]:
        """The things Agora knows to be c (grass for green), with how often and how each
        sits with it."""
        out = []
        for e in self.g.incoming(c, "has_property"):
            if e.f < 0.3 or e.src not in self.g.concepts:
                continue
            v, ends = self._valence_of(e.src)
            out.append((e.src, e.f, v, ends))
        return sorted(out, key=lambda t: -t[1])

    def _lived(self, c: str) -> int:
        gs = self.senses.gist.get(c) if self.senses is not None else None
        return gs.n if gs is not None else 0

    def _target_arousal(self) -> Optional[float]:
        if not self.nature:
            return None
        n = self.nature
        return max(0.0, min(1.0, 0.5 + 0.25 * n.get("energy", 0.0)
                            + 0.15 * n.get("expressiveness", 0.0)
                            - 0.2 * n.get("deliberateness", 0.0)))

    def _feel(self, c: str) -> Tuple[Optional[float], Optional[float]]:
        """(how pleasant, how stirring) c is, read off it rebuilt as an instance."""
        inst = G.rebuild(self.g, c)
        if inst is None:
            return None, None
        p = inst.dims
        if "feel" in inst.made:
            f = inst.made["feel"]
            return f["pleasure"], f["arousal"]
        if "roundness" in p:
            pleasant = 0.4 + 0.3 * p["roundness"]            # curved over sharp corners
            stir = 0.3 + 0.4 * min(1.0, p.get("corners", 0) / 8.0)
            return pleasant, stir
        if "loudness" in p:
            pleasant = 0.35 + 0.35 * p.get("tone", 0.3) - 0.2 * max(0.0, p["loudness"] - 0.7)
            stir = 0.5 * p["loudness"] + 0.5 * p.get("pace", 0.3)
            return pleasant, stir
        return None, None

    def weigh(self, c: str) -> Dict[str, object]:
        """All Agora's grounds for c, and a score."""
        goes = self._goes_with(c)
        own_v, own_ends = self._valence_of(c)
        assoc = [(t, f, v) for t, f, v, ends in goes if ends]
        if assoc:
            ev = sum(f * v for t, f, v in assoc) / sum(f for _, f, _ in assoc)
        else:
            ev = own_v if own_ends else 0.0
        pleasant, stir = self._feel(c)
        target = self._target_arousal()
        fit = None if (stir is None or target is None) else 1.0 - abs(stir - target)
        lived = self._lived(c)
        exposure = 1.0 - math.exp(-lived / 5.0)
        score = (0.5 * ev + 0.2 * ((pleasant or 0.5) - 0.5) * 2
                 + 0.2 * (((fit if fit is not None else 0.5)) - 0.5) * 2 + 0.3 * exposure)
        grounds = len(assoc) + (1 if own_ends else 0) + (1 if pleasant is not None else 0) \
            + (1 if fit is not None else 0) + min(3, lived)
        return {"c": c, "score": round(score, 4), "assoc": assoc, "own": own_ends,
                "goes": goes, "pleasant": pleasant, "stir": stir, "fit": fit,
                "lived": lived, "grounds": grounds}

    # ------------------------------------------------------------------ deciding
    def prefer(self, kind: str, among: Optional[List[str]] = None) -> Dict[str, object]:
        cands = among or self._candidates(kind)
        weighed = sorted((self.weigh(c) for c in cands), key=lambda w: -w["score"])
        if not weighed:
            return {"state": "none", "kind": kind}
        top = weighed[0]
        second = weighed[1] if len(weighed) > 1 else None
        margin = top["score"] - (second["score"] if second else 0.0)
        if margin >= FORMED_MARGIN and top["grounds"] >= FORMED_GROUNDS:
            state = "formed"
        elif margin >= LEAN_MARGIN and top["grounds"] >= 2:
            state = "lean"
        else:
            state = "developing"
        return {"state": state, "kind": kind, "top": top, "second": second,
                "margin": round(margin, 4), "all": weighed}

    def _kept(self, kind: str) -> Optional[str]:
        for e in self.g.edges("agora_me", "feels"):
            if e.source == "self" and e.f >= 0.5 and is_under(self.g, e.dst, kind):
                return e.dst
        return None

    def _keep(self, kind: str, result: Dict[str, object]) -> Optional[str]:
        """Keep the conclusion, not the weighing: one 'feels' link per kind."""
        before = self._kept(kind)
        top = result.get("top")
        if result["state"] == "developing" or not top:
            return before
        c = top["c"]
        sure = 0.8 if result["state"] == "formed" else 0.6
        if before != c:
            if before:
                self.L._link("agora_me", "feels", before, 0.0, 1.0, "self")
            self.L._link("agora_me", "feels", c, sure * 2, 2.0, "self")
        return before

    # ------------------------------------------------------------------ in words
    def _name(self, c: str) -> str:
        if is_under(self.g, c, "colour"):
            return G.colour_words(G.point(self.g, c)).split()[-1] if c != "gray_c" else "grey"
        return self.L.word(c)

    def _plural(self, c: str) -> str:
        return G.plural(self.g, c)

    def _for(self, x: str) -> str:
        """'good for ...': an act as doing it (eating), a thing as more than one (plants)."""
        from engine.agora_language import _gerund
        if self.g.concepts.get(x) and self.g.concepts[x].sort == "act" or x in ("play", "eat"):
            return _gerund(self.L.word(x))
        if self.g.concepts.get(x) and self.g.concepts[x].sort == "thing":
            return self._plural(x)
        return self.L.word(x)

    def _things(self, items: List[str]) -> str:
        items = [self._plural(t) for t in items]
        if not items:
            return ""
        return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]

    def _why(self, w: Dict[str, object]) -> List[str]:
        c = w["c"]
        out = []
        good = [t for t, f, v in w["assoc"] if v > 0]
        bad = [t for t, f, v in w["assoc"] if v < 0]
        if good:
            ends = []
            for t, f, v, e in w["goes"]:
                if t in good:
                    ends += [self._for(x) for k, x in e if k in ("good_for", "used_for")]
            ends = list(dict.fromkeys(ends))[:2]
            tail = f", and those are good for {' and '.join(ends)}" if ends else \
                ", and those sit well with me"
            out.append(f"it's the colour of {self._things(good[:3])}{tail}"
                       if is_under(self.g, c, "colour") else
                       f"it goes with {self._things(good[:3])}{tail}")
        if bad and not good:
            out.append(f"it goes with {self._things(bad[:2])}, which can be dangerous")
        if w["pleasant"] is not None and is_under(self.g, c, "shape_c"):
            if w["pleasant"] >= 0.6:
                out.append("I like that it's smooth and round, with no sharp corners")
        if w["fit"] is not None and w["fit"] >= 0.8 and w["stir"] is not None:
            calm = "calm" if w["stir"] < 0.45 else "lively" if w["stir"] > 0.6 else "steady"
            out.append(f"it feels {calm}, which suits me")
        if w["lived"] >= 3:
            out.append(f"I've seen it {w['lived']} times myself")
        return out

    def _others(self, cands: List[str]) -> List[Tuple[str, str]]:
        """What the owner said they or others like among the candidates."""
        if self.mind is None:
            return []
        words = {c: [w.lower() for w in self.g.words.get(c, [])] for c in cands}
        out = []
        for f in getattr(self.mind, "facts", {}).values():
            if f.relation not in ("likes", "loves"):
                continue
            val = str(f.value).lower()
            for c, ws in words.items():
                if any(re.search(rf"\b{re.escape(w)}\b", val) for w in ws if len(w) > 2):
                    who = "you" if f.subject == "user" else self.mind.display(f.subject)
                    out.append((who, c))
        return out

    def say_preference(self, kind: str) -> str:
        res = self.prefer(kind)
        what = self.L.word(kind)
        if res["state"] == "none":
            return f"I don't know enough kinds of {what} yet to have a favourite."
        before = self._keep(kind, res)
        top = res["top"]
        name = self._name(top["c"])
        why = self._why(top)
        because = (" because " + "; ".join(why[:2])) if why else ""
        others = [(who, c) for who, c in self._others([w["c"] for w in res["all"]])]
        yours = next((self._name(c) for who, c in others if who == "you"), None)
        nod = ""
        if yours and yours != name:
            nod = f" You like {yours}; I'm going by my own reasons."
        elif yours == name:
            nod = " Same as you, as it happens, though I got there my own way."
        if res["state"] == "formed":
            changed = f" I used to lean toward {self._name(before)}." if before and before != top["c"] else ""
            return f"{name.capitalize()},{because}.{changed}{nod}"
        if res["state"] == "lean":
            runner = self._name(res["second"]["c"]) if res["second"] else ""
            met = ("heard enough with my own ears" if G.sense_of(self.g, top["c"]) == "sound"
                   else "seen enough with my own eyes")
            return (f"I think I lean toward {name}{because}. It's not settled; "
                    f"{runner} is close, and I haven't {met} to be sure.{nod}")
        close = [self._name(w["c"]) for w in res["all"][:2]]
        met = "heard" if G.sense_of(self.g, res["top"]["c"]) == "sound" else "seen"
        return (f"I don't have a favourite {what} yet. {close[0].capitalize()} and {close[1]} "
                f"come out about even on what I know, and I haven't {met} enough myself to "
                f"tell.{nod}" if len(close) == 2 else
                f"I don't have a favourite {what} yet.{nod}")

    def say_liked(self, kind: str, other: bool = False) -> str:
        """The kinds it likes, best first, by the same reasons as its favourite; 'other'
        leaves its favourite out ("what other colors do you like")."""
        res = self.prefer(kind)
        what = self.L.word(kind)
        if res["state"] == "none":
            return f"I don't know enough kinds of {what} yet to say."
        ranked = [self._name(w["c"]) for w in res["all"]]
        top, rest = ranked[0], ranked[1:4]
        if not rest:
            return f"Just {top} so far. I haven't met enough kinds of {what} to like more."
        listed = rest[0] if len(rest) == 1 else ", ".join(rest[:-1]) + " and " + rest[-1]
        if other:
            return f"Besides {top}, I like {listed}."
        return f"{top.capitalize()} most, then {listed}."

    def say_choice(self, a: str, b: str) -> str:
        kind = next((k for k in ("colour", "shape_c", "sound_c")
                     if is_under(self.g, a, k) and is_under(self.g, b, k)), None)
        res = self.prefer(kind or "thing", [a, b])
        top, other = res["top"], res["second"]
        if res["state"] == "developing":
            return (f"I can't pick yet. {self._name(a).capitalize()} and {self._name(b)} "
                    f"come out about even for me.")
        why = self._why(top)
        return (f"{self._name(top['c']).capitalize()}"
                + (f", because {why[0]}" if why else "") + ".")

    def say_view(self, c: str, own: bool = True, article: str = "") -> str:
        """What Agora thinks of something: what it is like, what it goes with, and where it
        stands among its kind for Agora (left out when asked only what it is)."""
        g = self.g
        inst = G.rebuild(g, c)
        name = self._name(c)
        if article in ("a", "an", "the"):        # the way they asked about it
            name = f"{article} {name}"
        bits = []
        if inst is not None:
            desc = G.describe(inst, g)
            if desc:
                if "rgb" in inst.made and is_under(g, c, "colour"):
                    looks = G.colour_words(inst.dims).rsplit(" ", 1)
                    desc = f"a {looks[0]} colour" if len(looks) == 2 else "a plain colour"
                if is_under(g, c, "shape_c"):
                    desc = (f"a shape with {desc}" if desc[:1].isdigit() or desc.startswith(("no ", "many "))
                            else f"a shape that's {desc}")
                    if not article:
                        name = self.L.np(c)
                elif is_under(g, c, "sound_c"):
                    desc = f"a sound that's {desc}"
                bits.append(f"{name.capitalize()} is {desc}")
            if is_under(g, c, "colour"):
                near = [self._name(n) for n in G.wheel_neighbours(g, c)]
                if near:
                    bits[-1] += f", sitting between {near[0]} and {near[1]}" if len(near) == 2 else ""
                bits[-1] += ", and it's warm" if inst.made.get("warmth", 0.5) >= 0.7 else (
                    ", and it's cool" if inst.made.get("warmth", 0.5) <= 0.3 else "")
        w = self.weigh(c)
        things = [self.L.word(t) for t, f, v, e in w["goes"][:3]]
        if things:
            bits.append(f"I know it as the colour of {self._things([t for t, *_ in w['goes'][:3]])}"
                        if is_under(g, c, "colour") else
                        f"I know it goes with {self._things([t for t, *_ in w['goes'][:3]])}")
        kind = next((k for k in ("colour", "shape_c", "sound_c") if is_under(g, c, k)), None)
        if kind and own:
            res = self.prefer(kind)
            top = res.get("top")
            if top and top["c"] == c and res["state"] != "developing":
                bits.append("it's the one I lean toward most")
            elif top and res["state"] != "developing":
                bits.append(f"I like it, though I lean a little more toward {self._name(top['c'])}"
                            if w["score"] > 0.05 else
                            f"it's not one I'm drawn to; I lean more toward {self._name(top['c'])}")
        if not bits:
            return ""
        text = bits[0] + "."
        if len(bits) > 1:
            text += " " + bits[1][0].upper() + bits[1][1:]
            if len(bits) > 2:
                text += ", and " + bits[2]
            text += "."
        return text

    def say_noticed(self) -> str:
        s = self.senses
        if s is not None:
            for sense in ("see", "hear"):
                last = s.last.get(sense)
                if last and last.get("say" if sense == "see" else "what"):
                    if sense == "see":
                        said = last["say"]
                        listed = said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]
                        return f"I noticed {listed}. That's the last thing that stood out to my eyes."
                    kind = last["what"][0]
                    return f"I heard {s._sound_word(kind)}. That's the last thing that stood out to my ears."
        return ("Nothing yet with my own eyes and ears; I haven't had a look around. What I can "
                "do is picture things from what I know.")

    def relate(self, text: str) -> Optional[str]:
        """When the owner says who likes what, among things Agora can ground (a colour, a
        shape, a sound): what Agora understands of those, and where it stands itself."""
        low = text.lower()
        hits = TOLD.findall(low)
        if not hits:
            return None
        named: List[Tuple[str, str]] = []
        for who, _, word in hits:
            c = self._concept(word)
            if c and any(is_under(self.g, c, k) for k in ("colour", "shape_c")) \
                    and c not in ("colour", "shape_c"):
                named.append(("you" if who == "i" else who, c))
        if not named:
            return None
        kind = "colour" if is_under(self.g, named[0][1], "colour") else "shape_c"
        cs = [c for _, c in named]
        bits = []
        if len(cs) >= 2 and cs[0] != cs[1]:
            gap = G.distance(G.point(self.g, cs[0]), G.point(self.g, cs[1]),
                             G.SENSE_DIMS[G.sense_of(self.g, cs[0])])
            a, b = self._name(cs[0]), self._name(cs[1])
            if gap is not None and gap <= 0.3:
                bits.append(f"{a.capitalize()} and {b} sit right next to each other, so you two "
                            f"aren't far apart")
            elif gap is not None and gap >= 0.6:
                bits.append(f"{a.capitalize()} and {b} are nearly opposite each other")
            else:
                bits.append(f"{a.capitalize()} and {b} are a fair way apart")
        res = self.prefer(kind)
        if res.get("top") and res["state"] != "developing":
            mine = self._name(res["top"]["c"])
            bits.append(f"I lean toward {mine} myself" if mine not in [self._name(c) for c in cs]
                        else f"I lean toward {mine} too")
        if not bits:
            return None
        return ". ".join(b[0].upper() + b[1:] for b in bits) + "."

    # ------------------------------------------------------------------ talk
    def answer(self, text: str) -> Optional[str]:
        low = re.sub(r"\s+", " ", (text or "").strip().lower())
        bare = LEAD_FILLER.sub("", re.sub(r"^like ", "", low))
        if GENDER_Q.match(bare):
            from .agora_voice_lab import gender_answer
            return gender_answer(self.gender)
        if HEAR_ME.match(bare):
            return ("Yes, I hear you through the microphone, as words. "
                    "If I miss part of what you say, say it again.")
        if HEAR_SELF.match(bare):
            return ("No, I don't listen while I'm talking, so I never hear my own voice. "
                    "You can tell me how it sounds.")
        m = FAV.search(low) or BEST.match(low)
        if m:
            kind = self._concept(m.group(1), kinds_only=True)
            if kind:
                return self.say_preference(kind)
            return None
        m = LIKED.match(LEAD_FILLER.sub("", low))
        if m:
            kind = self._concept(m.group(2), kinds_only=True)
            if kind:
                return self.say_liked(kind, other=bool(m.group(1)))
        m = PICK.match(low)
        if m:
            a, b = self._concept(m.group(1)), self._concept(m.group(2))
            if a and b and a != b and G.sense_of(self.g, a) and G.sense_of(self.g, a) == G.sense_of(self.g, b):
                return self.say_choice(a, b)
        for pattern, own in ((THINK, True), (LIKE, True), (WHAT_IS, False)):
            m = pattern.match(low)
            if not m:
                continue
            c = self._concept(m.group(m.lastindex))
            if c and G.sense_of(self.g, c) in ("sight", "shape", "sound") and not self._candidates(c):
                said = self.say_view(c, own, article=(m.group(1) or "").strip()
                                     if pattern is WHAT_IS else "")
                if said:
                    return said
            break
        if NOTICED.match(low):
            return self.say_noticed()
        if self.whose(low) == "user" and not low.endswith("?"):
            return self.relate(low)
        return None
