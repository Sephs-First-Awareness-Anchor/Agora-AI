"""Run stage 3: the starting map's exams and the transient reasoning validation.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Writes docs/stage3_results.json and docs/transient_results.json.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.agora_thought import transient_experiments  # noqa: E402
from engine.map_exams import stage3_exams, word_coverage  # noqa: E402
from engine.starting_map import map_report  # noqa: E402

OUT = ROOT / "docs" / "stage3_results.json"
OUT_T = ROOT / "docs" / "transient_results.json"


def main():
    t = time.time()
    res = {"map": map_report(), "exams": stage3_exams(), "word_coverage": word_coverage()}
    OUT.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    ex = res["exams"]
    a = ex["A_convergence"]
    print(f"A convergence: {a['right']}/{a['asked']} sentences; glass sentence reaches "
          f"{len(a['glass_sentence']['directive_families_reached'])}/9 directive families")
    print(f"B fragility: {ex['B_fragility']['right']}/{ex['B_fragility']['asked']} "
          f"wrong {ex['B_fragility']['wrong']}")
    c = ex["C_combinations"]
    print(f"C combinations: untaught {c['all_untaught']['right']}/{c['all_untaught']['asked']}; "
          f"held out before {c['held_out_before_teaching']['right']}/{c['held_out_before_teaching']['asked']}, "
          f"after teaching {c['held_out_after_teaching']['right']}/{c['held_out_after_teaching']['asked']}")
    print(f"D generalizing: {ex['D_generalizing']['right']}/{ex['D_generalizing']['asked']} "
          f"wrong {ex['D_generalizing']['wrong']}")
    for k, v in ex["E_hearsay"].items():
        print(f"E {k}: right {v['right']} wrong {v['wrong']} silent {v['silent']} of {v['asked']}")
    print("words:", {k: v for k, v in res["word_coverage"].items()})
    tr = transient_experiments()
    OUT_T.write_text(json.dumps(tr, indent=1, default=str), encoding="utf-8")
    print(f"written {OUT} and {OUT_T} in {time.time() - t:.1f}s")


if __name__ == "__main__":
    main()
