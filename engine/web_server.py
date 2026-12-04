"""
Interactive Local Web Server & Headless Session Controller for The Merchant Chronicle.

Zero external dependencies: built entirely on Python's stdlib `http.server`
(`ThreadingHTTPServer`) serving `templates/merchant_game.html`, `static/*`,
`GET /api/state`, and `POST /api/action`.
"""

from __future__ import annotations

import json
import mimetypes
import os
import random
import threading
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlparse

from chronicler_exporter import export_chronicle_payload
from chronicler_narrator import generate_chronicle

from .crises import RoadCrisis, resolve_road_crisis
from .economy import EconomyEngine
from .gatehouse import (
    BorderCrossingInspection,
    CustomsDeclaration,
    GatehouseEngine,
    GatehouseInspection,
    ReeveEncounter,
    RuinScavengeCheck,
)
from .guilds import (
    GuildStanding,
    calculate_borrowing_limit,
    calculate_player_net_worth,
)
from .mercenaries import (
    Mercenary,
    MercenaryTrait,
    calculate_mercenary_overhead,
    generate_city_mercenaries,
)
from .models import (
    AnimalHealthStatus,
    BridgeStatus,
    CaravanPace,
    Commodity,
    DRAFT_ANIMAL_PROFILES,
    DraftAnimalType,
    PROCESSING_RECIPES,
    RuralFacilityType,
    SettlementTier,
    WagonUpgrade,
    get_commodity_weight,
)
from .rivals import RivalArchetype, RivalCaptain, RoadEncounter, resolve_road_encounter
from .simulation import SimulationEngine


PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = PROJECT_ROOT / "templates"
STATIC_DIR = PROJECT_ROOT / "static"


def _enum_val(val: Any) -> Any:
    return val.value if hasattr(val, "value") else val


class GameWebSession:
    """
    Thread-safe interactive session wrapper around SimulationEngine for the web UI.
    Preserves strict Fog-of-War isolation on map and remote ledger data, and drives
    interactive modals without headless auto-resolution conflicts.
    """

    def __init__(self, seed: Optional[int] = None):
        self.lock = threading.Lock()
        self.seed = seed
        self._init_game(seed=seed)

    def _init_game(self, seed: Optional[int] = None) -> None:
        self.seed = seed
        self.engine = SimulationEngine(seed=seed)
        self.world = self.engine.world
        self.player = self.engine.player
        self.ledger = self.engine.ledger

        self.city_recruits: Dict[str, List[Mercenary]] = {
            cid: generate_city_mercenaries(cid, day=1) for cid in self.world.cities
        }

        self.pending_crisis: Optional[RoadCrisis] = None
        self.pending_road_encounter: Optional[RoadEncounter] = None
        self.pending_arrival_city_id: Optional[str] = None
        self.pending_border_crossing: Optional[BorderCrossingInspection] = None
        self.pending_border_target_id: Optional[str] = None
        self.pending_border_turnaround_msg: Optional[str] = None
        self.pending_tallage_day30: bool = False
        self.chronicle_result: Optional[Dict[str, Any]] = None
        self.last_origin_city_id: Optional[str] = self.player.current_city
        self.notifications: List[Dict[str, Any]] = []
        self._add_toast(
            "info",
            f"Day {self.engine.current_day}: Caravan assembled at {self.world.get_city(self.player.current_city).name}.",
        )

    def _add_toast(self, level: str, text: str) -> None:
        if not text:
            return
        self.notifications.append(
            {"day": self.engine.current_day, "level": level, "text": str(text)}
        )
        if len(self.notifications) > 10:
            self.notifications = self.notifications[-10:]

    def _ensure_city_recruits(self, city_id: str) -> None:
        if city_id not in self.city_recruits and city_id in self.world.cities:
            self.city_recruits[city_id] = generate_city_mercenaries(
                city_id, day=self.engine.current_day
            )

    def _has_blocking_modal(self) -> bool:
        return bool(
            self.pending_crisis is not None
            or self.pending_road_encounter is not None
            or getattr(self.player, "stranded_breakdown", None) is not None
            or self.pending_border_crossing is not None
            or self.pending_arrival_city_id is not None
            or self.pending_tallage_day30
            or self.chronicle_result is not None
        )

    # ------------------------------------------------------------------
    # State Serialization (100% JSON-safe, Strict Epistemic Isolation)
    # ------------------------------------------------------------------

    def serialize_state(self) -> Dict[str, Any]:
        with self.lock:
            return self._serialize_state_unlocked()

    def _serialize_state_unlocked(self) -> Dict[str, Any]:
        day = self.engine.current_day
        p = self.player
        world = self.world

        curr_city = world.get_city(p.current_city) if p.current_city else None
        curr_road = world.get_road(p.current_road) if p.current_road else None

        wages, rations, overhead = calculate_mercenary_overhead(p.mercenaries)
        vault_total = round(sum(getattr(p, "guild_bank_balances", {}).values()), 2)
        dep_locked, lock_reasons = (
            p.has_departure_lock() if hasattr(p, "has_departure_lock") else (False, [])
        )

        # Active loan
        loan_data = None
        if getattr(p, "active_loan", None):
            loan = p.active_loan
            g = world.get_guild(loan.guild_id)
            loan_data = {
                "loan_id": loan.loan_id,
                "guild_id": loan.guild_id,
                "guild_name": g.name if g else loan.guild_id,
                "principal": round(float(loan.principal), 2),
                "total_due": round(float(loan.total_due), 2),
                "due_day": int(loan.due_day),
                "days_left": int(loan.due_day - day),
            }

        # Inventory
        inv_list = []
        for comm in Commodity:
            qty = float(p.inventory.get(comm.value, 0.0))
            wt_unit = float(get_commodity_weight(comm.value))
            if qty > 0.001:
                inv_list.append(
                    {
                        "commodity": comm.value,
                        "quantity": round(qty, 2),
                        "unit_weight": wt_unit,
                        "total_weight": round(qty * wt_unit, 2),
                    }
                )

        # Packing profile
        pack_prof = GatehouseEngine.calculate_cargo_obfuscation(p)
        packing_data = {
            "label": pack_prof.label,
            "mod_70": round(float(pack_prof.mod_70), 3),
            "mod_40": round(float(pack_prof.mod_40), 3),
            "mod_border_smuggle": round(float(pack_prof.mod_border_smuggle), 3),
            "summary": getattr(pack_prof, "summary", pack_prof.label),
        }

        # Mercenaries
        mercs_list = []
        for idx, m in enumerate(p.mercenaries):
            hidden_count = max(0, len(m.traits) - len(m.discovered_traits))
            mercs_list.append(
                {
                    "index": idx,
                    "id": m.merc_id,
                    "name": m.name,
                    "skill_title": m.get_skill_title(),
                    "daily_wage": round(float(m.daily_wage), 2),
                    "morale": int(m.morale),
                    "combat_skill": int(m.combat_skill),
                    "days_with_player": int(m.days_with_player),
                    "discovered_traits": list(m.discovered_traits),
                    "hidden_trait_count": hidden_count,
                    "description": m.description,
                    "portrait_variant": abs(hash(m.merc_id)) % 4,
                }
            )

        # Async work orders
        def _fmt_order(order: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
            if not order:
                return None
            out = dict(order)
            out["days_left"] = max(0, int(order.get("completion_day", day)) - day)
            return out

        scouts_list = []
        for m in getattr(p, "active_scout_missions", []):
            scouts_list.append(
                {
                    "mission_id": m.mission_id,
                    "origin_city_id": m.origin_city_id,
                    "target_name": m.target_name,
                    "target_biome": m.target_biome,
                    "dispatched_day": int(m.dispatched_day),
                    "return_day": int(m.return_day),
                    "days_left": max(0, int(m.return_day) - day),
                    "status": m.status,
                }
            )

        # Visas & tax leases
        visas_list = []
        for rid, v in getattr(p, "realm_visas", {}).items():
            visas_list.append(
                {
                    "realm_id": v.realm_id,
                    "realm_name": v.realm_name,
                    "issued_day": int(v.issued_day),
                    "expiry_day": int(v.expiry_day),
                    "valid": bool(v.is_valid(day)),
                    "days_remaining": int(v.days_remaining(day)),
                }
            )

        tax_leases = [
            {
                "lease_id": l.lease_id,
                "city_id": l.city_id,
                "city_name": l.city_name,
                "tax_title": l.tax_title,
                "upfront_bid": round(float(l.upfront_bid), 2),
                "total_collected": round(float(l.total_collected), 2),
                "net_profit": round(float(l.net_profit), 2),
                "days_collected": int(l.days_collected),
                "expiry_day": int(l.expiry_day),
            }
            for l in getattr(p, "active_tax_leases", [])
            if l.status == "ACTIVE"
        ]

        active_contracts = [
            {
                "contract_id": c.contract_id,
                "guild_id": c.guild_id,
                "target_city_id": c.target_city_id,
                "target_city_name": world.get_city(c.target_city_id).name
                if c.target_city_id in world.cities
                else c.target_city_id,
                "commodity": c.commodity,
                "quantity": float(c.quantity),
                "deadline_day": int(c.deadline_day),
                "days_left": int(c.deadline_day - day),
                "bonus_pct": int(round(c.bonus_multiplier * 100)),
                "completed": bool(c.completed),
            }
            for c in getattr(p, "guild_contracts", [])
            if not c.completed
        ]

        # Draft Animal
        da_dict = p.draft_animal.to_dict(day=day)
        da_prof = p.draft_animal.get_profile()
        da_dict["description"] = da_prof.get("description", "")
        da_dict["farrier_cost"] = float(da_prof.get("farrier_cost", 8.0))
        da_dict["requires_shoeing"] = bool(da_prof.get("requires_shoeing", True))
        da_dict["capacity"] = float(da_prof.get("capacity", 60.0))
        da_dict["speed_mult"] = float(da_prof.get("speed_mult", 1.0))

        # Current city details + immediate neighbors (Fog-of-War safe)
        city_data = None
        if curr_city:
            neighbors_data = []
            for target_cid, road in world.get_neighbors(curr_city.city_id):
                # Epistemic check: only expose neighbor if known or adjacent revealed node
                known_nodes = p.knowledge.map_nodes if p.knowledge else {}
                if target_cid not in known_nodes:
                    continue
                tc = world.get_city(target_cid)
                r_intel = (
                    p.knowledge.known_road_status.get(road.road_id, {})
                    if p.knowledge
                    else {}
                )
                believed_bridge = r_intel.get(
                    "believed_bridge_status", road.bridge_status.value
                )
                is_foreign_border = (
                    curr_city.tier == SettlementTier.BORDER_GATE
                    and getattr(curr_city, "foreign_gateway_city_id", None) == target_cid
                )
                neighbors_data.append(
                    {
                        "city_id": tc.city_id,
                        "name": tc.name,
                        "tier": _enum_val(tc.tier),
                        "biome": tc.biome,
                        "realm_name": getattr(tc, "realm_name", ""),
                        "is_foreign": bool(getattr(tc, "is_foreign", False)),
                        "road_id": road.road_id,
                        "road_name": road.name,
                        "distance_days": round(float(road.distance_days), 1),
                        "terrain": _enum_val(road.terrain_type),
                        "crossing": road.crossing_river_name
                        or _enum_val(road.crossing_type),
                        "bridge_status": believed_bridge,
                        "pontage_status": _enum_val(road.pontage_status),
                        "road_quality": round(float(road.road_quality), 2),
                        "danger_level": round(float(road.danger_level), 2),
                        "is_foreign_border_road": bool(is_foreign_border),
                    }
                )

            safe_exp = int(p.safe_conduct_passes.get(curr_city.city_id, 0))
            active_fever_here = (
                self.engine.fever_manager.get_active_fever(curr_city.city_id)
                if hasattr(self.engine, "fever_manager")
                else None
            )
            has_open_fever = bool(
                active_fever_here and active_fever_here.has_open_player_position()
            )
            city_data = {
                "city_id": curr_city.city_id,
                "name": curr_city.name,
                "tier": _enum_val(curr_city.tier),
                "biome": curr_city.biome,
                "population": int(curr_city.population),
                "wealth": round(float(curr_city.wealth), 2),
                "prosperity": round(float(getattr(curr_city, "prosperity", 50.0)), 1),
                "realm_id": getattr(curr_city, "realm_id", "home_realm"),
                "realm_name": getattr(curr_city, "realm_name", "Heartland"),
                "is_foreign": bool(getattr(curr_city, "is_foreign", False)),
                "discovered_civic_traits": [
                    _enum_val(t) for t in curr_city.discovered_civic_traits
                ],
                "facility_type": _enum_val(
                    getattr(curr_city, "facility_type", RuralFacilityType.NONE)
                ),
                "subordinate_relation": _enum_val(
                    getattr(curr_city, "subordinate_relation", "Independent")
                ),
                "active_shocks": list(getattr(curr_city, "active_shocks", [])),
                "has_safe_conduct": safe_exp >= day,
                "safe_conduct_expiry_day": safe_exp if safe_exp >= day else None,
                "has_active_fever": bool(
                    active_fever_here and active_fever_here.status == "ACTIVE"
                ),
                "has_open_fever_position": has_open_fever,
                "fever_title": active_fever_here.title if active_fever_here else None,
                "neighbors": neighbors_data,
            }

        # Map (Strictly from player.knowledge — Fog of War preserved!)
        map_data = self._serialize_map(day=day, curr_city=curr_city, curr_road=curr_road)

        # Known Stale Ledger (strictly player.known_market_data)
        known_ledger = []
        for cid, kdata in p.known_market_data.items():
            # Only show cities the player actually knows about in map_nodes or visited
            c_obj = world.cities.get(cid)
            cname = c_obj.name if c_obj else cid
            rec_day = int(kdata.get("last_updated_day", 1))
            known_ledger.append(
                {
                    "city_id": cid,
                    "city_name": cname,
                    "prices": {
                        k: round(float(v), 2)
                        for k, v in kdata.get("prices", {}).items()
                    },
                    "last_updated_day": rec_day,
                    "staleness_days": max(0, day - rec_day),
                    "source": kdata.get("source", "Ledger"),
                    "known_customs_posture": kdata.get(
                        "known_customs_posture", "UNKNOWN"
                    ),
                }
            )
        known_ledger.sort(key=lambda r: (r["city_id"] != p.current_city, r["city_name"]))

        # Venues (if docked in city)
        venues = (
            self._serialize_venues(curr_city, day)
            if curr_city
            else {"available": False, "town_fever": None}
        )

        # Modal
        modal = self._serialize_modal(day)

        # Journey Log (most recent 25)
        jlog = []
        for entry in reversed(p.journey_log[-25:]):
            if isinstance(entry, dict):
                jlog.append(
                    {
                        "day": int(entry.get("day", 0)),
                        "location_id": entry.get("location_id", ""),
                        "action_type": entry.get("action_type", ""),
                        "summary": entry.get("summary", ""),
                    }
                )
            else:
                jlog.append(
                    {
                        "day": int(getattr(entry, "day", 0)),
                        "location_id": getattr(entry, "location_id", ""),
                        "action_type": getattr(entry, "action_type", ""),
                        "summary": getattr(entry, "summary", ""),
                    }
                )

        return {
            "meta": {
                "day": day,
                "seed": self.seed,
                "is_traveling": bool(curr_road is not None),
                "has_active_modal": bool(modal is not None),
                "day30_tallage_done": len(getattr(p, "tallage_history", [])) > 0,
                "chronicle_ready": self.chronicle_result is not None,
            },
            "player": {
                "name": p.name,
                "gold": round(float(p.gold), 2),
                "vault_total": vault_total,
                "net_worth_est": round(float(calculate_player_net_worth(p, world)), 2),
                "debt": round(float(loan_data["total_due"]), 2) if loan_data else 0.0,
                "active_loan": loan_data,
                "wagon_condition": round(float(p.wagon_condition), 1),
                "wagon_capacity": round(float(p.capacity), 1),
                "cargo_weight": round(float(p.get_inventory_weight()), 2),
                "wagon_upgrades": sorted(list(p.wagon_upgrades)),
                "inventory": inv_list,
                "draft_animal": da_dict,
                "caravan_pace": _enum_val(p.caravan_pace),
                "weather": _enum_val(p.current_weather),
                "daily_wage_overhead": round(float(wages), 2),
                "daily_ration_overhead": round(float(rations), 2),
                "daily_total_overhead": round(float(overhead), 2),
                "bonded_transit": {
                    "active": bool(
                        curr_city and p.is_in_bonded_transit(curr_city.city_id)
                    ),
                    "city_id": getattr(p, "bonded_transit_city_id", None),
                    "remaining_duty": round(
                        float(getattr(p, "bonded_transit_remaining_duty", 0.0)), 2
                    ),
                },
                "packing_profile": packing_data,
                "departure_locked": bool(dep_locked),
                "departure_lock_reasons": lock_reasons,
                "mercenaries": mercs_list,
                "work_orders": {
                    "wagon": _fmt_order(getattr(p, "active_wagon_order", None)),
                    "livery": _fmt_order(getattr(p, "active_livery_order", None)),
                    "mill": _fmt_order(getattr(p, "active_mill_order", None)),
                    "scouts": scouts_list,
                },
                "visas": visas_list,
                "tax_leases": tax_leases,
                "active_contracts": active_contracts,
            },
            "current_city": city_data,
            "map": map_data,
            "known_ledger": known_ledger,
            "venues": venues,
            "modal": modal,
            "journey_log": jlog,
            "notifications": list(self.notifications),
        }

    def _serialize_map(
        self, day: int, curr_city: Any, curr_road: Any
    ) -> Dict[str, Any]:
        p = self.player
        world = self.world
        knowledge = p.knowledge

        nodes = []
        if knowledge:
            for cid, mnode in knowledge.map_nodes.items():
                nd = mnode.to_dict()
                nd["is_current"] = bool(p.current_city == cid)
                # Stale believed Grain & Iron Ore prices (for optional map tags, strictly Fog of War)
                kmarket = p.known_market_data.get(cid, {})
                kprices = kmarket.get("prices", {})
                nd["stale_grain_price"] = (
                    round(float(kprices["Grain"]), 1) if "Grain" in kprices else None
                )
                nd["stale_iron_price"] = (
                    round(float(kprices["Iron Ore"]), 1)
                    if "Iron Ore" in kprices
                    else None
                )
                nd["stale_age"] = max(0, day - int(kmarket.get("last_updated_day", 1)))
                # Active fever badge ONLY visible for current city (no omniscient remote fever peeking!)
                af = (
                    self.engine.fever_manager.get_active_fever(cid)
                    if (p.current_city == cid and hasattr(self.engine, "fever_manager"))
                    else None
                )
                nd["has_active_fever"] = bool(af and af.status == "ACTIVE")
                nd["is_foreign"] = bool(
                    getattr(world.cities.get(cid), "is_foreign", False)
                )
                nd["tier_changed"] = bool(
                    mnode.previous_mapped_tier
                    and mnode.previous_mapped_tier != mnode.mapped_tier
                )
                nodes.append(nd)

        roads = []
        if knowledge:
            for rid, mroad in knowledge.map_roads.items():
                rd = mroad.to_dict()
                live_road = world.roads.get(rid)
                r_intel = knowledge.known_road_status.get(rid, {})
                ca = world.cities.get(mroad.city_a)
                cb = world.cities.get(mroad.city_b)
                is_border_crossing = bool(
                    (ca and cb)
                    and (
                        (
                            ca.tier == SettlementTier.BORDER_GATE
                            and getattr(ca, "foreign_gateway_city_id", None) == cb.city_id
                        )
                        or (
                            cb.tier == SettlementTier.BORDER_GATE
                            and getattr(cb, "foreign_gateway_city_id", None) == ca.city_id
                        )
                    )
                )
                rd["name"] = live_road.name if live_road else rid
                rd["crossing_river_name"] = (
                    live_road.crossing_river_name if live_road else None
                )
                rd["danger_level"] = (
                    round(float(live_road.danger_level), 2) if live_road else 0.25
                )
                rd["believed_bridge_status"] = r_intel.get(
                    "believed_bridge_status", mroad.mapped_bridge_status
                )
                rd["is_border_crossing"] = is_border_crossing
                rd["is_active"] = bool(curr_road and curr_road.road_id == rid)
                roads.append(rd)

        leads = [ml.to_dict() for ml in knowledge.map_leads.values()] if knowledge else []
        foreign_realms = (
            [dict(v) for v in knowledge.map_foreign_realms.values()]
            if knowledge and hasattr(knowledge, "map_foreign_realms")
            else []
        )

        travel_data = None
        if curr_road:
            from_cid = self.last_origin_city_id
            if from_cid not in (curr_road.city_a, curr_road.city_b):
                from_cid = (
                    curr_road.city_a
                    if p.target_city == curr_road.city_b
                    else curr_road.city_b
                )
            to_city = world.get_city(p.target_city) if p.target_city else None
            pct = min(
                1.0,
                max(0.0, float(p.road_progress_days) / max(0.1, float(curr_road.distance_days))),
            )
            travel_data = {
                "road_id": curr_road.road_id,
                "road_name": curr_road.name,
                "from_city_id": from_cid,
                "to_city_id": p.target_city,
                "to_city_name": to_city.name if to_city else p.target_city,
                "progress_days": round(float(p.road_progress_days), 2),
                "distance_days": round(float(curr_road.distance_days), 2),
                "pct": round(pct, 4),
                "terrain": _enum_val(curr_road.terrain_type),
                "crossing": curr_road.crossing_river_name
                or _enum_val(curr_road.crossing_type),
                "bridge_status": _enum_val(curr_road.bridge_status),
                "pontage_status": _enum_val(curr_road.pontage_status),
                "pace": _enum_val(p.caravan_pace),
                "weather": _enum_val(p.current_weather),
                "road_quality": round(float(curr_road.road_quality), 2),
                "danger_level": round(float(curr_road.danger_level), 2),
            }

        # Per-realm map partitioning + clickable Border Gate portals (strict Fog-of-War)
        home_rid = getattr(world, "home_realm_id", "realm_oakhaven")
        if curr_city is not None:
            current_realm_id = getattr(curr_city, "realm_id", None) or home_rid
        elif curr_road is not None:
            to_c = world.cities.get(p.target_city) if p.target_city else None
            from_c = world.cities.get(self.last_origin_city_id) if self.last_origin_city_id else None
            current_realm_id = (
                getattr(to_c, "realm_id", None)
                or getattr(from_c, "realm_id", None)
                or home_rid
            )
        else:
            current_realm_id = home_rid

        opposite_dirs = {
            "North": "South",
            "South": "North",
            "East": "West",
            "West": "East",
        }

        realms_list: List[Dict[str, Any]] = []
        if knowledge:
            known_nodes = list(knowledge.map_nodes.values())
            discovered_realm_ids: List[str] = []
            for mn in known_nodes:
                rid_val = mn.realm_id or home_rid
                if rid_val not in discovered_realm_ids:
                    discovered_realm_ids.append(rid_val)
            if current_realm_id not in discovered_realm_ids:
                discovered_realm_ids.insert(0, current_realm_id)

            fr_map = getattr(knowledge, "map_foreign_realms", {}) or {}

            for rid_val in discovered_realm_ids:
                r_obj = world.get_realm(rid_val) if hasattr(world, "get_realm") else None
                r_name = (
                    r_obj.name
                    if r_obj
                    else next(
                        (mn.realm_name for mn in known_nodes if (mn.realm_id or home_rid) == rid_val and mn.realm_name),
                        rid_val,
                    )
                )

                # Include all known nodes belonging to rid_val + any shared Border Gate leading into rid_val
                realm_node_ids: List[str] = []
                for mn in known_nodes:
                    mn_rid = mn.realm_id or home_rid
                    if mn_rid == rid_val or (
                        mn.mapped_tier == SettlementTier.BORDER_GATE.value
                        and mn.border_to_realm_id == rid_val
                    ):
                        if mn.city_id not in realm_node_ids:
                            realm_node_ids.append(mn.city_id)

                portals: List[Dict[str, Any]] = []
                # Outbound Border Gates on the edge of rid_val
                for mn in known_nodes:
                    mn_rid = mn.realm_id or home_rid
                    if (
                        mn_rid == rid_val
                        and mn.mapped_tier == SettlementTier.BORDER_GATE.value
                        and mn.border_to_realm_id
                    ):
                        target_rid = mn.border_to_realm_id
                        fr_info = fr_map.get(target_rid, {})
                        crossed = bool(fr_info.get("crossed", False) or mn.border_crossed)
                        intel_disc = bool(fr_info.get("intel_discovered", False) or crossed)
                        target_r_obj = world.get_realm(target_rid) if hasattr(world, "get_realm") else None
                        t_name = (
                            (
                                fr_info.get("realm_name")
                                or mn.border_to_realm_name
                                or (target_r_obj.name if target_r_obj else "Foreign Realm")
                            )
                            if intel_disc
                            else "Unmapped Foreign Realm"
                        )
                        portals.append(
                            {
                                "gate_city_id": mn.city_id,
                                "gate_name": mn.name,
                                "target_realm_id": target_rid,
                                "target_realm_name": t_name,
                                "direction": mn.border_direction or fr_info.get("direction") or "East",
                                "crossed": crossed,
                                "intel_discovered": intel_disc,
                                "is_return": False,
                                "ethos": _enum_val(target_r_obj.ethos)
                                if (intel_disc and target_r_obj)
                                else (fr_info.get("ethos") if intel_disc else None),
                                "contraband_goods": list(target_r_obj.contraband_goods)
                                if (intel_disc and target_r_obj)
                                else [],
                                "rumored_shortages": list(target_r_obj.rumored_shortages)
                                if (intel_disc and target_r_obj)
                                else [],
                            }
                        )

                # Return Border Gates connecting back from rid_val to the parent realm
                for mn in known_nodes:
                    mn_rid = mn.realm_id or home_rid
                    if (
                        mn.mapped_tier == SettlementTier.BORDER_GATE.value
                        and mn.border_to_realm_id == rid_val
                        and mn_rid != rid_val
                    ):
                        parent_r_obj = world.get_realm(mn_rid) if hasattr(world, "get_realm") else None
                        p_name = mn.realm_name or (parent_r_obj.name if parent_r_obj else mn_rid)
                        out_dir = mn.border_direction or "East"
                        portals.append(
                            {
                                "gate_city_id": mn.city_id,
                                "gate_name": mn.name,
                                "target_realm_id": mn_rid,
                                "target_realm_name": p_name,
                                "direction": opposite_dirs.get(out_dir, "West"),
                                "crossed": True,
                                "intel_discovered": True,
                                "is_return": True,
                                "ethos": _enum_val(parent_r_obj.ethos) if parent_r_obj else None,
                                "contraband_goods": [],
                                "rumored_shortages": [],
                            }
                        )

                realms_list.append(
                    {
                        "realm_id": rid_val,
                        "realm_name": r_name,
                        "is_home_realm": bool(r_obj.is_home_realm) if r_obj else (rid_val == home_rid),
                        "is_current_realm": (rid_val == current_realm_id),
                        "node_ids": realm_node_ids,
                        "portals": portals,
                    }
                )

        return {
            "current_realm_id": current_realm_id,
            "realms": realms_list,
            "nodes": nodes,
            "roads": roads,
            "leads": leads,
            "foreign_realms": foreign_realms,
            "travel": travel_data,
        }

    def _serialize_venues(self, city: Any, day: int) -> Dict[str, Any]:
        p = self.player
        world = self.world
        self._ensure_city_recruits(city.city_id)

        # 1. Marketplace
        is_bonded = p.is_in_bonded_transit(city.city_id)
        is_ruin = city.tier == SettlementTier.ABANDONED_RUIN
        is_outpost = city.tier == SettlementTier.OUTPOST
        avail_space = max(0.0, float(p.capacity) - float(p.get_inventory_weight()))
        market_rows = []
        if not is_ruin:
            for comm in Commodity:
                cname = comm.value
                spot = round(float(city.current_prices.get(cname, 10.0)), 2)
                base = round(float(city.base_prices.get(cname, spot)), 2)
                stock = round(float(city.inventory.get(cname, 0.0)), 2)
                p_qty = round(float(p.inventory.get(cname, 0.0)), 2)
                wt = float(get_commodity_weight(cname))
                max_wt = int(avail_space // max(0.05, wt))
                max_gold = int(p.gold // max(0.01, spot))
                max_buy = max(0, min(int(stock), max_wt, max_gold))
                market_rows.append(
                    {
                        "commodity": cname,
                        "spot_price": spot,
                        "base_price": base,
                        "stock": stock,
                        "player_qty": p_qty,
                        "unit_weight": wt,
                        "max_buy_qty": max_buy,
                        "ratio_vs_base": round(spot / max(0.1, base), 2),
                    }
                )

        # 2. Tavern (gossip, forensics, frontier leads, rivals in town)
        undiscovered_leads = [
            {
                "lead_id": lead.lead_id,
                "rumored_name": lead.rumored_name,
                "target_biome": lead.target_biome,
                "direction": lead.direction,
                "rumored_commodity": getattr(lead, "rumored_commodity", "Staples"),
                "rumored_facility": getattr(lead, "rumored_facility", ""),
                "description": lead.description,
                "scout_cost": round(float(lead.scout_cost), 1),
                "is_being_scouted": bool(getattr(lead, "is_being_scouted", False)),
            }
            for lead in world.get_uncharted_leads(city.city_id)
            if not getattr(lead, "is_being_scouted", False)
        ]

        rivals_here = []
        for rv in getattr(self.engine, "caravans", []):
            if (
                getattr(rv, "current_city", None) == city.city_id
                and getattr(rv, "status", "ACTIVE") != "BANKRUPT"
            ) or getattr(rv, "bankrupt_tavern_city_id", None) == city.city_id:
                cargo_offers = []
                mult = (
                    0.92
                    if rv.is_respected_peer()
                    else (1.20 if rv.is_bitter_rival() else 1.02)
                )
                for c_name, q_val in getattr(rv, "cargo", {}).items():
                    if q_val >= 1.0:
                        ask_p = round(
                            city.current_prices.get(c_name, 20.0) * mult, 1
                        )
                        cargo_offers.append(
                            {
                                "commodity": c_name,
                                "quantity": round(float(q_val), 1),
                                "ask_price": ask_p,
                            }
                        )
                rivals_here.append(
                    {
                        "caravan_id": rv.caravan_id,
                        "captain_name": rv.captain_name,
                        "company_name": rv.name,
                        "archetype": _enum_val(rv.archetype),
                        "status": rv.status,
                        "banner": rv.banner_impression,
                        "past_history": rv.past_history,
                        "personality_traits": list(rv.personality_traits),
                        "relation": int(rv.player_relation),
                        "standing_label": rv.get_standing_label(),
                        "wagon_count": int(rv.wagon_count),
                        "capacity": float(rv.capacity),
                        "guards": int(rv.guards),
                        "net_worth": round(float(rv.estimate_net_worth(world)), 1),
                        "grudges": [g.reason for g in rv.grudges[-3:]],
                        "recent_coups": list(rv.recent_coups[-2:]),
                        "cargo_offers": cargo_offers,
                    }
                )

        # 3. Barracks
        recruits_list = []
        for idx, r in enumerate(self.city_recruits.get(city.city_id, [])):
            hidden_c = max(0, len(r.traits) - len(r.discovered_traits))
            recruits_list.append(
                {
                    "index": idx,
                    "merc_id": r.merc_id,
                    "name": r.name,
                    "skill_title": r.get_skill_title(),
                    "combat_skill": int(r.combat_skill),
                    "daily_wage": round(float(r.daily_wage), 2),
                    "discovered_traits": list(r.discovered_traits),
                    "hidden_trait_count": hidden_c,
                    "first_impression": r.first_impression or r.description,
                    "portrait_variant": abs(hash(r.merc_id)) % 4,
                }
            )

        # 4. Counting House & Guilds
        guilds_in_city = world.get_guilds_in_city(city.city_id)
        guilds_data = []
        for g in guilds_in_city:
            st = int(p.get_guild_standing(g.guild_id))
            st_name = (
                "Senior Syndic"
                if st >= 2
                else ("Associate Factor" if st == 1 else "Outsider")
            )
            avail_contracts = []
            for c in g.active_contracts:
                if not c.completed and not any(
                    pc.contract_id == c.contract_id for pc in p.guild_contracts
                ):
                    t_name = (
                        world.get_city(c.target_city_id).name
                        if c.target_city_id in world.cities
                        else c.target_city_id
                    )
                    avail_contracts.append(
                        {
                            "contract_id": c.contract_id,
                            "commodity": c.commodity,
                            "quantity": float(c.quantity),
                            "target_city_id": c.target_city_id,
                            "target_city_name": t_name,
                            "deadline_day": int(c.deadline_day),
                            "days_left": int(c.deadline_day - day),
                            "bonus_pct": int(round(c.bonus_multiplier * 100)),
                        }
                    )
            fulfillable = []
            for pc in p.guild_contracts:
                if (
                    not pc.completed
                    and pc.target_city_id == city.city_id
                    and pc.guild_id == g.guild_id
                    and p.inventory.get(pc.commodity, 0.0) >= pc.quantity
                ):
                    fulfillable.append(
                        {
                            "contract_id": pc.contract_id,
                            "commodity": pc.commodity,
                            "quantity": float(pc.quantity),
                            "bonus_pct": int(round(pc.bonus_multiplier * 100)),
                        }
                    )
            guilds_data.append(
                {
                    "guild_id": g.guild_id,
                    "name": g.name,
                    "motto": g.motto,
                    "ethos": _enum_val(g.ethos),
                    "specialty": g.specialty_commodity,
                    "is_hq": city.city_id == g.headquarters_city_id,
                    "standing": st,
                    "standing_name": st_name,
                    "vault_balance": round(
                        float(p.guild_bank_balances.get(g.guild_id, 0.0)), 2
                    ),
                    "borrowing_limit": round(
                        float(calculate_borrowing_limit(p, g, world)), 2
                    ),
                    "interest_rate_pct": int(round(g.get_interest_rate() * 100)),
                    "is_defaulted": bool(p.is_defaulted_debtor.get(g.guild_id, False)),
                    "has_surety_letter": g.guild_id in p.guild_surety_letters,
                    "courier_fee": 0.0 if st >= GuildStanding.ASSOCIATE_FACTOR else 8.0,
                    "available_contracts": avail_contracts,
                    "fulfillable_contracts": fulfillable,
                }
            )

        # Foreign Visa offers at Metropolis, Guildhall, or Border Gate
        visa_offers = []
        if (
            city.tier in (SettlementTier.METROPOLIS, SettlementTier.BORDER_GATE)
            or guilds_in_city
        ):
            for rid, r in getattr(world, "realms", {}).items():
                if not r.is_home_realm and (r.border_intel_discovered or r.is_discovered):
                    fee = (
                        round(max(15.0, r.entry_visa_cost) * 1.15, 1)
                        if city.tier == SettlementTier.BORDER_GATE
                        else round(max(15.0, r.entry_visa_cost), 1)
                    )
                    existing_v = p.realm_visas.get(rid)
                    visa_offers.append(
                        {
                            "realm_id": rid,
                            "realm_name": r.name,
                            "ethos": _enum_val(r.ethos),
                            "visa_fee": fee,
                            "valid": bool(existing_v and existing_v.is_valid(day)),
                            "days_left": int(existing_v.days_remaining(day))
                            if existing_v
                            else 0,
                        }
                    )

        # Tax farm offer (TOWN)
        tax_farm_offer = p.get_town_tax_farm_offer(city, day)
        active_tax_here = next(
            (
                {
                    "tax_title": l.tax_title,
                    "total_collected": round(float(l.total_collected), 2),
                    "net_profit": round(float(l.net_profit), 2),
                    "days_collected": int(l.days_collected),
                    "expiry_day": int(l.expiry_day),
                }
                for l in p.active_tax_leases
                if l.city_id == city.city_id and l.status == "ACTIVE"
            ),
            None,
        )

        # Destroyed bridges adjacent to current city
        destroyed_bridges = []
        for _, road in world.get_neighbors(city.city_id):
            if road.bridge_status == BridgeStatus.DESTROYED:
                destroyed_bridges.append(
                    {
                        "road_id": road.road_id,
                        "road_name": road.name,
                        "river_name": road.crossing_river_name or "River Crossing",
                        "gold_cost": 120.0,
                        "timber_cost": 8.0,
                        "can_afford": p.gold >= 120.0
                        and p.inventory.get(Commodity.TIMBER.value, 0.0) >= 8.0,
                    }
                )

        # Merchant standings leaderboard
        standings = [
            {
                "name": f"{p.name} (YOU)",
                "archetype": "Independent Factor",
                "wagons": 1,
                "net_worth": round(float(calculate_player_net_worth(p, world)), 1),
                "standing": "SELF",
                "is_self": True,
                "note": f"Purse {p.gold:.0f}g | Vault {sum(p.guild_bank_balances.values()):.0f}g",
            }
        ]
        for rv in getattr(self.engine, "caravans", []):
            standings.append(
                {
                    "name": f"{rv.captain_name} ({rv.name})",
                    "archetype": _enum_val(rv.archetype),
                    "wagons": int(rv.wagon_count),
                    "net_worth": round(float(rv.estimate_net_worth(world)), 1),
                    "standing": f"{rv.get_standing_label()} ({rv.player_relation:+d})",
                    "is_self": False,
                    "status": rv.status,
                    "note": rv.recent_coups[-1]
                    if rv.recent_coups
                    else (
                        "Bankrupt in Tavern"
                        if rv.status == "BANKRUPT"
                        else f"On {rv.current_city or rv.current_road or 'Road'}"
                    ),
                }
            )
        standings.sort(key=lambda r: r["net_worth"], reverse=True)

        # 5. Wheelwright
        is_town_or_metro = city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)
        timber_stock = city.inventory.get(Commodity.TIMBER.value, 0.0)
        iron_stock = city.inventory.get(Commodity.IRON_ORE.value, 0.0)
        has_scarcity = timber_stock <= 0.0 or iron_stock <= 0.0
        base_ov_cost = 60.0 if p.wagon_condition >= 30.0 else 80.0
        base_ov_days = 2 if p.wagon_condition >= 30.0 else 3
        ov_cost = round(base_ov_cost * 1.75, 1) if has_scarcity else base_ov_cost
        ov_days = base_ov_days + 1 if has_scarcity else base_ov_days

        upgrades_catalog = [
            {
                "id": WagonUpgrade.IRON_REINFORCED_AXLES.value,
                "label": "Iron-Reinforced Axles",
                "cost": 120.0,
                "days": 2,
                "requires_town": True,
                "allowed": is_town_or_metro,
                "installed": WagonUpgrade.IRON_REINFORCED_AXLES.value in p.wagon_upgrades,
                "effect": "-35% road travel wear",
            },
            {
                "id": WagonUpgrade.WAXED_CANVAS_TILT.value,
                "label": "Waxed Canvas Tilt",
                "cost": 60.0,
                "days": 1,
                "requires_town": False,
                "allowed": True,
                "installed": WagonUpgrade.WAXED_CANVAS_TILT.value in p.wagon_upgrades,
                "effect": "100% protects Grain & Salt/Spice during stormy crossings",
            },
            {
                "id": WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT.value,
                "label": "Hidden Smuggler Compartment",
                "cost": 90.0,
                "days": 2,
                "requires_town": True,
                "allowed": is_town_or_metro,
                "installed": WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT.value
                in p.wagon_upgrades,
                "effect": "-15% gate customs audit suspicion",
            },
        ]

        # 6. Livery & Horse-Fair
        da = p.draft_animal
        da_prof = da.get_profile()
        farrier_cost = float(da_prof.get("farrier_cost", 8.0))
        trade_in = float(da_prof["trade_in_value"])
        horse_fair_options = []
        for atype in (
            DraftAnimalType.CART_HORSE,
            DraftAnimalType.HEAVY_OX_TEAM,
            DraftAnimalType.MOUNTAIN_MULES,
        ):
            prof = DRAFT_ANIMAL_PROFILES[atype.value]
            net_cost = max(15.0, round(float(prof["purchase_cost"]) - trade_in, 1))
            horse_fair_options.append(
                {
                    "animal_type": atype.value,
                    "capacity": float(prof["capacity"]),
                    "speed_mult": float(prof["speed_mult"]),
                    "net_cost": net_cost,
                    "is_current": atype == da.animal_type,
                    "description": prof["description"],
                }
            )

        # 7. Rural Mill / Processing Facility
        fac = getattr(city, "facility_type", RuralFacilityType.NONE)
        fac_key = _enum_val(fac)
        recipe = PROCESSING_RECIPES.get(fac_key)
        mill_data = {"available": False}
        if recipe and not is_ruin:
            fee, is_urban_taxed = EconomyEngine.calculate_refining_fee(city)
            in_comm = recipe["input_commodity"]
            out_comm = recipe["output_commodity"]
            fuel_comm = recipe["fuel_commodity"]
            fuel_ratio = float(recipe["fuel_ratio"])
            owned_in = float(p.inventory.get(in_comm, 0.0))
            owned_fuel = float(p.inventory.get(fuel_comm, 0.0)) if fuel_comm else 9999.0
            max_by_fuel = (
                int(owned_fuel / fuel_ratio)
                if (fuel_comm and fuel_ratio > 0)
                else int(owned_in)
            )
            max_refine = max(0, min(int(owned_in), max_by_fuel))
            mill_data = {
                "available": True,
                "facility_name": fac_key,
                "input_commodity": in_comm,
                "output_commodity": out_comm,
                "fuel_commodity": fuel_comm,
                "fuel_ratio": fuel_ratio,
                "owned_input": round(owned_in, 1),
                "owned_fuel": round(owned_fuel, 1) if fuel_comm else 0.0,
                "max_refine": max_refine,
                "fee": round(float(fee), 1),
                "is_urban_taxed": bool(is_urban_taxed),
                "days_required": int(recipe.get("days_required", 1)),
            }

        # 8. Border Gate details
        border_data = None
        if city.tier == SettlementTier.BORDER_GATE:
            target_realm = (
                world.get_realm(city.border_to_realm_id)
                if getattr(city, "border_to_realm_id", None)
                else None
            )
            intel_known = bool(
                target_realm
                and (target_realm.border_intel_discovered or target_realm.is_discovered)
            )
            border_data = {
                "target_realm_id": target_realm.realm_id if target_realm else None,
                "target_realm_name": target_realm.name
                if target_realm
                else "Unmapped Foreign Realm",
                "border_direction": getattr(city, "border_direction", "Frontier"),
                "is_crossed": bool(target_realm and target_realm.is_generated),
                "intel_known": intel_known,
                "ethos": _enum_val(target_realm.ethos) if (target_realm and intel_known) else None,
                "contraband_goods": list(target_realm.contraband_goods)
                if (target_realm and intel_known)
                else [],
                "rumored_shortages": list(target_realm.rumored_shortages)
                if (target_realm and intel_known)
                else [],
                "requires_guild_surety": bool(target_realm.requires_guild_surety)
                if (target_realm and intel_known)
                else False,
                "surety_bond_amount": float(target_realm.surety_bond_amount)
                if (target_realm and intel_known)
                else 0.0,
                "warden_visa_cost": round(
                    max(15.0, float(target_realm.entry_visa_cost)) * 1.15, 1
                )
                if target_realm
                else 0.0,
                "intel_cost": 5.0,
            }

        # 9. Generic Ephemeral Town Fever ("Speculators Alley") — NO hidden secrets leaked!
        town_fever_data = None
        active_fever = (
            self.engine.fever_manager.get_active_fever(city.city_id)
            if hasattr(self.engine, "fever_manager")
            else None
        )
        if active_fever and active_fever.status == "ACTIVE":
            panel = active_fever.get_status_panel(p, world, day)
            actions = active_fever.get_available_actions(p, world, day)
            # Safe public heat/gauge metric for the visual medieval dial
            gauge_val = 50.0
            gauge_label = "Market Temperament"
            if hasattr(active_fever, "bubble_heat"):
                gauge_val = float(getattr(active_fever, "bubble_heat", 50.0))
                gauge_label = "Bubble Heat"
            elif hasattr(active_fever, "lot_price") and hasattr(active_fever, "starting_price"):
                sp = max(1.0, float(getattr(active_fever, "starting_price", 20.0)))
                lp = float(getattr(active_fever, "lot_price", sp))
                gauge_val = min(100.0, max(5.0, (lp / sp) * 45.0))
                gauge_label = "Speculative Surge"
            elif hasattr(active_fever, "current_bid"):
                gauge_val = min(100.0, max(10.0, float(getattr(active_fever, "current_bid", 30.0)) / 2.5))
                gauge_label = "Auction Fever"

            town_fever_data = {
                "fever_id": active_fever.fever_id,
                "fever_type": active_fever.fever_type,
                "title": panel.get("title", active_fever.title),
                "subtitle": panel.get("subtitle", active_fever.subtitle),
                "category": panel.get("category", active_fever.display_category),
                "days_left": int(panel.get("days_left", max(0, active_fever.expiry_day - day))),
                "status_lines": list(panel.get("status_lines", [])),
                "position_lines": list(panel.get("position_lines", [])),
                "clues": list(panel.get("clues", [])),
                "recent_logs": list(panel.get("recent_logs", [])),
                "has_open_position": bool(active_fever.has_open_player_position()),
                "gauge": {"label": gauge_label, "value": round(gauge_val, 1), "max": 100.0},
                "actions": [asdict(a) for a in actions],
            }

        return {
            "available": True,
            "is_ruin": is_ruin,
            "market": {
                "available": not is_ruin,
                "is_outpost_barter": is_outpost,
                "is_bonded_locked": is_bonded,
                "bonded_remaining_duty": round(
                    float(getattr(p, "bonded_transit_remaining_duty", 0.0)), 2
                ),
                "rows": market_rows,
            },
            "tavern": {
                "available": not is_ruin,
                "gossip_cost": 5.0,
                "forensic_t1_cost": 15.0,
                "forensic_t2_cost": 40.0,
                "leads": undiscovered_leads,
                "rivals_here": rivals_here,
            },
            "barracks": {
                "available": not is_ruin,
                "recruits": recruits_list,
                "vet_cost": 5.0,
            },
            "counting_house": {
                "available": bool(
                    guilds_in_city
                    or city.tier
                    in (
                        SettlementTier.TOWN,
                        SettlementTier.METROPOLIS,
                        SettlementTier.BORDER_GATE,
                    )
                ),
                "guilds": guilds_data,
                "visa_offers": visa_offers,
                "tax_farm_offer": tax_farm_offer,
                "active_tax_here": active_tax_here,
                "destroyed_bridges": destroyed_bridges,
                "safe_conduct_cost": 150.0,
                "safe_conduct_available": city.tier == SettlementTier.METROPOLIS,
                "standings": standings,
            },
            "wheelwright": {
                "available": not is_ruin,
                "wagon_condition": round(float(p.wagon_condition), 1),
                "is_town_or_metro": is_town_or_metro,
                "has_scarcity": has_scarcity,
                "patch_cost": 15.0,
                "patch_days": 1,
                "overhaul_cost": ov_cost,
                "overhaul_days": ov_days,
                "upgrades": upgrades_catalog,
            },
            "livery": {
                "available": not is_ruin,
                "farrier_cost": farrier_cost,
                "shoe_label": "Replace Iron Shoes"
                if da_prof.get("requires_shoeing", True)
                else "Trim & Oil Cleft Hooves",
                "is_town_or_metro": is_town_or_metro,
                "horse_fair_options": horse_fair_options,
            },
            "mill": mill_data,
            "layover": {
                "available": not is_ruin,
                "shore_leave_cost": 5.0,
                "brokerage_earnings": 20.0,
            },
            "border_gate": border_data,
            "town_fever": town_fever_data,
        }

    def _serialize_modal(self, day: int) -> Optional[Dict[str, Any]]:
        p = self.player
        world = self.world

        # 1. Road Crisis
        if self.pending_crisis is not None:
            cr = self.pending_crisis
            return {
                "type": "crisis",
                "crisis_id": cr.crisis_id,
                "crisis_type": cr.crisis_type,
                "title": cr.title,
                "description": cr.description,
                "danger_level": round(float(cr.danger_level), 2),
                "options": [
                    {
                        "option_id": o.option_id,
                        "title": o.title,
                        "description": o.description,
                        "cost_summary": o.cost_summary,
                    }
                    for o in cr.options
                ],
            }

        # 2. Road Encounter with RivalCaptain
        if self.pending_road_encounter is not None:
            enc = self.pending_road_encounter
            rv = enc.rival
            actions = [
                {
                    "choice": "HAIL_GOSSIP",
                    "label": "Hail & Exchange Road Gossip",
                    "detail": "Gather fresh bridge & price word from their route (beware Cutthroat bluffs).",
                }
            ]
            if enc.same_direction and enc.encounter_type != "STRANDED_DISTRESS":
                actions.append(
                    {
                        "choice": "FORCED_MARCH_RACE",
                        "label": f"Push Forced March to Beat Them to {enc.rival_heading_city_name}",
                        "detail": "+0.6d lead, -5% wagon wear, -3 morale.",
                    }
                )
                if not rv.is_bitter_rival():
                    actions.append(
                        {
                            "choice": "JOIN_CONVOY",
                            "label": f"Ride Together in Convoy (+{rv.guards} allied guards)",
                            "detail": "Pool armed escorts for safer passage on the rest of this road.",
                        }
                    )
            if enc.encounter_type == "STRANDED_DISTRESS":
                actions.append(
                    {
                        "choice": "DISTRESS_HELP",
                        "label": "Roadside Distress Rescue",
                        "detail": "Supply repair timber at +65% markup or lend teamsters -> Coin & Goodwill.",
                    }
                )
                actions.append(
                    {
                        "choice": "DISTRESS_VULTURE",
                        "label": "Ruthless Distress Buyout (-40% cargo discount)",
                        "detail": "Buy their stranded cargo cheap -> Fast profit + lasting Grudge.",
                    }
                )
            actions.append(
                {
                    "choice": "RIDE_ON",
                    "label": "Tip Hat & Ride On",
                    "detail": "Keep your own pace without parley.",
                }
            )
            return {
                "type": "road_encounter",
                "encounter_id": enc.encounter_id,
                "encounter_type": enc.encounter_type,
                "road_name": enc.road_name,
                "captain_name": rv.captain_name,
                "company_name": rv.name,
                "archetype": _enum_val(rv.archetype),
                "relation": int(rv.player_relation),
                "standing_label": rv.get_standing_label(),
                "past_history": rv.past_history,
                "visual_clues": enc.visual_clues,
                "actions": actions,
            }

        # 3. Catastrophic Breakdown
        if getattr(p, "stranded_breakdown", None) is not None:
            bd = p.stranded_breakdown
            return {
                "type": "breakdown",
                "breakdown_type": bd.get("type", "SNAPPED_AXLE"),
                "condition": round(float(bd.get("condition", p.wagon_condition)), 1),
                "road_name": world.get_road(p.current_road).name
                if p.current_road in world.roads
                else "Wilderness Trail",
            }

        # 4. Border Crossing ("Papers, Please")
        if self.pending_border_crossing is not None:
            ins = self.pending_border_crossing
            risk, _ = ins.calculate_smuggling_detection_risk(p)
            pack_prof = ins.packing_profile or GatehouseEngine.calculate_cargo_obfuscation(
                p, contraband_goods=ins.contraband_rules
            )
            return {
                "type": "border_crossing",
                "gate_city_name": ins.gate_city_name,
                "target_realm_name": ins.target_realm_name,
                "target_realm_ethos": _enum_val(ins.target_realm_ethos),
                "visa_status": ins.visa_status,
                "visa_expiry_day": ins.visa_expiry_day,
                "requires_guild_surety": bool(ins.requires_guild_surety),
                "has_guild_surety": bool(ins.has_guild_surety),
                "has_posted_bond": bool(ins.has_posted_bond),
                "surety_bond_amount": float(ins.surety_bond_amount),
                "contraband_rules": list(ins.contraband_rules),
                "contraband_found": {
                    k: round(float(v), 1) for k, v in ins.contraband_found.items()
                },
                "realm_standing": int(ins.realm_standing),
                "is_legally_clear": bool(ins.is_legally_clear()),
                "smuggling_risk_pct": int(round(risk * 100)),
                "packing_profile": {
                    "label": pack_prof.label,
                    "mod_border_smuggle": round(float(pack_prof.mod_border_smuggle), 3),
                },
            }

        # 5. Arrival Encounter (Gatehouse / Reeve / Ruin / Outpost / Border Gate)
        if self.pending_arrival_city_id is not None:
            dest = world.get_city(self.pending_arrival_city_id)
            enc = getattr(p, "pending_arrival_encounter", None)
            tier = dest.tier

            if tier == SettlementTier.OUTPOST:
                return {
                    "type": "arrival",
                    "subtype": "outpost",
                    "city_id": dest.city_id,
                    "city_name": dest.name,
                    "tier": tier.value,
                    "summary": (
                        f"You ride past the rough log palisade of {dest.name} with zero gate customs. "
                        "Frontier barter rules apply to large cargo sales here."
                    ),
                }
            if tier == SettlementTier.BORDER_GATE:
                return {
                    "type": "arrival",
                    "subtype": "border_gate",
                    "city_id": dest.city_id,
                    "city_name": dest.name,
                    "tier": tier.value,
                    "summary": (
                        f"Your wagons enter the domestic yard of {dest.name}. "
                        "Visit the Border Inn for foreign customs rules or approach the Border Warden when ready to cross."
                    ),
                }
            if tier == SettlementTier.ABANDONED_RUIN or isinstance(enc, RuinScavengeCheck):
                total_combat = sum(getattr(m, "combat_skill", 4) for m in p.mercenaries)
                return {
                    "type": "arrival",
                    "subtype": "ruin",
                    "city_id": dest.city_id,
                    "city_name": dest.name,
                    "tier": tier.value,
                    "combat_rating": int(total_combat),
                    "summary": (
                        f"Weeds choke the shattered masonry plaza of {dest.name}. "
                        f"Your mercenary retinue prepares a salvage perimeter sweep (Combat Rating: {total_combat})."
                    ),
                }
            if isinstance(enc, ReeveEncounter) or tier == SettlementTier.VILLAGE:
                has_cargo = p.get_inventory_weight() > 0.001
                standing = int(p.village_standing.get(dest.city_id, 0))
                fee_gold = float(enc.fee_gold) if isinstance(enc, ReeveEncounter) else 5.0
                is_xeno = bool(getattr(enc, "is_xenophobic", False))
                rep_passed = bool(getattr(enc, "reputation_passed", False))
                return {
                    "type": "arrival",
                    "subtype": "reeve",
                    "city_id": dest.city_id,
                    "city_name": dest.name,
                    "tier": tier.value,
                    "has_cargo": has_cargo,
                    "standing": standing,
                    "fee_gold": fee_gold,
                    "is_xenophobic": is_xeno,
                    "reputation_passed": rep_passed,
                    "has_grain": p.inventory.get("Grain", 0.0) >= 1.0,
                    "has_salt": p.inventory.get("Salt/Spice", 0.0) >= 1.0,
                }

            # Town / Metropolis Gatehouse Inspection
            if not isinstance(enc, GatehouseInspection):
                enc = GatehouseEngine.assess_arrival(dest, p, p.inventory, day)
                p.pending_arrival_encounter = enc
            has_cargo = p.get_inventory_weight() > 0.001
            if not has_cargo or not enc or not enc.items:
                return {
                    "type": "arrival",
                    "subtype": "gatehouse_empty",
                    "city_id": dest.city_id,
                    "city_name": dest.name,
                    "tier": tier.value,
                    "expired_visa": bool(getattr(enc, "expired_visa", False)) if enc else False,
                    "expired_visa_fine": float(getattr(enc, "expired_visa_fine", 0.0)) if enc else 0.0,
                    "expired_visa_realm_name": getattr(enc, "expired_visa_realm_name", "") if enc else "",
                    "summary": f"Customs guards inspect your empty wagon beds and wave you into {dest.name}.",
                }

            intel = p.known_market_data.get(dest.city_id, {})
            known_posture = intel.get("known_customs_posture", "UNKNOWN")
            staleness = day - int(intel.get("customs_intel_day", 0))
            pack_prof = enc.packing_profile or GatehouseEngine.calculate_cargo_obfuscation(p)
            return {
                "type": "arrival",
                "subtype": "gatehouse",
                "city_id": dest.city_id,
                "city_name": dest.name,
                "tier": tier.value,
                "is_metropolis": dest.tier == SettlementTier.METROPOLIS,
                "expired_visa": bool(enc.expired_visa),
                "expired_visa_fine": round(float(enc.expired_visa_fine), 1),
                "expired_visa_detention_days": int(enc.expired_visa_detention_days),
                "expired_visa_realm_name": enc.expired_visa_realm_name,
                "nominal_toll": round(float(enc.nominal_toll), 2),
                "effective_nominal_toll": round(float(enc.effective_nominal_toll), 2),
                "has_safe_conduct": bool(enc.has_safe_conduct),
                "known_posture": known_posture,
                "posture_staleness_days": int(staleness),
                "posture_source": intel.get("customs_intel_source", "Unreported"),
                "packing_profile": {
                    "label": pack_prof.label,
                    "mod_70": round(float(pack_prof.mod_70), 3),
                    "mod_40": round(float(pack_prof.mod_40), 3),
                },
                "items": [
                    {
                        "commodity": it.commodity,
                        "quantity": round(float(it.quantity), 1),
                        "base_price": round(float(it.base_price), 1),
                        "tariff_rate_pct": round(float(it.tariff_rate) * 100.0, 1),
                        "line_toll": round(float(it.line_toll), 2),
                        "note": it.exemption_reason or "Standard Charter Duty",
                    }
                    for it in enc.items
                ],
                "bonded_toll_cost": round(float(enc.effective_nominal_toll) * 0.20, 2),
            }

        # 6. Day-30 Tallage Audit
        if self.pending_tallage_day30:
            city = (
                world.get_city(p.current_city)
                if p.current_city in world.cities
                else list(world.cities.values())[0]
            )
            bank_total = round(sum(getattr(p, "guild_bank_balances", {}).values()), 2)
            cargo_val = round(
                sum(
                    city.current_prices.get(comm, 20.0) * qty
                    for comm, qty in p.inventory.items()
                    if qty > 0
                ),
                2,
            )
            return {
                "type": "tallage_day30",
                "city_name": city.name,
                "bank_total": bank_total,
                "bank_tithe": round(bank_total * 0.10, 2),
                "cargo_value": cargo_val,
                "purse_gold": round(float(p.gold), 2),
                "physical_assets": round(cargo_val + p.gold, 2),
            }

        # 7. Chronicle Report
        if self.chronicle_result is not None:
            return {"type": "chronicle", **self.chronicle_result}

        return None

    # ------------------------------------------------------------------
    # Action Dispatcher
    # ------------------------------------------------------------------

    def handle_action(self, action_type: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        payload = payload or {}
        with self.lock:
            result = self._dispatch_action_unlocked(action_type, payload)
            if len(result) == 2:
                ok, msg = result  # type: ignore[misc]
                extra = None
            else:
                ok, msg, extra = result
            if msg:
                self._add_toast("success" if ok else "error", msg)
            state = self._serialize_state_unlocked()
            return {
                "ok": bool(ok),
                "message": msg,
                "extra": extra or {},
                "state": state,
            }

    def _dispatch_action_unlocked(
        self, action_type: str, payload: Dict[str, Any]
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        day = self.engine.current_day
        p = self.player
        world = self.world
        ledger = self.ledger

        if action_type == "new_game":
            seed = payload.get("seed")
            if seed is not None and seed != "":
                try:
                    seed = int(seed)
                except (TypeError, ValueError):
                    seed = None
            else:
                seed = None
            self._init_game(seed=seed)
            return True, "Started a fresh mercantile enterprise!", None

        if action_type == "generate_chronicle":
            use_ai = bool(payload.get("use_ai", False))
            ep = export_chronicle_payload(
                self.engine, output_filepath="month_1_chronicle_payload.json"
            )
            story_text = ""
            ai_used = False
            if use_ai:
                try:
                    ai_used = bool(
                        generate_chronicle(
                            payload_filepath="month_1_chronicle_payload.json",
                            output_filepath="month_1_chronicle_story.md",
                            preview_filepath="month_1_prompt_preview.txt",
                        )
                    )
                    if os.path.exists("month_1_chronicle_story.md"):
                        with open("month_1_chronicle_story.md", "r", encoding="utf-8") as f:
                            story_text = f.read()
                except Exception as exc:
                    story_text = f"Chronicle AI narrator unavailable ({exc}). Showing verified ledger summary."
            vault_total = sum(getattr(p, "guild_bank_balances", {}).values())
            net_worth = round(float(p.gold + vault_total), 2)
            self.chronicle_result = {
                "day": day,
                "net_worth": net_worth,
                "profit": round(net_worth - 250.0, 2),
                "journey_count": len(ep.get("player_journey_log", [])),
                "verified_chains": len(ep.get("verified_causal_chains", [])),
                "mysteries": len(ep.get("unresolved_mysteries", [])),
                "ai_used": ai_used,
                "story": story_text,
                "highlights": [
                    e.get("summary", "") if isinstance(e, dict) else getattr(e, "summary", "")
                    for e in p.journey_log[-8:]
                ],
            }
            return True, "Counting-House Chronicle compiled.", self.chronicle_result

        if action_type == "close_chronicle":
            self.chronicle_result = None
            return True, "Returned to enterprise ledger.", None

        # --- Modal Resolutions (always permitted for their active modal) ---
        if action_type == "resolve_crisis":
            if self.pending_crisis is None or not p.current_road:
                return False, "No active road crisis to resolve.", None
            road = world.get_road(p.current_road)
            opt_id = int(payload.get("option_id", 1))
            res = resolve_road_crisis(
                self.pending_crisis, opt_id, p, road, day, rng=self.engine._rng
            )
            self.pending_crisis = None
            return True, res.outcome_summary, {"gold_lost": res.gold_lost}

        if action_type == "resolve_road_encounter":
            if self.pending_road_encounter is None:
                return False, "No roadside caravan encounter active.", None
            choice = str(payload.get("choice", "RIDE_ON"))
            res = resolve_road_encounter(
                encounter=self.pending_road_encounter,
                choice=choice,
                player=p,
                world=world,
                ledger=ledger,
                day=day,
                rng=self.engine._rng,
            )
            self.pending_road_encounter = None
            return True, res.get("summary", "Caravans parted ways."), res

        if action_type == "resolve_breakdown":
            if not getattr(p, "stranded_breakdown", None):
                return False, "Your wagon is not stranded.", None
            choice = str(payload.get("choice", "jury_rig"))
            if choice == "jury_rig":
                for _ in range(2):
                    self.engine.step_one_day(
                        skip_crisis_check=True,
                        auto_resolve_arrival=False,
                        auto_resolve_tallage=False,
                    )
                ok, msg = p.jury_rig_wagon_wilderness(
                    self.engine.current_day, world, ledger
                )
            else:
                ok, msg = p.jettison_cargo_breakdown(day, world, ledger)
            return ok, msg, None

        if action_type == "resolve_border":
            if self.pending_border_crossing is None or not p.current_city:
                return False, "No active border crossing inspection.", None
            gate_city = world.get_city(p.current_city)
            ins = self.pending_border_crossing
            choice = str(payload.get("choice", "cancel"))
            target_id = self.pending_border_target_id
            if choice == "cancel":
                self.pending_border_crossing = None
                self.pending_border_target_id = None
                return True, "Returned to the domestic border yard.", None

            if choice in ("legal", "legal_bond"):
                res = ins.resolve_legal_crossing(
                    p,
                    gate_city,
                    world,
                    ledger,
                    day,
                    post_cash_bond=(choice == "legal_bond"),
                )
                if res.get("success"):
                    for cid in world.cities:
                        self._ensure_city_recruits(cid)
                    self.pending_border_crossing = None
                    depart_id = target_id or getattr(gate_city, "foreign_gateway_city_id", None)
                    self.pending_border_target_id = None
                    # Start travel if caller passed depart_after
                    if payload.get("depart_after") and depart_id and depart_id in world.cities:
                        self.last_origin_city_id = p.current_city
                        p.start_travel(depart_id, world, self.engine.current_day)
                    return True, res["message"], res
                else:
                    det = int(res.get("detention_days", 0))
                    for _ in range(det):
                        self.engine.step_one_day(
                            skip_crisis_check=True,
                            auto_resolve_arrival=False,
                            auto_resolve_tallage=False,
                        )
                    self.pending_border_crossing = None
                    self.pending_border_target_id = None
                    return False, res.get("message", "Border crossing denied."), res

            if choice == "forged_manifest":
                res = ins.resolve_forged_manifest_run(
                    p, gate_city, world, ledger, day
                )
                if res.get("success"):
                    for cid in world.cities:
                        self._ensure_city_recruits(cid)
                    for _ in range(int(res.get("days_added", 0))):
                        self.engine.step_one_day(
                            skip_crisis_check=True,
                            auto_resolve_arrival=False,
                            auto_resolve_tallage=False,
                        )
                    self.pending_border_crossing = None
                    depart_id = target_id or getattr(gate_city, "foreign_gateway_city_id", None)
                    self.pending_border_target_id = None
                    if payload.get("depart_after") and depart_id and depart_id in world.cities:
                        self.last_origin_city_id = p.current_city
                        p.start_travel(depart_id, world, self.engine.current_day)
                    return True, res.get("message", "Border run succeeded!"), res
                else:
                    for _ in range(int(res.get("detention_days", 0))):
                        self.engine.step_one_day(
                            skip_crisis_check=True,
                            auto_resolve_arrival=False,
                            auto_resolve_tallage=False,
                        )
                    self.pending_border_crossing = None
                    self.pending_border_target_id = None
                    return False, res.get("message", "Intercepted at the border!"), res
            return False, "Unknown border choice.", None

        if action_type == "resolve_arrival":
            if self.pending_arrival_city_id is None:
                return False, "No arrival encounter awaiting clearance.", None
            dest = world.get_city(self.pending_arrival_city_id)
            enc = getattr(p, "pending_arrival_encounter", None)
            choice = str(payload.get("choice", "enter"))

            # Outpost / Border Gate / Empty Gatehouse
            if dest.tier in (SettlementTier.OUTPOST, SettlementTier.BORDER_GATE):
                p.pending_arrival_encounter = None
                self.pending_arrival_city_id = None
                return True, f"Entered {dest.name}.", None

            if dest.tier == SettlementTier.ABANDONED_RUIN or isinstance(
                enc, RuinScavengeCheck
            ):
                if isinstance(enc, RuinScavengeCheck):
                    res = enc.resolve(p, dest, ledger, day)
                    msg = res.get("summary", f"Completed perimeter sweep of {dest.name}.")
                else:
                    msg = f"Completed perimeter sweep of {dest.name}."
                p.pending_arrival_encounter = None
                self.pending_arrival_city_id = None
                return True, msg, None

            if isinstance(enc, ReeveEncounter) or dest.tier == SettlementTier.VILLAGE:
                has_cargo = p.get_inventory_weight() > 0.001
                if not has_cargo or (
                    isinstance(enc, ReeveEncounter) and enc.reputation_passed
                ):
                    if isinstance(enc, ReeveEncounter) and enc.reputation_passed:
                        enc.resolve_reputation_pass(p, dest, ledger, day)
                    p.pending_arrival_encounter = None
                    self.pending_arrival_city_id = None
                    return True, f"Welcomed onto the village green of {dest.name}.", None

                if choice == "coin":
                    res = enc.resolve_pay_coin(p, dest, ledger, day) if isinstance(enc, ReeveEncounter) else {"summary": "Paid customary fee."}
                    p.pending_arrival_encounter = None
                    self.pending_arrival_city_id = None
                    return True, res.get("summary", f"Paid village gift and entered {dest.name}."), res
                if choice == "food":
                    food_comm = (
                        "Grain"
                        if p.inventory.get("Grain", 0.0) >= 1.0
                        else ("Salt/Spice" if p.inventory.get("Salt/Spice", 0.0) >= 1.0 else None)
                    )
                    if not food_comm:
                        return False, "No Grain or Salt/Spice in your wagon to offer the Reeve.", None
                    res = enc.resolve_pay_food(p, dest, ledger, day) if isinstance(enc, ReeveEncounter) else {"summary": f"Offered {food_comm}."}
                    p.pending_arrival_encounter = None
                    self.pending_arrival_city_id = None
                    return True, res.get("summary", f"Offered provisions and entered {dest.name}."), res
                if choice == "persuade":
                    is_xeno = bool(getattr(enc, "is_xenophobic", False))
                    has_silver = any(
                        "Silver-Tongued" in getattr(m, "traits", [])
                        for m in p.mercenaries
                    )
                    chance = 0.85 if has_silver else (0.35 if is_xeno else 0.60)
                    if self.engine._rng.random() < chance:
                        p.village_standing[dest.city_id] = p.village_standing.get(dest.city_id, 0) + 1
                        p.pending_arrival_encounter = None
                        self.pending_arrival_city_id = None
                        return True, f"Your persuasion won over {dest.name}'s elders! Toll waived.", None
                    return False, "The Village Reeve shook his head: 'Words do not fill our granary.'", None
                if choice == "turn_back":
                    p.pending_arrival_encounter = None
                    self.pending_arrival_city_id = None
                    return True, f"Hitched up the team outside {dest.name} ready to depart.", None
                return False, "Invalid village reeve choice.", None

            # TOWN / METROPOLIS Gatehouse
            if not isinstance(enc, GatehouseInspection):
                enc = GatehouseEngine.assess_arrival(dest, p, p.inventory, day)
                p.pending_arrival_encounter = enc

            if getattr(enc, "expired_visa", False) and not getattr(enc, "_visa_fine_settled", False):
                enc.resolve_expired_visa_penalty(p, dest, ledger, day)
                enc._visa_fine_settled = True  # type: ignore[attr-defined]
                for _ in range(int(getattr(enc, "expired_visa_detention_days", 0))):
                    self.engine.step_one_day(
                        skip_crisis_check=True,
                        auto_resolve_arrival=False,
                        auto_resolve_tallage=False,
                    )

            if p.get_inventory_weight() <= 0.001 or not enc or not enc.items or choice == "enter":
                p.pending_arrival_encounter = None
                self.pending_arrival_city_id = None
                return True, f"Cleared gatehouse and entered {dest.name}.", None

            if choice in ("100", "70", "40"):
                decl_map = {
                    "100": CustomsDeclaration.FULL_100,
                    "70": CustomsDeclaration.CUSTOMARY_70,
                    "40": CustomsDeclaration.AGGRESSIVE_40,
                }
                res = enc.resolve_declaration(p, dest, ledger, day, decl_map[choice])
                p.pending_arrival_encounter = None
                self.pending_arrival_city_id = None
                if not res.get("caught"):
                    return True, f"Customs cleared ({decl_map[choice].value}). Paid {res.get('paid_gold', 0):.1f}g duty.", res
                return True, f"Customs audit caught discrepancy! Penalty {res.get('total_due', 0):.1f}g (paid {res.get('paid_cash', 0):.1f}g).", res

            if choice == "scout":
                ok, msg, info = p.scout_wayside_customs(dest, day, cost=5.0)
                return ok, f"{msg} Live posture: {info.get('posture')}" if ok else msg, info

            if choice == "in_kind":
                res = enc.resolve_pay_in_kind(p, dest, ledger, day)
                p.pending_arrival_encounter = None
                self.pending_arrival_city_id = None
                return True, f"Prisage settled in kind at {dest.name}.", res

            if choice == "safe_conduct":
                if dest.tier != SettlementTier.METROPOLIS:
                    return False, "Safe-Conduct Charters are only sold at Metropolis gates.", None
                if p.gold < 150.0:
                    return False, "Insufficient coin (150.0g required).", None
                p.gold = round(p.gold - 150.0, 2)
                dest.wealth = round(dest.wealth + 150.0, 2)
                p.safe_conduct_passes[dest.city_id] = day + 30
                enc.has_safe_conduct = True
                enc.effective_nominal_toll = round(enc.nominal_toll * 0.5, 2)
                return True, f"Purchased 30-day Safe-Conduct Charter for {dest.name}! All duties halved.", None

            if choice == "bonded":
                res = enc.resolve_bonded_transit(p, dest, ledger, day)
                if not res.get("success"):
                    return False, f"Insufficient coin for 20% road toll ({res.get('toll_cost', 0):.1f}g).", res
                p.pending_arrival_encounter = None
                self.pending_arrival_city_id = None
                return True, f"Bonded Transit granted ({res['toll_paid']:.1f}g road toll). Market sales sealed.", res

            if choice == "ring_road":
                res = enc.resolve_ring_road_bypass(p, dest, ledger, day)
                if not res.get("success"):
                    return False, res.get("message", "Ring-road bypass blocked."), res
                p.pending_arrival_encounter = None
                self.pending_arrival_city_id = None
                return True, f"Completed wayside ring-road bypass around {dest.name} (0g toll).", res

            if choice == "smuggler":
                res = enc.resolve_smuggler_bypass(p, dest, ledger, day)
                if not res.get("caught"):
                    self.engine.step_one_day(
                        skip_crisis_check=True,
                        auto_resolve_arrival=False,
                        auto_resolve_tallage=False,
                    )
                    p.pending_arrival_encounter = None
                    self.pending_arrival_city_id = None
                    return True, f"Smuggler's goat-track bypass succeeded! Evaded {enc.effective_nominal_toll:.1f}g duty (+1 day, -{res.get('wear_penalty', 0):.1f}% wear).", res
                p.pending_arrival_encounter = None
                self.pending_arrival_city_id = None
                return True, f"Smuggler bypass intercepted! Fined {res.get('penalty', 0):.1f}g ({res.get('paid_cash', 0):.1f}g cash).", res

            if choice == "turn_back":
                p.pending_arrival_encounter = None
                self.pending_arrival_city_id = None
                return True, f"Remained outside {dest.name}'s gatehouse.", None

            return False, "Unsupported arrival choice.", None

        if action_type == "resolve_tallage":
            if not self.pending_tallage_day30:
                return False, "No Day-30 tallage review pending.", None
            decl = str(payload.get("declaration_type", "CUSTOMARY_65"))
            res = p.conduct_tallage_audit(world, ledger, declaration_type=decl, day=30)
            self.pending_tallage_day30 = False
            return True, (
                f"Day-30 Tallage ({decl}): Paid {res.get('tithe_paid', 0):.1f}g tithe."
                + (" AUDIT CAUGHT DISCREPANCY!" if res.get("audit_caught") else "")
            ), res

        # Prevent background world actions if a blocking modal is waiting
        if self._has_blocking_modal():
            return False, "Resolve the active caravan notice first.", None

        # --- Travel Step ---
        if action_type == "travel_step_day":
            if not p.current_road:
                return False, "Your caravan is not currently on a road.", None
            telemetry = self.engine.step_one_day(
                skip_crisis_check=False,
                auto_resolve_arrival=False,
                auto_resolve_tallage=False,
            )
            if telemetry.get("road_crisis") is not None:
                self.pending_crisis = telemetry["road_crisis"]
            if telemetry.get("road_encounter") is not None:
                self.pending_road_encounter = telemetry["road_encounter"]
            if telemetry.get("player_arrived") and p.current_city:
                self.pending_arrival_city_id = p.current_city
                self._ensure_city_recruits(p.current_city)
            if (
                telemetry.get("day") == 30
                and len(getattr(p, "tallage_history", [])) == 0
            ):
                self.pending_tallage_day30 = True

            msg = f"Day {telemetry['day']} marched along the trade road."
            if telemetry.get("player_arrived"):
                msg = f"Arrived at {world.get_city(p.current_city).name}!"
            elif self.pending_crisis:
                msg = f"Road crisis triggered: {self.pending_crisis.title}"
            elif self.pending_road_encounter:
                msg = f"Met {self.pending_road_encounter.rival.captain_name} on the road!"
            return True, msg, {"arrived": bool(telemetry.get("player_arrived"))}

        # Must be in a city for city/venue/departure actions
        if not p.current_city:
            return False, "Action unavailable while traveling on the open road.", None

        city = world.get_city(p.current_city)
        self._ensure_city_recruits(city.city_id)

        # --- Departure ---
        if action_type == "depart_road":
            locked, reasons = p.has_departure_lock()
            if locked:
                return False, "Departure locked: " + "; ".join(reasons), None
            target_id = str(payload.get("target_city_id", ""))
            if not target_id or target_id not in world.cities:
                return False, "Unknown destination city.", None
            if not world.get_road_between(city.city_id, target_id):
                return False, f"No road connects {city.name} and {target_id}.", None

            # Border Gate -> Foreign Gateway interception ("Papers, Please")
            if (
                city.tier == SettlementTier.BORDER_GATE
                and getattr(city, "foreign_gateway_city_id", None) == target_id
                and not payload.get("bypass_border_check")
            ):
                t_realm = world.get_realm(city.border_to_realm_id) if city.border_to_realm_id else None
                if not (t_realm and t_realm.is_generated):
                    self.pending_border_crossing = GatehouseEngine.assess_border_crossing(
                        city, world, p, day
                    )
                    self.pending_border_target_id = target_id
                    return True, "Border Warden demands travel papers before raising the portcullis.", None

            pace_val = str(payload.get("pace", CaravanPace.STEADY.value))
            pace = CaravanPace.STEADY
            for cp in CaravanPace:
                if cp.value == pace_val or cp.name == pace_val:
                    pace = cp
                    break

            # Liquidate any open Town Fever position on departure
            active_fever = (
                self.engine.fever_manager.get_active_fever(city.city_id)
                if hasattr(self.engine, "fever_manager")
                else None
            )
            dep_note = ""
            if active_fever and active_fever.has_open_player_position():
                dep_note = active_fever.on_player_depart_city(p, world, ledger, day) or ""

            self.last_origin_city_id = city.city_id
            started = p.start_travel(target_id, world, day, pace=pace)
            if not started:
                return False, "Failed to initiate travel along route.", None
            tname = world.get_city(target_id).name
            return True, f"Caravan departed {city.name} for {tname} ({pace.value}). {dep_note}".strip(), None

        # --- Marketplace ---
        if action_type == "market_buy":
            comm = str(payload.get("commodity", ""))
            qty = float(payload.get("quantity", 0.0))
            ok = p.buy_goods(comm, qty, world, ledger, day)
            if ok:
                return True, f"Purchased {qty:.1f} {comm} in {city.name}.", None
            return False, f"Could not purchase {qty:.1f} {comm} (check purse gold, wagon space, or city stock).", None

        if action_type == "market_sell":
            comm = str(payload.get("commodity", ""))
            qty = float(payload.get("quantity", 0.0))
            if p.is_in_bonded_transit(city.city_id):
                return False, "Cargo is sealed under Bonded Transit! Unseal your cargo before selling.", None
            ok = p.sell_goods(comm, qty, world, ledger, day)
            if ok:
                return True, f"Sold {qty:.1f} {comm} in {city.name}.", None
            return False, f"Could not sell {qty:.1f} {comm}.", None

        if action_type == "unseal_bonded_cargo":
            if not p.is_in_bonded_transit(city.city_id):
                return False, "Your wagon is not under Bonded Transit seals here.", None
            rem = float(getattr(p, "bonded_transit_remaining_duty", 0.0))
            if p.gold < rem:
                return False, f"Insufficient gold ({rem:.1f}g needed to unseal cargo).", None
            paid = p.pay_unseal_bonded_duty(city, ledger, day)
            return True, f"Unsealed wagon cargo after paying {paid:.1f}g duty.", None

        # --- Tavern ---
        if action_type == "tavern_gossip":
            ok, msg, _ = p.gather_road_gossip(world, day, cost=5.0)
            return ok, msg, None

        if action_type == "tavern_forensics":
            tier = int(payload.get("tier", 1))
            ok, msg, events = p.forensic_market_inquiry(tier=tier, world=world, ledger=ledger, day=day)
            ev_list = [
                f"Day {e.day:02d} [{e.location_id.upper()} | {e.event_type}]: {e.truth_summary}"
                for e in (events or [])
            ]
            return ok, msg, {"events": ev_list}

        if action_type == "dispatch_scout":
            lead_id = str(payload.get("lead_id", ""))
            ok, msg, res = p.scout_frontier_trail(
                lead_id, world, ledger, day, immediate=False
            )
            return ok, msg, None

        if action_type == "rival_tavern_chat":
            cid = str(payload.get("caravan_id", ""))
            rv = next((r for r in self.engine.caravans if r.caravan_id == cid), None)
            if not rv:
                return False, "Captain not found at tavern.", None
            cost = 10.0 if rv.status == "BANKRUPT" else 5.0
            if p.gold < cost:
                return False, f"Insufficient coin ({cost:.0f}g required).", None
            p.gold = round(p.gold - cost, 2)
            if rv.status == "BANKRUPT":
                rv.adjust_relation(+15)
                others = [c for c in world.cities.values() if c.city_id != city.city_id and c.tier != SettlementTier.BORDER_GATE]
                if others:
                    tc = self.engine._rng.choice(others)
                    comm = max(Commodity, key=lambda c: tc.current_prices.get(c.value, 0.0)).value
                    live_p = tc.current_prices[comm]
                    if tc.city_id in p.known_market_data:
                        p.known_market_data[tc.city_id]["prices"][comm] = live_p
                        p.known_market_data[tc.city_id]["last_updated_day"] = day
                        p.known_market_data[tc.city_id]["source"] = f"Ruined Rival ({rv.captain_name})"
                    return True, f"{rv.captain_name} whispers: '{comm} is fetching {live_p:.1f}g in {tc.name}!'", None
                return True, f"Bought {rv.captain_name} a spiced wine (+15 relation).", None
            src_cid = rv.origin_city_id or rv.home_city_id
            src_city = world.cities.get(src_cid)
            if src_city and src_city.city_id != city.city_id:
                comm = self.engine._rng.choice([c.value for c in Commodity])
                real_p = src_city.current_prices[comm]
                if rv.is_bitter_rival() or (rv.archetype == RivalArchetype.CUTTHROAT_SYNDIC and not rv.is_respected_peer()):
                    rep_p = round(real_p * self.engine._rng.choice([1.55, 0.60]), 1)
                else:
                    rep_p = round(real_p, 1)
                    rv.adjust_relation(+6)
                if src_city.city_id in p.known_market_data:
                    p.known_market_data[src_city.city_id]["prices"][comm] = rep_p
                    p.known_market_data[src_city.city_id]["last_updated_day"] = day
                    p.known_market_data[src_city.city_id]["source"] = f"Tavern Talk ({rv.captain_name})"
                return True, f"{rv.captain_name} leans in: 'Word from {src_city.name} is {comm} traded near {rep_p:.1f}g.'", None
            rv.adjust_relation(+4)
            return True, f"Shared a civil mug of ale with {rv.captain_name}.", None

        if action_type == "rival_tavern_buy":
            cid = str(payload.get("caravan_id", ""))
            comm = str(payload.get("commodity", ""))
            qty = float(payload.get("quantity", 1.0))
            rv = next((r for r in self.engine.caravans if r.caravan_id == cid), None)
            if not rv or rv.cargo.get(comm, 0.0) < qty or qty <= 0:
                return False, "That cargo is unavailable from the rival's wagon.", None
            mult = 0.92 if rv.is_respected_peer() else (1.20 if rv.is_bitter_rival() else 1.02)
            ask_p = round(city.current_prices.get(comm, 20.0) * mult, 1)
            wt_needed = qty * get_commodity_weight(comm)
            if p.get_inventory_weight() + wt_needed > p.capacity + 0.001:
                return False, "Exceeds wagon capacity!", None
            cost = round(qty * ask_p, 2)
            if p.gold < cost:
                return False, f"Insufficient gold ({cost:.1f}g needed).", None
            p.gold = round(p.gold - cost, 2)
            rv.gold = round(rv.gold + cost, 2)
            rv.cargo[comm] = max(0.0, round(rv.cargo[comm] - qty, 1))
            p.inventory[comm] = round(p.inventory.get(comm, 0.0) + qty, 1)
            rv.adjust_relation(+5)
            return True, f"Bought {qty:.1f} {comm} directly from {rv.captain_name} for {cost:.1f}g.", None

        # --- Barracks ---
        if action_type == "vet_recruit":
            idx = int(payload.get("index", 0))
            recs = self.city_recruits.get(city.city_id, [])
            if not (0 <= idx < len(recs)):
                return False, "Invalid recruit selection.", None
            ok, msg, _ = p.vet_mercenary_candidate(recs[idx], day=day, cost=5.0)
            return ok, msg, None

        if action_type == "hire_recruit":
            idx = int(payload.get("index", 0))
            recs = self.city_recruits.get(city.city_id, [])
            if not (0 <= idx < len(recs)):
                return False, "Invalid recruit selection.", None
            cand = recs.pop(idx)
            p.hire_mercenary(cand, day=day, location_id=city.city_id)
            return True, f"Hired {cand.name} at {cand.daily_wage:.1f}g/day.", None

        if action_type == "dismiss_mercenary":
            idx = int(payload.get("index", 0))
            if not (0 <= idx < len(p.mercenaries)):
                return False, "Invalid retainer index.", None
            diss = p.dismiss_mercenary(idx, day=day, location_id=city.city_id)
            if diss:
                return True, f"Dismissed {diss.name} from caravan service.", None
            return False, "Could not dismiss retainer.", None

        # --- Counting-House / Guilds / Chancery ---
        if action_type in (
            "guild_deposit",
            "guild_withdraw",
            "guild_loan_take",
            "guild_loan_repay",
            "guild_contract_accept",
            "guild_contract_complete",
            "guild_courier_board",
            "guild_surety_letter",
            "guild_join",
        ):
            gid = str(payload.get("guild_id", ""))
            guild = world.get_guild(gid)
            if not guild:
                return False, "Guild counting-house not found.", None

            if action_type == "guild_join":
                if p.get_guild_standing(gid) >= GuildStanding.ASSOCIATE_FACTOR:
                    return False, "Already admitted as Associate Factor.", None
                if p.gold < 50.0:
                    return False, "Initiation tithe requires 50.0g.", None
                p.gold = round(p.gold - 50.0, 2)
                p.guild_standing[gid] = GuildStanding.ASSOCIATE_FACTOR
                return True, f"Admitted to {guild.name} as Associate Factor!", None
            if action_type == "guild_deposit":
                return p.deposit_guild_bank(guild, float(payload.get("amount", 0.0)), day)
            if action_type == "guild_withdraw":
                return p.withdraw_guild_bank(guild, float(payload.get("amount", 0.0)), city.city_id, day)
            if action_type == "guild_loan_take":
                ok, msg, _ = p.take_promissory_loan(guild, float(payload.get("amount", 0.0)), world, ledger, day)
                return ok, msg, None
            if action_type == "guild_loan_repay":
                return p.repay_promissory_loan(guild, ledger, day)
            if action_type == "guild_courier_board":
                return p.inspect_courier_board(guild, world, day)
            if action_type == "guild_surety_letter":
                return p.obtain_guild_surety_letter(gid, day)
            if action_type == "guild_contract_accept":
                con_id = str(payload.get("contract_id", ""))
                c = next((x for x in guild.active_contracts if x.contract_id == con_id), None)
                if not c:
                    return False, "Contract no longer available.", None
                return p.accept_guild_contract(c, day)
            if action_type == "guild_contract_complete":
                con_id = str(payload.get("contract_id", ""))
                c = next((x for x in p.guild_contracts if x.contract_id == con_id), None)
                if not c:
                    return False, "Active contract not found.", None
                return p.complete_guild_contract(c, world, ledger, day)

        if action_type == "buy_safe_conduct":
            if city.tier != SettlementTier.METROPOLIS:
                return False, "Safe-Conduct Charters are issued only in Metropolises.", None
            if p.gold < 150.0:
                return False, "150.0g required for 30-day Safe-Conduct Charter.", None
            p.gold = round(p.gold - 150.0, 2)
            city.wealth = round(city.wealth + 150.0, 2)
            p.safe_conduct_passes[city.city_id] = day + 30
            return True, f"Purchased 30-day Safe-Conduct Charter for {city.name} (gates halved until Day {day + 30}).", None

        if action_type == "buy_tax_farm":
            offer = p.get_town_tax_farm_offer(city, day)
            if not offer:
                return False, "No tax-farm auction active in this settlement.", None
            bid = float(payload.get("bid_amount", offer["reserve_bid"]))
            ok, msg, _ = p.acquire_tax_farm_lease(city, bid, offer["tax_title"], world, ledger, day)
            return ok, msg, None

        if action_type == "buy_visa":
            rid = str(payload.get("realm_id", ""))
            ok, msg, _ = p.purchase_salvus_conductus(rid, world, ledger, day)
            return ok, msg, None

        if action_type == "fund_bridge_repair":
            rid = str(payload.get("road_id", ""))
            road = world.get_road(rid)
            if not road:
                return False, "Road not found.", None
            return p.fund_bridge_repair(road, world, ledger, day)

        # --- Async Drop-Offs: Wheelwright / Livery / Mill ---
        if action_type == "start_wagon_repair":
            pkg = str(payload.get("package", "patch"))
            if pkg == "patch":
                return p.start_wagon_order(
                    order_type="PATCH_UP",
                    city=city,
                    day=day,
                    cost=15.0,
                    duration_days=1,
                    target_condition=75.0,
                    repair_amount=20.0,
                    description="Quick Patch-Up (+20% up to 75%)",
                )
            if city.tier not in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
                return False, "Complete Overhaul requires a Town or Metropolis workshop.", None
            has_scarcity = (
                city.inventory.get(Commodity.TIMBER.value, 0.0) <= 0.0
                or city.inventory.get(Commodity.IRON_ORE.value, 0.0) <= 0.0
            )
            base_cost = 60.0 if p.wagon_condition >= 30.0 else 80.0
            base_days = 2 if p.wagon_condition >= 30.0 else 3
            cost = round(base_cost * 1.75, 1) if has_scarcity else base_cost
            days_w = base_days + 1 if has_scarcity else base_days
            needed = max(0.0, 100.0 - p.wagon_condition)
            return p.start_wagon_order(
                order_type="OVERHAUL",
                city=city,
                day=day,
                cost=cost,
                duration_days=days_w,
                target_condition=100.0,
                repair_amount=needed,
                description="Complete Overhaul (to 100%)",
            )

        if action_type == "start_wagon_upgrade":
            upg_id = str(payload.get("upgrade_id", ""))
            is_town_or_metro = city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)
            specs = {
                WagonUpgrade.IRON_REINFORCED_AXLES.value: (120.0, 2, True, "Iron-Reinforced Axles"),
                WagonUpgrade.WAXED_CANVAS_TILT.value: (60.0, 1, False, "Waxed Canvas Tilt"),
                WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT.value: (90.0, 2, True, "Hidden Smuggler Compartment"),
            }
            if upg_id not in specs:
                return False, "Unknown wagon upgrade.", None
            cost, days_u, req_town, label = specs[upg_id]
            if req_town and not is_town_or_metro:
                return False, f"{label} requires a Town or Metropolis forge.", None
            return p.start_wagon_order(
                order_type="UPGRADE",
                city=city,
                day=day,
                cost=cost,
                duration_days=days_u,
                upgrade_name=upg_id,
                description=label,
            )

        if action_type == "start_livery_order":
            tier = str(payload.get("package", "hay"))
            if tier == "hay":
                return p.start_livery_order("STANDARD", city, day, duration_days=1, include_farrier=False)
            if tier == "oats":
                return p.start_livery_order("PRIME_OATS", city, day, duration_days=1, include_farrier=False)
            return p.start_livery_order("PRIME_OATS", city, day, duration_days=2, include_farrier=True)

        if action_type == "farrier_shoe":
            return p.farrier_shoe_animal(city, day, ledger)

        if action_type == "swap_draft_animal":
            atype_val = str(payload.get("animal_type", ""))
            chosen = next((a for a in DraftAnimalType if a.value == atype_val or a.name == atype_val), None)
            if not chosen:
                return False, "Unknown draft team type.", None
            return p.swap_draft_animal(chosen, city, day, ledger)

        if action_type == "start_mill_order":
            qty = float(payload.get("quantity", 0.0))
            return p.start_mill_order(city=city, quantity=qty, day=day)

        if action_type == "pull_gear_early":
            return p.pull_gear_out_early(day=day, ledger=ledger)

        # --- Border Gate ---
        if action_type == "border_gather_intel":
            ok, msg, _ = GatehouseEngine.gather_border_tavern_intel(
                city, world, p, day, cost=5.0
            )
            return ok, msg, None

        if action_type == "border_present_papers":
            if city.tier != SettlementTier.BORDER_GATE:
                return False, "You are not at a Border Gate.", None
            self.pending_border_crossing = GatehouseEngine.assess_border_crossing(
                city, world, p, day
            )
            self.pending_border_target_id = getattr(city, "foreign_gateway_city_id", None)
            return True, "Border Warden summoned for document and cargo inspection.", None

        # --- Town Fever (Generic) ---
        if action_type == "fever_action":
            af = (
                self.engine.fever_manager.get_active_fever(city.city_id)
                if hasattr(self.engine, "fever_manager")
                else None
            )
            if not af or af.status != "ACTIVE":
                return False, "No active Town Fever in this settlement.", None
            action_id = str(payload.get("action_id", ""))
            amount = float(payload.get("amount", 1.0))
            res = af.execute_action(
                action_id,
                p,
                world,
                ledger,
                day,
                amount=amount,
                rng=self.engine._rng,
            )
            if res.get("advances_day"):
                telemetry = self.engine.step_one_day(
                    skip_crisis_check=True,
                    auto_resolve_arrival=False,
                    auto_resolve_tallage=False,
                )
                if (
                    telemetry.get("day") == 30
                    and len(getattr(p, "tallage_history", [])) == 0
                ):
                    self.pending_tallage_day30 = True
            return bool(res.get("success", True)), res.get("message", "Speculation action executed."), res

        # --- 1-Day Time-Killing City Layovers ---
        if action_type in (
            "layover_shore_leave",
            "layover_archive",
            "layover_brokerage",
            "layover_wait",
        ):
            telemetry = self.engine.step_one_day(
                skip_crisis_check=True,
                auto_resolve_arrival=False,
                auto_resolve_tallage=False,
            )
            curr_d = telemetry["day"]
            ok = True
            msg = f"Day {curr_d} passed in {city.name}."
            if action_type == "layover_shore_leave":
                ok, msg, _ = p.shore_leave_layover(curr_d, city.city_id)
            elif action_type == "layover_archive":
                ok, msg, _ = p.archive_forensics_layover(curr_d, city.city_id, world, ledger)
            elif action_type == "layover_brokerage":
                ok, msg = p.brokerage_hustle_layover(curr_d, city.city_id, earnings=20.0)

            for alert in telemetry.get("completed_orders", []):
                self._add_toast("success", f"Ready: {alert}")
            if curr_d == 30 and len(getattr(p, "tallage_history", [])) == 0:
                self.pending_tallage_day30 = True
            return ok, msg, {"completed_orders": telemetry.get("completed_orders", [])}

        return False, f"Unknown action '{action_type}'.", None


# ----------------------------------------------------------------------
# HTTP Handler & Server Launcher
# ----------------------------------------------------------------------


def _make_handler(session: GameWebSession):
    class MerchantHTTPHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            # Keep terminal log quiet unless an error occurs
            return

        def _send_bytes(
            self, status: int, content_type: str, data: bytes, extra_headers: Optional[Dict[str, str]] = None
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, status: int, obj: Any) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)

            if path == "/" or path == "/index.html":
                html_path = TEMPLATES_DIR / "merchant_game.html"
                if not html_path.is_file():
                    self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain", b"Template not found.")
                    return
                self._send_bytes(
                    HTTPStatus.OK,
                    "text/html; charset=utf-8",
                    html_path.read_bytes(),
                )
                return

            if path == "/api/state":
                self._send_json(HTTPStatus.OK, session.serialize_state())
                return

            if path.startswith("/static/"):
                rel = path[len("/static/"):].lstrip("/")
                if not rel or ".." in rel.split("/"):
                    self._send_bytes(HTTPStatus.FORBIDDEN, "text/plain", b"Forbidden.")
                    return
                candidate = (STATIC_DIR / rel).resolve()
                static_root = STATIC_DIR.resolve()
                try:
                    is_inside = candidate.is_relative_to(static_root)
                except AttributeError:
                    is_inside = str(candidate).startswith(str(static_root))
                if not is_inside or not candidate.is_file():
                    self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain", b"Static file not found.")
                    return
                ctype, _ = mimetypes.guess_type(str(candidate))
                if candidate.suffix == ".js":
                    ctype = "application/javascript; charset=utf-8"
                elif candidate.suffix == ".css":
                    ctype = "text/css; charset=utf-8"
                self._send_bytes(
                    HTTPStatus.OK,
                    ctype or "application/octet-stream",
                    candidate.read_bytes(),
                )
                return

            self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain", b"Not Found")

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/api/action":
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "message": "Endpoint not found"})
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(raw_body.decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("Payload must be a JSON object.")
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "message": f"Invalid JSON: {exc}"})
                return

            action = str(data.get("action", "")).strip()
            payload = data.get("payload") or {}
            if not isinstance(payload, dict):
                payload = {}

            result = session.handle_action(action, payload)
            self._send_json(HTTPStatus.OK, result)

    return MerchantHTTPHandler


def create_web_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    seed: Optional[int] = None,
    session: Optional[GameWebSession] = None,
) -> Tuple[ThreadingHTTPServer, GameWebSession]:
    """Creates a ThreadingHTTPServer bound to `(host, port)` and returns `(server, session)`."""
    sess = session or GameWebSession(seed=seed)
    handler = _make_handler(sess)
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer((host, port), handler)
    return server, sess


def start_web_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    open_browser: bool = True,
    seed: Optional[int] = None,
) -> None:
    """Starts the local medieval-anime web client and opens the user's browser."""
    server = None
    actual_port = port
    session = GameWebSession(seed=seed)

    for candidate_port in [port] + list(range(8081, 8090)):
        try:
            server, _ = create_web_server(
                host=host, port=candidate_port, session=session
            )
            actual_port = server.server_address[1]
            break
        except OSError:
            continue

    if server is None:
        server, _ = create_web_server(host=host, port=0, session=session)
        actual_port = server.server_address[1]

    url = f"http://{host}:{actual_port}"
    print("=" * 66)
    print("  THE MERCHANT CHRONICLE — Medieval-Anime Parchment Client")
    print("=" * 66)
    print(f"  Serving interactive game at: {url}")
    print("  Use --cli for legacy terminal mode or --demo for automated run.")
    print("  Press Ctrl+C to close the server cleanly.")
    print("=" * 66)

    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nMerchant Chronicle web server stopped. Farewell, traveler.")
    finally:
        server.server_close()
