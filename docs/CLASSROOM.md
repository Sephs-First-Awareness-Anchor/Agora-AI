# The Classroom: datasets Agora learns from

Authored by Sunni (Sir) Morningstar and Cael Devo.

## What Sir asked (Dec 13)

> I want to connect data set input paths in the classroom tab of the app that allows the
> user to feed specific data sets into the Ai to process and learn from. The quality of
> those learned lessons will depend in the ais special competency designations that they
> differ across as well as the data variables themselves. The gained knowledge should feed
> the development of new reasoning and map growth and navigation. Whilst maintaining the
> transient rules.

The Agora app had no classroom tab yet ("classroom" was an Aurora idea), so this adds one:
a **Classroom** button on the companion screen opens it.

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

- Type a path and **Add**, or **Pick a file**: the phone's document picker (read access is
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

`tests/test_classroom.py` is the combined check, with a bug roster for reading, abilities,
quality, growth, evidence, patterns, transient and the screen.
