"""Imagination: composing a described scene from the map and reasoning about what happens.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Unified Intelligence Directive (Dec 12), section 7. "Picture a green ball rolling
across a table" is read onto the map: a ball (its shape a sphere, rubber by default),
green (a place in colour space), rolling (a way of moving that needs something round and
a surface), across (a path from one side to the other), a table (a raised surface with
edges). The scene is put together from those concepts, rebuilt as sensory instances
(engine/agora_grounding.py), and then run forward with what the map already knows:

  can it move that way?   the motion's own needs on the map (roll requires round_q, which
                          is a roundness of 0.7 or more), checked against the thing's
                          rebuilt shape. A cube does not roll; the alternatives are the
                          other ways of moving whose needs it does meet.
  what happens on the way the motion's links (roll leads_to slow_down, most of the time).
  the edge                a raised surface has an edge; edge_c leads_to fall_down.
  the fall                the same force-against-resistance reasoning the map uses for
                          "would it break if I dropped it" (engine/concept_methods.py),
                          asked of the thing or of the material it is imagined in.
  after                   something flexible that does not break bounces (bounce requires
                          flexible); otherwise it lands and stops.

"What if" changes one condition (it reached the edge, it was made of glass, it was a cube,
it was red, the table was tilted) and runs the scene again. A change that touches nothing
the outcome depends on is said to change nothing, and why: the colour is on no motion's
needs.

Imagined content stays imagined: every step says "would", carries how sure the map is,
and nothing of the scene is written to the map as fact or folded into what Agora has
seen. The scene lives in memory while it is being talked about and is then let go; only
the route the reasoning took is kept, as a pathway on the map (Sir's transient reasoning
rule: keep how it got there, not the details).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from engine import agora_grounding as G
from engine.agora_language import _gerund
from engine.convergence import is_under

SCENE = re.compile(r"^(?:can you |could you |try to |let's |lets )?(?:picture|imagine|"
                   r"think of|visualize|visualise|pretend there's|pretend there is) (.+?)[?.!]*$")
WHAT_IF = re.compile(r"^(?:and )?(?:what (?:would|will|might) happen |what happens )?"
                     r"(?:if|when) (?:it|the \w+|they) (.+?)[?.!]*$|^what if (.+?)[?.!]*$")
NEXT = re.compile(r"^(?:and )?(?:then )?what (?:would|will|might) (?:happen|it do)"
                  r"(?: next| then)?[?.!]*$|^what happens (?:next|then)[?.!]*$")
DOES = re.compile(r"^what (?:does|do|would) (?:a |an |the )?(\w+(?: \w+)?) (?:do|cause|lead to)[?.!]*$")
WHAT_IS = re.compile(r"^(?:what(?:'s| is| does)|what do you mean by|explain) (?:a |an |the )?"
                     r"([a-z]+)(?: mean)?[?.!]*$")
FAST = re.compile(r"\b(fast|faster|hard|harder|quick|quickly|speed)\b")
SLOW = re.compile(r"\b(slow|slowly|slower|gently|softly)\b")
TILT = re.compile(r"\b(tilt|tilted|tipped|slanted|sloped|slope)\b")
EDGE = re.compile(r"\b(edge|off|over the side|reached the end|end of)\b")
RECENT = 4                         # turns a scene stays in mind after it was last talked of
MOTION_SAY = {"roll": ("rolling", "roll"), "slide_m": ("sliding", "slide"),
              "bounce": ("bouncing", "bounce"), "fall_down": ("falling", "fall"),
              "tip_over": ("tipping over", "tip over")}


@dataclass
class Scene:
    figure: str                                  # the concept the figure is (ball), or ""
    shape: Optional[str] = None                  # a shape given in words (cube)
    colour: Optional[str] = None
    material: Optional[str] = None
    motion: Optional[str] = None
    path: Optional[str] = None                   # across_q, on_top, ...
    ground: Optional[str] = None
    tilted: bool = False
    speed: str = "some"                          # gentle, some, fast
    at_edge: bool = False
    turn: int = 0
    source: str = "imagined"
    said: Dict[str, str] = field(default_factory=dict)   # how the person put each word

    def figure_point(self, g) -> Dict[str, float]:
        p = G.point(g, self.figure) if self.figure else {}
        for extra in (self.shape, self.colour, self.material):
            if extra:
                p.update({k: v for k, v in G.point(g, extra).items()})
        return p


@dataclass
class Step:
    what: str                                    # the step said in words
    sure: float
    because: List[Tuple[str, str, str]] = field(default_factory=list)


class Imagination:
    """One per companion. Holds at most the scene being talked about, in memory only."""

    def __init__(self, language):
        self.L = language
        self.g = language.g
        self.scene: Optional[Scene] = None
        self.turn = 0

    # ------------------------------------------------------------------ reading a scene
    def _read(self, phrase: str) -> Optional[Scene]:
        g = self.g
        found = self.L.conv.words(phrase)
        figure = shape = colour = material = motion = path = ground = None
        said: Dict[str, str] = {}
        for w, ss in found:
            ss = [c for c in ss if c in g.concepts]
            if not ss:
                continue
            col = next((c for c in ss if is_under(g, c, "colour") and c != "colour"), None)
            shp = next((c for c in ss if is_under(g, c, "shape_c") and c != "shape_c"), None)
            mat = next((c for c in ss if is_under(g, c, "material")), None)
            mov = next((c for c in ss if is_under(g, c, "move") and c != "move"), None)
            rel = next((c for c in ss if is_under(g, c, "spatial_relation")), None)
            thing = next((c for c in ss if g.concepts[c].sort in ("thing", "place")
                          and not is_under(g, c, "material") and c not in ("referent",)), None)
            moving = motion is not None or path is not None   # after the motion: the ground
            if col and colour is None and not moving:
                colour = col
            elif mov and motion is None:
                motion = mov
            elif rel and path is None:
                path = rel
            elif thing and moving and ground is None:
                ground = thing
                said[thing] = w
            elif mat and not moving and figure is None and material is None:
                material = mat
                said[mat] = w
            elif shp and not moving and figure is None and shape is None:
                shape = shp
            elif thing and figure is None and not moving:
                figure = thing
                said[thing] = w
        if figure is None and shape is None:
            return None
        if motion is None and path is None and ground is None:
            return None                          # one thing alone: bring it to mind instead
        off = " off " in f" {phrase} "
        if off and path is None:
            path = "across_q"
        return Scene(figure or "", shape, colour, material, motion, path, ground, turn=self.turn,
                     at_edge=off, said=said)

    # ------------------------------------------------------------------ running it
    def _name(self, s: Scene) -> str:
        bits = []
        if s.colour:
            bits.append(G.colour_words(G.point(self.g, s.colour)).split()[-1])
        if s.material:
            bits.append(s.said.get(s.material) or self.L.word(s.material))
        head = (s.said.get(s.figure) or self.L.word(s.figure)) if s.figure else (
            self.L.word(s.shape) if s.shape else "thing")
        bits.append(head)
        return " ".join(bits)

    def _meets(self, s: Scene, need: str) -> Optional[bool]:
        """Does the imagined thing meet a motion's need? A quality defined by a dimension is
        checked on the thing's rebuilt point; a place (a surface) on the ground."""
        g = self.g
        if need in g.defs:
            d, op, v = g.defs[need]
            x = s.figure_point(g).get(d)
            if x is None:
                return None
            return {"<": x < v, "<=": x <= v, ">": x > v, ">=": x >= v}[op]
        if need == "surface_c":
            if s.ground is None:
                return None
            return s.ground == "surface_c" or g.holds(s.ground, "has_property", "surface_c") \
                or is_under(g, s.ground, "surface_c") or is_under(g, s.ground, "ground")
        q = s.figure_point(g)
        holder = s.material or s.figure
        if holder and g.holds(holder, "has_property", need):
            return True
        for m in ([s.material] if s.material else g.materials(holder) if holder else []):
            if g.holds(m, "has_property", need):
                return True
        return False if q else None

    def _needs(self, motion: str) -> List[Tuple[str, float]]:
        return [(e.dst, e.f) for e in self.g.edges(motion, "requires") if e.f >= 0.5]

    def _raised(self, s: Scene) -> bool:
        """A ground with an edge to fall from: a surface that is not the floor itself."""
        g = self.g
        if s.ground is None:
            return False
        if is_under(g, s.ground, "ground"):
            return False
        return bool(g.holds(s.ground, "has_property", "surface_c") or
                    any(e.src in ("edge_c",) for e in g.incoming("surface_c", "part_of")))

    def run(self, s: Scene) -> List[Step]:
        g = self.g
        name = self._name(s)
        steps: List[Step] = []
        motion = s.motion or ("roll" if s.path else None)
        if motion:
            unmet = [(n, f) for n, f in self._needs(motion) if self._meets(s, n) is False]
            if unmet:
                n, _ = unmet[0]
                shape = G.point(g, s.shape or s.figure, ("corners", "roundness", "dimension"))
                why = G.shape_words(shape) if shape and n in ("round_q",) else self.L.word(n)
                alt = [m for m in ("slide_m", "tip_over")
                       if m != motion and all(self._meets(s, x) is not False
                                              for x, _ in self._needs(m))]
                said = MOTION_SAY.get(motion, (self.L.word(motion),) * 2)
                other = " or ".join(MOTION_SAY.get(m, (self.L.word(m),) * 2)[1] for m in alt)
                steps.append(Step(f"a {name} has {why}, so it wouldn't {said[1]}"
                                  + (f"; pushed, it would {other} instead" if other else ""),
                                  0.75, [(motion, "requires", n)]))
                motion = alt[0] if alt else None
                if motion is None:
                    return steps
            ing = MOTION_SAY.get(motion, (self.L.word(motion),))[0]
            where = f" across the {(s.said.get(s.ground) or self.L.word(s.ground))}" if s.ground and s.path == "across_q" \
                else (f" on the {(s.said.get(s.ground) or self.L.word(s.ground))}" if s.ground else "")
            if s.tilted:
                steps.append(Step(f"with the {(s.said.get(s.ground) or self.L.word(s.ground)) if s.ground else 'surface'} "
                                  f"tilted, the {name} would pick up speed going downhill "
                                  f"instead of slowing down", 0.7, [("fall_down", "requires", "height")]))
            else:
                slows = next((e for e in g.edges(motion, "leads_to") if e.dst == "slow_down"), None)
                if slows and s.speed != "fast" and not s.at_edge:
                    steps.append(Step(f"the {name} would go {ing}{where} and slow down as it "
                                      f"goes", slows.f, [(motion, "leads_to", "slow_down")]))
                else:
                    steps.append(Step(f"the {name} would go {ing}{where}", 0.7, []))
        if not self._raised(s):
            if motion and s.ground is not None:
                steps.append(Step("on the floor there's no edge to fall from, so it would "
                                  "come to a stop", 0.65, [("ground", "is", "lowest")]))
            return steps
        edge = next((e for e in g.edges("edge_c", "leads_to") if e.dst == "fall_down"), None)
        reach = s.at_edge or s.tilted or s.speed == "fast"
        if not reach:
            steps.append(Step(f"if it was going fast enough to reach the edge, it would fall "
                              f"off; slow enough, and it would stop on the "
                              f"{(s.said.get(s.ground) or self.L.word(s.ground))}", 0.55,
                              [("edge_c", "leads_to", "fall_down")]))
            return steps
        steps.append(Step(f"at the edge there's nothing under it, so it would fall off the "
                          f"{(s.said.get(s.ground) or self.L.word(s.ground))}", edge.f if edge else 0.7,
                          [("edge_c", "leads_to", "fall_down")]))
        holder = s.material or s.figure or s.shape
        m = self.L._breaks(holder, "fall_down") if holder else None
        if m is not None and m.yes is not None:
            if m.yes:
                stuff = self.L.word(s.material) if s.material else ""
                steps.append(Step(f"it would hit the floor, and a fall like that is too much for "
                                  f"{stuff or 'it'}, so it would break", m.strength, m.reasons))
                return steps
            flexible = self._meets(s, "flexible")
            if flexible:
                steps.append(Step("it would hit the floor and bounce, since it's flexible, then "
                                  "roll away", m.strength, [("bounce", "requires", "flexible")]))
            else:
                steps.append(Step("it would hit the floor and stay in one piece", m.strength,
                                  m.reasons))
        else:
            steps.append(Step("it would land on the floor; I can't tell if it would break",
                              0.4, []))
        return steps

    # ------------------------------------------------------------------ saying it
    def _say(self, s: Scene, steps: List[Step], opening: str) -> str:
        if not steps:
            return opening
        body = steps[0].what
        rest = [st.what for st in steps[1:]]
        text = body[0].upper() + body[1:] + "."
        if rest:
            joined = ". Then ".join(r[0].upper() + r[1:] if i == 0 else r for i, r in enumerate(rest))
            text += " " + joined[0].upper() + joined[1:] + "."
        sure = min(st.sure for st in steps)
        hedge = "" if sure >= 0.7 else " That's my best guess; I haven't seen it happen."
        return (opening + " " + text + hedge).strip()

    def _picture(self, s: Scene) -> str:
        g = self.g
        bits = []
        if s.colour:
            bits.append(G.colour_words(G.point(g, s.colour)))
        shape = G.point(g, s.shape or s.figure, ("corners", "roundness", "dimension", "elongation"))
        line = f"I'm picturing it, not remembering it: a {self._name(s)}"
        if bits:
            line += f", {bits[0]}"
        if shape:
            line += f", {G.shape_words(shape)}"
        return line + "."

    # ------------------------------------------------------------------ talk
    def answer(self, low: str) -> Optional[str]:
        self.turn += 1
        m = SCENE.match(low)
        if m:
            s = self._read(m.group(1))
            if s is None:
                return None
            self.scene = s
            steps = self.run(s)
            self.g.record_pathway(("imagine",) + tuple(k for st in steps for _, k, _ in st.because[:1]))
            return self._say(s, steps, self._picture(s))
        s = self.scene
        if s is not None and self.turn - s.turn > RECENT:
            s = self.scene = None
        if s is not None:
            # a scene in mind: what happens next in it, or a change to it
            if NEXT.match(low):
                s.turn = self.turn
                s2 = Scene(**{**s.__dict__, "at_edge": True})
                self.scene = s2
                return self._say(s2, self.run(s2)[-2:], "")
            m = WHAT_IF.match(low)
            if m:
                said = self._what_if(s, (m.group(1) or m.group(2) or "").strip())
                if said:
                    return said
        # with or without a scene: a scale asked about, or what an event leads to
        m = WHAT_IS.match(low)
        if m:
            for w, ss in self.L.conv.words(m.group(1)):
                c = next((c for c in ss if c in G.MEASURES), None)
                said = G.explain_scale(self.g, c, self.L.word, self.L.np, w) if c else None
                if said:
                    self.g.record_pathway(("scale", c))
                    return said
        m = WHAT_IF.match(low) or DOES.match(low)
        if not m:
            return None
        return self._follows(next(x for x in m.groups() if x), noun=m.re is DOES)

    # ------------------------------------------------------------------
    # What follows from an event, with no scene in mind: the same cause and
    # consequence links the scenes run on, read forward from what was named.
    # ------------------------------------------------------------------
    def follow(self, c: str, depth: int = 2) -> List[Tuple[str, str, str, float]]:
        """The chain of what an event causes or leads to, strongest first."""
        g, chain, seen = self.g, [], {c}
        frontier = [(c, 1.0)]
        for _ in range(depth):
            nxt = []
            for node, sure in frontier:
                for e in sorted(g.edges(node, "causes") + g.edges(node, "leads_to"),
                                key=lambda e: -e.f):
                    if sure * e.f < 0.5 or e.dst in seen or e.dst not in g.concepts:
                        continue
                    seen.add(e.dst)
                    chain.append((node, e.kind, e.dst, sure * e.f))
                    nxt.append((e.dst, sure * e.f))
            frontier = nxt
        return chain

    def _follows(self, phrase: str, noun: bool = False) -> Optional[str]:
        g = self.g
        for w, ss in self.L.conv.words(phrase):
            # The concept this is the first word for comes before one it is only
            # another word for ('fire' is a fire before it is burning).
            ss = sorted((c for c in ss if c in g.concepts), key=lambda c: self.L.word(c) != w)
            c = next((c for c in ss if g.concepts[c].sort in ("event", "act", "thing")), None)
            chain = self.follow(c) if c else []
            if not chain:
                continue
            g.record_pathway(("follows", c) + tuple(r for _, r, _, _ in chain))
            quals, goes = [], []
            for src, rel, dst, sure in chain[:3]:
                word = self.L.word(dst)
                if g.concepts[dst].sort == "quality":
                    quals.append(word)
                elif g.concepts[dst].sort in ("event", "act"):
                    goes.append(_gerund(word))
                else:
                    goes.append(self.L.np(dst))
            if noun:                            # 'what does fire do': it is the subject
                parts = []
                if quals:
                    parts.append("make things " + " and ".join(quals))
                if goes:
                    parts.append("lead to " + " and ".join(goes))
                word = self.L.word(c)
                text = f"{word} can " + ", and ".join(parts) + "."
            else:
                parts = []
                if quals:
                    parts.append("things would get " + " and ".join(quals))
                if goes:
                    parts.append(("that" if parts else "it") + " could lead to " + " and ".join(goes))
                sort = g.concepts[c].sort
                text = (f"If it {w}, " if sort == "event" else
                        f"When you {w}, " if sort == "act" else f"With {self.L.np(c)} around, ")
                text += ", and ".join(parts) + "."
            if min(x[3] for x in chain[:3]) < 0.7:
                text += " That's from what I know, not something I've seen."
            return text[0].upper() + text[1:]
        return None

    def _what_if(self, s: Scene, change: str) -> Optional[str]:
        g = self.g
        new = Scene(**s.__dict__)
        new.turn = s.turn = self.turn
        found = [(w, [c for c in ss if c in g.concepts]) for w, ss in self.L.conv.words(change)]
        said = []
        touched = False
        for w, ss in found:
            col = next((c for c in ss if is_under(g, c, "colour") and c != "colour"), None)
            mat = next((c for c in ss if is_under(g, c, "material")), None)
            shp = next((c for c in ss if is_under(g, c, "shape_c") and c != "shape_c"), None)
            if col:
                new.colour = col
                said.append("colour")
            elif mat:
                new.material, touched = mat, True
                new.said = {k: v for k, v in s.said.items() if k != s.material}
            elif shp:
                new.shape, touched = shp, True
                new.figure = "" if not s.figure or G.point(g, s.figure, ("corners",)) else s.figure
            else:
                # another thing in the figure's place ('what if it was a ball')
                thing = next((c for c in ss if g.concepts[c].sort == "thing"
                              and g.dim(c, "size") is not None
                              and c not in (s.ground, s.figure)), None)
                if thing:
                    new.figure, new.shape, touched = thing, None, True
                    new.said = {k: v for k, v in s.said.items() if k not in (s.figure, s.shape)}
                    new.said[thing] = w
        if TILT.search(change):
            new.tilted, touched = True, True
        if FAST.search(change):
            new.speed, touched = "fast", True
        elif SLOW.search(change):
            new.speed, touched = "gentle", True
        if EDGE.search(change):
            new.at_edge, touched = True, True
        if said and not touched:
            # a change no step depends on: nothing the motion needs is a colour
            needs = {n for n, _ in self._needs(s.motion)} if s.motion else set()
            dims = {g.defs[n][0] for n in needs if n in g.defs}
            if not dims & set(G.COLOUR_DIMS):
                self.scene = new
                hue = G.colour_words(G.point(g, new.colour)).split()[-1]
                going = MOTION_SAY.get(s.motion, ("moving",))[0] if s.motion else "moving"
                shape_need = next((n for n in needs if n in g.defs
                                   and g.defs[n][0] in ("roundness", "corners")), None)
                if shape_need:
                    why = f"{going} needs it to be {self.L.word(shape_need).replace('_', ' ')}, not any colour"
                else:
                    why = f"{going} doesn't depend on colour"
                return f"Nothing would change. Being {hue} doesn't change how it moves; {why}."
        if not touched and not said:
            return None
        self.scene = new
        steps = self.run(new)
        if new.at_edge and not s.at_edge:
            steps = [st for st in steps if "edge" in st.what or "floor" in st.what] or steps
        return self._say(new, steps, "")
