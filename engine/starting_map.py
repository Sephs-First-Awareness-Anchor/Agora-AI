"""Agora's starting map: read engine/data/starting_map.txt into one concept graph.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Stage 3 of the Foundational Intelligence Architecture. The map Agora is born with:
concepts placed in the families of engine/foundations.py, linked by the inventory's link
kinds, placed on quality dimensions, with the words that name them. It is written in our
own words; outside frameworks guided the distinctions, none of their data is copied.

Each authored link counts as AUTHORED looks of evidence, so a starting fact is firm but
can still be outweighed by what Agora later sees for itself.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from engine.concept_graph import LINK_INFO, ConceptGraph
from engine.foundations import FAMILY_NAMES

MAP_PATH = Path(__file__).resolve().parent / "data" / "starting_map.txt"
AUTHORED = 4.0          # looks of evidence behind each authored link

_HEAD = re.compile(r"^(?P<name>[a-z_][a-z0-9_]*)\s*(?:\{(?P<fams>[^}]*)\})?\s*(?:<\s*(?P<parents>.*))?$")
_DEF = re.compile(r"^def\s+(?P<q>[a-z_]+)\s*:\s*(?P<d>[a-z_]+)\s*(?P<op><=|>=|<|>)\s*(?P<v>[0-9.]+)\s*$")
_LINK = re.compile(r"^(?P<neg>!)?(?P<kind>[a-z_]+)\s+(?P<dst>[a-z_][a-z0-9_]*)"
                   r"(?:\s+~(?P<f>[0-9.]+))?(?:\s+@(?P<cond>[a-z_]+))?$")


class MapError(ValueError):
    pass


def parse(text: str, g: Optional[ConceptGraph] = None) -> Tuple[ConceptGraph, Dict[str, object]]:
    """Build the graph. Returns it and a report of anything that does not hang together."""
    g = g or ConceptGraph()
    family: Optional[str] = None
    defined: Dict[str, int] = {}
    referenced: Dict[str, int] = {}
    parents_of: Dict[str, List[str]] = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line.startswith("## "):
            family = line[3:].strip()
            if family not in FAMILY_NAMES:
                raise MapError(f"line {n}: unknown family {family}")
            continue
        if not line or line.startswith("#"):
            continue
        m = _DEF.match(line)
        if m:
            g.defs[m["q"]] = (m["d"], m["op"], float(m["v"]))
            continue
        fields = [f.strip() for f in line.split("|")]
        fields += [""] * (5 - len(fields))
        head, sort, dims, words, links = fields[:5]
        h = _HEAD.match(head)
        if not h:
            raise MapError(f"line {n}: cannot read {head!r}")
        name = h["name"]
        extras = (h["fams"] or "").split()
        for f in extras:
            if f not in FAMILY_NAMES:
                raise MapError(f"line {n}: unknown family {f}")
        first = name not in defined
        if first:
            if family is None:
                raise MapError(f"line {n}: {name} comes before any family")
            defined[name] = n
            g.home[name] = family
        c = g.add(name, families=([family] if first else []) + extras, sort=sort)
        for d in dims.split():
            k, _, v = d.partition("=")
            try:
                c.dims[k] = float(v)
            except ValueError:
                raise MapError(f"line {n}: bad dimension {d!r}") from None
        for w in (x.strip() for x in words.split(",")):
            if w and name not in g.lexicon[w]:
                g.lexicon[w].append(name)
                g.words[name].append(w)
        for p in (h["parents"] or "").split(","):
            p = p.strip()
            if p:
                g.link(name, "is_a", p, AUTHORED, AUTHORED, "authored")
                parents_of.setdefault(name, []).append(p)
                referenced.setdefault(p, n)
        for item in (x.strip() for x in links.split(";")):
            if not item:
                continue
            lm = _LINK.match(item)
            if not lm:
                raise MapError(f"line {n}: cannot read link {item!r}")
            if lm["kind"] not in LINK_INFO:
                raise MapError(f"line {n}: unknown link kind {lm['kind']}")
            # '!kind x' never holds; '!kind x ~0.7' fails seven times in ten
            f = float(lm["f"] or 1.0)
            if lm["neg"]:
                f = 1.0 - f if lm["f"] else 0.0
            e = g.link(name, lm["kind"], lm["dst"], f * AUTHORED, AUTHORED, "authored")
            if lm["cond"]:
                g.when[e.key] = lm["cond"]
            referenced.setdefault(lm["dst"], n)
    # a concept with no sort of its own takes its first parent's
    for _ in range(6):
        for name, ps in parents_of.items():
            c = g.concepts[name]
            if not c.sort:
                for p in ps:
                    if p in g.concepts and g.concepts[p].sort:
                        c.sort = g.concepts[p].sort
                        break
    # qualities defined by a dimension are concepts too (so words can reach them)
    for q in g.defs:
        if q not in defined:
            g.add(q, families=["Properties"], sort="quality")
            g.home[q] = "Properties"
            defined[q] = 0
    report = {
        "dangling": sorted(r for r in referenced if r not in defined),
        "no_sort": sorted(n for n in defined if not g.concepts[n].sort),
        "defs_without_dimension_values": sorted(
            q for q, (d, _, _) in g.defs.items()
            if not any(d in c.dims for c in g.concepts.values())),
    }
    return g, report


_CACHE: Dict[str, Tuple[ConceptGraph, Dict[str, object]]] = {}


def load_map(path: Path = MAP_PATH, fresh: bool = False) -> ConceptGraph:
    """The starting map. Each call gives its own graph, so one caller's changes (a test's
    tentative facts, a learned link) never leak into another's."""
    text = Path(path).read_text(encoding="utf-8")
    g, report = parse(text)
    _CACHE[str(path)] = (g, report)
    return g


def map_report(path: Path = MAP_PATH) -> Dict[str, object]:
    g, report = parse(Path(path).read_text(encoding="utf-8"))
    fams: Dict[str, int] = {}
    for name, fam in g.home.items():
        fams[fam] = fams.get(fam, 0) + 1
    touched = {f for c in g.concepts.values() for f in c.families}
    return {**report, **g.stats(), "words": len(g.lexicon),
            "concepts_by_home_family": dict(sorted(fams.items())),
            "families_reached": len(touched),
            "families_missing": sorted(set(FAMILY_NAMES) - touched),
            "bytes": len(Path(path).read_bytes())}
