"""Agora's sense of itself: what it can do, what it has done and learned, said as "I".

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir, Dec 17: "The Ai also doesn't speak as if it's learned or anything I'm noticing a huge
lack of self awareness ... I would appreciate the fixes attack the broader scope of the
problem not just scripted responses put in to provide when I bring up something it failed
to respond properly to before. No shortcuts."

Until now each question about Agora had its own answer: one pattern for "can you hear
me", another for "can you hear your own voice", a stock line for "what do you know". This
module replaces those with one self-model that every question about Agora is answered
from, the way people answer from what they know of themselves rather than from lines.
It is built from methods others have used:

  1. A memory stream of its own experience (Park et al. 2023, Generative Agents): each
     lesson it read, with when, from what, and the facts it took in, kept in its own words
     of the time. Asked what it learned, it retrieves by relevance to the question, how
     recent the memory is, and how much it learned (their three scores), and answers from
     what comes back.
  2. Memory about itself kept apart from memory about others (Xu et al. 2022, "Beyond
     Goldfish Memory", keep each speaker's persona facts separately): what the owner said
     lives in the mind hub (engine/agora_mind.py); what Agora did and learned lives here,
     with Agora as the one it is about, so it speaks of it as "I".
  3. A model of its own abilities read off its live state, not stored replies
     (metacognition: Cox 2005, an agent that knows what it can and cannot do and why). Each
     ability is its organ and the doings that use it; asked "can you X", it finds the
     ability by the doing (a word it doesn't list is reached through the word pack, as
     "listen" reaches hear), looks at that organ now, and says what it finds. What the
     question is about (you, me, myself) is read the same way for every ability.
  4. Where a belief came from (NELL and Knowledge-Based Trust keep a source per belief):
     the facts it learned in a lesson carry the lesson, so "how do you know that" has an
     answer.

What it keeps is the conclusion and where it came from, never a recording or an image
(Sir's transient reasoning rule): lesson facts as map ids and the lesson's own sentence.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

SELF_FILE = "self.json"
MAX_EPISODES = 400                 # lessons kept; older ones fold away
MAX_FACTS = 60                     # facts kept per lesson
DAY = 86400.0
RECENCY_HALF_LIFE = 3 * DAY        # how fast an old memory gives way to a new one

# Its body: each ability, the organ it uses, the doings that name it, and what is true of
# it by how Agora is made (not a reply: a fact the answer is built from).
ABILITIES: Dict[str, Dict[str, object]] = {
    "hear": {"organ": "microphone", "verbs": ("hear", "listen"),
             "via": "through the microphone", "how": "as words",
             # offline_ai_audio_engine: recognition is paused while it speaks
             "own": "I stop listening while I'm speaking, so I don't hear my own voice",
             "own_object": "my own voice"},
    "see": {"organ": "camera", "verbs": ("see", "look", "watch", "view", "notice"),
            "via": "through the camera", "how": "",
            "own": "my camera looks out from the phone, so I can't see myself",
            "own_object": "myself"},
    "speak": {"organ": "voice", "verbs": ("speak", "talk", "say"),
              "via": "out loud", "how": "in the voice I was born with",
              "own": "",
              "own_object": ""},
    "read": {"organ": "", "verbs": ("read",),
             "via": "", "how": "the classes you give me and what you type",
             "own": "", "own_object": ""},
    # remembering what the owner said is the mind hub's to answer (engine/agora_mind.py)
    "learn": {"organ": "", "verbs": ("learn",),
              "via": "", "how": "from what you tell me, what I see and hear, and my classes",
              "own": "", "own_object": ""},
    "understand": {"organ": "", "verbs": ("understand", "follow", "get"),
                   "via": "", "how": "as far as the words I know go; when I don't know one, I ask",
                   "own": "", "own_object": ""},
}
OWNER_WORDS = re.compile(r"^(?:me|us|my (?:voice|face|words)|what i say|i|when i talk|"
                         r"me talking|me speaking|me now|me ok|me okay|me clearly|me well)\b")
SELF_WORDS = re.compile(r"^(?:yourself|your (?:own )?(?:voice|self|face|words)|you talking|"
                        r"you speaking|your own)\b")

CAN = re.compile(r"^(?:can|could|do|did|will|would|are|were) you (?:be able to |able to )?"
                 r"(?P<rest>.+?)[?.!]*$")
LEARNED = re.compile(
    r"^(?:so |and |hey |okay |ok )?(?:what|which things?) (?:else )?(?:have|did|had) you "
    r"(?:learn(?:ed|t)?|pick(?:ed)? up|been learning)(?P<tail>.*?)[?.!]*$"
    r"|^(?:tell me |so )?what you(?:'ve| have)? learn(?:ed|t)(?P<tail2>.*?)[?.!]*$"
    r"|^(?:did|have) you learn(?:ed|t)? (?:anything|something)(?: new)?(?P<tail3>.*?)[?.!]*$")
KNOW = re.compile(
    r"^(?:so |and )?(?:what|which things?) (?:else )?do you (?:know|understand)"
    r"(?: about (?P<x>.+?))?[?.!]*$"
    r"|^(?:tell me )?what you know(?: about (?P<x2>.+?))?[?.!]*$"
    r"|^do you know (?:anything|much|something) about (?P<x3>.+?)[?.!]*$")
HOW_KNOW = re.compile(r"^how (?:do|did) you know(?: (?:that|this|it|about (?P<x>.+?)))?[?.!]*$"
                      r"|^where did you (?:learn|hear|get) (?:that|this|it)[?.!]*$")
# Open questions about Agora as a whole: what it can do, and who or what it is. Answered
# from its body (ABILITIES and the organs' states now) and its record (say_self), never a
# stock line: before (Dec 19 whole-app drive) "what can you do?" got "I don't know that one
# yet" and "tell me something about yourself" got "Huh. That makes sense."
ABLE = re.compile(r"^what (?:else |all |kinds? of things |things )?(?:can|could) you do"
                  r"(?: for me)?[?.!]*$"
                  r"|^what (?:are you able to do|are you capable of|are you good at|do you do)"
                  r"[?.!]*$")
ABOUT = re.compile(r"^(?:can you |could you |will you )?(?:tell me |say |share )"
                   r"(?:something |a (?:little |bit |few things )?(?:more )?|more )?"
                   r"about (?:yourself|you)[?.!]*$"
                   r"|^(?:who|what) are you[?.!]*$"
                   r"|^(?:describe|introduce) yourself[?.!]*$")
WHEN = {"today": (0, 0), "tonight": (0, 0), "this morning": (0, 0), "yesterday": (1, 1),
        "this week": (0, 6), "lately": (0, 6), "recently": (0, 6)}
ARTICLES = ("a ", "an ", "the ", "some ", "any ")


def _gerund(phrase: str) -> str:
    """'hold water' -> 'holding water': what a thing is used for, said as a doing."""
    words = phrase.split()
    if not words or words[0].endswith("ing"):
        return phrase
    w = words[0]
    if w.endswith("e") and not w.endswith(("ee", "ye", "oe")) and len(w) > 2:
        w = w[:-1] + "ing"
    elif (len(w) <= 4 and len(w) >= 3 and w[-1] not in "aeiouwxy" and w[-2] in "aeiou"
          and w[-3] not in "aeiou"):
        w = w + w[-1] + "ing"                         # cut -> cutting, stop -> stopping
    else:
        w = w + "ing"
    return " ".join([w] + words[1:])


class SelfModel:
    """Agora's record of itself and the one place questions about it are answered from."""

    def __init__(self, data_dir: str, language, clock: Callable[[], float] = time.time):
        self.dir = data_dir
        self.L = language
        self.clock = clock
        self.episodes: List[Dict] = []
        self.body: Optional[Callable[[], Dict[str, Dict]]] = None   # live organ states
        self.has_assistant: Optional[Callable[[], bool]] = None
        self.mentioned: Dict[str, float] = {}     # fact keys it brought up, and when
        self.last_facts: List[Tuple[str, str, str, bool, str]] = []   # what it last said
        self.load()

    # ------------------------------------------------------------------ keeping
    def _path(self) -> str:
        return os.path.join(self.dir, SELF_FILE)

    def load(self) -> None:
        try:
            with open(self._path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            self.episodes = list(data.get("episodes", []))
            for ep in self.episodes:                 # no lesson text is kept, only the facts
                for f in ep.get("facts", []):
                    if len(f) > 4:
                        f[4] = ""
            self.mentioned = dict(data.get("mentioned", {}))
        except (OSError, ValueError):
            self.episodes, self.mentioned = [], {}

    def save(self) -> None:
        try:
            os.makedirs(self.dir, exist_ok=True)
            tmp = self._path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"episodes": self.episodes[-MAX_EPISODES:],
                           "mentioned": self.mentioned}, f)
            os.replace(tmp, self._path())
        except OSError as e:
            logger.warning(f"[SELF] not saved: {e}")

    def note_lesson(self, plan: Dict, report: Dict) -> Dict:
        """A lesson it just read, as it lived it: what, when, and what it took in."""
        # the facts as the map holds them; no line of the lesson is kept (the transient
        # rule: conclusions and patterns stay, the material read goes)
        facts = [[f["s"], f["r"], f["o"], bool(f["yes"]), ""]
                 for f in plan.get("take", [])][:MAX_FACTS]
        words = sorted({op[1] for op in plan.get("ops", []) if op[0] == "name" and op[3]})
        ep = {"kind": "lesson", "t": round(self.clock(), 1),
              "name": plan.get("name") or report.get("name") or "a lesson",
              "class_id": plan.get("class_id", ""),
              "read_before": bool(report.get("read_before")),
              "learned": int(report.get("taken_in", len(facts))),
              "known_before": int(report.get("known_before", 0)),
              "rules": len(report.get("rules") or []),
              "words": words[:30], "facts": facts}
        self.episodes.append(ep)
        self.episodes = self.episodes[-MAX_EPISODES:]
        self.save()
        return ep

    def note_talk(self, learned: List) -> Optional[Dict]:
        """What the owner taught it in talk ('a kitten is small'), kept as that day's talk,
        the way a lesson is kept: the facts as the map holds them, no sentence kept. Before
        (Dec 19 whole-app drive), told three things and asked "what have you learned
        today?", it said it had learned nothing without a lesson."""
        facts = [[s, r, o, True, ""] for s, r, o in learned
                 if r not in ("was_taken_for", "names")]
        if not facts:
            return None
        now = round(self.clock(), 1)
        ep = next((e for e in reversed(self.episodes) if e.get("kind") == "talk"
                   and self._days_ago(e["t"]) == 0), None)
        if ep is None:
            ep = {"kind": "talk", "t": now, "name": "what you told me", "class_id": "",
                  "read_before": False, "learned": 0, "known_before": 0, "rules": 0,
                  "words": [], "facts": []}
            self.episodes.append(ep)
        have = {(f[0], f[1], f[2]) for f in ep["facts"]}
        new = [f for f in facts if (f[0], f[1], f[2]) not in have]
        ep["facts"] = (ep["facts"] + new)[-MAX_FACTS:]
        ep["learned"] = int(ep.get("learned", 0)) + len(new)
        ep["t"] = now
        self.episodes = self.episodes[-MAX_EPISODES:]
        self.save()
        return ep

    # ------------------------------------------------------------------ words
    def _np(self, c: str) -> str:
        try:
            return self.L.np(c)
        except Exception:
            return c.replace("_", " ")

    def _w(self, c: str) -> str:
        try:
            return self.L.word(c)
        except Exception:
            return c.replace("_", " ")

    def fact_words(self, s: str, r: str, o: str, yes: bool = True, said: str = "") -> str:
        """A fact as a clause, in the map's own words for its concepts. A word the lesson
        used has a sense of its own on the map once it was learned by it (the classroom's
        _own_senses), so what it says is what it learned: 'a baby needs care'."""
        g = self.L.g
        S, O = self._np(s), self._w(o)
        neg = not yes
        sort = g.concepts[o].sort if o in g.concepts else ""
        if r == "is_a":
            return f"{S} is{' not' if neg else ''} {self._np(o)}"
        if r == "has_property":
            pos = set()
            try:
                pos = self.L.grounder._pos(self._w(o))
            except Exception:
                pass
            # a describing word says what it is ('a frown is unhappy'); a thing it has
            if sort in ("quality", "state") or ("a" in pos and "n" not in pos):
                return f"{S} is{' not' if neg else ''} {O}"
            return f"{S} {'has no' if neg else 'has'} {O}"
        if r in ("needs", "causes"):
            return f"{S} {('does not ' + r[:-1]) if neg else r} {O}"
        if r == "used_for":
            return f"{S} is{' not' if neg else ''} used for {_gerund(O)}"
        if r == "made_of":
            return f"{S} is{' not' if neg else ''} made of {O}"
        if r == "part_of":
            return f"{S} is{' not' if neg else ''} part of {self._np(o)}"
        if r == "capable_of":
            return f"{S} {'cannot' if neg else 'can'} {O}"
        if r == "can_be":
            return f"{S} {'cannot' if neg else 'can'} be {O}"
        if r == "opposite_of":
            return f"{self._w(s)} is{' not' if neg else ''} the opposite of {O}"
        if r == "similar_to":
            return f"{self._w(s)} is{' not' if neg else ''} like {O}"
        return f"{S} {'not ' if neg else ''}{r.replace('_', ' ')} {self._np(o)}"

    @staticmethod
    def _list(items: List[str]) -> str:
        items = [i for i in items if i]
        if len(items) <= 1:
            return "".join(items)
        return ", ".join(items[:-1]) + " and " + items[-1]

    def _ago(self, t: float) -> str:
        now = self.clock()
        days = int(time.strftime("%j", time.localtime(now))) - int(time.strftime("%j", time.localtime(t)))
        if time.localtime(now).tm_year != time.localtime(t).tm_year:
            days = int((now - t) // DAY) + 1
        if days <= 0:
            return "today"
        if days == 1:
            return "yesterday"
        if days < 7:
            return f"{days} days ago"
        return time.strftime("on %b %d", time.localtime(t)).replace(" 0", " ")

    # ------------------------------------------------------------------ retrieval
    def _concepts_in(self, text: str) -> List[str]:
        try:
            return [c for _, ss in self.L.conv.words(text) for c in ss]
        except Exception:
            return []

    def recall(self, about: str = "", days: Optional[Tuple[int, int]] = None,
               source: str = "", limit: int = 3) -> List[Dict]:
        """Lessons that bear on a question, best first: relevance to what it asks about,
        recency, and how much the lesson gave (Park et al. 2023 score memories by the same
        three)."""
        now = self.clock()
        want = set(self._concepts_in(about)) if about else set()
        words = set(re.findall(r"[a-z]+", about.lower())) if about else set()
        src = source.lower()
        out = []
        for ep in self.episodes:
            if days is not None and not days[0] <= self._days_ago(ep["t"]) <= days[1]:
                continue
            if src and src not in ep.get("name", "").lower() and src not in ep.get("class_id", ""):
                continue
            said_as = lambda f: set(re.findall(r"[a-z]+", f"{self._w(f[0])} {self._w(f[2])}".lower()))
            hits = [f for f in ep["facts"] if want & {f[0], f[2]} or words & said_as(f)] \
                if about else ep["facts"]
            if about and not hits:
                continue
            relevance = len(hits) / max(1, len(ep["facts"])) if about else 0.5
            recency = 0.5 ** ((now - ep["t"]) / RECENCY_HALF_LIFE)
            importance = min(1.0, ep.get("learned", 0) / 20.0)
            out.append((relevance + recency + importance, ep, hits))
        out.sort(key=lambda x: -x[0])
        return [dict(ep, hits=hits) for _, ep, hits in out[:limit]]

    def _days_ago(self, t: float) -> int:
        now = self.clock()
        return max(0, int(time.strftime("%j", time.localtime(now))) -
                   int(time.strftime("%j", time.localtime(t)))) \
            if time.localtime(now).tm_year == time.localtime(t).tm_year \
            else int((now - t) // DAY) + 1

    def _fresh_facts(self, facts: List[List], n: int) -> List[List]:
        """Facts to tell, the ones it hasn't just told first, so asking twice gets more."""
        key = lambda f: f"{f[0]}|{f[1]}|{f[2]}"
        ordered = sorted(facts, key=lambda f: self.mentioned.get(key(f), 0.0))
        out, said = [], set()
        for f in ordered:                    # one statement may give two facts: tell it once
            words = self.fact_words(*f)
            if words in said:
                continue
            said.add(words)
            out.append(f)
            if len(out) >= n:
                break
        return out

    def _told(self, facts: List[List]) -> None:
        now = self.clock()
        for f in facts:
            self.mentioned[f"{f[0]}|{f[1]}|{f[2]}"] = round(now, 1)
        self.last_facts = [tuple(f) for f in facts]
        if len(self.mentioned) > 2000:
            for k in sorted(self.mentioned, key=self.mentioned.get)[:500]:
                self.mentioned.pop(k, None)
        self.save()

    # ------------------------------------------------------------------ answering
    def answer(self, text: str) -> Optional[str]:
        """A question about Agora, answered from this model, or None."""
        low = re.sub(r"\s+", " ", (text or "").strip().lower())
        low = re.sub(r"^(?:(?:yeah|yes|no|nah|so|ok|okay|well|and|um|uh|oh|hey|alright|like|but)[, ]+)+",
                     "", low)
        m = LEARNED.match(low)
        if m:
            return self.say_learned(next((g for g in m.groups() if g), "") or "")
        m = HOW_KNOW.match(low)
        if m:
            return self.say_how_known(m.group("x") or "")
        m = KNOW.match(low)
        if m:
            x = next((g for g in (m.group("x"), m.group("x2"), m.group("x3")) if g), "")
            return self.say_known(x)
        if ABLE.match(low):
            return self.say_abilities()
        if ABOUT.match(low):
            return self.say_about()
        m = CAN.match(low)
        if m:
            return self.say_can(m.group("rest"))
        return None

    # what can you do / tell me about yourself
    def say_abilities(self) -> str:
        """Each ability it has, said from its body, with an organ that is off now named."""
        doing = {"hear": "hear you through the microphone",
                 "see": "see through the camera",
                 "speak": "talk out loud in the voice I was born with",
                 "read": "read the classes you give me",
                 "learn": "learn from what you tell me and what I see and hear"}
        can, off = [], []
        for name, phrase in doing.items():
            state = self._state(name)
            if state is not None and not state.get("on", True):
                why = state.get("why") or ""
                off.append(f"my {ABILITIES[name]['organ'] or name} isn't working right now"
                           + (f" ({why})" if why else ""))
            else:
                can.append(phrase)
        text = f"I can {self._list(can)}." if can else "Right now I can't do much."
        if off:
            text += " " + self._list(off)[0].upper() + self._list(off)[1:] + "."
        text += f" I understand {ABILITIES['understand']['how']}."
        return text

    def say_about(self) -> str:
        """Who it is, from its record: its name, what it knows, what it has read and been
        taught."""
        name = getattr(self, "name", "") or ""
        return (f"I'm {name}. " if name else "") + self.say_self()

    # can you ...
    def _ability(self, verb: str) -> Optional[Tuple[str, str]]:
        """The ability a doing word names, and the doing as it says it ('hearing' ->
        hear). A doing it doesn't list is reached one step through the word pack,
        keeping to doing senses ('perceive' -> see)."""
        G = getattr(self.L, "grounder", None)
        lemma = G.lemma(verb) if G is not None else verb
        forms = [lemma, verb, re.sub(r"(ing|ed|s)$", "", verb), re.sub(r"(ing|ed)$", "e", verb)]
        for f in forms:
            for name, a in ABILITIES.items():
                if f in a["verbs"]:
                    return name, f
        if G is None:
            return None
        try:
            for y, how, flips in G._neighbours(lemma, "v"):
                if flips:
                    continue
                for name, a in ABILITIES.items():
                    if y in a["verbs"]:
                        return name, y
        except Exception:
            return None
        return None

    def _state(self, ability: str) -> Optional[Dict]:
        if self.body is None:
            return None
        try:
            return (self.body() or {}).get(ability)
        except Exception:
            return None

    def say_can(self, rest: str) -> Optional[str]:
        toks = rest.split()
        if not toks:
            return None
        found = self._ability(toks[0])
        if found is None:
            return None
        name, lemma = found
        a = ABILITIES[name]
        obj = re.sub(r"^(?:to|at|for|with) ", "", " ".join(toks[1:]))
        if obj and SELF_WORDS.match(obj):
            if a["own"]:
                return f"No. {a['own'][0].upper() + a['own'][1:]}."
            return None
        state = self._state(name)
        organ = a["organ"]
        whom = "you" if obj and OWNER_WORDS.match(obj) else (obj if obj else "")
        did = f"{lemma} {whom}".strip()
        if state is not None and not state.get("on", True):
            why = state.get("why") or ""
            return (f"Not right now. My {organ} isn't working"
                    + (f": {why}." if why else ".")) if organ else f"Not right now{': ' + why if why else ''}."
        if name == "see" and state is not None and whom == "you":
            faces = state.get("faces")
            if faces == 0:
                return "My camera's on, but I don't see a face right now. Are you in front of it?"
            if faces:
                return "Yes, I can see you right now."
        how = f", {a['how']}" if a["how"] and name != "read" else (f" {a['how']}" if a["how"] else "")
        via = f" {a['via']}" if a.get("via") else ""
        if name == "hear" and whom == "you":
            return f"Yes, I can hear you{via}{how}. If I miss part of what you say, say it again."
        if whom and whom != "you":
            # 'can you learn French' is not a question of its body, and 'do you hear an
            # alarm' or 'can you see anything' asks what its senses meet now, which is
            # theirs to answer from what is coming in, not this record's
            return None
        return f"Yes, I can {did}{via}{how}." if did else None

    # what have you learned ...
    def say_learned(self, tail: str) -> str:
        tail = tail.strip()
        days = next((d for w, d in WHEN.items() if w in tail), None)
        about = ""
        m = re.search(r"\babout (.+)$", tail)
        if m:
            about = m.group(1)
        source = ""
        m = re.search(r"\bfrom (?:the |your |that )?(.+?)(?: class| lesson)?$", tail)
        if m and m.group(1) not in ("class", "classes", "lesson", "lessons", "me", "you"):
            source = m.group(1)
        eps = self.recall(about=about, days=days, source=source, limit=6)
        if re.search(r"\b(?:class|classes|lesson|lessons)\b", tail):
            eps = [e for e in eps if e.get("kind") != "talk"]   # 'in class': lessons only
        eps = eps[:3]
        if not eps:
            if days is not None or about or source:
                last = self.recall(limit=1)
                if last:
                    ep = last[0]
                    f = self._fresh_facts(ep["facts"], 1)
                    self._told(f)
                    told = f" The last thing I learned was that {self.fact_words(*f[0])}," \
                           f" from {ep['name']} {self._ago(ep['t'])}." if f else ""
                    what = f"about {about}" if about else (f"from {source}" if source else "then")
                    return f"Nothing {what} that I can find.{told}"
            return ("I haven't had a lesson yet, so mostly what I've learned is from you. "
                    "Give me a class and I'll tell you what I took from it.")
        ep = eps[0]
        facts = ep["hits"] or ep["facts"]
        pick = self._fresh_facts(facts, 3)
        self._told(pick)
        when = self._ago(ep["t"])
        clauses = self._list([self.fact_words(*f) for f in pick])
        if ep.get("read_before") and not ep.get("learned"):
            head = (f"{when.capitalize()} I read {ep['name']} again; I already knew it, so "
                    f"nothing new, but I'm surer now")
            return head + (f" that {clauses}." if clauses else ".")
        n = ep.get("learned", len(facts))
        if ep.get("kind") == "talk":
            head = f"{when.capitalize()} you told me {n} thing{'s' if n != 1 else ''}"
        else:
            head = f"{when.capitalize()} I read {ep['name']} and learned {n} thing{'s' if n != 1 else ''}"
        if clauses:
            head += f", like that {clauses}"
        head += "."
        if len(eps) > 1 and not about:
            others = self._list(sorted({e["name"] for e in eps[1:] if e["name"] != ep["name"]
                                        and e.get("kind") != "talk"}))
            if others:
                head += f" I also read {others}."    # ranked by score, not by time
            talk = next((e for e in eps[1:] if e.get("kind") == "talk"), None)
            if talk is not None and ep.get("kind") != "talk":
                f = self._fresh_facts(talk.get("hits") or talk["facts"], 1)
                if f:
                    self._told(f)
                    head += f" You also told me that {self.fact_words(*f[0])}."
        if ep.get("rules"):
            head += f" I drew {ep['rules']} rule{'s' if ep['rules'] != 1 else ''} of my own from it."
        return head

    # what do you know ...
    def _map_facts(self, c: str, n: int) -> List[List]:
        g = self.L.g
        out = []
        for e in g.edges(c):
            if e.kind in ("is_a",) and e.dst in ("thing", "abstract", "event", "quality_c"):
                continue
            if e.f < 0.5 or e.total <= 0.0:
                continue
            out.append(([e.src, e.kind, e.dst, True, ""], e.total))
        out.sort(key=lambda x: -x[1])
        return [f for f, _ in out[: n * 3]]

    def _learned_said(self, key: Tuple[str, str, str]) -> Tuple[str, Optional[Dict]]:
        for ep in reversed(self.episodes):
            for f in ep["facts"]:
                if (f[0], f[1], f[2]) == key:
                    return f[4], ep
        return "", None

    def say_known(self, about: str) -> str:
        about = about.strip()
        for a in ARTICLES:
            if about.startswith(a):
                about = about[len(a):]
        if about in ("you", "yourself", "me", "myself"):
            return self.say_self() if about in ("you", "yourself") else ""
        if not about:
            return self.say_self()
        cs = [c for c in self._concepts_in(about) if c in self.L.g.concepts]
        facts: List[List] = []
        for c in cs[:2]:
            facts += self._map_facts(c, 3)
        if not facts:
            return f"Not much about {about} yet. What can you tell me about it?"
        pick = self._fresh_facts(facts, 3)
        parts, from_class = [], []
        for f in pick:
            said, ep = self._learned_said((f[0], f[1], f[2]))
            parts.append(self.fact_words(f[0], f[1], f[2], f[3], said))
            if ep is not None:
                from_class.append(ep["name"])
        self._told(pick)
        text = f"I know that {self._list(parts)}."
        if from_class:
            text += f" Some of that I learned in {self._list(sorted(set(from_class)))}."
        return text

    def say_self(self) -> str:
        L = self.L
        count = len(L.g.lexicon)
        shown = "{:,}".format(int(round(count, -2))) if count >= 100 else str(count)
        bits = [f"I know about {shown} words"]
        lessons = [e for e in self.episodes if e["kind"] == "lesson"]
        if lessons:
            names = []
            for e in reversed(lessons):
                if e["name"] not in names:
                    names.append(e["name"])
            last = lessons[-1]
            f = self._fresh_facts(last["facts"], 1)
            self._told(f)
            bits.append(f"I've read {len(names)} class{'es' if len(names) != 1 else ''}, "
                        f"most lately {names[0]}"
                        + (f", where I learned that {self.fact_words(*f[0])}" if f else ""))
        learned_words = set()
        for e in lessons:
            learned_words |= set(e.get("words", []))
        yours = [w for w in getattr(L, "coined", {}) if w not in learned_words][-2:]
        if yours:
            bits.append("you taught me " + self._list([f'"{w}"' for w in yours]))
        text = ". ".join(b[0].upper() + b[1:] for b in bits) + "."
        if not lessons and not yours:
            text += " Mostly I learn from you, so teach me something and I'll know it too."
        return text

    # how do you know ...
    def say_how_known(self, about: str) -> str:
        if about:
            cs = set(self._concepts_in(about))
            facts = [f for ep in reversed(self.episodes) for f in ep["facts"] if cs & {f[0], f[2]}]
        else:
            facts = list(self.last_facts)
        if not facts:
            return "I'm not sure where I got that. If you told me, then from you."
        f = facts[0]
        said, ep = self._learned_said((f[0], f[1], f[2]))
        if ep is not None:
            return (f"I learned that {self.fact_words(f[0], f[1], f[2], f[3], said)} in "
                    f"{ep['name']}, {self._ago(ep['t'])}.")
        e = self.L.g.edge(f[0], f[1], f[2])
        src = getattr(e, "source", "") if e is not None else ""
        if src == "told":
            return "You told me."
        if src.startswith("derived"):
            return "I worked it out from other things I know."
        return "I've known it since I was born; it's part of what I started with."

    # bringing it up in talk
    def share(self, text: str) -> Optional[Tuple[str, List]]:
        """Something it learned that bears on what was just said, in its own voice, if it
        hasn't brought that fact up in the last day: the line and the fact. This is how a
        lesson finds its way into talk. The fact counts as told only once it is said
        (see told)."""
        cs = set(self._concepts_in(text))
        if not cs:
            return None
        now = self.clock()
        for ep in reversed(self.episodes):
            for f in ep["facts"]:
                if not (cs & {f[0], f[2]}) or not f[3]:
                    continue
                if now - self.mentioned.get(f"{f[0]}|{f[1]}|{f[2]}", 0.0) < DAY:
                    continue
                return f"I learned in {ep['name']} that {self.fact_words(*f)}.", list(f)
        return None

    def told(self, fact: List) -> None:
        self._told([fact])
