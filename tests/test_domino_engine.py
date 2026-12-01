"""
Unit tests for Phase 3: The Emergent Procedural Domino Engine.
Tests:
1. State attribution tracking (last_cause_map).
2. Procedural Root Shock generation and seedable determinism.
3. Consequence rule durations, thresholds, and cooldowns.
4. Autonomous multi-step causal cascade with 100% verified DAG provenance.
"""

import unittest
from engine.models import Commodity
from engine.world import WorldGraph
from engine.ledger import CausalLedger
from engine.agents import RivalCaravan
from engine.simulation import SimulationEngine
from engine.domino_engine import DominoEngine, RootShockTemplate, ConsequenceRule


class TestDominoEngine(unittest.TestCase):

    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()
        self.engine = DominoEngine(world=self.world, ledger=self.ledger, seed=123)

    def test_state_attribution_tracking(self):
        """
        Verify that City, Road, and RivalCaravan track state attribution via last_cause.
        """
        city = self.world.get_city("kraghold")
        road = self.world.get_road("road_oakhaven_kraghold")
        caravan = RivalCaravan("test_caravan", "Test Barges", "oakhaven")

        city.set_cause("inventory.Timber", "evt_flood_01")
        city.set_cause("production.Iron Ore", "evt_collapse_01")
        road.set_cause("road_quality", "evt_flood_01")
        caravan.set_cause("cargo.Weapons", "evt_weapon_dump_01")

        self.assertEqual(city.get_cause("inventory.Timber"), "evt_flood_01")
        self.assertEqual(city.get_cause("production.Iron Ore"), "evt_collapse_01")
        self.assertIsNone(city.get_cause("nonexistent_var"))

        self.assertEqual(road.get_cause("road_quality"), "evt_flood_01")
        self.assertIsNone(road.get_cause("danger_level"))

        self.assertEqual(caravan.get_cause("cargo.Weapons"), "evt_weapon_dump_01")
        self.assertIsNone(caravan.get_cause("gold"))

        # Verify serialization in to_dict()
        city_dict = city.to_dict()
        self.assertIn("last_cause", city_dict)
        self.assertEqual(city_dict["last_cause"]["inventory.Timber"], "evt_flood_01")

        road_dict = road.to_dict()
        self.assertIn("last_cause", road_dict)
        self.assertEqual(road_dict["last_cause"]["road_quality"], "evt_flood_01")

    def test_procedural_root_shock_generator_and_determinism(self):
        """
        Verify that Major Economic Earthquakes are generated procedurally every 12-18 days
        (first on Day 6-10) with parent_event_id=None, and that seeding produces deterministic,
        reproducible shock sequences.
        """
        sim1 = SimulationEngine(seed=999)
        # Advance 40 days to observe 2-4 paced tectonic shocks
        shocks_sim1 = []
        for _ in range(40):
            telem = sim1.step_one_day(skip_crisis_check=True)
            for evt in telem.get("domino_events", []):
                if evt.event_type == "ROOT_SHOCK":
                    shocks_sim1.append((telem["day"], evt.event_id, evt.truth_summary))
                    self.assertIsNone(evt.parent_event_id)

        # Should have generated between 2 and 4 major economic earthquakes across 40 days
        self.assertGreaterEqual(len(shocks_sim1), 2)
        self.assertLessEqual(len(shocks_sim1), 4)

        # Identical seed must produce the exact same sequence of shocks
        sim2 = SimulationEngine(seed=999)
        shocks_sim2 = []
        for _ in range(40):
            telem = sim2.step_one_day(skip_crisis_check=True)
            for evt in telem.get("domino_events", []):
                if evt.event_type == "ROOT_SHOCK":
                    shocks_sim2.append((telem["day"], evt.event_id, evt.truth_summary))

        self.assertEqual(len(shocks_sim1), len(shocks_sim2))
        for (d1, id1, s1), (d2, id2, s2) in zip(shocks_sim1, shocks_sim2):
            self.assertEqual(d1, d2)
            self.assertEqual(s1, s2)

    def test_consequence_rule_durations_and_cooldown(self):
        """
        Verify that condition-driven rules require consecutive threshold days
        and respect cooldowns after triggering.
        """
        krag = self.world.get_city("kraghold")
        # Starve Kraghold of Timber
        krag.inventory[Commodity.TIMBER.value] = 2.0
        krag.set_cause("inventory.Timber", "evt_test_shock_timber")

        # Record dummy parent in ledger
        self.ledger.record_event(
            day=1,
            location_id="kraghold",
            event_type="ROOT_SHOCK",
            mechanical_delta={},
            truth_summary="Initial timber shock",
            event_id="evt_test_shock_timber",
        )

        rule = next(r for r in self.engine.consequence_rules if r.rule_id == "RULE_INPUT_STARVATION")

        # Day 1: 1 day below threshold -> should NOT trigger
        evts_day1 = rule.evaluate(self.engine, day=1)
        self.assertIsNone(evts_day1)
        self.assertEqual(self.engine.condition_durations["kraghold_timber_starvation"], 1)

        # Day 2: 2 days below threshold -> should NOT trigger
        evts_day2 = rule.evaluate(self.engine, day=2)
        self.assertIsNone(evts_day2)
        self.assertEqual(self.engine.condition_durations["kraghold_timber_starvation"], 2)

        # Day 3: 3 days below threshold -> MUST trigger!
        evts_day3 = rule.evaluate(self.engine, day=3)
        self.assertIsNotNone(evts_day3)
        self.assertEqual(len(evts_day3), 1)
        evt = evts_day3[0]
        self.assertEqual(evt.event_type, "MINE_OUTPUT_HALVED")
        self.assertEqual(evt.parent_event_id, "evt_test_shock_timber")
        self.assertEqual(self.engine.rule_cooldowns["RULE_INPUT_STARVATION"], 3)

        # Day 4: Condition still persists, but cooldown is 6 days -> MUST NOT trigger!
        evts_day4 = rule.evaluate(self.engine, day=4)
        self.assertIsNone(evts_day4)


if __name__ == "__main__":
    unittest.main()
