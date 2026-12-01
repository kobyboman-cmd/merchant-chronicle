"""
End-of-Month Chronicler Payload Exporter.
Compiles a structured JSON payload for a downstream Narrative LLM on Day 30.
Strictly separates:
1. player_journey_log (direct player experiences)
2. verified_causal_chains (forensically discovered provenance chains)
3. unresolved_mysteries (observed symptoms with undiscovered upstream root causes)
"""

from __future__ import annotations
import json
from typing import Dict, List, Any, Optional
from engine.simulation import SimulationEngine


def export_chronicle_payload(
    engine: SimulationEngine,
    output_filepath: str = "month_1_chronicle_payload.json",
) -> Dict[str, Any]:
    """
    Extracts and compiles simulation history into a hallucination-resistant LLM payload.
    """
    player = engine.player
    world = engine.world
    ledger = engine.ledger

    # 1. Compile Player Journey Log
    journey_log: List[Dict[str, Any]] = [
        {
            "day": entry.day,
            "location_id": entry.location_id,
            "location_name": (
                world.get_city(entry.location_id).name
                if entry.location_id in world.cities
                else world.get_road(entry.location_id).name
                if entry.location_id in world.roads
                else entry.location_id
            ),
            "action_type": entry.action_type,
            "summary": entry.summary,
            "details": entry.details,
        }
        for entry in player.journey_log
    ]

    # 2. Compile Verified Causal Chains
    verified_chains_raw = ledger.get_verified_chains()
    verified_causal_chains: List[Dict[str, Any]] = []

    for idx, chain in enumerate(verified_chains_raw, start=1):
        root_node = chain[0]
        terminal_node = chain[-1]
        verified_causal_chains.append({
            "chain_id": f"verified_chain_{idx:02d}",
            "root_event_id": root_node.event_id,
            "terminal_event_id": terminal_node.event_id,
            "chain_length": len(chain),
            "narrative_title": f"The Causal Genesis of {terminal_node.truth_summary[:60]}...",
            "narrative_status": "Fully Verified (All upstream causal links forensically confirmed by player)",
            "provenance_sequence": [
                {
                    "step": step_idx,
                    "event_id": evt.event_id,
                    "day": evt.day,
                    "location_id": evt.location_id,
                    "event_type": evt.event_type,
                    "parent_event_id": evt.parent_event_id,
                    "truth_summary": evt.truth_summary,
                    "mechanical_delta": evt.mechanical_delta,
                    "actors_involved": evt.actors_involved,
                }
                for step_idx, evt in enumerate(chain, start=1)
            ],
        })

    # 3. Compile Unresolved Mysteries
    unresolved_mysteries = ledger.get_unresolved_mysteries()

    # 4. Global World State Summary
    cities_summary = {cid: city.to_dict() for cid, city in world.cities.items()}
    roads_summary = [road.to_dict() for road in world.roads.values()]
    realms_summary = {
        rid: realm.to_dict() for rid, realm in getattr(world, "realms", {}).items()
    }

    # 5. Compile Retainer Roster (DF-style mercenaries & discovered psychology)
    retainer_roster: List[Dict[str, Any]] = []
    for m in player.mercenaries:
        hidden_count = len(m.traits) - len(m.discovered_traits)
        revelations = [
            {"trait": t, "revelation": m.revealed_reasons.get(t, "Discovered during journey")}
            for t in m.discovered_traits
        ]
        retainer_roster.append({
            "merc_id": m.merc_id,
            "name": m.name,
            "origin_city": m.origin_city,
            "daily_wage": m.daily_wage,
            "combat_skill": m.combat_skill,
            "skill_title": m.get_skill_title() if hasattr(m, "get_skill_title") else "Guard",
            "morale": m.morale,
            "discovered_traits": list(m.discovered_traits),
            "hidden_traits_count": max(0, hidden_count),
            "trait_revelations": revelations,
            "description": m.description,
            "days_with_player": m.days_with_player,
        })

    # 7. Compile Frontier Discoveries & Settlement Lifecycle Shifts
    all_events = ledger.get_all_events()
    frontier_discoveries = [
        e.to_dict() for e in all_events if e.event_type == "FRONTIER_DISCOVERED"
    ]
    city_lifecycle_shifts = [
        e.to_dict() for e in all_events if e.event_type in ("REFUGEE_WAVE", "CITY_COLLAPSED_TO_RUINS", "CITY_GROWTH_UPGRADE", "ROYAL_TOWN_CHARTER_GRANTED")
    ]
    customs_incidents = [
        e.to_dict() for e in all_events if e.event_type in (
            "GATE_DECLARATION_ACCEPTED",
            "CUSTOMS_AUDIT_CAUGHT",
            "PUNITIVE_GATE_TOLL_DECREE",
            "EMERGENCY_FREE_PORT_DECREE",
        )
    ]
    road_and_bridge_incidents = [
        e.to_dict() for e in all_events if e.event_type in (
            "BRIDGE_COLLAPSED_IN_STORM",
            "MUNICIPAL_BRIDGE_PROJECT_BEGUN",
            "MUNICIPAL_BRIDGE_REBUILT",
            "BRIDGE_REPAIR_STALLED_NO_TIMBER",
            "RIVAL_GUILD_REBUILT_BRIDGE",
            "PLAYER_REBUILT_BRIDGE",
            "PONTAGE_EMBEZZLED_BY_LORD",
        )
    ]
    border_and_realm_events = [
        e.to_dict() for e in all_events if e.event_type in (
            "FOREIGN_REALM_ENTERED",
            "BORDER_CROSSING_CLEARED",
            "BORDER_SMUGGLING_CAUGHT",
            "BORDER_SMUGGLING_SUCCESS",
            "EXPIRED_VISA_PENALTY",
            "SALVUS_CONDUCTUS_ISSUED",
            "BORDER_CONTRABAND_DECREE",
        )
    ]
    rural_and_tax_events = [
        e.to_dict() for e in all_events if e.event_type in (
            "VILLAGE_RESISTS_TOWN_MONOPOLY",
            "TREATY_PACT_INVALIDATED",
            "TAX_FARM_LEASE_ACQUIRED",
        )
    ]
    rival_events = [
        e.to_dict() for e in all_events if e.event_type in (
            "RIVAL_FLEET_EXPANDED",
            "RIVAL_MERCHANT_BANKRUPTED",
            "RIVAL_UPSTART_EMERGED",
            "RIVAL_GRUDGE_FORMED",
            "ROADSIDE_CARAVAN_ENCOUNTER",
            "FALSE_TAVERN_RUMOR",
        )
    ]
    animal_and_speculation_events = [
        e.to_dict() for e in all_events if e.event_type in (
            "HORSE_SHOE_THROWN",
            "DRAFT_ANIMAL_LAME",
            "DRAFT_TEAM_UPGRADED",
            "PYRITE_BUBBLE_CASHED_OUT",
            "CAUGHT_IN_MANIA_CRASH",
            "CURRENCY_SPECULATION_COUP",
            "CURRENCY_SPECULATION_LOSS",
            "CUSTOMS_AUCTION_WIN",
            "CUSTOMS_AUCTION_LOSS",
            "UNDERWRITING_WAGER_WON",
            "UNDERWRITING_WAGER_LOST",
        )
    ]

    # Compile Persistent DF-Style Rival Merchant Captains & Regional Standings
    from engine.guilds import calculate_player_net_worth
    rival_captains = [
        c.to_dict(world) if hasattr(c, "to_dict") else {"caravan_id": c.caravan_id, "company_name": c.name, "gold": round(c.gold, 2)}
        for c in getattr(engine, "caravans", [])
    ]
    regional_merchant_standings = sorted(
        [
            {
                "name": player.name,
                "is_player": True,
                "archetype": "Independent Factor",
                "wagon_count": 1,
                "estimated_net_worth": round(calculate_player_net_worth(player, world), 1),
                "status": "ACTIVE",
            }
        ] + [
            {
                "name": rc.get("captain_name", rc.get("company_name", "Rival")),
                "company_name": rc.get("company_name", ""),
                "is_player": False,
                "archetype": rc.get("archetype", ""),
                "wagon_count": rc.get("wagon_count", 1),
                "estimated_net_worth": rc.get("estimated_net_worth", rc.get("gold", 0.0)),
                "standing_toward_player": rc.get("standing_toward_player", "NEUTRAL"),
                "status": rc.get("status", "ACTIVE"),
            }
            for rc in rival_captains
        ],
        key=lambda row: row["estimated_net_worth"],
        reverse=True,
    )

    # 7b. Compile Guild, Credit, & Tallage Status
    guild_memberships: Dict[str, Any] = {}
    if hasattr(world, "guilds"):
        for gid, g in world.guilds.items():
            st = player.get_guild_standing(gid)
            st_name = "Senior Syndic" if st == 2 else ("Associate Factor" if st == 1 else "Outsider")
            guild_memberships[gid] = {
                "guild_name": g.name,
                "ethos": g.ethos.value if hasattr(g.ethos, "value") else str(g.ethos),
                "standing": st_name,
                "standing_level": int(st),
                "is_defaulted_debtor": player.is_defaulted_debtor.get(gid, False),
                "safe_bank_balance": round(player.guild_bank_balances.get(gid, 0.0), 2),
            }

    credit_history = [loan.to_dict() for loan in getattr(player, "loan_history", [])]
    if player.active_loan and not any(l["loan_id"] == player.active_loan.loan_id for l in credit_history):
        credit_history.append(player.active_loan.to_dict())

    tallage_audit = player.tallage_history[-1] if getattr(player, "tallage_history", []) else None

    guild_status = {
        "guild_memberships": guild_memberships,
        "bank_balances": {k: round(v, 2) for k, v in player.guild_bank_balances.items()},
        "active_loan": player.active_loan.to_dict() if player.active_loan else None,
        "credit_history": credit_history,
        "day_30_tallage_audit": tallage_audit,
        "active_contracts": [c.to_dict() for c in getattr(player, "guild_contracts", []) if not c.completed],
    }

    # 7c. Compile Wagon Condition & Outrider Scout Status
    wagon_cond = getattr(player, "wagon_condition", 100.0)
    cond_state = "OPTIMAL" if wagon_cond >= 75.0 else ("WORN" if wagon_cond >= 40.0 else "CRITICAL")
    wagon_status = {
        "condition": round(wagon_cond, 1),
        "condition_state": cond_state,
        "upgrades": sorted(list(getattr(player, "wagon_upgrades", []))),
        "breakdowns_suffered": getattr(player, "breakdown_history", []),
        "wheelwright_days_spent": getattr(player, "wheelwright_days_spent", 0),
    }

    scout_expeditions = [
        m.to_dict() if hasattr(m, "to_dict") else m
        for m in getattr(player, "active_scout_missions", [])
    ]

    # 7d. Compile Living Draft Animal & Ephemeral Town Fevers
    da = getattr(player, "draft_animal", None)
    draft_animal_status = (
        {
            **da.to_dict(day=engine.current_day),
            "livery_days_spent": getattr(player, "livery_days_spent", 0),
        }
        if da
        else {}
    )
    fm = getattr(engine, "fever_manager", None)
    town_fevers = {
        "active": [f.to_dict() for f in fm.active_fevers.values()] if fm else [],
        "history": list(fm.history) if fm else [],
        "player_speculation_history": list(getattr(player, "speculation_history", [])),
    }

    # 8. Build Complete Master Payload
    payload: Dict[str, Any] = {
        "metadata": {
            "chronicle_title": "The Merchant's Chronicle - Month 1 Archive",
            "chronicle_period": f"Days 1 to {engine.current_day - 1}",
            "engine_version": "1.0.0-headless",
            "narrative_style_guidelines": [
                "Low-fantasy forensic realism inspired by Spice and Wolf and Dwarf Fortress Legends.",
                "Ground all drama in supply bottlenecks, transport costs, mercenary contracts, gatehouse tolls, credit leverage, and road conditions.",
                "Maintain strict epistemic discipline: characters only understand what they have verified.",
            ],
            "llm_prompt_instructions": {
                "verified_chains_handling": (
                    "You may narrate these verified causal sequences with full dramatic authority and insight. "
                    "Connect the distant root shock directly to the localized economic symptom."
                ),
                "unresolved_mysteries_handling": (
                    "CRITICAL: Do NOT invent explanations or reveal hidden root causes for items in 'unresolved_mysteries'. "
                    "Frame them through the lens of tavern gossip, merchant bewilderment, and ominous uncertainty. "
                    "The protagonist and townspeople know that something strange happened, but the root remains unknown."
                ),
                "player_journey_handling": (
                    "Present the protagonist's ledger, profits, close calls with bandits, and marketplace struggles "
                    "as the central narrative backbone."
                ),
                "retainer_roster_handling": (
                    "Weave the hired mercenaries into the journey as distinct Dwarf Fortress-style companions, "
                    "grounding their personalities in their discovered traits and the dramatic moments their true nature was exposed."
                ),
                "settlement_lifecycle_handling": (
                    "Reflect the rise and fall of settlements—highlight boomtown expansions, refugee crises from starving towns, "
                    "charter inaugurations, and the desolate tragedy of towns collapsing into abandoned ruins."
                ),
                "frontier_discoveries_handling": (
                    "Celebrate the blazing of new trails into uncharted wilderness, capturing the dangerous isolation "
                    "and acute trade specialization of pioneer outposts."
                ),
                "customs_and_octroi_handling": (
                    "Incorporate the friction of medieval gatehouse tolls (octroi), customs audits, and contraband crackdowns. "
                    "Use 'packing_profile' metadata from GATE_DECLARATION_ACCEPTED, CUSTOMS_AUDIT_CAUGHT, and border smuggling events "
                    "to ground scenes in physical wagoncraft—such as concealing spice or weapon chests beneath cheap grain sacks and timber, "
                    "or getting caught trying to bluff a gate clerk over uniform rows of identical sacks stacked in plain sight."
                ),
                "roads_and_bridges_handling": (
                    "Dramatize the physical hazards of the road: fens that bog heavy axles, stormy river crossings, "
                    "collapsed timber spans, primitive rope ferries, bridge reconstruction projects, and pontage tolls."
                ),
                "guild_credit_and_tallage_handling": (
                    "Dramatize the high-stakes financial leverage of Merchant Guilds, Counting-House credit, promissory note deadlines, "
                    "and the Day-30 tallage tax audit. Weave in the tension of Kraft Lawrence-style inventory sheltering write-downs "
                    "versus the sharp scrutiny of guild assessors."
                ),
                "wagon_and_scouts_handling": (
                    "Dramatize the physical wear and tear on the merchant's wagon—creaking axles, shattered wheel rims, "
                    "and the anxious multi-day layovers at the Wheelwright's Yard waiting on seasoned oak and iron tires. "
                    "Highlight the suspense of dispatching mounted outriders to uncover subordinate rural villages and watermills."
                ),
                "borders_satellites_and_tax_farming_handling": (
                    "Weave in the bureaucratic tension of crossing sovereign borders through fortified keeps with Salvus Conductus visas, "
                    "guild letters of surety, and wartime contraband inspections. Highlight Tereo-style rural villages breaking free of "
                    "predatory parent towns when flooded with hard gold coin, value-added milling at low-tax rural watermills/bloomeries, "
                    "and speculative municipal tax-farm leases."
                ),
                "rival_captains_handling": (
                    "Treat the persistent Rival Merchant Captains as recurring Dwarf Fortress-style characters with distinct histories, "
                    "banners, and grudges. Dramatize their fleet expansions, bankruptcies in taverns, roadside races, distress bargains, "
                    "false tavern rumors, and bitter gatehouse tip-offs alongside the Regional Merchant Standings."
                ),
                "draft_animal_and_fevers_handling": (
                    "Include the living draft team pulling Lawrence's wagon (stamina exhaustion, thrown iron shoes, livery layovers, "
                    "oats vs straw, or swapping horses/oxen/mules at horse-fairs) as tangible Spice & Wolf roadcraft. Also dramatize any "
                    "contained Town Fevers (pyrite crazes, Trenni-style currency debasement arbitrage, customs seizure auctions, and convoy "
                    "underwriting wagers) directly from town_fevers and animal_and_speculation_events."
                ),
            },
        },
        "protagonist_status": {
            "name": player.name,
            "final_city": player.current_city,
            "final_gold": round(player.gold, 2),
            "final_inventory": {k: round(v, 1) for k, v in player.inventory.items()},
            "inventory_weight": round(player.get_inventory_weight(), 1),
            "capacity": player.capacity,
            "guards": player.guards,
            "guild_bank_total": round(sum(player.guild_bank_balances.values()), 2),
            "realm_visas": {rid: v.to_dict() for rid, v in getattr(player, "realm_visas", {}).items()},
            "tax_farm_leases": {
                "active": [l.to_dict() for l in getattr(player, "active_tax_leases", [])],
                "concluded": [l.to_dict() for l in getattr(player, "tax_lease_history", [])],
            },
        },
        "retainer_roster": retainer_roster,
        "guild_status": guild_status,
        "wagon_status": wagon_status,
        "scout_expeditions": scout_expeditions,
        "world_economic_snapshot": {
            "realms": realms_summary,
            "cities": cities_summary,
            "trade_routes": roads_summary,
        },
        "frontier_discoveries": frontier_discoveries,
        "city_lifecycle_shifts": city_lifecycle_shifts,
        "customs_incidents": customs_incidents,
        "road_and_bridge_incidents": road_and_bridge_incidents,
        "border_and_realm_events": border_and_realm_events,
        "rural_and_tax_events": rural_and_tax_events,
        "rival_captains": rival_captains,
        "regional_merchant_standings": regional_merchant_standings,
        "rival_events": rival_events,
        "draft_animal_status": draft_animal_status,
        "town_fevers": town_fevers,
        "animal_and_speculation_events": animal_and_speculation_events,
        "player_journey_log": journey_log,
        "verified_causal_chains": verified_causal_chains,
        "unresolved_mysteries": unresolved_mysteries,
    }

    # Write out to JSON file if path provided
    if output_filepath:
        with open(output_filepath, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)

    return payload
