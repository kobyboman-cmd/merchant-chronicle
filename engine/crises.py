"""
Road crises, procedural hazards, and non-combat executive merchant decisions.
"""

from __future__ import annotations
import random
from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional, Any
from .models import Road
from .mercenaries import Mercenary, MercenaryTrait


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


def check_and_generate_road_crisis(
    road: Road, player: Any, day: int, weather_risk: float = 0.0
) -> Optional[RoadCrisis]:
    """
    Evaluates whether a crisis triggers based on road danger and weather.
    Returns a RoadCrisis if an encounter occurs, else None.
    """
    total_danger = min(0.95, road.danger_level + weather_risk)
    # Riding in convoy with an allied Rival Captain suppresses roadside bandit/monster encounters
    convoy_guards = getattr(player, "convoy_bonus_guards", 0)
    if convoy_guards > 0:
        total_danger = max(0.05, total_danger - min(0.25, convoy_guards * 0.06))
    # Roll for crisis encounter
    if random.random() > total_danger * 0.45:
        return None

    crisis_types = ["BANDIT_TOLL", "WASHED_OUT_MIRE", "MONSTER_STALKING"]
    weights = [0.45, 0.35, 0.20] if road.danger_level > 0.4 else [0.35, 0.50, 0.15]
    chosen_type = random.choices(crisis_types, weights=weights)[0]

    mercs: List[Mercenary] = getattr(player, "mercenaries", [])
    has_greedy = any(m.trait == MercenaryTrait.GREEDY for m in mercs)
    has_stoic = any(m.trait == MercenaryTrait.STOIC for m in mercs)
    has_veteran = any(m.trait == MercenaryTrait.VETERAN for m in mercs)
    has_superstitious = any(m.trait == MercenaryTrait.SUPERSTITIOUS for m in mercs)

    if chosen_type == "BANDIT_TOLL":
        toll_cost = min(round(player.gold * 0.20 + 20.0, 1), 60.0)
        options = [
            CrisisOption(
                option_id=1,
                title="Order Mercenary Shield Wall",
                description="Command hired blades to draw steel and drive the highwaymen off the road.",
                cost_summary="Checks combat skills. Greedy mercenaries demand a 15g combat bonus.",
            ),
            CrisisOption(
                option_id=2,
                title=f"Pay Toll ({toll_cost:.0f}g)",
                description="Hand over coin without bloodshed; bandits grant safe passage along their stretch.",
                cost_summary=f"Costs {toll_cost:.0f} gold.",
            ),
            CrisisOption(
                option_id=3,
                title="Cut Across the Rough Brambles (Detour)",
                description="Veer wagons into unmapped scrubland to bypass the blockade.",
                cost_summary="Adds 2.0 days of travel delay; risks wagon axle wear.",
            ),
        ]
        return RoadCrisis(
            crisis_id=f"crisis_bandit_{day}_{random.randint(100, 999)}",
            crisis_type="BANDIT_TOLL",
            title="The Black Pike Toll Checkpoint",
            description=(
                f"A barricade of felled pine trunks and iron-tipped caltrops blocks {road.name}. "
                "A dozen cloaked highwaymen step from the ditch, notched bows leveled at Lawrence's team."
            ),
            danger_level=road.danger_level,
            options=options,
            metadata={"demanded_toll": toll_cost},
        )

    elif chosen_type == "WASHED_OUT_MIRE":
        options = [
            CrisisOption(
                option_id=1,
                title="Manhandle Wagons Through the Mud",
                description="Put mercenary shoulders to the wheels and flog draft horses through the bog.",
                cost_summary="Requires high morale and stamina. Costs 1 day and 1 ration per guard.",
            ),
            CrisisOption(
                option_id=2,
                title="Jettison Heavy Cargo (5 stone)",
                description="Dump lowest-value cargo into the mire to lighten wagons and slip past.",
                cost_summary="Permanently discards 5 units of bulk cargo (Grain or Timber).",
            ),
            CrisisOption(
                option_id=3,
                title="Wait for the Ground to Drain",
                description="Make camp on high ground until flash floodwaters recede.",
                cost_summary="Adds 2.0 days of travel delay; consumes normal daily wages and rations.",
            ),
        ]
        return RoadCrisis(
            crisis_id=f"crisis_mire_{day}_{random.randint(100, 999)}",
            crisis_type="WASHED_OUT_MIRE",
            title="Washed-Out Culvert & Black Mire",
            description=(
                f"Recent torrential rains have turned {road.name} into axle-deep morass. "
                "The stone culvert has collapsed, leaving a fifty-pace trench of liquid mud and floating debris."
            ),
            danger_level=road.danger_level,
            options=options,
            metadata={},
        )

    else:  # MONSTER_STALKING
        bribe_food_qty = min(5.0, sum(player.inventory.values()))
        options = [
            CrisisOption(
                option_id=1,
                title="Form Perimeter with Torches & Steel",
                description="Rally the mercenaries in a circle around the draught beasts and stand guard until dawn.",
                cost_summary="Tests mercenary combat skill. Superstitious guards lose 30 morale.",
            ),
            CrisisOption(
                option_id=2,
                title=f"Scatter Provisions & Decoy Cargo ({bribe_food_qty:.0f} units)",
                description="Toss Grain or salted meat behind into the treeline to distract the ravenous predator.",
                cost_summary=f"Loses {bribe_food_qty:.0f} units of food cargo; wagon escapes unharmed.",
            ),
            CrisisOption(
                option_id=3,
                title="Spur Horses into a Panic Gallop",
                description="Whip the horses into a dead sprint along the dark highway to outrun the beast.",
                cost_summary="Dangerous: 40% chance of throwing a wagon wheel or losing loose cargo.",
            ),
        ]
        return RoadCrisis(
            crisis_id=f"crisis_beast_{day}_{random.randint(100, 999)}",
            crisis_type="MONSTER_STALKING",
            title="The Moor Stalker in the Mist",
            description=(
                f"As dusk settles over {road.name}, guttural breathing echoes from the ridge above. "
                "A pair of yellow predatory eyes tracks the caravan through the birch trees."
            ),
            danger_level=road.danger_level,
            options=options,
            metadata={"bribe_food": bribe_food_qty},
        )


def resolve_road_crisis(
    crisis: RoadCrisis,
    option_id: int,
    player: Any,
    road: Road,
    day: int,
) -> CrisisResolution:
    """
    Executes the merchant's decision, calculates consequences, checks mercenary traits,
    and logs the incident into the player's journey log.
    """
    mercs: List[Mercenary] = getattr(player, "mercenaries", [])
    trait_reactions: List[str] = []
    gold_lost = 0.0
    cargo_lost: Dict[str, float] = {}
    delay_days = 0.0
    casualties: List[str] = []

    if crisis.crisis_type == "BANDIT_TOLL":
        if option_id == 1:
            # Shield wall / fight (include allied convoy guards from a friendly Rival Captain!)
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

            if total_skill >= 12 or (mercs and random.random() < 0.75):
                outcome = "The mercenaries shattered the bandit line with disciplined thrusts. The highwaymen broke and fled into the hills."
            else:
                stolen = min(player.gold, 25.0)
                player.gold = round(player.gold - stolen, 2)
                gold_lost += stolen
                outcome = f"A bloody skirmish ensued! The guards held, but the bandits snatched {stolen:.0f}g in loose coin before scattering."

        elif option_id == 2:
            # Pay toll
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
            # Detour
            has_mule = False
            for m in mercs:
                if m.has_trait("Mule-Whisperer"):
                    has_mule = True
                    m.reveal_trait("Mule-Whisperer", f"Day {day}: Guided draft team through scrubland detour")
                    trait_reactions.append(f"{m.name} (Mule-Whisperer) expertly guided the draught mules through rough briars, halving travel delays.")

            delay_days = 1.0 if has_mule else 2.0
            player.road_progress_days = max(0.0, player.road_progress_days - 0.5)
            outcome = f"Lawrence veered the wagons off-road through thorny scrub, bypassing the ambush at the cost of {delay_days:.1f} days of hard marching."

    elif crisis.crisis_type == "WASHED_OUT_MIRE":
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
            # Jettison 5 units of lowest value cargo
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

    else:  # MONSTER_STALKING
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
            elif random.random() < 0.40:
                delay_days = 1.0
                outcome = "A panicked dash through the fog threw an iron rim from the rear wagon! Repairs cost 1 full day."
            else:
                outcome = "Whips cracked and horses surged, outrunning the stalking beast through the misty hollows without loss."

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

    # Log into player's chronicle journey log
    log_detail = {
        "crisis_type": crisis.crisis_type,
        "chosen_option": option_id,
        "gold_lost": gold_lost,
        "cargo_lost": cargo_lost,
        "delay_days": delay_days,
        "trait_reactions": trait_reactions,
    }
    player.log_journey(
        day=day,
        location_id=road.road_id,
        action_type="ROAD_CRISIS_DECISION",
        summary=f"[{crisis.title}] {outcome} " + (" ".join(trait_reactions) if trait_reactions else ""),
        details=log_detail,
    )

    return res
