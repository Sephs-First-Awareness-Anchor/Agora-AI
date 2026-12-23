"""Agora's Classes: training packs an owner unlocks, and the companion learns from.

Authored by Sunni (Sir) Morningstar and Cael Devo.

The Agora platform design (AGORA_README "F. Classes", PLATFORM_BACKEND_SPEC "Class
Service", the Offline Engine Spec section 11) has a Classes tab on the platform: the owner
spends credits to unlock a class, the platform hands over a signed class pack, and the
device applies it to the AI. Class-learned knowledge is marked origin CLASS and is not
transferable, so it never travels to another companion in a meet. Sir (Dec 13): "in the
agora AI platform there was a tab for classrooms where users would buy little training
packs then connect ur Ai to the classroom to learn."

Until the platform service runs, the packs are bundled with the app (the spec's option A,
"bundled accelerators gated by entitlement"): engine/data/classes/*.json. Each pack is a
list of statements in the plain shapes the classroom reads, with a hash over its content
and the platform's signature; a pack whose content does not match its hash, or that is
not of CLASS origin, is refused.

Connecting the companion to a class runs the pack through the classroom
(engine/agora_classroom.py): what it takes in depends on its own abilities and on the pack,
what it learns grows its map and its reasoning, and the transient rule holds (the pack's
text is never copied into the companion's folders; only which classes are unlocked and
finished is kept here). Credits come from the companion's Agora ledger
(engine/agora_sync/offline_ai_agora_ledger.py), where a finished class goes into the Self
Growth library. Sir chose (Dec 13) "Credits, with starter credits": a new owner starts with
STARTER_CREDITS, and achievements earn more; a finished class checks the class
achievements (engine/offline_ai_achievements.py) and pays each new one's reward_credits
into the ledger.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

PACK_DIR = Path(__file__).resolve().parent / "data" / "classes"
FILE_NAME = "classes.json"
STARTER_CREDITS = 150          # a new owner's credits, enough for a pack or two (Sir, Dec 13:
                               # "Credits, with starter credits"); achievements earn more
ORIGIN = "class"               # the map's source for what a class taught
DOMAIN_CATEGORY = {            # what the ledger's Self Growth library files it under
    "words": "lexical_pattern", "audio": "audio_competency",
    "visual": "vision_competency", "knowledge": "lexical_pattern",
}
NEEDS = {"first_meet": "your first meet"}


def pack_hash(pack: Dict) -> str:
    body = {"class_id": pack.get("class_id"), "statements": list(pack.get("statements", []))}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def verify(pack: Dict) -> Tuple[bool, str]:
    """A class pack is applied only when it is the platform's and unaltered."""
    try:
        from engine.offline_ai_platform_client import PackVerifier
        if not PackVerifier("").verify_class_pack(pack):
            return False, "it isn't a signed class pack"
    except ImportError:
        if not str(pack.get("signature", "")).startswith("platform_sign_"):
            return False, "it isn't a signed class pack"
    if pack.get("policy", {}).get("transferable", False):
        return False, "a class pack must stay with its companion"
    if pack.get("pack_hash") != pack_hash(pack):
        return False, "its content doesn't match its signature"
    return True, ""


def load_packs(folder: Path = PACK_DIR) -> Dict[str, Dict]:
    packs = {}
    for f in sorted(Path(folder).glob("*.json")):
        try:
            with open(f, encoding="utf-8") as fh:
                p = json.load(fh)
            packs[p["class_id"]] = p
        except (OSError, ValueError, KeyError) as exc:
            logger.warning(f"[CLASSES] Unreadable pack {f.name}: {exc}")
    return packs


class ClassDesk:
    """The Classes tab's engine: the catalog, credits, unlocking, and connecting the
    companion to a class through its classroom."""

    def __init__(self, classroom, data_dir: str, ledger=None, achievements=None,
                 starter_credits: int = STARTER_CREDITS, packs: Optional[Dict] = None,
                 clock: Callable[[], float] = time.time):
        self.room = classroom
        self.data_dir = data_dir
        self.ledger = ledger
        self.achievements = achievements
        self.packs = packs if packs is not None else load_packs()
        self._clock = clock
        self.unlocked: Dict[str, float] = {}
        self.finished: Dict[str, float] = {}
        # The admin account isn't held to credits, achievements or unlocks (Sir, Dec 16:
        # "my admin account shouldn't be subject to the points unlocking"); the app
        # marks it, as it does for add-ons.
        self.admin = False
        self.starter_given = False
        self._load()
        if not self.starter_given and starter_credits > 0 and self.ledger is not None:
            self.ledger.grant_credits(int(starter_credits), "starter credits")
        if not self.starter_given:
            self.starter_given = True
            self.save()

    # ------------------------------------------------------------------ keeping
    def _path(self) -> str:
        return os.path.join(self.data_dir, FILE_NAME)

    def _load(self):
        try:
            with open(self._path(), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        self.unlocked = {k: float(v) for k, v in dict(d.get("unlocked", {})).items()}
        self.finished = {k: float(v) for k, v in dict(d.get("finished", {})).items()}
        self.starter_given = bool(d.get("starter_given", False))

    def save(self):
        os.makedirs(self.data_dir, exist_ok=True)
        tmp = self._path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"unlocked": self.unlocked, "finished": self.finished,
                       "starter_given": self.starter_given}, f, indent=1)
        os.replace(tmp, self._path())

    # ------------------------------------------------------------------ the catalog
    def balance(self) -> int:
        return int(self.ledger.get_credit_balance()) if self.ledger is not None else 0

    def missing(self, class_id: str) -> str:
        """What the owner still needs before this class can be unlocked, in words."""
        need = self.packs[class_id].get("requirements", {}).get("achievement")
        if not need or self.admin:
            return ""
        try:
            from engine.offline_ai_achievements import AchievementType
            if self.achievements is not None and \
                    self.achievements.has_achievement(AchievementType(need)):
                return ""
        except (ImportError, ValueError):
            pass
        return NEEDS.get(need, need.replace("_", " "))

    def catalog(self) -> List[Dict]:
        """Every class, as the tab shows it (never the pack's statements)."""
        out = []
        for cid, p in self.packs.items():
            out.append({"class_id": cid, "name": p.get("name", cid),
                        "description": p.get("description", ""),
                        "cost": int(p.get("cost", 0)), "domain": p.get("domain", ""),
                        "minutes": int(p.get("duration_minutes", 0)),
                        "unlocked": self.admin or cid in self.unlocked,
                        "finished": cid in self.finished,
                        "needs": self.missing(cid)})
        return out

    def unlock(self, class_id: str) -> Tuple[bool, str]:
        p = self.packs.get(class_id)
        if p is None:
            return False, "That class isn't offered."
        if class_id in self.unlocked or self.admin:
            return True, f"{p['name']} is already yours."
        need = self.missing(class_id)
        if need:
            return False, f"{p['name']} opens after {need}."
        cost = int(p.get("cost", 0))
        if cost and (self.ledger is None or not self.ledger.spend_credits(
                cost, f"class: {p['name']}")):
            return False, (f"{p['name']} costs {cost} credits and you have "
                           f"{self.balance()}.")
        self.unlocked[class_id] = round(self._clock())
        self.save()
        return True, f"Unlocked {p['name']}. Connect your companion to start."

    # ------------------------------------------------------------------ learning
    def connect(self, class_id: str, base=None) -> Dict:
        """Read the next lesson of a class on a still copy of the map (safe away from the
        conversation with a snapshot as base). Raises ValueError when it can't be taken."""
        p = self.packs.get(class_id)
        if p is None or (class_id not in self.unlocked and not self.admin):
            raise ValueError("Unlock this class first.")
        ok, why = verify(p)
        if not ok:
            raise ValueError(f"This class pack can't be used: {why}.")
        plan = self.room.study(f"class:{class_id}", p.get("name", class_id),
                               text="\n".join(p["statements"]), base=base, origin=ORIGIN)
        plan["class_id"] = class_id
        return plan

    def finish(self, plan: Dict) -> Dict:
        """Write the lesson onto the live map; when the whole pack has been read, the class
        is finished and goes into the ledger's Self Growth library."""
        report = self.room.apply(plan)
        cid = plan.get("class_id", "")
        if cid and plan.get("part", 0) + 1 >= plan.get("parts", 1) and cid not in self.finished:
            self.finished[cid] = round(self._clock())
            self.save()
            report["class_finished"] = True
            if self.ledger is not None:
                try:
                    from engine.agora_sync.offline_ai_agora_ledger import ExchangeCategory
                    cats = sorted({DOMAIN_CATEGORY.get(d, "lexical_pattern")
                                   for d in report.get("by_domain", {})} or
                                  {DOMAIN_CATEGORY.get(self.packs[cid].get("domain"),
                                                       "lexical_pattern")})
                    self.ledger.log_class_completion(
                        cid, self.packs[cid].get("name", cid),
                        [ExchangeCategory(c) for c in cats], credits_cost=0)
                except Exception as exc:
                    logger.warning(f"[CLASSES] Completion not logged: {exc}")
            report["achievements"] = self._reward(cid)
        return report

    def _reward(self, class_id: str) -> List[Dict]:
        """Check the class achievements and pay each new one's reward into the ledger."""
        check = getattr(self.achievements, "check_class_achievements", None)
        if check is None:
            return []
        out = []
        try:
            from engine.offline_ai_achievements import ACHIEVEMENT_DEFINITIONS
            for ach in check(class_id) or []:
                reward = int(ACHIEVEMENT_DEFINITIONS.get(ach.achievement_type, {})
                             .get("reward_credits", 0))
                if reward and self.ledger is not None:
                    self.ledger.grant_credits(reward, f"achievement: {ach.name}")
                out.append({"name": ach.name, "credits": reward})
        except Exception as exc:
            logger.warning(f"[CLASSES] Achievements not checked: {exc}")
        return out

    def learn(self, class_id: str) -> Dict:
        return self.finish(self.connect(class_id))
