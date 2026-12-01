"""
Unit tests for Living Draft Animals & Livery/Farrier Care, plus Extensible
Ephemeral "Town Fevers" (Base Class + @register_town_fever Registry).

Tests:
1. Draft animal stamina drain under heavy load & FORCED_MARCH, <25% FOOTSORE
   speed penalty (-30%), Livery Stable rest (STANDARD +45%, PRIME_OATS +85%
   & 2-day Well-Fed +10% speed buff), and Farrier shoe restoration (100%),
   all leaving `player.inventory` untouched.
2. Draft animal profiles & Horse-Fair swaps (`HEAVY_OX_TEAM` 80 stone & half
   mud drain, `MOUNTAIN_MULES` +15% crag speed & `Mule-Whisperer` synergy),
   capacity checks, and `DRAFT_TEAM_UPGRADED` / `HORSE_SHOE_THROWN` ledgering.
3. `@register_town_fever` registry extensibility (all 4 built-in archetypes +
   dynamically registering a custom subclass without modifying engine/UI loops).
4. `PYRITE_TULIP_MANIA`: multi-day paper lot speculation, crowd sentiment
   investigation clues, `RivalCaptain` participation, profitable cash-out
   (`PYRITE_BUBBLE_CASHED_OUT`), collapse crash (`CAUGHT_IN_MANIA_CRASH`),
   and strict zero-inventory bloat (`player.inventory` completely unchanged).
5. `CURRENCY_DEBASEMENT_SPECULATION`: Assayer inquiry exposes true decree lean,
   multi-day resolution pays winning gold contract (`CURRENCY_SPECULATION_COUP`),
   and strict zero-inventory bloat.
6. `SEALED_CUSTOMS_AUCTION` & `CARAVAN_ARRIVAL_UNDERWRITING`: `Smuggler` guard
   bribe narrows crate range, gold-only auction win, destroyed-bridge asymmetric
   `2:1` underwriting wager (`UNDERWRITING_WAGER_WON`).
7. `export_chronicle_payload` exports `draft_animal_status`, `town_fevers`,
   `animal_and_speculation_events`, and Chronicler prompt guidance.
"""

import random
import unittest
from typing import Dict, List, Optional, Any

from engine.models import (
    Commodity,
    DraftAnimalType,
    AnimalHealthStatus,
    CaravanPace,
    RoadTerrain,
    BridgeStatus,
    CrossingType,
)
from engine.mercenaries import Mercenary, MercenaryTrait
from engine.simulation import SimulationEngine
from engine.speculation import (
    ActiveTownFever,
    FeverAction,
    TOWN_FEVER_REGISTRY,
    register_town_fever,
    TownFeverManager,
)
from chronicler_exporter import export_chronicle_payload


class TestDraftAndSpeculation(unittest.TestCase):

    def test_draft_animal_stamina_drain_forced_march_and_livery_recovery(self):
        """
        Verify draft stamina drains faster under heavy load + FORCED_MARCH,
        triggers -30% FOOTSORE speed penalty below 25% stamina, and recovers via
        Livery Stable & Farrier without modifying wagon cargo inventory.
        """
        sim_light = SimulationEngine(seed=42, warmup_days=0)
        sim_heavy = SimulationEngine(seed=42, warmup_days=0)

        p_light = sim_light.player
        p_heavy = sim_heavy.player
        p_heavy.inventory[Commodity.GRAIN.value] = 55.0

        p_light.start_travel("vaelis", sim_light.world, day=1, pace=CaravanPace.STEADY)
        p_heavy.start_travel("vaelis", sim_heavy.world, day=1, pace=CaravanPace.FORCED_MARCH)

        p_light.tick_day(sim_light.world, sim_light.ledger, day=1)
        p_heavy.tick_day(sim_heavy.world, sim_heavy.ledger, day=1)

        light_loss = 100.0 - p_light.draft_animal.stamina
        heavy_loss = 100.0 - p_heavy.draft_animal.stamina
        self.assertGreater(light_loss, 8.0)
        self.assertGreater(heavy_loss, light_loss * 1.8)

        # Verify <25% stamina incurs FOOTSORE and -30% speed multiplier
        road = sim_heavy.world.get_road("road_oakhaven_vaelis")
        p_heavy.draft_animal.stamina = 100.0
        p_heavy.draft_animal.health_status = AnimalHealthStatus.SOUND
        normal_mult = p_heavy.draft_animal.get_travel_speed_multiplier(road, day=2)
        self.assertAlmostEqual(normal_mult, 1.0, places=2)

        p_heavy.draft_animal.stamina = 18.0
        p_heavy.draft_animal.health_status = AnimalHealthStatus.FOOTSORE
        footsore_mult = p_heavy.draft_animal.get_travel_speed_multiplier(road, day=2)
        self.assertAlmostEqual(footsore_mult, 0.70, places=2)

        # Livery Standard Rest (3g, +45% stamina) and Prime Oats (10g, +85% + 2-day Well-Fed +10%)
        inv_snapshot = dict(p_heavy.inventory)
        oak = sim_heavy.world.get_city("oakhaven")
        p_heavy.current_city = "oakhaven"
        p_heavy.current_road = None

        ok_std, _, _ = p_heavy.livery_rest_animal("STANDARD", oak, day=3, ledger=sim_heavy.ledger)
        self.assertTrue(ok_std)
        self.assertAlmostEqual(p_heavy.draft_animal.stamina, 63.0, places=1)
        self.assertEqual(p_heavy.draft_animal.health_status, AnimalHealthStatus.SOUND)

        # Test Prime Oats curing LAME + granting Well-Fed (+10% speed)
        p_heavy.draft_animal.stamina = 10.0
        p_heavy.draft_animal.health_status = AnimalHealthStatus.LAME
        ok_oats, _, _ = p_heavy.livery_rest_animal("PRIME_OATS", oak, day=4, ledger=sim_heavy.ledger)
        self.assertTrue(ok_oats)
        self.assertAlmostEqual(p_heavy.draft_animal.stamina, 95.0, places=1)
        self.assertEqual(p_heavy.draft_animal.health_status, AnimalHealthStatus.SOUND)
        self.assertTrue(p_heavy.draft_animal.is_well_fed(day=5))
        self.assertAlmostEqual(p_heavy.draft_animal.get_travel_speed_multiplier(road, day=5), 1.10, places=2)

        # Test Farrier restores 100% shoe condition and clears thrown_shoe
        p_heavy.draft_animal.shoe_condition = 15.0
        p_heavy.draft_animal.thrown_shoe = True
        ok_far, _ = p_heavy.farrier_shoe_animal(oak, day=5, ledger=sim_heavy.ledger)
        self.assertTrue(ok_far)
        self.assertEqual(p_heavy.draft_animal.shoe_condition, 100.0)
        self.assertFalse(p_heavy.draft_animal.thrown_shoe)

        # Cargo inventory never bloated or touched by livery/farrier care
        self.assertEqual(p_heavy.inventory, inv_snapshot)

    def test_draft_animal_profiles_swaps_and_mule_whisperer_synergy(self):
        """
        Verify Horse-Fair swaps (HEAVY_OX_TEAM 80st + half mud drain, MOUNTAIN_MULES +15%
        crag speed + Mule-Whisperer bonus), capacity safety guard, and ledger events.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        player = sim.player
        player.gold = 500.0
        oak = sim.world.get_city("oakhaven")

        # 1. Swap to Heavy Ox-Team -> 80.0 capacity & half mud drain
        ok_ox, _ = player.swap_draft_animal(DraftAnimalType.HEAVY_OX_TEAM, oak, day=2, ledger=sim.ledger)
        self.assertTrue(ok_ox)
        self.assertEqual(player.capacity, 80.0)
        self.assertEqual(player.draft_animal.animal_type, DraftAnimalType.HEAVY_OX_TEAM)

        # Compare mud drain vs fresh Cart-Horse on a FEN_MARSHLAND road
        fen_road = sim.world.get_road("road_oakhaven_dunmere")
        fen_road.terrain_type = RoadTerrain.FEN_MARSHLAND

        sim_horse = SimulationEngine(seed=42, warmup_days=0)
        sim_horse.world.get_road("road_oakhaven_dunmere").terrain_type = RoadTerrain.FEN_MARSHLAND
        sim_horse.player.start_travel("dunmere", sim_horse.world, day=2)
        sim_horse.player.tick_day(sim_horse.world, sim_horse.ledger, day=2)
        horse_mud_drain = 100.0 - sim_horse.player.draft_animal.stamina

        player.start_travel("dunmere", sim.world, day=2)
        player.tick_day(sim.world, sim.ledger, day=2)
        ox_mud_drain = 100.0 - player.draft_animal.stamina
        self.assertLess(ox_mud_drain, horse_mud_drain * 0.55)

        # 2. Cannot swap down to Mountain Mules (50st) while carrying 55st cargo
        player.current_city = "oakhaven"
        player.current_road = None
        player.inventory[Commodity.GRAIN.value] = 55.0
        ok_fail, msg_fail = player.swap_draft_animal(DraftAnimalType.MOUNTAIN_MULES, oak, day=3, ledger=sim.ledger)
        self.assertFalse(ok_fail)
        self.assertIn("50", msg_fail)

        # Unload cargo and swap cleanly -> +15% crag speed + Mule-Whisperer bonus
        player.inventory[Commodity.GRAIN.value] = 10.0
        ok_mule, _ = player.swap_draft_animal(DraftAnimalType.MOUNTAIN_MULES, oak, day=3, ledger=sim.ledger)
        self.assertTrue(ok_mule)
        self.assertEqual(player.capacity, 50.0)

        crag_road = sim.world.get_road("road_oakhaven_kraghold")
        crag_road.terrain_type = RoadTerrain.CRAG_HIGHLANDS
        self.assertAlmostEqual(
            player.draft_animal.get_travel_speed_multiplier(crag_road, day=4, has_mule_whisperer=False),
            1.15,
            places=2,
        )
        self.assertGreater(
            player.draft_animal.get_travel_speed_multiplier(crag_road, day=4, has_mule_whisperer=True),
            1.25,
        )

        # Verify DRAFT_TEAM_UPGRADED events recorded in ledger
        up_evts = [e for e in sim.ledger.get_all_events() if e.event_type == "DRAFT_TEAM_UPGRADED"]
        self.assertEqual(len(up_evts), 2)

    def test_town_fever_registry_extensibility(self):
        """
        Verify @register_town_fever registers all 4 core archetypes and allows dropping
        in a brand-new custom fever subclass dynamically without touching engine/UI code.
        """
        for expected_key in (
            "PYRITE_TULIP_MANIA",
            "CURRENCY_DEBASEMENT_SPECULATION",
            "SEALED_CUSTOMS_AUCTION",
            "CARAVAN_ARRIVAL_UNDERWRITING",
        ):
            self.assertIn(expected_key, TOWN_FEVER_REGISTRY)

        @register_town_fever
        class _DummyCustomFever(ActiveTownFever):
            fever_type = "TEST_DUMMY_FEVER"

            @classmethod
            def create_instance(cls, city, world, day, rng):
                return cls("f_dummy", "Dummy Event", "Extensible test", city.city_id, city.name, day, 2)

            def get_status_panel(self, player, world, day):
                return {"title": self.title, "subtitle": self.subtitle, "days_left": 2, "status_lines": [], "position_lines": [], "clues": []}

            def get_available_actions(self, player, world, day):
                return [FeverAction(action_id="NOP", label="Wait", description="Wait")]

            def execute_action(self, action_id, player, world, ledger, day, amount=1.0, rng=None):
                return {"success": True, "advances_day": False, "message": "OK"}

            def investigate_clue(self, player, world, ledger, day, rng=None):
                return {"success": True, "message": "Clue"}

            def on_day_tick(self, city, world, ledger, day, player=None, caravans=None, rng=None):
                return None

            def resolve_payout(self, player, world, ledger, day, rng=None):
                return {"status": "RESOLVED"}

        try:
            sim = SimulationEngine(seed=42, warmup_days=0)
            oak = sim.world.get_city("oakhaven")
            mgr = TownFeverManager(seed=7)
            spawned = mgr.spawn_fever(oak, sim.world, day=1, fever_type="TEST_DUMMY_FEVER")
            self.assertIsNotNone(spawned)
            self.assertEqual(spawned.fever_type, "TEST_DUMMY_FEVER")
        finally:
            TOWN_FEVER_REGISTRY.pop("TEST_DUMMY_FEVER", None)

    def test_pyrite_tulip_mania_multi_day_clues_cashout_crash_and_zero_inventory(self):
        """
        Verify PYRITE_TULIP_MANIA multi-day appreciation, crowd-sentiment clues,
        RivalCaptain speculation, profitable cash-out, collapse crash, and zero inventory bloat.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        sim.domino_engine.next_shock_day = 999
        sim.fever_manager.active_fevers.clear()
        oak = sim.world.get_city("oakhaven")
        player = sim.player
        player.gold = 600.0
        inv_before = dict(player.inventory)

        # Ensure a RivalCaptain is in Oakhaven so we test rival mania participation
        rival = sim.caravans[0]
        rival.state = "IN_CITY"
        rival.current_city = "oakhaven"
        rival.gold = 600.0

        fever = sim.fever_manager.spawn_fever(oak, sim.world, day=1, fever_type="PYRITE_TULIP_MANIA")
        self.assertIsNotNone(fever)
        start_price = fever.lot_price

        # Buy 5 chits & gauge crowd sentiment (5g)
        res_buy = fever.execute_action("BUY_LOT", player, sim.world, sim.ledger, day=1, amount=5)
        self.assertTrue(res_buy["success"])
        self.assertEqual(fever.player_lots, 5)
        self.assertEqual(player.inventory, inv_before)

        res_clue = fever.execute_action("INVESTIGATE", player, sim.world, sim.ledger, day=1)
        self.assertTrue(res_clue["success"])
        self.assertTrue(len(fever.clues_discovered) == 1)

        # Tick 2 days so price surges, then cash out profitably before collapse
        fever.on_day_tick(oak, sim.world, sim.ledger, day=2, player=player, caravans=[rival], rng=random.Random(9))
        self.assertGreater(fever.lot_price, start_price)
        res_cash = fever.execute_action("CASH_OUT", player, sim.world, sim.ledger, day=2)
        self.assertTrue(res_cash["success"])
        self.assertGreater(res_cash["net_profit"], 0.0)
        self.assertEqual(player.inventory, inv_before)
        self.assertIn("PYRITE_BUBBLE_CASHED_OUT", [e.event_type for e in sim.ledger.get_all_events()])

        # Spawn second bubble and intentionally ride through collapse (-80% pop)
        sim2 = SimulationEngine(seed=11, warmup_days=0)
        oak2 = sim2.world.get_city("oakhaven")
        sim2.player.gold = 500.0
        inv2_before = dict(sim2.player.inventory)
        fever2 = sim2.fever_manager.spawn_fever(oak2, sim2.world, day=1, fever_type="PYRITE_TULIP_MANIA")
        fever2.pop_threshold = 0.55
        fever2.execute_action("BUY_LOT", sim2.player, sim2.world, sim2.ledger, day=1, amount=5)

        for d in range(2, 6):
            if fever2.status == "ACTIVE":
                fever2.on_day_tick(oak2, sim2.world, sim2.ledger, day=d, player=sim2.player, rng=random.Random(d))
        self.assertEqual(fever2.status, "COLLAPSED")
        self.assertIn("CAUGHT_IN_MANIA_CRASH", [e.event_type for e in sim2.ledger.get_all_events()])
        self.assertEqual(sim2.player.inventory, inv2_before)

    def test_currency_debasement_investigation_and_decree_payout(self):
        """
        Verify CURRENCY_DEBASEMENT_SPECULATION Assayer inquiry reveals the true Chancery decree lean
        and pays winning gold contracts upon decree day without touching player.inventory.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        sim.fever_manager.active_fevers.clear()
        oak = sim.world.get_city("oakhaven")
        sim.player.gold = 400.0
        inv_before = dict(sim.player.inventory)

        fever = sim.fever_manager.spawn_fever(oak, sim.world, day=1, fever_type="CURRENCY_DEBASEMENT_SPECULATION")
        self.assertIsNotNone(fever)

        # Investigate (10g) -> tells exact lean
        clue_res = fever.execute_action("INVESTIGATE", sim.player, sim.world, sim.ledger, day=1)
        self.assertTrue(clue_res["success"])
        lean = clue_res["decree_lean"]
        self.assertEqual(lean, fever.true_decree)

        # Commit 100g on the winning side based on earned assay intelligence
        win_action = "STAKE_UNCLIPPED" if lean == "RECALL_REVALUE" else "STAKE_NEW_BILLS"
        stake_res = fever.execute_action(win_action, sim.player, sim.world, sim.ledger, day=1, amount=100.0)
        self.assertTrue(stake_res["success"])
        gold_after_stake = sim.player.gold

        # Advance until expiry decree day
        for d in range(2, fever.expiry_day + 2):
            if fever.status == "ACTIVE":
                fever.on_day_tick(oak, sim.world, sim.ledger, day=d, player=sim.player, rng=random.Random(d))

        self.assertEqual(fever.status, "RESOLVED")
        self.assertGreater(sim.player.gold, gold_after_stake + 150.0)
        self.assertEqual(sim.player.inventory, inv_before)
        self.assertIn("CURRENCY_SPECULATION_COUP", [e.event_type for e in sim.ledger.get_all_events()])

    def test_sealed_customs_auction_and_caravan_underwriting(self):
        """
        Verify:
        - SEALED_CUSTOMS_AUCTION Smuggler retainer lowers bribe to 5g, reveals range,
          and winning bid settles strictly in gold.
        - CARAVAN_ARRIVAL_UNDERWRITING exploits destroyed-bridge intel at 2:1 odds.
        """
        # 1. Sealed Customs Auction
        sim = SimulationEngine(seed=42, warmup_days=0)
        sim.fever_manager.active_fevers.clear()
        oak = sim.world.get_city("oakhaven")
        sim.player.gold = 500.0
        sim.player.mercenaries.append(
            Mercenary("m_smug", "Nils Quiet-Hand", 5.0, 4, traits=[MercenaryTrait.SMUGGLER.value])
        )
        inv_before = dict(sim.player.inventory)

        auc = sim.fever_manager.spawn_fever(oak, sim.world, day=1, fever_type="SEALED_CUSTOMS_AUCTION")
        res_bribe = auc.execute_action("INVESTIGATE", sim.player, sim.world, sim.ledger, day=1)
        self.assertTrue(res_bribe["success"])
        self.assertEqual(res_bribe["cost"], 5.0)  # Smuggler discount!

        # Pick highest-value crate cleanly above rival_bid
        best_crate = max(auc.crates, key=lambda c: c["true_value"] - c["rival_bid"])
        bid_amt = round(best_crate["rival_bid"] + 2.0, 1)
        res_bid = auc.execute_action(f"BID_CRATE_{best_crate['index']}", sim.player, sim.world, sim.ledger, day=1, amount=bid_amt)
        self.assertTrue(res_bid["won"])
        self.assertEqual(sim.player.inventory, inv_before)

        # 2. Caravan Arrival Underwriting with Destroyed Deep-River Bridge
        sim2 = SimulationEngine(seed=42, warmup_days=0)
        sim2.fever_manager.active_fevers.clear()
        vaelis = sim2.world.get_city("vaelis")
        road = sim2.world.get_road("road_oakhaven_vaelis")
        road.crossing_type = CrossingType.DEEP_RIVER
        road.bridge_status = BridgeStatus.DESTROYED
        sim2.player.current_city = "vaelis"
        sim2.player.gold = 300.0
        sim2.player.knowledge.update_road_intel(road, day=1, source="Personal Travel")

        uw = sim2.fever_manager.spawn_fever(vaelis, sim2.world, day=2, fever_type="CARAVAN_ARRIVAL_UNDERWRITING")
        self.assertEqual(uw.target_road_id, road.road_id)
        # Fresh road log gives FREE confirmation
        free_clue = uw.execute_action("INVESTIGATE", sim2.player, sim2.world, sim2.ledger, day=2)
        self.assertTrue(free_clue["success"])
        self.assertIn("DESTROYED", free_clue["bridge_status"].upper())

        uw.execute_action("WAGER_TURNBACK", sim2.player, sim2.world, sim2.ledger, day=2, amount=100.0)
        gold_after_bet = sim2.player.gold
        uw.resolve_payout(sim2.player, sim2.world, sim2.ledger, day=5)
        self.assertAlmostEqual(sim2.player.gold, gold_after_bet + 200.0, places=2)
        self.assertIn("UNDERWRITING_WAGER_WON", [e.event_type for e in sim2.ledger.get_all_events()])

    def test_chronicler_export_includes_draft_animal_and_town_fevers(self):
        """Verify Chronicler payload exports draft animal state, fever history, and prompt instructions."""
        sim = SimulationEngine(seed=42, warmup_days=0)
        sim.fever_manager.active_fevers.clear()
        oak = sim.world.get_city("oakhaven")
        sim.player.gold = 400.0
        sim.player.swap_draft_animal(DraftAnimalType.HEAVY_OX_TEAM, oak, day=2, ledger=sim.ledger)
        fever = sim.fever_manager.spawn_fever(oak, sim.world, day=2, fever_type="PYRITE_TULIP_MANIA")
        fever.execute_action("BUY_LOT", sim.player, sim.world, sim.ledger, day=2, amount=2)
        fever.execute_action("CASH_OUT", sim.player, sim.world, sim.ledger, day=2)

        payload = export_chronicle_payload(sim)
        self.assertIn("draft_animal_status", payload)
        self.assertEqual(payload["draft_animal_status"]["animal_type"], DraftAnimalType.HEAVY_OX_TEAM.value)
        self.assertIn("town_fevers", payload)
        self.assertIn("animal_and_speculation_events", payload)
        ev_types = [e["event_type"] for e in payload["animal_and_speculation_events"]]
        self.assertIn("DRAFT_TEAM_UPGRADED", ev_types)
        self.assertIn("draft_animal_and_fevers_handling", payload["metadata"]["llm_prompt_instructions"])


if __name__ == "__main__":
    unittest.main()
