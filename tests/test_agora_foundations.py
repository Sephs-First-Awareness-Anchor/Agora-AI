#!/usr/bin/env python3
"""
Agora AI - the foundation inventory (stage 1 of the Foundational Intelligence Architecture)
=========================================================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir's Dec 11 directive: a conceptual map that is itself the reasoning, starting from
27 families that are starting points, not limits; coverage before compression; outside
frameworks used as method and guide, never as shipped data. This checks the inventory
in engine/foundations.py against the frozen measurement in docs/foundations_measure.json
(made at dev time by tools/measure_foundations.py).

One combined test. Its bug roster names each check:
  F1 directive families - all 27 named in the directive are present
  F2 hangs together     - every family has primes, links and methods that exist;
                          every method's operations exist and every operation is used
  F3 primes grounded    - each of the 65 NSM primes rests in some family
  F4 coverage measured  - the measurement covers exactly this inventory, the full set
                          reaches the floors and beats the 27 alone
  F5 overlaps answered  - every pair the measurement calls derivable or redundant is
                          answered by a note or a derived_from in the inventory
  F6 no outside data    - the shipped module holds no FrameNet frame names or
                          WordNet synset ids
  F7 grows after install - a new family can be added without a rebuild; a broken one
                          is refused and leaves the inventory as it was
"""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from engine import foundations as F  # noqa: E402

DIRECTIVE_27 = ("Existence", "Identity", "Distinction", "Composition", "Quantity", "Space",
                "Time", "Change", "Causality", "Interaction", "Possibility", "Agency",
                "Evaluation", "Properties", "State", "Function", "Information", "Perception",
                "Knowledge", "Logic", "Emotion", "Motivation", "Sociality", "Communication",
                "Organization", "Context", "Adaptation")

MEASURE = ROOT / "docs" / "foundations_measure.json"


class TestAgoraFoundations(unittest.TestCase):

    def test_foundation_roster(self):
        roster = []

        def check(name, ok, detail=""):
            roster.append((name, bool(ok), detail))

        check("F1 directive families",
              set(DIRECTIVE_27) == set(F.DIRECTIVE_FAMILIES),
              sorted(set(DIRECTIVE_27) ^ set(F.DIRECTIVE_FAMILIES)))

        issues = [p for p in F.problems() if not p.startswith("prime ")]
        check("F2 hangs together", not issues, issues[:5])

        check("F3 primes grounded", not F.ungrounded_primes(), F.ungrounded_primes())

        m = json.loads(MEASURE.read_text(encoding="utf-8")) if MEASURE.exists() else {}
        full, base = m.get("framenet", {}), m.get("directive_27_only", {}).get("framenet", {})
        wfull = m.get("wordnet", {})
        wbase = m.get("directive_27_only", {}).get("wordnet", {})
        check("F4 coverage measured",
              set(m.get("families_measured", [])) == set(F.FAMILY_NAMES)
              and full.get("lexical_units_pct", 0) >= 95
              and wfull.get("everyday_weight_pct", 0) >= 90
              and full.get("lexical_units_pct", 0) > base.get("lexical_units_pct", 100)
              and wfull.get("everyday_weight_pct", 0) > wbase.get("everyday_weight_pct", 100)
              and not m.get("missing_seeds") and not m.get("missing_anchors"),
              (full.get("lexical_units_pct"), wfull.get("everyday_weight_pct"),
               base.get("lexical_units_pct"), wbase.get("everyday_weight_pct")))

        unanswered = []
        for pair in m.get("overlaps", []):
            if pair["verdict"] not in ("possibly derivable", "possibly redundant"):
                continue
            a, b = (F.family(x) for x in pair["pair"])
            answered = (b.name in a.derived_from or a.name in b.derived_from
                        or b.name in a.note or a.name in b.note)
            if not answered:
                unanswered.append(pair["pair"])
        check("F5 overlaps answered", m.get("overlaps") is not None and not unanswered, unanswered)

        from foundation_yardsticks import FRAMENET_SEEDS
        text = (ROOT / "engine" / "foundations.py").read_text(encoding="utf-8")
        frame_names = {s for seeds in FRAMENET_SEEDS.values() for s in seeds if "_" in s}
        leaked = sorted(n for n in frame_names if re.search(r"\b%s\b" % re.escape(n), text))
        synsets = re.findall(r"\b[a-z_]+\.[nvar]\.\d\d\b", text)
        check("F6 no outside data", not leaked and not synsets, (leaked[:5], synsets[:5]))

        before = F.FAMILIES
        try:
            grown = F.add_family(F.Family(
                "Play", "games and play: rules made up for fun, turns, winning and losing",
                "research", "root", "domain", ("do", "good", "want"), "occurrent",
                ("does",), ("scene_filling",)))
            added = "Play" in F.FAMILY_NAMES and grown[:len(before)] == before
            refused = False
            try:
                F.add_family(F.Family("Broken", "x", "research", "root", "domain",
                                      ("not a prime",), "abstract", (), ("no_such_method",)))
            except ValueError:
                refused = "Broken" not in F.FAMILY_NAMES
            check("F7 grows after install", added and refused and not F.problems(),
                  (added, refused))
        finally:
            F.FAMILIES = before
            F.FAMILY_NAMES = tuple(f.name for f in before)
            F._EXTRA.clear()

        failed = [(n, d) for n, ok, d in roster if not ok]
        report = "\n".join(f"  {'ok  ' if ok else 'FAIL'} {n}  {d}" for n, ok, d in roster)
        if "-v" in sys.argv or failed:
            print("\nFoundation bug roster:\n" + report)
        self.assertFalse(failed, "Foundation bug roster:\n" + report)


if __name__ == "__main__":
    unittest.main()
