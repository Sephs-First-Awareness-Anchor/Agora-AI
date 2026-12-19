"""Measure Agora's concept families against outside inventories (dev time only).

Authored by Sunni (Sir) Morningstar and Cael Devo.

FrameNet 1.7 and WordNet 3.0 are used here as yardsticks: they mark out the ground that
everyday meaning covers, so we can see how much of it our families reach, where two
families overlap, and what is left over. The results go to docs/foundations_measure.json.
No FrameNet or WordNet content is written into the app.

    python tools/measure_foundations.py --framenet PATH/framenet_v17 [--nltk-data PATH]
"""
import argparse
import collections
import itertools
import json
import os
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

from foundation_yardsticks import FRAMENET_SEEDS, WORDNET_ANCHORS, TOO_BROAD, WN_TOO_BROAD  # noqa: E402

NS = "{http://framenet.icsi.berkeley.edu}"
DOWN = {"Inheritance", "Using", "Perspective_on", "Subframe", "Causative_of", "Inchoative_of"}


def load_framenet(root):
    frames = {}
    for name in os.listdir(os.path.join(root, "frame")):
        if not name.endswith(".xml"):
            continue
        tree = ET.parse(os.path.join(root, "frame", name)).getroot()
        frames[tree.get("name")] = len(tree.findall(NS + "lexUnit"))
    kids = collections.defaultdict(set)
    parents = collections.defaultdict(set)
    rel = ET.parse(os.path.join(root, "frRelation.xml")).getroot()
    for rt in rel.findall(NS + "frameRelationType"):
        if rt.get("name") not in DOWN:
            continue
        for r in rt.findall(NS + "frameRelation"):
            kids[r.get("superFrameName")].add(r.get("subFrameName"))
            parents[r.get("subFrameName")].add(r.get("superFrameName"))
    return frames, kids, parents


def closure(seeds, kids):
    seen = set(seeds)
    stack = list(seeds)
    while stack:
        x = stack.pop()
        for k in kids.get(x, ()):
            if k not in seen:
                seen.add(k)
                stack.append(k)
    return seen


def wn_closure(wn, names):
    seen = set()
    stack = []
    for n in names:
        s = wn.synset(n)
        seen.add(s)
        stack.append(s)
    while stack:
        s = stack.pop()
        for h in s.hyponyms() + s.instance_hyponyms():
            if h not in seen:
                seen.add(h)
                stack.append(h)
    return seen


def synset_weight(s):
    # Everyday weight: tagged-corpus counts of its lemmas, plus one so rare senses count.
    return 1 + sum(l.count() for l in s.lemmas())


def top_root(frame, parents):
    seen = set()
    stack = [frame]
    roots = set()
    while stack:
        x = stack.pop()
        ps = parents.get(x, ())
        if not ps:
            roots.add(x)
        for p in ps:
            if p not in seen:
                seen.add(p)
                stack.append(p)
    return sorted(roots)


def _order(name):
    names = list(FRAMENET_SEEDS)
    return names.index(name) if name in names else len(names)


def overlap_verdict(a, b):
    inter = len(a & b)
    if not inter:
        return 0.0, 0.0, "independent"
    jac = inter / len(a | b)
    contain = inter / min(len(a), len(b))
    if jac >= 0.6:
        verdict = "possibly redundant"
    elif contain >= 0.8:
        verdict = "possibly derivable"
    elif jac >= 0.25:
        verdict = "entangled"
    else:
        verdict = "independent"
    return round(jac, 3), round(contain, 3), verdict


def measure(fn_root, wn, families=None):
    families = families or sorted(set(FRAMENET_SEEDS) | set(WORDNET_ANCHORS), key=_order)
    frames, kids, parents = load_framenet(fn_root)
    total_lu = sum(frames.values())
    report = {"families": {}, "missing_seeds": {}, "broad_seeds_skipped": {}}

    fam_frames = {}
    for fam in families:
        seeds = FRAMENET_SEEDS.get(fam, [])
        missing = [s for s in seeds if s not in frames]
        broad = [s for s in seeds if s in TOO_BROAD]
        if missing:
            report["missing_seeds"][fam] = missing
        if broad:
            report["broad_seeds_skipped"][fam] = broad
        good = [s for s in seeds if s in frames and s not in TOO_BROAD]
        # A broad frame counts as reached itself, but its descendants are not.
        fam_frames[fam] = closure(good, kids) | set(broad)

    fam_syn = {}
    bad_anchor = {}
    for fam in families:
        ok = []
        broad_nodes = set()
        for a in WORDNET_ANCHORS.get(fam, []):
            if a in WN_TOO_BROAD:
                report["broad_seeds_skipped"].setdefault(fam, []).append(a)
                broad_nodes.add(wn.synset(a))
                continue
            try:
                wn.synset(a)
                ok.append(a)
            except Exception:
                bad_anchor.setdefault(fam, []).append(a)
        fam_syn[fam] = wn_closure(wn, ok) | broad_nodes
    report["missing_anchors"] = bad_anchor

    all_syn = [s for pos in ("n", "v") for s in wn.all_synsets(pos)]
    syn_w = {s: synset_weight(s) for s in all_syn}
    total_w = sum(syn_w.values())

    covered_frames = set().union(*fam_frames.values())
    covered_syn = set().union(*fam_syn.values())
    for fam in families:
        f = fam_frames[fam]
        s = fam_syn[fam]
        report["families"][fam] = {
            "frames": len(f),
            "lexical_units": sum(frames[x] for x in f),
            "synsets": len(s),
            "everyday_weight_pct": round(100 * sum(syn_w.get(x, 0) for x in s) / total_w, 2),
        }
    report["framenet"] = {
        "frames_total": len(frames),
        "frames_covered": len(covered_frames),
        "frames_pct": round(100 * len(covered_frames) / len(frames), 1),
        "lexical_units_pct": round(100 * sum(frames[x] for x in covered_frames) / total_lu, 1),
    }
    report["wordnet"] = {
        "synsets_total": len(all_syn),
        "synsets_covered": len(covered_syn & set(all_syn)),
        "synsets_pct": round(100 * len(covered_syn & set(all_syn)) / len(all_syn), 1),
        "everyday_weight_pct": round(100 * sum(syn_w[x] for x in covered_syn if x in syn_w) / total_w, 1),
    }
    for pos, label in (("n", "nouns"), ("v", "verbs")):
        sy = [x for x in all_syn if x.pos() == pos]
        w = sum(syn_w[x] for x in sy)
        report["wordnet"][label + "_everyday_pct"] = round(
            100 * sum(syn_w[x] for x in sy if x in covered_syn) / w, 1)

    # What is left over, grouped so the gaps can be read as candidate families.
    left = [x for x in frames if x not in covered_frames]
    by_root = collections.defaultdict(list)
    for x in left:
        by_root[" + ".join(top_root(x, parents))].append(x)
    report["framenet_uncovered"] = sorted(
        ({"root": r, "frames": len(v), "lexical_units": sum(frames[x] for x in v),
          "examples": sorted(v, key=lambda x: -frames[x])[:8]} for r, v in by_root.items()),
        key=lambda d: -d["lexical_units"])

    lex = collections.defaultdict(lambda: [0, 0])
    for x in all_syn:
        lex[x.lexname()][1] += syn_w[x]
        if x not in covered_syn:
            lex[x.lexname()][0] += syn_w[x]
    report["wordnet_uncovered_by_lexname"] = sorted(
        ({"lexname": k, "uncovered_pct": round(100 * a / b, 1), "uncovered_weight": a}
         for k, (a, b) in lex.items()), key=lambda d: -d["uncovered_weight"])

    # Biggest uncovered WordNet subtrees, by everyday weight, highest first.
    subtrees = []
    for x in all_syn:
        if x in covered_syn:
            continue
        hyps = x.hypernyms() + x.instance_hypernyms()
        if hyps and not all(h in covered_syn for h in hyps) and any(h not in covered_syn for h in hyps):
            # only count the top of an uncovered run
            if any(h not in covered_syn for h in hyps):
                continue
        sub = wn_closure(wn, [x.name()]) - covered_syn
        subtrees.append((sum(syn_w[y] for y in sub if y in syn_w), x.name(), len(sub)))
    subtrees.sort(reverse=True)
    report["wordnet_uncovered_tops"] = [
        {"synset": n, "weight": w, "size": k} for w, n, k in subtrees[:40]]

    # Is each family its own ground, or could it be put together from the others?
    sets = {f: {("f", x) for x in fam_frames[f]} | {("w", x.name()) for x in fam_syn[f]}
            for f in families}
    for fam in families:
        mine = sets[fam]
        others = set().union(*(sets[o] for o in families if o != fam))
        unique = len(mine - others) / len(mine) if mine else 0.0
        helpers = sorted(((len(mine & sets[o]) / len(mine) if mine else 0, o)
                          for o in families if o != fam), reverse=True)[:3]
        report["families"][fam]["unique_share"] = round(unique, 3)
        report["families"][fam]["shared_most_with"] = [[o, round(s, 2)] for s, o in helpers]

    pairs = []
    for a, b in itertools.combinations(families, 2):
        sa = {("f", x) for x in fam_frames[a]} | {("w", x.name()) for x in fam_syn[a]}
        sb = {("f", x) for x in fam_frames[b]} | {("w", x.name()) for x in fam_syn[b]}
        jac, contain, verdict = overlap_verdict(sa, sb)
        if verdict != "independent":
            smaller = a if len(sa) <= len(sb) else b
            pairs.append({"pair": [a, b], "jaccard": jac, "containment": contain,
                          "verdict": verdict, "smaller": smaller})
    pairs.sort(key=lambda d: (-d["containment"], -d["jaccard"]))
    report["overlaps"] = pairs
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--framenet", required=True)
    ap.add_argument("--nltk-data")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(HERE), "docs", "foundations_measure.json"))
    ap.add_argument("--families", help="comma list; default all")
    args = ap.parse_args()
    if args.nltk_data:
        os.environ["NLTK_DATA"] = args.nltk_data
    from nltk.corpus import wordnet as wn
    fams = args.families.split(",") if args.families else None
    if fams is None:
        try:
            from engine.foundations import FAMILY_NAMES
            fams = [f for f in FAMILY_NAMES if f in FRAMENET_SEEDS or f in WORDNET_ANCHORS]
        except Exception:
            fams = None
    rep = measure(args.framenet, wn, fams)
    try:
        from engine.foundations import DIRECTIVE_FAMILIES
        base = measure(args.framenet, wn, list(DIRECTIVE_FAMILIES))
        rep["directive_27_only"] = {"framenet": base["framenet"], "wordnet": base["wordnet"]}
    except ImportError:
        pass
    rep["families_measured"] = fams or sorted(rep["families"])
    with open(args.out, "w") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True)
    print(json.dumps({k: rep[k] for k in ("framenet", "wordnet", "missing_seeds", "missing_anchors",
                                          "broad_seeds_skipped")}, indent=1))
    print("UNCOVERED FRAMENET by root (top 25):")
    for d in rep["framenet_uncovered"][:25]:
        print(f"  {d['lexical_units']:5d} LU {d['frames']:3d} fr  {d['root'][:60]}: {', '.join(d['examples'][:6])}")
    print("UNCOVERED WORDNET by lexname:")
    for d in rep["wordnet_uncovered_by_lexname"][:25]:
        print(f"  {d['lexname']:22s} {d['uncovered_pct']:5.1f}% left  weight {d['uncovered_weight']}")
    print("UNCOVERED WORDNET tops:")
    print("  " + ", ".join(f"{d['synset']}({d['weight']})" for d in rep["wordnet_uncovered_tops"][:40]))
    print("OVERLAPS:")
    for d in rep["overlaps"]:
        print(f"  {d['pair'][0]:13s} {d['pair'][1]:13s} J={d['jaccard']:.2f} C={d['containment']:.2f} {d['verdict']}")


if __name__ == "__main__":
    main()
