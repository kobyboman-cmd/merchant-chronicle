"""
Unit and integration tests for Phase 5:
Dwarf Fortress-style Combinatorial & Coordinate-Driven Procedural Generator (procgen.py)
"""

import unittest
import math
from engine.world import WorldGraph
from engine.models import Commodity, SettlementTier, CivicTrait
from engine.ledger import CausalLedger
from engine.procgen import (
    BiomeType,
    classify_biome,
    get_terrain_metrics,
    ProceduralCityFactory,
    ProceduralCharacterFactory,
    PRIMARY_INDUSTRIES,
)
from engine.mercenaries import generate_city_mercenaries, MercenaryTrait


class TestProceduralGenerator(unittest.TestCase):
    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()

    def test_deterministic_terrain_and_biome_classification(self):
        """
        Verify that coordinates produce deterministic elevation, moisture, and temperature,
        and classify cleanly into the 6 biomes.
        """
        # Northward (+y) should be significantly colder than Southward (-y)
        _, _, temp_north = get_terrain_metrics(0, 10, seed=42)
        _, _, temp_south = get_terrain_metrics(0, -10, seed=42)
        self.assertLess(temp_north, temp_south)

        # Extreme north should classify as Frozen Tundra
        biome_north = classify_biome(0, 12, seed=42)
        self.assertEqual(biome_north, BiomeType.FROZEN_TUNDRA)

        # High elevation should yield Highland Crags or Frozen Tundra
        biome_mountains = classify_biome(15, 15, seed=42)
        self.assertIn(biome_mountains, [BiomeType.HIGHLAND_CRAGS, BiomeType.FROZEN_TUNDRA])

        # Test determinism: same coordinates and seed produce identical metrics
        metrics_a = get_terrain_metrics(3, 4, seed=12345)
        metrics_b = get_terrain_metrics(3, 4, seed=12345)
        self.assertEqual(metrics_a, metrics_b)

    def test_combinatorial_city_assembly_and_deduplication(self):
        """
        Verify that ProceduralCityFactory generates unique names from morphemic tables
        without collisions, and establishes valid industry surplus/deficit ecologies.
        """
        generated_names = set()
        for i in range(50):
            city = ProceduralCityFactory.create_city(x=i + 5, y=i + 5, seed=42)
            self.assertNotIn(city.name, generated_names)
            generated_names.add(city.name)

            # Industry check
            biome = BiomeType(city.biome)
            valid_specialties = [ind["specialty"] for ind in PRIMARY_INDUSTRIES[biome]]
            matching_specialties = [s for s in valid_specialties if city.inventory[s] >= 100.0]
            self.assertGreaterEqual(len(matching_specialties), 1)

            # All 5 commodities must have positive stock and prices
            for comm in Commodity:
                self.assertGreater(city.inventory[comm.value], 0.0)
                self.assertGreater(city.current_prices[comm.value], 0.0)

    def test_distance_weighted_civic_traits(self):
        """
        Verify settlements far from origin (dist >= 3) favor frontier traits
        (Boomtown Speculators, Smugglers Cove, Xenophobic Clans).
        """
        frontier_city = ProceduralCityFactory.create_city(x=6, y=6, seed=999)
        frontier_trait_values = [
            CivicTrait.BOOMTOWN_SPECULATORS.value,
            CivicTrait.SMUGGLERS_COVE.value,
            CivicTrait.XENOPHOBIC_CLANS.value,
        ]
        city_trait_values = [t.value for t in frontier_city.civic_traits]
        has_frontier_trait = any(t in frontier_trait_values for t in city_trait_values)
        self.assertTrue(has_frontier_trait)

    def test_loop_closure_circuit_road_generation(self):
        """
        Verify that exploring toward an existing city coordinates closes a trade circuit loop
        by connecting a new Road edge instead of creating a duplicate overlapping City node.
        """
        # Step 1: Pioneer North from (0, 0) to (0, 1)
        city_north, road_north = self.world.discover_frontier_city(
            origin_city_id="oakhaven",
            direction="North",
            target_coords=(0, 1),
            ledger=self.ledger,
            day=1,
        )
        self.assertEqual(city_north.x, 0)
        self.assertEqual(city_north.y, 1)
        self.assertIn(city_north.city_id, self.world.cities)

        # Step 2: Pioneer East from (0, 1) to (1, 1)
        city_ne, road_ne = self.world.discover_frontier_city(
            origin_city_id=city_north.city_id,
            direction="East",
            target_coords=(1, 1),
            ledger=self.ledger,
            day=2,
        )
        self.assertEqual(city_ne.x, 1)
        self.assertEqual(city_ne.y, 1)

        # Step 3: Pioneer South from (1, 1) to (1, 0)
        city_east, road_east = self.world.discover_frontier_city(
            origin_city_id=city_ne.city_id,
            direction="South",
            target_coords=(1, 0),
            ledger=self.ledger,
            day=3,
        )
        self.assertEqual(city_east.x, 1)
        self.assertEqual(city_east.y, 0)

        initial_city_count = len(self.world.cities)

        # Step 4: Pioneer West from (1, 0) toward (0, 0) (Oakhaven!)
        # This MUST trigger loop closure and NOT create a new city
        returned_city, loop_road = self.world.discover_frontier_city(
            origin_city_id=city_east.city_id,
            direction="West",
            target_coords=(0, 0),
            ledger=self.ledger,
            day=4,
        )

        # Verification: Same city count, target is Oakhaven, loop road connects them
        self.assertEqual(len(self.world.cities), initial_city_count)
        self.assertEqual(returned_city.city_id, "oakhaven")
        self.assertTrue(loop_road.connects(city_east.city_id, "oakhaven"))
        self.assertIn(loop_road.road_id, self.world.roads)

        # Ledger check
        loop_events = [e for e in self.ledger.get_all_events() if e.event_type == "CIRCUIT_ROAD_BLAZED"]
        self.assertGreaterEqual(len(loop_events), 1)

    def test_stress_25_consecutive_frontier_expansions(self):
        """
        Stress test: Perform 25 consecutive frontier expansions outward from the origin.
        Verify system stability, unique nodes, connected graph, and valid market prices.
        """
        current_origin = "oakhaven"
        discovered_cities = []

        for step in range(1, 26):
            # Pick next sector spiraling/stepping outward
            # Coordinates (step * 2, step)
            target_x = (step % 5) + 10
            target_y = (step // 5) + 10

            new_city, new_road = self.world.discover_frontier_city(
                origin_city_id=current_origin,
                target_coords=(target_x, target_y),
                ledger=self.ledger,
                day=step,
            )

            self.assertIn(new_city.city_id, self.world.cities)
            self.assertIn(new_road.road_id, self.world.roads)
            self.assertTrue(new_road.connects(current_origin, new_city.city_id))

            # Validate economic soundness
            for comm in Commodity:
                self.assertGreater(new_city.inventory[comm.value], 0.0)
                self.assertGreater(new_city.current_prices[comm.value], 0.0)

            discovered_cities.append(new_city)
            current_origin = new_city.city_id

        self.assertEqual(len(discovered_cities), 25)
        # Verify all city names are unique
        names = [c.name for c in discovered_cities]
        self.assertEqual(len(names), len(set(names)))

    def test_compositional_character_factory_50_mercenaries(self):
        """
        Generate 50 procedural mercenaries and verify character diversity,
        fog-of-war trait secrecy, telltales, and trait categorization.
        """
        roster = []
        for i in range(1, 51):
            merc = ProceduralCharacterFactory.generate_mercenary(
                origin_city_id="oakhaven", day=i, idx=i, seed=i * 777
            )
            roster.append(merc)

        # 1. Verification of trait count and fog-of-war
        for m in roster:
            self.assertGreaterEqual(len(m.traits), 3)
            self.assertLessEqual(len(m.traits), 4)
            self.assertEqual(len(m.discovered_traits), 0)
            self.assertTrue(bool(m.first_impression))
            self.assertGreaterEqual(m.combat_skill, 3)
            self.assertLessEqual(m.combat_skill, 10)
            self.assertGreaterEqual(m.daily_wage, 2.5)

        # 2. Check name diversity
        names = [m.name for m in roster]
        unique_names = set(names)
        self.assertGreaterEqual(len(unique_names), 45)  # Extremely high diversity

        # 3. Check first impression telltale variety
        impressions = [m.first_impression for m in roster]
        self.assertGreater(len(set(impressions)), 20)


if __name__ == "__main__":
    unittest.main()
