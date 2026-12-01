"""
Ephemeral "Town Fevers" & Contained Local Speculative Events.

Architectural Design:
- Uses an extensible Base Class (`ActiveTownFever`) + decorator registry (`@register_town_fever`)
  so new one-off town events can be dropped in without modifying `play_game.py` or core simulation loops.
- Strict Zero-Inventory Rule: All speculative holdings exist strictly as local paper chits,
  exchange pouches, auction receipts, or underwriting contracts valid ONLY in that city during the fever.
  Nothing is ever added to `player.inventory`.
"""

from __future__ import annotations
import random
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Tuple, Type, ClassVar

from .models import (
    City,
    SettlementTier,
    CrossingType,
    BridgeStatus,
)
from .mercenaries import MercenaryTrait


@dataclass
class FeverAction:
    """Generic UI action descriptor rendered dynamically by play_game.py."""
    action_id: str
    label: str
    description: str
    gold_cost: float = 0.0
    advances_day: bool = False
    requires_amount_input: bool = False
    min_amount: float = 1.0
    max_amount: float = 1.0
    amount_unit: str = "gold"
    enabled: bool = True
    disabled_reason: str = ""
    style: str = "white"


TOWN_FEVER_REGISTRY: Dict[str, Type["ActiveTownFever"]] = {}


def register_town_fever(cls: Type["ActiveTownFever"]) -> Type["ActiveTownFever"]:
    """Decorator registering an ActiveTownFever subclass by its `fever_type` key."""
    if not getattr(cls, "fever_type", None):
        raise ValueError(f"Town fever subclass {cls.__name__} must define a non-empty `fever_type`.")
    TOWN_FEVER_REGISTRY[cls.fever_type] = cls
    return cls


class ActiveTownFever(ABC):
    """
    Abstract Base Class for localized 3-6 day speculative Town Fevers.
    Subclasses register via `@register_town_fever` and drive UI rendering generically
    via `get_status_panel()`, `get_available_actions()`, `execute_action()`,
    `investigate_clue()`, `on_day_tick()`, and `resolve_payout()`.
    """
    fever_type: ClassVar[str] = ""
    display_category: ClassVar[str] = "Local Speculation"

    def __init__(
        self,
        fever_id: str,
        title: str,
        subtitle: str,
        city_id: str,
        city_name: str,
        start_day: int,
        duration_days: int,
    ):
        self.fever_id = fever_id
        self.title = title
        self.subtitle = subtitle
        self.city_id = city_id
        self.city_name = city_name
        self.start_day = start_day
        self.duration_days = duration_days
        self.expiry_day = start_day + duration_days
        self.status: str = "ACTIVE"  # "ACTIVE", "RESOLVED", "COLLAPSED", "EXPIRED"
        self.player_invested_gold: float = 0.0
        self.player_returned_gold: float = 0.0
        self.clues_discovered: List[str] = []
        self.rival_participants: Dict[str, Dict[str, Any]] = {}
        self.event_log: List[str] = []
        self.resolved_summary: str = ""
        self._recorded_to_chronicle: bool = False

    @classmethod
    def can_spawn(cls, city: City, world: Any, day: int) -> bool:
        """Default eligibility: TOWN and METROPOLIS settlements only."""
        return getattr(city, "tier", None) in (SettlementTier.TOWN, SettlementTier.METROPOLIS)

    @classmethod
    @abstractmethod
    def create_instance(cls, city: City, world: Any, day: int, rng: random.Random) -> "ActiveTownFever":
        """Factory constructor for spawning a new fever instance in `city`."""

    @abstractmethod
    def get_status_panel(self, player: Any, world: Any, day: int) -> Dict[str, Any]:
        """Returns generic UI panel data (no subclass inspection needed in caller)."""

    @abstractmethod
    def get_available_actions(self, player: Any, world: Any, day: int) -> List[FeverAction]:
        """Returns generic menu actions available to the player on `day`."""

    @abstractmethod
    def execute_action(
        self,
        action_id: str,
        player: Any,
        world: Any,
        ledger: Any,
        day: int,
        amount: float = 1.0,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        """Executes a player action chosen from `get_available_actions()`."""

    @abstractmethod
    def investigate_clue(
        self,
        player: Any,
        world: Any,
        ledger: Any,
        day: int,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        """Investigates hidden odds/heat/decree lean/crate bounds using coin or intelligence."""

    @abstractmethod
    def on_day_tick(
        self,
        city: City,
        world: Any,
        ledger: Any,
        day: int,
        player: Optional[Any] = None,
        caravans: Optional[List[Any]] = None,
        rng: Optional[random.Random] = None,
    ) -> Optional[str]:
        """Advances daily fever progression, rival reactions, and expiration/collapse checks."""

    @abstractmethod
    def resolve_payout(
        self,
        player: Optional[Any],
        world: Any,
        ledger: Any,
        day: int,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        """Settles open local positions in gold and closes the fever."""

    def has_open_player_position(self) -> bool:
        return False

    def on_player_depart_city(
        self, player: Any, world: Any, ledger: Any, day: int
    ) -> Optional[str]:
        """
        Called when the player departs `city_id` while the fever is still ACTIVE.
        Ensures any local paper positions are closed cleanly without leaving town.
        """
        return None

    def _has_merc_trait(self, player: Any, trait_name: str) -> bool:
        if not player:
            return False
        return any(m.has_trait(trait_name) for m in getattr(player, "mercenaries", []))

    def _record_speculation_result(
        self,
        player: Optional[Any],
        ledger: Any,
        day: int,
        event_type: str,
        summary: str,
        invested: float,
        returned: float,
        details: Optional[Dict[str, Any]] = None,
        actors: Optional[List[str]] = None,
    ):
        net = round(returned - invested, 2)
        payload_details = {
            "fever_id": self.fever_id,
            "fever_type": self.fever_type,
            "title": self.title,
            "city_id": self.city_id,
            "invested_gold": round(invested, 2),
            "returned_gold": round(returned, 2),
            "net_profit": net,
            **(details or {}),
        }
        if player is not None:
            hist = getattr(player, "speculation_history", None)
            if hist is not None and not self._recorded_to_chronicle:
                hist.append({"day": day, "event_type": event_type, "summary": summary, **payload_details})
            if hasattr(player, "log_journey"):
                player.log_journey(
                    day=day,
                    location_id=self.city_id,
                    action_type=event_type,
                    summary=summary,
                    details=payload_details,
                )
        if ledger is not None:
            ledger.record_event(
                day=day,
                location_id=self.city_id,
                event_type=event_type,
                mechanical_delta=payload_details,
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=actors or ([player.name, self.city_name] if player else [self.city_name]),
            )
        self._recorded_to_chronicle = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fever_id": self.fever_id,
            "fever_type": self.fever_type,
            "title": self.title,
            "subtitle": self.subtitle,
            "city_id": self.city_id,
            "city_name": self.city_name,
            "start_day": self.start_day,
            "duration_days": self.duration_days,
            "expiry_day": self.expiry_day,
            "status": self.status,
            "player_invested_gold": round(self.player_invested_gold, 2),
            "player_returned_gold": round(self.player_returned_gold, 2),
            "net_profit": round(self.player_returned_gold - self.player_invested_gold, 2),
            "clues_discovered": list(self.clues_discovered),
            "rival_participants": dict(self.rival_participants),
            "resolved_summary": self.resolved_summary,
        }


# ---------------------------------------------------------------------------
# 1. PYRITE_TULIP_MANIA (Spice & Wolf Vol. 3 Greater-Fool Curio Craze)
# ---------------------------------------------------------------------------

PYRITE_CURIO_VARIANTS = [
    ("Fool's Gold Pyrite Shards", "Gilt-Pyrite Chits"),
    ("Carved Ambergris Curios", "Ambergris Exchange Chits"),
    ("Striped Aurelian Bulbs", "Aurelian Bulb Receipts"),
]


@register_town_fever
class PyriteTulipManiaFever(ActiveTownFever):
    fever_type = "PYRITE_TULIP_MANIA"
    display_category = "Speculative Bubble"

    def __init__(
        self,
        fever_id: str,
        city_id: str,
        city_name: str,
        start_day: int,
        duration_days: int,
        curio_name: str,
        chit_name: str,
        initial_price: float,
        pop_threshold: float,
    ):
        super().__init__(
            fever_id=fever_id,
            title=f"The {curio_name} Craze",
            subtitle=f"Back-alley brokers and guild clerks are bidding up bearer {chit_name} in {city_name}.",
            city_id=city_id,
            city_name=city_name,
            start_day=start_day,
            duration_days=duration_days,
        )
        self.curio_name = curio_name
        self.chit_name = chit_name
        self.lot_price = round(initial_price, 1)
        self.peak_price = self.lot_price
        self.price_history: List[float] = [self.lot_price]
        self.bubble_heat: float = 0.18
        self.pop_threshold: float = pop_threshold
        self.public_frenzy_stage: str = "EARLY_WHISPERS"  # EARLY_WHISPERS, GUILD_BUYING, TAVERN_MANIA, COLLAPSE
        self.player_lots: int = 0
        self.player_cost_basis: float = 0.0
        self.last_investigated_day: int = -1

    @classmethod
    def create_instance(cls, city: City, world: Any, day: int, rng: random.Random) -> "PyriteTulipManiaFever":
        curio_name, chit_name = rng.choice(PYRITE_CURIO_VARIANTS)
        dur = rng.randint(4, 6)
        init_p = round(rng.uniform(24.0, 36.0), 1)
        pop_thresh = round(rng.uniform(0.84, 1.05), 2)
        return cls(
            fever_id=f"fever_pyrite_{city.city_id}_{day}",
            city_id=city.city_id,
            city_name=city.name,
            start_day=day,
            duration_days=dur,
            curio_name=curio_name,
            chit_name=chit_name,
            initial_price=init_p,
            pop_threshold=pop_thresh,
        )

    def has_open_player_position(self) -> bool:
        return self.player_lots > 0 and self.status == "ACTIVE"

    def get_status_panel(self, player: Any, world: Any, day: int) -> Dict[str, Any]:
        days_left = max(0, self.expiry_day - day)
        stage_labels = {
            "EARLY_WHISPERS": "Early Whispers (Quiet brokers testing bids)",
            "GUILD_BUYING": "Guild Vault Buying (Heavy silver entering the room)",
            "TAVERN_MANIA": "Tavern Mania (Feverish street bidding & credit chits)",
            "COLLAPSE": "CRASHED (-80% panic liquidation)",
        }
        status_lines = [
            f"Bearer Instrument: {self.chit_name} (valid locally in {self.city_name} only)",
            f"Current Lot Price: {self.lot_price:.1f}g / chit (Trend: {' -> '.join(f'{p:.1f}g' for p in self.price_history[-4:])})",
            f"Street Mood: {stage_labels.get(self.public_frenzy_stage, self.public_frenzy_stage)}",
        ]
        if self.rival_participants:
            r_notes = []
            for rdata in self.rival_participants.values():
                if rdata["lots"] > 0:
                    r_notes.append(f"{rdata['captain_name']} holds {rdata['lots']} chits")
                elif rdata.get("cashed_out"):
                    r_notes.append(f"{rdata['captain_name']} cashed out ({rdata['net']:+.0f}g)")
            if r_notes:
                status_lines.append("Rival Brokers: " + "; ".join(r_notes))

        position_lines = []
        if self.player_lots > 0:
            mkt_val = round(self.player_lots * self.lot_price, 1)
            unreal = round(mkt_val - self.player_cost_basis, 1)
            position_lines.append(
                f"Holding {self.player_lots} {self.chit_name} | Paid {self.player_cost_basis:.1f}g | "
                f"Live Bid Value: {mkt_val:.1f}g ({unreal:+.1f}g)"
            )
        else:
            position_lines.append(f"No {self.chit_name} held.")

        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "category": self.display_category,
            "days_left": days_left,
            "status_lines": status_lines,
            "position_lines": position_lines,
            "clues": list(self.clues_discovered),
            "recent_logs": list(self.event_log[-4:]),
        }

    def get_available_actions(self, player: Any, world: Any, day: int) -> List[FeverAction]:
        if self.status != "ACTIVE":
            return []
        max_buy = int(player.gold // max(1.0, self.lot_price))
        actions: List[FeverAction] = [
            FeverAction(
                action_id="BUY_LOT",
                label=f"Buy {self.chit_name} ({self.lot_price:.1f}g/chit)",
                description="Purchase local paper chits backed by gold (never touches wagon cargo).",
                gold_cost=self.lot_price,
                requires_amount_input=True,
                min_amount=1.0,
                max_amount=float(max(1, max_buy)),
                amount_unit="chits",
                enabled=(max_buy >= 1),
                disabled_reason=f"Need at least {self.lot_price:.1f}g to buy 1 chit." if max_buy < 1 else "",
                style="green",
            ),
            FeverAction(
                action_id="CASH_OUT",
                label=f"Cash Out All Chits ({self.player_lots} x {self.lot_price:.1f}g = {self.player_lots * self.lot_price:.1f}g)",
                description="Dump your paper chits back onto local buyers for immediate silver.",
                enabled=(self.player_lots > 0),
                disabled_reason="You hold no chits to cash out." if self.player_lots <= 0 else "",
                style="yellow",
            ),
            FeverAction(
                action_id="INVESTIGATE",
                label="Gauge Crowd Sentiment (Cost: 5g)",
                description="Buy ale around the exchange stalls to check if Guild vaults or drunk cobblers are bidding.",
                gold_cost=5.0,
                enabled=(player.gold >= 5.0 and self.last_investigated_day != day),
                disabled_reason=(
                    "Already gauged today's crowd sentiment." if self.last_investigated_day == day
                    else ("Need 5g." if player.gold < 5.0 else "")
                ),
                style="cyan",
            ),
            FeverAction(
                action_id="HOLD_DAY",
                label="Hold Position & Wait 1 Day",
                description="Stay in town overnight to watch tomorrow's craze quote advance.",
                advances_day=True,
                style="white",
            ),
        ]
        return actions

    def investigate_clue(
        self, player: Any, world: Any, ledger: Any, day: int, rng: Optional[random.Random] = None
    ) -> Dict[str, Any]:
        cost = 5.0
        if player.gold < cost:
            return {"success": False, "message": "Need 5.0g to gauge tavern and exchange sentiment."}
        player.gold = round(player.gold - cost, 2)
        self.last_investigated_day = day

        headroom = self.pop_threshold - self.bubble_heat
        if headroom > 0.35:
            clue = (
                f"[Day {day}] Quiet Guild Factors are still locking away {self.curio_name} in heavy silver. "
                f"Street cobblers aren't speculating yet — the bubble has room to swell."
            )
            imminent = False
        elif headroom > 0.16:
            clue = (
                f"[Day {day}] Apprentice clerks and bakers are pawning silver spoons to bid up chits, "
                f"while sharp guild factors are quietly thinning their holdings."
            )
            imminent = False
        else:
            clue = (
                f"[Day {day}] URGENT WARNING: Drunks and street-sweepers are buying chits on chalked tavern credit "
                f"while Guild vaults have stopped bidding! An -80% collapse is imminent!"
            )
            imminent = True

        self.clues_discovered.append(clue)
        return {"success": True, "clue": clue, "collapse_imminent": imminent, "headroom": round(headroom, 2), "message": clue}

    def execute_action(
        self,
        action_id: str,
        player: Any,
        world: Any,
        ledger: Any,
        day: int,
        amount: float = 1.0,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        if self.status != "ACTIVE":
            return {"success": False, "advances_day": False, "message": "This craze has already collapsed or ended."}

        if action_id == "BUY_LOT":
            lots = max(1, int(round(amount)))
            cost = round(lots * self.lot_price, 2)
            if player.gold < cost:
                return {"success": False, "advances_day": False, "message": f"Need {cost:.1f}g for {lots} chits."}
            player.gold = round(player.gold - cost, 2)
            self.player_lots += lots
            self.player_cost_basis = round(self.player_cost_basis + cost, 2)
            self.player_invested_gold = round(self.player_invested_gold + cost, 2)
            msg = f"Bought {lots} {self.chit_name} at {self.lot_price:.1f}g each ({cost:.1f}g)."
            self.event_log.append(f"Day {day}: {msg}")
            return {"success": True, "advances_day": False, "message": msg}

        if action_id == "CASH_OUT":
            if self.player_lots <= 0:
                return {"success": False, "advances_day": False, "message": "No chits held to cash out."}
            proceeds = round(self.player_lots * self.lot_price, 2)
            lots_sold = self.player_lots
            basis = self.player_cost_basis
            net = round(proceeds - basis, 2)
            player.gold = round(player.gold + proceeds, 2)
            self.player_returned_gold = round(self.player_returned_gold + proceeds, 2)
            self.player_lots = 0
            self.player_cost_basis = 0.0

            ev_type = "PYRITE_BUBBLE_CASHED_OUT" if net >= 0 else "CAUGHT_IN_MANIA_CRASH"
            msg = (
                f"Cashed out {lots_sold} {self.chit_name} in {self.city_name} at {self.lot_price:.1f}g each "
                f"for {proceeds:.1f}g (Net vs cost basis: {net:+.1f}g)!"
            )
            self.event_log.append(f"Day {day}: {msg}")
            if abs(net) >= 1.0 or lots_sold > 0:
                self._record_speculation_result(
                    player, ledger, day, ev_type, msg, basis, proceeds,
                    details={"lots_sold": lots_sold, "exit_price": self.lot_price},
                )
            return {"success": True, "advances_day": False, "proceeds": proceeds, "net_profit": net, "message": msg}

        if action_id == "INVESTIGATE":
            res = self.investigate_clue(player, world, ledger, day, rng=rng)
            res["advances_day"] = False
            return res

        if action_id == "HOLD_DAY":
            return {"success": True, "advances_day": True, "message": "Waiting in town until tomorrow's exchange bell."}

        return {"success": False, "advances_day": False, "message": f"Unknown fever action '{action_id}'."}

    def _step_rivals_in_mania(self, city: City, day: int, caravans: Optional[List[Any]], ledger: Any, r: random.Random):
        if not caravans:
            return
        for rv in caravans:
            if getattr(rv, "status", "ACTIVE") != "ACTIVE" or getattr(rv, "current_city", None) != city.city_id:
                continue
            rid = rv.caravan_id
            entry = self.rival_participants.setdefault(rid, {
                "captain_name": getattr(rv, "captain_name", rv.name),
                "archetype": getattr(rv.archetype, "value", str(getattr(rv, "archetype", ""))),
                "lots": 0,
                "cost_basis": 0.0,
                "net": 0.0,
                "cashed_out": False,
            })
            if self.public_frenzy_stage in ("EARLY_WHISPERS", "GUILD_BUYING") and entry["lots"] == 0 and not entry["cashed_out"]:
                if rv.gold > self.lot_price * 4.0 and r.random() < 0.65:
                    lots = min(4, int((rv.gold * 0.25) // max(1.0, self.lot_price)))
                    if lots >= 1:
                        cost = round(lots * self.lot_price, 2)
                        rv.gold = round(rv.gold - cost, 2)
                        entry["lots"] += lots
                        entry["cost_basis"] += cost
                        self.event_log.append(f"Day {day}: Rival {entry['captain_name']} bought {lots} {self.chit_name}.")
            elif self.public_frenzy_stage == "TAVERN_MANIA" and entry["lots"] > 0:
                arch_val = entry["archetype"]
                sell_prob = 0.70 if arch_val in ("Crisis Vulture", "Cutthroat Syndic") else 0.35
                if r.random() < sell_prob:
                    rev = round(entry["lots"] * self.lot_price, 2)
                    rv.gold = round(rv.gold + rev, 2)
                    entry["net"] = round(rev - entry["cost_basis"], 1)
                    rv.total_profit_earned = round(rv.total_profit_earned + entry["net"], 1)
                    entry["lots"] = 0
                    entry["cashed_out"] = True
                    self.event_log.append(
                        f"Day {day}: Rival {entry['captain_name']} exited the craze early (+{entry['net']:.0f}g)!"
                    )

    def on_day_tick(
        self,
        city: City,
        world: Any,
        ledger: Any,
        day: int,
        player: Optional[Any] = None,
        caravans: Optional[List[Any]] = None,
        rng: Optional[random.Random] = None,
    ) -> Optional[str]:
        if self.status != "ACTIVE":
            return None
        r = rng or random.Random(day + len(self.fever_id))
        self.bubble_heat = round(self.bubble_heat + r.uniform(0.18, 0.29), 3)

        if self.bubble_heat >= self.pop_threshold or day >= self.expiry_day:
            self.public_frenzy_stage = "COLLAPSE"
            self.lot_price = round(max(4.0, self.lot_price * 0.20), 1)
            self.price_history.append(self.lot_price)

            # Rivals caught holding suffer -80% wipeout
            for rv in (caravans or []):
                entry = self.rival_participants.get(rv.caravan_id)
                if entry and entry["lots"] > 0:
                    salvage = round(entry["lots"] * self.lot_price, 2)
                    rv.gold = round(rv.gold + salvage, 2)
                    entry["net"] = round(salvage - entry["cost_basis"], 1)
                    rv.total_profit_earned = round(rv.total_profit_earned + entry["net"], 1)
                    entry["lots"] = 0
                    entry["cashed_out"] = True

            self.resolve_payout(player, world, ledger, day, rng=r)
            return self.resolved_summary

        # Bubble swells higher
        if self.bubble_heat < 0.42:
            self.public_frenzy_stage = "EARLY_WHISPERS"
            growth = r.uniform(1.22, 1.38)
        elif self.bubble_heat < 0.72:
            self.public_frenzy_stage = "GUILD_BUYING"
            growth = r.uniform(1.28, 1.48)
        else:
            self.public_frenzy_stage = "TAVERN_MANIA"
            growth = r.uniform(1.32, 1.56)

        self.lot_price = round(self.lot_price * growth, 1)
        self.peak_price = max(self.peak_price, self.lot_price)
        self.price_history.append(self.lot_price)

        self._step_rivals_in_mania(city, day, caravans, ledger, r)
        note = f"{self.title} in {self.city_name}: quotes surged to {self.lot_price:.1f}g/chit ({self.public_frenzy_stage})."
        self.event_log.append(f"Day {day}: {note}")
        return note

    def resolve_payout(
        self,
        player: Optional[Any],
        world: Any,
        ledger: Any,
        day: int,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        if self.status != "ACTIVE":
            return {"status": self.status, "summary": self.resolved_summary}
        self.status = "COLLAPSED"
        self.public_frenzy_stage = "COLLAPSE"
        salvage = 0.0
        if self.player_lots > 0 and player is not None:
            lots = self.player_lots
            basis = self.player_cost_basis
            salvage = round(lots * self.lot_price, 2)
            player.gold = round(player.gold + salvage, 2)
            self.player_returned_gold = round(self.player_returned_gold + salvage, 2)
            self.player_lots = 0
            self.player_cost_basis = 0.0
            net = round(salvage - basis, 2)
            summary = (
                f"CAUGHT IN MANIA CRASH: {self.title} in {self.city_name} collapsed by -80% to {self.lot_price:.1f}g/chit! "
                f"Salvaged {salvage:.1f}g on {lots} chits (Net loss: {net:+.1f}g)."
            )
            self.resolved_summary = summary
            self._record_speculation_result(
                player, ledger, day, "CAUGHT_IN_MANIA_CRASH", summary, basis, salvage,
                details={"crash_price": self.lot_price, "lots_wiped": lots},
            )
        else:
            self.resolved_summary = (
                f"BUBBLE BURST in {self.city_name}: {self.title} popped (-80% crash to {self.lot_price:.1f}g/chit), "
                f"leaving tavern debtors empty-handed."
            )
        self.event_log.append(f"Day {day}: {self.resolved_summary}")
        return {"status": self.status, "salvage": salvage, "summary": self.resolved_summary}

    def on_player_depart_city(self, player: Any, world: Any, ledger: Any, day: int) -> Optional[str]:
        if self.player_lots <= 0 or self.status != "ACTIVE":
            return None
        curb_price = round(self.lot_price * 0.75, 1)
        proceeds = round(self.player_lots * curb_price, 2)
        lots = self.player_lots
        basis = self.player_cost_basis
        net = round(proceeds - basis, 2)
        player.gold = round(player.gold + proceeds, 2)
        self.player_returned_gold = round(self.player_returned_gold + proceeds, 2)
        self.player_lots = 0
        self.player_cost_basis = 0.0
        msg = (
            f"Liquidated {lots} local {self.chit_name} at {self.city_name}'s gate before departure "
            f"for {proceeds:.1f}g ({net:+.1f}g net)."
        )
        ev_type = "PYRITE_BUBBLE_CASHED_OUT" if net >= 0 else "CAUGHT_IN_MANIA_CRASH"
        self._record_speculation_result(player, ledger, day, ev_type, msg, basis, proceeds)
        return msg

    def to_dict(self) -> Dict[str, Any]:
        data = super().to_dict()
        data.update({
            "curio_name": self.curio_name,
            "lot_price": self.lot_price,
            "peak_price": self.peak_price,
            "public_frenzy_stage": self.public_frenzy_stage,
            "player_lots": self.player_lots,
        })
        return data


# ---------------------------------------------------------------------------
# 2. CURRENCY_DEBASEMENT_SPECULATION (Spice & Wolf Vol. 1 Trenni Silver Purity)
# ---------------------------------------------------------------------------

@register_town_fever
class CurrencyDebasementFever(ActiveTownFever):
    fever_type = "CURRENCY_DEBASEMENT_SPECULATION"
    display_category = "Currency Arbitrage"

    def __init__(
        self,
        fever_id: str,
        city_id: str,
        city_name: str,
        start_day: int,
        duration_days: int,
        coin_name: str,
        true_decree: str,
    ):
        super().__init__(
            fever_id=fever_id,
            title=f"{coin_name} Purity Arbitrage",
            subtitle=f"Chancery mint whispers swirl through {city_name}; money-changers trade coin contracts ahead of the decree.",
            city_id=city_id,
            city_name=city_name,
            start_day=start_day,
            duration_days=duration_days,
        )
        self.coin_name = coin_name
        self.true_decree = true_decree  # "RECALL_REVALUE" or "DEBASE_AND_REJECT"
        self.unclipped_stake: float = 0.0
        self.hedged_bills_stake: float = 0.0
        self.investigated: bool = False
        self.revealed_decree_hint: Optional[str] = None

    @classmethod
    def create_instance(cls, city: City, world: Any, day: int, rng: random.Random) -> "CurrencyDebasementFever":
        coin_name = rng.choice(["Trenni Silver Florins", "Krag-Mark Pennies", "Vaelis Trade Crowns"])
        dur = rng.randint(2, 4)
        decree = rng.choice(["RECALL_REVALUE", "DEBASE_AND_REJECT"])
        return cls(
            fever_id=f"fever_currency_{city.city_id}_{day}",
            city_id=city.city_id,
            city_name=city.name,
            start_day=day,
            duration_days=dur,
            coin_name=coin_name,
            true_decree=decree,
        )

    def has_open_player_position(self) -> bool:
        return (self.unclipped_stake + self.hedged_bills_stake) > 0.01 and self.status == "ACTIVE"

    def get_status_panel(self, player: Any, world: Any, day: int) -> Dict[str, Any]:
        days_left = max(0, self.expiry_day - day)
        status_lines = [
            f"Circulating Specie: {self.coin_name} | Chancery Announcement: Day {self.expiry_day} ({days_left}d remaining)",
            "Exchange Desk: Bet coin on Unclipped Silver Pouches (win +65% on Recall/Revalue) OR New-Issue Hedging Bills (win +60% on Debasement).",
        ]
        position_lines = []
        if self.unclipped_stake > 0:
            position_lines.append(f"Unclipped Silver Pouches Held: {self.unclipped_stake:.1f}g staked")
        if self.hedged_bills_stake > 0:
            position_lines.append(f"New-Issue Hedging Bills Held: {self.hedged_bills_stake:.1f}g staked")
        if not position_lines:
            position_lines.append("No open currency contracts.")
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "category": self.display_category,
            "days_left": days_left,
            "status_lines": status_lines,
            "position_lines": position_lines,
            "clues": list(self.clues_discovered),
            "recent_logs": list(self.event_log[-4:]),
        }

    def get_available_actions(self, player: Any, world: Any, day: int) -> List[FeverAction]:
        if self.status != "ACTIVE":
            return []
        max_stake = min(300.0, float(int(player.gold)))
        can_stake = player.gold >= 20.0
        return [
            FeverAction(
                action_id="INVESTIGATE",
                label="Assayer Scale & Mint-Worker Inquiry (Cost: 10g)",
                description="Spend half a day testing silver purity on an assayer's touchstone and bribing mint apprentices.",
                gold_cost=10.0,
                enabled=(not self.investigated and player.gold >= 10.0),
                disabled_reason="Assay inquiry already completed." if self.investigated else ("Need 10g." if player.gold < 10.0 else ""),
                style="cyan",
            ),
            FeverAction(
                action_id="STAKE_UNCLIPPED",
                label="Contract Unclipped Silver Pouches (+65% if Revalued, -30% if Debased)",
                description="Accumulate old high-purity silver bags at local money-changers.",
                requires_amount_input=True,
                min_amount=20.0,
                max_amount=max(20.0, max_stake),
                amount_unit="gold",
                enabled=can_stake,
                disabled_reason="Need at least 20g to open a silver contract." if not can_stake else "",
                style="green",
            ),
            FeverAction(
                action_id="STAKE_NEW_BILLS",
                label="Contract New-Issue Hedging Bills (+60% if Debased, -35% if Revalued)",
                description="Short old silver through money-changer promissory notes.",
                requires_amount_input=True,
                min_amount=20.0,
                max_amount=max(20.0, max_stake),
                amount_unit="gold",
                enabled=can_stake,
                disabled_reason="Need at least 20g to open a hedging bill." if not can_stake else "",
                style="yellow",
            ),
            FeverAction(
                action_id="WAIT_DECREE",
                label="Hold Until Tomorrow (Wait 1 Day for Chancery Decree)",
                description="Advance one day in town awaiting the Mint Master's sealed proclamation.",
                advances_day=True,
                style="white",
            ),
        ]

    def investigate_clue(
        self, player: Any, world: Any, ledger: Any, day: int, rng: Optional[random.Random] = None
    ) -> Dict[str, Any]:
        if self.investigated:
            return {"success": True, "clue": self.clues_discovered[-1], "decree_lean": self.true_decree, "message": self.clues_discovered[-1]}
        cost = 10.0
        if player.gold < cost:
            return {"success": False, "message": "Need 10.0g to pay the assayer and mint-worker."}
        player.gold = round(player.gold - cost, 2)
        self.investigated = True
        self.revealed_decree_hint = self.true_decree

        retainer_note = ""
        if self._has_merc_trait(player, MercenaryTrait.SILVER_TONGUED.value) or self._has_merc_trait(player, MercenaryTrait.SMUGGLER.value):
            retainer_note = " (Your retainer pried the sealed treasury docket wide open!)"

        if self.true_decree == "RECALL_REVALUE":
            clue = (
                f"[Assay Finding - Day {day}] Touchstone test shows old {self.coin_name} still carry 92% pure silver, "
                f"and foreign syndics are demanding a ROYAL RECALL & REVALUATION (+65% premium on Unclipped Silver Pouches)!{retainer_note}"
            )
        else:
            clue = (
                f"[Assay Finding - Day {day}] Mint crucibles smell of copper slag and smelters worked all night — "
                f"the Chancery is preparing a quiet COIN DEBASEMENT & REJECTION (+60% payout on New-Issue Hedging Bills)!{retainer_note}"
            )
        self.clues_discovered.append(clue)
        return {"success": True, "clue": clue, "decree_lean": self.true_decree, "message": clue}

    def execute_action(
        self,
        action_id: str,
        player: Any,
        world: Any,
        ledger: Any,
        day: int,
        amount: float = 1.0,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        if self.status != "ACTIVE":
            return {"success": False, "advances_day": False, "message": "The Chancery decree has already settled."}

        if action_id == "INVESTIGATE":
            res = self.investigate_clue(player, world, ledger, day, rng=rng)
            res["advances_day"] = False
            return res

        if action_id in ("STAKE_UNCLIPPED", "STAKE_NEW_BILLS"):
            stake = round(max(20.0, float(amount)), 2)
            if player.gold < stake:
                return {"success": False, "advances_day": False, "message": f"Insufficient gold ({stake:.1f}g required)."}
            player.gold = round(player.gold - stake, 2)
            self.player_invested_gold = round(self.player_invested_gold + stake, 2)
            if action_id == "STAKE_UNCLIPPED":
                self.unclipped_stake = round(self.unclipped_stake + stake, 2)
                label = "Unclipped Silver Pouches"
            else:
                self.hedged_bills_stake = round(self.hedged_bills_stake + stake, 2)
                label = "New-Issue Hedging Bills"
            msg = f"Committed {stake:.1f}g into {label} at {self.city_name}'s exchange desk."
            self.event_log.append(f"Day {day}: {msg}")
            return {"success": True, "advances_day": False, "stake": stake, "message": msg}

        if action_id == "WAIT_DECREE":
            return {"success": True, "advances_day": True, "message": "Awaiting the Mint Master's proclamation."}

        return {"success": False, "advances_day": False, "message": f"Unknown action '{action_id}'."}

    def on_day_tick(
        self,
        city: City,
        world: Any,
        ledger: Any,
        day: int,
        player: Optional[Any] = None,
        caravans: Optional[List[Any]] = None,
        rng: Optional[random.Random] = None,
    ) -> Optional[str]:
        if self.status != "ACTIVE":
            return None
        if day >= self.expiry_day:
            res = self.resolve_payout(player, world, ledger, day, rng=rng)
            return res.get("summary")
        return f"{self.title} in {self.city_name}: money-changer spreads widen ahead of Day {self.expiry_day} decree."

    def resolve_payout(
        self,
        player: Optional[Any],
        world: Any,
        ledger: Any,
        day: int,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        if self.status != "ACTIVE":
            return {"status": self.status, "summary": self.resolved_summary}
        self.status = "RESOLVED"

        total_staked = round(self.unclipped_stake + self.hedged_bills_stake, 2)
        if self.true_decree == "RECALL_REVALUE":
            unclipped_return = round(self.unclipped_stake * 1.65, 2)
            hedged_return = round(self.hedged_bills_stake * 0.65, 2)
            decree_desc = f"Royal Mint recalled old {self.coin_name} at a +65% silver purity premium"
        else:
            unclipped_return = round(self.unclipped_stake * 0.70, 2)
            hedged_return = round(self.hedged_bills_stake * 1.60, 2)
            decree_desc = f"Royal Mint debased {self.coin_name} with copper alloy, paying +60% on New-Issue Hedging Bills"

        total_return = round(unclipped_return + hedged_return, 2)
        net = round(total_return - total_staked, 2)

        if player is not None and total_return > 0:
            player.gold = round(player.gold + total_return, 2)
            self.player_returned_gold = round(self.player_returned_gold + total_return, 2)

        if total_staked > 0 and player is not None:
            ev_type = "CURRENCY_SPECULATION_COUP" if net >= 0 else "CURRENCY_SPECULATION_LOSS"
            summary = (
                f"{'CURRENCY SPECULATION COUP' if net >= 0 else 'CURRENCY SPECULATION LOSS'}: "
                f"{decree_desc} in {self.city_name}! Settled {total_staked:.1f}g -> {total_return:.1f}g ({net:+.1f}g)."
            )
            self._record_speculation_result(
                player, ledger, day, ev_type, summary, total_staked, total_return,
                details={"decree": self.true_decree, "unclipped_stake": self.unclipped_stake, "hedged_stake": self.hedged_bills_stake},
            )
        else:
            summary = f"{decree_desc} in {self.city_name}."

        self.resolved_summary = summary
        self.event_log.append(f"Day {day}: {summary}")
        return {"status": self.status, "total_staked": total_staked, "total_return": total_return, "net_profit": net, "summary": summary}

    def on_player_depart_city(self, player: Any, world: Any, ledger: Any, day: int) -> Optional[str]:
        if not self.has_open_player_position():
            return None
        total = round(self.unclipped_stake + self.hedged_bills_stake, 2)
        refund = round(total * 0.85, 2)
        player.gold = round(player.gold + refund, 2)
        self.player_returned_gold = round(self.player_returned_gold + refund, 2)
        self.unclipped_stake = 0.0
        self.hedged_bills_stake = 0.0
        self.status = "EXPIRED"
        msg = f"Closed {self.coin_name} contracts early at a 15% broker discount upon leaving {self.city_name} ({refund:.1f}g)."
        self._record_speculation_result(player, ledger, day, "CURRENCY_SPECULATION_LOSS", msg, total, refund)
        return msg

    def to_dict(self) -> Dict[str, Any]:
        data = super().to_dict()
        data.update({
            "coin_name": self.coin_name,
            "true_decree": self.true_decree,
            "investigated": self.investigated,
        })
        return data


# ---------------------------------------------------------------------------
# 3. SEALED_CUSTOMS_AUCTION (Confiscated Smuggler Crate Liquidation)
# ---------------------------------------------------------------------------

@register_town_fever
class SealedCustomsAuctionFever(ActiveTownFever):
    fever_type = "SEALED_CUSTOMS_AUCTION"
    display_category = "Gatehouse Seizure Auction"

    def __init__(
        self,
        fever_id: str,
        city_id: str,
        city_name: str,
        start_day: int,
        duration_days: int,
        crates: List[Dict[str, Any]],
    ):
        super().__init__(
            fever_id=fever_id,
            title=f"{city_name} Bailiff Seizure Auction",
            subtitle=f"Three sealed smuggler crates stand on the gatehouse block for immediate local liquidation.",
            city_id=city_id,
            city_name=city_name,
            start_day=start_day,
            duration_days=duration_days,
        )
        self.crates = crates
        self.investigated: bool = False

    @classmethod
    def create_instance(cls, city: City, world: Any, day: int, rng: random.Random) -> "SealedCustomsAuctionFever":
        tiers = [
            ("Crate I (Iron-Strapped Cedar)", rng.uniform(28.0, 48.0), "Salt-stained cedar with faint resin odor"),
            ("Crate II (Waxed Hemp Bale)", rng.uniform(90.0, 130.0), "Heavy oiled canvas cinched with double brass rings"),
            ("Crate III (Lead-Lined Casket)", rng.uniform(165.0, 235.0), "Chancery wax seals intact; unnaturally dense"),
        ]
        values = [round(t[1], 1) for t in tiers]
        rng.shuffle(values)
        crates: List[Dict[str, Any]] = []
        for idx, (label, _, ext_desc) in enumerate(tiers):
            tv = values[idx]
            rival_bid = round(max(25.0, tv * rng.uniform(0.45, 0.72)), 1)
            crates.append({
                "index": idx,
                "label": label,
                "exterior_desc": ext_desc,
                "true_value": tv,
                "rival_bid": rival_bid,
                "inspected_range": None,
                "sold": False,
                "winner": None,
            })
        return cls(
            fever_id=f"fever_auction_{city.city_id}_{day}",
            city_id=city.city_id,
            city_name=city.name,
            start_day=day,
            duration_days=3,
            crates=crates,
        )

    def get_status_panel(self, player: Any, world: Any, day: int) -> Dict[str, Any]:
        days_left = max(0, self.expiry_day - day)
        status_lines = [f"Sealed Lots Remaining ({days_left}d until bailiff clearance):"]
        for c in self.crates:
            if c["sold"]:
                status_lines.append(f"  * {c['label']}: SOLD ({c['winner']})")
            elif c["inspected_range"]:
                lo, hi = c["inspected_range"]
                status_lines.append(f"  * {c['label']}: [Appraised {lo:.0f}g-{hi:.0f}g | Competing Bid ~{c['rival_bid']:.0f}g] — {c['exterior_desc']}")
            else:
                status_lines.append(f"  * {c['label']}: [Uninspected] — {c['exterior_desc']}")
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "category": self.display_category,
            "days_left": days_left,
            "status_lines": status_lines,
            "position_lines": ["Instant local gold liquidation on winning bid (zero wagon inventory used)."],
            "clues": list(self.clues_discovered),
            "recent_logs": list(self.event_log[-4:]),
        }

    def get_available_actions(self, player: Any, world: Any, day: int) -> List[FeverAction]:
        if self.status != "ACTIVE":
            return []
        has_smuggler = self._has_merc_trait(player, MercenaryTrait.SMUGGLER.value)
        bribe_cost = 5.0 if has_smuggler else 12.0
        actions: List[FeverAction] = [
            FeverAction(
                action_id="INVESTIGATE",
                label=f"Bribe Warehouse Guard ({bribe_cost:.0f}g" + (" — Smuggler Discount!)" if has_smuggler else ")"),
                description="Slip silver to inspect manifest weights and competitor bids before bidding.",
                gold_cost=bribe_cost,
                enabled=(not self.investigated and player.gold >= bribe_cost),
                disabled_reason="Crates already inspected." if self.investigated else (f"Need {bribe_cost:.0f}g." if player.gold < bribe_cost else ""),
                style="cyan",
            )
        ]
        max_bid = min(350.0, float(int(player.gold)))
        for idx, c in enumerate(self.crates):
            if not c["sold"]:
                actions.append(
                    FeverAction(
                        action_id=f"BID_CRATE_{idx}",
                        label=f"Place Sealed Bid on {c['label']}",
                        description="Win crate and immediately liquidate contents locally for gold (min 20g).",
                        requires_amount_input=True,
                        min_amount=20.0,
                        max_amount=max(20.0, max_bid),
                        amount_unit="gold",
                        enabled=(player.gold >= 20.0),
                        disabled_reason="Need at least 20g to bid." if player.gold < 20.0 else "",
                        style="green",
                    )
                )
        return actions

    def investigate_clue(
        self, player: Any, world: Any, ledger: Any, day: int, rng: Optional[random.Random] = None
    ) -> Dict[str, Any]:
        if self.investigated:
            return {"success": True, "message": self.clues_discovered[-1]}
        has_smuggler = self._has_merc_trait(player, MercenaryTrait.SMUGGLER.value)
        cost = 5.0 if has_smuggler else 12.0
        if player.gold < cost:
            return {"success": False, "message": f"Need {cost:.0f}g to bribe the gatehouse watchman."}
        player.gold = round(player.gold - cost, 2)
        self.investigated = True

        spread = 0.08 if has_smuggler else 0.18
        parts = []
        for c in self.crates:
            lo = round(c["true_value"] * (1.0 - spread), 0)
            hi = round(c["true_value"] * (1.0 + spread), 0)
            c["inspected_range"] = (lo, hi)
            parts.append(f"{c['label']}: est. {lo:.0f}g-{hi:.0f}g (rival ~{c['rival_bid']:.0f}g)")
        clue = "[Watchman Tip] " + " | ".join(parts)
        self.clues_discovered.append(clue)
        return {"success": True, "clue": clue, "cost": cost, "crates": self.crates, "message": clue}

    def execute_action(
        self,
        action_id: str,
        player: Any,
        world: Any,
        ledger: Any,
        day: int,
        amount: float = 1.0,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        if self.status != "ACTIVE":
            return {"success": False, "advances_day": False, "message": "Auction has closed."}
        if action_id == "INVESTIGATE":
            res = self.investigate_clue(player, world, ledger, day, rng=rng)
            res["advances_day"] = False
            return res

        if action_id.startswith("BID_CRATE_"):
            idx = int(action_id.rsplit("_", 1)[1])
            crate = self.crates[idx]
            if crate["sold"]:
                return {"success": False, "advances_day": False, "message": "That crate is already sold."}
            bid = round(max(20.0, float(amount)), 2)
            if player.gold < bid:
                return {"success": False, "advances_day": False, "message": f"Insufficient gold ({bid:.1f}g needed)."}

            if bid < crate["rival_bid"]:
                crate["sold"] = True
                crate["winner"] = "Local Factor Syndicate"
                msg = (
                    f"Outbid on {crate['label']}! Your {bid:.1f}g fell short of a local factor's {crate['rival_bid']:.1f}g sealed bid "
                    f"(your {bid:.1f}g remains in your purse)."
                )
                self.event_log.append(f"Day {day}: {msg}")
                if all(c["sold"] for c in self.crates):
                    self.status = "RESOLVED"
                    self.resolved_summary = msg
                return {"success": True, "won": False, "advances_day": False, "message": msg}

            # Won the auction lot!
            player.gold = round(player.gold - bid, 2)
            crate["sold"] = True
            crate["winner"] = player.name
            payout = round(float(crate["true_value"]), 2)
            player.gold = round(player.gold + payout, 2)
            self.player_invested_gold = round(self.player_invested_gold + bid, 2)
            self.player_returned_gold = round(self.player_returned_gold + payout, 2)
            net = round(payout - bid, 2)

            ev_type = "CUSTOMS_AUCTION_WIN" if net >= 0 else "CUSTOMS_AUCTION_LOSS"
            msg = (
                f"WON {crate['label']} for {bid:.1f}g! Bailiffs cracked the seals and street jobbers liquidated "
                f"the contraband immediately for {payout:.1f}g ({net:+.1f}g net)."
            )
            self.status = "RESOLVED"
            self.resolved_summary = msg
            self.event_log.append(f"Day {day}: {msg}")
            self._record_speculation_result(player, ledger, day, ev_type, msg, bid, payout, details={"crate": crate["label"]})
            return {"success": True, "won": True, "payout": payout, "net_profit": net, "advances_day": False, "message": msg}

        return {"success": False, "advances_day": False, "message": f"Unknown auction action '{action_id}'."}

    def on_day_tick(
        self,
        city: City,
        world: Any,
        ledger: Any,
        day: int,
        player: Optional[Any] = None,
        caravans: Optional[List[Any]] = None,
        rng: Optional[random.Random] = None,
    ) -> Optional[str]:
        if self.status != "ACTIVE":
            return None
        if day >= self.expiry_day:
            self.status = "EXPIRED"
            self.resolved_summary = f"{self.title} concluded and the bailiff yard cleared."
            return self.resolved_summary
        return None

    def resolve_payout(
        self, player: Optional[Any], world: Any, ledger: Any, day: int, rng: Optional[random.Random] = None
    ) -> Dict[str, Any]:
        self.status = "RESOLVED"
        return {"status": self.status, "summary": self.resolved_summary}


# ---------------------------------------------------------------------------
# 4. CARAVAN_ARRIVAL_UNDERWRITING (Asymmetric Road/Bridge Information Wager)
# ---------------------------------------------------------------------------

@register_town_fever
class CaravanArrivalUnderwritingFever(ActiveTownFever):
    fever_type = "CARAVAN_ARRIVAL_UNDERWRITING"
    display_category = "Counting-House Underwriting"

    def __init__(
        self,
        fever_id: str,
        city_id: str,
        city_name: str,
        start_day: int,
        duration_days: int,
        target_road_id: str,
        target_road_name: str,
        origin_city_id: str,
        origin_city_name: str,
    ):
        super().__init__(
            fever_id=fever_id,
            title=f"Delayed Convoy Underwriting ({origin_city_name})",
            subtitle=f"Counting-house factors offer 2:1 odds on whether the overdue {origin_city_name} convoy makes {city_name} or turns back.",
            city_id=city_id,
            city_name=city_name,
            start_day=start_day,
            duration_days=duration_days,
        )
        self.target_road_id = target_road_id
        self.target_road_name = target_road_name
        self.origin_city_id = origin_city_id
        self.origin_city_name = origin_city_name
        self.wager_side: Optional[str] = None  # "ARRIVES" or "TURNBACK"
        self.wager_stake: float = 0.0
        self.investigated: bool = False

    @classmethod
    def can_spawn(cls, city: City, world: Any, day: int) -> bool:
        if getattr(city, "tier", None) not in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
            return False
        if not world or not hasattr(world, "get_neighbors"):
            return False
        for nid, road in world.get_neighbors(city.city_id):
            if not getattr(road, "is_rural_spur", False) and world.get_city(nid).tier != SettlementTier.BORDER_GATE:
                return True
        return False

    @classmethod
    def create_instance(cls, city: City, world: Any, day: int, rng: random.Random) -> "CaravanArrivalUnderwritingFever":
        cands = [
            (nid, road) for nid, road in world.get_neighbors(city.city_id)
            if not getattr(road, "is_rural_spur", False) and world.get_city(nid).tier != SettlementTier.BORDER_GATE
        ]
        # Prefer troubled roads (destroyed bridges / high danger) when present for juicy asymmetric plays!
        troubled = [
            (nid, r) for nid, r in cands
            if r.bridge_status == BridgeStatus.DESTROYED or r.danger_level >= 0.35 or r.road_quality < 0.5
        ]
        nid, road = rng.choice(troubled or cands)
        origin_city = world.get_city(nid)
        return cls(
            fever_id=f"fever_underwrite_{city.city_id}_{day}",
            city_id=city.city_id,
            city_name=city.name,
            start_day=day,
            duration_days=3,
            target_road_id=road.road_id,
            target_road_name=road.name,
            origin_city_id=nid,
            origin_city_name=origin_city.name,
        )

    def has_open_player_position(self) -> bool:
        return self.wager_stake > 0.01 and self.status == "ACTIVE"

    def _has_fresh_player_road_intel(self, player: Any) -> bool:
        if not player or not getattr(player, "knowledge", None):
            return False
        info = player.knowledge.known_road_status.get(self.target_road_id)
        return bool(info and info.get("intel_age_days", 99) <= 3)

    def get_status_panel(self, player: Any, world: Any, day: int) -> Dict[str, Any]:
        days_left = max(0, self.expiry_day - day)
        status_lines = [
            f"Overdue Route: {self.origin_city_name} -> {self.city_name} via {self.target_road_name}",
            f"Underwriting Window: Settles Day {self.expiry_day} ({days_left}d remaining) at 2:1 odds (2.0x return on stake).",
        ]
        position_lines = (
            [f"Active Underwriting Ticket: {self.wager_stake:.1f}g backing [{self.wager_side}] (Pays {self.wager_stake * 2.0:.1f}g)"]
            if self.wager_stake > 0
            else ["No underwriting ticket placed yet."]
        )
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "category": self.display_category,
            "days_left": days_left,
            "status_lines": status_lines,
            "position_lines": position_lines,
            "clues": list(self.clues_discovered),
            "recent_logs": list(self.event_log[-4:]),
        }

    def get_available_actions(self, player: Any, world: Any, day: int) -> List[FeverAction]:
        if self.status != "ACTIVE":
            return []
        fresh = self._has_fresh_player_road_intel(player)
        intel_cost = 0.0 if fresh else 8.0
        max_wager = min(250.0, float(int(player.gold)))
        can_wager = (self.wager_stake <= 0.01 and player.gold >= 20.0)
        return [
            FeverAction(
                action_id="INVESTIGATE",
                label=("Check Own Fresh Road Log (FREE)" if fresh else "Question Gate Dispatch Rider (Cost: 8g)"),
                description="Verify live bridge condition, quality, and brigand activity on the overdue highway.",
                gold_cost=intel_cost,
                enabled=(not self.investigated and player.gold >= intel_cost),
                disabled_reason="Road report already verified." if self.investigated else ("Need 8g." if player.gold < intel_cost else ""),
                style="cyan",
            ),
            FeverAction(
                action_id="WAGER_ARRIVES",
                label="Underwrite Safe Arrival (2:1 Odds — 2.0x Return)",
                description="Wager that the supply convoy reaches the gate by settlement day.",
                requires_amount_input=True,
                min_amount=20.0,
                max_amount=max(20.0, max_wager),
                amount_unit="gold",
                enabled=can_wager,
                disabled_reason="Wager already placed." if self.wager_stake > 0 else ("Need at least 20g." if player.gold < 20.0 else ""),
                style="green",
            ),
            FeverAction(
                action_id="WAGER_TURNBACK",
                label="Underwrite Convoy Turnback (2:1 Odds — 2.0x Return)",
                description="Wager that broken bridges or brigands force the convoy to turn back.",
                requires_amount_input=True,
                min_amount=20.0,
                max_amount=max(20.0, max_wager),
                amount_unit="gold",
                enabled=can_wager,
                disabled_reason="Wager already placed." if self.wager_stake > 0 else ("Need at least 20g." if player.gold < 20.0 else ""),
                style="yellow",
            ),
            FeverAction(
                action_id="WAIT_UNDERWRITING",
                label="Wait 1 Day for Gate Watch Report",
                description="Advance one day awaiting word from the highway watchtowers.",
                advances_day=True,
                style="white",
            ),
        ]

    def investigate_clue(
        self, player: Any, world: Any, ledger: Any, day: int, rng: Optional[random.Random] = None
    ) -> Dict[str, Any]:
        if self.investigated:
            return {"success": True, "clue": self.clues_discovered[-1], "message": self.clues_discovered[-1]}
        fresh = self._has_fresh_player_road_intel(player)
        cost = 0.0 if fresh else 8.0
        if player.gold < cost:
            return {"success": False, "message": "Need 8.0g to question the dispatch rider."}
        if cost > 0:
            player.gold = round(player.gold - cost, 2)
        self.investigated = True

        road = world.get_road(self.target_road_id)
        if getattr(player, "knowledge", None):
            player.knowledge.update_road_intel(road, day=day, source="Underwriting Dispatch Inquiry")

        b_str = road.bridge_status.value if hasattr(road.bridge_status, "value") else str(road.bridge_status)
        src_note = "From your own fresh road ledger" if fresh else "Gate outrider confirmed"
        if road.crossing_type == CrossingType.DEEP_RIVER and road.bridge_status == BridgeStatus.DESTROYED:
            verdict = "IMPENETRABLE DEAD END — convoy will 100% turn back unless rebuilt!"
        elif road.danger_level >= 0.45 or road.bridge_status == BridgeStatus.PRIMITIVE_FERRY:
            verdict = "HIGH TURNBACK RISK — brigands or slow rope ferries imperil the crossing."
        else:
            verdict = "PASSABLE ROAD — good odds the convoy punches through."

        clue = (
            f"[{src_note} - Day {day}] {road.name}: Bridge={b_str}, Quality={road.road_quality:.2f}, "
            f"Danger={road.danger_level:.2f}. {verdict}"
        )
        self.clues_discovered.append(clue)
        return {"success": True, "clue": clue, "bridge_status": b_str, "message": clue}

    def execute_action(
        self,
        action_id: str,
        player: Any,
        world: Any,
        ledger: Any,
        day: int,
        amount: float = 1.0,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        if self.status != "ACTIVE":
            return {"success": False, "advances_day": False, "message": "Underwriting books are closed."}
        if action_id == "INVESTIGATE":
            res = self.investigate_clue(player, world, ledger, day, rng=rng)
            res["advances_day"] = False
            return res

        if action_id in ("WAGER_ARRIVES", "WAGER_TURNBACK"):
            if self.wager_stake > 0.01:
                return {"success": False, "advances_day": False, "message": "Already placed an underwriting wager."}
            stake = round(max(20.0, float(amount)), 2)
            if player.gold < stake:
                return {"success": False, "advances_day": False, "message": f"Insufficient gold ({stake:.1f}g needed)."}
            player.gold = round(player.gold - stake, 2)
            self.wager_stake = stake
            self.wager_side = "ARRIVES" if action_id == "WAGER_ARRIVES" else "TURNBACK"
            self.player_invested_gold = stake
            msg = f"Underwrote {stake:.1f}g at 2:1 odds that the {self.origin_city_name} convoy [{self.wager_side}]."
            self.event_log.append(f"Day {day}: {msg}")
            return {"success": True, "advances_day": False, "stake": stake, "side": self.wager_side, "message": msg}

        if action_id == "WAIT_UNDERWRITING":
            return {"success": True, "advances_day": True, "message": "Watching the city gate for the delayed convoy."}

        return {"success": False, "advances_day": False, "message": f"Unknown underwriting action '{action_id}'."}

    def on_day_tick(
        self,
        city: City,
        world: Any,
        ledger: Any,
        day: int,
        player: Optional[Any] = None,
        caravans: Optional[List[Any]] = None,
        rng: Optional[random.Random] = None,
    ) -> Optional[str]:
        if self.status != "ACTIVE":
            return None
        if day >= self.expiry_day:
            res = self.resolve_payout(player, world, ledger, day, rng=rng)
            return res.get("summary")
        return None

    def resolve_payout(
        self,
        player: Optional[Any],
        world: Any,
        ledger: Any,
        day: int,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        if self.status != "ACTIVE":
            return {"status": self.status, "summary": self.resolved_summary}
        self.status = "RESOLVED"
        r = rng or random.Random(day + len(self.fever_id))
        road = world.get_road(self.target_road_id)

        if road.crossing_type == CrossingType.DEEP_RIVER and road.bridge_status == BridgeStatus.DESTROYED:
            actual_outcome = "TURNBACK"
            reason = f"shattered bridge on {road.name} forced the convoy back"
        else:
            turnback_prob = road.danger_level * 0.70
            if road.road_quality < 0.45:
                turnback_prob += 0.20
            if road.bridge_status == BridgeStatus.PRIMITIVE_FERRY:
                turnback_prob += 0.20
            turnback_prob = max(0.10, min(0.90, turnback_prob))
            actual_outcome = "TURNBACK" if r.random() < turnback_prob else "ARRIVES"
            reason = (
                f"road hazards on {road.name} forced a turnback" if actual_outcome == "TURNBACK"
                else f"supply convoy reached {self.city_name}'s gate safely"
            )

        won = (self.wager_side == actual_outcome)
        payout = round(self.wager_stake * 2.0, 2) if (won and self.wager_stake > 0) else 0.0
        if player is not None and payout > 0:
            player.gold = round(player.gold + payout, 2)
            self.player_returned_gold = payout

        if self.wager_stake > 0 and player is not None:
            ev_type = "UNDERWRITING_WAGER_WON" if won else "UNDERWRITING_WAGER_LOST"
            net = round(payout - self.wager_stake, 2)
            summary = (
                f"{'UNDERWRITING WAGER WON' if won else 'UNDERWRITING WAGER LOST'}: "
                f"{reason.capitalize()}. Your [{self.wager_side}] ticket settled {self.wager_stake:.1f}g -> {payout:.1f}g ({net:+.1f}g)."
            )
            self._record_speculation_result(
                player, ledger, day, ev_type, summary, self.wager_stake, payout,
                details={"actual_outcome": actual_outcome, "wager_side": self.wager_side, "road_id": self.target_road_id},
            )
        else:
            summary = f"Counting-House Underwriting settled: {reason}."

        self.resolved_summary = summary
        self.event_log.append(f"Day {day}: {summary}")
        return {"status": self.status, "actual_outcome": actual_outcome, "won": won, "payout": payout, "summary": summary}

    def on_player_depart_city(self, player: Any, world: Any, ledger: Any, day: int) -> Optional[str]:
        if not self.has_open_player_position():
            return None
        refund = round(self.wager_stake * 0.80, 2)
        stake = self.wager_stake
        player.gold = round(player.gold + refund, 2)
        self.player_returned_gold = refund
        self.wager_stake = 0.0
        self.status = "EXPIRED"
        msg = f"Sold back {self.origin_city_name} underwriting ticket before departure for {refund:.1f}g."
        self._record_speculation_result(player, ledger, day, "UNDERWRITING_WAGER_LOST", msg, stake, refund)
        return msg


# ---------------------------------------------------------------------------
# TownFeverManager: Lifecycle, Cooldowns, & Extensible Registry Orchestration
# ---------------------------------------------------------------------------

class TownFeverManager:
    """
    Manages ephemeral Town Fevers across TOWN and METROPOLIS nodes using `TOWN_FEVER_REGISTRY`.
    """

    def __init__(self, seed: Optional[int] = None):
        self.rng = random.Random((seed if seed is not None else 42) ^ 0x5F3A)
        self.active_fevers: Dict[str, ActiveTownFever] = {}
        self.fever_cooldowns: Dict[str, int] = {}
        self.history: List[Dict[str, Any]] = []

    def get_active_fever(self, city_id: str) -> Optional[ActiveTownFever]:
        fever = self.active_fevers.get(city_id)
        if fever and fever.status == "ACTIVE":
            return fever
        return None

    def spawn_fever(
        self,
        city: City,
        world: Any,
        day: int,
        rng: Optional[random.Random] = None,
        fever_type: Optional[str] = None,
    ) -> Optional[ActiveTownFever]:
        """Spawns a Town Fever of `fever_type` (or picks randomly from eligible registered archetypes)."""
        if city.city_id in self.active_fevers and self.active_fevers[city.city_id].status == "ACTIVE":
            return self.active_fevers[city.city_id]

        r = rng or self.rng
        if fever_type:
            cls = TOWN_FEVER_REGISTRY.get(fever_type)
            if not cls or not cls.can_spawn(city, world, day):
                return None
            fever = cls.create_instance(city, world, day, r)
        else:
            eligible = [cls for cls in TOWN_FEVER_REGISTRY.values() if cls.can_spawn(city, world, day)]
            if not eligible:
                return None
            chosen_cls = r.choice(eligible)
            fever = chosen_cls.create_instance(city, world, day, r)

        self.active_fevers[city.city_id] = fever
        return fever

    def on_player_visit_city(
        self,
        city: City,
        world: Any,
        day: int,
        rng: Optional[random.Random] = None,
        spawn_chance: float = 0.30,
    ) -> Optional[ActiveTownFever]:
        """Called on visiting/arriving at a city (~30% chance for TOWN/METROPOLIS off cooldown)."""
        existing = self.get_active_fever(city.city_id)
        if existing:
            return existing
        if getattr(city, "tier", None) not in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
            return None
        if day < self.fever_cooldowns.get(city.city_id, 0):
            return None

        r = rng or self.rng
        if r.random() <= spawn_chance:
            return self.spawn_fever(city, world, day, rng=r)

        # Short cooldown so re-opening menu or returning immediately doesn't re-roll
        self.fever_cooldowns[city.city_id] = day + 3
        return None

    def tick_all(
        self,
        world: Any,
        ledger: Any,
        day: int,
        player: Optional[Any] = None,
        caravans: Optional[List[Any]] = None,
        rng: Optional[random.Random] = None,
    ) -> List[str]:
        r = rng or self.rng
        updates: List[str] = []
        finished_cids: List[str] = []

        for cid, fever in list(self.active_fevers.items()):
            city = world.get_city(cid) if cid in world.cities else None
            if not city or fever.status != "ACTIVE":
                finished_cids.append(cid)
                continue
            note = fever.on_day_tick(city, world, ledger, day, player=player, caravans=caravans, rng=r)
            if note:
                updates.append(note)
            if fever.status != "ACTIVE":
                finished_cids.append(cid)

        for cid in finished_cids:
            done_fever = self.active_fevers.pop(cid, None)
            if done_fever:
                self.history.append(done_fever.to_dict())
                self.fever_cooldowns[cid] = day + 4

        return updates
