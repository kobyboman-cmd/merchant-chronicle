"""
Dwarf Fortress-Style Persistent Rival Merchant Captains & Roadside Caravan Encounters.
Features:
- Procedural identities, past histories, caravan banners, and 4 trading archetypes
- Bug-free destination-locked trading (never buys and immediately re-sells in the same city)
- True net-margin route scoring (deducting slippage, gate tariffs, pontage, and guard wages)
- Real capital, fleet expansion (RIVAL_FLEET_EXPANDED), and insolvency (RIVAL_MERCHANT_BANKRUPTED)
- Persistent player relation (-100 to +100), undercut grudge memory, BITTER_RIVAL tip-offs & false rumors
- Visible mid-road encounters with axle-sag visual clues, forced-march races, distress bargains, & convoys
"""

from __future__ import annotations
import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Any, Tuple

from .models import (
    Commodity,
    RAW_COMMODITIES,
    PROCESSING_RECIPES,
    Road,
    City,
    SettlementTier,
    CrossingType,
    BridgeStatus,
    PontageStatus,
    RuralFacilityType,
    CaravanPace,
    get_commodity_weight,
)
from .world import WorldGraph
from .economy import EconomyEngine
from .ledger import CausalLedger


class RivalArchetype(str, Enum):
    ARTERIAL_STAPLE_HAULER = "Arterial Staple Hauler"
    CRISIS_VULTURE = "Crisis Vulture"
    CUTTHROAT_SYNDIC = "Cutthroat Syndic"
    FRONTIER_OPPORTUNIST = "Frontier Opportunist"


@dataclass
class RivalGrudge:
    day: int
    city_id: str
    city_name: str
    commodity: str
    reason: str
    relation_delta: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "day": self.day,
            "city_id": self.city_id,
            "city_name": self.city_name,
            "commodity": self.commodity,
            "reason": self.reason,
            "relation_delta": self.relation_delta,
        }


@dataclass
class RoadEncounter:
    """
    A visible mid-road meeting between the player's caravan and a RivalCaptain
    traveling on (or stranded along) the same trade route.
    """
    encounter_id: str
    day: int
    road_id: str
    road_name: str
    rival: RivalCaptain
    encounter_type: str  # "CROSSING_PATHS", "OVERTAKING_RACE", "STRANDED_DISTRESS"
    same_direction: bool
    visual_clues: str
    rival_origin_city_id: Optional[str] = None
    rival_heading_city_id: Optional[str] = None
    rival_heading_city_name: str = ""
    player_target_city_id: Optional[str] = None


class RivalCaptain:
    """
    Persistent autonomous rival merchant captain with procedural history,
    trading archetype, physical wagons, solvency lifecycle, and player grudges.
    Maintains full backward compatibility with legacy RivalCaravan interfaces.
    """

    WAGON_UNIT_CAPACITY: float = 60.0
    WAGON_UPGRADE_THRESHOLD: float = 1500.0
    WAGON_UPGRADE_COST: float = 650.0
    MAX_WAGONS: int = 4
    GUARD_DAILY_WAGE: float = 2.5

    def __init__(
        self,
        caravan_id: str,
        name: str,
        start_city: str,
        gold: float = 600.0,
        capacity: Optional[float] = None,
        preferred_commodities: Optional[List[str]] = None,
        guild_id: Optional[str] = None,
        captain_name: Optional[str] = None,
        home_city_id: Optional[str] = None,
        past_history: str = "",
        banner_impression: str = "",
        archetype: RivalArchetype = RivalArchetype.ARTERIAL_STAPLE_HAULER,
        personality_traits: Optional[List[str]] = None,
        wagon_count: Optional[int] = None,
        guards: int = 2,
    ):
        self.caravan_id = caravan_id
        self.name = name  # Company / caravan name (backward compat)
        self.captain_name = captain_name or name
        self.guild_id = guild_id
        self.home_city_id = home_city_id or start_city
        self.past_history = past_history or f"Seasoned road-factor operating out of {start_city.title()}."
        self.banner_impression = banner_impression or "tarred oak wagons bearing weathered guild brass plates"
        self.archetype = archetype if isinstance(archetype, RivalArchetype) else RivalArchetype.ARTERIAL_STAPLE_HAULER
        self.personality_traits: List[str] = list(personality_traits or [])

        # Fleet & Physical Wagon State (1 wagon = 60 stone capacity)
        if wagon_count is not None:
            self.wagon_count = max(1, int(wagon_count))
            self.capacity = float(capacity) if capacity is not None else round(self.wagon_count * self.WAGON_UNIT_CAPACITY, 1)
        elif capacity is not None:
            self.capacity = float(capacity)
            self.wagon_count = max(1, int(round(self.capacity / self.WAGON_UNIT_CAPACITY)))
        else:
            self.wagon_count = 1
            self.capacity = self.WAGON_UNIT_CAPACITY

        self.wagon_condition: float = 100.0
        self.gold: float = round(float(gold), 2)
        self.guards: int = max(1, int(guards))
        self.preferred_commodities = list(preferred_commodities) if preferred_commodities else list(RAW_COMMODITIES)

        # Navigation & State Machine
        self.status: str = "ACTIVE"  # "ACTIVE", "STRANDED", "BANKRUPT"
        self.state: str = "IN_CITY"  # "IN_CITY", "TRAVELING"
        self.current_city: Optional[str] = start_city
        self.origin_city_id: Optional[str] = start_city
        self.target_city: Optional[str] = None
        self.locked_destination_city_id: Optional[str] = None
        self.current_road: Optional[str] = None
        self.road_progress_days: float = 0.0
        self.prev_road_progress_days: float = 0.0
        self.pace: CaravanPace = CaravanPace.STEADY
        self.stranded_days: int = 0
        self.bankrupt_tavern_city_id: Optional[str] = None

        # Cargo & Purchase Provenance (prevents same-city buy/resell bugs!)
        self.cargo: Dict[str, float] = {c.value: 0.0 for c in Commodity}
        self.cargo_origin_city: Dict[str, str] = {}
        self.cargo_purchase_prices: Dict[str, float] = {}
        self.total_cargo_count: float = 0.0

        # Economics, History, & Rivalry Memory
        self.total_profit_earned: float = 0.0
        self.recent_coups: List[str] = []
        self.player_relation: int = 0  # -100 to +100
        self.grudges: List[RivalGrudge] = []
        self.favors: List[str] = []
        self.last_rumor_day: int = -99
        self.last_poach_day: int = -99
        self.last_motive_event_id: Optional[str] = None
        self.last_cause: Dict[str, str] = {}
        self.pontage_paid_on_current_road: bool = False

    # ------------------------------------------------------------------
    # Attribution, Relation & Physical Description Helpers
    # ------------------------------------------------------------------

    def set_cause(self, variable_name: str, event_id: str):
        self.last_cause[variable_name] = event_id

    def get_cause(self, variable_name: str) -> Optional[str]:
        return self.last_cause.get(variable_name)

    def get_cargo_volume(self) -> float:
        return round(
            sum(qty * get_commodity_weight(comm) for comm, qty in self.cargo.items() if qty > 0.001),
            2,
        )

    def is_bitter_rival(self) -> bool:
        return self.player_relation < -40

    def is_respected_peer(self) -> bool:
        return self.player_relation > 30

    def get_standing_label(self) -> str:
        if self.is_bitter_rival():
            return "BITTER_RIVAL"
        if self.is_respected_peer():
            return "RESPECTED_PEER"
        return "NEUTRAL"

    def adjust_relation(self, delta: int):
        self.player_relation = max(-100, min(100, int(self.player_relation + delta)))

    def add_grudge(
        self,
        day: int,
        city_id: str,
        city_name: str,
        commodity: str,
        reason: str,
        relation_delta: int = -30,
        ledger: Optional[CausalLedger] = None,
    ):
        self.adjust_relation(relation_delta)
        grudge = RivalGrudge(
            day=day,
            city_id=city_id,
            city_name=city_name,
            commodity=commodity,
            reason=reason,
            relation_delta=relation_delta,
        )
        self.grudges.append(grudge)
        if ledger:
            ledger.record_event(
                day=day,
                location_id=city_id,
                event_type="RIVAL_GRUDGE_FORMED",
                mechanical_delta={
                    "rival_id": self.caravan_id,
                    "captain_name": self.captain_name,
                    "commodity": commodity,
                    "relation_delta": relation_delta,
                    "new_relation": self.player_relation,
                    "standing": self.get_standing_label(),
                    "grudge_reason": reason,
                },
                truth_summary=f"RIVAL GRUDGE: {self.captain_name} ({self.name}) vowed retaliation against Lawrence — \"{reason}\" (Relation: {self.player_relation:+d}).",
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[self.captain_name, "Lawrence", city_name],
            )

    def estimate_net_worth(self, world: Optional[WorldGraph] = None) -> float:
        cargo_val = 0.0
        ref_city = None
        if world:
            cid = self.current_city or self.origin_city_id or self.home_city_id
            if cid and cid in world.cities:
                ref_city = world.get_city(cid)
        for comm, qty in self.cargo.items():
            if qty > 0.001:
                unit_p = (
                    ref_city.current_prices.get(comm, self.cargo_purchase_prices.get(comm, 20.0))
                    if ref_city
                    else self.cargo_purchase_prices.get(comm, 20.0)
                )
                cargo_val += qty * unit_p
        fleet_equity = self.wagon_count * 350.0 if self.status != "BANKRUPT" else 0.0
        return round(self.gold + cargo_val + fleet_equity, 1)

    def get_normalized_road_pos(self, road: Road) -> float:
        """
        Returns normalized position along road in [0.0, 1.0] where 0.0 = road.city_a, 1.0 = road.city_b.
        """
        frac = max(0.0, min(1.0, self.road_progress_days / max(0.1, road.distance_days)))
        if self.target_city == road.city_b:
            return frac
        return 1.0 - frac

    def get_prev_normalized_road_pos(self, road: Road) -> float:
        frac = max(0.0, min(1.0, self.prev_road_progress_days / max(0.1, road.distance_days)))
        if self.target_city == road.city_b:
            return frac
        return 1.0 - frac

    def describe_visual_clues(self, world: Optional[WorldGraph] = None) -> str:
        """
        Physical, non-magical observation of wagon count, axle sag, cargo peeks, and heading.
        """
        wt = self.get_cargo_volume()
        load_ratio = wt / max(1.0, self.capacity)
        wagon_str = f"{self.wagon_count} wagon" + ("s" if self.wagon_count != 1 else "")

        if self.status == "STRANDED":
            return (
                f"{wagon_str} ({self.banner_impression}) listing sideways in the ruts with a splintered spoke "
                f"and mud-caked hubs ({self.guards} hired blades standing nervous watch)"
            )

        if wt <= 1.0:
            sag = "riding high and empty on dry springs"
            peek = "folded canvas tarps flapping loose"
        else:
            if load_ratio >= 0.70:
                sag = "groaning low on deeply bowed axles"
            elif load_ratio >= 0.35:
                sag = "sitting steadily under a medium trade load"
            else:
                sag = "rolling briskly under a light load"

            # Infer visual peek from heaviest cargo item (without printing exact numbers)
            top_comm = max(self.cargo.items(), key=lambda kv: kv[1])[0]
            peek_map = {
                Commodity.GRAIN.value: "bulging burlap sacks dusted with golden chaff",
                Commodity.FINE_FLOUR.value: "tightly lashed white linen mill-sacks",
                Commodity.TIMBER.value: "chained stacks of raw pine and oak logs overhanging the tailgates",
                Commodity.SEASONED_PLANKS.value: "neatly planed timber boards bound with hemp rope",
                Commodity.IRON_ORE.value: "heavy rust-streaked ore bins biting deep into the roadbed",
                Commodity.WROUGHT_IRON.value: "ringing bundles of dark forged iron bars wrapped in oiled hide",
                Commodity.WEAPONS.value: "long iron-banded armory crates guarded closely by armed outriders",
                Commodity.SALT_SPICE.value: "wax-sealed cedar spice chests and salt kegs smelling faintly of clove",
            }
            peek = peek_map.get(top_comm, "tarpaulin-bound merchant crates")

        heading = ""
        if self.target_city and world and self.target_city in world.cities:
            heading = f", bound toward {world.get_city(self.target_city).name}"
        elif self.current_city and world and self.current_city in world.cities:
            heading = f", parked in {world.get_city(self.current_city).name}'s square"

        pace_note = " at a punishing forced march" if self.pace == CaravanPace.FORCED_MARCH else ""
        return f"{wagon_str} ({self.banner_impression}) {sag} with {peek}{pace_note}{heading}."

    def get_square_status_tag(self) -> str:
        """Compact in-city status string for the City Hub banner."""
        if self.status == "BANKRUPT":
            return "Ruined — Drinking at Tavern"
        wt = self.get_cargo_volume()
        if wt > 1.0:
            top_comm = max(self.cargo.items(), key=lambda kv: kv[1])[0]
            return f"Handling {top_comm}"
        return "Scouting Deals"

    # ------------------------------------------------------------------
    # Main Daily Tick & Economic State Machine
    # ------------------------------------------------------------------

    def tick_day(
        self,
        day: int,
        world: WorldGraph,
        ledger: CausalLedger,
        player: Optional[Any] = None,
        rng: Optional[random.Random] = None,
        is_warmup: bool = False,
    ):
        """
        Executes one day of RivalCaptain logic.
        """
        if self.status == "BANKRUPT":
            return

        r = rng or random

        # Daily guard payroll (real overhead!)
        if not is_warmup:
            wage_bill = round(self.guards * self.GUARD_DAILY_WAGE, 2)
            if self.gold >= wage_bill:
                self.gold = round(self.gold - wage_bill, 2)
            else:
                self.gold = 0.0
                if self.guards > 1:
                    self.guards -= 1

        if self.state == "IN_CITY":
            self._handle_in_city(day, world, ledger, player=player, rng=r, is_warmup=is_warmup)
        elif self.state == "TRAVELING":
            self._handle_traveling(day, world, ledger, player=player, rng=r, is_warmup=is_warmup)

    def _check_undercut_grudge(
        self,
        city: City,
        commodity: str,
        sale_unit_price: float,
        day: int,
        ledger: CausalLedger,
        buy_price: float = 0.0,
    ):
        """
        Detects if Lawrence sold the same commodity in this city within the last 2 days
        and crashed the price or flooded the market right ahead of this RivalCaptain's arrival.
        """
        buy_p = buy_price if buy_price > 0.0 else self.cargo_purchase_prices.get(commodity, 0.0)
        for sale in getattr(city, "recent_player_sales", []):
            if sale.get("commodity") != commodity:
                continue
            if 0 <= (day - sale.get("day", -99)) <= 2:
                drop_pct = sale.get("price_drop_pct", 0.0)
                sold_qty = sale.get("quantity", 0.0)
                if drop_pct >= 0.08 or sold_qty >= 15.0 or (buy_p > 0 and sale_unit_price <= buy_p * 1.15):
                    # Avoid duplicate grudge on same day/city/commodity
                    if any(g.day == day and g.city_id == city.city_id and g.commodity == commodity for g in self.grudges):
                        return
                    delta = -40 if self.archetype == RivalArchetype.CUTTHROAT_SYNDIC else -30
                    reason = f"Undercut my {commodity} convoy at {city.name} on Day {day}"
                    self.add_grudge(
                        day=day,
                        city_id=city.city_id,
                        city_name=city.name,
                        commodity=commodity,
                        reason=reason,
                        relation_delta=delta,
                        ledger=ledger,
                    )
                    return

    def _try_fleet_expansion(self, city: City, day: int, ledger: CausalLedger, is_warmup: bool):
        if is_warmup or self.wagon_count >= self.MAX_WAGONS:
            return
        if self.gold >= self.WAGON_UPGRADE_THRESHOLD:
            self.gold = round(self.gold - self.WAGON_UPGRADE_COST, 2)
            self.wagon_count += 1
            self.capacity = round(self.wagon_count * self.WAGON_UNIT_CAPACITY, 1)
            self.guards += 2
            coup = f"Expanded fleet to {self.wagon_count} wagons in {city.name} on Day {day}"
            self.recent_coups.append(coup)
            if ledger:
                ledger.record_event(
                    day=day,
                    location_id=city.city_id,
                    event_type="RIVAL_FLEET_EXPANDED",
                    mechanical_delta={
                        "rival_id": self.caravan_id,
                        "captain_name": self.captain_name,
                        "company_name": self.name,
                        "wagon_count": self.wagon_count,
                        "capacity": self.capacity,
                        "guards": self.guards,
                        "gold_remaining": self.gold,
                    },
                    truth_summary=(
                        f"RIVAL FLEET EXPANDED: Flush with trade profits, {self.captain_name} ({self.name}) "
                        f"commissioned wagon #{self.wagon_count} ({self.capacity:.0f} stone) and hired elite outriders in {city.name}!"
                    ),
                    parent_event_id=self.last_motive_event_id,
                    discovered_by_player=False,
                    actors_involved=[self.captain_name, self.name, city.name],
                )

    def _check_bankruptcy(self, city: City, day: int, ledger: CausalLedger, is_warmup: bool) -> bool:
        if is_warmup:
            if self.gold < 120.0 and self.get_cargo_volume() <= 0.1:
                self.gold = 350.0  # Keep warmup rivals operating steadily
            return False

        if self.gold < 30.0 and self.get_cargo_volume() <= 0.1:
            self.status = "BANKRUPT"
            self.state = "IN_CITY"
            self.bankrupt_tavern_city_id = city.city_id
            self.target_city = None
            self.locked_destination_city_id = None
            self.current_road = None
            if ledger:
                ledger.record_event(
                    day=day,
                    location_id=city.city_id,
                    event_type="RIVAL_MERCHANT_BANKRUPTED",
                    mechanical_delta={
                        "rival_id": self.caravan_id,
                        "captain_name": self.captain_name,
                        "company_name": self.name,
                        "final_gold": self.gold,
                        "tavern_city_id": city.city_id,
                    },
                    truth_summary=(
                        f"RIVAL BANKRUPTCY: Ruined by steep losses and depleted capital ({self.gold:.1f}g left), "
                        f"{self.captain_name} ({self.name}) auctioned off their last axle in {city.name} and retreated to the local tavern."
                    ),
                    parent_event_id=self.last_motive_event_id,
                    discovered_by_player=True,
                    actors_involved=[self.captain_name, self.name, city.name],
                )
            return True
        return False

    def _maybe_plant_false_rumor(self, city: City, day: int, world: WorldGraph, ledger: CausalLedger, rng: Any):
        if day - self.last_rumor_day < 6:
            return
        if not (self.archetype == RivalArchetype.CUTTHROAT_SYNDIC or self.is_bitter_rival()):
            return
        if rng.random() > 0.35:
            return

        # Pick another non-gate city and fabricate an exaggerated phantom price
        other_cids = [
            cid for cid, c in world.cities.items()
            if cid != city.city_id and c.tier != SettlementTier.BORDER_GATE
        ]
        if not other_cids:
            return
        target_cid = rng.choice(other_cids)
        target_city = world.get_city(target_cid)
        comm = rng.choice(list(RAW_COMMODITIES))
        real_p = target_city.current_prices.get(comm, 20.0)
        fake_mult = rng.choice([1.65, 0.55])
        fake_p = round(real_p * fake_mult, 1)

        city.false_rumors.append({
            "planted_by": self.captain_name,
            "rival_id": self.caravan_id,
            "target_city_id": target_cid,
            "target_city_name": target_city.name,
            "commodity": comm,
            "fake_price": fake_p,
            "real_price": real_p,
            "planted_day": day,
            "expires_day": day + 5,
        })
        self.last_rumor_day = day
        if ledger:
            ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="FALSE_TAVERN_RUMOR",
                mechanical_delta={
                    "rival_id": self.caravan_id,
                    "captain_name": self.captain_name,
                    "target_city_id": target_cid,
                    "commodity": comm,
                    "fake_price": fake_p,
                },
                truth_summary=(
                    f"{self.captain_name} bribed tavern drunks in {city.name} to spread a false rumor that "
                    f"{comm} is trading at {fake_p:.1f}g in {target_city.name}."
                ),
                parent_event_id=None,
                discovered_by_player=False,
                actors_involved=[self.captain_name, city.name],
            )

    def _maybe_refine_at_rural_mill(self, city: City, day: int):
        """FRONTIER_OPPORTUNIST captains refine raw cargo at low-tax rural mills before hauling to town."""
        if self.archetype != RivalArchetype.FRONTIER_OPPORTUNIST:
            return
        fac = getattr(city, "facility_type", RuralFacilityType.NONE)
        if fac == RuralFacilityType.NONE or city.tier == SettlementTier.METROPOLIS:
            return
        recipe = PROCESSING_RECIPES.get(fac.value)
        if not recipe:
            return
        in_comm = recipe["input_commodity"]
        out_comm = recipe["output_commodity"]
        fuel_comm = recipe["fuel_commodity"]
        fuel_ratio = recipe["fuel_ratio"]
        qty = self.cargo.get(in_comm, 0.0)
        fee, _ = EconomyEngine.calculate_refining_fee(city)
        if qty >= 5.0 and self.gold >= fee:
            fuel_needed = round(qty * fuel_ratio, 2) if fuel_comm else 0.0
            if fuel_comm and self.cargo.get(fuel_comm, 0.0) < fuel_needed:
                return
            self.gold = round(self.gold - fee, 2)
            city.wealth = round(city.wealth + fee, 2)
            self.cargo[in_comm] = 0.0
            if fuel_comm and fuel_needed > 0:
                self.cargo[fuel_comm] = max(0.0, round(self.cargo[fuel_comm] - fuel_needed, 2))
            self.cargo[out_comm] = round(self.cargo.get(out_comm, 0.0) + qty, 2)
            self.cargo_origin_city[out_comm] = city.city_id
            self.cargo_purchase_prices[out_comm] = round(self.cargo_purchase_prices.get(in_comm, 15.0) * 1.15, 2)

    def _handle_in_city(
        self,
        day: int,
        world: WorldGraph,
        ledger: CausalLedger,
        player: Optional[Any] = None,
        rng: Any = random,
        is_warmup: bool = False,
    ):
        city = world.get_city(self.current_city)
        self.status = "ACTIVE"
        self.pace = CaravanPace.STEADY

        # Repair worn wagons in town/metropolis if affordable
        if self.wagon_condition < 70.0 and self.gold >= 30.0:
            rep_cost = 25.0
            self.gold = round(self.gold - rep_cost, 2)
            city.wealth = round(city.wealth + rep_cost, 1)
            self.wagon_condition = min(100.0, round(self.wagon_condition + 35.0, 1))

        # 1. Liquidate ONLY cargo brought from ANOTHER city (or arriving at locked destination)
        #    NEVER sell cargo that was just purchased in this exact same city!
        sold_any = False
        for comm in Commodity:
            c_name = comm.value
            qty = self.cargo.get(c_name, 0.0)
            if qty <= 0.001:
                continue

            origin_of_cargo = self.cargo_origin_city.get(c_name)
            arrived_at_dest = (self.locked_destination_city_id == city.city_id)
            is_foreign_cargo = (origin_of_cargo is not None and origin_of_cargo != city.city_id)
            # Legacy compatibility: if cargo was injected manually without origin tracking, allow selling
            if origin_of_cargo is None:
                is_foreign_cargo = True

            if not (arrived_at_dest or is_foreign_cargo):
                continue

            # If at locked destination or carrying imported cargo, liquidate now
            buy_p = self.cargo_purchase_prices.get(c_name, 0.0)
            revenue, old_p, new_p, delta = EconomyEngine.execute_sale_to_city(city, c_name, qty)
            self.gold = round(self.gold + revenue, 2)
            self.cargo[c_name] = 0.0
            self.cargo_origin_city.pop(c_name, None)
            self.cargo_purchase_prices.pop(c_name, None)
            sold_any = True

            unit_sale_p = delta.get("unit_sale_price", old_p)
            if buy_p > 0.0:
                run_profit = round(revenue - (qty * buy_p), 1)
                self.total_profit_earned = round(self.total_profit_earned + run_profit, 1)
                if not is_warmup and run_profit >= 220.0:
                    self.recent_coups.append(
                        f"Cleared +{run_profit:.0f}g hauling {qty:.0f} {c_name} into {city.name} (Day {day})"
                    )
                    self.recent_coups = self.recent_coups[-5:]

            # Undercut Grudge Detection against Lawrence
            if not is_warmup:
                self._check_undercut_grudge(city, c_name, unit_sale_p, day, ledger, buy_price=buy_p)

            pct_drop = (old_p - new_p) / max(0.01, old_p)
            if not is_warmup and pct_drop > 0.15 and ledger:
                motive_id = self.last_motive_event_id
                truth = (
                    f"{self.name} ({self.captain_name}) equalized the market by selling {qty:.0f} units of {c_name} at {city.name}, "
                    f"compressing the local price by {pct_drop * 100:.1f}% (from {old_p:.1f}g down to {new_p:.1f}g)."
                )
                dump_evt = ledger.record_event(
                    day=day,
                    location_id=city.city_id,
                    event_type="RIVAL_ARBITRAGE_EQUALIZATION",
                    mechanical_delta=delta,
                    truth_summary=truth,
                    parent_event_id=motive_id,
                    discovered_by_player=False,
                    actors_involved=[self.name, self.captain_name, city.name],
                )
                self.last_motive_event_id = dump_evt.event_id
                city.set_cause(f"inventory.{c_name}", dump_evt.event_id)
                city.set_cause(f"price.{c_name}", dump_evt.event_id)

        if sold_any:
            self.locked_destination_city_id = None

        # Check fleet expansion or bankruptcy after liquidation
        self._try_fleet_expansion(city, day, ledger, is_warmup=is_warmup)
        if self._check_bankruptcy(city, day, ledger, is_warmup=is_warmup):
            return

        # Archetype / Bitter Rival in-city mischief
        if not is_warmup:
            self._maybe_plant_false_rumor(city, day, world, ledger, rng)
            self._maybe_refine_at_rural_mill(city, day)

        # If carrying locked cargo that belongs to another destination (e.g., after turning back from destroyed bridge),
        # try to route toward an alternate passable city rather than re-buying or dumping locally!
        if self.get_cargo_volume() > 1.0:
            self._redepart_with_existing_cargo(city, world)
            return

        # 2. Evaluate Arbitrage Across Passable Neighbors with TRUE Net Margin Calculation
        neighbors = world.get_neighbors(city.city_id)
        best_opportunity = None
        best_score = -999.0

        # CRISIS_VULTURE keeps 35% cash reserve during peacetime, unleashes 90% on active crisis runs!
        crisis_targets = {
            cid for cid, c in world.cities.items()
            if cid != city.city_id and c.tier != SettlementTier.BORDER_GATE and c.has_active_crisis()
        }

        eval_comms = list(self.preferred_commodities)
        if self.archetype == RivalArchetype.CRISIS_VULTURE or self.archetype == RivalArchetype.CUTTHROAT_SYNDIC:
            for rc in RAW_COMMODITIES:
                if rc not in eval_comms:
                    eval_comms.append(rc)
        if self.archetype == RivalArchetype.FRONTIER_OPPORTUNIST:
            for c_enum in Commodity:
                if c_enum.value not in eval_comms:
                    eval_comms.append(c_enum.value)

        for target_id, road in neighbors:
            if not road.is_passable():
                continue
            target_city = world.get_city(target_id)
            if target_city.tier == SettlementTier.BORDER_GATE:
                continue
            if getattr(road, "is_rural_spur", False) and self.archetype != RivalArchetype.FRONTIER_OPPORTUNIST:
                continue

            is_crisis_dest = (target_id in crisis_targets)
            spend_cap_ratio = (
                0.90 if (self.archetype == RivalArchetype.CRISIS_VULTURE and is_crisis_dest)
                else (0.55 if self.archetype == RivalArchetype.CRISIS_VULTURE else 0.80)
            )
            est_days = max(1.0, road.distance_days / (1.35 if is_crisis_dest and self.archetype == RivalArchetype.CRISIS_VULTURE else 1.0))

            for c_name in eval_comms:
                avail_stock = city.inventory.get(c_name, 0.0)
                if avail_stock < 8.0:
                    continue

                unit_wt = max(0.1, get_commodity_weight(c_name))
                local_buy_p = city.current_prices.get(c_name, 20.0)
                max_by_gold = (self.gold * spend_cap_ratio) / max(0.1, local_buy_p)
                max_by_cap = max(0.0, self.capacity - self.get_cargo_volume()) / unit_wt
                max_by_stock = avail_stock * 0.75  # Don't drain 100% of a town in one gulp
                qty_to_buy = round(min(max_by_gold, max_by_cap, max_by_stock), 1)
                if qty_to_buy < 5.0:
                    continue

                # True slippage-adjusted purchase cost & destination sale revenue!
                est_buy_cost, _ = EconomyEngine.get_estimated_purchase_cost(city, c_name, qty_to_buy, paid_in_hard_coin=True)
                est_sale_rev, _ = EconomyEngine.get_estimated_sale_revenue(target_city, c_name, qty_to_buy)

                # Deduct estimated destination gate tariff, midpoint pontage toll, and trip guard wages
                est_gate_toll = 0.0
                if target_city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
                    base_rate = EconomyEngine.get_city_brokerage_spread(target_city)
                    est_gate_toll = qty_to_buy * target_city.base_prices.get(c_name, 20.0) * base_rate
                elif target_city.tier == SettlementTier.VILLAGE:
                    est_gate_toll = 5.0

                est_pontage = road.calculate_pontage_toll(qty_to_buy * unit_wt) if road.crossing_type != CrossingType.NONE else 0.0
                est_wages = 0.0 if is_warmup else (self.guards * self.GUARD_DAILY_WAGE * est_days)

                net_profit = est_sale_rev - est_buy_cost - est_gate_toll - est_pontage - est_wages
                min_hurdle = 8.0 if self.archetype == RivalArchetype.ARTERIAL_STAPLE_HAULER else 14.0

                if net_profit > min_hurdle:
                    danger_factor = 0.75 + (road.danger_level * 1.4)
                    archetype_mult = 1.0
                    if self.archetype == RivalArchetype.CRISIS_VULTURE and is_crisis_dest:
                        archetype_mult = 2.4
                    elif self.archetype == RivalArchetype.ARTERIAL_STAPLE_HAULER and road.danger_level <= 0.30:
                        archetype_mult = 1.3
                    elif self.archetype == RivalArchetype.FRONTIER_OPPORTUNIST and target_city.tier in (SettlementTier.VILLAGE, SettlementTier.OUTPOST):
                        archetype_mult = 1.5

                    score = (net_profit * archetype_mult) / (est_days * danger_factor)
                    if score > best_score:
                        best_score = score
                        best_opportunity = (target_id, road, c_name, qty_to_buy, is_crisis_dest)

        # 3. Execute Buy, Lock Destination, & Depart Immediately (Impossible to sell in same city!)
        if best_opportunity and best_score > 1.0:
            target_id, road, c_name, qty_to_buy, is_crisis_dest = best_opportunity
            cost, old_p, new_p, delta = EconomyEngine.execute_purchase_from_city(city, c_name, qty_to_buy)
            actual_bought = delta.get("quantity_bought", qty_to_buy)
            if actual_bought <= 0.1 or cost > self.gold:
                return

            self.gold = round(self.gold - cost, 2)
            self.cargo[c_name] = round(self.cargo.get(c_name, 0.0) + actual_bought, 2)
            self.cargo_origin_city[c_name] = city.city_id
            self.cargo_purchase_prices[c_name] = delta.get("execution_price", old_p)

            # Hire guards based on road danger
            desired_guards = int(road.danger_level * 4) + 1
            if self.guards < desired_guards and self.gold > 35.0:
                hired = min(desired_guards - self.guards, int((self.gold - 25.0) / 10.0))
                if hired > 0:
                    self.guards += hired
                    self.gold = round(self.gold - hired * 10.0, 2)

            pct_rise = (new_p - old_p) / max(0.01, old_p)
            if not is_warmup and pct_rise > 0.15 and ledger:
                buy_evt = ledger.record_event(
                    day=day,
                    location_id=city.city_id,
                    event_type="ARBITRAGE_BUY",
                    mechanical_delta=delta,
                    truth_summary=(
                        f"{self.name} ({self.captain_name}) bought {actual_bought:.0f} units of {c_name} at {city.name}, "
                        f"raising local price by {pct_rise * 100:.1f}% for an arbitrage run to {world.get_city(target_id).name}."
                    ),
                    parent_event_id=self.last_motive_event_id,
                    discovered_by_player=False,
                    actors_involved=[self.name, self.captain_name],
                )
                self.last_motive_event_id = buy_evt.event_id
                city.set_cause(f"inventory.{c_name}", buy_evt.event_id)
                city.set_cause(f"price.{c_name}", buy_evt.event_id)

            # Depart & Lock Destination
            self.state = "TRAVELING"
            self.origin_city_id = city.city_id
            self.target_city = target_id
            self.locked_destination_city_id = target_id
            self.current_road = road.road_id
            self.road_progress_days = 0.0
            self.prev_road_progress_days = 0.0
            self.current_city = None
            self.pontage_paid_on_current_road = False
            self.pace = CaravanPace.FORCED_MARCH if (self.archetype == RivalArchetype.CRISIS_VULTURE and is_crisis_dest) else CaravanPace.STEADY

        else:
            # No profitable outbound cargo from this hub (e.g. a sink garrison like Dunmere) ->
            # Deadhead (ride empty) to the neighbor offering the best surplus supply or closest to an active crisis!
            reposition_target = None
            best_rep_score = -1.0
            for target_id, road in neighbors:
                if not road.is_passable():
                    continue
                t_city = world.get_city(target_id)
                if t_city.tier == SettlementTier.BORDER_GATE:
                    continue
                if getattr(road, "is_rural_spur", False) and self.archetype != RivalArchetype.FRONTIER_OPPORTUNIST:
                    continue
                # Score neighbor by surplus availability of preferred goods (inverse price vs base_price)
                surplus_score = 0.0
                for c_name in eval_comms:
                    if t_city.inventory.get(c_name, 0.0) >= 18.0:
                        bp = max(1.0, t_city.base_prices.get(c_name, 20.0))
                        cp = t_city.current_prices.get(c_name, bp)
                        if cp <= bp * 1.08:
                            surplus_score += (bp / max(1.0, cp))
                # If a crisis exists across the network, prioritize neighbors that border the crisis city!
                if crisis_targets:
                    adj_to_crisis = any(
                        nid in crisis_targets and r2.is_passable()
                        for nid, r2 in world.get_neighbors(target_id)
                    )
                    if adj_to_crisis and target_id not in crisis_targets:
                        surplus_score += 8.0 if self.archetype == RivalArchetype.CRISIS_VULTURE else 3.0
                rep_score = (surplus_score + 0.5) / max(1.0, road.distance_days * (1.0 + road.danger_level))
                if rep_score > best_rep_score:
                    best_rep_score = rep_score
                    reposition_target = (target_id, road, bool(crisis_targets and self.archetype == RivalArchetype.CRISIS_VULTURE))

            # Only deadhead if there is genuine surplus elsewhere (avoid oscillating pointlessly every tick)
            if reposition_target and (best_rep_score > 0.35 or (day + len(self.caravan_id)) % 3 == 0):
                target_id, road, forced = reposition_target
                self.state = "TRAVELING"
                self.origin_city_id = city.city_id
                self.target_city = target_id
                self.locked_destination_city_id = target_id
                self.current_road = road.road_id
                self.road_progress_days = 0.0
                self.prev_road_progress_days = 0.0
                self.current_city = None
                self.pontage_paid_on_current_road = False
                self.pace = CaravanPace.FORCED_MARCH if forced else CaravanPace.STEADY

    def _redepart_with_existing_cargo(self, city: City, world: WorldGraph):
        """Routes a caravan carrying leftover cargo to the best passable neighbor (not origin)."""
        neighbors = world.get_neighbors(city.city_id)
        best_target = None
        best_road = None
        best_val = -1.0
        for tid, road in neighbors:
            if not road.is_passable():
                continue
            tc = world.get_city(tid)
            if tc.tier == SettlementTier.BORDER_GATE:
                continue
            val = sum(qty * tc.current_prices.get(c, 10.0) for c, qty in self.cargo.items() if qty > 0.001)
            if val > best_val:
                best_val = val
                best_target = tid
                best_road = road
        if best_target and best_road:
            self.state = "TRAVELING"
            self.origin_city_id = city.city_id
            self.target_city = best_target
            self.locked_destination_city_id = best_target
            self.current_road = best_road.road_id
            self.road_progress_days = 0.0
            self.prev_road_progress_days = 0.0
            self.current_city = None
            self.pontage_paid_on_current_road = False

    def _handle_traveling(
        self,
        day: int,
        world: WorldGraph,
        ledger: CausalLedger,
        player: Optional[Any] = None,
        rng: Any = random,
        is_warmup: bool = False,
    ):
        road = world.get_road(self.current_road)
        self.prev_road_progress_days = self.road_progress_days

        # If currently STRANDED (mud bog / snapped axle), wait 2 days to jury-rig before resuming
        if self.status == "STRANDED":
            self.stranded_days += 1
            if self.stranded_days >= 2:
                self.status = "ACTIVE"
                self.stranded_days = 0
                self.wagon_condition = max(self.wagon_condition, 45.0)
            return

        # Check impassable dead end on deep river -> turn around safely
        if road.crossing_type == CrossingType.DEEP_RIVER and road.bridge_status == BridgeStatus.DESTROYED:
            origin = road.city_a if self.target_city == road.city_b else road.city_b
            self.origin_city_id = self.target_city
            self.target_city = origin
            self.road_progress_days = max(0.0, road.distance_days - self.road_progress_days)
            self.prev_road_progress_days = self.road_progress_days
            return

        # Travel speed & wagon wear
        pace_mult = 1.35 if self.pace == CaravanPace.FORCED_MARCH else 1.0
        daily_speed = 1.0 * (0.8 + 0.4 * road.road_quality) * pace_mult
        self.road_progress_days += daily_speed

        if not is_warmup:
            wear = round((1.4 if self.pace == CaravanPace.FORCED_MARCH else 0.9) * max(0.6, 1.8 - road.road_quality), 1)
            self.wagon_condition = max(10.0, round(self.wagon_condition - wear, 1))
            if self.wagon_condition < 32.0 and rng.random() < 0.25:
                self.status = "STRANDED"
                self.stranded_days = 0
                return

        # Road traversal improves road quality and suppresses bandits
        world.record_road_traversal(road.road_id)

        # Midpoint crossing & Pontage payment
        if not self.pontage_paid_on_current_road and self.road_progress_days >= (0.5 * road.distance_days):
            self.pontage_paid_on_current_road = True
            if road.crossing_type != CrossingType.NONE and road.bridge_status == BridgeStatus.INTACT_BRIDGE:
                toll = road.calculate_pontage_toll(self.get_cargo_volume())
                toll_paid = min(self.gold, toll)
                self.gold = max(0.0, round(self.gold - toll_paid, 2))
                if road.pontage_status == PontageStatus.PLAYER_LEASED:
                    if player and not is_warmup:
                        player.gold = round(player.gold + toll_paid, 2)
                        player.log_journey(
                            day=day,
                            location_id=road.road_id,
                            action_type="PONTAGE_COLLECTION",
                            summary=f"Collected {toll_paid:.1f}g in pontage tolls from {self.name} crossing {road.name}.",
                            details={"rival": self.name, "toll": toll_paid, "road": road.road_id},
                        )
                elif road.pontage_status == PontageStatus.HONEST_MAINTENANCE:
                    road.maintenance_fund += toll_paid
                elif road.pontage_status == PontageStatus.EMBEZZLED:
                    city_a = world.get_city(road.city_a)
                    city_a.wealth += toll_paid

        # Ambush check (only after warmup)
        if not is_warmup:
            ambush_risk = max(0.0, (road.danger_level * 0.14) - (self.guards * 0.025))
            if rng.random() < ambush_risk:
                lost_guards = min(max(0, self.guards - 1), rng.randint(0, 1))
                self.guards -= lost_guards
                stolen_goods = 0.0
                for c_name, q in self.cargo.items():
                    if q > 4.0:
                        stolen = min(q, round(q * 0.35, 1))
                        self.cargo[c_name] = max(0.0, round(self.cargo[c_name] - stolen, 1))
                        stolen_goods += stolen
                        break

                if (stolen_goods > 0 or lost_guards > 0) and ledger:
                    ledger.record_event(
                        day=day,
                        location_id=road.road_id,
                        event_type="ROUTE_AMBUSH",
                        mechanical_delta={
                            "road_danger": road.danger_level,
                            "guards_lost": lost_guards,
                            "cargo_lost": stolen_goods,
                            "rival_id": self.caravan_id,
                        },
                        truth_summary=(
                            f"{self.name} ({self.captain_name}) was ambushed by bandits along {road.name}. "
                            f"Casualties: {lost_guards} guards, {stolen_goods:.0f} cargo lost."
                        ),
                        parent_event_id=self.last_motive_event_id,
                        discovered_by_player=False,
                        actors_involved=[self.name, self.captain_name, "Bandits"],
                    )

        # Arrival check
        if self.road_progress_days >= road.distance_days:
            dest_city = world.get_city(self.target_city)
            if self.get_cargo_volume() > 0.0:
                if dest_city.tier == SettlementTier.VILLAGE:
                    fee = min(self.gold, 5.0)
                    self.gold = round(self.gold - fee, 2)
                    dest_city.wealth = round(dest_city.wealth + fee, 1)
                elif dest_city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
                    base_rate = EconomyEngine.get_city_brokerage_spread(dest_city)
                    toll = sum(
                        self.cargo[c.value] * dest_city.base_prices.get(c.value, 20.0) * base_rate
                        for c in Commodity if self.cargo.get(c.value, 0) > 0
                    )
                    toll_paid = min(self.gold, round(toll, 2))
                    self.gold = round(self.gold - toll_paid, 2)
                    dest_city.wealth = round(dest_city.wealth + toll_paid, 1)

            self.state = "IN_CITY"
            self.current_city = self.target_city
            self.target_city = None
            self.current_road = None
            self.road_progress_days = 0.0
            self.prev_road_progress_days = 0.0
            self.pace = CaravanPace.STEADY

    def to_dict(self, world: Optional[WorldGraph] = None) -> Dict[str, Any]:
        return {
            "caravan_id": self.caravan_id,
            "captain_name": self.captain_name,
            "company_name": self.name,
            "archetype": self.archetype.value,
            "home_city_id": self.home_city_id,
            "guild_id": self.guild_id,
            "past_history": self.past_history,
            "banner_impression": self.banner_impression,
            "personality_traits": list(self.personality_traits),
            "status": self.status,
            "state": self.state,
            "current_city": self.current_city,
            "current_road": self.current_road,
            "gold": round(self.gold, 2),
            "wagon_count": self.wagon_count,
            "capacity": round(self.capacity, 1),
            "wagon_condition": round(self.wagon_condition, 1),
            "guards": self.guards,
            "estimated_net_worth": self.estimate_net_worth(world),
            "total_profit_earned": round(self.total_profit_earned, 1),
            "player_relation": self.player_relation,
            "standing_toward_player": self.get_standing_label(),
            "grudges": [g.to_dict() for g in self.grudges],
            "recent_coups": list(self.recent_coups),
            "bankrupt_tavern_city_id": self.bankrupt_tavern_city_id,
        }


# ---------------------------------------------------------------------------
# Visible Mid-Road Caravan Encounters
# ---------------------------------------------------------------------------

def check_roadside_encounter(
    player: Any,
    caravans: List[RivalCaptain],
    world: WorldGraph,
    day: int,
    player_prev_progress: float,
) -> Optional[RoadEncounter]:
    """
    Checks whether the player's caravan crosses paths with, overtakes/is overtaken by,
    or passes a stranded RivalCaptain on the exact same road_id during this day's march.
    """
    if not player.current_road or not player.target_city:
        return None
    road = world.get_road(player.current_road)
    if not road:
        return None

    encountered = getattr(player, "encountered_rivals_on_road", set())

    # Compute player's normalized [0.0, 1.0] interval along road.city_a -> road.city_b
    p_frac_prev = max(0.0, min(1.0, player_prev_progress / max(0.1, road.distance_days)))
    p_frac_curr = max(0.0, min(1.0, player.road_progress_days / max(0.1, road.distance_days)))
    if player.target_city == road.city_b:
        p0, p1 = p_frac_prev, p_frac_curr
    else:
        p0, p1 = 1.0 - p_frac_prev, 1.0 - p_frac_curr

    for rival in caravans:
        if rival.status == "BANKRUPT" or rival.current_road != road.road_id:
            continue
        if rival.caravan_id in encountered:
            continue

        r0 = rival.get_prev_normalized_road_pos(road)
        r1 = rival.get_normalized_road_pos(road)
        same_dir = (rival.target_city == player.target_city)

        # Crossing / Overtaking / Proximity check:
        # Either the signed difference (p - r) changed sign, or endpoints lie within 0.18 of road length
        d0 = p0 - r0
        d1 = p1 - r1
        crossed = (d0 * d1 <= 0.0)
        close_pass = (abs(d1) <= 0.18) or (abs(p1 - r0) <= 0.15)

        if not (crossed or close_pass):
            continue

        if rival.status == "STRANDED":
            enc_type = "STRANDED_DISTRESS"
        elif same_dir:
            enc_type = "OVERTAKING_RACE"
        else:
            enc_type = "CROSSING_PATHS"

        heading_name = world.get_city(rival.target_city).name if (rival.target_city and rival.target_city in world.cities) else "Unknown"
        encountered.add(rival.caravan_id)
        player.encountered_rivals_on_road = encountered

        return RoadEncounter(
            encounter_id=f"enc_{day:02d}_{rival.caravan_id}",
            day=day,
            road_id=road.road_id,
            road_name=road.name,
            rival=rival,
            encounter_type=enc_type,
            same_direction=same_dir,
            visual_clues=rival.describe_visual_clues(world),
            rival_origin_city_id=rival.origin_city_id,
            rival_heading_city_id=rival.target_city,
            rival_heading_city_name=heading_name,
            player_target_city_id=player.target_city,
        )
    return None


def resolve_road_encounter(
    encounter: RoadEncounter,
    choice: str,
    player: Any,
    world: WorldGraph,
    ledger: Optional[CausalLedger],
    day: int,
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    """
    Resolves a Roadside Caravan Encounter choice:
      - HAIL_GOSSIP: Exchange fresh road/bridge/market gossip (Cutthroat Syndic / Bitter Rival may lie!)
      - FORCED_MARCH_RACE: Push forced march (+0.6d progress, +5% wear, -3 morale) to beat rival to gate
      - DISTRESS_HELP: Sell Timber/repair supplies at +65% markup (+25 relation, fixes stranded rival)
      - DISTRESS_VULTURE: Buy stranded rival's cargo at -40% discount (-35 relation + permanent grudge)
      - JOIN_CONVOY: Pool guards for remainder of road (+10 relation, convoy guard bonus)
      - RIDE_ON: Pass politely without stopping
    """
    r = rng or random
    rival = encounter.rival
    road = world.get_road(encounter.road_id)
    summary = ""
    result: Dict[str, Any] = {"choice": choice, "rival_id": rival.caravan_id, "success": True}

    if choice == "HAIL_GOSSIP":
        src_cid = encounter.rival_origin_city_id or rival.home_city_id
        src_city = world.get_city(src_cid) if (src_cid and src_cid in world.cities) else None
        is_deceptive = (
            (rival.archetype == RivalArchetype.CUTTHROAT_SYNDIC or rival.is_bitter_rival())
            and not rival.is_respected_peer()
            and r.random() < 0.70
        )
        if src_city:
            comm = r.choice(list(RAW_COMMODITIES))
            real_p = src_city.current_prices.get(comm, 20.0)
            if is_deceptive:
                fake_p = round(real_p * r.choice([1.60, 0.55]), 1)
                if getattr(player, "knowledge", None):
                    player.knowledge.update_city_price_rumor(
                        src_city.city_id, comm, fake_p, day, source=f"Road Talk ({rival.captain_name})", credibility=0.55
                    )
                if src_city.city_id in player.known_market_data:
                    player.known_market_data[src_city.city_id]["prices"][comm] = fake_p
                    player.known_market_data[src_city.city_id]["last_updated_day"] = day
                    player.known_market_data[src_city.city_id]["source"] = f"Road Talk ({rival.captain_name})"
                summary = (
                    f"Hailed {rival.captain_name} on {road.name}. With a sly grin, they swore {comm} was moving around "
                    f"{fake_p:.1f}g back in {src_city.name}."
                )
                result["was_deceptive"] = True
            else:
                acc_p = round(real_p if rival.is_respected_peer() else real_p * r.uniform(0.95, 1.05), 1)
                if getattr(player, "knowledge", None):
                    player.knowledge.update_city_price_rumor(
                        src_city.city_id, comm, acc_p, day, source=f"Caravan Intel ({rival.captain_name})", credibility=0.90 if rival.is_respected_peer() else 0.75
                    )
                    # Share fresh road/bridge status for roads touching src_city
                    for adj_r in world.get_roads_from(src_city.city_id):
                        player.knowledge.update_road_intel(adj_r, day=day, source=f"Caravan Intel ({rival.captain_name})")
                if src_city.city_id in player.known_market_data:
                    player.known_market_data[src_city.city_id]["prices"][comm] = acc_p
                    player.known_market_data[src_city.city_id]["last_updated_day"] = day
                    player.known_market_data[src_city.city_id]["source"] = f"Caravan Intel ({rival.captain_name})"
                rival.adjust_relation(+5)
                summary = (
                    f"Exchanged road wine and fresh news with {rival.captain_name} on {road.name}! "
                    f"Confirmed {comm} trading near {acc_p:.1f}g in {src_city.name} and updated regional bridge reports."
                )
                result["was_deceptive"] = False
        else:
            rival.adjust_relation(+4)
            summary = f"Exchanged brief road pleasantries with {rival.captain_name} along {road.name}."

    elif choice == "FORCED_MARCH_RACE":
        player.caravan_pace = CaravanPace.FORCED_MARCH
        player.road_progress_days = round(player.road_progress_days + 0.6, 2)
        player.wagon_condition = max(0.0, round(player.wagon_condition - 5.0, 1))
        for m in getattr(player, "mercenaries", []):
            m.morale = max(10, m.morale - 3)
        rival.adjust_relation(-8)
        summary = (
            f"Cracked the whip to race {rival.captain_name} toward {encounter.rival_heading_city_name}! "
            f"Gained +0.6 day lead (-5% wagon wear, -3 retinue morale)."
        )
        result["progress_gain"] = 0.6

    elif choice == "DISTRESS_HELP":
        timber_owned = player.inventory.get(Commodity.TIMBER.value, 0.0)
        if timber_owned >= 2.0:
            qty_sold = min(4.0, timber_owned)
            # Sell at +65% distress markup!
            ref_city = world.get_city(road.city_a)
            base_timber = ref_city.current_prices.get(Commodity.TIMBER.value, 18.0)
            unit_p = round(base_timber * 1.65, 2)
            payment = min(rival.gold, round(qty_sold * unit_p, 2))
            player.inventory[Commodity.TIMBER.value] = max(0.0, round(timber_owned - qty_sold, 2))
            player.gold = round(player.gold + payment, 2)
            rival.gold = max(0.0, round(rival.gold - payment, 2))
            rival.status = "ACTIVE"
            rival.wagon_condition = 75.0
            rival.adjust_relation(+25)
            rival.favors.append(f"Sold emergency repair timber on {road.name} (Day {day})")
            summary = (
                f"Sold {qty_sold:.1f} Timber to stranded {rival.captain_name} at a +65% roadside markup for {payment:.1f}g! "
                f"Their axles are spliced and they departed deeply grateful (Relation: {rival.player_relation:+d})."
            )
            result["gold_earned"] = payment
        else:
            # Lend spare repair tools & muscle for gratitude
            rival.status = "ACTIVE"
            rival.wagon_condition = 60.0
            rival.adjust_relation(+18)
            rival.favors.append(f"Helped haul wagon out of the mire on {road.name} (Day {day})")
            summary = (
                f"Lent your teamsters and iron pry-bars to free {rival.captain_name}'s bogged wagon on {road.name}. "
                f"Earned lasting merchant goodwill (Relation: {rival.player_relation:+d})."
            )

    elif choice == "DISTRESS_VULTURE":
        # Buy stranded rival's cargo at a ruthless 40% discount!
        top_items = [(c, q) for c, q in rival.cargo.items() if q > 0.5]
        if not top_items:
            summary = f"{rival.captain_name}'s stranded wagon had no worthwhile cargo left to vulture."
            result["success"] = False
        else:
            comm, avail_q = max(top_items, key=lambda kv: kv[1])
            ref_city = world.get_city(road.city_a)
            spot_p = ref_city.current_prices.get(comm, 20.0)
            vulture_p = round(spot_p * 0.60, 2)
            unit_wt = max(0.1, get_commodity_weight(comm))
            free_units = max(0.0, (player.capacity - player.get_inventory_weight()) / unit_wt)
            max_afford = player.gold / max(0.1, vulture_p)
            buy_qty = round(min(avail_q, free_units, max_afford), 1)
            if buy_qty >= 0.5:
                cost = round(buy_qty * vulture_p, 2)
                player.gold = round(player.gold - cost, 2)
                rival.gold = round(rival.gold + cost, 2)
                rival.cargo[comm] = max(0.0, round(avail_q - buy_qty, 1))
                player.inventory[comm] = round(player.inventory.get(comm, 0.0) + buy_qty, 1)
                rival.add_grudge(
                    day=day,
                    city_id=road.road_id,
                    city_name=road.name,
                    commodity=comm,
                    reason=f"Vultured my stranded {comm} cargo at 40% off on {road.name} (Day {day})",
                    relation_delta=-35,
                    ledger=ledger,
                )
                summary = (
                    f"Ruthlessly bought {buy_qty:.1f} {comm} off stranded {rival.captain_name} at a 40% distress discount "
                    f"({cost:.1f}g total). {rival.captain_name} swore vengeance (Relation: {rival.player_relation:+d})!"
                )
                result["bought_commodity"] = comm
                result["bought_qty"] = buy_qty
                result["cost"] = cost
            else:
                summary = "Insufficient purse coin or wagon capacity to buy out the stranded cargo."
                result["success"] = False

    elif choice == "JOIN_CONVOY":
        player.convoy_bonus_guards = max(getattr(player, "convoy_bonus_guards", 0), rival.guards)
        rival.adjust_relation(+10)
        summary = (
            f"Formed a temporary road convoy with {rival.captain_name} (+{rival.guards} allied escort guards "
            f"for the rest of {road.name}, Relation: {rival.player_relation:+d})."
        )
        result["convoy_guards"] = rival.guards

    else:  # RIDE_ON
        summary = f"Tipped your hat to {rival.captain_name} ({rival.name}) and rolled on along {road.name}."

    if ledger and choice != "RIDE_ON":
        ledger.record_event(
            day=day,
            location_id=road.road_id,
            event_type="ROADSIDE_CARAVAN_ENCOUNTER",
            mechanical_delta={
                "rival_id": rival.caravan_id,
                "captain_name": rival.captain_name,
                "encounter_type": encounter.encounter_type,
                "choice": choice,
                "new_relation": rival.player_relation,
            },
            truth_summary=summary,
            parent_event_id=None,
            discovered_by_player=True,
            actors_involved=[player.name, rival.captain_name],
        )

    player.log_journey(
        day=day,
        location_id=road.road_id,
        action_type="ROADSIDE_CARAVAN_ENCOUNTER",
        summary=summary,
        details={"rival_id": rival.caravan_id, "captain_name": rival.captain_name, "choice": choice},
    )
    result["summary"] = summary
    return result
