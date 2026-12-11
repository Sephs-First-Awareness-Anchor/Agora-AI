"""Run the transient reasoning validation and write docs/transient_results.json.

Authored by Sunni (Sir) Morningstar and Cael Devo.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.agora_thought import transient_experiments  # noqa: E402

OUT = ROOT / "docs" / "transient_results.json"


def main():
    t = time.time()
    res = transient_experiments()
    OUT.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    for noise, run in res["runs"].items():
        print(f"== {noise}")
        for name, a in run.items():
            print(f"{name:30s} reason {a['reason']['right']}/{a['reason']['asked']} "
                  f"wrong {a['reason']['wrong']} silent {a['reason']['silent']} | "
                  f"build_on {a['build_on']['right']}/{a['build_on']['asked']} | "
                  f"changed {a['changed_answers']['right']}/{a['changed_answers']['asked']} | "
                  f"repeat misses {a['repeat_misses']} | kept {a['kept_bytes']['total']} B | "
                  f"calls {sum(a[p].get('method_calls', 0) for p in ('reason', 'recall', 'build_on', 'after_change'))}")
    print(f"written {OUT} in {time.time() - t:.1f}s")


if __name__ == "__main__":
    main()
