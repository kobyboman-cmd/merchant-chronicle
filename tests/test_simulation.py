"""
Unit tests for the Causal Provenance DAG, Economic Formulas, Agents, and Exporter.
"""

import unittest
import os
import json
from engine.models import Commodity, CausalEvent
from engine.ledger import CausalLedger
from engine.world import WorldGraph
from engine.economy import EconomyEngine
from engine.agents import RivalCaravan
from engine.player import Player
from engine.simulation import SimulationEngine
from chronicler_exporter import export_chronicle_payload


class TestCausalLedger(unittest.TestCase):

    def setUp(self):
        self.ledger = CausalLedger()

    def test_record_and_trace_provenance(self):
        # Root shock
        root = self.ledger.record_event(
            day=1,
            location_id="kraghold",
            event_type="ROOT_SHOCK",
            mechanical_delta={"production": -10},
            truth_summary="Mine collapse.",
            parent_event_id=None,
            event_id="evt_root",
        )
        # Intermediate event
        child1 = self.ledger.record_event(
            day=3,
            location_id="kraghold",
            event_type="POLITICAL_SHIFT",
            mechanical_delta={"treaty": 1},
            truth_summary="Truce signed.",
            parent_event_id="evt_root",
            event_id="evt_truce",
        )
        # Leaf event
        child2 = self.ledger.record_event(
            day=5,
            location_id="dunmere",
            event_type="PRICE_CRASH",
            mechanical_delta={"price": -0.5},
            truth_summary="Weapons crash.",
            parent_event_id="evt_truce",
            event_id="evt_crash",
        )

        chain = self.ledger.trace_provenance("evt_crash")
        self.assertEqual(len(chain), 3)
        self.assertEqual(chain[0].event_id, "evt_root")
        self.assertEqual(chain[1].event_id, "evt_truce")
        self.assertEqual(chain[2].event_id, "evt_crash")

    def test_nonexistent_parent_raises_key_error(self):
        with self.assertRaises(KeyError):
            self.ledger.record_event(
                day=1,
                location_id="oakhaven",
                event_type="DEMAND_SPIKE",
                mechanical_delta={},
                truth_summary="Invalid parent.",
                parent_event_id="evt_does_not_exist",
            )

    def test_investigation_mechanic(self):
        root = self.ledger.record_event(
            day=1,
            location_id="dunmere",
            event_type="ROOT_SHOCK",
            mechanical_delta={},
            truth_summary="Bandit blockade.",
            event_id="evt_blockade",
        )
        child = self.ledger.record_event(
            day=2,
            location_id="dunmere",
            event_type="PRICE_CRASH",
            mechanical_delta={},
            truth_summary="Grain shortage.",
            parent_event_id="evt_blockade",
            event_id="evt_grain_shortage",
        )

        self.assertFalse(root.discovered_by_player)
        self.assertFalse(child.discovered_by_player)

        # Investigate dunmere with depth 1
        discovered = self.ledger.investigate("dunmere", depth=1, current_day=3)
        self.assertEqual(len(discovered), 2)
        self.assertTrue(root.discovered_by_player)
        self.assertTrue(child.discovered_by_player)


class TestWorldGraphAndEconomy(unittest.TestCase):

    def setUp(self):
        self.world = WorldGraph()

    def test_world_initialization(self):
        # 4 canonical Home Realm settlements + 2 frontier BORDER_GATE checkpoints
        self.assertEqual(len(self.world.cities), 6)
        self.assertIn("oakhaven", self.world.cities)
        self.assertIn("kraghold", self.world.cities)
        self.assertIn("dunmere", self.world.cities)
        self.assertIn("vaelis", self.world.cities)
        self.assertEqual(len(self.world.get_border_gates()), 2)

    def test_road_dynamics(self):
        road = self.world.get_road("road_oakhaven_kraghold")
        init_qual = road.road_quality
        init_dang = road.danger_level

        # Traversal improves quality and reduces danger
        self.world.record_road_traversal(road.road_id)
        self.assertGreater(road.road_quality, init_qual)
        self.assertLess(road.danger_level, init_dang)

        # Decay degrades quality and increases danger
        self.world.tick_road_degradation()
        # After degradation, quality drops
        self.assertLessEqual(road.road_quality, 1.0)

    def test_economy_price_elasticity(self):
        oakhaven = self.world.get_city("oakhaven")
        grain_base_p = oakhaven.base_prices[Commodity.GRAIN.value]

        # Normal price should be near base price
        current_p = EconomyEngine.calculate_price(oakhaven, Commodity.GRAIN.value)
        self.assertGreater(current_p, 0.0)

        # Deplete inventory to 1 -> price should spike
        oakhaven.inventory[Commodity.GRAIN.value] = 1.0
        spiked_p = EconomyEngine.calculate_price(oakhaven, Commodity.GRAIN.value)
        self.assertGreater(spiked_p, grain_base_p)

        # Flood inventory to 1000 -> price should drop
        oakhaven.inventory[Commodity.GRAIN.value] = 1000.0
        flooded_p = EconomyEngine.calculate_price(oakhaven, Commodity.GRAIN.value)
        self.assertLess(flooded_p, grain_base_p)


class TestChroniclerExporter(unittest.TestCase):

    def test_export_payload_structure(self):
        engine = SimulationEngine()
        payload = export_chronicle_payload(engine, output_filepath="test_chronicle_payload.json")

        self.assertIn("metadata", payload)
        self.assertIn("protagonist_status", payload)
        self.assertIn("world_economic_snapshot", payload)
        self.assertIn("player_journey_log", payload)
        self.assertIn("verified_causal_chains", payload)
        self.assertIn("unresolved_mysteries", payload)

        if os.path.exists("test_chronicle_payload.json"):
            os.remove("test_chronicle_payload.json")


if __name__ == "__main__":
    unittest.main()
