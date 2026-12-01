"""
Data models and Enums for the headless low-fantasy economic simulation engine.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Any, Tuple


class Commodity(str, Enum):
    GRAIN = "Grain"
    IRON_ORE = "Iron Ore"
    WEAPONS = "Weapons"
    TIMBER = "Timber"
    SALT_SPICE = "Salt/Spice"
    FINE_FLOUR = "Fine Flour"
    WROUGHT_IRON = "Wrought Iron Bars"
    SEASONED_PLANKS = "Seasoned Planks"


RAW_COMMODITIES: Tuple[str, ...] = (
    Commodity.GRAIN.value,
    Commodity.IRON_ORE.value,
    Commodity.WEAPONS.value,
    Commodity.TIMBER.value,
    Commodity.SALT_SPICE.value,
)

REFINED_COMMODITIES: Tuple[str, ...] = (
    Commodity.FINE_FLOUR.value,
    Commodity.WROUGHT_IRON.value,
    Commodity.SEASONED_PLANKS.value,
)

COMMODITY_UNIT_WEIGHTS: Dict[str, float] = {
    Commodity.GRAIN.value: 1.0,
    Commodity.IRON_ORE.value: 1.0,
    Commodity.WEAPONS.value: 1.0,
    Commodity.TIMBER.value: 1.0,
    Commodity.SALT_SPICE.value: 1.0,
    Commodity.FINE_FLOUR.value: 0.75,       # -25% weight per unit vs raw Grain
    Commodity.WROUGHT_IRON.value: 0.65,     # -35% weight per unit vs raw Iron Ore
    Commodity.SEASONED_PLANKS.value: 0.80,  # -20% weight per unit vs raw Timber
}


def get_commodity_weight(commodity: str) -> float:
    """Returns stone weight per 1.0 unit of the given commodity."""
    return COMMODITY_UNIT_WEIGHTS.get(commodity, 1.0)


class SettlementTier(str, Enum):
    OUTPOST = "Outpost"
    VILLAGE = "Village"
    TOWN = "Town"
    METROPOLIS = "Metropolis"
    ABANDONED_RUIN = "Abandoned Ruin"
    BORDER_GATE = "Border Gate"


class RealmEthos(str, Enum):
    OPEN_MERCANTILE = "Open Mercantile"
    STRICT_CHANCERY = "Strict Chancery"
    XENOPHOBIC = "Xenophobic"
    MARTIAL_LAW = "Martial Law"


class RealmSize(str, Enum):
    PETTY_MARCH = "Petty March"       # Small country: 2 towns, 1 outer gate
    DUCHY = "Duchy"                   # Medium country: 3-4 towns, 1-2 outer gates
    GRAND_KINGDOM = "Grand Kingdom"   # Large country: 5-6 towns (incl. Metropolis), 2 outer gates


class RealmWealth(str, Enum):
    IMPOVERISHED = "Impoverished"     # Poor country: scarce coin, rougher roads, cheap visas
    MODEST = "Modest"                 # Balanced country: standard treasuries & roads
    OPULENT = "Opulent"               # Rich country: deep treasuries, paved highways, pricey visas


class SubordinateRelation(str, Enum):
    NONE = "Independent"
    DEBT_BOUND_SATELLITE = "Debt-Bound Satellite"
    FIXED_TREATY_VILLAGE = "Fixed-Treaty Village"
    EMANCIPATED = "Emancipated Village"


class RuralFacilityType(str, Enum):
    NONE = "None"
    WATERMILL = "Watermill"
    CHARCOAL_BLOOMERY = "Charcoal Bloomery"
    SAWPIT = "Sawpit"


PROCESSING_RECIPES: Dict[str, Dict[str, Any]] = {
    RuralFacilityType.WATERMILL.value: {
        "name": "Watermill",
        "input_commodity": Commodity.GRAIN.value,
        "fuel_commodity": None,
        "fuel_ratio": 0.0,
        "output_commodity": Commodity.FINE_FLOUR.value,
        "weight_reduction_pct": 25,
        "urban_value_multiplier": 1.60,
        "rural_value_multiplier": 1.15,
        "default_rural_fee": 4.0,
        "days_required": 1,
        "description": "Water-driven millstones grind bulky Grain into Fine Flour (-25% weight, ~1.6x value in Towns/Metropolises).",
    },
    RuralFacilityType.CHARCOAL_BLOOMERY.value: {
        "name": "Charcoal Bloomery",
        "input_commodity": Commodity.IRON_ORE.value,
        "fuel_commodity": Commodity.TIMBER.value,
        "fuel_ratio": 0.20,
        "output_commodity": Commodity.WROUGHT_IRON.value,
        "weight_reduction_pct": 35,
        "urban_value_multiplier": 1.85,
        "rural_value_multiplier": 1.20,
        "default_rural_fee": 6.0,
        "days_required": 1,
        "description": "Clay bloomery furnaces smelt Iron Ore (+0.2 Timber fuel/unit) into Wrought Iron Bars (-35% weight, high value-per-stone).",
    },
    RuralFacilityType.SAWPIT.value: {
        "name": "Sawpit",
        "input_commodity": Commodity.TIMBER.value,
        "fuel_commodity": None,
        "fuel_ratio": 0.0,
        "output_commodity": Commodity.SEASONED_PLANKS.value,
        "weight_reduction_pct": 20,
        "urban_value_multiplier": 1.55,
        "rural_value_multiplier": 1.15,
        "default_rural_fee": 5.0,
        "days_required": 1,
        "description": "Two-man pit-saws dress rough Timber into Seasoned Planks (-20% weight, prized by wheelwrights and urban builders).",
    },
}


REFINED_TO_RAW_MAP: Dict[str, Tuple[str, float, float]] = {
    # refined_commodity -> (raw_commodity, urban_mult, rural_mult)
    Commodity.FINE_FLOUR.value: (Commodity.GRAIN.value, 1.60, 1.15),
    Commodity.WROUGHT_IRON.value: (Commodity.IRON_ORE.value, 1.85, 1.20),
    Commodity.SEASONED_PLANKS.value: (Commodity.TIMBER.value, 1.55, 1.15),
}


class CustomsPosture(str, Enum):
    LAX = "Lax"
    CUSTOMARY = "Customary"
    CRACKDOWN = "Crackdown"


class CivicTrait(str, Enum):
    MARTIAL_LAW = "Martial Law / Garrison State"
    FREE_SYNDIC = "Free Mercantile Syndic"
    CORRUPT_CUSTOMS = "Corrupt Customs"
    XENOPHOBIC_CLANS = "Xenophobic Clans"
    BOOMTOWN_SPECULATORS = "Boomtown Speculators"
    SMUGGLERS_COVE = "Smuggler's Cove / Outlaw Refuge"


class WagonUpgrade(str, Enum):
    IRON_REINFORCED_AXLES = "IRON_REINFORCED_AXLES"      # Reduces daily travel wear by 35%
    WAXED_CANVAS_TILT = "WAXED_CANVAS_TILT"              # Protects Grain and Salt/Spice from water damage during river fords/rain
    HIDDEN_SMUGGLER_COMPARTMENT = "HIDDEN_SMUGGLER_COMPARTMENT"  # Reduces customs audit suspicion by -15%


class DraftAnimalType(str, Enum):
    CART_HORSE = "Cart-Horse"
    HEAVY_OX_TEAM = "Heavy Ox-Team"
    MOUNTAIN_MULES = "Mountain Mules"


class AnimalHealthStatus(str, Enum):
    SOUND = "Sound"
    FOOTSORE = "Footsore"
    LAME = "Lame"


DRAFT_ANIMAL_PROFILES: Dict[str, Dict[str, Any]] = {
    DraftAnimalType.CART_HORSE.value: {
        "speed_mult": 1.00,
        "capacity": 60.0,
        "base_stamina_drain": 14.0,
        "base_shoe_wear": 10.0,
        "mud_drain_mult": 1.15,
        "crag_speed_mult": 1.00,
        "crag_drain_mult": 1.20,
        "crag_shoe_mult": 1.55,
        "requires_shoeing": True,
        "farrier_cost": 8.0,
        "purchase_cost": 120.0,
        "trade_in_value": 70.0,
        "default_name": "Dapple Mare",
        "description": "Balanced highway draft horse (1.0x speed, 60 stone capacity, moderate stamina & shoe wear).",
    },
    DraftAnimalType.HEAVY_OX_TEAM.value: {
        "speed_mult": 0.80,
        "capacity": 80.0,
        "base_stamina_drain": 11.0,
        "base_shoe_wear": 3.0,
        "mud_drain_mult": 0.50,
        "crag_speed_mult": 0.90,
        "crag_drain_mult": 1.10,
        "crag_shoe_mult": 1.10,
        "requires_shoeing": False,
        "farrier_cost": 4.0,
        "purchase_cost": 240.0,
        "trade_in_value": 150.0,
        "default_name": "Brindle Ox-Team",
        "description": "Slow heavy haulers (0.80x speed, +20 stone capacity = 80st, half stamina drain in mud, minimal shoeing).",
    },
    DraftAnimalType.MOUNTAIN_MULES.value: {
        "speed_mult": 1.00,
        "capacity": 50.0,
        "base_stamina_drain": 11.5,
        "base_shoe_wear": 6.5,
        "mud_drain_mult": 0.85,
        "crag_speed_mult": 1.15,
        "crag_drain_mult": 0.70,
        "crag_shoe_mult": 0.70,
        "requires_shoeing": True,
        "farrier_cost": 8.0,
        "purchase_cost": 175.0,
        "trade_in_value": 105.0,
        "default_name": "Highland Mules",
        "description": "Sure-footed pack string (50 stone capacity, +15% faster & resilient in Crag Highlands; Mule-Whisperer bonus).",
    },
}


@dataclass
class DraftAnimal:
    """
    Living draft animal pulling the merchant's trade wagon.
    Tracks stamina, iron shoe wear, hoof health, and Well-Fed buffs.
    """
    name: str = "Dapple Mare"
    animal_type: DraftAnimalType = DraftAnimalType.CART_HORSE
    stamina: float = 100.0
    shoe_condition: float = 100.0
    health_status: AnimalHealthStatus = AnimalHealthStatus.SOUND
    well_fed_until_day: int = 0
    thrown_shoe: bool = False
    days_driven: int = 0
    milestones: List[Dict[str, Any]] = field(default_factory=list)

    def get_profile(self) -> Dict[str, Any]:
        key = self.animal_type.value if isinstance(self.animal_type, DraftAnimalType) else str(self.animal_type)
        return DRAFT_ANIMAL_PROFILES.get(key, DRAFT_ANIMAL_PROFILES[DraftAnimalType.CART_HORSE.value])

    def is_well_fed(self, day: int) -> bool:
        return day <= self.well_fed_until_day

    def get_travel_speed_multiplier(self, road: "Road", day: int, has_mule_whisperer: bool = False) -> float:
        prof = self.get_profile()
        mult = float(prof["speed_mult"])

        if getattr(road, "terrain_type", None) == RoadTerrain.CRAG_HIGHLANDS:
            mult *= float(prof["crag_speed_mult"])

        if has_mule_whisperer:
            mult *= 1.12 if self.animal_type == DraftAnimalType.MOUNTAIN_MULES else 1.06

        if self.is_well_fed(day):
            mult *= 1.10

        if self.health_status == AnimalHealthStatus.LAME:
            mult *= 0.55
        elif self.health_status == AnimalHealthStatus.FOOTSORE or self.stamina < 25.0:
            mult *= 0.70

        if self.thrown_shoe or (prof["requires_shoeing"] and self.shoe_condition < 20.0):
            mult *= 0.85

        return round(max(0.35, mult), 3)

    def to_dict(self, day: int = 1) -> Dict[str, Any]:
        prof = self.get_profile()
        return {
            "name": self.name,
            "animal_type": self.animal_type.value if isinstance(self.animal_type, DraftAnimalType) else str(self.animal_type),
            "stamina": round(self.stamina, 1),
            "shoe_condition": round(self.shoe_condition, 1),
            "health_status": self.health_status.value if isinstance(self.health_status, AnimalHealthStatus) else str(self.health_status),
            "well_fed_until_day": self.well_fed_until_day,
            "well_fed_active": self.is_well_fed(day),
            "thrown_shoe": self.thrown_shoe,
            "days_driven": self.days_driven,
            "capacity": float(prof["capacity"]),
            "speed_mult": float(prof["speed_mult"]),
            "milestones": list(self.milestones),
        }


@dataclass
class Realm:
    """
    A sovereign country/realm containing major towns, royal highways, guilds,
    and frontier BORDER_GATE checkpoints. Foreign realms remain ungenerated
    until the player crosses a BORDER_GATE.
    """
    realm_id: str
    name: str
    ethos: RealmEthos = RealmEthos.OPEN_MERCANTILE
    size: RealmSize = RealmSize.DUCHY
    wealth_tier: RealmWealth = RealmWealth.MODEST
    is_home_realm: bool = False
    is_generated: bool = False
    is_discovered: bool = False
    city_ids: List[str] = field(default_factory=list)
    border_gate_ids: List[str] = field(default_factory=list)
    entry_visa_cost: float = 45.0
    visa_duration_days: int = 25
    requires_guild_surety: bool = False
    surety_bond_amount: float = 100.0
    contraband_goods: List[str] = field(default_factory=list)
    rumored_shortages: List[str] = field(default_factory=list)
    primary_biome: str = "River Valley"
    anchor_x: float = 0.0
    anchor_y: float = 0.0
    direction: str = ""
    border_intel_discovered: bool = False
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "realm_id": self.realm_id,
            "name": self.name,
            "ethos": self.ethos.value if isinstance(self.ethos, RealmEthos) else str(self.ethos),
            "size": self.size.value if isinstance(self.size, RealmSize) else str(self.size),
            "wealth_tier": self.wealth_tier.value if isinstance(self.wealth_tier, RealmWealth) else str(self.wealth_tier),
            "is_home_realm": self.is_home_realm,
            "is_generated": self.is_generated,
            "is_discovered": self.is_discovered,
            "city_ids": list(self.city_ids),
            "border_gate_ids": list(self.border_gate_ids),
            "entry_visa_cost": round(self.entry_visa_cost, 1),
            "visa_duration_days": self.visa_duration_days,
            "requires_guild_surety": self.requires_guild_surety,
            "surety_bond_amount": round(self.surety_bond_amount, 1),
            "contraband_goods": list(self.contraband_goods),
            "rumored_shortages": list(self.rumored_shortages),
            "primary_biome": self.primary_biome,
            "anchor_x": self.anchor_x,
            "anchor_y": self.anchor_y,
            "direction": self.direction,
            "border_intel_discovered": self.border_intel_discovered,
            "description": self.description,
        }


@dataclass
class SalvusConductus:
    """
    25-day Realm Visa / Safe-Conduct Pass issued by a Metropolis Chancery,
    Guildhall, or Border Warden's Office. Traveling on an expired pass incurs
    heavy fines or detention at border and city gates.
    """
    realm_id: str
    realm_name: str
    issued_day: int
    expiry_day: int
    issuer_location_id: str
    fee_paid: float

    def is_valid(self, day: int) -> bool:
        return day <= self.expiry_day

    def is_expired(self, day: int) -> bool:
        return day > self.expiry_day

    def days_remaining(self, day: int) -> int:
        return self.expiry_day - day

    def to_dict(self) -> Dict[str, Any]:
        return {
            "realm_id": self.realm_id,
            "realm_name": self.realm_name,
            "issued_day": self.issued_day,
            "expiry_day": self.expiry_day,
            "issuer_location_id": self.issuer_location_id,
            "fee_paid": round(self.fee_paid, 2),
        }


@dataclass
class TaxFarmLease:
    """
    15-Day Municipal Tax-Farm Lease auctioned by a TOWN's Counting-House / Town Hall.
    The merchant pays an upfront lump sum directly into city.wealth and collects daily
    tax proceeds based on town population, trade volume, and civic stability.
    """
    lease_id: str
    city_id: str
    city_name: str
    tax_title: str
    upfront_bid: float
    start_day: int
    expiry_day: int
    days_collected: int = 0
    total_collected: float = 0.0
    daily_log: List[Dict[str, Any]] = field(default_factory=list)
    status: str = "ACTIVE"  # "ACTIVE", "EXPIRED"

    @property
    def net_profit(self) -> float:
        return round(self.total_collected - self.upfront_bid, 2)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lease_id": self.lease_id,
            "city_id": self.city_id,
            "city_name": self.city_name,
            "tax_title": self.tax_title,
            "upfront_bid": round(self.upfront_bid, 2),
            "start_day": self.start_day,
            "expiry_day": self.expiry_day,
            "days_collected": self.days_collected,
            "total_collected": round(self.total_collected, 2),
            "net_profit": self.net_profit,
            "status": self.status,
        }


@dataclass
class UnchartedLead:
    """
    Off-road rural countryside rumor anchored around a TOWN/METROPOLIS,
    leading to a subordinate satellite VILLAGE or OUTPOST and rural mill.
    """
    lead_id: str
    origin_city_id: str
    target_biome: str
    rumored_name: str
    rumored_commodity: str
    scout_cost: float = 20.0
    description: str = ""
    discovered: bool = False
    is_being_scouted: bool = False
    target_x: float = 0.0
    target_y: float = 0.0
    direction: str = ""
    is_rural_satellite: bool = True
    rumored_relation: str = ""
    rumored_facility: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lead_id": self.lead_id,
            "origin_city_id": self.origin_city_id,
            "target_biome": self.target_biome,
            "rumored_name": self.rumored_name,
            "rumored_commodity": self.rumored_commodity,
            "scout_cost": self.scout_cost,
            "description": self.description,
            "discovered": self.discovered,
            "is_being_scouted": self.is_being_scouted,
            "target_x": self.target_x,
            "target_y": self.target_y,
            "direction": self.direction,
            "is_rural_satellite": self.is_rural_satellite,
            "rumored_relation": self.rumored_relation,
            "rumored_facility": self.rumored_facility,
        }


@dataclass
class ActiveScoutMission:
    """
    An active outrider scouting expedition dispatched into the wilderness.
    """
    mission_id: str
    origin_city_id: str
    target_lead_id: str
    target_name: str
    target_biome: str
    dispatched_day: int
    return_day: int
    round_trip_days: int
    scout_cost: float
    status: str = "EN_ROUTE"  # "EN_ROUTE", "REPORT_WAITING", "RESOLVED"
    discovered_city_id: Optional[str] = None
    discovered_road_id: Optional[str] = None
    intel_summary: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "origin_city_id": self.origin_city_id,
            "target_lead_id": self.target_lead_id,
            "target_name": self.target_name,
            "target_biome": self.target_biome,
            "dispatched_day": self.dispatched_day,
            "return_day": self.return_day,
            "round_trip_days": self.round_trip_days,
            "scout_cost": self.scout_cost,
            "status": self.status,
            "discovered_city_id": self.discovered_city_id,
            "discovered_road_id": self.discovered_road_id,
            "intel_summary": self.intel_summary,
        }


@dataclass
class CausalEvent:
    """
    A single node in the Causal Provenance Directed Acyclic Graph (DAG).
    Every non-routine economic shift or world shock MUST be recorded here.
    """
    event_id: str
    day: int
    parent_event_id: Optional[str]
    location_id: str
    event_type: str  # e.g., ROOT_SHOCK, POLITICAL_SHIFT, DEMAND_CRASH, RIVAL_DUMP, PRICE_CRASH
    mechanical_delta: Dict[str, Any]
    truth_summary: str
    discovered_by_player: bool = False
    actors_involved: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "day": self.day,
            "parent_event_id": self.parent_event_id,
            "location_id": self.location_id,
            "event_type": self.event_type,
            "mechanical_delta": self.mechanical_delta,
            "truth_summary": self.truth_summary,
            "discovered_by_player": self.discovered_by_player,
            "actors_involved": self.actors_involved,
        }


class RoadTerrain(str, Enum):
    VALLEY_FLATLANDS = "Valley Flatlands"
    FEN_MARSHLAND = "Fen Marshland"
    CRAG_HIGHLANDS = "Crag Highlands"
    DEEP_TIMBER = "Deep Timber"


class CrossingType(str, Enum):
    NONE = "None"
    SHALLOW_FORD = "Shallow Ford"
    DEEP_RIVER = "Deep River"


class BridgeStatus(str, Enum):
    INTACT_BRIDGE = "Intact Bridge"
    UNBRIDGED_FORD = "Unbridged Ford"
    PRIMITIVE_FERRY = "Primitive Ferry"
    DESTROYED = "Destroyed"


class PontageStatus(str, Enum):
    FREE_UNTOLL = "Free / Untolled"
    HONEST_MAINTENANCE = "Honest Maintenance"
    EMBEZZLED = "Embezzled by Lord"
    PLAYER_LEASED = "Player Leased"


class WeatherType(str, Enum):
    CLEAR = "Clear"
    HEAVY_RAIN = "Heavy Rain"
    THICK_FOG = "Thick Fog"
    EARLY_FROST = "Early Frost"


class CaravanPace(str, Enum):
    CAUTIOUS = "Cautious"
    STEADY = "Steady"
    FORCED_MARCH = "Forced March"


@dataclass
class Road:
    """
    An edge connecting two cities. Tracks road condition and bandit/monster hazard.
    Traversals improve condition and suppress danger. Inactivity degrades roads.
    Includes terrain profiles, river crossings, bridge statuses, and pontage tolls.
    """
    road_id: str
    name: str
    city_a: str
    city_b: str
    distance_days: float
    road_quality: float = 0.5  # 0.0 (mud pit / washed out) to 1.0 (paved imperial highway)
    danger_level: float = 0.3  # 0.0 (patrolled & safe) to 1.0 (swarming with bandits)
    traversals_this_month: int = 0
    terrain_type: RoadTerrain = RoadTerrain.VALLEY_FLATLANDS
    crossing_type: CrossingType = CrossingType.NONE
    bridge_status: BridgeStatus = BridgeStatus.INTACT_BRIDGE
    crossing_river_name: str = ""
    pontage_status: PontageStatus = PontageStatus.FREE_UNTOLL
    pontage_toll_base: float = 0.0
    maintenance_fund: float = 0.0
    pontage_lease_expiry: int = 0
    repair_days_remaining: int = 0
    repair_investor: Optional[str] = None
    days_destroyed: int = 0
    is_rural_spur: bool = False
    last_cause: Dict[str, str] = field(default_factory=dict)

    def set_cause(self, variable_name: str, event_id: str):
        self.last_cause[variable_name] = event_id

    def get_cause(self, variable_name: str) -> Optional[str]:
        return self.last_cause.get(variable_name)

    def connects(self, c1: str, c2: str) -> bool:
        return (self.city_a == c1 and self.city_b == c2) or (self.city_a == c2 and self.city_b == c1)

    def get_other_city(self, c: str) -> str:
        if c == self.city_a:
            return self.city_b
        elif c == self.city_b:
            return self.city_a
        raise ValueError(f"City '{c}' is not connected by road '{self.road_id}'")

    def get_terrain_multipliers(self) -> Tuple[float, float]:
        """Returns (improve_mult, decay_mult) based on physical terrain."""
        if self.terrain_type == RoadTerrain.VALLEY_FLATLANDS:
            return (1.3, 0.6)
        elif self.terrain_type == RoadTerrain.FEN_MARSHLAND:
            return (0.5, 1.8)
        elif self.terrain_type == RoadTerrain.CRAG_HIGHLANDS:
            return (0.6, 1.5)
        elif self.terrain_type == RoadTerrain.DEEP_TIMBER:
            return (0.8, 1.4)
        return (1.0, 1.0)

    def calculate_pontage_toll(self, cargo_weight: float) -> float:
        """Calculates pontage (bridge toll) based on wagon cargo weight and corruption status."""
        if self.pontage_status == PontageStatus.FREE_UNTOLL or self.bridge_status != BridgeStatus.INTACT_BRIDGE:
            return 0.0
        base = self.pontage_toll_base + (0.20 * max(0.0, cargo_weight))
        if self.pontage_status == PontageStatus.EMBEZZLED:
            base *= 1.50
        return round(base, 2)

    def calculate_ferry_fee(self, cargo_weight: float, is_heavy_rain: bool = False) -> float:
        """Calculates ferry fee for primitive rope-barge river crossings."""
        fee = 15.0 + (0.50 * max(0.0, cargo_weight))
        if is_heavy_rain:
            fee *= 2.0
        return round(fee, 2)

    def is_passable(self) -> bool:
        """Deep river crossings with destroyed bridges are impassable dead ends."""
        if self.crossing_type == CrossingType.DEEP_RIVER and self.bridge_status == BridgeStatus.DESTROYED:
            return False
        return True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "road_id": self.road_id,
            "name": self.name,
            "city_a": self.city_a,
            "city_b": self.city_b,
            "distance_days": self.distance_days,
            "road_quality": round(self.road_quality, 3),
            "danger_level": round(self.danger_level, 3),
            "traversals_this_month": self.traversals_this_month,
            "terrain_type": self.terrain_type.value if isinstance(self.terrain_type, RoadTerrain) else str(self.terrain_type),
            "crossing_type": self.crossing_type.value if isinstance(self.crossing_type, CrossingType) else str(self.crossing_type),
            "bridge_status": self.bridge_status.value if isinstance(self.bridge_status, BridgeStatus) else str(self.bridge_status),
            "crossing_river_name": self.crossing_river_name,
            "pontage_status": self.pontage_status.value if isinstance(self.pontage_status, PontageStatus) else str(self.pontage_status),
            "pontage_toll_base": round(self.pontage_toll_base, 2),
            "maintenance_fund": round(self.maintenance_fund, 2),
            "pontage_lease_expiry": self.pontage_lease_expiry,
            "repair_days_remaining": self.repair_days_remaining,
            "days_destroyed": self.days_destroyed,
            "is_rural_spur": self.is_rural_spur,
            "last_cause": dict(self.last_cause),
        }


@dataclass
class City:
    """
    A settlement node with local production, consumption, dynamic inventory, and dynamic pricing.
    """
    city_id: str
    name: str
    title_desc: str
    inventory: Dict[str, float]
    target_inventory: Dict[str, float]
    base_production: Dict[str, float]
    base_consumption: Dict[str, float]
    current_production: Dict[str, float]
    current_consumption: Dict[str, float]
    base_prices: Dict[str, float]
    current_prices: Dict[str, float]
    elasticity: Dict[str, float]
    wealth: float = 1000.0
    tier: SettlementTier = SettlementTier.TOWN
    customs_posture: CustomsPosture = CustomsPosture.CUSTOMARY
    punitive_tolls_until: int = 0
    free_port_until: int = 0
    population: int = 1000
    prosperity: float = 50.0
    population_trend: float = 0.0
    consecutive_famine_days: int = 0
    famine_stress_days: int = 0
    discovered_day: Optional[int] = None
    grace_period_until_day: int = 0
    x: float = 0.0
    y: float = 0.0
    biome: str = "River Valley"
    region_name: str = ""
    realm_id: str = "realm_home"
    realm_name: str = ""
    border_from_realm_id: Optional[str] = None
    border_to_realm_id: Optional[str] = None
    border_direction: str = ""
    foreign_gateway_city_id: Optional[str] = None
    # Subordinate Rural Satellite & Processing Facility Attributes
    parent_town_id: Optional[str] = None
    subordinate_relation: SubordinateRelation = SubordinateRelation.NONE
    hard_coin_discount_rate: float = 0.0
    cash_injected_by_player: float = 0.0
    monopoly_broken: bool = False
    fixed_treaty_commodities: List[str] = field(default_factory=list)
    fixed_treaty_prices: Dict[str, float] = field(default_factory=dict)
    treaty_active: bool = False
    facility_type: RuralFacilityType = RuralFacilityType.NONE
    facility_fee_gold: float = 0.0
    merchant_hostility_surcharge: float = 0.0
    merchant_angered_until_day: int = 0
    civic_traits: List[CivicTrait] = field(default_factory=list)
    discovered_civic_traits: List[CivicTrait] = field(default_factory=list)
    uncharted_leads: List[UnchartedLead] = field(default_factory=list)
    # Verified Domino Crisis Registry ("Seasons of Fast and Feast" scarcity ceiling)
    active_crises: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    is_river_severed: bool = False
    # Recent player market sales (for rival undercut grudge detection within 2 days)
    recent_player_sales: List[Dict[str, Any]] = field(default_factory=list)
    # Disinformation rumors planted by Cutthroat Syndics / Bitter Rivals
    false_rumors: List[Dict[str, Any]] = field(default_factory=list)
    last_cause: Dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        """
        Ensures all Commodity enum members (including refined rural mill outputs)
        have valid inventory, target, production, consumption, base_price, current_price,
        and elasticity entries without breaking legacy 5-commodity constructors.
        """
        is_urban = self.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)
        for refined_comm, (raw_comm, urban_mult, rural_mult) in REFINED_TO_RAW_MAP.items():
            raw_base = self.base_prices.get(raw_comm, 20.0)
            mult = urban_mult if is_urban else rural_mult
            derived_base = round(raw_base * mult, 2)

            if refined_comm not in self.base_prices:
                self.base_prices[refined_comm] = derived_base
            if refined_comm not in self.current_prices:
                self.current_prices[refined_comm] = self.base_prices[refined_comm]
            if refined_comm not in self.inventory:
                self.inventory[refined_comm] = 18.0 if is_urban else 6.0
            if refined_comm not in self.target_inventory:
                self.target_inventory[refined_comm] = 55.0 if is_urban else 12.0
            if refined_comm not in self.base_production:
                self.base_production[refined_comm] = 1.5 if is_urban else 0.5
            if refined_comm not in self.base_consumption:
                self.base_consumption[refined_comm] = 4.0 if is_urban else 0.8
            if refined_comm not in self.current_production:
                self.current_production[refined_comm] = self.base_production[refined_comm]
            if refined_comm not in self.current_consumption:
                self.current_consumption[refined_comm] = self.base_consumption[refined_comm]
            if refined_comm not in self.elasticity:
                self.elasticity[refined_comm] = 0.65 if is_urban else 0.85

        # Ensure any missing raw commodities also have safe defaults
        for comm in Commodity:
            c_val = comm.value
            if c_val not in self.inventory:
                self.inventory[c_val] = 15.0
            if c_val not in self.target_inventory:
                self.target_inventory[c_val] = 30.0
            if c_val not in self.base_production:
                self.base_production[c_val] = 1.0
            if c_val not in self.base_consumption:
                self.base_consumption[c_val] = 1.0
            if c_val not in self.current_production:
                self.current_production[c_val] = self.base_production[c_val]
            if c_val not in self.current_consumption:
                self.current_consumption[c_val] = self.base_consumption[c_val]
            if c_val not in self.base_prices:
                self.base_prices[c_val] = 20.0
            if c_val not in self.current_prices:
                self.current_prices[c_val] = self.base_prices[c_val]
            if c_val not in self.elasticity:
                self.elasticity[c_val] = 1.0

    def set_cause(self, variable_name: str, event_id: str):
        self.last_cause[variable_name] = event_id

    def get_cause(self, variable_name: str) -> Optional[str]:
        return self.last_cause.get(variable_name)

    def register_crisis(
        self,
        crisis_type: str,
        commodities: Optional[List[str]] = None,
        until_day: int = 999,
        event_id: Optional[str] = None,
        severity: float = 1.0,
    ):
        """Registers a verified Domino Engine crisis unlocking the 2.5x-4.2x scarcity ceiling."""
        self.active_crises[crisis_type] = {
            "crisis_type": crisis_type,
            "commodities": list(commodities) if commodities else list(RAW_COMMODITIES),
            "until_day": int(until_day),
            "event_id": event_id,
            "severity": round(float(severity), 2),
        }

    def clear_crisis(self, crisis_type: str):
        """Clears a resolved crisis so pricing snaps back to peacetime 0.60x-1.75x equilibrium."""
        self.active_crises.pop(crisis_type, None)

    def prune_expired_crises(self, day: int):
        """Removes expired crises and stale player sale/false rumor logs."""
        expired = [k for k, v in self.active_crises.items() if day > v.get("until_day", 999)]
        for k in expired:
            self.active_crises.pop(k, None)
        if self.recent_player_sales:
            self.recent_player_sales = [s for s in self.recent_player_sales if (day - s.get("day", 0)) <= 4]
        if self.false_rumors:
            self.false_rumors = [r for r in self.false_rumors if day <= r.get("expires_day", 0)]

    def has_active_crisis(self, commodity: Optional[str] = None, current_day: Optional[int] = None) -> bool:
        """Returns True if city has an active verified Domino crisis (optionally for a specific commodity)."""
        if self.is_river_severed:
            return True
        for info in self.active_crises.values():
            if current_day is not None and current_day > info.get("until_day", 999):
                continue
            if commodity is None or commodity in info.get("commodities", []):
                return True
        return False

    def record_player_sale(self, day: int, commodity: str, quantity: float, price_drop_pct: float):
        """Records a player commodity sale so arriving rival captains can detect being undercut."""
        self.recent_player_sales.append({
            "day": day,
            "commodity": commodity,
            "quantity": round(float(quantity), 2),
            "price_drop_pct": round(float(price_drop_pct), 3),
        })

    def has_civic_trait(self, trait: CivicTrait) -> bool:
        return trait in self.civic_traits

    def reveal_civic_trait(self) -> Optional[CivicTrait]:
        """Reveals the next unrevealed trait to the player."""
        for t in self.civic_traits:
            if t not in self.discovered_civic_traits:
                self.discovered_civic_traits.append(t)
                return t
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "city_id": self.city_id,
            "name": self.name,
            "title_desc": self.title_desc,
            "x": self.x,
            "y": self.y,
            "biome": self.biome,
            "region_name": self.region_name,
            "realm_id": self.realm_id,
            "realm_name": self.realm_name,
            "tier": self.tier.value if isinstance(self.tier, SettlementTier) else str(self.tier),
            "customs_posture": self.customs_posture.value if isinstance(self.customs_posture, CustomsPosture) else str(self.customs_posture),
            "population": self.population,
            "prosperity": round(self.prosperity, 1),
            "wealth": round(self.wealth, 1),
            "famine_stress_days": self.famine_stress_days,
            "discovered_day": self.discovered_day,
            "grace_period_until_day": self.grace_period_until_day,
            "parent_town_id": self.parent_town_id,
            "subordinate_relation": self.subordinate_relation.value if isinstance(self.subordinate_relation, SubordinateRelation) else str(self.subordinate_relation),
            "hard_coin_discount_rate": round(self.hard_coin_discount_rate, 3),
            "cash_injected_by_player": round(self.cash_injected_by_player, 2),
            "monopoly_broken": self.monopoly_broken,
            "treaty_active": self.treaty_active,
            "facility_type": self.facility_type.value if isinstance(self.facility_type, RuralFacilityType) else str(self.facility_type),
            "facility_fee_gold": round(self.facility_fee_gold, 2),
            "border_to_realm_id": self.border_to_realm_id,
            "civic_traits": [t.value if isinstance(t, CivicTrait) else str(t) for t in self.civic_traits],
            "discovered_civic_traits": [t.value if isinstance(t, CivicTrait) else str(t) for t in self.discovered_civic_traits],
            "active_crises": list(self.active_crises.keys()),
            "is_river_severed": self.is_river_severed,
            "uncharted_leads": [lead.to_dict() for lead in self.uncharted_leads],
            "inventory": {k: round(v, 1) for k, v in self.inventory.items()},
            "current_prices": {k: round(v, 2) for k, v in self.current_prices.items()},
            "last_cause": dict(self.last_cause),
        }


@dataclass
class PriceBelief:
    """
    Player's believed price for a commodity in a specific city.
    Ages as time passes without direct market observation.
    """
    commodity: str
    believed_price: float
    age_in_days: int
    credibility: float
    source: str


@dataclass
class Rumor:
    """
    A rumor picked up by the player in taverns, checkpoints, or roadside camps.
    """
    rumor_id: str
    day_heard: int
    text: str
    city_id: str
    commodity: Optional[str]
    credibility: float
    source_npc: str
    underlying_event_id: Optional[str] = None


@dataclass
class JourneyEntry:
    """
    A direct chronological record of an event experienced by the player.
    """
    day: int
    location_id: str
    action_type: str
    summary: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class MappedNode:
    """
    Subjective cartographic snapshot of a settlement recorded in the merchant's itinerary.
    """
    city_id: str
    name: str
    estimated_x: float
    estimated_y: float
    mapped_tier: SettlementTier
    previous_mapped_tier: Optional[SettlementTier] = None
    last_mapped_day: int = 1
    known_civic_traits: List[str] = field(default_factory=list)
    margin_note: str = ""
    discovered: bool = True
    region_name: str = ""
    realm_id: str = ""
    realm_name: str = ""
    parent_town_id: Optional[str] = None
    subordinate_relation: str = ""
    facility_type: str = ""
    facility_fee_gold: float = 0.0
    cash_injected_by_player: float = 0.0
    border_to_realm_id: Optional[str] = None
    border_to_realm_name: str = ""
    border_crossed: bool = False
    border_direction: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "city_id": self.city_id,
            "name": self.name,
            "estimated_x": self.estimated_x,
            "estimated_y": self.estimated_y,
            "mapped_tier": self.mapped_tier.value if hasattr(self.mapped_tier, "value") else str(self.mapped_tier),
            "previous_mapped_tier": self.previous_mapped_tier.value if self.previous_mapped_tier and hasattr(self.previous_mapped_tier, "value") else (str(self.previous_mapped_tier) if self.previous_mapped_tier else None),
            "last_mapped_day": self.last_mapped_day,
            "known_civic_traits": list(self.known_civic_traits),
            "margin_note": self.margin_note,
            "discovered": self.discovered,
            "region_name": self.region_name,
            "realm_id": self.realm_id,
            "realm_name": self.realm_name,
            "parent_town_id": self.parent_town_id,
            "subordinate_relation": self.subordinate_relation,
            "facility_type": self.facility_type,
            "facility_fee_gold": round(self.facility_fee_gold, 2),
            "cash_injected_by_player": round(self.cash_injected_by_player, 2),
            "border_to_realm_id": self.border_to_realm_id,
            "border_to_realm_name": self.border_to_realm_name,
            "border_crossed": self.border_crossed,
            "border_direction": self.border_direction,
        }


@dataclass
class MappedRoad:
    """
    Subjective cartographic snapshot of a trade route recorded in the merchant's itinerary.
    """
    road_id: str
    city_a: str
    city_b: str
    distance_days: float
    mapped_terrain: RoadTerrain
    mapped_quality: float
    mapped_crossing_type: CrossingType
    mapped_bridge_status: BridgeStatus
    mapped_pontage: PontageStatus
    last_mapped_day: int = 1
    discovered: bool = True
    is_rural_spur: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "road_id": self.road_id,
            "city_a": self.city_a,
            "city_b": self.city_b,
            "distance_days": self.distance_days,
            "mapped_terrain": self.mapped_terrain.value if hasattr(self.mapped_terrain, "value") else str(self.mapped_terrain),
            "mapped_quality": self.mapped_quality,
            "mapped_crossing_type": self.mapped_crossing_type.value if hasattr(self.mapped_crossing_type, "value") else str(self.mapped_crossing_type),
            "mapped_bridge_status": self.mapped_bridge_status.value if hasattr(self.mapped_bridge_status, "value") else str(self.mapped_bridge_status),
            "mapped_pontage": self.mapped_pontage.value if hasattr(self.mapped_pontage, "value") else str(self.mapped_pontage),
            "last_mapped_day": self.last_mapped_day,
            "discovered": self.discovered,
            "is_rural_spur": self.is_rural_spur,
        }


@dataclass
class MappedLead:
    """
    Uncharted rural trail or rumored satellite village recorded as a dotted itinerary whisper.
    """
    lead_id: str
    origin_city_id: str
    rumored_name: str
    target_biome: str
    target_x: float
    target_y: float
    direction: str
    scout_cost: float
    is_being_scouted: bool = False
    is_rural_satellite: bool = True
    rumored_facility: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "lead_id": self.lead_id,
            "origin_city_id": self.origin_city_id,
            "rumored_name": self.rumored_name,
            "target_biome": self.target_biome,
            "target_x": self.target_x,
            "target_y": self.target_y,
            "direction": self.direction,
            "scout_cost": self.scout_cost,
            "is_being_scouted": self.is_being_scouted,
            "is_rural_satellite": self.is_rural_satellite,
            "rumored_facility": self.rumored_facility,
        }

