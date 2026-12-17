"""Agora's classroom: datasets the owner feeds it, learned onto the same map.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked (Dec 13) for dataset inputs in a classroom tab: the owner picks files, Agora
processes and learns from them. How well a lesson takes depends on this Agora's own
abilities, which differ from one Agora to the next, and on the data itself. What it
gains grows the map, grows its reasoning and how it finds its way across the map, and the
transient reasoning rule (Sir, Dec 11) holds throughout.

How others do it, and what is taken from each:
  * NELL, the Never-Ending Language Learner (Carlson et al. 2010; Mitchell et al. 2015):
    what it reads becomes candidate beliefs, promoted only when the evidence for them is
    strong enough. Here a statement is a candidate; it is taken in only when this Agora's
    ability, the data's quality and how often the data says it are enough together.
  * Knowledge-Based Trust (Dong et al. 2015): a source is judged by how its checkable
    claims agree with what is already known. Here a dataset's trust is how often its
    statements agree with what the map already holds (with the benefit of the doubt for a
    dataset that only teaches new things), and how often it contradicts itself.
  * Curriculum learning (Bengio et al. 2009): easier lessons first. Statements whose words
    Agora already knows are read first, and those it could not read are read again at the
    end, once the earlier ones have taught it new words.

What decides how well a lesson takes:
  * its abilities: the specialization gain for the domain a statement belongs to (words:
    lexical, sounds and music: audio, colours and looks: visual, everything else: memory),
    scaled by how far that domain's competency has grown; a specialization's focus (a
    musician and kinds of music) sharpens it further;
  * the data: trust (agreement with what it knows), consistency (no statement against
    another), clarity (how much of it Agora could read), and how often a fact is stated.

What it does with a lesson:
  * facts become links on the map, weighted under the owner's own word, so what the owner
    says outweighs a dataset; a statement against something the owner told it or the map
    was born with is held back, never written over it;
  * new words become concepts, read the way talk teaches them (engine/agora_language.py);
  * reasoning: it practises on what it learned. For each fact it hides the fact, works it
    out from the rest of the map and checks against the data, crediting the methods that
    got it right; that is the record by which it chooses a route across the map for each
    kind of question (engine/concept_methods.py Applicator), kept per companion;
  * rules it draws itself: when members of a kind now share something, it concludes it of
    the kind (induction), written as its own conclusion.

Reading the same lesson again (Sir, Dec 16: "when I have it learn a lesson again it
reports the same learning results"). A second read is not a second witness, and it is not
the first read over again:
  * a source counts once. Knowledge-Based Trust and NELL weigh a claim by how many
    independent sources make it; the same file read twice is one source, so a re-read adds
    no evidence to what the file already taught, and a fact waiting on evidence keeps the
    support each source gave it, not the sum of every read;
  * what it already learned from the lesson is recognised as known, not taken in again;
  * a second read is a better read: it brings the words, facts, abilities and reasoning
    record the first read and everything since gave it. Facts it held back are weighed
    again, and its own reasoning now counts as a witness when it can work a fact out
    from the rest of the map (NELL's coupled learners corroborate each other);
  * practice goes first to what it couldn't work out last time (retrieval practice on
    errors, as in the Leitner system and Roediger and Karpicke 2006), so the report says
    what changed: how many of last time's misses it now gets.

The transient rule: the dataset is read, never kept. The reading and the practice run on a
scratch copy of the map (the workspace) that is let go when the lesson ends. What stays is
what the rule keeps: conclusions (links on the map), reasoning patterns (the methods' record
per kind of question), facts still waiting on evidence (as concepts and a count) and, for
each lesson, counts and quality figures, never its text. A fact read but not yet sure
enough waits: reading it again, in this dataset or another, can carry it over the line.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
import time
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

FILE_NAME = "classroom.json"
REASONING_FILE = "reasoning.json"          # kept in the map folder, read by MapTalk
MAX_BYTES = 2_000_000                      # a dataset larger than this is read in part
LESSON_SIZE = 400                          # statements taken per lesson; more in later parts
TAKE_IN = 0.30                             # how sure a candidate must be to be learned
LESSON_WEIGHT = 2.0                        # evidence of a fully sure lesson (owner's word: 4)
FOCUS_SHARPEN = 1.25                       # a specialization's own focus learns sharper
WAITING_MAX = 3000                         # facts kept waiting for more evidence
PRACTICE = 40                              # questions it practises on per lesson
REASONERS = ("analyst", "logician", "philosopher")   # practise twice as much
PRIOR_AGREE, PRIOR_SEEN = 3.0, 4.0         # trust's benefit of the doubt: 0.75 untested
CORROBORATE = 120                          # held facts it tries to work out itself per read
SOURCE_KEYS = 2 * LESSON_SIZE              # facts remembered per lesson part, as map keys
KEPT = ("told", "authored", "given", "pack", "class")  # sources a lesson never overrides
# kinds too broad to draw a rule about from a lesson
BROAD = {"thing", "entity", "artifact", "abstract_thing", "object", "living_thing", "tool",
         "substance", "material", "event", "agent", "person", "place", "piece", "part"}

# A statement's domain picks the ability it is learned with.
DOMAIN_GAIN = {"words": "lexical", "audio": "audio", "visual": "visual", "knowledge": "memory"}
DOMAIN_COMPETENCY = {"words": "literacy", "audio": "audio", "visual": "visual",
                     "knowledge": "grounding"}
VISUAL_DIMS = {"hue", "sat", "value", "brightness", "shape", "roundness"}
VISUAL_WORDS = {"transparent", "shiny", "bright", "dark", "round", "square", "striped",
                "spotted", "colourful", "colorful", "pale", "glossy", "dull"}
AUDIO_DIMS = {"loudness", "pitch", "pace", "tone"}

ARTICLES = {"a", "an", "the", "some", "any", "all", "every", "most", "many"}
PRONOUNS = {"i", "you", "me", "it", "they", "them", "we", "us", "he", "she", "him", "her",
            "this", "that", "these", "those", "one", "something", "someone"}
# A word placed by way of the word pack is a guess, and each step of the path it took
# halves how sure a fact resting on it can be (Sir, Dec 16, after lessons learned junk:
# 'care' read as a handle, 'trust' as a slope). A guess still teaches, more slowly, and
# a confident reading of the word later outweighs it.
GUESS_DISCOUNT = 0.5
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
# what each column of a table says about the row's thing
COLUMN_SHAPES = [
    (re.compile(r"^(kind|type|category|class|is a|isa|group|family|genus)$"), "{x} is a {v}"),
    (re.compile(r"^(made of|material|materials|made from)$"), "{x} is made of {v}"),
    (re.compile(r"^(used for|use|uses|purpose|function|good for)$"), "{x} is used for {v}"),
    (re.compile(r"^(part of)$"), "{x} is part of {v}"),
    (re.compile(r"^(needs|requires)$"), "{x} needs {v}"),
    (re.compile(r"^(can|ability|abilities|capable of)$"), "{x} can {v}"),
    (re.compile(r"^(definition|meaning|description|is)$"), "{x} is {v}"),
]
NAME_COLUMNS = ("name", "word", "thing", "item", "term", "object", "animal", "label",
                "concept", "title")
YES = {"yes", "y", "true", "1", "x"}
NO_ = {"no", "n", "false", "0"}


# ---------------------------------------------------------------------- reading files
def read_text(path: str) -> str:
    """The text of a dataset file: a plain path, or an Android document address that the
    app's picker returned (content://), read through the system's content resolver."""
    if path.startswith("content://"):
        return _read_android(path)
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES)
    return raw.decode("utf-8", errors="replace")


def _read_android(uri_text: str) -> str:
    from jnius import autoclass                           # only on the phone
    Uri = autoclass("android.net.Uri")
    activity = autoclass("org.kivy.android.PythonActivity").mActivity
    reader_cls = autoclass("java.io.BufferedReader")
    stream_reader = autoclass("java.io.InputStreamReader")
    stream = activity.getContentResolver().openInputStream(Uri.parse(uri_text))
    reader = reader_cls(stream_reader(stream, "UTF-8"))
    lines, size = [], 0
    try:
        while size < MAX_BYTES:
            line = reader.readLine()
            if line is None:
                break
            lines.append(line)
            size += len(line) + 1
    finally:
        reader.close()
    return "\n".join(lines)


def dataset_kind(name: str, text: str) -> str:
    low = name.lower()
    head = text.lstrip()[:1]
    if low.endswith((".json", ".jsonl")) or head in "[{":
        return "json"
    if low.endswith((".csv", ".tsv")):
        return "table"
    first = text.strip().splitlines()[0] if text.strip() else ""
    if first.count(",") >= 1 and len(text.strip().splitlines()) > 1 and \
            all(l.count(",") == first.count(",") for l in text.strip().splitlines()[:5]):
        return "table"
    return "text"


def statements(name: str, text: str) -> List[str]:
    """A dataset as plain statements, in the order the data gives them."""
    kind = dataset_kind(name, text)
    if kind == "json":
        try:
            data = json.loads(text)
        except ValueError:
            data = [json.loads(l) for l in text.splitlines() if l.strip().startswith("{")]
        return _from_json(data)
    if kind == "table":
        import csv
        import io
        delim = "\t" if name.lower().endswith(".tsv") or "\t" in text.splitlines()[0] else ","
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        if not rows:
            return []
        head = [h.strip().lower() for h in rows[0]]
        return _from_rows([dict(zip(head, r)) for r in rows[1:]])
    return _from_text(text)


def _from_text(text: str) -> List[str]:
    out = []
    for line in text.splitlines():
        line = line.strip(" \t-*#>")
        if not line:
            continue
        m = re.match(r"^([A-Za-z][\w' ]{0,40}?)\s*(?::|\s-\s|=)\s*(.+)$", line)
        if m and not re.search(r"\b(is|are)\b", m.group(1)):
            out.append(f"{m.group(1)} is {m.group(2)}")          # 'velvet: a soft fabric'
            continue
        out.extend(s.strip() for s in re.split(r"(?<=[.!?;])\s+", line) if s.strip())
    return out


def _from_rows(rows: List[Dict[str, str]]) -> List[str]:
    out = []
    for row in rows:
        row = {str(k).strip().lower(): str(v).strip() for k, v in row.items() if v is not None}
        name_col = next((c for c in row if c in NAME_COLUMNS), next(iter(row), None))
        x = row.get(name_col, "") if name_col else ""
        if not x:
            continue
        for col, val in row.items():
            if col == name_col or not val:
                continue
            for v in [p.strip() for p in re.split(r"[;|/]", val) if p.strip()]:
                out.append(_cell(x, col, v))
    return [s for s in out if s]


def _cell(x: str, col: str, v: str) -> str:
    for pat, frame in COLUMN_SHAPES:
        if pat.match(col):
            return frame.format(x=x, v=v)
    lv = v.lower()
    if lv in YES:
        return f"{x} is {col}"                                 # fragile: yes
    if lv in NO_:
        return f"{x} is not {col}"
    if re.fullmatch(r"-?\d+(\.\d+)?", lv):
        return ""                                             # a bare number says nothing here
    return f"{x} is {v}"                                       # colour: red


def _from_json(data) -> List[str]:
    if isinstance(data, dict):
        if all(isinstance(v, str) for v in data.values()):
            return [f"{k} is {v}" for k, v in data.items()]     # a glossary
        data = next((v for v in data.values() if isinstance(v, list)), [data])
    out = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, str):
            out.extend(_from_text(item))
        elif isinstance(item, dict):
            out.extend(_from_rows([{k: (", ".join(map(str, v)) if isinstance(v, list) else v)
                                    for k, v in item.items()}]))
    return out


def view(g, s: str, r: str, o: str) -> Optional[Tuple[bool, str]]:
    """What the map already holds on a fact, if anything: (holds, where it comes from).
    Read directly, from a quality's definition, from its kinds or from what it is made of."""
    e = g.edge(s, r, o)
    if e is not None and (e.total >= 1.0 or e.source in KEPT):   # a class fact counts
        return e.f >= 0.5, e.source                                # however light

    if r == "has_property":
        d = g.defined(s, o)
        if d is not None:
            return d[0], "authored"
    for c in g.inherit(s, r):
        if c.edge.dst == o:
            return c.f >= 0.5, "authored"
    denied = g.denied_by_kind(s, r, o)
    if denied is not None:
        return False, "authored"
    if r == "has_property":
        for m in g.materials(s):
            if m == s:
                continue
            got = view(g, m, r, o)
            if got is not None:
                return got
    return None


# ---------------------------------------------------------------------- the classroom
class Classroom:
    """One per companion. Feeds datasets onto its map (through map_talk), weighed by its
    abilities and the data, and keeps only what the transient rule keeps."""

    def __init__(self, map_talk, data_dir: str, gains: Optional[Dict[str, float]] = None,
                 specialization: Iterable[str] = (), competency=None, clock=time.time):
        self.mt = map_talk
        self.data_dir = data_dir
        self.gains = {k: float(v) for k, v in (gains or {}).items()}
        self.special = [str(s) for s in specialization if s]
        self.competency = competency
        self._clock = clock
        self.datasets: List[Dict[str, str]] = []     # what the owner added: path and name
        self.lessons: List[Dict] = []                # what each lesson came to, in figures
        self.parts: Dict[str, int] = {}              # dataset fingerprint -> next part
        # facts read but not yet sure enough, with how often they have been read: a
        # conclusion waiting on evidence (NELL's candidates), never the text it came from
        # wkey -> {source fingerprint: how often that source said it}: each source counts
        # once, however often it is read
        self.waiting: Dict[str, Dict[str, int]] = {}
        # fingerprint -> {"name", "reads", "parts": {part: {"known": [...], "missed": [...]}}}
        # what each lesson part taught, as keys of facts now on the map, and which of them
        # it couldn't work out in practice; never the text
        self.sources: Dict[str, Dict] = {}
        self._load()

    # ------------------------------------------------------------------ keeping
    def _path(self) -> str:
        return os.path.join(self.data_dir, FILE_NAME)

    def _load(self):
        try:
            with open(self._path(), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        self.datasets = list(d.get("datasets", []))
        self.lessons = list(d.get("lessons", []))[-50:]
        self.parts = {k: int(v) for k, v in dict(d.get("parts", {})).items()}
        self.waiting = {}
        for k, v in dict(d.get("waiting", {})).items():
            # older files kept one count per fact: that came from sources it can't tell apart
            self.waiting[k] = {str(f): int(n) for f, n in v.items()} if isinstance(v, dict) \
                else {"earlier": int(v)}
        self.sources = dict(d.get("sources", {}))

    def save(self):
        os.makedirs(self.data_dir, exist_ok=True)
        tmp = self._path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"datasets": self.datasets, "lessons": self.lessons[-50:],
                       "parts": self.parts, "waiting": self.waiting,
                       "sources": self.sources}, f, indent=1)
        os.replace(tmp, self._path())

    def add_dataset(self, path: str, name: str = "") -> Dict[str, str]:
        name = name or os.path.basename(path.rstrip("/")) or path
        for d in self.datasets:
            if d["path"] == path:
                return d
        d = {"path": path, "name": name}
        self.datasets.append(d)
        self.save()
        return d

    def remove_dataset(self, path: str):
        self.datasets = [d for d in self.datasets if d["path"] != path]
        self.save()

    # ------------------------------------------------------------------ abilities
    def _domain(self, g, concepts: Iterable[str], rel: str) -> str:
        from engine.convergence import is_under
        for c in concepts:
            con = g.concepts.get(c)
            if con is None:
                continue
            if rel == "sounds_like" or is_under(g, c, "sound_c") or AUDIO_DIMS & set(con.dims):
                return "audio"
            if rel == "looks_like" or is_under(g, c, "colour") or VISUAL_DIMS & set(con.dims) \
                    or any(w in VISUAL_WORDS for w in g.words.get(c, [])):
                return "visual"
        return "knowledge"

    def ability(self, domain: str, g=None, concepts: Iterable[str] = ()) -> float:
        """How well this Agora takes in a lesson of this domain: its specialization gain,
        scaled by how far that domain's competency has grown, sharper on its own focus."""
        gain = self.gains.get(DOMAIN_GAIN[domain], 1.0)
        level = 0.3
        if self.competency is not None:
            try:
                level = float(self.competency.level(DOMAIN_COMPETENCY[domain]))
            except Exception:
                pass
        a = gain * (0.75 + 0.5 * level)
        if g is not None and self._focused(g, concepts):
            a *= FOCUS_SHARPEN
        return round(a, 3)

    def _focused(self, g, concepts: Iterable[str]) -> bool:
        from engine.agora_gist import FOCUS
        from engine.convergence import is_under
        roots = [r for s in self.special for r in FOCUS.get(s, ())]
        return any(r in g.concepts and c in g.concepts and is_under(g, c, r)
                   for c in concepts for r in roots)

    # ------------------------------------------------------------------ studying
    def snapshot(self):
        """A still copy of the map and its methods, taken where the conversation runs (the
        app's main thread), so study() can read in the background without the live map
        changing under it. Let go once the lesson is read."""
        return self._scratch(self.mt._language())

    def study(self, path: str, name: str = "", text: Optional[str] = None,
              base=None, origin: str = "classroom") -> Dict:
        """Read a dataset onto a scratch copy of the map and weigh every candidate. The live
        map is not touched until apply(). With a snapshot() as base it is safe to run on a
        background thread while the companion keeps talking."""
        L = base if base is not None else self.mt._language()
        name = name or os.path.basename(path.rstrip("/")) or path
        if text is None:
            text = read_text(path)
        finger = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]
        said = statements(name, text)
        text = None                                    # the dataset itself is let go here
        part = self.parts.get(finger, 0)
        chunk = said[part * LESSON_SIZE:(part + 1) * LESSON_SIZE]
        if not chunk and said:                          # read it all: start again
            part, chunk = 0, said[:LESSON_SIZE]
        plan = {"name": name, "path": path, "finger": finger, "part": part, "origin": origin,
                "parts": max(1, -(-len(said) // LESSON_SIZE)), "statements": len(chunk)}
        prior = self._prior(finger, part)
        plan["last"] = prior.get("last")
        plan.update(self._read(L, chunk, finger, prior))
        return plan

    def _prior(self, finger: str, part: int) -> Dict:
        """What an earlier read of this lesson part left: the facts it taught (still on the
        map), the ones it couldn't work out, and that read's figures."""
        rec = ((self.sources.get(finger) or {}).get("parts") or {}).get(str(part)) or {}
        return {"known": set(rec.get("known", [])), "missed": list(rec.get("missed", [])),
                "last": rec.get("last")}

    @staticmethod
    def fact_key(s: str, r: str, o: str, yes: bool) -> str:
        return f"{s}|{r}|{o}|{int(bool(yes))}"

    def _scratch(self, L):
        from engine.agora_language import Language
        s = Language(copy.deepcopy(L.g), copy.deepcopy(L.conv.app), store=None)
        s.coined = dict(L.coined)
        return s

    def _read(self, L, chunk: List[str], finger: str = "", prior: Optional[Dict] = None) -> Dict:
        prior = prior or {"known": set(), "missed": []}
        S = self._scratch(L)                           # the workspace: let go after
        g = S.g
        known = lambda st: sum(1 for w, ss in S.conv.words(st.lower()) if ss) / \
            max(1, len(S.conv.words(st.lower())))
        order = sorted(range(len(chunk)), key=lambda i: -known(chunk[i]))   # easiest first
        facts: List[Tuple[str, str, str, bool, int]] = []
        coined_ops: List[list] = []
        S._coined_sink = coined_ops                    # senses of its own, made while reading
        read, unread = set(), []
        hops_of: Dict[Tuple[str, str, str], int] = {}   # how far a fact's words were guessed
        for rnd in (0, 1):
            todo = order if rnd == 0 else unread
            unread = []
            for i in todo:
                got = self._statement(S, chunk[i], coined_ops)
                if got:
                    read.add(i)
                    facts.extend((s, r, o, yes, i) for s, r, o, yes in got)
                    for s, r, o, _ in got:
                        k = (s, r, o)
                        hops_of[k] = min(hops_of.get(k, 99), S._hops_used)
                else:
                    unread.append(i)
        # weigh the data (Knowledge-Based Trust: agreement with what the map holds)
        live = L.g
        by_key: Dict[Tuple[str, str, str], List[bool]] = defaultdict(list)
        for s, r, o, yes, i in facts:
            by_key[(s, r, o)].append(yes)
        agree = seen = 0
        against_kept: set = set()
        for key, votes in by_key.items():
            if key[0] not in live.concepts or key[2] not in live.concepts:
                continue
            v = view(live, *key)
            if v is None:
                continue
            seen += 1
            mine = sum(votes) >= len(votes) / 2
            if v[0] == mine:
                agree += 1
            elif v[1] in KEPT or v[1].startswith(("told", "concluded")):
                against_kept.add(key)
        conflicts = {k for k, v in by_key.items() if any(v) and not all(v)}
        trust = (agree + PRIOR_AGREE) / (seen + PRIOR_SEEN)
        consistency = 1.0 - len(conflicts) / max(1, len(by_key))
        clarity = len(read) / max(1, len(chunk))
        quality = round(trust * consistency * (0.6 + 0.4 * clarity), 3)
        # candidates: taken in when ability x quality x how often it is said is enough
        take, held, waiting = [], Counter(), []
        known_before, unsure = 0, []
        for key, votes in by_key.items():
            if key in conflicts:
                held["said both ways"] += 1
                continue
            if key in against_kept:
                held["against what it already knew"] += 1
                continue
            s, r, o = key
            wkey = self.fact_key(s, r, o, votes[0])
            e = live.edge(s, r, o)
            if wkey in prior["known"] and e is not None and (e.f >= 0.5) == bool(votes[0]):
                known_before += 1                      # it learned this here before
                continue
            domain = self._domain(g, (s, o), r)
            ab = self.ability(domain, g, (s, o))
            # each source counts once: this one's say now, the others' as they were
            others = sum(n for f, n in (self.waiting.get(wkey) or {}).items() if f != finger)
            support = len(votes) + others
            guess = GUESS_DISCOUNT ** hops_of.get(key, 0)
            sure = min(1.0, ab * quality * guess * (1.0 - 0.5 ** support))
            unsure.append([key, votes, wkey, domain, ab * guess, support, sure])
        # Its own reasoning as a witness: a fact it can work out from the rest of the map
        # is corroborated, which a second read can do where the first couldn't.
        corroborated = 0
        app = getattr(S.conv, "app", None)
        tried = 0
        for item in unsure:
            key, votes, wkey, domain, ab, support, sure = item
            if sure >= TAKE_IN or app is None or tried >= CORROBORATE:
                continue
            tried += 1
            if self._works_out(app, g, key, bool(votes[0])):
                corroborated += 1
                item[6] = min(1.0, ab * quality * (1.0 - 0.5 ** (support + 1)))
        for key, votes, wkey, domain, ab, support, sure in unsure:
            s, r, o = key
            if sure < TAKE_IN:
                held["not sure enough yet"] += 1
                waiting.append((wkey, len(votes)))
                continue
            take.append({"s": s, "r": r, "o": o, "yes": votes[0], "sure": round(sure, 3),
                         "domain": domain})
        words = {}
        for op in coined_ops:
            if op[0] == "name" and op[3]:
                words[op[1]] = op[2]
        need = {c for f in take for c in (f["s"], f["o"])}
        new_words = {w: c for w, c in words.items()
                     if c in need or self.ability("words") * quality * 0.5 >= TAKE_IN}
        keep_concepts = need | set(new_words.values())
        ops = [op for op in coined_ops
               if (op[0] == "add" and op[1] in keep_concepts)
               or (op[0] == "name" and op[2] in keep_concepts)
               or (op[0] == "link" and op[1] in keep_concepts and op[6] == "pack")]
        return {"read": len(read), "facts": len(by_key), "quality": quality,
                "known_before": known_before, "corroborated": corroborated,
                "trust": round(trust, 3), "consistency": round(consistency, 3),
                "clarity": round(clarity, 3), "checked": seen, "agreed": agree,
                "take": take, "held": dict(held), "ops": ops, "new_words": len(new_words),
                "waiting": waiting}

    @staticmethod
    def _works_out(app, g, key: Tuple[str, str, str], yes: bool) -> bool:
        """Whether its methods, the fact hidden, reach the same answer from the rest of the
        map (it isn't on the map yet when this is asked, or it is set aside for the asking)."""
        from engine.concept_methods import Question
        from engine.map_exams import SITUATION
        s, r, o = key
        if r not in SITUATION or s not in g.concepts or o not in g.concepts:
            return False
        e = g.out.get(s, {}).get(r, {}).pop(o, None)
        if e is not None:
            g.inn[o][r].pop(s, None)
        try:
            q = Question(SITUATION[r], s, r, o, answer=yes)
            for name in app.order(q.situation, explore=False):
                try:
                    a = app.methods[name](g, q)
                except Exception:
                    a = None
                if a is not None and a.strength >= app.floor:
                    return a.yes == yes
            return False
        finally:
            if e is not None:
                g.out[s][r][o] = e
                g.inn[o][r][s] = e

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
        """A word's senses, each its own. The starting map keeps some words together on
        one line (size: big, large, small, tiny; pen: pencil, marker; hot: warm), which
        is enough to recognise them but not to learn by: 'a kitten is small' and 'a
        mansion is big' would both be 'has size'. So the first time a lesson says
        something of a word by such a line, the word gets a sense of its own: under the
        line's sense when it names the kind of thing it is (small is a size; the pack's
        kind lines say a baby is a young one), and beside it otherwise (a pencil is like
        a pen, and a kind of whatever a pen is a kind of). Coverage before compression
        (Sir's foundational spec): finer senses first, merged later only on evidence."""
        g = S.g
        if not senses:
            return []
        head = lambda c: (g.words.get(c) or [""])[0]
        lem = S.grounder.lemma(word) if " " not in word else word
        own = [c for c in senses if c.startswith("word_") or head(c) in (word, lem)
               or c == word.replace(" ", "_") or S.grounder.lemma(head(c)) == lem]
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
            n = len(S.journal)
            sort = g.concepts[c0].sort
            S._add(mine, set(g.concepts[c0].families) or {"Existence"}, {}, sort,
                   g.home.get(c0, "Existence"))
            S._name(lem, mine, coined=False,
                    how=f"{word} (a sense of its own, one of the words for {head(c0) or c0})")
            pos = "a" if sort in ("quality", "state") else "n"
            names_kind = (sort in ("quality", "state") and "a" not in S.grounder._pos(head(c0))) \
                or S.grounder.is_kind_of(lem, g.words.get(c0, [])[:8], pos=pos)
            if names_kind:
                S._link(mine, "is_a", c0, 1.0, 1.0, "pack")
            else:
                for c in shared:
                    S._link(mine, "similar_to", c, 1.0, 1.0, "pack")
                for e in g.edges(c0, "is_a"):
                    if e.f >= 0.5 and e.dst != mine:
                        S._link(mine, "is_a", e.dst, 1.0, 1.0, "pack")
            sink = getattr(S, "_coined_sink", None)
            if sink is not None:
                sink.extend(S.journal[n:])
        return own + [mine] + [c for c in senses if c not in shared and c not in own]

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

    # ------------------------------------------------------------------ applying
    def apply(self, plan: Dict) -> Dict:
        """Write what was taken in onto the live map, practise reasoning on it, draw the
        rules it can, and keep the lesson's figures. Returns the lesson's report."""
        L = self.mt._language()
        g = L.g
        for op in plan["ops"]:                         # new words, as talk would learn them
            if op[0] == "name" and op[2] not in g.concepts:
                continue
            L._do(op)
        written = Counter()
        for f in plan["take"]:
            if f["s"] not in g.concepts or f["o"] not in g.concepts:
                continue
            total = round(LESSON_WEIGHT * f["sure"], 3)
            L._do(["link", f["s"], f["r"], f["o"], total if f["yes"] else 0.0, total,
                   plan.get("origin", "classroom")])
            written[f["domain"]] += 1
        for op in plan["ops"]:
            if op[0] == "name" and op[3] and self.competency is not None:
                try:
                    self.competency.observe("literacy", op[1])
                except Exception:
                    pass
        finger, part = plan.get("finger", ""), str(plan.get("part", 0))
        prior = self._prior(finger, plan.get("part", 0)) if finger else {"known": set(), "missed": []}
        again = []                                       # last time's misses, still on the map
        for k in prior["missed"]:
            s_, r_, o_, y_ = (k.split("|") + ["", "", "", ""])[:4]
            if g.edge(s_, r_, o_) is not None:
                again.append({"s": s_, "r": r_, "o": o_, "yes": y_ == "1"})
        practised = self._practise(L, plan["take"], again)
        rules = self._induce(L, plan["take"])
        report = {"name": plan["name"], "when": round(self._clock()), "part": plan["part"] + 1,
                  "parts": plan["parts"], "statements": plan["statements"],
                  "read": plan["read"], "taken_in": sum(written.values()),
                  "by_domain": dict(written), "held_back": plan["held"],
                  "new_words": plan["new_words"], "quality": plan["quality"],
                  "known_before": plan.get("known_before", 0),
                  "corroborated": plan.get("corroborated", 0),
                  "read_before": bool(prior["known"]) or bool(plan.get("last")),
                  "last": plan.get("last"),
                  "trust": plan["trust"], "consistency": plan["consistency"],
                  "clarity": plan["clarity"], "practised": practised, "rules": rules,
                  "abilities": {d: self.ability(d) for d in DOMAIN_GAIN}}
        self.parts[plan["finger"]] = plan["part"] + 1
        for f in plan["take"]:
            self.waiting.pop(self.fact_key(f["s"], f["r"], f["o"], f["yes"]), None)
        for wkey, n in plan.get("waiting", []):
            # this source's say, replaced rather than added to: a re-read is not a new witness
            self.waiting.setdefault(wkey, {})[finger or "unnamed"] = int(n)
        if len(self.waiting) > WAITING_MAX:              # the least supported are let go first
            weight = lambda k: sum(self.waiting[k].values())
            for k in sorted(self.waiting, key=weight)[:len(self.waiting) - WAITING_MAX]:
                del self.waiting[k]
        if finger:
            src = self.sources.setdefault(finger, {"name": plan["name"], "reads": {}, "parts": {}})
            src["name"] = plan["name"]
            if not isinstance(src.get("reads"), dict):
                src["reads"] = {}
            src["reads"][part] = int(src["reads"].get(part, 0)) + 1
            rec = src.setdefault("parts", {}).setdefault(part, {})
            known = set(prior["known"]) | {self.fact_key(f["s"], f["r"], f["o"], f["yes"])
                                            for f in plan["take"]}
            rec["known"] = sorted(known)[:SOURCE_KEYS]
            rec["missed"] = practised.pop("missed", [])[:SOURCE_KEYS]
            rec["last"] = {"taken_in": report["taken_in"], "known_before": report["known_before"],
                           "held": sum(plan["held"].values()),
                           "worked_out": practised.get("worked_out", 0),
                           "questions": practised.get("questions", 0)}
            report["reads"] = src["reads"][part]
        else:
            practised.pop("missed", None)
        self.lessons.append(report)
        self.save()
        # its own record of the lesson, so it can say what it learned, from where and
        # when, as itself (engine/agora_selfmodel.py)
        me = getattr(self.mt, "self_model", None)
        if me is not None:
            try:
                me.note_lesson(plan, report)
            except Exception as e:
                logger.warning(f"[CLASSROOM] self record not kept: {e}")
        return report

    def learn(self, path: str, name: str = "", text: Optional[str] = None,
              origin: str = "classroom") -> Dict:
        return self.apply(self.study(path, name, text, origin=origin))

    def _practise(self, L, take: List[Dict], again: Optional[List[Dict]] = None) -> Dict:
        """Hide each learned fact, work it out from the rest of the map, check it against
        the data, and credit the methods that got it right. The record of which methods
        suit which kind of question is kept; the work on the scratch map is let go."""
        from engine.concept_methods import Question
        from engine.map_exams import SITUATION
        app = L.conv.app
        n = PRACTICE * (2 if any(s in REASONERS for s in self.special) else 1)
        again = [f for f in (again or []) if f["r"] in SITUATION]
        seen_q, qs = set(), []
        for f in again + [f for f in take if f["r"] in SITUATION]:
            k = (f["s"], f["r"], f["o"])
            if k not in seen_q:
                seen_q.add(k)
                qs.append(f)
        qs = qs[:n]
        if not qs:
            return {"questions": 0, "worked_out": 0, "new_to_it": 0, "missed": []}
        again_keys = {(f["s"], f["r"], f["o"]) for f in again}
        now_gets, missed = 0, []
        g = copy.deepcopy(L.g)                          # the workspace for practice
        delta: Dict[Tuple[str, str], List[float]] = defaultdict(lambda: [0.0, 0.0])
        worked = 0
        for f in qs:
            s, r, o = f["s"], f["r"], f["o"]
            e = g.out[s][r].pop(o, None)
            g.inn[o][r].pop(s, None)
            q = Question(SITUATION[r], s, r, o, answer=f["yes"])
            best = None
            for name in app.order(q.situation, explore=False):
                try:
                    a = app.methods[name](g, q)
                except Exception:
                    a = None
                if a is None or a.strength < app.floor:
                    continue
                ok = a.yes == q.answer
                app.credit(q.situation, name, ok)
                delta[(q.situation, name)][0 if ok else 1] += 1.0
                if best is None:
                    best = ok
            worked += bool(best)
            if best:
                now_gets += (s, r, o) in again_keys
            else:
                missed.append(self.fact_key(s, r, o, f["yes"]))
            if e is not None:
                g.out[s][r][o] = e
                g.inn[o][r][s] = e
        g = None                                       # the practice workspace is let go
        self._keep_pattern(delta)
        return {"questions": len(qs), "worked_out": worked, "new_to_it": len(qs) - worked,
                "missed_before": len(again_keys), "now_gets": now_gets, "missed": missed,
                "methods": sorted({m for (_, m), v in delta.items() if v[0] > v[1]})}

    def _keep_pattern(self, delta):
        """The reasoning pattern kept: per kind of question, how often each method was
        right and wrong. MapTalk adds it to its methods' record when the map loads."""
        path = os.path.join(self.mt.data_dir, REASONING_FILE)
        try:
            with open(path, encoding="utf-8") as f:
                rec = dict(json.load(f).get("record", {}))
        except (OSError, ValueError):
            rec = {}
        for (sit, m), (r, w) in delta.items():
            k = f"{sit}|{m}"
            old = rec.get(k, [0.0, 0.0])
            rec[k] = [round(old[0] + r, 3), round(old[1] + w, 3)]
        os.makedirs(self.mt.data_dir, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "record": rec}, f)
        os.replace(tmp, path)

    def _induce(self, L, take: List[Dict]) -> List[str]:
        """Rules it draws itself: when members of a kind share what it just learned, it
        concludes it of the kind (written as its own conclusion, weighed by how many)."""
        g = L.g
        least = 2 if any(s in REASONERS for s in self.special) else 3
        tried, rules = set(), []
        for f in take:
            if f["r"] == "is_a" or not f["yes"]:
                continue
            for kind in [e.dst for e in g.edges(f["s"], "is_a")]:
                key = (kind, f["r"], f["o"])
                if key in tried or g.edge(*key) is not None:
                    continue
                tried.add(key)
                if kind in BROAD:
                    continue
                c = g.generalize(kind, f["r"], f["o"])
                if c is None or c.f < 0.8 or len(c.support) < least:
                    continue
                held = sum(1 for m, _, _ in c.support if g.holds(m, f["r"], f["o"]))
                tested = sum(1 for m, _, _ in c.support if g.edge(m, f["r"], f["o"]) is not None)
                if held < least or tested < len(c.support) / 2:
                    continue                           # most of the kind must speak to it
                L._do(["link", kind, f["r"], f["o"], round(c.c, 3), round(c.c, 3), "concluded"])
                rules.append(f"{L.word(kind)} {f['r']} {L.word(f['o'])}")
        return rules[:20]


def load_reasoning(app, data_dir: str) -> int:
    """Add a companion's kept reasoning pattern (from its lessons) to its methods' record."""
    path = os.path.join(data_dir, REASONING_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            rec = dict(json.load(f).get("record", {}))
    except (OSError, ValueError):
        return 0
    n = 0
    for k, (r, w) in rec.items():
        sit, _, m = k.partition("|")
        if m in app.methods:
            old = app.record.get((sit, m), [0.0, 0.0])
            app.record[(sit, m)] = [old[0] + float(r), old[1] + float(w)]
            n += 1
    return n


def describe(report: Dict) -> str:
    """A lesson in plain words, said by the companion itself (Sir, Dec 16: it should speak
    as itself about what it has learned). A second read says what changed since the first."""
    held = sum(report.get("held_back", {}).values())
    part = (f" (part {report['part']} of {report['parts']})"
            if report.get("parts", 1) > 1 else "")
    known = report.get("known_before", 0)
    new = report.get("taken_in", 0)
    if report.get("read_before"):
        bits = [f"I've read this before{part}. I already knew {known} of its facts"
                + (f" and learned {new} new" if new else " and learned nothing new this time")
                + (f"; {held} I'm still not sure of" if held else "") + "."]
    else:
        bits = [f"I read {report['read']} of {report['statements']} statements{part} and "
                f"learned {new}" + (f"; I held back {held}" if held else "") + "."]
    if report.get("corroborated"):
        bits.append(f"I worked out {report['corroborated']} of them myself from what I "
                    f"already knew, which made me surer.")
    if report.get("new_words"):
        bits.append(f"New words: {report['new_words']}.")
    p = report.get("practised") or {}
    if p.get("missed_before"):
        gets = p.get("now_gets", 0)
        bits.append(f"Of the {p['missed_before']} I couldn't work out last time, "
                    + (f"I get {gets} now." if gets else
                       "I still can't work any out from the rest of what I know."))
    fresh = p.get("questions", 0) - p.get("missed_before", 0)
    if p.get("questions") and (not report.get("read_before") or fresh > 0):
        rest = ("were new to me" if not report.get("read_before")
                else "I couldn't work out from the rest")
        bits.append(f"I practised {p['questions']} questions and worked out {p['worked_out']} "
                    f"from what I knew; {p['new_to_it']} {rest}.")
    if report.get("rules"):
        bits.append(f"I drew {len(report['rules'])} rule"
                    f"{'s' if len(report['rules']) != 1 else ''} myself.")
    bits.append(f"Data quality {round(100 * report['quality'])}% "
                f"(agrees with what I know {round(100 * report['trust'])}%, "
                f"consistent {round(100 * report['consistency'])}%, "
                f"readable {round(100 * report['clarity'])}%).")
    return " ".join(bits)
