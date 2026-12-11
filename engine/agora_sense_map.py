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

import re
import time
from typing import Dict, List, Optional, Tuple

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

    def observe(self, seen: Optional[List[str]] = None,
                sound: Optional[dict] = None) -> List[str]:
        """Take in what was seen (labels) and heard (kind, loudness, rhythm) this turn.
        Returns the concepts perceived. Nothing is written when nothing changed."""
        now = self._clock()
        got: List[str] = []
        sights: List[Tuple[str, str]] = []
        for label in (seen or [])[:3]:
            c = self._concept_for(label)
            if c and c[0] not in [s[0] for s in sights]:
                sights.append(c)
        if sights:
            scene = {"what": [c for c, _ in sights], "say": [s for _, s in sights], "t": now}
            got += self._log_scene("see", scene, [c for c, _ in sights])
        if sound and sound.get("kind") in SOUND_KINDS:
            kind = SOUND_KINDS[sound["kind"]]
            rms = sound.get("loudness")
            loud = None
            if isinstance(rms, (int, float)) and rms > 0 and kind != "silence_s":
                loud = "loud" if rms >= LOUD else ("soft" if rms < SOFT else "medium")
            beat = bool(sound.get("rhythm")) if kind not in ("silence_s", "talking_s") else None
            scene = {"what": [kind], "loud": loud, "beat": beat, "t": now}
            got += self._log_scene("hear", scene, [kind], loud, beat)
        return got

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
        lead = f"I hear {self._sound_word(kind)}." if now else (
            f"I heard {self._sound_word(kind)}{when}.")
        more = self._describe_sound(s, now)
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
