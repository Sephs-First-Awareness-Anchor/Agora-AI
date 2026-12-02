#!/usr/bin/env python3
"""
Build Agora's general-knowledge pack from WordNet
=================================================

Authored by Sunni (Sir) Morningstar and Cael Devo.

Agora starts life knowing everyday English: what common words mean and
how they relate (same as, opposite of, a kind of). This script builds
that pack once, on a developer machine, into
engine/data/general_knowledge.json. The app only reads the JSON; it
does not need WordNet or nltk.

Source: Princeton WordNet 3.0 (see engine/data/WORDNET_NOTICE.md).
Words are ranked by how often their senses occur in WordNet's own
tagged corpus counts, so the most common words come first.

Usage:
    pip install nltk
    python -c "import nltk; nltk.download('wordnet')"
    python tools/build_general_knowledge.py
"""

import json
import os
import re
import sys
from collections import defaultdict

from nltk.corpus import wordnet as wn

OUT = os.path.join(os.path.dirname(__file__), "..", "engine", "data", "general_knowledge.json")
MIN_COUNT = 1          # a word must occur at least once in the tagged corpus
MAX_SYNONYMS = 4
MAX_KINDS = 2
POS_CODE = {"n": "n", "v": "v", "a": "a", "s": "a", "r": "r"}

# Closed-class words WordNet leaves out. Known from birth, no meaning entry.
FUNCTION_WORDS = """
a an the and or but nor so yet if then than because although though while whereas
unless until since that this these those there here it its it's itself
i i'm i've i'll i'd me my mine myself we we're we've we'll we'd us our ours ourselves
you you're you've you'll you'd your yours yourself yourselves
he he's he'll he'd him his himself she she's she'll she'd her hers herself
they they're they've they'll they'd them their theirs themselves
who whom whose which what whatever whoever where when why how
is am are was were be been being isn't aren't wasn't weren't
do does did doing don't doesn't didn't done
have has had having haven't hasn't hadn't
will would shall should can could may might must won't wouldn't shouldn't can't cannot couldn't
to of in on at by for with from about as into onto over under up down out off
through between among across along around behind beyond during except inside outside
near toward towards upon within without against before after above below
not no yes yeah yep nope okay ok oh hey hi hello bye goodbye please thanks thank
some any all each every both either neither few many much more most other another such
own same just very really too also only even still already again ever never always
somebody someone something anybody anyone anything nobody nothing everybody everyone
everything somewhere anywhere nowhere everywhere gonna wanna gotta kinda sorta
let's that's what's where's who's how's there's here's
""".split()


def lemma_counts():
    counts = defaultdict(int)
    for synset in wn.all_synsets():
        for lemma in synset.lemmas():
            name = lemma.name().lower()
            if name.isalpha():
                counts[name] += lemma.count()
    return counts


def first_synsets(word):
    """The word's everyday senses, most used first.

    Senses are ordered by how often this word was tagged with them; names
    of particular places or people (the city of Nice) are left out.
    """
    senses = []
    for order, synset in enumerate(wn.synsets(word)):
        if synset.instance_hypernyms():
            continue
        lemma = next((l for l in synset.lemmas() if l.name().lower() == word), None)
        if lemma is None:
            continue
        senses.append((-lemma.count(), order, synset))
    return [s for _, _, s in sorted(senses, key=lambda t: (t[0], t[1]))]


def kinds_of(synset, in_vocab, word, limit):
    """What the sense is a kind of, climbing until a known word is found."""
    found, frontier = [], synset.hypernyms()
    for _ in range(4):
        nxt = []
        for hyper in frontier:
            name = next((l.name().lower() for l in hyper.lemmas()
                         if l.name().lower() in in_vocab and l.name().lower() != word), None)
            if name and name not in found:
                found.append(name)
            elif not name:
                nxt.extend(hyper.hypernyms())
        if found or not nxt:
            break
        frontier = nxt
    return found[:limit]


def plain_gloss(synset):
    """The definition's first clause, without a field label like "(physics)"."""
    gloss = synset.definition().split(";")[0].strip()
    return re.sub(r"^\([^)]*\)\s*", "", gloss)


def other_use(word, senses, pos):
    """The everyday sense of the word as another part of speech ("kind": caring).

    Kept when the corpus uses that sense at all and at least a fortieth as
    often as the first one (kind: 126 as a noun, 4 as caring),
    so "what does kind mean?" can give both a kind of thing and being kind.
    """
    def count(synset):
        lemma = next((l for l in synset.lemmas() if l.name().lower() == word), None)
        return lemma.count() if lemma else 0

    top = count(senses[0])
    for synset in senses[1:]:
        other = POS_CODE.get(synset.pos(), "n")
        if other != pos and count(synset) >= max(1, top / 40):
            return [other, plain_gloss(synset)]
    return None


def build():
    counts = lemma_counts()
    vocab = sorted((w for w, c in counts.items() if c >= MIN_COUNT),
                   key=lambda w: (-counts[w], w))
    in_vocab = set(vocab) | set(FUNCTION_WORDS)
    rank = {w: i for i, w in enumerate(vocab)}

    words = {}
    for word in vocab:
        senses = first_synsets(word)
        if not senses:
            continue
        top = senses[0]
        pos = POS_CODE.get(top.pos(), "n")
        gloss = plain_gloss(top)
        synonyms, opposites = [], []
        same_pos = [x for x in senses[:3] if POS_CODE.get(x.pos()) == pos][:2]
        for synset in same_pos:
            for lemma in synset.lemmas():
                other = lemma.name().lower()
                if other != word and other in in_vocab and other not in synonyms:
                    synonyms.append(other)
                for ant in lemma.antonyms():
                    a = ant.name().lower()
                    if lemma.name().lower() == word and a in in_vocab and a not in opposites:
                        opposites.append(a)
            for similar in synset.similar_tos():
                for lemma in similar.lemmas()[:1]:
                    other = lemma.name().lower()
                    if other != word and other in in_vocab and other not in synonyms:
                        synonyms.append(other)
        if pos == "a" and not opposites:
            # A satellite adjective's opposite sits on its head adjective.
            for similar in top.similar_tos():
                for lemma in similar.lemmas():
                    for ant in lemma.antonyms():
                        a = ant.name().lower()
                        if a in in_vocab and a not in opposites:
                            opposites.append(a)
        kinds = kinds_of(top, in_vocab, word, MAX_KINDS) if pos in ("n", "v") else []
        synonyms.sort(key=lambda w: rank.get(w, 10 ** 6))
        entry = [pos, gloss, synonyms[:MAX_SYNONYMS], opposites[:2], kinds[:MAX_KINDS]]
        also = other_use(word, senses, pos)
        if also:
            entry.append(also)
        words[word] = entry

    forms = {}
    for pos in ("n", "v", "a", "r"):
        for form, lemmas in wn._exception_map[pos].items():
            form = form.lower()
            if not form.isalpha():
                continue
            for lemma in lemmas:
                if lemma in words and form not in words:
                    forms[form] = lemma
                    break

    return {
        "source": "Princeton WordNet 3.0 (see WORDNET_NOTICE.md)",
        "order": [w for w in vocab if w in words],
        "function_words": FUNCTION_WORDS,
        "words": words,
        "forms": forms,
        "fields": ["pos", "gloss", "synonyms", "opposites", "kinds", "also"],
    }


def main():
    pack = build()
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(pack, f, separators=(",", ":"), ensure_ascii=True)
    size = os.path.getsize(OUT)
    print(f"{len(pack['words'])} words, {len(pack['forms'])} irregular forms, {size // 1024} KB -> {OUT}")


if __name__ == "__main__":
    sys.exit(main())
