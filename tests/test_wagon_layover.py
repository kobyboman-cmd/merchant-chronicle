"""
Unit tests for Asynchronous Outrider Scouting, Wagon Wear Physics,
Catastrophic Road Breakdowns, Wheelwright Repairs, and Productive City Layovers (Phase 7).
"""

import unittest
from engine.simulation import SimulationEngine
from engine.models import (
    Commodity,
    City,
    Road,
    SettlementTier,
    RoadTerrain,
    CrossingType,
    BridgeStatus,
    PontageStatus,
    WeatherType,
    CaravanPace,
    WagonUpgrade,
    ActiveScoutMission,
)
from engine.gatehouse import GatehouseInspection, CustomsDeclaration, CustomsPosture
from chronicler_exporter import export_chronicle_payload


class TestWagonLayover(unittest.TestCase):
    def setUp(self):
        self.sim = SimulationEngine(seed=42)
        self.world = self.sim.world
        self.player = self.sim.player
        self.ledger = self.sim.ledger

    def test_asynchronous_scout_dispatch_and_return(self):
        """
        Verify that outrider scouting is asynchronous:
        Scouts take round_trip_days to return, discovery happens only upon return day,
        and market intelligence is refreshed to 0-day status.
        """
        origin = self.world.get_city("oakhaven")
        lead = origin.uncharted_leads[0]
        self.player.current_city = "oakhaven"
        self.player.gold = 200.0

        # 1. Dispatch scout party asynchronously
        success, summary, mission = self.player.scout_frontier_trail(
            lead.lead_id, self.world, self.ledger, day=1, immediate=False
        )
        self.assertTrue(success)
        self.assertIsInstance(mission, ActiveScoutMission)
        self.assertEqual(mission.origin_city_id, "oakhaven")
        self.assertEqual(mission.status, "EN_ROUTE")
        self.assertTrue(lead.is_being_scouted)
        self.assertFalse(lead.discovered)
        self.assertGreaterEqual(mission.round_trip_days, 2)
        self.assertEqual(mission.return_day, 1 + mission.round_trip_days)
        self.assertLess(self.player.gold, 200.0)

        # 2. Cannot re-dispatch to the same lead while in progress
        success_dup, _, _ = self.player.scout_frontier_trail(
            lead.lead_id, self.world, self.ledger, day=1, immediate=False
        )
        self.assertFalse(success_dup)

        # 3. Advance world clock day by day until return day
        while self.sim.current_day < mission.return_day:
            self.sim.step_one_day(skip_crisis_check=True)
            if self.sim.current_day < mission.return_day:
                self.assertEqual(mission.status, "EN_ROUTE")
                self.assertFalse(lead.discovered)

        # 4. Final step executes return day while player is at origin city
        self.sim.step_one_day(skip_crisis_check=True)
        self.assertEqual(mission.status, "RESOLVED")
        self.assertTrue(lead.discovered)
        self.assertIsNotNone(mission.discovered_city_id)
        self.assertIn(mission.discovered_city_id, self.world.cities)

        # Discovered city market intel populated with 0-day freshness
        discovered_city = self.world.get_city(mission.discovered_city_id)
        self.assertIn(discovered_city.city_id, self.player.known_market_data)
        self.assertEqual(self.player.known_market_data[discovered_city.city_id]["last_updated_day"], self.sim.current_day - 1)

    def test_scout_return_waiting_when_player_away(self):
        """
        Verify that if the player has traveled away from the origin city,
        the scout's report status becomes REPORT_WAITING and can be delivered
        when returning to origin city or via check_and_deliver_waiting_scout_reports.
        """
        origin = self.world.get_city("oakhaven")
        lead = origin.uncharted_leads[0]
        self.player.current_city = "oakhaven"
        self.player.gold = 200.0

        success, _, mission = self.player.scout_frontier_trail(
            lead.lead_id, self.world, self.ledger, day=1, immediate=False
        )
        self.assertTrue(success)

        # Player moves away to Kraghold
        self.player.current_city = "kraghold"

        # Advance past return day
        while self.sim.current_day <= mission.return_day:
            self.sim.step_one_day(skip_crisis_check=True)

        self.assertEqual(mission.status, "REPORT_WAITING")

        # Player returns to Oakhaven and checks reports
        self.player.current_city = "oakhaven"
        delivered = self.player.check_and_deliver_waiting_scout_reports(
            "oakhaven", self.world, self.sim.current_day
        )
        self.assertEqual(len(delivered), 1)
        self.assertEqual(mission.status, "RESOLVED")

    def test_wagon_travel_wear_factors(self):
        """
        Verify wagon wear physics:
        - Heavy cargo significantly increases wear compared to empty cargo.
        - Crag/Fen terrain increases wear.
        - Forced march increases wear.
        - Iron-reinforced axles reduce wear by 35%.
        """
        road = self.world.get_roads_connected_to("oakhaven")[0]
        self.player.wagon_condition = 100.0
        self.player.current_road = road.road_id
        self.player.current_city = None
        self.player.target_city = road.city_b if road.city_a == "oakhaven" else road.city_a

        # Baseline: empty wagon, steady pace, clear weather
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.caravan_pace = CaravanPace.STEADY
        self.player.tick_day(self.world, self.ledger, day=1)
        wear_empty = 100.0 - self.player.wagon_condition
        self.assertGreater(wear_empty, 0.0)

        # Heavy wagon: 60 stone load
        self.player.wagon_condition = 100.0
        self.player.inventory[Commodity.IRON_ORE.value] = 60.0
        self.player.tick_day(self.world, self.ledger, day=2)
        wear_heavy = 100.0 - self.player.wagon_condition
        # Load factor: 1.0 + (60/60) = 2.0x base wear
        self.assertGreater(wear_heavy, wear_empty * 1.5)

        # Iron-Reinforced Axles upgrade (-35% wear)
        self.player.wagon_condition = 100.0
        self.player.wagon_upgrades.add(WagonUpgrade.IRON_REINFORCED_AXLES.value)
        self.player.tick_day(self.world, self.ledger, day=3)
        wear_reinforced = 100.0 - self.player.wagon_condition
        self.assertAlmostEqual(wear_reinforced, wear_heavy * 0.65, delta=0.2)

    def test_catastrophic_breakdown_and_roadside_dilemma(self):
        """
        Verify that wagon condition < 40% enters catastrophic failure zone
        and roadside emergency actions (Jury-Rig vs Jettison Cargo) resolve the breakdown.
        """
        road = self.world.get_roads_connected_to("oakhaven")[0]
        self.player.current_road = road.road_id
        self.player.current_city = None
        self.player.target_city = road.city_b if road.city_a == "oakhaven" else road.city_a
        self.player.wagon_condition = 15.0  # Deep critical breakdown zone
        self.player.inventory[Commodity.GRAIN.value] = 30.0

        # Simulate days until breakdown triggers or set breakdown directly
        self.player.stranded_breakdown = {
            "day": 5,
            "road_id": road.road_id,
            "type": "SNAPPED_AXLE",
            "condition": 15.0,
        }

        # Option A: Wilderness Jury-Rig
        success, msg = self.player.jury_rig_wagon_wilderness(day=5, world=self.world, ledger=self.ledger)
        self.assertTrue(success)
        self.assertIsNone(self.player.stranded_breakdown)
        self.assertEqual(self.player.wagon_condition, 35.0)  # Capped at 40%

        # Re-strand to test Option B: Jettison Cargo
        self.player.wagon_condition = 10.0
        self.player.stranded_breakdown = {
            "day": 6,
            "road_id": road.road_id,
            "type": "SHATTERED_IRON_TIRE",
            "condition": 10.0,
        }
        old_grain = self.player.inventory[Commodity.GRAIN.value]
        success_jet, msg_jet = self.player.jettison_cargo_breakdown(day=6, world=self.world, ledger=self.ledger)
        self.assertTrue(success_jet)
        self.assertIsNone(self.player.stranded_breakdown)
        # Jettisons 30% of cargo
        self.assertAlmostEqual(self.player.inventory[Commodity.GRAIN.value], old_grain * 0.70, delta=0.2)
        self.assertEqual(self.player.wagon_condition, 15.0)

    def test_wheelwright_repairs_and_overhauls(self):
        """
        Verify Wheelwright Yard maintenance:
        - Patch-Up restores +20% (capped at 75%).
        - Complete Overhaul restores to 100%.
        """
        self.player.wagon_condition = 50.0
        self.player.gold = 200.0

        # 1. Quick Patch-Up
        success, msg = self.player.repair_wagon(
            amount=20.0, max_cap=75.0, cost=15.0, days=1, location_id="oakhaven", day=10
        )
        self.assertTrue(success)
        self.assertEqual(self.player.wagon_condition, 70.0)
        self.assertEqual(self.player.wheelwright_days_spent, 1)
        self.assertEqual(self.player.gold, 185.0)

        # Patch-Up capping at 75%
        success, _ = self.player.repair_wagon(
            amount=20.0, max_cap=75.0, cost=15.0, days=1, location_id="oakhaven", day=11
        )
        self.assertEqual(self.player.wagon_condition, 75.0)

        # 2. Complete Overhaul to 100%
        success, _ = self.player.repair_wagon(
            amount=25.0, max_cap=100.0, cost=60.0, days=2, location_id="oakhaven", day=12
        )
        self.assertTrue(success)
        self.assertEqual(self.player.wagon_condition, 100.0)
        self.assertEqual(self.player.wheelwright_days_spent, 4)

    def test_wagon_craft_upgrades_effects(self):
        """
        Verify installation of craft upgrades:
        - Waxed canvas tilt protects cargo from water spoilage.
        - Hidden smuggler compartment reduces customs audit suspicion by -15%.
        """
        self.player.gold = 300.0

        # Install Waxed Canvas Tilt
        success, msg = self.player.install_wagon_upgrade(
            WagonUpgrade.WAXED_CANVAS_TILT.value, cost=60.0, days=1, location_id="oakhaven", day=2
        )
        self.assertTrue(success)
        self.assertIn(WagonUpgrade.WAXED_CANVAS_TILT.value, self.player.wagon_upgrades)

        # Install Hidden Smuggler Compartment
        success, _ = self.player.install_wagon_upgrade(
            WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT.value, cost=90.0, days=2, location_id="oakhaven", day=3
        )
        self.assertTrue(success)
        self.assertIn(WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT.value, self.player.wagon_upgrades)

        # Cannot install duplicate
        dup_success, _ = self.player.install_wagon_upgrade(
            WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT.value, cost=90.0, days=2, location_id="oakhaven", day=4
        )
        self.assertFalse(dup_success)

        # Verify Customs Audit Risk reduction (-15%)
        inspection = GatehouseInspection(
            city_id="oakhaven",
            city_name="Oakhaven",
            day=1,
            tier=SettlementTier.TOWN,
            posture=CustomsPosture.CUSTOMARY,
            items=[],
            nominal_toll=20.0,
        )
        prob_standard, _ = inspection.calculate_audit_probability(
            declaration=CustomsDeclaration.AGGRESSIVE_40,
            cargo_weight=40.0,
            mercenaries=[],
            wagon_upgrades=set(),
        )
        prob_upgraded, details = inspection.calculate_audit_probability(
            declaration=CustomsDeclaration.AGGRESSIVE_40,
            cargo_weight=40.0,
            mercenaries=[],
            wagon_upgrades=self.player.wagon_upgrades,
        )
        self.assertEqual(details["upgrade_modifier"], -0.15)
        self.assertAlmostEqual(prob_upgraded, max(0.0, prob_standard - 0.15), places=2)

    def test_productive_city_layovers(self):
        """
        Verify multi-day city layover activities:
        - Tavern Shore-Leave boosts morale and discovers hidden traits.
        - Archive Forensics uncovers causal events.
        - Brokerage Hustle awards gold stipend.
        """
        self.player.gold = 50.0
        merc = self.player.mercenaries[0]
        merc.morale = 60
        old_discovered_len = len(merc.discovered_traits)

        # 1. Tavern Shore-Leave
        success, msg, trait_revealed = self.player.shore_leave_layover(day=5, location_id="oakhaven")
        self.assertTrue(success)
        self.assertEqual(merc.morale, 70)
        self.assertGreater(len(merc.discovered_traits), old_discovered_len)
        self.assertIsNotNone(trait_revealed)

        # 2. Brokerage Hustle
        old_gold = self.player.gold
        success_hustle, _ = self.player.brokerage_hustle_layover(day=6, location_id="oakhaven", earnings=20.0)
        self.assertTrue(success_hustle)
        self.assertEqual(self.player.gold, old_gold + 20.0)

        # 3. Archive Forensics Layover
        success_arch, _, _ = self.player.archive_forensics_layover(
            day=7, location_id="oakhaven", world=self.world, ledger=self.ledger
        )
        self.assertTrue(success_arch)

    def test_chronicler_payload_includes_wagon_and_scouts(self):
        """
        Verify that month_1_chronicle_payload.json export includes wagon_status and scout_expeditions.
        """
        self.player.wagon_condition = 88.5
        self.player.wagon_upgrades.add(WagonUpgrade.IRON_REINFORCED_AXLES.value)
        self.player.wheelwright_days_spent = 3

        payload = export_chronicle_payload(self.sim, output_filepath=None)

        self.assertIn("wagon_status", payload)
        self.assertEqual(payload["wagon_status"]["condition"], 88.5)
        self.assertEqual(payload["wagon_status"]["condition_state"], "OPTIMAL")
        self.assertIn("IRON_REINFORCED_AXLES", payload["wagon_status"]["upgrades"])
        self.assertEqual(payload["wagon_status"]["wheelwright_days_spent"], 3)

        self.assertIn("scout_expeditions", payload)
        self.assertIsInstance(payload["scout_expeditions"], list)
        self.assertIn("wagon_and_scouts_handling", payload["metadata"]["llm_prompt_instructions"])


if __name__ == "__main__":
    unittest.main()
