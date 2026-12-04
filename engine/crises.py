"""
Road crises, Oregon Trail-style procedural hazards, and non-combat executive merchant decisions.
Context-weighted by terrain, road quality, weather, trail remoteness, and caravan state,
with per-journey deduplication so no hazard repeats on the same travel leg.
"""

from __future__ import annotations
import random
from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional, Any
from .models import (
    Road,
    RoadTerrain,
    WeatherType,
    SettlementTier,
    CaravanPace,
    AnimalHealthStatus,
    Commodity,
    get_commodity_weight,
)
from .mercenaries import Mercenary


ALL_CRISIS_TYPES: Tuple[str, ...] = (
    "BANDIT_TOLL",
    "WASHED_OUT_MIRE",
    "MONSTER_STALKING",
    "ROCKSLIDE_SWITCHBACK",
    "FALLEN_TIMBER_DEADFALL",
    "SINKHOLE_CORDUROY_ROT",
    "BAD_WATER_COLIC",
    "SPOILED_PROVISIONS_WEEVILS",
    "SPOOKED_DRAFT_STAMPEDE",
    "LOST_IN_THICK_MIST",
    "STRANDED_ROADSIDE_PEDDLER",
    "WAYSIDE_SHRINE_OMEN",
)


@dataclass
class CrisisOption:
    option_id: int
    title: str
    description: str
    cost_summary: str


@dataclass
class RoadCrisis:
    crisis_id: str
    crisis_type: str
    title: str
    description: str
    danger_level: float
    options: List[CrisisOption]
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CrisisResolution:
    crisis_id: str
    chosen_option: int
    outcome_summary: str
    gold_lost: float = 0.0
    cargo_lost: Dict[str, float] = field(default_factory=dict)
    travel_delay_days: float = 0.0
    casualties: List[str] = field(default_factory=list)
    trait_reactions: List[str] = field(default_factory=list)


def compute_crisis_weights(
    road: Road, player: Any, world: Optional[Any] = None
) -> Dict[str, float]:
    """
    Computes context weights across the 12 Oregon Trail road hazards:
    - Excludes any crisis already seen during this travel leg (`player.crises_seen_this_leg`).
    - Shifts lonely/rough OUTPOST & VILLAGE trails strongly toward terrain, weather, animal,
      and supply crises while keeping BANDIT_TOLL concentrated on busy arterial/ruin roads.
    """
    seen = set(getattr(player, "crises_seen_this_leg", set()) or set())
    world_ref = world or getattr(player, "_world_ref", None)

    ca = world_ref.cities.get(road.city_a) if (world_ref and hasattr(world_ref, "cities")) else None
    cb = world_ref.cities.get(road.city_b) if (world_ref and hasattr(world_ref, "cities")) else None

    major_tiers = (SettlementTier.TOWN, SettlementTier.METROPOLIS, SettlementTier.BORDER_GATE)
    minor_tiers = (SettlementTier.OUTPOST, SettlementTier.VILLAGE)
    is_outpost_trail = bool(getattr(road, "is_rural_spur", False)) or bool(
        ca and cb
        and (ca.tier in minor_tiers or cb.tier in minor_tiers)
        and not (ca.tier in major_tiers and cb.tier in major_tiers)
    )
    has_ruin = bool((ca and ca.tier == SettlementTier.ABANDONED_RUIN) or (cb and cb.tier == SettlementTier.ABANDONED_RUIN))
    is_rough = (road.road_quality < 0.35)

    terrain = getattr(road, "terrain_type", RoadTerrain.VALLEY_FLATLANDS)
    weather = getattr(player, "current_weather", WeatherType.CLEAR)
    mercs: List[Mercenary] = getattr(player, "mercenaries", [])
    has_superstitious = any(m.has_trait("Superstitious") for m in mercs)

    weights: Dict[str, float] = {}

    # 1. BANDIT_TOLL: high on busy arterial highways / near ruins; rare on lonely rough outpost tracks
    if "BANDIT_TOLL" not in seen:
        if is_outpost_trail or is_rough:
            weights["BANDIT_TOLL"] = 0.04
        else:
            b_wt = 0.38 if road.danger_level > 0.4 else 0.24
            if has_ruin:
                b_wt += 0.12
            weights["BANDIT_TOLL"] = b_wt

    # 2. WASHED_OUT_MIRE
    if "WASHED_OUT_MIRE" not in seen:
        if terrain == RoadTerrain.FEN_MARSHLAND or weather == WeatherType.HEAVY_RAIN:
            weights["WASHED_OUT_MIRE"] = 0.28
        elif is_rough:
            weights["WASHED_OUT_MIRE"] = 0.18
        else:
            weights["WASHED_OUT_MIRE"] = 0.08

    # 3. MONSTER_STALKING
    if "MONSTER_STALKING" not in seen:
        if (
            terrain in (RoadTerrain.DEEP_TIMBER, RoadTerrain.FEN_MARSHLAND)
            or weather == WeatherType.THICK_FOG
            or road.danger_level > 0.45
        ):
            weights["MONSTER_STALKING"] = 0.18
        else:
            weights["MONSTER_STALKING"] = 0.06

    # 4. ROCKSLIDE_SWITCHBACK (Crag Highlands only)
    if "ROCKSLIDE_SWITCHBACK" not in seen:
        if terrain == RoadTerrain.CRAG_HIGHLANDS:
            weights["ROCKSLIDE_SWITCHBACK"] = 0.42 + (0.15 if is_rough else 0.0)
        else:
            weights["ROCKSLIDE_SWITCHBACK"] = 0.0

    # 5. FALLEN_TIMBER_DEADFALL (Deep Timber only)
    if "FALLEN_TIMBER_DEADFALL" not in seen:
        if terrain == RoadTerrain.DEEP_TIMBER:
            weights["FALLEN_TIMBER_DEADFALL"] = 0.42 + (0.15 if is_rough else 0.0)
        else:
            weights["FALLEN_TIMBER_DEADFALL"] = 0.0

    # 6. SINKHOLE_CORDUROY_ROT (Fen Marshland only)
    if "SINKHOLE_CORDUROY_ROT" not in seen:
        if terrain == RoadTerrain.FEN_MARSHLAND:
            weights["SINKHOLE_CORDUROY_ROT"] = 0.42 + (0.15 if is_rough else 0.0)
        else:
            weights["SINKHOLE_CORDUROY_ROT"] = 0.0

    # 7. BAD_WATER_COLIC
    if "BAD_WATER_COLIC" not in seen:
        weights["BAD_WATER_COLIC"] = 0.24 if (is_outpost_trail or is_rough) else 0.12

    # 8. SPOILED_PROVISIONS_WEEVILS
    if "SPOILED_PROVISIONS_WEEVILS" not in seen:
        grain_amt = getattr(player, "inventory", {}).get(Commodity.GRAIN.value, 0.0)
        if weather == WeatherType.HEAVY_RAIN or road.distance_days >= 2.5 or grain_amt >= 5.0:
            weights["SPOILED_PROVISIONS_WEEVILS"] = 0.22
        else:
            weights["SPOILED_PROVISIONS_WEEVILS"] = 0.10

    # 9. SPOOKED_DRAFT_STAMPEDE
    if "SPOOKED_DRAFT_STAMPEDE" not in seen:
        if (
            is_rough
            or weather == WeatherType.HEAVY_RAIN
            or getattr(player, "caravan_pace", None) == CaravanPace.FORCED_MARCH
        ):
            weights["SPOOKED_DRAFT_STAMPEDE"] = 0.26
        else:
            weights["SPOOKED_DRAFT_STAMPEDE"] = 0.10

    # 10. LOST_IN_THICK_MIST
    if "LOST_IN_THICK_MIST" not in seen:
        if weather in (WeatherType.THICK_FOG, WeatherType.EARLY_FROST):
            weights["LOST_IN_THICK_MIST"] = 0.36
        elif is_rough:
            weights["LOST_IN_THICK_MIST"] = 0.22
        else:
            weights["LOST_IN_THICK_MIST"] = 0.06

    # 11. STRANDED_ROADSIDE_PEDDLER
    if "STRANDED_ROADSIDE_PEDDLER" not in seen:
        weights["STRANDED_ROADSIDE_PEDDLER"] = 0.07 if is_outpost_trail else 0.14

    # 12. WAYSIDE_SHRINE_OMEN
    if "WAYSIDE_SHRINE_OMEN" not in seen:
        weights["WAYSIDE_SHRINE_OMEN"] = 0.14 + (0.08 if has_superstitious else 0.0)

    return {k: v for k, v in weights.items() if v > 0.0}


def check_and_generate_road_crisis(
    road: Road,
    player: Any,
    day: int,
    weather_risk: float = 0.0,
    world: Optional[Any] = None,
    rng: Optional[random.Random] = None,
    force_trigger: bool = False,
) -> Optional[RoadCrisis]:
    """
    Evaluates whether a context-weighted Oregon Trail crisis triggers on this travel day.
    Guarantees per-journey deduplication via `player.crises_seen_this_leg` (at most once per crisis type,
    including at most one BANDIT_TOLL per journey leg).
    """
    r = rng or random
    total_danger = min(0.95, road.danger_level + weather_risk)
    # Riding in convoy with an allied Rival Captain suppresses roadside encounters
    convoy_guards = getattr(player, "convoy_bonus_guards", 0)
    if convoy_guards > 0:
        total_danger = max(0.05, total_danger - min(0.25, convoy_guards * 0.06))

    if not force_trigger and r.random() > total_danger * 0.45:
        return None

    weight_map = compute_crisis_weights(road, player, world=world)
    if not weight_map:
        return None

    cand_types = list(weight_map.keys())
    cand_weights = list(weight_map.values())
    chosen_type = r.choices(cand_types, weights=cand_weights, k=1)[0]

    seen_set = getattr(player, "crises_seen_this_leg", None)
    if seen_set is None:
        player.crises_seen_this_leg = {chosen_type}
    else:
        seen_set.add(chosen_type)

    salt = r.randint(100, 999)

    if chosen_type == "BANDIT_TOLL":
        toll_cost = min(round(player.gold * 0.20 + 20.0, 1), 60.0)
        return RoadCrisis(
            crisis_id=f"crisis_bandit_{day}_{salt}",
            crisis_type="BANDIT_TOLL",
            title="The Black Pike Toll Checkpoint",
            description=(
                f"A barricade of felled pine trunks and iron-tipped caltrops blocks {road.name}. "
                "A dozen cloaked highwaymen step from the ditch, notched bows leveled at Lawrence's team."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Order Mercenary Shield Wall", "Command hired blades to draw steel and drive the highwaymen off.", "Checks combat skill. Greedy guards demand 15g hazard bonus."),
                CrisisOption(2, f"Pay Toll ({toll_cost:.0f}g)", "Hand over coin without bloodshed for safe passage.", f"Costs {toll_cost:.0f} gold."),
                CrisisOption(3, "Cut Across the Rough Brambles (Detour)", "Veer wagons into scrubland to bypass the blockade.", "Adds 2.0 days delay (1.0d with Mule-Whisperer)."),
            ],
            metadata={"demanded_toll": toll_cost},
        )

    if chosen_type == "WASHED_OUT_MIRE":
        return RoadCrisis(
            crisis_id=f"crisis_mire_{day}_{salt}",
            crisis_type="WASHED_OUT_MIRE",
            title="Washed-Out Culvert & Black Mire",
            description=(
                f"Recent rains have turned {road.name} into axle-deep morass. "
                "The stone culvert has collapsed, leaving a fifty-pace trench of liquid mud."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Manhandle Wagons Through the Mud", "Put shoulders to the wheels and heave the team across.", "Costs 1.0 day (0.5d with Mule-Whisperer) and 10 guard morale."),
                CrisisOption(2, "Jettison Heavy Cargo (5 stone)", "Dump lowest-value bulk cargo into the mire to lighten axles.", "Discards up to 5 units of bulk cargo."),
                CrisisOption(3, "Wait for the Ground to Drain", "Make camp on high ground until floodwaters recede.", "Adds 2.0 days delay."),
            ],
            metadata={},
        )

    if chosen_type == "MONSTER_STALKING":
        bribe_food_qty = min(5.0, sum(player.inventory.values()))
        return RoadCrisis(
            crisis_id=f"crisis_beast_{day}_{salt}",
            crisis_type="MONSTER_STALKING",
            title="The Moor Stalker in the Mist",
            description=(
                f"As dusk settles over {road.name}, guttural breathing echoes from the ridge above. "
                "A pair of yellow predatory eyes tracks the caravan through the birch trees."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Form Perimeter with Torches & Steel", "Circle the draught beasts and stand guard until dawn.", "Superstitious & Beast-Fearing guards suffer heavy morale drops."),
                CrisisOption(2, f"Scatter Provisions & Decoy Cargo ({bribe_food_qty:.0f} units)", "Toss Grain or salted meat behind to distract the predator.", "Loses up to 4 units of provisions."),
                CrisisOption(3, "Spur Horses into a Panic Gallop", "Whip the team into a dead sprint through the fog.", "40% risk of throwing a wagon rim (+1.0d delay) unless Mule-Whisperer."),
            ],
            metadata={"bribe_food": bribe_food_qty},
        )

    if chosen_type == "ROCKSLIDE_SWITCHBACK":
        return RoadCrisis(
            crisis_id=f"crisis_rockslide_{day}_{salt}",
            crisis_type="ROCKSLIDE_SWITCHBACK",
            title="Collapsed Switchback & Shale Slide",
            description=(
                f"Granite slabs and razor-sharp talus have crashed onto a narrow cliff shelf along {road.name}, "
                "completely choking the single-wagon track."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Clear Stone by Hand", "Put guards and teamsters to prying boulders off the ledge with iron bars.", "Costs 1.0 day, -10 draft stamina, -8 guard morale (Stoic guards halve loss)."),
                CrisisOption(2, "Unhitch & Winch Along Outer Lip", "Ease the lightened wagon past the rubble edge inch by inch.", "Mule-Whisperer succeeds cleanly; else -10% wagon condition."),
                CrisisOption(3, "Detour Down the Scree Slope", "Pick a steep goat path around the slide over sharp slate.", "Costs 1.5 days delay, -20% horse shoes, -12 draft stamina."),
            ],
            metadata={},
        )

    if chosen_type == "FALLEN_TIMBER_DEADFALL":
        return RoadCrisis(
            crisis_id=f"crisis_deadfall_{day}_{salt}",
            crisis_type="FALLEN_TIMBER_DEADFALL",
            title="Wind-Felled Timber Deadfall",
            description=(
                f"Gale winds snapped three ancient fir trunks across {road.name}, creating a jagged wall of wet resinous logs and tangled boughs."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Saw Through & Salvage Free Timber", "Buck the trunks clean and load 2.0 free Timber onto your wagon.", "Costs 1.0 day; gains +2.0 Timber if cargo room permits."),
                CrisisOption(2, "Drag Wagons Through the Brush", "Force the axle hubs over splintered stumps and undergrowth.", "Risks -8% wagon wear (-4% with Mule-Whisperer)."),
                CrisisOption(3, "Burn a Narrow Clearing", "Stack dry kindling and torch the tangled crown off the track.", "Costs 0.5 days; 50% risk of spooking draft beast (-15 stamina)."),
            ],
            metadata={},
        )

    if chosen_type == "SINKHOLE_CORDUROY_ROT":
        return RoadCrisis(
            crisis_id=f"crisis_corduroy_{day}_{salt}",
            crisis_type="SINKHOLE_CORDUROY_ROT",
            title="Sunken Corduroy & Peat Sinkhole",
            description=(
                f"The waterlogged log roadbed along {road.name} has rotted away, plunging a foreleg of your draft beast into black peat mire."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Lever Beast Out with Timber Poles", "Shove sturdy poles beneath the traces to pry the animal free.", "Uses 1.0 Timber if carried for 0 injury; else -20 stamina (risks Footsore)."),
                CrisisOption(2, "Unload & Hand-Carry Crates Across", "Empty the wagon bed and porter every chest over firmer hummocks.", "Costs 1.0 day; Sticky-Fingered guards may pilfer cargo."),
                CrisisOption(3, "Flog the Team Straight Through", "Crack whips and power the axles across before the sinkhole swallows them.", "Costs -10% wagon condition and -20 draft stamina."),
            ],
            metadata={},
        )

    if chosen_type == "BAD_WATER_COLIC":
        return RoadCrisis(
            crisis_id=f"crisis_colic_{day}_{salt}",
            crisis_type="BAD_WATER_COLIC",
            title="Tainted Spring & Colic Fever",
            description=(
                f"A mineral-tainted wayside spring along {road.name} has left your draft beast sweating and doubled with colic cramps while guards clutch their bellies."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Dose with Brine & Field Remedies", "Administer salt-water drench or hardy camp herbs immediately.", "Costs 1.0 Salt/Spice (or FREE instant save with Frugal/Veteran guard)."),
                CrisisOption(2, "Pitch Camp & Boil Fresh Water", "Halt the column to build fires, skim clear springwater, and wait out the fever.", "Costs 1.0 day; clean recovery."),
                CrisisOption(3, "Push On Sick Under the Whip", "Refuse to lose daylight despite groaning bellies and trembling flanks.", "Costs -25 draft stamina and -15 morale to all guards."),
            ],
            metadata={},
        )

    if chosen_type == "SPOILED_PROVISIONS_WEEVILS":
        return RoadCrisis(
            crisis_id=f"crisis_weevils_{day}_{salt}",
            crisis_type="SPOILED_PROVISIONS_WEEVILS",
            title="Dampness & Weevil-Fouled Stores",
            description=(
                f"Persistent road damp along {road.name} seeped into the ration chests overnight—black mold and flour-weevils threaten the caravan's bread."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Re-Cure Stores with Salt/Spice", "Pack salt crystals and dry spice through the barrels to halt the rot.", "Costs 0.5 Salt/Spice for instant save (else loses 2.0 Grain)."),
                CrisisOption(2, "Send Guards Out to Forage & Hunt", "Scatter retainers through the woods to replace spoiled rations with fresh game.", "Costs 1.0 day (0.5d & +5 morale with Forager guard)."),
                CrisisOption(3, "Serve Moldy Rations Anyway", "Scrape off the worst green crusts and order the men to eat.", "Guards lose 20 morale; Greedy guards demand 10g compensation."),
            ],
            metadata={},
        )

    if chosen_type == "SPOOKED_DRAFT_STAMPEDE":
        return RoadCrisis(
            crisis_id=f"crisis_stampede_{day}_{salt}",
            crisis_type="SPOOKED_DRAFT_STAMPEDE",
            title="Spooked Draft Beast & Bolting Traces",
            description=(
                f"A sudden rock-snap and startled grouse covey along {road.name} sends your draft team rearing violently between the shafts!"
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Soothe & Steady the Traces", "Grab the cheek-strap and talk the panicked animal back to calm.", "Mule-Whisperer succeeds cleanly; else 50% risk of throwing an iron shoe."),
                CrisisOption(2, "Jam the Iron Brake-Lever Hard", "Lock both rear wheels on the gravel to halt the runaway wagon.", "Saves the horse cleanly, costs -10% wagon condition."),
                CrisisOption(3, "Cut the Traces & Round Up the Team", "Slash the leather straps before the cart overturns and chase the beast down.", "Costs 1.0 day and -10 draft stamina."),
            ],
            metadata={},
        )

    if chosen_type == "LOST_IN_THICK_MIST":
        return RoadCrisis(
            crisis_id=f"crisis_mist_{day}_{salt}",
            crisis_type="LOST_IN_THICK_MIST",
            title="Whiteout Mist & Vanished Waystones",
            description=(
                f"A wool-thick curtain of mist swallowed {road.name}, hiding every milestone, wheel-rut, and ridge silhouette within ten paces."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Trust Veteran Guard's Dead-Reckoning", "Follow wind direction, moss growth, and veteran compass instincts.", "0 delay if Veteran present (reveals trait); else 0.5 day caution."),
                CrisisOption(2, "Halt Camp Until Visibility Clears", "Tie off lanterns on the tailgate and wait for the sun to burn off the mist.", "Costs 1.0 day safely."),
                CrisisOption(3, "March Blind by Gut Instinct", "Keep whipping the team forward through the soup to save daylight.", "50% normal progress; 50% wandering 1.5 days off-track + -8% wagon wear."),
            ],
            metadata={},
        )

    if chosen_type == "STRANDED_ROADSIDE_PEDDLER":
        return RoadCrisis(
            crisis_id=f"crisis_peddler_{day}_{salt}",
            crisis_type="STRANDED_ROADSIDE_PEDDLER",
            title="Stranded Peddler & Overturned Handcart",
            description=(
                f"By a ditch along {road.name}, a shivering traveling peddler sits beside a snapped handcart, begging passing merchants for dry bread or spare timber."
            ),
            danger_level=road.danger_level,
            options=[
                CrisisOption(1, "Spare 2.0 Grain or Timber (+8g if empty)", "Help right their cart and share staples in the spirit of the road.", "Refreshes destination market & customs intel; Stoic/Oathbound +10 morale."),
                CrisisOption(2, "Buy Their Stranded Goods at 50% Discount", "Offer hard silver on the spot for cargo they can no longer haul.", "Acquires up to 4.0 discounted Grain or Salt/Spice if space permits."),
                CrisisOption(3, "Ignore Them & Whip Past", "Refuse to slow the caravan for another merchant's misfortune.", "Oathbound/Stoic guards lose 10 morale."),
            ],
            metadata={},
        )

    # WAYSIDE_SHRINE_OMEN
    return RoadCrisis(
        crisis_id=f"crisis_shrine_{day}_{salt}",
        crisis_type="WAYSIDE_SHRINE_OMEN",
        title="Defaced Traveler's Cairn & Crossroads Omen",
        description=(
            f"At a lonely fork along {road.name}, the ancient stone way-shrine lies kicked apart in the heather beside freshly spilled raven feathers."
        ),
        danger_level=road.danger_level,
        options=[
            CrisisOption(1, "Rebuild the Stone Cairn Respectfully", "Spend half a day restacking the traveler stones and muttering safe-road prayers.", "Costs 0.5 days; Superstitious guards gain +20 morale and reveal trait."),
            CrisisOption(2, "Leave a 5g Copper Coin Offering", "Toss bright coin into the shrine hollow without halting the wheels.", "Costs 5g, 0 delay; satisfies Superstitious guards (+8 morale)."),
            CrisisOption(3, "Scoff at Omens & March Past", "Mock peasant superstition and drive the team straight through the crossroads.", "0 delay/cost; Superstitious guards lose 35 morale and reveal trait!"),
        ],
        metadata={},
    )


def _apply_delay(player: Any, delay_days: float):
    if delay_days > 0.0:
        player.road_progress_days = max(0.0, round(player.road_progress_days - (delay_days * 0.5), 2))


def _adjust_horse_stamina(player: Any, delta: float):
    da = getattr(player, "draft_animal", None)
    if not da:
        return
    da.stamina = max(0.0, min(100.0, round(da.stamina + delta, 1)))
    if da.stamina < 25.0 and da.health_status == AnimalHealthStatus.SOUND:
        da.health_status = AnimalHealthStatus.FOOTSORE


def resolve_road_crisis(
    crisis: RoadCrisis,
    option_id: int,
    player: Any,
    road: Road,
    day: int,
    rng: Optional[random.Random] = None,
) -> CrisisResolution:
    """
    Executes the merchant's decision, calculates consequences across all 12 Oregon Trail
    crisis types, checks mercenary traits, and logs the incident into the journey log.
    """
    r = rng or random
    mercs: List[Mercenary] = getattr(player, "mercenaries", [])
    trait_reactions: List[str] = []
    gold_lost = 0.0
    cargo_lost: Dict[str, float] = {}
    delay_days = 0.0
    casualties: List[str] = []
    outcome = ""

    ctype = crisis.crisis_type

    if ctype == "BANDIT_TOLL":
        if option_id == 1:
            convoy_guards = getattr(player, "convoy_bonus_guards", 0)
            total_skill = sum(m.combat_skill for m in mercs) + (convoy_guards * 3)
            if convoy_guards > 0:
                trait_reactions.append(f"Allied convoy escorts (+{convoy_guards} blades) bolstered your wagon shield wall!")

            for m in mercs:
                if m.has_trait("Extortionist") or m.has_trait("Greedy"):
                    if player.gold >= 15.0:
                        player.gold = round(player.gold - 15.0, 2)
                        gold_lost += 15.0
                        m.reveal_trait("Extortionist", f"Day {day}: Demanded 15.0g hazard pay before drawing steel")
                        trait_reactions.append("Greedy mercenaries demanded 15.0g hazard pay before drawing steel.")
                    else:
                        m.reveal_trait("Extortionist", f"Day {day}: Mutinously fought half-heartedly when refused hazard coin")
                        trait_reactions.append("Greedy mercenaries grumbled mutinously at the lack of hazard coin, fighting half-heartedly.")
                        total_skill -= 4
                if m.has_trait("Veteran"):
                    m.reveal_trait("Veteran", f"Day {day}: Formed tight spear wall at road bottleneck")
                    trait_reactions.append("Veteran guards formed a tight spear wall, controlling the road bottleneck.")
                    total_skill += 4
                if m.has_trait("Unflinching") or m.has_trait("Stoic"):
                    m.reveal_trait("Unflinching", f"Day {day}: Refused to yield an inch of ground to highwaymen")
                    trait_reactions.append("Stoic retainers refused to yield an inch of ground.")
                if m.has_trait("Bloodthirsty"):
                    m.reveal_trait("Bloodthirsty", f"Day {day}: Broke ranks to pursue bandits into scrubland")
                    trait_reactions.append(f"{m.name} (Bloodthirsty) broke ranks with a war cry, chasing the highwaymen into the rocks.")
                    total_skill += 2
                if m.has_trait("Arrow-Shy"):
                    m.morale = max(10, m.morale - 20)
                    m.reveal_trait("Arrow-Shy", f"Day {day}: Cowered behind wagons during bandit archer barrage")
                    trait_reactions.append(f"{m.name} (Arrow-Shy) ducked behind the wagon tailboard as arrows thudded into the pine.")
                    total_skill -= 2

            if total_skill >= 12 or (mercs and r.random() < 0.75):
                outcome = "The mercenaries shattered the bandit line with disciplined thrusts. The highwaymen broke and fled into the hills."
            else:
                stolen = min(player.gold, 25.0)
                player.gold = round(player.gold - stolen, 2)
                gold_lost += stolen
                outcome = f"A bloody skirmish ensued! The guards held, but the bandits snatched {stolen:.0f}g in loose coin before scattering."
        elif option_id == 2:
            toll = crisis.metadata.get("demanded_toll", 30.0)
            toll_paid = min(player.gold, toll)
            player.gold = round(player.gold - toll_paid, 2)
            gold_lost += toll_paid
            outcome = f"Lawrence negotiated with the bandit captain, paying {toll_paid:.1f}g for safe passage without blood spilt."
            for m in mercs:
                if m.has_trait("Veteran"):
                    m.reveal_trait("Veteran", f"Day {day}: Openly voiced disgust at paying toll to bandits")
                    trait_reactions.append(f"{m.name} spat in disgust at paying off common highway filth.")
        else:
            has_mule = False
            for m in mercs:
                if m.has_trait("Mule-Whisperer"):
                    has_mule = True
                    m.reveal_trait("Mule-Whisperer", f"Day {day}: Guided draft team through scrubland detour")
                    trait_reactions.append(f"{m.name} (Mule-Whisperer) expertly guided the draught mules through rough briars, halving travel delays.")
            delay_days = 1.0 if has_mule else 2.0
            player.road_progress_days = max(0.0, player.road_progress_days - 0.5)
            outcome = f"Lawrence veered the wagons off-road through thorny scrub, bypassing the ambush at the cost of {delay_days:.1f} days of hard marching."

    elif ctype == "WASHED_OUT_MIRE":
        if option_id == 1:
            has_mule = False
            for m in mercs:
                if m.has_trait("Mule-Whisperer"):
                    has_mule = True
                    m.reveal_trait("Mule-Whisperer", f"Day {day}: Coaxed draft beasts through muddy culvert")
                    trait_reactions.append(f"{m.name} (Mule-Whisperer) calmed the panicked mules, cutting hauling time in half.")
                if m.has_trait("Sticky-Fingered"):
                    m.reveal_trait("Sticky-Fingered", f"Day {day}: Caught pocketing loose cargo during muddy wagon unloading")
                    trait_reactions.append(f"{m.name} (Sticky-Fingered) was caught pocketing loose goods while unloading muddy crates!")
            delay_days = 0.5 if has_mule else 1.0
            outcome = f"Guards and horses strained against the mud, hauling the wagons through the mire in {delay_days:.1f} days."
            for m in mercs:
                m.morale = max(10, m.morale - 10)
        elif option_id == 2:
            jettisoned_comm = None
            for comm in ["Grain", "Timber", "Iron Ore", "Weapons", "Salt/Spice"]:
                if player.inventory.get(comm, 0.0) >= 5.0:
                    player.inventory[comm] -= 5.0
                    cargo_lost[comm] = 5.0
                    jettisoned_comm = comm
                    break
                elif player.inventory.get(comm, 0.0) > 0:
                    q = player.inventory[comm]
                    player.inventory[comm] = 0.0
                    cargo_lost[comm] = q
                    jettisoned_comm = comm
                    break
            if jettisoned_comm:
                outcome = f"Lawrence ordered {cargo_lost[jettisoned_comm]:.1f} units of {jettisoned_comm} thrown into the swamp to lighten the wagons and roll across."
            else:
                outcome = "With no heavy cargo to jettison, the caravan had to dig out the wheels by hand."
                delay_days = 1.5
        else:
            delay_days = 2.0
            outcome = "Lawrence ordered camp pitched on granite ground, resting until water levels dropped and the road dried."

    elif ctype == "MONSTER_STALKING":
        if option_id == 1:
            for m in mercs:
                if m.has_trait("Beast-Fearing"):
                    m.morale = max(10, m.morale - 35)
                    m.reveal_trait("Beast-Fearing", f"Day {day}: Panicked at yellow eyes of the Moor Stalker")
                    trait_reactions.append(f"{m.name} (Beast-Fearing) backed away into the wagon shadows, terrified of the beast.")
                if m.has_trait("Superstitious"):
                    m.morale = max(10, m.morale - 30)
                    m.reveal_trait("Superstitious", f"Day {day}: Burned pitch wards against nocturnal beast")
                    trait_reactions.append(f"{m.name} trembled at the beast's howling, clutching protective charms.")
                if m.has_trait("Veteran"):
                    m.reveal_trait("Veteran", f"Day {day}: Maintained pitch torches throughout the night")
                    trait_reactions.append("The veteran guards kept pine pitch burning, keeping the beast at bay until daybreak.")
            outcome = "A tense night under torchlight: the predator circled the wagons but dared not charge the bristling pikes."
        elif option_id == 2:
            food_thrown = 0.0
            for comm in ["Grain", "Salt/Spice"]:
                if player.inventory.get(comm, 0.0) >= 4.0:
                    player.inventory[comm] -= 4.0
                    cargo_lost[comm] = 4.0
                    food_thrown = 4.0
                    break
            outcome = f"Lawrence scattered {food_thrown:.0f} units of provisions into the ditch. The beast feasted on the scraps while the caravan rolled past."
        else:
            has_mule = any(m.has_trait("Mule-Whisperer") for m in mercs)
            if has_mule:
                outcome = "With expert teamster handling, the draught beasts galloped in stride, outrunning the beast without throwing a wheel."
            elif r.random() < 0.40:
                delay_days = 1.0
                outcome = "A panicked dash through the fog threw an iron rim from the rear wagon! Repairs cost 1 full day."
            else:
                outcome = "Whips cracked and horses surged, outrunning the stalking beast through the misty hollows without loss."

    elif ctype == "ROCKSLIDE_SWITCHBACK":
        if option_id == 1:
            delay_days = 1.0
            _apply_delay(player, delay_days)
            _adjust_horse_stamina(player, -10.0)
            for m in mercs:
                if m.has_trait("Unflinching") or m.has_trait("Stoic"):
                    m.morale = max(10, m.morale - 4)
                    m.reveal_trait("Unflinching", f"Day {day}: Levered granite boulders off the cliff shelf without complaint")
                    trait_reactions.append(f"{m.name} (Stoic) heaved granite blocks tirelessly, keeping the men steady.")
                else:
                    m.morale = max(10, m.morale - 8)
            outcome = "Guards and teamsters pried granite boulders over the cliff edge by hand, clearing the track in 1.0 day."
        elif option_id == 2:
            has_mule = any(m.has_trait("Mule-Whisperer") for m in mercs)
            if has_mule:
                for m in mercs:
                    if m.has_trait("Mule-Whisperer"):
                        m.reveal_trait("Mule-Whisperer", f"Day {day}: Steadied traces across cliff rockslide lip")
                        trait_reactions.append(f"{m.name} (Mule-Whisperer) guided the wheels cleanly past the chasm drop!")
                outcome = "Your Mule-Whisperer led the unhitched team and winched the wagon smoothly around the rockslide with zero damage."
            else:
                player.wagon_condition = max(0.0, round(player.wagon_condition - 10.0, 1))
                outcome = f"Scree scraped the underside beams while winching past the cliff edge (-10% wagon wear -> {player.wagon_condition:.1f}%)."
        else:
            delay_days = 1.5
            _apply_delay(player, delay_days)
            _adjust_horse_stamina(player, -12.0)
            da = getattr(player, "draft_animal", None)
            if da:
                da.shoe_condition = max(0.0, round(da.shoe_condition - 20.0, 1))
            outcome = "Picked a jagged scree detour below the slide, losing 1.5 days and grinding iron shoes against sharp slate (-20% shoe condition)."

    elif ctype == "FALLEN_TIMBER_DEADFALL":
        if option_id == 1:
            delay_days = 1.0
            _apply_delay(player, delay_days)
            free_wt = max(0.0, player.capacity - player.get_inventory_weight())
            salvaged = min(2.0, round(free_wt / max(0.1, get_commodity_weight(Commodity.TIMBER.value)), 1))
            if salvaged > 0.0:
                player.inventory[Commodity.TIMBER.value] = round(player.inventory.get(Commodity.TIMBER.value, 0.0) + salvaged, 2)
                outcome = f"Sawed the fallen pines clear in 1.0 day and salvaged +{salvaged:.1f} free Timber onto the wagon!"
            else:
                outcome = "Sawed the fallen trunks clear in 1.0 day, though the wagon bed was too full to haul extra logs."
        elif option_id == 2:
            has_mule = any(m.has_trait("Mule-Whisperer") for m in mercs)
            wear = 4.0 if has_mule else 8.0
            player.wagon_condition = max(0.0, round(player.wagon_condition - wear, 1))
            outcome = f"Dragged the axles straight through snapping pine branches (-{wear:.0f}% wagon condition -> {player.wagon_condition:.1f}%)."
        else:
            delay_days = 0.5
            _apply_delay(player, delay_days)
            has_mule = any(m.has_trait("Mule-Whisperer") for m in mercs)
            if not has_mule and r.random() < 0.50:
                _adjust_horse_stamina(player, -15.0)
                outcome = "Crackling resin embers startled the draft team during the burn (-0.5d delay, -15% horse stamina)."
            else:
                outcome = "Burned a clean gap through the tangled crowns in 0.5 days and rolled over warm ash."

    elif ctype == "SINKHOLE_CORDUROY_ROT":
        if option_id == 1:
            if player.inventory.get(Commodity.TIMBER.value, 0.0) >= 1.0:
                player.inventory[Commodity.TIMBER.value] = round(player.inventory[Commodity.TIMBER.value] - 1.0, 2)
                cargo_lost[Commodity.TIMBER.value] = 1.0
                outcome = "Wedged a spare Timber log under the traces and levered your draft beast safely out with zero injury!"
            else:
                _adjust_horse_stamina(player, -20.0)
                outcome = "With no spare timber poles, the beast thrashed free out of deep peat exhausted (-20% stamina)."
        elif option_id == 2:
            delay_days = 1.0
            _apply_delay(player, delay_days)
            for m in mercs:
                if m.has_trait("Sticky-Fingered"):
                    m.reveal_trait("Sticky-Fingered", f"Day {day}: Pilfered during sinkhole crate portage")
                    stolen_item = next((c for c, q in player.inventory.items() if q >= 1.0), None)
                    if stolen_item:
                        player.inventory[stolen_item] = round(player.inventory[stolen_item] - 1.0, 2)
                        cargo_lost[stolen_item] = 1.0
                        trait_reactions.append(f"{m.name} (Sticky-Fingered) pocketed 1.0 {stolen_item} in the swamp reeds!")
                    else:
                        stolen_g = min(player.gold, 6.0)
                        player.gold = round(player.gold - stolen_g, 2)
                        gold_lost += stolen_g
                        trait_reactions.append(f"{m.name} (Sticky-Fingered) slipped {stolen_g:.0f}g from a dropped satchel!")
            outcome = "Unloaded the entire wagon bed and carried crates hand-by-hand across the bog in 1.0 day."
        else:
            player.wagon_condition = max(0.0, round(player.wagon_condition - 10.0, 1))
            _adjust_horse_stamina(player, -20.0)
            outcome = f"Forced the team across rotting corduroy logs—cracking floorboards (-10% wagon wear -> {player.wagon_condition:.1f}%, -20% horse stamina)."

    elif ctype == "BAD_WATER_COLIC":
        if option_id == 1:
            remedy_merc = next((m for m in mercs if m.has_trait("Frugal") or m.has_trait("Veteran")), None)
            if player.inventory.get(Commodity.SALT_SPICE.value, 0.0) >= 1.0:
                player.inventory[Commodity.SALT_SPICE.value] = round(player.inventory[Commodity.SALT_SPICE.value] - 1.0, 2)
                cargo_lost[Commodity.SALT_SPICE.value] = 1.0
                outcome = "Administered a salt-and-herb drench (cost 1.0 Salt/Spice), settling the colic cramps almost immediately."
            elif remedy_merc:
                t_name = "Frugal" if remedy_merc.has_trait("Frugal") else "Veteran"
                remedy_merc.reveal_trait(t_name, f"Day {day}: Brewed field willow-bark & charcoal colic remedy")
                trait_reactions.append(f"{remedy_merc.name} ({t_name}) brewed a crisp field remedy from willow-bark and wagon charcoal!")
                outcome = "Field remedies cured the colic completely at zero gold or delay."
            else:
                delay_days = 0.5
                _apply_delay(player, delay_days)
                _adjust_horse_stamina(player, -10.0)
                outcome = "With no Salt/Spice or field medic, waited 0.5 days nursing the sickened team (-10% stamina)."
        elif option_id == 2:
            delay_days = 1.0
            _apply_delay(player, delay_days)
            outcome = "Halted camp for 1.0 day to boil fresh spring water and rest until every cramp passed cleanly."
        else:
            _adjust_horse_stamina(player, -25.0)
            for m in mercs:
                m.morale = max(10, m.morale - 15)
            outcome = "Drove sick horses and nauseous guards down the trail regardless (-25% horse stamina, -15 guard morale)."

    elif ctype == "SPOILED_PROVISIONS_WEEVILS":
        if option_id == 1:
            if player.inventory.get(Commodity.SALT_SPICE.value, 0.0) >= 0.5:
                player.inventory[Commodity.SALT_SPICE.value] = round(player.inventory[Commodity.SALT_SPICE.value] - 0.5, 2)
                cargo_lost[Commodity.SALT_SPICE.value] = 0.5
                outcome = "Sprinkled 0.5 Salt/Spice through the ration casks, saving every loaf and grain sack."
            elif player.inventory.get(Commodity.GRAIN.value, 0.0) >= 2.0:
                player.inventory[Commodity.GRAIN.value] = round(player.inventory[Commodity.GRAIN.value] - 2.0, 2)
                cargo_lost[Commodity.GRAIN.value] = 2.0
                outcome = "Without spare salt, had to cull and burn 2.0 weevil-ridden Grain before the rot spread."
            else:
                for m in mercs:
                    m.morale = max(10, m.morale - 10)
                outcome = "No salt on hand—cut away the spoiled crusts and tightened belts (-10 guard morale)."
        elif option_id == 2:
            has_forager = False
            for m in mercs:
                if m.has_trait("Forager"):
                    has_forager = True
                    m.morale = min(100, m.morale + 5)
                    m.reveal_trait("Forager", f"Day {day}: Snared wild rabbits and dry herbs to replace fouled bread")
                    trait_reactions.append(f"{m.name} (Forager) brought back fresh hares and wild herbs in half the time (+5 morale)!")
            delay_days = 0.5 if has_forager else 1.0
            _apply_delay(player, delay_days)
            outcome = f"Retainers hunted and foraged fresh camp provisions, delaying travel by {delay_days:.1f} days."
        else:
            for m in mercs:
                m.morale = max(10, m.morale - 20)
                if m.has_trait("Greedy") or m.has_trait("Extortionist"):
                    m.reveal_trait("Extortionist", f"Day {day}: Demanded 10g food allowance over moldy bread")
                    comp = min(player.gold, 10.0)
                    player.gold = round(player.gold - comp, 2)
                    gold_lost += comp
                    trait_reactions.append(f"{m.name} (Greedy) refused moldy bread and extracted {comp:.0f}g ration pay!")
            outcome = "Guards choked down sour, weevil-spotted bread in stony silence (-20 guard morale)."

    elif ctype == "SPOOKED_DRAFT_STAMPEDE":
        if option_id == 1:
            has_mule = False
            for m in mercs:
                if m.has_trait("Mule-Whisperer"):
                    has_mule = True
                    m.reveal_trait("Mule-Whisperer", f"Day {day}: Calmed bolting draft beast with quiet hand")
                    trait_reactions.append(f"{m.name} (Mule-Whisperer) murmured low to the beast, steadying the harness with zero loss!")
            if has_mule:
                outcome = "Your Mule-Whisperer calmed the bolting team smoothly before a single strap parted."
            elif r.random() < 0.50:
                da = getattr(player, "draft_animal", None)
                if da:
                    da.thrown_shoe = True
                    da.shoe_condition = max(0.0, round(da.shoe_condition - 20.0, 1))
                outcome = "Managed to rein the panicked team in, though she wrench-threw an iron horseshoe on sharp cobbles (-15% speed until shod)!"
            else:
                outcome = "Caught the bridle just in time and walked the trembling team slowly back onto the track."
        elif option_id == 2:
            player.wagon_condition = max(0.0, round(player.wagon_condition - 10.0, 1))
            outcome = f"Slammed the iron brake-lever until sparks flew—sparing the horse at the cost of -10% wagon wear ({player.wagon_condition:.1f}%)."
        else:
            delay_days = 1.0
            _apply_delay(player, delay_days)
            _adjust_horse_stamina(player, -10.0)
            outcome = "Cut the leather traces free and spent 1.0 day rounding up the team and splicing rawhide harness straps (-10% horse stamina)."

    elif ctype == "LOST_IN_THICK_MIST":
        if option_id == 1:
            vet = next((m for m in mercs if m.has_trait("Veteran")), None)
            if vet:
                vet.reveal_trait("Veteran", f"Day {day}: Navigated whiteout mist by moss, slope, and wind")
                trait_reactions.append(f"{vet.name} (Veteran) read the slope and moss lines flawlessly—zero time lost!")
                outcome = "Your veteran scout kept the caravan dead on the highway line despite zero visibility."
            else:
                delay_days = 0.5
                _apply_delay(player, delay_days)
                outcome = "Moved slowly by lantern and rope-tether through the mist (0.5 day caution delay)."
        elif option_id == 2:
            delay_days = 1.0
            _apply_delay(player, delay_days)
            outcome = "Anchored camp beside a windbreak until midday sun cleared the mist (1.0 day delay)."
        else:
            if r.random() < 0.50:
                outcome = "A bold blind march hit the far waystone cleanly—zero delay!"
            else:
                delay_days = 1.5
                _apply_delay(player, delay_days)
                player.wagon_condition = max(0.0, round(player.wagon_condition - 8.0, 1))
                outcome = f"Wandered a mile off-track into boulder scrub before finding the highway again (1.5 days lost, -8% wagon wear -> {player.wagon_condition:.1f}%)."

    elif ctype == "STRANDED_ROADSIDE_PEDDLER":
        if option_id == 1:
            shared = None
            for comm in (Commodity.GRAIN.value, Commodity.TIMBER.value):
                if player.inventory.get(comm, 0.0) >= 2.0:
                    player.inventory[comm] = round(player.inventory[comm] - 2.0, 2)
                    cargo_lost[comm] = 2.0
                    shared = f"2.0 {comm}"
                    break
            if not shared:
                gift_g = min(player.gold, 8.0)
                player.gold = round(player.gold - gift_g, 2)
                gold_lost += gift_g
                shared = f"{gift_g:.0f}g"

            world_ref = getattr(player, "_world_ref", None)
            dest_cid = getattr(player, "target_city", None) or road.city_b
            intel_note = ""
            if world_ref and dest_cid in world_ref.cities:
                dest_city = world_ref.cities[dest_cid]
                player.update_city_prices_direct(dest_city, day=day)
                intel_note = f" Refreshed live market prices & customs intel for {dest_city.name}!"

            for m in mercs:
                if m.has_trait("Oathbound") or m.has_trait("Stoic"):
                    m.morale = min(100, m.morale + 10)
                    m.reveal_trait("Oathbound", f"Day {day}: Approved aiding stranded roadside travelers")
                    trait_reactions.append(f"{m.name} (Oathbound) nodded warmly at keeping the fellowship of the road (+10 morale).")
            outcome = f"Spared {shared} to mend the peddler's cart.{intel_note}"
        elif option_id == 2:
            bought_note = "Could not load distressed goods—insufficient gold or wagon space."
            world_ref = getattr(player, "_world_ref", None)
            ref_city = world_ref.cities.get(road.city_a) if (world_ref and road.city_a in world_ref.cities) else None
            for comm in (Commodity.SALT_SPICE.value, Commodity.GRAIN.value):
                unit_p = (ref_city.current_prices.get(comm, 25.0) if ref_city else 25.0) * 0.50
                free_wt = max(0.0, player.capacity - player.get_inventory_weight())
                qty = min(4.0, round(free_wt / max(0.1, get_commodity_weight(comm)), 1), round(player.gold / max(1.0, unit_p), 1))
                if qty >= 1.0:
                    cost = round(qty * unit_p, 2)
                    player.gold = round(player.gold - cost, 2)
                    gold_lost += cost
                    player.inventory[comm] = round(player.inventory.get(comm, 0.0) + qty, 2)
                    bought_note = f"Bought {qty:.1f} {comm} at 50% distress discount ({unit_p:.1f}g/unit, {cost:.1f}g total)!"
                    break
            outcome = bought_note
        else:
            for m in mercs:
                if m.has_trait("Oathbound") or m.has_trait("Stoic"):
                    m.morale = max(10, m.morale - 10)
                    trait_reactions.append(f"{m.name} looked back grimly at leaving travelers stranded (-10 morale).")
            outcome = "Snapped the reins and left the stranded peddler coughing in your dust."

    else:  # WAYSIDE_SHRINE_OMEN
        if option_id == 1:
            delay_days = 0.5
            _apply_delay(player, delay_days)
            for m in mercs:
                if m.has_trait("Superstitious"):
                    m.morale = min(100, m.morale + 20)
                    m.reveal_trait("Superstitious", f"Day {day}: Reverently rebuilt the defaced roadside cairn")
                    trait_reactions.append(f"{m.name} (Superstitious) visibly relaxed after stacking the cairn stones (+20 morale)!")
            outcome = "Spent 0.5 days righting the stone cairn cleanly—putting superstitious nerves at ease."
        elif option_id == 2:
            off = min(player.gold, 5.0)
            player.gold = round(player.gold - off, 2)
            gold_lost += off
            for m in mercs:
                if m.has_trait("Superstitious"):
                    m.morale = min(100, m.morale + 8)
                    m.reveal_trait("Superstitious", f"Day {day}: Crossed self gratefully at coin shrine offering")
                    trait_reactions.append(f"{m.name} (Superstitious) whispered thanks at the copper offering (+8 morale).")
            outcome = f"Tossed {off:.0f}g onto the shrine stone without slowing the wheels."
        else:
            for m in mercs:
                if m.has_trait("Superstitious"):
                    m.morale = max(10, m.morale - 35)
                    m.reveal_trait("Superstitious", f"Day {day}: Terrified by marching past a broken shrine omen")
                    trait_reactions.append(f"{m.name} (Superstitious) went pale and rattled wards under their breath (-35 morale)!")
            outcome = "Scoffed at old stones and rolled straight past the defaced cairn."

    res = CrisisResolution(
        crisis_id=crisis.crisis_id,
        chosen_option=option_id,
        outcome_summary=outcome,
        gold_lost=gold_lost,
        cargo_lost=cargo_lost,
        travel_delay_days=delay_days,
        casualties=casualties,
        trait_reactions=trait_reactions,
    )

    player.log_journey(
        day=day,
        location_id=road.road_id,
        action_type="ROAD_CRISIS_DECISION",
        summary=f"[{crisis.title}] {outcome} " + (" ".join(trait_reactions) if trait_reactions else ""),
        details={
            "crisis_type": ctype,
            "chosen_option": option_id,
            "gold_lost": gold_lost,
            "cargo_lost": cargo_lost,
            "delay_days": delay_days,
            "trait_reactions": trait_reactions,
        },
    )
    return res
