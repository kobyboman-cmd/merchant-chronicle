"""
Unit tests for "Seasons of Fast and Feast" Economic Recalibration and
Dwarf Fortress-Style Persistent Rival Merchant Captains.

Tests:
1. 28-day pre-history equilibrium warmup, clean Day-1 ledger, peacetime 0.60x-1.75x clamps,
   unique procedural RivalCaptain generation.
2. Verified Crisis Scarcity Ceiling (<= 1.75x peacetime vs 2.5x-4.2x during active Domino crises)
   and Major Economic Earthquake triggers.
3. No same-city buy/re-sell bug (`locked_destination_city_id` & `cargo_origin_city`).
4. Rival fleet expansion (`RIVAL_FLEET_EXPANDED`) and bankruptcy + replacement upstart
   (`RIVAL_MERCHANT_BANKRUPTED` -> `RIVAL_UPSTART_EMERGED`).
5. Undercut grudge detection (`RIVAL_GRUDGE_FORMED`) and `BITTER_RIVAL` gatehouse tip-off
   (`+25%` audit risk modifier).
6. Visible roadside caravan encounters (`check_roadside_encounter` & `resolve_road_encounter`
   for HAIL_GOSSIP, FORCED_MARCH_RACE, JOIN_CONVOY, DISTRESS_HELP, DISTRESS_VULTURE).
7. False tavern rumors (`FALSE_TAVERN_RUMOR`) and Chronicler payload export (`rival_captains`,
   `regional_merchant_standings`, `rival_events`).
"""

import random
import unittest

from engine.models import Commodity, SettlementTier
from engine.economy import EconomyEngine
from engine.simulation import SimulationEngine
from engine.rivals import (
    RivalArchetype,
    RivalCaptain,
    check_roadside_encounter,
    resolve_road_encounter,
)
from engine.gatehouse import GatehouseEngine, CustomsPosture, CustomsDeclaration
from chronicler_exporter import export_chronicle_payload


class TestRivalsAndEquilibrium(unittest.TestCase):

    def test_28_day_warmup_equilibrium_and_peacetime_clamps(self):
        """
        Verify 28-day silent equilibrium warmup produces clean Day-1 state:
        - Empty ledger (no warmup clutter)
        - All peacetime city prices strictly within [0.60x, 1.75x] base_price
        - Routine spatial spreads across hubs stay well below 2.2x (zero 10x spreads)
        - 4 unique RivalCaptains (one per archetype) with distinct names & company names
        """
        sim = SimulationEngine(seed=42, warmup_days=28)

        # Ledger must start clean on Day 1
        self.assertEqual(len(sim.ledger.get_all_events()), 0)
        self.assertEqual(sim.current_day, 1)

        # Peacetime price clamps strictly obeyed across all towns
        hubs = [c for c in sim.world.cities.values() if c.tier != SettlementTier.BORDER_GATE]
        for city in hubs:
            self.assertFalse(city.has_active_crisis())
            for comm in ("Grain", "Iron Ore", "Weapons", "Timber", "Salt/Spice"):
                bp = city.base_prices[comm]
                cp = city.current_prices[comm]
                self.assertGreaterEqual(cp, round(bp * 0.60, 2) - 0.05)
                self.assertLessEqual(cp, round(bp * 1.75, 2) + 0.05)

        # Spatial spreads across hubs must be realistic peacetime spreads (never 10x!)
        for comm in ("Grain", "Iron Ore", "Weapons", "Timber", "Salt/Spice"):
            prices = [c.current_prices[comm] for c in hubs]
            ratio = max(prices) / max(0.01, min(prices))
            self.assertLess(ratio, 2.2, f"Peacetime spread too wide for {comm}: {ratio:.2f}x")

        # 4 distinct archetypes with unique captain names and unique company names
        self.assertEqual(len(sim.caravans), 4)
        archetypes = {r.archetype for r in sim.caravans}
        self.assertEqual(
            archetypes,
            {
                RivalArchetype.ARTERIAL_STAPLE_HAULER,
                RivalArchetype.CRISIS_VULTURE,
                RivalArchetype.CUTTHROAT_SYNDIC,
                RivalArchetype.FRONTIER_OPPORTUNIST,
            },
        )
        captain_names = [r.captain_name for r in sim.caravans]
        company_names = [r.name for r in sim.caravans]
        self.assertEqual(len(set(captain_names)), 4)
        self.assertEqual(len(set(company_names)), 4)

    def test_major_earthquake_unlocks_verified_crisis_ceiling_and_caps_at_4_2x(self):
        """
        Verify peacetime extreme depletion stays <= 1.75x base_price, whereas triggering a
        Major Economic Earthquake unlocks the verified crisis ceiling up to 4.20x (never > 4.20x).
        """
        sim = SimulationEngine(seed=42, warmup_days=28)
        krag = sim.world.get_city("kraghold")

        # 1. Peacetime depletion WITHOUT active crisis -> clamped at 1.75x
        krag.active_crises.clear()
        krag.is_river_severed = False
        krag.inventory[Commodity.IRON_ORE.value] = 1.0
        EconomyEngine.update_all_prices(krag)
        peacetime_max = round(krag.base_prices[Commodity.IRON_ORE.value] * 1.75, 2)
        self.assertLessEqual(krag.current_prices[Commodity.IRON_ORE.value], peacetime_max + 0.01)

        # 2. Trigger verified Major Economic Earthquake (Deep-Shaft Collapse)
        evt = sim.domino_engine.trigger_earthquake("SHOCK_MINE_COLLAPSE", day=2)
        self.assertIsNotNone(evt)
        self.assertEqual(evt.event_type, "ROOT_SHOCK")
        self.assertTrue(krag.has_active_crisis(Commodity.IRON_ORE.value))

        # Extreme shortage during active crisis surges past peacetime 1.75x into 2.5x-4.2x band
        krag.inventory[Commodity.IRON_ORE.value] = 5.0
        EconomyEngine.update_all_prices(krag)
        crisis_price = krag.current_prices[Commodity.IRON_ORE.value]
        bp = krag.base_prices[Commodity.IRON_ORE.value]
        self.assertGreater(crisis_price, round(bp * 2.4, 2))
        self.assertLessEqual(crisis_price, round(bp * 4.20, 2) + 0.01)

        # Even refined goods must never exceed 4.20x their own base_price
        for comm, ref_bp in krag.base_prices.items():
            if comm in krag.current_prices:
                self.assertLessEqual(krag.current_prices[comm], round(ref_bp * 4.20, 2) + 0.05)

    def test_rival_never_buys_and_resells_in_same_city(self):
        """
        Verify a RivalCaptain never buys and immediately liquidates the same commodity
        in the same city, and locks cargo origin + destination upon purchase.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        oak = sim.world.get_city("oakhaven")
        krag = sim.world.get_city("kraghold")

        # Create clear Grain arbitrage opportunity Oakhaven -> Kraghold
        oak.inventory[Commodity.GRAIN.value] = 300.0
        EconomyEngine.update_all_prices(oak)
        krag.inventory[Commodity.GRAIN.value] = 20.0
        krag.register_crisis("FAMINE", commodities=[Commodity.GRAIN.value], until_day=15)
        EconomyEngine.update_all_prices(krag)

        rival = RivalCaptain(
            caravan_id="test_no_wash",
            name="Boras's Freight & Scale",
            captain_name="Boras Iron-Ledger",
            start_city="oakhaven",
            gold=700.0,
            wagon_count=1,
            archetype=RivalArchetype.ARTERIAL_STAPLE_HAULER,
        )

        # Tick once in Oakhaven: should buy Grain, lock destination, and depart to TRAVELING
        rival.tick_day(day=1, world=sim.world, ledger=sim.ledger, rng=random.Random(7))
        self.assertEqual(rival.state, "TRAVELING")
        self.assertIsNotNone(rival.locked_destination_city_id)
        self.assertNotEqual(rival.locked_destination_city_id, "oakhaven")
        self.assertGreater(rival.get_cargo_volume(), 0.0)

        bought_comm = max(rival.cargo.items(), key=lambda kv: kv[1])[0]
        bought_qty = rival.cargo[bought_comm]
        self.assertEqual(rival.cargo_origin_city.get(bought_comm), "oakhaven")

        # Even if forced back into Oakhaven on the next tick, it MUST NOT liquidate same-city cargo!
        rival.state = "IN_CITY"
        rival.current_city = "oakhaven"
        rival.current_road = None
        gold_before = rival.gold
        rival._handle_in_city(day=2, world=sim.world, ledger=sim.ledger, rng=random.Random(7))
        # Cargo must NOT have been sold in Oakhaven
        self.assertAlmostEqual(rival.cargo[bought_comm], bought_qty, places=1)
        self.assertLessEqual(rival.gold, gold_before + 0.01)

    def test_rival_fleet_expansion_and_bankruptcy_upstart_lifecycle(self):
        """
        Verify:
        1. Rival with gold >= 1500g commissions an additional wagon (+60 stone, +2 guards)
           and logs RIVAL_FLEET_EXPANDED.
        2. Insolvent rival (gold < 30g, empty wagon) goes BANKRUPT, sits in local tavern,
           logs RIVAL_MERCHANT_BANKRUPTED, and triggers a fresh RIVAL_UPSTART_EMERGED replacement.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        sim.domino_engine.next_shock_day = 999

        # 1. Test Fleet Expansion
        rich_rival = sim.caravans[0]
        rich_rival.state = "IN_CITY"
        rich_rival.current_city = "oakhaven"
        rich_rival.current_road = None
        rich_rival.gold = 1750.0
        init_wagons = rich_rival.wagon_count
        init_cap = rich_rival.capacity
        init_guards = rich_rival.guards

        rich_rival._try_fleet_expansion(
            sim.world.get_city("oakhaven"), day=2, ledger=sim.ledger, is_warmup=False
        )
        self.assertEqual(rich_rival.wagon_count, init_wagons + 1)
        self.assertEqual(rich_rival.capacity, init_cap + 60.0)
        self.assertEqual(rich_rival.guards, init_guards + 2)
        self.assertLess(rich_rival.gold, 1750.0)
        exp_events = [e for e in sim.ledger.get_all_events() if e.event_type == "RIVAL_FLEET_EXPANDED"]
        self.assertEqual(len(exp_events), 1)

        # 2. Test Bankruptcy + Replacement Upstart
        doomed = sim.caravans[1]
        doomed.state = "IN_CITY"
        doomed.current_city = "dunmere"
        doomed.current_road = None
        doomed.gold = 12.0
        for k in doomed.cargo:
            doomed.cargo[k] = 0.0
        initial_count = len(sim.caravans)

        sim.step_one_day(skip_crisis_check=True)

        self.assertEqual(doomed.status, "BANKRUPT")
        self.assertEqual(doomed.bankrupt_tavern_city_id, "dunmere")
        self.assertEqual(len(sim.caravans), initial_count + 1)

        ev_types = [e.event_type for e in sim.ledger.get_all_events()]
        self.assertIn("RIVAL_MERCHANT_BANKRUPTED", ev_types)
        self.assertIn("RIVAL_UPSTART_EMERGED", ev_types)

    def test_undercut_grudge_and_bitter_rival_gatehouse_tipoff(self):
        """
        Verify:
        1. Lawrence crashing a market right before a Rival arrives carrying that same good
           triggers a sharp relation drop, explicit RivalGrudge, and RIVAL_GRUDGE_FORMED.
        2. A BITTER_RIVAL parked in town tips off gatehouse clerks (+25% audit probability
           on 70%/40% under-declarations, while 100% honest declaration remains 0.0).
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        krag = sim.world.get_city("kraghold")

        # Prime Kraghold with Grain deficit so Lawrence's sale drops price sharply
        krag.inventory[Commodity.GRAIN.value] = 15.0
        krag.register_crisis("FAMINE", commodities=[Commodity.GRAIN.value], until_day=15)
        EconomyEngine.update_all_prices(krag)

        sim.player.current_city = "kraghold"
        sim.player.inventory[Commodity.GRAIN.value] = 35.0
        sim.player.sell_goods(Commodity.GRAIN.value, 35.0, sim.world, sim.ledger, day=3)

        # Verify world recorded Lawrence's market dump
        self.assertGreaterEqual(len(krag.recent_player_sales), 1)

        # Now RivalCaptain arrives in Kraghold on Day 4 carrying Grain bought at a higher expected margin
        rival = sim.caravans[0]
        rival.state = "IN_CITY"
        rival.current_city = "kraghold"
        rival.current_road = None
        rival.locked_destination_city_id = "kraghold"
        rival.player_relation = 0
        rival.cargo[Commodity.GRAIN.value] = 25.0
        rival.cargo_origin_city[Commodity.GRAIN.value] = "oakhaven"
        rival.cargo_purchase_prices[Commodity.GRAIN.value] = 22.0

        rival._handle_in_city(day=4, world=sim.world, ledger=sim.ledger, rng=random.Random(3))

        self.assertLessEqual(rival.player_relation, -25)
        self.assertGreaterEqual(len(rival.grudges), 1)
        grudge_events = [e for e in sim.ledger.get_all_events() if e.event_type == "RIVAL_GRUDGE_FORMED"]
        self.assertGreaterEqual(len(grudge_events), 1)

        # Now push rival into BITTER_RIVAL (<-40) parked in Kraghold and inspect gatehouse audit odds
        rival.state = "IN_CITY"
        rival.current_city = "kraghold"
        rival.status = "ACTIVE"
        krag.customs_posture = CustomsPosture.CUSTOMARY

        sim.player.inventory = {c.value: 0.0 for c in Commodity}
        sim.player.inventory[Commodity.GRAIN.value] = 20.0
        sim.player.inventory[Commodity.TIMBER.value] = 15.0
        cargo_wt = sim.player.get_inventory_weight()

        # Baseline inspection while rival is still NEUTRAL (no bitter rival tip-off)
        rival.player_relation = 0
        insp_clean = GatehouseEngine.assess_arrival(krag, sim.player, sim.player.inventory, day=5)
        self.assertIsNotNone(insp_clean)
        self.assertIsNone(insp_clean.bitter_rival_tipoff)
        p70_clean, _ = insp_clean.calculate_audit_probability(
            CustomsDeclaration.CUSTOMARY_70, cargo_wt, sim.player.mercenaries
        )

        # Inspection while rival is BITTER_RIVAL (<-40) -> detects tip-off and adds +25%!
        rival.player_relation = -65
        insp_tipoff = GatehouseEngine.assess_arrival(krag, sim.player, sim.player.inventory, day=5)
        self.assertIsNotNone(insp_tipoff)
        self.assertEqual(insp_tipoff.bitter_rival_tipoff, rival.captain_name)
        p70_tipoff, details_70 = insp_tipoff.calculate_audit_probability(
            CustomsDeclaration.CUSTOMARY_70, cargo_wt, sim.player.mercenaries
        )
        p100_tipoff, _ = insp_tipoff.calculate_audit_probability(
            CustomsDeclaration.FULL_100, cargo_wt, sim.player.mercenaries
        )

        self.assertAlmostEqual(details_70["rival_tipoff_modifier"], 0.25, places=3)
        self.assertAlmostEqual(p70_tipoff - p70_clean, 0.25, places=3)
        self.assertEqual(p100_tipoff, 0.0)

    def test_roadside_caravan_encounters_and_resolutions(self):
        """
        Verify crossing-paths detection (`check_roadside_encounter`), visual axle-sag clues,
        and interactive resolutions (HAIL_GOSSIP, FORCED_MARCH_RACE, JOIN_CONVOY,
        DISTRESS_HELP, DISTRESS_VULTURE).
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        road = sim.world.get_road("road_oakhaven_kraghold")

        # Set player marching Oakhaven -> Kraghold from 0.8d to 1.8d (out of 3.0d)
        sim.player.current_city = None
        sim.player.current_road = road.road_id
        sim.player.target_city = "kraghold"
        sim.player.road_progress_days = 1.8
        sim.player.encountered_rivals_on_road = set()

        # Place rival marching opposite direction Kraghold -> Oakhaven crossing at midpoint!
        rival = sim.caravans[0]
        rival.status = "ACTIVE"
        rival.state = "TRAVELING"
        rival.current_city = None
        rival.origin_city_id = "kraghold"
        rival.target_city = "oakhaven"
        rival.current_road = road.road_id
        rival.prev_road_progress_days = 0.8
        rival.road_progress_days = 1.8
        rival.cargo[Commodity.IRON_ORE.value] = 45.0
        rival.player_relation = 0

        enc = check_roadside_encounter(
            player=sim.player,
            caravans=[rival],
            world=sim.world,
            day=2,
            player_prev_progress=0.8,
        )
        self.assertIsNotNone(enc)
        self.assertEqual(enc.encounter_type, "CROSSING_PATHS")
        self.assertTrue(len(enc.visual_clues) > 15)
        self.assertIn("axles", enc.visual_clues.lower())

        # Duplicate check on same road should return None
        enc_dup = check_roadside_encounter(
            player=sim.player, caravans=[rival], world=sim.world, day=2, player_prev_progress=1.8
        )
        self.assertIsNone(enc_dup)

        # Test HAIL_GOSSIP
        res_gossip = resolve_road_encounter(enc, "HAIL_GOSSIP", sim.player, sim.world, sim.ledger, day=2, rng=random.Random(5))
        self.assertTrue(res_gossip["success"])

        # Test FORCED_MARCH_RACE
        prev_prog = sim.player.road_progress_days
        prev_cond = sim.player.wagon_condition
        resolve_road_encounter(enc, "FORCED_MARCH_RACE", sim.player, sim.world, sim.ledger, day=2, rng=random.Random(5))
        self.assertAlmostEqual(sim.player.road_progress_days, prev_prog + 0.6, places=2)
        self.assertAlmostEqual(sim.player.wagon_condition, prev_cond - 5.0, places=1)

        # Test JOIN_CONVOY
        rel_before = rival.player_relation
        resolve_road_encounter(enc, "JOIN_CONVOY", sim.player, sim.world, sim.ledger, day=2, rng=random.Random(5))
        self.assertGreaterEqual(sim.player.convoy_bonus_guards, rival.guards)
        self.assertEqual(rival.player_relation, rel_before + 10)

        # Test DISTRESS_HELP (sells player Timber at +65% markup, repairs rival, +25 relation)
        rival.status = "STRANDED"
        rival.wagon_condition = 15.0
        rival.gold = 500.0
        sim.player.inventory[Commodity.TIMBER.value] = 6.0
        gold_before = sim.player.gold
        rel_before = rival.player_relation
        res_help = resolve_road_encounter(enc, "DISTRESS_HELP", sim.player, sim.world, sim.ledger, day=3, rng=random.Random(5))
        self.assertTrue(res_help["success"])
        self.assertGreater(sim.player.gold, gold_before)
        self.assertEqual(rival.status, "ACTIVE")
        self.assertEqual(rival.player_relation, rel_before + 25)

        # Test DISTRESS_VULTURE (buys stranded cargo at -40% discount, creates grudge & drops relation)
        rival.status = "STRANDED"
        rival.cargo[Commodity.IRON_ORE.value] = 20.0
        sim.player.gold = 500.0
        sim.player.inventory = {c.value: 0.0 for c in Commodity}
        rel_before = rival.player_relation
        grudges_before = len(rival.grudges)
        res_vult = resolve_road_encounter(enc, "DISTRESS_VULTURE", sim.player, sim.world, sim.ledger, day=4, rng=random.Random(5))
        self.assertTrue(res_vult["success"])
        self.assertGreater(sim.player.inventory[Commodity.IRON_ORE.value], 0.0)
        self.assertEqual(rival.player_relation, rel_before - 35)
        self.assertEqual(len(rival.grudges), grudges_before + 1)

    def test_false_tavern_rumor_and_chronicler_export(self):
        """
        Verify Cutthroat Syndic / Bitter Rival false tavern rumor planting and
        Chronicler JSON export of rival captains, regional standings, and rival events.
        """
        sim = SimulationEngine(seed=42, warmup_days=28)
        oak = sim.world.get_city("oakhaven")

        cutthroat = next(r for r in sim.caravans if r.archetype == RivalArchetype.CUTTHROAT_SYNDIC)
        cutthroat.last_rumor_day = -99

        # Deterministic RNG guaranteed to pass <= 0.35 roll
        class AlwaysLowRng(random.Random):
            def random(self):
                return 0.05

        cutthroat._maybe_plant_false_rumor(oak, day=5, world=sim.world, ledger=sim.ledger, rng=AlwaysLowRng(1))
        self.assertGreaterEqual(len(oak.false_rumors), 1)
        rumor_events = [e for e in sim.ledger.get_all_events() if e.event_type == "FALSE_TAVERN_RUMOR"]
        self.assertEqual(len(rumor_events), 1)

        # Verify Chronicler payload exports rival roster, standings, events, and prompt guidance
        payload = export_chronicle_payload(sim)
        self.assertIn("rival_captains", payload)
        self.assertEqual(len(payload["rival_captains"]), 4)
        self.assertIn("regional_merchant_standings", payload)
        self.assertEqual(len(payload["regional_merchant_standings"]), 5)  # Lawrence + 4 rivals
        self.assertIn("rival_events", payload)
        self.assertGreaterEqual(len(payload["rival_events"]), 1)
        self.assertIn("rival_captains_handling", payload["metadata"]["llm_prompt_instructions"])


if __name__ == "__main__":
    unittest.main()
