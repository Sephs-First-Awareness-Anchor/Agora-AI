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
  classes     (Sir, Dec 13: "a tab for classrooms where users would buy little training
              packs then connect ur Ai to the classroom to learn") every bundled pack is
              signed and unaltered; a tampered or shareable pack is refused; unlocking
              spends credits once and is refused when short or before its achievement;
              a class is learned as class knowledge a later dataset can't override; a
              finished class goes into the ledger's Self Growth library; unlocks survive a
              reopen without a second set of starter credits; a new owner starts with
              the starter credits and the first finished class pays its achievement's
              credits (Sir, Dec 13: "Credits, with starter credits"); no pack text on disk
  screen      the Classes tab unlocks and learns a class; the admin account (only) adds
              a dataset path and runs a lesson (Sir, Dec 13); Platform Home's Classes
              card opens it
Each roster line says exactly what went wrong.
"""
import json
import os
import shutil
import tempfile
import unittest

from engine.agora_classes import ClassDesk, load_packs, pack_hash, verify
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
AGAINST_CLASS = """A puppy is not a kind of dog.
A kitten is not small.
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
        # 'warm' has a sense of its own once a lesson uses it (Dec 17), not 'hot'
        check(any(r.startswith("mammal") and ("warm" in r or "hot" in r) for r in rl["rules"]),
              f"growth: a logician did not conclude mammals are warm from two ({rl['rules']})")
        check(not any("hot" in r for r in rp["rules"]),
              f"growth: a plain companion drew a rule from two cases ({rp['rules']})")
        check(any(r.startswith("mammal needs water") for r in rp["rules"]),
              f"growth: three mammals needing water gave no rule ({rp['rules']})")

        # evidence: a second read of the same file (Sir, Dec 16: it "reports the same
        # learning results") knows what it learned, adds no weight from the same source,
        # and says what changed ------------------------------------------------------
        lb = mt_b._language()
        kitchen_src = next(v for v in room_b.sources.values() if v["name"] == "kitchen.txt")
        first = []
        for key in kitchen_src["parts"]["0"]["known"]:
            s_, r_, o_, _ = key.split("|")
            e = lb.g.edge(s_, r_, o_)
            if e is not None:
                first.append((s_, r_, o_, e.total))
        again = room_b.learn(kitchen)
        check(again["known_before"] >= rb["taken_in"] and again["read_before"],
              f"evidence: a second reading knew {again['known_before']} of the "
              f"{rb['taken_in']} it learned the first time")
        lb = mt_b._language()
        grew = [(s_, r_, o_) for s_, r_, o_, t in first
                if lb.g.edge(s_, r_, o_) is not None and lb.g.edge(s_, r_, o_).total > t + 1e-9]
        check(not grew, f"evidence: the same file counted twice as evidence for {grew[:3]}")
        check("read this before" in describe(again) and "already knew" in describe(again),
              f"evidence: a second reading reported as a first ({describe(again)!r})")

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
        check(set(kept) == {"datasets", "lessons", "parts", "waiting", "sources"},
              f"transient: classroom.json keeps {sorted(kept)}")
        check(all(set(d) <= {"path", "name"} for d in kept["datasets"]),
              "transient: a dataset entry keeps more than its path and name")
        check(describe(ra).startswith("I read"), "screen: describe() doesn't speak as itself")

        # classes: packs, credits, learning a class -------------------------------
        from engine.agora_sync.offline_ai_agora_ledger import AgoraLedger
        packs = load_packs()
        check(len(packs) >= 5, f"classes: only {len(packs)} class packs bundled")
        for cid, p in packs.items():
            ok, why = verify(p)
            check(ok, f"classes: bundled pack {cid} refused ({why})")
        _, room_c, home_c = self.companion("classes", DEFAULT, ["companion"])
        ledger = AgoraLedger("classes", os.path.join(home_c, "agora"))

        class Achieved:
            def __init__(self):
                self.done = set()

            def has_achievement(self, kind):
                return kind.value in self.done

        got = Achieved()
        desk = ClassDesk(room_c, os.path.join(home_c, "classroom"), ledger=ledger,
                         achievements=got, starter_credits=120)
        check(desk.balance() == 120, f"classes: starter credits gave {desk.balance()}, not 120")
        lang, social = "class_language_001", "class_balance_001"
        ok, _ = desk.unlock(lang)
        check(ok and desk.balance() == 70,
              f"classes: unlocking a 50-credit class left {desk.balance()} of 120")
        ok, _ = desk.unlock(lang)
        check(ok and desk.balance() == 70, "classes: unlocking twice charged twice")
        ok, msg = desk.unlock("class_visual_001")
        check(not ok and desk.balance() == 70,
              f"classes: an 80-credit class unlocked with 70 credits ({msg})")
        card = {c["class_id"]: c for c in desk.catalog()}
        check(card[social]["needs"] == "your first meet",
              f"classes: the social class doesn't wait for a first meet ({card[social]})")
        check(all("statements" not in c for c in card.values()),
              "classes: the catalog hands out a pack's statements")
        ok, _ = desk.unlock(social)
        check(not ok, "classes: the social class unlocked before the first meet")
        got.done.add("first_meet")
        check(desk.missing(social) == "", "classes: the first meet didn't open the social class")
        try:
            desk.connect("class_phonetic_001")
            check(False, "classes: a class was learned without unlocking it")
        except ValueError:
            pass
        tampered = json.loads(json.dumps(packs[lang]))
        tampered["statements"][0] = "velvet: a rough fabric"
        check(not verify(tampered)[0], "classes: a pack with altered content was accepted")
        shared = json.loads(json.dumps(packs[lang]))
        shared["policy"]["transferable"] = True
        check(not verify(shared)[0], "classes: a pack that would travel in meets was accepted")
        desk.packs = dict(desk.packs, class_tampered=dict(tampered, class_id="class_tampered"))
        desk.unlocked["class_tampered"] = 0
        try:
            desk.connect("class_tampered")
            check(False, "classes: a tampered pack was learned")
        except ValueError:
            pass
        del desk.packs["class_tampered"], desk.unlocked["class_tampered"]

        growth_before = len(ledger.get_self_growth_library())
        rc = desk.learn(lang)
        check(rc["taken_in"] >= 15,
              f"classes: the language class taught only {rc['taken_in']} facts")
        check(rc.get("class_finished") and lang in desk.finished,
              "classes: reading the whole pack didn't finish the class")
        check(len(ledger.get_self_growth_library()) > growth_before,
              "classes: the finished class isn't in the Self Growth library")
        Lc = room_c.mt._language()
        from_class = [e for c in list(Lc.g.concepts) for e in Lc.g.edges(c)
                      if e.source == "class"]
        check(len(from_class) >= 10,
              f"classes: only {len(from_class)} links on the map are marked as class-learned")
        asked = {"what is a puppy?": "dog", "is a kitten small?": "yes",
                 "what is a cottage?": "house"}
        before_against = {q: (room_c.mt.answer(q) or "") for q in asked}
        check("dog" in before_against["what is a puppy?"],
              f"classes: after the class 'what is a puppy?' -> {before_against}")
        against = self.write("against.txt", AGAINST_CLASS)
        taken = [room_c.learn(against)["taken_in"] for _ in range(3)]
        after_against = {q: (room_c.mt.answer(q) or "") for q in asked}
        check(sum(taken) == 0 and after_against == before_against,
              f"classes: a dataset read three times overrode what a class taught "
              f"(took in {taken}; {before_against} -> {after_against})")
        again_desk = ClassDesk(room_c, os.path.join(home_c, "classroom"), ledger=ledger,
                               achievements=got, starter_credits=120)
        check(lang in again_desk.unlocked and lang in again_desk.finished,
              "classes: unlocks and finished classes were lost on reopen")
        check(again_desk.balance() == 70,
              f"classes: reopening granted starter credits again ({again_desk.balance()})")
        from engine.agora_classes import STARTER_CREDITS
        from engine.offline_ai_achievements import AchievementManager
        _, room_n, home_n = self.companion("new_owner", DEFAULT, ["companion"])
        ledger_n = AgoraLedger("new_owner", os.path.join(home_n, "agora"))
        desk_n = ClassDesk(room_n, os.path.join(home_n, "classroom"), ledger=ledger_n,
                           achievements=AchievementManager(None,
                                                           os.path.join(home_n, "ach")))
        check(STARTER_CREDITS >= 100 and desk_n.balance() == STARTER_CREDITS,
              f"classes: a new owner starts with {desk_n.balance()} credits")
        desk_n.unlock(lang)
        rn = desk_n.learn(lang)
        paid = sum(a["credits"] for a in rn.get("achievements", []))
        check(paid > 0 and desk_n.balance() == STARTER_CREDITS - 50 + paid,
              f"classes: the first finished class paid {rn.get('achievements')} "
              f"(balance {desk_n.balance()})")
        rn2 = desk_n.finish(desk_n.connect(lang))
        check(not rn2.get("achievements"), "classes: learning a class again paid again")

        pack_lines = [l for p in packs.values() for l in p["statements"]
                      if len(l.split()) >= 4]
        for dirpath, _, files in os.walk(home_c):
            for fn in files:
                with open(os.path.join(dirpath, fn), encoding="utf-8", errors="replace") as f:
                    body = f.read().lower()
                for line in pack_lines:
                    check(line.lower() not in body,
                          f"classes: {fn} keeps the pack line {line!r}")

        # screen: the Classes tab -------------------------------------------------
        try:
            os.environ.setdefault("KIVY_NO_ARGS", "1")
            from kivy.clock import Clock
            from app.ui.screens.classroom import ClassroomScreen
            _, room_s, _ = self.companion("screen", DEFAULT, ["companion"])
            screen = ClassroomScreen(name="classroom")
            screen.classroom = lambda: room_s
            screen.is_admin = lambda: False
            screen.refresh()
            check(not screen.add_path(kitchen) and screen.own_box.parent is None,
                  "screen: an owner who isn't the admin can add their own datasets")
            screen.is_admin = lambda: True
            screen.refresh()
            check(screen.own_box.parent is not None,
                  "screen: the admin account doesn't see its own datasets")
            check(screen.add_path(kitchen), "screen: adding a typed dataset path failed")
            check(not screen.add_path(os.path.join(self.root, "missing.txt")),
                  "screen: a missing file was added")
            check(len(room_s.datasets) == 1, f"screen: {len(room_s.datasets)} datasets listed")
            screen.learn(room_s.datasets[0], background=False)
            Clock.tick()
            check("learned" in screen.result_label.text,
                  f"screen: no result after Learn ({screen.result_label.text!r})")
            screen.remove(room_s.datasets[0])
            check(not room_s.datasets, "screen: Remove left the dataset listed")

            ledger_s = AgoraLedger("screen", os.path.join(self.root, "screen", "agora"))
            desk_s = ClassDesk(room_s, os.path.join(self.root, "screen", "classroom"),
                               ledger=ledger_s, starter_credits=60)
            screen.desk = lambda: desk_s
            screen.is_admin = lambda: False              # credits are for other owners
            screen.refresh()
            check(screen.credits_label.text == "60 credits",
                  f"screen: the balance shows {screen.credits_label.text!r}")
            check(len(screen.class_box.children) == len(desk_s.packs),
                  f"screen: {len(screen.class_box.children)} class cards shown")
            check(not screen.unlock("class_visual_001"),
                  "screen: an 80-credit class unlocked with 60 credits")
            check("costs 80" in screen.result_label.text,
                  f"screen: no word on the cost ({screen.result_label.text!r})")
            check(screen.unlock("class_conversation_001") and desk_s.balance() == 0,
                  f"screen: unlocking the 60-credit class left {desk_s.balance()}")
            screen.learn_class("class_conversation_001", background=False)
            Clock.tick()
            check("learned" in screen.result_label.text and
                  "class_conversation_001" in desk_s.finished,
                  f"screen: learning a class gave {screen.result_label.text!r}")
            # the admin account: every class open, nothing spent, no achievement needed
            screen.is_admin = lambda: True
            screen.refresh()
            spent_before = desk_s.balance()
            locked = [c["name"] for c in desk_s.catalog() if not c["unlocked"] or c["needs"]]
            check(desk_s.admin and not locked and "Admin" in screen.credits_label.text,
                  f"admin: classes still locked for the admin account {locked}")
            check(screen.unlock("class_visual_001") and desk_s.balance() == spent_before,
                  "admin: unlocking a class charged the admin account")
            screen.learn_class("class_visual_001", background=False)
            Clock.tick()
            check("class_visual_001" in desk_s.finished,
                  f"admin: the admin account couldn't learn a class ({screen.result_label.text!r})")

            from kivy.app import App
            from kivy.uix.label import Label
            from app.ui.screens.platform_home import PlatformHomeScreen

            class Manager:
                current = "platform_home"

            class FakeApp:
                screen_manager = Manager()

            real = App.get_running_app
            App.get_running_app = staticmethod(lambda: FakeApp)
            try:
                home = PlatformHomeScreen(name="platform_home")
                home._build_ui()
                # (Sir, Dec 14) the whole card is the button, labels included
                from kivy.uix.behaviors import ButtonBehavior
                cards = [w.parent for w in home.walk() if isinstance(w, Label)
                         and w.text == "Classes"]
                btns = [c for c in cards if isinstance(c, ButtonBehavior)]
                check(len(btns) == 1, f"screen: {len(btns)} pressable Classes cards")
                for b in btns:
                    b.dispatch("on_release")
                check(FakeApp.screen_manager.current == "classroom",
                      f"screen: the Classes card opened {FakeApp.screen_manager.current!r}")
            finally:
                App.get_running_app = real
        except ImportError as exc:                          # no Kivy on this machine
            bugs.append(f"screen: could not build the Classroom tab ({exc})")

        self.assertEqual(bugs, [], "Classroom bug roster:\n" + "\n".join(bugs))


if __name__ == "__main__":
    unittest.main()
