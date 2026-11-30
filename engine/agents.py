"""
Autonomous rival merchant caravans with state machines, route evaluation,
arbitrage execution, and causal event generation upon market dumping.
"""

from __future__ import annotations
import random
from typing import Dict, List, Optional, Any
from .models import (
    Commodity,
    RAW_COMMODITIES,
    Road,
    City,
    SettlementTier,
    CrossingType,
    BridgeStatus,
    PontageStatus,
    get_commodity_weight,
)
from .world import WorldGraph
from .economy import EconomyEngine
from .ledger import CausalLedger


class RivalCaravan:
    """
    Autonomous AI trading caravan operating on an economic state machine.
    """

    def __init__(
        self,
        caravan_id: str,
        name: str,
        start_city: str,
        gold: float = 600.0,
        capacity: float = 75.0,
        preferred_commodities: Optional[List[str]] = None,
        guild_id: Optional[str] = None,
    ):
        self.caravan_id = caravan_id
        self.name = name
        self.guild_id = guild_id
        self.state = "IN_CITY"  # "IN_CITY" or "TRAVELING"
        self.current_city: Optional[str] = start_city
        self.target_city: Optional[str] = None
        self.current_road: Optional[str] = None
        self.road_progress_days: float = 0.0
        self.cargo: Dict[str, float] = {c.value: 0.0 for c in Commodity}
        self.gold: float = gold
        self.capacity: float = capacity
        self.guards: int = 2
        self.preferred_commodities = preferred_commodities or list(RAW_COMMODITIES)
        self.last_motive_event_id: Optional[str] = None
        self.total_cargo_count: float = 0.0
        self.last_cause: Dict[str, str] = {}
        self.pontage_paid_on_current_road: bool = False

    def set_cause(self, variable_name: str, event_id: str):
        self.last_cause[variable_name] = event_id

    def get_cause(self, variable_name: str) -> Optional[str]:
        return self.last_cause.get(variable_name)

    def get_cargo_volume(self) -> float:
        return round(
            sum(qty * get_commodity_weight(comm) for comm, qty in self.cargo.items() if qty > 0.0),
            2,
        )

    def tick_day(self, day: int, world: WorldGraph, ledger: CausalLedger, player: Optional[Any] = None):
        """
        Executes one day of AI caravan logic.
        """
        if self.state == "IN_CITY":
            self._handle_in_city(day, world, ledger)
        elif self.state == "TRAVELING":
            self._handle_traveling(day, world, ledger, player=player)

    def _handle_in_city(self, day: int, world: WorldGraph, ledger: CausalLedger):
        city = world.get_city(self.current_city)

        # 1. Liquidate any cargo brought into the city
        for comm in Commodity:
            c_name = comm.value
            qty = self.cargo[c_name]
            if qty > 0:
                revenue, old_p, new_p, delta = EconomyEngine.execute_sale_to_city(city, c_name, qty)
                self.gold += revenue
                self.cargo[c_name] = 0.0

                pct_drop = (old_p - new_p) / max(0.01, old_p)

                # Prompt Requirement: If arbitrage selling shifts price by > 15%, log RIVAL_ARBITRAGE_EQUALIZATION
                if pct_drop > 0.15:
                    motive_id = self.last_motive_event_id
                    truth = (
                        f"{self.name} equalized the market by selling {qty:.0f} units of {c_name} at {city.name}, "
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
                        actors_involved=[self.name, city.name],
                    )
                    # Next downstream events can chain off this
                    self.last_motive_event_id = dump_evt.event_id
                    city.set_cause(f"inventory.{c_name}", dump_evt.event_id)
                    city.set_cause(f"price.{c_name}", dump_evt.event_id)

        # 2. Evaluate Arbitrage Across Neighbors: target highest spread / (distance * danger)
        neighbors = world.get_neighbors(city.city_id)
        best_opportunity = None
        best_score = -999.0

        for target_id, road in neighbors:
            if not road.is_passable():
                continue
            target_city = world.get_city(target_id)
            if target_city.tier == SettlementTier.BORDER_GATE:
                continue
            for c_name in self.preferred_commodities:
                local_buy_p = city.current_prices[c_name]
                target_sell_p = target_city.current_prices[c_name]
                # Outposts and Villages have no percentage gate tariffs
                if target_city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
                    dest_tariff = EconomyEngine.get_city_brokerage_spread(target_city)
                    net_sell_p = target_sell_p * (1.0 - dest_tariff)
                else:
                    net_sell_p = target_sell_p
                spread = net_sell_p - local_buy_p

                if spread > 2.0 and city.inventory[c_name] >= 8.0:
                    # Determine affordable/carryable quantity
                    max_by_gold = (self.gold * 0.80) / max(0.1, local_buy_p)
                    max_by_cap = self.capacity - self.get_cargo_volume()
                    max_by_stock = city.inventory[c_name]
                    qty_to_buy = min(max_by_gold, max_by_cap, max_by_stock)

                    if qty_to_buy >= 5.0:
                        # Price spread / (distance * danger) evaluation heuristic
                        danger_factor = 0.75 + (road.danger_level * 1.5)
                        score = (spread * qty_to_buy) / (max(1.0, road.distance_days) * danger_factor)

                        if score > best_score:
                            best_score = score
                            best_opportunity = (target_id, road, c_name, qty_to_buy)

        # 3. Execute Buy & Depart or Rest
        if best_opportunity and best_score > 1.0:
            target_id, road, c_name, qty_to_buy = best_opportunity
            cost, old_p, new_p, delta = EconomyEngine.execute_purchase_from_city(city, c_name, qty_to_buy)
            self.gold -= cost
            self.cargo[c_name] += qty_to_buy

            # Hire guards based on road danger
            desired_guards = int(road.danger_level * 4) + 1
            if self.guards < desired_guards and self.gold > 20.0:
                hired = min(desired_guards - self.guards, int(self.gold / 10.0))
                self.guards += hired
                self.gold -= hired * 10.0

            # Record motive if this purchase shifts price significantly
            pct_rise = (new_p - old_p) / max(0.01, old_p)
            if pct_rise > 0.15:
                buy_evt = ledger.record_event(
                    day=day,
                    location_id=city.city_id,
                    event_type="ARBITRAGE_BUY",
                    mechanical_delta=delta,
                    truth_summary=(
                        f"{self.name} bought {qty_to_buy:.0f} units of {c_name} at {city.name}, "
                        f"raising local price by {pct_rise * 100:.1f}% for an arbitrage run to {world.get_city(target_id).name}."
                    ),
                    parent_event_id=self.last_motive_event_id,
                    discovered_by_player=False,
                    actors_involved=[self.name],
                )
                self.last_motive_event_id = buy_evt.event_id
                city.set_cause(f"inventory.{c_name}", buy_evt.event_id)
                city.set_cause(f"price.{c_name}", buy_evt.event_id)

            # Depart
            self.state = "TRAVELING"
            self.target_city = target_id
            self.current_road = road.road_id
            self.road_progress_days = 0.0
            self.current_city = None
            self.pontage_paid_on_current_road = False

    def _handle_traveling(self, day: int, world: WorldGraph, ledger: CausalLedger, player: Optional[Any] = None):
        road = world.get_road(self.current_road)

        # Check impassable dead end on deep river
        if road.crossing_type == CrossingType.DEEP_RIVER and road.bridge_status == BridgeStatus.DESTROYED:
            origin = road.city_a if self.target_city == road.city_b else road.city_b
            self.target_city = origin
            self.road_progress_days = max(0.0, road.distance_days - self.road_progress_days)
            return

        # Speed increases with road quality
        daily_speed = 1.0 * (0.8 + 0.4 * road.road_quality)
        self.road_progress_days += daily_speed

        # Road traversal improves road quality and decreases danger
        world.record_road_traversal(road.road_id)

        # Midpoint crossing & Pontage payment
        if not self.pontage_paid_on_current_road and self.road_progress_days >= (0.5 * road.distance_days):
            self.pontage_paid_on_current_road = True
            if road.crossing_type != CrossingType.NONE and road.bridge_status == BridgeStatus.INTACT_BRIDGE:
                toll = road.calculate_pontage_toll(self.get_cargo_volume())
                toll_paid = min(self.gold, toll)
                self.gold = max(0.0, round(self.gold - toll_paid, 2))
                if road.pontage_status == PontageStatus.PLAYER_LEASED:
                    if player:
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

        # Ambush check
        ambush_risk = max(0.0, (road.danger_level * 0.15) - (self.guards * 0.03))
        if random.random() < ambush_risk:
            # Skirmish with bandits
            lost_guards = min(self.guards, random.randint(0, 1))
            self.guards -= lost_guards
            stolen_goods = 0.0
            for c_name, q in self.cargo.items():
                if q > 5:
                    stolen = min(q, 5.0)
                    self.cargo[c_name] -= stolen
                    stolen_goods += stolen
                    break

            if stolen_goods > 0 or lost_guards > 0:
                ledger.record_event(
                    day=day,
                    location_id=road.road_id,
                    event_type="ROUTE_AMBUSH",
                    mechanical_delta={
                        "road_danger": road.danger_level,
                        "guards_lost": lost_guards,
                        "cargo_lost": stolen_goods,
                    },
                    truth_summary=(
                        f"{self.name} was ambushed by bandits along {road.name}. "
                        f"Casualties: {lost_guards} guards, {stolen_goods:.0f} cargo lost."
                    ),
                    parent_event_id=self.last_motive_event_id,
                    discovered_by_player=False,
                    actors_involved=[self.name, "Bandits"],
                )

        # Arrival check
        if self.road_progress_days >= road.distance_days:
            dest_city = world.get_city(self.target_city)
            # Gatehouse friction for rival caravans
            if self.get_cargo_volume() > 0.0:
                if dest_city.tier == SettlementTier.VILLAGE:
                    fee = min(self.gold, 5.0)
                    self.gold -= fee
                    dest_city.wealth += fee
                elif dest_city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
                    base_rate = EconomyEngine.get_city_brokerage_spread(dest_city)
                    toll = sum(
                        self.cargo[c.value] * dest_city.base_prices.get(c.value, 20.0) * base_rate
                        for c in Commodity if self.cargo.get(c.value, 0) > 0
                    )
                    toll_paid = min(self.gold, toll)
                    self.gold -= toll_paid
                    dest_city.wealth += toll_paid

            self.state = "IN_CITY"
            self.current_city = self.target_city
            self.target_city = None
            self.current_road = None
            self.road_progress_days = 0.0
