"""
Unit tests for the Living Roads, Crossings, & Pontage Overhaul:
- Road terrain physics & maintenance multipliers
- River crossings & midpoint chokepoints (shallow fords, primitive ferries, destroyed spans)
- Dead-end bridge turnarounds
- Pontage and pavage tolls (honest maintenance, embezzlement, player lease)
- Three bridge reconstruction paths (municipal, player-financed lease, rival guild backstop)
- Stalled timber reconstruction & demand spike
- Fog-of-war road intelligence and caravan pacing
"""

import unittest
from engine.models import (
    Commodity,
    Road,
    City,
    SettlementTier,
    CivicTrait,
    RoadTerrain,
    CrossingType,
    BridgeStatus,
    PontageStatus,
    WeatherType,
    CaravanPace,
)
from engine.world import WorldGraph
from engine.economy import EconomyEngine
from engine.ledger import CausalLedger
from engine.player import Player
from engine.agents import RivalCaravan
from engine.mercenaries import Mercenary, MercenaryTrait
from engine.simulation import SimulationEngine
from engine.procgen import derive_road_terrain, derive_road_crossing, derive_road_pontage
from chronicler_exporter import export_chronicle_payload


class TestRoadTerrainPhysics(unittest.TestCase):
    def test_terrain_multipliers(self):
        """Verify each terrain type applies correct improve and decay multipliers."""
        valley_road = Road(
            road_id="r_val", name="Valley Way", city_a="c1", city_b="c2", distance_days=3.0,
            terrain_type=RoadTerrain.VALLEY_FLATLANDS
        )
        fen_road = Road(
            road_id="r_fen", name="Fen Causeway", city_a="c1", city_b="c2", distance_days=3.0,
            terrain_type=RoadTerrain.FEN_MARSHLAND
        )
        crag_road = Road(
            road_id="r_crag", name="Crag Pass", city_a="c1", city_b="c2", distance_days=3.0,
            terrain_type=RoadTerrain.CRAG_HIGHLANDS
        )
        timber_road = Road(
            road_id="r_tim", name="Deep Timber Trail", city_a="c1", city_b="c2", distance_days=3.0,
            terrain_type=RoadTerrain.DEEP_TIMBER
        )

        v_imp, v_dec = valley_road.get_terrain_multipliers()
        self.assertAlmostEqual(v_imp, 1.3)
        self.assertAlmostEqual(v_dec, 0.6)

        f_imp, f_dec = fen_road.get_terrain_multipliers()
        self.assertAlmostEqual(f_imp, 0.5)
        self.assertAlmostEqual(f_dec, 1.8)

        c_imp, c_dec = crag_road.get_terrain_multipliers()
        self.assertAlmostEqual(c_imp, 0.6)
        self.assertAlmostEqual(c_dec, 1.5)

        t_imp, t_dec = timber_road.get_terrain_multipliers()
        self.assertAlmostEqual(t_imp, 0.8)
        self.assertAlmostEqual(t_dec, 1.4)

    def test_world_traversal_and_degradation_with_terrain(self):
        """Verify WorldGraph traversal and degradation reflect terrain physics and maintenance funds."""
        world = WorldGraph()
        valley_road = world.get_road("road_oakhaven_vaelis")  # Valley Flatlands
        self.assertEqual(valley_road.terrain_type, RoadTerrain.VALLEY_FLATLANDS)

        initial_quality = valley_road.road_quality
        world.record_road_traversal(valley_road.road_id)
        # Should improve faster than base 0.04 (0.04 * 1.3 = 0.052)
        self.assertGreater(valley_road.road_quality, initial_quality)

        # Honest maintenance fund consumption prevents decay and repairs road
        valley_road.maintenance_fund = 20.0
        q_before_tick = valley_road.road_quality
        world.tick_road_degradation()
        self.assertLess(valley_road.maintenance_fund, 20.0)
        self.assertGreater(valley_road.road_quality, q_before_tick)


class TestRiverCrossingsAndPontage(unittest.TestCase):
    def test_frontier_deep_river_spawns_primitive_ferry_never_destroyed(self):
        """Uncharted Frontier Rule: Deep river frontier roads with low quality initialize as PRIMITIVE_FERRY, never DESTROYED."""
        world = WorldGraph()
        city_a = world.get_city("oakhaven")
        city_b = world.get_city("dunmere")

        crossing, bridge, river_name = derive_road_crossing(
            city_a, city_b, road_quality=0.20, seed=12345, is_frontier=True
        )
        if crossing == CrossingType.DEEP_RIVER:
            self.assertEqual(bridge, BridgeStatus.PRIMITIVE_FERRY)

    def test_shallow_ford_mule_whisperer_and_weather(self):
        """Mule-Whisperer allows safe river fording; heavy rain without whisperer ruins cargo."""
        world = WorldGraph()
        ledger = CausalLedger()
        player = Player(name="Lawrence", start_city="oakhaven", gold=100.0, world=world)

        # Kraghold road has shallow ford (Foothill Ford)
        road = world.get_road("road_oakhaven_kraghold")
        road.crossing_type = CrossingType.SHALLOW_FORD
        road.bridge_status = BridgeStatus.UNBRIDGED_FORD

        player.inventory[Commodity.GRAIN.value] = 10.0
        player.current_weather = WeatherType.HEAVY_RAIN
        player.current_road = road.road_id
        player.target_city = "kraghold"
        player.road_progress_days = 0.5 * road.distance_days  # Reaching midpoint

        # Rowan does not have Mule-Whisperer -> grain should get damaged
        player.tick_day(world, ledger, day=2)
        self.assertTrue(player.midpoint_crossing_resolved)
        self.assertLess(player.inventory[Commodity.GRAIN.value], 10.0)

        # Now test with Mule-Whisperer mercenary
        whisperer = Mercenary(
            merc_id="m_whisper", name="Tamsin", daily_wage=3.0, combat_skill=4, morale=80,
            traits=[MercenaryTrait.MULE_WHISPERER.value]
        )
        player.mercenaries.append(whisperer)
        player.midpoint_crossing_resolved = False
        grain_stock = player.inventory[Commodity.GRAIN.value]

        player.tick_day(world, ledger, day=3)
        # No additional damage taken with whisperer
        self.assertEqual(player.inventory[Commodity.GRAIN.value], grain_stock)

    def test_primitive_ferry_fee_and_delay(self):
        """Primitive ferry on deep river charges fee (+ cargo surcharge) and adds 1-day travel delay."""
        world = WorldGraph()
        ledger = CausalLedger()
        player = Player(name="Lawrence", start_city="oakhaven", gold=100.0, world=world)

        road = world.get_road("road_oakhaven_vaelis")
        road.crossing_type = CrossingType.DEEP_RIVER
        road.bridge_status = BridgeStatus.PRIMITIVE_FERRY

        player.inventory[Commodity.IRON_ORE.value] = 20.0
        player.start_travel("vaelis", world, day=1)
        player.road_progress_days = 0.5 * road.distance_days

        start_gold = player.gold
        player.tick_day(world, ledger, day=1)

        self.assertTrue(player.midpoint_crossing_resolved)
        # Gold was charged for ferry
        self.assertLess(player.gold, start_gold)
        # Traversal recorded FERRY_CROSSING in journey log
        actions = [entry.action_type for entry in player.journey_log]
        self.assertIn("FERRY_CROSSING", actions)

    def test_dead_end_destroyed_bridge_turnaround(self):
        """A DESTROYED bridge on DEEP_RIVER is impassable: caravan hits dead end and turns back to origin."""
        world = WorldGraph()
        ledger = CausalLedger()
        player = Player(name="Lawrence", start_city="oakhaven", gold=100.0, world=world)

        road = world.get_road("road_oakhaven_vaelis")
        road.crossing_type = CrossingType.DEEP_RIVER
        road.bridge_status = BridgeStatus.DESTROYED
        self.assertFalse(road.is_passable())

        player.start_travel("vaelis", world, day=1)
        player.road_progress_days = 0.5 * road.distance_days

        player.tick_day(world, ledger, day=1)

        # Must have reversed destination back to oakhaven
        self.assertEqual(player.target_city, "oakhaven")
        actions = [entry.action_type for entry in player.journey_log]
        self.assertIn("DEAD_END_TURNAROUND", actions)


class TestPontageAndReconstruction(unittest.TestCase):
    def test_pontage_honest_maintenance_vs_embezzled(self):
        """Honest pontage deposits tolls into maintenance fund; embezzled deposits to city wealth."""
        world = WorldGraph()
        ledger = CausalLedger()
        player = Player(name="Lawrence", start_city="oakhaven", gold=100.0, world=world)

        road = world.get_road("road_oakhaven_vaelis")
        road.crossing_type = CrossingType.DEEP_RIVER
        road.bridge_status = BridgeStatus.INTACT_BRIDGE
        road.pontage_status = PontageStatus.HONEST_MAINTENANCE
        road.maintenance_fund = 0.0

        player.start_travel("vaelis", world, day=1)
        player.road_progress_days = 0.5 * road.distance_days
        player.tick_day(world, ledger, day=1)

        self.assertGreater(road.maintenance_fund, 0.0)

        # Embezzled pontage
        road.pontage_status = PontageStatus.EMBEZZLED
        city_a = world.get_city(road.city_a)
        start_city_wealth = city_a.wealth
        fund_before = road.maintenance_fund

        player.midpoint_crossing_resolved = False
        player.road_progress_days = 0.5 * road.distance_days
        player.tick_day(world, ledger, day=2)

        # Fund not increased; city wealth increased
        self.assertEqual(road.maintenance_fund, fund_before)
        self.assertGreater(city_a.wealth, start_city_wealth)

    def test_player_financed_bridge_lease(self):
        """Player spends 120g + 8 Timber to restore bridge; earns 15 days of AI rival tolls."""
        sim = SimulationEngine()
        world = sim.world
        ledger = sim.ledger
        player = sim.player

        road = world.get_road("road_oakhaven_vaelis")
        road.crossing_type = CrossingType.DEEP_RIVER
        road.bridge_status = BridgeStatus.DESTROYED
        road.days_destroyed = 5

        player.gold = 200.0
        player.inventory[Commodity.TIMBER.value] = 10.0

        success, msg = player.fund_bridge_repair(road, world, ledger, day=1)
        self.assertTrue(success)
        self.assertEqual(player.gold, 80.0)
        self.assertEqual(player.inventory[Commodity.TIMBER.value], 2.0)
        self.assertEqual(road.bridge_status, BridgeStatus.INTACT_BRIDGE)
        self.assertEqual(road.pontage_status, PontageStatus.PLAYER_LEASED)
        self.assertEqual(road.pontage_lease_expiry, 16)

        # AI Rival crosses this leased bridge -> tolls deposited to player.gold
        rival = sim.caravans[0]
        rival.current_road = road.road_id
        rival.target_city = "vaelis"
        rival.road_progress_days = 0.5 * road.distance_days
        rival.cargo[Commodity.IRON_ORE.value] = 30.0
        rival.gold = 500.0
        rival.pontage_paid_on_current_road = False

        player_gold_before = player.gold
        rival._handle_traveling(day=2, world=world, ledger=ledger, player=player)

        self.assertGreater(player.gold, player_gold_before)
        actions = [entry.action_type for entry in player.journey_log]
        self.assertIn("PONTAGE_COLLECTION", actions)

    def test_municipal_bridge_repair_and_timber_stall(self):
        """Municipal bridge repair triggers if endpoint city has 300g and 15 Timber; stalls if timber lacking."""
        sim = SimulationEngine()
        world = sim.world
        ledger = sim.ledger
        domino = sim.domino_engine

        road = world.get_road("road_oakhaven_vaelis")
        road.crossing_type = CrossingType.DEEP_RIVER
        road.bridge_status = BridgeStatus.DESTROYED
        road.days_destroyed = 1

        city_a = world.get_city(road.city_a)
        city_b = world.get_city(road.city_b)

        # 1. Timber stall test: city has wealth >= 250 but Timber < 15
        city_a.wealth = 400.0
        city_a.inventory[Commodity.TIMBER.value] = 5.0
        city_b.wealth = 200.0
        city_b.inventory[Commodity.TIMBER.value] = 2.0

        events = domino._eval_municipal_bridge_repair(domino, day=2)
        self.assertTrue(any(e.event_type == "BRIDGE_REPAIR_STALLED_NO_TIMBER" for e in (events or [])))

        # 2. Municipal project begins when Timber >= 15
        city_a.inventory[Commodity.TIMBER.value] = 20.0
        events_proj = domino._eval_municipal_bridge_repair(domino, day=3)
        self.assertTrue(any(e.event_type == "MUNICIPAL_BRIDGE_PROJECT_BEGUN" for e in (events_proj or [])))
        self.assertEqual(road.repair_days_remaining, 4)
        self.assertEqual(city_a.wealth, 100.0)  # 400 - 300
        self.assertEqual(city_a.inventory[Commodity.TIMBER.value], 5.0)  # 20 - 15

        # 3. Complete project after 4 days
        for d in range(4, 8):
            domino._eval_municipal_bridge_repair(domino, day=d)

        self.assertEqual(road.bridge_status, BridgeStatus.INTACT_BRIDGE)
        self.assertGreaterEqual(road.road_quality, 0.70)

    def test_rival_guild_rebuilds_after_10_days_destroyed(self):
        """If a bridge remains destroyed for >= 10 days, rival merchant consortium rebuilds it."""
        sim = SimulationEngine()
        world = sim.world
        domino = sim.domino_engine

        road = world.get_road("road_oakhaven_vaelis")
        road.crossing_type = CrossingType.DEEP_RIVER
        road.bridge_status = BridgeStatus.DESTROYED
        road.days_destroyed = 10
        road.repair_days_remaining = 0

        events = domino._eval_rival_guild_bridge_repair(domino, day=11)
        self.assertTrue(any(e.event_type == "RIVAL_GUILD_REBUILT_BRIDGE" for e in (events or [])))
        self.assertEqual(road.bridge_status, BridgeStatus.INTACT_BRIDGE)
        self.assertEqual(road.days_destroyed, 0)


class TestFogOfWarRoadIntelAndPacing(unittest.TestCase):
    def test_road_intel_and_tavern_gossip(self):
        """PlayerKnowledge tracks known_road_status and tavern gossip updates connecting roads."""
        world = WorldGraph()
        player = Player(name="Lawrence", start_city="oakhaven", gold=100.0, world=world)

        road = world.get_road("road_oakhaven_vaelis")
        road.bridge_status = BridgeStatus.DESTROYED

        # Initially, player has outdated guild registry belief
        intel = player.knowledge.known_road_status[road.road_id]
        self.assertEqual(intel["intel_age_days"], 10)

        # Age beliefs
        player.knowledge.age_beliefs()
        self.assertEqual(intel["intel_age_days"], 11)

        # Tavern road gossip refreshes intel
        success, summary, reports = player.gather_road_gossip(world, day=5, cost=5.0)
        self.assertTrue(success)
        self.assertEqual(player.knowledge.known_road_status[road.road_id]["believed_bridge_status"], BridgeStatus.DESTROYED.value)
        self.assertEqual(player.knowledge.known_road_status[road.road_id]["intel_age_days"], 0)

    def test_caravan_pacing_multipliers(self):
        """Caravan pacing impacts travel speed and mercenary morale."""
        world = WorldGraph()
        ledger = CausalLedger()
        player = Player(name="Lawrence", start_city="oakhaven", gold=100.0, world=world)
        merc = player.mercenaries[0]
        start_morale = merc.morale

        player.start_travel("vaelis", world, day=1, pace=CaravanPace.FORCED_MARCH)
        self.assertEqual(player.caravan_pace, CaravanPace.FORCED_MARCH)

        # Forced march deducts morale
        player.tick_day(world, ledger, day=1)
        self.assertLess(merc.morale, start_morale)

    def test_chronicler_exporter_includes_road_and_bridge_incidents(self):
        """Ensure chronicler payload contains road and bridge incidents."""
        sim = SimulationEngine()
        sim.ledger.record_event(
            day=3,
            location_id="road_oakhaven_vaelis",
            event_type="BRIDGE_COLLAPSED_IN_STORM",
            mechanical_delta={"bridge_status": "DESTROYED"},
            truth_summary="The King's Stone Bridge collapsed in flood torrents.",
            parent_event_id=None,
            discovered_by_player=True,
            actors_involved=["Wayside Teamsters"],
        )
        payload = export_chronicle_payload(sim, output_filepath="test_chronicle_payload.json")
        self.assertIn("road_and_bridge_incidents", payload)
        self.assertTrue(any(e["event_type"] == "BRIDGE_COLLAPSED_IN_STORM" for e in payload["road_and_bridge_incidents"]))


if __name__ == "__main__":
    unittest.main()
