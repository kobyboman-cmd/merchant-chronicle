"""
Unit tests for engine/cartographer.py:
Verifies epistemic isolation (fog of war), handwritten strikethrough revisions,
bridge collapse gossip updates, auto-sync JSON state, and ASCII itinerary rendering.
"""

import unittest
import os
import json
from engine.simulation import SimulationEngine
from engine.models import SettlementTier, BridgeStatus, CrossingType
from engine.cartographer import render_parchment_map, render_ascii_itinerary_map


class TestCartographer(unittest.TestCase):

    def setUp(self):
        self.sim = SimulationEngine(seed=42, world_seed=None)
        self.player = self.sim.player
        self.world = self.sim.world
        self.test_html_path = "test_merchant_map.html"
        self.test_sync_path = "map_sync_state.json"

    def tearDown(self):
        try:
            if os.path.exists(self.test_html_path):
                os.remove(self.test_html_path)
        except OSError:
            pass
        try:
            if os.path.exists(self.test_sync_path):
                os.remove(self.test_sync_path)
        except OSError:
            pass

    def test_epistemic_isolation_fog_of_war(self):
        """
        The cartographer must NEVER read live world state.
        If a city tier or bridge changes in WorldGraph while the player is away,
        the map must display only what is recorded in PlayerKnowledge.
        """
        krag = self.world.get_city("kraghold")
        road = self.world.get_road("road_oakhaven_vaelis")

        # Mutate live world behind the player's back
        krag.tier = SettlementTier.METROPOLIS
        road.bridge_status = BridgeStatus.DESTROYED

        # Player knowledge still has initial day 1 snapshot
        self.assertEqual(self.player.knowledge.map_nodes["kraghold"].mapped_tier, SettlementTier.TOWN)
        self.assertEqual(self.player.knowledge.map_roads["road_oakhaven_vaelis"].mapped_bridge_status, BridgeStatus.INTACT_BRIDGE)

        # Render map
        render_parchment_map(self.player, output_path=self.test_html_path, current_day=5)
        with open(self.test_html_path, "r", encoding="utf-8") as f:
            content = f.read()

        # The map HTML embedded JSON data MUST show Kraghold as "Town", NOT "Metropolis"
        self.assertIn('"city_id": "kraghold", "name": "Kraghold", "estimated_x": 0.0, "estimated_y": 2.0, "mapped_tier": "Town"', content)

        # The map must NOT show bridge destroyed for this road
        self.assertNotIn("X — BRIDGE DESTROYED!", content)

    def test_handwritten_revision_strikethrough_on_arrival(self):
        """
        When the player arrives at a city whose tier changed,
        the subjective map records previous_mapped_tier and renders a red quill strikethrough.
        """
        dunmere = self.world.get_city("dunmere")
        dunmere.tier = SettlementTier.METROPOLIS

        # Player visits Dunmere on Day 14
        self.player.update_city_prices_direct(dunmere, day=14)

        node = self.player.knowledge.map_nodes["dunmere"]
        self.assertEqual(node.mapped_tier, SettlementTier.METROPOLIS)
        self.assertEqual(node.previous_mapped_tier, SettlementTier.VILLAGE)
        self.assertEqual(node.last_mapped_day, 14)

        # Check journey log recorded MAP_REVISION_RECORDED
        revision_logs = [e for e in self.player.journey_log if e.action_type == "MAP_REVISION_RECORDED"]
        self.assertTrue(len(revision_logs) > 0)
        self.assertIn("Dunmere", revision_logs[0].summary)
        self.assertIn("Metropolis", revision_logs[0].summary)

        # Render map and verify SVG strikethrough
        render_parchment_map(self.player, output_path=self.test_html_path, current_day=14)
        with open(self.test_html_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("Handwritten Strikethrough", content)
        self.assertIn("Village", content)
        self.assertIn("Metropolis", content)
        self.assertIn("Day 14", content)

    def test_bridge_collapse_gossip_update(self):
        """
        When tavern road gossip informs the player of a bridge collapse,
        the subjective map records the destroyed status and renders the warning stamp.
        """
        road = self.world.get_road("road_oakhaven_vaelis")
        road.bridge_status = BridgeStatus.DESTROYED

        # Player is at Oakhaven and buys road gossip
        self.player.current_city = "oakhaven"
        self.player.gather_road_gossip(self.world, day=6)

        # Subjective map road should now know the bridge is destroyed
        mapped_road = self.player.knowledge.map_roads["road_oakhaven_vaelis"]
        self.assertEqual(mapped_road.mapped_bridge_status, BridgeStatus.DESTROYED)

        # Render map and verify red warning stamp
        render_parchment_map(self.player, output_path=self.test_html_path, current_day=6)
        with open(self.test_html_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("X — BRIDGE DESTROYED!", content)

    def test_sync_state_json_generation(self):
        """
        Verifies that render_parchment_map generates the companion map_sync_state.json file.
        """
        render_parchment_map(self.player, output_path=self.test_html_path, current_day=8)
        self.assertTrue(os.path.exists(self.test_sync_path))

        with open(self.test_sync_path, "r", encoding="utf-8") as f:
            sync = json.load(f)

        self.assertEqual(sync["day"], 8)
        self.assertEqual(sync["current_city"], self.player.current_city)
        self.assertIn("version", sync)
        self.assertGreater(sync["nodes_count"], 0)

    def test_ascii_itinerary_map(self):
        """
        Verifies terminal ASCII itinerary rendering.
        """
        ascii_map = render_ascii_itinerary_map(self.player, current_day=3)
        self.assertIn("ITINERARIUM MERCATORIS", ascii_map)
        self.assertIn("OAKHAVEN", ascii_map)
        self.assertIn("YOU ARE HERE", ascii_map)
        self.assertIn("Route to", ascii_map)


if __name__ == "__main__":
    unittest.main()
