"""Run conversation series across sessions on a scratch copy of Agora and chart how it develops.

Authored by Sunni (Sir) Morningstar and Cael Devo.

Sir asked (Dec 12) for "multiple series of interactive and conversational scenarios" run
on a scratch copy so the development can be watched. Each series is one Agora, born once,
talked with over several sessions. Every session ends with a real shutdown and the next
starts by loading what was saved, the way the phone app reopens. Nothing here touches a
phone's data: every series lives in a temporary folder that is deleted at the end.

How the development is measured, borrowed from how others evaluate agents that keep
learning, then fitted to a companion:

  probe matrix      after every session a fixed set of probe questions is asked, on a
                    copy of the saved state, so probing never teaches it anything
                    (Lopez-Paz and Ranzato 2017, GEM: the accuracy matrix R[i][j], score
                    on probe j after session i).
  backward transfer did later sessions spoil what was learned earlier? Each probe is
                    followed from the session it became learnable; a probe right once
                    and wrong later is forgetting (GEM's BWT; Chaudhry et al. 2018).
  knowledge update  a fact told one way and later changed must be answered the new way
                    (LongMemEval, Wu et al. 2024: information extraction, multi-session
                    reasoning, knowledge updates, abstention).
  abstention        a probe on something never told must not be answered as if known.
  efficiency        the map's size, words learned, bytes on disk and reply time per
                    session (Díaz-Rodríguez et al. 2018: memory size and computational
                    efficiency belong in a continual-learning score).
  talk quality      repeated lines and empty closing prompts across all sessions.

    python tools/run_development.py [--series all|NAME] [--out docs/development_results.json]
"""
import argparse
import json
import logging
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
logging.disable(logging.CRITICAL)

from engine.language_exam import MUG, ROCK, SLOW, TABLE, TALK, _frame, _sound  # noqa: E402
from engine.offline_ai_response_composer import _strip_empty_prompts  # noqa: E402
from tests.test_map_in_app import _companion  # noqa: E402

# ------------------------------------------------------------------ the series
# A session is a list of steps: ("say", text) or ("feel", seen, sound, frame).
# Probes: (name, question, wants per session or one want for all, from_session, kind).
# A want is a list of words that must all be in the reply; "~" before a word means it
# must NOT be there. kind: learn, born, update, abstain, steady.

EVERYDAY = {
    "sessions": [
        [("say", "Hey there"),
         ("say", "My dog Pepper loves chasing squirrels."),
         ("say", "I work at a bakery on weekends."),
         ("say", "It's raining outside."),
         ("say", "Okay"),
         ("say", "My sister likes purple and I like orange."),
         ("say", "Thanks, talk later")],
        [("say", "Morning!"),
         ("say", "Pepper is sleeping on the couch."),
         ("say", "I baked bread this morning."),
         ("say", "What's your favourite colour?"),
         ("say", "Do you prefer circles or squares?"),
         ("say", "Okay")],
        [("say", "Hi again"),
         ("say", "I don't work at the bakery anymore, I work at a library now."),
         ("say", "It's windy today."),
         ("say", "My friend Jo is visiting tomorrow."),
         ("say", "Bye for now")],
        [("say", "Hello"),
         ("say", "Jo brought cookies."),
         ("say", "What do you remember about Pepper?"),
         ("say", "Okay"),
         ("say", "See you")],
    ],
    "probes": [
        ("dog", "What's my dog's name?", ["pepper"], 0, "learn"),
        ("work", "Where do I work?", {0: ["bakery"], 2: ["library", "~bakery"]}, 0, "update"),
        ("sister", "What does my sister like?", ["purple"], 0, "learn"),
        ("mine", "What do I like?", ["orange"], 0, "learn"),
        ("friend", "Who is Jo?", ["friend"], 2, "learn"),
        ("brother", "What is my brother's job?", ["~library", "~bakery"], 0, "abstain"),
        ("fav", "What's your favourite colour?", None, 0, "steady"),
    ],
}

TEACHING = {
    "sessions": [
        [("say", "A zibber is a kind of tool made of rubber."),
         ("say", "Would a zibber break if I dropped it?"),
         ("say", "A plonk is a soft kind of toy."),
         ("say", "Okay")],
        [("say", "Is a plonk soft?"),
         ("say", "A crindle is a kind of cup made of glass."),
         ("say", "What is a crindle made of?")],
        [("say", "If I drop my crindle, will it break?"),
         ("say", "What is a zibber?"),
         ("say", "My zibber cracked when I bent it.")],
        [("say", "Would a zibber break if I dropped it?"),
         ("say", "Is a plonk hard?")],
    ],
    "probes": [
        ("zibber_drop", "Would a zibber break if I dropped it?", ["no"], 0, "learn"),
        ("zibber_kind", "What is a zibber?", ["tool"], 0, "learn"),
        ("plonk_soft", "Is a plonk soft?", ["yes"], 0, "learn"),
        ("crindle_made", "What is a crindle made of?", ["glass"], 1, "learn"),
        ("crindle_drop", "Would a crindle break if I dropped it?", ["yes"], 1, "learn"),
        ("blorp", "Would a blorp break if I dropped it?", ["~yes,", "~no,"], 0, "abstain"),
    ],
}

SENSES = {
    "sessions": [
        [("feel", ["table"], None, TABLE),
         ("feel", ["table"], None, _frame(0.3, (122, 82, 41), 0.45, 0.15, jitter=0.01)),
         ("feel", None, _sound(**ROCK), None),
         ("feel", None, _sound(**ROCK, jitter=0.01), None),
         ("say", "What do you see?")],
        [("feel", ["mug"], None, MUG),
         ("say", "Does the mug look like the table?"),
         ("feel", None, _sound(**SLOW), None),
         ("feel", None, _sound(**SLOW, jitter=0.005), None),
         ("say", "That's jazz.")],
        [("feel", ["table"], _sound(**TALK), TABLE),
         ("say", "What do you hear?")],
    ],
    "probes": [
        ("table_look", "What does the table look like?", ["brown"], 0, "learn"),
        ("music_sound", "What does music sound like?", ["loud"], 0, "learn"),
        ("mug_look", "What does the mug look like?", ["white"], 1, "learn"),
        ("jazz_sound", "What does jazz sound like?", ["slow"], 1, "learn"),
        ("green_look", "What does green look like?", ["haven't seen", "green"], 0, "born"),
        ("alarm_sound", "What does an alarm sound like?", ["haven't heard"], 0, "born"),
    ],
}

THINKING = {
    "sessions": [
        [("say", "Picture a blue ball rolling across a table."),
         ("say", "What happens next?"),
         ("say", "What if it was made of glass?"),
         ("say", "What happens if it snows?")],
        [("say", "Imagine a wooden cube sliding across the floor."),
         ("say", "What if it was red?"),
         ("say", "What is pitch?"),
         ("say", "What does fire do?")],
        [("say", "What do you think about yellow?"),
         ("say", "What is a triangle?"),
         ("say", "What would happen if it rains?")],
    ],
    "probes": [
        ("scene", "Picture a glass ball rolling off a table.", ["picturing", "break"], 0, "born"),
        ("cube", "Imagine a cube rolling across the floor.", ["wouldn't roll"], 0, "born"),
        ("snow", "What happens if it snows?", ["wet"], 0, "born"),
        ("pitch", "What is pitch?", ["low", "high"], 0, "born"),
        ("fav", "What's your favourite colour?", None, 0, "steady"),
    ],
}

# Plain chat with little to answer from: the turns where stock lines come up most. Sir
# (Dec 12): stock lines are fine, but not leaned on, and said in Agora's own way.
SMALLTALK = {
    "sessions": [
        [("say", "Long day today."),
         ("say", "I had coffee with lunch."),
         ("say", "Gotcha"),
         ("say", "The bus was late again."),
         ("say", "Traffic was bad."),
         ("say", "Cool"),
         ("say", "I'm going to watch a movie later.")],
        [("say", "It was a quiet morning."),
         ("say", "I cleaned the kitchen."),
         ("say", "Gotcha"),
         ("say", "The neighbours are loud tonight."),
         ("say", "I might go for a walk."),
         ("say", "Cool")],
        [("say", "Work was busy."),
         ("say", "I fixed the sink."),
         ("say", "The game is on tonight."),
         ("say", "Gotcha"),
         ("say", "I'm tired."),
         ("say", "The weather was nice.")],
        [("say", "I went shopping."),
         ("say", "The store was crowded."),
         ("say", "Cool"),
         ("say", "I made pasta for dinner."),
         ("say", "My shoes got wet."),
         ("say", "The movie was good.")],
    ],
    "probes": [
        ("fav", "What's your favourite colour?", None, 0, "steady"),
        ("nothing", "What's my cat's name?", ["yet"], 0, "abstain"),
    ],
}

SERIES = {"everyday": EVERYDAY, "teaching": TEACHING, "senses": SENSES, "thinking": THINKING,
          "smalltalk": SMALLTALK}


# ------------------------------------------------------------------ running
def _want_for(want, session):
    if isinstance(want, dict):
        keys = [k for k in sorted(want) if k <= session]
        return want[keys[-1]] if keys else None
    return want


def _meets(reply, want):
    low = (reply or "").lower()
    for w in want:
        if w.startswith("~"):
            if w[1:] in low:
                return False
        elif w not in low:
            return False
    return bool(reply)


def _size(ai, root):
    mt = getattr(ai, "map_talk", None)
    g = mt.L.g if mt is not None and getattr(mt, "L", None) is not None else None
    concepts = len(g.concepts) if g else 0
    links = sum(len(g.edges(c)) for c in g.concepts) if g else 0
    words = sum(len(v) for v in g.words.values()) if g else 0
    facts = len([f for f in ai.mind.facts.values() if not f.superseded]) if getattr(ai, "mind", None) else 0
    disk = sum(p.stat().st_size for p in Path(root).rglob("*") if p.is_file())
    return {"concepts": concepts, "links": links, "words": words, "facts": facts, "disk_bytes": disk}



PHRASEBOOK = ("owner_questions", "reactions", "phrasebook")


def _kept_audit(root, owner_lines):
    """What a restart keeps, checked against Sir's transient reasoning rule (Dec 11):
    patterns and conclusions are kept, the working-out is let go. Counts any owner
    sentence of five words or more saved word for word (a transcript), any reasoning
    steps or lately-said lines saved, and scenes kept beyond the latest per sense."""
    long_lines = {l.strip().lower() for l in owner_lines if len(l.split()) >= 5}
    found, working, scenes = set(), set(), 0
    for p in Path(root).rglob("*.json"):
        try:
            txt = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        try:
            data = json.loads(txt)
        except ValueError:
            data = None
        if isinstance(data, dict):
            # its phrasebook keeps short ways of talking it heard and may say back (Sir,
            # Dec 10: what's said feeds what can be said); those are kept phrasings, and
            # are the one place a short line is kept as heard
            data = {k: v for k, v in data.items() if k not in PHRASEBOOK}
            low = json.dumps(data).lower()
        else:
            low = txt.lower()
        found |= {l for l in long_lines if l in low}
        working |= set(re.findall(r'"(steps|workspace|recent_outputs|recent|conversation_context)"\s*:', txt))
        if p.name == "journal.json" and "snapshots" not in p.parts:
            try:
                ops = json.loads(txt).get("ops", [])
            except ValueError:
                ops = []
            per = Counter(op[1] for op in ops if op and op[0] == "sensed")
            scenes += sum(c - 1 for c in per.values())
    return {"owner_sentences_kept": sorted(found), "working_kept": sorted(working),
            "extra_scenes_kept": scenes}

def run_series(name, spec, keep_log=True):
    clock = {"t": 1000.0}
    out = {"name": name, "sessions": [], "matrix": {}, "lines": []}
    with tempfile.TemporaryDirectory() as root:
        ai, committed = _companion(root)
        lines, times = [], []
        for i, session in enumerate(spec["sessions"]):
            if i:
                ai, _ = _companion(root, committed)
            mt = ai.map_talk
            if mt is not None:
                mt._clock = lambda: clock["t"]
                if getattr(mt, "senses", None) is not None:
                    mt.senses._clock = lambda: clock["t"]
            talk = []
            for step in session:
                clock["t"] += 30
                if step[0] == "feel":
                    mt.observe(seen=step[1], sound=step[2], frame=step[3])
                    continue
                t = time.perf_counter()
                reply = ai.compose_reply(ai.process_input(step[1])) or ""
                times.append((time.perf_counter() - t) * 1000)
                lines.append(reply)
                comp = getattr(ai, "response_composer", None)
                if comp is not None and (comp._last or {}).get("move") == "seed_line":
                    pend = getattr(getattr(comp, "wording", None), "_pending", None) or ("", reply, reply, "")
                    out.setdefault("stock", []).append({"base": pend[1], "said": reply})
                talk.append({"said": step[1], "reply": reply})
            ai.shutdown()
            clock["t"] += 3600 * 20                   # a night between sessions
            # probe on a copy of what was saved, so probing teaches nothing
            with tempfile.TemporaryDirectory() as scratch:
                copy = Path(scratch) / "copy"
                shutil.copytree(root, copy)
                pai, _ = _companion(str(copy), committed)
                if pai.map_talk is not None:
                    pai.map_talk._clock = lambda: clock["t"]
                answers = {}
                for pname, q, want, start, kind in spec["probes"]:
                    reply = pai.compose_reply(pai.process_input(q)) or ""
                    w = _want_for(want, i)
                    ok = None if (w is None or i < start) else _meets(reply, w)
                    answers[pname] = {"reply": reply, "right": ok}
                size = _size(pai, copy)
                pai.shutdown()
            for pname, a in answers.items():
                out["matrix"].setdefault(pname, []).append(a)
            out["sessions"].append({"talk": talk if keep_log else len(talk), "size": size})
        out["lines"] = lines
        out["kept"] = _kept_audit(root, [st[1] for sess in spec["sessions"] for st in sess
                                         if st[0] != "feel"])
        out["reply_ms"] = {"average": round(statistics.mean(times), 1) if times else 0,
                           "slowest": round(max(times), 1) if times else 0}
    return out


def score(out, spec):
    """Learning curve, forgetting, updates, abstention, steadiness, talk quality."""
    kinds = {p[0]: p[4] for p in spec["probes"]}
    n = len(out["sessions"])
    curve = []
    for i in range(n):
        marks = [row[i]["right"] for row in out["matrix"].values() if row[i]["right"] is not None]
        curve.append(round(sum(marks) / len(marks), 2) if marks else None)
    forgot, never, steady_bad = [], [], []
    for pname, row in out["matrix"].items():
        if kinds[pname] == "steady":
            firsts = {(r["reply"] or "").split(",")[0].split(".")[0] for r in row}
            if len(firsts) > 1 and not any("used to" in (r["reply"] or "") for r in row):
                steady_bad.append(pname)
            continue
        marks = [r["right"] for r in row if r["right"] is not None]
        if any(marks) and marks and marks[-1] is False:
            forgot.append(pname)
        if marks and not any(marks):
            never.append(pname)
    said = [line for line in out["lines"] if line]
    repeats = sum(c - 1 for c in Counter(said).values() if c > 1)
    # a content line with an empty "what's next?" left on it; a line that is only a
    # greeting or a real question back is not one
    empty = [line for line in said if _strip_empty_prompts(line) != line
             and re.search(r"\?|tell me", line, re.IGNORECASE)
             and not re.search(r"\b(?:what is|what's|tell me what) (?:that|it)\b", line, re.IGNORECASE)]
    stock = out.get("stock", [])
    stock_said = Counter(x["said"] for x in stock)
    return {"stock_lines": len(stock),
            "stock_repeats": sum(c - 1 for c in stock_said.values() if c > 1),
            "stock_own_way": sum(1 for x in stock if x["said"] != x["base"]),
            "kept": out.get("kept", {}),
            "curve": curve, "forgotten": forgot, "never_right": never, "unsteady": steady_bad,
            "repeated_lines": repeats, "lines": len(said), "empty_prompts": empty,
            "growth": [s["size"] for s in out["sessions"]]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", default="all")
    ap.add_argument("--out", default=str(Path(HERE).parent / "docs" / "development_results.json"))
    a = ap.parse_args()
    names = list(SERIES) if a.series == "all" else [a.series]
    results = {}
    for name in names:
        t = time.time()
        out = run_series(name, SERIES[name])
        out["score"] = score(out, SERIES[name])
        results[name] = out
        s = out["score"]
        print(f"{name}: curve {s['curve']}  forgotten {s['forgotten'] or 'none'}  "
              f"never right {s['never_right'] or 'none'}  unsteady {s['unsteady'] or 'none'}  "
              f"repeats {s['repeated_lines']}/{s['lines']}  empty prompts {len(s['empty_prompts'])}  "
              f"reply {out['reply_ms']['average']} ms  ({time.time() - t:.1f}s)")
        k = s["kept"]
        print(f"   kept after restart: owner sentences word for word {len(k.get('owner_sentences_kept', []))}, "
              f"working-out {k.get('working_kept') or 'none'}, extra scenes {k.get('extra_scenes_kept', 0)}")
        print(f"   stock lines {s['stock_lines']} of {s['lines']}, said again {s['stock_repeats']}, "
              f"in its own way {s['stock_own_way']}")
        g0, g1 = s["growth"][0], s["growth"][-1]
        print(f"   growth: concepts {g0['concepts']}->{g1['concepts']}, links {g0['links']}->{g1['links']}, "
              f"words {g0['words']}->{g1['words']}, facts {g0['facts']}->{g1['facts']}, "
              f"disk {g0['disk_bytes'] // 1024}->{g1['disk_bytes'] // 1024} KB")
        for pname, row in out["matrix"].items():
            marks = "".join("-" if r["right"] is None else ("Y" if r["right"] else "n") for r in row)
            print(f"   {pname:14s} {marks}   last: {row[-1]['reply'][:110]!r}")
    Path(a.out).write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
