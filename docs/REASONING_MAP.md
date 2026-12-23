# Agora reasoning map

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's direction (Dec 11 call): instead of filling Agora with data and letting it
predict, give it many ways to reason across every input, let it choose which
track to follow and stack them ("reasons on reasons on reasons"), grow that
ahead of time in scored simulated conversations ("working from reasoning
rather than response"), and ship the grown map as every Agora's base.

## What it is

- `engine/agora_reasoning.py`: one board every sense writes to (talk, sight,
  hearing, the owner's states) and nine reasoning tracks that read it:
  deduction, induction, abduction, analogy, together, before-after, conflict,
  needs, gaps. Evidence and confidence follow NARS (Pei Wang's NAL truth
  functions). Tracks are chosen per moment by Thompson sampling over their
  record in that situation (rational strategy selection, Lieder & Griffiths
  2017), the way a blackboard system (Hearsay-II) or Copycat's codelets pick
  what runs. Each pass posts its conclusions back on the board, so the next
  pass reasons on them, up to three deep.
- The **map** (`engine/data/reasoning_map.json`) holds reasoning settings only,
  never facts: trust per track and situation, trust per track and relation,
  which track pairs stack well, and the lines for claiming, asking and keeping
  quiet. A birth's traits tilt it a little (`ReasoningMap.tilted`).
- `engine/agora_sim.py`: simulated owners in hidden worlds (pets with kind
  habits and exceptions, family who live somewhere and sometimes move, hobbies,
  what calms or stresses them). The owner talks and the room is seen and heard;
  Agora claims, asks or stays quiet; the owner answers only from the world.
  Every conclusion is scored, credit flows back to every track on its path, and
  the claim and ask lines are calibrated from how often each level of
  sureness proved right.
- `tools/grow_reasoning_map.py`: runs training until the scores settle, freezes
  the map, prints the table below. The run is repeatable (same seed, same map).

## How the scores moved (seed 7, 12 owners x 3 sessions x 50 turns per round)

```
round  score  claims right  questions landed  quiet  claim line  ask line
    1   35.6     156  98.1%        411  75.4%    506        0.56      0.23
    2   37.8     240  97.9%        306  65.4%    540        0.50      0.24
    3   40.6     311  95.5%        213  65.7%    475        0.49      0.22
    4   42.8     323  96.9%        197  65.5%    571        0.47      0.21
    5   41.5     307  96.7%        212  66.5%    446        0.45      0.18
    6   44.3     338  98.2%        206  54.9%    428        0.38      0.19
    7   35.3     386  88.9%        144  50.7%    444        0.45      0.20
    8   43.2     320  97.5%        202  65.3%    494        0.37      0.20  settled

On owners it never trained on (map frozen):
  blank map  score  27.1  claims right 100.0%  questions landed  66.9%  stacked conclusions right 24
  grown map  score  41.9  claims right  94.9%  questions landed  48.2%  stacked conclusions right 76

A new Agora with one owner, sessions 1 to 6 (per owner, added up from day one):
  grown map  worked out rightly: [19.0, 32.4, 37.1, 40.4, 42.0, 43.2]
             claimed wrongly:     [0.4, 0.6, 1.4, 1.9, 1.9, 1.9]
             questions put to owner: [3.0, 8.6, 12.1, 15.1, 16.9, 19.9]
  blank map  worked out rightly: [19.2, 36.2, 42.0, 43.4, 45.2, 46.8]
             claimed wrongly:     [0.0, 0.1, 0.1, 0.1, 0.1, 0.1]
             questions put to owner: [23.2, 44.6, 56.1, 60.4, 63.2, 66.6]

Track trust the map settled on:
  deduction     0.81
  induction     0.63
  abduction     0.54
  analogy       0.18
  together      0.45
  before_after  0.89
  conflict      0.98
  needs         0.99
  gaps          1.00

Frozen to engine/data/reasoning_map.json
```

Read it this way: the grown map works out about as much of an owner's world as
a blank one, but asks the owner about a third as often, because it has learned
which kinds of hunch hold up enough to say. The cost is about two wrong claims
per owner over 300 turns. Stacked conclusions that hold up roughly triple.

## Later stages (Sir's order)

1. Ripple the reasoning into what Agora says (not in this build: speech output
   is unchanged).
2. Work out the minimal knowledge base it needs from the in-app introduction on.
