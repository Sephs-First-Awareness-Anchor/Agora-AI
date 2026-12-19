#!/usr/bin/env python3
"""
Agora AI - the shared mind: facts, reasoning, word meaning, the owner's way of talking
=======================================================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Dec 11 call: what he says isn't "fed back into what can be said
later", the acknowledgments are empty, and there is no reasoning across
its senses. The mind (engine/agora_mind.py) is one hub every sense writes
facts into and reads from; the composer speaks from it.

One combined test talks to a real companion and checks the hub directly.
Its bug roster names each check, so a failure says exactly which part broke:
  M1  facts       - what it was told comes back when asked, in the owner's words
  M2  naming      - "my sister's name is Kayla" moves what it knew to Kayla
  M3  missing     - someone in the owner's life with no name gets asked for it
  M4  join        - today's news is joined with what it knew before
  M5  contradict  - a fact that changed is noticed and asked about
  M6  recognize   - a dog in view is matched to the owner's dog
  M7  sound       - music it hears is joined to "music helps me relax"
  M8  mood        - a rough day brings back what the owner said helps
  M9  is-a        - "is Deeni an animal" reasons through dog -> animal
  M10 food        - "what do I like to eat" keeps only foods, and checks a new word
  M11 who         - a new name gets "Who's X?" and the answer is kept
  M12 guess       - "Max barked" after Deeni barked is checked as a dog
  M13 phrasing    - the owner's own questions and reactions become its own
  M14 opinion     - "what do you think about that" answers from the last news
  M15 no gloss    - news after "what's Deeni?" is not taken as a word meaning
  M16 restart     - everything above survives a restart
"""

import logging
import tempfile
import unittest

from engine.agora_dialogue import is_question
from engine.agora_knowledge import WordKnowledge
from engine.agora_mind import Mind

# (line, roster check, words the reply must hold) on one companion, in order.
TALK = [
    ("my sister called me today", "M3", ("name",)),
    ("my sister lives across town", None, ()),
    ("I walked my dog Deeni to the park", None, ("Deeni",)),
    ("Deeni loves the park", None, ()),
    ("my sister has two kids", None, ()),
    ("I love spaghetti", None, ()),
    ("I took Deeni to the park again", "M4", ("loves the park",)),
    ("my sister's name is Kayla", "M2", ("Kayla",)),
    ("what do you remember about my sister", "M1", ("Kayla", "across town", "two kids")),
    ("is Deeni an animal", "M9", ("Yes", "animal")),
    ("what do I like to eat", "M10", ("spaghetti", "?")),
    ("yes", "M10", ("spaghetti", "food")),
    ("what do I like to eat", "M10", ("You love spaghetti",)),
    ("my sister lives in Dayton", "M5", ("across town", "?")),
    ("I saw Bruno at the store", "M11", ("Bruno", "?")),
    ("she's my cousin", "M11", ("Bruno", "cousin")),
    ("Deeni barked at the mailman", None, ()),
    ("Max barked at the cat", "M12", ("Max", "dog", "?")),
    ("yes", "M12", ("Max", "dog")),
    ("I had a rough day at work", None, ()),
    ("what do you think about that", "M14", ("rough day",)),
    ("music helps me relax", None, ()),
    ("I'm so tired and stressed", "M8", ("music",)),
]


def _say(ai, line):
    analysis = ai.process_input(line)
    intent = analysis.get("language", {}).get("intent", "INFORM")
    return ai._get_contextual_response(intent, line) or ""


class TestAgoraMind(unittest.TestCase):
    def test_mind_bug_roster(self):
        from tests.test_senses import _real_companion
        logging.disable(logging.CRITICAL)
        failures = []
        try:
            with tempfile.TemporaryDirectory() as root:
                ai = _real_companion(root)
                ai.set_mode(extrovert=True)
                mind = ai.mind
                for line, check, must in TALK:
                    reply = _say(ai, line)
                    if check and not all(w.lower() in reply.lower() for w in must):
                        failures.append(f"{check}: {line!r} -> {reply!r} (needs {must})")
                    if check == "M10" and "park" in reply.lower():
                        failures.append(f"M10 food: the park came back as food: {reply!r}")

                # M2 naming: "my sister" now points at Kayla, with her facts.
                if mind.resolve("my sister") != "kayla":
                    failures.append(f"M2 naming: 'my sister' resolves to {mind.resolve('my sister')!r}")

                # M6 recognize: a dog in view is asked about as Deeni.
                mind.observe_senses(seen=["dog"])
                reply = _say(ai, "hey")
                if "Deeni" not in reply:
                    failures.append(f"M6 recognize: a dog in view -> {reply!r}")

                # M13 phrasing: two uses make the owner's question and reaction its own.
                for line in ("what are you up to", "what are you up to", "oh no", "oh no"):
                    mind.observe_utterance(line, is_question=is_question(line))
                if "What are you up to?" not in mind.promoted_questions():
                    failures.append(f"M13 phrasing: questions {mind.promoted_questions()}")
                if "Oh no" not in mind.promoted_reactions(-1):
                    failures.append(f"M13 phrasing: reactions {mind.promoted_reactions(-1)}")

                # M15 no gloss: news after "what's Deeni" is a fact, not a meaning.
                composer = ai.response_composer
                composer._last = {"move": "curiosity_probe", "slots": {"word": "zorp"},
                                  "topic": "zorp"}
                _say(ai, "zorp loves the beach")
                if "zorp" in (getattr(composer.knowledge, "learned", {}) or {}):
                    failures.append("M15 no gloss: 'zorp loves the beach' was kept as what zorp means")

                ai.shutdown()

                # M16 restart: a new companion on the same storage still knows.
                ai2 = _real_companion(root)
                ai2.set_mode(extrovert=True)
                reply = _say(ai2, "who is Kayla")
                if "sister" not in reply or "Dayton" not in reply:
                    failures.append(f"M16 restart: 'who is Kayla' -> {reply!r}")
                reply = _say(ai2, "is Max an animal")
                if "Yes" not in reply:
                    failures.append(f"M16 restart: 'is Max an animal' -> {reply!r}")
                ai2.shutdown()

            # At the hub alone, with the word list it is born with.
            with tempfile.TemporaryDirectory() as d:
                hub = Mind(d, knowledge=WordKnowledge())
                # M12 guess: a verb the owner said of a dog points a new name at dog.
                for line in ("I walked my dog Deeni", "Deeni barked at the mailman", "Rex barked"):
                    hub.observe_utterance(line)
                guess = hub.guess_kind("rex")
                if not guess or guess[0] != "dog":
                    failures.append(f"M12 guess: 'Rex barked' guessed {guess}")
                # M7 sound: music in the room meets what the owner said about it.
                hub.observe_utterance("music helps me relax")
                hub.observe_senses(heard=["music"])
                sound = [t for t in hub.think() if t.kind == "sound"]
                if not sound or "relax" not in sound[0].slots.get("fact", ""):
                    failures.append(f"M7 sound: hearing music gave {[t.kind for t in hub.think()]}")
                # M6 recognize at the hub too: a dog in view is Deeni, asked once.
                hub.observe_senses(seen=["dog"])
                seen = [t for t in hub.think() if t.kind == "recognize"]
                if not seen or seen[0].slots.get("who") != "Deeni":
                    failures.append(f"M6 recognize: a dog in view gave {[t.kind for t in hub.think()]}")
                else:
                    hub.mark_asked(seen[0])
                    if any(t.kind == "recognize" for t in hub.think()):
                        failures.append("M6 recognize: asked 'Is that Deeni?' twice for one sighting")
        finally:
            logging.disable(logging.NOTSET)
        self.assertEqual(failures, [], "\n" + "\n".join(failures))


if __name__ == "__main__":
    unittest.main()
