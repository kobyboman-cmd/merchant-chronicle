"""
Unit tests for Cluster-Based Procedural Generation & Automatic Network Unveiling.
Tests:
1. ProceduralClusterFactory creates 2-4 settlements with shared region_name,
   established intra-cluster highways (road_quality >= 0.65), native rival caravans,
   regional merchant guilds with supply contracts, and causal ledgering.
2. Case A isolated outpost generation (force_cluster=False).
3. Player.unveil_local_network automatically uncovers established highways and sister cities
   in the trade cluster with 7-day hearsay price beliefs and journal entries.
4. Active scout mission return triggers network unveiling.
5. Cartographer renders double-line imperial highways, dashed rough trails, and antique regional watermarks.
"""

import os
import unittest
from engine.world import WorldGraph
from engine.models import SettlementTier, Commodity, BridgeStatus, RoadTerrain
from engine.procgen import ProceduralClusterFactory, generate_region_name
from engine.ledger import CausalLedger
from engine.player import Player
from engine.simulation import SimulationEngine
from engine.cartographer import render_parchment_map


class TestClusterBasedUnveiling(unittest.TestCase):
    def setUp(self):
        self.world = WorldGraph(seed=None)  # Canonical world: oakhaven, kraghold, dunmere, vaelis
        self.ledger = CausalLedger()
        self.player = Player(
            name="Lawrence",
            start_city="oakhaven",
            gold=1000.0,
            capacity=100.0,
            world=self.world,
        )

    def test_cluster_factory_creation(self):
        """Verify ProceduralClusterFactory creates 2-4 interconnected settlements in a shared province."""
        gateway, connector, cluster_cities, cluster_roads = ProceduralClusterFactory.create_cluster(
            gateway_x=-1,
            gateway_y=1,
            origin_city_id="oakhaven",
            world=self.world,
            seed=101,
            day=3,
            preferred_size=3,
            ledger=self.ledger,
        )

        self.assertIsNotNone(gateway)
        self.assertIn(gateway, cluster_cities)
        self.assertEqual(len(cluster_cities), 3)
        self.assertTrue(len(cluster_roads) >= 2)

        # Shared region name
        region = gateway.region_name
        self.assertTrue(bool(region), "Gateway city must have a region_name")
        for c in cluster_cities:
            self.assertEqual(c.region_name, region, f"{c.name} must share province '{region}'")

        # Intra-cluster roads: high quality, low danger, intact bridge
        for r in cluster_roads:
            self.assertGreaterEqual(r.road_quality, 0.65)
            self.assertLessEqual(r.danger_level, 0.25)
            self.assertEqual(r.bridge_status, BridgeStatus.INTACT_BRIDGE)

        # Connector road back to origin: rough frontier trail
        self.assertLessEqual(connector.road_quality, 0.35)
        self.assertGreaterEqual(connector.danger_level, 0.60)
        self.assertEqual(connector.city_a, "oakhaven")
        self.assertEqual(connector.city_b, gateway.city_id)

        # Check native rival caravans spawned
        self.assertTrue(hasattr(self.world, "caravans"))
        cluster_caravans = [rc for rc in self.world.caravans if rc.current_city in [c.city_id for c in cluster_cities]]
        self.assertGreaterEqual(len(cluster_caravans), 1)

        # Check regional merchant guild created with supply contracts
        guild_found = False
        for g in self.world.guilds.values():
            if region.lower() in g.name.lower() or g.headquarters_city_id in [c.city_id for c in cluster_cities]:
                guild_found = True
                self.assertGreaterEqual(len(g.active_contracts), 1)
                break
        self.assertTrue(guild_found, "Regional MerchantGuild must be established in the cluster")

        # Check ledger recorded cluster discovery
        events = [e for e in self.ledger.events if e.event_type == "REGIONAL_CLUSTER_DISCOVERED"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].mechanical_delta["region_name"], region)

    def test_isolated_outpost_generation_case_a(self):
        """Verify force_cluster=False generates a solitary rural satellite outpost with rough spur trail (and no further wilderness chain)."""
        oak = self.world.get_city("oakhaven")
        self.assertGreater(len(oak.uncharted_leads), 0)
        lead = oak.uncharted_leads[0]

        city, road = self.world.discover_frontier_city(
            "oakhaven", lead.lead_id, self.ledger, day=4, force_cluster=False
        )

        self.assertEqual(city.tier, SettlementTier.OUTPOST)
        self.assertLessEqual(road.road_quality, 0.35)
        self.assertEqual(city.parent_town_id, "oakhaven")
        self.assertEqual(len(city.uncharted_leads), 0)

    def test_gateway_automatic_network_unveiling(self):
        """
        When player discovers or arrives at a gateway city in a cluster,
        all connected established highways and sister cities are immediately unveiled in knowledge.
        """
        # Discover a cluster from oakhaven
        gateway, connector, cluster_cities, cluster_roads = ProceduralClusterFactory.create_cluster(
            gateway_x=-2,
            gateway_y=1,
            origin_city_id="oakhaven",
            world=self.world,
            seed=202,
            day=2,
            preferred_size=3,
            ledger=self.ledger,
        )

        # Before unveiling, player knowledge only knows initial canonical cities
        self.assertNotIn(gateway.city_id, self.player.knowledge.map_nodes)
        for c in cluster_cities:
            self.assertNotIn(c.city_id, self.player.knowledge.map_nodes)

        # Player visits / inspects gateway
        self.player.update_city_prices_direct(gateway, day=2)
        unveiled = self.player.unveil_local_network(gateway, self.world, day=2)

        # Verify gateway and sister cities are in map_nodes
        self.assertIn(gateway.city_id, self.player.knowledge.map_nodes)
        self.assertTrue(self.player.knowledge.map_nodes[gateway.city_id].discovered)

        for c in cluster_cities:
            self.assertIn(c.city_id, self.player.knowledge.map_nodes)
            node = self.player.knowledge.map_nodes[c.city_id]
            self.assertTrue(node.discovered)
            self.assertEqual(node.region_name, gateway.region_name)

        # Verify established highways are in map_roads
        for r in cluster_roads:
            self.assertIn(r.road_id, self.player.knowledge.map_roads)
            mr = self.player.knowledge.map_roads[r.road_id]
            self.assertGreaterEqual(mr.mapped_quality, 0.50)

        # Verify sister cities have 7-day hearsay price beliefs
        sister_cities = [c for c in cluster_cities if c.city_id != gateway.city_id]
        for s in sister_cities:
            self.assertIn(s.city_id, self.player.knowledge.believed_prices)
            for comm in Commodity:
                belief = self.player.knowledge.believed_prices[s.city_id][comm.value]
                self.assertEqual(belief.age_in_days, 7)
                self.assertAlmostEqual(belief.credibility, 0.6, places=2)
                self.assertIn("Regional Hearsay", belief.source)

        # Verify REGIONAL_NETWORK_UNVEILED journal logs
        unveil_logs = [entry for entry in self.player.journey_log if entry.action_type == "REGIONAL_NETWORK_UNVEILED"]
        self.assertGreaterEqual(len(unveil_logs), len(sister_cities))

    def test_scout_return_and_simulation_caravans(self):
        """Verify SimulationEngine manages newly spawned cluster caravans and scout return triggers unveiling."""
        sim = SimulationEngine(seed=303, world_seed=None)
        self.assertIs(sim.world.caravans, sim.caravans)

        # Add a lead to oakhaven
        oak = sim.world.get_city("oakhaven")
        self.assertGreater(len(oak.uncharted_leads), 0)
        lead = oak.uncharted_leads[0]
        lead_id = lead.lead_id

        # Dispatch scout asynchronously
        ok, msg, mission = sim.player.scout_frontier_trail(lead_id, sim.world, sim.ledger, day=1, immediate=False)
        self.assertTrue(ok)
        self.assertEqual(len(sim.player.active_scout_missions), 1)

        # Advance days until scout mission returns
        while sim.current_day < mission.return_day:
            sim.tick_day()

        # Tick the day scout arrives
        sim.tick_day()

        # Verify mission is resolved
        self.assertEqual(mission.status, "RESOLVED")
        disc_cid = mission.discovered_city_id
        self.assertIn(disc_cid, sim.player.knowledge.map_nodes)

        # Check that discovered city has node
        disc_city = sim.world.get_city(disc_cid)
        if hasattr(disc_city, "region_name") and disc_city.region_name:
            region_nodes = [
                n for n in sim.player.knowledge.map_nodes.values()
                if getattr(n, "region_name", "") == disc_city.region_name
            ]
            self.assertGreaterEqual(len(region_nodes), 1)

    def test_parchment_map_cluster_styling_and_watermarks(self):
        """Verify parchment map renders double-line imperial highways and regional watermarks."""
        # Create a cluster
        gateway, connector, cluster_cities, cluster_roads = ProceduralClusterFactory.create_cluster(
            gateway_x=-3,
            gateway_y=2,
            origin_city_id="oakhaven",
            world=self.world,
            seed=404,
            day=1,
            preferred_size=3,
            ledger=self.ledger,
        )

        # Unveil to player knowledge
        self.player.update_city_prices_direct(gateway, day=1)
        self.player.unveil_local_network(gateway, self.world, day=1)

        # Also map the rough connector road
        self.player.knowledge.update_road_intel(connector, day=1, source="Direct Traversal")

        out_html = "test_merchant_map_cluster.html"
        render_parchment_map(self.player, output_path=out_html, current_day=1)

        self.assertTrue(os.path.exists(out_html))
        with open(out_html, "r", encoding="utf-8") as f:
            content = f.read()

        # Regional province watermark
        expected_watermark = f"~ {gateway.region_name.upper()} ~"
        self.assertIn(expected_watermark, content)
        self.assertIn("class=\"region-watermark\"", content)

        # Double line highway casing
        self.assertIn("Outer highway casing border", content)
        self.assertIn("Inner road bed (creates double parallel lines)", content)

        # Rough frontier trail single dashed line
        self.assertIn("Single dashed rough trail", content)

        # Province field in inspectNode JS
        self.assertIn("data.node.region_name", content)
        self.assertIn("Province:", content)

        # Cleanup
        try:
            os.remove(out_html)
            sync_file = os.path.join(os.path.dirname(out_html) or ".", "map_sync_state.json")
            if os.path.exists(sync_file):
                os.remove(sync_file)
        except Exception:
            pass


if __name__ == "__main__":
    unittest.main()
