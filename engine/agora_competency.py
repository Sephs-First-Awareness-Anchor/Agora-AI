#!/usr/bin/env python3
"""
Agora competency ledger
=======================
Agora AI Platform - Offline Engine

Authored by Sunni (Sir) Morningstar and Cael Devo.

Every domain learns the way speech does:

    1. a form is observed (a word read, a word shape heard, a thing seen,
       a word bound to a thing seen),
    2. each observation adds to its count, and its confidence is
       count / threshold,
    3. at the threshold the form becomes stable (known), and
    4. the threshold is the same rule the lexicon uses for words:
       max(3, round(5 / gain)), where gain is this companion's
       specialization gain for that domain.

Every domain also starts with a basic level of competency at birth: its
seed forms are known from the start, and its level begins at a basic
floor scaled by the domain gain. What it learns afterwards raises the
level from there.

Levels feed behaviour: the response composer weighs each kind of reply
by the competency of the domain it draws on, and the vision genome grows
when a seen thing becomes stable (not frame by frame).
"""

import json
import logging
import os
from pathlib import Path
from typing import Dict, Iterable, Optional

logger = logging.getLogger(__name__)

# Domain -> specialization gain it grows with
DOMAIN_GAINS = {
    "literacy": "lexical",    # words, read or heard
    "audio": "audio",         # sound shapes of heard words
    "visual": "visual",       # things seen by the camera
    "grounding": "memory",    # words tied to things seen
}
DOMAINS = tuple(DOMAIN_GAINS)

# Same base as the lexicon: five observations make a form stable.
BASE_OBSERVATIONS = 5

# Level at birth before the gain is applied, and its bounds.
BASIC_LEVEL = 0.2
BASIC_LEVEL_RANGE = (0.12, 0.32)

# Learned stable forms needed to cover half the distance from basic to full.
GROWTH_HALF = {"literacy": 120, "audio": 60, "visual": 30, "grounding": 25}

FILE_NAME = "competency_state.json"


def stability_threshold(gain: float) -> int:
    """Observations needed before a form is stable (the lexicon's rule)."""
    try:
        g = float(gain)
    except (TypeError, ValueError):
        g = 1.0
    return max(3, round(BASE_OBSERVATIONS / max(0.5, g)))


def basic_level(gain: float) -> float:
    """Competency a domain has at birth, scaled by its gain."""
    try:
        g = float(gain)
    except (TypeError, ValueError):
        g = 1.0
    low, high = BASIC_LEVEL_RANGE
    return round(max(low, min(high, BASIC_LEVEL * g)), 3)


class DomainCompetency:
    """One domain's counts, stable forms and level."""

    def __init__(self, domain: str, gain: float = 1.0, seeds: Iterable[str] = ()):
        self.domain = domain
        self.gain = float(gain)
        self.threshold = stability_threshold(self.gain)
        self.seeds = sorted(set(seeds))
        self.counts: Dict[str, int] = {}
        self.stable = set(self.seeds)

    # -- learning ---------------------------------------------------------
    def observe(self, form: str, times: int = 1) -> bool:
        """Count an observation. Returns True when the form just became stable."""
        if not form:
            return False
        if form in self.stable:
            self.counts[form] = self.counts.get(form, 0) + times
            return False
        self.counts[form] = self.counts.get(form, 0) + times
        if self.counts[form] >= self.threshold:
            self.stable.add(form)
            return True
        return False

    def mark_stable(self, form: str) -> bool:
        """Record a form another learner already made stable (e.g. the lexicon)."""
        if not form or form in self.stable:
            return False
        self.stable.add(form)
        self.counts[form] = max(self.counts.get(form, 0), self.threshold)
        return True

    def confidence(self, form: str) -> float:
        if form in self.stable:
            return 1.0
        return round(min(1.0, self.counts.get(form, 0) / self.threshold), 3)

    def is_known(self, form: str) -> bool:
        return form in self.stable

    def set_gain(self, gain: float):
        """Gain changes the threshold for forms still being learned."""
        self.gain = float(gain)
        self.threshold = stability_threshold(self.gain)

    # -- level ------------------------------------------------------------
    @property
    def learned(self) -> int:
        return len(self.stable.difference(self.seeds))

    @property
    def level(self) -> float:
        base = basic_level(self.gain)
        half = GROWTH_HALF.get(self.domain, 50)
        n = self.learned
        return round(base + (1.0 - base) * n / (n + half), 3)

    # -- persistence ------------------------------------------------------
    def to_dict(self) -> dict:
        return {"domain": self.domain, "gain": self.gain, "seeds": self.seeds,
                "counts": self.counts, "stable": sorted(self.stable)}

    @classmethod
    def from_dict(cls, data: dict) -> "DomainCompetency":
        d = cls(data.get("domain", ""), data.get("gain", 1.0), data.get("seeds", []))
        d.counts = {k: int(v) for k, v in (data.get("counts") or {}).items()}
        d.stable = set(data.get("stable") or []) | set(d.seeds)
        return d


class CompetencyLedger:
    """All domains together, saved beside the companion's other learning."""

    def __init__(self, gains: Optional[Dict[str, float]] = None,
                 seeds: Optional[Dict[str, Iterable[str]]] = None,
                 path: Optional[str] = None):
        gains = gains or {}
        seeds = seeds or {}
        self.path = Path(path) if path else None
        self.domains: Dict[str, DomainCompetency] = {
            name: DomainCompetency(name, gains.get(gain_key, 1.0), seeds.get(name, ()))
            for name, gain_key in DOMAIN_GAINS.items()
        }

    @classmethod
    def load(cls, path: str, gains: Optional[Dict[str, float]] = None,
             seeds: Optional[Dict[str, Iterable[str]]] = None) -> "CompetencyLedger":
        """Load saved progress, or start from birth level if none is saved."""
        ledger = cls(gains, seeds, path)
        file = Path(path) / FILE_NAME
        if file.exists():
            try:
                with open(file, "r") as f:
                    data = json.load(f)
                for name, saved in (data.get("domains") or {}).items():
                    if name in ledger.domains:
                        restored = DomainCompetency.from_dict(saved)
                        fresh = ledger.domains[name]
                        # The current gain and seeds win; learned progress is kept.
                        restored.set_gain(fresh.gain)
                        restored.seeds = fresh.seeds
                        restored.stable |= set(fresh.seeds)
                        ledger.domains[name] = restored
            except Exception as e:
                logger.error(f"[COMPETENCY] Could not load {file}: {e}")
        return ledger

    def save(self):
        if not self.path:
            return
        try:
            self.path.mkdir(parents=True, exist_ok=True)
            file = self.path / FILE_NAME
            with open(file, "w") as f:
                json.dump(self.to_dict(), f, indent=2)
                f.flush()
                os.fsync(f.fileno())
        except Exception as e:
            logger.error(f"[COMPETENCY] Could not save: {e}")

    def __getitem__(self, domain: str) -> DomainCompetency:
        return self.domains[domain]

    def observe(self, domain: str, form: str, times: int = 1) -> bool:
        d = self.domains.get(domain)
        return d.observe(form, times) if d else False

    def level(self, domain: str) -> float:
        d = self.domains.get(domain)
        return d.level if d else 0.0

    def levels(self) -> Dict[str, float]:
        return {name: d.level for name, d in self.domains.items()}

    def level_for_gain_domain(self, gain_domain: str) -> Optional[float]:
        """Level of the competency that grows with a composer gain domain."""
        for name, gain_key in DOMAIN_GAINS.items():
            if gain_key == gain_domain:
                return self.domains[name].level
        return None

    def sync_literacy(self, lexicon) -> int:
        """Take the lexicon's word learning as the literacy record.

        Words already follow this rule inside the lexicon, so literacy reads
        its stable words and candidate counts instead of counting twice.
        """
        d = self.domains["literacy"]
        added = 0
        try:
            d.threshold = int(getattr(lexicon, "STABILITY_THRESHOLD", d.threshold))
            for word in list(getattr(lexicon, "entries", {}) or {}):
                if d.mark_stable(word):
                    added += 1
            for word, cand in list((getattr(lexicon, "candidates", {}) or {}).items()):
                d.counts[word] = max(d.counts.get(word, 0),
                                     int(getattr(cand, "occurrence_count", 0)))
        except Exception as e:
            logger.debug(f"[COMPETENCY] Literacy sync skipped: {e}")
        return added

    def to_dict(self) -> dict:
        return {"domains": {n: d.to_dict() for n, d in self.domains.items()},
                "levels": self.levels()}
