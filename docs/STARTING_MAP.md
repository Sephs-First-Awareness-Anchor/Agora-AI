# Agora's starting map: stage 3 of the Foundational Intelligence Architecture

Authored by Sunni (Sir) Morningstar and Cael Devo.

## Result

First runs of the five stage 3 exams, frozen in `docs/stage3_results.json` by
`tools/run_stage3.py`.

| Exam | What it asks | Right | Wrong | No answer |
|---|---|---|---|---|
| A convergence | 8 sentences read onto the map | 7 | 1 | 0 |
| B fragility carried across | 30 things never in the map, physical and abstract | 30 | 0 | 0 |
| C new combinations, before teaching | 26 material + made-thing pairs | 12 | 14 | 0 |
| C held-out half, before / after being told the other half | 13 | 6 / 12 | 7 / 1 | 0 |
| D generalizing | 14 new members of kinds, causes several steps away | 13 | 0 | 1 |
| E hearsay (each fact heard 3 times, wrong 1 time in 5) | B to D on 6 unseen copies, 420 questions | see below | | |

- **"The glass might break if I drop it"** is read with the glass as a drinking glass
  (not the material), the drop as the act, and the breaking after it. It reaches all nine
  families the directive names (Existence, Properties, Agency, Space, Time, Interaction,
  Change, Causality, Possibility) plus ten more, and two routes agree that the glass gives
  way: force dynamics (stress against resistance) and the material ladder (it is glass).
- **Fragility carries across.** A goblet, an ornament, a snow globe, a thermos, an anvil,
  a ceasefire, a coalition, a "fragile agreement" and a "sturdy friendship" were never in
  the map. Given only a kind or a material, Agora works out which give way under what,
  with no wrong answers. It keeps differences: a ceasefire breaks but is not transparent.
- **Combinations need teaching.** For "can a paper umbrella keep you dry?" the applicator
  brought from stage 2 trusts the kind ladder (an umbrella keeps you dry), which ignores
  the material. Told half the answers, it learns to trust constraint propagation (the
  material has to meet what the purpose needs) for this kind of question, 0.93 against
  0.47, and gets 12 of the other 13 right. The one left is a paper boot for walking in:
  the map has no tearing or wear dimension yet.
- **Hearsay (exam E):**

| How Agora thinks | Right | Wrong | No answer |
|---|---|---|---|
| First answer, applicator as brought | 334 | 74 | 12 |
| First answer, applicator told the answers on the 6 earlier copies | 376 | 32 | 12 |
| Transient reasoning, no shapes | 376 | 32 | 12 |
| Transient reasoning with the shapes of earlier misses | 372 | 27 | 21 |

  Shapes held back 9 times; 5 of those would have been wrong. 15 shapes take 2,132 bytes.

These exams were written by the same authors as the map, so they show the map works as
designed, not that it understands what nobody planned for. A blind set written by
someone else (Sir, his sister, or Ephi) is the honest next exam.

## What was built

- `engine/data/starting_map.txt`: the map, written by hand in a plain format Agora
  reads at start. 452 concepts, 578 links, 1,845 words and phrases, every one of the 34
  families reached, 38 KB. Everything in it is our own: the frameworks gave the methods,
  not the data (Sir, Dec 11: "we don't need their data so much as the underlying method").
  It holds things, materials (glass, clay, steel, paper, oilcloth...), qualities as
  positions on dimensions (hard, brittle, transparent, waterproof...), acts and the
  stresses they bring (drop, hit, tap, betrayal, slight, provocation), outcomes, and
  social and abstract kinds (agreement, truce, friendship, trust) on the same footing.
- `engine/starting_map.py`: reads the file into a fresh graph and reports on it (links to
  nothing, families reached, size).
- `engine/convergence.py`: the sentence reader. It looks words up in the map's own
  lexicon, picks senses by spreading activation (an article before "glass" prefers the
  thing over the material; after "won't", "might" or "to" a verb sense wins), merges
  "steel bowl" into one composed thing, fills the scene's roles (agent, act, thing,
  outcome, modality, condition, order) and asks the map what follows: does the thing give
  way under the act, is it fragile, what does the act set off. Every route that answers
  is listed.
- Two new methods, so 16 run now: the **material ladder** (DOLCE constitution: a vase is
  constituted by its clay, so it takes its clay's qualities ahead of its kind's usual
  ones) and **constraint propagation** (a purpose's needs have to be met by the thing's
  qualities). Both are in the stage 1 inventory in `engine/foundations.py`.
- `engine/map_exams.py`: the five exams and a word count against everyday English.

## Words: why the WordNet pack stays until stage 4

The map's own words against the commonness order of the WordNet pack Agora carries now
(function words left out):

| Most common English content words | Map knows |
|---|---|
| 500 | 55% |
| 1,000 | 43% |
| 2,000 | 32% |
| 4,000 | 22% |
| 8,000 | 14% |

Agora's conversation today uses about 8,000 words from the WordNet pack. Dropping the
pack now would cut what it can follow to about one word in seven. So the pack stays, as
words to talk with, until stage 4 grows the map's own lexicon; the map is what Agora
reasons with. This is the case Sir asked to hear about.

## Decisions and limits

- **"Might" is Possibility, not Knowledge.** The reader maps "might", "could" and "may"
  to the possible; how sure Agora is stays a separate number on each answer.
- **The vase sentence fails.** "The cat knocks it off the shelf" is read as a bump, not a
  fall, so no route answers. The reader has no phrase for "knock off" yet.
- **"A storm causes slippery ground" is unanswered.** The wet-to-slippery link is weak.
- **Paper boot** (above): no tearing or wear dimension yet.
- Abstract kinds work through the same moves as physical ones, which is the point, but
  the stresses on them (a slight against a friendship) are set by hand in the map.
