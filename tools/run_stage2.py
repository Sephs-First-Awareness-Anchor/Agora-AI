"""Run the stage 2 experiments and freeze the results in docs/stage2_results.json.

Authored by Sunni (Sir) Morningstar and Cael Devo.

    python -m tools.run_stage2
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.concept_sim import stage2_experiments  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs",
                   "stage2_results.json")


def main() -> None:
    t = time.time()
    res = stage2_experiments()
    res["seconds"] = round(time.time() - t, 1)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True)
    for noise, run in res["runs"].items():
        c = run["trained_combined_cooperating"]
        f = run["trained_first_answer_cooperating"]
        print(f"{noise}: first-answer {f['right']}/{f['asked']} right, {f['wrong']} wrong; "
              f"combined {c['right']}/{c['asked']} right, {c['wrong']} wrong")
    print("written", OUT, f"in {res['seconds']}s")


if __name__ == "__main__":
    main()
