# Agora concept graph: stage 2 of the Foundational Intelligence Architecture

Authored by Sunni (Sir) Morningstar and Cael Devo.

## Result

First runs, on 8 test worlds Agora never trained on (1,749 questions across 10 kinds of
situation). Frozen in `docs/stage2_results.json` by `tools/run_stage2.py`.

| What was told to Agora | Right | Wrong | No answer |
|---|---|---|---|
| Clean facts | 99.5% | 0.5% (8) | 0 |
| Each fact seen 3 times, 10% of looks wrong | 95.5% | 1.8% (32) | 2.7% |
| Each fact seen 3 times, 20% of looks wrong | 84.8% | 7.8% (136) | 7.4% |

- **No single way of moving is enough.** The best one alone (the kind ladder) answers
  49%. Matched to the situation by the applicator, the methods answer 83% with no help
  from each other, and 99.5% when they cooperate.
- **The applicator learns.** Untrained it made 47 wrong answers on clean worlds; after
  training on other worlds it made 8. Nearly all of that gain is in analogy, where it
  learned to stop trusting the old analogy.
- **Analogy is fixed.** The old shared-links analogy got 44% of analogy questions right
  and 56% wrong. Structure mapping gets 89% right and 6% wrong, and it no longer carries
  looks from a vase to a promise. (Round 15 had measured analogy trust at 0.18.)
- **Cooperation works.** Things whose kind was never stated cannot be answered by any
  single method (0 of 288). Guessing the kind, then climbing the kind ladder, answers all
  288. That pairing recurs, so Agora promotes it to a named move of its own
  (`hypothesize+kind_ladder`), the first entry in its library.
- **Combining answers did not help yet.** Letting every trusted method vote ("reasons on
  reasons") changed little: 129 wrong against 136 at 20% hearsay, but 14 more silences. In
  these worlds most situations have only one method that fits, so there is little to
  combine. The stage 3 map has to give several routes to the same answer for combining
  to earn its keep. This is the open question carried forward.

**Re-run in stage 3** with the two methods the map needed (material ladder and
constraint propagation, 16 in all): clean worlds unchanged at 8 wrong; 34 wrong at 10%
hearsay; at 20%, 141 wrong first-answer and 135 combined. The frozen file holds the
re-run. Stage 3's transient reasoning, with the shapes of past misses, brings the 20%
case to 25 wrong (see `docs/TRANSIENT_REASONING.md`).

These worlds are synthetic test benches made of invented words, not Agora's knowledge.
They test the ways of moving, not what Agora knows. The real exam, glass and fragile
agreements on the starting map, is stage 3.

## What was built

- `engine/concept_graph.py`: one graph that every method moves through. Concepts carry
  families, a sort (thing, event, act, agent, abstract, quality) and quality dimensions
  between 0 and 1. Links use the 95 kinds from the stage 1 inventory and carry evidence
  (NARS frequency and confidence). The 19 shared operations from the inventory are each
  written once on the graph: activate, spread, ascend, descend, cross, bind, compose,
  decompose, compare, map, chain, generalize, hypothesize, intervene, imagine, constrain,
  weigh, record_pathway, inhibit.
- `engine/concept_methods.py`: 14 methods, each a short path through those operations,
  and the applicator. 12 of the 21 inventory methods run now; the rest (paraphrase in
  primes, scene filling, situation frames, image schemas, constraint propagation, goal
  planning, discourse tracking, impasse and library learning in full) need the language
  and scenes of stages 3 and 4.
- `engine/concept_sim.py`: the worlds and the experiments.

### The applicator

For each kind of situation it keeps a running record of how often each method was right.
It tries methods in order of that record (sampling while it trains, so an untried method
still gets a turn), and every method that spoke is credited on its own answer. This is
the table it learned on clean worlds:

| Situation | Methods it trusts, best first |
|---|---|
| Does this one have what its kind has? | kind ladder |
| A thing of unstated kind | guess its kind, then kind ladder |
| Does the whole kind do what its members do? | shared links, generalize (tied) |
| Which came first? | interval logic, rule chaining |
| Does this lead to that? | causal model, rule chaining |
| Without this cause, would that still follow? | causal model, counterfactual, evidence weight |
| Which is bigger on a quality? | quality spaces |
| Does this give way under that force? | force dynamics |
| Does what holds for one case hold for another? | force dynamics, structure mapping |
| May this doer do this act? | deontic logic |

When no method answers, methods cooperate on a shared board: one posts a tentative fact
(a guessed kind, or a rule induced from members), the others try again, and the tentative
fact is removed afterwards. A pathway that recurs three times becomes a named move.

## What the hearsay runs show

- Chains break quietly rather than wrongly. At 20% hearsay, cause questions drop to 27 of
  48 and order questions to 50 of 72, almost all as silences: one muddied link breaks the
  chain, and Agora says nothing rather than guess.
- Inheritance is where hearsay hurts most (100 wrong of 864 at 20%), because one wrong
  fact about a kind spreads to every member. Corroboration from other routes is the fix,
  which is again the stage 3 question.
- The category guard never fired: these worlds hold no impossible pairings. Stage 3 adds
  them.

## Decisions

- Order composes exactly (Allen's interval algebra): a chain of "before" links is as
  sure as its weakest step. General rule chains still lose confidence with each step
  (NARS deduction).
- A distrusted method gets no vote rather than a vote against its own answer. The first
  version let distrust flip answers and made 45 wrong guesses about unstated kinds.

## Provenance

Methods follow published work, used as method only, with no outside data: NARS (Pei
Wang) for evidence, Thompson sampling for the applicator, Gentner's structure-mapping for
analogy, Talmy's force dynamics, Allen's interval algebra, Gardenfors' conceptual spaces,
Pearl's interventions and counterfactuals, standard deontic logic, and blackboard systems
(Hearsay-II) for cooperation.
