# Transient reasoning and persistent understanding in Agora

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's spec (Dec 11): "Retain the ability to reason. Retain what reasoning produces.
Release the individual process of reasoning once it has served its purpose." On the call:
keep "the pattern it took to get there", not the details, and make sure it "can still
reason off of that conclusion". The spec asks that equivalence is shown first, and
savings measured only after.

## Result

Eight training worlds, then eight unseen test worlds (1,749 questions), frozen in
`docs/transient_results.json` by `tools/run_stage3.py`. Each agent reasons, is told
whether it was right, is asked everything again, builds on what it concluded (new
members of kinds it generalized about), meets changes to its world (exceptions, facts
taken back, gaps filled), and restarts from what it saved.

**Clean facts**

| What is kept | Reason | Recall | Build on | After changes | Restart same | Bytes kept | Method calls |
|---|---|---|---|---|---|---|---|
| Everything, steps included | 1741/1749 | 1749 | 144/144 | 155/155 | yes | 1,779,608 | 3,239 |
| Routes and conclusions only (transient) | 1741/1749 | 1749 | 144/144 | 155/155 | yes | 660,598 | 2,476 |
| Transient, no routes | same | same | same | same | yes | 659,914 | 7,564 |
| Conclusions without what they rest on | same | same | same | 43/155 | yes | 512,158 | 1,896 |
| Nothing | 1741/1749 | 1741 | 96/144 | 155/155 | n/a | 6 | 21,015 |

- **Equivalent first.** Transient reasoning answers exactly as keeping everything does in
  every phase, and after a restart. It keeps no steps (9,197 released).
- **Then the saving:** 63% fewer bytes and 24% fewer method calls, because a clashing fact
  sends it back over the saved route instead of through every transcript.
- **The route is what saves the work.** Without kept routes the answers are the same but
  cost three times the calls.
- **Evidence is what makes correction possible.** A conclusion kept without what it rests
  on cannot tell when the world has changed under it: 43 of 155 changed answers right.
- **Keeping nothing is not the same.** It can't build on what it concluded (96 of 144)
  and costs 8 times the calls.

**Each fact heard 3 times, wrong 1 time in 5**

| What is kept | Right | Wrong | No answer | Repeat misses | Changed answers | Bytes kept | Calls |
|---|---|---|---|---|---|---|---|
| Everything | 1435 | 25 | 289 | 22 | 142/156 | 1,931,754 | 5,682 |
| Transient with shapes | 1435 | 25 | 289 | 22 | 133/156 | 646,221 | 4,940 |
| Transient, no shapes | 1485 | 142 | 122 | 139 | 133/156 | 639,402 | 4,845 |
| Nothing | 1484 | 141 | 124 | 138 | 147/156 | 6 | 23,443 |

- **Shapes cut wrong answers from 142 to 25** and repeat misses from 139 to 22, for 50
  fewer right answers. They held back 167 times; 117 of those (70%) would have been wrong.
- **Where transient trails keeping everything:** 9 changed answers. These are conclusions
  Agora was corrected on by being told, which keep no evidence of their own, so a later
  change does not reach them. That is the next thing to fix.

## How it works

`engine/transient.py` is portable: it imports nothing from Agora.

- **Workspace**: the steps of one thought and its picture. Released when the thought ends.
- **Pattern book**: for each kind of question, which routes were used, held and failed.
  The best route is tried first next time.
- **Understanding**: the conclusion (yes, no, contradiction, or a gap), the route, what it
  rests on and what it touches, and a confidence.
- **Shapes**: when Agora misses, it keeps only the shape of the miss: the kind of
  question, the route, a few detail-free cues (how sure it was, how many facts it stood
  on, whether it guessed a kind), how surprised it was and what the miss cost. No names,
  no facts. When a new question has the same shape, Agora feels it. It asks a second
  trusted route; if there is none and the shape keeps missing, it holds back and says
  what it leans toward. Caution, not prohibition (Sir: "the shape of the incident rather
  than the incident itself").
- **Imagery and voice**: the concept map is the internal imagery; for each thought Agora
  lights up the part of the map around the question. The methods are the voice moving
  across it. Both are released with the workspace.
- **Stale conclusions**: a new fact lowers the confidence of each conclusion it bears on
  (by 0.6 if the conclusion rested on that very fact, 0.3 if it is about the same things).
  Below 0.5 Agora reruns the saved route on what it knows now, to confirm or revise, and
  releases the scratch work again.

`engine/agora_thought.py` puts this on Agora's map and methods. Conclusions about kinds
are written back as links so members inherit them; conclusions about single things stay
in the Mind, because writing those in broke what-ifs and analogies.

Only Agora uses this for now (Sir: "I don't want to... muddy it through different
applications"). Aurora and Dilegit's learner come later.
