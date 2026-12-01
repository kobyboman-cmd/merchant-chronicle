"""
Procedural Generator Engine for Merchant Chronicle.
Dwarf Fortress-style Combinatorial & Coordinate-Driven Generation:
- Deterministic 2D spatial grid & noise gradients (elevation, moisture, temperature).
- 6 Distinct Biomes with localized economic ecologies.
- Infinite Frontier Uncharted Sector Discovery & Circuit Proximity Linking.
- Combinatorial City Assembly with 10,000+ syllabic/morphemic permutations.
- Compositional Character Factory for named mercenaries and tavern figures.
"""

from __future__ import annotations
import math
import random
from enum import Enum
from typing import Dict, List, Tuple, Set, Optional, Any

from .models import (
    City,
    Road,
    Commodity,
    RAW_COMMODITIES,
    SettlementTier,
    CivicTrait,
    UnchartedLead,
    RoadTerrain,
    CrossingType,
    BridgeStatus,
    PontageStatus,
    Realm,
    RealmEthos,
    RealmSize,
    RealmWealth,
    SubordinateRelation,
    RuralFacilityType,
    PROCESSING_RECIPES,
)
from .mercenaries import Mercenary, MercenaryTrait, TRAIT_CATEGORIES


class BiomeType(str, Enum):
    RIVER_VALLEY = "River Valley"
    HIGHLAND_CRAGS = "Highland Crags"
    DEEP_FOREST = "Deep Forest"
    COASTAL_ESTUARY = "Coastal Estuary"
    ARID_BADLANDS = "Arid Badlands"
    FROZEN_TUNDRA = "Frozen Tundra"


def deterministic_hash(x: float, y: float, seed: int, salt: int = 0) -> float:
    """
    Returns a pseudo-random float in [0.0, 1.0) deterministically from (x, y, seed, salt).
    Preserves exact integer hashing while supporting fractional rural satellite coordinates.
    """
    ix = int(x) if float(x).is_integer() else int(round(x * 100))
    iy = int(y) if float(y).is_integer() else int(round(y * 100))
    n = (ix * 73856093) ^ (iy * 19349663) ^ (seed * 83492791) ^ (salt * 50331653)
    n = (n ^ (n >> 13)) * 1274126177
    n = n & 0xFFFFFFFF
    return (n % 1000000) / 1000000.0


def get_terrain_metrics(x: int, y: int, seed: int = 42) -> Tuple[float, float, float]:
    """
    Returns (elevation, moisture, temperature) in [0.0, 1.0].
    - Temperature decreases as y increases northward.
    - Elevation and wildness scale with distance from (0, 0).
    """
    elev_raw = deterministic_hash(x, y, seed, salt=101)
    dist = math.hypot(x, y)
    elevation = min(1.0, max(0.0, elev_raw * 0.65 + min(0.35, dist * 0.05)))

    moist_raw = deterministic_hash(x, y, seed, salt=202)
    moisture = min(1.0, max(0.0, moist_raw))

    temp_raw = deterministic_hash(x, y, seed, salt=303)
    # Northward (+y) is cold; southward (-y) is warm
    temperature = min(1.0, max(0.0, 0.55 - (y * 0.08) + (temp_raw - 0.5) * 0.25))

    return elevation, moisture, temperature


def classify_biome(x: int, y: int, seed: int = 42) -> BiomeType:
    elev, moist, temp = get_terrain_metrics(x, y, seed)
    if temp < 0.28:
        return BiomeType.FROZEN_TUNDRA
    if elev > 0.65:
        return BiomeType.HIGHLAND_CRAGS
    if moist < 0.28 and temp > 0.45:
        return BiomeType.ARID_BADLANDS
    if moist > 0.62 and elev < 0.42 and temp > 0.42:
        return BiomeType.COASTAL_ESTUARY
    if moist > 0.48 and elev > 0.32:
        return BiomeType.DEEP_FOREST
    return BiomeType.RIVER_VALLEY


# ---------------------------------------------------------------------------
# 2. Combinatorial City Assembly & Morphemic Naming Tables
# ---------------------------------------------------------------------------

BIOME_MORPHEMES: Dict[BiomeType, Dict[str, List[str]]] = {
    BiomeType.RIVER_VALLEY: {
        "prefixes": [
            "Oakh", "River", "Green", "Willow", "Sun", "Meadow", "Clear", "Broad",
            "Amber", "Fair", "Gold", "Sweet", "Spring", "Mill", "Cross", "Deep",
            "Alder", "Silver", "Vale", "Hollow", "Swift", "Low", "Rich", "Bower",
            "Quiet", "Bright"
        ],
        "roots": [
            "water", "ford", "haven", "brook", "dell", "field", "bridge", "mead",
            "run", "stream", "bank", "pool", "weir", "bend", "reach", "shore",
            "glen", "isle", "fen", "mill", "crest", "wick", "hurst", "moor",
            "gard", "vale"
        ],
        "suffixes": [
            "en", "dale", "stead", "ton", "ham", "ford", "burgh", "port",
            "gate", "mere", "wick", "vale", "side", "bury", "wood", "land",
            "by", "hall", "hurst", "ley", "kirk", "glen", "holt", "stone",
            "shire", "low"
        ],
    },
    BiomeType.HIGHLAND_CRAGS: {
        "prefixes": [
            "Krag", "Iron", "Stone", "High", "Grip", "Storm", "Rook", "Peak",
            "Anvil", "Flint", "Grim", "Grey", "Ash", "Crag", "Spire", "Hedge",
            "Wolf", "Thunder", "Frost", "Granite", "Cinder", "Dour", "Black",
            "Sharp", "Barrow", "Steep"
        ],
        "roots": [
            "hold", "forge", "delve", "rock", "cliff", "pass", "crag", "ridge",
            "vault", "chasm", "bastion", "scarp", "quarry", "keep", "tor",
            "deep", "peak", "shield", "crest", "stone", "bluff", "horn",
            "spine", "gap", "mine", "crag"
        ],
        "suffixes": [
            "garde", "heim", "mount", "hold", "fall", "crag", "gate", "spire",
            "dell", "fort", "rock", "cliff", "mark", "tor", "crest", "forge",
            "grim", "burg", "reach", "scar", "helm", "deep", "wall", "stone",
            "ridge", "bast"
        ],
    },
    BiomeType.DEEP_FOREST: {
        "prefixes": [
            "Sylvan", "Thorn", "Shadow", "Moss", "Elder", "Brier", "Pine", "Bough",
            "Glen", "Root", "Dusk", "Hedge", "Dark", "Grave", "Hollow", "Timber",
            "Owl", "Stag", "Fern", "Bramble", "Thicket", "Bark", "Clover", "Fox",
            "Raven", "Birch"
        ],
        "roots": [
            "wood", "grove", "glade", "thicket", "dell", "hollow", "coed", "shade",
            "leaf", "branch", "bower", "holt", "copse", "fen", "timber", "shroud",
            "glen", "canopy", "brake", "dene", "frith", "hurst", "weald", "bark",
            "bough", "fell"
        ],
        "suffixes": [
            "wood", "glade", "vale", "shade", "grove", "holt", "hurst", "by",
            "ton", "dell", "stead", "mere", "lea", "wick", "fold", "hollow",
            "fell", "weald", "dene", "moor", "copse", "croft", "mark", "reach",
            "shire", "thicket"
        ],
    },
    BiomeType.COASTAL_ESTUARY: {
        "prefixes": [
            "Vael", "Salt", "Bay", "Port", "Tide", "Wave", "Harbor", "Brine",
            "Gull", "Anchor", "Coral", "Pearl", "Fog", "Reef", "Mast", "Shoal",
            "Cape", "Drift", "Haven", "Shell", "Storm", "Blue", "Mer", "Sea",
            "Wind", "Cove"
        ],
        "roots": [
            "is", "wharf", "haven", "mouth", "port", "bay", "cove", "quay",
            "sound", "shoal", "strand", "reach", "water", "dock", "channel",
            "narrows", "isle", "anchorage", "tide", "road", "gulf", "lagoon",
            "drift", "pier", "crest", "fleet"
        ],
        "suffixes": [
            "port", "haven", "mouth", "wharf", "quay", "bay", "cove", "wick",
            "ton", "burg", "reach", "ford", "mere", "side", "stead", "gate",
            "cliff", "isle", "point", "head", "sound", "gard", "shore", "view",
            "dell", "fall"
        ],
    },
    BiomeType.ARID_BADLANDS: {
        "prefixes": [
            "Dusk", "Sun", "Bone", "Red", "Dust", "Dry", "Cinder", "Bleak",
            "Scorched", "Barren", "Ash", "Sand", "Rust", "Ochre", "Dune", "Searing",
            "Grit", "Sulfur", "Waste", "Clay", "Salt", "Flint", "Copper", "Gorge",
            "Dead", "Cracked"
        ],
        "roots": [
            "holm", "crag", "wash", "basin", "mesa", "canyon", "gulch", "gorge",
            "flat", "spire", "bluff", "hollow", "waste", "sink", "dune", "kiln",
            "pass", "quarry", "pit", "well", "spring", "shelf", "ridge", "vault",
            "vale", "reach"
        ],
        "suffixes": [
            "holm", "crag", "wash", "gorge", "post", "gate", "mark", "hold",
            "burg", "wick", "stead", "well", "reach", "dell", "fort", "pit",
            "sink", "basin", "tor", "point", "bluff", "scar", "wall", "stone",
            "ford", "ton"
        ],
    },
    BiomeType.FROZEN_TUNDRA: {
        "prefixes": [
            "Frost", "Rime", "Snow", "Ice", "Winter", "Cold", "Glacier", "Pale",
            "Boreal", "White", "Hail", "Chill", "Bleak", "North", "Drift", "Storm",
            "Freeze", "Iron", "Wolf", "Hoar", "Bear", "Grave", "Bitter", "Shard",
            "Dusk", "Silver"
        ],
        "roots": [
            "peak", "mere", "watch", "fort", "garde", "crag", "pass", "spire",
            "hold", "vault", "haven", "ridge", "bastion", "shelf", "gate", "tomb",
            "hollow", "fell", "tor", "chasm", "reach", "bluff", "pinnacle", "cliff",
            "mark", "waste"
        ],
        "suffixes": [
            "watch", "mere", "garde", "hold", "peak", "fort", "heim", "gate",
            "spire", "mount", "fell", "mark", "burg", "reach", "dell", "point",
            "cliff", "scar", "tor", "stone", "wall", "pass", "stead", "ton",
            "post", "haven"
        ],
    },
}


# Primary Industry Matrix per Biome
PRIMARY_INDUSTRIES: Dict[BiomeType, List[Dict[str, Any]]] = {
    BiomeType.RIVER_VALLEY: [
        {
            "name": "Riverine Breadbasket & Grain Elevators",
            "specialty": Commodity.GRAIN.value,
            "secondary": Commodity.TIMBER.value,
            "deficit": Commodity.SALT_SPICE.value,
            "surplus_inv": 240.0,
            "surplus_prod": 22.0,
            "deficit_inv": 12.0,
            "desc": "expanses of waving barley and bustling watermill dams",
        },
        {
            "name": "Flax Weavers & River Timbermills",
            "specialty": Commodity.TIMBER.value,
            "secondary": Commodity.GRAIN.value,
            "deficit": Commodity.IRON_ORE.value,
            "surplus_inv": 200.0,
            "surplus_prod": 18.0,
            "deficit_inv": 15.0,
            "desc": "whirring lumber flumes and flax curing pools along the riverbanks",
        },
    ],
    BiomeType.HIGHLAND_CRAGS: [
        {
            "name": "Deep Fissure Iron Mine & Smelters",
            "specialty": Commodity.IRON_ORE.value,
            "secondary": Commodity.WEAPONS.value,
            "deficit": Commodity.GRAIN.value,
            "surplus_inv": 260.0,
            "surplus_prod": 25.0,
            "deficit_inv": 50.0,
            "desc": "billowing stone blast furnaces and echoing iron pit-heads",
        },
        {
            "name": "Mountain Bastion Armory & Forges",
            "specialty": Commodity.WEAPONS.value,
            "secondary": Commodity.IRON_ORE.value,
            "deficit": Commodity.GRAIN.value,
            "surplus_inv": 130.0,
            "surplus_prod": 12.0,
            "deficit_inv": 45.0,
            "desc": "heavy hammerworks shaping polearms and plate beneath fortified battlements",
        },
    ],
    BiomeType.DEEP_FOREST: [
        {
            "name": "Virgin Redwood Lumber Camp & Sawpits",
            "specialty": Commodity.TIMBER.value,
            "secondary": Commodity.GRAIN.value,
            "deficit": Commodity.IRON_ORE.value,
            "surplus_inv": 250.0,
            "surplus_prod": 24.0,
            "deficit_inv": 12.0,
            "desc": "lofty timber trestles and sawdust mounds carved into ancient virgin forest",
        },
        {
            "name": "Charcoal Kilns & Wilderness Tool Smithies",
            "specialty": Commodity.WEAPONS.value,
            "secondary": Commodity.TIMBER.value,
            "deficit": Commodity.SALT_SPICE.value,
            "surplus_inv": 90.0,
            "surplus_prod": 9.0,
            "deficit_inv": 10.0,
            "desc": "smoldering earth mounds refining timber charcoal for forest ironworks",
        },
    ],
    BiomeType.COASTAL_ESTUARY: [
        {
            "name": "Sea Salt Wharves & Preservation Pans",
            "specialty": Commodity.SALT_SPICE.value,
            "secondary": Commodity.GRAIN.value,
            "deficit": Commodity.IRON_ORE.value,
            "surplus_inv": 220.0,
            "surplus_prod": 20.0,
            "deficit_inv": 14.0,
            "desc": "glittering shallow salt pans and fish-curing warehouses along the tidal muds",
        },
        {
            "name": "Maritime Spice Anchorage & Wharves",
            "specialty": Commodity.SALT_SPICE.value,
            "secondary": Commodity.WEAPONS.value,
            "deficit": Commodity.TIMBER.value,
            "surplus_inv": 210.0,
            "surplus_prod": 18.0,
            "deficit_inv": 20.0,
            "desc": "creaking timber piers receiving foreign merchant caravels laden with fragrant spices",
        },
    ],
    BiomeType.ARID_BADLANDS: [
        {
            "name": "Sulfur & Alum Extraction Pits",
            "specialty": Commodity.SALT_SPICE.value,
            "secondary": Commodity.IRON_ORE.value,
            "deficit": Commodity.GRAIN.value,
            "surplus_inv": 160.0,
            "surplus_prod": 15.0,
            "deficit_inv": 45.0,
            "desc": "stinging yellow pits gouged into sun-scorched clay and cracked shale",
        },
        {
            "name": "Badlands Quarry & Stonecutter Outpost",
            "specialty": Commodity.IRON_ORE.value,
            "secondary": Commodity.WEAPONS.value,
            "deficit": Commodity.TIMBER.value,
            "surplus_inv": 180.0,
            "surplus_prod": 16.0,
            "deficit_inv": 8.0,
            "desc": "wind-cut canyon quarries where heavy sandstone blocks and copper ores are hewn",
        },
    ],
    BiomeType.FROZEN_TUNDRA: [
        {
            "name": "Glacial Salt Caves & Trapper Post",
            "specialty": Commodity.SALT_SPICE.value,
            "secondary": Commodity.WEAPONS.value,
            "deficit": Commodity.GRAIN.value,
            "surplus_inv": 180.0,
            "surplus_prod": 16.0,
            "deficit_inv": 45.0,
            "desc": "subterranean ice grottoes crusted with rock salt and hung with cured pelt packs",
        },
        {
            "name": "Frost-Warden Garrison & Iron Sentry",
            "specialty": Commodity.WEAPONS.value,
            "secondary": Commodity.IRON_ORE.value,
            "deficit": Commodity.GRAIN.value,
            "surplus_inv": 110.0,
            "surplus_prod": 11.0,
            "deficit_inv": 45.0,
            "desc": "stone palisades wrapped in wolfskins guarding the desolate northern passes",
        },
    ],
}


class ProceduralCityFactory:
    """
    Assembles unique, biome-derived cities on the fly with no hardcoded templates.
    """
    _used_names: Set[str] = set()

    @classmethod
    def generate_unique_name(cls, biome: BiomeType, rng: random.Random) -> str:
        """
        Permutes prefixes, roots, and suffixes to compose a completely unique name.
        """
        table = BIOME_MORPHEMES[biome]
        prefixes = table["prefixes"]
        roots = table["roots"]
        suffixes = table["suffixes"]

        for _ in range(500):
            p = rng.choice(prefixes)
            r = rng.choice(roots)
            s = rng.choice(suffixes)

            # Smooth spelling intersections
            if p.lower().endswith(r.lower()[:2]):
                candidate = p + s
            elif r.lower().endswith(s.lower()[:2]):
                candidate = p + r
            else:
                candidate = p + r + s

            # Capitalize cleanly
            candidate = candidate.capitalize()
            if candidate not in cls._used_names and len(candidate) >= 5:
                cls._used_names.add(candidate)
                return candidate

        # Fallback suffixing if massive generation
        idx = len(cls._used_names) + 1
        name = f"{rng.choice(prefixes)}{rng.choice(roots)}-{idx}"
        cls._used_names.add(name)
        return name

    @classmethod
    def register_existing_name(cls, name: str):
        cls._used_names.add(name)

    @classmethod
    def create_city(
        cls,
        x: float,
        y: float,
        seed: int = 42,
        tier: SettlementTier = SettlementTier.OUTPOST,
        forced_name: Optional[str] = None,
        region_name: str = "",
        realm_id: str = "realm_home",
        realm_name: str = "",
    ) -> City:
        """
        Builds a brand-new City at coordinate (x, y).
        """
        ix = int(x) if float(x).is_integer() else int(round(x * 100))
        iy = int(y) if float(y).is_integer() else int(round(y * 100))
        sub_seed = (ix * 31337) ^ (iy * 7919) ^ seed
        rng = random.Random(sub_seed)

        biome = classify_biome(x, y, seed)
        name = forced_name or cls.generate_unique_name(biome, rng)

        # Roll Primary Industry
        ind_options = PRIMARY_INDUSTRIES[biome]
        industry = rng.choice(ind_options)

        specialty = industry["specialty"]
        deficit = industry["deficit"]

        # Base inventories and flows (raw commodities; refined goods derived in City.__post_init__)
        base_inv: Dict[str, float] = {
            Commodity.GRAIN.value: 60.0,
            Commodity.IRON_ORE.value: 20.0,
            Commodity.WEAPONS.value: 15.0,
            Commodity.TIMBER.value: 30.0,
            Commodity.SALT_SPICE.value: 15.0,
        }
        target_inv: Dict[str, float] = {
            Commodity.GRAIN.value: 100.0,
            Commodity.IRON_ORE.value: 50.0,
            Commodity.WEAPONS.value: 40.0,
            Commodity.TIMBER.value: 80.0,
            Commodity.SALT_SPICE.value: 40.0,
        }
        base_prod: Dict[str, float] = {c: 1.0 for c in RAW_COMMODITIES}
        base_cons: Dict[str, float] = {
            Commodity.GRAIN.value: 6.0,
            Commodity.IRON_ORE.value: 2.5,
            Commodity.WEAPONS.value: 1.5,
            Commodity.TIMBER.value: 3.0,
            Commodity.SALT_SPICE.value: 2.0,
        }
        base_prices: Dict[str, float] = {
            Commodity.GRAIN.value: 14.0,
            Commodity.IRON_ORE.value: 30.0,
            Commodity.WEAPONS.value: 60.0,
            Commodity.TIMBER.value: 18.0,
            Commodity.SALT_SPICE.value: 45.0,
        }
        elasticity: Dict[str, float] = {
            Commodity.GRAIN.value: 1.1,
            Commodity.IRON_ORE.value: 1.0,
            Commodity.WEAPONS.value: 1.2,
            Commodity.TIMBER.value: 1.0,
            Commodity.SALT_SPICE.value: 1.2,
        }

        # Apply industry specialization
        base_inv[specialty] = industry["surplus_inv"]
        target_inv[specialty] = round(industry["surplus_inv"] * 0.65, 1)
        base_prod[specialty] = industry["surplus_prod"]
        base_prices[specialty] = max(4.0, round(base_prices[specialty] * 0.55, 1))

        # Apply acute deficit
        base_inv[deficit] = industry["deficit_inv"]
        if deficit == Commodity.GRAIN.value:
            base_inv[deficit] = max(55.0, industry["deficit_inv"])
        base_prod[deficit] = 0.2
        base_prices[deficit] = round(base_prices[deficit] * 1.6, 1)
        elasticity[deficit] = 1.5

        # Ensure minimum Grain subsistence buffer
        base_inv[Commodity.GRAIN.value] = max(60.0, base_inv.get(Commodity.GRAIN.value, 60.0))

        # Distance-Weighted Civic Traits
        dist = math.hypot(x, y)
        traits: List[CivicTrait] = []
        if dist >= 3.0:
            frontier_pool = [
                CivicTrait.BOOMTOWN_SPECULATORS,
                CivicTrait.SMUGGLERS_COVE,
                CivicTrait.XENOPHOBIC_CLANS,
            ]
            traits.append(rng.choice(frontier_pool))
            if rng.random() < 0.65:
                leftover = [t for t in CivicTrait if t not in traits]
                traits.append(rng.choice(leftover))
        else:
            core_pool = [
                CivicTrait.FREE_SYNDIC,
                CivicTrait.CORRUPT_CUSTOMS,
                CivicTrait.MARTIAL_LAW,
            ]
            traits.append(rng.choice(core_pool))
            if rng.random() < 0.60:
                leftover = [t for t in CivicTrait if t not in traits]
                traits.append(rng.choice(leftover))

        # Demographic scaling based on tier
        if tier == SettlementTier.OUTPOST:
            pop = rng.randint(200, 380)
            prosperity = round(rng.uniform(25.0, 38.0), 1)
            wealth = round(rng.uniform(500.0, 850.0), 1)
        elif tier == SettlementTier.VILLAGE:
            pop = rng.randint(700, 1100)
            prosperity = round(rng.uniform(40.0, 55.0), 1)
            wealth = round(rng.uniform(900.0, 1400.0), 1)
        elif tier == SettlementTier.TOWN:
            pop = rng.randint(1200, 2200)
            prosperity = round(rng.uniform(55.0, 75.0), 1)
            wealth = round(rng.uniform(1400.0, 2400.0), 1)
        else:
            pop = rng.randint(3000, 5000)
            prosperity = round(rng.uniform(75.0, 92.0), 1)
            wealth = round(rng.uniform(3000.0, 5500.0), 1)

        # Dynamic Description Composer
        quirk_desc = traits[0].value if traits else "Independent Pioneer Governance"
        title_desc = f"{biome.value} {tier.value.lower()} of {name}, featuring {industry['desc']} ({quirk_desc})"

        city_id = f"city_{name.lower().replace(' ', '_').replace('-', '_')}"

        return City(
            city_id=city_id,
            name=name,
            title_desc=title_desc,
            x=x,
            y=y,
            biome=biome.value,
            region_name=region_name,
            realm_id=realm_id,
            realm_name=realm_name,
            inventory=dict(base_inv),
            target_inventory=dict(target_inv),
            base_production=dict(base_prod),
            base_consumption=dict(base_cons),
            current_production=dict(base_prod),
            current_consumption=dict(base_cons),
            base_prices=dict(base_prices),
            current_prices=dict(base_prices),
            elasticity=dict(elasticity),
            wealth=wealth,
            tier=tier,
            population=pop,
            prosperity=prosperity,
            civic_traits=traits,
            uncharted_leads=[],
        )


# ---------------------------------------------------------------------------
# 3. Compositional Character Generator (Mercenaries & NPCs)
# ---------------------------------------------------------------------------

CULTURAL_FIRST_NAMES = [
    "Haldor", "Maren", "Voss", "Kaelen", "Bruna", "Rowan", "Torvald", "Eldrin",
    "Sariel", "Orsino", "Celia", "Valerio", "Garin", "Boran", "Theron", "Alba",
    "Jarek", "Sylvia", "Korren", "Vareth", "Dain", "Mira", "Ragnor", "Lyra",
    "Sten", "Kester", "Morrigan", "Bram", "Ysolda", "Fenn", "Vond", "Garrick",
    "Senta", "Oskar", "Elspeth", "Cormac", "Brann", "Doran", "Kira", "Tova",
    "Gareth", "Wulf", "Janna", "Thalor", "Kallan", "Nesta", "Borgan", "Soren",
    "Eira", "Viggo", "Brant", "Olwen", "Sigurd", "Runa", "Tarn"
]

EPITHETS = [
    "Six-Fingers", "of the Ash-Fens", "the Unwashed", "Copper-Eye", "Iron-Jaw",
    "the Crow-Watcher", "Red-Hand", "of the Ford", "the Quiet", "Broken-Nose",
    "the Wolf-Catcher", "the Stoic", "the Swift", "of the Barrows", "the Mule-Tamer",
    "Black-Braid", "the Scarred", "One-Eye", "the Thirsty", "Long-Strider",
    "the Frugal", "the Wanderer", "of the High Tor", "the Fox", "the Cautious",
    "the Bull", "the Hawk", "Pale-Cheek", "the Oath-Keeper", "the Grinning",
    "of the Deepdelve", "the Miller's Son", "Broad-Shoulders", "the Gambler",
    "the Sullen", "Silver-Tongue", "the Boar", "of the Riverway", "the Watcher",
    "Grim-Face", "the Arrow-Breaker", "the Drifter", "Heavy-Hand", "the Night-Stalker",
    "the Unflinching", "of the Crags", "the Barrel-Chested", "Short-Temper",
    "the Silent", "the Sentinel"
]

BACKGROUND_ARCHETYPES = [
    {
        "title": "Disbanded Garrison Levy",
        "skill": 4,
        "wage": 4.0,
        "favored_traits": [MercenaryTrait.FRUGAL.value, MercenaryTrait.ARROW_SHY.value, MercenaryTrait.SUPERSTITIOUS.value],
        "desc": "A former border levy footman with a battered roundshield and hemp tunic.",
    },
    {
        "title": "Guild Caravan Guard",
        "skill": 6,
        "wage": 6.0,
        "favored_traits": [MercenaryTrait.OATHBOUND.value, MercenaryTrait.MULE_WHISPERER.value, MercenaryTrait.UNFLINCHING.value],
        "desc": "Hardened teamster guard accustomed to watching the timberline for ambushes.",
    },
    {
        "title": "Frontier Poacher",
        "skill": 5,
        "wage": 5.0,
        "favored_traits": [MercenaryTrait.FORAGER.value, MercenaryTrait.STICKY_FINGERED.value, MercenaryTrait.SUPERSTITIOUS.value],
        "desc": "A wiry woodsman armed with a recurve hunting bow and a brace of snare wires.",
    },
    {
        "title": "Disgraced Pit-Fighter",
        "skill": 8,
        "wage": 9.0,
        "favored_traits": [MercenaryTrait.BLOODTHIRSTY.value, MercenaryTrait.UNFLINCHING.value, MercenaryTrait.EXTORTIONIST.value],
        "desc": "Scarred arena veteran wielding a notched cleaver, hungry for coin and slaughter.",
    },
    {
        "title": "Deserter Sergeant",
        "skill": 7,
        "wage": 7.5,
        "favored_traits": [MercenaryTrait.VETERAN.value, MercenaryTrait.EXTORTIONIST.value, MercenaryTrait.HEAVY_DRINKER.value],
        "desc": "A cynical former sergeant who understands road formations and spear walls.",
    },
    {
        "title": "River Smuggler",
        "skill": 5,
        "wage": 5.5,
        "favored_traits": [MercenaryTrait.STICKY_FINGERED.value, MercenaryTrait.LOOSE_LIPPED.value, MercenaryTrait.GAMBLER.value],
        "desc": "A river carter who knows every hidden sandbar and tavern fence along the waterway.",
    },
    {
        "title": "Bounty Hunter",
        "skill": 7,
        "wage": 8.0,
        "favored_traits": [MercenaryTrait.UNFLINCHING.value, MercenaryTrait.OATHBOUND.value, MercenaryTrait.VETERAN.value],
        "desc": "A grim tracker in boiled leather with manacles and iron crossbow bolts.",
    },
    {
        "title": "Mountain Scout",
        "skill": 6,
        "wage": 6.5,
        "favored_traits": [MercenaryTrait.FORAGER.value, MercenaryTrait.BEAST_FEARING.value, MercenaryTrait.MULE_WHISPERER.value],
        "desc": "Sure-footed crag climber who navigates high scree passes and warns of avalanches.",
    },
]

DEMEANOR_TELLTALES = [
    "silently testing spear points against the hearth light, watchful of the doorway.",
    "methodically rolling knuckle-bones on the tavern table, counting coin with narrow eyes.",
    "nursing a tankard of bitter ale while polishing a notched blade with river silt.",
    "checking the fletchings on their arrows with calm, veteran detachment.",
    "arguing with a teamster over mule shoeing before turning to look you up and down.",
    "sitting in the shadows with an unlit clay pipe, hand resting near a sheathed dirk.",
    "carving a talisman from deer antler, muttering soft wards under their breath.",
    "standing by the hearth rubbing a stiff sword arm, inspecting passing merchants.",
]


class ProceduralCharacterFactory:
    """
    Compositional character assembler for mercenaries, guards, and road agents.
    """
    _used_names: Set[str] = set()

    @classmethod
    def generate_mercenary(
        cls,
        origin_city_id: str = "oakhaven",
        day: int = 1,
        idx: int = 1,
        seed: Optional[int] = None,
    ) -> Mercenary:
        sub_seed = (hash(origin_city_id) + day * 101 + idx * 7919) if seed is None else seed
        rng = random.Random(sub_seed)

        # Cultural Name & Epithet
        first = rng.choice(CULTURAL_FIRST_NAMES)
        epithet = rng.choice(EPITHETS)
        full_name = f"{first} {epithet}"

        # If name used, retry with alternate epithet
        if full_name in cls._used_names:
            epithet = rng.choice([e for e in EPITHETS if e != epithet])
            full_name = f"{first} {epithet}"
        cls._used_names.add(full_name)

        # Background archetype
        bg = rng.choice(BACKGROUND_ARCHETYPES)
        base_skill = bg["skill"]
        base_wage = bg["wage"]
        desc = bg["desc"]

        # Variation
        skill_jitter = rng.choice([-1, 0, 0, 1])
        combat_skill = max(3, min(10, base_skill + skill_jitter))
        wage_jitter = round(rng.uniform(-0.5, 1.0), 1)
        daily_wage = max(2.5, round(base_wage + wage_jitter, 1))

        # First impression demeanor
        telltale = rng.choice(DEMEANOR_TELLTALES)
        first_impression = f"{full_name} is {desc} You find them {telltale}"

        # Trait composition: Guarantee 3-4 traits across functional pools
        traits: List[str] = []
        # Favored trait from background
        fav = rng.choice(bg["favored_traits"])
        traits.append(fav)

        # Financial trait
        fin_pool = [t for t in TRAIT_CATEGORIES["financial"] if t not in traits]
        traits.append(rng.choice(fin_pool))

        # Combat nerve trait
        cbt_pool = [t for t in TRAIT_CATEGORIES["combat"] if t not in traits]
        traits.append(rng.choice(cbt_pool))

        # Quirk trait
        if rng.random() < 0.65 or len(traits) < 3:
            qrk_pool = [t for t in TRAIT_CATEGORIES["quirks"] if t not in traits]
            traits.append(rng.choice(qrk_pool))

        merc_id = f"merc_{origin_city_id}_{idx}_{day}_{rng.randint(100, 999)}"

        return Mercenary(
            merc_id=merc_id,
            name=full_name,
            daily_wage=daily_wage,
            combat_skill=combat_skill,
            morale=85,
            traits=traits,
            discovered_traits=set(),  # Complete fog-of-war on hire
            origin_city=origin_city_id,
            description=desc,
            first_impression=first_impression,
            days_with_player=0,
            revealed_reasons={},
        )

    @classmethod
    def generate_city_roster(
        cls,
        city_id: str,
        day: int,
        count: int = 3,
        seed: Optional[int] = None,
    ) -> List[Mercenary]:
        return [
            cls.generate_mercenary(city_id, day=day, idx=i, seed=seed)
            for i in range(1, count + 1)
        ]


def derive_road_terrain(city_a: City, city_b: City, seed: int = 42) -> RoadTerrain:
    """Derives physical road terrain from connected settlement biomes and elevations."""
    b_a = getattr(city_a, "biome", "")
    b_b = getattr(city_b, "biome", "")
    elev_a, _, _ = get_terrain_metrics(city_a.x, city_a.y, seed)
    elev_b, _, _ = get_terrain_metrics(city_b.x, city_b.y, seed)
    avg_elev = (elev_a + elev_b) / 2.0

    if b_a in ["Highland Crags", "Frozen Tundra"] or b_b in ["Highland Crags", "Frozen Tundra"] or avg_elev > 0.60:
        return RoadTerrain.CRAG_HIGHLANDS
    if b_a in ["Coastal Estuary", "Arid Badlands"] or b_b in ["Coastal Estuary", "Arid Badlands"]:
        return RoadTerrain.FEN_MARSHLAND
    if b_a == "Deep Forest" or b_b == "Deep Forest":
        return RoadTerrain.DEEP_TIMBER
    return RoadTerrain.VALLEY_FLATLANDS


def derive_road_crossing(
    city_a: City,
    city_b: City,
    road_quality: float,
    seed: int = 42,
    is_frontier: bool = False,
) -> Tuple[CrossingType, BridgeStatus, str]:
    """
    Derives physical water crossing and bridge status at the 50% midpoint.
    Enforces the Uncharted Frontier Rule: low-quality frontier roads with DEEP_RIVER
    are initialized as PRIMITIVE_FERRY, never DESTROYED.
    """
    roll = deterministic_hash(city_a.x + city_b.x, city_a.y + city_b.y, seed, salt=777)

    if roll < 0.35:
        return CrossingType.NONE, BridgeStatus.INTACT_BRIDGE, ""

    river_names = ["Whispering Waters", "Serpent Run", "Coldwater Reach", "Boras Torrent", "Mistveil Flume", "King's Flood"]
    r_idx = int(deterministic_hash(city_a.x, city_b.y, seed, salt=888) * len(river_names)) % len(river_names)
    river_name = river_names[r_idx]

    if roll < 0.70:
        status = BridgeStatus.INTACT_BRIDGE if road_quality > 0.65 else BridgeStatus.UNBRIDGED_FORD
        return CrossingType.SHALLOW_FORD, status, river_name

    # Deep river
    if is_frontier or road_quality < 0.35:
        status = BridgeStatus.PRIMITIVE_FERRY
    elif road_quality >= 0.65:
        status = BridgeStatus.INTACT_BRIDGE
    else:
        status = BridgeStatus.PRIMITIVE_FERRY

    return CrossingType.DEEP_RIVER, status, river_name


def derive_road_pontage(
    crossing_type: CrossingType,
    bridge_status: BridgeStatus,
    tier_a: SettlementTier,
    tier_b: SettlementTier,
) -> Tuple[PontageStatus, float, float]:
    """
    Derives pontage charter status, base toll rate, and initial maintenance fund.
    """
    if bridge_status != BridgeStatus.INTACT_BRIDGE or crossing_type == CrossingType.NONE:
        return PontageStatus.FREE_UNTOLL, 0.0, 0.0

    is_chartered = (tier_a in (SettlementTier.TOWN, SettlementTier.METROPOLIS) or 
                    tier_b in (SettlementTier.TOWN, SettlementTier.METROPOLIS))
    if not is_chartered:
        return PontageStatus.FREE_UNTOLL, 0.0, 0.0

    base_toll = 12.0 if (tier_a == SettlementTier.METROPOLIS or tier_b == SettlementTier.METROPOLIS) else 8.0
    fund = 40.0 if base_toll >= 12.0 else 25.0
    return PontageStatus.HONEST_MAINTENANCE, base_toll, fund


# ---------------------------------------------------------------------------
# 5. Procedural Merchant Guilds & Branch Networks
# ---------------------------------------------------------------------------

GUILD_PREFIXES = [
    "Rowen", "Milone", "Vaelis", "Iron-Spire", "Amber-Coast",
    "Silver-Scale", "River-Guild", "High-Reach", "Northern-Crown",
    "Gilded-Cask", "Black-Iron", "Sun-Crown"
]

GUILD_SUFFIXES = [
    "Fellowship", "Combine", "Cartel", "Syndicate",
    "Consortium", "Trading Company", "Charter Guild", "Merchants-Adventurers"
]

GUILD_MOTTOS = [
    "Weight of the Sheaf, Honour of the Seal.",
    "Tempered by Flame, Forged in Silver.",
    "By Oar, Sail, and Salted Gold.",
    "Faith in the Scale, Swiftness in the Ledger.",
    "First on the Frontier, Last to Yield.",
    "Gold Flowing Where Rivers Cannot.",
    "The True Measure of Honest Coin.",
]


def generate_procedural_guilds(world: Any, seed: int = 42) -> Dict[str, Any]:
    """
    Generates 2 to 3 distinct MerchantGuild syndicates with HQs, branches,
    ethos, specialty commodities, and assigned AI rival caravans.
    """
    from .guilds import MerchantGuild, GuildEthos

    guilds: Dict[str, MerchantGuild] = {}
    cities = list(world.cities.values())

    # Canonical world check: oakhaven, kraghold, dunmere, vaelis
    canonical_ids = {"oakhaven", "kraghold", "dunmere", "vaelis"}
    if canonical_ids.issubset(set(world.cities.keys())):
        g1 = MerchantGuild(
            guild_id="guild_rowen",
            name="The Rowen Fellowship",
            motto="Weight of the Sheaf, Honour of the Seal.",
            ethos=GuildEthos.BANKING_SYNDICATE,
            specialty_commodity=Commodity.GRAIN.value,
            headquarters_city_id="oakhaven",
            branch_city_ids=["dunmere", "vaelis"],
            rival_caravan_ids=["caravan_boras"],
            treasury_wealth=6500.0,
        )
        g2 = MerchantGuild(
            guild_id="guild_iron_spire",
            name="The Iron-Spire Consortium",
            motto="Tempered by Flame, Forged in Silver.",
            ethos=GuildEthos.MONOPOLY_CARTEL,
            specialty_commodity=Commodity.WEAPONS.value,
            headquarters_city_id="kraghold",
            branch_city_ids=["dunmere"],
            rival_caravan_ids=["caravan_alden"],
            treasury_wealth=8000.0,
        )
        g3 = MerchantGuild(
            guild_id="guild_milone",
            name="The Milone Maritime Combine",
            motto="By Oar, Sail, and Salted Gold.",
            ethos=GuildEthos.FRONTIER_PIONEERS,
            specialty_commodity=Commodity.SALT_SPICE.value,
            headquarters_city_id="vaelis",
            branch_city_ids=["oakhaven"],
            rival_caravan_ids=["caravan_gilded"],
            treasury_wealth=7200.0,
        )
        guilds[g1.guild_id] = g1
        guilds[g2.guild_id] = g2
        guilds[g3.guild_id] = g3

        for g in guilds.values():
            generate_guild_supply_contracts(g, world, day=1)
        return guilds

    # Procedural world generation (exclude border gates from guild branches)
    non_gate_cities = [c for c in cities if c.tier != SettlementTier.BORDER_GATE]
    towns = [c for c in non_gate_cities if c.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)]
    if len(towns) < 2:
        towns = sorted(non_gate_cities, key=lambda c: c.population, reverse=True)[:4]

    commodities = list(RAW_COMMODITIES)
    ethoses = list(GuildEthos)

    num_guilds = min(3, max(2, len(towns)))
    for i in range(num_guilds):
        hq_city = towns[i % len(towns)]
        branch_candidates = [c.city_id for c in non_gate_cities if c.city_id != hq_city.city_id]
        branch_count = min(2, len(branch_candidates))
        branch_ids = branch_candidates[:branch_count]

        pref_idx = int(deterministic_hash(i, 0, seed, salt=123) * len(GUILD_PREFIXES)) % len(GUILD_PREFIXES)
        suff_idx = int(deterministic_hash(i, 0, seed, salt=456) * len(GUILD_SUFFIXES)) % len(GUILD_SUFFIXES)
        motto_idx = int(deterministic_hash(i, 0, seed, salt=789) * len(GUILD_MOTTOS)) % len(GUILD_MOTTOS)

        guild_name = f"The {GUILD_PREFIXES[pref_idx]} {GUILD_SUFFIXES[suff_idx]}"
        gid = f"guild_{GUILD_PREFIXES[pref_idx].lower().replace('-', '_')}_{i+1}"
        ethos = ethoses[i % len(ethoses)]
        comm = commodities[(i * 2) % len(commodities)]

        mg = MerchantGuild(
            guild_id=gid,
            name=guild_name,
            motto=GUILD_MOTTOS[motto_idx],
            ethos=ethos,
            specialty_commodity=comm,
            headquarters_city_id=hq_city.city_id,
            branch_city_ids=branch_ids,
            rival_caravan_ids=[],
            treasury_wealth=5000.0 + (i * 1200.0),
        )
        guilds[gid] = mg
        generate_guild_supply_contracts(mg, world, day=1)

    return guilds


def generate_guild_supply_contracts(guild: Any, world: Any, day: int = 1) -> List[Any]:
    """
    Populates active commercial delivery contracts for a merchant guild.
    """
    from .guilds import GuildContract

    guild.active_contracts = []
    if not guild.branch_city_ids:
        return guild.active_contracts

    dest_city_id = guild.branch_city_ids[0]
    c1 = GuildContract(
        contract_id=f"contract_{guild.guild_id}_01",
        guild_id=guild.guild_id,
        origin_city_id=guild.headquarters_city_id,
        target_city_id=dest_city_id,
        commodity=guild.specialty_commodity,
        quantity=20.0,
        bonus_multiplier=0.20,
        standing_reward=1,
        issued_day=day,
        deadline_day=day + 10,
        completed=False,
    )
    guild.active_contracts.append(c1)

    if len(guild.branch_city_ids) > 1:
        dest_city_2 = guild.branch_city_ids[1]
        c2 = GuildContract(
            contract_id=f"contract_{guild.guild_id}_02",
            guild_id=guild.guild_id,
            origin_city_id=guild.headquarters_city_id,
            target_city_id=dest_city_2,
            commodity=Commodity.GRAIN.value if guild.specialty_commodity != Commodity.GRAIN.value else Commodity.TIMBER.value,
            quantity=25.0,
            bonus_multiplier=0.20,
            standing_reward=1,
            issued_day=day,
            deadline_day=day + 12,
            completed=False,
        )
        guild.active_contracts.append(c2)

    return guild.active_contracts


# ---------------------------------------------------------------------------
# 6. Regional Trade Clusters & Provincial Settlement Networks
# ---------------------------------------------------------------------------

REGION_PROVINCE_NAMES: Dict[BiomeType, List[str]] = {
    BiomeType.RIVER_VALLEY: [
        "The Oakhaven Valley", "The Sun-Vale Basin", "The Alder-Reach Marches",
        "The Broad-Meadow Dale", "The Amber-Flume Lowlands", "The Silver-Run Estuary",
        "The Fair-Brook Reach", "The Green-Hollow Vale", "The Sweet-Water Basin",
    ],
    BiomeType.HIGHLAND_CRAGS: [
        "The High-Krag Marches", "The Iron-Peak Defiles", "The Cinder-Spire Basin",
        "The Flint-Gorge Heights", "The Anvil-Crag Highlands", "The Storm-Rook Fells",
        "The Grey-Vault Chasm", "The Granite-Scarp Gap", "The Black-Tor Ridge",
    ],
    BiomeType.DEEP_FOREST: [
        "The Great Sylvan Weald", "The Shadow-Bough Timberland", "The Fern-Glade Holt",
        "The Elder-Bark Canopy", "The Moss-Weald Thicket", "The Dusk-Wood Dene",
        "The Bramble-Fell Frith", "The Raven-Coed Woods", "The Stag-Hollow Copse",
    ],
    BiomeType.COASTAL_ESTUARY: [
        "The Seld Estuary", "The Pearl-Sound Reach", "The Mist-Bay Anchorage",
        "The Brine-Channel Shoals", "The Tide-Reach Narrows", "The Coral-Wharf Sound",
        "The Sea-Gate Fleetway", "The Gull-Cove Lagoon", "The Wave-Crest Strand",
    ],
    BiomeType.ARID_BADLANDS: [
        "The Red-Mesa Marches", "The Ochre-Canyon Wash", "The Rust-Clay Basin",
        "The Cinder-Kiln Wastes", "The Bleak-Gulch Flats", "The Scorched-Sink Gap",
        "The Sulfur-Spire Desert", "The Sand-Waste Barrens", "The Flint-Gorge Badlands",
    ],
    BiomeType.FROZEN_TUNDRA: [
        "The Frost-Spire Fells", "The Ice-Grotto Barrens", "The Glacial-Mark Tundra",
        "The Cold-Barrow Steppes", "The White-Warden Marches", "The Iron-Frost Wastes",
        "The Snow-Peak Expanses", "The Polar-Rift Desolation", "The Rime-Hallow Taiga",
    ],
}

_used_region_names: Set[str] = set()


def generate_region_name(biome: BiomeType, rng: random.Random) -> str:
    """Returns a unique, atmospheric provincial name for a trade cluster."""
    pool = REGION_PROVINCE_NAMES.get(biome, REGION_PROVINCE_NAMES[BiomeType.RIVER_VALLEY])
    available = [n for n in pool if n not in _used_region_names]
    if available:
        chosen = rng.choice(available)
        _used_region_names.add(chosen)
        return chosen
    base = rng.choice(pool)
    name = f"{base} {rng.randint(2, 9)}"
    _used_region_names.add(name)
    return name


class ProceduralClusterFactory:
    """
    Assembles a Regional Trade Cluster of 2 to 4 interconnected settlements,
    complete with high-quality intra-cluster highways, local AI rival caravans,
    and a living merchant guild presence.
    """

    @classmethod
    def create_cluster(
        cls,
        gateway_x: int,
        gateway_y: int,
        origin_city_id: str,
        world: Any,
        seed: int = 42,
        day: int = 1,
        gateway_name: Optional[str] = None,
        preferred_size: Optional[int] = None,
        ledger: Optional[Any] = None,
    ) -> Tuple[City, Road, List[City], List[Road]]:
        from .economy import EconomyEngine
        from .agents import RivalCaravan
        from .guilds import MerchantGuild, GuildEthos

        sub_seed = (gateway_x * 4391) ^ (gateway_y * 8273) ^ seed
        rng = random.Random(sub_seed)

        biome = classify_biome(gateway_x, gateway_y, seed)
        region_name = generate_region_name(biome, rng)

        # Cluster size: 2 to 4 settlements
        cluster_size = preferred_size if preferred_size in (2, 3, 4) else rng.randint(2, 4)

        # Coordinate selection for cluster settlements around the gateway
        cluster_coords: List[Tuple[int, int]] = [(gateway_x, gateway_y)]
        potential_offsets = [
            (0, 1), (1, 0), (0, -1), (-1, 0),
            (1, 1), (-1, 1), (1, -1), (-1, -1),
            (0, 2), (2, 0), (0, -2), (-2, 0),
        ]
        rng.shuffle(potential_offsets)
        for dx, dy in potential_offsets:
            cx, cy = gateway_x + dx, gateway_y + dy
            if world.get_city_at(cx, cy) is None and (cx, cy) not in cluster_coords:
                cluster_coords.append((cx, cy))
                if len(cluster_coords) >= cluster_size:
                    break

        actual_size = len(cluster_coords)

        # Assign tiers: 1 Hub (TOWN or METROPOLIS) + satellites (TOWN, VILLAGE, OUTPOST)
        hub_idx = 1 if actual_size > 1 and rng.random() < 0.5 else 0
        tiers: List[SettlementTier] = []
        for i in range(actual_size):
            if i == hub_idx:
                tiers.append(SettlementTier.METROPOLIS if (actual_size >= 3 and rng.random() < 0.3) else SettlementTier.TOWN)
            else:
                sat_pool = [SettlementTier.TOWN, SettlementTier.VILLAGE, SettlementTier.VILLAGE, SettlementTier.OUTPOST]
                tiers.append(rng.choice(sat_pool))

        # Generate settlements
        cluster_cities: List[City] = []
        for i, (cx, cy) in enumerate(cluster_coords):
            forced_n = gateway_name if (i == 0 and gateway_name) else None
            tier = tiers[i]
            city = ProceduralCityFactory.create_city(
                x=cx,
                y=cy,
                seed=seed,
                tier=tier,
                forced_name=forced_n,
                region_name=region_name,
            )
            city.region_name = region_name
            city.discovered_day = day
            city.grace_period_until_day = day + 15
            city.inventory[Commodity.GRAIN.value] = max(60.0, city.inventory.get(Commodity.GRAIN.value, 60.0))

            ProceduralCityFactory.register_existing_name(city.name)
            world.cities[city.city_id] = city
            cluster_cities.append(city)
            EconomyEngine.update_all_prices(city)

        gateway_city = cluster_cities[0]
        hub_city = cluster_cities[hub_idx]

        # Established Intra-Cluster Roads (Quality: 0.65-0.90, Danger: 0.08-0.25, Intact Bridges)
        cluster_roads: List[Road] = []
        connected_pairs: Set[Tuple[str, str]] = set()

        def add_intra_road(ca: City, cb: City):
            pair_key = tuple(sorted([ca.city_id, cb.city_id]))
            if pair_key in connected_pairs or ca.city_id == cb.city_id:
                return
            connected_pairs.add(pair_key)

            dist_euclid = math.hypot(cb.x - ca.x, cb.y - ca.y)
            dist_days = max(2.0, round(dist_euclid * 2.2, 1))
            quality = round(rng.uniform(0.68, 0.88), 3)
            danger = round(rng.uniform(0.08, 0.22), 3)

            terrain = derive_road_terrain(ca, cb, seed)
            crossing, _, r_river = derive_road_crossing(ca, cb, quality, seed, is_frontier=False)
            b_status = BridgeStatus.INTACT_BRIDGE
            p_status, p_base, p_fund = derive_road_pontage(crossing, b_status, ca.tier, cb.tier)

            road_id = f"road_{ca.city_id}_{cb.city_id}"
            r_name = f"The {ca.name}-{cb.name} Highway"
            road = Road(
                road_id=road_id,
                name=r_name,
                city_a=ca.city_id,
                city_b=cb.city_id,
                distance_days=dist_days,
                road_quality=quality,
                danger_level=danger,
                terrain_type=terrain,
                crossing_type=crossing,
                bridge_status=b_status,
                crossing_river_name=r_river,
                pontage_status=p_status,
                pontage_toll_base=p_base,
                maintenance_fund=p_fund,
            )
            world.roads[road_id] = road
            cluster_roads.append(road)

        # Connect intra-cluster: Hub connects to all satellites, plus a cycle ring if size >= 3
        for i, city in enumerate(cluster_cities):
            if i != hub_idx:
                add_intra_road(hub_city, city)
        if actual_size >= 3:
            for i in range(actual_size):
                add_intra_road(cluster_cities[i], cluster_cities[(i + 1) % actual_size])

        # Connect Gateway city back to origin via rough frontier trail
        origin = world.get_city(origin_city_id)
        dist_euclid = math.hypot(gateway_city.x - origin.x, gateway_city.y - origin.y)
        dist_days = max(3.5, round(dist_euclid * 3.0, 1))
        quality = max(0.15, min(0.30, round(rng.uniform(0.18, 0.28), 3)))
        danger = max(0.65, min(0.90, round(rng.uniform(0.68, 0.85), 3)))

        terrain = derive_road_terrain(origin, gateway_city, seed)
        crossing, b_status, r_river = derive_road_crossing(origin, gateway_city, quality, seed, is_frontier=True)
        p_status, p_base, p_fund = derive_road_pontage(crossing, b_status, origin.tier, gateway_city.tier)

        connector_road_id = f"road_{origin.city_id}_{gateway_city.city_id}"
        connector_road = Road(
            road_id=connector_road_id,
            name=f"The {gateway_city.name} Wild Trail",
            city_a=origin.city_id,
            city_b=gateway_city.city_id,
            distance_days=dist_days,
            road_quality=quality,
            danger_level=danger,
            terrain_type=terrain,
            crossing_type=crossing,
            bridge_status=b_status,
            crossing_river_name=r_river,
            pontage_status=p_status,
            pontage_toll_base=p_base,
            maintenance_fund=p_fund,
        )
        world.roads[connector_road_id] = connector_road

        # Spawn 1-2 native AI Rival Caravans
        if not hasattr(world, "caravans"):
            world.caravans = []

        caravan_names = [
            f"{hub_city.name} Wheel & Cart",
            f"{region_name} River Barges",
            f"{gateway_city.name} Overland Company",
            f"{hub_city.name} Merchant League",
        ]
        num_caravans = rng.randint(1, 2)
        for c_idx in range(num_caravans):
            cid = f"caravan_{hub_city.city_id}_{c_idx + 1}_{day}"
            c_name = caravan_names[c_idx % len(caravan_names)]
            rc = RivalCaravan(
                caravan_id=cid,
                name=c_name,
                start_city=hub_city.city_id if c_idx == 0 else gateway_city.city_id,
                gold=round(rng.uniform(500.0, 800.0), 1),
                capacity=round(rng.uniform(100.0, 150.0), 1),
                preferred_commodities=[c.value for c in Commodity],
            )
            world.caravans.append(rc)

        # Merchant Guild presence in cluster
        guild_id = f"guild_{region_name.lower().replace(' ', '_').replace('-', '_')}"
        if guild_id not in world.guilds:
            satellite_ids = [c.city_id for c in cluster_cities if c.city_id != hub_city.city_id]
            g_ethos = rng.choice(list(GuildEthos))
            g_comm = rng.choice([c.value for c in Commodity])
            mg = MerchantGuild(
                guild_id=guild_id,
                name=f"{region_name} Syndic",
                motto="From Local Soil, Bound in Common Wealth.",
                ethos=g_ethos,
                specialty_commodity=g_comm,
                headquarters_city_id=hub_city.city_id,
                branch_city_ids=satellite_ids[:2],
                rival_caravan_ids=[rc.caravan_id for rc in world.caravans if rc.current_city in [c.city_id for c in cluster_cities]],
                treasury_wealth=6000.0,
            )
            world.guilds[guild_id] = mg
            generate_guild_supply_contracts(mg, world, day=day)

        # Initialize outer leads on each city in the cluster
        for c in cluster_cities:
            world.get_uncharted_leads(c.city_id)

        # Record Causal Event if ledger provided
        if ledger:
            disc_event = ledger.record_event(
                day=day,
                parent_event_id=None,
                location_id=gateway_city.city_id,
                event_type="REGIONAL_CLUSTER_DISCOVERED",
                mechanical_delta={
                    "origin_city_id": origin.city_id,
                    "gateway_city_id": gateway_city.city_id,
                    "region_name": region_name,
                    "cluster_size": actual_size,
                    "cluster_cities": [c.city_id for c in cluster_cities],
                    "cluster_roads": [r.road_id for r in cluster_roads],
                    "connector_road_id": connector_road.road_id,
                },
                truth_summary=(
                    f"Pathfinders connecting {origin.name} broke through the wilderness frontier, "
                    f"discovering the gateway town of {gateway_city.name} and the established provincial "
                    f"network of {region_name} ({actual_size} interconnected settlements)!"
                ),
                discovered_by_player=True,
                actors_involved=[origin.name, gateway_city.name, "Pathfinders", region_name],
            )
            event_id = disc_event.event_id
            gateway_city.set_cause("population", event_id)
            gateway_city.set_cause("tier", event_id)
            connector_road.set_cause("danger_level", event_id)

        return gateway_city, connector_road, cluster_cities, cluster_roads


# ---------------------------------------------------------------------------
# 7. Sovereign Realms, Fortified Border Gates, & Dynamic Country Generation
# ---------------------------------------------------------------------------

REALM_POLITY_TITLES: Dict[RealmSize, List[str]] = {
    RealmSize.PETTY_MARCH: [
        "The Margraviate of", "The Barony of", "The Free March of",
        "The County of", "The Frontier Lordship of", "The Border Palatinate of",
    ],
    RealmSize.DUCHY: [
        "The Grand Duchy of", "The Principality of", "The Trade League of",
        "The Electorate of", "The Crown March of", "The River Confederacy of",
    ],
    RealmSize.GRAND_KINGDOM: [
        "The Grand Kingdom of", "The High Empire of", "The Sovereign Crown of",
        "The Great Commonwealth of", "The Golden Realm of", "The Imperial League of",
    ],
}

REALM_PROPER_NAMES = [
    "Kaelen", "Vaelor", "Trenny", "Ploania", "Winfiel", "Svernel", "Lenos",
    "Ruvik", "Aldermark", "Bramhold", "Ostmark", "Valenwood", "Haldoria",
    "Mirefall", "Corvus", "Seldor", "Thornmark", "Nordenheim", "Verenia",
    "Drakemoor", "Cindermarch", "Solen", "Galdria", "Kestrel", "Tarnholm",
]

BORDER_GATE_PREFIXES = [
    "High-March", "River-Chain", "Iron-Gate", "Coldwater", "Ash-Pass",
    "Red-Stone", "Timber-Wall", "Toll-Bridge", "Crown-Watch", "Wolf-Crag",
    "Salt-Chain", "Mire-Ford", "Frost-Bastion", "Alder-Wall", "Black-Portcullis",
]

BORDER_GATE_SUFFIXES = [
    "Border Keep", "Crossing", "Customs Bastion", "Chain-Gate",
    "Tollhouse", "Barbican", "Frontier Gate", "March Fort",
]

_used_realm_names: Set[str] = set()
_used_gate_names: Set[str] = set()


def _direction_vector(direction: str) -> Tuple[int, int]:
    mapping = {
        "north": (0, 1),
        "south": (0, -1),
        "east": (1, 0),
        "west": (-1, 0),
        "northeast": (1, 1),
        "northwest": (-1, 1),
        "southeast": (1, -1),
        "southwest": (-1, -1),
    }
    return mapping.get(direction.lower(), (1, 0))


class ProceduralRealmFactory:
    """
    Generates sovereign Realms of varying size (Petty March, Duchy, Grand Kingdom)
    and wealth (Impoverished, Modest, Opulent), along with fortified BORDER_GATE
    nodes. Foreign realms remain ungenerated metadata stubs until crossed!
    """

    @classmethod
    def reset_name_registries(cls):
        _used_realm_names.clear()
        _used_gate_names.clear()

    @classmethod
    def register_realm_name(cls, name: str):
        _used_realm_names.add(name)

    @classmethod
    def register_gate_name(cls, name: str):
        _used_gate_names.add(name)

    @classmethod
    def generate_realm_name(cls, size: RealmSize, rng: random.Random) -> str:
        titles = REALM_POLITY_TITLES.get(size, REALM_POLITY_TITLES[RealmSize.DUCHY])
        avail_roots = [r for r in REALM_PROPER_NAMES if not any(r in used for used in _used_realm_names)]
        root = rng.choice(avail_roots) if avail_roots else f"{rng.choice(REALM_PROPER_NAMES)}-{len(_used_realm_names) + 1}"
        name = f"{rng.choice(titles)} {root}"
        _used_realm_names.add(name)
        return name

    @classmethod
    def generate_gate_name(cls, rng: random.Random) -> str:
        for _ in range(100):
            cand = f"The {rng.choice(BORDER_GATE_PREFIXES)} {rng.choice(BORDER_GATE_SUFFIXES)}"
            if cand not in _used_gate_names:
                _used_gate_names.add(cand)
                return cand
        cand = f"The Frontier Gatehouse {len(_used_gate_names) + 1}"
        _used_gate_names.add(cand)
        return cand

    @classmethod
    def create_foreign_realm_stub(
        cls,
        anchor_x: float,
        anchor_y: float,
        direction: str,
        seed: int = 42,
        realm_id: Optional[str] = None,
        forced_name: Optional[str] = None,
        forced_ethos: Optional[RealmEthos] = None,
        forced_size: Optional[RealmSize] = None,
        forced_wealth: Optional[RealmWealth] = None,
        forced_contraband: Optional[List[str]] = None,
        forced_shortages: Optional[List[str]] = None,
    ) -> Realm:
        """
        Creates an ungenerated Foreign Realm stub beyond a BORDER_GATE.
        No cities or roads are spawned until the player crosses the gate!
        """
        ix = int(round(anchor_x * 10))
        iy = int(round(anchor_y * 10))
        rng = random.Random((ix * 9973) ^ (iy * 6131) ^ seed ^ 0x5A5A)

        biome = classify_biome(anchor_x, anchor_y, seed)
        size = forced_size or rng.choices(
            [RealmSize.PETTY_MARCH, RealmSize.DUCHY, RealmSize.GRAND_KINGDOM],
            weights=[0.30, 0.45, 0.25],
            k=1,
        )[0]
        wealth_tier = forced_wealth or rng.choices(
            [RealmWealth.IMPOVERISHED, RealmWealth.MODEST, RealmWealth.OPULENT],
            weights=[0.30, 0.45, 0.25],
            k=1,
        )[0]
        ethos = forced_ethos or rng.choice(list(RealmEthos))
        name = forced_name or cls.generate_realm_name(size, rng)
        cls.register_realm_name(name)

        rid = realm_id or f"realm_{name.lower().replace('the ', '').replace(' ', '_').replace('-', '_')}_{abs(ix)}_{abs(iy)}"

        # Entry visa fee & surety bond scale with RealmWealth and RealmSize
        if wealth_tier == RealmWealth.IMPOVERISHED:
            visa_cost = round(rng.uniform(25.0, 35.0), 1)
            bond_amt = round(rng.uniform(60.0, 85.0), 1)
        elif wealth_tier == RealmWealth.OPULENT:
            visa_cost = round(rng.uniform(60.0, 85.0), 1)
            bond_amt = round(rng.uniform(140.0, 180.0), 1)
        else:
            visa_cost = round(rng.uniform(40.0, 55.0), 1)
            bond_amt = round(rng.uniform(95.0, 120.0), 1)

        requires_surety = ethos in (RealmEthos.STRICT_CHANCERY, RealmEthos.XENOPHOBIC)

        # Contraband rules
        if forced_contraband is not None:
            contraband = list(forced_contraband)
        elif ethos == RealmEthos.MARTIAL_LAW:
            contraband = [Commodity.WEAPONS.value]
            if wealth_tier == RealmWealth.IMPOVERISHED or biome in (BiomeType.FROZEN_TUNDRA, BiomeType.ARID_BADLANDS):
                contraband.append(Commodity.GRAIN.value)
        elif ethos == RealmEthos.XENOPHOBIC and rng.random() < 0.40:
            contraband = [Commodity.WEAPONS.value]
        else:
            contraband = []

        # Rumored shortages derived from biome deficits
        if forced_shortages is not None:
            shortages = list(forced_shortages)
        else:
            biome_deficits = [ind["deficit"] for ind in PRIMARY_INDUSTRIES.get(biome, [])]
            shortage_pool = list(dict.fromkeys(biome_deficits + [Commodity.GRAIN.value, Commodity.SALT_SPICE.value, Commodity.IRON_ORE.value]))
            shortages = shortage_pool[:2]

        size_flavor = {
            RealmSize.PETTY_MARCH: "a compact frontier polity of only a couple of fortified towns",
            RealmSize.DUCHY: "an established duchy spanning three to four bustling highway hubs",
            RealmSize.GRAND_KINGDOM: "a sprawling grand kingdom of five to six walled cities and royal avenues",
        }[size]
        wealth_flavor = {
            RealmWealth.IMPOVERISHED: "cash-strapped and rough-hewn, starved for staples and coin",
            RealmWealth.MODEST: "steadily prosperous with orderly guild halls and sound roads",
            RealmWealth.OPULENT: "rich in silver treasuries, paved highways, and eager buyers for refined goods",
        }[wealth_tier]

        desc = (
            f"{name} ({size.value}, {wealth_tier.value}, {ethos.value}): {size_flavor}, "
            f"{wealth_flavor}. Rumored shortages in {', '.join(shortages)}."
        )

        return Realm(
            realm_id=rid,
            name=name,
            ethos=ethos,
            size=size,
            wealth_tier=wealth_tier,
            is_home_realm=False,
            is_generated=False,
            is_discovered=False,
            city_ids=[],
            border_gate_ids=[],
            entry_visa_cost=visa_cost,
            visa_duration_days=25,
            requires_guild_surety=requires_surety,
            surety_bond_amount=bond_amt,
            contraband_goods=contraband,
            rumored_shortages=shortages,
            primary_biome=biome.value,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
            direction=direction,
            border_intel_discovered=False,
            description=desc,
        )

    @classmethod
    def create_border_gate_node(
        cls,
        gate_id: str,
        name: str,
        x: float,
        y: float,
        from_realm: Realm,
        to_realm: Realm,
        direction: str,
        seed: int = 42,
    ) -> City:
        """
        Builds a fortified BORDER_GATE checkpoint node with a Border Inn,
        Warden's Chancery, and small Border Post trading yard for offloading contraband.
        """
        biome = classify_biome(x, y, seed)
        cls.register_gate_name(name)
        inv = {
            Commodity.GRAIN.value: 90.0,
            Commodity.IRON_ORE.value: 40.0,
            Commodity.WEAPONS.value: 45.0,
            Commodity.TIMBER.value: 60.0,
            Commodity.SALT_SPICE.value: 35.0,
        }
        target = {
            Commodity.GRAIN.value: 90.0,
            Commodity.IRON_ORE.value: 50.0,
            Commodity.WEAPONS.value: 50.0,
            Commodity.TIMBER.value: 60.0,
            Commodity.SALT_SPICE.value: 45.0,
        }
        prod = {c: 2.0 for c in RAW_COMMODITIES}
        cons = {c: 2.0 for c in RAW_COMMODITIES}
        base_p = {
            Commodity.GRAIN.value: 14.0,
            Commodity.IRON_ORE.value: 28.0,
            Commodity.WEAPONS.value: 52.0,
            Commodity.TIMBER.value: 18.0,
            Commodity.SALT_SPICE.value: 44.0,
        }
        elasticity = {c: 0.8 for c in RAW_COMMODITIES}

        gate_city = City(
            city_id=gate_id,
            name=name,
            title_desc=(
                f"Fortified frontier border keep guarding the {direction} crossing from "
                f"{from_realm.name} into foreign territory. Houses a Border Inn, Warden's Office, and customs yard."
            ),
            inventory=inv,
            target_inventory=target,
            base_production=dict(prod),
            base_consumption=dict(cons),
            current_production=dict(prod),
            current_consumption=dict(cons),
            base_prices=dict(base_p),
            current_prices=dict(base_p),
            elasticity=elasticity,
            wealth=1100.0,
            tier=SettlementTier.BORDER_GATE,
            population=420,
            prosperity=50.0,
            x=x,
            y=y,
            biome=biome.value,
            region_name=from_realm.name,
            realm_id=from_realm.realm_id,
            realm_name=from_realm.name,
            border_from_realm_id=from_realm.realm_id,
            border_to_realm_id=to_realm.realm_id,
            border_direction=direction,
            civic_traits=[CivicTrait.MARTIAL_LAW],
            discovered_civic_traits=[CivicTrait.MARTIAL_LAW],
            uncharted_leads=[],
        )
        if gate_id not in from_realm.border_gate_ids:
            from_realm.border_gate_ids.append(gate_id)
        if gate_id not in to_realm.border_gate_ids:
            to_realm.border_gate_ids.append(gate_id)
        return gate_city

    @classmethod
    def generate_foreign_realm(
        cls,
        gate_city: City,
        world: Any,
        seed: int = 42,
        day: int = 1,
        ledger: Optional[Any] = None,
    ) -> Tuple[Realm, City, Road, List[City], List[Road]]:
        """
        Dynamically generates a Foreign Realm's full main highway network, towns,
        guilds, rival caravans, rural satellite leads, and outer border gates
        upon first crossing of a BORDER_GATE.
        Scales town count and prosperity by RealmSize and RealmWealth.
        """
        from .economy import EconomyEngine
        from .agents import RivalCaravan
        from .guilds import MerchantGuild, GuildEthos

        target_realm_id = gate_city.border_to_realm_id
        if not target_realm_id or target_realm_id not in world.realms:
            raise ValueError(f"Border gate '{gate_city.city_id}' has no valid target realm.")

        realm: Realm = world.realms[target_realm_id]
        if realm.is_generated and gate_city.foreign_gateway_city_id:
            gw = world.get_city(gate_city.foreign_gateway_city_id)
            conn = world.get_road_between(gate_city.city_id, gw.city_id)
            rcities = [world.get_city(cid) for cid in realm.city_ids if cid in world.cities]
            rroads = [
                r for r in world.roads.values()
                if r.city_a in realm.city_ids and r.city_b in realm.city_ids
            ]
            return realm, gw, conn, rcities, rroads

        ix = int(round(realm.anchor_x * 10))
        iy = int(round(realm.anchor_y * 10))
        rng = random.Random((ix * 7919) ^ (iy * 4421) ^ seed ^ 0x1337)

        # 1. Town Count based on RealmSize
        if realm.size == RealmSize.PETTY_MARCH:
            target_town_count = 2
        elif realm.size == RealmSize.GRAND_KINGDOM:
            target_town_count = rng.randint(5, 6)
        else:  # DUCHY
            target_town_count = rng.randint(3, 4)

        # 2. Wealth/Road Profile based on RealmWealth
        if realm.wealth_tier == RealmWealth.IMPOVERISHED:
            wealth_mult = 0.60
            prosperity_shift = -14.0
            qual_range = (0.56, 0.70)
            danger_range = (0.20, 0.36)
            guild_count = 1
            caravan_count = 1
        elif realm.wealth_tier == RealmWealth.OPULENT:
            wealth_mult = 1.75
            prosperity_shift = 15.0
            qual_range = (0.82, 0.96)
            danger_range = (0.05, 0.14)
            guild_count = 2 if target_town_count >= 3 else 1
            caravan_count = 2 if target_town_count < 5 else 3
        else:  # MODEST
            wealth_mult = 1.0
            prosperity_shift = 0.0
            qual_range = (0.68, 0.85)
            danger_range = (0.10, 0.22)
            guild_count = 1
            caravan_count = 1 if target_town_count <= 2 else 2

        # 3. Coordinate Placement projecting outward in gate_city.border_direction
        dx, dy = _direction_vector(gate_city.border_direction or realm.direction or "East")
        # Perpendicular axis for fanning out towns across the realm
        px, py = (-dy, dx) if (dx == 0 or dy == 0) else (-dy, dx)

        base_x = gate_city.x + dx * 1.8
        base_y = gate_city.y + dy * 1.8

        # Candidate offsets fan out forward and laterally away from the border gate
        candidate_patterns = [
            (0.0, 0.0),                         # Gateway Town right inside border
            (1.6, 1.4),                         # Capital / Interior Hub 1
            (1.8, -1.4),                        # Interior Hub 2
            (3.2, 0.2),                         # Deep Interior Hub
            (3.0, 2.0),                         # Far Flank 1
            (3.2, -1.8),                        # Far Flank 2
            (4.4, 0.8),                         # Deep Reserve 1
            (4.4, -1.0),                        # Deep Reserve 2
        ]

        town_coords: List[Tuple[float, float]] = []
        for fwd, lat in candidate_patterns:
            cx = round(base_x + dx * fwd + px * lat, 1)
            cy = round(base_y + dy * fwd + py * lat, 1)
            if world.get_city_at(cx, cy) is None and (cx, cy) not in town_coords:
                town_coords.append((cx, cy))
                if len(town_coords) >= target_town_count:
                    break

        actual_count = len(town_coords)

        # 4. Assign Settlement Tiers based on RealmSize & RealmWealth
        tiers: List[SettlementTier] = []
        capital_idx = 1 if actual_count >= 2 else 0
        has_metropolis = (
            realm.size == RealmSize.GRAND_KINGDOM
            or realm.wealth_tier == RealmWealth.OPULENT
            or (realm.size == RealmSize.DUCHY and realm.wealth_tier == RealmWealth.MODEST and rng.random() < 0.55)
        )
        for i in range(actual_count):
            if i == capital_idx and has_metropolis:
                tiers.append(SettlementTier.METROPOLIS)
            elif realm.wealth_tier == RealmWealth.IMPOVERISHED and i == actual_count - 1 and actual_count >= 3:
                tiers.append(SettlementTier.VILLAGE)
            else:
                tiers.append(SettlementTier.TOWN)

        # 5. Create Realm Main Towns
        realm_cities: List[City] = []
        for i, (cx, cy) in enumerate(town_coords):
            city = ProceduralCityFactory.create_city(
                x=cx,
                y=cy,
                seed=seed,
                tier=tiers[i],
                region_name=realm.name,
                realm_id=realm.realm_id,
                realm_name=realm.name,
            )
            city.realm_id = realm.realm_id
            city.realm_name = realm.name
            city.region_name = realm.name
            city.discovered_day = day
            city.grace_period_until_day = day + 20
            city.wealth = max(350.0, round(city.wealth * wealth_mult, 1))
            city.prosperity = max(20.0, min(98.0, round(city.prosperity + prosperity_shift, 1)))

            # Align civic traits with realm ethos
            if realm.ethos == RealmEthos.MARTIAL_LAW and CivicTrait.MARTIAL_LAW not in city.civic_traits:
                city.civic_traits.insert(0, CivicTrait.MARTIAL_LAW)
            elif realm.ethos == RealmEthos.XENOPHOBIC and CivicTrait.XENOPHOBIC_CLANS not in city.civic_traits:
                city.civic_traits.insert(0, CivicTrait.XENOPHOBIC_CLANS)
            elif realm.ethos == RealmEthos.OPEN_MERCANTILE and CivicTrait.FREE_SYNDIC not in city.civic_traits:
                city.civic_traits.insert(0, CivicTrait.FREE_SYNDIC)

            # Enforce rumored shortages so Border Inn intelligence is reliably rewarding
            for short_comm in realm.rumored_shortages:
                if short_comm in city.inventory:
                    t_inv = city.target_inventory.get(short_comm, 80.0)
                    city.inventory[short_comm] = max(12.0, round(t_inv * rng.uniform(0.18, 0.32), 1))
                    city.base_prices[short_comm] = round(city.base_prices.get(short_comm, 20.0) * 1.25, 1)

            # Opulent capitals have heavily taxed guild watermills (3x tax) to contrast with rural mills
            if city.tier == SettlementTier.METROPOLIS:
                city.facility_type = RuralFacilityType.WATERMILL
                city.facility_fee_gold = 6.0  # 3x urban guild tax -> 18g!

            city.inventory[Commodity.GRAIN.value] = max(22.0, city.inventory.get(Commodity.GRAIN.value, 45.0))
            ProceduralCityFactory.register_existing_name(city.name)
            world.cities[city.city_id] = city
            realm.city_ids.append(city.city_id)
            realm_cities.append(city)
            EconomyEngine.update_all_prices(city)

        gateway_city = realm_cities[0]
        capital_city = realm_cities[capital_idx]

        # 6. Connect Intra-Realm Royal Highways
        realm_roads: List[Road] = []
        connected_pairs: Set[Tuple[str, str]] = set()

        def add_royal_highway(ca: City, cb: City, name_override: Optional[str] = None) -> Road:
            pair = tuple(sorted([ca.city_id, cb.city_id]))
            if pair in connected_pairs or ca.city_id == cb.city_id:
                return world.get_road_between(ca.city_id, cb.city_id)
            connected_pairs.add(pair)
            dist_e = math.hypot(cb.x - ca.x, cb.y - ca.y)
            dist_days = max(2.0, round(dist_e * 1.9, 1))
            qual = round(rng.uniform(*qual_range), 3)
            dang = round(rng.uniform(*danger_range), 3)
            terrain = derive_road_terrain(ca, cb, seed)
            crossing, _, r_river = derive_road_crossing(ca, cb, qual, seed, is_frontier=False)
            b_status = BridgeStatus.INTACT_BRIDGE
            p_status, p_base, p_fund = derive_road_pontage(crossing, b_status, ca.tier, cb.tier)
            road_id = f"road_{ca.city_id}_{cb.city_id}"
            road = Road(
                road_id=road_id,
                name=name_override or f"The {ca.name}-{cb.name} Royal Road",
                city_a=ca.city_id,
                city_b=cb.city_id,
                distance_days=dist_days,
                road_quality=qual,
                danger_level=dang,
                terrain_type=terrain,
                crossing_type=crossing,
                bridge_status=b_status,
                crossing_river_name=r_river,
                pontage_status=p_status,
                pontage_toll_base=p_base,
                maintenance_fund=p_fund,
            )
            world.roads[road_id] = road
            realm_roads.append(road)
            return road

        # Spine & hub connections
        for i, city in enumerate(realm_cities):
            if i != capital_idx:
                add_royal_highway(capital_city, city)
        if actual_count >= 3:
            for i in range(actual_count):
                add_royal_highway(realm_cities[i], realm_cities[(i + 1) % actual_count])

        # Connect crossed BORDER_GATE <-> Foreign Gateway Town
        border_road = add_royal_highway(
            gate_city,
            gateway_city,
            name_override=f"The {realm.name} Border Highway",
        )
        border_road.distance_days = max(1.5, min(3.0, border_road.distance_days))
        border_road.road_quality = max(0.72, border_road.road_quality)
        border_road.danger_level = min(0.20, border_road.danger_level)

        # 7. Spawn 1-2 Outer BORDER_GATE Nodes leading to further ungenerated Foreign Realms
        num_outer_gates = 1 if realm.size == RealmSize.PETTY_MARCH else rng.randint(1, 2)
        far_cities = sorted(
            realm_cities,
            key=lambda c: math.hypot(c.x - gate_city.x, c.y - gate_city.y),
            reverse=True,
        )
        # Choose outward directions that do NOT point back toward the entry border gate
        back_dir = (-dx, -dy)
        outward_dir_choices = [
            ("North", (0, 1)), ("East", (1, 0)), ("South", (0, -1)), ("West", (-1, 0)),
        ]
        valid_outward = [d for d in outward_dir_choices if d[1] != back_dir]
        # Prefer continuing forward first
        valid_outward.sort(key=lambda item: -(item[1][0] * dx + item[1][1] * dy))

        for g_idx in range(min(num_outer_gates, len(far_cities), len(valid_outward))):
            edge_city = far_cities[g_idx]
            dir_name, (odx, ody) = valid_outward[g_idx]
            gx = round(edge_city.x + odx * 1.8, 1)
            gy = round(edge_city.y + ody * 1.8, 1)
            if world.get_city_at(gx, gy) is not None:
                continue

            next_anchor_x = round(gx + odx * 2.5, 1)
            next_anchor_y = round(gy + ody * 2.5, 1)
            next_realm = cls.create_foreign_realm_stub(
                anchor_x=next_anchor_x,
                anchor_y=next_anchor_y,
                direction=dir_name,
                seed=seed + g_idx * 97 + day,
            )
            world.realms[next_realm.realm_id] = next_realm

            gate_name = cls.generate_gate_name(rng)
            gate_id = f"gate_{next_realm.realm_id}_{g_idx + 1}"
            outer_gate = cls.create_border_gate_node(
                gate_id=gate_id,
                name=gate_name,
                x=gx,
                y=gy,
                from_realm=realm,
                to_realm=next_realm,
                direction=dir_name,
                seed=seed + g_idx,
            )
            world.cities[outer_gate.city_id] = outer_gate
            EconomyEngine.update_all_prices(outer_gate)
            add_royal_highway(edge_city, outer_gate, name_override=f"The {gate_name} March Road")

        # 8. Spawn Native Foreign Merchant Guild(s)
        for g_i in range(guild_count):
            hq_c = realm_cities[capital_idx if g_i == 0 else (g_i % actual_count)]
            branches = [c.city_id for c in realm_cities if c.city_id != hq_c.city_id][:3]
            gid = f"guild_{realm.realm_id}_{g_i + 1}"
            if gid not in world.guilds:
                g_ethos = rng.choice(list(GuildEthos))
                g_comm = rng.choice(list(RAW_COMMODITIES))
                g_suffix = "Chancery Combine" if g_i == 0 else "Merchant Fellowship"
                mg = MerchantGuild(
                    guild_id=gid,
                    name=f"{realm.name} {g_suffix}",
                    motto=rng.choice(GUILD_MOTTOS),
                    ethos=g_ethos,
                    specialty_commodity=g_comm,
                    headquarters_city_id=hq_c.city_id,
                    branch_city_ids=branches,
                    rival_caravan_ids=[],
                    treasury_wealth=round(5500.0 * wealth_mult, 1),
                )
                world.guilds[gid] = mg
                generate_guild_supply_contracts(mg, world, day=day)

        # 9. Spawn Native AI Rival Merchant Captains scaled by RealmWealth
        if not hasattr(world, "caravans"):
            world.caravans = []
        for c_i in range(caravan_count):
            start_c = realm_cities[c_i % actual_count]
            cid = f"caravan_{realm.realm_id}_{c_i + 1}_{day}"
            rc = ProceduralRivalFactory.create_rival_captain(
                start_city_id=start_c.city_id,
                world=world,
                seed=seed + c_i * 41 + day,
                caravan_id=cid,
                gold_mult=wealth_mult,
            )
            world.caravans.append(rc)

        # 10. Generate 1-2 Rural Satellite Leads around each main TOWN / METROPOLIS
        for c in realm_cities:
            if c.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
                ProceduralRuralFactory.generate_rural_leads_for_town(c, world, seed=seed, max_leads=2)

        # 11. Mark Realm Generated & Record Causal Ledger Event
        realm.is_generated = True
        realm.is_discovered = True
        realm.border_intel_discovered = True
        gate_city.foreign_gateway_city_id = gateway_city.city_id

        if ledger:
            evt = ledger.record_event(
                day=day,
                parent_event_id=None,
                location_id=gate_city.city_id,
                event_type="FOREIGN_REALM_ENTERED",
                mechanical_delta={
                    "gate_city_id": gate_city.city_id,
                    "realm_id": realm.realm_id,
                    "realm_name": realm.name,
                    "realm_size": realm.size.value,
                    "realm_wealth": realm.wealth_tier.value,
                    "realm_ethos": realm.ethos.value,
                    "town_count": len(realm_cities),
                    "city_ids": [c.city_id for c in realm_cities],
                    "gateway_city_id": gateway_city.city_id,
                },
                truth_summary=(
                    f"Passed {gate_city.name} into {realm.name} ({realm.size.value}, {realm.wealth_tier.value}, "
                    f"{realm.ethos.value}), unveiling {len(realm_cities)} interconnected main towns and their royal highway network!"
                ),
                discovered_by_player=True,
                actors_involved=[gate_city.name, realm.name, gateway_city.name],
            )
            gateway_city.set_cause("realm_entry", evt.event_id)

        return realm, gateway_city, border_road, realm_cities, realm_roads


# ---------------------------------------------------------------------------
# 8. Rural Satellite Villages, Debt Treaties, & Low-Tax Processing Mills
# ---------------------------------------------------------------------------

RURAL_VILLAGE_PREFIXES = [
    "Tereo", "Enberch", "Mill", "Alder", "Brook", "Bramble", "Cinder",
    "Moss", "Barley", "Ash", "Willow", "Hearth", "Flax", "Thorn", "Oat",
    "Wren", "Fell", "Sedge", "Linden", "Birch", "Copper", "Reed",
]

RURAL_VILLAGE_SUFFIXES = [
    "stead", "ham", "mill", "croft", "hollow", "ford", "wick", "glen",
    "hurst", "dale", "copse", "pit", "kiln", "green", "brook",
]


class ProceduralRuralFactory:
    """
    Repurposed Outrider Scouting Generator:
    Anchors 1-2 off-road rural satellite leads around each TOWN / METROPOLIS,
    spawning Spice-and-Wolf Vol. 4 style DEBT_BOUND_SATELLITE or FIXED_TREATY_VILLAGE
    settlements equipped with low-tax Rural Processing Facilities (Watermill,
    Charcoal Bloomery, or Sawpit).
    """

    @classmethod
    def _pick_facility_and_tier(cls, biome: BiomeType, commodity: str, rng: random.Random) -> Tuple[RuralFacilityType, SettlementTier]:
        if commodity == Commodity.GRAIN.value or biome == BiomeType.RIVER_VALLEY:
            return RuralFacilityType.WATERMILL, SettlementTier.VILLAGE
        if commodity == Commodity.IRON_ORE.value or biome in (BiomeType.HIGHLAND_CRAGS, BiomeType.ARID_BADLANDS):
            return RuralFacilityType.CHARCOAL_BLOOMERY, SettlementTier.OUTPOST
        if commodity == Commodity.TIMBER.value or biome == BiomeType.DEEP_FOREST:
            tier = rng.choice([SettlementTier.OUTPOST, SettlementTier.VILLAGE])
            return RuralFacilityType.SAWPIT, tier
        return rng.choice([
            (RuralFacilityType.WATERMILL, SettlementTier.VILLAGE),
            (RuralFacilityType.SAWPIT, SettlementTier.OUTPOST),
            (RuralFacilityType.CHARCOAL_BLOOMERY, SettlementTier.OUTPOST),
        ])

    @classmethod
    def _generate_rural_name(cls, rng: random.Random) -> str:
        for _ in range(100):
            cand = f"{rng.choice(RURAL_VILLAGE_PREFIXES)}{rng.choice(RURAL_VILLAGE_SUFFIXES)}"
            if cand not in ProceduralCityFactory._used_names:
                ProceduralCityFactory.register_existing_name(cand)
                return cand
        cand = f"Ruralstead-{len(ProceduralCityFactory._used_names) + 1}"
        ProceduralCityFactory.register_existing_name(cand)
        return cand

    @classmethod
    def generate_rural_leads_for_town(
        cls,
        town: City,
        world: Any,
        seed: int = 42,
        max_leads: int = 2,
    ) -> List[UnchartedLead]:
        """
        Populates 1-2 off-highway rural satellite leads anchored closely around a TOWN/METROPOLIS.
        """
        if town.tier not in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
            return [l for l in town.uncharted_leads if not l.discovered]

        undiscovered = [l for l in town.uncharted_leads if not l.discovered]
        if len(undiscovered) >= max_leads:
            return undiscovered

        ix = int(round(town.x * 10))
        iy = int(round(town.y * 10))
        rng = random.Random((ix * 3571) ^ (iy * 6143) ^ seed ^ 0xBEEF)

        # Compact twig offsets around parent town so villages visually branch off their parent town
        twig_offsets = [
            ("Northwest", -0.65, 0.55),
            ("Southwest", -0.65, -0.55),
            ("Northeast", 0.65, 0.55),
            ("Southeast", 0.65, -0.55),
            ("West", -0.80, 0.0),
            ("South", 0.0, -0.80),
            ("North", 0.0, 0.80),
            ("East", 0.80, 0.0),
        ]
        rng.shuffle(twig_offsets)

        existing_targets = {(round(l.target_x, 2), round(l.target_y, 2)) for l in town.uncharted_leads}
        relations = [SubordinateRelation.DEBT_BOUND_SATELLITE, SubordinateRelation.FIXED_TREATY_VILLAGE]

        for dir_name, ox, oy in twig_offsets:
            if len(undiscovered) >= max_leads:
                break
            tx = round(town.x + ox, 2)
            ty = round(town.y + oy, 2)
            if (tx, ty) in existing_targets or world.get_city_at(tx, ty) is not None:
                continue

            biome = classify_biome(tx, ty, seed)
            raw_pref = PRIMARY_INDUSTRIES[biome][0]["specialty"]
            if raw_pref not in (Commodity.GRAIN.value, Commodity.TIMBER.value, Commodity.IRON_ORE.value):
                raw_pref = rng.choice([Commodity.GRAIN.value, Commodity.TIMBER.value, Commodity.IRON_ORE.value])

            facility, _ = cls._pick_facility_and_tier(biome, raw_pref, rng)
            relation = relations[len(town.uncharted_leads) % len(relations)]
            r_name = cls._generate_rural_name(rng)

            rel_hint = (
                "a coin-starved debt-bound village paying cheap raw tribute to town factors"
                if relation == SubordinateRelation.DEBT_BOUND_SATELLITE
                else "a quiet treaty-compact hamlet trading grain and timber at fixed charter rates"
            )
            lead = UnchartedLead(
                lead_id=f"lead_rural_{town.city_id}_{len(town.uncharted_leads) + 1}",
                origin_city_id=town.city_id,
                target_biome=biome.value,
                rumored_name=r_name,
                rumored_commodity=raw_pref,
                scout_cost=round(rng.uniform(15.0, 25.0), 1),
                description=f"Back-country teamsters whisper of {r_name}, {rel_hint}, with a rural {facility.value}.",
                discovered=False,
                target_x=tx,
                target_y=ty,
                direction=dir_name,
                is_rural_satellite=True,
                rumored_relation=relation.value,
                rumored_facility=facility.value,
            )
            town.uncharted_leads.append(lead)
            undiscovered.append(lead)
            existing_targets.add((tx, ty))

        return undiscovered

    @classmethod
    def create_rural_satellite(
        cls,
        parent_town: City,
        lead: UnchartedLead,
        tx: float,
        ty: float,
        world: Any,
        seed: int = 42,
        day: int = 1,
        ledger: Optional[Any] = None,
        forced_relation: Optional[SubordinateRelation] = None,
        forced_facility: Optional[RuralFacilityType] = None,
        forced_tier: Optional[SettlementTier] = None,
        is_legacy_lead: bool = False,
    ) -> Tuple[City, Road]:
        """
        Spawns a rural subordinate VILLAGE or OUTPOST linked to parent_town with either:
        - DEBT_BOUND_SATELLITE (35%-50% Hard-Coin Discount; >=300g triggers VILLAGE_RESISTS_TOWN_MONOPOLY)
        - FIXED_TREATY_VILLAGE (stable Tereo-Enberch fixed-price pact)
        Equipped with a low-tax Rural Processing Facility (WATERMILL, CHARCOAL_BLOOMERY, or SAWPIT).
        """
        from .economy import EconomyEngine

        ix = int(round(tx * 100))
        iy = int(round(ty * 100))
        rng = random.Random((ix * 4729) ^ (iy * 8191) ^ seed)
        biome = classify_biome(tx, ty, seed)

        # Determine facility & tier
        if forced_facility:
            facility = forced_facility
        elif lead.rumored_facility and lead.rumored_facility in [f.value for f in RuralFacilityType]:
            facility = RuralFacilityType(lead.rumored_facility)
        else:
            facility, _ = cls._pick_facility_and_tier(biome, lead.rumored_commodity, rng)

        if forced_tier:
            tier = forced_tier
        elif is_legacy_lead:
            tier = SettlementTier.OUTPOST
        elif facility == RuralFacilityType.WATERMILL:
            tier = SettlementTier.VILLAGE
        elif facility == RuralFacilityType.CHARCOAL_BLOOMERY:
            tier = SettlementTier.OUTPOST
        else:
            tier = rng.choice([SettlementTier.VILLAGE, SettlementTier.OUTPOST])

        # Determine subordinate relation
        if forced_relation:
            relation = forced_relation
        elif lead.rumored_relation and lead.rumored_relation in [r.value for r in SubordinateRelation]:
            relation = SubordinateRelation(lead.rumored_relation)
        else:
            relation = rng.choice([
                SubordinateRelation.DEBT_BOUND_SATELLITE,
                SubordinateRelation.FIXED_TREATY_VILLAGE,
            ])

        new_city = ProceduralCityFactory.create_city(
            x=tx,
            y=ty,
            seed=seed,
            tier=tier,
            forced_name=lead.rumored_name if lead.rumored_name else None,
            region_name=parent_town.region_name,
            realm_id=parent_town.realm_id,
            realm_name=parent_town.realm_name,
        )

        if is_legacy_lead:
            new_city.city_id = f"frontier_{lead.lead_id.replace('lead_', '')}"
            new_city.population = 250
            new_city.prosperity = 30.0
            new_city.civic_traits = [CivicTrait.BOOMTOWN_SPECULATORS]

        # Anchor to parent town & realm
        new_city.parent_town_id = parent_town.city_id
        new_city.realm_id = parent_town.realm_id
        new_city.realm_name = parent_town.realm_name
        new_city.region_name = parent_town.region_name
        new_city.subordinate_relation = relation
        new_city.facility_type = facility
        new_city.facility_fee_gold = round(rng.uniform(3.0, 8.0), 1)
        new_city.discovered_day = day
        new_city.grace_period_until_day = day + 15

        # Ensure rich raw commodity supply for the satellite's specialty & mill input
        raw_comm = lead.rumored_commodity if lead.rumored_commodity in RAW_COMMODITIES else Commodity.GRAIN.value
        new_city.inventory[raw_comm] = max(160.0, new_city.inventory.get(raw_comm, 160.0))
        new_city.target_inventory[raw_comm] = 75.0
        new_city.base_production[raw_comm] = max(16.0, new_city.base_production.get(raw_comm, 16.0))
        new_city.current_production[raw_comm] = new_city.base_production[raw_comm]
        new_city.base_prices[raw_comm] = max(4.0, round(new_city.base_prices.get(raw_comm, 14.0) * 0.60, 1))
        new_city.inventory[Commodity.GRAIN.value] = max(65.0, new_city.inventory.get(Commodity.GRAIN.value, 65.0))

        # Subordinate relationship parameters
        if relation == SubordinateRelation.DEBT_BOUND_SATELLITE:
            new_city.hard_coin_discount_rate = round(rng.uniform(0.35, 0.50), 2)
            new_city.cash_injected_by_player = 0.0
            new_city.monopoly_broken = False
            # Coin-starved village economy
            new_city.wealth = round(rng.uniform(90.0, 190.0), 1)
            rel_desc = (
                f"Debt-Bound Satellite of {parent_town.name} "
                f"({int(new_city.hard_coin_discount_rate * 100)}% Hard-Coin Discount on raw staples)"
            )
        elif relation == SubordinateRelation.FIXED_TREATY_VILLAGE:
            new_city.treaty_active = True
            treaty_comms = [Commodity.GRAIN.value, Commodity.TIMBER.value]
            if raw_comm not in treaty_comms:
                treaty_comms.append(raw_comm)
            new_city.fixed_treaty_commodities = treaty_comms
            new_city.fixed_treaty_prices = {
                c: round(new_city.base_prices.get(c, 12.0), 2) for c in treaty_comms
            }
            rel_desc = f"Fixed-Treaty Village bound by stable compact with {parent_town.name}"
        else:
            rel_desc = f"Rural hamlet near {parent_town.name}"

        fac_desc = f" | Rural {facility.value} ({new_city.facility_fee_gold:.0f}g/batch)" if facility != RuralFacilityType.NONE else ""
        new_city.title_desc = f"{rel_desc}{fac_desc}."

        # Connect back to parent town via a short rural country lane / spur road
        road_id = f"road_{parent_town.city_id}_{new_city.city_id}"
        dist_euclid = math.hypot(tx - parent_town.x, ty - parent_town.y)
        if is_legacy_lead:
            dist_days = max(2.5, round(dist_euclid * 2.5, 1))
            danger = max(0.65, min(0.85, 0.65 + dist_euclid * 0.05))
            quality = max(0.18, min(0.28, 0.28 - dist_euclid * 0.02))
        else:
            dist_days = max(1.5, min(3.0, round(dist_euclid * 2.2, 1)))
            danger = round(rng.uniform(0.25, 0.45), 2)
            quality = round(rng.uniform(0.25, 0.38), 2)

        terrain = derive_road_terrain(parent_town, new_city, seed)
        crossing, b_status, r_river = derive_road_crossing(parent_town, new_city, quality, seed, is_frontier=True)
        p_status, p_base, p_fund = derive_road_pontage(crossing, b_status, parent_town.tier, new_city.tier)

        new_road = Road(
            road_id=road_id,
            name=f"The {new_city.name} Mill Lane" if facility != RuralFacilityType.NONE else f"The {new_city.name} Country Track",
            city_a=parent_town.city_id,
            city_b=new_city.city_id,
            distance_days=dist_days,
            road_quality=quality,
            danger_level=danger,
            terrain_type=terrain,
            crossing_type=crossing,
            bridge_status=b_status,
            crossing_river_name=r_river,
            pontage_status=p_status,
            pontage_toll_base=p_base,
            maintenance_fund=p_fund,
            is_rural_spur=True,
        )

        world.cities[new_city.city_id] = new_city
        world.roads[road_id] = new_road
        ProceduralCityFactory.register_existing_name(new_city.name)
        EconomyEngine.update_all_prices(new_city)

        if ledger:
            disc_event = ledger.record_event(
                day=day,
                parent_event_id=None,
                location_id=new_city.city_id,
                event_type="FRONTIER_DISCOVERED",
                mechanical_delta={
                    "origin_city_id": parent_town.city_id,
                    "parent_town_id": parent_town.city_id,
                    "new_city_id": new_city.city_id,
                    "road_id": road_id,
                    "tier": new_city.tier.value,
                    "population": new_city.population,
                    "prosperity": new_city.prosperity,
                    "specialty": raw_comm,
                    "is_rural_satellite": True,
                    "subordinate_relation": relation.value,
                    "hard_coin_discount_rate": new_city.hard_coin_discount_rate,
                    "facility_type": facility.value,
                    "facility_fee_gold": new_city.facility_fee_gold,
                    "grace_period_until_day": new_city.grace_period_until_day,
                    "x": tx,
                    "y": ty,
                    "biome": new_city.biome,
                },
                truth_summary=(
                    f"Outriders from {parent_town.name} charted {new_road.name} to the hidden rural "
                    f"{new_city.tier.value.lower()} of {new_city.name} ({relation.value}, {facility.value})."
                ),
                discovered_by_player=True,
                actors_involved=[parent_town.name, new_city.name, "Outriders"],
            )
            new_city.set_cause("population", disc_event.event_id)
            new_city.set_cause("tier", disc_event.event_id)
            new_road.set_cause("danger_level", disc_event.event_id)

        return new_city, new_road


# ---------------------------------------------------------------------------
# 9. Procedural Dwarf Fortress-Style Rival Merchant Captain Factory
# ---------------------------------------------------------------------------

RIVAL_FIRST_NAMES = [
    "Maelis", "Alden", "Boras", "Vespera", "Garrick", "Sybilla", "Tormund",
    "Oswin", "Isolde", "Corvus", "Hilda", "Leopold", "Maren", "Dorian",
    "Beatrix", "Fulk", "Soren", "Ysolde", "Cassian", "Elowen",
]

RIVAL_EPITHETS = [
    "Copper-Thumb", "Iron-Ledger", "Salt-Tongue", "Half-Weight", "Red-Axle",
    "Tallage-Dodger", "Silver-Scale", "Quick-Tarp", "Ash-Wheel", "Gold-Tooth",
    "Bridge-Barter", "Flint-Purse", "Crow-Eye", "Mill-Rat", "Wax-Seal",
]

RIVAL_COMPANY_SUFFIXES = [
    "Freight & Scale", "Wagon Consortium", "River Barges", "Iron Wheel",
    "Gilded Compass", "March Carters", "Syndic Wain", "Lantern Caravan",
    "Bell & Balance", "Crown Factors",
]

RIVAL_PAST_HISTORIES = [
    "Disgraced Mint-Master expelled from {home} after auditing a baron's debased silver",
    "Former Border Warden dismissed over an unpaid timber tithe, now running contraband tracks",
    "Ruined Spice Heir rebuilding a shattered family counting-house one axle at a time",
    "Ex-Quartermaster of the frontier levies who knows every quartermaster's bribe rate",
    "Runaway Guild Apprentice who stole a ledger of rural mill prices before fleeing {home}",
    "Widowed River-Barge Skipper who traded oars for heavy highland draft mules",
    "Veteran Tax-Farmer driven out of {home} by angry bread-rioters three winters past",
    "Quiet Monastery Cellarer who turned a knack for barley yields into cold mercantile steel",
]

RIVAL_BANNER_IMPRESSIONS = [
    "tarred oak wagons flying a split copper-coin pennant",
    "iron-shod wain-carts painted dark ochre with brass wolf-head wheel caps",
    "sleek waxed-canvas drays trimmed with crimson guild tassels",
    "mud-splattered highland carts slung with spare pine axles and lantern hooks",
    "double-team freighters marked with a chalked balance-scale emblem",
    "low-slung river drays smelling faintly of resin, clove, and wet hemp",
]

RIVAL_PERSONALITY_TRAITS = [
    "Calculating", "Vindictive", "Jovial", "Superstitious",
    "Tightfisted", "Daring", "Silver-Tongued", "Suspicious",
]


class ProceduralRivalFactory:
    """
    Generates persistent Dwarf Fortress-style RivalCaptain merchant rivals
    with unique procedural names, past histories, caravan impressions, and archetypes.
    """

    @classmethod
    def create_rival_captain(
        cls,
        start_city_id: str,
        world: Any,
        seed: int = 42,
        caravan_id: Optional[str] = None,
        forced_archetype: Optional[Any] = None,
        forced_captain_name: Optional[str] = None,
        forced_company_name: Optional[str] = None,
        guild_id: Optional[str] = None,
        gold_mult: float = 1.0,
        reserved_first_names: Optional[Set[str]] = None,
        reserved_companies: Optional[Set[str]] = None,
    ) -> Any:
        from .rivals import RivalCaptain, RivalArchetype

        rng = random.Random(seed)
        existing_names = {getattr(c, "captain_name", "") for c in getattr(world, "caravans", [])}
        existing_firsts = {n.split()[0] for n in existing_names if n}
        if reserved_first_names:
            existing_firsts.update(reserved_first_names)
        existing_companies = {getattr(c, "name", "") for c in getattr(world, "caravans", [])}
        if reserved_companies:
            existing_companies.update(reserved_companies)

        if forced_captain_name:
            captain_name = forced_captain_name
        else:
            captain_name = ""
            avail_firsts = [fn for fn in RIVAL_FIRST_NAMES if fn not in existing_firsts] or list(RIVAL_FIRST_NAMES)
            for _ in range(40):
                cand = f"{rng.choice(avail_firsts)} {rng.choice(RIVAL_EPITHETS)}"
                if cand not in existing_names:
                    captain_name = cand
                    break
            if not captain_name:
                captain_name = f"{rng.choice(avail_firsts)} {rng.choice(RIVAL_EPITHETS)}"

        first_word = captain_name.split()[0]
        if forced_company_name:
            company_name = forced_company_name
        else:
            used_suffixes = {
                c_name.split("'s ", 1)[1]
                for c_name in existing_companies
                if "'s " in c_name
            }
            avail_suffixes = [s for s in RIVAL_COMPANY_SUFFIXES if s not in used_suffixes] or list(RIVAL_COMPANY_SUFFIXES)
            company_name = f"{first_word}'s {rng.choice(avail_suffixes)}"

        if reserved_first_names is not None:
            reserved_first_names.add(first_word)
        if reserved_companies is not None:
            reserved_companies.add(company_name)

        archetype = forced_archetype or rng.choice(list(RivalArchetype))
        home_city = world.cities.get(start_city_id)
        home_name = home_city.name if home_city else start_city_id.title()
        history = rng.choice(RIVAL_PAST_HISTORIES).format(home=home_name)
        banner = rng.choice(RIVAL_BANNER_IMPRESSIONS)
        traits = rng.sample(RIVAL_PERSONALITY_TRAITS, k=2)

        # Archetype-aligned commodities, starting gold (400g-900g), and fleet size (1 wagon = 60 stone)
        if archetype == RivalArchetype.ARTERIAL_STAPLE_HAULER:
            prefs = [Commodity.GRAIN.value, Commodity.TIMBER.value, Commodity.IRON_ORE.value]
            base_gold = rng.uniform(500.0, 760.0)
            wagons = 1
            guards = 2
        elif archetype == RivalArchetype.CRISIS_VULTURE:
            prefs = [Commodity.GRAIN.value, Commodity.WEAPONS.value, Commodity.SALT_SPICE.value, Commodity.TIMBER.value]
            base_gold = rng.uniform(680.0, 900.0)
            wagons = 1
            guards = 3
        elif archetype == RivalArchetype.CUTTHROAT_SYNDIC:
            prefs = [Commodity.SALT_SPICE.value, Commodity.WEAPONS.value, Commodity.IRON_ORE.value]
            base_gold = rng.uniform(620.0, 880.0)
            wagons = 1
            guards = 3
        else:  # FRONTIER_OPPORTUNIST
            prefs = [
                Commodity.GRAIN.value,
                Commodity.TIMBER.value,
                Commodity.IRON_ORE.value,
                Commodity.FINE_FLOUR.value,
                Commodity.WROUGHT_IRON.value,
                Commodity.SEASONED_PLANKS.value,
            ]
            base_gold = rng.uniform(420.0, 680.0)
            wagons = 1
            guards = 2

        resolved_guild = guild_id
        if not resolved_guild and hasattr(world, "get_guilds_in_city"):
            g_list = world.get_guilds_in_city(start_city_id)
            if g_list:
                resolved_guild = g_list[0].guild_id

        cid = caravan_id or f"rival_{captain_name.lower().replace(' ', '_').replace('-', '_')}_{abs(seed) % 9999}"
        return RivalCaptain(
            caravan_id=cid,
            name=company_name,
            captain_name=captain_name,
            start_city=start_city_id,
            home_city_id=start_city_id,
            gold=round(base_gold * gold_mult, 1),
            wagon_count=wagons,
            guards=guards,
            preferred_commodities=prefs,
            guild_id=resolved_guild,
            past_history=history,
            banner_impression=banner,
            archetype=archetype,
            personality_traits=traits,
        )

    @classmethod
    def create_initial_home_rivals(cls, world: Any, seed: int = 42) -> List[Any]:
        """
        Generates 4 distinct starting Rival Merchant Captains — one of each archetype —
        distributed across the Home Realm's main towns so every style of competition is alive on Day 1!
        """
        from .rivals import RivalArchetype

        home_hubs = [
            cid for cid, c in world.cities.items()
            if c.tier != SettlementTier.BORDER_GATE
        ]
        if not home_hubs:
            home_hubs = list(world.cities.keys())

        archetypes = [
            (RivalArchetype.ARTERIAL_STAPLE_HAULER, "oakhaven" if "oakhaven" in home_hubs else home_hubs[0]),
            (RivalArchetype.CRISIS_VULTURE, "kraghold" if "kraghold" in home_hubs else home_hubs[1 % len(home_hubs)]),
            (RivalArchetype.CUTTHROAT_SYNDIC, "vaelis" if "vaelis" in home_hubs else home_hubs[2 % len(home_hubs)]),
            (RivalArchetype.FRONTIER_OPPORTUNIST, "dunmere" if "dunmere" in home_hubs else home_hubs[3 % len(home_hubs)]),
        ]
        rivals = []
        used_firsts: Set[str] = set()
        used_companies: Set[str] = set()
        for idx, (arch, start_cid) in enumerate(archetypes):
            rc = cls.create_rival_captain(
                start_city_id=start_cid,
                world=world,
                seed=seed + idx * 137 + 19,
                caravan_id=f"rival_home_{idx + 1}",
                forced_archetype=arch,
                reserved_first_names=used_firsts,
                reserved_companies=used_companies,
            )
            rivals.append(rc)
        return rivals




