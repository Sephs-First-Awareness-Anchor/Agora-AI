"""Agora map talk: the concept map and its reasoning, in the app's conversation.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Stages 1 to 4 built the concept map, the reasoning methods, transient thought and
language on the map (engine/agora_language.py). Until now they ran only in the tests.
This is the bridge that puts them into the app: one MapTalk per companion, its map loaded
once, and what Agora learns in talk (new words, what broke, which sentence shapes the
owner uses) kept in a journal in the companion's own data folder, so it is still there
after the app restarts.

Since the unified intelligence directive (Dec 12) it also answers questions about Agora
itself (engine/agora_self.py: its own preferences, reasoned from what it knows) and
imagines described scenes (engine/agora_imagine.py), ahead of the senses and the map.

Since Dec 13 the classroom (engine/agora_classroom.py) feeds datasets onto the same map;
what its lessons taught about choosing methods is added to the methods' record here.

Since the senses stage it also holds what Agora sees and hears (engine/agora_sense_map.py):
the app hands each turn's camera and ear readings to observe(), they become experience
on the same map, and questions about them ("What do you hear?", "Was it loud?", "Have you
seen something red before?") are answered from it.

The map talks about things: what they are, what they are made of, what they can take and
what they are good for. The rest of the app's talk (people, pets, plans, the day, what is
the day) stays with the mind hub (engine/agora_mind.py) for now. So MapTalk first
decides whether a sentence is map talk, from what the map itself finds in it, before it
hears the sentence: that keeps a sentence like "My dog Deeni loves the park" from being
taken as a new word for a thing. Bringing the senses and the mind hub onto the map is the
work after this.
"""

import logging
import os
import re
from typing import Optional

logger = logging.getLogger(__name__)

CONFUSED = re.compile(r"(what|huh|sorry|come again|what do you mean|i don't understand|"
                      r"i do not understand|i don't follow)[?.!]*")
DEFINING = re.compile(r"\b(is|are) (a|an|made)\b|\bmade (of|from)\b|\bcall (it|them)\b")
FOLLOW_UP = re.compile(r"^(why|why not|how come|what if|and if)\b")
RECENT = 3                                     # turns a map topic stays the topic
GRAMMAR_WORDS = {"is", "was", "has", "does", "this", "its", "his", "hers", "yes", "us", "always", "sometimes", "perhaps"}


class MapTalk:
    def __init__(self, data_dir: str, applicator=None, keen: Optional[dict] = None):
        self.data_dir = data_dir
        # this companion's eye and ear: visual and audio gains, and what its
        # specialization leans toward (engine/agora_gist.py FOCUS)
        self.keen = dict(keen or {})
        self._app = applicator
        self.L = None
        self.turn = 0
        self.last_turn = -99                   # the last turn the map answered
        self.last_was_sense = False
        self.senses = None
        self.imagination = None
        self.self_view = None
        self.nature: dict = {}                 # birth traits, set by the core before talk
        self.mind = None                       # the mind hub, for what the owner said
        self.gender = "unset"                  # set only in the admin voice lab
        self.self_model = None                 # Agora's record of itself, on first talk
        self.body = None                       # live state of its organs, set by the core
        self.interests = None                  # what it is drawn to, on first talk

    # ------------------------------------------------------------------ setup
    def _language(self):
        """The map is loaded on the first turn of talk, not while the app starts."""
        if self.L is None:
            from engine.agora_language import Language
            from engine.starting_map import load_map
            app = self._app
            if app is None:
                from engine.map_exams import trained_applicator
                app = trained_applicator()
            os.makedirs(self.data_dir, exist_ok=True)
            # what its lessons taught it about which methods suit which questions
            # (engine/agora_classroom.py), added to the methods' record it starts with
            from engine.agora_classroom import REASONING_FILE, load_reasoning
            if os.path.exists(os.path.join(self.data_dir, REASONING_FILE)):
                if app is self._app:           # never change an applicator shared with others
                    import copy
                    app = copy.deepcopy(app)
                load_reasoning(app, self.data_dir)
            self.L = Language(load_map(), app, store=os.path.join(self.data_dir, "journal.json"))
            from engine.agora_sense_map import SenseMap
            self.senses = SenseMap(self.L, keen=self.keen,
                                   **({"clock": self._clock} if self._clock else {}))
            from engine.agora_imagine import Imagination
            from engine.agora_self import SelfView
            self.imagination = Imagination(self.L)
            self.self_view = SelfView(self.L, self.senses, self.nature, self.mind)
            # what Agora can do, has done and has learned, and the one place questions
            # about itself are answered from (engine/agora_selfmodel.py, Sir, Dec 17)
            from engine.agora_selfmodel import SelfModel
            self.self_model = SelfModel(self.data_dir, self.L,
                                        **({"clock": self._clock} if self._clock else {}))
            self.self_model.body = lambda: self.body() if callable(self.body) else None
            # its own interests, grown from its birth nature and shaping it back
            # (engine/agora_interests.py, Sir, Dec 19)
            from engine.agora_interests import InterestModel
            self.interests = InterestModel(self.data_dir, self.L.g, self.nature,
                                           focus=self.keen.get("focus", ()),
                                           types=self.keen.get("types", ()),
                                           word=self.L.word,
                                           **({"clock": self._clock} if self._clock else {}))
        return self.L

    _clock = None                              # tests may set a clock before the first turn
    name = None                                # its own name, set by the core

    # ------------------------------------------------------------------ the senses
    def observe(self, seen=None, sound=None, frame=None):
        """This turn's camera labels and sound reading, onto the map as experience; their
        plain features fold into the gist Agora can bring to mind, then are let go."""
        if not seen and not sound and not frame:
            return []          # a frame alone still updates what the camera shows now
        try:
            self._language()
            if seen and self.interests is not None:
                # what it is drawn to, it notices first (only the first few labels are
                # taken in, so this is what reaches it at all)
                keyed = []
                for label in seen:
                    c = self.senses._concept_for(label)
                    keyed.append((self.interests.strength(c[0]) if c else 0.0, label))
                seen = [label for _, label in sorted(keyed, key=lambda k: -k[0])]
            got = self.senses.observe(seen=seen, sound=sound, frame=frame)
            if got and self.interests is not None:
                self.interests.touch(got, source="sense", owner=False)
            return got
        except Exception as e:                 # the senses must never stop the conversation
            logger.error(f"[MAP TALK] senses: {e}")
            return []

    # ------------------------------------------------------------------ bringing it up
    def bring_up(self, min_phase: str = "triggered") -> Optional[str]:
        """What Agora brings up on its own when talk goes quiet: a question about one of
        its own interests (engine/agora_interests.py). The subject becomes what 'they' and
        'it' mean next, so "they're soft" answers it."""
        try:
            self._language()
            got = self.interests.bring_up(min_phase=min_phase)
        except Exception as e:
            logger.error(f"[MAP TALK] bring up: {e}")
            return None
        if not got:
            return None
        line, c = got
        self.L.last_thing = c
        self.turn += 1
        self.last_turn, self.last_was_sense = self.turn, False
        return line

    # ------------------------------------------------------------------ is it map talk
    def wants(self, text: str) -> bool:
        """Is this sentence about things the map can reason on? Read off the map: an
        outcome (breaks, holds), a quality, a use or a material, about a thing; a word
        being defined; or a follow-up to what the map just answered."""
        low = (text or "").strip().lower().replace("-", " ")
        if not low:
            return False
        L = self._language()
        recent = not self.last_was_sense and self.turn - self.last_turn <= RECENT
        if L.pending is not None:
            return True                        # it asked what a word meant; this answers it
        if recent and (CONFUSED.fullmatch(low) or FOLLOW_UP.match(low)):
            return True
        from engine.agora_language import HELD, QUESTION_OPENERS
        from engine.convergence import is_under
        g = L.g
        found = L.conv.words(low)
        senses = [c for _, ss in found for c in ss]
        unknown = [w for w, ss in found if not ss]
        toks = L._tokens(low)
        asking = low.endswith("?") or (toks and toks[0] in QUESTION_OPENERS)

        def thingish(c: str) -> bool:
            return c != "referent" and g.concepts[c].sort in ("thing", "abstract") and not any(
                is_under(g, c, r) for r in ("living_thing", "body_part", "quality_c",
                                            "purpose", "material", "place"))
        things = any(thingish(c) for c in senses)
        it = recent and L.last_thing is not None and any(t in ("it", "they", "them") for t in toks)
        # a kind of living thing is talked about like any other ('is a kitten big', 'a dog
        # is loyal'); someone's own pet or person ('is my dog happy') is the mind's
        owners = ("my", "our", "your", "his", "her", "their", "i", "you", "we",
                  "he", "she", "me", "him", "us")
        personal = any(t in owners for t in toks)
        alive = not personal and any(c != "referent" and is_under(g, c, "living_thing")
                                     for c in senses)
        about = things or it or alive
        breaking = any(is_under(g, c, "break_apart") or c in HELD for c in senses)
        # what a thing is like: the map's physical properties, not 'good' or 'possible'
        quality = any(g.home.get(c) == "Properties" for c in senses)
        purpose = any(is_under(g, c, "purpose") for c in senses)
        material = any(is_under(g, c, "material") for c in senses)
        forceful = any(g.concepts[c].sort == "act" and g.dim(c, "force") is not None
                       for c in senses)
        if breaking and (about or unknown):
            return True                        # would it break, it shattered, it held
        if asking and (about or unknown) and (quality or purpose or material or "made" in toks):
            return True                        # is it waterproof, could a pot hold water
        if asking and about and forceful and unknown:
            return True                        # would a pillow flonk if I dropped it
        if asking and toks[:1] == ["what"] and L._coined_in(toks):
            return True                        # what is a zibber: a word it was taught
        if not asking and DEFINING.search(low) and (material or things) and unknown:
            return True                        # a blicket is a glass jug
        # Talk about a kind of thing in general, told or asked ('a kitten is small', 'dogs
        # are loyal', 'is a mansion big?'): the statement reader takes it as it takes a
        # lesson, and what it can't read is passed on (answer() lets 'unclear' go). A kind
        # is spoken of generally with 'a'/'an' or a bare plural; 'the dog is sleeping' is
        # one dog now, and nobody's own ('my dog is Deeni') is the mind's.
        cop = next((i for i, t in enumerate(toks) if t in ("is", "are")), None)
        if cop is not None and not personal and len(toks) > cop + 1:
            if asking and cop == 0:
                subj_toks, pred = toks[1:], toks[1:]
            else:
                subj_toks, pred = toks[:cop], toks[cop + 1:]
            generic = bool(subj_toks) and (subj_toks[0] in ("a", "an") or (
                subj_toks[0].endswith("s") and subj_toks[0] not in GRAMMAR_WORDS
                and (L.conv.lookup(subj_toks[0]) or "n" in L.grounder._pos(subj_toks[0])))
                # 'they are soft', answering what it just asked or talked about
                or (it and not asking and subj_toks[:1] in (["it"], ["they"])))
            describes = any(g.concepts[c].sort in ("quality", "state") for _, ss in found
                            for c in ss) or any("a" in L.grounder._pos(t) or "s" in
                                                L.grounder._pos(t) for t in pred) \
                or (not asking and pred[:1] in (["a"], ["an"]))
            if generic and describes:
                return True
        return False

    # ------------------------------------------------------------------ answering
    def answer(self, text: str) -> Optional[str]:
        """Agora's reply from the map, or None when the sentence is not map talk or the
        map could make nothing of it (then the rest of the app answers)."""
        self.turn += 1
        try:
            self._language()
            low = re.sub(r"\s+", " ", (text or "").strip().lower().replace("-", " "))
            # about Agora itself (its favourite, what it thinks of red), then a scene to
            # imagine or one being imagined, then what it perceives, then the map's reasoning
            self.self_view.mind = self.mind
            # the nature it shows now: its birth, moved by its lived interests
            self.interests.birth = {a: float((self.nature or {}).get(a, 0.0))
                                    for a in self.interests.birth}
            self.self_view.nature = self.interests.expressed() if self.nature else self.nature
            self.self_view.gender = self.gender
            self.self_model.name = self.name() if callable(self.name) else (self.name or "")
            said = self.self_view.answer(text) or self.self_model.answer(text) \
                or self.interests.answer(text) or self.imagination.answer(low)
            if said:
                self.last_turn, self.last_was_sense = self.turn, True
                return said
            recent = self.last_was_sense and self.turn - self.last_turn <= RECENT
            said = self.senses.answer(text, recent=recent)
            if said:
                self.last_turn, self.last_was_sense = self.turn, True
                return said
            if not self.wants(text):
                return None
            reply, ms = self.L.respond(text)
        except Exception as e:                 # the map must never stop the conversation
            logger.error(f"[MAP TALK] {e}")
            return None
        m = ms[-1] if ms else None
        if m is None or m.act == "unclear":
            return None
        if m.act == "gap" and not m.kind and not m.unknown:
            return None                        # "I'm not sure what you mean": let others try
        if m.act == "gap" and m.kind == "new_word":
            return None                        # a name for something: the mind hub's job
        self.last_turn, self.last_was_sense = self.turn, False
        try:                                   # the turn, as a lived touch on its interests
            touched = [m.thing] + [o for _, r, o in (m.learned or [])
                                   if r in ("is_a", "made_of", "used_for")]
            self.interests.touch(touched, source="talk",
                                 learned=len(m.learned or []) if m.act == "tell" else 0,
                                 gap=m.act == "gap")
        except Exception as e:
            logger.warning(f"[MAP TALK] interests not touched: {e}")
        if m.act == "tell" and m.learned:
            try:                               # what it was taught, kept as it keeps lessons
                self.self_model.note_talk(m.learned)
            except Exception as e:
                logger.warning(f"[MAP TALK] talk not kept in the self model: {e}")
        return reply
