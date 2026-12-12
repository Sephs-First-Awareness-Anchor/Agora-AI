"""Run stage 4: language without a language model.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Writes docs/stage4_results.json. The first-run numbers of each exam are recorded here by
hand, from the day each exam was first run, because a re-run after fixes can no longer
show them. Everything else is measured fresh each time this runs.
"""
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine.language_exam import (OFF_TEMPLATE, OFF_TEMPLATE_2, OFF_TEMPLATE_3, sense_probe, GIST_PROBE, MAP_PROBE,  # noqa: E402
                                  OFF_TEMPLATE_4, PATTERN_PROBE,
                                  off_template_exam,
                                  stage4_exam, taught_applicator)
from engine.map_exams import word_coverage  # noqa: E402

OUT = ROOT / "docs" / "stage4_results.json"

# Recorded on Dec 11, 2026, the first time each exam ran, before any fix it led to.
FIRST_RUNS = {
    "template_exam_seed_1": {"turns": 211, "understood": 208, "right": 202,
                             "reasons": 272, "grounded": 272, "own_words": 192},
    "off_template_probe_1": {"turns": 20, "understood": 11, "right": 11},
    "off_template_probe_2": {"turns": 15, "understood": 4, "right": 2},
    # Written and first run after Sir's note that base knowledge and the map should carry
    # words the map lacks, once the pack and map inference were in.
    "off_template_probe_3": {"turns": 9, "understood": 4, "right": 4},
    # Written and first run after Sir's note that exposure and use should sharpen a word's
    # meaning (a kick told apart from a hit, a tank's first guess corrected). Reading the
    # replies after it showed two slips the scorer had passed, fixed after.
    "off_template_probe_4": {"turns": 12, "understood": 12, "right": 12},
    # Written and first run after Sir's note that his base templates should evolve through
    # use, with reasoning. Its first scoring also had a scorer fault (it could not find a
    # word the map holds from the start); the numbers are from the run with that fixed and
    # Agora unchanged. Reading the replies showed one more slip the scorer passed: "it is
    # threw".
    "pattern_probe": {"turns": 14, "understood": 14, "right": 10},
    # Written and first run when the senses came onto the map (Sir, Dec 11): what the
    # camera and the ear deliver, fed in as the app does, then asked about.
    "sense_probe": {"turns": 23, "understood": 20, "right": 19},
    # Written and first run after Sir asked that Agora keep parts of what it sees and
    # hears, not recordings, to bring things to mind, and that those understandings grow.
    # Reading the replies after it showed four slips the scorer had passed (a table never
    # seen got the wrong answer, the mug was called a cup, one brown thing was listed
    # twice, a new kind of music counted one hearing twice), fixed after.
    "gist_probe": {"turns": 17, "understood": 17, "right": 17},
    # one map, general to fine (Dec 11): 18 of 18 on its first run; reading the replies
    # showed 4 slips the scorer passed ('light white', a table pictured as the average of
    # tables and desks, 'desk' with no article in a list, 'alarm' with no article)
    "map_probe": {"turns": 18, "understood": 18, "right": 18},
}


def _brief(r):
    return {"turns": r["turns"], "understood": r["understood"], "right": r["right"],
            "misses": [{"said": x["said"], "reply": x["reply"]} for x in r["rows"] if not x["right"]],
            "rows": [{"said": x["said"], "reply": x["reply"], "right": bool(x["right"])}
                     for x in r["rows"]]}


def main():
    t = time.time()
    seeds = (1, 2, 3, 4, 5)
    ex = stage4_exam(seeds)
    p1 = off_template_exam(taught_applicator(), OFF_TEMPLATE)
    p2 = off_template_exam(taught_applicator(), OFF_TEMPLATE_2)
    p3 = off_template_exam(taught_applicator(), OFF_TEMPLATE_3)
    p4 = off_template_exam(taught_applicator(), OFF_TEMPLATE_4)
    pp = off_template_exam(taught_applicator(), PATTERN_PROBE)
    with tempfile.TemporaryDirectory() as tmp:
        sp = sense_probe(tmp)
    sp = {"turns": sp["asks"], "understood": sp["understood"], "right": sp["right"],
          "rows": sp["log"]}
    with tempfile.TemporaryDirectory() as tmp:
        gp = sense_probe(tmp, GIST_PROBE)
    gp = {"turns": gp["asks"], "understood": gp["understood"], "right": gp["right"],
          "rows": gp["log"]}
    with tempfile.TemporaryDirectory() as tmp:
        mp = sense_probe(tmp, MAP_PROBE)
    mp = {"turns": mp["asks"], "understood": mp["understood"], "right": mp["right"],
          "rows": mp["log"]}
    res = {
        "first_runs": FIRST_RUNS,
        "template_exam": {"seeds": list(seeds), "total": ex["total"],
                          "by_seed": [r["total"] for r in ex["runs"]],
                          "by_kind_seed_1": ex["runs"][0]["by_kind"],
                          "sample_seed_1": [{"said": x["said"], "reply": x["reply"]}
                                            for x in ex["runs"][0]["sample"]],
                          "sentence_shapes": ex["shapes"]},
        "off_template_probe_1": _brief(p1),
        "off_template_probe_2": _brief(p2),
        "off_template_probe_3": _brief(p3),
        "off_template_probe_4": _brief(p4),
        "pattern_probe": _brief(pp),
        "sense_probe": _brief(sp),
        "gist_probe": _brief(gp),
        "map_probe": _brief(mp),
        "word_coverage": word_coverage(),
    }
    OUT.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    tot = ex["total"]
    print(f"template exam, seeds {seeds}: right {tot['right']}/{tot['turns']}, silent "
          f"{tot['silent']}, reasons grounded {tot['grounded']}/{tot['reasons']}, own words "
          f"{tot['own_words']}/{tot['turns']}")
    print(f"probe 1: {p1['right']}/{p1['turns']} (first run {FIRST_RUNS['off_template_probe_1']['right']})")
    print(f"probe 2: {p2['right']}/{p2['turns']} (first run {FIRST_RUNS['off_template_probe_2']['right']})")
    print(f"probe 3: {p3['right']}/{p3['turns']} (first run {FIRST_RUNS['off_template_probe_3']['right']})")
    print(f"probe 4: {p4['right']}/{p4['turns']} (first run {FIRST_RUNS['off_template_probe_4']['right']})")
    print(f"pattern probe: {pp['right']}/{pp['turns']} (first run {FIRST_RUNS['pattern_probe']['right']})")
    print(f"sense probe: {sp['right']}/{sp['turns']} (first run {FIRST_RUNS['sense_probe']['right']})")
    print(f"gist probe: {gp['right']}/{gp['turns']} (first run {FIRST_RUNS['gist_probe']['right']}, 4 slips the scorer passed)")
    print(f"map probe: {mp['right']}/{mp['turns']} (first run {FIRST_RUNS['map_probe']['right']}, 4 slips the scorer passed)")
    sh = ex["shapes"]
    print(f"sentence shapes in the template talks: {sh['heard']} heard, {sh['abstract']} taken "
          f"as shapes, {sh['answered_in']} answers given in one")
    print(f"wrote {OUT.relative_to(ROOT)} in {time.time() - t:.1f}s")


if __name__ == "__main__":
    main()
