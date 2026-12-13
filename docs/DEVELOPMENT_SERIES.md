# Development series: how Agora grows across sessions

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked on Dec 12: "Can't you now run multiple series of interactive and conversational
scenarios and see the development on a scratch copy?" This is that run.

## How it was run

`tools/run_development.py` gives four series. Each one is a single Agora, born once, and
talked with over three or four sessions. Every session ends with a real shutdown. The next
session starts from what was saved, the way the phone app reopens. Each series runs in a
temporary folder that is deleted at the end, and no phone data is touched.

| Series | What it covers |
| --- | --- |
| everyday | greetings and goodbyes, plain statements, a pet, a job, a sister's taste, its own favourites, a job that changes |
| teaching | new words taught by telling (a zibber, a plonk, a crindle), what they are made of, whether they break |
| senses | a table and a mug seen, music and slow music heard, slow music named "jazz", then talking heard |
| thinking | scenes to imagine, what happens next, what if it were glass or red, what fire does, what rain does |

After every session, a fixed set of probe questions is asked on a copy of what was saved, so
the probing never teaches anything.

## How it was measured

The measures are borrowed from how others judge an agent that keeps learning:

- **Accuracy matrix and forgetting.** The score on each probe after each session, and
  whether a probe it once got right later goes wrong. From Lopez-Paz and Ranzato 2017 (GEM),
  and Chaudhry et al. 2018.
- **Knowledge updates and abstention.** A fact that changes must be answered the new way,
  and something it was never told must not be answered as if known. From LongMemEval
  (Wu et al. 2024).
- **Memory size and speed.** Concepts, links, words, facts, bytes on disk and reply time,
  after each session. From Díaz-Rodríguez et al. 2018.
- **Talk quality.** Lines said twice, and empty "what's next?" prompts.

## Development curve (share of probes right after each session)

| Series | First run | After fixes |
| --- | --- | --- |
| everyday | 0.4, 0.4, 0.5, 0.5 | 1.0, 1.0, 1.0, 1.0 |
| teaching | 0.5, 0.67, 0.67, 0.67 | 1.0, 1.0, 1.0, 1.0 |
| senses | 1.0, 0.83, 0.83 | 1.0, 1.0, 1.0 |
| thinking | 1.0, 1.0, 1.0 | 1.0, 1.0, 1.0 |

There was no forgetting in either run. Its own favourites held steady across sessions.
Replies average 10 to 100 ms.

The full rows are in `docs/development_results_first_run.json` and
`docs/development_results.json`.

## What the first run found, and what changed

1. "What is a zibber?" was not answered for a word it had been taught. It now says
   "A zibber is a kind of tool." (`agora_map_talk.wants`)
2. "A plonk is a soft kind of toy" lost "soft". A quality it is told is now kept with the
   thing. (`agora_language._place`)
3. "My sister likes purple and I like orange" kept only one fact. The two clauses are now
   split. (`agora_mind`)
4. "What does my sister like?" and "Where do I work?" were not answered. They are now
   answered from what it was told. (`agora_mind.answer`)
5. "I don't work at the bakery anymore, I work at a library now" was treated as a clash.
   It now lets the old fact go and keeps the new one: "Got it: you work at a library now,
   not at a bakery on weekends anymore." (`agora_mind._unsay`)
6. After "Bakery? Tell me what that is.", the unrelated "It's raining outside." was taken
   as the answer. "It's" followed by weather or an -ing word no longer counts as a
   definition. (`offline_ai_response_composer._DEFINITIONAL`)
7. "See you", "Bye for now" and "Morning!" got stock lines. Hellos and goodbyes are now
   answered in kind, a bare "okay" gets a nod, and a hello still makes way for "Is that
   Deeni?" when something is in view. (`offline_ai_response_composer.social_reply`)
8. "That's jazz." said while music was playing was not taken as a name, because it only
   counted right after a question about what it hears. A sight or sound taken in within
   the last two minutes can now be named. Naming jazz also stopped slow music from being
   blended into "music" after a restart. (`agora_sense_map`)
9. Every session kept a full copy of the saved state and never let one go. Only the last
   three session copies are now kept. (`offline_ai_core._prune_base_snapshots`)

## Stock lines in its own way (Sir, Dec 12)

Sir: "I don't mind stock lines so long as the system doesn't default to the use of those
stock lines repetitively and it learns to adjust those stock replies into its own voice."

`engine/agora_wording.py` now rewords each stock line as it goes out. A fifth series,
small talk, gives Agora little to answer from, so it is where stock lines come up most.

- **Set at birth.** Each Agora gets its own ranking of acknowledgements, how often it
  uses the owner's name, how often it exclaims, and how much it trims, all from its
  variation profile. This follows PERSONAGE (Mairesse and Walker 2007, 2011).
- **The owner's words.** The owner's own "gotcha" and "cool" become words Agora uses
  too. This is lexical entrainment (Brennan and Clark 1996).
- **What lands.** A wording the owner carried the talk on from is kept as one of its own
  lines. A wording that drew "huh?" loses ground.
- **Not said again soon.** How often each stock line has been said is remembered across
  sessions, and a worn line gives way to the others. The lines that hand the owner's
  words back ("Got it, you fixed the sink") open in its own way too.

| Small-talk series | Before | After |
| --- | --- | --- |
| Stock lines | 12 of 25 replies | 10 of 25 replies |
| Stock lines said word for word again | 9 | 0 |
| Stock lines said in its own way | 0 | 10 |
| Any line said twice | 11 of 25 | 4 of 25 |

Before, the most common line was "I see! Thanks for telling me, Tester.", said 5 times.
After, the same stock line comes out as, for example, "Oh, okay. Thanks for telling me.",
"Noted. Thanks for telling me." or "Gotcha, Tester!".

## Keeping the transient reasoning rule (Dec 13)

Sir asked that everything added here keep his rule from Dec 11: let go of the working-out,
keep the reasoning pattern and the conclusion. Each series now also looks at what a
restart keeps on disk. Three things broke the rule, and all three are fixed:

- **The owner's last ten sentences**, saved word for word by the language bootstrap (old
  code, and never read back). No longer saved.
- **The lines said lately**, saved by the reply composer (added on Dec 12 for stock
  lines). No longer saved. What is kept is a fact about each line in its repertoire: how
  often it was used and on which turn. That is enough to keep a line it just used from
  coming straight back after a reopen.
- **Every scene seen or heard**, logged in the map journal. Only the latest scene per sense
  is kept, which is all a restart reads. The earlier scenes have already left their
  conclusions on the map as links.

The one place a short line is kept as heard is its phrasebook: short questions the owner
asks it and short reactions like "cool", kept with a count so it can take them up as its
own talk (Sir, Dec 10). These are phrasings, not working-out.

The transient reasoning check (`tools/run_transient.py`) gives the same results as before:
it reasons as well as keeping everything, with 63% fewer bytes kept.

First run after the change: every series still answers every probe after each reopen. No
owner sentence, steps or lately-said lines are on disk, and no old scenes. In small talk,
two short acknowledgements came back a day apart ("Ah.", "Oh, okay. Thanks for telling
me."), since what it said the day before is no longer kept. Within a session nothing is
said twice.

## Still open

- Short nods ("Right.", "Ah.") still come up a few times in a long run of small talk.
- "Jo brought cookies." can draw a question about "cookies" as an unknown word.
- "My zibber cracked when I bent it" is kept as news, but it is not weighed against "made
  of rubber, sturdy".

## The check

`tests/test_development_series.py` runs all five series in about 11 seconds and keeps a bug
roster. It checks:

- every probe right after the last session
- nothing forgotten
- its own views steady across sessions
- no empty prompts
- at most a quarter of lines repeated
- replies under 500 ms on average
- storage growth under 120 KB a session
- the map never shrinking
- at most a third of stock lines said word for word again
- at least half of stock lines said its own way
- the owner's own acknowledgements taken up as its words
- after a restart, no owner sentence saved word for word, no reasoning steps or
  lately-said lines on disk, and only the latest scene per sense
