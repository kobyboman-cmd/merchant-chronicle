"""
Verification and Test Harness for the Headless Low-Fantasy Simulation Engine.
Executes a 30-day simulation with a multi-step causal cascade:
Mine Collapse -> Northern Truce -> Garrison Demobilization -> Rival Weapons Dump -> Player Observation & Investigation.
"""

from __future__ import annotations
import json
import os
import sys
import random

# Ensure UTF-8 output across Windows terminals
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from engine.simulation import SimulationEngine
from engine.models import Commodity
from chronicler_exporter import export_chronicle_payload


def setup_scripted_world_events(engine: SimulationEngine):
    """
    Schedules both:
    1. A fully verified local chain in Oakhaven (Heavy Rains -> Sawmill Flooding -> Timber Spike)
    2. The major 4-step geopolitical cascade across the realm:
       Mine Collapse -> Northern Truce -> Garrison Demobilization -> Rival Weapons Dump
    """
    ledger = engine.ledger

    # --- Day 1: Oakhaven Local Verified Chain ---
    # Step 1: Heavy Rains
    ledger.record_event(
        day=1,
        location_id="oakhaven",
        event_type="ROOT_SHOCK",
        mechanical_delta={"precipitation_index": 3.4, "river_flood_level": 1.8},
        truth_summary="Torrential autumn cloudbursts caused the King's River to breach its banks at Oakhaven.",
        parent_event_id=None,
        event_id="evt_00_heavy_rains",
        discovered_by_player=True,
        actors_involved=["River Watch", "Oakhaven Millers"],
    )

    # Step 2: Sawmill Stoppage (caused by flood)
    oakhaven = engine.world.get_city("oakhaven")
    from engine.economy import EconomyEngine
    # Flood damages mills, sweeps away 75 logs, and cuts production by 10
    old_timber_price, new_timber_price, shock_delta = EconomyEngine.apply_supply_shock(
        city=oakhaven,
        commodity=Commodity.TIMBER.value,
        inventory_loss=75.0,
        production_delta=-10.0,
    )

    ledger.record_event(
        day=2,
        location_id="oakhaven",
        event_type="SUPPLY_DISRUPTION",
        mechanical_delta={
            "production.Timber_delta": -10.0,
            "Timber_price_old": old_timber_price,
            "Timber_price_new": new_timber_price,
            "Timber_price_delta_pct": shock_delta["Timber_price_delta_pct"],
            "inventory_washed_away": 75.0,
        },
        truth_summary=f"Flooded timber flumes and submerged waterwheels forced Oakhaven lumber mills to halt log sawing, driving timber prices from {old_timber_price:.1f}g to {new_timber_price:.1f}g.",
        parent_event_id="evt_00_heavy_rains",
        event_id="evt_00_timber_spike",
        discovered_by_player=True,
        actors_involved=["Oakhaven Lumber Guild"],
    )

    # --- Day 3: Major Geopolitical Root Shock (Kraghold Mine Collapse) ---
    def day_3_mine_collapse(sim: SimulationEngine):
        kraghold = sim.world.get_city("kraghold")
        kraghold.current_production[Commodity.IRON_ORE.value] = 10.0
        kraghold.current_production[Commodity.WEAPONS.value] = 4.0
        kraghold.wealth = max(0.0, kraghold.wealth - 350.0)

        ledger.record_event(
            day=3,
            location_id="kraghold",
            event_type="ROOT_SHOCK",
            mechanical_delta={
                "production.Iron_Ore_delta": -15.0,
                "production.Weapons_delta": -6.0,
                "citadel_wealth_delta": -350.0,
                "shafts_collapsed": 2,
            },
            truth_summary="A seismic rockburst collapsed the lower Deepdelve shafts in Kraghold, cutting iron ore extraction by 60%.",
            parent_event_id=None,
            event_id="evt_01_mine_collapse",
            discovered_by_player=False,
            actors_involved=["Deepdelve Miners Guild", "Kraghold Forge Council"],
        )

    # --- Day 6: Political Shift (Truce Signed due to Iron Shortage) ---
    def day_6_northern_truce(sim: SimulationEngine):
        ledger.record_event(
            day=6,
            location_id="kraghold",
            event_type="POLITICAL_SHIFT",
            mechanical_delta={
                "hostility_index": -0.85,
                "armistice_terms_gold": 200.0,
            },
            truth_summary="Crippled by iron shortages for siege weapons, Kraghold's council concluded emergency peace talks and signed a non-aggression pact with northern hill clans.",
            parent_event_id="evt_01_mine_collapse",
            event_id="evt_02_northern_truce",
            discovered_by_player=False,
            actors_involved=["Kraghold Lord High Burgess", "Clan Chieftain Vorn"],
        )

    # --- Day 9: Demand Crash (Dunmere Border Garrison Demobilizes) ---
    def day_9_garrison_demobilize(sim: SimulationEngine):
        dunmere = sim.world.get_city("dunmere")
        dunmere.target_inventory[Commodity.WEAPONS.value] = 25.0  # was 90.0
        dunmere.current_consumption[Commodity.WEAPONS.value] = 1.0  # was 8.0
        dunmere.wealth = max(0.0, dunmere.wealth - 200.0)

        from engine.economy import EconomyEngine
        EconomyEngine.update_all_prices(dunmere)

        ledger.record_event(
            day=9,
            location_id="dunmere",
            event_type="DEMAND_CRASH",
            mechanical_delta={
                "target_inventory.Weapons": 25.0,
                "consumption.Weapons_delta": -7.0,
                "garrison_active_soldiers": -200,
                "quartermaster_procurement_rate": -0.85,
            },
            truth_summary="Following ratification of the northern truce, Dunmere's military governor stood down 200 frontier mercenaries and slashed fortress arms procurement by 85%.",
            parent_event_id="evt_02_northern_truce",
            event_id="evt_03_garrison_demobilize",
            discovered_by_player=False,
            actors_involved=["Dunmere Governor Sir Brand", "Frontier Cohort"],
        )

    # --- Day 14: Rival Dump & Market Crash (Alden dumps weapons at Dunmere) ---
    def day_14_alden_weapon_dump(sim: SimulationEngine):
        dunmere = sim.world.get_city("dunmere")
        alden = next(c for c in sim.caravans if c.caravan_id == "caravan_alden")

        dump_quantity = 55.0
        old_price = dunmere.current_prices[Commodity.WEAPONS.value]

        dunmere.inventory[Commodity.WEAPONS.value] += dump_quantity
        revenue = round(dump_quantity * old_price * 0.65, 2)
        dunmere.wealth = max(0.0, dunmere.wealth - revenue)
        alden.gold += revenue

        from engine.economy import EconomyEngine
        new_price = EconomyEngine.calculate_price(dunmere, Commodity.WEAPONS.value)
        dunmere.current_prices[Commodity.WEAPONS.value] = new_price

        pct_change = (new_price - old_price) / max(0.01, old_price)

        ledger.record_event(
            day=14,
            location_id="dunmere",
            event_type="RIVAL_DUMP",
            mechanical_delta={
                "Weapons_price_old": old_price,
                "Weapons_price_new": new_price,
                "Weapons_price_delta_pct": round(pct_change, 3),
                "Weapons_dumped_quantity": dump_quantity,
            },
            truth_summary=f"Alden's Iron Wheel panic-dumped {dump_quantity:.0f} forged blades onto Dunmere's public square after the fortress refused orders, crashing weapon prices by {abs(pct_change) * 100:.1f}% (down to {new_price:.1f}g).",
            parent_event_id="evt_03_garrison_demobilize",
            event_id="evt_04_alden_weapon_dump",
            discovered_by_player=False,
            actors_involved=["Alden's Iron Wheel", "Dunmere Quartermaster"],
        )

    engine.schedule_event(3, day_3_mine_collapse)
    engine.schedule_event(6, day_6_northern_truce)
    engine.schedule_event(9, day_9_garrison_demobilize)
    engine.schedule_event(14, day_14_alden_weapon_dump)


def run_30_day_simulation() -> SimulationEngine:
    random.seed(42)  # Deterministic test seed
    engine = SimulationEngine()
    setup_scripted_world_events(engine)

    player = engine.player
    world = engine.world

    print("=" * 70)
    print("   THE MERCHANT CHRONICLE - 30-DAY HEADLESS SIMULATION HARNESS")
    print("=" * 70)

    # Narrative state tracking for the player protagonist
    stage = "DEPART_OAKHAVEN"

    while engine.current_day <= 30:
        day = engine.current_day

        # State-driven player merchant actions:
        if stage == "DEPART_OAKHAVEN" and player.current_city == "oakhaven":
            print(f"\n[Day {day:02d}] Player in Oakhaven: Purchasing Grain (18 units) for mountain export.")
            player.buy_goods(Commodity.GRAIN.value, 18.0, world, engine.ledger, day=day)
            player.start_travel("kraghold", world, day=day)
            stage = "TRAVELING_TO_KRAGHOLD"

        elif stage == "TRAVELING_TO_KRAGHOLD" and player.current_city == "kraghold":
            print(f"\n[Day {day:02d}] Player arrived in Kraghold! Selling Grain at high mountain price.")
            player.sell_goods(Commodity.GRAIN.value, 18.0, world, engine.ledger, day=day)
            print(f"  -> Player purse: {player.gold:.1f}g. Spending a few days trading and procuring Timber...")
            stage = "TRADING_IN_KRAGHOLD"

        elif stage == "TRADING_IN_KRAGHOLD" and day == 11:
            print(f"\n[Day {day:02d}] Player completes business in Kraghold: Buys 12 Iron Ore and departs for Dunmere.")
            player.buy_goods(Commodity.IRON_ORE.value, 12.0, world, engine.ledger, day=day)
            player.start_travel("dunmere", world, day=day)
            stage = "TRAVELING_TO_DUNMERE"

        elif stage == "TRAVELING_TO_DUNMERE" and player.current_city == "dunmere":
            print(f"\n[Day {day:02d}] Player arrived in Dunmere! Selling Iron Ore.")
            player.sell_goods(Commodity.IRON_ORE.value, 12.0, world, engine.ledger, day=day)

            dunmere = world.get_city("dunmere")
            current_wpn_price = dunmere.current_prices[Commodity.WEAPONS.value]
            print(f"  -> Market Shock: Dunmere Weapon price has CRASHED to {current_wpn_price:.1f}g (Normal was {dunmere.base_prices[Commodity.WEAPONS.value]:.1f}g)!")

            print(f"  -> Player conducts tavern inquiry in Dunmere (depth=1)...")
            uncovered = player.investigate_local_market(
                city_id="dunmere",
                depth=1,
                world=world,
                ledger=engine.ledger,
                day=day,
                cost=30.0,
            )
            for u in uncovered:
                print(f"     + [Discovered] Day {u.day:02d} ({u.event_type}): {u.truth_summary}")

            print(f"\n[Day {day:02d}] Player buys 12 crashed Weapons ({current_wpn_price:.1f}g/ea) to arbitrage to Vaelis!")
            player.buy_goods(Commodity.WEAPONS.value, 12.0, world, engine.ledger, day=day)
            player.start_travel("vaelis", world, day=day)
            stage = "TRAVELING_TO_VAELIS"

        elif stage == "TRAVELING_TO_VAELIS" and player.current_city == "vaelis":
            print(f"\n[Day {day:02d}] Player arrived in the great port of Vaelis! Liquidating weapons...")
            player.sell_goods(Commodity.WEAPONS.value, 12.0, world, engine.ledger, day=day)
            print(f"  -> Arbitrage Complete! Player gold surged to {player.gold:.1f}g.")
            stage = "RESTING_IN_VAELIS"

        engine.tick_day()

    print(f"\n[Day 30] 30-Day simulation concluded. Engine clock: Day {engine.current_day - 1}.")
    print(f"Final Player Gold: {player.gold:.2f}g | Guards: {player.guards} | Inventory: {player.inventory}")

    return engine


def verify_and_print_provenance(engine: SimulationEngine):
    ledger = engine.ledger

    print("\n" + "=" * 70)
    print("      CAUSAL PROVENANCE GRAPH (DAG) TRACE DEMONSTRATION")
    print("=" * 70)

    target_event_id = "evt_04_alden_weapon_dump"
    provenance_chain = ledger.trace_provenance(target_event_id)

    print(f"\n[Tracing Provenance for Target Event: '{target_event_id}']")
    print(f"Root Shock -> Cascading Geopolitics -> Local Market Crash ({len(provenance_chain)} steps):\n")

    for idx, node in enumerate(provenance_chain, start=1):
        indent = "  " * (idx - 1)
        arrow = "+---> " if idx > 1 else "* "
        discovered_tag = "[DISCOVERED BY PLAYER]" if node.discovered_by_player else "[HIDDEN FROM PLAYER]"
        print(f"{indent}{arrow}Step {idx} [Day {node.day:02d} | {node.location_id.upper()} | {node.event_type}]")
        print(f"{indent}      Status: {discovered_tag}")
        print(f"{indent}      Summary: {node.truth_summary}")
        print(f"{indent}      Mechanical Delta: {node.mechanical_delta}\n")

    # Display Verified Causal Chains
    verified_chains = ledger.get_verified_chains()
    print("=" * 70)
    print("             VERIFIED CAUSAL CHAINS (FULLY DISCOVERED)")
    print("=" * 70)
    print(f"Total fully verified chains: {len(verified_chains)}\n")
    for idx, vc in enumerate(verified_chains, start=1):
        print(f"Chain #{idx} ({len(vc)} events, Root: {vc[0].event_id} -> Leaf: {vc[-1].event_id}):")
        for step_i, step_node in enumerate(vc, start=1):
            print(f"   ({step_i}) Day {step_node.day:02d} [{step_node.location_id}] {step_node.truth_summary}")
        print()

    # Display Unresolved Mysteries
    mysteries = ledger.get_unresolved_mysteries()
    print("=" * 70)
    print("       UNRESOLVED MYSTERIES IN PLAYER KNOWLEDGE (LLM PROMPTING)")
    print("=" * 70)
    print(f"Total unresolved mysteries: {len(mysteries)}\n")
    for m in mysteries:
        print(f"* Observed Symptom at {m['location_id'].upper()}: {m['observed_symptom']}")
        print(f"  - Highest Discovered Link: {m.get('highest_discovered_cause')}")
        print(f"  - Discovered Steps in Chain ({len(m.get('discovered_chain_steps', []))} discovered links):")
        for s in m.get("discovered_chain_steps", []):
            print(f"     [Step {s['step']}] Day {s['day']:02d} | {s['location_id'].upper()} | {s['event_type']}: {s['truth_summary']}")
        print(f"  - Hidden Upstream Links: {m['hidden_upstream_count']} (Root cause: {m.get('root_unsolved_level', m.get('deepest_unsolved_level'))})")
        print(f"  - LLM Instruction: {m['narrative_instruction_for_llm']}\n")

    # Export Chronicler Payload
    output_json = "month_1_chronicle_payload.json"
    payload = export_chronicle_payload(engine, output_filepath=output_json)

    print("=" * 70)
    print(f"  CHRONICLER EXPORTER: Generated '{output_json}'")
    print("=" * 70)
    print(f"  - File size: {os.path.getsize(output_json)} bytes")
    print(f"  - Player journey entries: {len(payload['player_journey_log'])}")
    print(f"  - Verified causal chains: {len(payload['verified_causal_chains'])}")
    print(f"  - Unresolved mysteries: {len(payload['unresolved_mysteries'])}")
    print("  -> Payload verified and ready for downstream Narrative LLM ingestion.\n")


if __name__ == "__main__":
    engine = run_30_day_simulation()
    verify_and_print_provenance(engine)
