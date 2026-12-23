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
| Template conversations, seed 1 | 202 of 211 right, 208 understood, 192 replies all in its own words | 210 of 210 right |
| Template conversations, seeds 1 to 5 (1,044 turns) | not run until after the seed 1 fixes | 1,044 right, 0 silent |
| Reasons given, seeds 1 to 5 | 272 of 272 on the map (seed 1) | 1,379 of 1,379 on the map |
| Replies all in its own words, seeds 1 to 5 | 192 of 211 (seed 1) | 1,044 of 1,044 |
| Off-template probe 1 (20 turns) | 11 right | 20 right |
| Off-template probe 2 (15 turns) | 2 right | 15 right |
| Off-template probe 3 (9 turns, words the map lacks) | 4 right | 9 right |
| Off-template probe 4 (12 turns, meaning through use) | 12 right (2 slips the scorer passed) | 12 right |
| Pattern probe (14 turns, sentence shapes) | 10 right (1 slip the scorer passed) | 14 right |
| Sense probe (23 questions, what Agora sees and hears) | 19 right, 20 answered | 23 right |
| Gist probe (17 questions, bringing sights and sounds to mind) | 17 right (4 slips the scorer passed) | 17 right |
| Map probe (18 questions, sight and sound from general to fine on one map) | 18 right (4 slips the scorer passed) | 18 right |

Probe 3 was written after Sir's Dec 11 note ("that is where the base level of knowledge
is suppose to help... it should be able to infer about a words meaning hence the map")
and after the general knowledge pack and map inference were built in, then run once as
written. Most of its words are real English the map does not hold: tumbler, stoneware,
shove, flimsy, bucket, tin, rainwater, endure, kick, bond, weather. Its first run, 4 of
9, missed: "shoved it off the table" (read as a quality, not a fall), "can I drink from
it" (one word, too little for the meaning match), "is it flimsy" (flimsy is the map's
"weak", which had no definition of its own), "hold rainwater" (a joined word), and
"endure a kick" (a noun that is really a doing).

Read the "Now" column with care. Each probe was written without being run, scored once,
and then used to find what to fix, so its "Now" number is no longer a blind test. One
answer key was corrected after a first run, and it is marked in the code: probe 3
expected "flimsy" to mean "fragile", but the map's own word for flimsy is "weak", the
opposite of sturdy. The template count moved from 1,045 to 1,044 because made-up words
now skip real English words ("defer" had come up as a made-up word). A fair score now
needs conversations written by someone who has not seen the code (Sir, his sister, Ephi).

The reasons count fell from 1,409 to 1,379 when Agora stopped offering a lived experience
as a reason for the opposite answer ("it held when you kicked it" given as why a hit would
break it). Every reason it does give is still a fact on the map.

## Meaning that sharpens through use

Sir, Dec 11: "The map is to assist in determining meaning among new words the finer
nuances between those words can be further determined through exposure and use cases it
then reasons on."

**What the code did before:** it couldn't. A word read through the pack was only a second
name for the concept it reached, so "kick" was "hit" for good, and the pack's guess for a
noun was stored as firmly as something the person said.

**What it does now:**
- A doing word reached through the pack gets its own entry under the one it was read as.
  It borrows that word's strength until use says otherwise. "I kicked my vase and nothing
  happened" contradicts a hit's strength, so the kick gets a strength of its own and Agora
  says "So a kick is softer than a hit." A cup then breaks under a hit and survives a kick.
- The pack's placement of a noun is kept as a tentative guess. When the person says what
  the thing is, the told kind wins and the guess loses its weight: "Got it: a tank is a
  glass container. I had taken it for a car." The old guess is kept, weakened, not wiped.
- Tumbler: the map already holds "tumbler" as a drinking glass, and the map wins over the
  pack's first sense (a gymnast).

Probe 4 (12 turns: a made-up bowl kicked and hit, the tank, a clay pitcher) was written
for this and run once: 12 of 12. Reading its replies showed two slips the scorer passed,
both fixed: "a tank is a glass kitchen" (a place word taken for the kind) and a kick that
left a thing whole being given as a reason a hit would break it.

Still open: refining a noun from how it is used ("I drank from my tank" suggesting a
container) beyond what the person tells it outright.

## Sentence shapes that grow from the base frames

Sir, Dec 11: this "should also play into the template creation and developmental
evolution for its own sentence structuring", and "I don't wanna forgo the already
established base templates it evolves from currently just wanna adopt the reasoning into
development".

**What the code did before:** every reply came from the base frames in
`Language.say`, and nothing the person said changed how Agora put a sentence together.
The older app hub (`engine/agora_mind.py`) already promotes whole lines the owner says
twice, but whole lines only, with no slots and no check.

**What it does now** (`engine/sentence_patterns.py`): the base frames stay exactly where
they were and are the root everything grows from.
- **Hearing.** A sentence Agora understood is kept as its shape, never as the sentence:
  grammar words as said, meaning words as slots for their role. "If I dropped a cup,
  would it break?" is kept as `if <you> <act:past> <thing:a> , would it <outcome:base>`,
  recorded as grown from the base would-question frame. This follows usage-based
  construction learning: item-based first, abstract once heard with different words in it
  (Tomasello 2003; Goldberg 2006).
- **Reasoning before use.** A shape becomes Agora's own only when it was heard twice with
  different words in it, its mood fits the meaning (a "when it broke" shape can't answer a
  would-question), and Agora's own sentence in that shape reads back, through its own
  reader, as the same thing, the same doing and the same end. A shape that fails the
  read-back is kept and marked as not fitting that meaning, not deleted.
- **Use.** Asked in a learned shape, Agora answers in it ("No, if you tapped a plate, it
  might not crack"). People answer in the structure they were asked in (structural
  priming, Bock 1986; alignment, Pickering and Garrod 2004). Asked in the base frame, it
  answers in the base frame. Once one learned shape is clearly the person's usual way,
  it becomes Agora's default for that meaning.
- **Confusion counts.** "Huh?" or "what?" after a shaped answer counts against the shape,
  and Agora says the answer again in its base frame.
- **Reading.** A learned shape tells Agora where an unknown word sits. After "When I
  dropped my bowl, it broke" and "When I tapped my plate, it cracked", the sentence "When
  I dropped my vase, it glorped" is read as an outcome, and Agora asks "Did the vase break
  when you dropped it, or did it hold up?" Before, it took "glorped" for a thing.
- **Kept across a restart** through the same journal as the words.

The pattern probe (14 turns) was written for this and run once: 10 of 14. Its misses:
a question Agora couldn't answer didn't count toward its shape, "it be would probably
fine" (the subject ran into "be"), and "hit" read as present tense ("hit" is the same in
the past). The scorer also passed "the bottle breaks when it is threw", a slip in the base
frame that is now "thrown". One answer key was corrected after the run: it expected a
yes about a bottle, but the map does not say what a bottle is made of, so Agora asking
was right. The base frame also now says "would be fine", not "would fine".

In the template talks the shapes are heard (214) but none becomes abstract, because each
talk asks only once or twice: the base frames carry the template exam as before.

## What Agora sees and hears, on the map

Sir asked how the map and its reasoning play into the other senses (Dec 11). Until now
the camera and the ear for sounds fed only the older mind hub. Now
`engine/agora_sense_map.py` puts what they deliver on the concept map too, so Agora
reasons on what it was told and what it perceived in one place.

- **What the senses deliver stays plain.** The camera already reports a colour that
  stood out, sudden movement and things the owner named; the ear reports one kind of
  sound (talking, music, noise, an alarm, a machine, quiet), how loud it was and whether
  it had a beat. The app hands those words and two readings to the map each turn. No
  sound, no picture and no voice features go any further.
- **New concepts on the starting map.** The single "colour" concept became eleven
  colours under it. Sound and its kinds, rhythm, pitch and movement joined the
  Perception family, with a few starting guesses: music usually has a beat, an alarm is
  usually loud and can mean danger, silence is quiet.
- **Experience is evidence.** Each time Agora perceives one, "Agora perceives music"
  gains one more piece of evidence. What a sound was like moves what it knows of that
  kind of sound: hearing soft music moves "music is loud" toward "sometimes". So "Is
  music loud?" is answered from the starting guess and from what it heard: "Sometimes.
  Music can be loud. Of the times I've heard music, 1 of 2 were loud."
- **A sight the map has no word for** (a name the owner gave something it saw) gets its
  own concept, a tentative kind of sight, and sharpens as it is seen again.
- **What it can answer:** "What do you hear?", "Was it loud?", "Does it have a beat?",
  "Do you hear an alarm?", "What do you see?", "What colour is it?", "Is anything
  moving?", "Have you heard music before?", "What did you see earlier?", "Is an alarm
  dangerous?". With nothing heard yet it says so; it never makes up a reading.
- **Voices stay unknown.** Talking is heard as talking. "Who is talking?" gets "I hear
  talking, but I don't know whose voice it is." Learning a voice needs that person's own
  consent and is never done here.
- **Kept across a restart** in the same journal as words and shapes: counts and the
  latest scene per sense, written only when the scene changes.

The sense probe (23 questions) was written for this and run once: 19 right, 20 answered.
Its misses: "Is anything moving?" and "Is an alarm dangerous?" went unanswered, "Have you
seen a zib before?" was answered as if asking what it sees now, and "Who is talking?"
went unanswered. "I see zib" also lacked its "a". All are fixed.

Methods: symbol grounding, tying words to what the senses deliver (Harnad 1990), and
cross-channel word learning, where a word and a percept that keep coming together bind
(Roy and Pentland 2002). The counts are weighed like every other link on the map.

## Bringing sights and sounds to mind

Sir, the same day: "I don't remember every table but I can bring to mind the image of a
table when I think about it. Same with sounds." He also asked that these understandings
evolve and grow. `engine/agora_gist.py` keeps, for each thing Agora has seen and each kind
of sound it has heard, the gist: a running average of the few plain features the senses
already read, and how much they vary. Each new sighting or hearing folds into it and is
let go. Nothing kept is a picture or a recording.

- **What is kept.** For sight: lightness, colour and a coarse 8 by 6 grid of light and
  dark (the blurred gist of a scene people take in at a glance). For sound: loudness,
  pitch, pace, how clearly it has notes, and which notes. With a face in view no grid is
  kept, only the colour. Talking keeps loudness and pace only: pitch, tone and notes are
  what make a voice someone's, and voices need their owner's consent.
- **On the map, in thought.** Each gist's averages become quality dimensions on its
  concept (loudness, pitch, pace, tone, lightness), the way the map already holds size
  and weight. A thought that lights a concept up (stage 3's imagery) now takes its sensed
  qualities into its picture: thinking about music brings "loud" to mind with it.
- **Bringing to mind:** "What does the table look like?" gets "When I picture the table,
  it's brown, darker at the bottom. I've seen it twice, and it looks about the same each
  time." "What does music sound like?", "Picture the table", "Which is louder, music or
  jazz?", "Does the mug look like the table?" are all answered from the gists.
- **Recognising:** a new sighting close to a gist is taken as looking like that thing: "I
  see something brown that looks like the table."
- **Growing:** a sound far from its kind's gist is held in memory, not written down. When
  a second like it comes, the two become a new, finer kind (Agora calls it "the slow,
  soft kind of music") with a gist of its own, which the owner can name: "That's jazz."
  One odd sound never makes a kind. Talking never splits into kinds, because that would
  be telling voices apart. "That's Ephi" said of talking gets "I hear talking, but I
  don't learn whose voice it is."
- **Kept across a restart** in a small file beside the journal, rewritten whole each
  time, so it holds the current averages and never a history.

Methods, and what we changed: prototypes, where people remember a typical table better
than any one table they saw (Posner and Keele 1968; Rosch 1975); perceptual symbols, a
schema re-enacted in thought instead of a record replayed (Barsalou 1999); conceptual
spaces for putting the averages on the map as dimensions (Gardenfors 2000); scene gist
(Oliva and Torralba 2001); adaptive resonance for growing new kinds (Carpenter and
Grossberg 1987). Adaptive resonance makes a new kind from one reading that does not fit;
ours waits for two alike, so one odd moment does not become a kind, and keeps the odd
readings only in memory. Running averages and spreads by Welford's method (1962).

The gist probe (17 questions) was written for this and run once: 17 right. Reading the
replies showed four slips the scorer passed: asked what a table looks like before seeing
one, it answered as if asked what it sees; it called the owner's mug a cup; one brown
thing was listed twice ("something brown and something that looks like the table"); a
new kind of music counted one hearing twice. All are fixed.

## Sight and sound on one map, from general to fine

Sir, the same evening: "think like how we did the language where in we mapped from a
generalized concept that could be inferred upon into finer detail. Vision and audio need
that same treatment. And they all need to be the same map." And: "other specializations
maybe more inclined as well in different ways across all the modalities."

- **Every level has a gist.** A sighting folds into what it was and into every more
  general kind above it on the map: the mug into cups, containers and made things; a
  kind of music into music and into sound. General kinds get a picture of their own.
- **Inferring the unseen.** Asked about something never seen, Agora pictures it from the
  nearest general kind it has met members of, and says it is a guess: "I haven't seen a
  chair yet. Going by the mug, the one thing of the same general sort I've seen, I'd guess
  it looks white." It never guesses from the most general kinds of all (any thing, any
  sound), which say nothing: "I haven't heard an alarm yet."
- **Finer detail for sights too.** Two sightings alike that sit far from how a thing
  usually looks become a finer kind ("the white kind of table"), which the owner can
  name ("That's a desk"). The table is then pictured as the tables that are not desks.
  People never split into kinds by how they look, as voices never do by how they sound.
- **Seen and heard together.** A thing in view while a sound is heard gains one piece of
  evidence on the map's own "sounds like" link; heard with some other sound, one piece
  against. It is believed after at least two times and at least half the time: "When I
  bring the radio to mind, I hear music, loud and fast. I heard that with it 3 of the 3
  times." Talking and quiet are never tied to a sight. Because the link is on the map, a
  thought about the radio lights music, and music's loudness, with it.
- **Each specialization's eye and ear.** How finely an Agora tells sights and sounds apart
  follows its visual and audio gains, which its specialization pair and its birth
  multipliers already set. On top of that, each of six specializations leans toward a
  part of the map, where finer kinds show sooner (after two readings, not three): the
  musician toward music, the guardian toward alarms, the listener toward the everyday
  sounds of a room, the builder toward made things, the explorer toward living things, and
  the artist toward everything it sees. The others differ only by their gains.

Methods, and what we changed: basic-level and hierarchical categories (Rosch and others
1976); inferring a new kind's properties from what its category's members share, as
children do (Kemp, Perfors and Tenenbaum 2007); cross-channel binding of what keeps coming
together (Roy and Pentland 2002); adaptive resonance's vigilance as the keenness setting
(Carpenter and Grossberg 1987). Adaptive resonance uses one vigilance for everything; ours
sets it per sense from the companion's gains and sharpens it within its specialization's
focus. A finer kind's average is taken out of its parent's to picture the usual kind.

The map probe (18 questions) was written for this and run once: 18 right. Reading the
replies showed four slips the scorer passed: "light white" and "dark black"; the table
pictured as the average of tables and desks (orange); "desk" with no article in a list;
"alarm" with no article. All are fixed.

## Words the map does not hold

Before this fix the conversation layer never asked the general knowledge pack Agora is
born with (16,524 words from WordNet, `engine/agora_knowledge.py`). Now a word off the map
goes through `engine/word_grounding.py`, and where the pack has nothing, Agora reads the
word from what it does in the sentence and what the map already holds.

Through the pack (methods researched, used as ways to walk the map, not as data):

- **Relation walks.** From the word, walk what the pack says it is like, a kind of, or
  the opposite of, until a concept on the map is reached that fits where the word stands
  (path-based relatedness, as surveyed by Budanitsky and Hirst, 2006). A path through an
  opposite flips the answer: survive → (opposite) succumb → yield → collapse, so
  survive means holding up.
- **Synonym voting.** When a word's own paths don't agree, the words listed with it vote
  ("endure" sits with survive, persist and suffer: two say holding up), as Hu and Liu
  (2004) grew a word's leaning from WordNet synonyms.
- **The slot decides.** After "a" or "my" a word is a thing ("my quell" is a new name,
  though "quell" is a real verb); after "I" it is a doing ("can I drink from it"); "a
  kick" is one kicking (selectional restrictions, Katz and Fodor; Resnik).
- **Meaning overlap.** When no word names a purpose outright, the meanings of the
  person's words are matched against the meanings of the map's purposes and qualities
  (simplified Lesk, 1986): "keep my head safe" → protecting the head; "carry water" →
  holding liquid; "can light pass through" → seeing through. A tie goes to the candidate
  that holds the person's own word, then to the one the object names.

From the map alone:

- **Joined words.** The last part names the kind (the right-hand head rule, Williams
  1981): rainwater is water.
- **Words that knock things over.** A forceful verb with "over", "down" or "off the
  table" says the thing fell (the resultative reading, Goldberg 1995): "the cat knocks it
  over" is a fall, not a bump.
- **A made-up doing.** "I zinged my cup and it broke": zinging is something done to a
  thing, and it was hard enough to break a cup, so its strength is set just above a cup's
  toughness. "Would a hammer break if I zinged it?" → no, steel is tougher.
- **A made-up outcome.** "Would a garrow flonk if I dropped it?" Flonk stands where an
  outcome goes, so Agora narrows it to the two the map knows and asks: "Do you mean would
  a garrow break if you dropped it, or would it hold up?" The answer is used at once.
- **Opposites.** "Is it flimsy?" The map's word for flimsy is weak, and weak is the
  opposite of sturdy, so the answer is sturdy's, turned round, in the person's word.
- **A new word before a known one.** "It's a stoneware tumbler": tumbler is the kind,
  and Agora asks what stoneware is, instead of taking it for the kind.
- **One of a kind.** "Their bond is a kind of friendship. Let's call it a selvin." makes
  one bond, theirs, so the name selvin names that bond and not every friendship.

**Kept after a restart.** Every change the conversation makes to the map (a coined word,
a link, a learned strength) is written to a small journal file and replayed when Agora
starts again. Pass `store=` a path to `Language`; the test checks that "flonk" and the
garrow are still known in a fresh start.

### What it still gets wrong

- **WordNet's first sense only.** The pack keeps one or two senses a word, so it can be
  wrong: "tumbler" there is a gymnast (the map had the drinking glass), "weather" has no
  verb sense, and some walks are noisy ("cope" lands on break). Answers that rest on a
  walk say the path, so a wrong one can be seen.
- **It fills in the kind's usual stuff.** A pindle, "a stoneware tumbler", is answered as
  porcelain (a cup's usual material) while Agora waits to hear what stoneware is.
- **It answers in its own word.** "Would it endure a kick?" is answered "...would probably
  endure a hit", since kick reached the map as hit.

## The four kinds of template talk

Made-up words are coined fresh for every run, so nothing can be remembered.

- **Told**: "A blicket is a glass cup." then: would it break if dropped, is it
  waterproof, what is it made of, could it hold water. 115 of 115 right on seed 1.
- **Lived**: "I dropped my zorp and it shattered." and nothing else: is it fragile,
  would a tap break it. 36 of 36.
- **Asked back**: a question with a word it has never met: it says it doesn't know the
  word and asks, then is taught and answers. 39 of 39.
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
  glimmet breaks when it is dropped. I'll remember that." Then "What if I gave it a light
  tap?" → "No, a glimmet wouldn't break under a light tap, because it broke when you
  dropped it and a light tap is not enough to break it."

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
- `engine/word_grounding.py`: reading words off the map through the general knowledge
  pack (relation walks, synonym voting, meaning overlap, joined words).
- `engine/sentence_patterns.py`: sentence shapes grown from the base frames, with the
  read-back check, provenance and the confusion count.
- `tests/test_agora_language.py`: one combined test, bug roster L1 to L10.
- `engine/agora_map_talk.py`: the map in the app's conversation, and the senses fed in.
- `engine/agora_sense_map.py`: what is seen and heard, as experience on the map.
- `engine/agora_gist.py`: the gist of each thing seen and kind of sound heard.
- `tests/test_map_in_app.py` and `tests/test_senses_on_map.py`: combined checks through
  the app, bug rosters A1 to A4, S1 to S6 and G1 to G7.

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
  the 500 most common content words, 14% of the top 8,000. The pack and the map's
  inference now carry many words past that, and words learned in a talk are kept across
  a restart through the journal.
- **Shapes cover one kind of meaning so far.** Shapes are learned and used for
  break-or-hold talk, where the person says most. Quality, use and kind answers still come
  only from their base frames.
- **In the app, for talk about things only.** `engine/agora_map_talk.py` puts the map
  into the app's conversation: a sentence about things (what they are made of, what they
  can take, what they are good for, a new word for one) is answered by reasoning on the
  map, and its journal lives in the companion's own data folder, so what it learns
  survives a restart. What Agora sees and hears is now on the map too. Talk about
  people, pets, plans and the day stays with the older mind hub until that hub moves
  onto the map. The map file is now packed into the app build (buildozer had left out
  .txt files).
- **The senses are only as fine as their readings.** Sight gives colours that stand out,
  movement and named things, not what an object is; hearing gives one kind of sound per
  listening break. The map can only reason as finely as that. A sight and a sound are
  linked only by coming together, so a radio that is on when the television is too can
  be tied to the wrong sound until the evidence evens out. The gist of a thing is only as good as
  the camera's view of it: a blurred grid of light and dark and one colour, not its shape.
  Agora grows one level of finer kinds below what it was told or heard, not more.
- **WordNet stays** as a lookup until the map's own lexicon covers more.
