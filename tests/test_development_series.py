"""One combined check of how Agora develops across sessions, with a bug roster.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked (Dec 12) to run series of conversations across several sessions on a throwaway
copy and watch the development. Sir asked (Dec 13) that the transient reasoning rule hold
through it all: what a restart keeps is checked too. tools/run_development.py does that: four series (everyday
talk, teaching new words, sights and sounds, imagining and cause and effect), each over
three or four sessions with a real shutdown and reopen between them, plus a fifth of
plain small talk where stock lines come up most, probed after every
session on a copy so probing teaches nothing. The measures follow how others judge an agent
that keeps learning: the accuracy matrix and forgetting (Lopez-Paz and Ranzato 2017;
Chaudhry et al. 2018), knowledge updates and saying "I don't know" (LongMemEval, Wu et al.
2024), and memory size and speed (Diaz-Rodriguez et al. 2018).

Each roster line names the series and says exactly what went wrong.
"""
import unittest

from tools.run_development import SERIES, run_series, score

REPLY_BUDGET_MS = 500          # average time a reply may take on the test machine
REPEAT_SHARE = 0.25            # at most this share of its lines may be said twice
DISK_PER_SESSION_KB = 120      # what one short session may add to the phone's storage


class TestDevelopmentSeries(unittest.TestCase):
    def test_development_bug_roster(self):
        bugs = []

        def check(ok, line):
            if not ok:
                bugs.append(line)

        for name, spec in SERIES.items():
            out = run_series(name, spec, keep_log=False)
            s = score(out, spec)
            last = s["curve"][-1]
            check(last == 1.0, f"{name}: last session's probes {last} right, not all of them")
            for pname in s["never_right"]:
                row = out["matrix"][pname]
                check(False, f"{name}: never right on {pname}: {row[-1]['reply'][:90]!r}")
            for pname in s["forgotten"]:
                check(False, f"{name}: knew {pname} once and lost it")
            for pname in s["unsteady"]:
                check(False, f"{name}: its own view on {pname} changed between sessions")
            check(not s["empty_prompts"], f"{name}: empty prompts left on {s['empty_prompts'][:2]}")
            if s["lines"]:
                check(s["repeated_lines"] <= REPEAT_SHARE * s["lines"],
                      f"{name}: {s['repeated_lines']} of {s['lines']} lines said twice")
            check(out["reply_ms"]["average"] <= REPLY_BUDGET_MS,
                  f"{name}: replies average {out['reply_ms']['average']} ms")
            g = s["growth"]
            per = (g[-1]["disk_bytes"] - g[0]["disk_bytes"]) / 1024 / max(1, len(g) - 1)
            check(per <= DISK_PER_SESSION_KB, f"{name}: storage grows {per:.0f} KB a session")
            check(g[-1]["concepts"] >= g[0]["concepts"] and g[-1]["links"] >= g[0]["links"],
                  f"{name}: the map shrank across sessions ({g[0]} to {g[-1]})")
            # Sir (Dec 12): stock lines are fine, not leaned on, and said its own way
            if s["stock_lines"]:
                check(s["stock_repeats"] <= max(1, s["stock_lines"] // 3),
                      f"{name}: {s['stock_repeats']} of {s['stock_lines']} stock lines said "
                      f"word for word again")
                check(s["stock_own_way"] * 2 >= s["stock_lines"],
                      f"{name}: only {s['stock_own_way']} of {s['stock_lines']} stock lines "
                      f"said its own way")
            # Sir (Dec 13): keep the transient reasoning rule. A restart keeps patterns
            # and conclusions (the probes above are answered from them, after a reopen),
            # and lets go of the working-out: no owner sentences word for word, no steps
            # or lately-said lines, only the latest scene per sense
            k = s["kept"]
            check(not k["owner_sentences_kept"],
                  f"{name}: owner sentences saved word for word {k['owner_sentences_kept'][:2]}")
            check(not k["working_kept"], f"{name}: working-out saved to disk {k['working_kept']}")
            check(k["extra_scenes_kept"] == 0,
                  f"{name}: {k['extra_scenes_kept']} old scenes kept beyond the latest per sense")
            if name == "smalltalk":
                later = " ".join(out["lines"][7:]).lower()
                check("gotcha" in later or "cool" in later,
                      "smalltalk: the owner's 'gotcha' and 'cool' never became its words")

        self.assertEqual(bugs, [], "development bug roster:\n" + "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
