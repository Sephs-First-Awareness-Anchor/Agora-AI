#!/usr/bin/env python3
"""
Offline AI Response Composer
============================
Authors: Sunni (Sir) Morningstar & Cael Devo

Turns what the companion has learned into what it says.

The engine already learns a great deal from its user: stable lexemes bound to
intents, word/percept groundings from the camera, phonetic lexemes from the
user's voice, and reply templates from dialogue. Before this module none of it
reached the spoken reply, which came from a fixed list of lines per intent.

This module implements the Expression Pipeline from the Offline Engine Spec
(section 2.2):

    1. Assembly           - candidate replies built from learned material
    2. Expression Ecology - variants scored and selected; losers culled
    3. Pressure Evaluation- coherence-first scoring (spec 8.2 / 8.4 ramp)
    4. Voice Genome       - per-AI variation profile shapes selection
    5. Output

Culled variants are distilled into WisdomShards (spec section 7) so the
companion's selection drifts toward what works for its own user.

Every AI gets its own AIVariationProfile: a specialization pair plus a random
ability multiplier per learning domain and small personality offsets, drawn
once from a seed tied to the account and then persisted. Two companions that
hear the same things therefore grow into different speakers.

The engine stays UI-agnostic: nothing here imports app/ or Kivy.
"""

import hashlib
import json
import logging
import random
import re
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .agora_dialogue import is_question, reflect, self_question
from .agora_knowledge import answers_no, answers_yes, asked_meaning_of
from .agora_voice import sounds_like
from .agora_wording import OwnWording
from .agora_sync.offline_ai_capabilities import (
    DEFAULT_GAIN_MULTIPLIERS,
    SpecializationProfile,
    SpecializationType,
    onboarding_specialization,
    onboarding_letter,
)
from .perception.wisdom import ExpressionWisdomStore, WisdomShard
from .agora_safe_files import write_json

logger = logging.getLogger(__name__)

# ============================================================================
# CONSTANTS
# ============================================================================

LEARNING_DOMAINS = ("lexical", "memory", "expression", "voice", "visual", "audio")
PERSONALITY_TRAITS = ("warmth", "formality", "curiosity", "assertiveness", "empathy", "precision")

# Random ability multiplier range per domain (applied on top of specialization gains)
ABILITY_MULTIPLIER_RANGE = (0.85, 1.15)
# Personality offset range applied to the base voice genome
PERSONALITY_OFFSET_RANGE = (-0.10, 0.10)

# Spec 8.4: coherence-before-meaning ramp
LEXICAL_MATURITY_THRESHOLD = 0.65
LEXICAL_MATURITY_SATURATION = 200   # stable content lexemes for full maturity

# Association memory
ASSOCIATION_DECAY = 0.97            # per observed turn, for pairs not seen
ASSOCIATION_MIN_STRENGTH = 2.0      # co-occurrence strength before recall is used
MAX_ASSOCIATIONS_PER_WORD = 24

# User phrasebook (learning the user's own way of speaking)
PHRASE_MAX_WORDS = 5
PHRASE_PROMOTION_COUNT = 2

# Template learning
TEMPLATE_SUCCESS_THRESHOLD = 0.65
TEMPLATE_CATEGORY_SUFFIX = "reply"

# Ecology
RECENT_OUTPUT_WINDOW = 8
MOVE_FITNESS_LR = 0.2

# Words that carry structure rather than topic. The lexicon promotes every word
# it hears, so topic selection filters these and also anything the user says
# under too many different intents (a data-driven function-word test).
FUNCTION_WORDS = frozenset("""
a an the and or but so if then than that this these those there here it its it's
i i'm im me my mine we us our you your yours he him his she her they them their
is am are was were be been being do does did doing have has had having will would
can could should shall may might must not no yes to of in on at by for with from
about as into over under up down out off just very really too also again what
when where why how who whom which some any all each every more most much many
like get got go going went come came make made know think want say said tell
told thing things one ones lot well oh ok okay hey hi hello thanks thank please
yeah yep yup yea nah nope huh hmm hmmm um umm uh uhh ah aw wow sure guess anyway anyways
alright gonna wanna kinda sorta actually basically literally totally maybe because cause
favorite favourite fave
""".split())
# The fillers on the last two lines came from Sir's log (Dec 14): "yeah" was taken as what
# a sentence was about ("I don't know much about yeah yet", "I like hearing about yeah").

# Intent families. Hybrid intents resolve to the families of their two bases.
INTENT_FAMILY = {
    "CONNECT": "social", "THANK": "social", "APOLOGIZE": "social",
    "EXPRESS": "emotional", "REACT": "emotional",
    "QUESTION": "inquiry", "EVALUATE": "inquiry", "VALIDATE": "inquiry",
    "INFORM": "sharing", "NARRATE": "sharing", "REFLECT": "sharing", "EXPLORE": "sharing",
    "AGREE": "agreement", "CONFIRM": "agreement",
    "DENY": "disagreement", "CHALLENGE": "disagreement",
    "REQUEST": "action", "DIRECT": "action", "PLAN": "action", "SUMMARIZE": "action",
}

# Composition moves and the learning domain that powers each one.
MOVE_DOMAIN = {
    "learned_reply": "lexical",
    "topic_reflection": "expression",
    "association_recall": "memory",
    "grounded_recall": "visual",
    "user_phrase": "voice",
    "curiosity_probe": "audio",
    "inference_probe": "lexical",
    "knowledge_answer": "lexical",
    "self_answer": "expression",
    "reflection": "expression",
    "memory_answer": "memory",
    "lesson_recall": "memory",
    "reasoned": "memory",
    "owner_question": "voice",
    "seed_line": "expression",
}

# Base weight of each move before fitness, gains and coherence.
MOVE_BASE_WEIGHT = {
    "learned_reply": 1.2,
    "topic_reflection": 1.0,
    "association_recall": 1.3,
    "grounded_recall": 1.3,
    "user_phrase": 1.1,
    "curiosity_probe": 0.8,
    "inference_probe": 0.9,
    "knowledge_answer": 3.0,
    "self_answer": 3.0,
    "reflection": 0.9,
    "memory_answer": 3.0,
    # something it learned in a class that bears on what was said (agora_selfmodel)
    "lesson_recall": 1.6,
    "reasoned": 2.2,
    "owner_question": 0.8,
    "seed_line": 0.35,
}

# A reply never repeats one of its last few lines while another is on hand
# (ChatScript's rule: a response that was used is not used again soon).
NO_REPEAT_WINDOW = 5

# Answers to questions aimed at the companion itself. Directed frames, filled
# only from its real state: what it heard, what it was taught, its mood and
# how many words it knows. Nothing here promises a follow-up it can't give.
SELF_ANSWER_FRAMES = {
    "wellbeing_up": ["I'm good, {name}! Glad you're here. How about you?",
                     "Pretty good today. How are you doing, {name}?"],
    "wellbeing_even": ["I'm doing okay, {name}. How about you?",
                       "Not bad! How's your day going?"],
    "wellbeing_low": ["A little quiet today, but better now you're here. How are you?",
                      "I'm okay, {name}. Just a slow day. How about you?"],
    "thinking_heard": ["Mostly about what you told me, that {heard}.",
                       "I keep thinking about how {heard}. How's that going?",
                       "Like I said, mostly that {heard}. What's on your mind?"],
    "thinking_words": ["I keep coming back to {things}.",
                       "Mostly about {things}. You've mentioned them."],
    "thinking_none": ["Not much yet, {name}. I'm still new, so mostly I'm listening to you.",
                      "Mostly about you. I'm still learning what to think about.",
                      "Honestly, not much. I'm still learning. What's on your mind?"],
    "knows_taught": ["I know around {count} words so far, and you taught me {taught}.",
                     "Mostly words. I know around {count} of them, and {taught} came from you."],
    "knows_plain": ["I know around {count} words so far, but not many things yet. Mostly I learn from you.",
                    "Words more than things. I know around {count} of them, and I learn the rest from you.",
                    "Like I said, mostly words. Teach me something and I'll know it too."],
    "topic_offer_known": ["Sure. Tell me more about {thing}?",
                          "How about {thing}? You brought it up earlier."],
    "topic_offer_none": ["Anything you like. What's been going on with you today?",
                         "Tell me about your day, {name}. I'm still learning what I like to talk about."],
    "opinion_low": ["That sounds hard, {name}. I'm sorry {fact}.",
                    "Honestly? That sounds rough. I'm sorry {fact}."],
    "opinion_up": ["I like that {fact}. That's good news.",
                   "Honestly, I think it's great that {fact}."],
    "opinion_even": ["I think it's interesting that {fact}. How do you feel about it?",
                     "I'm glad you told me {fact}. What do you make of it?"],
    "opinion_none": ["I'm not sure what to think yet, {name}. What do you think?"],
    "how_long": ["Not long! I just don't know that one yet. Can you tell me?",
                 "Honestly, I don't know it yet. What do you think?"],
    "why": ["Just curious, {name}. I like hearing what you're up to.",
            "No big reason. I'm getting to know you."],
}

# Speaking from the mind hub (agora_mind): what it was told, and what it
# reasoned from it across every sense. {fact} is always the owner's own
# words handed back ("Deeni loves the park").
THOUGHT_FRAMES = {
    "updated": ["Got it: {new}, not {old} anymore."],
    "no_longer": ["Okay. I'll keep that it's no longer so that {old}."],
    "contradiction": ["Wait, I thought {old}. Did that change?",
                      "Hold on, I had it that {old}. Is that different now?"],
    "recognize": ["Is that {who}? I think I see a {what}.",
                  "I see a {what}. Is that {who}?"],
    "sound": ["I can hear {what}. You told me {fact}.",
              "Is that {what} I hear? You said {fact}."],
    "sight": ["I see {what}. You told me {fact}."],
    "join": ["{Who} must have {feeling} that. You told me {fact}.",
             "I bet {who} {feeling} that, since {fact}."],
    "mood": ["That sounds like a lot. Maybe {thing} would help? You told me {fact}.",
             "Rough one. You said {fact}. Maybe try that?"],
    "recall": ["That reminds me, you told me {fact}.",
               "Oh, and you said {fact}, right?"],
    "named": ["{Name}, got it. Now I know {who}'s name.",
              "{Name}! I'll remember that's {who}."],
    "news": ["Oh, {fact}? Tell me more.",
             "{Fact}? What happened then?"],
    "missing": ["What's {who}'s name?",
                "I don't know {who}'s name yet. What is it?"],
    "ask_like": ["What does {who} love?",
                 "What does {who} like to do?"],
}
MEMORY_ANSWER_FRAMES = {
    "about": ["{facts}"],
    "likes": ["{facts}"],
    "today": ["Today {facts}"],
    # a wait it can only guess at: what the owner said the same way before
    "maybe": ["Is it {value} again? Earlier {facts_low}.",
              "Is it still {value}? Last time {facts_low}."],
    "none_yet": ["You haven't told me {what} yet. What is it?",
                 "I don't know {what} yet. Will you tell me?"],
    "unknown": ["You haven't told me about {who} yet. Tell me about them?"],
    "name_only": ["I know the name {who}, but not much else yet. Tell me more?"],
    "is_a_yes": ["Yes. {Who} is a {via}, and a {via} is a kind of {kind}."],
    "is_a_same": ["Yes, {who} is a {kind}."],
    "is_a_unsure": ["I'm not sure. I know {who} is a {via}, but not if that's a {kind}.",
                    "I don't know that yet. Is {who} a {kind}?"],
    "name": ["{Who}'s name is {name}."],
}
# Sir's log (Dec 14): a favourite is kept, and asked about, so its reason can follow;
# the reason, when it comes, is handed back with the fact it explains.
FAVORITE_FRAMES = ["{Value}, I'll remember that's {owner} favorite {thing}. Why {value}?",
                   "{Value}! Good to know that's {owner} favorite {thing}. What do you like about it?"]
# Someone else's favourite: kept, without asking the owner why another person likes it.
OTHER_FAVORITE_FRAMES = ["{Value}, I'll remember that's {owner} favorite {thing}.",
                         "{Value}! Good to know that's {owner} favorite {thing}."]
# Anything the owner tells about themselves that nothing else answers is said back, so
# they know it was kept; told only "one thing" or "something", it asks what it is, and
# the answer is said back the same way (engine/agora_mind.py _store and _fill). One way
# for every relation, not a line per kind of statement (Sir, Dec 17).
# The opening nod is the Agora's own (agora_wording opener: 'Got it,' becomes its 'Right,'
# or 'Gotcha,'), like every other line it hands back, so it isn't a fixed 'okay'.
KEPT_FRAMES = ["{Fact}, got it.", "Got it, {fact}. I'll remember that."]
WAITING_FRAMES = {"thing": ["What's the {stand}?", "What is it? I'm listening."],
                  "": ["What is it? I'm listening.", "Oh? Tell me."]}
REASON_FRAMES = ["{Fact}. I'll remember that.",
                 "{Fact}. That's a good reason, I'll keep it."]
FOOD_CHECK_FRAMES = ["{Facts}. Is that a food? I'm still learning what's food.",
                     "{Facts}, right? Is that something you eat?"]
NAME_CURIOSITY_FRAMES = ["Who's {word}?", "Who's {word}? Tell me about them."]
RECENT_BASES = 8            # stock lines remembered as said lately (novelty pressure)
REACTION_GAP = 3               # replies between borrowed reactions, so it never becomes a tic

# A new name that acts like something it knows: "Max barked" after Deeni barked.
NAME_GUESS_FRAMES = ["Is {word} a {other} too?"]

# Handing a first-person statement back keeps the reply on what was said.
REFLECTION_FRAMES = ["Oh, {heard}? How's that going?",
                     "So {heard}. What's next?",
                     "Got it, {heard}. Tell me how it goes."]


# Words that carry nothing of what was said. A closing question or "tell me"
# made only of these asks for more without using what it was given (directive
# section 11), so it is taken off a stock line and an echo; a line left with
# nothing of its own drops out rather than being sent bare.
EMPTY_PROMPT_WORDS = frozenset("""
    a about all and answer any anything are be did do does else feel feeling
    feelings for go goes going happen happened happens how how's hows is it
    it's know let me more next now oh okay ok on really s so tell that that's
    the then there think this to up was what what's whats with yeah you your
    could can would will today tonight""".split())
PROMPT_MOVES = ("seed_line", "reflection", "topic_reflection")


def _strip_empty_prompts(text: str) -> Optional[str]:
    """Take content-free closing prompts off a line; None when nothing is left."""
    parts = re.findall(r"[^.!?]+[.!?]*", text or "")
    while parts:
        last = parts[-1].strip()
        words = [w.lower() for w in re.findall(r"[A-Za-z']+", last)]
        prompt = last.endswith("?") or (words[:2] in (["tell", "me"], ["let", "me"]))
        if words and prompt and all(w in EMPTY_PROMPT_WORDS for w in words):
            parts.pop()
            continue
        break
    kept = "".join(parts).strip()
    if len(re.findall(r"[A-Za-z']+", kept)) < 3:
        return None
    return kept


# Directed frames. Agora is a directed public product: the frames are authored,
# the slots ({topic}, {assoc}, {percept}, {word}, {name}) are filled only from
# what this companion has learned from its own user.
TOPIC_FRAMES = {
    "social": ["Good to hear from you, {name}. Still thinking about {topic}?",
               "Hey {name}! How's {topic} going?"],
    "emotional": ["That sounds like a lot, {name}. Is it about {topic}?",
                  "I'm here, {name}. Tell me more about {topic}."],
    "inquiry": ["I don't know much about {topic} yet. Tell me about it?",
                "Good question about {topic}. What do you think?"],
    "sharing": ["{Topic} again? Tell me more!",
                "I like hearing about {topic}. What happened next?",
                "So {topic}. What's the best part?"],
    "agreement": ["Right, {topic}. Glad we're on the same page.",
                  "Exactly. {Topic} it is."],
    "disagreement": ["Fair enough. What would you change about {topic}?",
                     "Okay, I hear you on {topic}. What am I missing?"],
    "action": ["I'll keep {topic} in mind. What's the first step?",
               "Let's figure out {topic} together. Where do we start?"],
}

# Intents whose reply shape differs from the rest of their family.
INTENT_TOPIC_FRAMES = {
    "THANK": ["Anytime, {name}. I liked hearing about {topic}.",
              "You're welcome! Tell me more about {topic} sometime."],
    "APOLOGIZE": ["It's okay, {name}. We can come back to {topic} whenever.",
                  "No worries at all. Want to keep going with {topic}?"],
}

ASSOCIATION_FRAMES = {
    "inquiry": ["From what you've told me, {topic} goes with {assoc}.",
                "Last time {topic} came up, you mentioned {assoc}."],
    "default": ["Last time {topic} came up, you mentioned {assoc}. Is that part of it?",
                "{Topic} and {assoc} again! I remember that.",
                "That makes me think of {assoc}. You always bring it up with {topic}."],
}

GROUNDED_FRAMES = [
    "{Topic}! That reminds me of the {percept} I saw.",
    "When you say {topic}, I picture the {percept} from before.",
]

CURIOSITY_FRAMES = [
    "What's {word}? I haven't heard that one before.",
    "{Word}? Tell me what that is.",
    "I'm still learning. What does {word} mean to you?",
]

# A word it doesn't know but can relate to one it does: check the guess.
INFERENCE_FRAMES = {
    "like": ["{Word}? Is that like {other}?", "Is {word} kind of like {other}?"],
    "kind": ["{Word}, is that a kind of {other}?", "Is {word} a kind of {other}?"],
}

# Answering what a word means, from general knowledge or what it was taught.
KNOWN_MEANING_FRAMES = ["{Word} means {meaning}.", "I know that one. {Word} means {meaning}."]
INFERRED_MEANING_FRAMES = ["I think {word} means {meaning}.", "{Word}? That would be {meaning}."]
UNKNOWN_MEANING_FRAMES = ["I don't know {word} yet. What does it mean?"]
ASKED_GUESS_FRAMES = {
    "like": ["I'm not sure yet. Is {word} like {other}?"],
    "kind": ["I'm not sure yet. Is {word} a kind of {other}?"],
}
LEARNED_FRAMES = {
    "like": ["Got it. {Word} is like {other}.", "{Word}, like {other}. I'll remember that."],
    "kind": ["Got it. {Word} is a kind of {other}.", "So {word} is a kind of {other}. I'll remember that."],
    "opposite": ["Got it. {Word} is the opposite of {other}."],
    "gloss": ["Got it. Thanks for explaining {word}.", "Okay, {word}. I'll remember that."],
    "said": ["Got it. {Word} is {other}.", "Okay, {word} is {other}. I'll remember that."],
}
# Words of a meaning question that aren't what it's about ("what does X mean").
MEANING_QUESTION_WORDS = {"mean", "means", "meaning", "meant", "word"}
MEANING_MAX_WORDS = 12        # per sense; a word with two senses says both


# ============================================================================
# HELPERS
# ============================================================================

def _tokens(text: str) -> List[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


# Hellos and goodbyes are answered as hellos and goodbyes, whatever else the turn holds.
_THANKS = r"(?:(?:thanks|thank you|thx|ok|okay|alright|cool)[,!.]?\s+)?"
_GREETING = re.compile(
    r"^\s*(hi|hey|hello|hiya|howdy|yo|good (?:morning|afternoon|evening)|morning|"
    r"afternoon|evening)( there| again)?(?:,? \w+)?\s*[!.]*\s*$", re.IGNORECASE)
_FAREWELL = re.compile(
    r"^\s*" + _THANKS + r"(?:bye(?: bye| for now)?|goodbye|see (?:you|ya)(?: later| soon| tomorrow)?|"
    r"later|catch you later|talk (?:to you )?(?:later|soon)|good ?night|night|"
    r"take care|gotta go|i have to go|i'm off|i'm heading out)(?:,? \w+)?\s*[!.]*\s*$",
    re.IGNORECASE)
_NOD = re.compile(r"^\s*(?:ok|okay|alright|all right|cool|sure|right|mm+|hmm+|mhm|got it|"
                  r"i see|fair enough|gotcha|nice|neat|yep|yup|true|makes sense|for sure|"
                  r"bet|same)\s*[.!]*\s*$", re.IGNORECASE)
_BYES = ["Bye, {name}. Talk soon.", "See you, {name}.", "Take care, {name}."]


def usable_phrase(text: str) -> bool:
    """Whether a phrase picked up from the owner can stand as a whole reply.

    It needs two words or more, one of them more than a function word, and it is
    not a question of theirs said back to them. "was", "or" and "the" never are.
    """
    words = _tokens(text)
    if len(words) < 2 or not any(w not in FUNCTION_WORDS for w in words):
        return False
    return not is_question(text)


def social_reply(user_text: str, name: str, turn: int = 0) -> Optional[str]:
    """A hello or a goodbye, answered in kind; None for anything else."""
    text = (user_text or "").strip()
    if _FAREWELL.match(text):
        low = text.lower()
        thanks = "You're welcome. " if re.match(r"\s*(thanks|thank you|thx)\b", low) else ""
        if "night" in low:
            return f"{thanks}Good night, {name}."
        return thanks + _BYES[turn % len(_BYES)].format(name=name)
    m = _GREETING.match(text)
    if m:
        word = m.group(1).lower()
        part = re.search(r"morning|afternoon|evening", word)
        if part:
            return f"Good {part.group(0)}, {name}."
        if word in ("yo", "howdy", "hiya"):
            word = "hey"
        again = " again" if (m.group(2) or "").strip() == "again" else ""
        return f"{word.capitalize()}{again}, {name}."
    return None


_DEFINITIONAL = re.compile(
    r"^\s*(?:(?:it'?s|it is|its|that'?s|that is)"
    r"(?!\s+(?!(?:some|no|any|every)?thing\b)\w+ing\b)"
    r"(?!\s+(?:so|too|very|really|cold|hot|warm|late|early|sunny|cloudy|windy|outside|time)\b)|"
    r"a|an|the|means|like|kind of|sort of|"
    r"\w+ means|\w+ is (?:a|an|like|when|kind|sort|the opposite)|it means)\b", re.IGNORECASE)


def _a(noun: str) -> str:
    """'a dog', 'an owl'."""
    noun = (noun or "").strip()
    return ("an " if noun[:1].lower() in "aeiou" else "a ") + noun if noun else noun


def _cap(word: str) -> str:
    return word[:1].upper() + word[1:] if word else word


def _base_intents(intent: str) -> List[str]:
    """Resolve a hybrid intent (A_B_HYBRID) to its base intents."""
    if intent and intent.endswith("_HYBRID"):
        parts = intent[: -len("_HYBRID")].split("_")
        return [p for p in parts if p in INTENT_FAMILY] or ["INFORM"]
    return [intent or "INFORM"]


def _families(intent: str) -> List[str]:
    fams = []
    for base in _base_intents(intent):
        fam = INTENT_FAMILY.get(base, "sharing")
        if fam not in fams:
            fams.append(fam)
    return fams


def generalize_reply(text: str, slot_values: Dict[str, str],
                     other_learned: Optional[List[str]] = None) -> Optional[str]:
    """Turn a concrete reply into a reusable template.

    slot_values maps a slot name (topic, assoc, percept) to the learned word that
    filled it. Each word becomes its own slot, keeping a capital where the word was
    capitalised. Returns None when other learned words would stay baked in, since
    such a template only fits the conversation it came from.
    """
    template = text
    for slot, word in sorted(slot_values.items(), key=lambda kv: len(kv[1] or ""), reverse=True):
        if not word:
            continue
        def _slot(m, slot=slot):
            at_start = re.search(r"(^|[.!?]\s+)$", m.string[:m.start()]) is not None
            return "{" + (_cap(slot) if at_start else slot) + "}"
        template = re.sub(rf"\b{re.escape(word)}\b", _slot, template, flags=re.IGNORECASE)
    for word in other_learned or []:
        if word and re.search(rf"\b{re.escape(word)}\b", template, flags=re.IGNORECASE):
            return None
    template = re.sub(r"\b\d+\b", "{number}", template)
    return template


# ============================================================================
# 1. PER-AI VARIATION PROFILE
# ============================================================================

class AIVariationProfile:
    """
    Specialization pair + random ability multipliers + personality offsets.

    Drawn once per AI from a seed derived from its account id, then persisted,
    so the same companion keeps the same character across restarts while two
    different companions differ.
    """

    FILE_NAME = "variation_profile.json"

    def __init__(self, primary: SpecializationType, secondary: SpecializationType,
                 ability_multipliers: Dict[str, float],
                 personality_offsets: Dict[str, float], seed: str,
                 onboarding_name: str = "", behavior_mode: str = ""):
        self.onboarding_name = onboarding_name
        self.behavior_mode = behavior_mode
        self.primary = primary
        self.secondary = secondary
        self.ability_multipliers = ability_multipliers
        self.personality_offsets = personality_offsets
        self.seed = seed

    @classmethod
    def generate(cls, seed_source: str, ai_name: str = "",
                 mode: str = "", birth_record=None) -> "AIVariationProfile":
        seed = hashlib.sha256(f"agora-variation:{seed_source}".encode()).hexdigest()
        rng = random.Random(seed)
        if birth_record is not None:
            primary = SpecializationType(birth_record["primary"])
            secondary = SpecializationType(birth_record["secondary"])
            mode = birth_record["mode"]
        else:
            # Legacy/headless compatibility only. App startup refuses a new
            # identity without the post-audio immutable birth record.
            roster = list(SpecializationType)
            primary = rng.choice(roster)
            secondary = rng.choice([s for s in roster if s != primary] or roster)
        multipliers = {d: round(rng.uniform(*ABILITY_MULTIPLIER_RANGE), 3) for d in LEARNING_DOMAINS}
        offsets = {t: round(rng.uniform(*PERSONALITY_OFFSET_RANGE), 3) for t in PERSONALITY_TRAITS}
        return cls(primary, secondary, multipliers, offsets, seed,
                   onboarding_name=ai_name, behavior_mode=mode)

    @classmethod
    def load_or_create(cls, storage_dir: Path, seed_source: str,
                       ai_name: str = "", mode: str = "",
                       birth_record=None) -> "AIVariationProfile":
        path = Path(storage_dir) / cls.FILE_NAME
        if path.exists():
            try:
                with open(path, "r") as f:
                    profile = cls.from_dict(json.load(f))
                    # Existing companions are NOT silently reborn, even when
                    # new pronunciation or onboarding information appears.
                    if birth_record is not None and (
                        profile.primary.value != birth_record["primary"]
                        or profile.secondary.value != birth_record["secondary"]
                        or (profile.behavior_mode and
                            profile.behavior_mode != birth_record["mode"])
                    ):
                        raise ValueError("Committed birth conflicts with saved variation identity")
                    return profile
            except ValueError:
                raise
            except Exception as e:
                # Do not regenerate an existing identity on damaged storage.
                raise RuntimeError("Saved variation profile unreadable; recovery required") from e
        profile = cls.generate(seed_source, ai_name=ai_name, mode=mode,
                               birth_record=birth_record)
        profile.save(storage_dir)
        logger.info(f"[COMPOSER] New variation profile: {profile.primary.value}/"
                    f"{profile.secondary.value} multipliers={profile.ability_multipliers}")
        return profile

    def save(self, storage_dir: Path):
        try:
            Path(storage_dir).mkdir(parents=True, exist_ok=True)
            write_json(Path(storage_dir) / self.FILE_NAME, self.to_dict(), indent=2)
        except Exception as e:
            logger.error(f"[COMPOSER] Could not save variation profile: {e}")

    def specialization_profile(self) -> SpecializationProfile:
        return SpecializationProfile(primary=self.primary, secondary=self.secondary,
                                     behavior_mode=self.behavior_mode or "introvert")

    def gain_vector(self) -> Dict[str, float]:
        """Specialization gains (60/40 blend) scaled by this AI's random multipliers."""
        base = self.specialization_profile().get_gain_vector()
        return {d: round(base.get(d, 1.0) * self.ability_multipliers.get(d, 1.0), 3)
                for d in LEARNING_DOMAINS}

    def apply_personality(self, voice_genome: Dict[str, float]) -> Dict[str, float]:
        """Return a copy of the voice genome nudged by this AI's personality offsets."""
        shaped = dict(voice_genome)
        for trait, offset in self.personality_offsets.items():
            if trait in shaped:
                shaped[trait] = max(0.0, min(1.0, shaped[trait] + offset))
        return shaped

    def to_dict(self) -> Dict[str, Any]:
        return {
            "primary": self.primary.value,
            "secondary": self.secondary.value,
            "onboarding_name": self.onboarding_name,
            "behavior_mode": self.behavior_mode,
            "ability_multipliers": self.ability_multipliers,
            "personality_offsets": self.personality_offsets,
            "seed": self.seed,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AIVariationProfile":
        return cls(
            SpecializationType(data["primary"]),
            SpecializationType(data["secondary"]),
            {d: float(v) for d, v in data.get("ability_multipliers", {}).items()},
            {t: float(v) for t, v in data.get("personality_offsets", {}).items()},
            data.get("seed", ""),
            onboarding_name=data.get("onboarding_name", ""),
            behavior_mode=data.get("behavior_mode", ""),
        )


# ============================================================================
# 2. CONVERSATIONAL MEMORY (associations + user phrasebook)
# ============================================================================

class ConversationalMemory:
    """
    What the companion remembers about how its user talks:
    - associations: which learned topic words come up together
    - phrasebook: the user's own short phrasings per intent (greetings, thanks...)
    - recent topics and recent outputs (for continuity and novelty)
    """

    FILE_NAME = "conversation_memory.json"

    def __init__(self):
        self.associations: Dict[str, Dict[str, float]] = defaultdict(dict)
        self.phrasebook: Dict[str, Dict[str, int]] = defaultdict(dict)
        self.recent_topics: deque = deque(maxlen=6)
        self.recent_outputs: deque = deque(maxlen=RECENT_OUTPUT_WINDOW)
        # word -> {"cap": n, "low": n}: how the user writes it mid-sentence
        self.surface_forms: Dict[str, Dict[str, int]] = defaultdict(dict)

    # -- surface forms ------------------------------------------------------
    def observe_surface(self, text: str):
        """Count capitalised vs lower-case use of each word away from sentence starts."""
        for sentence in re.split(r"[.!?]+\s*", text or ""):
            words = re.findall(r"[A-Za-z0-9']+", sentence)
            for w in words[1:]:
                if w.lower() == "i":
                    continue
                key = "cap" if w[:1].isupper() else "low"
                row = self.surface_forms[w.lower()]
                row[key] = row.get(key, 0) + 1

    def display(self, word: str) -> str:
        """The word as the user writes it (names stay capitalised)."""
        row = self.surface_forms.get(word, {})
        return _cap(word) if row.get("cap", 0) > row.get("low", 0) else word

    # -- associations -------------------------------------------------------
    def observe_topics(self, topics: List[str], lexical_gain: float = 1.0):
        seen = set()
        for i, a in enumerate(topics):
            for b in topics[i + 1:]:
                if a == b:
                    continue
                for x, y in ((a, b), (b, a)):
                    self.associations[x][y] = self.associations[x].get(y, 0.0) + lexical_gain
                    seen.add((x, y))
        # decay pairs not reinforced this turn
        for x in list(self.associations.keys()):
            row = self.associations[x]
            for y in list(row.keys()):
                if (x, y) not in seen:
                    row[y] *= ASSOCIATION_DECAY
                    if row[y] < 0.25:
                        del row[y]
            if len(row) > MAX_ASSOCIATIONS_PER_WORD:
                keep = sorted(row.items(), key=lambda kv: kv[1], reverse=True)[:MAX_ASSOCIATIONS_PER_WORD]
                self.associations[x] = dict(keep)
            if not self.associations[x]:
                del self.associations[x]
        for t in topics:
            if t in self.recent_topics:
                self.recent_topics.remove(t)
            self.recent_topics.append(t)

    def strongest_association(self, word: str, exclude: List[str]) -> Optional[Tuple[str, float]]:
        row = self.associations.get(word, {})
        best = [(w, s) for w, s in row.items() if w not in exclude and s >= ASSOCIATION_MIN_STRENGTH]
        if not best:
            return None
        return max(best, key=lambda kv: kv[1])

    # -- phrasebook ---------------------------------------------------------
    def observe_phrase(self, intent: str, text: str):
        words = _tokens(text)
        if not words or len(words) > PHRASE_MAX_WORDS:
            return
        phrase = text.strip()
        if not phrase:
            return
        book = self.phrasebook[intent]
        book[phrase] = book.get(phrase, 0) + 1

    def promoted_phrases(self, intent: str, voice_gain: float = 1.0) -> List[str]:
        needed = max(1, round(PHRASE_PROMOTION_COUNT / max(0.5, voice_gain)))
        return [p for p, n in self.phrasebook.get(intent, {}).items() if n >= needed]

    # -- persistence --------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "associations": {k: dict(v) for k, v in self.associations.items()},
            "phrasebook": {k: dict(v) for k, v in self.phrasebook.items()},
            "recent_topics": list(self.recent_topics),
            "surface_forms": {k: dict(v) for k, v in self.surface_forms.items()},
        }

    def load(self, data: Dict[str, Any]):
        self.associations = defaultdict(dict, {k: dict(v) for k, v in data.get("associations", {}).items()})
        self.phrasebook = defaultdict(dict, {k: dict(v) for k, v in data.get("phrasebook", {}).items()})
        self.recent_topics = deque(data.get("recent_topics", []), maxlen=6)
        self.surface_forms = defaultdict(dict, {k: dict(v) for k, v in data.get("surface_forms", {}).items()})


# ============================================================================
# 3. THE COMPOSER
# ============================================================================

class Variant:
    __slots__ = ("move", "text", "weight", "coherence", "topic", "slots")

    def __init__(self, move: str, text: str, topic: str = "", slots: Optional[Dict[str, str]] = None):
        self.move, self.text, self.topic = move, text, topic
        self.slots = dict(slots or {})
        self.weight, self.coherence = 0.0, 0.0


class LearnedResponseComposer:
    """
    Builds the reply content from the companion's learned state.

    Wiring (set by OfflineAI):
        lexicon         - LexiconManager (stable lexemes, intent maps)
        evolution       - SelfGenerativeEvolution (template learner, groundings)
        audio           - AudioManager (phonetic lexemes from the user's voice)
        vision          - VisionManager (visual concepts) - optional
        seed_lines      - callable(intent, user_name) -> list of directed fallback lines
    """

    def __init__(self, storage_dir: str, seed_source: str, lexicon=None, evolution=None,
                 audio=None, vision=None,
                 seed_lines: Optional[Callable[[str, str], List[str]]] = None,
                 rng: Optional[random.Random] = None,
                 ai_name: str = "", behavior_mode: str = "",
                 birth_record=None):
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.lexicon = lexicon
        self.evolution = evolution
        self.audio = audio
        self.vision = vision
        self.seed_lines = seed_lines
        self.rng = rng or random.Random()

        self.profile = AIVariationProfile.load_or_create(
            self.storage_dir, seed_source, ai_name=ai_name, mode=behavior_mode,
            birth_record=birth_record)
        self.memory = ConversationalMemory()
        # Its own way of saying its stock lines (engine/agora_wording.py), born with it.
        self.wording = OwnWording(seed=self.profile.seed, traits=self.profile.personality_offsets)
        self.wisdom = ExpressionWisdomStore()
        self.move_fitness: Dict[str, float] = {m: 0.5 for m in MOVE_BASE_WEIGHT}
        self.generation = 0

        self._last: Optional[Dict[str, Any]] = None   # last chosen variant + context
        # General knowledge of words (agora_knowledge.WordKnowledge), set by the core.
        self.knowledge = None
        self.ai_name = (ai_name or "").lower()
        self._just_learned: Optional[Dict[str, str]] = None
        self._reaction_at = -REACTION_GAP          # when it last borrowed the owner's reaction
        # the stock lines it said lately, as the lines themselves: what it finally says is
        # in its own wording ('Right, Tester!'), so the said text alone can't tell that
        # 'Right.' was just said and the novelty pressure missed it
        self._recent_bases: List[str] = []
        # What the owner said lately, handed back in their own terms, and the
        # last question about itself it answered (for "why", "care to share").
        self._heard: deque = deque(maxlen=4)
        # The shared mind hub (agora_mind.Mind), set by the core.
        self.mind = None
        # Reasoning on the concept map (agora_map_talk.MapTalk), set by the core.
        self.map_talk = None
        # The phone: requests to open apps, search, set alarms and the like, and how the
        # phone is doing (engine/agora_phone.py), set by the core.
        self.phone = None
        # Which add-ons this companion has (engine/agora_addons.py), set by the core.
        self.addons = None
        self._last_self_kind: Optional[str] = None
        self._valence = 0.0
        self._load_state()

    # ------------------------------------------------------------------
    # Learned-state readers
    # ------------------------------------------------------------------
    def _competency_factor(self, gain_domain: str) -> float:
        """Replies drawing on a domain lean on how competent that domain is.

        At the basic birth level a move keeps most of its weight; as the
        domain's competency grows the move is chosen more often.
        """
        ledger = getattr(self, "competency", None)
        if ledger is None:
            return 1.0
        try:
            level = ledger.level_for_gain_domain(gain_domain)
        except Exception:
            return 1.0
        if level is None:
            return 1.0
        return 0.6 + 0.8 * level

    def lexical_maturity(self) -> float:
        if not self.lexicon:
            return 0.0
        content = [w for w in self.lexicon.entries if w not in FUNCTION_WORDS]
        return min(1.0, len(content) / LEXICAL_MATURITY_SATURATION)

    def _is_topic_word(self, word: str) -> bool:
        if len(word) < 3 or word in FUNCTION_WORDS or word.isdigit():
            return False
        if not self.lexicon or word not in self.lexicon.entries:
            return False
        # A topic is a thing talked about: a word the word pack knows only as a verb or
        # an adjective ("hear", "telling") is not one (Sir's log, Dec 16: "I like hearing
        # about hear"). Words the pack doesn't hold, taught by the owner, stay eligible.
        pack = getattr(getattr(self, "knowledge", None), "pack", None)
        if pack is not None:
            known = pack.entry(word)
            if known and known[0] != "n":
                return False
        entry = self.lexicon.entries[word]
        # Data-driven function-word test: spread evenly across many intents
        intents = [v for v in entry.intent_map.values() if v > 0]
        return not (len(intents) >= 5 and max(intents) < 0.35)

    def topics_in(self, text: str) -> List[str]:
        """Learned (stable) content words in the text, most salient first."""
        seen, topics = set(), []
        for w in _tokens(text):
            if w not in seen and self._is_topic_word(w):
                seen.add(w)
                topics.append(w)
        if not self.lexicon:
            return topics

        def salience(w):
            e = self.lexicon.entries[w]
            assoc = sum(self.memory.associations.get(w, {}).values())
            return e.frequency + 0.5 * assoc
        return sorted(topics, key=salience, reverse=True)

    def unknown_words(self, text: str, names=()) -> List[str]:
        """Words heard for the first time that it can't place from what it knows."""
        if not self.lexicon:
            return []
        skip = {n for n in names if n} | {self.ai_name}
        return [w for w in _tokens(text)
                if len(w) >= 4 and w not in FUNCTION_WORDS and not w.isdigit()
                and w not in skip
                # "sunny" or "SUNY" is how the recognizer heard "Sunni": a name, not a new word.
                and not any(len(n) >= 3 and sounds_like(w, n) for n in skip)
                and w not in self.lexicon.entries
                and not (self.knowledge is not None and self.knowledge.knows(w))
                and not (self.mind is not None and w in self.mind.entities)
                and self.lexicon.candidates.get(w) is not None
                and self.lexicon.candidates[w].occurrence_count <= 1]

    def _meaning_variants(self, user_text: str, fill) -> List[Variant]:
        """Answer "what does X mean?", and say what it just learned.

        These replies answer the owner directly, so they are marked "focus":
        when there is one, the reply is chosen from them alone.
        """
        variants: List[Variant] = []
        if self.knowledge is None:
            return variants
        learned, self._just_learned = self._just_learned, None
        if learned:
            for frame in LEARNED_FRAMES.get(learned["relation"], LEARNED_FRAMES["gloss"]):
                text = fill(frame, word=learned["word"], other=learned.get("other", ""))
                if text:
                    variants.append(Variant("knowledge_answer", text, learned["word"],
                                            {"word": learned["word"], "focus": True}))
            return variants
        asked = asked_meaning_of(user_text, FUNCTION_WORDS)
        if not asked or asked == self.ai_name:
            return variants
        understood = self.knowledge.understand(asked)
        meaning = understood.meaning(MEANING_MAX_WORDS) if understood else ""
        if meaning:
            frames = (KNOWN_MEANING_FRAMES if understood.how in ("same", "learned")
                      else INFERRED_MEANING_FRAMES)
            for frame in frames:
                text = fill(frame, word=asked, meaning=meaning)
                if text:
                    variants.append(Variant("knowledge_answer", text, asked,
                                            {"word": asked, "focus": True}))
            return variants
        guess = self.knowledge.guess(asked)
        if guess:
            # Not known, but it can be placed: say so and check the guess.
            relation, other = guess
            for frame in ASKED_GUESS_FRAMES[relation]:
                text = fill(frame, word=asked, other=other)
                if text:
                    variants.append(Variant("inference_probe", text, asked,
                                            {"word": asked, "relation": relation,
                                             "other": other, "focus": True}))
            return variants
        for frame in UNKNOWN_MEANING_FRAMES:
            text = fill(frame, word=asked)
            if text:
                variants.append(Variant("curiosity_probe", text, asked,
                                        {"word": asked, "focus": True}))
        return variants

    def _word_count(self) -> int:
        knowledge = self.knowledge
        if knowledge is None:
            return len(getattr(self.lexicon, "entries", {}) or {})
        return int(getattr(knowledge, "vocabulary_size", 0)) + len(getattr(knowledge, "learned", {}) or {})

    def _self_answers(self, kind: str, topics: List[str], fill) -> List[Variant]:
        """Answer a question aimed at the companion from its real state."""
        asked_again = kind == self._last_self_kind
        if kind == "share":
            # "Care to share?" asks for more of what it just said.
            kind = self._last_self_kind or "thinking"
            asked_again = False
        if kind == "why":
            keys = ["why"]
            extra = {}
        elif kind == "wellbeing":
            mood = ("up" if self._valence > 0.2 else "low" if self._valence < -0.2 else "even")
            keys, extra = ["wellbeing_" + mood], {}
        elif kind == "thinking":
            things = [t for t in list(self.memory.recent_topics)[::-1] if t not in topics][:2]
            if self._heard:
                keys, extra = ["thinking_heard"], {"heard": self._heard[-1]}
            elif things:
                keys, extra = ["thinking_words"], {"things": " and ".join(things)}
            else:
                keys, extra = ["thinking_none"], {}
        elif kind == "opinion":
            # Its view comes from the last thing it was told and how that felt.
            news = getattr(self.mind, "last_news", None) if self.mind is not None else None
            said = self.mind.realize(news[0]) if news else ""
            if said:
                tone = "low" if news[1] < -0.2 else "up" if news[1] > 0.2 else "even"
                keys, extra = ["opinion_" + tone], {"fact": said}
            else:
                keys, extra = ["opinion_none"], {}
        elif kind == "knows":
            count = self._word_count()
            shown = "{:,}".format(int(round(count, -2))) if count >= 100 else str(count)
            taught = [w for w, rec in (getattr(self.knowledge, "learned", {}) or {}).items()
                      if (rec or {}).get("source", "owner") == "owner"][-2:]
            if taught:
                keys, extra = ["knows_taught"], {"count": shown,
                                                 "taught": " and ".join(f'"{w}"' for w in taught)}
            else:
                keys, extra = ["knows_plain"], {"count": shown}
        elif kind == "topic_offer":
            thing = next((t for t in list(self.memory.recent_topics)[::-1]), "")
            keys, extra = (["topic_offer_known"], {"thing": thing}) if thing else (["topic_offer_none"], {})
        else:
            keys, extra = [kind], {}
        variants = []
        for key in keys:
            for frame in SELF_ANSWER_FRAMES.get(key, []):
                # "Like I said" only when it really did say it a moment ago.
                if frame.startswith("Like I said") and not asked_again:
                    continue
                text = fill(frame, **extra)
                if text:
                    variants.append(Variant("self_answer", text, "",
                                            {"kind": kind, "focus": True}))
        if variants and kind != "why":
            self._last_self_kind = kind
        return variants

    def _show(self, word: str) -> str:
        """A word as it should be said: "your sister", "Deeni", or the user's spelling."""
        if self.mind is not None:
            try:
                shown = self.mind.display_for_word(word)
            except Exception:
                shown = None
            if shown and shown != "you":
                return shown
        return self.memory.display(word)

    def _mind_variants(self, user_text: str, asking: bool, fill) -> List[Variant]:
        """Answer from what it was told, or say what it reasoned across its senses."""
        mind = self.mind
        if mind is None:
            return []
        variants: List[Variant] = []
        if asking:
            ans = mind.answer(user_text)
            if ans is not None:
                key = ans.kind
                slots = dict(ans.slots)
                if key == "is_a":
                    verdict = slots.get("verdict")
                    if verdict == "yes":
                        key = "is_a_same" if slots.get("via") in ("", slots.get("kind")) else "is_a_yes"
                    else:
                        key = "is_a_unsure" if slots.get("via") else "none_yet"
                        slots.setdefault("what", "that")
                if ans.facts:
                    said = [t for t in (mind.realize(k) for k in ans.facts) if t]
                    if key == "today":
                        # "you walked Deeni, had a long day, and took Deeni out"
                        parts = [said[0]] + [re.sub(r"^you\s+", "", t) for t in said[1:]]
                        slots["facts"] = (", ".join(parts[:-1]) + ", and " + parts[-1]
                                          if len(parts) > 2 else " and ".join(parts))
                    else:
                        slots["facts"] = ". ".join(t[:1].upper() + t[1:] for t in said)
                        slots["facts_low"] = said[0] if said else ""
                if key == "food_check":
                    # "You love spaghetti. Is that a food?" - a yes teaches the word.
                    for frame in FOOD_CHECK_FRAMES:
                        text = fill(frame, facts=slots.get("facts", ""))
                        if text:
                            variants.append(Variant("inference_probe", text, slots["word"],
                                                    {"word": slots["word"], "relation": "kind",
                                                     "other": "food", "focus": True,
                                                     "facts": list(ans.facts)}))
                    return variants
                for frame in MEMORY_ANSWER_FRAMES.get(key, []):
                    text = fill(frame, **{k: v for k, v in slots.items() if isinstance(v, str)})
                    if text:
                        text = text if text[-1:] in ".!?" else text + "."
                        variants.append(Variant("memory_answer", text, "",
                                                {"focus": True, "facts": list(ans.facts),
                                                 "kind": key}))
                return variants
        reason_key = getattr(mind, "turn_reason", None)
        if not asking and reason_key and reason_key in mind.facts:
            for frame in REASON_FRAMES:
                text = fill(frame, fact=mind.realize(reason_key))
                if text:
                    variants.append(Variant("reflection", text, "",
                                            {"focus": True, "facts": [reason_key]}))
            return variants
        if not asking and getattr(mind, "mind_waiting", False):
            # "I got one thing on my mind": it asks for the thing, and keeps the answer.
            stand = str((getattr(mind, "pending", None) or {}).get("stand_in", ""))
            for frame in WAITING_FRAMES["thing" if "thing" in stand else ""]:
                text = fill(frame, stand=stand)
                if text:
                    variants.append(Variant("curiosity_probe", text, "", {"focus": True}))
            return variants
        filled = getattr(mind, "filled_now", None)
        if not asking and filled and filled in mind.facts:
            # the thing it asked for: said back as the whole fact it completes
            for frame in KEPT_FRAMES:
                text = fill(frame, fact=mind.realize(filled))
                if text:
                    variants.append(Variant("reflection", text, "", {"focus": True, "facts": [filled]}))
            return variants
        for key in ([] if asking else mind.turn_facts[:1]):
            fact = mind.facts.get(key)
            if fact is not None and fact.relation.startswith("favorite ") and not fact.why:
                owner = "your" if fact.subject == "user" else mind.display(fact.subject) + "'s"
                for frame in (FAVORITE_FRAMES if fact.subject == "user" else OTHER_FAVORITE_FRAMES):
                    text = fill(frame, value=fact.value, owner=owner,
                                thing=fact.relation[len("favorite "):])
                    if text:
                        variants.append(Variant("reflection", text, "",
                                                {"focus": True, "facts": [key]}))
                if variants:
                    return variants
        thoughts = mind.think()
        # News about someone else, handed back in the owner's words.
        for key in mind.turn_facts[:1]:
            fact = mind.facts.get(key)
            if fact is not None and fact.subject not in ("user", "surroundings") \
                    and fact.relation in ("did", "does", "is", "has", "wants", "at",
                                          "makes_feel", "likes", "loves", "hates", "lives", "works"):
                for frame in THOUGHT_FRAMES["news"]:
                    text = fill(frame, fact=mind.realize(key))
                    if text:
                        variants.append(Variant("reflection", text, "", {"facts": [key]}))
        for t in thoughts[:3]:
            if t.kind in ("who", "guess"):
                # Asked as a probe, so the owner's answer is kept as who they are.
                move = "curiosity_probe" if t.kind == "who" else "inference_probe"
                frames = NAME_CURIOSITY_FRAMES if t.kind == "who" else NAME_GUESS_FRAMES
                for frame in frames:
                    text = fill(frame, word=t.slots["word"], other=t.slots.get("other", ""))
                    if text:
                        variants.append(Variant(move, text, t.slots["word"],
                                                {"word": t.slots["word"], "who": t.kind == "who",
                                                 "relation": "kind", "other": t.slots.get("other", ""),
                                                 "focus": True, "_thought": t}))
                continue
            for frame in THOUGHT_FRAMES.get(t.kind, []):
                text = fill(frame, **t.slots)
                if text:
                    variants.append(Variant("reasoned", text, "",
                                            {"facts": list(t.facts), "thought": t.kind,
                                             "focus": t.priority >= 2.4,
                                             "_thought": t}))
        if not asking and not any(v.slots.get("focus") for v in variants):
            # something about the owner that nothing else answered: said back as kept
            own = [k for k in mind.turn_facts if mind.facts.get(k) is not None
                   and mind.facts[k].subject == "user"]
            for key in own[:1]:
                for frame in KEPT_FRAMES:
                    text = fill(frame, fact=mind.realize(key))
                    if text:
                        variants.append(Variant("reflection", text, "", {"focus": True, "facts": [key]}))
        if not asking and not any(v.slots.get("focus") for v in variants):
            lowered = " ".join(_tokens(user_text))
            for q in mind.promoted_questions():
                if " ".join(_tokens(q)) != lowered:
                    variants.append(Variant("owner_question", q, ""))
        return variants

    def _owner_reaction(self, thought_kind: Optional[str] = None) -> Optional[str]:
        """The owner's own short reaction ("oh nice"), once they've used it twice."""
        mind = self.mind
        if mind is None or not mind.turn_facts:
            return None
        if mind.valence < -0.2:
            sign = -1
        elif mind.valence > 0.2 or thought_kind == "join":
            sign = 1
        else:
            return None              # plain news gets no "oh no" or "that's awesome"
        options = mind.promoted_reactions(sign)
        return self.rng.choice(options) if options else None

    def grounded_percept(self, topic: str) -> Optional[str]:
        if not self.evolution:
            return None
        best, best_conf = None, 0.0
        for concept in getattr(self.evolution, "concepts", {}).values():
            if concept.lexeme == topic and concept.confidence > best_conf:
                best, best_conf = concept.percept, concept.confidence
        if best_conf < 0.2:
            return None
        # A seen thing the owner has named is spoken of by its name.
        namer = getattr(self, "percept_namer", None)
        if namer is not None and best:
            try:
                return namer(best)
            except Exception:
                return best
        return best

    def learned_templates(self, intent: str) -> List[str]:
        if not self.evolution:
            return []
        out = []
        for base in [intent] + _base_intents(intent):
            out.extend(self.evolution.template_learner.get_templates(
                "language", f"{base}_{TEMPLATE_CATEGORY_SUFFIX}"))
        return list(dict.fromkeys(out))

    def user_phrases(self, intent: str) -> List[str]:
        gain = self.profile.gain_vector().get("voice", 1.0)
        phrases = []
        for base in _base_intents(intent):
            phrases.extend(self.memory.promoted_phrases(base, gain))
        # Phonetic lexemes learned from the user's voice carry their text forms.
        # A word's sound shape ("shape:...") holds single words heard in that shape;
        # those are words it knows the sound of, not things to say back (Sir's Dec 16
        # log: "ice", "was", "or" came out as whole replies once enough were heard).
        if self.audio is not None:
            for form, lex in getattr(self.audio, "phonetic_lexemes", {}).items():
                if str(form).startswith("shape:"):
                    continue
                if not lex.associated_text_forms or not lex.intent_histogram:
                    continue
                top_intent = max(lex.intent_histogram, key=lex.intent_histogram.get)
                if top_intent in _base_intents(intent) and lex.intent_histogram[top_intent] >= PHRASE_PROMOTION_COUNT:
                    phrases.extend(t for t in lex.associated_text_forms
                                   if 0 < len(_tokens(t)) <= PHRASE_MAX_WORDS)
        return [p for p in dict.fromkeys(phrases) if usable_phrase(p)]

    # ------------------------------------------------------------------
    # 1. Assembly
    # ------------------------------------------------------------------
    def _noticing(self) -> bool:
        """Something in view or in earshot, or a clash, that the mind wants to raise now."""
        if self.mind is None:
            return False
        try:
            return any(t.kind in ("recognize", "sound", "contradiction")
                       for t in self.mind.think())
        except Exception:
            return False

    def _assemble(self, intent: str, user_text: str, user_name: str) -> List[Variant]:
        said = social_reply(user_text, user_name or "friend", getattr(self, "_social_turn", 0))
        if said and _GREETING.match(user_text or "") and self._noticing():
            said = None                        # 'hey' with Deeni in view: it asks about Deeni
        if said:
            self._social_turn = getattr(self, "_social_turn", 0) + 1
            return [Variant("knowledge_answer", said, "", {"focus": True, "social": "yes"})]
        # a bare "okay" that answers nothing Agora asked is a nod, and gets one back
        last_text = (getattr(self, "_last", None) or {}).get("text", "") or ""
        if _NOD.match(user_text or "") and not getattr(self, "_just_learned", None) \
                and not last_text.rstrip().endswith("?"):
            # a nod back, in its own words (engine/agora_wording.py)
            return [Variant("knowledge_answer", self.wording.nod(), "",
                            {"focus": True, "social": "yes"})]
        # Talk about things (what they are, what they are made of, what they can take,
        # what they are good for) is answered by reasoning on the concept map
        # (engine/agora_map_talk.py). That answer is the reply; nothing else competes.
        # A request about the phone (open an app, search, an alarm, the battery) is done
        # or answered first (engine/agora_phone.py); its reply is the whole answer.
        # The phone's assistant is an add-on (engine/agora_addons.py, Sir, Dec 13): without
        # it, a phone request gets one line saying so, and nothing on the phone is touched.
        phone = getattr(self, "phone", None)
        addons = getattr(self, "addons", None)
        if phone is not None and addons is not None and not addons.has("assistant"):
            from .agora_addons import asks_assistant
            if asks_assistant(user_text):
                return [Variant("knowledge_answer", addons.not_added("assistant"), "",
                                {"focus": True, "from_phone": "no_addon"})]
            phone = None
        if phone is not None:
            try:
                said = phone.answer(user_text)
            except Exception as e:
                logger.error(f"[COMPOSER] phone talk failed: {e}")
                said = None
            if said:
                return [Variant("knowledge_answer", said, "", {"focus": True, "from_phone": "yes"})]
        map_talk = getattr(self, "map_talk", None)
        mind = getattr(self, "mind", None)
        if mind is not None and hasattr(mind, "asks_owner_favorite") \
                and mind.asks_owner_favorite(user_text):
            map_talk = None     # the owner's own favourite comes from what it was told
        if map_talk is not None:
            try:
                said = map_talk.answer(user_text)
            except Exception as e:
                logger.error(f"[COMPOSER] map talk failed: {e}")
                said = None
            if said:
                return [Variant("knowledge_answer", said, "", {"focus": True, "from_map": "yes"})]
        variants: List[Variant] = []
        fams = _families(intent)
        # The intent reader can take a statement for a question ('the dog is sleeping' came
        # back "Good question about Deeni", Dec 19 whole-app drive). The line's own shape is
        # certain where the intent is a guess, so a line that asks nothing is not answered
        # as an inquiry.
        if "inquiry" in fams and not is_question(user_text):
            fams = [("sharing" if f == "inquiry" else f) for f in fams]
            fams = list(dict.fromkeys(fams))
        topics = self.topics_in(user_text)
        # Continuity: fall back to the most recent topic if this turn has none
        # Continuity: a greeting may pick up the last topic; news carries its own.
        social = any(INTENT_FAMILY.get(b) == "social" for b in _base_intents(intent))
        topic = topics[0] if topics else (self.memory.recent_topics[-1]
                                          if (self.memory.recent_topics and social) else "")
        slots = {"name": user_name or "friend"}
        shown = self.memory.display
        assoc = self.memory.strongest_association(topic, exclude=topics + [topic]) if topic else None
        percept = self.grounded_percept(topic) if topic else None

        def fill(frame: str, **extra) -> Optional[str]:
            values = dict(slots)
            for key, val in extra.items():
                values[key] = self._show(val) if key in ("topic", "assoc", "word") else val
            for key in list(values.keys()):
                values[_cap(key)] = _cap(str(values[key]))
            try:
                text = frame.format(**values)
            except (KeyError, IndexError, ValueError):
                return None
            return None if "{" in text else text

        # learned_reply: templates learned from dialogue / successful turns
        learned_slots = {"topic": topic}
        if assoc:
            learned_slots["assoc"] = assoc[0]
        if percept:
            learned_slots["percept"] = percept.replace("_", " ")
        for tmpl in self.learned_templates(intent):
            if "{number}" in tmpl:
                continue
            if re.search(r"\{[Tt]opic\}", tmpl) and not topic:
                continue
            text = fill(tmpl, **learned_slots)
            if text:
                used = {k: v for k, v in learned_slots.items() if re.search(r"\{%s\}" % k, tmpl, re.IGNORECASE)}
                variants.append(Variant("learned_reply", re.sub(r"\s+", " ", text).strip(), topic, used))

        if topic:
            frame_sets = [INTENT_TOPIC_FRAMES[b] for b in _base_intents(intent) if b in INTENT_TOPIC_FRAMES]
            frame_sets = frame_sets or [TOPIC_FRAMES.get(fam, []) for fam in fams]
            for frames in frame_sets:
                for frame in frames:
                    text = fill(frame, topic=topic)
                    if text:
                        variants.append(Variant("topic_reflection", text, topic, {"topic": topic}))

            # Recall moves need this turn to be about the topic, not just the last one
            if assoc and topics:
                frames = ASSOCIATION_FRAMES["inquiry"] if "inquiry" in fams else ASSOCIATION_FRAMES["default"]
                for frame in frames:
                    text = fill(frame, topic=topic, assoc=assoc[0])
                    if text:
                        variants.append(Variant("association_recall", text, topic,
                                                {"topic": topic, "assoc": assoc[0]}))

            if percept and topics:
                for frame in GROUNDED_FRAMES:
                    text = fill(frame, topic=topic, percept=percept.replace("_", " "))
                    if text:
                        variants.append(Variant("grounded_recall", text, topic,
                                                {"topic": topic, "percept": percept.replace("_", " ")}))

        for phrase in self.user_phrases(intent):
            variants.append(Variant("user_phrase", phrase, topic))

        # A thanks or an apology is answered in kind, never with "X? Tell me
        # what that is." Probes stay for every other intent.
        answer_in_kind = all(b in INTENT_TOPIC_FRAMES for b in _base_intents(intent))
        asking = is_question(user_text)
        kind = self_question(user_text, self._last_self_kind)
        if kind == "why" and not self._last:
            kind = None
        self_answers = self._self_answers(kind, topics, fill) if kind else []
        variants.extend(self_answers)
        minded = [] if self_answers else self._mind_variants(user_text, asking, fill)
        variants.extend(minded)
        # what it learned in its classes, when the talk comes near it (Sir, Dec 17: it
        # should speak as one that has learned)
        me = getattr(getattr(self, "map_talk", None), "self_model", None)
        if me is not None and not self_answers and not asking:
            try:
                shared = me.share(user_text)
            except Exception as e:
                logger.error(f"[COMPOSER] self model failed: {e}")
                shared = None
            if shared:
                variants.append(Variant("lesson_recall", shared[0], topic,
                                        {"lesson_fact": shared[1], "focus": True}))
        answered = any(v.move == "memory_answer" for v in minded)
        meanings = [] if (self_answers or answered) else self._meaning_variants(user_text, fill)
        variants.extend(meanings)
        heard = None if (asking or self_answers) else reflect(user_text)
        if heard:
            for frame in REFLECTION_FRAMES:
                text = fill(frame, heard=heard)
                if text:
                    variants.append(Variant("reflection", text, topic, {"heard": heard}))
            self._heard.append(heard)
        names = ((user_name or "").lower(),)
        probing = [] if (answer_in_kind or meanings or self_answers or answered) \
            else self.unknown_words(user_text, names)[:2]
        raw_words = {w.lower(): w for w in re.findall(r"[A-Za-z0-9']+", user_text or "")}
        for word in probing:
            guess = self.knowledge.guess(word) if self.knowledge is not None else None
            if not guess and self.mind is not None:
                found = self.mind.guess_kind(word)
                if found:
                    guess = ("kind", found[0])
            surface = raw_words.get(word, word)
            if not guess and surface[:1].isupper() and surface != (user_text or "").strip()[:len(surface)]:
                # A name said mid-sentence: ask who, not what.
                for frame in NAME_CURIOSITY_FRAMES:
                    text = fill(frame, word=word)
                    if text:
                        variants.append(Variant("curiosity_probe", text, word,
                                                {"word": word, "who": True}))
                continue
            if guess:
                # It can relate the word to one it knows: check that guess.
                relation, other = guess
                for frame in INFERENCE_FRAMES[relation]:
                    text = fill(frame, word=word, other=other)
                    if text:
                        variants.append(Variant("inference_probe", text, word,
                                                {"word": word, "relation": relation, "other": other}))
                continue
            for frame in CURIOSITY_FRAMES:
                text = fill(frame, word=word)
                if text:
                    variants.append(Variant("curiosity_probe", text, word, {"word": word}))

        if self.seed_lines:
            # A question the classifier filed as news still gets question lines.
            seed_intent = _base_intents(intent)[0]
            if asking and seed_intent in ("INFORM", "NARRATE", "REFLECT", "EXPLORE"):
                seed_intent = "QUESTION"
            for line in self.seed_lines(seed_intent, slots["name"]):
                variants.append(Variant("seed_line", line, "", {"_base": line}))
            # lines it has made its own, said its way and carried on from
            for line in self.wording.own_lines(seed_intent):
                variants.append(Variant("seed_line", line, "", {"_base": line, "_own": "yes"}))

        return variants

    # ------------------------------------------------------------------
    # 3. Pressure evaluation (coherence first, spec 8.2)
    # ------------------------------------------------------------------
    def coherence(self, variant: Variant, user_text: str, affect_valence: float) -> float:
        text = variant.text
        words = _tokens(text)
        # lexical continuity: does the reply touch what the user said / the topic
        user_words = {w for w in _tokens(user_text) if w not in FUNCTION_WORDS}
        overlap = len(user_words & set(words))
        continuity = 1.0 if overlap else (0.7 if variant.topic else 0.45)
        # structure validity: basic grammar heuristics
        structure = 1.0
        if not text[:1].isupper():
            structure -= 0.25
        if text[-1:] not in ".!?":
            structure -= 0.25
        if not (2 <= len(words) <= 30):
            structure -= 0.4
        if re.search(r"\b(\w+) \1\b", text.lower()):
            structure -= 0.3
        # affect congruence: no cheerleading when the user is low
        congruence = 1.0
        if affect_valence < -0.2 and text.count("!") >= 1:
            congruence -= 0.4
        return max(0.0, min(1.0, 0.4 * continuity + 0.35 * structure + 0.25 * congruence))

    # ------------------------------------------------------------------
    # 2 + 4. Expression ecology shaped by the variation profile
    # ------------------------------------------------------------------
    def compose(self, intent: str, user_text: str, user_name: str = "friend",
                style: Optional[Dict[str, float]] = None,
                affect_valence: float = 0.0) -> Optional[str]:
        self._valence = affect_valence or 0.0
        variants = self._assemble(intent, user_text, user_name)
        if not variants:
            return None
        # A direct answer to the owner (what a word means, what it just
        # learned) is the reply; the other moves don't compete with it.
        if not any(f == "social" for f in _families(intent)):
            # Stock lines and echoes lose their empty "what's next?" (11).
            kept = []
            for v in variants:
                # A focused line asks its question on purpose ("Why green?"), so it keeps it.
                if v.move in PROMPT_MOVES and not (v.slots or {}).get("focus"):
                    text = _strip_empty_prompts(v.text)
                    if text is None or (v.move == "reflection" and text.endswith("?")):
                        continue
                    if text != v.text:
                        slots_ = dict(v.slots or {})
                        if "_base" in slots_:
                            slots_["_base"] = text
                        v = Variant(v.move, text, v.topic, slots_)
                kept.append(v)
            variants = kept or variants
        focused = [v for v in variants if (v.slots or {}).get("focus")]
        if focused:
            variants = focused
        # No line from the last few replies while another is on hand.
        just_said = set(list(self.memory.recent_outputs)[-NO_REPEAT_WINDOW:]) \
            | set(self.wording.recent[-NO_REPEAT_WINDOW:])
        fresh = [v for v in variants if v.text not in just_said]
        if fresh:
            variants = fresh
        else:
            # Every line was said lately: use the one said longest ago.
            said = list(self.memory.recent_outputs)
            age = {t: i for i, t in enumerate(said)}
            oldest = min(age.get(v.text, -1) for v in variants)
            variants = [v for v in variants if age.get(v.text, -1) == oldest]

        gains = self.profile.gain_vector()
        maturity = self.lexical_maturity()
        # Spec 8.4: coherence weight high until lexical maturity reaches threshold
        if maturity < LEXICAL_MATURITY_THRESHOLD:
            coherence_power = 2.0
        else:
            coherence_power = 2.0 - (maturity - LEXICAL_MATURITY_THRESHOLD) / (1 - LEXICAL_MATURITY_THRESHOLD)
        curiosity = (style or {}).get("curiosity", 0.5)
        recent = set(self.memory.recent_outputs)
        # Once it has something real to say, the stock lines step back.
        # An echo of their words is not something of its own (11).
        has_content = any(v.move in ("reasoned", "memory_answer", "self_answer",
                                     "knowledge_answer") for v in variants)

        for v in variants:
            lineage = f"{_base_intents(intent)[0]}:{v.move}"
            tone = self.wisdom.get_bias(lineage, "tone_bias")
            v.coherence = self.coherence(v, user_text, affect_valence)
            weight = MOVE_BASE_WEIGHT[v.move]
            weight *= gains.get(MOVE_DOMAIN[v.move], 1.0)
            weight *= self._competency_factor(MOVE_DOMAIN[v.move])
            weight *= 0.5 + self.move_fitness.get(v.move, 0.5)
            weight *= v.coherence ** coherence_power
            weight *= 1.0 + 0.3 * tone
            if v.move in ("curiosity_probe", "inference_probe"):
                weight *= 0.5 + curiosity
                if any(f in ("social", "emotional") for f in _families(intent)):
                    weight *= 0.2
            base = (v.slots or {}).get("_base", v.text)
            if v.text in recent or base in self._recent_bases:
                weight *= 0.15          # novelty pressure
            if has_content and v.move == "seed_line":
                weight *= 0.1           # a stock line only when it has nothing of its own
            if v.move == "seed_line":
                # a line said often gives way, across sessions too; its own lines lead
                weight *= self.wording.wear((v.slots or {}).get("_base", v.text))
                if (v.slots or {}).get("_own"):
                    weight *= 1.5
            v.weight = max(1e-6, weight)

        chosen = self.rng.choices(variants, weights=[v.weight for v in variants], k=1)[0]
        if self.mind is not None:
            thought = (chosen.slots or {}).get("_thought")
            self.mind.note_spoken((chosen.slots or {}).get("facts") or [])
            if thought is not None:
                self.mind.mark_asked(thought)
            if chosen.move in ("curiosity_probe", "inference_probe") and chosen.topic:
                self.mind.focus_on(chosen.topic)
            reaction = None
            if chosen.move in ("reasoned", "reflection") \
                    and self.generation - self._reaction_at >= REACTION_GAP:
                reaction = self._owner_reaction((chosen.slots or {}).get("thought"))
            if reaction and not chosen.text.lower().startswith(reaction.lower()):
                chosen = Variant(chosen.move, f"{reaction}! {chosen.text}", chosen.topic, chosen.slots)
                self._reaction_at = self.generation
        if chosen.move == "lesson_recall":
            me = getattr(getattr(self, "map_talk", None), "self_model", None)
            if me is not None:
                me.told((chosen.slots or {}).get("lesson_fact"))
        self._cull(intent, variants, chosen)
        if chosen.move == "seed_line":
            base = (chosen.slots or {}).get("_base", chosen.text)
            text = chosen.text if (chosen.slots or {}).get("_own") \
                else self.wording.say(chosen.text, user_name or "friend")
            self.wording.said(_base_intents(intent)[0], base, text)
            self._recent_bases = (self._recent_bases + [base])[-RECENT_BASES:]
            chosen = Variant(chosen.move, text, chosen.topic, chosen.slots)
        else:
            if chosen.move == "reflection":
                chosen = Variant(chosen.move, self.wording.opener(chosen.text), chosen.topic,
                                 chosen.slots)
            self.wording.tick()
        self.generation += 1
        self.memory.recent_outputs.append(chosen.text)
        slots = {k: v for k, v in (chosen.slots or {}).items() if not k.startswith("_")}
        self._last = {"intent": intent, "move": chosen.move, "text": chosen.text,
                      "topic": chosen.topic, "slots": slots, "user_text": user_text}
        return chosen.text

    def _cull(self, intent: str, variants: List[Variant], chosen: Variant):
        """Distil the strongest losing lineages into wisdom shards (spec section 7)."""
        top = max(v.weight for v in variants)
        losers = {}
        for v in variants:
            if v is chosen:
                continue
            best = losers.get(v.move)
            if best is None or v.weight > best.weight:
                losers[v.move] = v
        for v in losers.values():
            fitness = v.weight / top if top else 0.0
            try:
                self.wisdom.add_shard(WisdomShard(
                    shard_id=f"ws_{self.generation}_{v.move}",
                    domain="lexical",
                    lineage_key=f"{_base_intents(intent)[0]}:{v.move}",
                    tone_bias=(fitness - 0.5) * 0.4,
                    structure_bias=(v.coherence - 0.5),
                    fitness_at_death=fitness,
                    cause_of_death="selection",
                    generation=self.generation,
                ))
            except Exception as e:
                logger.debug(f"[COMPOSER] Wisdom shard skipped: {e}")

    # ------------------------------------------------------------------
    # Learning hooks
    # ------------------------------------------------------------------
    def observe_user_turn(self, intent: str, user_text: str):
        """Learn from the user's turn. Also scores the previous reply implicitly."""
        if self._last is not None:
            self._last["implicit"] = self._implicit_satisfaction(intent, user_text)
            if self._last["implicit"] is not None:
                self.record_feedback(self._last["implicit"], explicit=False)
            self.wording.landed(self._last["implicit"])
        self.wording.heard(user_text)
        self._learn_from_answer(user_text)
        gains = self.profile.gain_vector()
        self.memory.observe_surface(user_text)
        topics = self.topics_in(user_text)
        if asked_meaning_of(user_text, FUNCTION_WORDS):
            topics = [t for t in topics if t not in MEANING_QUESTION_WORDS]
        self.memory.observe_topics(topics, lexical_gain=gains.get("memory", 1.0))
        for base in _base_intents(intent):
            if INTENT_FAMILY.get(base) in ("social", "agreement", "emotional"):
                self.memory.observe_phrase(base, user_text)

    def _learn_from_answer(self, user_text: str):
        """Keep the owner's answer to "what's X?" or "is X like Y?"."""
        last = self._last or {}
        if self.knowledge is None or last.get("move") not in ("curiosity_probe", "inference_probe"):
            return
        slots = last.get("slots") or {}
        word = slots.get("word") or last.get("topic")
        if not word:
            return
        mind = self.mind
        if mind is not None and slots.get("who"):
            kind = mind.answer_who(word, user_text)
            if kind:
                key = word.lower()
                owned = (mind.entities.get(key) or {}).get("owned")
                self._just_learned = {"word": word, "relation": "said",
                                      "other": f"your {kind}" if owned else _a(kind)}
                return
        try:
            named = mind is not None and word.lower() in mind.entities \
                and not mind.entities[word.lower()].get("generic")
            if last["move"] == "inference_probe" and named:
                # Max is someone, not a word: the mind keeps what Max is.
                if answers_yes(user_text):
                    mind.confirm_kind(word, slots.get("other", ""))
                    self._just_learned = {"word": word, "relation": "said",
                                          "other": _a(slots.get("other", ""))}
                    return
                if answers_no(user_text):
                    self._just_learned = None
                    return
            if last["move"] == "inference_probe" and mind is not None \
                    and answers_yes(user_text) and mind.entities.get(word.lower()) is not None:
                mind.confirm_kind(word, slots.get("other", ""))
            if last["move"] == "inference_probe":
                if answers_yes(user_text):
                    self.knowledge.confirm(word, slots.get("relation", "like"), slots.get("other", ""))
                    self._just_learned = {"word": word, "relation": slots.get("relation", "like"),
                                          "other": slots.get("other", "")}
                    return
                if answers_no(user_text) and len(_tokens(user_text)) <= 2:
                    return
            # "Deeni loves the park" after "what's Deeni?" is news about
            # Deeni, not what the word means; the mind keeps it as a fact.
            if not _DEFINITIONAL.search(user_text or ""):
                return
            if self.knowledge.learn_from_explanation(word, user_text):
                record = self.knowledge.learned.get(word, {})
                gloss = record.get("gloss", "")
                if re.match(r"^(?:a|an)\s", gloss) and len(gloss.split()) <= 8:
                    # A short answer is said back as given: "a beagle is a dog breed".
                    self._just_learned = {"word": word, "relation": "said", "other": gloss}
                    return
                for relation in ("like", "kind", "opposite"):
                    if record.get(relation):
                        self._just_learned = {"word": word, "relation": relation,
                                              "other": record[relation][-1]}
                        break
                else:
                    self._just_learned = {"word": word, "relation": "gloss"}
        except Exception as e:
            logger.debug(f"[COMPOSER] Could not keep the answer about {word}: {e}")

    def _implicit_satisfaction(self, intent: str, user_text: str) -> Optional[float]:
        last = self._last or {}
        bases = _base_intents(intent)
        if any(b in ("CHALLENGE", "DENY") for b in bases) or re.search(r"\bwhat\?$|\bhuh\b|doesn't make sense", user_text.lower()):
            return 0.3
        topic = last.get("topic")
        if topic and topic in _tokens(user_text):
            return 0.75
        if len(_tokens(user_text)) >= 4:
            return 0.6
        return None

    def record_feedback(self, satisfaction: float, explicit: bool = True):
        """Score feedback; only explicit endorsement promotes reply templates."""
        if not self._last:
            return
        move = self._last["move"]
        old = self.move_fitness.get(move, 0.5)
        self.move_fitness[move] = round(old + MOVE_FITNESS_LR * (satisfaction - old), 4)
        # The owner carrying the topic on (implicit 0.75) is endorsement too:
        # the app has no thumbs-up, so waiting for one meant never learning.
        endorsed = satisfaction >= (TEMPLATE_SUCCESS_THRESHOLD if explicit else 0.75)
        if (endorsed and self.evolution
                and move not in ("seed_line", "curiosity_probe", "inference_probe",
                                 "knowledge_answer", "self_answer", "reflection",
                                 "memory_answer", "reasoned", "owner_question")):
            slot_values = dict(self._last.get("slots") or {})
            filled = set(slot_values.values())
            others = [w for w in self.topics_in(self._last.get("user_text", "")) if w not in filled]
            template = generalize_reply(self._last["text"], slot_values, others)
            if template and "{" in template:
                base = _base_intents(self._last["intent"])[0]
                self.evolution.template_learner.observe("language", f"{base}_{TEMPLATE_CATEGORY_SUFFIX}", template)
        self._last["feedback"] = satisfaction

    def ingest_dialogue_pair(self, user_intent: str, user_text: str, reply_text: str):
        """Corpus bootstrap: learn a reply template for the user's intent."""
        if not self.evolution or not reply_text:
            return
        words = _tokens(reply_text)
        if not (2 <= len(words) <= 30):
            return
        topics = self.topics_in(user_text)
        template = generalize_reply(reply_text.strip(), {"topic": topics[0]} if topics else {}, topics[1:])
        if not template:
            return
        self.evolution.template_learner.observe("language", f"{user_intent}_{TEMPLATE_CATEGORY_SUFFIX}", template)

    # ------------------------------------------------------------------
    # Persistence + introspection
    # ------------------------------------------------------------------
    def save_state(self):
        state = {
            "memory": self.memory.to_dict(),
            "move_fitness": self.move_fitness,
            "generation": self.generation,
            "wisdom": self.wisdom.to_dict(),
            "wording": self.wording.to_dict(),
            # the lines said lately are not kept: wear is carried by the counts in
            # "wording", so a restart lets go of the working-out (transient reasoning)
        }
        try:
            write_json(self.storage_dir / ConversationalMemory.FILE_NAME, state, indent=2)
        except Exception as e:
            logger.error(f"[COMPOSER] Failed to save state: {e}")

    def _load_state(self):
        path = self.storage_dir / ConversationalMemory.FILE_NAME
        if not path.exists():
            return
        try:
            with open(path, "r") as f:
                state = json.load(f)
            self.memory.load(state.get("memory", {}))
            self.move_fitness.update(state.get("move_fitness", {}))
            self.generation = int(state.get("generation", 0))
            if state.get("wisdom"):
                self.wisdom = ExpressionWisdomStore.from_dict(state["wisdom"])
            self.wording.load(state.get("wording"))
        except Exception as e:
            logger.error(f"[COMPOSER] Failed to load state: {e}")

    def get_stats(self) -> Dict[str, Any]:
        return {
            "specialization": f"{self.profile.primary.value}/{self.profile.secondary.value}",
            "gain_vector": self.profile.gain_vector(),
            "lexical_maturity": round(self.lexical_maturity(), 3),
            "associations": sum(len(v) for v in self.memory.associations.values()),
            "user_phrases": sum(len(v) for v in self.memory.phrasebook.values()),
            "move_fitness": dict(self.move_fitness),
            "wisdom_shards": self.wisdom.size,
            "generation": self.generation,
        }


__all__ = [
    "AIVariationProfile",
    "ConversationalMemory",
    "LearnedResponseComposer",
    "generalize_reply",
]
