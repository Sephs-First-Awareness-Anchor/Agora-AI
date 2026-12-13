"""One combined check of the Classroom, with a bug roster.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked (Dec 13) for dataset inputs in a classroom tab: the owner feeds the companion
datasets to learn from, what it takes in depends on its specialization and competency and
on the data itself, what it learns grows its map and its reasoning, and the transient
rule holds (keep conclusions and reasoning patterns, let the working-out go).

The roster covers, in one pass on throwaway companions:
  reading     text, table (CSV) and JSON datasets become statements
  abilities   two companions born differently take in different amounts of the same file
  quality     contradictory or wrong data is held back; the owner's word is never overridden
  growth      the map answers from the lesson; a reasoner draws a rule over a kind sooner
  evidence    a fact not yet sure enough is taken in on a second reading
  patterns    the methods' record from practice is kept and comes back after a reopen
  transient   no dataset text on disk, only paths and figures
  screen      the Classroom tab adds a dataset path and runs a lesson
Each roster line says exactly what went wrong.
"""
import json
import os
import shutil
import tempfile
import unittest

from engine.agora_classroom import (Classroom, REASONING_FILE, describe, statements)
from engine.agora_map_talk import MapTalk

KITCHEN = """A kettle is made of metal.
A plate is made of porcelain.
A cup is used for holding liquid.
Glass is brittle.
A ladle is a kind of spoon.
A ladle is made of metal.
A pillow is soft.
A brick is hard and heavy.
A tire is made of rubber.
"""
INSTRUMENTS = """name,kind,made of,loud
violin,instrument,wood,no
trumpet,instrument,brass,yes
tuba,instrument,brass,yes
flute,instrument,metal,no
"""
BAD = """Glass is flexible.
Glass is not brittle.
Glass is brittle.
Metal is soft.
Stone is soft.
"""
PETS = """A cat is warm.
A dog is warm.
A cat needs water.
A dog needs water.
A horse needs water.
"""
DEFAULT = {}                                            # every gain 1.0
NARROW = {"lexical": 0.7, "memory": 0.6, "audio": 1.6, "visual": 0.8}


class TestClassroom(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def companion(self, name, gains, special):
        home = os.path.join(self.root, name)
        mt = MapTalk(os.path.join(home, "map"))
        return mt, Classroom(mt, os.path.join(home, "classroom"), gains, special), home

    def write(self, name, text):
        path = os.path.join(self.root, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_classroom_bug_roster(self):
        bugs = []

        def check(ok, line):
            if not ok:
                bugs.append(line)

        kitchen = self.write("kitchen.txt", KITCHEN)
        instruments = self.write("instruments.csv", INSTRUMENTS)
        bad = self.write("bad.txt", BAD)

        # reading ---------------------------------------------------------------
        rows = statements("i.csv", INSTRUMENTS)
        check(any("violin" in s and "wood" in s for s in rows),
              f"reading: CSV row 'violin ... wood' not turned into a statement: {rows[:4]}")
        js = statements("g.json", json.dumps({"velvet": "a soft fabric"}))
        check(js == ["velvet is a soft fabric"], f"reading: JSON glossary read as {js}")
        js = statements("r.json", json.dumps([{"name": "kettle", "made of": ["metal"]}]))
        check(any("kettle" in s and "metal" in s for s in js),
              f"reading: JSON records read as {js}")
        txt = statements("t.txt", "Velvet: a soft fabric\nA brick is hard. A pillow is soft.")
        check(len(txt) == 3 and txt[0].startswith("Velvet is"),
              f"reading: text with a 'word: definition' line read as {txt}")

        # abilities: the same file, two companions --------------------------------
        mt_a, room_a, home_a = self.companion("broad", DEFAULT, ["companion"])
        mt_b, room_b, home_b = self.companion("narrow", NARROW, ["musician", "logician"])
        ra = room_a.learn(kitchen)
        rb = room_b.learn(kitchen)
        check(ra["taken_in"] >= 8,
              f"abilities: a broad companion took in only {ra['taken_in']} of the kitchen facts")
        check(rb["taken_in"] < ra["taken_in"],
              f"abilities: a low-memory musician took in {rb['taken_in']}, "
              f"not fewer than the broad companion's {ra['taken_in']}")
        ia = room_a.learn(instruments)
        ib = room_b.learn(instruments)
        audio_b = ib["by_domain"].get("audio", 0)
        check(audio_b >= 2 and audio_b >= ib["taken_in"] / 2,
              f"abilities: the musician's lesson did not lean to sound ({ib['by_domain']})")

        # quality: bad data, and the owner's word ---------------------------------
        L = mt_a._language()
        L.hear("a pebble is a small stone")                 # the owner teaches a word
        L._do(["link", "metal", "has_property", "hard", 1.0, 1.0, "told"])
        before = L.g.holds("glass", "has_property", "brittle")
        rbad = room_a.learn(bad)
        held = rbad["held_back"]
        check(rbad["taken_in"] == 0, f"quality: wrong data was taken in ({rbad['taken_in']} facts)")
        check(held.get("said both ways", 0) >= 1,
              f"quality: 'glass is brittle' said both ways was not held back ({held})")
        check(held.get("against what it already knew", 0) >= 2,
              f"quality: facts against what it knew were not held back ({held})")
        check(L.g.holds("glass", "has_property", "brittle") == before,
              "quality: the lesson changed whether glass is brittle")
        check(L.g.holds("metal", "has_property", "hard"),
              "quality: the owner's 'metal is hard' was overridden by a dataset")
        check(rbad["quality"] < ra["quality"],
              f"quality: bad data scored {rbad['quality']}, not below good data {ra['quality']}")

        # growth: answers, and rules over a kind ----------------------------------
        ans = mt_a.answer("what is a tire made of?") or ""
        check("rubber" in ans, f"growth: after the lesson 'what is a tire made of?' -> {ans!r}")
        ans = mt_a.answer("is a trumpet loud?") or ""
        check(ans.lower().startswith("yes"), f"growth: 'is a trumpet loud?' -> {ans!r}")
        _, logic, _ = self.companion("logic", DEFAULT, ["logician"])
        _, plain, _ = self.companion("plain", DEFAULT, ["companion"])
        pets = self.write("pets.txt", PETS)
        rl, rp = logic.learn(pets), plain.learn(pets)
        check(any(r.startswith("mammal") and "hot" in r for r in rl["rules"]),
              f"growth: a logician did not conclude mammals are warm from two ({rl['rules']})")
        check(not any("hot" in r for r in rp["rules"]),
              f"growth: a plain companion drew a rule from two cases ({rp['rules']})")
        check(any(r.startswith("mammal needs water") for r in rp["rules"]),
              f"growth: three mammals needing water gave no rule ({rp['rules']})")

        # evidence: waiting facts carry over --------------------------------------
        again = room_b.learn(kitchen)
        check(again["taken_in"] > rb["taken_in"],
              f"evidence: a second reading took in {again['taken_in']}, "
              f"no more than the first {rb['taken_in']}")

        # patterns: kept, and back after a reopen ---------------------------------
        rec_path = os.path.join(home_a, "map", REASONING_FILE)
        check(os.path.exists(rec_path), "patterns: no reasoning record kept after lessons")
        saved = {}
        if os.path.exists(rec_path):
            with open(rec_path, encoding="utf-8") as f:
                saved = json.load(f).get("record", {})
        check(bool(saved), "patterns: the reasoning record is empty")
        reopened = MapTalk(os.path.join(home_a, "map"))
        app = reopened._language().conv.app
        for k, (right, _) in saved.items():
            sit, _, m = k.partition("|")
            got = app.record.get((sit, m), [0, 0])[0]
            check(got >= right, f"patterns: after reopen {k} has {got} right, saved {right}")
        ans = reopened.answer("what is a tire made of?") or ""
        check("rubber" in ans, f"patterns: after reopen the tire lesson is gone ({ans!r})")

        # transient: nothing of the dataset's text kept ---------------------------
        lines = [l.strip() for t in (KITCHEN, INSTRUMENTS, BAD, PETS)
                 for l in t.splitlines() if len(l.split()) >= 3]
        for dirpath, _, files in os.walk(self.root):
            for fn in files:
                if fn.endswith((".txt", ".csv")) and dirpath == self.root:
                    continue                                # the datasets themselves
                with open(os.path.join(dirpath, fn), encoding="utf-8", errors="replace") as f:
                    body = f.read().lower()
                for line in lines:
                    check(line.lower() not in body,
                          f"transient: {fn} keeps the dataset line {line!r}")
        with open(os.path.join(home_a, "classroom", "classroom.json"), encoding="utf-8") as f:
            kept = json.load(f)
        check(set(kept) == {"datasets", "lessons", "parts", "waiting"},
              f"transient: classroom.json keeps {sorted(kept)}")
        check(all(set(d) <= {"path", "name"} for d in kept["datasets"]),
              "transient: a dataset entry keeps more than its path and name")
        check("Read" in describe(ra), "screen: describe() gives no plain-words summary")

        # screen: the Classroom tab -----------------------------------------------
        try:
            os.environ.setdefault("KIVY_NO_ARGS", "1")
            from kivy.clock import Clock
            from app.ui.screens.classroom import ClassroomScreen
            _, room_s, _ = self.companion("screen", DEFAULT, ["companion"])
            screen = ClassroomScreen(name="classroom")
            screen.classroom = lambda: room_s
            check(screen.add_path(kitchen), "screen: adding a typed dataset path failed")
            check(not screen.add_path(os.path.join(self.root, "missing.txt")),
                  "screen: a missing file was added")
            check(len(room_s.datasets) == 1, f"screen: {len(room_s.datasets)} datasets listed")
            screen.learn(room_s.datasets[0], background=False)
            Clock.tick()
            check("took in" in screen.result_label.text,
                  f"screen: no result after Learn ({screen.result_label.text!r})")
            screen.remove(room_s.datasets[0])
            check(not room_s.datasets, "screen: Remove left the dataset listed")
        except ImportError as exc:                          # no Kivy on this machine
            bugs.append(f"screen: could not build the Classroom tab ({exc})")

        self.assertEqual(bugs, [], "Classroom bug roster:\n" + "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
