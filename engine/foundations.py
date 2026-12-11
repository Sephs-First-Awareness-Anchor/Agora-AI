"""Agora's foundation inventory: concept families, link kinds, shared operations and
ways of moving through the map.

Authored by Sunni (Sir) Morningstar and Cael Devo.

This is stage 1 of the Foundational Intelligence Architecture. It holds no outside
data. Every family, link and method is written here in our own words. Outside work
(NSM, BFO, DOLCE, SUMO, GFO, WordNet, FrameNet, ConceptNet, logic, cognitive
architectures, causal models, program synthesis) served only as method and as a
yardstick: tools/measure_foundations.py measured how much of the ground those
inventories mark out our families reach. The frozen measurement is
docs/foundations_measure.json and the reasoning behind each decision is in
docs/FOUNDATIONS.md.

Nothing here is final. Families are starting points, not limits: a new family, link
kind or method can be added at any time (see add_family) without rebuilding anything.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

FOUNDATIONS_VERSION = 1

# The 65 semantic primes found by the Natural Semantic Metalanguage research: words
# with an exact equivalent in every language studied, which cannot be defined more
# simply. Agora uses them as the floor its families rest on: every family is grounded
# in at least one, and every prime must be reached by some family.
NSM_PRIMES: Tuple[str, ...] = (
    "I", "you", "someone", "people", "something", "body",
    "kind", "part",
    "this", "the same", "other",
    "one", "two", "some", "all", "much", "little",
    "good", "bad",
    "big", "small",
    "think", "know", "want", "don't want", "feel", "see", "hear",
    "say", "words", "true",
    "do", "happen", "move",
    "be somewhere", "there is", "be someone/something", "mine",
    "live", "die",
    "when", "now", "before", "after", "a long time", "a short time", "for some time", "moment",
    "where", "here", "above", "below", "far", "near", "side", "inside", "touch",
    "not", "maybe", "can", "because", "if",
    "very", "more",
    "like",
)


@dataclass(frozen=True)
class Family:
    """One root family of the conceptual map."""
    name: str
    gist: str                       # what the family is about, in one line
    origin: str                     # "directive" or "research"
    status: str                     # "root", "derived" or "area"
    shape: str                      # "domain" (own ground) or "aspect" (a lens on shared ground)
    primes: Tuple[str, ...]         # NSM primes it rests on
    upper: str                      # where it sits among the upper-ontology categories
    links: Tuple[str, ...]          # link kinds it contributes to the map
    methods: Tuple[str, ...]        # ways of moving that we expect to suit it (to be tested)
    derived_from: Tuple[str, ...] = ()
    note: str = ""


def _f(name, gist, origin, status, shape, primes, upper, links, methods, derived_from=(), note=""):
    return Family(name, gist, origin, status, shape, tuple(primes), upper, tuple(links),
                  tuple(methods), tuple(derived_from), note)


# Upper categories, after BFO and DOLCE: continuants persist through time, occurrents
# unfold in it; dependents need a bearer (a colour needs a thing); situations and
# relators tie several things together; roles are what a thing is in a context.
UPPER = ("continuant", "occurrent", "dependent quality", "quality region", "disposition",
         "role", "relator", "situation", "information entity", "abstract")

FAMILIES: Tuple[Family, ...] = (
    _f("Existence", "whether something is, comes to be or stops being, and where it is",
       "directive", "root", "aspect", ["there is", "be somewhere", "be someone/something", "live", "die"],
       "continuant/occurrent (any)", ["exists", "located_at", "becomes"],
       ["category_guard", "kind_ladder", "evidence_weight"]),
    _f("Identity", "what makes something the one it is: names, kinds, sameness over time",
       "directive", "root", "aspect", ["this", "the same", "someone", "something", "kind"],
       "continuant", ["is_a", "instance_of", "same_as", "named"],
       ["kind_ladder", "category_guard", "scene_filling"]),
    _f("Distinction", "how things differ or match: likeness, contrast, opposites",
       "directive", "root", "aspect", ["other", "the same", "like", "not"],
       "relator", ["similar_to", "opposite_of", "distinct_from", "more_than"],
       ["quality_spaces", "structure_mapping", "kind_ladder"]),
    _f("Composition", "parts and wholes, what things are made of, sets and members",
       "directive", "root", "domain", ["part", "kind", "all", "some"],
       "continuant", ["part_of", "made_of", "member_of", "contains"],
       ["kind_ladder", "rule_chaining", "category_guard"]),
    _f("Quantity", "how many and how much: counts, amounts, degrees, measures",
       "directive", "root", "domain", ["one", "two", "some", "all", "much", "little", "more", "very"],
       "quality region", ["more_than", "measures", "amount_of"],
       ["quality_spaces", "rule_chaining", "constraint_propagation"]),
    _f("Space", "where things are and how they lie: place, distance, inside, contact, shape",
       "directive", "root", "domain", ["where", "here", "above", "below", "far", "near", "side", "inside", "touch", "be somewhere"],
       "quality region", ["located_at", "near", "inside", "above", "touches", "path"],
       ["image_schemas", "constraint_propagation", "rule_chaining"]),
    _f("Time", "when things happen and in what order: before, after, during, how long",
       "directive", "root", "aspect", ["when", "now", "before", "after", "a long time", "a short time", "for some time", "moment"],
       "occurrent", ["before", "after", "during", "lasts"],
       ["interval_logic", "rule_chaining", "constraint_propagation"]),
    _f("Change", "something going from one state, place or property to another",
       "directive", "root", "aspect", ["happen", "before", "after", "move"],
       "occurrent", ["becomes", "from_state", "to_state"],
       ["scene_filling", "causal_model", "interval_logic"]),
    _f("Causality", "what makes things happen, prevents them or lets them happen",
       "directive", "root", "aspect", ["because", "if", "happen", "do"],
       "occurrent / disposition", ["causes", "enables", "prevents", "requires"],
       ["causal_model", "force_dynamics", "evidence_weight"]),
    _f("Interaction", "two or more things acting on each other: contact, exchange, conflict, help",
       "directive", "root", "domain", ["do", "touch", "someone", "other"],
       "occurrent", ["acts_on", "gives", "helps", "opposes"],
       ["scene_filling", "force_dynamics", "causal_model"]),
    _f("Possibility", "what can, might, must or cannot happen, and how likely it is",
       "directive", "root", "aspect", ["can", "maybe", "if", "not"],
       "disposition", ["can_be", "capable_of", "likely"],
       ["evidence_weight", "counterfactual", "force_dynamics"],
       note="Overlaps Knowledge heavily (75%): what can happen versus what we expect. Both kept; the conflict is recorded."),
    _f("Agency", "doers acting on purpose: trying, choosing, making, succeeding or failing",
       "directive", "root", "domain", ["do", "want", "someone", "I", "you"],
       "occurrent / role", ["does", "intends", "makes", "uses"],
       ["scene_filling", "goal_planning", "causal_model"]),
    _f("Evaluation", "judging things good or bad, better or worse, worth or cost",
       "directive", "root", "aspect", ["good", "bad", "more", "very"],
       "dependent quality", ["good_for", "better_than", "worth"],
       ["quality_spaces", "evidence_weight", "rule_chaining"],
       note="Mostly a lens on Properties (75% shared): judging a property rather than having one."),
    _f("Properties", "what things are like: colour, size, hardness, temperature, character",
       "directive", "root", "domain", ["big", "small", "like", "very", "feel", "see"],
       "dependent quality", ["has_property", "degree"],
       ["quality_spaces", "kind_ladder", "evidence_weight"]),
    _f("State", "the condition something is in for a while: awake, broken, full, wet",
       "directive", "root", "aspect", ["be someone/something", "for some time", "now"],
       "dependent quality", ["has_state", "becomes"],
       ["scene_filling", "interval_logic", "evidence_weight"]),
    _f("Function", "what things are for and how they are used: tools, purposes, roles",
       "directive", "root", "domain", ["do", "want", "something", "can"],
       "role / disposition", ["used_for", "purpose_of", "capable_of"],
       ["association_hops", "goal_planning", "scene_filling"]),
    _f("Information", "content that stands for something: signs, records, facts, meaning",
       "directive", "root", "aspect", ["words", "true", "say", "know"],
       "information entity", ["means", "about", "records"],
       ["reductive_paraphrase", "scene_filling", "rule_chaining"],
       note="Shares 61% with Communication: content versus the act of passing it on."),
    _f("Perception", "sensing the world: seeing, hearing, touching, tasting, noticing",
       "directive", "root", "domain", ["see", "hear", "feel", "touch", "body"],
       "occurrent", ["perceives", "looks_like", "sounds_like"],
       ["image_schemas", "quality_spaces", "evidence_weight"]),
    _f("Knowledge", "what a mind holds: knowing, believing, remembering, learning, expecting",
       "directive", "root", "domain", ["know", "think", "true", "maybe"],
       "dependent quality", ["knows", "believes", "remembers", "learned_from"],
       ["evidence_weight", "rule_chaining", "impasse_learning"]),
    _f("Logic", "what follows from what: if, not, and, or, must, contradiction, proof",
       "directive", "root", "aspect", ["if", "not", "because", "true", "all", "some"],
       "abstract", ["implies", "contradicts", "requires"],
       ["rule_chaining", "constraint_propagation", "evidence_weight"]),
    _f("Emotion", "feelings: their kinds, what stirs them and what they lead to",
       "directive", "root", "domain", ["feel", "good", "bad", "want", "don't want"],
       "dependent quality", ["feels", "stirs", "leads_to"],
       ["scene_filling", "quality_spaces", "causal_model"]),
    _f("Motivation", "why a doer acts: wants, needs, goals, duties, rewards",
       "directive", "root", "aspect", ["want", "don't want", "good", "because"],
       "disposition", ["wants", "needs", "goal_of"],
       ["goal_planning", "causal_model", "evidence_weight"]),
    _f("Sociality", "people with and toward each other: kin, friends, groups, trust, customs",
       "directive", "root", "domain", ["people", "someone", "other", "you", "I"],
       "relator", ["related_to", "member_of", "trusts"],
       ["scene_filling", "kind_ladder", "evidence_weight"]),
    _f("Communication", "passing meaning between minds: saying, asking, telling, answering",
       "directive", "root", "domain", ["say", "words", "you", "I", "hear"],
       "occurrent", ["says", "asks", "tells", "about"],
       ["scene_filling", "discourse_tracking", "reductive_paraphrase"]),
    _f("Organization", "how things are arranged: order, rank, systems, networks, institutions",
       "directive", "root", "aspect", ["kind", "part", "more", "before", "after"],
       "relator", ["ranks_above", "member_of", "arranged_in"],
       ["kind_ladder", "constraint_propagation", "rule_chaining"]),
    _f("Context", "the surroundings that change what something means: here, now, who, which situation",
       "directive", "root", "aspect", ["this", "here", "now", "I", "you", "when", "where"],
       "situation", ["in_context", "applies_when"],
       ["discourse_tracking", "situation_frames", "evidence_weight"]),
    _f("Adaptation", "adjusting to what happens: coping, fixing, learning, improving, surviving",
       "directive", "root", "domain", ["do", "happen", "after", "more", "good"],
       "occurrent", ["adjusts_to", "improves", "replaces"],
       ["impasse_learning", "library_learning", "evidence_weight"]),
    # Found by the research: ground the 27 left uncovered, or primes no family rested on.
    _f("Possession", "having, owning, giving, getting, buying and losing things",
       "research", "root", "domain", ["mine", "something", "someone"],
       "relator", ["has", "owns", "gives", "gets"],
       ["scene_filling", "rule_chaining", "association_hops"],
       note="NSM prime 'mine' had no family; 58% of its ground is its own. Adopted."),
    _f("Life", "living things and their cycle: birth, growth, food, sleep, health, death",
       "research", "root", "domain", ["live", "die", "body", "someone", "something"],
       "continuant / occurrent", ["alive", "eats", "grows", "dies"],
       ["kind_ladder", "causal_model", "scene_filling"],
       note="NSM primes 'live' and 'die' had no home; animals, plants and food were the largest gap. Adopted."),
    _f("Body", "bodies and their parts, postures, movements and bodily feelings",
       "research", "root", "domain", ["body", "touch", "feel", "inside", "move"],
       "continuant", ["part_of", "feels", "moves"],
       ["image_schemas", "kind_ladder", "scene_filling"],
       note="NSM prime 'body'. Its ground is shared with Composition, State and Life, but perception and self rest on it. Adopted."),
    _f("Matter", "what things are made of and how materials behave: solid, liquid, hard, brittle, hot",
       "research", "root", "domain", ["something", "touch", "big", "small", "very"],
       "continuant / disposition", ["made_of", "resists", "breaks_under", "has_property"],
       ["force_dynamics", "quality_spaces", "causal_model", "material_ladder"],
       note="Needed for fragility: stress against resistance. Shares ground with Composition. Adopted."),
    _f("Norms", "what may, must or must not be done: rules, laws, duties, rights, fairness",
       "research", "root", "aspect", ["can", "not", "good", "bad", "do", "people"],
       "relator", ["obliged_to", "permitted", "forbidden"],
       ["deontic_logic", "rule_chaining", "evidence_weight"],
       note="Its ground is shared with Agency, Information and Evaluation, but it brings its own reasoning (may and must). Adopted."),
    _f("Motion", "something moving from place to place, by itself or moved by another",
       "research", "derived", "aspect", ["move", "where", "before", "after"],
       "occurrent", ["moves_to", "path"],
       ["image_schemas", "scene_filling", "causal_model"],
       derived_from=("Change", "Space"),
       note="90% inside Change: change of place. Kept as a named shortcut; NSM treats 'move' as a prime."),
    _f("Nature", "the world not made by anyone: weather, fire, land, water, plants and animals",
       "research", "area", "domain", ["something", "happen", "live"],
       "occurrent / continuant", [],
       ["causal_model", "kind_ladder"],
       derived_from=("Life", "Matter", "Change"),
       note="77% inside Life; the rest is Matter and Change with no doer. An area of the map, not a root."),
)

FAMILY_NAMES: Tuple[str, ...] = tuple(f.name for f in FAMILIES)
DIRECTIVE_FAMILIES: Tuple[str, ...] = tuple(f.name for f in FAMILIES if f.origin == "directive")


@dataclass(frozen=True)
class LinkKind:
    """A kind of cross-link in the map."""
    name: str
    gist: str
    inverse: str
    transitive: bool
    symmetric: bool
    method_source: str      # which outside work suggested treating it this way


LINKS: Tuple[LinkKind, ...] = (
    LinkKind("is_a", "a kind of", "has_kind", True, False, "WordNet kinds, BFO"),
    LinkKind("instance_of", "one particular of a kind", "has_instance", False, False, "BFO, DOLCE"),
    LinkKind("same_as", "the very same thing", "same_as", True, True, "logic"),
    LinkKind("named", "called by a name", "names", False, False, "FrameNet naming scenes"),
    LinkKind("similar_to", "alike in some respects", "similar_to", False, True, "conceptual spaces"),
    LinkKind("opposite_of", "at the other end of a scale", "opposite_of", False, True, "WordNet antonyms"),
    LinkKind("distinct_from", "not the same", "distinct_from", False, True, "logic"),
    LinkKind("more_than", "higher on some scale", "less_than", True, False, "conceptual spaces"),
    LinkKind("part_of", "a part of a whole", "has_part", True, False, "WordNet parts, BFO"),
    LinkKind("made_of", "made from a material", "material_of", False, False, "ConceptNet, DOLCE"),
    LinkKind("member_of", "belongs to a group or set", "has_member", False, False, "set theory"),
    LinkKind("contains", "holds inside", "inside", False, False, "image schemas"),
    LinkKind("inside", "within a container or region", "contains", True, False, "image schemas"),
    LinkKind("measures", "a measure of an amount", "measured_by", False, False, "SUMO quantities"),
    LinkKind("amount_of", "how much of something", "has_amount", False, False, "DOLCE quality regions"),
    LinkKind("located_at", "is at a place", "location_of", False, False, "BFO sites"),
    LinkKind("near", "close to", "near", False, True, "NSM, image schemas"),
    LinkKind("above", "higher in space", "below", True, False, "NSM"),
    LinkKind("touches", "in contact", "touches", False, True, "NSM, image schemas"),
    LinkKind("path", "goes by way of", "path_of", False, False, "image schemas"),
    LinkKind("before", "earlier in time", "after", True, False, "interval logic"),
    LinkKind("after", "later in time", "before", True, False, "interval logic"),
    LinkKind("during", "within the time of", "spans", True, False, "interval logic"),
    LinkKind("lasts", "goes on for a while", "duration_of", False, False, "interval logic"),
    LinkKind("becomes", "turns into", "became_from", False, False, "FrameNet change scenes"),
    LinkKind("from_state", "the state before a change", "left_by", False, False, "FrameNet change scenes"),
    LinkKind("to_state", "the state after a change", "reached_by", False, False, "FrameNet change scenes"),
    LinkKind("moves_to", "goes to a place", "reached_by_move", False, False, "image schemas"),
    LinkKind("causes", "brings about", "caused_by", True, False, "causal models"),
    LinkKind("enables", "makes possible", "enabled_by", False, False, "force dynamics"),
    LinkKind("prevents", "stops from happening", "prevented_by", False, False, "force dynamics"),
    LinkKind("requires", "cannot happen without", "required_by", True, False, "SUMO, logic"),
    LinkKind("resists", "holds out against a force", "resisted_by", False, False, "force dynamics"),
    LinkKind("breaks_under", "gives way when this much force comes", "breaks", False, False, "force dynamics"),
    LinkKind("acts_on", "does something to", "acted_on_by", False, False, "FrameNet scenes"),
    LinkKind("gives", "passes to another", "given_by", False, False, "FrameNet giving scenes"),
    LinkKind("helps", "makes it easier for", "helped_by", False, False, "ConceptNet"),
    LinkKind("opposes", "works against", "opposes", False, True, "force dynamics"),
    LinkKind("can_be", "is liable to be", "possible_for", False, False, "DOLCE dispositions"),
    LinkKind("capable_of", "is able to do", "done_by_capable", False, False, "ConceptNet"),
    LinkKind("likely", "how likely it is", "likelihood_of", False, False, "probability"),
    LinkKind("does", "a doer does an act", "done_by", False, False, "FrameNet scenes"),
    LinkKind("intends", "means to do", "intended_by", False, False, "agent models"),
    LinkKind("makes", "brings into being", "made_by", False, False, "ConceptNet"),
    LinkKind("uses", "puts to work", "used_by", False, False, "FrameNet using scenes"),
    LinkKind("good_for", "is good for", "benefits_from", False, False, "NSM"),
    LinkKind("better_than", "better on some measure", "worse_than", True, False, "conceptual spaces"),
    LinkKind("worth", "what it is worth", "worth_of", False, False, "SUMO"),
    LinkKind("has_property", "has this quality", "property_of", False, False, "DOLCE qualities"),
    LinkKind("degree", "how strongly a quality holds", "degree_of", False, False, "conceptual spaces"),
    LinkKind("has_state", "is in this condition", "state_of", False, False, "GFO presentials"),
    LinkKind("used_for", "is for", "done_with", False, False, "ConceptNet"),
    LinkKind("purpose_of", "the reason it exists", "has_purpose", False, False, "FrameNet purpose scenes"),
    LinkKind("means", "stands for", "meant_by", False, False, "NSM, semiotics"),
    LinkKind("about", "is on the subject of", "subject_of", False, False, "FrameNet topic scenes"),
    LinkKind("records", "keeps a record of", "recorded_in", False, False, "SUMO"),
    LinkKind("perceives", "senses", "perceived_by", False, False, "FrameNet perception scenes"),
    LinkKind("looks_like", "appears as", "look_of", False, False, "NSM"),
    LinkKind("sounds_like", "sounds as", "sound_of", False, False, "NSM"),
    LinkKind("knows", "holds as known", "known_by", False, False, "epistemic logic"),
    LinkKind("believes", "holds as likely true", "believed_by", False, False, "epistemic logic"),
    LinkKind("remembers", "holds from before", "remembered_by", False, False, "ACT-R"),
    LinkKind("learned_from", "came to know from", "taught", False, False, "NARS evidence"),
    LinkKind("implies", "if one then the other", "implied_by", True, False, "logic"),
    LinkKind("contradicts", "cannot both be true", "contradicts", False, True, "logic"),
    LinkKind("feels", "has a feeling", "felt_by", False, False, "NSM"),
    LinkKind("stirs", "gives rise to a feeling", "stirred_by", False, False, "appraisal theory"),
    LinkKind("leads_to", "tends to bring", "comes_from", False, False, "ConceptNet"),
    LinkKind("wants", "wants", "wanted_by", False, False, "NSM"),
    LinkKind("needs", "cannot do well without", "needed_by", False, False, "ConceptNet"),
    LinkKind("goal_of", "is what someone aims at", "aims_at", False, False, "agent models"),
    LinkKind("related_to", "has a social tie to", "related_to", False, True, "FrameNet kinship scenes"),
    LinkKind("trusts", "relies on", "trusted_by", False, False, "FrameNet trust scenes"),
    LinkKind("says", "puts into words", "said_by", False, False, "NSM"),
    LinkKind("asks", "puts a question", "asked_by", False, False, "speech acts"),
    LinkKind("tells", "lets someone know", "told_by", False, False, "speech acts"),
    LinkKind("ranks_above", "higher in an order", "ranks_below", True, False, "SUMO"),
    LinkKind("arranged_in", "set out in an order", "arrangement_of", False, False, "GFO"),
    LinkKind("in_context", "holds within a situation", "context_of", False, False, "GFO situations"),
    LinkKind("applies_when", "holds only under a condition", "condition_for", False, False, "logic"),
    LinkKind("adjusts_to", "changes to fit", "adjusted_for", False, False, "control theory"),
    LinkKind("improves", "makes better", "improved_by", False, False, "FrameNet change scenes"),
    LinkKind("replaces", "takes the place of", "replaced_by", False, False, "FrameNet change scenes"),
    LinkKind("has", "has", "had_by", False, False, "NSM 'mine'"),
    LinkKind("owns", "owns", "owned_by", False, False, "FrameNet possession scenes"),
    LinkKind("gets", "comes to have", "got_by", False, False, "FrameNet getting scenes"),
    LinkKind("exists", "is real now", "exists", False, False, "BFO"),
    LinkKind("alive", "is living", "alive", False, False, "NSM"),
    LinkKind("eats", "takes in as food", "eaten_by", False, False, "FrameNet ingestion scenes"),
    LinkKind("grows", "gets bigger or develops", "grown_by", False, False, "FrameNet ontogeny"),
    LinkKind("dies", "stops living", "died_by", False, False, "NSM"),
    LinkKind("moves", "moves", "moved_by", False, False, "NSM"),
    LinkKind("obliged_to", "must do", "obligation_of", False, False, "deontic logic"),
    LinkKind("permitted", "may do", "permission_of", False, False, "deontic logic"),
    LinkKind("forbidden", "must not do", "forbidding_of", False, False, "deontic logic"),
)

LINK_NAMES: Tuple[str, ...] = tuple(l.name for l in LINKS)

# The operations every way of moving is built from. Stage 2 implements each once and
# every method shares them.
OPERATIONS: Dict[str, str] = {
    "activate": "light up the concepts an input touches",
    "spread": "pass activation along links, fading with distance",
    "ascend": "step from a specific concept to a more general one",
    "descend": "step from a general concept to a more specific one",
    "cross": "follow a cross-link into another family",
    "bind": "fill a role in a scene with something from the input or context",
    "compose": "put concepts together into a new combined concept",
    "decompose": "break a concept into simpler ones, down to primes",
    "compare": "line up two concepts on shared dimensions and note the differences",
    "map": "carry a structure of links from one area to another",
    "chain": "follow a transitive link several steps",
    "generalize": "draw a general rule from several cases",
    "hypothesize": "guess the cause or rule that would explain what was seen",
    "intervene": "set something and see what follows from it alone",
    "imagine": "change one thing and work out what would differ",
    "constrain": "rule out combinations that cannot hold together",
    "weigh": "give a conclusion a confidence from its evidence",
    "record_pathway": "keep a derivation that worked as a reusable path",
    "inhibit": "quiet concepts that compete with a stronger reading",
}


@dataclass(frozen=True)
class Method:
    """A way of moving through the map, learned from how others organized meaning."""
    name: str
    source: str             # whose method it is
    move: str               # how it moves through the map, in one line
    suits: str              # situations we expect it to suit (stage 2 tests this)
    misses: str             # what it cannot do alone
    operations: Tuple[str, ...]


METHODS: Tuple[Method, ...] = (
    Method("reductive_paraphrase", "Natural Semantic Metalanguage",
           "break a meaning down into primes and rebuild it",
           "defining a new word, explaining, checking two meanings are the same",
           "no inference, no amounts, slow for everyday guesses",
           ("decompose", "compose", "compare")),
    Method("kind_ladder", "WordNet",
           "climb up and down kinds and parts to inherit or specialize",
           "'a dog is an animal, so it breathes'; naming the general kind of a new thing",
           "no causes, no scenes, senses split very finely",
           ("ascend", "descend", "chain", "weigh")),
    Method("scene_filling", "FrameNet",
           "a word calls up a scene with roles; fill the roles and infer the missing ones",
           "understanding who did what to whom in a sentence",
           "no physics, scenes sit apart from each other",
           ("activate", "bind", "cross", "inhibit")),
    Method("association_hops", "ConceptNet",
           "hop along everyday links like used-for and capable-of",
           "quick everyday guesses, finding candidates for analogy",
           "noisy, no calibrated confidence, little structure",
           ("spread", "cross", "weigh")),
    Method("category_guard", "BFO and DOLCE",
           "check a combination against what kind of thing each part is",
           "rejecting nonsense like a red Tuesday, keeping things apart from events",
           "no everyday vocabulary, says nothing about likelihood",
           ("constrain", "ascend")),
    Method("rule_chaining", "SUMO and first-order logic",
           "apply general rules step by step to reach a conclusion",
           "deduction where the rules are sure",
           "brittle with exceptions, no uncertainty",
           ("chain", "constrain", "cross")),
    Method("constraint_propagation", "constraint satisfaction research",
           "narrow what each unknown can be until everything fits together",
           "amounts, places, schedules and orders that must all agree",
           "needs the constraints stated; no likelihoods",
           ("constrain", "chain", "compare")),
    Method("material_ladder", "DOLCE (constitution: a vase is constituted by its clay)",
           "take a thing's qualities from what it is made of, ahead of its kind's usual ones",
           "how a made thing behaves: whether it breaks, holds water, can be seen through",
           "says nothing about shape or purpose; needs the material known",
           ("cross", "ascend")),
    Method("situation_frames", "GFO",
           "hold facts inside the situation they belong to",
           "keeping what is true here and now apart from what is true elsewhere",
           "heavy formal apparatus",
           ("bind", "constrain", "activate")),
    Method("interval_logic", "Allen's interval algebra",
           "place events relative to each other in time and close the gaps",
           "order of events, what was still going on when something happened",
           "no causes, no amounts",
           ("chain", "constrain")),
    Method("deontic_logic", "deontic logic",
           "reason about may, must and must not",
           "rules, permissions, promises, what someone ought to do",
           "says nothing about what actually happens",
           ("chain", "constrain", "weigh")),
    Method("evidence_weight", "NARS (non-axiomatic reasoning)",
           "every conclusion carries how often it held and how much evidence backs it",
           "learning from a few examples, deciding whether to claim, ask or stay quiet",
           "needs the other methods to propose conclusions",
           ("weigh", "generalize", "hypothesize")),
    Method("quality_spaces", "Gardenfors' conceptual spaces",
           "place properties on dimensions so likeness is closeness",
           "comparing, grading, analogy that keeps differences",
           "needs dimensions chosen for each domain",
           ("compare", "map", "weigh")),
    Method("structure_mapping", "Gentner's structure-mapping and Copycat",
           "carry a pattern of relations from a known case to a new one",
           "analogy: fragile glass to fragile agreements",
           "needs a good known case to start from",
           ("compare", "map", "inhibit")),
    Method("force_dynamics", "Talmy's force dynamics",
           "a force pushes against a resistance; the stronger one wins",
           "breaking, holding, letting, preventing, in physical and abstract cases",
           "coarse: stronger or weaker, not exact amounts",
           ("compare", "intervene", "cross")),
    Method("image_schemas", "image schema research (Johnson, Lakoff, Mandler)",
           "reuse body-level patterns like container, path, support and contact",
           "grounding space, motion and many abstract ideas in bodily experience",
           "only the most basic shapes of experience",
           ("map", "bind", "compose")),
    Method("causal_model", "Pearl's causal models",
           "follow causes to effects and test by setting one cause on its own",
           "why something happened, what would happen if I did this",
           "needs the causal links to be known first",
           ("intervene", "chain", "hypothesize", "weigh")),
    Method("counterfactual", "Pearl's causal models",
           "change one thing that happened and work out what would differ",
           "'if I hadn't dropped it'; learning from what nearly happened",
           "only as good as the causal model under it",
           ("imagine", "intervene", "chain")),
    Method("goal_planning", "Soar and means-ends analysis",
           "work backward from a goal to the steps that reach it",
           "planning, understanding why someone did something",
           "search grows fast without good guidance",
           ("chain", "hypothesize", "constrain")),
    Method("impasse_learning", "Soar chunking",
           "when stuck, set a subgoal, solve it and keep the solution as a new rule",
           "turning a hard-won answer into a quick one next time",
           "can keep too many rules without pruning",
           ("hypothesize", "record_pathway")),
    Method("library_learning", "DreamCoder and program synthesis",
           "find derivations that keep recurring and name them as new operations",
           "growing reusable abilities that were never installed",
           "needs many solved cases to find what recurs",
           ("record_pathway", "generalize", "compose")),
    Method("discourse_tracking", "discourse representation theory",
           "keep track of who and what is being talked about across sentences",
           "resolving 'it' and 'they', keeping a conversation together",
           "says nothing about the world itself",
           ("bind", "activate", "inhibit")),
)

METHOD_NAMES: Tuple[str, ...] = tuple(m.name for m in METHODS)


def family(name: str) -> Family:
    for f in FAMILIES:
        if f.name == name:
            return f
    raise KeyError(name)


def grounding() -> Dict[str, List[str]]:
    """Which families rest on each NSM prime."""
    out = {p: [] for p in NSM_PRIMES}
    for f in FAMILIES:
        for p in f.primes:
            out.setdefault(p, []).append(f.name)
    return out


def ungrounded_primes() -> List[str]:
    return [p for p, fams in grounding().items() if not fams]


def problems() -> List[str]:
    """Inventory consistency checks; an empty list means the inventory hangs together."""
    issues = []
    names = set(FAMILY_NAMES)
    if len(names) != len(FAMILY_NAMES):
        issues.append("duplicate family name")
    for f in FAMILIES:
        if f.origin not in ("directive", "research"):
            issues.append(f"{f.name}: unknown origin {f.origin}")
        if f.status not in ("root", "derived", "area"):
            issues.append(f"{f.name}: unknown status {f.status}")
        if f.shape not in ("domain", "aspect"):
            issues.append(f"{f.name}: unknown shape {f.shape}")
        if not f.primes or any(p not in NSM_PRIMES for p in f.primes):
            issues.append(f"{f.name}: primes missing or not NSM primes")
        if any(l not in LINK_NAMES for l in f.links):
            issues.append(f"{f.name}: unknown link kind")
        if not f.methods or any(m not in METHOD_NAMES for m in f.methods):
            issues.append(f"{f.name}: methods missing or unknown")
        if f.status != "root" and not f.derived_from:
            issues.append(f"{f.name}: derived without saying from what")
        if any(d not in names for d in f.derived_from):
            issues.append(f"{f.name}: derived from an unknown family")
    for p in ungrounded_primes():
        issues.append(f"prime '{p}' rests in no family")
    for m in METHODS:
        if any(o not in OPERATIONS for o in m.operations):
            issues.append(f"method {m.name}: unknown operation")
    used_ops = {o for m in METHODS for o in m.operations}
    for o in OPERATIONS:
        if o not in used_ops:
            issues.append(f"operation {o} used by no method")
    inverses = {l.name: l for l in LINKS}
    for l in LINKS:
        if l.symmetric and l.inverse != l.name:
            issues.append(f"link {l.name}: symmetric but inverse differs")
    if len(inverses) != len(LINKS):
        issues.append("duplicate link kind")
    return issues


_EXTRA: List[Family] = []


def add_family(new: Family) -> Tuple[Family, ...]:
    """Add a family after install without rebuilding: the inventory is just extended.

    Returns the full inventory including additions. Raises ValueError if the new
    family does not hang together with what is there.
    """
    global FAMILIES, FAMILY_NAMES
    if new.name in FAMILY_NAMES:
        raise ValueError(f"family {new.name} already exists")
    trial = FAMILIES + (new,)
    old = FAMILIES
    FAMILIES, FAMILY_NAMES = trial, tuple(f.name for f in trial)
    bad = [p for p in problems() if p.startswith(new.name + ":")]
    if bad:
        FAMILIES, FAMILY_NAMES = old, tuple(f.name for f in old)
        raise ValueError("; ".join(bad))
    _EXTRA.append(new)
    return FAMILIES
