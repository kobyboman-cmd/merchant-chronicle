"""
SimulationEngine orchestrating daily ticks, 28-day pre-history equilibrium warmup,
Major Economic Earthquakes, persistent Rival Merchant Captains, roadside encounters,
and player interactions.
"""

from __future__ import annotations
import random
from typing import Dict, List, Optional, Callable, Any
from .world import WorldGraph
from .economy import EconomyEngine
from .ledger import CausalLedger
from .rivals import RivalCaptain, RoadEncounter, check_roadside_encounter
from .procgen import ProceduralRivalFactory
from .player import Player
from .models import Commodity, SettlementTier
from .domino_engine import DominoEngine
from .speculation import TownFeverManager


class SimulationEngine:
    """
    Coordinates the 30-day simulation lifecycle, silent pre-history equilibrium warmup,
    clock ticks, Rival Captain lifecycle, roadside encounters, and causal ledgering.
    """

    def __init__(
        self,
        seed: Optional[int] = None,
        world_seed: Optional[int] = None,
        warmup_days: int = 28,
    ):
        self.seed = seed
        self.world = WorldGraph(seed=world_seed)
        self.ledger = CausalLedger()
        self.current_day: int = 1
        self._rng = random.Random((seed if seed is not None else 42) ^ 0x7A31)

        # 4 Persistent Dwarf Fortress-Style Rival Merchant Captains (1 per Archetype)
        self.caravans: List[RivalCaptain] = ProceduralRivalFactory.create_initial_home_rivals(
            self.world, seed=seed if seed is not None else 42
        )
        self.world.caravans = self.caravans
        self._replacement_counter: int = 0

        # 25-30 Day Pre-History Equilibrium Warmup (clears warmup clutter before Day 1)
        if warmup_days > 0:
            self._run_equilibrium_warmup(days=warmup_days)

        # Player Protagonist initialized AFTER warmup so Day-1 stale ledgers match equilibrium!
        self.player = Player(
            name="Lawrence",
            start_city="oakhaven",
            gold=250.0,
            capacity=60.0,
            world=self.world,
        )

        # Scheduled events: day -> list of callbacks(engine)
        self.scheduled_events: Dict[int, List[Callable[[SimulationEngine], None]]] = {}

        # Procedural & Emergent Domino Engine (Rare 12-18 Day Major Economic Earthquakes)
        self.domino_engine = DominoEngine(
            world=self.world,
            ledger=self.ledger,
            caravans=self.caravans,
            seed=seed,
        )

        # Ephemeral "Town Fevers" Manager (3-6 Day Local Speculative Crazes)
        self.fever_manager = TownFeverManager(seed=seed)
        start_hub = self.world.cities.get("oakhaven")
        if start_hub:
            self.fever_manager.on_player_visit_city(
                start_hub, self.world, day=1, rng=self._rng, spawn_chance=0.30
            )

    def _run_equilibrium_warmup(self, days: int = 28):
        """
        Silently runs 25-30 days of production, consumption, highway arbitrage, and
        Rival Captain staple hauling BEFORE Day 1 so neighboring cities begin in
        natural transport-cost equilibrium rather than artificial Day-1 starvation.
        """
        warmup_ledger = CausalLedger()
        warmup_rng = random.Random((self.seed if self.seed is not None else 42) ^ 0x4E1F)

        # Snapshot initial populations/tiers/wealth floors so warmup never degrades starting cities
        init_snapshots = {
            cid: (c.tier, c.population, c.prosperity)
            for cid, c in self.world.cities.items()
        }

        for wday in range(1, days + 1):
            for city in self.world.cities.values():
                EconomyEngine.daily_production_consumption_tick(city)
            EconomyEngine.simulate_highway_arbitrage(self.world)
            for caravan in list(self.caravans):
                caravan.tick_day(
                    day=wday,
                    world=self.world,
                    ledger=warmup_ledger,
                    player=None,
                    rng=warmup_rng,
                    is_warmup=True,
                )

        # Clean post-warmup state for crisp Day 1 start
        for cid, city in self.world.cities.items():
            orig_tier, orig_pop, orig_prosp = init_snapshots[cid]
            city.tier = orig_tier
            city.population = orig_pop
            city.prosperity = orig_prosp
            city.consecutive_famine_days = 0
            city.famine_stress_days = 0
            city.active_crises.clear()
            city.recent_player_sales.clear()
            city.false_rumors.clear()
            city.last_cause.clear()
            # Keep every hub's inventory above starvation floor so Day 1 is peacetime equilibrium
            if city.tier != SettlementTier.BORDER_GATE:
                for comm in Commodity:
                    c_name = comm.value
                    min_eq_stock = max(12.0, round(city.target_inventory.get(c_name, 40.0) * 0.45, 1))
                    if city.inventory.get(c_name, 0.0) < min_eq_stock:
                        city.inventory[c_name] = min_eq_stock
            EconomyEngine.update_all_prices(city)

        for road in self.world.roads.values():
            road.traversals_this_month = 0
            road.last_cause.clear()

        # Normalize rivals for Day 1 while preserving their live positions & ongoing trade routes.
        # Cap total working capital (gold + cargo cost) into [450g, 880g] so loaded warmup wagons
        # do not receive phantom bonus gold on top of their cargo!
        for idx, caravan in enumerate(self.caravans):
            caravan.last_motive_event_id = None
            caravan.last_cause.clear()
            caravan.recent_coups.clear()
            caravan.total_profit_earned = 0.0
            caravan.wagon_condition = 100.0
            cargo_val = sum(
                qty * caravan.cargo_purchase_prices.get(comm, 15.0)
                for comm, qty in caravan.cargo.items()
                if qty > 0.001
            )
            target_total_cap = max(450.0, min(880.0, round(caravan.gold + cargo_val, 1)))
            if target_total_cap < 500.0:
                target_total_cap = 550.0 + (idx * 75.0)
            caravan.gold = max(120.0, round(target_total_cap - cargo_val, 1))
            caravan.status = "ACTIVE"

    def _spawn_replacement_upstart(self, bankrupt_rival: RivalCaptain, day: int):
        """Spawns a fresh ambitious procedural RivalCaptain when an existing rival goes bankrupt."""
        self._replacement_counter += 1
        home_hubs = [
            cid for cid, c in self.world.cities.items()
            if c.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)
        ]
        start_cid = self._rng.choice(home_hubs) if home_hubs else (bankrupt_rival.home_city_id or "oakhaven")
        new_seed = (self.seed or 42) + day * 53 + self._replacement_counter * 197
        upstart = ProceduralRivalFactory.create_rival_captain(
            start_city_id=start_cid,
            world=self.world,
            seed=new_seed,
            caravan_id=f"rival_upstart_{day}_{self._replacement_counter}",
            forced_archetype=bankrupt_rival.archetype,
        )
        self.caravans.append(upstart)
        if self.ledger:
            self.ledger.record_event(
                day=day,
                location_id=start_cid,
                event_type="RIVAL_UPSTART_EMERGED",
                mechanical_delta={
                    "rival_id": upstart.caravan_id,
                    "captain_name": upstart.captain_name,
                    "company_name": upstart.name,
                    "archetype": upstart.archetype.value,
                    "replaced_rival_id": bankrupt_rival.caravan_id,
                },
                truth_summary=(
                    f"NEW RIVAL ENTERED THE ROADS: Following {bankrupt_rival.captain_name}'s ruin, ambitious upstart "
                    f"{upstart.captain_name} ({upstart.name}, {upstart.archetype.value}) rolled out of "
                    f"{self.world.get_city(start_cid).name} to claim their routes!"
                ),
                parent_event_id=None,
                discovered_by_player=False,
                actors_involved=[upstart.captain_name, self.world.get_city(start_cid).name],
            )
        return upstart

    @property
    def domino(self) -> DominoEngine:
        return self.domino_engine

    def schedule_event(self, day: int, callback: Callable[[SimulationEngine], None]):
        self.scheduled_events.setdefault(day, []).append(callback)

    def step_one_day(
        self,
        skip_crisis_check: bool = False,
        auto_resolve_arrival: bool = True,
        auto_resolve_tallage: bool = True,
    ) -> Dict[str, Any]:
        """
        Advances the simulation by exactly 1 diurnal cycle and returns structured telemetry.
        """
        day = self.current_day

        # 1. Unused and wild road decay + refresh crisis expiration & severed-river bridge flags
        self.world.tick_road_degradation(day=day)
        self.world.update_river_severance_flags(day=day)

        # 2. Daily civic production and consumption
        for city in self.world.cities.values():
            EconomyEngine.daily_production_consumption_tick(city)

        # 2b. Traffic-Driven Highway Arbitrage (Background Peddlers)
        EconomyEngine.simulate_highway_arbitrage(self.world)

        # 2c. Settlement Lifecycle & Dynamic Demographics (Growth, Famine, Abandoned Ruins)
        self.world.tick_settlement_lifecycle(self.ledger, day)

        # 3. Scheduled Geopolitical & Environmental World Shocks (Legacy Callback Support)
        if day in self.scheduled_events:
            for event_fn in self.scheduled_events[day]:
                event_fn(self)

        # 3b. Procedural Major Economic Earthquakes & Emergent Domino Consequence Rules
        domino_events = self.domino_engine.tick_day(day)

        # 4. Persistent Rival Merchant Captains + Insolvency Upstart Replacements
        newly_bankrupt: List[RivalCaptain] = []
        for caravan in list(self.caravans):
            was_bankrupt = (getattr(caravan, "status", "ACTIVE") == "BANKRUPT")
            caravan.tick_day(day, self.world, self.ledger, player=self.player, rng=self._rng)
            if not was_bankrupt and getattr(caravan, "status", "ACTIVE") == "BANKRUPT":
                newly_bankrupt.append(caravan)

        for ruined in newly_bankrupt:
            self._spawn_replacement_upstart(ruined, day)

        # 4b. Tick Ephemeral Town Fevers (bubbles, coin decrees, auctions, underwriting)
        fever_updates = self.fever_manager.tick_all(
            self.world,
            self.ledger,
            day,
            player=self.player,
            caravans=self.caravans,
            rng=self._rng,
        )

        # 5. Check road crisis if player is traversing a road
        road_crisis = None
        if self.player.current_road and not skip_crisis_check:
            road = self.world.get_road(self.player.current_road)
            from .crises import check_and_generate_road_crisis
            road_crisis = check_and_generate_road_crisis(
                road, self.player, day, world=self.world, rng=self._rng
            )

        # 6. Player Diurnal Maintenance & Travel Movement
        prev_city = self.player.current_city
        prev_road_progress = self.player.road_progress_days
        self.player.tick_day(self.world, self.ledger, day, auto_resolve_arrival=auto_resolve_arrival)
        player_arrived = (prev_city is None and self.player.current_city is not None)

        # 6a. Check Mid-Road Caravan Encounter with any RivalCaptain on the same road
        road_encounter: Optional[RoadEncounter] = None
        if self.player.current_road and not player_arrived:
            road_encounter = check_roadside_encounter(
                player=self.player,
                caravans=self.caravans,
                world=self.world,
                day=day,
                player_prev_progress=prev_road_progress,
            )

        # 6b. Check Guild Promissory Loan Default
        if hasattr(self.player, "check_loan_default"):
            self.player.check_loan_default(self.world, self.ledger, day)

        # 6b2. Daily Municipal Tax-Farm Lease Collections
        tax_lease_reports = []
        if hasattr(self.player, "tick_tax_farm_leases"):
            tax_lease_reports = self.player.tick_tax_farm_leases(self.world, self.ledger, day)

        # 6c. Headless Day-30 Tallage Auto-Resolution
        if auto_resolve_tallage and day == 30 and len(getattr(self.player, "tallage_history", [])) == 0:
            if hasattr(self.player, "conduct_tallage_audit"):
                self.player.conduct_tallage_audit(self.world, self.ledger, declaration_type="CUSTOMARY_65", day=30)

        # 6d. Check Active Outrider Scout Expeditions
        for mission in getattr(self.player, "active_scout_missions", []):
            if mission.status == "EN_ROUTE" and self.current_day >= mission.return_day:
                new_city, new_road = self.world.discover_frontier_city(
                    mission.origin_city_id, mission.target_lead_id, self.ledger, day
                )
                mission.discovered_city_id = new_city.city_id
                mission.discovered_road_id = new_road.road_id

                if self.player.current_city == mission.origin_city_id:
                    mission.status = "RESOLVED"
                    if self.player.knowledge and mission.target_lead_id in self.player.knowledge.map_leads:
                        del self.player.knowledge.map_leads[mission.target_lead_id]
                    self.player.update_city_prices_direct(new_city, day=day)
                    self.player.unveil_local_network(new_city, self.world, day=day)
                    if self.player.knowledge:
                        self.player.knowledge.update_road_intel(new_road, day=day, source="Outrider Survey Report")
                    rel_val = new_city.subordinate_relation.value if hasattr(new_city, "subordinate_relation") else ""
                    fac_val = new_city.facility_type.value if hasattr(new_city, "facility_type") else ""
                    extra_desc = f" [{rel_val} | {fac_val}]" if rel_val and rel_val != "Independent" else ""
                    summary = (
                        f"Outrider scouts returned to {self.world.get_city(mission.origin_city_id).name} with complete survey maps! "
                        f"Discovered {new_city.name} ({new_city.tier.value}{extra_desc}, pop: {new_city.population}) "
                        f"connected via {new_road.name} ({new_road.distance_days:.1f} days, danger {new_road.danger_level:.2f})."
                    )
                    self.player.log_journey(
                        day=day,
                        location_id=mission.origin_city_id,
                        action_type="SCOUT_RETURNED_WITH_MAP",
                        summary=summary,
                        details={"mission_id": mission.mission_id, "new_city": new_city.city_id, "new_road": new_road.road_id},
                    )
                else:
                    mission.status = "REPORT_WAITING"

        # Check and deliver any reports if player is present in an origin city
        if self.player.current_city and hasattr(self.player, "check_and_deliver_waiting_scout_reports"):
            self.player.check_and_deliver_waiting_scout_reports(self.player.current_city, self.world, day)

        # 6e. Roll for new Ephemeral Town Fever on TOWN/METROPOLIS arrival (~30% chance)
        spawned_fever = None
        if player_arrived and self.player.current_city:
            arr_city = self.world.get_city(self.player.current_city)
            spawned_fever = self.fever_manager.on_player_visit_city(
                arr_city, self.world, day, rng=self._rng, spawn_chance=0.30
            )

        self.current_day += 1

        # 6f. Advance asynchronous parallel city work orders (Wheelwright, Livery, Rural Mill)
        completed_orders: List[str] = []
        if hasattr(self.player, "tick_city_work_orders"):
            completed_orders = self.player.tick_city_work_orders(
                self.world, self.ledger, self.current_day
            )

        return {
            "day": day,
            "road_crisis": road_crisis,
            "road_encounter": road_encounter,
            "player_arrived": player_arrived,
            "player_city": self.player.current_city,
            "player_road": self.player.current_road,
            "player_gold": self.player.gold,
            "player_mercenaries": len(self.player.mercenaries),
            "domino_events": domino_events,
            "tax_lease_reports": tax_lease_reports,
            "fever_updates": fever_updates,
            "spawned_fever": spawned_fever,
            "completed_orders": completed_orders,
        }

    def tick_day(self):
        """
        Advances 1 day without pausing for interactive crises (used in automated simulations/tests).
        """
        self.step_one_day(skip_crisis_check=True)

    def run_until(self, target_day: int):
        while self.current_day <= target_day:
            self.tick_day()
