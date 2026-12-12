"""One combined check of how Agora develops across sessions, with a bug roster.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked (Dec 12) to run series of conversations across several sessions on a throwaway
copy and watch the development. tools/run_development.py does that: four series (everyday
talk, teaching new words, sights and sounds, imagining and cause and effect), each over
three or four sessions with a real shutdown and reopen between them, probed after every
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

        self.assertEqual(bugs, [], "development bug roster:\n" + "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
