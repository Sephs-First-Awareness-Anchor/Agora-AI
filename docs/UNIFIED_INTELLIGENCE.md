# Agora: the Unified Intelligence Directive, audit and decisions

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir sent the "AGORA — Unified Intelligence Development Directive" on Dec 12 with the
instruction: "implement what is not already a working operation." This page records the
audit, what was already working and kept, what was missing and why, what was built, and
how it was checked. The audit can be rerun at any time:

    python tools/audit_foundations.py --before OLD_starting_map.txt

## 1. The audit (directive sections 4 and 15)

Every concept on the starting map is put on the directive's ladder: named, categorized,
descriptively defined, relationally grounded, sensory-grounded, computationally
reconstructable, reliably inferable. The directive's own foundation lists (section 5) are
checked word by word. Results are in `docs/unified_intelligence_audit.json`.

| | before | after |
|---|---|---|
| concepts | 475 | 540 |
| sensory-grounded or reconstructable | 3 | 78 |
| visual foundation words grounded | 1 of 26 | 20 of 26 |
| auditory foundation words grounded | 5 of 15 | 14 of 15 |
| physical foundation words grounded | 3 of 13 | 9 of 13 |

### Root causes found

1. **Colours had names and no properties.** `red`, `green` and the rest sat on the map
   with empty dimensions, while the camera code already measured RGB. The map and the
   senses described the same thing in two unconnected ways.
2. **No shapes, no spatial relations, no motion needs.** Nothing on the map could say a
   cube has corners, that rolling needs something round and a surface, or that above is
   up.
3. **Knowing what something looks or sounds like required having seen or heard it.**
   With no experience, the answer was always "I haven't seen it yet", even though the map
   could have rebuilt it.
4. **Questions about Agora itself had nowhere to go.** "What's your favourite colour?"
   reached the sense reader ("I haven't seen anything stand out yet") or the owner's
   facts. Agora had no way to form a preference of its own.
5. **Compound sentences were misread.** "I love blue and my sister likes green" was
   filed as one fact about the owner.
6. **Talk filled turns.** Directed stock lines and echoes ended in questions with no
   target ("What's next?", "How's that going?", "Tell me more!"), and an echo of the
   owner's own words was counted as having something to say, which let it win.
7. **No forward reasoning from an event.** The map held "rain causes wet", but "What
   happens if it rains?" was answered "I don't know that one yet."

## 2. What was already working, and kept (section 15)

The concept graph, the Language and its Applicator, the reasoning methods, the senses
(camera, microphone) and their gists, the mind's facts about the owner, the phone help,
the birth record and every earlier exam. Nothing was replaced; each change is an addition
the existing pieces call into. All earlier exams still score full marks.

## 3. What was built

| Directive section | What now does it | Where |
|---|---|---|
| 2, 4, 5 | Colours are places in hue, saturation and value; shapes have corners, roundness, dimension and elongation; sounds have loudness, pitch, pace and tone; spatial relations have direction. Scales themselves (hue, saturation, brightness, contrast, roundness, pitch, loudness, tempo, size) are concepts that can be explained from their members. | `engine/data/starting_map.txt` |
| 3 | One set of operations for every sense: where something sits, distance between two things, recognising the nearest concept, neighbours, rebuilding, refining. Nothing is written per competency. | `engine/agora_grounding.py` |
| 6 | Rebuilding from a concept with nothing seen: a colour's RGB, a shape's outline and measurements, a sound's frequency, note and beat. Waveforms are made on demand and never kept. | `rebuild`, `outline`, `frequency`, `waveform` |
| 7 | Imagined scenes are composed from concepts and run forward with the map's own links (needs, consequences, breaking). They are marked as imagined, carry how sure they are, and nothing imagined is written to the map. "What if" changes one condition and reruns; a change nothing depends on is said to change nothing, and why. | `engine/agora_imagine.py` |
| 3, 13 | The same cause and consequence links, read forward with no scene in mind: "What happens if it snows?" | `Imagination.follow` |
| 8 | Perception refines the born point without erasing it (born weight 4 looks, then each look counts). Concepts invoke rebuilding when there is no experience, and say so. | `refine`, `SenseMap._to_map`, `SenseMap._rebuilt` |
| 9 | The map grows only when it adds value: a formed preference is one link. Imagining, explaining and rebuilding add nothing. | measured in the test |
| 10 | Each scene, consequence and explanation keeps only its route as a pathway; the details are released. | `record_pathway` |
| 11 | Content-free closing prompts are taken off stock lines and echoes; a line left with nothing of its own drops out. An echo no longer counts as having something to say. No new scripted lines were added. | `offline_ai_response_composer.py` |
| 12 | Agora's own preferences, formed from its map (what a thing goes with and how pleasant that is, how its qualities feel, how well they suit its birth temperament, and what it has lived with). A preference is formed, leaning, or still developing, and it says which. It tells its own reasons apart from the owner's and from other people's. | `engine/agora_self.py` |
| 5 | "I love blue and my sister likes green" is two facts about two people. | `agora_mind.observe_utterance` |

### Decisions

* **Dimensions, not lists.** A colour is three numbers, not a list of facts about it.
  Warmth, neighbours, how a colour feels and what it is like are worked out when needed
  (Gärdenfors's conceptual spaces; Smith's HSV; Valdez and Mehrabian's colour-emotion
  measures). This is section 9's "don't store what can be reconstructed".
* **Preferences come from the map, not a table.** Agora's favourite colour comes from
  what that colour goes with on its map and how pleasant those things are (Palmer and
  Schloss's ecological valence theory), how it feels (Valdez and Mehrabian; Bar and Neta
  on curves), how well that suits its own birth temperament, and exposure (Zajonc). With
  too little to go on it says it is still developing.
* **Imagined stays imagined.** A scene is never stored as fact or as something seen. It
  says "I'm picturing it, not remembering it" and hedges when it is unsure.
* **No new scripted replies for section 11.** The fix removes empty prompts by what they
  are (questions made only of words that carry nothing of what was said), not by listing
  lines, and the stock lines step back whenever Agora has something of its own.

## 4. How it was checked (section 16)

`tests/test_unified_intelligence.py` is one combined test with a bug roster, using
scenarios worded fresh for it: colours Agora has never seen, a shape that can't roll, a
sound it has never heard, imagined scenes with changes, events with consequences, scales,
its own taste set against its owner's and a cousin's, and everyday statements. First run:

* 5 bugs found, all fixed: a scene in mind blocked questions about scales and
  consequences; "desk" is not on the map at birth, so a scene on a desk had no edge.
* After fixing: all roster checks pass.
* Storage: 540 concepts at the start and at the end of the session; links grew by 1 (its
  own formed preference). Imagining added nothing.
* Latency on the test machine: 18 replies, average 2 ms, slowest 12 ms.

Still to do, honestly:

* **Independent scenarios.** These were written by us. Scenarios written by someone who
  has not seen the code (Sir, or his sister testing the APK) are the real check.
* **Physical device.** Latency and battery on the phone have not been measured yet.
* **Texture, duration, distance and movement** stay thin: the phone has no sense for
  texture, the ear measures pace rather than length, and distance and movement are worked
  out between things rather than stored.
* **Everyday statements** ("It's raining outside") now get a plain acknowledgment
  instead of an empty prompt, but Agora still can't remark on them with understanding
  unless the map holds the event. That grows as the map does.
* **An unknown ground** in a scene (a word the map doesn't know yet) runs without an edge
  instead of asking about the word.
