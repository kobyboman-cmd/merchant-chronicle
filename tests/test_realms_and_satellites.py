"""
Unit tests for Sovereign Realms, Fortified BORDER_GATE Papers-Please Checkpoints,
Variable Realm Size & Wealth Generation, Tereo-Style Subordinate Villages & Debt Treaties,
Rural Processing Facilities (Watermill, Charcoal Bloomery, Sawpit),
15-Day Municipal Tax-Farming Leases, and Parchment Map rendering.
"""

from __future__ import annotations
import os
import random
import tempfile
import unittest

from engine.models import (
    Commodity,
    SettlementTier,
    RealmEthos,
    RealmSize,
    RealmWealth,
    SubordinateRelation,
    RuralFacilityType,
    get_commodity_weight,
)
from engine.world import WorldGraph
from engine.ledger import CausalLedger
from engine.player import Player
from engine.economy import EconomyEngine
from engine.gatehouse import GatehouseEngine
from engine.domino_engine import DominoEngine
from engine.procgen import ProceduralRealmFactory, ProceduralRuralFactory
from engine.simulation import SimulationEngine
from engine.cartographer import render_parchment_map, render_ascii_itinerary_map


class TestRealmsAndSatellites(unittest.TestCase):
    """Comprehensive verification of Countries, Border Gates, Satellites, Mills, and Tax-Farming."""

    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()
        self.player = Player(start_city="oakhaven", gold=1200.0, capacity=100.0, world=self.world)
        self.domino = DominoEngine(self.world, self.ledger, seed=42)

    # ------------------------------------------------------------------
    # 1. Countries & Fortified BORDER_GATE Papers-Please Crossing
    # ------------------------------------------------------------------

    def test_starting_home_realm_known_and_foreign_realms_ungenerated(self):
        """Home Realm hubs + border gates start known; Foreign Realms remain ungenerated until crossed."""
        home_realm = self.world.get_realm(self.world.home_realm_id)
        self.assertIsNotNone(home_realm)
        self.assertTrue(home_realm.is_home_realm)
        self.assertTrue(home_realm.is_generated)
        self.assertTrue(home_realm.is_discovered)

        # Home realm hubs and border gates are immediately known on the merchant's map
        for cid in ("oakhaven", "kraghold", "dunmere", "vaelis", "gate_high_march", "gate_river_chain"):
            self.assertIn(cid, self.player.knowledge.map_nodes)
            self.assertTrue(self.player.knowledge.map_nodes[cid].discovered)

        # Foreign realms exist only as metadata stubs with 0 generated cities
        kaelen = self.world.get_realm("realm_kaelen")
        vaelor = self.world.get_realm("realm_vaelor")
        self.assertIsNotNone(kaelen)
        self.assertIsNotNone(vaelor)
        self.assertFalse(kaelen.is_generated)
        self.assertFalse(vaelor.is_generated)
        self.assertEqual(len(kaelen.city_ids), 0)
        self.assertEqual(len(vaelor.city_ids), 0)
        self.assertEqual(len(self.world.cities), 6)

    def test_border_tavern_intel_without_generating_realm(self):
        """Border Inn foreign carter intelligence reveals rules & shortages without generating foreign towns."""
        gate = self.world.get_city("gate_high_march")
        kaelen = self.world.get_realm("realm_kaelen")
        self.player.current_city = gate.city_id

        ok, msg, intel = GatehouseEngine.gather_border_tavern_intel(
            gate, self.world, self.player, day=2, cost=5.0
        )
        self.assertTrue(ok)
        self.assertEqual(intel["realm_name"], kaelen.name)
        self.assertEqual(intel["ethos"], RealmEthos.MARTIAL_LAW.value)
        self.assertIn(Commodity.WEAPONS.value, intel["contraband_goods"])
        self.assertTrue(kaelen.border_intel_discovered)
        # Foreign country MUST still be ungenerated!
        self.assertFalse(kaelen.is_generated)
        self.assertEqual(len(kaelen.city_ids), 0)
        self.assertTrue(self.player.knowledge.map_foreign_realms["realm_kaelen"]["intel_discovered"])

    def test_border_crossing_papers_please_and_realm_unveiling(self):
        """Foreign realm remains ungenerated until Salvus Conductus + contraband checks pass, then unveils highways."""
        gate = self.world.get_city("gate_high_march")
        kaelen = self.world.get_realm("realm_kaelen")
        self.player.current_city = gate.city_id

        # 1. Missing Visa -> rejected, realm stays ungenerated
        insp1 = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=3)
        res1 = insp1.resolve_legal_crossing(self.player, gate, self.world, self.ledger, day=3)
        self.assertFalse(res1["success"])
        self.assertIn("MISSING_VISA", res1["reasons"])
        self.assertFalse(kaelen.is_generated)

        # 2. Buy 25-day Salvus Conductus at Border Warden's Office, but carry banned Weapons -> rejected!
        ok_visa, _, visa = self.player.purchase_salvus_conductus("realm_kaelen", self.world, self.ledger, day=3)
        self.assertTrue(ok_visa)
        self.assertEqual(visa.expiry_day, 28)
        self.player.inventory[Commodity.WEAPONS.value] = 5.0

        insp2 = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=3)
        res2 = insp2.resolve_legal_crossing(self.player, gate, self.world, self.ledger, day=3)
        self.assertFalse(res2["success"])
        self.assertIn("CONTRABAND_DETECTED", res2["reasons"])
        self.assertFalse(kaelen.is_generated)

        # 3. Offload Weapons -> pass inspection -> Foreign Realm dynamically generates & unveils!
        self.player.inventory[Commodity.WEAPONS.value] = 0.0
        insp3 = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=3)
        res3 = insp3.resolve_legal_crossing(self.player, gate, self.world, self.ledger, day=3)
        self.assertTrue(res3["success"])
        self.assertTrue(res3["newly_generated"])
        self.assertTrue(kaelen.is_generated)
        self.assertTrue(kaelen.is_discovered)
        self.assertGreaterEqual(len(kaelen.city_ids), 3)  # Duchy -> 3-4 towns

        # Main highway network of newly entered realm is immediately unveiled on PlayerKnowledge!
        for cid in kaelen.city_ids:
            self.assertIn(cid, self.player.knowledge.map_nodes)
            self.assertTrue(self.player.knowledge.map_nodes[cid].discovered)
        self.assertIn(res3["border_road"].road_id, self.player.knowledge.map_roads)

        # Ledger recorded FOREIGN_REALM_ENTERED & BORDER_CROSSING_CLEARED
        evt_types = {e.event_type for e in self.ledger.events}
        self.assertIn("FOREIGN_REALM_ENTERED", evt_types)
        self.assertIn("BORDER_CROSSING_CLEARED", evt_types)

    def test_xenophobic_realm_surety_and_refundable_cash_bond(self):
        """Xenophobic realms require Guild Letter of Surety or refundable cash bond, refunded on clean exit."""
        gate = self.world.get_city("gate_river_chain")
        vaelor = self.world.get_realm("realm_vaelor")
        self.player.current_city = gate.city_id
        # Strip starter guild standing so player is truly an Outsider
        self.player.guild_standing.clear()
        self.player.guild_surety_letters.clear()

        # Purchase valid visa, no guild standing -> fails with MISSING_SURETY
        ok_v, _, _ = self.player.purchase_salvus_conductus("realm_vaelor", self.world, self.ledger, day=4)
        self.assertTrue(ok_v)
        insp = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=4)
        res_fail = insp.resolve_legal_crossing(self.player, gate, self.world, self.ledger, day=4, post_cash_bond=False)
        self.assertFalse(res_fail["success"])
        self.assertIn("MISSING_SURETY", res_fail["reasons"])
        self.assertFalse(vaelor.is_generated)

        # Post refundable cash bond -> passes and generates Opulent Grand Kingdom (5-6 towns)!
        gold_before_bond = self.player.gold
        res_ok = insp.resolve_legal_crossing(self.player, gate, self.world, self.ledger, day=4, post_cash_bond=True)
        self.assertTrue(res_ok["success"])
        self.assertGreater(res_ok["bond_posted"], 0.0)
        self.assertAlmostEqual(self.player.gold, gold_before_bond - res_ok["bond_posted"], places=1)
        self.assertTrue(vaelor.is_generated)
        self.assertGreaterEqual(len(vaelor.city_ids), 5)  # Grand Kingdom -> 5-6 towns

        # Clean exit back through border gate refunds the posted cash bond!
        gold_before_refund = self.player.gold
        refunded = GatehouseEngine.refund_surety_bond_on_exit(gate, self.world, self.player, day=10)
        self.assertAlmostEqual(refunded, res_ok["bond_posted"], places=1)
        self.assertAlmostEqual(self.player.gold, gold_before_refund + res_ok["bond_posted"], places=1)

        # Also verify obtaining a Guild Letter of Surety (Standing >= 1) clears inspection WITHOUT a cash bond!
        first_gid = next(iter(self.world.guilds.keys()))
        self.player.guild_standing[first_gid] = 1
        ok_s, _ = self.player.obtain_guild_surety_letter(first_gid, day=10)
        self.assertTrue(ok_s)
        insp_surety = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=10)
        is_clear, issues = insp_surety.is_legally_clear(willing_to_post_bond=False)
        self.assertTrue(is_clear, f"Expected Guild Surety to clear inspection, got issues: {issues}")

    def test_expired_salvus_conductus_penalties_at_border_and_city_gates(self):
        """Traveling on an expired Salvus Conductus triggers fines & detention at border and foreign city gates."""
        gate = self.world.get_city("gate_high_march")
        self.player.current_city = gate.city_id

        # Buy visa on Day 1 -> expires Day 26
        ok, _, visa = self.player.purchase_salvus_conductus("realm_kaelen", self.world, self.ledger, day=1)
        self.assertTrue(ok)
        self.assertEqual(visa.expiry_day, 26)

        # Cross legally on Day 2
        insp_ok = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=2)
        res_ok = insp_ok.resolve_legal_crossing(self.player, gate, self.world, self.ledger, day=2)
        self.assertTrue(res_ok["success"])
        foreign_town = res_ok["gateway_city"]

        # Present expired pass at border on Day 30 -> fined & barred!
        gold_before = self.player.gold
        insp_exp = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=30)
        self.assertEqual(insp_exp.visa_status, "EXPIRED")
        res_exp = insp_exp.resolve_legal_crossing(self.player, gate, self.world, self.ledger, day=30)
        self.assertFalse(res_exp["success"])
        self.assertIn("EXPIRED_VISA", res_exp["reasons"])
        self.assertLess(self.player.gold, gold_before)

        # Arrive at foreign city gate on Day 30 with EMPTY wagon -> still fined for expired Salvus Conductus!
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        gate_insp = GatehouseEngine.assess_arrival(foreign_town, self.player, self.player.inventory, day=30)
        self.assertIsNotNone(gate_insp)
        self.assertTrue(gate_insp.expired_visa)
        gold_before_city = self.player.gold
        pen = gate_insp.resolve_expired_visa_penalty(self.player, foreign_town, self.ledger, day=30)
        self.assertTrue(pen["penalized"])
        self.assertLess(self.player.gold, gold_before_city)
        self.assertTrue(any(e.event_type == "EXPIRED_VISA_PENALTY" for e in self.ledger.events))

    def test_forged_manifest_smuggler_border_run(self):
        """Forged Manifest smuggler run handles both caught (confiscation + fine + hostile) and success."""
        gate = self.world.get_city("gate_high_march")
        self.player.current_city = gate.city_id
        self.player.inventory[Commodity.WEAPONS.value] = 6.0

        insp = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=3)
        # Force caught roll (0.01 < risk)
        class _LowRng:
            def random(self):
                return 0.01
        res_caught = insp.resolve_forged_manifest_run(
            self.player, gate, self.world, self.ledger, day=3, rng=_LowRng()
        )
        self.assertFalse(res_caught["success"])
        self.assertTrue(res_caught["caught"])
        self.assertEqual(self.player.inventory[Commodity.WEAPONS.value], 0.0)
        self.assertLess(self.player.get_realm_standing("realm_kaelen"), 0)
        self.assertFalse(self.world.get_realm("realm_kaelen").is_generated)

        # Force success roll (0.99 >= risk)
        class _HighRng:
            def random(self):
                return 0.99
        cond_before = self.player.wagon_condition
        res_pass = insp.resolve_forged_manifest_run(
            self.player, gate, self.world, self.ledger, day=4, rng=_HighRng()
        )
        self.assertTrue(res_pass["success"])
        self.assertFalse(res_pass["caught"])
        self.assertLess(self.player.wagon_condition, cond_before)
        self.assertTrue(self.world.get_realm("realm_kaelen").is_generated)

    def test_variable_realm_size_and_wealth_generation(self):
        """Verify Petty March (2 towns), Duchy (3-4), Grand Kingdom (5-6) and Impoverished vs Opulent wealth tiers."""
        home = self.world.get_realm(self.world.home_realm_id)

        # 1. Petty March + Impoverished
        stub_small_poor = ProceduralRealmFactory.create_foreign_realm_stub(
            anchor_x=-4.0, anchor_y=-2.0, direction="West", seed=101,
            forced_size=RealmSize.PETTY_MARCH, forced_wealth=RealmWealth.IMPOVERISHED,
            forced_name="The Bleak March",
        )
        self.world.realms[stub_small_poor.realm_id] = stub_small_poor
        gate_sp = ProceduralRealmFactory.create_border_gate_node(
            "gate_test_sp", "Test West Gate", -2.0, -2.0, home, stub_small_poor, "West", seed=101
        )
        self.world.cities[gate_sp.city_id] = gate_sp
        _, _, _, cities_sp, _ = self.world.generate_foreign_realm(gate_sp.city_id, ledger=self.ledger, day=5)
        self.assertEqual(len(cities_sp), 2)
        avg_wealth_poor = sum(c.wealth for c in cities_sp) / len(cities_sp)

        # 2. Grand Kingdom + Opulent
        stub_large_rich = ProceduralRealmFactory.create_foreign_realm_stub(
            anchor_x=8.0, anchor_y=6.0, direction="East", seed=202,
            forced_size=RealmSize.GRAND_KINGDOM, forced_wealth=RealmWealth.OPULENT,
            forced_name="The Golden Empire",
        )
        self.world.realms[stub_large_rich.realm_id] = stub_large_rich
        gate_lr = ProceduralRealmFactory.create_border_gate_node(
            "gate_test_lr", "Test East Gate", 6.0, 6.0, home, stub_large_rich, "East", seed=202
        )
        self.world.cities[gate_lr.city_id] = gate_lr
        _, _, _, cities_lr, _ = self.world.generate_foreign_realm(gate_lr.city_id, ledger=self.ledger, day=5)
        self.assertIn(len(cities_lr), (5, 6))
        avg_wealth_rich = sum(c.wealth for c in cities_lr) / len(cities_lr)

        # Opulent Grand Kingdom must have significantly higher treasuries and higher visa cost than Impoverished Petty March
        self.assertGreater(avg_wealth_rich, avg_wealth_poor * 1.8)
        self.assertGreater(stub_large_rich.entry_visa_cost, stub_small_poor.entry_visa_cost)

    # ------------------------------------------------------------------
    # 2. Tereo-Style Subordinate Villages & Debt Treaties
    # ------------------------------------------------------------------

    def test_debt_bound_satellite_hard_coin_discount_and_monopoly_resistance(self):
        """Cash purchases in a DEBT_BOUND_SATELLITE get 35%-50% discount and trigger VILLAGE_RESISTS_TOWN_MONOPOLY at >=300g."""
        oakhaven = self.world.get_city("oakhaven")
        # Scout Tereo Brook (lead_tereo_mill) -> Debt-Bound Satellite Village with Watermill
        village, spur = self.world.discover_frontier_city("oakhaven", "lead_tereo_mill", self.ledger, day=2)
        self.assertEqual(village.tier, SettlementTier.VILLAGE)
        self.assertEqual(village.parent_town_id, "oakhaven")
        self.assertEqual(village.subordinate_relation, SubordinateRelation.DEBT_BOUND_SATELLITE)
        self.assertEqual(village.facility_type, RuralFacilityType.WATERMILL)
        self.assertTrue(spur.is_rural_spur)
        self.assertEqual(len(village.uncharted_leads), 0)

        # Verify 35%-50% Hard-Coin Discount
        disc = EconomyEngine.get_hard_coin_discount(village, Commodity.GRAIN.value, paid_in_hard_coin=True)
        self.assertGreaterEqual(disc, 0.35)
        self.assertLessEqual(disc, 0.50)

        # Compare undiscounted vs hard-coin purchase cost
        cost_no_cash, _ = EconomyEngine.get_estimated_purchase_cost(village, Commodity.GRAIN.value, 10.0, paid_in_hard_coin=False)
        cost_cash, _ = EconomyEngine.get_estimated_purchase_cost(village, Commodity.GRAIN.value, 10.0, paid_in_hard_coin=True)
        self.assertAlmostEqual(cost_cash, cost_no_cash * (1.0 - disc), delta=1.5)

        # Record parent town's initial Grain price & stock before emancipating village
        oak_grain_price_before = oakhaven.current_prices[Commodity.GRAIN.value]
        oak_grain_stock_before = oakhaven.inventory[Commodity.GRAIN.value]

        # Inject >= 300g of hard gold coin by buying raw goods in the village
        self.player.current_city = village.city_id
        self.player.capacity = 500.0
        self.player.gold = 2000.0
        village.inventory[Commodity.IRON_ORE.value] = 120.0
        village.inventory[Commodity.GRAIN.value] = 200.0
        EconomyEngine.update_all_prices(village)

        # Buy Iron Ore + Grain until cash_injected >= 300g
        ok = self.player.buy_goods(Commodity.IRON_ORE.value, 35.0, self.world, self.ledger, day=3)
        self.assertTrue(ok)
        if village.cash_injected_by_player < 300.0:
            self.player.buy_goods(Commodity.GRAIN.value, 40.0, self.world, self.ledger, day=3)

        self.assertGreaterEqual(village.cash_injected_by_player, 300.0)
        self.assertEqual(village.subordinate_relation, SubordinateRelation.EMANCIPATED)

        # Verify VILLAGE_RESISTS_TOWN_MONOPOLY fired in CausalLedger
        resist_evts = [e for e in self.ledger.events if e.event_type == "VILLAGE_RESISTS_TOWN_MONOPOLY"]
        self.assertEqual(len(resist_evts), 1)
        # Parent town suffered raw commodity spike & merchants became angry at player!
        self.assertLess(oakhaven.inventory[Commodity.GRAIN.value], oak_grain_stock_before)
        self.assertGreater(oakhaven.current_prices[Commodity.GRAIN.value], oak_grain_price_before)
        self.assertGreater(oakhaven.merchant_angered_until_day, 3)

        # Hard-coin discount no longer applies once village is Emancipated
        self.assertEqual(EconomyEngine.get_hard_coin_discount(village, Commodity.GRAIN.value, paid_in_hard_coin=True), 0.0)

    def test_fixed_treaty_village_stability_and_domino_invalidation(self):
        """FIXED_TREATY_VILLAGE locks staple prices until a parent-town Domino shock invalidates the treaty."""
        kraghold = self.world.get_city("kraghold")
        village, _ = self.world.discover_frontier_city("kraghold", "lead_enberch_vale", self.ledger, day=2)
        self.assertEqual(village.subordinate_relation, SubordinateRelation.FIXED_TREATY_VILLAGE)
        self.assertIn(Commodity.GRAIN.value, village.fixed_treaty_prices)

        locked_grain = village.fixed_treaty_prices[Commodity.GRAIN.value]
        # Slash inventory dramatically — fixed treaty keeps price immune to panic!
        village.inventory[Commodity.GRAIN.value] = 5.0
        EconomyEngine.update_all_prices(village)
        self.assertAlmostEqual(village.current_prices[Commodity.GRAIN.value], locked_grain, places=1)

        # Trigger a Domino shock on parent town Kraghold -> RULE_FIXED_TREATY_INVALIDATION breaks the treaty!
        self.ledger.record_event(
            day=5,
            parent_event_id=None,
            location_id="kraghold",
            event_type="ROOT_SHOCK",
            mechanical_delta={"commodity": "Grain", "shock": "famine"},
            truth_summary="Famine & riots swept Kraghold!",
            discovered_by_player=True,
            actors_involved=["Kraghold"],
        )
        new_events = self.domino.tick_day(day=5)
        inv_events = [e for e in new_events if e.event_type == "TREATY_PACT_INVALIDATED"]
        self.assertEqual(len(inv_events), 1)
        self.assertFalse(village.treaty_active)
        # Prices are no longer frozen and immediately surge due to low inventory!
        self.assertGreater(village.current_prices[Commodity.GRAIN.value], locked_grain * 1.2)

    # ------------------------------------------------------------------
    # 3. Rural Processing Facilities (Watermill, Charcoal Bloomery, Sawpit)
    # ------------------------------------------------------------------

    def test_rural_processing_facilities_weight_value_and_metropolis_tax(self):
        """WATERMILL, CHARCOAL_BLOOMERY, SAWPIT reduce wagon weight and boost urban resale value; Metropolis charges 3x tax."""
        oakhaven = self.world.get_city("oakhaven")
        vaelis = self.world.get_city("vaelis")
        mill_village, _ = self.world.discover_frontier_city("oakhaven", "lead_tereo_mill", self.ledger, day=2)
        bloom_outpost, _ = self.world.discover_frontier_city("kraghold", "lead_deep_delve", self.ledger, day=2)
        saw_outpost, _ = self.world.discover_frontier_city("oakhaven", "lead_sylvan_glade", self.ledger, day=2)

        self.assertEqual(mill_village.facility_type, RuralFacilityType.WATERMILL)
        self.assertEqual(bloom_outpost.facility_type, RuralFacilityType.CHARCOAL_BLOOMERY)
        self.assertEqual(saw_outpost.facility_type, RuralFacilityType.SAWPIT)

        # 1. WATERMILL: 20 Grain (20.0 stone) -> 20 Fine Flour (15.0 stone, -25% weight)
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.GRAIN.value] = 20.0
        self.player.current_city = mill_village.city_id
        rural_fee, rural_taxed = EconomyEngine.calculate_refining_fee(mill_village)
        self.assertFalse(rural_taxed)
        self.assertGreaterEqual(rural_fee, 3.0)
        self.assertLessEqual(rural_fee, 8.0)

        ok, _, det = self.player.refine_cargo_at_facility(mill_village, 20.0, self.world, self.ledger, day=3)
        self.assertTrue(ok)
        self.assertEqual(self.player.inventory[Commodity.GRAIN.value], 0.0)
        self.assertEqual(self.player.inventory[Commodity.FINE_FLOUR.value], 20.0)
        self.assertAlmostEqual(self.player.get_inventory_weight(), 15.0, places=2)
        self.assertAlmostEqual(det["weight_saved"], 5.0, places=2)

        # Fine Flour sells for ~1.6x Grain value in TOWN / METROPOLIS markets!
        EconomyEngine.update_all_prices(oakhaven)
        EconomyEngine.update_all_prices(vaelis)
        self.assertGreaterEqual(
            oakhaven.current_prices[Commodity.FINE_FLOUR.value],
            oakhaven.current_prices[Commodity.GRAIN.value] * 1.55,
        )
        self.assertGreaterEqual(
            vaelis.current_prices[Commodity.FINE_FLOUR.value],
            vaelis.current_prices[Commodity.GRAIN.value] * 1.55,
        )

        # 2. CHARCOAL_BLOOMERY: 10 Iron Ore + 2 Timber -> 10 Wrought Iron Bars (6.5 stone, -35% vs raw Iron Ore)
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.IRON_ORE.value] = 10.0
        self.player.inventory[Commodity.TIMBER.value] = 2.0
        ok_b, _, _ = self.player.refine_cargo_at_facility(bloom_outpost, 10.0, self.world, self.ledger, day=4)
        self.assertTrue(ok_b)
        self.assertEqual(self.player.inventory[Commodity.WROUGHT_IRON.value], 10.0)
        self.assertEqual(self.player.inventory[Commodity.TIMBER.value], 0.0)
        self.assertAlmostEqual(self.player.get_inventory_weight(), 6.5, places=2)
        self.assertGreater(
            vaelis.current_prices[Commodity.WROUGHT_IRON.value],
            vaelis.current_prices[Commodity.IRON_ORE.value] * 1.75,
        )

        # 3. SAWPIT: 10 Timber (10.0 stone) -> 10 Seasoned Planks (8.0 stone, -20% weight)
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.TIMBER.value] = 10.0
        ok_s, _, _ = self.player.refine_cargo_at_facility(saw_outpost, 10.0, self.world, self.ledger, day=5)
        self.assertTrue(ok_s)
        self.assertEqual(self.player.inventory[Commodity.SEASONED_PLANKS.value], 10.0)
        self.assertAlmostEqual(self.player.get_inventory_weight(), 8.0, places=2)

        # 4. METROPOLIS milling tax is 3x rural rate!
        metro_fee, metro_taxed = EconomyEngine.calculate_refining_fee(vaelis)
        self.assertTrue(metro_taxed)
        self.assertGreaterEqual(metro_fee, rural_fee * 2.5)

    # ------------------------------------------------------------------
    # 4. Municipal Tax-Farming Auctions (15-Day Leases in TOWNs)
    # ------------------------------------------------------------------

    def test_municipal_tax_farming_lease_boom_vs_famine(self):
        """Tax-Farm Lease pays bid into city.wealth, profits in booming town, loses money during famine/unrest."""
        oakhaven = self.world.get_city("oakhaven")
        kraghold = self.world.get_city("kraghold")

        # Booming town lease in Oakhaven
        oakhaven.prosperity = 85.0
        oakhaven.population = 1500
        for r in self.world.get_roads_from("oakhaven"):
            r.traversals_this_month = 8  # High trade traffic!

        offer = self.player.get_town_tax_farm_offer(oakhaven, day=1)
        self.assertIsNotNone(offer)
        oak_wealth_before = oakhaven.wealth
        ok, _, lease_boom = self.player.acquire_tax_farm_lease(
            oakhaven, offer["reserve_bid"], offer["tax_title"], self.world, self.ledger, day=1
        )
        self.assertTrue(ok)
        self.assertAlmostEqual(oakhaven.wealth, oak_wealth_before + offer["reserve_bid"], places=1)

        # Famine-stricken town lease in Kraghold
        offer_k = self.player.get_town_tax_farm_offer(kraghold, day=1)
        ok_k, _, lease_famine = self.player.acquire_tax_farm_lease(
            kraghold, offer_k["reserve_bid"], offer_k["tax_title"], self.world, self.ledger, day=1
        )
        self.assertTrue(ok_k)
        # Immediately strike Kraghold with famine -> locals refuse collectors (-75%)
        kraghold.consecutive_famine_days = 5
        kraghold.inventory[Commodity.GRAIN.value] = 2.0

        # Tick 15 days of collection
        for d in range(2, 17):
            self.player.tick_tax_farm_leases(self.world, self.ledger, day=d)

        self.assertEqual(lease_boom.status, "EXPIRED")
        self.assertEqual(lease_famine.status, "EXPIRED")
        self.assertGreater(lease_boom.net_profit, 0.0, "Booming town tax-farm should turn a profit")
        self.assertLess(lease_famine.net_profit, 0.0, "Famine-stricken town tax-farm should lose money")

    # ------------------------------------------------------------------
    # 5. Parchment Map Borders, Fog of War, Gatehouses & Rural Mills
    # ------------------------------------------------------------------

    def test_parchment_map_renders_borders_fog_gates_twigs_and_mills(self):
        """merchant_map.html draws dashed realm borders, crenellated gates, veiled foreign fog, twigs, and rural mill icons."""
        with tempfile.TemporaryDirectory() as tmpdir:
            html_path = os.path.join(tmpdir, "test_realms_map.html")

            # 1. Before crossing: dashed border line + gatehouse icon + TERRA INCOGNITA fog veil
            render_parchment_map(self.player, output_path=html_path, current_day=1)
            with open(html_path, "r", encoding="utf-8") as f:
                html_pre = f.read()
            self.assertIn("realm-border-line", html_pre)
            self.assertIn("border-gate-icon", html_pre)
            self.assertIn("foreign-realm-fog", html_pre)
            self.assertIn("TERRA INCOGNITA", html_pre)

            # 2. Gather Border Inn intel -> realm name appears in fog veil without unveiling towns
            gate = self.world.get_city("gate_high_march")
            self.player.current_city = gate.city_id
            GatehouseEngine.gather_border_tavern_intel(gate, self.world, self.player, day=2, cost=5.0)
            render_parchment_map(self.player, output_path=html_path, current_day=2)
            with open(html_path, "r", encoding="utf-8") as f:
                html_intel = f.read()
            self.assertIn("THE IRON MARGRAVIATE OF KAELEN", html_intel)

            # 3. Cross border + scout a watermill satellite -> fog lifts for Kaelen, twig & Watermill icon render!
            self.player.purchase_salvus_conductus("realm_kaelen", self.world, self.ledger, day=2)
            insp = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=2)
            insp.resolve_legal_crossing(self.player, gate, self.world, self.ledger, day=2)

            self.player.current_city = "oakhaven"
            ok_sc, _, _ = self.player.scout_frontier_trail(
                "lead_tereo_mill", self.world, self.ledger, day=3, immediate=True
            )
            self.assertTrue(ok_sc)

            render_parchment_map(self.player, output_path=html_path, current_day=3)
            with open(html_path, "r", encoding="utf-8") as f:
                html_post = f.read()
            self.assertIn("rural-twig-road", html_post)
            self.assertIn("rural-mill-icon", html_post)
            self.assertIn('data-facility="Watermill"', html_post)
            self.assertIn("Debt-Bound", html_post)

            # Also verify ASCII itinerary map renders cleanly with visas & realm info
            ascii_out = render_ascii_itinerary_map(self.player, current_day=3)
            self.assertIn("Salvus Conductus Visas", ascii_out)
            self.assertIn("Watermill", ascii_out)


if __name__ == "__main__":
    unittest.main()
