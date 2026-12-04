"""
Player state, journey logging, stale ledger information asymmetry,
named mercenary management, and forensic tavern investigations.
"""

from __future__ import annotations
import random
from typing import Dict, List, Optional, Any, Tuple
from .models import (
    Commodity,
    RAW_COMMODITIES,
    PROCESSING_RECIPES,
    get_commodity_weight,
    PriceBelief,
    Rumor,
    JourneyEntry,
    Road,
    City,
    CausalEvent,
    CivicTrait,
    RoadTerrain,
    CrossingType,
    BridgeStatus,
    PontageStatus,
    WeatherType,
    CaravanPace,
    ActiveScoutMission,
    WagonUpgrade,
    DraftAnimal,
    DraftAnimalType,
    AnimalHealthStatus,
    DRAFT_ANIMAL_PROFILES,
    SettlementTier,
    MappedNode,
    MappedRoad,
    MappedLead,
    Realm,
    SalvusConductus,
    TaxFarmLease,
    SubordinateRelation,
    RuralFacilityType,
)
from .world import WorldGraph
from .economy import EconomyEngine
from .ledger import CausalLedger
from .mercenaries import (
    Mercenary,
    MercenaryTrait,
    process_daily_mercenary_maintenance,
    calculate_mercenary_overhead,
)
from .guilds import (
    MerchantGuild,
    GuildEthos,
    GuildStanding,
    GuildContract,
    PromissoryLoan,
)


class PlayerKnowledge:
    """
    Tracks the player's asymmetric perception of the world.
    Contains outdated price beliefs, road status, and tavern rumors.
    """

    def __init__(self, world: WorldGraph):
        # city_id -> commodity_name -> PriceBelief
        self.believed_prices: Dict[str, Dict[str, PriceBelief]] = {}
        self.rumors: List[Rumor] = []
        # road_id -> {quality, bridge_status, pontage_rate, intel_age_days, intel_source}
        self.known_road_status: Dict[str, Dict[str, Any]] = {}
        # Subjective Cartographic Memory (Itinerary Map)
        self.map_nodes: Dict[str, MappedNode] = {}
        self.map_roads: Dict[str, MappedRoad] = {}
        self.map_leads: Dict[str, MappedLead] = {}
        # Subjective Foreign Realm Fog-of-War & Border Intel (realm_id -> dict)
        self.map_foreign_realms: Dict[str, Dict[str, Any]] = {}
        self._init_initial_knowledge(world)

    def _build_mapped_node(self, city: City, day: int, world: Optional[WorldGraph] = None) -> MappedNode:
        traits = [t.value if hasattr(t, "value") else str(t) for t in getattr(city, "discovered_civic_traits", [])]
        sub_rel = getattr(city, "subordinate_relation", SubordinateRelation.NONE)
        sub_rel_str = sub_rel.value if hasattr(sub_rel, "value") else str(sub_rel)
        if sub_rel == SubordinateRelation.NONE:
            sub_rel_str = ""
        fac = getattr(city, "facility_type", RuralFacilityType.NONE)
        fac_str = fac.value if hasattr(fac, "value") else str(fac)
        if fac == RuralFacilityType.NONE:
            fac_str = ""

        border_to_id = getattr(city, "border_to_realm_id", None)
        border_to_name = ""
        border_crossed = False
        if border_to_id and world and hasattr(world, "realms") and border_to_id in world.realms:
            tr = world.realms[border_to_id]
            border_crossed = bool(tr.is_generated)
            if tr.border_intel_discovered or tr.is_discovered:
                border_to_name = tr.name

        return MappedNode(
            city_id=city.city_id,
            name=city.name,
            estimated_x=float(city.x),
            estimated_y=float(city.y),
            mapped_tier=city.tier,
            previous_mapped_tier=None,
            last_mapped_day=day,
            known_civic_traits=traits,
            discovered=True,
            region_name=getattr(city, "region_name", ""),
            realm_id=getattr(city, "realm_id", ""),
            realm_name=getattr(city, "realm_name", ""),
            parent_town_id=getattr(city, "parent_town_id", None),
            subordinate_relation=sub_rel_str,
            facility_type=fac_str,
            facility_fee_gold=getattr(city, "facility_fee_gold", 0.0),
            cash_injected_by_player=getattr(city, "cash_injected_by_player", 0.0),
            border_to_realm_id=border_to_id,
            border_to_realm_name=border_to_name,
            border_crossed=border_crossed,
            border_direction=getattr(city, "border_direction", ""),
        )

    def _register_gate_foreign_realm(self, gate_city: City, world: WorldGraph):
        """Records an uncrossed foreign territory veil beyond a known BORDER_GATE."""
        if gate_city.tier != SettlementTier.BORDER_GATE or not gate_city.border_to_realm_id:
            return
        tr = world.get_realm(gate_city.border_to_realm_id) if hasattr(world, "get_realm") else None
        if not tr:
            return
        if tr.realm_id not in self.map_foreign_realms:
            self.map_foreign_realms[tr.realm_id] = {
                "realm_id": tr.realm_id,
                "gate_city_id": gate_city.city_id,
                "gate_name": gate_city.name,
                "gate_x": float(gate_city.x),
                "gate_y": float(gate_city.y),
                "anchor_x": float(tr.anchor_x),
                "anchor_y": float(tr.anchor_y),
                "direction": gate_city.border_direction or tr.direction,
                "intel_discovered": bool(tr.border_intel_discovered),
                "crossed": bool(tr.is_generated and tr.is_discovered),
                "realm_name": tr.name if (tr.border_intel_discovered or tr.is_discovered) else "",
                "size": tr.size.value if (tr.border_intel_discovered or tr.is_discovered) else "",
                "wealth_tier": tr.wealth_tier.value if (tr.border_intel_discovered or tr.is_discovered) else "",
                "ethos": tr.ethos.value if (tr.border_intel_discovered or tr.is_discovered) else "",
                "entry_visa_cost": tr.entry_visa_cost if (tr.border_intel_discovered or tr.is_discovered) else 0.0,
                "requires_guild_surety": tr.requires_guild_surety if (tr.border_intel_discovered or tr.is_discovered) else False,
                "surety_bond_amount": tr.surety_bond_amount if (tr.border_intel_discovered or tr.is_discovered) else 0.0,
                "contraband_goods": list(tr.contraband_goods) if (tr.border_intel_discovered or tr.is_discovered) else [],
                "rumored_shortages": list(tr.rumored_shortages) if (tr.border_intel_discovered or tr.is_discovered) else [],
            }

    def record_foreign_realm_intel(self, gate_city: City, target_realm: Realm, day: int = 1):
        """
        Records Border Inn foreign carter intelligence into PlayerKnowledge
        without generating or unveiling the foreign country's internal towns.
        """
        self.map_foreign_realms[target_realm.realm_id] = {
            "realm_id": target_realm.realm_id,
            "gate_city_id": gate_city.city_id,
            "gate_name": gate_city.name,
            "gate_x": float(gate_city.x),
            "gate_y": float(gate_city.y),
            "anchor_x": float(target_realm.anchor_x),
            "anchor_y": float(target_realm.anchor_y),
            "direction": gate_city.border_direction or target_realm.direction,
            "intel_discovered": True,
            "crossed": bool(target_realm.is_generated and target_realm.is_discovered),
            "realm_name": target_realm.name,
            "size": target_realm.size.value,
            "wealth_tier": target_realm.wealth_tier.value,
            "ethos": target_realm.ethos.value,
            "entry_visa_cost": target_realm.entry_visa_cost,
            "requires_guild_surety": target_realm.requires_guild_surety,
            "surety_bond_amount": target_realm.surety_bond_amount,
            "contraband_goods": list(target_realm.contraband_goods),
            "rumored_shortages": list(target_realm.rumored_shortages),
            "intel_day": day,
        }
        if gate_city.city_id in self.map_nodes:
            self.map_nodes[gate_city.city_id].border_to_realm_name = target_realm.name

    def _init_initial_knowledge(self, world: WorldGraph):
        for cid, city in world.cities.items():
            self.believed_prices[cid] = {}
            for comm in Commodity:
                c_name = comm.value
                self.believed_prices[cid][c_name] = PriceBelief(
                    commodity=c_name,
                    believed_price=city.base_prices[c_name],
                    age_in_days=10,
                    credibility=0.5,
                    source="Merchant Guild Registry (Outdated)",
                )

            self.map_nodes[cid] = self._build_mapped_node(city, day=1, world=world)
            self._register_gate_foreign_realm(city, world)
            for lead in getattr(city, "uncharted_leads", []):
                if not getattr(lead, "discovered", False):
                    self.map_leads[lead.lead_id] = MappedLead(
                        lead_id=lead.lead_id,
                        origin_city_id=lead.origin_city_id,
                        rumored_name=lead.rumored_name,
                        target_biome=lead.target_biome,
                        target_x=lead.target_x,
                        target_y=lead.target_y,
                        direction=lead.direction,
                        scout_cost=lead.scout_cost,
                        is_being_scouted=getattr(lead, "is_being_scouted", False),
                        is_rural_satellite=getattr(lead, "is_rural_satellite", True),
                        rumored_facility=getattr(lead, "rumored_facility", ""),
                    )

        for road in world.roads.values():
            self.known_road_status[road.road_id] = {
                "road_id": road.road_id,
                "name": road.name,
                "terrain": road.terrain_type.value if hasattr(road.terrain_type, "value") else str(road.terrain_type),
                "crossing_type": road.crossing_type.value if hasattr(road.crossing_type, "value") else str(road.crossing_type),
                "believed_quality": road.road_quality,
                "believed_bridge_status": road.bridge_status.value if hasattr(road.bridge_status, "value") else str(road.bridge_status),
                "believed_pontage_rate": road.pontage_toll_base,
                "intel_age_days": 10,
                "intel_source": "Merchant Guild Waybill (Outdated)",
            }
            self.map_roads[road.road_id] = MappedRoad(
                road_id=road.road_id,
                city_a=road.city_a,
                city_b=road.city_b,
                distance_days=road.distance_days,
                mapped_terrain=road.terrain_type,
                mapped_quality=road.road_quality,
                mapped_crossing_type=road.crossing_type,
                mapped_bridge_status=road.bridge_status,
                mapped_pontage=road.pontage_status,
                last_mapped_day=1,
                discovered=True,
                is_rural_spur=getattr(road, "is_rural_spur", False),
            )

    def update_city_prices_direct(self, city: City, day: int = 1) -> Optional[SettlementTier]:
        """
        Player is physically present in the city market. Direct observation is 100% accurate.
        Returns the previous SettlementTier if a tier revision occurred, else None.
        """
        if city.city_id not in self.believed_prices:
            self.believed_prices[city.city_id] = {}
        for comm in Commodity:
            c_name = comm.value
            self.believed_prices[city.city_id][c_name] = PriceBelief(
                commodity=c_name,
                believed_price=city.current_prices[c_name],
                age_in_days=0,
                credibility=1.0,
                source="Direct Physical Inspection",
            )

        revised_from = None
        traits = [t.value if hasattr(t, "value") else str(t) for t in getattr(city, "discovered_civic_traits", [])]
        sub_rel = getattr(city, "subordinate_relation", SubordinateRelation.NONE)
        sub_rel_str = "" if sub_rel == SubordinateRelation.NONE else (sub_rel.value if hasattr(sub_rel, "value") else str(sub_rel))
        fac = getattr(city, "facility_type", RuralFacilityType.NONE)
        fac_str = "" if fac == RuralFacilityType.NONE else (fac.value if hasattr(fac, "value") else str(fac))

        if city.city_id in self.map_nodes:
            node = self.map_nodes[city.city_id]
            if node.mapped_tier != city.tier:
                revised_from = node.mapped_tier
                node.previous_mapped_tier = revised_from
                node.mapped_tier = city.tier
            node.last_mapped_day = day
            node.known_civic_traits = traits
            if not getattr(node, "region_name", "") and getattr(city, "region_name", ""):
                node.region_name = city.region_name
            node.realm_id = getattr(city, "realm_id", node.realm_id)
            node.realm_name = getattr(city, "realm_name", node.realm_name)
            node.parent_town_id = getattr(city, "parent_town_id", node.parent_town_id)
            node.subordinate_relation = sub_rel_str
            node.facility_type = fac_str
            node.facility_fee_gold = getattr(city, "facility_fee_gold", 0.0)
            node.cash_injected_by_player = getattr(city, "cash_injected_by_player", 0.0)
        else:
            self.map_nodes[city.city_id] = self._build_mapped_node(city, day=day)

        for lead in getattr(city, "uncharted_leads", []):
            if not getattr(lead, "discovered", False) and lead.lead_id not in self.map_leads:
                self.map_leads[lead.lead_id] = MappedLead(
                    lead_id=lead.lead_id,
                    origin_city_id=lead.origin_city_id,
                    rumored_name=lead.rumored_name,
                    target_biome=lead.target_biome,
                    target_x=lead.target_x,
                    target_y=lead.target_y,
                    direction=lead.direction,
                    scout_cost=lead.scout_cost,
                    is_being_scouted=getattr(lead, "is_being_scouted", False),
                    is_rural_satellite=getattr(lead, "is_rural_satellite", True),
                    rumored_facility=getattr(lead, "rumored_facility", ""),
                )
        return revised_from

    def update_road_intel(self, road: Road, day: int = 1, source: str = "Direct Traversal"):
        """
        Updates player's intelligence on a road's terrain, quality, crossing, and pontage.
        """
        self.known_road_status[road.road_id] = {
            "road_id": road.road_id,
            "name": road.name,
            "terrain": road.terrain_type.value if hasattr(road.terrain_type, "value") else str(road.terrain_type),
            "crossing_type": road.crossing_type.value if hasattr(road.crossing_type, "value") else str(road.crossing_type),
            "believed_quality": road.road_quality,
            "believed_bridge_status": road.bridge_status.value if hasattr(road.bridge_status, "value") else str(road.bridge_status),
            "believed_pontage_rate": road.pontage_toll_base,
            "intel_age_days": 0,
            "intel_source": source,
        }
        if road.road_id in self.map_roads:
            mr = self.map_roads[road.road_id]
            mr.mapped_terrain = road.terrain_type
            mr.mapped_quality = road.road_quality
            mr.mapped_crossing_type = road.crossing_type
            mr.mapped_bridge_status = road.bridge_status
            mr.mapped_pontage = road.pontage_status
            mr.last_mapped_day = day
            mr.is_rural_spur = getattr(road, "is_rural_spur", mr.is_rural_spur)
        else:
            self.map_roads[road.road_id] = MappedRoad(
                road_id=road.road_id,
                city_a=road.city_a,
                city_b=road.city_b,
                distance_days=road.distance_days,
                mapped_terrain=road.terrain_type,
                mapped_quality=road.road_quality,
                mapped_crossing_type=road.crossing_type,
                mapped_bridge_status=road.bridge_status,
                mapped_pontage=road.pontage_status,
                last_mapped_day=day,
                discovered=True,
                is_rural_spur=getattr(road, "is_rural_spur", False),
            )

    def age_beliefs(self):
        """
        Daily tick: Knowledge about unvisited cities and roads ages and becomes less credible.
        """
        for cid, beliefs in self.believed_prices.items():
            for comm, belief in beliefs.items():
                belief.age_in_days += 1
                belief.credibility = max(0.15, round(belief.credibility - 0.025, 3))

        for road_id, info in self.known_road_status.items():
            info["intel_age_days"] = info.get("intel_age_days", 0) + 1

    def add_rumor(self, rumor: Rumor):
        self.rumors.append(rumor)
        if rumor.commodity and rumor.city_id in self.believed_prices:
            curr_belief = self.believed_prices[rumor.city_id][rumor.commodity]
            curr_belief.age_in_days = 1
            curr_belief.credibility = rumor.credibility
            curr_belief.source = f"Rumor from {rumor.source_npc}"

    def update_city_price_rumor(
        self,
        city_id: str,
        commodity: str,
        price: float,
        day: int = 1,
        source: str = "Caravan Intel",
        credibility: float = 0.75,
    ):
        """Updates a single commodity's subjective PriceBelief from road talk or tavern gossip."""
        if city_id not in self.believed_prices:
            self.believed_prices[city_id] = {}
        self.believed_prices[city_id][commodity] = PriceBelief(
            commodity=commodity,
            believed_price=round(float(price), 2),
            age_in_days=0,
            credibility=max(0.1, min(1.0, float(credibility))),
            source=source,
        )


class Player:
    """
    The merchant protagonist navigating economic survival, trade runs, and mysteries.
    """

    def __init__(
        self,
        name: str = "Lawrence",
        start_city: str = "oakhaven",
        gold: float = 250.0,
        capacity: float = 60.0,
        world: Optional[WorldGraph] = None,
    ):
        self.name = name
        self.current_city: Optional[str] = start_city
        self.current_road: Optional[str] = None
        self.target_city: Optional[str] = None
        self.road_progress_days: float = 0.0
        self.gold: float = gold
        self.capacity: float = capacity
        self.inventory: Dict[str, float] = {c.value: 0.0 for c in Commodity}
        self.journey_log: List[JourneyEntry] = []
        self.knowledge = PlayerKnowledge(world) if world else None
        self._world_ref = world
        self.convoy_bonus_guards: int = 0
        self.encountered_rivals_on_road: set[str] = set()

        # Named Mercenary Retainers
        self.mercenaries: List[Mercenary] = [
            Mercenary(
                merc_id="merc_starter",
                name="Rowan Long-Strider",
                daily_wage=4.0,
                combat_skill=5,
                morale=85,
                traits=[
                    MercenaryTrait.OATHBOUND.value,
                    MercenaryTrait.UNFLINCHING.value,
                    MercenaryTrait.SUPERSTITIOUS.value,
                ],
                discovered_traits=set(),  # Fog of war: unrevealed at game start
                origin_city=start_city,
                description="Loyal river scout who watches the tree line without flinching.",
                first_impression="A quiet scout who tests arrow fletchings against the hearth light, watchful of the tavern entrance.",
            )
        ]

        # Stale Market Ledger: city_id -> {prices, last_updated_day, source}
        self.known_market_data: Dict[str, Dict[str, Any]] = {}
        # Local warehouse inventory tracking: commodity -> {"quantity": qty, "total_cost": cost, "city_id": city_id}
        # Prevents same-town wash-sale / local flipping exploits
        self.local_visit_purchases: Dict[str, Dict[str, Any]] = {}

        # Gatehouse & Settlement Tier Attributes
        self.safe_conduct_passes: Dict[str, int] = {}  # city_id -> expiry_day (municipal 50% octroi charter)
        self.realm_visas: Dict[str, SalvusConductus] = {}  # realm_id -> 25-day Salvus Conductus visa
        self.guild_surety_letters: set[str] = set()  # guild_ids that issued a Letter of Surety
        self.posted_surety_bonds: Dict[str, float] = {}  # realm_id -> refundable cash bond posted
        self.realm_standing: Dict[str, int] = {}  # realm_id -> standing (< 0 hostile)
        self.village_standing: Dict[str, int] = {}      # city_id -> favorable trade count
        self.camped_outside_city: Optional[str] = None
        self.pending_arrival_encounter: Optional[Any] = None

        # Municipal Tax-Farming Leases (15-Day Speculative Investments in TOWNs)
        self.active_tax_leases: List[TaxFarmLease] = []
        self.tax_lease_history: List[TaxFarmLease] = []

        # Road, River Crossing, & Pontage Physics
        self.caravan_pace: CaravanPace = CaravanPace.STEADY
        self.current_weather: WeatherType = WeatherType.CLEAR
        self.midpoint_crossing_resolved: bool = False
        self.midpoint_hit: bool = False

        # Merchant Guilds, Counting-House Banking, Credit, & Tallage
        self.guild_bank_balances: Dict[str, float] = {}  # guild_id -> float
        self.guild_standing: Dict[str, GuildStanding] = {}  # guild_id -> GuildStanding
        self.active_loan: Optional[PromissoryLoan] = None
        self.loan_history: List[PromissoryLoan] = []
        self.is_defaulted_debtor: Dict[str, bool] = {}  # guild_id -> bool
        self.guild_contracts: List[GuildContract] = []
        self.tallage_history: List[Dict[str, Any]] = []

        # Wagon Condition, Load Stress, Upgrades, & Outrider Scouting
        self.wagon_condition: float = 100.0
        self.wagon_upgrades: set[str] = set()
        self.breakdown_history: List[Dict[str, Any]] = []
        self.active_scout_missions: List[ActiveScoutMission] = []
        self.wheelwright_days_spent: int = 0
        self.stranded_breakdown: Optional[Dict[str, Any]] = None

        # Living Draft Animal & Livery / Speculation Records
        self.draft_animal: DraftAnimal = DraftAnimal(
            name="Dapple Mare",
            animal_type=DraftAnimalType.CART_HORSE,
        )
        self.livery_days_spent: int = 0
        self.speculation_history: List[Dict[str, Any]] = []

        # Per-journey Oregon Trail crisis deduplication & asynchronous city shop orders
        self.crises_seen_this_leg: set[str] = set()
        self.active_wagon_order: Optional[Dict[str, Any]] = None
        self.active_livery_order: Optional[Dict[str, Any]] = None
        self.active_mill_order: Optional[Dict[str, Any]] = None

        # Bonded Transit (Travers Pass) State
        self.bonded_transit_city: Optional[str] = None
        self.bonded_remaining_duty: float = 0.0
        self.bonded_cargo_snapshot: Dict[str, float] = {}

        if world:
            # Grant Associate Factor standing with local starting guild if present
            if hasattr(world, "guilds"):
                hq_guild = world.get_headquarter_guild(start_city)
                if hq_guild:
                    self.guild_standing[hq_guild.guild_id] = GuildStanding.ASSOCIATE_FACTOR
            self._init_known_market_data(world)
            if start_city in world.cities:
                self.update_city_prices_direct(world.get_city(start_city), day=1)
                self.log_journey(
                    day=1,
                    location_id=start_city,
                    action_type="JOURNEY_START",
                    summary=f"Commenced trading enterprise in {world.get_city(start_city).name} with {gold:.0f} gold and 1 hired sword ({self.mercenaries[0].name}).",
                    details={"starting_gold": gold, "city": start_city},
                )

    @property
    def guards(self) -> int:
        return len(self.mercenaries)

    @guards.setter
    def guards(self, value: int):
        pass

    def _init_known_market_data(self, world: WorldGraph):
        for cid, city in world.cities.items():
            self.known_market_data[cid] = {
                "prices": {comm.value: city.base_prices[comm.value] for comm in Commodity},
                "last_updated_day": 0,
                "source": "Merchant Guild Registry (Outdated)",
                "known_customs_posture": "UNKNOWN",
                "customs_intel_day": 0,
                "customs_intel_source": "Unreported",
            }

    def update_city_prices_direct(self, city: City, day: int = 1):
        """
        Player inspects local market boards: direct observation is 100% accurate.
        """
        if self.knowledge:
            revised_from = self.knowledge.update_city_prices_direct(city, day=day)
            if revised_from:
                self.log_journey(
                    day=day,
                    location_id=city.city_id,
                    action_type="MAP_REVISION_RECORDED",
                    summary=f"Revised itinerary parchment: {city.name} marked from {revised_from.value} to {city.tier.value} (Day {day}).",
                    details={"city_id": city.city_id, "old_tier": revised_from.value, "new_tier": city.tier.value},
                )

        posture_val = city.customs_posture.value if hasattr(city, "customs_posture") else "Customary"
        self.known_market_data[city.city_id] = {
            "prices": {comm.value: city.current_prices[comm.value] for comm in Commodity},
            "last_updated_day": day,
            "source": "Personal Visit",
            "known_customs_posture": posture_val,
            "customs_intel_day": day,
            "customs_intel_source": "Direct Physical Inspection",
        }

        if hasattr(city, "reveal_civic_trait"):
            revealed_trait = city.reveal_civic_trait()
            if revealed_trait:
                self.log_journey(
                    day=day,
                    location_id=city.city_id,
                    action_type="CIVIC_TRAIT_REVEALED",
                    summary=f"Walking the markets of {city.name}, you observed civic governance patterns: [{revealed_trait.value}].",
                    details={"city_id": city.city_id, "trait": revealed_trait.value},
                )

    def get_inventory_weight(self) -> float:
        return round(
            sum(qty * get_commodity_weight(comm) for comm, qty in self.inventory.items() if qty > 0.0),
            2,
        )

    def log_journey(self, day: int, location_id: str, action_type: str, summary: str, details: Dict[str, Any]):
        self.journey_log.append(
            JourneyEntry(
                day=day,
                location_id=location_id,
                action_type=action_type,
                summary=summary,
                details=details,
            )
        )

    def buy_goods(
        self, commodity: str, quantity: float, world: WorldGraph, ledger: CausalLedger, day: int
    ) -> bool:
        if not self.current_city:
            return False

        city = world.get_city(self.current_city)
        avail = max(0.0, city.inventory.get(commodity, 0.0))
        unit_price = city.current_prices.get(commodity, 0.0)

        # Zero stock or insufficient gold checks
        if unit_price <= 0.0 or avail <= 0.001 or self.gold <= 0.01:
            return False

        # Check Cartel Embargo / Market Corner Surcharge, Defaulted Debtor Fees, & Angered Town Merchants
        surcharge_mult = 0.0
        cartel_name = None
        if getattr(city, "merchant_angered_until_day", 0) >= day and getattr(city, "merchant_hostility_surcharge", 0.0) > 0:
            surcharge_mult += city.merchant_hostility_surcharge
            cartel_name = f"{city.name} Merchants (Hostile)"

        if world and hasattr(world, "guilds"):
            for g in world.guilds.values():
                if g.has_presence_in(city.city_id) and g.specialty_commodity == commodity:
                    if g.cartel_embargo_until >= day:
                        standing = self.get_guild_standing(g.guild_id)
                        if standing == GuildStanding.OUTSIDER:
                            surcharge_mult += 0.25
                            cartel_name = g.name
                if g.has_presence_in(city.city_id) and self.is_defaulted_debtor.get(g.guild_id, False):
                    surcharge_mult += 0.10

        hard_coin_discount = EconomyEngine.get_hard_coin_discount(city, commodity)
        effective_unit_p = unit_price * (1.0 - hard_coin_discount) * (1.0 + surcharge_mult)
        if effective_unit_p <= 0.0:
            return False

        unit_weight = max(0.1, get_commodity_weight(commodity))
        max_affordable = self.gold / effective_unit_p
        remaining_cap_units = max(0.0, self.capacity - self.get_inventory_weight()) / unit_weight

        # Strictly clamp purchase_qty across all constraints
        purchase_qty = min(quantity, avail, remaining_cap_units, max_affordable)

        if purchase_qty < 0.1:
            return False

        # Pre-check execution slippage: ensure cost does not exceed available gold
        est_cost, est_unit_p = EconomyEngine.get_estimated_purchase_cost(
            city, commodity, purchase_qty, paid_in_hard_coin=True
        )
        est_total = est_cost * (1.0 + surcharge_mult)
        if est_total > self.gold and est_unit_p > 0:
            purchase_qty = min(purchase_qty, self.gold / (est_unit_p * (1.0 + surcharge_mult)))
            purchase_qty = round(purchase_qty, 2)
            if purchase_qty < 0.1:
                return False

        base_cost, old_p, new_p, delta = EconomyEngine.execute_purchase_from_city(
            city, commodity, purchase_qty, paid_in_hard_coin=True
        )
        actual_bought = delta.get("quantity_bought", 0.0)

        if actual_bought <= 0.001 or base_cost <= 0.0:
            return False

        total_cost = round(base_cost * (1.0 + surcharge_mult), 2)
        if total_cost > self.gold:
            city.inventory[commodity] = round(city.inventory[commodity] + actual_bought, 2)
            city.current_prices[commodity] = old_p
            city.wealth = round(city.wealth - base_cost, 1)
            return False

        self.gold = max(0.0, round(self.gold - total_cost, 2))
        self.inventory[commodity] = round(self.inventory.get(commodity, 0.0) + actual_bought, 2)

        # Track local purchase during this visit to prevent same-town wash-sale exploitation
        if commodity not in self.local_visit_purchases:
            self.local_visit_purchases[commodity] = {"quantity": 0.0, "total_cost": 0.0, "city_id": city.city_id}
        self.local_visit_purchases[commodity]["quantity"] = round(self.local_visit_purchases[commodity]["quantity"] + actual_bought, 2)
        self.local_visit_purchases[commodity]["total_cost"] = round(self.local_visit_purchases[commodity]["total_cost"] + total_cost, 2)
        self.local_visit_purchases[commodity]["city_id"] = city.city_id

        # Hard-Coin Cash Injection Tracking in DEBT_BOUND_SATELLITE villages
        monopoly_event = None
        if (
            getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.DEBT_BOUND_SATELLITE
            and not getattr(city, "monopoly_broken", False)
        ):
            city.cash_injected_by_player = round(getattr(city, "cash_injected_by_player", 0.0) + total_cost, 2)
            if city.cash_injected_by_player >= 300.0 and ledger is not None:
                from .domino_engine import DominoEngine
                monopoly_event = DominoEngine.trigger_satellite_monopoly_resistance(
                    village=city,
                    world=world,
                    ledger=ledger,
                    day=day,
                    player=self,
                    actor_name=self.name,
                )

        self.update_city_prices_direct(city, day=day)

        exec_p = delta.get("execution_price", old_p)
        applied_disc = delta.get("hard_coin_discount_rate", 0.0)
        disc_str = f" [-{int(applied_disc * 100)}% Hard-Coin Discount]" if applied_disc > 0 else ""
        fee_str = f" (+{int(surcharge_mult*100)}% {cartel_name or 'brokerage'} fee)" if surcharge_mult > 0 else ""
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="MARKET_BUY",
            summary=f"Purchased {actual_bought:.1f} units of {commodity} in {city.name} for {total_cost:.1f} gold ({exec_p:.1f}g/unit avg{disc_str}{fee_str}).",
            details={
                "commodity": commodity,
                "quantity": actual_bought,
                "cost": total_cost,
                "unit_price": exec_p,
                "surcharge": surcharge_mult,
                "hard_coin_discount": applied_disc,
                "monopoly_broken_event": monopoly_event.event_id if monopoly_event else None,
            },
        )
        return True

    def sell_goods(
        self, commodity: str, quantity: float, world: WorldGraph, ledger: CausalLedger, day: int
    ) -> bool:
        if not self.current_city:
            return False

        city = world.get_city(self.current_city)
        owned = max(0.0, self.inventory.get(commodity, 0.0))
        sell_qty = min(quantity, owned)

        if sell_qty < 0.1:
            return False

        # Anti-Wash-Sale: Check if re-selling cargo purchased locally during this visit
        local_info = self.local_visit_purchases.get(commodity)
        max_repurchase_p = None
        imported_qty = 0.0
        if local_info and local_info.get("city_id") == city.city_id and local_info.get("quantity", 0) > 0.001:
            local_qty = local_info["quantity"]
            imported_qty = max(0.0, owned - local_qty)
            # Only apply local restocking cap if the sale dips into locally purchased units
            if sell_qty > imported_qty:
                avg_cost = local_info["total_cost"] / max(0.001, local_qty)
                # Restocking fee: Municipal guild caps local returns at 90% of purchase price
                max_repurchase_p = round(avg_cost * (1.0 - EconomyEngine.TOWN_BROKERAGE_SPREAD), 2)

        revenue, old_p, new_p, delta = EconomyEngine.execute_sale_to_city(
            city, commodity, sell_qty, max_unit_price=max_repurchase_p
        )
        actual_sold = delta.get("quantity_sold", sell_qty)

        if actual_sold <= 0.001 or revenue < 0.0:
            return False

        barter_info = delta.get("barter_settlement")
        if barter_info and barter_info.get("shortfall", 0) > 0.01:
            from .gatehouse import GatehouseEngine
            b_res = GatehouseEngine.resolve_outpost_barter(city, self, barter_info["shortfall"])
            cash_paid = barter_info.get("cash_paid", revenue)
            self.gold = round(self.gold + cash_paid, 2)
            self.inventory[commodity] = max(0.0, round(self.inventory[commodity] - actual_sold, 2))

            b_comm = b_res.get("barter_commodity")
            b_qty = b_res.get("quantity", 0.0)
            b_val = b_res.get("valuation", 0.0)

            # Decrement local purchase tracking if applicable
            if local_info and local_info.get("city_id") == city.city_id:
                local_sold = max(0.0, actual_sold - imported_qty)
                if local_sold > 0 and local_info["quantity"] > 0:
                    cost_portion = (local_sold / max(0.001, local_info["quantity"])) * local_info["total_cost"]
                    local_info["quantity"] = max(0.0, round(local_info["quantity"] - local_sold, 2))
                    local_info["total_cost"] = max(0.0, round(local_info["total_cost"] - cost_portion, 2))
                    if local_info["quantity"] <= 0.001:
                        del self.local_visit_purchases[commodity]

            self.update_city_prices_direct(city, day=day)
            summary_msg = (
                f"Sold {actual_sold:.1f} units of {commodity} in frontier {city.name}: "
                f"received {cash_paid:.1f}g coin and {b_qty:.1f} units of {b_comm} "
                f"in direct barter settlement (worth {b_val:.1f}g at 20% discount)."
            )
            self.log_journey(
                day=day,
                location_id=city.city_id,
                action_type="OUTPOST_BARTER_SELL",
                summary=summary_msg,
                details={
                    "commodity": commodity,
                    "quantity": actual_sold,
                    "cash_paid": cash_paid,
                    "barter_commodity": b_comm,
                    "barter_quantity": b_qty,
                    "barter_valuation": b_val,
                },
            )
            return True

        self.gold = round(self.gold + revenue, 2)
        self.inventory[commodity] = max(0.0, round(self.inventory[commodity] - actual_sold, 2))

        # Decrement local purchase tracking if applicable (only for portions exceeding imported qty)
        if local_info and local_info.get("city_id") == city.city_id:
            local_sold = max(0.0, actual_sold - imported_qty)
            if local_sold > 0 and local_info["quantity"] > 0:
                cost_portion = (local_sold / max(0.001, local_info["quantity"])) * local_info["total_cost"]
                local_info["quantity"] = max(0.0, round(local_info["quantity"] - local_sold, 2))
                local_info["total_cost"] = max(0.0, round(local_info["total_cost"] - cost_portion, 2))
                if local_info["quantity"] <= 0.001:
                    del self.local_visit_purchases[commodity]

        self.update_city_prices_direct(city, day=day)

        # Record sale on city so arriving Rival Captains can detect being undercut within 2 days
        price_drop_pct = max(0.0, (old_p - new_p) / max(0.01, old_p))
        if hasattr(world, "record_player_market_sale"):
            world.record_player_market_sale(city.city_id, commodity, day, actual_sold, price_drop_pct)

        unit_sale_p = delta.get("unit_sale_price", old_p)
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="MARKET_SELL",
            summary=f"Sold {actual_sold:.1f} units of {commodity} in {city.name} for {revenue:.1f} gold ({unit_sale_p:.1f}g/unit).",
            details={"commodity": commodity, "quantity": actual_sold, "revenue": revenue, "unit_price": unit_sale_p},
        )
        return True

    def start_travel(
        self,
        target_city_id: str,
        world: WorldGraph,
        day: int,
        pace: Optional[CaravanPace] = None,
        weather: Optional[WeatherType] = None,
    ) -> bool:
        if not self.current_city:
            return False

        # Cannot depart while wagon or draft animal is locked inside an active city shop order
        locked, _ = self.has_departure_lock()
        if locked:
            return False

        road = world.get_road_between(self.current_city, target_city_id)
        if not road:
            return False

        origin = self.current_city
        self.target_city = target_city_id
        self.current_road = road.road_id
        self.road_progress_days = 0.0
        self.current_city = None
        self.midpoint_crossing_resolved = False
        self.midpoint_hit = False
        self.convoy_bonus_guards = 0
        self.encountered_rivals_on_road.clear()
        self.crises_seen_this_leg.clear()

        if pace:
            self.caravan_pace = pace
        if weather:
            self.current_weather = weather

        # Departing city resets local warehouse return status and bonded transit
        self.local_visit_purchases.clear()
        self.clear_bonded_transit()

        # Update road intel upon departure
        if self.knowledge:
            self.knowledge.update_road_intel(road, day=day, source="Departure Inspection")

        self.log_journey(
            day=day,
            location_id=road.road_id,
            action_type="DEPARTURE",
            summary=(
                f"Departed {world.get_city(origin).name} bound for {world.get_city(target_city_id).name} "
                f"via {road.name} [{road.terrain_type.value}] (Est. {road.distance_days:.1f} days, "
                f"danger {road.danger_level:.2f}, pace {self.caravan_pace.value})."
            ),
            details={"from": origin, "to": target_city_id, "road": road.road_id, "pace": self.caravan_pace.value},
        )
        return True

    def tick_day(self, world: WorldGraph, ledger: CausalLedger, day: int, auto_resolve_arrival: bool = True):
        """
        Advances 1 day for player: price aging, mercenary payroll deduction, and road movement.
        """
        if self.knowledge:
            self.knowledge.age_beliefs()

        # Deduct daily mercenary overhead (wages + rations)
        process_daily_mercenary_maintenance(self, day)

        if self.current_road:
            # Campfire & Road Observations: every 4 travel days per mercenary
            for merc in self.mercenaries:
                merc.days_with_player += 1
                if merc.days_with_player > 0 and merc.days_with_player % 4 == 0:
                    hidden = [t for t in merc.traits if t not in merc.discovered_traits]
                    if hidden and random.random() < 0.75:
                        chosen_trait = random.choice(hidden)
                        obs_text = self._generate_trait_observation(merc, chosen_trait, day)
                        merc.reveal_trait(chosen_trait, f"Day {day}: Campfire observation on the road")
                        self.log_journey(
                            day=day,
                            location_id=self.current_road,
                            action_type="MERCENARY_TRAIT_REVEALED",
                            summary=f"[{merc.name}] {obs_text} (Discovered Trait: {chosen_trait})",
                            details={"merc_id": merc.merc_id, "merc_name": merc.name, "trait": chosen_trait, "observation": obs_text},
                        )

            road = world.get_road(self.current_road)

            # Wagon Travel Wear Physics (Recalibrated: ~40% wear reduction so 100% wagon survives 14-18 days heavy hauling)
            base_wear = 0.95
            road_mult = max(0.5, 2.0 - road.road_quality)
            load_factor = 1.0 + (self.get_inventory_weight() / max(1.0, self.capacity))
            terrain_mult = 1.5 if road.terrain_type in (RoadTerrain.CRAG_HIGHLANDS, RoadTerrain.FEN_MARSHLAND) else 1.0
            pace_wear = 1.4 if self.caravan_pace == CaravanPace.FORCED_MARCH else (0.8 if self.caravan_pace == CaravanPace.CAUTIOUS else 1.0)
            upgrade_factor = 0.65 if (WagonUpgrade.IRON_REINFORCED_AXLES.value in self.wagon_upgrades or "IRON_REINFORCED_AXLES" in self.wagon_upgrades) else 1.0

            daily_wear = round(base_wear * road_mult * load_factor * terrain_mult * pace_wear * upgrade_factor, 2)
            self.wagon_condition = max(0.0, round(self.wagon_condition - daily_wear, 1))

            # Mechanical Condition Speed Penalties & Breakdown Risk
            condition_speed_mult = 1.0
            if 40.0 <= self.wagon_condition < 75.0:
                condition_speed_mult = 0.85
                if random.random() < 0.10:
                    self.road_progress_days = max(0.0, self.road_progress_days - 0.5)
                    self.log_journey(
                        day=day,
                        location_id=self.current_road,
                        action_type="ROADSIDE_REPAIR_DELAY",
                        summary=f"Worn spokes and squealing axles on {road.name}; delayed half a day tightening iron rims and hubs (-0.5 day travel).",
                        details={"condition": self.wagon_condition, "road": road.road_id},
                    )
            elif self.wagon_condition < 40.0:
                condition_speed_mult = 0.60
                breakdown_prob = min(0.60, (40.0 - self.wagon_condition) * 0.015)
                if random.random() < breakdown_prob and not self.stranded_breakdown:
                    b_types = ["SNAPPED_AXLE", "SHATTERED_IRON_TIRE", "COLLAPSED_SUSPENSION"]
                    b_type = random.choice(b_types)
                    b_event = {
                        "type": b_type,
                        "day": day,
                        "road_id": road.road_id,
                        "condition": self.wagon_condition,
                    }
                    self.breakdown_history.append(b_event)
                    self.stranded_breakdown = b_event

                    if ledger:
                        ledger.record_event(
                            day=day,
                            parent_event_id=None,
                            location_id=road.road_id,
                            event_type="CATASTROPHIC_WAGON_BREAKDOWN",
                            mechanical_delta={"breakdown_type": b_type, "condition": self.wagon_condition},
                            truth_summary=f"CATASTROPHIC BREAKDOWN: {self.name}'s wagon suffered a {b_type.replace('_', ' ').lower()} on {road.name} under heavy load stress (Condition: {self.wagon_condition:.1f}%).",
                            discovered_by_player=True,
                            actors_involved=[self.name],
                        )

                    self.log_journey(
                        day=day,
                        location_id=self.current_road,
                        action_type="CATASTROPHIC_WAGON_BREAKDOWN",
                        summary=f"CATASTROPHIC BREAKDOWN: {b_type.replace('_', ' ').title()} on {road.name}! Caravan stranded mid-road until repaired or lightened!",
                        details=b_event,
                    )

            # Weather & Pacing Multipliers
            weather_mult = 1.0
            if self.current_weather == WeatherType.HEAVY_RAIN:
                weather_mult = 0.85
            elif self.current_weather == WeatherType.THICK_FOG:
                weather_mult = 0.90
            elif self.current_weather == WeatherType.EARLY_FROST:
                weather_mult = 0.85 if road.terrain_type == RoadTerrain.CRAG_HIGHLANDS else 0.95

            pace_mult = 1.0
            if self.caravan_pace == CaravanPace.FORCED_MARCH:
                pace_mult = 1.35
                for merc in self.mercenaries:
                    merc.morale = max(10, merc.morale - 2)
            elif self.caravan_pace == CaravanPace.CAUTIOUS:
                pace_mult = 0.75

            # Living Draft Animal Stamina, Iron Shoe Wear, & Health Transitions
            has_mule_whisperer = any(
                m.has_trait(MercenaryTrait.MULE_WHISPERER.value) for m in self.mercenaries
            )
            animal_prof = self.draft_animal.get_profile()
            load_ratio = self.get_inventory_weight() / max(1.0, self.capacity)
            load_drain_mult = 0.80 + 0.55 * min(1.25, load_ratio)
            is_muddy = (
                road.terrain_type == RoadTerrain.FEN_MARSHLAND
                or self.current_weather == WeatherType.HEAVY_RAIN
            )
            if is_muddy:
                terrain_drain_mult = float(animal_prof["mud_drain_mult"])
            elif road.terrain_type == RoadTerrain.CRAG_HIGHLANDS:
                terrain_drain_mult = float(animal_prof["crag_drain_mult"])
            else:
                terrain_drain_mult = 1.0

            pace_drain_mult = (
                1.80 if self.caravan_pace == CaravanPace.FORCED_MARCH
                else (0.75 if self.caravan_pace == CaravanPace.CAUTIOUS else 1.0)
            )
            whisperer_drain_mult = (
                0.70 if (has_mule_whisperer and self.draft_animal.animal_type == DraftAnimalType.MOUNTAIN_MULES)
                else (0.85 if has_mule_whisperer else 1.0)
            )
            hoof_drain_mult = (
                1.25 if (
                    self.draft_animal.thrown_shoe
                    or (animal_prof["requires_shoeing"] and self.draft_animal.shoe_condition < 20.0)
                )
                else 1.0
            )
            stamina_loss = round(
                float(animal_prof["base_stamina_drain"])
                * load_drain_mult
                * terrain_drain_mult
                * pace_drain_mult
                * whisperer_drain_mult
                * hoof_drain_mult,
                1,
            )
            self.draft_animal.stamina = max(0.0, round(self.draft_animal.stamina - stamina_loss, 1))
            self.draft_animal.days_driven += 1

            road_rough = max(0.6, 1.8 - road.road_quality)
            crag_shoe = float(animal_prof["crag_shoe_mult"]) if road.terrain_type == RoadTerrain.CRAG_HIGHLANDS else 1.0
            pace_shoe = 1.40 if self.caravan_pace == CaravanPace.FORCED_MARCH else 1.0
            shoe_loss = round(
                float(animal_prof["base_shoe_wear"])
                * road_rough
                * crag_shoe
                * pace_shoe
                * (0.85 if has_mule_whisperer else 1.0),
                1,
            )
            self.draft_animal.shoe_condition = max(0.0, round(self.draft_animal.shoe_condition - shoe_loss, 1))

            # Thrown Iron Shoe event (only for iron-shod animals on worn shoes / rocky trails)
            if (
                animal_prof["requires_shoeing"]
                and not self.draft_animal.thrown_shoe
                and (
                    self.draft_animal.shoe_condition < 35.0
                    or (road.terrain_type == RoadTerrain.CRAG_HIGHLANDS and self.draft_animal.shoe_condition < 65.0)
                )
            ):
                throw_prob = (
                    0.14
                    + (0.12 if self.caravan_pace == CaravanPace.FORCED_MARCH else 0.0)
                    + (0.10 if self.draft_animal.shoe_condition < 15.0 else 0.0)
                )
                if has_mule_whisperer:
                    throw_prob *= 0.50
                if random.random() < throw_prob:
                    self.draft_animal.thrown_shoe = True
                    self.draft_animal.shoe_condition = max(0.0, round(self.draft_animal.shoe_condition - 20.0, 1))
                    self.road_progress_days = max(0.0, self.road_progress_days - 0.35)
                    shoe_msg = (
                        f"HORSE SHOE THROWN: {self.draft_animal.name} threw a worn iron shoe on {road.name} "
                        f"(-0.35d delay, -15% speed until shod by a Farrier)."
                    )
                    self.draft_animal.milestones.append({"day": day, "type": "HORSE_SHOE_THROWN", "road_id": road.road_id})
                    if ledger:
                        ledger.record_event(
                            day=day,
                            location_id=road.road_id,
                            event_type="HORSE_SHOE_THROWN",
                            mechanical_delta={
                                "animal_name": self.draft_animal.name,
                                "shoe_condition": self.draft_animal.shoe_condition,
                            },
                            truth_summary=shoe_msg,
                            parent_event_id=None,
                            discovered_by_player=True,
                            actors_involved=[self.name, self.draft_animal.name],
                        )
                    self.log_journey(
                        day=day,
                        location_id=road.road_id,
                        action_type="HORSE_SHOE_THROWN",
                        summary=shoe_msg,
                        details={"road": road.road_id, "shoe_condition": self.draft_animal.shoe_condition},
                    )

            # Footsore / Lameness transition when pushed below 25% stamina
            if self.draft_animal.stamina < 25.0:
                if self.draft_animal.health_status == AnimalHealthStatus.SOUND:
                    self.draft_animal.health_status = AnimalHealthStatus.FOOTSORE
                    self.log_journey(
                        day=day,
                        location_id=road.road_id,
                        action_type="DRAFT_ANIMAL_FOOTSORE",
                        summary=(
                            f"{self.draft_animal.name} grew Footsore under {stamina_loss:.1f}% exhaustion on {road.name} "
                            f"(Stamina: {self.draft_animal.stamina:.0f}%, -30% road speed)."
                        ),
                        details={"stamina": self.draft_animal.stamina, "road": road.road_id},
                    )
                if self.draft_animal.health_status != AnimalHealthStatus.LAME:
                    lame_prob = 0.20 + (
                        0.15 if (self.draft_animal.thrown_shoe or self.caravan_pace == CaravanPace.FORCED_MARCH) else 0.0
                    )
                    if has_mule_whisperer:
                        lame_prob *= 0.50
                    if random.random() < lame_prob:
                        self.draft_animal.health_status = AnimalHealthStatus.LAME
                        lame_msg = (
                            f"DRAFT TEAM LAME: Pushed past exhaustion on {road.name}, {self.draft_animal.name} "
                            f"went Lame in the trace harness (Stamina: {self.draft_animal.stamina:.0f}%, -45% road speed until livery rest!)."
                        )
                        self.draft_animal.milestones.append({"day": day, "type": "DRAFT_ANIMAL_LAME", "road_id": road.road_id})
                        if ledger:
                            ledger.record_event(
                                day=day,
                                location_id=road.road_id,
                                event_type="DRAFT_ANIMAL_LAME",
                                mechanical_delta={"animal_name": self.draft_animal.name, "stamina": self.draft_animal.stamina},
                                truth_summary=lame_msg,
                                parent_event_id=None,
                                discovered_by_player=True,
                                actors_involved=[self.name, self.draft_animal.name],
                            )
                        self.log_journey(
                            day=day,
                            location_id=road.road_id,
                            action_type="DRAFT_ANIMAL_LAME",
                            summary=lame_msg,
                            details={"road": road.road_id, "stamina": self.draft_animal.stamina},
                        )

            animal_speed_mult = self.draft_animal.get_travel_speed_multiplier(
                road, day, has_mule_whisperer=has_mule_whisperer
            )

            if self.stranded_breakdown:
                daily_speed = 0.0
            else:
                daily_speed = (0.8 + 0.4 * road.road_quality) * pace_mult * weather_mult * condition_speed_mult * animal_speed_mult
                self.road_progress_days += daily_speed

            world.record_road_traversal(road.road_id)

            # Midpoint River Crossing & Pontage (triggered once when progress reaches or exceeds 50%)
            if not self.midpoint_crossing_resolved and self.road_progress_days >= (0.5 * road.distance_days):
                self.midpoint_crossing_resolved = True
                self.midpoint_hit = True

                if self.knowledge:
                    self.knowledge.update_road_intel(road, day=day, source="Direct Traversal")

                inv_weight = self.get_inventory_weight()
                river_name = road.crossing_river_name or "the river crossing"

                if road.crossing_type == CrossingType.SHALLOW_FORD:
                    if road.bridge_status == BridgeStatus.INTACT_BRIDGE:
                        toll = road.calculate_pontage_toll(inv_weight)
                        if road.pontage_status == PontageStatus.PLAYER_LEASED:
                            self.log_journey(
                                day=day,
                                location_id=road.road_id,
                                action_type="PONTAGE_CROSSING",
                                summary=f"Crossed {river_name} via your leased bridge without paying toll.",
                                details={"toll_exempt": True, "road": road.road_id},
                            )
                        else:
                            toll_paid = min(self.gold, toll)
                            self.gold = max(0.0, round(self.gold - toll_paid, 2))
                            if road.pontage_status == PontageStatus.HONEST_MAINTENANCE:
                                road.maintenance_fund += toll_paid
                            elif road.pontage_status == PontageStatus.EMBEZZLED:
                                city_a = world.get_city(road.city_a)
                                city_a.wealth += toll_paid
                            self.log_journey(
                                day=day,
                                location_id=road.road_id,
                                action_type="PONTAGE_CROSSING",
                                summary=f"Paid {toll_paid:.1f}g pontage toll to cross {river_name} ({road.pontage_status.value}).",
                                details={"toll": toll_paid, "road": road.road_id, "status": road.pontage_status.value},
                            )
                    else:
                        has_mule_whisperer = any(
                            MercenaryTrait.MULE_WHISPERER.value in m.traits for m in self.mercenaries
                        )
                        if has_mule_whisperer:
                            self.log_journey(
                                day=day,
                                location_id=road.road_id,
                                action_type="RIVER_FORD",
                                summary=f"Fording {river_name}: Your Mule-Whisperer calmed the team and found the shallow gravel bar, crossing safely.",
                                details={"road": road.road_id, "mule_whisperer": True},
                            )
                        elif self.current_weather == WeatherType.HEAVY_RAIN:
                            has_waxed_tilt = (
                                WagonUpgrade.WAXED_CANVAS_TILT.value in self.wagon_upgrades
                                or "WAXED_CANVAS_TILT" in self.wagon_upgrades
                            )
                            if has_waxed_tilt:
                                self.log_journey(
                                    day=day,
                                    location_id=road.road_id,
                                    action_type="RIVER_FORD_PROTECTED",
                                    summary=f"Fording {river_name} in heavy rain: Waxed canvas tilts repelled churned spray, protecting all cargo from water damage.",
                                    details={"road": road.road_id, "waxed_canvas_tilt": True},
                                )
                            else:
                                damaged_comm = None
                                for comm in (Commodity.GRAIN.value, Commodity.SALT_SPICE.value):
                                    if self.inventory.get(comm, 0.0) > 0.0:
                                        damaged_comm = comm
                                        break
                                if damaged_comm:
                                    lost = min(2.0, self.inventory[damaged_comm])
                                    self.inventory[damaged_comm] = round(self.inventory[damaged_comm] - lost, 2)
                                    self.log_journey(
                                        day=day,
                                        location_id=road.road_id,
                                        action_type="RIVER_FORD_DAMAGE",
                                        summary=f"Fording {river_name} in heavy rain: Churning water soaked wagon beds, ruining {lost:.1f} units of {damaged_comm}!",
                                        details={"road": road.road_id, "lost_commodity": damaged_comm, "lost_qty": lost},
                                    )
                                else:
                                    self.log_journey(
                                        day=day,
                                        location_id=road.road_id,
                                        action_type="RIVER_FORD",
                                        summary=f"Fording {river_name}: Draft beasts strained through churning rain-swollen water, crossing with soaked axles.",
                                        details={"road": road.road_id},
                                    )
                        else:
                            self.log_journey(
                                day=day,
                                location_id=road.road_id,
                                action_type="RIVER_FORD",
                                summary=f"Fording {river_name}: Splashed through the shallow gravel ford without incident.",
                                details={"road": road.road_id},
                            )

                elif road.crossing_type == CrossingType.DEEP_RIVER:
                    if road.bridge_status == BridgeStatus.INTACT_BRIDGE:
                        toll = road.calculate_pontage_toll(inv_weight)
                        if road.pontage_status == PontageStatus.PLAYER_LEASED:
                            self.log_journey(
                                day=day,
                                location_id=road.road_id,
                                action_type="PONTAGE_CROSSING",
                                summary=f"Crossed {river_name} via your leased stone span without paying toll.",
                                details={"toll_exempt": True, "road": road.road_id},
                            )
                        else:
                            toll_paid = min(self.gold, toll)
                            self.gold = max(0.0, round(self.gold - toll_paid, 2))
                            if road.pontage_status == PontageStatus.HONEST_MAINTENANCE:
                                road.maintenance_fund += toll_paid
                            elif road.pontage_status == PontageStatus.EMBEZZLED:
                                city_a = world.get_city(road.city_a)
                                city_a.wealth += toll_paid
                            self.log_journey(
                                day=day,
                                location_id=road.road_id,
                                action_type="PONTAGE_CROSSING",
                                summary=f"Paid {toll_paid:.1f}g pontage toll to cross {river_name} ({road.pontage_status.value}).",
                                details={"toll": toll_paid, "road": road.road_id, "status": road.pontage_status.value},
                            )
                    elif road.bridge_status == BridgeStatus.PRIMITIVE_FERRY:
                        is_rain = (self.current_weather == WeatherType.HEAVY_RAIN)
                        fee = road.calculate_ferry_fee(inv_weight, is_heavy_rain=is_rain)
                        fee_paid = min(self.gold, fee)
                        self.gold = max(0.0, round(self.gold - fee_paid, 2))
                        # Ferry adds +1.0 day delay
                        self.road_progress_days = max(0.0, self.road_progress_days - 1.0)
                        self.log_journey(
                            day=day,
                            location_id=road.road_id,
                            action_type="FERRY_CROSSING",
                            summary=f"Paid {fee_paid:.1f}g to the timber ferryman to haul wagons across {river_name} (Delay: 1 full day).",
                            details={"ferry_fee": fee_paid, "delay_days": 1.0, "road": road.road_id},
                        )
                    elif road.bridge_status == BridgeStatus.DESTROYED:
                        # Dead End! Caravan hits shattered timbers and must turn around
                        origin = road.city_a if self.target_city == road.city_b else road.city_b
                        self.log_journey(
                            day=day,
                            location_id=road.road_id,
                            action_type="DEAD_END_TURNAROUND",
                            summary=(
                                f"DEAD END at {river_name}! The bridge has collapsed into the deep river torrents. "
                                f"Wagons cannot cross. The caravan was forced to turn around and march back to {world.get_city(origin).name}."
                            ),
                            details={"road": road.road_id, "bridge_status": "DESTROYED", "returning_to": origin},
                        )
                        self.target_city = origin
                        self.road_progress_days = max(0.0, road.distance_days - self.road_progress_days)

            # Check arrival
            if self.road_progress_days >= road.distance_days:
                self.current_city = self.target_city
                dest = world.get_city(self.current_city)

                from .gatehouse import (
                    GatehouseEngine,
                    CustomsDeclaration,
                    GatehouseInspection,
                    ReeveEncounter,
                    RuinScavengeCheck,
                )
                encounter = GatehouseEngine.assess_arrival(dest, self, self.inventory, day)
                self.pending_arrival_encounter = encounter

                # Headless / automated fallback: auto-resolve encounter so background simulations don't freeze
                if encounter and auto_resolve_arrival:
                    if isinstance(encounter, ReeveEncounter):
                        if encounter.reputation_passed:
                            encounter.resolve_reputation_pass(self, dest, ledger, day)
                        elif self.gold >= encounter.fee_gold:
                            encounter.resolve_pay_coin(self, dest, ledger, day)
                        else:
                            encounter.resolve_pay_food(self, dest, ledger, day)
                    elif isinstance(encounter, GatehouseInspection):
                        if getattr(encounter, "expired_visa", False):
                            encounter.resolve_expired_visa_penalty(self, dest, ledger, day)
                        if encounter.effective_nominal_toll > 0.0:
                            if self.gold >= encounter.effective_nominal_toll:
                                encounter.resolve_declaration(self, dest, ledger, day, CustomsDeclaration.FULL_100)
                            else:
                                encounter.resolve_pay_in_kind(self, dest, ledger, day)
                    elif isinstance(encounter, RuinScavengeCheck):
                        encounter.resolve(self, dest, ledger, day)

                # If arriving at a BORDER_GATE from inside a foreign realm, refund any clean-exit cash bond
                if dest.tier == SettlementTier.BORDER_GATE and road:
                    origin_cid = road.get_other_city(dest.city_id)
                    if origin_cid == getattr(dest, "foreign_gateway_city_id", None):
                        GatehouseEngine.refund_surety_bond_on_exit(dest, world, self, day)

                self.update_city_prices_direct(dest, day=day)
                self.unveil_local_network(dest, world, day=day)

                self.log_journey(
                    day=day,
                    location_id=dest.city_id,
                    action_type="ARRIVAL",
                    summary=f"Arrived safely in {dest.name}. Inspected the local marketplace boards.",
                    details={"city": dest.city_id, "days_traveled": round(self.road_progress_days, 1)},
                )

                self.target_city = None
                self.current_road = None
                self.road_progress_days = 0.0
                self.convoy_bonus_guards = 0
                self.encountered_rivals_on_road.clear()
                self.crises_seen_this_leg.clear()
        elif self.current_city:
            # Passive unhitched yard recovery in town (lighter than paid Livery Stable care)
            if self.draft_animal.stamina < 75.0:
                self.draft_animal.stamina = min(75.0, round(self.draft_animal.stamina + 10.0, 1))
            if self.draft_animal.health_status == AnimalHealthStatus.FOOTSORE and self.draft_animal.stamina >= 35.0:
                self.draft_animal.health_status = AnimalHealthStatus.SOUND

    def _generate_trait_observation(self, merc: Mercenary, trait: str, day: int) -> str:
        observations = {
            "Forager": f"Returning to camp at dusk, {merc.name} tossed a brace of wild grouse and wild chives into the stewpot.",
            "Mule-Whisperer": f"When the lead draft mule balked at a stone culvert, {merc.name} calmly rubbed its ears and coaxed the team across.",
            "Superstitious": f"{merc.name} was spotted carefully tying dried wolf-bane over the wagon tailgate, muttering wards against road specters.",
            "Sticky-Fingered": f"You caught {merc.name} hurriedly slipping a carved brass scale-weight from your kit back onto the wagon board.",
            "Gambler": f"{merc.name} stayed up late by the fire rolling knuckle-bones against themselves, grinning at lucky double-threes.",
            "Frugal": f"{merc.name} spent the evening methodically mending torn boots with hemp twine rather than asking for wagon leather.",
            "Oathbound": f"{merc.name} stood second watch in the driving rain without complaint, refusing to wake relief early.",
            "Unflinching": f"When a wild timber wolf pack shadowed the road at dusk, {merc.name} checked their spear point without missing a step.",
            "Bloodthirsty": f"{merc.name} was obsessively whetting a notched blade against river stone, eager for bandit ambushes.",
            "Arrow-Shy": f"{merc.name} repeatedly checked the wagon wooden sidewall thickness, nervous about open ridgelines.",
            "Beast-Fearing": f"{merc.name} jumped at nocturnal screech-owl cries, keeping the campfire roaring with double pine logs.",
            "Heavy Drinker": f"{merc.name} was caught discreetly sipping from a hidden clay flask of plum brandy behind the flour sacks.",
            "Loose-Lipped": f"{merc.name} was loudly discussing your trade cargo destination with passing teamsters around the watering trough.",
            "Extortionist": f"{merc.name} was observed carefully tallying each mile marched against their agreed daily coin.",
            "Greedy": f"{merc.name} was observed carefully tallying each mile marched against their agreed daily coin.",
            "Veteran": f"{merc.name} organized the night camp defensive perimeter with textbook military discipline.",
            "Silver-Tongued": f"{merc.name} was overheard laughing amicably with a passing bailiff, disarming suspicion with effortless charm.",
            "Smuggler": f"You noticed {merc.name} discreetly measuring wagon floorboards, inspecting hollow compartments beneath the tarps.",
            "Nervous": f"{merc.name} constantly wiped sweat from their brow, glancing jumpily at approaching road sentries.",
        }
        return observations.get(trait, f"You observed {merc.name}'s true habits around the campfire, taking note of their demeanor.")

    # --- TAVERN & GUILDHALL MECHANICS ---

    def hire_mercenary(
        self, candidate: Mercenary, day: int, location_id: Optional[str] = None
    ) -> Mercenary:
        """
        Contracts a mercenary into the retinue, logging an explicit MERCENARY_HIRED event.
        """
        self.mercenaries.append(candidate)
        loc = location_id or self.current_city or "tavern"
        impression = candidate.first_impression or candidate.description
        summary = (
            f"Contracted sword {candidate.name} at {loc} for {candidate.daily_wage:.1f}g/day. "
            f"First impression: '{impression}'."
        )
        self.log_journey(
            day=day,
            location_id=loc,
            action_type="MERCENARY_HIRED",
            summary=summary,
            details={
                "merc_id": candidate.merc_id,
                "name": candidate.name,
                "daily_wage": candidate.daily_wage,
                "combat_skill": candidate.combat_skill,
                "first_impression": candidate.first_impression,
                "origin_city": candidate.origin_city,
            },
        )
        return candidate

    def dismiss_mercenary(
        self, merc_index: int, day: int, location_id: Optional[str] = None
    ) -> Optional[Mercenary]:
        """
        Dismisses a mercenary from the retinue, logging an explicit MERCENARY_DISMISSED event.
        """
        if 0 <= merc_index < len(self.mercenaries):
            dismissed = self.mercenaries.pop(merc_index)
            loc = location_id or self.current_city or "tavern"
            self.log_journey(
                day=day,
                location_id=loc,
                action_type="MERCENARY_DISMISSED",
                summary=f"Dismissed {dismissed.name} from caravan service at {loc}.",
                details={"merc_id": dismissed.merc_id, "name": dismissed.name},
            )
            return dismissed
        return None

    # --- BONDED TRANSIT (LEAD-SEAL TRAVERS) MECHANICS ---

    def enter_bonded_transit(self, city_id: str, remaining_duty: float, day: int = 1):
        """
        Puts wagon in bonded transit with lead-sealed tarps upon paying 20% travers toll.
        Local market sales are barred until remaining duty is paid or player departs.
        """
        self.bonded_transit_city = city_id
        self.bonded_remaining_duty = round(remaining_duty, 2)
        self.bonded_cargo_snapshot = dict(self.inventory)
        self.log_journey(
            day=day,
            location_id=city_id,
            action_type="BONDED_TRANSIT_ENTERED",
            summary=f"Wagon tarps lead-sealed under Bonded Transit (Travers Pass) in {city_id}. Local market sales locked unless {self.bonded_remaining_duty:.1f}g duty is paid.",
            details={"city_id": city_id, "remaining_duty": self.bonded_remaining_duty},
        )

    def is_in_bonded_transit(self, city_id: Optional[str] = None) -> bool:
        if not self.bonded_transit_city:
            return False
        if city_id:
            return self.bonded_transit_city == city_id
        return True

    def pay_unseal_bonded_duty(
        self, city: Optional[City] = None, ledger: Optional[Any] = None, day: int = 1
    ) -> float:
        """
        Breaks the lead seals and pays remaining 80% import duty, permitting local market sales.
        Returns the gold amount paid.
        """
        duty = self.bonded_remaining_duty
        if duty <= 0:
            return 0.0
        self.gold = round(max(0.0, self.gold - duty), 2)
        if city:
            city.wealth = round(city.wealth + duty, 2)
        target_city_id = city.city_id if city else (self.bonded_transit_city or "unknown")
        c_name = city.name if city else target_city_id
        self.bonded_transit_city = None
        self.bonded_remaining_duty = 0.0
        self.bonded_cargo_snapshot = {}
        summary = f"Paid {duty:.1f}g remaining import duty to customs clerks at {c_name}. Lead seals broken; cargo cleared for local market trade."
        self.log_journey(
            day=day,
            location_id=target_city_id,
            action_type="CUSTOMS_SEAL_BROKEN",
            summary=summary,
            details={"duty_paid": duty, "city_id": target_city_id},
        )
        if ledger:
            ledger.record_event(
                day=day,
                location_id=target_city_id,
                event_type="CUSTOMS_SEAL_BROKEN",
                mechanical_delta={"duty_paid": duty},
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[self.name, c_name],
            )
        return duty

    def clear_bonded_transit(self):
        """Clears bonded transit status (e.g. upon departure on road)."""
        self.bonded_transit_city = None
        self.bonded_remaining_duty = 0.0
        self.bonded_cargo_snapshot = {}

    def vet_mercenary_candidate(
        self, candidate: Mercenary, day: int, cost: float = 5.0
    ) -> Tuple[bool, str, Optional[str]]:
        """
        Buys the barkeep an ale (5g) to discreetly vet a mercenary candidate.
        Reveals 1 hidden trait with authentic tavern dialogue.
        """
        if self.gold < cost:
            return False, f"Not enough coin to buy the barkeep an ale ({cost:.0f}g required).", None

        unrevealed = [t for t in candidate.traits if t not in candidate.discovered_traits]
        if not unrevealed:
            return False, f"The barkeep shrugs: 'You already know everything there is to know about {candidate.name}.'", None

        self.gold = round(self.gold - cost, 2)
        revealed_trait = candidate.reveal_random_trait(f"Day {day}: Vetted by barkeep at {self.current_city or 'tavern'}")

        barkeep_quotes = {
            "Extortionist": f"The barkeep leans in: 'Watch your coin around {candidate.name}. They won't draw an inch of steel unless their palms are greased.'",
            "Greedy": f"The barkeep leans in: 'Watch your coin around {candidate.name}. They won't draw an inch of steel unless their palms are greased.'",
            "Oathbound": f"The barkeep nods respectfully: '{candidate.name} is stubborn as granite. Once they take your coin, they'd starve before abandoning your wagons.'",
            "Stoic": f"The barkeep nods respectfully: '{candidate.name} is a steady soul. Doesn't complain, doesn't shiver, just stands their post.'",
            "Sticky-Fingered": f"The barkeep mutters: 'Keep your eyes on the spice sacks. I've caught {candidate.name} palming silver dice off my counter more than once.'",
            "Gambler": f"The barkeep winks: '{candidate.name} will wager their boots on a knuckle-bone roll if given half a chance.'",
            "Frugal": f"The barkeep smiles: '{candidate.name} asks for little. Give 'em dry crusts and clear water, and they'll never complain.'",
            "Unflinching": f"The barkeep remarks: '{candidate.name} has seen the northern battlefields. Won't blink even if a war-band charges.'",
            "Bloodthirsty": f"The barkeep lowers their voice: '{candidate.name} likes the red work a bit too much. Dangerous when their blood is up.'",
            "Arrow-Shy": f"The barkeep confides: '{candidate.name} took an arrow to the shoulder three winters back. Gets skittish under open skies.'",
            "Beast-Fearing": f"The barkeep chuckles nervously: 'Fine against men with knives, but {candidate.name} won't set foot in the moor fog at night.'",
            "Veteran": f"The barkeep claps a hand down: '{candidate.name} served ten campaigns with the garrison. Knows road formations inside and out.'",
            "Mule-Whisperer": f"The barkeep grins: '{candidate.name} can talk a stubborn mule out of a bog with three whistles and an apple.'",
            "Heavy Drinker": f"The barkeep laughs: 'Good sword arm, but {candidate.name} has drained my cellar dry twice this season.'",
            "Forager": f"The barkeep nods: '{candidate.name} knows every berry and bird trail between here and the sea. You'll eat well on the road.'",
            "Superstitious": f"The barkeep whispers: '{candidate.name} carries seven different bone wards. Terrified of road omens and black crows.'",
            "Loose-Lipped": f"The barkeep sighs: '{candidate.name} means well, but give 'em two pints and the whole tavern knows where your wagons are headed.'",
        }
        quote = barkeep_quotes.get(revealed_trait, f"The barkeep shares a quiet observation about {candidate.name}.")
        summary = f"Bought the barkeep an ale ({cost:.0f}g). {quote} (Discovered: {revealed_trait})"

        self.log_journey(
            day=day,
            location_id=self.current_city or "tavern",
            action_type="MERCENARY_TRAIT_REVEALED",
            summary=summary,
            details={"candidate": candidate.name, "trait": revealed_trait, "cost": cost},
        )
        return True, summary, revealed_trait

    def gather_road_gossip(
        self, world: WorldGraph, day: int, cost: float = 5.0
    ) -> Tuple[bool, str, List[Dict[str, Any]]]:
        """
        Simulates buying tankards of ale for passing teamsters and couriers in the tavern.
        Updates believed prices for 1–2 distant cities with slight rumor distortion.
        """
        city = world.get_city(self.current_city) if self.current_city else None
        if city and hasattr(city, "has_civic_trait"):
            if city.has_civic_trait(CivicTrait.CORRUPT_CUSTOMS):
                cost = max(1.0, round(cost * 0.5, 1))
            elif city.has_civic_trait(CivicTrait.XENOPHOBIC_CLANS) and not self.local_visit_purchases:
                cost = round(cost * 2.0, 1)

        if self.gold < cost:
            return False, f"Not enough coin to buy a round of ale ({cost:.0f}g required).", []

        self.gold = round(self.gold - cost, 2)

        other_cities = [
            cid for cid, c in world.cities.items()
            if cid != self.current_city and c.tier != SettlementTier.BORDER_GATE
        ]
        sampled_cities = random.sample(other_cities, min(2, len(other_cities)))

        gossip_reports: List[Dict[str, Any]] = []
        dialogue_snippets: List[str] = []

        for cid in sampled_cities:
            target_city = world.get_city(cid)
            rumor_prices: Dict[str, float] = {}

            # Distort price slightly (+/- 5% to 12%)
            for comm in Commodity:
                actual = target_city.current_prices[comm.value]
                distortion = random.uniform(0.90, 1.10)
                rumor_prices[comm.value] = round(actual * distortion, 1)

            posture_str = target_city.customs_posture.value if hasattr(target_city, "customs_posture") else "Customary"
            self.known_market_data[cid] = {
                "prices": rumor_prices,
                "last_updated_day": day,
                "source": "Tavern Rumor",
                "known_customs_posture": posture_str,
                "customs_intel_day": day,
                "customs_intel_source": "Tavern Road Gossip",
            }

            top_comm = random.choice([c.value for c in Commodity])
            dialogue_snippets.append(
                f"A teamster from {target_city.name} swears {top_comm} was trading near {rumor_prices[top_comm]:.1f}g "
                f"and the gate bailiff is enforcing [{posture_str}] customs."
            )
            gossip_reports.append({"city": target_city.name, "prices": rumor_prices, "customs_posture": posture_str})

        # Blend in any FALSE_TAVERN_RUMORs planted by Cutthroat Syndics / Bitter Rivals!
        if city and getattr(city, "false_rumors", None):
            planted = city.false_rumors[-1]
            t_cid = planted["target_city_id"]
            t_comm = planted["commodity"]
            f_price = planted["fake_price"]
            if t_cid in self.known_market_data:
                self.known_market_data[t_cid]["prices"][t_comm] = f_price
                self.known_market_data[t_cid]["last_updated_day"] = day
                self.known_market_data[t_cid]["source"] = "Tavern Rumor"
            if self.knowledge:
                self.knowledge.update_city_price_rumor(t_cid, t_comm, f_price, day, source="Tavern Whisper", credibility=0.55)
            dialogue_snippets.append(
                f"A loud-mouthed peddler insists {t_comm} is suddenly fetching {f_price:.1f}g in {planted['target_city_name']}!"
            )

        summary = f"Bought drinks for travelers ({cost:.0f}g). " + " ".join(dialogue_snippets)

        # Teamsters and scouts also gossip about roads leading out of this settlement
        connecting_roads = world.get_roads_connected_to(self.current_city) if self.current_city else []
        for r in connecting_roads:
            if self.knowledge:
                self.knowledge.update_road_intel(r, day=day, source="Tavern Road Gossip")
            if r.bridge_status == BridgeStatus.DESTROYED:
                dialogue_snippets.append(
                    f"A mud-splattered rider warns: '{r.crossing_river_name or 'The river bridge'} on {r.name} is DESTROYED! The timbers gave out—wagons cannot cross!'"
                )
            elif r.pontage_status == PontageStatus.EMBEZZLED:
                dialogue_snippets.append(
                    f"A merchant grumbles: 'The lords on {r.name} have embezzled the pontage fund—hiking tolls and pocketing every penny!'"
                )
            elif r.crossing_type == CrossingType.DEEP_RIVER and r.bridge_status == BridgeStatus.PRIMITIVE_FERRY:
                dialogue_snippets.append(
                    f"A teamster remarks: 'Expect delay at {r.crossing_river_name or 'the river'} on {r.name}—you will have to wait on the primitive ferry.'"
                )
            elif r.terrain_type == RoadTerrain.FEN_MARSHLAND:
                dialogue_snippets.append(
                    f"A guide advises: 'Watch your axles in the fen marshes along {r.name}.'"
                )

        full_summary = f"Bought drinks for travelers ({cost:.0f}g). " + " ".join(dialogue_snippets)
        self.log_journey(
            day=day,
            location_id=self.current_city or "tavern",
            action_type="TAVERN_GOSSIP",
            summary=full_summary,
            details={"cost": cost, "updated_cities": [c["city"] for c in gossip_reports]},
        )
        return True, full_summary, gossip_reports

    def fund_bridge_repair(
        self, road: Road, world: WorldGraph, ledger: CausalLedger, day: int
    ) -> Tuple[bool, str]:
        """
        Player finances the reconstruction of a destroyed bridge.
        Requires >= 120.0 gold and >= 8.0 Timber in inventory.
        Restores bridge to INTACT_BRIDGE, sets 15-day PLAYER_LEASED status,
        and logs PLAYER_REBUILT_BRIDGE in CausalLedger.
        """
        cost_gold = 120.0
        cost_timber = 8.0
        timber_owned = self.inventory.get(Commodity.TIMBER.value, 0.0)

        if self.gold < cost_gold:
            return False, f"Insufficient gold: {cost_gold:.0f}g required, you have {self.gold:.1f}g."
        if timber_owned < cost_timber:
            return False, f"Insufficient timber: {cost_timber:.0f} units required, you have {timber_owned:.1f}."

        self.gold = round(self.gold - cost_gold, 2)
        self.inventory[Commodity.TIMBER.value] = round(timber_owned - cost_timber, 2)

        road.bridge_status = BridgeStatus.INTACT_BRIDGE
        road.road_quality = max(0.75, road.road_quality)
        road.pontage_status = PontageStatus.PLAYER_LEASED
        road.pontage_lease_expiry = day + 15
        road.repair_investor = self.name
        road.repair_days_remaining = 0
        road.days_destroyed = 0

        cause_id = road.get_cause("bridge_status")
        evt = ledger.record_event(
            day=day,
            location_id=road.city_a,
            event_type="PLAYER_REBUILT_BRIDGE",
            mechanical_delta={
                "road_id": road.road_id,
                "sponsor": self.name,
                "cost_gold": cost_gold,
                "cost_timber": cost_timber,
                "lease_days": 15,
                "lease_expiry": road.pontage_lease_expiry,
            },
            truth_summary=(
                f"{self.name} invested {cost_gold:.0f}g and {cost_timber:.0f} wagon-loads of seasoned timber "
                f"to rebuild the fallen bridge over {road.crossing_river_name or 'the river'} on {road.name}, "
                f"securing an exclusive 15-day pontage lease."
            ),
            parent_event_id=cause_id,
            discovered_by_player=True,
            actors_involved=[self.name, "Hired Carpenters"],
        )
        road.set_cause("bridge_status", evt.event_id)
        road.set_cause("pontage_status", evt.event_id)

        if self.knowledge:
            self.knowledge.update_road_intel(road, day=day, source="Direct Construction")

        msg = (
            f"Rebuilt the bridge over {road.crossing_river_name or 'the river'}! "
            f"Spent {cost_gold:.0f}g and {cost_timber:.0f} Timber. "
            f"You now hold the Pontage Lease through Day {road.pontage_lease_expiry}."
        )
        self.log_journey(
            day=day,
            location_id=road.road_id,
            action_type="PLAYER_REBUILT_BRIDGE",
            summary=msg,
            details={"cost_gold": cost_gold, "cost_timber": cost_timber, "lease_expiry": road.pontage_lease_expiry},
        )
        return True, msg

    def scout_wayside_customs(
        self, city: City, day: int, cost: float = 5.0
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Halts outside city gates at a wayside camp to interview outgoing peddlers.
        Costs 5g, reveals live customs posture and live market spot prices.
        """
        if self.gold < cost:
            return False, f"Not enough coin to scout wayside camp ({cost:.0f}g required).", {}

        self.gold = round(self.gold - cost, 2)
        posture_val = city.customs_posture.value if hasattr(city, "customs_posture") else "Customary"

        self.update_city_prices_direct(city, day=day)
        self.known_market_data[city.city_id]["known_customs_posture"] = posture_val
        self.known_market_data[city.city_id]["customs_intel_day"] = day
        self.known_market_data[city.city_id]["customs_intel_source"] = "Wayside Camp Scouting"

        summary = (
            f"Halted at wayside camp outside {city.name} ({cost:.0f}g). Outgoing peddlers confirmed "
            f"the gate bailiff is operating under [{posture_val}] posture. Inspected live marketplace rumors."
        )

        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="WAYSIDE_SCOUT",
            summary=summary,
            details={"city": city.city_id, "posture": posture_val, "cost": cost},
        )
        return True, summary, {"posture": posture_val, "cost": cost}

    def forensic_market_inquiry(
        self,
        tier: int,
        world: WorldGraph,
        ledger: CausalLedger,
        day: int,
    ) -> Tuple[bool, str, List[CausalEvent]]:
        """
        Tier 1 (15g): Depth 1 inquiry with guild clerks & tavern masters.
        Tier 2 (40g): Depth 2 forensic inquiry cross-referencing toll registries and merchant ledgers.
        """
        city = world.get_city(self.current_city)
        cost = 15.0 if tier == 1 else 40.0
        depth = 1 if tier == 1 else 2

        if city and hasattr(city, "has_civic_trait"):
            if city.has_civic_trait(CivicTrait.CORRUPT_CUSTOMS):
                cost = max(1.0, round(cost * 0.5, 1))
            elif city.has_civic_trait(CivicTrait.XENOPHOBIC_CLANS) and not self.local_visit_purchases:
                cost = round(cost * 2.0, 1)

        if self.gold < cost:
            return False, f"Insufficient coin for a Tier {tier} inquiry ({cost:.0f}g needed).", []

        self.gold = round(self.gold - cost, 2)
        newly_discovered = ledger.investigate(location_id=city.city_id, depth=depth, current_day=day)

        if not newly_discovered:
            summary = f"Inquired at the guildhall (Tier {tier}, {cost:.0f}g). Local clerks report tranquil markets and standard civic orders."
        else:
            summaries = [f"Day {e.day:02d} ({e.event_type}): {e.truth_summary}" for e in newly_discovered]
            summary = (
                f"Conducted Tier {tier} inquiry in {city.name} (paid {cost:.0f}g, depth {depth}). "
                f"Uncovered {len(newly_discovered)} causal event(s): " + "; ".join(summaries)
            )

        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="FORENSIC_INVESTIGATION",
            summary=summary,
            details={
                "tier": tier,
                "cost": cost,
                "depth": depth,
                "uncovered_events": [e.event_id for e in newly_discovered],
            },
        )
        return True, summary, newly_discovered

    def investigate_local_market(
        self,
        city_id: str,
        depth: int,
        world: WorldGraph,
        ledger: CausalLedger,
        day: int,
        cost: float = 25.0,
    ) -> List[CausalEvent]:
        """
        Backward compatibility helper for scripted scenarios and legacy tests.
        """
        tier = 1 if depth <= 1 else 2
        success, summary, events = self.forensic_market_inquiry(
            tier=tier, world=world, ledger=ledger, day=day
        )
        return events

    def dispatch_scout(
        self, lead_id: str, world: WorldGraph, day: int
    ) -> Tuple[bool, str, Optional[ActiveScoutMission]]:
        """
        Dispatches an outrider scouting expedition. Calculates round_trip_days based on distance.
        The scout returns on day + round_trip_days to deliver the reconnaissance map.
        """
        if not self.current_city:
            return False, "You must be present in a settlement to dispatch scouts.", None

        city = world.get_city(self.current_city)
        target_lead = None
        for lead in getattr(city, "uncharted_leads", []):
            if lead.lead_id == lead_id:
                target_lead = lead
                break

        if not target_lead:
            return False, f"No uncharted rumors matching lead '{lead_id}' in {city.name}.", None

        if target_lead.discovered:
            return False, f"The trail to {target_lead.rumored_name} has already been blazed!", None

        if getattr(target_lead, "is_being_scouted", False):
            return False, f"An outrider party is already scouting {target_lead.rumored_name}!", None

        cost = target_lead.scout_cost
        if self.gold < cost:
            return False, f"Insufficient coin to hire scouts and provisions ({cost:.0f}g required).", None

        # Distance & Round-Trip calculation: mounted scout travels ~2x speed of wagon,
        # so round trip = ~100% of wagon travel duration
        dist_units = ((target_lead.target_x - city.x)**2 + (target_lead.target_y - city.y)**2)**0.5
        est_distance_days = max(2.0, dist_units * 2.5)
        round_trip_days = max(2, int(round(est_distance_days * 1.0)))
        return_day = day + round_trip_days

        self.gold = round(self.gold - cost, 2)
        target_lead.is_being_scouted = True
        if self.knowledge and lead_id in self.knowledge.map_leads:
            self.knowledge.map_leads[lead_id].is_being_scouted = True

        mission = ActiveScoutMission(
            mission_id=f"scout_{city.city_id}_{lead_id}_{day}",
            origin_city_id=city.city_id,
            target_lead_id=lead_id,
            target_name=target_lead.rumored_name,
            target_biome=target_lead.target_biome,
            dispatched_day=day,
            return_day=return_day,
            round_trip_days=round_trip_days,
            scout_cost=cost,
            status="EN_ROUTE",
        )
        self.active_scout_missions.append(mission)

        summary = (
            f"Dispatched outrider scouts from {city.name} toward {target_lead.rumored_name} "
            f"({target_lead.target_biome}). Expected return in {round_trip_days} days (Day {return_day:02d}). Paid {cost:.0f}g fee."
        )
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="SCOUT_DISPATCHED",
            summary=summary,
            details={
                "lead_id": lead_id,
                "cost": cost,
                "round_trip_days": round_trip_days,
                "return_day": return_day,
            },
        )
        return True, summary, mission

    def check_and_deliver_waiting_scout_reports(
        self, city_id: str, world: WorldGraph, day: int, via_guild_courier: bool = False
    ) -> List[ActiveScoutMission]:
        """
        Delivers any pending survey reports waiting for the player at a city or via guild courier.
        """
        delivered = []
        for mission in self.active_scout_missions:
            if mission.status == "REPORT_WAITING":
                # Can receive if at origin city, or via guild courier board
                if mission.origin_city_id == city_id or via_guild_courier:
                    mission.status = "RESOLVED"
                    delivered.append(mission)

                    # Update player knowledge for discovered city and road
                    if self.knowledge and mission.target_lead_id in self.knowledge.map_leads:
                        del self.knowledge.map_leads[mission.target_lead_id]
                    if mission.discovered_city_id and mission.discovered_city_id in world.cities:
                        disc_city = world.get_city(mission.discovered_city_id)
                        self.update_city_prices_direct(disc_city, day=day)
                        self.unveil_local_network(disc_city, world, day=day)
                    if mission.discovered_road_id and mission.discovered_road_id in world.roads:
                        disc_road = world.get_road(mission.discovered_road_id)
                        if self.knowledge:
                            src = "Guild Courier Dispatch" if via_guild_courier else "Outrider Survey Report"
                            self.knowledge.update_road_intel(disc_road, day=day, source=src)

                    c_name = world.get_city(mission.discovered_city_id).name if mission.discovered_city_id in world.cities else "Frontier Node"
                    r_name = world.get_road(mission.discovered_road_id).name if mission.discovered_road_id in world.roads else "Rough Trail"
                    method_str = "Guild Fast-Rider Couriers delivered" if via_guild_courier else "Received"
                    summary = (
                        f"{method_str} outrider report for {mission.target_name}: Survey map confirms {c_name} "
                        f"accessible via {r_name}."
                    )
                    self.log_journey(
                        day=day,
                        location_id=city_id,
                        action_type="SCOUT_REPORT_RECEIVED",
                        summary=summary,
                        details={"mission_id": mission.mission_id, "discovered_city": mission.discovered_city_id},
                    )
        return delivered

    def scout_frontier_trail(
        self, lead_id: str, world: WorldGraph, ledger: CausalLedger, day: int, immediate: bool = True, asynchronous: bool = False
    ) -> Tuple[bool, str, Optional[Any]]:
        """
        Hires local pathfinders and scouts at a border settlement.
        If immediate=True and not asynchronous: blazes trail instantly (legacy support).
        If immediate=False or asynchronous=True: dispatches an asynchronous ActiveScoutMission.
        """
        if asynchronous or not immediate:
            return self.dispatch_scout(lead_id, world, day)

        # Immediate (synchronous legacy path)
        if not self.current_city:
            return False, "You must be present in a settlement to scout uncharted leads.", None

        city = world.get_city(self.current_city)
        target_lead = None
        for lead in getattr(city, "uncharted_leads", []):
            if lead.lead_id == lead_id:
                target_lead = lead
                break

        if not target_lead:
            return False, f"No uncharted rumors matching lead '{lead_id}' in {city.name}.", None

        if target_lead.discovered:
            return False, f"The trail to {target_lead.rumored_name} has already been blazed!", None

        cost = target_lead.scout_cost
        if self.gold < cost:
            return False, f"Insufficient coin to hire scouts and provisions ({cost:.0f}g required).", None

        self.gold = round(self.gold - cost, 2)
        new_city, new_road = world.discover_frontier_city(city.city_id, lead_id, ledger, day)

        if self.knowledge and lead_id in self.knowledge.map_leads:
            del self.knowledge.map_leads[lead_id]
        self.update_city_prices_direct(new_city, day=day)
        self.unveil_local_network(new_city, world, day=day)
        if self.knowledge:
            self.knowledge.update_road_intel(new_road, day=day, source="Trail Guides (Pioneered)")

        self.known_market_data[new_city.city_id] = {
            "prices": {comm.value: new_city.current_prices[comm.value] for comm in Commodity},
            "last_updated_day": day,
            "source": "Trail Guides (Pioneered)",
        }

        summary = (
            f"Paid {cost:.0f}g to veteran pathfinders in {city.name}. Blazed a rough, perilous trail "
            f"({new_road.name}, {new_road.distance_days:.1f} days, danger {new_road.danger_level:.2f}) "
            f"into the wilderness, discovering {new_city.name} ({new_city.tier.value}, pop: {new_city.population})!"
        )
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="FRONTIER_SCOUTED",
            summary=summary,
            details={
                "lead_id": lead_id,
                "cost": cost,
                "new_city": new_city.city_id,
                "new_road": new_road.road_id,
            },
        )
        return True, summary, (new_city, new_road)

    def unveil_local_network(self, city: City, world: WorldGraph, day: int = 1) -> List[str]:
        """
        Automatic Network Unveiling:
        When discovering or arriving at any settlement, local cartographers, teamsters,
        and carters share route maps and knowledge of the regional network.
        Automatically unveils connected established highways (road_quality >= 0.50)
        and their destination sister cities in the regional trade cluster.
        Sister cities receive 7-day-old regional hearsay price beliefs and known civic traits.
        Outer wilderness leads (< 0.45 quality or unblazed leads) remain hidden as uncharted leads.
        """
        if not self.knowledge:
            return []

        unveiled_cities: List[str] = []
        visited = set()
        queue = [city]

        while queue:
            curr = queue.pop(0)
            if curr.city_id in visited:
                continue
            visited.add(curr.city_id)

            # Find all connected roads to curr
            connected_roads = [
                r for r in world.roads.values()
                if (r.city_a == curr.city_id or r.city_b == curr.city_id)
            ]

            for road in connected_roads:
                # Established highway check (road_quality >= 0.50)
                if road.road_quality >= 0.50:
                    self.knowledge.update_road_intel(road, day=day, source="Regional Highway Survey")

                    sister_id = road.city_b if road.city_a == curr.city_id else road.city_a
                    if sister_id not in world.cities:
                        continue
                    sister = world.get_city(sister_id)

                    was_known = sister_id in self.knowledge.map_nodes and self.knowledge.map_nodes[sister_id].discovered
                    if not was_known:
                        # Unveil the sister city
                        traits = [t.value if hasattr(t, "value") else str(t) for t in getattr(sister, "discovered_traits", [])]
                        reg_name = getattr(sister, "region_name", "") or getattr(curr, "region_name", "")
                        self.knowledge.map_nodes[sister_id] = MappedNode(
                            city_id=sister_id,
                            name=sister.name,
                            estimated_x=float(sister.x),
                            estimated_y=float(sister.y),
                            mapped_tier=sister.tier,
                            previous_mapped_tier=None,
                            last_mapped_day=day,
                            known_civic_traits=traits,
                            discovered=True,
                            region_name=reg_name,
                        )

                        # Populate 7-day-old regional hearsay price beliefs
                        if sister_id not in self.knowledge.believed_prices:
                            self.knowledge.believed_prices[sister_id] = {}
                        for comm in Commodity:
                            c_name = comm.value
                            actual_price = sister.current_prices.get(c_name, 10.0)
                            self.knowledge.believed_prices[sister_id][c_name] = PriceBelief(
                                commodity=c_name,
                                believed_price=round(actual_price, 2),
                                age_in_days=7,
                                credibility=0.6,
                                source="Regional Hearsay [7 days old]",
                            )

                        if sister_id not in self.known_market_data:
                            self.known_market_data[sister_id] = {
                                "prices": {comm.value: sister.current_prices.get(comm.value, 10.0) for comm in Commodity},
                                "last_updated_day": max(1, day - 7),
                                "source": "Regional Hearsay [7 days old]",
                                "known_customs_posture": sister.customs_posture.value if hasattr(sister, "customs_posture") else "Customary",
                                "customs_intel_day": max(1, day - 7),
                                "customs_intel_source": "Regional Carters Hearsay",
                            }

                        # Add outer leads from sister city to player's map_leads
                        for lead in getattr(sister, "uncharted_leads", []):
                            if not getattr(lead, "discovered", False) and lead.lead_id not in self.knowledge.map_leads:
                                self.knowledge.map_leads[lead.lead_id] = MappedLead(
                                    lead_id=lead.lead_id,
                                    origin_city_id=lead.origin_city_id,
                                    rumored_name=lead.rumored_name,
                                    target_biome=lead.target_biome,
                                    target_x=lead.target_x,
                                    target_y=lead.target_y,
                                    direction=lead.direction,
                                    scout_cost=lead.scout_cost,
                                    is_being_scouted=getattr(lead, "is_being_scouted", False),
                                )

                        reg_desc = f" ({reg_name})" if reg_name else ""
                        summary = (
                            f"At {curr.name}, local carters and cartographers shared route maps for {reg_name or 'the province'}. "
                            f"Added established highway '{road.name}' connecting to {sister.name} ({sister.tier.value}){reg_desc} "
                            f"with 7-day-old regional trade hearsay to the itinerary parchment!"
                        )
                        self.log_journey(
                            day=day,
                            location_id=curr.city_id,
                            action_type="REGIONAL_NETWORK_UNVEILED",
                            summary=summary,
                            details={
                                "gateway_city": curr.city_id,
                                "unveiled_city": sister_id,
                                "road_id": road.road_id,
                                "region_name": reg_name,
                            },
                        )
                        unveiled_cities.append(sister.name)
                        # Queue sister to discover further connected highways in this regional cluster
                        queue.append(sister)

        return unveiled_cities

    def repair_wagon(
        self, amount: float, max_cap: float, cost: float, days: int, location_id: str, day: int
    ) -> Tuple[bool, str]:
        """
        Repairs wagon condition at a wheelwright or village smith.
        """
        if self.gold < cost:
            return False, f"Insufficient coin for repairs ({cost:.1f}g needed, have {self.gold:.1f}g)."

        self.gold = round(self.gold - cost, 2)
        old_cond = self.wagon_condition
        self.wagon_condition = min(max_cap, round(self.wagon_condition + amount, 1))
        self.wheelwright_days_spent += days
        if self.wagon_condition >= 40.0:
            self.stranded_breakdown = None

        summary = (
            f"Wheelwright service in {location_id}: Restored wagon condition from {old_cond:.1f}% "
            f"to {self.wagon_condition:.1f}% (Duration: {days} days, Cost: {cost:.1f}g)."
        )
        self.log_journey(
            day=day,
            location_id=location_id,
            action_type="WAGON_REPAIRED",
            summary=summary,
            details={"cost": cost, "days": days, "old_condition": old_cond, "new_condition": self.wagon_condition},
        )
        return True, summary

    def install_wagon_upgrade(
        self, upgrade: str, cost: float, days: int, location_id: str, day: int
    ) -> Tuple[bool, str]:
        """
        Installs a specialized craft upgrade on the trade wagon.
        """
        if upgrade in self.wagon_upgrades:
            return False, f"Upgrade '{upgrade}' is already installed on your wagon."

        if self.gold < cost:
            return False, f"Insufficient coin for upgrade ({cost:.1f}g needed, have {self.gold:.1f}g)."

        self.gold = round(self.gold - cost, 2)
        self.wagon_upgrades.add(upgrade)
        self.wheelwright_days_spent += days

        summary = (
            f"Wheelwright craftsman installed [{upgrade}] in {location_id} "
            f"(Duration: {days} days, Cost: {cost:.1f}g)."
        )
        self.log_journey(
            day=day,
            location_id=location_id,
            action_type="WAGON_UPGRADED",
            summary=summary,
            details={"upgrade": upgrade, "cost": cost, "days": days},
        )
        return True, summary

    def jury_rig_wagon_wilderness(
        self, day: int, world: WorldGraph, ledger: CausalLedger
    ) -> Tuple[bool, str]:
        """
        Wilderness Jury-Rig: Caravan hews green saplings and binds cracked axles with hemp rope.
        Caps condition at 40% and clears stranded breakdown.
        """
        loc = self.current_road or "wilderness_trail"
        self.wagon_condition = min(40.0, max(25.0, round(self.wagon_condition + 20.0, 1)))
        self.stranded_breakdown = None

        summary = (
            f"Wilderness Jury-Rig on {loc}: Spent days hewing green timber to splice the cracked axle. "
            f"Wagon condition temporarily stabilized at {self.wagon_condition:.1f}%."
        )
        self.log_journey(
            day=day,
            location_id=loc,
            action_type="WILDERNESS_JURY_RIG",
            summary=summary,
            details={"condition": self.wagon_condition, "location": loc},
        )
        return True, summary

    def jettison_cargo_breakdown(
        self, day: int, world: WorldGraph, ledger: CausalLedger
    ) -> Tuple[bool, str]:
        """
        Jettisons 30% of heavy cargo by the roadside to lighten axle load and limp into settlement.
        """
        loc = self.current_road or "wilderness_trail"
        jettisoned: Dict[str, float] = {}

        for comm, qty in list(self.inventory.items()):
            if qty > 0.0:
                dump_qty = round(qty * 0.30, 1)
                if dump_qty > 0:
                    self.inventory[comm] = round(qty - dump_qty, 1)
                    jettisoned[comm] = dump_qty

        self.wagon_condition = max(15.0, self.wagon_condition)
        self.stranded_breakdown = None

        summary = (
            f"Emergency Cargo Jettison on {loc}: Dumped 30% of cargo {jettisoned} onto roadside gravel "
            f"to relieve strained wheel hubs. Limping forward on three wheels (Condition: {self.wagon_condition:.1f}%)."
        )
        self.log_journey(
            day=day,
            location_id=loc,
            action_type="CARGO_JETTISONED",
            summary=summary,
            details={"jettisoned": jettisoned, "location": loc},
        )
        return True, summary

    def shore_leave_layover(
        self, day: int, location_id: str
    ) -> Tuple[bool, str, Optional[str]]:
        """
        Tavern Shore-Leave: Boosts all hired mercenaries' morale by +10 and reveals 1 hidden mercenary trait.
        """
        cost = 5.0
        if self.gold < cost:
            return False, f"Insufficient coin for tavern shore-leave ({cost:.1f}g needed).", None

        self.gold = round(self.gold - cost, 2)
        for m in self.mercenaries:
            m.morale = min(100, m.morale + 10)

        # Uncover 1 hidden trait of a mercenary
        revealed_info = None
        for merc in self.mercenaries:
            hidden = [t for t in merc.traits if t not in merc.discovered_traits]
            if hidden:
                chosen_trait = hidden[0]
                obs_text = self._generate_trait_observation(merc, chosen_trait, day)
                merc.reveal_trait(chosen_trait, f"Day {day}: Tavern shore-leave conversation in {location_id}")
                revealed_info = f"[{merc.name}] {obs_text} (Discovered: {chosen_trait})"
                self.log_journey(
                    day=day,
                    location_id=location_id,
                    action_type="MERCENARY_TRAIT_REVEALED",
                    summary=revealed_info,
                    details={"merc_id": merc.merc_id, "merc_name": merc.name, "trait": chosen_trait},
                )
                break

        summary = f"Paid {cost:.0f}g for tavern shore-leave in {location_id}. Retinue morale boosted (+10)."
        if revealed_info:
            summary += f" Over shared tankards, uncovered: {revealed_info}"

        return True, summary, revealed_info

    def archive_forensics_layover(
        self, day: int, location_id: str, world: WorldGraph, ledger: CausalLedger
    ) -> Tuple[bool, str, Optional[CausalEvent]]:
        """
        Deep Archive / Market Forensics layover action: uncovers upstream causal mystery links in the city.
        """
        success, sum_text, events = self.forensic_market_inquiry(
            tier=1, world=world, ledger=ledger, day=day
        )
        event = events[0] if events else None
        return success, sum_text, event

    def brokerage_hustle_layover(
        self, day: int, location_id: str, earnings: float = 20.0
    ) -> Tuple[bool, str]:
        """
        Local Brokerage Hustle: Earn a daily coin stipend helping local factors balance books.
        """
        self.gold = round(self.gold + earnings, 2)
        summary = (
            f"Assisted local counting-house factors in {location_id} with ledger reconciliation. "
            f"Earned +{earnings:.1f}g stipend."
        )
        self.log_journey(
            day=day,
            location_id=location_id,
            action_type="BROKERAGE_HUSTLE",
            summary=summary,
            details={"earnings": earnings},
        )
        return True, summary

    # -------------------------------------------------------------------------
    # Living Draft Animal Care (Livery Stable, Farrier & Horse-Fair)
    # -------------------------------------------------------------------------

    def livery_rest_animal(
        self,
        feed_tier: str,
        city: City,
        day: int,
        ledger: Optional[CausalLedger] = None,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """
        1-Day Livery Stable rest and feed:
          - STANDARD (3g): Straw & hay (+45% stamina, clears Footsore; Lame steps down to Footsore).
          - PRIME_OATS (10g): Prime oats & hot mash (+85% stamina, cures Footsore/Lame, +10% road speed buff for 2 days).
        """
        tier_key = (feed_tier or "STANDARD").upper()
        if tier_key == "PRIME_OATS":
            cost = 10.0
            gain = 85.0
            tier_label = "Prime Oats & Mash"
        else:
            tier_key = "STANDARD"
            cost = 3.0
            gain = 45.0
            tier_label = "Straw & Hay"

        if self.gold < cost:
            return False, f"Insufficient coin for {tier_label} ({cost:.1f}g needed, have {self.gold:.1f}g).", {}

        self.gold = round(self.gold - cost, 2)
        city.wealth = round(city.wealth + cost, 2)
        self.livery_days_spent += 1

        old_stamina = self.draft_animal.stamina
        old_health = self.draft_animal.health_status
        self.draft_animal.stamina = min(100.0, round(self.draft_animal.stamina + gain, 1))

        well_fed_msg = ""
        if tier_key == "PRIME_OATS":
            self.draft_animal.health_status = AnimalHealthStatus.SOUND
            self.draft_animal.well_fed_until_day = max(self.draft_animal.well_fed_until_day, day + 2)
            well_fed_msg = f" Granted 'Well-Fed' (+10% speed through Day {self.draft_animal.well_fed_until_day})."
        else:
            if old_health == AnimalHealthStatus.FOOTSORE:
                self.draft_animal.health_status = AnimalHealthStatus.SOUND
            elif old_health == AnimalHealthStatus.LAME:
                self.draft_animal.health_status = AnimalHealthStatus.FOOTSORE

        summary = (
            f"Livery Stable in {city.name} ({tier_label}, {cost:.1f}g): {self.draft_animal.name} rested in deep bedding. "
            f"Stamina {old_stamina:.0f}% -> {self.draft_animal.stamina:.0f}% ({self.draft_animal.health_status.value}).{well_fed_msg}"
        )
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="LIVERY_STABLE_CARE",
            summary=summary,
            details={
                "feed_tier": tier_key,
                "cost": cost,
                "stamina": self.draft_animal.stamina,
                "health_status": self.draft_animal.health_status.value,
                "well_fed_until_day": self.draft_animal.well_fed_until_day,
            },
        )
        return True, summary, {
            "feed_tier": tier_key,
            "cost": cost,
            "stamina": self.draft_animal.stamina,
            "health_status": self.draft_animal.health_status.value,
        }

    def farrier_shoe_animal(
        self,
        city: City,
        day: int,
        ledger: Optional[CausalLedger] = None,
    ) -> Tuple[bool, str]:
        """
        Farrier service: replaces worn/thrown iron shoes (8g for horses/mules, 4g hoof trim for oxen).
        """
        prof = self.draft_animal.get_profile()
        cost = float(prof.get("farrier_cost", 8.0))
        if self.gold < cost:
            return False, f"Insufficient coin for the Farrier ({cost:.1f}g needed, have {self.gold:.1f}g)."

        old_shoe = self.draft_animal.shoe_condition
        was_thrown = self.draft_animal.thrown_shoe
        self.gold = round(self.gold - cost, 2)
        city.wealth = round(city.wealth + cost, 2)
        self.draft_animal.shoe_condition = 100.0
        self.draft_animal.thrown_shoe = False

        service_name = "fitted fresh forged iron shoes" if prof["requires_shoeing"] else "trimmed and oiled cleft hooves"
        summary = (
            f"Farrier in {city.name} ({cost:.1f}g): {service_name} for {self.draft_animal.name} "
            f"(Shoe Condition {old_shoe:.0f}% -> 100%" + (", cleared thrown shoe" if was_thrown else "") + ")."
        )
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="FARRIER_RESHOED",
            summary=summary,
            details={"cost": cost, "old_shoe_condition": old_shoe, "was_thrown": was_thrown},
        )
        return True, summary

    def swap_draft_animal(
        self,
        new_type: DraftAnimalType,
        city: City,
        day: int,
        ledger: Optional[CausalLedger] = None,
        custom_name: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """
        Town/Metropolis Horse-Fair exchange: swaps current draft team for Cart-Horse,
        Heavy Ox-Team, or Mountain Mules, adjusting wagon capacity and logging DRAFT_TEAM_UPGRADED.
        """
        if city.tier not in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
            return False, f"Horse-Fairs capable of trading draft teams only operate in Towns and Metropolises."

        if self.active_livery_order:
            return False, f"Cannot swap {self.draft_animal.name} at the Horse-Fair while they are dropped off in Livery."

        if new_type == self.draft_animal.animal_type:
            return False, f"Your wagon is already pulled by {new_type.value}."

        old_type = self.draft_animal.animal_type
        old_name = self.draft_animal.name
        old_prof = DRAFT_ANIMAL_PROFILES[old_type.value]
        new_prof = DRAFT_ANIMAL_PROFILES[new_type.value]

        new_capacity = float(new_prof["capacity"])
        curr_wt = self.get_inventory_weight()
        if curr_wt > new_capacity + 0.01:
            return False, (
                f"Cannot hitch {new_type.value} ({new_capacity:.0f} stone limit) while carrying "
                f"{curr_wt:.1f} stone! Sell or lighten cargo first."
            )

        net_cost = max(15.0, round(float(new_prof["purchase_cost"]) - float(old_prof["trade_in_value"]), 1))
        if self.gold < net_cost:
            return False, (
                f"Insufficient coin at {city.name} Horse-Fair ({net_cost:.1f}g net needed after "
                f"{old_prof['trade_in_value']:.0f}g trade-in for {old_name})."
            )

        self.gold = round(self.gold - net_cost, 2)
        city.wealth = round(city.wealth + net_cost, 2)
        prior_milestones = list(self.draft_animal.milestones)
        chosen_name = custom_name or str(new_prof["default_name"])

        self.draft_animal = DraftAnimal(
            name=chosen_name,
            animal_type=new_type,
            stamina=100.0,
            shoe_condition=100.0,
            health_status=AnimalHealthStatus.SOUND,
            well_fed_until_day=0,
            thrown_shoe=False,
            days_driven=0,
            milestones=prior_milestones + [{
                "day": day,
                "type": "DRAFT_TEAM_UPGRADED",
                "from": old_type.value,
                "to": new_type.value,
                "city_id": city.city_id,
            }],
        )
        self.capacity = new_capacity

        summary = (
            f"DRAFT TEAM SWAPPED at {city.name} Horse-Fair ({net_cost:.1f}g net): Traded {old_name} "
            f"({old_type.value}) for {chosen_name} ({new_type.value}, Capacity: {new_capacity:.0f} stone, "
            f"Base Speed: {new_prof['speed_mult']:.2f}x)."
        )
        if ledger:
            ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="DRAFT_TEAM_UPGRADED",
                mechanical_delta={
                    "old_type": old_type.value,
                    "new_type": new_type.value,
                    "new_name": chosen_name,
                    "new_capacity": new_capacity,
                    "net_cost": net_cost,
                },
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[self.name, city.name, chosen_name],
            )
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="DRAFT_TEAM_UPGRADED",
            summary=summary,
            details={"old_type": old_type.value, "new_type": new_type.value, "net_cost": net_cost, "capacity": new_capacity},
        )
        return True, summary

    # -------------------------------------------------------------------------
    # Asynchronous City Work Orders & Parallel Layover Timers
    # -------------------------------------------------------------------------

    def has_departure_lock(self) -> Tuple[bool, List[str]]:
        """Returns (is_locked, human_readable_reasons) when horse or wagon is dropped off in town."""
        reasons: List[str] = []
        if getattr(self, "active_wagon_order", None):
            wo = self.active_wagon_order
            reasons.append(f"Wagon is in {wo['city_name']} Wheelwright's Yard ({wo['description']}, ready Day {wo['completion_day']})")
        if getattr(self, "active_livery_order", None):
            lo = self.active_livery_order
            reasons.append(f"{self.draft_animal.name} is stabled in {lo['city_name']} Livery ({lo['description']}, ready Day {lo['completion_day']})")
        return (len(reasons) > 0), reasons

    def start_wagon_order(
        self,
        order_type: str,
        city: City,
        day: int,
        cost: float,
        duration_days: int,
        target_condition: float = 100.0,
        repair_amount: float = 0.0,
        upgrade_name: Optional[str] = None,
        description: str = "",
    ) -> Tuple[bool, str]:
        """Drops wagon off at Wheelwright's Yard (0 instant days; ticks in parallel)."""
        if self.active_wagon_order:
            return False, f"Wagon already has an active work order ({self.active_wagon_order['description']}, ready Day {self.active_wagon_order['completion_day']})."
        if order_type == "UPGRADE" and upgrade_name and upgrade_name in self.wagon_upgrades:
            return False, f"Upgrade '{upgrade_name}' is already installed."
        cost = round(float(cost), 2)
        if self.gold < cost:
            return False, f"Insufficient coin for wheelwright drop-off ({cost:.1f}g needed, have {self.gold:.1f}g)."

        self.gold = round(self.gold - cost, 2)
        city.wealth = round(city.wealth + cost, 2)
        dur = max(1, int(duration_days))
        desc = description or (upgrade_name.replace("_", " ").title() if upgrade_name else order_type.title())

        self.active_wagon_order = {
            "city_id": city.city_id,
            "city_name": city.name,
            "order_type": order_type,
            "target_condition": float(target_condition),
            "repair_amount": float(repair_amount),
            "upgrade_name": upgrade_name,
            "cost_paid": cost,
            "start_day": day,
            "duration_days": dur,
            "completion_day": day + dur,
            "description": desc,
        }
        summary = (
            f"Dropped wagon off at {city.name}'s Wheelwright Yard for [{desc}] ({cost:.1f}g paid upfront). "
            f"Ready in {dur} day(s) on Day {day + dur}; free to pass time in town!"
        )
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="WAGON_DROPPED_OFF",
            summary=summary,
            details=dict(self.active_wagon_order),
        )
        return True, summary

    def start_livery_order(
        self,
        feed_type: str,
        city: City,
        day: int,
        duration_days: int = 1,
        include_farrier: bool = False,
    ) -> Tuple[bool, str]:
        """Drops draft animal off at Livery Stable / Farrier (0 instant days; ticks in parallel)."""
        if self.active_livery_order:
            return False, f"{self.draft_animal.name} is already stabled ({self.active_livery_order['description']}, ready Day {self.active_livery_order['completion_day']})."

        dur = max(1, int(duration_days))
        feed_key = (feed_type or "STANDARD").upper()
        prof = self.draft_animal.get_profile()
        farrier_cost = float(prof.get("farrier_cost", 8.0)) if include_farrier else 0.0

        if feed_key == "PRIME_OATS":
            feed_cost = 10.0 if dur == 1 else round(10.0 + 6.0 * (dur - 1), 1)
            gain = 85.0 * dur
            target_stamina = min(100.0, round(self.draft_animal.stamina + gain, 1))
            if dur >= 2:
                target_stamina = 100.0
            feed_label = "Prime Oats & Mash"
        else:
            feed_key = "STANDARD"
            feed_cost = round(3.0 * dur, 1)
            gain = 45.0 * dur
            target_stamina = min(100.0, round(self.draft_animal.stamina + gain, 1))
            feed_label = "Straw & Hay"

        total_cost = round(feed_cost + farrier_cost, 2)
        if self.gold < total_cost:
            return False, f"Insufficient coin for Livery drop-off ({total_cost:.1f}g needed, have {self.gold:.1f}g)."

        self.gold = round(self.gold - total_cost, 2)
        city.wealth = round(city.wealth + total_cost, 2)

        desc = f"{dur}d {feed_label}" + (" + Farrier Shoeing" if include_farrier else "")
        self.active_livery_order = {
            "city_id": city.city_id,
            "city_name": city.name,
            "feed_type": feed_key,
            "target_stamina": target_stamina,
            "shoe_repaired": bool(include_farrier),
            "grant_well_fed": (feed_key == "PRIME_OATS"),
            "cost_paid": total_cost,
            "start_day": day,
            "duration_days": dur,
            "completion_day": day + dur,
            "description": desc,
        }
        summary = (
            f"Stabled {self.draft_animal.name} at {city.name}'s Livery ({desc}, {total_cost:.1f}g paid upfront). "
            f"Ready in {dur} day(s) on Day {day + dur}."
        )
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="HORSE_DROPPED_OFF",
            summary=summary,
            details=dict(self.active_livery_order),
        )
        return True, summary

    def start_mill_order(
        self,
        city: City,
        quantity: float,
        day: int,
    ) -> Tuple[bool, str]:
        """Drops raw cargo off at a Watermill / Bloomery / Sawpit (0 instant days; ticks in parallel)."""
        if self.active_mill_order:
            return False, f"Mill order already in progress ({self.active_mill_order['description']}, ready Day {self.active_mill_order['completion_day']})."

        fac = getattr(city, "facility_type", RuralFacilityType.NONE)
        if fac == RuralFacilityType.NONE:
            return False, f"{city.name} has no processing facility."
        fac_key = fac.value if hasattr(fac, "value") else str(fac)
        recipe = PROCESSING_RECIPES.get(fac_key)
        if not recipe:
            return False, f"Unknown processing recipe for {fac_key}."

        qty = round(float(quantity), 2)
        if qty <= 0.0:
            return False, "Quantity must be positive."

        in_comm = recipe["input_commodity"]
        out_comm = recipe["output_commodity"]
        fuel_comm = recipe["fuel_commodity"]
        fuel_needed = round(qty * recipe["fuel_ratio"], 2) if fuel_comm else 0.0

        if self.inventory.get(in_comm, 0.0) < qty:
            return False, f"Insufficient {in_comm}: need {qty:.1f}, carry {self.inventory.get(in_comm, 0.0):.1f}."
        if fuel_comm and self.inventory.get(fuel_comm, 0.0) < fuel_needed:
            return False, f"Insufficient {fuel_comm} fuel: need {fuel_needed:.1f}, carry {self.inventory.get(fuel_comm, 0.0):.1f}."

        fee, is_urban_taxed = EconomyEngine.calculate_refining_fee(city)
        if self.gold < fee:
            return False, f"Insufficient coin for milling fee ({fee:.1f}g needed, have {self.gold:.1f}g)."

        dur = max(1, int(recipe.get("days_required", 1)))
        self.gold = round(self.gold - fee, 2)
        city.wealth = round(city.wealth + fee, 2)
        self.inventory[in_comm] = max(0.0, round(self.inventory[in_comm] - qty, 2))
        if fuel_comm and fuel_needed > 0:
            self.inventory[fuel_comm] = max(0.0, round(self.inventory[fuel_comm] - fuel_needed, 2))

        self.active_mill_order = {
            "city_id": city.city_id,
            "city_name": city.name,
            "facility_type": fac_key,
            "input_good": in_comm,
            "output_good": out_comm,
            "qty": qty,
            "fuel_good": fuel_comm,
            "fuel_used": fuel_needed,
            "cost_paid": fee,
            "is_urban_taxed": is_urban_taxed,
            "start_day": day,
            "duration_days": dur,
            "completion_day": day + dur,
            "description": f"{qty:.0f} {in_comm} -> {out_comm}",
        }
        summary = (
            f"Left {qty:.1f} {in_comm} at {city.name}'s {fac_key} ({fee:.1f}g paid). "
            f"{qty:.1f} {out_comm} will be ready on Day {day + dur}."
        )
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="MILL_BATCH_DROPPED_OFF",
            summary=summary,
            details=dict(self.active_mill_order),
        )
        return True, summary

    def pull_gear_out_early(self, day: int, ledger: Optional[CausalLedger] = None) -> Tuple[bool, str]:
        """
        Emergency override releasing active wagon/livery shop locks immediately,
        forfeiting unfinished repair/upgrade/stamina work.
        """
        locked, _ = self.has_departure_lock()
        if not locked:
            return False, "No active wagon or livery orders are holding your departure."

        notes: List[str] = []
        if self.active_wagon_order:
            wo = self.active_wagon_order
            elapsed = max(0, day - wo["start_day"])
            if wo["order_type"] != "UPGRADE" and elapsed > 0:
                frac = min(0.5, elapsed / max(1, wo["duration_days"]) * 0.5)
                partial = round(wo.get("repair_amount", 20.0) * frac, 1)
                if partial > 0:
                    self.wagon_condition = min(wo["target_condition"], round(self.wagon_condition + partial, 1))
                    if self.wagon_condition >= 40.0:
                        self.stranded_breakdown = None
            notes.append(f"pulled wagon early from {wo['city_name']} ({wo['description']} forfeited)")
            self.active_wagon_order = None

        if self.active_livery_order:
            lo = self.active_livery_order
            elapsed = max(0, day - lo["start_day"])
            if elapsed > 0:
                self.draft_animal.stamina = min(100.0, round(self.draft_animal.stamina + 20.0, 1))
            notes.append(f"unhitched {self.draft_animal.name} early from {lo['city_name']} Livery (remaining care forfeited)")
            self.active_livery_order = None

        summary = f"Emergency Departure Override on Day {day}: " + "; ".join(notes) + "."
        self.log_journey(
            day=day,
            location_id=self.current_city or "city",
            action_type="SHOP_ORDER_PULLED_EARLY",
            summary=summary,
            details={"notes": notes},
        )
        return True, summary

    def tick_city_work_orders(
        self,
        world: WorldGraph,
        ledger: Optional[CausalLedger],
        current_day: int,
    ) -> List[str]:
        """
        Advances and resolves asynchronous city shop/livery/mill orders in parallel.
        Returns completion alert messages for any orders that finished on or before `current_day`.
        """
        alerts: List[str] = []

        # 1. Wheelwright Wagon Order
        wo = getattr(self, "active_wagon_order", None)
        if wo and current_day >= wo["completion_day"]:
            cid = wo["city_id"]
            if wo["order_type"] == "UPGRADE" and wo.get("upgrade_name"):
                upg = wo["upgrade_name"]
                self.wagon_upgrades.add(upg)
                self.wheelwright_days_spent += wo["duration_days"]
                msg = f"Wheelwright Completed ({wo['city_name']}): Installed [{upg}] on your trade wagon!"
                act = "WAGON_UPGRADED"
            else:
                old_cond = self.wagon_condition
                cap = float(wo.get("target_condition", 100.0))
                amt = float(wo.get("repair_amount", 100.0))
                self.wagon_condition = min(cap, round(self.wagon_condition + amt, 1))
                if self.wagon_condition >= 40.0:
                    self.stranded_breakdown = None
                self.wheelwright_days_spent += wo["duration_days"]
                msg = (
                    f"Wheelwright Completed ({wo['city_name']}): {wo['description']} finished — "
                    f"Wagon Condition {old_cond:.1f}% -> {self.wagon_condition:.1f}%!"
                )
                act = "WAGON_REPAIRED"
            self.log_journey(day=current_day, location_id=cid, action_type=act, summary=msg, details=dict(wo))
            alerts.append(msg)
            self.active_wagon_order = None

        # 2. Livery Stable & Farrier Order
        lo = getattr(self, "active_livery_order", None)
        if lo and current_day >= lo["completion_day"]:
            cid = lo["city_id"]
            old_stam = self.draft_animal.stamina
            self.draft_animal.stamina = max(self.draft_animal.stamina, min(100.0, float(lo["target_stamina"])))
            if lo.get("grant_well_fed"):
                self.draft_animal.health_status = AnimalHealthStatus.SOUND
                self.draft_animal.well_fed_until_day = max(self.draft_animal.well_fed_until_day, current_day + 2)
            else:
                if self.draft_animal.health_status == AnimalHealthStatus.FOOTSORE:
                    self.draft_animal.health_status = AnimalHealthStatus.SOUND
                elif self.draft_animal.health_status == AnimalHealthStatus.LAME and lo["duration_days"] >= 2:
                    self.draft_animal.health_status = AnimalHealthStatus.SOUND
            if lo.get("shoe_repaired"):
                self.draft_animal.shoe_condition = 100.0
                self.draft_animal.thrown_shoe = False
            self.livery_days_spent += lo["duration_days"]
            msg = (
                f"Livery Completed ({lo['city_name']}): {self.draft_animal.name} rested & fed ({lo['description']}). "
                f"Stamina {old_stam:.0f}% -> {self.draft_animal.stamina:.0f}%, Shoes {self.draft_animal.shoe_condition:.0f}%!"
            )
            self.log_journey(day=current_day, location_id=cid, action_type="LIVERY_STABLE_CARE", summary=msg, details=dict(lo))
            alerts.append(msg)
            self.active_livery_order = None

        # 3. Rural Processing Mill / Bloomery / Sawpit Order
        mo = getattr(self, "active_mill_order", None)
        if mo and current_day >= mo["completion_day"]:
            cid = mo["city_id"]
            out_comm = mo["output_good"]
            qty = float(mo["qty"])
            self.inventory[out_comm] = round(self.inventory.get(out_comm, 0.0) + qty, 2)
            msg = (
                f"Mill Completed ({mo['city_name']}): Refined {qty:.1f} {out_comm} loaded onto your wagon!"
            )
            self.log_journey(day=current_day, location_id=cid, action_type="CARGO_REFINED", summary=msg, details=dict(mo))
            alerts.append(msg)
            self.active_mill_order = None

        return alerts

    # -------------------------------------------------------------------------
    # Merchant Guilds, Counting-House Banking, Credit, & Tallage
    # -------------------------------------------------------------------------

    def get_guild_standing(self, guild_id: str) -> GuildStanding:
        """
        Returns player's standing with the given guild (0=Outsider, 1=Associate, 2=Senior).
        """
        return self.guild_standing.get(guild_id, GuildStanding.OUTSIDER)

    def deposit_guild_bank(self, guild: MerchantGuild, amount: float, day: int = 1) -> Tuple[bool, str]:
        """
        Deposits gold into the safe counting-house ledger (immune to road theft).
        """
        from .guilds import deposit_guild_bank
        return deposit_guild_bank(self, guild, amount, day)

    def withdraw_guild_bank(self, guild: MerchantGuild, amount: float, current_city_id: str, day: int = 1) -> Tuple[bool, str]:
        """
        Withdraws gold from counting-house. Charges 2% inter-branch fee outside HQ.
        """
        from .guilds import withdraw_guild_bank
        return withdraw_guild_bank(self, guild, amount, current_city_id, day)

    def take_promissory_loan(
        self, guild: MerchantGuild, amount: float, world: WorldGraph, ledger: CausalLedger, day: int = 1
    ) -> Tuple[bool, str, Optional[PromissoryLoan]]:
        """
        Takes out a 12-day commercial promissory margin loan.
        """
        from .guilds import issue_promissory_loan
        return issue_promissory_loan(self, guild, amount, day, world, ledger)

    def repay_promissory_loan(
        self, guild: MerchantGuild, ledger: CausalLedger, day: int = 1
    ) -> Tuple[bool, str]:
        """
        Repays active promissory loan in full.
        """
        from .guilds import repay_promissory_loan
        return repay_promissory_loan(self, guild, ledger, day)

    def check_loan_default(
        self, world: WorldGraph, ledger: CausalLedger, day: int
    ) -> Tuple[bool, str]:
        """
        Checks if active promissory loan is overdue. If so, triggers PLAYER_LOAN_DEFAULT.
        """
        if self.active_loan and day > self.active_loan.due_day and self.active_loan.status == "ACTIVE":
            from .guilds import process_loan_default
            guild = world.get_guild(self.active_loan.guild_id)
            if guild:
                success, summary, _ = process_loan_default(self, guild, world, ledger, day)
                return True, summary
        return False, ""

    def inspect_courier_board(
        self, guild: MerchantGuild, world: WorldGraph, day: int = 1
    ) -> Tuple[bool, str]:
        """
        Reads Fast-Rider courier dispatch board.
        Updates market price and road intelligence across all guild branches to 2-days old.
        """
        standing = self.get_guild_standing(guild.guild_id)
        cost = 0.0 if standing >= GuildStanding.ASSOCIATE_FACTOR else 8.0
        if cost > 0 and self.gold < cost:
            return False, f"Reading the Fast-Rider dispatch as an outsider requires an 8.0g fee (held: {self.gold:.1f}g)."

        if cost > 0:
            self.gold = max(0.0, round(self.gold - cost, 2))

        branch_cities = [guild.headquarters_city_id] + list(guild.branch_city_ids)
        courier_age = 2
        source_tag = f"Fast-Rider Courier ({guild.name})"

        for cid in branch_cities:
            city = world.get_city(cid)
            if not city:
                continue
            self.known_market_data[cid] = {
                "prices": {comm.value: city.current_prices[comm.value] for comm in Commodity},
                "last_updated_day": max(1, day - courier_age),
                "source": source_tag,
                "known_customs_posture": city.customs_posture.value if hasattr(city, "customs_posture") else "Customary",
                "customs_intel_day": max(1, day - courier_age),
                "customs_intel_source": source_tag,
            }
            if self.knowledge:
                if cid not in self.knowledge.believed_prices:
                    self.knowledge.believed_prices[cid] = {}
                for comm in Commodity:
                    c_name = comm.value
                    self.knowledge.believed_prices[cid][c_name] = PriceBelief(
                        commodity=c_name,
                        believed_price=city.current_prices[c_name],
                        age_in_days=courier_age,
                        credibility=0.95,
                        source=source_tag,
                    )

        for r in world.roads.values():
            if r.city_a in branch_cities or r.city_b in branch_cities:
                if self.knowledge:
                    self.knowledge.known_road_status[r.road_id] = {
                        "road_id": r.road_id,
                        "name": r.name,
                        "terrain": r.terrain_type.value if hasattr(r.terrain_type, "value") else str(r.terrain_type),
                        "crossing_type": r.crossing_type.value if hasattr(r.crossing_type, "value") else str(r.crossing_type),
                        "believed_quality": r.road_quality,
                        "believed_bridge_status": r.bridge_status.value if hasattr(r.bridge_status, "value") else str(r.bridge_status),
                        "believed_pontage_rate": r.pontage_toll_base,
                        "intel_age_days": courier_age,
                        "intel_source": source_tag,
                    }

        loc = self.current_city or "unknown"
        self.log_journey(
            day=day,
            location_id=loc,
            action_type="COURIER_DISPATCH_READ",
            summary=f"Inspected Fast-Rider courier dispatches at {guild.name}. Refreshed price and road status across {len(branch_cities)} branches to 2-day-old intelligence.",
            details={"guild": guild.name, "cities_updated": branch_cities, "fee_paid": cost},
        )
        return True, f"Courier dispatches reviewed! Intelligence refreshed across {len(branch_cities)} guild branch cities to 2-day-old status."

    def accept_guild_contract(
        self, contract: GuildContract, day: int = 1
    ) -> Tuple[bool, str]:
        """
        Accepts a commercial delivery contract from a merchant guild.
        """
        if any(c.contract_id == contract.contract_id for c in self.guild_contracts):
            return False, "You have already accepted this contract!"

        self.guild_contracts.append(contract)
        loc = self.current_city or "unknown"
        self.log_journey(
            day=day,
            location_id=loc,
            action_type="CONTRACT_ACCEPTED",
            summary=(
                f"Accepted commercial delivery contract #{contract.contract_id}: "
                f"Deliver {contract.quantity:.0f} {contract.commodity} to {contract.target_city_id} "
                f"by Day {contract.deadline_day} for +{int(contract.bonus_multiplier*100)}% guild bonus."
            ),
            details=contract.to_dict(),
        )
        return True, f"Accepted contract: Deliver {contract.quantity:.0f} {contract.commodity} to {contract.target_city_id} by Day {contract.deadline_day}."

    def complete_guild_contract(
        self, contract: GuildContract, world: WorldGraph, ledger: CausalLedger, day: int = 1
    ) -> Tuple[bool, str]:
        """
        Fulfills a delivery contract in the destination city.
        Awards spot market price + 20% bonus and +1 guild standing point.
        """
        if contract not in self.guild_contracts or contract.completed:
            return False, "Contract is not active or already fulfilled."

        if not self.current_city or self.current_city != contract.target_city_id:
            return False, f"Contract cargo must be delivered to {contract.target_city_id}."

        if day > contract.deadline_day:
            return False, f"Contract deadline expired on Day {contract.deadline_day}!"

        owned = self.inventory.get(contract.commodity, 0.0)
        if owned < contract.quantity:
            return False, f"Insufficient cargo! Requires {contract.quantity:.0f} {contract.commodity}, but you hold only {owned:.0f}."

        city = world.get_city(self.current_city)
        spot_price = city.current_prices.get(contract.commodity, 20.0)
        base_val = contract.quantity * spot_price
        bonus_val = base_val * contract.bonus_multiplier
        total_payout = round(base_val + bonus_val, 2)

        # Remove goods and pay gold
        self.inventory[contract.commodity] = round(self.inventory[contract.commodity] - contract.quantity, 2)
        self.gold = round(self.gold + total_payout, 2)
        contract.completed = True

        # Increment guild standing
        current_standing = self.get_guild_standing(contract.guild_id)
        if current_standing < GuildStanding.SENIOR_SYNDIC:
            self.guild_standing[contract.guild_id] = GuildStanding(current_standing + 1)

        guild = world.get_guild(contract.guild_id)
        guild_name = guild.name if guild else contract.guild_id

        if ledger:
            ledger.record_event(
                day=day,
                parent_event_id=None,
                location_id=self.current_city,
                event_type="GUILD_CONTRACT_COMPLETED",
                mechanical_delta={
                    "contract_id": contract.contract_id,
                    "commodity": contract.commodity,
                    "quantity": contract.quantity,
                    "payout": total_payout,
                    "standing_reward": contract.standing_reward,
                },
                truth_summary=(
                    f"{self.name} fulfilled supply contract #{contract.contract_id} for {guild_name}, "
                    f"delivering {contract.quantity:.0f} {contract.commodity} to {city.name} for {total_payout:.1f}g (+20% bonus)."
                ),
                discovered_by_player=True,
                actors_involved=[self.name, guild_name],
            )

        summary_msg = (
            f"Fulfilled delivery contract #{contract.contract_id} for {guild_name}! "
            f"Delivered {contract.quantity:.0f} {contract.commodity} for {total_payout:.1f}g (+20% bonus). Standing elevated!"
        )
        self.log_journey(
            day=day,
            location_id=self.current_city,
            action_type="CONTRACT_COMPLETED",
            summary=summary_msg,
            details={"contract_id": contract.contract_id, "payout": total_payout, "guild": guild_name},
        )
        return True, summary_msg

    def conduct_tallage_audit(
        self, world: WorldGraph, ledger: CausalLedger, declaration_type: str, day: int = 30, rng: Optional[random.Random] = None
    ) -> Dict[str, Any]:
        """
        Executes Day-30 Counting-House Tallage & Net Worth Tithe.
        """
        from .guilds import conduct_tallage_assessment
        return conduct_tallage_assessment(self, world, ledger, declaration_type, day=day, rng=rng)

    # -------------------------------------------------------------------------
    # Realms, Salvus Conductus Visas, Guild Surety, & Realm Network Unveiling
    # -------------------------------------------------------------------------

    def get_realm_standing(self, realm_id: str) -> int:
        return self.realm_standing.get(realm_id, 0)

    def purchase_salvus_conductus(
        self,
        realm_id: str,
        world: WorldGraph,
        ledger: Optional[CausalLedger],
        day: int,
    ) -> Tuple[bool, str, Optional[SalvusConductus]]:
        """
        Purchases a 25-day Realm Visa / Safe-Conduct Pass (Salvus Conductus)
        at a Metropolis Chancery, Guildhall, or Border Warden's Office.
        Requires non-hostile standing in target realm. Border Warden charges a +15% frontier fee.
        """
        if not self.current_city:
            return False, "You must be at a Metropolis Chancery, Guildhall, or Border Warden's Office.", None

        curr_city = world.get_city(self.current_city)
        has_guild = bool(world.get_guilds_in_city(curr_city.city_id))
        eligible_office = (
            curr_city.tier in (SettlementTier.METROPOLIS, SettlementTier.BORDER_GATE)
            or has_guild
        )
        if not eligible_office:
            return False, "Safe-Conduct Passes (Salvus Conductus) are only issued at a Metropolis Chancery, Guildhall, or Border Warden's Office.", None

        target_realm = world.get_realm(realm_id) if hasattr(world, "get_realm") else None
        if not target_realm:
            return False, f"Unknown realm '{realm_id}'.", None

        if self.get_realm_standing(realm_id) < 0:
            return False, f"Chancery clerks refused your petition: your caravan is marked HOSTILE in {target_realm.name}!", None

        base_cost = max(15.0, target_realm.entry_visa_cost)
        is_border_office = (curr_city.tier == SettlementTier.BORDER_GATE)
        cost = round(base_cost * 1.15, 1) if is_border_office else round(base_cost, 1)

        if self.gold < cost:
            return False, f"Insufficient coin for a 25-day Salvus Conductus ({cost:.1f}g required, have {self.gold:.1f}g).", None

        self.gold = round(self.gold - cost, 2)
        curr_city.wealth = round(curr_city.wealth + cost, 2)

        duration = target_realm.visa_duration_days or 25
        visa = SalvusConductus(
            realm_id=target_realm.realm_id,
            realm_name=target_realm.name,
            issued_day=day,
            expiry_day=day + duration,
            issuer_location_id=curr_city.city_id,
            fee_paid=cost,
        )
        self.realm_visas[target_realm.realm_id] = visa

        office_label = "Border Warden's Office" if is_border_office else ("Metropolis Chancery" if curr_city.tier == SettlementTier.METROPOLIS else "Guildhall Chancery")
        summary = (
            f"Purchased a {duration}-day Salvus Conductus (Realm Visa) for {target_realm.name} "
            f"at {curr_city.name}'s {office_label} for {cost:.1f}g (Valid through Day {visa.expiry_day})."
        )
        if ledger:
            ledger.record_event(
                day=day,
                location_id=curr_city.city_id,
                event_type="SALVUS_CONDUCTUS_ISSUED",
                mechanical_delta={
                    "realm_id": target_realm.realm_id,
                    "realm_name": target_realm.name,
                    "cost": cost,
                    "expiry_day": visa.expiry_day,
                },
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[self.name, office_label],
            )
        self.log_journey(
            day=day,
            location_id=curr_city.city_id,
            action_type="SALVUS_CONDUCTUS_ISSUED",
            summary=summary,
            details=visa.to_dict(),
        )
        return True, summary, visa

    def obtain_guild_surety_letter(self, guild_id: str, day: int) -> Tuple[bool, str]:
        """
        Obtains a Guild Letter of Surety (requires GuildStanding >= 1 and clean debt record)
        for passing Strict Chancery or Xenophobic border checkpoints without posting a cash bond.
        """
        standing = self.get_guild_standing(guild_id)
        if standing < GuildStanding.ASSOCIATE_FACTOR:
            return False, "Only Associate Factors or Senior Syndics (Standing >= 1) may request a Guild Letter of Surety."
        if self.is_defaulted_debtor.get(guild_id, False):
            return False, "The guild refuses to vouch for a defaulted debtor."

        self.guild_surety_letters.add(guild_id)
        summary = f"Obtained a wax-sealed Guild Letter of Surety from {guild_id} (exempts caravan from foreign border cash bonds)."
        self.log_journey(
            day=day,
            location_id=self.current_city or "guildhall",
            action_type="GUILD_SURETY_ISSUED",
            summary=summary,
            details={"guild_id": guild_id},
        )
        return True, summary

    def unveil_realm_network(
        self, realm: Realm, gate_city: City, world: WorldGraph, day: int = 1
    ) -> List[str]:
        """
        Unveils an entire newly crossed Foreign Realm's main towns, royal highways,
        outer border gates, and distant foreign territory veils onto PlayerKnowledge.
        """
        if not self.knowledge:
            return []

        unveiled_names: List[str] = []

        # Mark border gate crossed & lift veil on this realm
        if gate_city.city_id in self.knowledge.map_nodes:
            self.knowledge.map_nodes[gate_city.city_id].border_crossed = True
            self.knowledge.map_nodes[gate_city.city_id].border_to_realm_name = realm.name
        if realm.realm_id in self.knowledge.map_foreign_realms:
            self.knowledge.map_foreign_realms[realm.realm_id]["crossed"] = True
            self.knowledge.map_foreign_realms[realm.realm_id]["intel_discovered"] = True
            self.knowledge.map_foreign_realms[realm.realm_id]["realm_name"] = realm.name

        # Collect all realm towns + realm's outer border gates
        realm_node_ids = list(realm.city_ids) + [
            gid for gid in realm.border_gate_ids if gid != gate_city.city_id
        ]

        for cid in realm_node_ids:
            if cid not in world.cities:
                continue
            city = world.get_city(cid)
            was_known = cid in self.knowledge.map_nodes and self.knowledge.map_nodes[cid].discovered
            if not was_known:
                self.knowledge.map_nodes[cid] = self.knowledge._build_mapped_node(city, day=day, world=world)
                self.knowledge._register_gate_foreign_realm(city, world)

                # Populate 7-day-old hearsay prices for the foreign country's main markets
                self.knowledge.believed_prices[cid] = {
                    comm.value: PriceBelief(
                        commodity=comm.value,
                        believed_price=round(city.current_prices.get(comm.value, 15.0), 2),
                        age_in_days=7,
                        credibility=0.6,
                        source=f"{realm.name} Royal Waybill [7d old]",
                    )
                    for comm in Commodity
                }
                self.known_market_data[cid] = {
                    "prices": {comm.value: city.current_prices.get(comm.value, 15.0) for comm in Commodity},
                    "last_updated_day": max(1, day - 7),
                    "source": f"{realm.name} Royal Waybill [7d old]",
                    "known_customs_posture": city.customs_posture.value if hasattr(city, "customs_posture") else "Customary",
                    "customs_intel_day": max(1, day - 7),
                    "customs_intel_source": "Border Chancery Dispatch",
                }
                for lead in getattr(city, "uncharted_leads", []):
                    if not lead.discovered and lead.lead_id not in self.knowledge.map_leads:
                        self.knowledge.map_leads[lead.lead_id] = MappedLead(
                            lead_id=lead.lead_id,
                            origin_city_id=lead.origin_city_id,
                            rumored_name=lead.rumored_name,
                            target_biome=lead.target_biome,
                            target_x=lead.target_x,
                            target_y=lead.target_y,
                            direction=lead.direction,
                            scout_cost=lead.scout_cost,
                            is_being_scouted=lead.is_being_scouted,
                            is_rural_satellite=lead.is_rural_satellite,
                            rumored_facility=lead.rumored_facility,
                        )
                unveiled_names.append(city.name)

        # Unveil all royal highways connecting the border gate and the realm's towns/outer gates
        node_set = set(realm_node_ids) | {gate_city.city_id}
        for road in world.roads.values():
            if road.city_a in node_set and road.city_b in node_set:
                self.knowledge.update_road_intel(road, day=day, source=f"{realm.name} Royal Road Map")

        return unveiled_names

    # -------------------------------------------------------------------------
    # Rural Processing Facilities (Watermill, Charcoal Bloomery, Sawpit)
    # -------------------------------------------------------------------------

    def refine_cargo_at_facility(
        self,
        city: City,
        quantity: float,
        world: WorldGraph,
        ledger: Optional[CausalLedger],
        day: int,
        engine: Optional[Any] = None,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Refines bulky raw commodities into lighter, higher-value trade goods at a
        rural processing facility (1 day, small 3g-8g fee; 3x municipal mill tax in a METROPOLIS).
        - WATERMILL: Grain -> Fine Flour (-25% weight, ~1.6x urban value)
        - CHARCOAL_BLOOMERY: Iron Ore + 0.2*Timber -> Wrought Iron Bars (-35% weight)
        - SAWPIT: Timber -> Seasoned Planks (-20% weight)
        """
        fac = getattr(city, "facility_type", RuralFacilityType.NONE)
        if fac == RuralFacilityType.NONE:
            return False, f"{city.name} has no processing mill or bloomery facility.", {}

        fac_key = fac.value if hasattr(fac, "value") else str(fac)
        recipe = PROCESSING_RECIPES.get(fac_key)
        if not recipe:
            return False, f"Unknown processing facility '{fac_key}'.", {}

        qty = round(float(quantity), 2)
        if qty <= 0.0:
            return False, "Quantity to refine must be positive.", {}

        in_comm = recipe["input_commodity"]
        out_comm = recipe["output_commodity"]
        fuel_comm = recipe["fuel_commodity"]
        fuel_needed = round(qty * recipe["fuel_ratio"], 2) if fuel_comm else 0.0

        owned_in = self.inventory.get(in_comm, 0.0)
        if owned_in < qty:
            return False, f"Insufficient {in_comm}: need {qty:.1f}, carry only {owned_in:.1f}.", {}

        if fuel_comm and self.inventory.get(fuel_comm, 0.0) < fuel_needed:
            return False, f"Insufficient {fuel_comm} fuel for bloomery: need {fuel_needed:.1f}, carry only {self.inventory.get(fuel_comm, 0.0):.1f}.", {}

        fee, is_urban_taxed = EconomyEngine.calculate_refining_fee(city)
        if self.gold < fee:
            return False, f"Insufficient gold for milling fee ({fee:.1f}g required, have {self.gold:.1f}g).", {}

        weight_before = self.get_inventory_weight()

        # Deduct fee, raw input, and optional fuel; add refined output
        self.gold = round(self.gold - fee, 2)
        city.wealth = round(city.wealth + fee, 2)
        self.inventory[in_comm] = max(0.0, round(self.inventory[in_comm] - qty, 2))
        if fuel_comm and fuel_needed > 0:
            self.inventory[fuel_comm] = max(0.0, round(self.inventory[fuel_comm] - fuel_needed, 2))
        self.inventory[out_comm] = round(self.inventory.get(out_comm, 0.0) + qty, 2)

        weight_after = self.get_inventory_weight()
        weight_saved = round(weight_before - weight_after, 2)

        # Advance 1 simulation day if engine provided (CLI flow)
        days_spent = recipe.get("days_required", 1)
        if engine is not None:
            for _ in range(days_spent):
                engine.step_one_day(skip_crisis_check=True)

        tax_note = " (includes 3x Metropolis guild milling tax!)" if is_urban_taxed else " (low rural toll)"
        fuel_note = f" + {fuel_needed:.1f} {fuel_comm} fuel" if fuel_comm else ""
        summary = (
            f"Refined {qty:.1f} {in_comm}{fuel_note} into {qty:.1f} {out_comm} at {city.name}'s {fac_key} "
            f"for {fee:.1f}g{tax_note} ({days_spent} day). Wagon load reduced from {weight_before:.1f} to {weight_after:.1f} stone (-{weight_saved:.1f} stone)!"
        )
        details = {
            "facility_type": fac_key,
            "input_commodity": in_comm,
            "fuel_commodity": fuel_comm,
            "fuel_used": fuel_needed,
            "output_commodity": out_comm,
            "quantity": qty,
            "fee_paid": fee,
            "is_urban_taxed": is_urban_taxed,
            "days_spent": days_spent,
            "weight_before": weight_before,
            "weight_after": weight_after,
            "weight_saved": weight_saved,
        }
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="CARGO_REFINED",
            summary=summary,
            details=details,
        )
        return True, summary, details

    # -------------------------------------------------------------------------
    # Municipal Tax-Farming Auctions (15-Day Speculative Leases in TOWNs)
    # -------------------------------------------------------------------------

    @staticmethod
    def get_town_tax_farm_offer(city: City, day: int) -> Optional[Dict[str, Any]]:
        """
        Generates a 15-Day Municipal Tax-Farm Auction offer available in TOWNs.
        """
        if city.tier != SettlementTier.TOWN:
            return None
        titles = [
            f"The {city.name} Butcher's River-Tax",
            f"The {city.name} Rural Market Toll",
            f"The {city.name} Grain-Weighing Excise",
            f"The {city.name} Timber-Wharf Stallage",
        ]
        idx = abs(hash(city.city_id) + (day // 15)) % len(titles)
        baseline_daily = (city.population / 100.0) * (0.65 + (city.prosperity / 100.0) * 0.70)
        reserve_bid = max(90.0, round(baseline_daily * 15.0 * 0.90, 1))
        return {
            "city_id": city.city_id,
            "city_name": city.name,
            "tax_title": titles[idx],
            "duration_days": 15,
            "reserve_bid": reserve_bid,
            "est_daily_yield": round(baseline_daily, 2),
            "est_15d_yield": round(baseline_daily * 15.0, 1),
        }

    def acquire_tax_farm_lease(
        self,
        city: City,
        bid_amount: float,
        tax_title: str,
        world: WorldGraph,
        ledger: Optional[CausalLedger],
        day: int,
    ) -> Tuple[bool, str, Optional[TaxFarmLease]]:
        """
        Wins a 15-day Municipal Tax-Farm Lease in a TOWN.
        Pays the upfront lump sum directly into city.wealth.
        """
        if city.tier != SettlementTier.TOWN:
            return False, "Municipal Tax-Farming auctions are only held in chartered TOWNs.", None

        if any(l.city_id == city.city_id and l.status == "ACTIVE" for l in self.active_tax_leases):
            return False, f"You already hold an active Municipal Tax-Farm Lease in {city.name}.", None

        offer = self.get_town_tax_farm_offer(city, day)
        reserve = offer["reserve_bid"] if offer else 100.0
        bid = round(float(bid_amount), 2)
        if bid < reserve:
            return False, f"Bid rejected by town bailiffs: minimum reserve bid is {reserve:.1f}g.", None
        if self.gold < bid:
            return False, f"Insufficient purse coin ({self.gold:.1f}g) to cover upfront lump sum ({bid:.1f}g).", None

        self.gold = round(self.gold - bid, 2)
        city.wealth = round(city.wealth + bid, 2)

        lease = TaxFarmLease(
            lease_id=f"taxfarm_{city.city_id}_{day:02d}",
            city_id=city.city_id,
            city_name=city.name,
            tax_title=tax_title,
            upfront_bid=bid,
            start_day=day,
            expiry_day=day + 15,
        )
        self.active_tax_leases.append(lease)

        summary = (
            f"Won 15-Day Municipal Tax-Farm Lease '{tax_title}' in {city.name}! "
            f"Paid {bid:.1f}g upfront into {city.name}'s treasury; collecting daily proceeds through Day {lease.expiry_day}."
        )
        if ledger:
            ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="TAX_FARM_LEASE_ACQUIRED",
                mechanical_delta={
                    "city_id": city.city_id,
                    "tax_title": tax_title,
                    "upfront_bid": bid,
                    "expiry_day": lease.expiry_day,
                },
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[self.name, f"{city.name} Town Hall"],
            )
        self.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="TAX_FARM_LEASE_ACQUIRED",
            summary=summary,
            details=lease.to_dict(),
        )
        return True, summary, lease

    def tick_tax_farm_leases(
        self, world: WorldGraph, ledger: Optional[CausalLedger], day: int
    ) -> List[Dict[str, Any]]:
        """
        Daily tick collecting proceeds for active 15-day Municipal Tax-Farm Leases.
        Booming trade & healthy population yield strong daily coin; famine or civic unrest
        makes tightfisted locals refuse to pay!
        """
        reports: List[Dict[str, Any]] = []
        for lease in list(self.active_tax_leases):
            if lease.status != "ACTIVE" or lease.city_id not in world.cities:
                continue
            city = world.get_city(lease.city_id)

            pop_factor = city.population / 100.0
            prosperity_factor = 0.50 + (city.prosperity / 100.0) * 0.90
            traffic = sum(getattr(r, "traversals_this_month", 0) for r in world.get_roads_from(city.city_id))
            trade_mult = min(1.50, 0.85 + 0.04 * traffic)

            # Famine / Unrest / Hostility refusal penalties
            unrest_note = "Normal collection"
            if city.tier == SettlementTier.ABANDONED_RUIN:
                unrest_mult = 0.0
                unrest_note = "Settlement abandoned — zero tax revenue!"
            elif (
                city.consecutive_famine_days > 0
                or getattr(city, "famine_stress_days", 0) >= 2
                or city.inventory.get(Commodity.GRAIN.value, 50.0) < 12.0
            ):
                unrest_mult = 0.25
                unrest_note = "Famine & unrest — locals refused tax collectors (-75%)"
            elif getattr(city, "merchant_angered_until_day", 0) >= day:
                unrest_mult = 0.55
                unrest_note = "Hostile town guilds obstructed collection (-45%)"
            else:
                unrest_mult = 1.0

            daily_proceeds = round(pop_factor * prosperity_factor * trade_mult * unrest_mult, 2)
            self.gold = round(self.gold + daily_proceeds, 2)
            lease.days_collected += 1
            lease.total_collected = round(lease.total_collected + daily_proceeds, 2)
            rec = {
                "day": day,
                "proceeds": daily_proceeds,
                "note": unrest_note,
                "population": city.population,
                "prosperity": city.prosperity,
            }
            lease.daily_log.append(rec)
            reports.append({"lease_id": lease.lease_id, "city_id": city.city_id, **rec})

            if lease.days_collected >= 15 or day >= lease.expiry_day:
                lease.status = "EXPIRED"
                self.active_tax_leases.remove(lease)
                self.tax_lease_history.append(lease)
                net = lease.net_profit
                summary = (
                    f"15-Day Municipal Tax-Farm Lease '{lease.tax_title}' in {city.name} concluded! "
                    f"Upfront bid: {lease.upfront_bid:.1f}g | Total collected: {lease.total_collected:.1f}g | "
                    f"Net P&L: {net:+.1f}g."
                )
                self.log_journey(
                    day=day,
                    location_id=city.city_id,
                    action_type="TAX_FARM_LEASE_CONCLUDED",
                    summary=summary,
                    details=lease.to_dict(),
                )
        return reports


