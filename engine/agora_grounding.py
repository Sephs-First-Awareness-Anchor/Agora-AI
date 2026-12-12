"""Grounding: rebuilding, recognising and comparing what a concept is like, for every sense.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Unified Intelligence Directive (Dec 12), sections 3, 5, 6, 8 and 14. Agora's map
places colours, shapes, spatial relations, sounds and things on quality dimensions
(engine/data/starting_map.txt): a colour on hue, saturation and value; a shape on its
corners, roundness, dimension and elongation; a sound on loudness, pitch, pace and tone;
a relation on a direction. This module holds the few operations every competency shares
on those dimensions, so a method improved for one sense is improved for all of them:

  point        where a concept sits: its dimensions, its own or taken from its kinds,
               its materials and the qualities it has (a ball is round because it has
               the shape of a sphere; grass is green).
  distance     how far apart two points are, on whatever dimensions they share. Hue is a
               circle, so red and purple are neighbours. Counts (corners) are scaled.
  differences  where two points differ most: the differentiation step.
  recognise    the nearest concept under a kind to a point: a seen colour to a colour on
               the map, a heard sound to a kind of sound, two positions to a relation.
               Perception reaches the map through this (concepts from the senses).
  rebuild      the other direction: a concept becomes a temporary sensory instance,
               worked out from its dimensions when it is needed and let go after (the
               colour's red, green and blue; the circle's outline; the note's vibrations
               a second and the waveform it would make). Nothing rebuilt is stored.
  describe     an instance in words, from its dimensions (the grammar is the scripted
               part, as Sir allowed for Agora; what is said comes from the instance).

The instance carries where it came from (rebuilt from the map, remembered from what was
sensed, or imagined) and how sure it is, so an imagined green is never taken for a seen
one. Experience refines the map's points (refine): a colour Agora has seen many times
moves its prototype toward what it actually saw, weighted against what it was born with.

Research behind it: conceptual spaces (Gardenfors 2000) for concepts as regions on
quality dimensions; the HSV colour model (Smith 1978) and the colour circle; prototype
theory (Rosch 1975) for recognising by nearest prototype; perceptual symbols (Barsalou
1999) for re-enacting a sensory instance from a concept instead of storing one; the
equal-tempered scale (A4 = 440 vibrations a second) for notes; the isoperimetric ratio
(4 pi A / P squared) for how compact a shape is; Valdez and Mehrabian (1994) for how a
colour's brightness and saturation bear on how pleasant and how stirring it feels.
"""
from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from engine.concept_graph import ConceptGraph


@dataclass(frozen=True)
class Dim:
    sense: str                 # sight, shape, sound, space, body
    scale: float = 1.0         # a count is divided by this before comparing
    circular: bool = False     # hue: 0 and 1 are the same place
    low: str = ""
    high: str = ""


SPACE: Dict[str, Dim] = {
    "hue": Dim("sight", circular=True),
    "sat": Dim("sight", low="greyish", high="vivid"),
    "value": Dim("sight", low="dark", high="light"),
    "lightness": Dim("sight", low="dark", high="light"),
    "corners": Dim("shape", scale=8.0, low="no corners", high="many corners"),
    "roundness": Dim("shape", low="straight-edged", high="round"),
    "dimension": Dim("shape", scale=3.0, low="flat", high="solid"),
    "elongation": Dim("shape", low="even all round", high="long and narrow"),
    "size": Dim("body", low="small", high="big"),
    "weight": Dim("body", low="light", high="heavy"),
    "loudness": Dim("sound", low="soft", high="loud"),
    "pitch": Dim("sound", low="low", high="high"),
    "pace": Dim("sound", low="slow", high="fast"),
    "tone": Dim("sound", low="without clear notes", high="with clear notes"),
    "dx": Dim("space", scale=2.0), "dy": Dim("space", scale=2.0), "dz": Dim("space", scale=2.0),
}
SENSE_DIMS = {s: tuple(d for d, v in SPACE.items() if v.sense == s)
              for s in ("sight", "shape", "sound", "space", "body")}
# the kinds on the map whose members are told apart on each sense's dimensions
ROOTS = {"colour": "sight", "shape_c": "shape", "sound_c": "sound", "spatial_relation": "space"}
COLOUR_DIMS = ("hue", "sat", "value")
EAR_TOP = 4000.0               # the ear's pitch scale: 0..1 is 0..4000 vibrations a second
NOTE_NAMES = ["C", "C sharp", "D", "D sharp", "E", "F", "F sharp", "G", "G sharp", "A",
              "A sharp", "B"]
BORN_WEIGHT = 4.0              # looks of evidence behind a point Agora was born with


# ---------------------------------------------------------------------- where it sits
def point(g: ConceptGraph, c: str, dims: Optional[Iterable[str]] = None) -> Dict[str, float]:
    """c's place on the quality dimensions (its own, or from its kinds, materials and the
    qualities it has)."""
    out: Dict[str, float] = {}
    if c not in g.concepts:
        return out
    for d in (dims or SPACE):
        v = g.dim(c, d)
        if v is not None:
            out[d] = float(v)
    return out


def sense_of(g: ConceptGraph, c: str) -> Optional[str]:
    """Which sense a concept is told apart by: sight for a colour, sound for a sound."""
    if c not in g.concepts:
        return None
    up = [c] + g.ascend(c)
    for root, sense in ROOTS.items():
        if root in up:
            return sense
    return None


def _gap(d: str, a: float, b: float) -> float:
    spec = SPACE.get(d, Dim("other"))
    x = abs(a - b) / spec.scale
    if spec.circular:
        x = min(x, 1.0 - x) * 2.0      # half way round the wheel is as far as it gets
    return min(1.0, x)


def distance(a: Dict[str, float], b: Dict[str, float],
             dims: Optional[Iterable[str]] = None) -> Optional[float]:
    """Root-mean-square gap on the dimensions both have (None when they share none).
    A colour with no saturation has no hue that matters: grey is as near red as blue."""
    shared = [d for d in (dims or a.keys()) if d in a and d in b]
    if not shared:
        return None
    total = 0.0
    for d in shared:
        gap = _gap(d, a[d], b[d])
        if d == "hue":
            gap *= min(a.get("sat", 1.0), b.get("sat", 1.0))
        total += gap * gap
    return math.sqrt(total / len(shared))


def differences(a: Dict[str, float], b: Dict[str, float]) -> List[Tuple[str, float]]:
    """Where b differs from a, biggest first: (dimension, b minus a, as a share of the
    dimension's range; hue as the shorter way round the wheel)."""
    out = []
    for d in a:
        if d not in b:
            continue
        spec = SPACE.get(d, Dim("other"))
        delta = (b[d] - a[d]) / spec.scale
        if spec.circular:
            delta = (delta + 0.5) % 1.0 - 0.5
            delta *= min(a.get("sat", 1.0), b.get("sat", 1.0)) * 2.0
        if abs(delta) >= 0.05:
            out.append((d, delta))
    return sorted(out, key=lambda x: -abs(x[1]))


def members(g: ConceptGraph, root: str) -> List[str]:
    """The concepts under a kind that sit somewhere on its sense's dimensions."""
    sense = ROOTS.get(root)
    dims = SENSE_DIMS.get(sense, ()) if sense else ()
    out = []
    for c in g.descend(root):
        if c.startswith(("like:",)):
            continue
        if any(d in g.concepts[c].dims for d in dims) or (dims and point(g, c, dims)
                                                          and c not in g.defs):
            out.append(c)
    return out


def recognise(g: ConceptGraph, x: Dict[str, float], root: str,
              k: int = 3) -> List[Tuple[str, float]]:
    """The concepts under root nearest to a point, nearest first (prototype matching)."""
    sense = ROOTS.get(root)
    dims = SENSE_DIMS.get(sense) if sense else None
    found = []
    for c in members(g, root):
        d = distance(x, point(g, c, dims), dims)
        if d is not None:
            found.append((c, round(d, 4)))
    return sorted(found, key=lambda t: t[1])[:k]


def neighbours(g: ConceptGraph, c: str, k: int = 2) -> List[Tuple[str, float]]:
    """The concepts nearest c among the members of its own kind."""
    sense = sense_of(g, c)
    root = next((r for r, s in ROOTS.items() if s == sense), None)
    if root is None:
        return []
    near = recognise(g, point(g, c, SENSE_DIMS[sense]), root, k + 1)
    return [(n, d) for n, d in near if n != c][:k]


# The map concepts that name a scale, the dimension each is, and the kind whose members
# sit on it. "between" scales are read across two things, not of one.
MEASURES: Dict[str, Tuple[str, Optional[str], bool]] = {
    "hue_d": ("hue", "colour", False), "saturation_d": ("sat", "colour", False),
    "brightness_d": ("value", "colour", False), "contrast_d": ("value", "colour", True),
    "roundness_d": ("roundness", "shape_c", False), "pitch_q": ("pitch", "sound_c", False),
    "loudness_q": ("loudness", "sound_c", False), "rhythm_q": ("pace", "sound_c", False),
    "size_q": ("size", None, False),
}
KIND_WORD = {"colour": "colour", "shape_c": "shape", "sound_c": "sound", None: "thing"}


def explain_scale(g: ConceptGraph, c: str, word, np=None, said: str = "") -> Optional[str]:
    """What a scale is, said from the map: its two ends and which members sit at each.
    word(concept) gives the concept's own word, np(concept) it with an article; said is
    the person's own word for the scale."""
    if c not in MEASURES:
        return None
    d, root, between = MEASURES[c]
    name = (said or word(c)).capitalize()
    if np is not None and root in (None, "shape_c"):
        word = np
    pool = members(g, root) if root else [x for x in g.concepts
                                           if d in g.concepts[x].dims and g.concepts[x].sort == "thing"]
    pool = [x for x in pool if x not in g.defs and point(g, x, (d,))
            and not (root == "sound_c" and d != "loudness" and not g.dim(x, "loudness"))]
    if d == "hue":
        ring = sorted((x for x in pool if point(g, x).get("sat", 0) >= 0.3
                       and point(g, x).get("value", 1) >= 0.5), key=lambda x: g.dim(x, d))
        order = []
        for x in ring:
            w = word(x)
            if w not in order:
                order.append(w)
        if not order:
            return None
        return (f"{name} is where a colour sits round the colour wheel: "
                f"{', '.join(order)} and back to {order[0]}.")
    dim = SPACE[d]
    if not pool:
        return None
    low = min(pool, key=lambda x: g.dim(x, d))
    high = max(pool, key=lambda x: g.dim(x, d))
    if between:
        return (f"{name} is how far apart two {KIND_WORD[root]}s are from {dim.low} to "
                f"{dim.high}; {word(low)} and {word(high)} are about as far apart as it gets.")
    text = (f"{name} is how {dim.low} or {dim.high} a {KIND_WORD[root]} is. "
            f"{word(low).capitalize()} sits at the {dim.low} end and {word(high)} at the "
            f"{dim.high} end")
    if d == "pitch":
        text += (f", from about {round(g.dim(low, d) * EAR_TOP)} to "
                 f"{round(g.dim(high, d) * EAR_TOP)} vibrations a second")
    return text + "."


def wheel_neighbours(g: ConceptGraph, c: str) -> List[str]:
    """The colours on either side of c round the hue wheel (red sits between pink and
    orange), among the colours that have a hue at all."""
    p = point(g, c, COLOUR_DIMS)
    if p.get("sat", 0.0) < 0.3 or "hue" not in p:
        return []
    below = above = None
    for m in members(g, "colour"):
        q = point(g, m, COLOUR_DIMS)
        if m == c or q.get("sat", 0.0) < 0.3 or "hue" not in q:
            continue
        d = (q["hue"] - p["hue"] + 0.5) % 1.0 - 0.5
        if d > 0 and (above is None or d < above[1]):
            above = (m, d)
        if d < 0 and (below is None or d > below[1]):
            below = (m, d)
    return [x[0] for x in (below, above) if x]


# ---------------------------------------------------------------------- colour
def colour_point(rgb: Tuple[float, float, float]) -> Dict[str, float]:
    """Red, green and blue (0..1) -> the map's colour dimensions."""
    h, s, v = colorsys.rgb_to_hsv(*[max(0.0, min(1.0, x)) for x in rgb])
    return {"hue": round(h, 4), "sat": round(s, 4), "value": round(v, 4)}


def colour_rgb(p: Dict[str, float]) -> Tuple[float, float, float]:
    r, gr, b = colorsys.hsv_to_rgb(p.get("hue", 0.0) % 1.0, p.get("sat", 0.0), p.get("value", 0.5))
    return round(r, 4), round(gr, 4), round(b, 4)


def warmth(p: Dict[str, float]) -> float:
    """How warm a colour is, worked out from its hue (orange warmest, blue coolest) and
    weighed by how much colour it has: 0 cool .. 1 warm, 0.5 for a grey."""
    if "hue" not in p:
        return 0.5
    w = 0.5 + 0.5 * math.cos(2 * math.pi * (p["hue"] - 0.08))
    return round(0.5 + (w - 0.5) * p.get("sat", 1.0), 4)


def colour_feel(p: Dict[str, float]) -> Dict[str, float]:
    """How pleasant and how stirring a colour tends to feel to people, from its brightness
    and saturation (Valdez and Mehrabian 1994: pleasure .69 B + .22 S, arousal -.31 B +
    .60 S), rescaled to 0..1."""
    b, s = p.get("value", 0.5), p.get("sat", 0.0)
    pleasure = 0.69 * b + 0.22 * s
    arousal = -0.31 * b + 0.60 * s + 0.31
    return {"pleasure": round(pleasure / 0.91, 4), "arousal": round(arousal / 0.91, 4)}


# ---------------------------------------------------------------------- shape
def outline(p: Dict[str, float], n: int = 24) -> List[Tuple[float, float]]:
    """A flat outline of the shape (or a solid's face), worked out from corners,
    roundness and elongation: a regular polygon with that many corners, or an ellipse."""
    corners = int(round(p.get("corners", 0)))
    stretch = 1.0 + 1.5 * p.get("elongation", 0.0)
    dim = p.get("dimension", 2)
    if dim >= 3:
        corners = {8: 4, 5: 3, 1: 0}.get(corners, corners)  # a cube's face, a pyramid's side
    if dim <= 1:
        return [(-stretch, 0.0), (stretch, 0.0)]
    if corners >= 3 and p.get("roundness", 0.0) < 0.5:
        step = 2 * math.pi / corners
        start = math.pi / 2 if corners % 2 else math.pi / corners
        pts = [(math.cos(start + i * step), math.sin(start + i * step)) for i in range(corners)]
        xs = [x for x, _ in pts]
        span = (max(xs) - min(xs)) or 1.0
        return [(round(x * stretch * 2 / span, 4), round(y * 2 / span, 4)) for x, y in pts]
    return [(round(stretch * math.cos(2 * math.pi * i / n), 4),
             round(math.sin(2 * math.pi * i / n), 4)) for i in range(n)]


def measure(pts: List[Tuple[float, float]]) -> Dict[str, float]:
    """Area, perimeter and how compact an outline is (1 for a circle)."""
    if len(pts) < 3:
        return {"area": 0.0, "perimeter": 0.0, "compact": 0.0}
    area = 0.5 * abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1])))
    per = sum(math.dist(a, b) for a, b in zip(pts, pts[1:] + pts[:1]))
    return {"area": round(area, 4), "perimeter": round(per, 4),
            "compact": round(4 * math.pi * area / (per * per), 4) if per else 0.0}


def rolls(p: Dict[str, float]) -> bool:
    """Would a thing of this shape roll? Worked out, not looked up: a round outline with
    no corners to stop on."""
    return p.get("roundness", 0.0) >= 0.5 and p.get("corners", 0) <= 1


# ---------------------------------------------------------------------- sound
def frequency(p: Dict[str, float]) -> float:
    return round(p.get("pitch", 0.0) * EAR_TOP, 1)


def note_of(hz: float) -> Tuple[str, int]:
    """The nearest equal-tempered note and its octave (A4 = 440)."""
    if hz <= 0:
        return "", 0
    k = round(12 * math.log2(hz / 440.0)) + 57            # semitones above C0
    return NOTE_NAMES[k % 12], k // 12


def beats_per_minute(p: Dict[str, float]) -> int:
    return int(round(40 + 160 * p.get("pace", 0.0)))


def waveform(p: Dict[str, float], samples: int = 64, rate: int = 8000) -> List[float]:
    """A short stretch of the sound, made when it is needed and never kept: a tone with
    clear notes is its frequency and a few whole-number harmonics; a sound without notes
    has partials that do not line up. Loudness scales it."""
    hz = max(20.0, frequency(p) or 220.0)
    tone, amp = p.get("tone", 0.5), p.get("loudness", 0.5)
    partials = [(1.0, 1.0), (2.0, 0.5 * tone), (3.0, 0.3 * tone),
                (2.37, 0.6 * (1 - tone)), (3.91, 0.5 * (1 - tone))]
    norm = sum(a for _, a in partials) or 1.0
    return [round(amp * sum(a * math.sin(2 * math.pi * hz * m * i / rate)
                            for m, a in partials) / norm, 4) for i in range(samples)]


# ---------------------------------------------------------------------- an instance
@dataclass
class Instance:
    """A temporary sensory instance of a concept: what it would look or sound like."""
    concept: str
    sense: str
    dims: Dict[str, float]
    source: str = "rebuilt"            # rebuilt (from the map), remembered (from what was
    #                                    sensed), imagined (made up in a scene)
    sure: float = 0.6
    made: Dict[str, object] = field(default_factory=dict)   # the worked-out rendering

    @property
    def imagined(self) -> bool:
        return self.source == "imagined"


def rebuild(g: ConceptGraph, c: str, remembered: Optional[Dict[str, float]] = None,
            source: str = "rebuilt") -> Optional[Instance]:
    """c as a sensory instance, worked out from its place on the map (or from what was
    sensed of it, when there is a gist). None when the map has no place for it."""
    sense = sense_of(g, c)
    p = point(g, c)
    if remembered:
        if {"red", "green", "blue"} <= set(remembered):
            p.update(colour_point((remembered["red"], remembered["green"], remembered["blue"])))
        for d in ("loudness", "pitch", "pace", "tone", "lightness"):
            if d in remembered:
                p[d] = remembered[d]
        source = "remembered"
    if sense is None:
        # a thing: whatever it has of colour, shape, body and sound together
        sense = "thing"
    if not p:
        return None
    inst = Instance(c, sense, p, source, 0.8 if source == "remembered" else 0.6)
    if any(d in p for d in COLOUR_DIMS) and "value" in p:
        rgb = colour_rgb(p)
        inst.made["rgb"] = rgb
        inst.made["warmth"] = warmth(p)
        inst.made["feel"] = colour_feel(p)
    if "corners" in p or "roundness" in p:
        pts = outline(p)
        inst.made["outline"] = pts
        inst.made.update(measure(pts))
        inst.made["rolls"] = rolls(p)
    if "pitch" in p or "loudness" in p:
        hz = frequency(p)
        if hz:
            inst.made["hz"] = hz
            inst.made["note"] = note_of(hz)
        if "pace" in p:
            inst.made["bpm"] = beats_per_minute(p)
    return inst


def refine(g: ConceptGraph, c: str, seen: Dict[str, float], n: int,
           born: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """Experience refining a concept: its point moves toward what was sensed, the more
    the more often it was sensed, weighed against the point it was born with. Returns the
    new values (the caller writes them through the journal)."""
    born = born or {}
    out = {}
    for d, v in seen.items():
        b = born.get(d)
        if b is None:
            out[d] = round(v, 4)
            continue
        if SPACE.get(d, Dim("other")).circular:
            v = b + ((v - b + 0.5) % 1.0 - 0.5)       # the shorter way round the wheel
            out[d] = round(((BORN_WEIGHT * b + n * v) / (BORN_WEIGHT + n)) % 1.0, 4)
        else:
            out[d] = round((BORN_WEIGHT * b + n * v) / (BORN_WEIGHT + n), 4)
    return out


# ---------------------------------------------------------------------- relations
def relation(a: Tuple[float, float, float], b: Tuple[float, float, float],
             g: ConceptGraph) -> List[Tuple[str, float]]:
    """Where a is from b, read off their positions (x right, y up, z away): the spatial
    relations on the map whose direction matches, best first."""
    v = [a[i] - b[i] for i in range(3)]
    size = math.sqrt(sum(x * x for x in v)) or 1.0
    v = [x / size for x in v]
    out = []
    for c in members(g, "spatial_relation"):
        p = point(g, c, ("dx", "dy", "dz"))
        if not p:
            continue
        w = [p.get("dx", 0.0), p.get("dy", 0.0), p.get("dz", 0.0)]
        n = math.sqrt(sum(x * x for x in w)) or 1.0
        cos = sum(x * y / n for x, y in zip(v, w))
        if cos > 0.5:
            out.append((c, round(cos, 3)))
    return sorted(out, key=lambda t: -t[1])


def place(rel: str, ground: Tuple[float, float, float], g: ConceptGraph,
          gap: float = 1.0) -> Tuple[float, float, float]:
    """Lay a scene out from a relation: where something stands that is rel the ground."""
    p = point(g, rel, ("dx", "dy", "dz"))
    return (ground[0] + gap * p.get("dx", 0.0), ground[1] + gap * p.get("dy", 0.0),
            ground[2] + gap * p.get("dz", 0.0))


# ---------------------------------------------------------------------- in words
def plural(g: ConceptGraph, c: str) -> str:
    """How several of c are said, from the map's own words for it: bananas, leaves;
    grass and sunshine stay as they are."""
    ws = [w for w in g.words.get(c, []) if " " not in w or w.startswith(("an ", "a "))]
    first = (ws[0] if ws else c.split("_")[0])
    first = first[3:] if first.startswith("an ") else first[2:] if first.startswith("a ") else first
    for w in ws[1:]:
        if w in (first + "s", first + "es") or (first.endswith(("f", "fe")) and w.endswith("ves")):
            return w
    return first


HUE_WORDS = [(0.03, "red"), (0.11, "orange"), (0.19, "yellow"), (0.45, "green"),
             (0.55, "teal"), (0.72, "blue"), (0.85, "purple"), (0.96, "pink"), (1.01, "red")]


def colour_words(p: Dict[str, float]) -> str:
    """'a light, vivid green', from the point itself."""
    v, s = p.get("value", 0.5), p.get("sat", 0.0)
    if s < 0.12:
        base = "white" if v >= 0.9 else "black" if v <= 0.15 else (
            "light grey" if v >= 0.65 else "dark grey" if v <= 0.35 else "grey")
        return base
    h = p.get("hue", 0.0) % 1.0
    name = next(w for top, w in HUE_WORDS if h < top)
    bits = []
    if v >= 0.85 and s < 0.5:
        bits.append("soft")
    elif v <= 0.45:
        bits.append("dark")
    elif v >= 0.85:
        bits.append("bright")
    bits.append("vivid" if s >= 0.75 else "muted" if s < 0.45 else "")
    lead = ", ".join(b for b in bits if b)
    return f"{lead} {name}".strip()


def shape_words(p: Dict[str, float]) -> str:
    corners = int(round(p.get("corners", 0)))
    solid = p.get("dimension", 2) >= 3
    if p.get("dimension", 2) <= 1:
        return "a straight line, with length but no width"
    if corners == 0 and p.get("roundness", 0) >= 0.9:
        return ("round all over, with no corners or edges, the same from every side"
                if solid else "round all the way, with no corners, every point the same "
                              "distance from the middle")
    if corners == 0:
        return ("round across and straight along its length" if solid
                else "round but stretched, longer one way than the other")
    sides = "straight sides" if not solid else "flat faces"
    stretch = ", longer one way" if p.get("elongation", 0) >= 0.3 else ""
    return f"{corners} corners and {sides}{stretch}"


def sound_words(p: Dict[str, float]) -> str:
    bits = []
    for d in ("loudness", "pitch", "pace"):
        if d in p:
            v = p[d]
            spec = SPACE[d]
            if v >= 0.55:
                bits.append(spec.high)
            elif v <= 0.2:
                bits.append(spec.low)
    head = " and ".join(bits) if bits else "middling"
    tail = ""
    if "tone" in p:
        tail = (", with clear notes" if p["tone"] >= 0.6 else
                ", without clear notes" if p["tone"] <= 0.25 else "")
    return head + tail


def describe(inst: Instance, g: Optional[ConceptGraph] = None) -> str:
    """The instance in plain words, read off its own dimensions and what was worked out."""
    p, m = inst.dims, inst.made
    parts = []
    if "rgb" in m and (inst.sense in ("sight", "thing")):
        parts.append(colour_words(p))
    if "outline" in m and inst.sense in ("shape", "thing"):
        parts.append(shape_words(p))
    if inst.sense == "sound":
        said = sound_words(p)
        hz = m.get("hz")
        if hz and p.get("tone", 0) >= 0.5:
            name, octave = m.get("note", ("", 0))
            said += f", around {int(hz)} vibrations a second, near the note {name}"
        parts.append(said)
    return "; ".join(x for x in parts if x)
