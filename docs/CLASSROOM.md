# The Classroom: classes and datasets Agora learns from

Authored by Sunni (Sir) Morningstar and Cael Devo.

## What Sir asked (Dec 13)

> I want to connect data set input paths in the classroom tab of the app that allows the
> user to feed specific data sets into the Ai to process and learn from. The quality of
> those learned lessons will depend in the ais special competency designations that they
> differ across as well as the data variables themselves. The gained knowledge should feed
> the development of new reasoning and map growth and navigation. Whilst maintaining the
> transient rules.

Sir, the same day:

> No in the agora AI platform there was a tab for classrooms where users would buy little
> training packs then connect ur Ai to the classroom to learn.

The platform design already had it: Platform Home's **Classes / Training** card (AGORA_README
"F. Classes", PLATFORM_BACKEND_SPEC "Class Service", the Offline Engine Spec section 11).
The card only printed until now. It now opens the Classes tab, where the owner unlocks
class packs with credits and connects the companion to learn them, and below them feeds it
datasets of their own. Both go through the same learning engine.

## Classes (engine/agora_classes.py)

- **The packs.** Five bundled class packs (`engine/data/classes/*.json`, the spec's option A,
  "bundled accelerators gated by entitlement", until the platform service runs):

  | Class | Domain | Credits | Opens |
  |---|---|---|---|
  | Language Nuance Drills | words | 50 | now |
  | Conversational Flow | everyday knowledge | 60 | now |
  | Phonetic Sharpening | sound and music | 75 | now |
  | Visual Competency Practice | colours and looks | 80 | now |
  | Social Balance Training | everyday knowledge | 100 | after the first meet |

  Each pack is a list of plain statements, a hash over its content and the platform's
  signature, with policy origin CLASS and transferable false. A pack whose content doesn't
  match its hash, that isn't of CLASS origin, or that would be shareable is refused.
- **Credits.** Unlocking spends credits from the companion's Agora ledger, once; a class
  costs nothing to learn again. A class with a requirement (Social Balance needs the first
  meet) stays locked until the achievement exists. How owners get credits, Sir's pick
  (Dec 13): "Credits, with starter credits". A new owner starts with 150, enough for a
  pack or two, and achievements earn more: finishing a class checks the class achievements
  and pays each new one's reward into the ledger (the first class, "Student", pays 15;
  ten classes, "Class Collector", pays 50). Meets between companions will earn credits and
  open Social Balance Training once companion-to-companion meets run in the app; that
  part of the platform isn't live yet.
- **Connecting.** If the companion isn't awake when the tab opens, **Connect your
  companion** wakes it. **Learn** reads the pack in the background on a still copy of the
  map, weighed by the companion's own abilities exactly as a dataset is, and writes it on
  the live map with source `class`.
- **Class knowledge stays put.** A class's facts count as kept knowledge: a later dataset
  can't override them, however often it says otherwise. Meets don't carry the map at all
  (a meet's capability pack holds lexicon and sense parameters), and the pack itself is
  never transferable.
- **Finishing.** Reading the whole pack finishes the class and files it in the ledger's
  Self Growth library. A companion that took in little the first time can learn it again;
  the facts it was waiting on carry over.
- **Transient.** The pack's text is never copied into the companion's folders. `classes.json`
  holds only which classes are unlocked and finished, and whether starter credits were given.

## How others do it

| Source | What it does | What the classroom takes from it |
|---|---|---|
| NELL, the Never-Ending Language Learner (Carlson et al. 2010; Mitchell et al. 2015) | What it reads becomes candidate beliefs, promoted only on enough evidence | A statement is a candidate. It is taken in only when ability, data quality and how often the data says it are enough together. A candidate not yet sure enough waits, as a concept triple and a count, and a later reading can carry it over |
| Knowledge-Based Trust (Dong et al. 2015) | A source is judged by how its checkable claims agree with what is known | A dataset's trust is how often its statements agree with the map, with the benefit of the doubt for data that only teaches new things |
| Curriculum learning (Bengio et al. 2009) | Easy lessons first | Statements whose words it knows are read first; the rest are read again at the end, after the first ones taught new words |

## What decides how well a lesson takes

**Its own abilities.** Each statement belongs to a domain: words (lexical gain, literacy
competency), sounds and music (audio), colours and looks (visual), everything else (memory
gain, grounding competency). Ability = specialization gain × (0.75 + 0.5 × competency
level), sharpened by 1.25 on its specialization's focus (a musician and kinds of music).
Two Agoras born differently take in different amounts of the same file.

**The data.** Trust (agreement with what it knows), consistency (no statement against
another), clarity (how much it could read), and how often each fact is stated. Quality =
trust × consistency × (0.6 + 0.4 × clarity).

A fact is taken in when ability × quality × (1 − 0.5^times-stated) ≥ 0.30. Held back:
- **said both ways** in the same data,
- **against what it already knew** from the owner or its birth map (never written over),
- **not sure enough yet**, which waits for more evidence.

## What a lesson grows

- **The map:** facts become links (source `classroom`, weighted under the owner's word);
  new words become concepts, read the same way talk teaches them.
- **Reasoning and navigation:** it practises on what it learned. Each new fact is hidden on
  a scratch copy and worked out from the rest of the map; the methods that got it right
  are credited. That record (which method suits which kind of question) is how it chooses
  its route across the map, and it is kept in `map/reasoning.json` and loaded on reopen.
- **Rules it draws itself:** when members of a kind now share something, it concludes it of
  the kind. A logician, analyst or philosopher draws a rule from two members; others need
  three. Broad kinds (thing, tool, object...) are never generalized over.

## The transient rule

The dataset is read, never kept. Reading and practice run on a scratch copy of the map,
let go when the lesson ends. What stays: conclusions (links), the reasoning pattern (the
methods' record), facts waiting on evidence (concepts and a count) and per-lesson figures.
`classroom.json` holds only dataset paths and names, lesson figures, how far each dataset
has been read, and the waiting counts.

## The tab

- At the top: the credits balance, then a card per class with **Unlock** (its price),
  **Learn** once unlocked, **Learn again** once finished, or **Locked** with what it needs.
- Under the classes, your own datasets. Type a path and **Add**, or **Pick a file**: the phone's document picker (read access is
  kept across restarts), or a file chooser on a computer. Text, CSV/TSV and JSON.
- **Learn** reads the next lesson (400 statements) of that dataset in the background and
  shows what it came to in plain words. **Remove** forgets the path; what was learned stays.

## First test run (Dec 13)

The same three files, two companions:

| Dataset | Broad companion (every gain 1.0) | Musician + logician (lexical .7, memory .6, audio 1.6) |
|---|---|---|
| instruments.csv (21 statements) | took in 18, 4 new words, quality 75% | took in 8 (the sound facts), 10 waiting |
| kitchen.txt (14) | took in 14, quality 90% | first reading 1, second reading 14 |
| bad.txt (6, wrong or contradictory) | took in 0, held back 4 | took in 0, held back 4 |

After the lessons the broad companion answers "Yes, a trumpet is loud, because it is made
of metal", "A violin is made of wood" and "No, a tuba wouldn't break...". A logician fed
"a cat is warm, a dog is warm" concludes mammals are warm; a plain companion needs a third.

### Classes, first run (Dec 13)

All five classes, two companions (facts taken in, statements read; one statement can give
two facts):

| Class | Broad companion | Musician + logician, first reading | Second reading |
|---|---|---|---|
| Language Nuance Drills | 27 of 24 | 1 | 27 |
| Conversational Flow | 24 of 24 | 1 | 24 |
| Phonetic Sharpening | 25 of 24 | 11 | 25 |
| Visual Competency Practice | 24 of 24 | 23, and drew a rule | 24 |
| Social Balance Training | 24 of 23 | 5 | 21 |

The musician took in sound and looks first and needed a second reading for words, as its
abilities say it should. After the classes both answer "A puppy is a kind of dog", "A
candle is made of wax", "A harp is made of wood", "Yes, a frog is green" and "Yes, a
boulder is heavy, because it is made of stone and stone is heavy."

`tests/test_classroom.py` is the combined check, with a bug roster for reading, abilities,
quality, growth, evidence, patterns, transient, classes and the screen.
