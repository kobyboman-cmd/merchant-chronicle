"""
Unit tests for Medieval Gatehouse Customs & Tier Friction Overhaul.
Tests:
1. Outpost free entry & direct barter settlement.
2. Village Reeve hospitality gift, food gift, reputation waiver, and xenophobic clan traits.
3. Town & Metropolis chartered octroi tariffs, shortage relief, guild surcharges, and safe-conduct passes.
4. Dynamic hidden customs posture (LAX, CUSTOMARY, CRACKDOWN) & fog-of-war intelligence.
5. The 3 manifest declarations (100%, 70%, 40%), axle weight suspicion, and mercenary trait modifiers.
6. Customs audit enforcement, 1.5x fines, cargo confiscation, and blind crackdown logging.
7. Abandoned ruins scavenge check vs ambush.
8. Royal Town Charter granting on village growth.
9. Clean marketplace spot pricing without sales tax.
"""

import unittest
from unittest.mock import patch
from typing import Optional, List
from engine.models import Commodity, SettlementTier, CivicTrait, CustomsPosture, City
from engine.world import WorldGraph
from engine.economy import EconomyEngine
from engine.ledger import CausalLedger
from engine.mercenaries import Mercenary
from engine.player import Player
from engine.gatehouse import (
    GatehouseEngine,
    CustomsDeclaration,
    GatehouseInspection,
    CargoPackingProfile,
    calculate_cargo_obfuscation,
    ReeveEncounter,
    RuinScavengeCheck,
)


def make_test_city(
    city_id: str,
    name: str,
    tier: SettlementTier,
    wealth: float = 1000.0,
    traits: Optional[List[CivicTrait]] = None,
) -> City:
    inv = {c.value: 50.0 for c in Commodity}
    target = {c.value: 50.0 for c in Commodity}
    prod = {c.value: 5.0 for c in Commodity}
    cons = {c.value: 5.0 for c in Commodity}
    base_p = {
        Commodity.GRAIN.value: 10.0,
        Commodity.IRON_ORE.value: 20.0,
        Commodity.WEAPONS.value: 50.0,
        Commodity.TIMBER.value: 15.0,
        Commodity.SALT_SPICE.value: 40.0,
    }
    cur_p = dict(base_p)
    elasticity = {c.value: 1.0 for c in Commodity}
    return City(
        city_id=city_id,
        name=name,
        title_desc=f"{tier.value} of {name}",
        inventory=inv,
        target_inventory=target,
        base_production=prod,
        base_consumption=cons,
        current_production=dict(prod),
        current_consumption=dict(cons),
        base_prices=base_p,
        current_prices=cur_p,
        elasticity=elasticity,
        wealth=wealth,
        tier=tier,
        civic_traits=traits or [],
    )


class TestGatehouseCustoms(unittest.TestCase):

    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()
        self.player = Player(name="Lawrence", start_city="oakhaven", gold=500.0, world=self.world)

    def test_outpost_free_entry_and_direct_barter_settlement(self):
        """
        Verify that OUTPOST has zero gate tax, and selling goods when outpost lacks coin
        triggers direct barter settlement (transferring surplus extraction goods at 20% discount).
        """
        outpost = make_test_city(
            city_id="pioneer_mine",
            name="Pioneer Mine",
            tier=SettlementTier.OUTPOST,
            wealth=30.0,  # very low gold liquidity
            traits=[CivicTrait.BOOMTOWN_SPECULATORS],
        )
        outpost.inventory[Commodity.IRON_ORE.value] = 60.0
        outpost.target_inventory[Commodity.IRON_ORE.value] = 10.0  # huge surplus
        outpost.current_prices[Commodity.IRON_ORE.value] = 10.0
        outpost.current_prices[Commodity.GRAIN.value] = 20.0
        self.world.cities[outpost.city_id] = outpost

        # 1. Gatehouse arrival: free entry (returns None)
        self.player.inventory[Commodity.GRAIN.value] = 10.0
        insp = GatehouseEngine.assess_arrival(outpost, self.player, self.player.inventory, day=1)
        self.assertIsNone(insp)

        # 2. Barter sale: Player sells 10 Grain (worth ~200g), but outpost only has 30g
        self.player.current_city = outpost.city_id
        initial_player_gold = self.player.gold

        success = self.player.sell_goods(Commodity.GRAIN.value, 10.0, self.world, self.ledger, day=1)
        self.assertTrue(success)

        # Outpost paid all its cash and settled remaining in Iron Ore
        last_journey = self.player.journey_log[-1]
        self.assertEqual(last_journey.action_type, "OUTPOST_BARTER_SELL")
        self.assertGreater(last_journey.details["barter_quantity"], 0.0)
        self.assertEqual(last_journey.details["barter_commodity"], Commodity.IRON_ORE.value)

        self.assertIn(Commodity.IRON_ORE.value, self.player.inventory)
        self.assertGreater(self.player.inventory[Commodity.IRON_ORE.value], 0.0)
        # Outpost preserves 5g reserve
        self.assertEqual(outpost.wealth, 5.0)
        self.assertEqual(self.player.inventory[Commodity.GRAIN.value], 0.0)

    def test_village_reeve_encounter_hospitality_and_reputation(self):
        """
        Verify that VILLAGE has no itemized tariffs and triggers the Reeve hospitality encounter.
        """
        village = make_test_city(
            city_id="green_hollow",
            name="Green Hollow",
            tier=SettlementTier.VILLAGE,
            wealth=150.0,
        )
        self.world.cities[village.city_id] = village
        self.player.inventory[Commodity.GRAIN.value] = 10.0

        # 1. Gatehouse assessment returns ReeveEncounter
        reeve = GatehouseEngine.assess_arrival(village, self.player, self.player.inventory, day=1)
        self.assertIsInstance(reeve, ReeveEncounter)
        self.assertEqual(reeve.fee_gold, 5.0)

        # 2. Pay flat hospitality gift
        start_gold = self.player.gold
        res_pay = reeve.resolve_pay_coin(self.player, village, self.ledger, day=1)
        self.assertTrue(res_pay["success"])
        self.assertEqual(self.player.gold, start_gold - 5.0)
        self.assertEqual(self.player.village_standing[village.city_id], 1)

        # 3. Pay food gift
        res_food = reeve.resolve_pay_food(self.player, village, self.ledger, day=2)
        self.assertTrue(res_food["success"])
        self.assertEqual(self.player.inventory[Commodity.GRAIN.value], 9.0)
        self.assertEqual(self.player.village_standing[village.city_id], 2)

        # 4. Reputation pass waives the gift when standing >= 1
        reeve_rep = GatehouseEngine.assess_arrival(village, self.player, self.player.inventory, day=3)
        self.assertTrue(reeve_rep.reputation_passed)

        # 5. Xenophobic Clans demand higher gift (10g) and bar standard reputation pass
        village.civic_traits.append(CivicTrait.XENOPHOBIC_CLANS)
        reeve_xeno = GatehouseEngine.assess_arrival(village, self.player, self.player.inventory, day=4)
        self.assertEqual(reeve_xeno.fee_gold, 10.0)
        self.assertFalse(reeve_xeno.reputation_passed)

        # 6. Silver-Tongued mercenary can talk through the gate
        merc = Mercenary(merc_id="merc_bard", name="Caelen", origin_city="oakhaven", daily_wage=5.0, combat_skill=3)
        merc.traits.append("Silver-Tongued")
        merc.discovered_traits.add("Silver-Tongued")
        self.player.mercenaries.append(merc)

        success, res_silver = reeve_xeno.resolve_silver_tongue(self.player, village, self.ledger, day=5)
        self.assertTrue(success)
        self.assertTrue(res_silver["waived"])

    def test_town_and_metropolis_gatehouse_tariffs_and_decrees(self):
        """
        Verify chartered tariffs in TOWN / METROPOLIS, shortage relief, guild surcharges,
        safe-conduct passes, and emergency decrees.
        """
        town = self.world.get_city("kraghold")
        town.inventory[Commodity.GRAIN.value] = 5.0  # severe shortage (target is 50.0, curr <= 15.0)
        town.inventory[Commodity.SALT_SPICE.value] = 50.0  # foreign luxury

        self.player.inventory[Commodity.GRAIN.value] = 10.0
        self.player.inventory[Commodity.SALT_SPICE.value] = 10.0

        # Assess tariffs
        insp = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)
        self.assertIsInstance(insp, GatehouseInspection)
        tariff_map = {item.commodity: item for item in insp.items}

        # Grain has shortage relief (0% duty)
        self.assertEqual(tariff_map[Commodity.GRAIN.value].tariff_rate, 0.0)
        self.assertEqual(tariff_map[Commodity.GRAIN.value].line_toll, 0.0)

        # Salt/Spice has foreign luxury surcharge
        self.assertGreater(tariff_map[Commodity.SALT_SPICE.value].line_toll, 0.0)

        # Test Free Port decree (0% duty on Grain)
        town.free_port_until = 10
        insp_free = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=2)
        free_map = {item.commodity: item for item in insp_free.items}
        self.assertEqual(free_map[Commodity.GRAIN.value].tariff_rate, 0.0)
        town.free_port_until = 0

        # Test Punitive Toll decree (doubles tariff rate)
        standard_duty = tariff_map[Commodity.SALT_SPICE.value].line_toll
        town.punitive_tolls_until = 10
        insp_punitive = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=2)
        punitive_map = {item.commodity: item for item in insp_punitive.items}
        self.assertAlmostEqual(punitive_map[Commodity.SALT_SPICE.value].line_toll, standard_duty * 2.0, places=2)
        town.punitive_tolls_until = 0

        # Test Safe-Conduct Pass in Metropolis (vaelis)
        metropolis = self.world.get_city("vaelis")
        insp_metro = GatehouseEngine.assess_arrival(metropolis, self.player, self.player.inventory, day=1)
        full_metro_duty = insp_metro.effective_nominal_toll

        # Purchase safe conduct pass
        self.player.safe_conduct_passes[metropolis.city_id] = 31
        insp_pass = GatehouseEngine.assess_arrival(metropolis, self.player, self.player.inventory, day=2)
        self.assertAlmostEqual(insp_pass.effective_nominal_toll, round(full_metro_duty * 0.5, 2), places=2)

    def test_dynamic_customs_posture_and_fog_of_war(self):
        """
        Verify that customs posture starts UNKNOWN, is discovered via Road Gossip and
        Wayside Camp Scouting, and affects audit risk.
        """
        town = self.world.get_city("kraghold")
        town.customs_posture = CustomsPosture.CRACKDOWN

        # 1. Defaults to UNKNOWN
        self.assertEqual(self.player.known_market_data["kraghold"]["known_customs_posture"], "UNKNOWN")

        # 2. Tavern Road Gossip discovers posture (mock sample to target kraghold)
        with patch("random.sample", return_value=["kraghold"]):
            self.player.gather_road_gossip(self.world, day=1, cost=5.0)
        self.assertEqual(self.player.known_market_data["kraghold"]["known_customs_posture"], CustomsPosture.CRACKDOWN.value)
        self.assertEqual(self.player.known_market_data["kraghold"]["customs_intel_source"], "Tavern Road Gossip")

        # 3. Wayside Camp Scouting
        self.player.known_market_data["kraghold"]["known_customs_posture"] = "UNKNOWN"
        start_gold = self.player.gold
        success, scout_summary, scout_info = self.player.scout_wayside_customs(town, day=2)
        self.assertTrue(success)
        self.assertEqual(self.player.gold, start_gold - 5.0)
        self.assertEqual(self.player.known_market_data["kraghold"]["known_customs_posture"], CustomsPosture.CRACKDOWN.value)
        self.assertEqual(self.player.known_market_data["kraghold"]["customs_intel_source"], "Wayside Camp Scouting")

    def test_manifest_declarations_axle_weight_and_traits(self):
        """
        Verify audit risk calculations across 100%, 70%, 40% declarations under
        LAX, CUSTOMARY, and CRACKDOWN postures, and trait modifications.
        """
        town = self.world.get_city("kraghold")
        # Standard two-commodity neutral load (10 Grain + 10 Iron Ore = 20 stone -> 0% packing modifier)
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.GRAIN.value] = 10.0
        self.player.inventory[Commodity.IRON_ORE.value] = 10.0
        cargo_weight = self.player.get_inventory_weight()

        # 1. 100% Full Declaration is ALWAYS 0% audit risk under any posture
        town.customs_posture = CustomsPosture.CRACKDOWN
        insp_crack = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)
        prob_100, _ = insp_crack.calculate_audit_probability(CustomsDeclaration.FULL_100, cargo_weight, self.player.mercenaries)
        self.assertEqual(prob_100, 0.0)

        # 2. 70% Declaration under CUSTOMARY is low (~5%), but spikes under CRACKDOWN (>= 45%)
        town.customs_posture = CustomsPosture.CUSTOMARY
        insp_cust = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)
        prob_70_cust, _ = insp_cust.calculate_audit_probability(CustomsDeclaration.CUSTOMARY_70, cargo_weight, self.player.mercenaries)
        self.assertLessEqual(prob_70_cust, 0.20)

        prob_70_crack, _ = insp_crack.calculate_audit_probability(CustomsDeclaration.CUSTOMARY_70, cargo_weight, self.player.mercenaries)
        self.assertGreaterEqual(prob_70_crack, 0.45)

        # 3. 40% Aggressive Declaration under CRACKDOWN is near-guaranteed audit (>= 80%)
        prob_40_crack, _ = insp_crack.calculate_audit_probability(CustomsDeclaration.AGGRESSIVE_40, cargo_weight, self.player.mercenaries)
        self.assertGreaterEqual(prob_40_crack, 0.80)

        # 4. Trait modifications: Smuggler reduces audit chance, Nervous increases it
        smuggler = Mercenary(merc_id="merc_smug", name="Slick", origin_city="dunmere", daily_wage=6.0, combat_skill=4)
        smuggler.traits.append("Smuggler")
        self.player.mercenaries.append(smuggler)

        prob_smug, _ = insp_crack.calculate_audit_probability(CustomsDeclaration.AGGRESSIVE_40, cargo_weight, self.player.mercenaries)
        self.assertLess(prob_smug, prob_40_crack)

        nervous = Mercenary(merc_id="merc_nerv", name="Twitch", origin_city="dunmere", daily_wage=3.0, combat_skill=2)
        nervous.traits.append("Nervous")
        self.player.mercenaries.append(nervous)

        prob_nerv, _ = insp_crack.calculate_audit_probability(CustomsDeclaration.AGGRESSIVE_40, cargo_weight, self.player.mercenaries)
        # Smuggler (-0.15) and Nervous (+0.15) cancel out
        self.assertAlmostEqual(prob_nerv, prob_40_crack, places=2)

    def test_cargo_homogeneity_vs_mixed_manifest_inspection_probability(self):
        """
        Verify a wagon carrying 50 units of a single commodity has significantly higher
        inspection probability on 70% and 40% declarations than an equal-weight wagon
        split evenly across 3 commodities.
        """
        town = self.world.get_city("kraghold")
        town.customs_posture = CustomsPosture.CUSTOMARY
        self.player.mercenaries = []

        # Case A: 50 stone of a single commodity (100% Grain — Homogeneous)
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.GRAIN.value] = 50.0
        wt_mono = self.player.get_inventory_weight()
        prof_mono = calculate_cargo_obfuscation(self.player)
        self.assertEqual(prof_mono.homogeneity_category, "HOMOGENEOUS")
        self.assertAlmostEqual(prof_mono.homogeneity_mod_70, 0.12, places=3)
        self.assertAlmostEqual(prof_mono.homogeneity_mod_40, 0.30, places=3)

        insp_mono = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)
        p70_mono, det70_mono = insp_mono.calculate_audit_probability(CustomsDeclaration.CUSTOMARY_70, wt_mono, [])
        p40_mono, det40_mono = insp_mono.calculate_audit_probability(CustomsDeclaration.AGGRESSIVE_40, wt_mono, [])

        # Case B: Equal 50 stone split across 3 commodities (20 Grain, 15 Timber, 15 Iron Ore — Mixed Manifest)
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.GRAIN.value] = 20.0
        self.player.inventory[Commodity.TIMBER.value] = 15.0
        self.player.inventory[Commodity.IRON_ORE.value] = 15.0
        wt_mixed = self.player.get_inventory_weight()
        self.assertAlmostEqual(wt_mono, wt_mixed, places=2)

        prof_mixed = calculate_cargo_obfuscation(self.player)
        self.assertEqual(prof_mixed.homogeneity_category, "MIXED_MANIFEST")
        self.assertAlmostEqual(prof_mixed.homogeneity_mod_70, -0.15, places=3)
        self.assertAlmostEqual(prof_mixed.homogeneity_mod_40, -0.15, places=3)

        insp_mixed = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)
        p70_mixed, det70_mixed = insp_mixed.calculate_audit_probability(CustomsDeclaration.CUSTOMARY_70, wt_mixed, [])
        p40_mixed, det40_mixed = insp_mixed.calculate_audit_probability(CustomsDeclaration.AGGRESSIVE_40, wt_mixed, [])

        # Monoculture load must have significantly higher audit risk than equal-weight 3-good load!
        self.assertGreater(p70_mono, p70_mixed)
        self.assertGreater(p40_mono, p40_mixed)
        # On 40% CUSTOMARY (base 0.40 + axle 0.10 = 0.50): mono = 0.80, mixed = 0.35 (diff = 0.45!)
        self.assertAlmostEqual(p40_mono - p40_mixed, 0.45, places=2)
        self.assertAlmostEqual(det70_mono["packing_modifier"], 0.12, places=3)
        self.assertAlmostEqual(det70_mixed["packing_modifier"], -0.15, places=3)

    def test_bulky_cover_cargo_masking_high_tariff_goods(self):
        """
        Verify carrying >= 35% weight in bulky staples (Grain/Timber/Seasoned Planks) alongside
        Salt/Spice or Weapons reduces inspection probability compared to carrying pure Salt/Spice
        or Weapons of equal weight (both at Town Gatehouses and Border Gates).
        """
        town = self.world.get_city("kraghold")
        town.customs_posture = CustomsPosture.CUSTOMARY
        self.player.mercenaries = []

        # Case A: Pure unmasked high-tariff load (20 Salt/Spice + 20 Weapons = 40 stone, 0% bulky cover)
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.SALT_SPICE.value] = 20.0
        self.player.inventory[Commodity.WEAPONS.value] = 20.0
        wt_unmasked = self.player.get_inventory_weight()
        prof_unmasked = calculate_cargo_obfuscation(self.player)
        self.assertEqual(prof_unmasked.cover_category, "UNMASKED_HIGH_TARIFF")
        self.assertAlmostEqual(prof_unmasked.cover_mod, 0.10, places=3)

        insp_unmasked = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)
        p70_unmasked, _ = insp_unmasked.calculate_audit_probability(CustomsDeclaration.CUSTOMARY_70, wt_unmasked, [])
        p40_unmasked, _ = insp_unmasked.calculate_audit_probability(CustomsDeclaration.AGGRESSIVE_40, wt_unmasked, [])

        # Case B: Equal 40 stone with >= 35% Bulky Staple Dunnage covering Salt/Spice & Weapons
        # (10 Salt/Spice + 10 Weapons + 20 Grain = 40 stone -> 50% bulky cover, 3 distinct goods <= 60%)
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.SALT_SPICE.value] = 10.0
        self.player.inventory[Commodity.WEAPONS.value] = 10.0
        self.player.inventory[Commodity.GRAIN.value] = 20.0
        wt_covered = self.player.get_inventory_weight()
        self.assertAlmostEqual(wt_unmasked, wt_covered, places=2)

        prof_covered = calculate_cargo_obfuscation(self.player)
        self.assertEqual(prof_covered.cover_category, "COVER_LAYERED")
        self.assertAlmostEqual(prof_covered.cover_mod, -0.15, places=3)
        self.assertIn("masking", prof_covered.label.lower())

        insp_covered = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)
        p70_covered, _ = insp_covered.calculate_audit_probability(CustomsDeclaration.CUSTOMARY_70, wt_covered, [])
        p40_covered, _ = insp_covered.calculate_audit_probability(CustomsDeclaration.AGGRESSIVE_40, wt_covered, [])

        self.assertLess(p70_covered, p70_unmasked)
        self.assertLess(p40_covered, p40_unmasked)

        # Also verify pure single-good Salt/Spice (40 stone) has even higher risk than covered 2-good (20 Salt + 20 Timber)
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.SALT_SPICE.value] = 40.0
        insp_pure_spice = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)
        p40_pure_spice, _ = insp_pure_spice.calculate_audit_probability(CustomsDeclaration.AGGRESSIVE_40, 40.0, [])

        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.SALT_SPICE.value] = 20.0
        self.player.inventory[Commodity.TIMBER.value] = 20.0
        insp_timber_cover = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)
        p40_timber_cover, det_tc = insp_timber_cover.calculate_audit_probability(CustomsDeclaration.AGGRESSIVE_40, 40.0, [])
        self.assertEqual(det_tc["cover_modifier"], -0.15)
        self.assertLess(p40_timber_cover, p40_pure_spice)

        # Verify Border Gate smuggling risk drops when contraband (Weapons) is covered by Grain & Timber!
        gate = self.world.get_city("gate_high_march")  # Martial Law banning Weapons
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.WEAPONS.value] = 20.0
        b_insp_exposed = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=2)
        risk_exposed, _ = b_insp_exposed.calculate_smuggling_detection_risk(self.player)

        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.WEAPONS.value] = 10.0
        self.player.inventory[Commodity.GRAIN.value] = 15.0
        self.player.inventory[Commodity.TIMBER.value] = 15.0
        b_insp_layered = GatehouseEngine.assess_border_crossing(gate, self.world, self.player, day=2)
        risk_layered, b_det = b_insp_layered.calculate_smuggling_detection_risk(self.player)
        self.assertLess(risk_layered, risk_exposed)
        self.assertEqual(b_det["packing_profile"]["cover_category"], "COVER_LAYERED")

    def test_packing_profile_logged_in_gate_accepted_and_audit_caught_events(self):
        """
        Verify packing_profile metadata is recorded on both GATE_DECLARATION_ACCEPTED
        and CUSTOMS_AUDIT_CAUGHT events for the Monthly Chronicler.
        """
        town = self.world.get_city("kraghold")
        town.customs_posture = CustomsPosture.CUSTOMARY
        self.player.mercenaries = []

        # 1. Layered cover cargo passing a 70% declaration -> GATE_DECLARATION_ACCEPTED with packing_profile
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.SALT_SPICE.value] = 10.0
        self.player.inventory[Commodity.GRAIN.value] = 15.0
        self.player.inventory[Commodity.TIMBER.value] = 15.0
        insp_pass = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=3)
        with patch("random.random", return_value=0.99):
            res_pass = insp_pass.resolve_declaration(
                self.player, town, self.ledger, day=3, declaration=CustomsDeclaration.CUSTOMARY_70
            )
        self.assertFalse(res_pass["caught"])
        self.assertEqual(res_pass["packing_profile"]["profile_code"], "LAYERED_MIXED_CARGO")
        acc_events = [e for e in self.ledger.get_all_events() if e.event_type == "GATE_DECLARATION_ACCEPTED"]
        self.assertEqual(len(acc_events), 1)
        self.assertEqual(acc_events[0].mechanical_delta["packing_profile"]["profile_code"], "LAYERED_MIXED_CARGO")

        # 2. Uniform single-good load caught on 40% declaration -> CUSTOMS_AUDIT_CAUGHT with packing_profile
        self.player.inventory = {c.value: 0.0 for c in Commodity}
        self.player.inventory[Commodity.GRAIN.value] = 50.0
        insp_fail = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=4)
        with patch("random.random", return_value=0.0):
            res_fail = insp_fail.resolve_declaration(
                self.player, town, self.ledger, day=4, declaration=CustomsDeclaration.AGGRESSIVE_40
            )
        self.assertTrue(res_fail["caught"])
        self.assertEqual(res_fail["packing_profile"]["profile_code"], "UNIFORM_SINGLE_GOOD")
        caught_events = [e for e in self.ledger.get_all_events() if e.event_type == "CUSTOMS_AUDIT_CAUGHT"]
        self.assertEqual(len(caught_events), 1)
        self.assertEqual(caught_events[0].mechanical_delta["packing_profile"]["profile_code"], "UNIFORM_SINGLE_GOOD")
        self.assertIn("uniform", caught_events[0].truth_summary.lower())

    def test_audit_failure_fine_cargo_confiscation_and_chronicler(self):
        """
        Verify that caught audit charges evaded duty + 1.5x fine, seizes cargo if cash is short,
        and logs blind crackdown in CausalLedger when posture is CRACKDOWN.
        """
        town = self.world.get_city("kraghold")
        town.customs_posture = CustomsPosture.CRACKDOWN
        self.player.inventory[Commodity.WEAPONS.value] = 20.0
        self.player.gold = 5.0  # broke player!

        insp = GatehouseEngine.assess_arrival(town, self.player, self.player.inventory, day=1)

        # Force caught audit via patch
        with patch("random.random", return_value=0.0):
            res = insp.resolve_declaration(
                player=self.player,
                city=town,
                ledger=self.ledger,
                day=1,
                declaration=CustomsDeclaration.AGGRESSIVE_40,
            )

        self.assertTrue(res["caught"])
        self.assertGreater(res["evaded_duty"], 0.0)
        self.assertGreater(res["punitive_fine"], 0.0)
        self.assertTrue(res["blind_crackdown"])
        # Since player had only 5g, cargo was confiscated
        self.assertGreater(len(res["confiscated"]), 0)
        self.assertLess(self.player.inventory[Commodity.WEAPONS.value], 20.0)

        # Check ledger recorded event with blind_crackdown
        caught_events = [e for e in self.ledger.get_all_events() if e.event_type == "CUSTOMS_AUDIT_CAUGHT"]
        self.assertEqual(len(caught_events), 1)
        self.assertTrue(caught_events[0].mechanical_delta.get("blind_crackdown"))

    def test_abandoned_ruins_arrival_and_scavenge_check(self):
        """
        Verify that arriving at ABANDONED_RUIN triggers a scavenge/ambush check based on retinue combat skill.
        """
        ruins = make_test_city(
            city_id="sunken_citadel",
            name="Sunken Citadel",
            tier=SettlementTier.ABANDONED_RUIN,
        )

        # 1. High combat retinue (>= 8)
        veteran = Mercenary(merc_id="merc_vet", name="Goran", origin_city="kraghold", daily_wage=10.0, combat_skill=9)
        self.player.mercenaries = [veteran]

        scavenge = GatehouseEngine.assess_arrival(ruins, self.player, self.player.inventory, day=1)
        self.assertIsInstance(scavenge, RuinScavengeCheck)

        res_safe = scavenge.resolve(self.player, ruins, self.ledger, day=1)
        self.assertTrue(res_safe["success"])
        self.assertGreater(res_safe["gold"], 0.0)

        # 2. Low combat retinue (< 8)
        self.player.mercenaries = []
        scavenge_low = GatehouseEngine.assess_arrival(ruins, self.player, self.player.inventory, day=2)
        res_ambush = scavenge_low.resolve(self.player, ruins, self.ledger, day=2)
        self.assertFalse(res_ambush["success"])
        self.assertGreater(res_ambush["loss_gold"], 0.0)

    def test_village_to_town_upgrade_logs_royal_charter_event(self):
        """
        Verify that when a VILLAGE upgrades to a TOWN in tick_settlement_lifecycle,
        a ROYAL_TOWN_CHARTER_GRANTED event is recorded in the CausalLedger.
        """
        village = make_test_city(
            city_id="grow_village",
            name="Growing Village",
            tier=SettlementTier.VILLAGE,
            wealth=350.0,
        )
        village.population = 1600
        village.prosperity = 75.0
        village.inventory[Commodity.GRAIN.value] = 60.0
        self.world.cities[village.city_id] = village

        # Run settlement lifecycle tick
        self.world.tick_settlement_lifecycle(self.ledger, day=10)

        self.assertEqual(village.tier, SettlementTier.TOWN)
        charter_events = [e for e in self.ledger.get_all_events() if e.event_type == "ROYAL_TOWN_CHARTER_GRANTED"]
        self.assertEqual(len(charter_events), 1)
        self.assertIn("charter", charter_events[0].truth_summary.lower())

    def test_marketplace_clean_spot_prices(self):
        """
        Verify that buying and selling in the marketplace clear at clean spot prices
        with zero municipal sales tax added, while brokerage spread remains accessible for gatehouse tariffs.
        """
        city = self.world.get_city("oakhaven")
        city.base_prices[Commodity.GRAIN.value] = 10.0
        city.inventory[Commodity.GRAIN.value] = 50.0
        EconomyEngine.update_all_prices(city)

        spot_price = EconomyEngine.calculate_price(city, Commodity.GRAIN.value)

        # Sale revenue without tax
        total_rev, unit_rev = EconomyEngine.get_estimated_sale_revenue(city, Commodity.GRAIN.value, 0.01)
        self.assertAlmostEqual(unit_rev, spot_price, places=1)

        # Statutory spread is available for gatehouse charters
        charter_spread = EconomyEngine.get_city_brokerage_spread(city)
        self.assertEqual(charter_spread, 0.05)


    @patch("rich.prompt.Prompt.ask", return_value="1")
    def test_interactive_arrival_cli_all_tiers(self, mock_prompt):
        """
        Verify that MerchantGameCLI.handle_interactive_arrival executes cleanly
        across all settlement tiers (OUTPOST, RUIN, VILLAGE with Xenophobic Clans, TOWN)
        without NameError or unhandled exception.
        """
        from play_game import MerchantGameCLI
        cli = MerchantGameCLI(seed=42)

        # 1. OUTPOST
        outpost = make_test_city("test_outpost", "Test Outpost", SettlementTier.OUTPOST)
        cli.handle_interactive_arrival(outpost)

        # 2. ABANDONED_RUIN
        ruin = make_test_city("test_ruin", "Test Ruin", SettlementTier.ABANDONED_RUIN)
        cli.handle_interactive_arrival(ruin)

        # 3. VILLAGE (empty wagon)
        village = make_test_city("test_village", "Test Village", SettlementTier.VILLAGE)
        cli.player.inventory = {c.value: 0.0 for c in Commodity}
        cli.handle_interactive_arrival(village)

        # 4. VILLAGE (with cargo, xenophobic trait)
        village_xeno = make_test_city("test_village_xeno", "Test Village Xeno", SettlementTier.VILLAGE, traits=[CivicTrait.XENOPHOBIC_CLANS])
        cli.player.inventory[Commodity.GRAIN.value] = 5.0
        cli.handle_interactive_arrival(village_xeno)

        # 5. VILLAGE (with cargo, standing >= 1)
        cli.player.village_standing[village.city_id] = 2
        cli.handle_interactive_arrival(village)

        # 6. TOWN (empty wagon)
        town = make_test_city("test_town", "Test Town", SettlementTier.TOWN)
        cli.player.inventory = {c.value: 0.0 for c in Commodity}
        cli.handle_interactive_arrival(town)


if __name__ == "__main__":
    unittest.main()

