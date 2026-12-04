"""
Unit tests for the 12-event Oregon Trail Road Crisis Deck (deduplication,
bandit cap, and outpost terrain weighting) and Asynchronous City Drop-Off Orders
(Wheelwright, Livery, and Rural Mill parallel background timers & departure locks).
"""

import random
import unittest

from engine.models import (
    Commodity,
    Road,
    City,
    SettlementTier,
    RoadTerrain,
    WeatherType,
    RuralFacilityType,
)
from engine.mercenaries import Mercenary, MercenaryTrait
from engine.simulation import SimulationEngine
from engine.crises import (
    ALL_CRISIS_TYPES,
    check_and_generate_road_crisis,
    resolve_road_crisis,
    CrisisResolution,
)


class TestCrisesAndLayovers(unittest.TestCase):

    def test_per_journey_deduplication_and_bandit_cap(self):
        """
        Verify check_and_generate_road_crisis never repeats the same crisis_type twice
        on the same journey leg, caps BANDIT_TOLL at most once per leg, and resets
        crises_seen_this_leg on arrival / next start_travel.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        road = sim.world.get_road("road_oakhaven_vaelis")
        player = sim.player
        player.start_travel("vaelis", sim.world, day=1)

        seen_types = []
        rng = random.Random(101)
        # Draw up to 20 forced crises on the same leg -> deck cannot repeat any type!
        for d in range(1, 20):
            crisis = check_and_generate_road_crisis(
                road, player, day=d, world=sim.world, rng=rng, force_trigger=True
            )
            if crisis is None:
                break
            seen_types.append(crisis.crisis_type)

        self.assertGreaterEqual(len(seen_types), 6)
        self.assertEqual(len(seen_types), len(set(seen_types)), f"Duplicate crises in same leg: {seen_types}")
        self.assertLessEqual(seen_types.count("BANDIT_TOLL"), 1)

        # Arriving resets leg deduplication (clear departure lock & complete leg)
        player.current_city = "vaelis"
        player.current_road = None
        player.start_travel("oakhaven", sim.world, day=10)
        self.assertEqual(len(player.crises_seen_this_leg), 0)

    def test_outpost_trail_weights_terrain_over_bandits(self):
        """
        Verify rough isolated OUTPOST trails heavily favor terrain/weather/animal/supply
        crises over BANDIT_TOLL, keeping outpost road_quality low without repetitive bandit spam.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        outpost = City(
            city_id="outpost_crag",
            name="High Crag Camp",
            title_desc="Remote mining camp",
            inventory={c.value: 20.0 for c in Commodity},
            target_inventory={c.value: 30.0 for c in Commodity},
            base_production={c.value: 2.0 for c in Commodity},
            base_consumption={c.value: 1.0 for c in Commodity},
            current_production={c.value: 2.0 for c in Commodity},
            current_consumption={c.value: 1.0 for c in Commodity},
            base_prices={c.value: 20.0 for c in Commodity},
            current_prices={c.value: 20.0 for c in Commodity},
            elasticity={c.value: 1.0 for c in Commodity},
            tier=SettlementTier.OUTPOST,
        )
        sim.world.cities[outpost.city_id] = outpost

        rough_trail = Road(
            road_id="trail_krag_outpost",
            name="Krag-Outpost Spur",
            city_a="kraghold",
            city_b=outpost.city_id,
            distance_days=2.5,
            road_quality=0.20,
            danger_level=0.55,
            terrain_type=RoadTerrain.CRAG_HIGHLANDS,
            is_rural_spur=True,
        )
        sim.world.roads[rough_trail.road_id] = rough_trail

        rng = random.Random(77)
        counts = {}
        for i in range(400):
            sim.player.crises_seen_this_leg.clear()
            c = check_and_generate_road_crisis(
                rough_trail, sim.player, day=2, world=sim.world, rng=rng, force_trigger=True
            )
            counts[c.crisis_type] = counts.get(c.crisis_type, 0) + 1

        bandit_share = counts.get("BANDIT_TOLL", 0) / 400.0
        self.assertLess(bandit_share, 0.12, f"Outpost bandit share too high: {bandit_share:.2%}")
        self.assertGreater(counts.get("ROCKSLIDE_SWITCHBACK", 0), 60)
        # Ensure deep-timber / fen-only crises did NOT spawn on CRAG_HIGHLANDS
        self.assertEqual(counts.get("FALLEN_TIMBER_DEADFALL", 0), 0)
        self.assertEqual(counts.get("SINKHOLE_CORDUROY_ROT", 0), 0)

    def test_all_12_road_crises_construct_and_resolve_cleanly(self):
        """
        Verify all 12 Oregon Trail road crisis types construct and resolve cleanly
        across options 1, 2, 3 with expected mercenary trait & supply effects.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        player = sim.player
        player.gold = 500.0
        player.inventory[Commodity.GRAIN.value] = 10.0
        player.inventory[Commodity.TIMBER.value] = 10.0
        player.inventory[Commodity.SALT_SPICE.value] = 5.0
        player.mercenaries.extend([
            Mercenary("m_mule", "Tarn Mule-Hand", 5.0, 5, traits=[MercenaryTrait.MULE_WHISPERER.value]),
            Mercenary("m_vet", "Hagen Old-Pike", 6.0, 6, traits=[MercenaryTrait.VETERAN.value]),
            Mercenary("m_sup", "Pietr Charm-Bearer", 4.0, 4, traits=[MercenaryTrait.SUPERSTITIOUS.value]),
            Mercenary("m_grd", "Vorn Coin-Hungry", 5.0, 5, traits=[MercenaryTrait.GREEDY.value]),
            Mercenary("m_stk", "Nim Quick-Pocket", 4.0, 4, traits=[MercenaryTrait.STICKY_FINGERED.value]),
        ])

        road = sim.world.get_road("road_oakhaven_kraghold")
        player.current_city = None
        player.current_road = road.road_id
        player.target_city = "kraghold"

        from engine.crises import RoadCrisis, CrisisOption
        rng = random.Random(12)
        for ctype in ALL_CRISIS_TYPES:
            for opt in (1, 2, 3):
                dummy = RoadCrisis(
                    crisis_id=f"c_{ctype}_{opt}",
                    crisis_type=ctype,
                    title=f"Test {ctype}",
                    description="Test",
                    danger_level=0.4,
                    options=[
                        CrisisOption(1, "Opt1", "", ""),
                        CrisisOption(2, "Opt2", "", ""),
                        CrisisOption(3, "Opt3", "", ""),
                    ],
                    metadata={"demanded_toll": 30.0},
                )
                res = resolve_road_crisis(dummy, opt, player, road, day=2, rng=rng)
                self.assertIsInstance(res, CrisisResolution)
                self.assertTrue(len(res.outcome_summary) > 10)

    def test_async_parallel_dropoff_orders_lock_and_complete(self):
        """
        Verify dropping off horse at Livery (2d) and wagon at Wheelwright (3d) takes
        0 instant days, blocks departure, and completes both in parallel after 3 single-day steps.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        sim.domino_engine.next_shock_day = 999
        oak = sim.world.get_city("oakhaven")
        player = sim.player
        player.gold = 500.0
        player.wagon_condition = 55.0
        player.draft_animal.stamina = 20.0
        player.draft_animal.shoe_condition = 30.0
        player.draft_animal.thrown_shoe = True

        # Drop off BOTH horse (2 days) and wagon (3 days) on Day 1 -> must take 0 instant days!
        ok_h, _ = player.start_livery_order(
            feed_type="PRIME_OATS", city=oak, day=sim.current_day, duration_days=2, include_farrier=True
        )
        ok_w, _ = player.start_wagon_order(
            order_type="OVERHAUL",
            city=oak,
            day=sim.current_day,
            cost=60.0,
            duration_days=3,
            target_condition=100.0,
            repair_amount=45.0,
            description="Complete Overhaul",
        )
        self.assertTrue(ok_h)
        self.assertTrue(ok_w)
        self.assertEqual(sim.current_day, 1)  # 0 instant days consumed!

        # Departure must be LOCKED while orders are active
        locked, reasons = player.has_departure_lock()
        self.assertTrue(locked)
        self.assertEqual(len(reasons), 2)
        self.assertFalse(player.start_travel("kraghold", sim.world, day=1))

        # Day 1 -> Day 2 (1 day elapsed): neither completed yet
        t1 = sim.step_one_day(skip_crisis_check=True)
        self.assertEqual(len(t1["completed_orders"]), 0)
        self.assertIsNotNone(player.active_livery_order)
        self.assertIsNotNone(player.active_wagon_order)

        # Day 2 -> Day 3 (2 days elapsed): Livery finished! Wagon still has 1d left -> still locked
        t2 = sim.step_one_day(skip_crisis_check=True)
        self.assertEqual(len(t2["completed_orders"]), 1)
        self.assertIsNone(player.active_livery_order)
        self.assertAlmostEqual(player.draft_animal.stamina, 100.0, places=1)
        self.assertEqual(player.draft_animal.shoe_condition, 100.0)
        self.assertFalse(player.draft_animal.thrown_shoe)
        self.assertTrue(player.has_departure_lock()[0])

        # Day 3 -> Day 4 (3 days elapsed): Wheelwright overhaul finished! Departure unlocked!
        t3 = sim.step_one_day(skip_crisis_check=True)
        self.assertEqual(len(t3["completed_orders"]), 1)
        self.assertIsNone(player.active_wagon_order)
        self.assertAlmostEqual(player.wagon_condition, 100.0, places=1)
        self.assertFalse(player.has_departure_lock()[0])
        self.assertTrue(player.start_travel("kraghold", sim.world, day=sim.current_day))

    def test_async_mill_order_and_emergency_early_pull(self):
        """
        Verify asynchronous mill drop-off runs in 0 instant days and delivers Fine Flour after 1 day,
        and pull_gear_out_early unlocks departure immediately.
        """
        sim = SimulationEngine(seed=42, warmup_days=0)
        sim.domino_engine.next_shock_day = 999
        oak = sim.world.get_city("oakhaven")
        oak.facility_type = RuralFacilityType.WATERMILL
        oak.facility_fee_gold = 4.0

        player = sim.player
        player.gold = 300.0
        player.inventory[Commodity.GRAIN.value] = 15.0

        ok_m, _ = player.start_mill_order(oak, quantity=10.0, day=sim.current_day)
        self.assertTrue(ok_m)
        self.assertEqual(sim.current_day, 1)
        self.assertAlmostEqual(player.inventory[Commodity.GRAIN.value], 5.0, places=1)
        self.assertAlmostEqual(player.inventory[Commodity.FINE_FLOUR.value], 0.0, places=1)

        # Also start a 3-day upgrade so we test emergency pull-out
        player.start_wagon_order(
            order_type="UPGRADE",
            city=oak,
            day=sim.current_day,
            cost=60.0,
            duration_days=3,
            upgrade_name="WAXED_CANVAS_TILT",
            description="Waxed Canvas Tilt",
        )
        self.assertTrue(player.has_departure_lock()[0])

        # 1 day step completes the mill batch!
        t1 = sim.step_one_day(skip_crisis_check=True)
        self.assertIsNone(player.active_mill_order)
        self.assertAlmostEqual(player.inventory[Commodity.FINE_FLOUR.value], 10.0, places=1)
        self.assertTrue(any("Mill Completed" in a for a in t1["completed_orders"]))

        # Pull wagon out early -> unlocks departure immediately, forfeiting unfinished upgrade
        ok_pull, _ = player.pull_gear_out_early(sim.current_day, sim.ledger)
        self.assertTrue(ok_pull)
        self.assertFalse(player.has_departure_lock()[0])
        self.assertNotIn("WAXED_CANVAS_TILT", player.wagon_upgrades)
        self.assertTrue(player.start_travel("kraghold", sim.world, day=sim.current_day))


if __name__ == "__main__":
    unittest.main()
