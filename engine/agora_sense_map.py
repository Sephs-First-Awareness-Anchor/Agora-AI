"""Agora sense map: what Agora sees and hears, kept as experience on the concept map.

Authored by Sunni (Sir) Morningstar and Cael Devo.

The camera (engine/agora_senses.py) and the ear for sounds (engine/agora_hearing.py)
already turn light and sound into a few plain readings: a colour that stood out, sudden
movement, a thing the owner named, and one kind of sound (talking, music, noise, an
alarm, a machine, quiet) with how loud it was and whether it had a beat. Until now those
readings went only to the mind hub. This bridge puts them on the concept map, the same
map Agora's talk reasons on, so it can reason across what it was told and what it
perceived.

How a reading lands on the map:

- Each colour, each kind of sound, movement and each named sight is a concept on the
  starting map (the Perception family). A label the map has no concept for (a name the
  owner gave a thing it saw) gets a concept of its own, tentatively a kind of sight, so
  it can sharpen as it is seen again and as the owner talks about it.
- Each time Agora perceives one, the link "agora_me perceives X" gains one more piece of
  evidence. The count is the experience; nothing else of the moment is kept.
- What a sound was like refines what Agora knows about that kind of sound: "music
  has_property loud" and "music has_property rhythm" gain evidence that held or did not.
  The starting map's guesses (music usually has a beat, an alarm is usually loud) are
  where it begins; what it hears moves them. That is exposure refining meaning, the
  same way words sharpen in talk (Sir, Dec 11).
- The latest scene for each sense (what, how loud, when) is kept so Agora can answer
  "What do you hear?" or "Was it loud?". A new entry is written only when the scene
  changes.

What is never kept: no sound, no picture, no voice features, no recording of any kind,
only the plain words above and counts. Talking is heard as talking: the bridge never
learns or stores who was speaking (other voices are learned only with their own consent,
elsewhere, and never here). It never invents a reading: with nothing heard it says so.

Method: symbol grounding, words tied to what the senses deliver (Harnad 1990), and
cross-channel early word learning, where a word and a percept that keep coming together
bind (Roy and Pentland 2002). Counting exposures as evidence on the map's links is the
same NARS-style weighing every other link uses.
"""

import os
import re
import time
from typing import Dict, List, Optional, Tuple

from engine.agora_gist import (LAYOUT, MIN_FOR_SPLIT, RECOGNISE, VIGIL, Gist,
                               GistStore, gist_distance, sight_features, sound_features)
from engine.convergence import is_under

ME = "agora_me"
SOUND_KINDS = {                     # the ear's sound classes -> the map's concepts
    "speech_like": "talking_s",
    "music_like": "music_s",
    "noise_like": "noise_s",
    "alarm_like": "alarm_s",
    "silence_like": "silence_s",
    "mechanical_like": "machine_s",
}
LOUD = 0.2                          # loudness (rms) at or over this is loud
SOFT = 0.05                         # under this it was soft
FRESH = {"hear": 90.0, "see": 30.0}  # seconds a reading still counts as "now"
COLOR_SAY = {"gray_c": "gray"}
PAST = {"heard", "saw", "seen", "was", "were", "did", "earlier", "before", "ago", "last",
        "noticed", "watched", "listened"}
EVER = {"ever", "before", "often", "times", "much"}
WH = {"what", "which", "anything", "something"}


def _ago(seconds: float) -> str:
    if seconds < 90:
        return "just now"
    if seconds < 3600:
        return f"about {int(round(seconds / 60.0))} minutes ago"
    if seconds < 86400:
        h = int(round(seconds / 3600.0))
        return "about an hour ago" if h == 1 else f"about {h} hours ago"
    return "a while ago"


def _article(word: str) -> str:
    return "an" if word[:1] in "aeiou" else "a"


MASS = {"talking_s": "talking", "music_s": "music", "noise_s": "noise", "silence_s": "silence"}


DIM_OF = {"loudness": "loudness", "pitch": "pitch", "pace": "pace", "tone": "tone",
          "lightness": "lightness"}          # gist feature -> the concept's quality dimension
COMPARE = {"louder": ("loudness", 1), "quieter": ("loudness", -1), "softer": ("loudness", -1),
           "higher": ("pitch", 1), "lower": ("pitch", -1), "faster": ("pace", 1),
           "slower": ("pace", -1), "lighter": ("lightness", 1), "brighter": ("lightness", 1),
           "darker": ("lightness", -1)}
_ART = r"(?:a |an |the |your |my |some )?"
IMAGINE = [re.compile(r"^(?:what|how) (?:does|do|did) " + _ART + r"(.+?) (look|sound|looks|sounds)"
                      r"(?: like)?(?: to you)?[?.!]*$"),
           re.compile(r"^(?:can you |could you |try to )?(picture|imagine|think of|bring to mind|"
                      r"remember what) " + _ART + r"(.+?)(?: (?:looks|sounds) like)?[?.!]*$")]
WHICH = re.compile(r"^which is (\w+),? " + _ART + r"(.+?) or " + _ART + r"(.+?)[?.!]*$")
ALIKE = [re.compile(r"^(?:does|do|did) " + _ART + r"(.+?) (look|sound) like " + _ART +
                    r"(.+?)[?.!]*$"),
         re.compile(r"^(?:do|did) " + _ART + r"(.+?) and " + _ART + r"(.+?) (look|sound) "
                    r"(?:alike|the same)[?.!]*$")]
KINDS = re.compile(r"^how many kinds of (.+?) (?:have you heard|do you know)[?.!]*$")
NAMING = re.compile(r"^(?:that's|that is|this is|it's|it is)(?: called)? " + _ART +
                    r"([a-z]+)[.!]*$")


def _times(n: int) -> str:
    return {1: "once", 2: "twice"}.get(n, f"{n} times")


class SenseMap:
    """One per companion, sharing the Language (and so the map and its journal)."""

    def __init__(self, language, clock=time.time):
        self.L = language
        self.g = language.g
        self._clock = clock
        # the latest scene per sense, restored from the journal after a restart
        self.last: Dict[str, dict] = {}
        for op in language.journal:
            if op and op[0] == "sensed":
                self.last[op[1]] = dict(op[2])
        self.topic: Optional[str] = None       # the sense the last answer was about
        self._born: Optional[str] = None
        # the gist of each thing seen and kind of sound heard (engine/agora_gist.py)
        store = getattr(language, "store", None)
        self.gist = GistStore(os.path.join(os.path.dirname(os.path.abspath(store)), "gist.json")
                              if store else None)
        self.held: Dict[str, Tuple[str, Dict[str, float]]] = {}   # this moment, memory only
        self.seen_as: Dict[str, str] = self.gist.said              # concept -> owner's word
        for c, gs in self.gist.gists.items():
            self._to_map(c, gs)

    # ------------------------------------------------------------------ taking in
    def _concept_for(self, label: str) -> Optional[Tuple[str, str]]:
        """A seen label -> (concept, how to say it)."""
        low = (label or "").strip().lower()
        if not low:
            return None
        if low == "movement":
            return "moving_v", "something moving"
        m = re.fullmatch(r"([a-z]+) thing", low)
        if m:
            senses = self.g.lexicon.get(m.group(1), [])
            col = next((c for c in senses if is_under(self.g, c, "colour") and c != "colour"), None)
            if col:
                return col, f"something {COLOR_SAY.get(col, m.group(1))}"
        found = self.L.conv.words(low)
        things = [c for _, ss in found for c in ss
                  if c in self.g.concepts and self.g.concepts[c].sort == "thing"]
        if things:
            return things[0], low if low.split()[0] in ("a", "an", "the", "my", "your") else (
                f"{_article(low)} {low}")
        words = re.findall(r"[a-z]+", low)
        if len(words) != 1:
            return None
        node = f"seen_{words[0]}"
        if node not in self.g.concepts:      # a sight the map has no concept for yet
            self.L._add(node, ["Perception"], {}, "thing", "Perception")
            self.L._link(node, "is_a", "seen_thing", 1.0, 2.0, "sensed")
            self.L._name(words[0], node, True, "seen")
        return node, f"{_article(words[0])} {words[0]}"

    def observe(self, seen: Optional[List[str]] = None, sound: Optional[dict] = None,
                frame: Optional[dict] = None) -> List[str]:
        """Take in what was seen (labels, and the frame's plain features) and heard (kind,
        loudness, rhythm and the sound's plain features) this turn. Returns the concepts
        perceived. Nothing is written when nothing changed; the features fold into the
        gist and are let go."""
        now = self._clock()
        got: List[str] = []
        sights: List[Tuple[str, str]] = []
        for label in (seen or [])[:3]:
            c = self._concept_for(label)
            if c and c[0] not in [s[0] for s in sights]:
                sights.append(c)
        if sights:
            things = [c for c, _ in sights if self._is_thing(c)]
            like = None
            x = sight_features(frame)
            if not things and any(k in x for k in LAYOUT):
                best, d = self.gist.nearest(x, [c for c in self.gist.gists
                                                if self._is_thing(c)])
                if best and d <= RECOGNISE:   # looks like a thing it knows the gist of
                    like = best
                    w = self.seen_as.get(best) or self.L.word(best)
                    looks = f"looks like the {w}"
                    cols = [i for i, (c, _) in enumerate(sights)
                            if is_under(self.g, c, "colour")]
                    if cols:                  # 'something brown that looks like the table'
                        i = cols[0]
                        sights[i] = (sights[i][0], f"{sights[i][1]} that {looks}")
                    else:
                        sights.append((f"like:{best}", f"something that {looks}"))
            scene = {"what": [c for c, _ in sights if not c.startswith("like:")],
                     "say": [s for _, s in sights], "t": now}
            if like:
                scene["like"] = like
            new = self._log_scene("see", scene, scene["what"])
            got += new
            for c, said in sights:
                if self._is_thing(c) and said.split()[0] in ("a", "an"):
                    self.seen_as[c] = said.split(" ", 1)[1]   # the owner's own word for it
            for c in scene["what"]:
                if self._is_thing(c):
                    self.held["see"] = (c, x)
                    if new and x:
                        self._fold(c, "sight", x)
                elif is_under(self.g, c, "colour") and c != "colour":
                    cx = sight_features(frame, colour_only=True)
                    if new and cx:
                        self._fold(c, "sight", cx)
            if not things and x:
                self.held["see"] = ("", x)
        if sound and sound.get("kind") in SOUND_KINDS:
            kind = SOUND_KINDS[sound["kind"]]
            rms = sound.get("loudness")
            loud = None
            if isinstance(rms, (int, float)) and rms > 0 and kind != "silence_s":
                loud = "loud" if rms >= LOUD else ("soft" if rms < SOFT else "medium")
            beat = bool(sound.get("rhythm")) if kind not in ("silence_s", "talking_s") else None
            x = sound_features(sound.get("features") or [], talking=(kind == "talking_s"))
            sub = self._kind_within(kind, x) if x and kind not in ("silence_s", "talking_s") else None
            scene = {"what": [kind], "loud": loud, "beat": beat, "t": now}
            if sub:
                scene["sub"] = sub
            new = self._log_scene("hear", scene, [kind] + ([sub] if sub else []), loud, beat)
            got += new
            if x:
                self.held["hear"] = (sub or kind, x)
                if new:
                    self._fold(kind, "sound", x)
                    if sub and sub in self.gist.gists and sub != self._born:
                        self._fold(sub, "sound", x)
            self._born = None
        if got:
            self.gist.save()
        return got

    # ------------------------------------------------------------------ the gist
    def _is_thing(self, c: str) -> bool:
        return (c in self.g.concepts and self.g.concepts[c].sort == "thing"
                and not is_under(self.g, c, "sound_c"))

    def _to_map(self, c: str, gs: Gist) -> None:
        """A gist's averages become the concept's quality dimensions, so a thought that
        lights the concept up, or compares it, has what it looks or sounds like with it."""
        if c in self.g.concepts:
            for k, d in DIM_OF.items():
                if k in gs.mean:
                    self.g.concepts[c].dims[d] = round(gs.mean[k], 3)

    def _fold(self, c: str, sense: str, x: Dict[str, float]) -> None:
        gs = self.gist.fold(c, sense, x)
        self._to_map(c, gs)

    def _subs(self, kind: str) -> List[str]:
        return [e.src for e in self.g.incoming(kind, "is_a") if e.src in self.gist.gists]

    def _kind_within(self, kind: str, x: Dict[str, float]) -> Optional[str]:
        """Which finer kind of this sound it is, growing a new one when two readings alike
        sit far from everything known (adaptive resonance, two alike before a new kind)."""
        subs = self._subs(kind)
        best, d = self.gist.nearest(x, subs)
        if best and d <= VIGIL:
            return best
        parent = self.gist.get(kind)
        if parent is None or parent.n < MIN_FOR_SPLIT:
            return None
        far = parent.distance(x)
        if far is None or far <= VIGIL:
            return None
        pair = self.gist.odd_one(kind, x)
        if pair is None:
            return None
        sub = self._new_kind(kind, pair, n=2)
        self._born = sub                       # this reading is already in its gist
        return sub

    def _new_kind(self, kind: str, x: Dict[str, float], n: int = 1) -> str:
        i = 2
        while f"{kind}_{i}" in self.g.concepts:
            i += 1
        sub = f"{kind}_{i}"
        self.L._add(sub, ["Perception"], {}, "thing", "Perception")
        self.L._link(sub, "is_a", kind, 1.0, 1.0, "sensed")
        gs = self.gist.gists[sub] = Gist(sub, "sound", n, x, {k: 0.0 for k in x})
        self._to_map(sub, gs)
        self.gist.save()
        return sub

    def _named(self, c: str) -> Optional[str]:
        return next((w for w, cc in self.L.coined.items() if cc == c), None)

    def _kind_say(self, sub: str) -> str:
        """A finer kind: its name if the owner gave one, else how it stands out."""
        w = self._named(sub)
        if w:
            return w
        parent = next((e.dst for e in self.g.edges(sub, "is_a")), "")
        gs, gp = self.gist.get(sub), self.gist.get(parent)
        bits = []
        if gs and gp:
            words = {"loudness": ("loud", "soft"), "pace": ("fast", "slow"),
                     "pitch": ("high", "low"), "tone": ("tuneful", "rough")}
            diffs = sorted(((abs(gs.mean[k] - gp.mean[k]), k) for k in words
                            if k in gs.mean and k in gp.mean), reverse=True)
            for dv, k in diffs[:2]:
                if dv >= 0.1:
                    bits.append(words[k][0] if gs.mean[k] > gp.mean[k] else words[k][1])
        base = MASS.get(parent, self.L.word(parent))
        return f"the {', '.join(bits)} kind of {base}" if bits else f"another kind of {base}"

    def _log_scene(self, sense: str, scene: dict, concepts: List[str],
                   loud: Optional[str] = None, beat: Optional[bool] = None) -> List[str]:
        prev = self.last.get(sense)
        same = (prev is not None and prev.get("what") == scene["what"]
                and prev.get("loud") == scene.get("loud") and prev.get("beat") == scene.get("beat")
                and scene["t"] - prev.get("t", 0) < FRESH[sense])
        self.last[sense] = scene
        if same:
            return []                          # still the same scene: no new experience
        for c in concepts:
            self.L._link(ME, "perceives", c, 1.0, 1.0, "sensed")
        if sense == "hear" and concepts and concepts[0] != "silence_s":
            k = concepts[0]
            if loud in ("loud", "soft"):       # medium says nothing either way
                self.L._link(k, "has_property", "loud", 1.0 if loud == "loud" else 0.0, 1.0,
                             "sensed")
            if beat is not None:
                self.L._link(k, "has_property", "rhythm_q", 1.0 if beat else 0.0, 1.0, "sensed")
        self.L._do(["sensed", sense, scene])
        return list(concepts)

    # ------------------------------------------------------------------ talking about it
    def times(self, concept: str) -> int:
        e = self.g.edge(ME, "perceives", concept)
        return int(round(e.total)) if e else 0

    def read(self, text: str, recent: bool = False) -> Optional[dict]:
        """Is this a question about what Agora perceives? Read off the map: an act of
        perceiving (see, hear, listen) or a sensed quality (loud, a colour, a beat), asked
        of Agora or of the last thing it perceived."""
        low = (text or "").strip().lower().replace("-", " ")
        toks = re.findall(r"[a-z]+(?:'[a-z]+)?", low)
        if not toks:
            return None
        g = self.g
        senses = [c for _, ss in self.L.conv.words(low) for c in ss if c in g.concepts]
        asking = low.endswith("?") or toks[0] in ("what", "which", "do", "does", "did", "can",
                                                  "could", "is", "are", "was", "were", "have",
                                                  "has", "how", "any")
        if not asking:
            return None
        hear = any(is_under(g, c, "hear_p") for c in senses) or "listen" in senses
        see = any(is_under(g, c, "see_p") for c in senses)
        kinds = [c for c in senses if is_under(g, c, "sound_c") and c != "sound_c"]
        colours = [c for c in senses if is_under(g, c, "colour") and c != "colour"]
        sights = [c for c in senses if g.concepts[c].sort == "thing" and c not in kinds
                  and c != "sound_c" and self.times(c)]   # things it has seen
        quals = [c for c in senses if g.concepts[c].sort == "quality" and c not in colours
                 and c not in ("colour", "rhythm_q", "moving_v")]
        colour_q = "colour" in senses
        loud_q = any(c in ("loud", "quiet") for c in senses) and not kinds[1:]
        beat_q = "rhythm_q" in senses
        moving_q = "moving_v" in senses
        you = "you" in toks or "your" in toks
        # 'is anything moving', 'is there music': a question about what is around Agora
        scene = (("anything" in toks or "something" in toks or "there" in toks)
                 and (moving_q or colours or kinds))
        who = toks[0] == "who" and "talking_s" in kinds
        it = any(t in ("it", "that", "this") for t in toks)
        past = any(t in PAST for t in toks)
        ever = any(t in EVER for t in toks) or ("have" in toks and you and (hear or see))
        if "quiet" in toks and "silence_s" in kinds and not hear:
            kinds.remove("silence_s")          # 'was it quiet' asks how loud, not what
        sense = "hear" if (hear or kinds or loud_q or beat_q) else (
            "see" if (see or colours or colour_q or moving_q or sights and see) else None)
        if sense is None:
            return None
        general = (kinds and (quals or beat_q) and not (you or it or hear or scene)
                   and not past)               # 'is an alarm dangerous': what it knows of alarms
        if general:
            return {"sense": "hear", "general": (kinds[0], quals[0] if quals else "rhythm_q"),
                    "toks": toks}
        if who:
            return {"sense": "hear", "who": True, "toks": toks}
        if not (you or scene or (it and recent) or (hear or see) and not it):
            return None
        if it and not (hear or see) and not recent:
            return None
        return {"sense": sense, "kinds": kinds, "colours": colours, "colour_q": colour_q,
                "loud_q": loud_q, "beat_q": beat_q, "moving_q": moving_q, "past": past,
                "sights": sights, "scene": scene,
                "ever": ever and (kinds or colours or moving_q or sights), "wh": toks[0] in WH or (
                    "anything" in toks and toks[0] in ("can", "could", "do", "did")),
                "toks": toks}

    def answer(self, text: str, recent: bool = False) -> Optional[str]:
        low = re.sub(r"\s+", " ", (text or "").strip().lower().replace("-", " "))
        said = self._imagery(low)
        if said:
            return said
        if recent and self.topic:
            said = self._naming(low)
            if said:
                return said
        q = self.read(text, recent)
        if q is None:
            return None
        self.topic = q["sense"]
        if q.get("general"):
            return self._general(*q["general"])
        if q.get("who"):
            return self._who()
        if q["ever"]:
            return self._ever(q)
        if q["sense"] == "hear":
            return self._hear(q)
        return self._see(q)

    def _fresh(self, sense: str) -> Optional[dict]:
        s = self.last.get(sense)
        if s and self._clock() - s.get("t", 0) <= FRESH[sense]:
            return s
        return None

    def _sound_word(self, kind: str) -> str:
        return {"talking_s": "talking", "music_s": "music", "noise_s": "noise",
                "alarm_s": "an alarm", "silence_s": "quiet", "machine_s": "a machine humming"
                }.get(kind, self.L.word(kind))

    def _ever(self, q: dict) -> str:
        what = (q["kinds"] or q["colours"] or q["sights"] or
                (["moving_v"] if q["moving_q"] else []))[0]
        n = self.times(what)
        if q["sense"] == "hear":
            said = self._sound_word(what)
            if what == "silence_s":
                return f"Yes, it has been quiet {_times(n)}." if n else "It hasn't been quiet yet."
            return (f"Yes, I've heard {said} {_times(n)}." if n
                    else f"No, I haven't heard {said} yet.")
        if what in q["sights"]:
            w = self.L.word(what)
            said = f"{_article(w)} {w}"
        else:
            said = "something moving" if what == "moving_v" else f"something {self.L.word(what)}"
        return (f"Yes, I've seen {said} {_times(n)}." if n
                else f"No, I haven't seen {said} yet.")

    def _heard_count(self, kind: str, qual: str) -> Tuple[int, int]:
        """How often a kind of sound was heard with or without a quality (from what was
        heard, not from the starting map)."""
        held = tried = 0
        for op in self.L.journal:
            if op[0] == "link" and op[1] == kind and op[3] == qual and op[6] == "sensed":
                held += op[4]
                tried += op[5]
        return int(held), int(tried)

    def _general(self, kind: str, qual: str) -> str:
        """What the map holds about a kind of sound: the starting map's guess, moved by
        every time Agora heard one."""
        g = self.g
        said = MASS.get(kind) or f"{_article(self.L.word(kind))} {self.L.word(kind)}"
        q = self.L.word(qual)
        flip = None
        e = g.edge(kind, "has_property", qual) or g.edge(kind, "means", qual)
        if e is None:                          # 'is music quiet': read it off 'loud'
            for o in [x.dst for x in g.edges(qual, "opposite_of")] + [
                    x.src for x in g.incoming(qual, "opposite_of")]:
                if g.edge(kind, "has_property", o):
                    e, flip = g.edge(kind, "has_property", o), o
                    break
        if e is None:
            word = MASS.get(kind, self.L.word(kind))
            return f"I haven't heard enough {word} to say."
        f = 1.0 - e.f if flip else e.f
        held, tried = self._heard_count(kind, flip or qual)
        if flip:
            held = tried - held
        beat = qual == "rhythm_q"
        big = said[0].upper() + said[1:]
        if f >= 0.7:
            lead = f"Yes, {said} usually has a beat." if beat else f"Yes, {said} is usually {q}."
        elif f > 0.55:
            lead = f"Yes, {said} can have a beat." if beat else f"Yes, {said} can be {q}."
        elif f >= 0.45:
            lead = f"Sometimes. {big} can have a beat." if beat else f"Sometimes. {big} can be {q}."
        elif f > 0.3:
            lead = (f"Not usually. {big} doesn't often have a beat." if beat
                    else f"Not usually. {big} isn't often {q}.")
        else:
            lead = f"No, {said} usually has no beat." if beat else f"No, {said} usually isn't {q}."
        if tried:
            what = "had a beat" if beat else f"were {q}"
            lead += (f" Of the times I've heard {MASS.get(kind, 'one')}, {held} of {tried}"
                     f" {what}.")
        return lead

    def _who(self) -> str:
        """Talking is heard as talking; whose voice it is stays unknown unless that
        person agreed to be learned, and that is never done here."""
        s = self.last.get("hear")
        if s and s["what"][0] == "talking_s":
            return "I hear talking, but I don't know whose voice it is."
        return "I don't hear anyone talking right now."

    def _describe_sound(self, s: dict, now: bool) -> str:
        kind = s["what"][0]
        if kind == "silence_s":
            return "It's quiet." if now else "It was quiet."
        bits = []
        if s.get("loud") == "loud":
            bits.append("loud")
        elif s.get("loud") == "soft":
            bits.append("soft")
        tail = ""
        if s.get("beat"):
            tail = ", with a beat" if bits else " It has a beat." if now else " It had a beat."
        verb = "It's" if now else "It was"
        if bits:
            return f"{verb} {bits[0]}{tail}."
        return tail.strip()

    def _hear(self, q: dict) -> str:
        fresh = self._fresh("hear")
        s = fresh if (fresh and not q["past"]) else self.last.get("hear")
        if s is None:
            return "I haven't heard anything yet."
        now = s is fresh and not q["past"]
        kind = s["what"][0]
        when = "" if now else f" {_ago(self._clock() - s['t'])}"
        if q["loud_q"] and not q["kinds"]:
            asked_quiet = "quiet" in q["toks"] and "loud" not in q["toks"]
            loud = s.get("loud")
            if kind == "silence_s":
                return "Yes, it's quiet." if asked_quiet else "No, it's quiet."
            if loud is None or loud == "medium":
                return "It's in between, not loud and not quiet." if now else (
                    "It was in between, not loud and not quiet.")
            yes = (loud == "loud") != asked_quiet
            word = "loud" if loud == "loud" else "soft"
            return (f"Yes, it's {word}." if yes else f"No, it's {word}.") if now else (
                f"Yes, it was {word}." if yes else f"No, it was {word}.")
        if q["beat_q"] and not q["kinds"]:
            if s.get("beat") is None:
                return "There's no beat to it." if now else "There was no beat to it."
            if now:
                return "Yes, it has a beat." if s["beat"] else "No, there's no steady beat."
            return "Yes, it had a beat." if s["beat"] else "No, there was no steady beat."
        if q["kinds"] and not q["wh"] and not fresh and not q["past"]:
            return (f"No, I don't hear anything just now. The last thing I heard was "
                    f"{self._sound_word(kind)}{when}.")
        if q["kinds"] and not q["wh"]:
            asked = q["kinds"][0]
            heard = self._sound_word(kind)
            if asked == kind:
                return f"Yes, I hear {heard}." if now else f"Yes, I heard {heard}{when}."
            if kind == "silence_s":
                return "No, it's quiet." if now else f"No, it was quiet{when}."
            return f"No, I hear {heard}." if now else f"No, I heard {heard}{when}."
        if not fresh and not q["past"]:
            if kind == "silence_s":
                return f"Nothing just now. It was quiet{when}."
            return f"Nothing just now. The last thing I heard was {self._sound_word(kind)}{when}."
        if kind == "silence_s":
            return "It's quiet." if now else f"It was quiet{when}."
        heard = self._sound_word(kind)
        if s.get("sub") and s["sub"] in self.g.concepts:
            heard = self._kind_say(s["sub"])
        lead = f"I hear {heard}." if now else f"I heard {heard}{when}."
        more = self._describe_sound(s, now)
        if more and all(w in heard for w in re.findall(r"loud|soft", more)) and "beat" not in more:
            more = ""                          # 'the slow, soft kind of music. It's soft.'

        return f"{lead} {more}".strip()

    def _see(self, q: dict) -> str:
        fresh = self._fresh("see")
        s = fresh if (fresh and not q["past"]) else self.last.get("see")
        if s is None:
            return "I haven't seen anything stand out yet."
        now = s is fresh and not q["past"]
        when = "" if now else f" {_ago(self._clock() - s['t'])}"
        cols = [c for c in s["what"] if is_under(self.g, c, "colour") and c != "colour"]
        if q["colour_q"]:
            if not cols:
                return "I didn't notice a colour." if not now else "I don't notice a colour."
            name = COLOR_SAY.get(cols[0], self.L.word(cols[0]))
            return f"It's {name}." if now else f"It was {name}."
        said = s["say"]
        listed = said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]
        if (q["colours"] or q["moving_q"]) and not q["wh"] and not fresh and not q["past"]:
            return f"Nothing stands out just now. The last thing I noticed was {listed}{when}."
        if q["colours"] and not q["wh"]:
            asked = q["colours"][0]
            name = COLOR_SAY.get(asked, self.L.word(asked))
            if asked in cols:
                return f"Yes, I see something {name}." if now else f"Yes, I saw something {name}{when}."
            return (f"No, I don't see anything {name}." if now
                    else f"No, I didn't see anything {name}{when}.")
        if q["moving_q"] and not q["wh"]:
            moving = "moving_v" in s["what"]
            if now:
                return "Yes, something is moving." if moving else "No, nothing is moving."
            return f"Yes, something moved{when}." if moving else "No, nothing moved."
        if not said:
            return "I don't see anything new."
        if not fresh and not q["past"]:
            return f"Nothing new just now. The last thing I noticed was {listed}{when}."
        return f"I see {listed}." if now else f"I saw {listed}{when}."

    # ------------------------------------------------------------------ bringing to mind
    def _resolve(self, phrase: str) -> Optional[str]:
        """A phrase -> the concept it names, preferring one Agora has a gist of."""
        phrase = phrase.strip()
        if phrase in self.L.coined:
            return self.L.coined[phrase]
        if phrase.endswith("s") and phrase[:-1] in self.L.coined:
            return self.L.coined[phrase[:-1]]
        found = [c for _, ss in self.L.conv.words(phrase) for c in ss if c in self.g.concepts]
        if not found:
            return None
        with_gist = [c for c in found if c in self.gist.gists]
        if with_gist:
            return with_gist[0]
        usable = [c for c in found if self._is_thing(c) or is_under(self.g, c, "sound_c")
                  or is_under(self.g, c, "colour")]
        return usable[0] if usable else None

    def _say_of(self, c: str) -> str:
        if c in self.gist.gists and is_under(self.g, c, "sound_c") and c not in MASS and \
                any(e.dst in MASS or e.dst.endswith("_s") for e in self.g.edges(c, "is_a")):
            if c not in SOUND_KINDS.values():
                return self._kind_say(c)
        if c in MASS:
            return MASS[c]
        if is_under(self.g, c, "colour"):
            return COLOR_SAY.get(c, self.L.word(c))
        w = self.seen_as.get(c) or self.L.word(c)
        return f"the {w}" if self._is_thing(c) else w

    def _imagery(self, low: str) -> Optional[str]:
        for rx in IMAGINE:
            m = rx.match(low)
            if m:
                phrase = m.group(1) if rx is IMAGINE[0] else m.group(2)
                c = self._resolve(phrase)
                verb = m.group(2) if rx is IMAGINE[0] else ""
                if c is None:
                    words = re.findall(r"[a-z]+", phrase)
                    if len(words) != 1:
                        return None            # not a thing it can be asked to picture
                    w = words[0]
                    if verb.startswith("sound"):
                        return f"I haven't heard {_article(w)} {w} yet, so I can't bring it to mind."
                    return f"I haven't seen {_article(w)} {w} yet, so I can't picture one."
                self.topic = "see" if not is_under(self.g, c, "sound_c") else "hear"
                return self.bring_to_mind(c)
        m = WHICH.match(low)
        if m and m.group(1) in COMPARE:
            a, b = self._resolve(m.group(2)), self._resolve(m.group(3))
            if a and b:
                return self._which(m.group(1), a, b)
        for i, rx in enumerate(ALIKE):
            m = rx.match(low)
            if m:
                pa, pb = (m.group(1), m.group(3)) if i == 0 else (m.group(1), m.group(2))
                a, b = self._resolve(pa), self._resolve(pb)
                if a and b and (a in self.gist.gists or b in self.gist.gists):
                    return self._alike(a, b)
        m = KINDS.match(low)
        if m:
            c = self._resolve(m.group(1))
            if c and is_under(self.g, c, "sound_c"):
                return self._kinds_of(c)
        return None

    def bring_to_mind(self, c: str) -> str:
        """What Agora pictures or hears in its mind for a concept: read off its gist."""
        gs = self.gist.get(c)
        sound = is_under(self.g, c, "sound_c")
        said = self._say_of(c)
        if gs is None:
            if sound:
                return f"I haven't heard {said} yet, so I can't bring it to mind."
            what = said if not self._is_thing(c) else f"{_article(self.L.word(c))} {self.L.word(c)}"
            return f"I haven't seen {what} yet, so I can't picture it."
        if gs.sense == "sound":
            return self._mind_sound(c, gs, said)
        return self._mind_sight(c, gs, said)

    def _mind_sound(self, c: str, gs: Gist, said: str) -> str:
        m = gs.mean
        bits = []
        if "loudness" in m:
            bits.append("loud" if m["loudness"] >= 0.5 else "soft" if m["loudness"] <= 0.15 else "")
        if "pitch" in m:
            bits.append("high" if m["pitch"] >= 0.45 else "low" if m["pitch"] <= 0.2 else "")
        if "pace" in m:
            bits.append("fast" if m["pace"] >= 0.5 else "slow" if m["pace"] <= 0.2 else "")
        bits = [b for b in bits if b]
        tone = m.get("tone")
        tail = ""
        if tone is not None and tone >= 0.5:
            tail = ", with clear notes"
        elif tone is not None and tone <= 0.2:
            tail = ", without clear notes"
        if bits:
            body = (bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]) + tail
        else:
            body = "in between, not loud or soft, not fast or slow" + tail
        out = f"When I bring {said} to mind, it's {body}."
        subs = self._subs(c)
        times = f"I've heard it {_times(gs.n)}"
        if subs:
            kinds = [self._kind_say(x) for x in subs]
            out += f" {times}, and there's more than one kind: {self._list(kinds)}."
        else:
            out += f" {times}{self._varies(gs, 'sounds')}."
        return out

    def _mind_sight(self, c: str, gs: Gist, said: str) -> str:
        from engine.agora_senses import color_name
        m = gs.mean
        parts = []
        light = m.get("lightness")
        tone = "light" if light is not None and light >= 0.65 else (
            "dark" if light is not None and light <= 0.3 else "")
        if all(k in m for k in ("red", "green", "blue")):
            col = color_name(m["red"] * 255, m["green"] * 255, m["blue"] * 255)
            parts.append(f"{tone} {col}".strip())
        elif tone:
            parts.append(tone)
        where = self._layout(m)
        if where:
            parts.append(where)
        body = ", ".join(p for p in parts if p) or "hard to make out"
        out = f"When I picture {said}, it's {body}."
        out += f" I've seen it {_times(gs.n)}{self._varies(gs, 'looks')}."
        return out

    @staticmethod
    def _layout(m: Dict[str, float]) -> str:
        cells = [m.get(f"layout_{i}") for i in range(48)]
        if any(v is None for v in cells):
            return ""
        top, bottom = sum(cells[:24]) / 24, sum(cells[24:]) / 24
        left = sum(cells[r * 8 + col] for r in range(6) for col in range(4)) / 24
        right = sum(cells[r * 8 + col] for r in range(6) for col in range(4, 8)) / 24
        tb, lr = top - bottom, left - right
        if max(abs(tb), abs(lr)) < 0.1:
            return "about as light all over"
        if abs(tb) >= abs(lr):
            return "darker at the bottom" if tb > 0 else "darker at the top"
        return "darker on the right" if lr > 0 else "darker on the left"

    @staticmethod
    def _varies(gs: Gist, verb: str) -> str:
        if gs.n < 2:
            return ""
        v = gs.varies()
        if v < 0.05:
            return f", and it {verb} about the same each time"
        if v > 0.15:
            return f", and it {verb} quite different from time to time"
        return ""

    @staticmethod
    def _list(items: List[str]) -> str:
        return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]

    def _which(self, word: str, a: str, b: str) -> str:
        feat, sign = COMPARE[word]
        ga, gb = self.gist.get(a), self.gist.get(b)
        sa, sb = self._say_of(a), self._say_of(b)
        for x, gx, sx in ((a, ga, sa), (b, gb, sb)):
            if gx is None or feat not in gx.mean:
                if gx is None:
                    return (f"I haven't heard {sx} yet, so I can't say."
                            if is_under(self.g, x, "sound_c") else
                            f"I haven't seen {sx} yet, so I can't say.")
                return f"I don't keep that about {sx}, so I can't say."
        da, db = ga.mean[feat], gb.mean[feat]
        if abs(da - db) < 0.05:
            return f"They're about the same, from what I {'heard' if ga.sense == 'sound' else 'saw'}."
        win = sa if (da - db) * sign > 0 else sb
        return f"{win[0].upper() + win[1:]} is {word}, from what I {'heard' if ga.sense == 'sound' else 'saw'}."

    def _alike(self, a: str, b: str) -> str:
        ga, gb = self.gist.get(a), self.gist.get(b)
        sa, sb = self._say_of(a), self._say_of(b)
        verb = "sound" if (ga or gb).sense == "sound" else "look"
        missing = a if ga is None else b if gb is None else None
        if missing:
            sm = self._say_of(missing)
            return (f"I haven't heard {sm} yet, so I can't say." if verb == "sound"
                    else f"I haven't seen {sm} yet, so I can't say.")
        d = gist_distance(ga, gb)
        if d is None:
            return "I can't compare them."
        lead = ("Yes, they " + verb + " very alike." if d < 0.1 else
                "A little." if d < VIGIL else "No, not much.")
        diff = self._biggest_difference(ga, gb, sa, sb)
        return f"{lead} {diff}".strip()

    def _biggest_difference(self, ga: Gist, gb: Gist, sa: str, sb: str) -> str:
        from engine.agora_senses import color_name
        big = lambda x: x[0].upper() + x[1:]
        if ga.sense == "sight":
            if all(k in ga.mean and k in gb.mean for k in ("red", "green", "blue")):
                ca = color_name(*(ga.mean[k] * 255 for k in ("red", "green", "blue")))
                cb = color_name(*(gb.mean[k] * 255 for k in ("red", "green", "blue")))
                if ca != cb:
                    return f"{big(sa)} is {ca} and {sb} is {cb}."
            la, lb = ga.mean.get("lightness"), gb.mean.get("lightness")
            if la is not None and lb is not None and abs(la - lb) >= 0.1:
                return f"{big(sa)} is {'lighter' if la > lb else 'darker'}."
            return ""
        words = {"loudness": ("louder", "softer"), "pace": ("faster", "slower"),
                 "pitch": ("higher", "lower"), "tone": ("more tuneful", "rougher")}
        diffs = sorted(((abs(ga.mean[k] - gb.mean[k]), k) for k in words
                        if k in ga.mean and k in gb.mean), reverse=True)
        if diffs and diffs[0][0] >= 0.1:
            k = diffs[0][1]
            return f"{big(sa)} is {words[k][0] if ga.mean[k] > gb.mean[k] else words[k][1]}."
        return ""

    def _kinds_of(self, c: str) -> str:
        said = self._say_of(c)
        subs = self._subs(c)
        if not self.gist.get(c):
            return f"I haven't heard {said} yet."
        if not subs:
            return f"Just one so far. All the {said} I've heard is alike enough to be one kind."
        kinds = [self._kind_say(x) for x in subs]
        return f"{len(subs) + 1} so far: {self._list(kinds)}, and the rest of the {said} I've heard."

    # ------------------------------------------------------------------ being told a name
    def _naming(self, low: str) -> Optional[str]:
        """'That's jazz', said just after talk of what Agora hears or sees: the moment it
        is perceiving gets that name, and its gist starts from what it holds now."""
        m = NAMING.match(low)
        if not m:
            return None
        word = m.group(1)
        if word in ("it", "that", "this", "fine", "right", "true", "good", "ok", "okay"):
            return None
        held = self.held.get(self.topic or "")
        if not held:
            return None
        c, x = held
        if self.topic == "hear":
            if word in self.L.coined or self.g.lexicon.get(word):
                return None                    # a word it already knows: not a new name
            kind = c if c in SOUND_KINDS.values() else next(
                (e.dst for e in self.g.edges(c, "is_a")), c)
            if kind == "talking_s":
                return "I hear talking, but I don't learn whose voice it is."
            sub = c if c not in SOUND_KINDS.values() and not self._named(c) else None
            if sub is None:
                sub = self._new_kind(kind, x)
            self.L._name(word, sub, True, "named by you")
            self.L._link(ME, "perceives", sub, 1.0, 1.0, "sensed")
            return f"Got it: {word}, a kind of {MASS.get(kind, self.L.word(kind))}."
        # a sight: the thing in view gets the name, and its gist starts here
        known = [cc for cc in self.g.lexicon.get(word, []) if self._is_thing(cc)]
        node = known[0] if known else f"seen_{word}"
        if node not in self.g.concepts:
            self.L._add(node, ["Perception"], {}, "thing", "Perception")
            self.L._link(node, "is_a", "seen_thing", 1.0, 2.0, "sensed")
            self.L._name(word, node, True, "named by you")
        if x:
            self._fold(node, "sight", x)
            self.gist.save()
        self.L._link(ME, "perceives", node, 1.0, 1.0, "sensed")
        return f"Got it: {_article(word)} {word}. I'll keep a picture of it in mind."
