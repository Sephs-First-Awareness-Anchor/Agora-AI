# Agora stage 4: language without a language model

Authored by Sunni (Sir) Morningstar and Cael Devo.

Section 8 of Sir's Dec 11 directive: Agora learns words, grounds them on its map, works
out what a sentence means in context, keeps track of what "it" is, and says what it
understood in its own words. No language model and no reply list: every answer is built
from what the map establishes, and every reason it gives is a fact on the map.

## First test-run results

Each exam was run once as written before anything was fixed. These first numbers are
kept in `docs/stage4_results.json` under `first_runs`.

| Exam | First run | Now |
|---|---|---|
| Template conversations, seed 1 (211 turns) | 202 right, 208 understood, 192 replies all in its own words | 211 right |
| Template conversations, seeds 1 to 5 (1,045 turns) | not run until after the seed 1 fixes | 1,045 right, 0 silent |
| Reasons given, seeds 1 to 5 | 272 of 272 on the map (seed 1) | 1,408 of 1,408 on the map |
| Replies all in its own words, seeds 1 to 5 | 192 of 211 (seed 1) | 1,045 of 1,045 |
| Off-template probe 1 (20 turns) | 11 right | 18 right |
| Off-template probe 2 (15 turns) | 2 right | 11 right |

Read the "Now" column with care. Probe 1 and probe 2 were each written without being
run, scored once, and then used to find what to fix, so their "Now" numbers are no longer
a blind test. Probe 2 was written after probe 1's fixes, and its first run (2 of 15)
shows how much the probe 1 fixes did not carry: most of probe 2's misses were new kinds
of phrasing. A fair score now needs conversations written by someone who has not seen
the code (Sir, his sister, Ephi).

### What it still misses (probe 1 and 2, now)

- "Should I worry if the cat knocks it over?" about a porcelain vase: Agora reads
  "knocks" as a bump, and a bump against porcelain is within its margin of doubt, so it
  says it's a close call. A person hears "knocks it over" as a fall. The map has no
  "knock over".
- "Could a morrow survive a betrayal?": "survive" is not on the map, so Agora asks what
  it means. Honest, but a person would expect it to know.
- "Could it carry water?", "if it fell off a shelf", "keep my head safe", "can light pass
  through": the words carry, fell, safe and pass are missing or not tied to the right
  idea. Each is a vocabulary gap, not a reasoning gap.

## The four kinds of template talk

Made-up words are coined fresh for every run, so nothing can be remembered.

- **Told**: "A blicket is a glass cup." then: would it break if dropped, is it
  waterproof, what is it made of, could it hold water. 115 of 115 right on seed 1.
- **Lived**: "I dropped my zorp and it shattered." and nothing else: is it fragile,
  would a tap break it. 36 of 36.
- **Asked back**: a question with a word it has never met: it says it doesn't know the
  word and asks, then is taught and answers. 40 of 40.
- **Abstract**: "A zubb is a kind of agreement. Could it fall apart after a betrayal?"
  20 of 20.

Sample, seed 1 (from the results file):

- "A pelet is a kind of boot made of stone." → "Got it: a pelet is a stone boot."
- "Would it shatter if I dropped it?" → "No, a pelet wouldn't shatter if you dropped it,
  because it is made of stone, stone is sturdy and a drop is not enough to break it."
- "Could I walk in a pelet?" → "No, a pelet is no good for walking in, because walking
  in needs something flexible, it is made of stone and stone is not flexible."

From probe 1:

- "I knocked my glimmet off the table and it broke into pieces." → "Oh no. So the
  glimmet breaks under a bump. I'll remember that." Then "What if I gave it a light
  tap?" → "No, a glimmet might not break under a light tap, because it broke under a
  bump and a light tap is not enough to break it."

## What was built

- `engine/agora_language.py`: the `Language` class. It hears each sentence, places it on
  the map, answers, and keeps the talk's thread.
  - **Word acquisition**: an unknown word in a statement is coined as a new concept and
    placed by what the sentence says ("is a glass cup" links it to cup and glass). A word
    brought in with "a" and nothing else ("my aunt gave me a bonnick") is kept and asked
    about. "Let's call it a morrow" names the thing just talked about.
  - **Grounding and sense choice**: the stage 3 reader (`engine/convergence.py`) picks
    each word's sense by what the rest of the sentence supports. Stage 4 added phrases
    up to four words ("keep the rain off") and stopped "a glass helmet" losing its glass.
  - **Reference**: "it" is the thing last talked about, unless the sentence names
    something else; a tool ("with a hammer") and whoever does the act ("the cat knocks
    it") are not "it".
  - **Context and pragmatics**: "what if" and "and if" carry on the last question;
    "should I worry if" asks whether it will be harmed; "how come?" asks why; "a light
    tap" is a smaller force than a tap; places ("on the sink") are scenery and an unknown
    word there does not stop the answer.
  - **Expression**: the reply is built from the answer: its strength picks "would",
    "would probably" or "might"; its reasons become the "because" clause; the person's
    own words for the act and outcome are kept ("fall apart after a betrayal").
  - **Checks**: `own_words` lists any content word in a reply that is not on the map or
    learned in the talk; `grounded` checks each reason against the map.
- `engine/language_exam.py`: the conversation exam (expected answers written by us
  before the first run, kept apart from what Agora reads) and both probes.
- `tools/run_stage4.py`: writes `docs/stage4_results.json`.
- `tests/test_agora_language.py`: one combined test, bug roster L1 to L7.

## Limits, said plainly

- **We wrote the exams.** The templates, both probes and their expected answers are
  ours. The probes are no longer blind. The next fair test is a set written by Sir, his
  sister or Ephi.
- **The grammar is rule-based.** Which words are grammar, how a question opens, how a
  reply is put together: those are written rules. What the reply says comes from the
  map. Sir allowed scripted structure for Agora ("purposely scripted and directed").
- **Narrow ground.** The talk Agora can hold is about things, what they are made of,
  what they can take and what they are good for, plus abstract things that can break.
  Most everyday talk is outside that yet.
- **The map's own words did not grow this stage.** It still knows 1,845 words: 55% of
  the 500 most common content words, 14% of the top 8,000. Words learned in talk live
  for that talk; keeping them across restarts is not built yet.
- **Not yet in the app.** `Language` is not hooked into the app's conversation screen.
- **WordNet stays** as a lookup until the map's own lexicon covers more.
