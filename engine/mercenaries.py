"""
Named mercenary retainers, multi-faceted hidden psychology traits, daily wages,
and Dwarf Fortress-style crisis and campfire revelations.
"""

from __future__ import annotations
import random
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Set, Tuple, Optional, Any


class MercenaryTrait(str, Enum):
    # Financial / Loyalty
    EXTORTIONIST = "Extortionist"          # Demands hazard pay mid-crisis; seizes cargo/deserts on default
    GREEDY = "Greedy"                      # Legacy alias for Extortionist
    OATHBOUND = "Oathbound"                # High loyalty; endures missed payroll; never flees
    STOIC = "Stoic"                        # Legacy alias for Oathbound / Unflinching
    STICKY_FINGERED = "Sticky-Fingered"    # Pilfers small coin or lightweight cargo on the road
    GAMBLER = "Gambler"                    # Wagers wages; morale swings with winning/losing streaks
    FRUGAL = "Frugal"                      # Low needs; accepts basic rations without complaint

    # Combat Nerve
    UNFLINCHING = "Unflinching"            # Iron discipline; holds the line against superior odds
    BLOODTHIRSTY = "Bloodthirsty"          # Lethal in melee, but breaks ranks to pursue retreating foes
    ARROW_SHY = "Arrow-Shy"                # Panics under enemy archer volleys or long-distance fire
    BEAST_FEARING = "Beast-Fearing"        # Terrified by monsters, howling beasts, and dark woods
    VETERAN = "Veteran"                    # Experienced soldier; tactical positioning and spear wall bonus

    # Road & Camp Quirks
    MULE_WHISPERER = "Mule-Whisperer"      # Calms draught beasts; prevents delays and wagon breakdown
    HEAVY_DRINKER = "Heavy Drinker"        # Carouser in taverns; consumes extra ale; gathers rumors
    FORAGER = "Forager"                    # Gathers wild roots and game, reducing caravan daily rations
    SUPERSTITIOUS = "Superstitious"        # Fears dark omens; burns pitch wards; alerts to ambushes early
    LOOSE_LIPPED = "Loose-Lipped"          # Leaks trade cargo and routes to tavern strangers
    SILVER_TONGUED = "Silver-Tongued"      # Charismatic negotiator; lowers customs scrutiny and Reeve gifts
    SMUGGLER = "Smuggler"                  # Skilled in false bottoms and hidden panels; evades audits
    NERVOUS = "Nervous"                    # Sweats and stammers under guard questioning; heightens suspicion


TRAIT_CATEGORIES = {
    "financial": [
        MercenaryTrait.EXTORTIONIST.value,
        MercenaryTrait.OATHBOUND.value,
        MercenaryTrait.STICKY_FINGERED.value,
        MercenaryTrait.GAMBLER.value,
        MercenaryTrait.FRUGAL.value,
    ],
    "combat": [
        MercenaryTrait.UNFLINCHING.value,
        MercenaryTrait.BLOODTHIRSTY.value,
        MercenaryTrait.ARROW_SHY.value,
        MercenaryTrait.BEAST_FEARING.value,
        MercenaryTrait.VETERAN.value,
    ],
    "quirks": [
        MercenaryTrait.MULE_WHISPERER.value,
        MercenaryTrait.HEAVY_DRINKER.value,
        MercenaryTrait.FORAGER.value,
        MercenaryTrait.SUPERSTITIOUS.value,
        MercenaryTrait.LOOSE_LIPPED.value,
        MercenaryTrait.SILVER_TONGUED.value,
        MercenaryTrait.SMUGGLER.value,
        MercenaryTrait.NERVOUS.value,
    ],
}


@dataclass(init=False)
class Mercenary:
    merc_id: str
    name: str
    daily_wage: float
    combat_skill: int  # 1 to 10
    morale: int = 85   # 0 to 100
    traits: List[str] = field(default_factory=list)               # 3 to 4 DF-style traits
    discovered_traits: Set[str] = field(default_factory=set)       # Fog-of-war (initially empty)
    origin_city: str = "oakhaven"
    description: str = ""
    first_impression: str = ""
    days_with_player: int = 0
    revealed_reasons: Dict[str, str] = field(default_factory=dict) # trait -> explanation

    def __init__(
        self,
        merc_id: str,
        name: str,
        daily_wage: float,
        combat_skill: int,
        morale: int = 85,
        traits: Optional[List[str]] = None,
        discovered_traits: Optional[Set[str]] = None,
        origin_city: str = "oakhaven",
        description: str = "",
        first_impression: str = "",
        days_with_player: int = 0,
        revealed_reasons: Optional[Dict[str, str]] = None,
        trait: Optional[Any] = None,
    ):
        self.merc_id = merc_id
        self.name = name
        self.daily_wage = daily_wage
        self.combat_skill = combat_skill
        self.morale = morale
        self.traits = list(traits) if traits is not None else []
        self.discovered_traits = set(discovered_traits) if discovered_traits is not None else set()
        self.origin_city = origin_city
        self.description = description
        self.first_impression = first_impression
        self.days_with_player = days_with_player
        self.revealed_reasons = dict(revealed_reasons) if revealed_reasons is not None else {}

        if trait is not None:
            t_val = trait.value if hasattr(trait, "value") else str(trait)
            if not self.traits:
                self.traits = [t_val]
            elif t_val not in self.traits:
                self.traits.insert(0, t_val)
            if discovered_traits is None:
                self.discovered_traits.add(t_val)

    @property
    def trait(self) -> MercenaryTrait:
        """
        Backward-compatible property returning the primary trait as a MercenaryTrait enum.
        """
        if not self.traits:
            return MercenaryTrait.STOIC
        t_str = self.traits[0]
        try:
            return MercenaryTrait(t_str)
        except ValueError:
            if t_str == "Extortionist":
                return MercenaryTrait.GREEDY
            elif t_str in ("Oathbound", "Unflinching"):
                return MercenaryTrait.STOIC
            return MercenaryTrait.STOIC

    @trait.setter
    def trait(self, value: Any):
        v = value.value if hasattr(value, "value") else str(value)
        if self.traits:
            self.traits[0] = v
        else:
            self.traits = [v]

    def has_trait(self, trait_name: str) -> bool:
        """
        Checks if the mercenary possesses a trait or one of its functional aliases.
        """
        aliases = {
            "Greedy": {"Greedy", "Extortionist"},
            "Extortionist": {"Greedy", "Extortionist"},
            "Stoic": {"Stoic", "Oathbound", "Unflinching"},
            "Oathbound": {"Stoic", "Oathbound"},
            "Unflinching": {"Stoic", "Unflinching"},
            "Superstitious": {"Superstitious"},
            "Veteran": {"Veteran"},
            "Forager": {"Forager"},
            "Mule-Whisperer": {"Mule-Whisperer"},
            "Sticky-Fingered": {"Sticky-Fingered"},
            "Arrow-Shy": {"Arrow-Shy"},
            "Beast-Fearing": {"Beast-Fearing"},
            "Bloodthirsty": {"Bloodthirsty"},
            "Heavy Drinker": {"Heavy Drinker"},
            "Gambler": {"Gambler"},
            "Frugal": {"Frugal"},
            "Loose-Lipped": {"Loose-Lipped"},
        }
        target_group = aliases.get(trait_name, {trait_name})
        return bool(set(self.traits) & target_group)

    def reveal_trait(self, trait_name: str, reason: str = "") -> bool:
        """
        Flips a hidden trait to discovered and notes the revelation reason.
        """
        for t in self.traits:
            if t == trait_name or (trait_name in ("Greedy", "Extortionist") and t in ("Greedy", "Extortionist")) or (trait_name in ("Stoic", "Oathbound", "Unflinching") and t in ("Stoic", "Oathbound", "Unflinching")):
                if t not in self.discovered_traits:
                    self.discovered_traits.add(t)
                    if reason:
                        self.revealed_reasons[t] = reason
                    return True
        return False

    def reveal_random_trait(self, reason: str = "") -> Optional[str]:
        """
        Reveals one unrevealed trait (e.g. from barkeep vetting).
        """
        hidden = [t for t in self.traits if t not in self.discovered_traits]
        if hidden:
            chosen = random.choice(hidden)
            self.discovered_traits.add(chosen)
            if reason:
                self.revealed_reasons[chosen] = reason
            return chosen
        return None

    def get_skill_title(self) -> str:
        if self.combat_skill >= 9:
            return "Master Champion"
        elif self.combat_skill >= 7:
            return "Seasoned Veteran"
        elif self.combat_skill >= 5:
            return "Hardened Guard"
        else:
            return "Green Pikeman"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "merc_id": self.merc_id,
            "name": self.name,
            "daily_wage": self.daily_wage,
            "combat_skill": self.combat_skill,
            "skill_title": self.get_skill_title(),
            "morale": self.morale,
            "trait": self.trait.value,
            "traits": list(self.traits),
            "discovered_traits": list(self.discovered_traits),
            "origin_city": self.origin_city,
            "description": self.description,
            "first_impression": self.first_impression,
            "days_with_player": self.days_with_player,
            "revealed_reasons": self.revealed_reasons,
        }


# Thematic recruitment templates per settlement
CITY_RECRUIT_TEMPLATES = {
    "oakhaven": [
        ("Rowan Long-Strider", 4.0, 5, [MercenaryTrait.SUPERSTITIOUS.value, MercenaryTrait.FORAGER.value, MercenaryTrait.OATHBOUND.value],
         "River-scout who reads bird omens and bends a yew longbow.",
         "A quiet scout who tests arrow fletchings against the hearth light, watchful of the tavern entrance."),
        ("Benton the Stout", 5.0, 6, [MercenaryTrait.UNFLINCHING.value, MercenaryTrait.MULE_WHISPERER.value, MercenaryTrait.FRUGAL.value],
         "Former timber foreman with a heavy oak club and broad shoulders.",
         "A broad-shouldered woodsman nursing a mug of bitter cider, calm as an ancient cedar."),
        ("Corin Quick-Blade", 6.0, 6, [MercenaryTrait.EXTORTIONIST.value, MercenaryTrait.STICKY_FINGERED.value, MercenaryTrait.BLOODTHIRSTY.value],
         "Fugitive river duelist who demands extra coin when steel is drawn.",
         "A wiry duelist twirling a bone-hilted stiletto, eyes darting toward your coin pouch."),
    ],
    "kraghold": [
        ("Kaelen Stone-Shield", 7.0, 8, [MercenaryTrait.OATHBOUND.value, MercenaryTrait.UNFLINCHING.value, MercenaryTrait.FRUGAL.value],
         "Granite-faced citadel guard encased in dwarf-forged iron plates.",
         "Enclosed in soot-stained plate armor, standing at attention beside the hearth like stone statuary."),
        ("Brom the Veteran", 8.0, 8, [MercenaryTrait.VETERAN.value, MercenaryTrait.MULE_WHISPERER.value, MercenaryTrait.HEAVY_DRINKER.value],
         "Veteran of the Deepdelve skirmishes; knows subterranean warfare.",
         "A scarred sergeant sharing war stories over dark stout, inspecting spear points with seasoned care."),
        ("Durnan Gold-Tooth", 6.0, 7, [MercenaryTrait.EXTORTIONIST.value, MercenaryTrait.GAMBLER.value, MercenaryTrait.ARROW_SHY.value],
         "Mercenary forge-guard who counts his coin twice before touching a pike.",
         "Smiling greedily with a flash of gold tooth, rolling iron dice across a stained table."),
    ],
    "dunmere": [
        ("Garrick the Scarred", 7.0, 7, [MercenaryTrait.VETERAN.value, MercenaryTrait.UNFLINCHING.value, MercenaryTrait.FORAGER.value],
         "Demobilized frontier sergeant with ten years guarding the northern palisades.",
         "A grim veteran bandaging a forearm scrape with salt-crusted cloth, silent and observant."),
        ("Sariel Night-Watcher", 5.0, 6, [MercenaryTrait.SUPERSTITIOUS.value, MercenaryTrait.ARROW_SHY.value, MercenaryTrait.STICKY_FINGERED.value],
         "Scout terrified of marsh ghosts, but possesses lethal aim in the dark.",
         "Pale-eyed marsh hunter clutching a necklace of wolf teeth, muttering wards under their breath."),
        ("Torvald Blood-Axe", 6.0, 8, [MercenaryTrait.BLOODTHIRSTY.value, MercenaryTrait.EXTORTIONIST.value, MercenaryTrait.HEAVY_DRINKER.value],
         "Mercenary brute discharged for looting; lethal in a street brawl.",
         "A hulking fighter with a notched bearded axe, reeking of sour ale and looking for a quarrel."),
    ],
    "vaelis": [
        ("Captain Valerio", 10.0, 9, [MercenaryTrait.VETERAN.value, MercenaryTrait.OATHBOUND.value, MercenaryTrait.UNFLINCHING.value, MercenaryTrait.FRUGAL.value],
         "Disgraced marine captain who fights with high-born precision and fencing steel.",
         "An aristocratic officer in a frayed velvet doublet, maintaining polished rapier steel with quiet dignity."),
        ("Celia the Hawk", 6.0, 7, [MercenaryTrait.UNFLINCHING.value, MercenaryTrait.FORAGER.value, MercenaryTrait.LOOSE_LIPPED.value],
         "Silent crossbow specialist contracted from the Harbor Gendarmes.",
         "A sharp-eyed crossbow woman who observes harbor traffic, occasionally talking freely with passersby."),
        ("Orsino the Bold", 7.0, 7, [MercenaryTrait.EXTORTIONIST.value, MercenaryTrait.GAMBLER.value, MercenaryTrait.STICKY_FINGERED.value],
         "Swashbuckler draped in velvet who expects lavish pay for every scrap.",
         "Draped in silk and peacock feathers, boasting loudly of high-seas boarding actions."),
    ],
}


def generate_city_mercenaries(city_id: str, day: int) -> List[Mercenary]:
    """
    Generates a localized pool of hireable mercenaries at the city barracks or tavern.
    All candidates start with 3–4 traits shrouded in the fog-of-war (discovered_traits is empty).
    Uses ProceduralCharacterFactory to dynamically assemble diverse recruits.
    """
    from .procgen import ProceduralCharacterFactory
    return ProceduralCharacterFactory.generate_city_roster(city_id=city_id, day=day, count=3)


def calculate_mercenary_overhead(mercenaries: List[Mercenary]) -> Tuple[float, float, float]:
    """
    Returns (wages, rations, total_daily_cost).
    Rations: 1.0 gold per retainer per day.
    Forager Quirk: Each retainer with 'Forager' reduces daily caravan rations by 1.0g.
    """
    wages = sum(m.daily_wage for m in mercenaries)
    base_rations = len(mercenaries) * 1.0
    foragers = sum(1 for m in mercenaries if m.has_trait("Forager"))
    rations = max(0.0, base_rations - (foragers * 1.0))
    total_cost = round(wages + rations, 2)
    return wages, rations, total_cost


def process_daily_mercenary_maintenance(
    player: Any, day: int
) -> Tuple[bool, str, List[Dict[str, Any]]]:
    """
    Deducts daily wages and rations from player gold.
    Handles desertion and cargo theft if the player cannot pay,
    revealing hidden traits dynamically in the crisis.
    """
    mercs: List[Mercenary] = getattr(player, "mercenaries", [])
    if not mercs:
        return True, "No mercenaries on payroll.", []

    wages, rations, total_due = calculate_mercenary_overhead(mercs)
    incidents: List[Dict[str, Any]] = []

    if player.gold >= total_due:
        player.gold = round(player.gold - total_due, 2)

        # Sticky-Fingered camp check: small chance to pilfer 1-2g on road
        if getattr(player, "current_road", None):
            for m in mercs:
                if m.has_trait("Sticky-Fingered") and random.random() < 0.12 and player.gold >= 2.0:
                    player.gold = round(player.gold - 1.5, 2)
                    m.reveal_trait("Sticky-Fingered", f"Day {day}: Caught palming coins from caravan lockbox on the road")
                    incidents.append({
                        "type": "STICKY_FINGERED_PILFER",
                        "merc": m.name,
                        "detail": f"{m.name} was caught pilfering 1.5g from the wagon coin-tin! (Discovered Trait: Sticky-Fingered)",
                    })

        return True, f"Paid {total_due:.1f}g in daily mercenary upkeep ({wages:.1f}g wages, {rations:.1f}g rations).", incidents

    # PLAYER CANNOT PAY WAGES: PAYROLL DEFAULT
    unpaid_gold = round(total_due - player.gold, 2)
    player.gold = 0.0

    departing_mercs: List[Mercenary] = []
    summary_parts = [f"Unable to pay {total_due:.1f}g in daily upkeep!"]

    for merc in list(mercs):
        if merc.has_trait("Extortionist") or merc.has_trait("Greedy"):
            # Extortionist / Greedy merc seizes high-value cargo or deserts
            merc.reveal_trait("Extortionist", f"Day {day}: Seized cargo and deserted during payroll default")
            seized_commodity = None
            for comm in ["Weapons", "Salt/Spice", "Iron Ore", "Timber", "Grain"]:
                if player.inventory.get(comm, 0.0) >= 1.0:
                    player.inventory[comm] -= 1.0
                    seized_commodity = comm
                    break

            if seized_commodity:
                incident_desc = f"{merc.name} (Extortionist) seized 1 unit of {seized_commodity} in lieu of unpaid wages and deserted!"
            else:
                incident_desc = f"{merc.name} (Extortionist) refused to work for an empty purse and abandoned the caravan!"

            departing_mercs.append(merc)
            summary_parts.append(incident_desc)
            incidents.append({"type": "MERCENARY_DESERTION_THEFT", "merc": merc.name, "trait": "Extortionist", "detail": incident_desc})

        elif merc.has_trait("Oathbound") or merc.has_trait("Stoic"):
            # Oathbound / Stoic merc stays for 1 day without pay, but morale drops
            merc.morale = max(10, merc.morale - 25)
            merc.reveal_trait("Oathbound", f"Day {day}: Stood watch through payroll default without mutiny")
            incident_desc = f"{merc.name} (Oathbound) endured the missed wage, grimly standing guard (morale: {merc.morale}%)."
            summary_parts.append(incident_desc)
            incidents.append({"type": "MERCENARY_MORALE_DROP", "merc": merc.name, "trait": "Oathbound", "detail": incident_desc})

        elif merc.has_trait("Frugal"):
            # Frugal merc endures with minimal complaint if fed
            merc.morale = max(15, merc.morale - 15)
            merc.reveal_trait("Frugal", f"Day {day}: Accepted dry bread and missed wage without leaving")
            incident_desc = f"{merc.name} (Frugal) mended their boots quietly, accepting a day of dry rations."
            summary_parts.append(incident_desc)

        else:
            # Other traits lose heavy morale
            merc.morale -= 40
            if merc.morale <= 20:
                departing_mercs.append(merc)
                incident_desc = f"{merc.name} packed their bedroll and deserted after wages dried up."
                summary_parts.append(incident_desc)
                incidents.append({"type": "MERCENARY_DESERTION", "merc": merc.name, "trait": merc.trait.value, "detail": incident_desc})
            else:
                incident_desc = f"{merc.name} muttered dark warnings about penniless caravans (morale: {merc.morale}%)."
                summary_parts.append(incident_desc)

    for dm in departing_mercs:
        player.mercenaries.remove(dm)

    full_summary = " ".join(summary_parts)
    player.log_journey(
        day=day,
        location_id=player.current_city or player.current_road or "road",
        action_type="PAYROLL_DEFAULT",
        summary=full_summary,
        details={"unpaid_gold": unpaid_gold, "desertions": [m.name for m in departing_mercs]},
    )

    return False, full_summary, incidents

