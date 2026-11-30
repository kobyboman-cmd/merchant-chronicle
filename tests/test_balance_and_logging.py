"""
Unit tests validating Month 1 balance & logging tune-ups:
1. Frontier settlement grain subsistence buffer and 12-day grace period preventing premature collapse.
2. Recalibrated wagon wear physics allowing 12-16 days of heavy mountain hauling.
3. Explicit MERCENARY_HIRED journey logging with name, daily wage, and tavern impression.
"""

import unittest
from engine.models import (
    Commodity,
    SettlementTier,
    RoadTerrain,
    CaravanPace,
)
from engine.mercenaries import Mercenary
from engine.simulation import SimulationEngine


class TestBalanceAndLogging(unittest.TestCase):
    def setUp(self):
        self.sim = SimulationEngine()
        self.world = self.sim.world
        self.ledger = self.sim.ledger
        self.player = self.sim.player

    def test_frontier_settlement_grace_period_and_grain_buffer(self):
        """
        Verify that newly discovered frontier settlements:
        1. Spawn with at least 45.0 Grain subsistence buffer.
        2. Have a 12-day grace period where CITY_COLLAPSED_TO_RUINS cannot trigger.
        3. Only collapse after the grace period expires if famine persists.
        """
        day_discovered = 21
        new_city, new_road = self.world.discover_frontier_city(
            origin_city_id="kraghold",
            lead_id="lead_deep_delve",
            ledger=self.ledger,
            day=day_discovered,
        )

        self.assertEqual(new_city.discovered_day, 21)
        self.assertEqual(new_city.grace_period_until_day, 36)  # 21 + 15
        self.assertGreaterEqual(new_city.inventory[Commodity.GRAIN.value], 60.0)

        # Force severe starvation and low population on Day 25 (just 4 days after discovery)
        new_city.inventory[Commodity.GRAIN.value] = 0.0
        new_city.population = 35

        # Tick world lifecycle on Day 25 (within grace period)
        self.world.tick_settlement_lifecycle(self.ledger, day=25)

        # Must NOT collapse into ruins during grace period!
        self.assertEqual(new_city.tier, SettlementTier.OUTPOST)
        collapse_evts_day25 = [
            e for e in self.ledger.get_all_events()
            if e.event_type == "CITY_COLLAPSED_TO_RUINS" and e.location_id == new_city.city_id
        ]
        self.assertEqual(len(collapse_evts_day25), 0)

        # Tick through Day 35 (still within grace period)
        self.world.tick_settlement_lifecycle(self.ledger, day=35)
        self.assertEqual(new_city.tier, SettlementTier.OUTPOST)

        # On Day 36 (grace period expired, day >= 36), prolonged famine triggers collapse
        self.world.tick_settlement_lifecycle(self.ledger, day=36)
        self.assertEqual(new_city.tier, SettlementTier.ABANDONED_RUIN)

        collapse_evts_day36 = [
            e for e in self.ledger.get_all_events()
            if e.event_type == "CITY_COLLAPSED_TO_RUINS" and e.location_id == new_city.city_id
        ]
        self.assertEqual(len(collapse_evts_day36), 1)

    def test_recalibrated_wagon_wear_rate_mountain_hauling(self):
        """
        Verify that a 100% wagon survives 12-16 days of heavy mountain hauling before
        entering the <40% critical failure zone (base wear reduced by ~45%).
        """
        # Connect player to a rugged mountain road
        road = self.world.get_roads_connected_to("kraghold")[0]
        road.terrain_type = RoadTerrain.CRAG_HIGHLANDS
        road.road_quality = 0.50  # Mountain pass quality
        road.distance_days = 100.0  # Long expedition road

        self.player.gold = 5000.0
        self.player.wagon_condition = 100.0
        self.player.current_road = road.road_id
        self.player.current_city = None
        self.player.target_city = road.city_b
        self.player.caravan_pace = CaravanPace.STEADY

        # Fully laden with heavy cargo: 60 stone
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.IRON_ORE.value] = 60.0

        # Simulate 6 days of travel (the exact duration from Month 1 Deep Delve run)
        for d in range(1, 7):
            self.player.tick_day(self.world, self.ledger, day=d)

        # After 6 days, wagon condition should be well above the 40% breakdown threshold (approx 70%)
        # Previously dropped to 16.3%!
        self.assertGreater(self.player.wagon_condition, 65.0)
        self.assertIsNone(self.player.stranded_breakdown)

        # Continue hauling: verify it takes at least 12-16 days to reach <40%
        days_to_critical = 6
        while self.player.wagon_condition >= 40.0 and days_to_critical < 30:
            days_to_critical += 1
            self.player.tick_day(self.world, self.ledger, day=days_to_critical)

        # Must survive at least 12 days before entering critical <40% breakdown zone
        self.assertGreaterEqual(days_to_critical, 12)
        self.assertLessEqual(days_to_critical, 16)

    def test_mercenary_hiring_and_dismissal_journey_logging(self):
        """
        Verify that contracting a mercenary writes an explicit MERCENARY_HIRED
        entry to player.journey_log with name, wage, and tavern impression.
        """
        self.player.mercenaries = []
        candidate = Mercenary(
            merc_id="merc_elspeth_fox",
            name="Elspeth the Fox",
            origin_city="oakhaven",
            daily_wage=5.0,
            combat_skill=68,
            traits=["Veteran", "Arrow-Shy"],
            first_impression="A wiry archer in patched leather, testing bowstrings with sharp, calculating eyes.",
            description="Veteran garrison scout turned freeblade.",
        )

        self.player.current_city = "oakhaven"
        self.player.hire_mercenary(candidate, day=3, location_id="oakhaven")

        self.assertIn(candidate, self.player.mercenaries)

        # Verify journey log
        hired_entries = [e for e in self.player.journey_log if e.action_type == "MERCENARY_HIRED"]
        self.assertEqual(len(hired_entries), 1)

        entry = hired_entries[0]
        self.assertEqual(entry.day, 3)
        self.assertEqual(entry.location_id, "oakhaven")
        self.assertIn("Elspeth the Fox", entry.summary)
        self.assertIn("5.0g/day", entry.summary)
        self.assertIn("A wiry archer in patched leather", entry.summary)

        self.assertEqual(entry.details["name"], "Elspeth the Fox")
        self.assertEqual(entry.details["daily_wage"], 5.0)
        self.assertEqual(entry.details["combat_skill"], 68)
        self.assertEqual(entry.details["first_impression"], candidate.first_impression)

        # Test dismissal logging
        dismissed = self.player.dismiss_mercenary(0, day=7, location_id="ironford")
        self.assertEqual(dismissed.name, "Elspeth the Fox")
        self.assertEqual(len(self.player.mercenaries), 0)

        dismiss_entries = [e for e in self.player.journey_log if e.action_type == "MERCENARY_DISMISSED"]
        self.assertEqual(len(dismiss_entries), 1)
        self.assertIn("Elspeth the Fox", dismiss_entries[0].summary)

    def test_tier_by_tier_demotion_sequence(self):
        """
        Verify that settlements degrade tier-by-tier on 10 consecutive famine stress days:
        Metropolis -> Town -> Village -> Outpost -> Abandoned Ruin.
        """
        city = self.world.get_city("vaelis")
        city.tier = SettlementTier.METROPOLIS
        city.population = 4000
        city.prosperity = 80.0
        city.inventory[Commodity.GRAIN.value] = 0.0
        city.current_production[Commodity.GRAIN.value] = 0.0
        city.current_consumption[Commodity.GRAIN.value] = 10.0

        # Day 1-9: Famine stress accumulates, but tier remains Metropolis
        for d in range(1, 10):
            self.world.tick_settlement_lifecycle(self.ledger, day=d)
            self.assertEqual(city.tier, SettlementTier.METROPOLIS)
            self.assertEqual(city.famine_stress_days, d)

        # Day 10: 10th stress day triggers degradation to Town
        self.world.tick_settlement_lifecycle(self.ledger, day=10)
        self.assertEqual(city.tier, SettlementTier.TOWN)
        self.assertEqual(city.famine_stress_days, 0)
        self.assertGreaterEqual(city.population, 600)
        self.assertLessEqual(city.population, 2800)

        # Another 10 stress days degrades Town -> Village
        for d in range(11, 21):
            self.world.tick_settlement_lifecycle(self.ledger, day=d)
        self.assertEqual(city.tier, SettlementTier.VILLAGE)
        self.assertEqual(city.famine_stress_days, 0)
        self.assertGreaterEqual(city.population, 150)
        self.assertLessEqual(city.population, 1800)

        # Another 10 stress days degrades Village -> Outpost
        for d in range(21, 31):
            self.world.tick_settlement_lifecycle(self.ledger, day=d)
        self.assertEqual(city.tier, SettlementTier.OUTPOST)
        self.assertEqual(city.famine_stress_days, 0)
        self.assertGreaterEqual(city.population, 25)
        self.assertLessEqual(city.population, 600)

        # Another 10 stress days degrades Outpost -> Abandoned Ruin
        for d in range(31, 41):
            self.world.tick_settlement_lifecycle(self.ledger, day=d)
        self.assertEqual(city.tier, SettlementTier.ABANDONED_RUIN)
        self.assertEqual(city.current_production[Commodity.GRAIN.value], 0.0)

    def test_famine_relief_and_ruins_revival(self):
        """
        Verify that grain delivery triggers FAMINE_RELIEVED_BY_MERCHANT,
        resets famine stress days, grants prosperity, and revives ruins to Outpost.
        """
        city = self.world.get_city("dunmere")
        city.tier = SettlementTier.ABANDONED_RUIN
        city.population = 40
        city.prosperity = 10.0
        city.consecutive_famine_days = 8
        city.famine_stress_days = 7
        city.inventory[Commodity.GRAIN.value] = 0.0

        # Deliver relief shipment of 30 units Grain
        city.inventory[Commodity.GRAIN.value] = 30.0
        events = self.sim.domino.check_player_delivery_recovery(
            city=city,
            commodity=Commodity.GRAIN.value,
            qty_sold=30.0,
            day=15,
            actor_name="Koby Caravan",
        )

        self.assertTrue(any(e.event_type == "FAMINE_RELIEVED_BY_MERCHANT" for e in events))
        evt = [e for e in events if e.event_type == "FAMINE_RELIEVED_BY_MERCHANT"][0]
        self.assertEqual(evt.event_type, "FAMINE_RELIEVED_BY_MERCHANT")
        self.assertTrue(evt.mechanical_delta["revived_from_ruins"])
        self.assertEqual(city.tier, SettlementTier.OUTPOST)
        self.assertEqual(city.consecutive_famine_days, 0)
        self.assertEqual(city.famine_stress_days, 0)
        self.assertGreaterEqual(city.prosperity, 35.0)  # 10 + 25
        self.assertGreaterEqual(city.population, 150)

    def test_forges_relit_by_supply(self):
        """
        Verify that delivering Timber/Iron Ore to starved manufacturing towns
        restores banked production and records FORGES_RELIT_BY_SUPPLY.
        """
        krag = self.world.get_city("kraghold")
        krag.current_production[Commodity.IRON_ORE.value] = 2.0  # Banked from 25.0
        krag.current_production[Commodity.WEAPONS.value] = 1.0   # Banked from 10.0
        krag.inventory[Commodity.TIMBER.value] = 2.0
        krag.inventory[Commodity.GRAIN.value] = 20.0

        # Deliver 20 Timber to Kraghold
        krag.inventory[Commodity.TIMBER.value] += 20.0
        events = self.sim.domino.check_player_delivery_recovery(
            city=krag,
            commodity=Commodity.TIMBER.value,
            qty_sold=20.0,
            day=18,
            actor_name="Timber Master",
        )

        self.assertEqual(len(events), 1)
        evt = events[0]
        self.assertEqual(evt.event_type, "FORGES_RELIT_BY_SUPPLY")
        self.assertTrue(evt.mechanical_delta["restored_iron_production"])
        self.assertEqual(krag.current_production[Commodity.IRON_ORE.value], krag.base_production[Commodity.IRON_ORE.value])
        self.assertEqual(krag.current_production[Commodity.WEAPONS.value], krag.base_production[Commodity.WEAPONS.value])

    def test_bonded_transit_and_unsealing(self):
        """
        Verify Bonded Transit (Travers):
        - 20% road toll paid at gatehouse
        - Market selling locked until unsealed (80% remaining duty)
        - Clears automatically upon road departure
        """
        from engine.gatehouse import GatehouseEngine
        city = self.world.get_city("kraghold")
        self.player.gold = 500.0
        self.player.inventory[Commodity.WEAPONS.value] = 10.0
        self.player.clear_bonded_transit()

        insp = GatehouseEngine.assess_arrival(city, self.player, self.player.inventory, day=5)
        self.assertIsNotNone(insp)

        # Enter under Bonded Transit
        res = insp.resolve_bonded_transit(self.player, city, self.ledger, day=5)
        self.assertTrue(res["success"])
        expected_toll = round(insp.effective_nominal_toll * 0.20, 2)
        expected_remaining = round(insp.effective_nominal_toll * 0.80, 2)
        self.assertEqual(res["toll_paid"], expected_toll)
        self.assertEqual(res["remaining_duty"], expected_remaining)

        # Player is now in bonded transit in Kraghold
        self.assertTrue(self.player.is_in_bonded_transit(city.city_id))
        self.assertFalse(self.player.is_in_bonded_transit("oakhaven"))

        # Unseal by paying remaining duty
        paid_unseal = self.player.pay_unseal_bonded_duty()
        self.assertEqual(paid_unseal, expected_remaining)
        self.assertFalse(self.player.is_in_bonded_transit(city.city_id))

        # Re-enter bonded transit and test road departure clearing
        insp.resolve_bonded_transit(self.player, city, self.ledger, day=6)
        self.assertTrue(self.player.is_in_bonded_transit(city.city_id))
        self.player.current_city = city.city_id
        road = self.world.get_roads_connected_to(city.city_id)[0]
        target_city = road.get_other_city(city.city_id)
        self.player.start_travel(target_city, self.world, day=6)
        self.assertFalse(self.player.is_in_bonded_transit(city.city_id))

    def test_wayside_ring_road_bypass(self):
        """
        Verify Wayside Ring-Road Bypass:
        - 0g toll, skips gatehouse in plains / river valleys
        - Blocked in Highland Crags by Straßenzwang (fortress defile)
        """
        from engine.gatehouse import GatehouseEngine
        # 1. Flatland / River Valley: Oakhaven
        oakhaven = self.world.get_city("oakhaven")
        self.player.inventory[Commodity.SALT_SPICE.value] = 10.0
        insp_oak = GatehouseEngine.assess_arrival(oakhaven, self.player, self.player.inventory, day=7)
        res_oak = insp_oak.resolve_ring_road_bypass(self.player, oakhaven, self.ledger, day=7)
        self.assertTrue(res_oak["success"])
        self.assertTrue(res_oak["bypassed"])

        # 2. Highland Crags: Kraghold (Compulsory road law / physical barrier)
        kraghold = self.world.get_city("kraghold")
        insp_krag = GatehouseEngine.assess_arrival(kraghold, self.player, self.player.inventory, day=7)
        res_krag = insp_krag.resolve_ring_road_bypass(self.player, kraghold, self.ledger, day=7)
        self.assertFalse(res_krag["success"])
        self.assertEqual(res_krag["reason"], "HIGH_CRAG_STRASSENZWANG")

    def test_smuggler_bypass_wear_and_traits(self):
        """
        Verify Smuggler's Bypass:
        - Functions even in Highland Crags
        - Inflicts wagon wear (-10%, or -5% with Scout trait)
        """
        from engine.gatehouse import GatehouseEngine
        from engine.mercenaries import Mercenary
        kraghold = self.world.get_city("kraghold")
        self.player.wagon_condition = 100.0
        self.player.inventory[Commodity.IRON_ORE.value] = 20.0
        self.player.mercenaries = []

        insp = GatehouseEngine.assess_arrival(kraghold, self.player, self.player.inventory, day=8)

        # Standard retinue: 10% wear penalty
        res = insp.resolve_smuggler_bypass(self.player, kraghold, self.ledger, day=8)
        self.assertEqual(res["wear_penalty"], 10.0)
        self.assertEqual(self.player.wagon_condition, 90.0)

        # Add Scout to retinue: wear penalty reduced to 5%
        scout = Mercenary(
            merc_id="merc_scout",
            name="Pathfinder Robin",
            origin_city="oakhaven",
            daily_wage=4.0,
            combat_skill=50,
            traits=["Scout"],
            first_impression="Sharp-eyed woodman.",
            description="Wilderness scout.",
        )
        self.player.mercenaries.append(scout)
        res_scout = insp.resolve_smuggler_bypass(self.player, kraghold, self.ledger, day=9)
        self.assertEqual(res_scout["wear_penalty"], 5.0)
        self.assertEqual(self.player.wagon_condition, 85.0)


if __name__ == "__main__":
    unittest.main()
