# Agora foundations: stage 1 of the Foundational Intelligence Architecture

Authored by Sunni (Sir) Morningstar and Cael Devo.

## Result

Sir's 27 families, measured against two large outside inventories of everyday meaning,
reach **94.3% of FrameNet's word senses** and **84.8% of WordNet's everyday usage**.
Research turned up seven more. With them the inventory reaches **99.4%** and **95.4%**.

| Measured on | Your 27 alone | 27 plus research (34) |
|---|---|---|
| FrameNet frames (1,221) | 89.2% | 96.2% |
| FrameNet word senses, by frame | 94.3% | 99.4% |
| WordNet nouns and verbs (95,882) | 74.2% | 95.7% |
| WordNet, weighted by everyday use | 84.8% | 95.4% |
| WordNet verbs, everyday use | 85.4% | 90.4% |

The seven research families: **Possession, Life, Body, Matter, Norms** became roots.
**Motion** is derivable from Change (90% inside it) and is kept as a named shortcut.
**Nature** is 77% inside Life and is kept as an area of the map, not a root.

Nothing from those inventories ships. They were yardsticks and sources of method.

## What was built

- `engine/foundations.py`: the inventory, in our own words.
  - 34 families, each with its gist, where it came from, whether it is a root,
    derived or an area, whether it has its own ground (domain) or is a lens on shared
    ground (aspect), the NSM primes it rests on, its place among the upper categories,
    the link kinds it adds, and the ways of moving we expect to suit it.
  - 95 link kinds with inverses, transitivity and symmetry.
  - 19 shared operations (activate, spread, ascend, descend, cross, bind, compose,
    decompose, compare, map, chain, generalize, hypothesize, intervene, imagine,
    constrain, weigh, record_pathway, inhibit). Stage 2 implements each once.
  - 21 ways of moving through the map, each learned from someone's method (below).
  - `add_family()`: a new family joins after install with no rebuild; a family that
    does not hang together is refused and the inventory is left as it was.
- `tools/foundation_yardsticks.py` and `tools/measure_foundations.py`: dev-time only.
  They say where each family touches FrameNet and WordNet, follow those inventories'
  own links downward, and measure reach, overlap and what is left over.
- `docs/foundations_measure.json`: the frozen measurement.
- `tests/test_agora_foundations.py`: one combined test, bug roster F1 to F7.

## How the frameworks are used

Following Sir's call on Dec 11: the frameworks are not data to copy. Each one is a way
of moving through our map, from primitives up to complex understanding. Stage 2 tests
which way suits which situation; what works ships as the "applicator", and Agora still
works out its own steps for anything not given to it.

| Way of moving | Learned from | How it moves | What it misses alone |
|---|---|---|---|
| reductive_paraphrase | Natural Semantic Metalanguage | break a meaning into primes, rebuild it | inference, amounts |
| kind_ladder | WordNet | up and down kinds and parts | causes, scenes |
| scene_filling | FrameNet | a word calls up a scene; fill its roles | physics; scenes sit apart |
| association_hops | ConceptNet | hop along everyday links | calibrated confidence |
| category_guard | BFO, DOLCE | check a combination against what kind of thing each part is | likelihood, vocabulary |
| rule_chaining | SUMO, first-order logic | apply sure rules step by step | exceptions, uncertainty |
| constraint_propagation | constraint satisfaction | narrow unknowns until all agree | likelihoods |
| situation_frames | GFO | keep facts inside their situation | (heavy apparatus) |
| interval_logic | Allen's interval algebra | place events relative to each other | causes |
| deontic_logic | deontic logic | may, must, must not | what actually happens |
| evidence_weight | NARS | every conclusion carries frequency and evidence | proposing conclusions |
| quality_spaces | Gardenfors' conceptual spaces | properties on dimensions; likeness is closeness | choosing dimensions |
| structure_mapping | Gentner, Copycat | carry a pattern of relations to a new case | a good known case |
| force_dynamics | Talmy | a force against a resistance; the stronger wins | exact amounts |
| image_schemas | Johnson, Lakoff, Mandler | container, path, support, contact | anything beyond basics |
| causal_model | Pearl | follow causes; set one cause and see | unknown causal links |
| counterfactual | Pearl | change what happened and work out the difference | a causal model under it |
| goal_planning | Soar, means-ends | work back from a goal | search blow-up |
| impasse_learning | Soar chunking | when stuck, solve a subgoal and keep it as a rule | pruning |
| library_learning | DreamCoder | name derivations that keep recurring as new operations | many solved cases |
| discourse_tracking | discourse representation theory | track who and what across sentences | the world itself |

The reasoning map grown in round 15 showed analogy as the weakest track (trust 0.18).
The research points at why: it compared shared links only. quality_spaces,
structure_mapping and force_dynamics are the stage 2 fix: "fragile glass" and "fragile
agreement" share low resistance to stress (force dynamics) on different materials
(quality spaces), and the pattern of relations carries over while the differences stay
(structure mapping).

## Families, own ground and overlap

"Own ground" is the share of a family's measured reach that no other family reaches.
A low share does not make a family redundant: it can be a lens on shared ground.

| Family | From | Kind | Own ground | Shares most with |
|---|---|---|---|---|
| Existence | directive | aspect | 29% | State 26%, Space 22% |
| Identity | directive | aspect | 8% | Composition 24%, Distinction 22% |
| Distinction | directive | aspect | 7% | Logic 49%, Evaluation 43% |
| Composition | directive | domain | 9% | Matter 52%, Body 26% |
| Quantity | directive | domain | 59% | Time 27%, Properties 8% |
| Space | directive | domain | 78% | Motion 8%, Composition 7% |
| Time | directive | aspect | 14% | Quantity 75%, Properties 9% |
| Change | directive | aspect | 26% | Motion 37%, Agency 20% |
| Causality | directive | aspect | 40% | Change 19%, Agency 13% |
| Interaction | directive | domain | 32% | Agency 28%, Possession 26% |
| Possibility | directive | aspect | 3% | Knowledge 75%, Evaluation 13% |
| Agency | directive | domain | 57% | Change 17%, Interaction 10% |
| Evaluation | directive | aspect | 1% | Properties 75%, Knowledge 23% |
| Properties | directive | domain | 30% | Evaluation 42%, Quantity 8% |
| State | directive | aspect | 28% | Body 46%, Life 20% |
| Function | directive | domain | 78% | Organization 15%, Information 3% |
| Information | directive | aspect | 1% | Communication 61%, Knowledge 35% |
| Perception | directive | domain | 20% | Change 23%, Properties 23% |
| Knowledge | directive | domain | 16% | Information 56%, Possibility 11% |
| Logic | directive | aspect | 10% | Knowledge 36%, Communication 25% |
| Emotion | directive | domain | 30% | State 48%, Properties 11% |
| Motivation | directive | aspect | 16% | Communication 32%, Norms 28% |
| Sociality | directive | domain | 9% | Life 79%, Organization 10% |
| Communication | directive | domain | 9% | Information 81%, Agency 11% |
| Organization | directive | aspect | 7% | Function 45%, Sociality 35% |
| Context | directive | aspect | 5% | State 44%, Space 25% |
| Adaptation | directive | domain | 51% | Change 18%, Knowledge 14% |
| Possession | research | domain | 58% | Interaction 36%, Change 2% |
| Life | research | domain | 25% | Sociality 36%, Nature 30% |
| Body | research | domain | 3% | Composition 41%, State 39% |
| Matter | research | domain | 7% | Composition 57%, Life 24% |
| Norms | research | aspect | 4% | Agency 37%, Information 34% |
| Motion | research | derived | 4% | Change 90%, Agency 17% |
| Nature | research | area | 16% | Life 77%, Matter 7% |

### Decisions and the conflicts kept open

- **Motion and Change**: derivable (change of place). Kept as a named shortcut because
  NSM treats "move" as a prime and it is one of the commonest things said.
- **Nature and Life**: Nature is Life, Matter and Change with no doer. An area, not a root.
- **Information and Communication**: content versus the act of passing it on. Both kept.
- **Evaluation and Properties**: judging a quality versus having one. Both kept; Evaluation
  is an aspect.
- **Possibility and Knowledge** (unresolved): 75% shared. What can happen in the world
  and what a mind expects are different, but everyday language mixes them ("it might
  rain"). Both kept; stage 3 has to decide when a "might" is about the world and when it
  is about belief.
- **Time and Quantity** (unresolved): durations and units are measures; order is not.
  Both kept; the split shows in which link kinds each uses (before/after versus lasts).
- **Sociality and Life**: the overlap is people being living things. Not a real overlap.
- **Body, Matter, Norms**: little ground of their own, adopted anyway. Body because
  perception and the self rest on it (NSM prime), Matter because fragility needs
  materials that resist stress, Norms because may and must need their own reasoning.

### A finding about the broadest words

The commonest verbs (be, have, make, do, change, get) sit at the very top of the verb
hierarchy. Anchoring a family there would make every verb belong to it, so they are
counted as reached by the family whose prime they are (be to Existence and State, have
to Possession, do and make to Agency, change to Change) without passing that down. That
is the NSM picture: the most used words are the primes, and they are grounded, not
derived.

## What is left over

- FrameNet: 47 frames (0.6% of word senses), mostly bare scenario roots (Entity,
  Attributes, the broadest event scenario) plus performing arts and a few one-offs.
- WordNet, by everyday weight: about 19% of change verbs (reshaping, surface changes),
  27% of possession verbs, 11% of social and contact verbs. These are reach gaps in the
  yardsticks, not missing families: each lands in an existing family when traced.
- Adjectives and adverbs were not measured: WordNet hangs them on similarity, not kinds.

## Limits of this measure

- The seeds and anchors are hand-chosen. Coverage shows reach, not understanding: a
  family can reach a word without Agora knowing what to do with it. Stages 3 and 6 test
  understanding on unfamiliar cases.
- Overlap is measured on outside inventories, so it partly reflects how they are built.

## Provenance and licences

Nothing below ships in the app.

- WordNet 3.0: permissive licence (notice in `engine/data/WORDNET_NOTICE.md`).
- FrameNet 1.7: licence not confirmed from its own pages; treated as a guide only.
- SUMO: core ontology free and owned by the IEEE; its extensions are GPL. Guide only.
- ConceptNet: share-alike licence, which would bind Agora. Guide only.
- NSM primes: a published research result, used as a list of plain words.

The 16.5k-word general knowledge pack Agora already ships
(`engine/data/general_knowledge.json`) was built from WordNet in an earlier round. Under
Sir's Dec 11 rule it should give way to knowledge Agora builds from its own map. That
is planned for stage 3; removing it before then would bring back the "asks about every
word" problem.
