"""
Targeted unit tests for the 3 core bug fixes and simulation mechanics:
1. Zero-stock / free purchase prevention (no phantom goods or 0.0 gold purchases).
2. Negative supply shock strictly increases price (price_new > price_old).
3. Partial chain discovery exports all discovered chain steps in unresolved_mysteries.
"""

import unittest
import random
from engine.models import Commodity, CausalEvent
from engine.world import WorldGraph
from engine.economy import EconomyEngine
from engine.player import Player
from engine.ledger import CausalLedger
from engine.mercenaries import (
    Mercenary,
    MercenaryTrait,
    calculate_mercenary_overhead,
    process_daily_mercenary_maintenance,
    generate_city_mercenaries,
)
from engine.crises import (
    RoadCrisis,
    CrisisOption,
    CrisisResolution,
    check_and_generate_road_crisis,
    resolve_road_crisis,
)
from engine.simulation import SimulationEngine
from chronicler_exporter import export_chronicle_payload


class TestEngineFixes(unittest.TestCase):

    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()
        self.player = Player(
            name="Lawrence",
            start_city="oakhaven",
            gold=300.0,
            capacity=50.0,
            world=self.world,
        )

    def test_zero_inventory_buy_rejected(self):
        """
        Fix 1: Attempting to buy a commodity with 0.0 inventory must return False / 0 quantity,
        and never add phantom goods to the player's inventory or log a 0.0 gold transaction.
        """
        oakhaven = self.world.get_city("oakhaven")
        # Artificially set Salt/Spice inventory to 0.0
        oakhaven.inventory[Commodity.SALT_SPICE.value] = 0.0

        initial_gold = self.player.gold
        initial_inventory = self.player.inventory[Commodity.SALT_SPICE.value]

        # Attempt to buy 10 units of Salt/Spice
        success = self.player.buy_goods(
            commodity=Commodity.SALT_SPICE.value,
            quantity=10.0,
            world=self.world,
            ledger=self.ledger,
            day=1,
        )

        # Must be rejected
        self.assertFalse(success)
        self.assertEqual(self.player.gold, initial_gold)
        self.assertEqual(self.player.inventory[Commodity.SALT_SPICE.value], initial_inventory)

        # Direct EconomyEngine check: execute_purchase_from_city must return 0 cost and 0 bought
        cost, old_p, new_p, delta = EconomyEngine.execute_purchase_from_city(
            oakhaven, Commodity.SALT_SPICE.value, 10.0
        )
        self.assertEqual(cost, 0.0)
        self.assertEqual(delta.get("quantity_bought", 0.0), 0.0)
        self.assertEqual(delta.get("error"), "zero_inventory")

    def test_negative_supply_shock_strictly_increases_price(self):
        """
        Fix 2: A negative supply shock (destruction of stock or production drop)
        must guarantee that price_new > price_old.
        """
        oakhaven = self.world.get_city("oakhaven")
        commodity = Commodity.TIMBER.value

        old_price = oakhaven.current_prices[commodity]

        # Apply supply shock: 80 logs swept away, daily production reduced by 10
        old_p, new_p, delta = EconomyEngine.apply_supply_shock(
            city=oakhaven,
            commodity=commodity,
            inventory_loss=80.0,
            production_delta=-10.0,
        )

        self.assertEqual(old_p, old_price)
        self.assertGreater(new_p, old_p, f"Expected new_price ({new_p}) > old_price ({old_p})")
        self.assertGreater(delta[f"{commodity}_price_delta_pct"], 0.0)
        self.assertEqual(oakhaven.current_prices[commodity], new_p)

    def test_partial_chain_discovery_exports_all_discovered_links(self):
        """
        Fix 3: When a causal chain is partially discovered, unresolved_mysteries must:
        - Include all discovered_chain_steps in chronological order up to the highest discovered ancestor.
        - Expose highest_discovered_event_id and highest_discovered_cause.
        - Record accurate hidden_upstream_count (the remaining undiscovered ancestors).
        """
        # Step 1: Root shock (Undiscovered)
        root = self.ledger.record_event(
            day=3,
            location_id="kraghold",
            event_type="ROOT_SHOCK",
            mechanical_delta={"production": -15.0},
            truth_summary="Deepdelve shaft collapse.",
            parent_event_id=None,
            event_id="evt_01_mine",
            discovered_by_player=False,
        )

        # Step 2: Political shift (Discovered)
        step2 = self.ledger.record_event(
            day=6,
            location_id="kraghold",
            event_type="POLITICAL_SHIFT",
            mechanical_delta={"treaty": 1},
            truth_summary="Northern armistice signed.",
            parent_event_id="evt_01_mine",
            event_id="evt_02_truce",
            discovered_by_player=True,
        )

        # Step 3: Demand crash (Discovered)
        step3 = self.ledger.record_event(
            day=9,
            location_id="dunmere",
            event_type="DEMAND_CRASH",
            mechanical_delta={"guards": -200},
            truth_summary="Garrison stood down 200 guards.",
            parent_event_id="evt_02_truce",
            event_id="evt_03_demob",
            discovered_by_player=True,
        )

        # Step 4: Market dump (Discovered)
        step4 = self.ledger.record_event(
            day=14,
            location_id="dunmere",
            event_type="RIVAL_DUMP",
            mechanical_delta={"price_delta": -0.71},
            truth_summary="Alden dumped 55 blades.",
            parent_event_id="evt_03_demob",
            event_id="evt_04_dump",
            discovered_by_player=True,
        )

        mysteries = self.ledger.get_unresolved_mysteries()
        self.assertEqual(len(mysteries), 1)

        mystery = mysteries[0]
        self.assertEqual(mystery["observed_event_id"], "evt_04_dump")
        self.assertEqual(mystery["highest_discovered_event_id"], "evt_02_truce")
        self.assertEqual(mystery["highest_discovered_cause"], "Northern armistice signed.")
        self.assertEqual(mystery["hidden_upstream_count"], 1)

        # Verify discovered_chain_steps has all 3 discovered steps in order
        steps = mystery["discovered_chain_steps"]
        self.assertEqual(len(steps), 3)
        self.assertEqual(steps[0]["event_id"], "evt_02_truce")
        self.assertEqual(steps[1]["event_id"], "evt_03_demob")
        self.assertEqual(steps[2]["event_id"], "evt_04_dump")


class TestPhase2Mechanics(unittest.TestCase):
    """
    Unit tests for Phase 2 interactive features:
    1. Information Asymmetry (Stale Ledger & Tavern Gossip).
    2. Forensic Market Inquiries (Tier 1 & 2 DAG investigations).
    3. Named Mercenaries, Daily Wages, and Payroll Defaults (cargo theft & desertion).
    4. Road Crises and Executive Merchant Decisions.
    5. Simulation Diurnal Telemetry.
    """

    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()
        self.player = Player(
            name="Lawrence",
            start_city="oakhaven",
            gold=250.0,
            capacity=60.0,
            world=self.world,
        )

    def test_stale_ledger_and_tavern_gossip(self):
        """
        Verify distant cities maintain stale market data until updated via tavern gossip or visit.
        """
        # Standing in Oakhaven: local market is live and 0 days old
        oakhaven_data = self.player.known_market_data["oakhaven"]
        self.assertEqual(oakhaven_data["source"], "Personal Visit")
        self.assertEqual(oakhaven_data["last_updated_day"], 1)

        # Distant city (Kraghold) has stale guild registry
        krag_data = self.player.known_market_data["kraghold"]
        self.assertEqual(krag_data["source"], "Merchant Guild Registry (Outdated)")
        self.assertEqual(krag_data["last_updated_day"], 0)
        old_believed_grain = krag_data["prices"][Commodity.GRAIN.value]

        # Shift actual live price in Kraghold
        krag_city = self.world.get_city("kraghold")
        krag_city.inventory[Commodity.GRAIN.value] = 5.0
        live_grain = EconomyEngine.calculate_price(krag_city, Commodity.GRAIN.value)
        krag_city.current_prices[Commodity.GRAIN.value] = live_grain

        # Player's believed price MUST NOT automatically update (Asymmetry preserved)
        self.assertEqual(self.player.known_market_data["kraghold"]["prices"][Commodity.GRAIN.value], old_believed_grain)

        # Tavern Gossip: Buy drinks for 5g on Day 2
        success, summary, gossip = self.player.gather_road_gossip(self.world, day=2, cost=5.0)
        self.assertTrue(success)
        self.assertEqual(self.player.gold, 245.0)
        self.assertIn("Tavern Rumor", [self.player.known_market_data[cid]["source"] for cid in self.world.cities if cid != "oakhaven"])

        # Check journey logging
        last_log = self.player.journey_log[-1]
        self.assertEqual(last_log.action_type, "TAVERN_GOSSIP")

        # Direct visit to Kraghold updates to live prices and Personal Visit
        self.player.update_city_prices_direct(krag_city, day=5)
        self.assertEqual(self.player.known_market_data["kraghold"]["source"], "Personal Visit")
        self.assertEqual(self.player.known_market_data["kraghold"]["last_updated_day"], 5)
        self.assertEqual(self.player.known_market_data["kraghold"]["prices"][Commodity.GRAIN.value], live_grain)

    def test_forensic_market_inquiry(self):
        """
        Verify Tier 1 and Tier 2 forensic market inquiries reveal causal links and log to journey.
        """
        # Create an economic event in Oakhaven
        root = self.ledger.record_event(
            day=1,
            location_id="oakhaven",
            event_type="ROOT_SHOCK",
            mechanical_delta={"production": -10.0},
            truth_summary="King's River flooded sawmill canals.",
            event_id="evt_flood_oak",
            discovered_by_player=False,
        )
        leaf = self.ledger.record_event(
            day=2,
            location_id="oakhaven",
            event_type="PRICE_SPIKE",
            mechanical_delta={"price_delta": 0.45},
            truth_summary="Timber flumes submerged; log sawing halted.",
            parent_event_id="evt_flood_oak",
            event_id="evt_timber_spike_oak",
            discovered_by_player=False,
        )

        initial_gold = self.player.gold
        success, summary, discovered = self.player.forensic_market_inquiry(
            tier=1, world=self.world, ledger=self.ledger, day=2
        )

        self.assertTrue(success)
        self.assertEqual(self.player.gold, initial_gold - 15.0)
        self.assertGreaterEqual(len(discovered), 1)
        self.assertTrue(leaf.discovered_by_player)

        # Check journey log
        last_log = self.player.journey_log[-1]
        self.assertEqual(last_log.action_type, "FORENSIC_INVESTIGATION")
        self.assertEqual(last_log.details["tier"], 1)

    def test_mercenary_overhead_and_daily_deduction(self):
        """
        Verify mercenary daily wage + ration calculation and automatic maintenance deduction.
        """
        # Default starter: Rowan Long-Strider (wage 4.0)
        wages, rations, total = calculate_mercenary_overhead(self.player.mercenaries)
        self.assertEqual(wages, 4.0)
        self.assertEqual(rations, 1.0)
        self.assertEqual(total, 5.0)

        # Hire a second mercenary: Brom the Veteran (wage 8.0)
        brom = Mercenary(
            merc_id="merc_brom",
            name="Brom the Veteran",
            daily_wage=8.0,
            combat_skill=8,
            morale=90,
            trait=MercenaryTrait.VETERAN,
        )
        self.player.mercenaries.append(brom)
        self.assertEqual(self.player.guards, 2)

        wages, rations, total = calculate_mercenary_overhead(self.player.mercenaries)
        self.assertEqual(wages, 12.0)
        self.assertEqual(rations, 2.0)
        self.assertEqual(total, 14.0)

        # Process maintenance on Day 2
        initial_gold = self.player.gold
        paid, msg, incidents = process_daily_mercenary_maintenance(self.player, day=2)
        self.assertTrue(paid)
        self.assertEqual(self.player.gold, initial_gold - 14.0)
        self.assertEqual(len(incidents), 0)

    def test_payroll_default_greedy_theft_and_desertion(self):
        """
        Verify that unpaid wages cause Greedy mercenaries to seize cargo and desert,
        while Stoic retainers endure morale loss.
        """
        self.player.gold = 0.0
        self.player.inventory[Commodity.GRAIN.value] = 5.0

        corin = Mercenary(
            merc_id="merc_greedy",
            name="Corin Quick-Blade",
            daily_wage=6.0,
            combat_skill=6,
            morale=80,
            trait=MercenaryTrait.GREEDY,
        )
        benton = Mercenary(
            merc_id="merc_stoic",
            name="Benton the Stout",
            daily_wage=5.0,
            combat_skill=6,
            morale=80,
            trait=MercenaryTrait.STOIC,
        )
        self.player.mercenaries = [corin, benton]

        paid, summary, incidents = process_daily_mercenary_maintenance(self.player, day=3)
        self.assertFalse(paid)

        # Greedy merc seized 1 Grain and deserted
        self.assertEqual(self.player.inventory[Commodity.GRAIN.value], 4.0)
        self.assertNotIn(corin, self.player.mercenaries)

        # Stoic merc stayed but lost 25 morale
        self.assertIn(benton, self.player.mercenaries)
        self.assertEqual(benton.morale, 55)

        # Journey log should contain PAYROLL_DEFAULT
        last_log = self.player.journey_log[-1]
        self.assertEqual(last_log.action_type, "PAYROLL_DEFAULT")

    def test_road_crisis_shield_wall_with_greedy_hazard(self):
        """
        Verify road crisis option 1 (Shield Wall) triggers hazard pay demand from Greedy retainers.
        """
        road = self.world.get_road("road_oakhaven_kraghold")
        greedy_merc = Mercenary(
            merc_id="merc_greedy_test",
            name="Durnan Gold-Tooth",
            daily_wage=6.0,
            combat_skill=12,
            morale=80,
            trait=MercenaryTrait.GREEDY,
        )
        self.player.mercenaries = [greedy_merc]
        self.player.gold = 100.0

        options = [
            CrisisOption(1, "Order Shield Wall", "Push through", "Demands hazard bonus"),
            CrisisOption(2, "Pay Toll", "Pay bandits", "Costs gold"),
            CrisisOption(3, "Detour", "Take rough road", "Delays travel"),
        ]
        crisis = RoadCrisis(
            crisis_id="test_bandit_crisis",
            crisis_type="BANDIT_TOLL",
            title="Bandit Toll Checkpoint",
            description="Highwaymen block the pass.",
            danger_level=0.5,
            options=options,
            metadata={"demanded_toll": 25.0},
        )

        res = resolve_road_crisis(crisis, option_id=1, player=self.player, road=road, day=4)
        self.assertEqual(res.chosen_option, 1)
        self.assertEqual(res.gold_lost, 15.0)
        self.assertEqual(self.player.gold, 85.0)
        self.assertTrue(any("Greedy mercenaries demanded 15.0g hazard pay" in r for r in res.trait_reactions))

        last_log = self.player.journey_log[-1]
        self.assertEqual(last_log.action_type, "ROAD_CRISIS_DECISION")

    def test_road_crisis_pay_toll_and_detour(self):
        """
        Verify paying bandit tolls and taking detours.
        """
        road = self.world.get_road("road_oakhaven_kraghold")
        vet_merc = Mercenary(
            merc_id="merc_vet_test",
            name="Brom the Veteran",
            daily_wage=8.0,
            combat_skill=8,
            morale=90,
            trait=MercenaryTrait.VETERAN,
        )
        self.player.mercenaries = [vet_merc]
        self.player.gold = 60.0

        crisis = RoadCrisis(
            crisis_id="test_toll_crisis",
            crisis_type="BANDIT_TOLL",
            title="Bandit Toll Checkpoint",
            description="Highwaymen block the pass.",
            danger_level=0.4,
            options=[],
            metadata={"demanded_toll": 30.0},
        )

        # Option 2: Pay Toll
        res_toll = resolve_road_crisis(crisis, option_id=2, player=self.player, road=road, day=4)
        self.assertEqual(res_toll.gold_lost, 30.0)
        self.assertEqual(self.player.gold, 30.0)
        self.assertTrue(any("spat in disgust" in r for r in res_toll.trait_reactions))

        # Option 3: Detour
        res_detour = resolve_road_crisis(crisis, option_id=3, player=self.player, road=road, day=5)
        self.assertEqual(res_detour.travel_delay_days, 2.0)

    def test_road_crisis_jettison_cargo(self):
        """
        Verify Washed Out Mire crisis option 2 (Jettison Cargo) reduces player cargo.
        """
        road = self.world.get_road("road_oakhaven_kraghold")
        self.player.inventory[Commodity.TIMBER.value] = 12.0

        crisis = RoadCrisis(
            crisis_id="test_mire_crisis",
            crisis_type="WASHED_OUT_MIRE",
            title="Washed-Out Culvert",
            description="Deep mud bog.",
            danger_level=0.3,
            options=[],
        )

        res = resolve_road_crisis(crisis, option_id=2, player=self.player, road=road, day=6)
        self.assertEqual(res.cargo_lost.get("Timber"), 5.0)
        self.assertEqual(self.player.inventory[Commodity.TIMBER.value], 7.0)

    def test_simulation_step_one_day_telemetry(self):
        """
        Verify SimulationEngine diurnal step produces structured telemetry and advances simulation.
        """
        sim = SimulationEngine()
        sim.player.start_travel("kraghold", sim.world, day=1)

        telemetry = sim.step_one_day(skip_crisis_check=True)
        self.assertEqual(telemetry["day"], 1)
        self.assertIsNone(telemetry["player_city"])
        self.assertEqual(telemetry["player_road"], "road_oakhaven_kraghold")
        self.assertEqual(sim.current_day, 2)
        # Wages deducted
        self.assertLess(telemetry["player_gold"], 250.0)



class TestHighwayArbitrageAndMercenaryPsychology(unittest.TestCase):
    """
    Unit tests for Phase 2.5 major simulation upgrades:
    1. Highway Arbitrage Equilibrium & Dynamic Market Compression.
    2. High-Danger Road Risk Premium Preservation.
    3. Dwarf Fortress-Style Multi-Trait Generation & Fog of War.
    4. Barkeep Vetting & Dynamic Trait Revelations.
    5. Forager Ration Overhead Discount.
    6. Road Crisis Crucible & Campfire Trait Revelations.
    7. Retainer Roster Exporter Section.
    """

    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()
        self.player = Player(
            name="Lawrence",
            start_city="oakhaven",
            gold=250.0,
            capacity=60.0,
            world=self.world,
        )

    def test_highway_arbitrage_compresses_safe_road_spreads(self):
        """
        Verify that on high-quality, safe highways, background peddlers naturally transfer
        surplus goods from low-priced to high-priced cities, compressing the spread.
        """
        road = self.world.get_road("road_oakhaven_kraghold")
        road.road_quality = 0.95
        road.danger_level = 0.05
        road.traversals_this_month = 6

        oak = self.world.get_city("oakhaven")
        krag = self.world.get_city("kraghold")

        # Initial large spread: Oakhaven has huge grain surplus, Kraghold has extreme scarcity
        oak.inventory[Commodity.GRAIN.value] = 80.0
        oak.target_inventory[Commodity.GRAIN.value] = 30.0
        EconomyEngine.update_all_prices(oak)

        krag.inventory[Commodity.GRAIN.value] = 2.0
        krag.target_inventory[Commodity.GRAIN.value] = 30.0
        EconomyEngine.update_all_prices(krag)

        initial_spread = krag.current_prices[Commodity.GRAIN.value] - oak.current_prices[Commodity.GRAIN.value]
        # Under Fast/Feast peacetime clamping (0.60x - 1.75x), surplus-vs-deficit spread sits ~18g-22g
        self.assertGreater(initial_spread, 15.0)

        initial_oak_stock = oak.inventory[Commodity.GRAIN.value]
        initial_krag_stock = krag.inventory[Commodity.GRAIN.value]

        # Run 10 ticks of highway arbitrage
        for _ in range(10):
            EconomyEngine.simulate_highway_arbitrage(self.world)

        final_spread = krag.current_prices[Commodity.GRAIN.value] - oak.current_prices[Commodity.GRAIN.value]
        # Spread should compress significantly
        self.assertLess(final_spread, initial_spread)
        # Inventory transferred
        self.assertLess(oak.inventory[Commodity.GRAIN.value], initial_oak_stock)
        self.assertGreater(krag.inventory[Commodity.GRAIN.value], initial_krag_stock)

    def test_high_danger_road_preserves_risk_premium(self):
        """
        Verify that roads with high danger suppress background peddlers,
        preserving large price spreads (risk premium).
        """
        road = self.world.get_road("road_oakhaven_dunmere")
        road.road_quality = 0.25
        road.danger_level = 0.85
        road.traversals_this_month = 0

        oak = self.world.get_city("oakhaven")
        dun = self.world.get_city("dunmere")

        oak.inventory[Commodity.TIMBER.value] = 50.0
        EconomyEngine.update_all_prices(oak)
        dun.inventory[Commodity.TIMBER.value] = 3.0
        EconomyEngine.update_all_prices(dun)

        initial_oak_stock = oak.inventory[Commodity.TIMBER.value]
        initial_dun_stock = dun.inventory[Commodity.TIMBER.value]

        # In an isolated world with only the dangerous road
        test_world = WorldGraph()
        test_world.roads = {"road_oakhaven_dunmere": road}

        # Simulate arbitrage - danger >= 0.85 reduces efficiency below 0.08 cutoff
        transfers = EconomyEngine.simulate_highway_arbitrage(test_world)
        self.assertEqual(len(transfers), 0)
        self.assertEqual(oak.inventory[Commodity.TIMBER.value], initial_oak_stock)
        self.assertEqual(dun.inventory[Commodity.TIMBER.value], initial_dun_stock)

    def test_multi_trait_generation_and_fog_of_war(self):
        """
        Verify that generated mercenaries have 3-4 distinct traits, start with
        completely undiscovered traits (fog-of-war), and have procedural first impressions.
        """
        for cid in self.world.cities:
            recruits = generate_city_mercenaries(cid, day=1)
            self.assertGreater(len(recruits), 0)
            for m in recruits:
                self.assertGreaterEqual(len(m.traits), 3)
                self.assertLessEqual(len(m.traits), 4)
                self.assertEqual(len(m.discovered_traits), 0)
                self.assertTrue(bool(m.first_impression))
                self.assertTrue(m.has_trait(m.traits[0]))

    def test_barkeep_vetting_reveals_hidden_trait(self):
        """
        Verify paying 5g to the barkeep discovers exactly 1 hidden trait of a candidate,
        logs the discovery to the journey log, and deducts the fee.
        """
        recruits = generate_city_mercenaries("oakhaven", day=1)
        candidate = recruits[0]
        self.assertEqual(len(candidate.discovered_traits), 0)
        self.player.gold = 50.0

        success, summary, trait = self.player.vet_mercenary_candidate(candidate, day=2, cost=5.0)
        self.assertTrue(success)
        self.assertEqual(self.player.gold, 45.0)
        self.assertEqual(len(candidate.discovered_traits), 1)
        self.assertIn(trait, candidate.traits)
        self.assertIn(trait, candidate.discovered_traits)
        self.assertIn(trait, candidate.revealed_reasons)
        self.assertIn("barkeep", candidate.revealed_reasons[trait].lower())

        # Journey log check
        last_log = self.player.journey_log[-1]
        self.assertEqual(last_log.action_type, "MERCENARY_TRAIT_REVEALED")
        self.assertEqual(last_log.details["candidate"], candidate.name)
        self.assertEqual(last_log.details["trait"], trait)

        # Vetting when not enough gold fails gracefully
        self.player.gold = 2.0
        success2, summary2, trait2 = self.player.vet_mercenary_candidate(candidate, day=2, cost=5.0)
        self.assertFalse(success2)
        self.assertIsNone(trait2)

    def test_forager_overhead_discount(self):
        """
        Verify that retainers with the Forager trait reduce daily caravan ration expenses.
        """
        m_forager = Mercenary(
            merc_id="m_forager",
            name="Rowan Scout",
            daily_wage=4.0,
            combat_skill=5,
            traits=["Forager", "Unflinching", "Oathbound"],
        )
        m_regular = Mercenary(
            merc_id="m_regular",
            name="Benton Guard",
            daily_wage=5.0,
            combat_skill=6,
            traits=["Extortionist", "Gambler", "Heavy Drinker"],
        )

        w1, r1, t1 = calculate_mercenary_overhead([m_regular])
        self.assertEqual(w1, 5.0)
        self.assertEqual(r1, 1.0)
        self.assertEqual(t1, 6.0)

        w2, r2, t2 = calculate_mercenary_overhead([m_forager])
        self.assertEqual(w2, 4.0)
        self.assertEqual(r2, 0.0)  # 1.0 ration - 1.0 forager discount = 0.0
        self.assertEqual(t2, 4.0)

        w3, r3, t3 = calculate_mercenary_overhead([m_forager, m_regular])
        self.assertEqual(w3, 9.0)
        self.assertEqual(r3, 1.0)  # 2 retainers (2.0) - 1 forager (1.0) = 1.0 ration
        self.assertEqual(t3, 10.0)

    def test_crisis_and_campfire_trait_revelation(self):
        """
        Verify that hidden traits are dynamically unmasked during road crises and campfire observations.
        """
        road = self.world.get_road("road_oakhaven_kraghold")
        merc = Mercenary(
            merc_id="m_test_reveal",
            name="Corin Dagger",
            daily_wage=6.0,
            combat_skill=7,
            traits=["Extortionist", "Unflinching", "Superstitious"],
            discovered_traits=set(),
        )
        self.player.mercenaries = [merc]
        self.player.gold = 100.0

        # Check trait is hidden
        self.assertNotIn("Extortionist", merc.discovered_traits)

        # Trigger Shield Wall on Bandit Toll
        crisis = RoadCrisis(
            crisis_id="test_extortion_crisis",
            crisis_type="BANDIT_TOLL",
            title="Bandit Toll Checkpoint",
            description="Bandits hold the road.",
            danger_level=0.5,
            options=[],
        )
        res = resolve_road_crisis(crisis, option_id=1, player=self.player, road=road, day=3)
        self.assertIn("Extortionist", merc.discovered_traits)
        self.assertIn("Extortionist", merc.revealed_reasons)
        self.assertIn("hazard pay", merc.revealed_reasons["Extortionist"].lower())

        # Test campfire observation on road after 4 days
        merc2 = Mercenary(
            merc_id="m_campfire",
            name="Gareth Seeker",
            daily_wage=5.0,
            combat_skill=6,
            traits=["Superstitious", "Mule-Whisperer", "Frugal"],
            discovered_traits=set(),
            days_with_player=3,
        )
        self.player.mercenaries = [merc2]
        self.player.current_road = "road_oakhaven_kraghold"
        self.player.target_city = "kraghold"

        # Ticking day advances days_with_player to 4, triggering campfire observation check
        random.seed(12345)
        self.player.tick_day(self.world, self.ledger, day=4)
        self.assertEqual(merc2.days_with_player, 4)
        self.assertGreater(len(merc2.discovered_traits), 0)
        discovered_t = list(merc2.discovered_traits)[0]
        self.assertIn("Campfire observation", merc2.revealed_reasons[discovered_t])

    def test_chronicler_exporter_retainer_roster(self):
        """
        Verify that export_chronicle_payload includes the new retainer_roster section
        with discovered traits, hidden count, and revelation history.
        """
        sim = SimulationEngine(seed=42)
        starter = sim.player.mercenaries[0]
        starter.reveal_trait(starter.traits[0], "Day 1: Observed sharpening broadhead")

        payload = export_chronicle_payload(sim)
        self.assertIn("retainer_roster", payload)
        self.assertGreater(len(payload["retainer_roster"]), 0)

        ret = payload["retainer_roster"][0]
        self.assertEqual(ret["name"], starter.name)
        self.assertIn("discovered_traits", ret)
        self.assertIn(starter.traits[0], ret["discovered_traits"])
        self.assertIn("hidden_traits_count", ret)
        self.assertEqual(ret["hidden_traits_count"], len(starter.traits) - len(starter.discovered_traits))
        self.assertIn("trait_revelations", ret)
        self.assertTrue(any(starter.traits[0] == rev["trait"] for rev in ret["trait_revelations"]))


class TestAntiArbitrageAndMarketExecution(unittest.TestCase):
    """
    Unit tests for the anti-arbitrage economic fixes:
    1. Same-town buy-and-resell strictly loses money (slippage + 10% brokerage tariff).
    2. Large bulk purchases incur higher execution prices (volume-weighted slippage).
    3. Municipal guild wash-sale / restocking cap restricts local speculation.
    4. Inter-city trade arbitrage across dangerous roads remains highly profitable.
    5. Prioritization of imported cargo sales over local stock.
    """

    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()
        self.player = Player(
            name="Lawrence",
            start_city="dunmere",
            gold=10000.0,
            capacity=120.0,
            world=self.world,
        )

    def test_same_town_arbitrage_strictly_loses_money(self):
        """
        Verify that buying goods in a city and immediately reselling them in the same city
        is mathematically guaranteed to lose money due to execution slippage and the 10% tariff.
        """
        city = self.world.get_city("dunmere")
        city.inventory[Commodity.WEAPONS.value] = 60.0
        EconomyEngine.update_all_prices(city)

        initial_gold = self.player.gold

        # 1. Buy 40 Weapons in Dunmere
        buy_success = self.player.buy_goods(Commodity.WEAPONS.value, 40.0, self.world, self.ledger, day=1)
        self.assertTrue(buy_success)
        bought_qty = self.player.inventory[Commodity.WEAPONS.value]
        self.assertGreater(bought_qty, 0.0)
        gold_after_buy = self.player.gold
        total_cost = initial_gold - gold_after_buy
        self.assertGreater(total_cost, 0.0)

        # 2. Immediately sell all purchased Weapons back to Dunmere
        sell_success = self.player.sell_goods(Commodity.WEAPONS.value, bought_qty, self.world, self.ledger, day=1)
        self.assertTrue(sell_success)
        gold_after_sell = self.player.gold
        total_revenue = gold_after_sell - gold_after_buy

        # Player MUST strictly lose money: total_revenue < total_cost
        self.assertLess(total_revenue, total_cost)
        self.assertLess(gold_after_sell, initial_gold)

        # Verify net loss is at least 9% of total outlay (due to 10% guild spread)
        net_loss = total_cost - total_revenue
        self.assertGreaterEqual(net_loss, total_cost * 0.09)

    def test_execution_slippage_pricing(self):
        """
        Verify that purchasing larger quantities incurs a higher average unit price
        along the supply depletion curve.
        """
        city = self.world.get_city("oakhaven")
        # Start near target equilibrium (150) so bulk depletion travels cleanly up the peacetime curve
        city.inventory[Commodity.TIMBER.value] = 140.0
        EconomyEngine.update_all_prices(city)

        cost_small, unit_p_small = EconomyEngine.get_estimated_purchase_cost(city, Commodity.TIMBER.value, 5.0)
        cost_bulk, unit_p_bulk = EconomyEngine.get_estimated_purchase_cost(city, Commodity.TIMBER.value, 40.0)

        self.assertGreater(unit_p_bulk, unit_p_small)
        self.assertGreater(cost_bulk, cost_small * 7.0)

    def test_local_wash_sale_restocking_cap(self):
        """
        Verify that if cargo is bought locally and the city experiences a price spike
        while the player is still in town, the guild caps the return price at <= 90% of purchase price.
        """
        city = self.world.get_city("oakhaven")
        self.player.current_city = "oakhaven"
        self.player.gold = 1000.0

        # Buy 10 Grain
        self.player.buy_goods(Commodity.GRAIN.value, 10.0, self.world, self.ledger, day=1)
        purchased_info = self.player.local_visit_purchases[Commodity.GRAIN.value]
        avg_cost_paid = purchased_info["total_cost"] / purchased_info["quantity"]

        # Simulate massive external shock spiking Grain price in Oakhaven (e.g. 120g)
        city.current_prices[Commodity.GRAIN.value] = 120.0

        # Try to resell Grain in Oakhaven without having left town
        gold_before_sell = self.player.gold
        self.player.sell_goods(Commodity.GRAIN.value, 10.0, self.world, self.ledger, day=2)
        revenue = self.player.gold - gold_before_sell
        unit_received = revenue / 10.0

        # Unit received must NOT exceed 90% of avg_cost_paid despite the 120.0g market price
        max_allowed = round(avg_cost_paid * 0.90, 2)
        self.assertLessEqual(unit_received, max_allowed + 0.05)

    def test_inter_city_arbitrage_profitable(self):
        """
        Verify that authentic inter-city trade (buying low in production hub, hauling over
        roads, and selling high in demand hub) remains highly profitable.
        """
        oak = self.world.get_city("oakhaven")
        krag = self.world.get_city("kraghold")

        # Oakhaven has surplus Grain, Kraghold has deficit
        oak.inventory[Commodity.GRAIN.value] = 80.0
        EconomyEngine.update_all_prices(oak)
        krag.inventory[Commodity.GRAIN.value] = 5.0
        EconomyEngine.update_all_prices(krag)

        self.player.current_city = "oakhaven"
        self.player.gold = 500.0
        self.player.inventory[Commodity.GRAIN.value] = 0.0

        # 1. Buy 30 Grain in Oakhaven
        initial_gold = self.player.gold
        self.player.buy_goods(Commodity.GRAIN.value, 30.0, self.world, self.ledger, day=1)
        gold_after_buy = self.player.gold

        # 2. Depart Oakhaven (start travel to Kraghold)
        self.player.start_travel("kraghold", self.world, day=1)
        # Verify local warehouse tracking was cleared upon departure
        self.assertEqual(len(self.player.local_visit_purchases), 0)

        # 3. Arrive in Kraghold
        self.player.current_road = None
        self.player.current_city = "kraghold"

        # 4. Sell 30 Grain in Kraghold
        self.player.sell_goods(Commodity.GRAIN.value, 30.0, self.world, self.ledger, day=4)
        final_gold = self.player.gold

        # Inter-city trade MUST remain authentically profitable (even under realistic peacetime clamps)
        profit = final_gold - initial_gold
        self.assertGreater(profit, 120.0)

    def test_imported_cargo_not_capped_by_subsequent_local_purchase(self):
        """
        Verify that if a merchant brings imported cargo from City A to City B,
        and also buys some local stock in City B, selling up to the imported amount
        sells at market clearing price without being capped by the local purchase rule.
        """
        krag = self.world.get_city("kraghold")
        krag.inventory[Commodity.GRAIN.value] = 20.0
        EconomyEngine.update_all_prices(krag)

        # Player arrives in Kraghold with 10 imported Grain
        self.player.current_city = "kraghold"
        self.player.inventory[Commodity.GRAIN.value] = 10.0
        self.player.local_visit_purchases.clear()

        # Buy 2 more Grain locally in Kraghold
        self.player.buy_goods(Commodity.GRAIN.value, 2.0, self.world, self.ledger, day=1)
        self.assertEqual(self.player.inventory[Commodity.GRAIN.value], 12.0)
        self.assertIn(Commodity.GRAIN.value, self.player.local_visit_purchases)

        # Sell 10 Grain (the imported quantity)
        gold_before = self.player.gold
        self.player.sell_goods(Commodity.GRAIN.value, 10.0, self.world, self.ledger, day=1)
        revenue = self.player.gold - gold_before
        avg_sale_unit = revenue / 10.0

        # Should be sold at normal market bid (> 20g in Kraghold)
        self.assertGreater(avg_sale_unit, 20.0)
        # Local purchase tracking of 2 units should still remain untouched!
        self.assertIn(Commodity.GRAIN.value, self.player.local_visit_purchases)
        self.assertEqual(self.player.local_visit_purchases[Commodity.GRAIN.value]["quantity"], 2.0)


class TestDominoEngineEmergence(unittest.TestCase):
    """
    Unit test for Phase 3 emergent Domino Engine causal chain formation.
    Verifies that injecting a single Root Shock triggers downstream consequence rules
    organically over 20 simulation days without any scripted callbacks, producing an
    unbroken 3+ link causal provenance DAG.
    """

    def test_emergent_multi_step_domino_chain(self):
        sim = SimulationEngine(seed=42)
        # Suppress random procedural root shocks during this targeted test
        sim.domino_engine.next_shock_day = 999

        # Inject single Root Shock: Timber crisis in Kraghold
        krag = sim.world.get_city("kraghold")
        krag.inventory[Commodity.TIMBER.value] = 0.0
        krag.current_production[Commodity.TIMBER.value] = 0.0
        krag.inventory[Commodity.IRON_ORE.value] = 3.0
        krag.current_consumption[Commodity.IRON_ORE.value] = 6.0

        root_evt = sim.ledger.record_event(
            day=1,
            location_id="kraghold",
            event_type="ROOT_SHOCK",
            mechanical_delta={"inventory_timber": 0.0},
            truth_summary="Severe shortage of shoring timbers halted shaft bracing in Kraghold.",
            parent_event_id=None,
            event_id="evt_root_timber_crisis",
        )
        krag.set_cause("inventory.Timber", root_evt.event_id)

        # Dunmere also primed for downstream military stress
        dunmere = sim.world.get_city("dunmere")
        dunmere.inventory[Commodity.WEAPONS.value] = 4.0
        dunmere.wealth = 90.0

        # Step simulation forward for 20 days WITHOUT any scripted callbacks
        for _ in range(20):
            sim.step_one_day(skip_crisis_check=True)

        # Check ledger events: should have at least MINE_OUTPUT_HALVED and FORGE_SHUTDOWN
        all_events = sim.ledger.get_all_events()
        event_types = [e.event_type for e in all_events]

        self.assertIn("ROOT_SHOCK", event_types)
        self.assertIn("MINE_OUTPUT_HALVED", event_types)
        self.assertIn("FORGE_SHUTDOWN", event_types)

        # Find the leaf forge shutdown event
        forge_evt = next(e for e in all_events if e.event_type == "FORGE_SHUTDOWN")

        # Trace provenance back to root
        chain = sim.ledger.trace_provenance(forge_evt.event_id)
        # Verify chain has at least 3 links: Root Shock -> Mine Halved -> Forge Shutdown
        self.assertGreaterEqual(len(chain), 3)
        self.assertEqual(chain[0].event_id, "evt_root_timber_crisis")
        self.assertEqual(chain[0].event_type, "ROOT_SHOCK")
        self.assertEqual(chain[1].event_type, "MINE_OUTPUT_HALVED")
        self.assertEqual(chain[2].event_type, "FORGE_SHUTDOWN")

        # Verify strict DAG link integrity
        for i in range(1, len(chain)):
            self.assertEqual(chain[i].parent_event_id, chain[i - 1].event_id)


class TestPhase4WorldExpansion(unittest.TestCase):
    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()

    def test_canonical_cities_initial_state(self):
        from engine.models import SettlementTier, CivicTrait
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

    def test_frontier_discovery_and_settlement_lifecycle(self):
        from engine.models import SettlementTier
        sim = SimulationEngine()
        new_city, new_road = sim.world.discover_frontier_city("oakhaven", "lead_sylvan_glade", sim.ledger, day=1)
        self.assertEqual(new_city.tier, SettlementTier.OUTPOST)
        self.assertEqual(new_city.population, 250)
        self.assertIn(new_city.city_id, sim.world.cities)
        self.assertIn(new_road.road_id, sim.world.roads)

        # Starvation collapse check with 15-day grace period
        new_city.inventory[Commodity.GRAIN.value] = 0.0
        new_city.population = 40
        # On day 5 (within 15-day grace period ending day 16), settlement cannot collapse
        sim.world.tick_settlement_lifecycle(sim.ledger, day=5)
        self.assertEqual(new_city.tier, SettlementTier.OUTPOST)

        # After grace period expires on day 16 (16 >= 1 + 15), collapse triggers
        sim.world.tick_settlement_lifecycle(sim.ledger, day=16)
        self.assertEqual(new_city.tier, SettlementTier.ABANDONED_RUIN)


if __name__ == "__main__":
    unittest.main()

