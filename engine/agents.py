"""
Backward-compatible export shim for Autonomous Rival Caravans.
All persistent DF-style Rival Merchant Captain logic now lives in `engine/rivals.py`.
"""

from .rivals import (
    RivalArchetype,
    RivalGrudge,
    RoadEncounter,
    RivalCaptain,
    check_roadside_encounter,
    resolve_road_encounter,
)

# Backward-compatible alias used across legacy tests and procgen modules
RivalCaravan = RivalCaptain

__all__ = [
    "RivalArchetype",
    "RivalGrudge",
    "RoadEncounter",
    "RivalCaptain",
    "RivalCaravan",
    "check_roadside_encounter",
    "resolve_road_encounter",
]
