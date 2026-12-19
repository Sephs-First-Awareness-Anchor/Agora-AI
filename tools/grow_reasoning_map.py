#!/usr/bin/env python3
"""
Grow Agora's reasoning map in simulated conversations, then freeze it
=====================================================================
Agora AI Platform - build tool

Authored by Sunni (Sir) Morningstar and Cael Devo.

Runs the scored training loop in engine/agora_sim.py until the scores
settle, freezes the map to engine/data/reasoning_map.json (shipped as every
Agora's starting base), and prints how the scores moved round by round,
plus how a new Agora grows from the shipped map compared with a blank one.

Usage:
    python tools/grow_reasoning_map.py            # train and write the map
    python tools/grow_reasoning_map.py --dry-run  # train and print only
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.agora_reasoning import DEFAULT_MAP_PATH, ReasoningMap  # noqa: E402
from engine.agora_sim import evaluate, growth, train  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--rounds", type=int, default=30, help="most rounds to run")
    ap.add_argument("--owners", type=int, default=12, help="simulated owners per round")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", type=Path, default=DEFAULT_MAP_PATH)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    print("round  score  claims right  questions landed  quiet  claim line  ask line")

    def show(row):
        print(f"{row['round']:5}  {row['score']:5.1f}  {row['claims']:6} {row['claim_accuracy']:6.1%}"
              f"  {row['questions']:9} {row['guess_rate']:6.1%}  {row['quiet']:5}"
              f"  {row['claim_threshold']:10.2f}  {row['ask_floor']:8.2f}"
              f"{'  settled' if row.get('settled') else ''}")

    blank = evaluate(ReasoningMap())
    rmap, history = train(rounds=args.rounds, owners=args.owners, seed=args.seed, log=show)
    shipped = evaluate(rmap)
    print("\nOn owners it never trained on (map frozen):")
    for name, sc in (("blank map", blank), ("grown map", shipped)):
        print(f"  {name:9}  score {sc.score:5.1f}  claims right {sc.claim_accuracy:6.1%}"
              f"  questions landed {sc.guess_rate:6.1%}  stacked conclusions right {sc.deep_right}")
    print("\nA new Agora with one owner, sessions 1 to 6 (per owner, added up from day one):")
    for name, m in (("grown map", rmap), ("blank map", ReasoningMap())):
        g = growth(m)
        print(f"  {name}  worked out rightly: {[r['worked_out'] for r in g]}")
        print(f"  {'':9}  claimed wrongly:     {[r['wrong_claims'] for r in g]}")
        print(f"  {'':9}  questions put to owner: {[r['questions'] for r in g]}")
    print("\nTrack trust the map settled on:")
    for t in rmap.tracks:
        print(f"  {t:13} {rmap.trust(t):.2f}")
    rmap.evaluation = {"blank": blank.row(), "grown": shipped.row()}
    if not args.dry_run:
        rmap.save(args.out)
        print(f"\nFrozen to {args.out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
