"""Audit Agora's foundational knowledge against Sir's Unified Intelligence Directive (section 4).

Authored by Sunni (Sir) Morningstar and Cael Devo.

Every concept on the starting map is put on the directive's ladder, highest step reached:

  named                         it has words
  categorized                   it sits under a kind
  descriptively defined         it has a place on a quality dimension, or a definition by one
  relationally grounded         it is tied to at least two other concepts by links
  sensory-grounded              it has a place on a sense's dimensions (sight, shape, sound, space),
                                is one of those dimensions (pitch, hue), or is a kind whose
                                members have such a place (colour)
  computationally reconstructable  a sensory instance can be rebuilt from it with nothing seen
                                (engine/agora_grounding.py rebuild)
  reliably inferable            it supports a forward inference: a cause, a need, a capability or
                                a consequence held at 0.7 or more

Anything that only reaches "named" or "categorized" needs more foundation. The directive's
own foundation lists (section 5) are checked word by word: which map concept each word reaches
and how high it stands. Run against two maps, it shows what this stage changed:

    python tools/audit_foundations.py [--before OLD_MAP] [--out docs/unified_intelligence_audit.json]

Nothing here changes the map; it only reads it.
"""
import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from engine import agora_grounding as G  # noqa: E402
from engine.starting_map import MAP_PATH, parse  # noqa: E402

LADDER = ["needs more foundation", "named", "categorized", "descriptively defined",
          "relationally grounded", "sensory-grounded", "computationally reconstructable",
          "reliably inferable"]
INFERS = ("causes", "leads_to", "requires", "capable_of", "enables", "prevents", "needs",
          "used_for", "good_for")
SENSORY = {d for s in ("sight", "shape", "sound", "space") for d in G.SENSE_DIMS.get(s, ())}

# Section 5 of the directive, word for word where the map could hold it.
FOUNDATIONS = {
    "visual": ["colour", "hue", "saturation", "brightness", "light", "contrast", "shape",
               "geometry", "size", "distance", "position", "above", "below", "left", "right",
               "movement", "edge", "texture", "red", "green", "blue", "circle", "square",
               "triangle", "sphere", "cube"],
    "auditory": ["sound", "frequency", "pitch", "loud", "quiet", "duration", "rhythm",
                 "tempo", "harmony", "music", "noise", "silence", "note", "chord", "drum"],
    "physical": ["roll", "slide", "fall", "bounce", "break", "surface", "table", "ball",
                 "glass", "rubber", "wood", "heavy", "light"],
}


def ladder(g, c):
    """The highest step c reaches, and every step it reaches."""
    steps = []
    if g.words.get(c):
        steps.append("named")
    if g.ascend(c):
        steps.append("categorized")
    own = g.concepts[c].dims
    if own or c in g.defs:
        steps.append("descriptively defined")
    links = [e for e in g.edges(c) if e.kind != "is_a"] + \
        [e for e in g.incoming(c) if e.kind != "is_a"]
    if len({e.dst if e.src == c else e.src for e in links}) >= 2:
        steps.append("relationally grounded")
    p = G.point(g, c)
    scale = c in G.MEASURES                     # a scale: it is a sensory dimension
    kind = c in G.ROOTS and bool(G.members(g, c))   # a kind whose members are grounded
    if scale or kind:
        steps.append("sensory-grounded")
    if set(p) & SENSORY or (c in g.defs and g.defs[c][0] in SENSORY):
        steps.append("sensory-grounded")
        if G.rebuild(g, c) is not None:
            steps.append("computationally reconstructable")
    if any(e.f >= 0.7 for k in INFERS for e in g.edges(c, k)):
        steps.append("reliably inferable")
    top = max((LADDER.index(s) for s in steps), default=0)
    return LADDER[top], steps


def reach(g, word):
    """The concept a word of the directive reaches on this map, if any."""
    hits = [c for c, ws in g.words.items() if word in ws and c in g.concepts]
    if not hits:
        hits = [c for c in g.concepts if c.split("_")[0] == word]
    # the concept the word is the first name for, then the best grounded
    hits.sort(key=lambda c: (g.words.get(c, [""])[0] != word,
                             -LADDER.index(ladder(g, c)[0])))
    return hits[0] if hits else None


def audit(text):
    g, report = parse(text)
    tops = Counter()
    per = {}
    for c in g.concepts:
        top, steps = ladder(g, c)
        tops[top] += 1
        per[c] = top
    found = {}
    for area, words in FOUNDATIONS.items():
        found[area] = {}
        for w in words:
            c = reach(g, w)
            found[area][w] = {"concept": c, "top": per.get(c, "missing") if c else "missing"}
    return {"concepts": len(g.concepts), "ladder": {s: tops.get(s, 0) for s in LADDER},
            "foundations": found}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", help="an earlier starting_map.txt to compare against")
    ap.add_argument("--out", default=str(Path(HERE).parent / "docs" / "unified_intelligence_audit.json"))
    a = ap.parse_args()
    now = audit(Path(MAP_PATH).read_text(encoding="utf-8"))
    out = {"now": now}
    if a.before:
        out["before"] = audit(Path(a.before).read_text(encoding="utf-8"))
    for name in ("before", "now"):
        if name not in out:
            continue
        r = out[name]
        print(f"{name}: {r['concepts']} concepts")
        for s in LADDER:
            print(f"   {s:32s} {r['ladder'][s]}")
        for area, ws in r["foundations"].items():
            low = [w for w, v in ws.items()
                   if v["top"] in ("missing", "needs more foundation", "named", "categorized")]
            ground = sum(1 for v in ws.values() if v["top"] in LADDER[5:])
            print(f"   {area}: {ground}/{len(ws)} sensory-grounded or better; thin: {', '.join(low) or 'none'}")
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
