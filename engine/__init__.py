"""
Headless simulation engine for low-fantasy economic survival and merchant arbitrage.
"""

from .models import Commodity, CausalEvent, Road, City, PriceBelief, Rumor, JourneyEntry
from .ledger import CausalLedger
from .world import WorldGraph
from .economy import EconomyEngine
from .agents import RivalCaravan
from .player import Player
from .simulation import SimulationEngine
from .mercenaries import Mercenary, MercenaryTrait, generate_city_mercenaries
from .crises import RoadCrisis, resolve_road_crisis
from .domino_engine import DominoEngine, RootShockTemplate, ConsequenceRule
from .procgen import (
    BiomeType,
    classify_biome,
    get_terrain_metrics,
    ProceduralCityFactory,
    ProceduralCharacterFactory,
)

__all__ = [
    "Commodity",
    "CausalEvent",
    "Road",
    "City",
    "PriceBelief",
    "Rumor",
    "JourneyEntry",
    "CausalLedger",
    "WorldGraph",
    "EconomyEngine",
    "RivalCaravan",
    "Player",
    "SimulationEngine",
    "Mercenary",
    "MercenaryTrait",
    "generate_city_mercenaries",
    "RoadCrisis",
    "resolve_road_crisis",
    "DominoEngine",
    "RootShockTemplate",
    "ConsequenceRule",
    "BiomeType",
    "classify_biome",
    "get_terrain_metrics",
    "ProceduralCityFactory",
    "ProceduralCharacterFactory",
]
