"""
SimulationEngine orchestrating daily ticks, scheduled world shocks,
AI caravan activity, road crises, and player interactions.
"""

from __future__ import annotations
from typing import Dict, List, Optional, Callable, Any
from .world import WorldGraph
from .economy import EconomyEngine
from .ledger import CausalLedger
from .agents import RivalCaravan
from .player import Player
from .models import Commodity
from .domino_engine import DominoEngine


class SimulationEngine:
    """
    Coordinates the 30-day simulation lifecycle, clock ticks, and causal ledgering.
    """

    def __init__(self, seed: Optional[int] = None, world_seed: Optional[int] = None):
        self.world = WorldGraph(seed=world_seed)
        self.ledger = CausalLedger()
        self.current_day: int = 1

        # 3 Autonomous Rival Caravans
        self.caravans: List[RivalCaravan] = [
            RivalCaravan(
                caravan_id="caravan_alden",
                name="Alden's Iron Wheel",
                start_city="kraghold",
                gold=700.0,
                capacity=140.0,
                preferred_commodities=[Commodity.IRON_ORE.value, Commodity.WEAPONS.value],
                guild_id="guild_iron_spire",
            ),
            RivalCaravan(
                caravan_id="caravan_boras",
                name="Boras River Barges",
                start_city="oakhaven",
                gold=550.0,
                capacity=160.0,
                preferred_commodities=[Commodity.GRAIN.value, Commodity.TIMBER.value],
                guild_id="guild_rowen",
            ),
            RivalCaravan(
                caravan_id="caravan_gilded",
                name="The Gilded Compass",
                start_city="vaelis",
                gold=900.0,
                capacity=120.0,
                preferred_commodities=[Commodity.SALT_SPICE.value, Commodity.WEAPONS.value],
                guild_id="guild_milone",
            ),
        ]
        self.world.caravans = self.caravans

        # Player Protagonist
        self.player = Player(
            name="Lawrence",
            start_city="oakhaven",
            gold=250.0,
            capacity=60.0,
            world=self.world,
        )

        # Scheduled events: day -> list of callbacks(engine)
        self.scheduled_events: Dict[int, List[Callable[[SimulationEngine], None]]] = {}

        # Procedural & Emergent Domino Engine
        self.domino_engine = DominoEngine(
            world=self.world,
            ledger=self.ledger,
            caravans=self.caravans,
            seed=seed,
        )

    @property
    def domino(self) -> DominoEngine:
        return self.domino_engine

    def schedule_event(self, day: int, callback: Callable[[SimulationEngine], None]):
        self.scheduled_events.setdefault(day, []).append(callback)

    def step_one_day(self, skip_crisis_check: bool = False) -> Dict[str, Any]:
        """
        Advances the simulation by exactly 1 diurnal cycle and returns structured telemetry.
        """
        day = self.current_day

        # 1. Unused and wild road decay
        self.world.tick_road_degradation()

        # 2. Daily civic production and consumption
        for city in self.world.cities.values():
            EconomyEngine.daily_production_consumption_tick(city)

        # 2b. Traffic-Driven Highway Arbitrage (Background Peddlers)
        highway_transfers = EconomyEngine.simulate_highway_arbitrage(self.world)

        # 2c. Settlement Lifecycle & Dynamic Demographics (Growth, Famine, Abandoned Ruins)
        self.world.tick_settlement_lifecycle(self.ledger, day)

        # 3. Scheduled Geopolitical & Environmental World Shocks (Legacy Callback Support)
        if day in self.scheduled_events:
            for event_fn in self.scheduled_events[day]:
                event_fn(self)

        # 3b. Procedural Root Shocks & Emergent Domino Consequence Rules
        domino_events = self.domino_engine.tick_day(day)

        # 4. Autonomous Rival Caravans
        for caravan in list(self.caravans):
            caravan.tick_day(day, self.world, self.ledger, player=self.player)

        # 5. Check road crisis if player is traversing a road
        road_crisis = None
        if self.player.current_road and not skip_crisis_check:
            road = self.world.get_road(self.player.current_road)
            from .crises import check_and_generate_road_crisis
            road_crisis = check_and_generate_road_crisis(road, self.player, day)

        # 6. Player Diurnal Maintenance & Travel Movement
        prev_city = self.player.current_city
        self.player.tick_day(self.world, self.ledger, day)
        player_arrived = (prev_city is None and self.player.current_city is not None)

        # 6b. Check Guild Promissory Loan Default
        if hasattr(self.player, "check_loan_default"):
            self.player.check_loan_default(self.world, self.ledger, day)

        # 6b2. Daily Municipal Tax-Farm Lease Collections
        tax_lease_reports = []
        if hasattr(self.player, "tick_tax_farm_leases"):
            tax_lease_reports = self.player.tick_tax_farm_leases(self.world, self.ledger, day)

        # 6c. Headless Day-30 Tallage Auto-Resolution
        if day == 30 and len(getattr(self.player, "tallage_history", [])) == 0:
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

        self.current_day += 1

        return {
            "day": day,
            "road_crisis": road_crisis,
            "player_arrived": player_arrived,
            "player_city": self.player.current_city,
            "player_road": self.player.current_road,
            "player_gold": self.player.gold,
            "player_mercenaries": len(self.player.mercenaries),
            "domino_events": domino_events,
            "tax_lease_reports": tax_lease_reports,
        }

    def tick_day(self):
        """
        Advances 1 day without pausing for interactive crises (used in automated simulations/tests).
        """
        self.step_one_day(skip_crisis_check=True)

    def run_until(self, target_day: int):
        while self.current_day <= target_day:
            self.tick_day()
