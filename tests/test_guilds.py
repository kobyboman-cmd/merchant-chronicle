"""
Unit tests for Merchant Guilds, Counting-House Banking, Promissory Leverage,
The Default Guillotine, Fast-Rider Couriers, and Day-30 Tallage Audits.
"""

import unittest
import random
from engine.world import WorldGraph
from engine.models import Commodity, SettlementTier, CivicTrait, CustomsPosture
from engine.ledger import CausalLedger
from engine.player import Player
from engine.simulation import SimulationEngine
from engine.crises import RoadCrisis, CrisisOption, resolve_road_crisis
from engine.guilds import (
    MerchantGuild,
    GuildEthos,
    GuildStanding,
    GuildContract,
    PromissoryLoan,
    calculate_borrowing_limit,
    calculate_player_net_worth,
)
from chronicler_exporter import export_chronicle_payload


class TestMerchantGuilds(unittest.TestCase):
    def setUp(self):
        self.world = WorldGraph()
        self.ledger = CausalLedger()
        self.player = Player(name="Lawrence", start_city="oakhaven", gold=300.0, capacity=60.0, world=self.world)

    def test_guild_generation_and_rival_agents(self):
        """Verify procedural guild networks, HQs, branches, ethos, and rival caravan assignments."""
        guilds = self.world.guilds
        self.assertGreaterEqual(len(guilds), 3)

        # Check canonical Rowen Fellowship
        rowen = self.world.get_guild("guild_rowen")
        self.assertIsNotNone(rowen)
        self.assertEqual(rowen.name, "The Rowen Fellowship")
        self.assertEqual(rowen.ethos, GuildEthos.BANKING_SYNDICATE)
        self.assertEqual(rowen.specialty_commodity, Commodity.GRAIN.value)
        self.assertEqual(rowen.headquarters_city_id, "oakhaven")
        self.assertIn("dunmere", rowen.branch_city_ids)
        self.assertIn("caravan_boras", rowen.rival_caravan_ids)

        # Check Iron-Spire Consortium
        iron_spire = self.world.get_guild("guild_iron_spire")
        self.assertIsNotNone(iron_spire)
        self.assertEqual(iron_spire.ethos, GuildEthos.MONOPOLY_CARTEL)
        self.assertEqual(iron_spire.specialty_commodity, Commodity.WEAPONS.value)
        self.assertEqual(iron_spire.headquarters_city_id, "kraghold")
        self.assertIn("caravan_alden", iron_spire.rival_caravan_ids)

        # Check Milone Maritime Combine
        milone = self.world.get_guild("guild_milone")
        self.assertIsNotNone(milone)
        self.assertEqual(milone.ethos, GuildEthos.FRONTIER_PIONEERS)
        self.assertEqual(milone.specialty_commodity, Commodity.SALT_SPICE.value)
        self.assertEqual(milone.headquarters_city_id, "vaelis")
        self.assertIn("caravan_gilded", milone.rival_caravan_ids)

    def test_bank_deposit_safety_and_wire_fees(self):
        """Verify gold deposited in guild bank is safe from highway robbery and incurs 2% inter-branch fee."""
        rowen = self.world.get_guild("guild_rowen")
        initial_purse = self.player.gold

        # Deposit 200g
        success, msg = self.player.deposit_guild_bank(rowen, 200.0, day=1)
        self.assertTrue(success)
        self.assertAlmostEqual(self.player.gold, initial_purse - 200.0)
        self.assertAlmostEqual(self.player.guild_bank_balances["guild_rowen"], 200.0)

        # Highway bandit attack in transit
        road = self.world.get_road("road_oakhaven_dunmere")
        crisis = RoadCrisis(
            crisis_id="crisis_test_bandits",
            crisis_type="BANDIT_TOLL",
            title="Highway Brigands",
            description="Bandits demand all loose coin!",
            danger_level=0.8,
            options=[CrisisOption(1, "Fight", "", ""), CrisisOption(2, "Pay Toll", "", ""), CrisisOption(3, "Flee", "", "")],
            metadata={"demanded_toll": 50.0},
        )
        res = resolve_road_crisis(crisis, option_id=2, player=self.player, road=road, day=2)
        # Bandits extort loose pouch gold
        self.assertAlmostEqual(self.player.gold, initial_purse - 200.0 - 50.0)
        # Bank deposit is 100% untouched!
        self.assertAlmostEqual(self.player.guild_bank_balances["guild_rowen"], 200.0)

        # Withdraw at HQ (Oakhaven): 0% wire fee
        w_success, w_msg = self.player.withdraw_guild_bank(rowen, 50.0, current_city_id="oakhaven", day=3)
        self.assertTrue(w_success)
        self.assertIn("Withdrew 50.0g", w_msg)
        self.assertAlmostEqual(self.player.guild_bank_balances["guild_rowen"], 150.0)

        # Withdraw at branch (Dunmere): 2% inter-branch wire fee for Associate Factor
        w2_success, w2_msg = self.player.withdraw_guild_bank(rowen, 100.0, current_city_id="dunmere", day=4)
        self.assertTrue(w2_success)
        self.assertIn("(2%) inter-branch dispatch fee", w2_msg)
        self.assertAlmostEqual(self.player.guild_bank_balances["guild_rowen"], 50.0)

    def test_promissory_loan_issuance_and_repayment(self):
        """Verify taking out a promissory margin loan and repaying it in full."""
        rowen = self.world.get_guild("guild_rowen")
        initial_gold = self.player.gold

        # Associate Factor borrowing limit check
        limit = calculate_borrowing_limit(self.player, rowen, self.world)
        self.assertGreater(limit, 0.0)

        # Borrow 200g on credit
        success, msg, loan = self.player.take_promissory_loan(rowen, 200.0, self.world, self.ledger, day=5)
        self.assertTrue(success)
        self.assertIsNotNone(loan)
        self.assertEqual(loan.principal, 200.0)
        self.assertEqual(loan.borrowed_day, 5)
        self.assertEqual(loan.due_day, 17)
        # 10% interest for Banking Syndicate
        self.assertEqual(loan.total_due, 220.0)
        self.assertAlmostEqual(self.player.gold, initial_gold + 200.0)

        # Verify event logged in DAG
        loan_evts = [e for e in self.ledger.get_all_events() if e.event_type == "PROMISSORY_LOAN_ISSUED"]
        self.assertEqual(len(loan_evts), 1)

        # Repay loan on Day 10
        r_success, r_msg = self.player.repay_promissory_loan(rowen, self.ledger, day=10)
        self.assertTrue(r_success)
        self.assertIsNone(self.player.active_loan)
        self.assertEqual(loan.status, "REPAID_IN_FULL")
        self.assertAlmostEqual(self.player.gold, initial_gold + 200.0 - 220.0)

        repaid_evts = [e for e in self.ledger.get_all_events() if e.event_type == "PROMISSORY_LOAN_REPAID"]
        self.assertEqual(len(repaid_evts), 1)

    def test_default_guillotine_repossession(self):
        """Verify that failing to repay by due_day triggers PLAYER_LOAN_DEFAULT and 50% fire-sale cargo repossession."""
        rowen = self.world.get_guild("guild_rowen")
        self.player.gold = 50.0
        # Give player 20 units of Weapons in wagon (worth 30g each = 600g market value)
        self.player.inventory[Commodity.WEAPONS.value] = 20.0

        # Borrow 300g on credit at Day 2 (due Day 14)
        success, msg, loan = self.player.take_promissory_loan(rowen, 300.0, self.world, self.ledger, day=2)
        self.assertTrue(success)
        total_due = loan.total_due  # 330g

        # Put 50g in bank
        self.player.guild_bank_balances["guild_rowen"] = 50.0

        # Advance to Day 15 without repaying
        def_triggered, def_summary = self.player.check_loan_default(self.world, self.ledger, day=15)
        self.assertTrue(def_triggered)
        self.assertIn("DEFAULT GUILLOTINE", def_summary.upper())

        # Verify bank was seized (50g seized -> 280g remaining debt)
        self.assertEqual(self.player.guild_bank_balances["guild_rowen"], 0.0)

        # Spot price in Oakhaven for weapons is ~30g; 50% fire-sale price is ~15g.
        # Repossession should take cargo to cover remaining 280g debt: 280 / 15 = ~18.7 units
        self.assertLess(self.player.inventory[Commodity.WEAPONS.value], 20.0)
        self.assertEqual(self.player.get_guild_standing("guild_rowen"), GuildStanding.OUTSIDER)
        self.assertTrue(self.player.is_defaulted_debtor.get("guild_rowen"))

        # Verify DAG entry
        default_evts = [e for e in self.ledger.get_all_events() if e.event_type == "PLAYER_LOAN_DEFAULT"]
        self.assertEqual(len(default_evts), 1)
        self.assertEqual(default_evts[0].mechanical_delta["seized_bank"], 50.0)
        self.assertGreater(default_evts[0].mechanical_delta["repossessed_value"], 0.0)

    def test_default_guillotine_without_bank_deposit(self):
        """Regression test: defaulting on the road with no bank account entry must not raise KeyError."""
        rowen = self.world.get_guild("guild_rowen")
        self.player.guild_bank_balances.clear()
        self.player.inventory[Commodity.GRAIN.value] = 15.0

        ok, _, loan = self.player.take_promissory_loan(rowen, 200.0, self.world, self.ledger, day=1)
        self.assertTrue(ok)
        self.assertNotIn("guild_rowen", self.player.guild_bank_balances)

        # Simulate defaulting while traveling on the road past due_day
        self.player.current_city = None
        self.player.current_road = "road_oakhaven_vaelis"
        triggered, summary = self.player.check_loan_default(self.world, self.ledger, day=loan.due_day + 1)
        self.assertTrue(triggered)
        self.assertIn("DEFAULT GUILLOTINE", summary.upper())
        self.assertTrue(self.player.is_defaulted_debtor.get("guild_rowen"))
        self.assertEqual(self.player.get_guild_standing("guild_rowen"), GuildStanding.OUTSIDER)

    def test_courier_dispatch_board(self):
        """Verify inspecting the courier dispatch board updates market intelligence to 2 days old."""
        rowen = self.world.get_guild("guild_rowen")
        # Change Dunmere prices
        dunmere = self.world.get_city("dunmere")
        dunmere.current_prices[Commodity.GRAIN.value] = 42.0

        # Read courier board on Day 10
        success, msg = self.player.inspect_courier_board(rowen, self.world, day=10)
        self.assertTrue(success)

        # Check PlayerKnowledge and known_market_data for Dunmere
        dunmere_data = self.player.known_market_data["dunmere"]
        self.assertEqual(dunmere_data["last_updated_day"], 8)  # 10 - 2 = 8
        self.assertIn("Fast-Rider Courier", dunmere_data["source"])
        self.assertEqual(dunmere_data["prices"][Commodity.GRAIN.value], 42.0)

        believed_grain = self.player.knowledge.believed_prices["dunmere"][Commodity.GRAIN.value]
        self.assertEqual(believed_grain.age_in_days, 2)
        self.assertEqual(believed_grain.credibility, 0.95)

    def test_guild_market_corner_domino_and_outsider_surcharge(self):
        """Verify scarcity triggers GUILD_MARKET_CORNER and imposes 25% cartel surcharge on outsiders."""
        engine = SimulationEngine(seed=42)
        player = engine.player
        world = engine.world
        ledger = engine.ledger

        kraghold = world.get_city("kraghold")
        iron_spire = world.get_guild("guild_iron_spire")

        # Deplete weapons in Kraghold to trigger scarcity (< 35% of target)
        kraghold.inventory[Commodity.WEAPONS.value] = 5.0
        kraghold.target_inventory[Commodity.WEAPONS.value] = 50.0
        kraghold.set_cause("inventory.Weapons", "evt_mine_strike")

        # Tick domino engine for 2 days to trigger condition
        engine.domino_engine.tick_day(1)
        engine.domino_engine.tick_day(2)

        self.assertGreaterEqual(iron_spire.cartel_embargo_until, 2)

        # Verify player is outsider to Iron-Spire
        self.assertEqual(player.get_guild_standing("guild_iron_spire"), GuildStanding.OUTSIDER)

        # Player visits Kraghold to buy Weapons
        player.current_city = "kraghold"
        player.gold = 500.0

        base_price = kraghold.current_prices[Commodity.WEAPONS.value]
        success = player.buy_goods(Commodity.WEAPONS.value, 1.0, world, ledger, day=2)
        self.assertTrue(success)

        # Cost paid should include +25% cartel surcharge
        last_log = player.journey_log[-1]
        self.assertIn("+25% The Iron-Spire Consortium fee", last_log.summary)
        self.assertAlmostEqual(last_log.details["surcharge"], 0.25)

    def test_guild_supply_contract_fulfillment(self):
        """Verify accepting and delivering a commercial supply contract awards +20% bonus and standing."""
        rowen = self.world.get_guild("guild_rowen")
        self.assertGreater(len(rowen.active_contracts), 0)
        contract = rowen.active_contracts[0]

        # Accept contract
        acc_success, _ = self.player.accept_guild_contract(contract, day=1)
        self.assertTrue(acc_success)
        self.assertIn(contract, self.player.guild_contracts)

        # Move to target city with cargo
        self.player.current_city = contract.target_city_id
        target_city = self.world.get_city(contract.target_city_id)
        self.player.inventory[contract.commodity] = contract.quantity

        gold_before = self.player.gold
        standing_before = self.player.get_guild_standing(contract.guild_id)

        # Complete contract
        comp_success, comp_msg = self.player.complete_guild_contract(contract, self.world, self.ledger, day=5)
        self.assertTrue(comp_success)
        self.assertTrue(contract.completed)
        self.assertEqual(self.player.inventory[contract.commodity], 0.0)

        spot_price = target_city.current_prices[contract.commodity]
        expected_payout = contract.quantity * spot_price * 1.20
        self.assertAlmostEqual(self.player.gold, gold_before + expected_payout, delta=0.5)
        self.assertEqual(self.player.get_guild_standing(contract.guild_id), standing_before + 1)

    def test_day_30_tallage_audit_and_tax_sheltering(self):
        """Verify the Spice and Wolf inventory sheltering trick (65% customary write-down) vs honest and evasion."""
        # 1. Honest Declaration: 100% tax paid, standing raised
        p1 = Player(name="Honest Lawrence", start_city="oakhaven", gold=200.0, world=self.world)
        p1.guild_bank_balances["guild_rowen"] = 300.0
        p1.inventory[Commodity.GRAIN.value] = 10.0  # worth ~150g

        res_honest = p1.conduct_tallage_audit(self.world, self.ledger, declaration_type="HONEST_100", day=30)
        self.assertFalse(res_honest["audit_caught"])
        self.assertEqual(res_honest["wealth_sheltered"], 0.0)
        self.assertGreater(res_honest["tithe_paid"], 0.0)

        # 2. Customary Book-Value Write-Down (65%): Shelters ~35% of wealth
        p2 = Player(name="Shrewd Lawrence", start_city="oakhaven", gold=50.0, world=self.world)
        p2.guild_bank_balances["guild_rowen"] = 100.0
        # Lawrence converted liquid cash into 30 units of grain before Day 30!
        p2.inventory[Commodity.GRAIN.value] = 30.0  # worth ~450g

        res_shelter = p2.conduct_tallage_audit(
            self.world, self.ledger, declaration_type="CUSTOMARY_65", day=30, rng=random.Random(101)
        )
        self.assertFalse(res_shelter["audit_caught"])
        self.assertGreater(res_shelter["wealth_sheltered"], 50.0)
        # Sheltered wealth must be ~35% of physical assets
        physical_val = res_shelter["true_physical_assets"]
        self.assertAlmostEqual(res_shelter["wealth_sheltered"], physical_val * 0.35, delta=1.0)

        # 3. Aggressive Evasion (30%): Caught by audit, slapped with fines and penalties
        p3 = Player(name="Reckless Lawrence", start_city="oakhaven", gold=50.0, world=self.world)
        p3.inventory[Commodity.WEAPONS.value] = 20.0  # worth ~600g
        p3.guild_standing["guild_rowen"] = GuildStanding.ASSOCIATE_FACTOR

        # Use fixed RNG that triggers audit (roll < 0.55)
        rng_fail = random.Random(1)
        res_evasion = p3.conduct_tallage_audit(
            self.world, self.ledger, declaration_type="AGGRESSIVE_30", day=30, rng=rng_fail
        )
        self.assertTrue(res_evasion["audit_caught"])
        self.assertGreater(res_evasion["punitive_fine"], 0.0)
        self.assertEqual(p3.get_guild_standing("guild_rowen"), GuildStanding.OUTSIDER)

    def test_chronicle_payload_guild_export(self):
        """Verify export_chronicle_payload exports comprehensive guild_status."""
        sim = SimulationEngine(seed=42)
        sim.player.guild_bank_balances["guild_rowen"] = 250.0
        sim.player.take_promissory_loan(sim.world.get_guild("guild_rowen"), 100.0, sim.world, sim.ledger, day=1)
        sim.player.conduct_tallage_audit(sim.world, sim.ledger, declaration_type="CUSTOMARY_65", day=30)

        payload = export_chronicle_payload(sim, output_filepath="test_month_1_payload.json")
        self.assertIn("guild_status", payload)

        g_status = payload["guild_status"]
        self.assertIn("guild_memberships", g_status)
        self.assertIn("bank_balances", g_status)
        # Bank balance had 10% auto-tithe deducted during tallage: 250.0 - 25.0 = 225.0
        self.assertAlmostEqual(g_status["bank_balances"]["guild_rowen"], 225.0)
        self.assertIn("credit_history", g_status)
        self.assertGreaterEqual(len(g_status["credit_history"]), 1)
        self.assertIn("day_30_tallage_audit", g_status)
        self.assertEqual(g_status["day_30_tallage_audit"]["declaration_type"], "CUSTOMARY_65")

    def test_tallage_independent_of_city_customs_posture(self):
        """
        Verify that Guild Tallage is an internal merchant guild assessment,
        completely decoupled from the host city's municipal customs posture (Lax, Customary, or Crackdown).
        """
        city = self.world.get_city("oakhaven")
        # Test across all municipal customs postures
        for posture in [CustomsPosture.LAX, CustomsPosture.CUSTOMARY, CustomsPosture.CRACKDOWN]:
            city.customs_posture = posture
            p = Player(name=f"Merchant_{posture.value}", start_city="oakhaven", gold=50.0, world=self.world)
            p.inventory[Commodity.GRAIN.value] = 20.0
            # Customary 65% declaration with fixed RNG roll (0.581)
            res = p.conduct_tallage_audit(
                self.world, self.ledger, declaration_type="CUSTOMARY_65", day=30, rng=random.Random(101)
            )
            # The audit outcome must be identical regardless of city gatehouse posture
            self.assertFalse(res["audit_caught"])
            self.assertAlmostEqual(res["declared_rate"], 0.65)
            self.assertGreater(res["wealth_sheltered"], 0.0)


if __name__ == "__main__":
    unittest.main()
