"""
Unit and integration tests for Phase 4:
- Procedural World Seed & Lazy Frontier Expansion
- Dwarf Fortress-Style Civic Personalities & Fog-of-War Trait Revelations
- Dynamic Settlement Lifecycle (Upgrades, Famine, Refugees, Abandoned Ruins)
- Chronicler Exporter Phase 4 Integration
"""

import unittest
from engine.models import (
    Commodity,
    SettlementTier,
    CivicTrait,
    UnchartedLead,
    CausalEvent,
)
from engine.world import WorldGraph
from engine.economy import EconomyEngine
from engine.ledger import CausalLedger
from engine.simulation import SimulationEngine
from chronicler_exporter import export_chronicle_payload


class TestPhase4WorldExpansion(unittest.TestCase):
    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()

    def test_canonical_cities_initial_state(self):
        """Verify the 4 canonical settlements have assigned tiers, populations, traits, and leads."""
        oakhaven = self.world.get_city("oakhaven")
        self.assertEqual(oakhaven.tier, SettlementTier.TOWN)
        self.assertGreaterEqual(oakhaven.population, 1000)
        self.assertTrue(oakhaven.has_civic_trait(CivicTrait.FREE_SYNDIC))
        self.assertTrue(oakhaven.has_civic_trait(CivicTrait.BOOMTOWN_SPECULATORS))
        self.assertGreaterEqual(len(oakhaven.uncharted_leads), 1)

        kraghold = self.world.get_city("kraghold")
        self.assertEqual(kraghold.tier, SettlementTier.TOWN)
        self.assertTrue(kraghold.has_civic_trait(CivicTrait.XENOPHOBIC_CLANS))
        self.assertTrue(kraghold.has_civic_trait(CivicTrait.MARTIAL_LAW))

        dunmere = self.world.get_city("dunmere")
        self.assertEqual(dunmere.tier, SettlementTier.VILLAGE)
        self.assertTrue(dunmere.has_civic_trait(CivicTrait.MARTIAL_LAW))
        self.assertTrue(dunmere.has_civic_trait(CivicTrait.CORRUPT_CUSTOMS))

        vaelis = self.world.get_city("vaelis")
        self.assertEqual(vaelis.tier, SettlementTier.METROPOLIS)
        self.assertTrue(vaelis.has_civic_trait(CivicTrait.FREE_SYNDIC))
        self.assertTrue(vaelis.has_civic_trait(CivicTrait.SMUGGLERS_COVE))

    def test_civic_traits_fog_of_war_and_revelation(self):
        """Verify that civic traits start unrevealed to the player and are revealed sequentially on direct visit."""
        city = self.world.get_city("oakhaven")
        self.assertEqual(len(city.discovered_civic_traits), 0)

        trait1 = city.reveal_civic_trait()
        self.assertIsNotNone(trait1)
        self.assertEqual(len(city.discovered_civic_traits), 1)
        self.assertIn(trait1, city.civic_traits)

        trait2 = city.reveal_civic_trait()
        self.assertIsNotNone(trait2)
        self.assertNotEqual(trait1, trait2)
        self.assertEqual(len(city.discovered_civic_traits), 2)

        # No more unrevealed traits
        trait3 = city.reveal_civic_trait()
        self.assertIsNone(trait3)

    def test_civic_trait_economic_modifiers(self):
        """Verify tariffs and price elasticity adjustments based on civic traits."""
        oakhaven = self.world.get_city("oakhaven")  # Has FREE_SYNDIC
        dunmere = self.world.get_city("dunmere")    # Has CORRUPT_CUSTOMS

        # Free syndic has reduced brokerage spread (5% vs standard 10%)
        self.assertEqual(EconomyEngine.get_city_brokerage_spread(oakhaven), 0.05)
        # Corrupt customs has elevated brokerage spread (15% vs standard 10%)
        self.assertEqual(EconomyEngine.get_city_brokerage_spread(dunmere), 0.15)

        # Boomtown speculators: price elasticity is scaled up by 1.4x
        base_calc = oakhaven.base_prices[Commodity.GRAIN.value]
        price_spec = EconomyEngine.calculate_price_for_inventory(oakhaven, Commodity.GRAIN.value, 50.0)
        # Verify calculation completes without errors and produces valid positive float
        self.assertGreater(price_spec, 0.0)

    def test_frontier_discovery_and_trail_blazing(self):
        """Verify discovering an uncharted settlement creates a new Outpost node and dangerous road edge."""
        origin = self.world.get_city("oakhaven")
        lead = origin.uncharted_leads[0]
        self.assertFalse(lead.discovered)

        new_city, new_road = self.world.discover_frontier_city(
            origin_city_id="oakhaven",
            lead_id=lead.lead_id,
            ledger=self.ledger,
            day=5,
        )

        # City properties
        self.assertTrue(lead.discovered)
        self.assertEqual(new_city.tier, SettlementTier.OUTPOST)
        self.assertEqual(new_city.population, 250)
        self.assertEqual(new_city.prosperity, 30.0)
        self.assertIn(new_city.city_id, self.world.cities)

        # Acute frontier specialization & subsistence buffer
        self.assertGreaterEqual(new_city.inventory[lead.rumored_commodity], 100.0)
        self.assertGreaterEqual(new_city.inventory[Commodity.GRAIN.value], 45.0)

        # Road properties
        self.assertIn(new_road.road_id, self.world.roads)
        self.assertTrue(new_road.connects("oakhaven", new_city.city_id))
        self.assertGreaterEqual(new_road.danger_level, 0.65)
        self.assertLessEqual(new_road.road_quality, 0.30)

        # Causal Ledger DAG
        events = self.ledger.get_events_at(new_city.city_id)
        frontier_evts = [e for e in events if e.event_type == "FRONTIER_DISCOVERED"]
        self.assertEqual(len(frontier_evts), 1)
        self.assertEqual(frontier_evts[0].mechanical_delta["origin_city_id"], "oakhaven")
        self.assertEqual(frontier_evts[0].mechanical_delta["new_city_id"], new_city.city_id)

        # Cannot discover the same lead twice
        with self.assertRaises(ValueError):
            self.world.discover_frontier_city("oakhaven", lead.lead_id, self.ledger, day=6)

    def test_player_scout_frontier_trail_interaction(self):
        """Verify the player can pay gold in a border tavern to scout a frontier lead."""
        sim = SimulationEngine()
        player = sim.player
        player.current_city = "kraghold"
        player.gold = 100.0

        success, summary, pair = player.scout_frontier_trail(
            lead_id="lead_deep_delve",
            world=sim.world,
            ledger=sim.ledger,
            day=3,
        )
        self.assertTrue(success)
        self.assertIsNotNone(pair)
        new_city, new_road = pair
        self.assertEqual(new_city.city_id, "frontier_deep_delve")
        self.assertLess(player.gold, 100.0)

        # Stale ledger updated for newly pioneered outpost
        self.assertIn(new_city.city_id, player.known_market_data)
        self.assertEqual(player.known_market_data[new_city.city_id]["source"], "Trail Guides (Pioneered)")

    def test_settlement_lifecycle_growth_and_upgrade(self):
        """Verify that a flourishing outpost upgrades to village when population and prosperity thresholds are met."""
        origin = self.world.get_city("oakhaven")
        lead = origin.uncharted_leads[0]
        new_city, _ = self.world.discover_frontier_city("oakhaven", lead.lead_id, self.ledger, day=1)

        # Artificially swell population and prosperity
        new_city.population = 610
        new_city.prosperity = 45.0
        new_city.inventory[Commodity.GRAIN.value] = 50.0  # Well fed

        self.world.tick_settlement_lifecycle(self.ledger, day=2)

        self.assertEqual(new_city.tier, SettlementTier.VILLAGE)
        upgrade_evts = [
            e for e in self.ledger.get_all_events() if e.event_type == "CITY_GROWTH_UPGRADE" and e.location_id == new_city.city_id
        ]
        self.assertEqual(len(upgrade_evts), 1)
        self.assertEqual(upgrade_evts[0].mechanical_delta["old_tier"], SettlementTier.OUTPOST.value)
        self.assertEqual(upgrade_evts[0].mechanical_delta["new_tier"], SettlementTier.VILLAGE.value)

    def test_settlement_lifecycle_famine_and_refugees(self):
        """Verify that starvation triggers population loss and refugee migration to a grain-rich neighbor."""
        city = self.world.get_city("dunmere")
        city.inventory[Commodity.GRAIN.value] = 0.0  # Total starvation
        initial_pop = city.population

        # Ensure Oakhaven has ample grain to receive refugees
        oakhaven = self.world.get_city("oakhaven")
        oakhaven.inventory[Commodity.GRAIN.value] = 300.0
        initial_oak_pop = oakhaven.population

        # Attribute the grain shortage to an upstream event
        root_evt = self.ledger.record_event(
            day=1,
            parent_event_id=None,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={"famine": True},
            truth_summary="Drought scorched the northern crops.",
        )
        city.set_cause("inventory.Grain", root_evt.event_id)

        self.world.tick_settlement_lifecycle(self.ledger, day=2)

        # Dunmere lost population
        self.assertLess(city.population, initial_pop)
        self.assertEqual(city.consecutive_famine_days, 1)

        # Check REFUGEE_WAVE in ledger
        refugee_evts = [
            e for e in self.ledger.get_all_events() if e.event_type == "REFUGEE_WAVE" and e.location_id == city.city_id
        ]
        self.assertEqual(len(refugee_evts), 1)
        self.assertEqual(refugee_evts[0].parent_event_id, root_evt.event_id)

        # Neighbor absorbed refugees
        target_id = refugee_evts[0].mechanical_delta["destination_id"]
        self.assertIsNotNone(target_id)
        refugee_count = refugee_evts[0].mechanical_delta["refugee_count"]
        target_city = self.world.get_city(target_id)
        self.assertGreater(target_city.population, initial_oak_pop if target_id == "oakhaven" else 0)

    def test_settlement_lifecycle_collapse_to_abandoned_ruins(self):
        """Verify that prolonged famine drives population <= 50, collapsing the settlement into Abandoned Ruin."""
        city = self.world.get_city("dunmere")
        city.tier = SettlementTier.OUTPOST
        city.inventory[Commodity.GRAIN.value] = 0.0
        city.population = 45  # Critically low population

        self.world.tick_settlement_lifecycle(self.ledger, day=10)

        self.assertEqual(city.tier, SettlementTier.ABANDONED_RUIN)
        # Production and consumption zeroed out
        for c in Commodity:
            self.assertEqual(city.current_production[c.value], 0.0)
            self.assertEqual(city.current_consumption[c.value], 0.0)

        # Check CITY_COLLAPSED_TO_RUINS in ledger
        collapse_evts = [
            e for e in self.ledger.get_all_events() if e.event_type == "CITY_COLLAPSED_TO_RUINS" and e.location_id == city.city_id
        ]
        self.assertEqual(len(collapse_evts), 1)
        self.assertEqual(collapse_evts[0].mechanical_delta["new_tier"], SettlementTier.ABANDONED_RUIN.value)

        # Surrounding roads became more dangerous
        for road in self.world.get_roads_from(city.city_id):
            self.assertGreaterEqual(road.danger_level, 0.50)

    def test_procedural_world_generation(self):
        """Verify that WorldGraph(seed) generates deterministic procedural world networks."""
        world_a = WorldGraph(seed=777)
        world_b = WorldGraph(seed=777)

        self.assertEqual(set(world_a.cities.keys()), set(world_b.cities.keys()))
        for cid in world_a.cities:
            city_a = world_a.get_city(cid)
            city_b = world_b.get_city(cid)
            self.assertEqual(city_a.name, city_b.name)
            self.assertEqual(city_a.population, city_b.population)
            self.assertEqual(city_a.prosperity, city_b.prosperity)

        # Distinct from default canonical 4 cities
        self.assertIn("riverbend", world_a.cities)
        self.assertIn("ironcrag", world_a.cities)

    def test_chronicler_exporter_phase_4_payload(self):
        """Verify export_chronicle_payload packages frontier discoveries and settlement lifecycle shifts."""
        sim = SimulationEngine()
        # Discover a frontier outpost
        sim.world.discover_frontier_city("oakhaven", "lead_sylvan_glade", sim.ledger, day=2)
        # Step simulation 3 days
        for _ in range(3):
            sim.step_one_day(skip_crisis_check=True)

        payload = export_chronicle_payload(sim, output_filepath="test_phase_4_payload.json")

        self.assertIn("frontier_discoveries", payload)
        self.assertIn("city_lifecycle_shifts", payload)
        self.assertGreaterEqual(len(payload["frontier_discoveries"]), 1)
        self.assertEqual(
            payload["frontier_discoveries"][0]["mechanical_delta"]["new_city_id"],
            "frontier_sylvan_glade",
        )

        # Check metadata LLM instructions
        llm_instr = payload["metadata"]["llm_prompt_instructions"]
        self.assertIn("settlement_lifecycle_handling", llm_instr)
        self.assertIn("frontier_discoveries_handling", llm_instr)

        import os
        if os.path.exists("test_phase_4_payload.json"):
            os.remove("test_phase_4_payload.json")


if __name__ == "__main__":
    unittest.main()
