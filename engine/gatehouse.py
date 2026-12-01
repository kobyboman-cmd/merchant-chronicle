"""
Medieval Gatehouse Customs, Octroi Tariffs, Village Reeve Encounters,
Outpost Barter Settlements, and Ruin Scavenge Checks.
"""

from __future__ import annotations
import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Any, Tuple

from .models import (
    Commodity,
    RAW_COMMODITIES,
    City,
    SettlementTier,
    CivicTrait,
    CustomsPosture,
    Realm,
    RealmEthos,
    SalvusConductus,
    get_commodity_weight,
)
from .economy import EconomyEngine
from .ledger import CausalLedger


class CustomsDeclaration(str, Enum):
    FULL_100 = "100%"
    CUSTOMARY_70 = "70%"
    AGGRESSIVE_40 = "40%"


# Physical Packing Classification Constants
BULKY_COVER_COMMODITIES = frozenset({
    Commodity.GRAIN.value,
    Commodity.TIMBER.value,
    Commodity.SEASONED_PLANKS.value,
})

HIGH_TARIFF_COMMODITIES = frozenset({
    Commodity.SALT_SPICE.value,
    Commodity.WEAPONS.value,
    Commodity.FINE_FLOUR.value,
    Commodity.WROUGHT_IRON.value,
})


@dataclass
class CargoPackingProfile:
    """
    Physical packing profile of a merchant's wagonload as observed by the merchant
    and visually assessed by customs clerks / border wardens.
    """
    profile_code: str
    label: str
    homogeneity_category: str  # "EMPTY", "HOMOGENEOUS", "STANDARD_MIX", "MIXED_MANIFEST"
    cover_category: str        # "NEUTRAL", "COVER_LAYERED", "UNMASKED_HIGH_TARIFF"
    distinct_commodities: int
    total_weight: float
    dominant_commodity: Optional[str]
    dominant_share: float
    bulky_cover_commodities: List[str] = field(default_factory=list)
    bulky_cover_share: float = 0.0
    high_tariff_commodities: List[str] = field(default_factory=list)
    homogeneity_mod_70: float = 0.0
    homogeneity_mod_40: float = 0.0
    homogeneity_mod_border: float = 0.0
    cover_mod: float = 0.0

    @property
    def mod_70(self) -> float:
        return round(self.homogeneity_mod_70 + self.cover_mod, 3)

    @property
    def mod_40(self) -> float:
        return round(self.homogeneity_mod_40 + self.cover_mod, 3)

    @property
    def mod_border_smuggle(self) -> float:
        return round(self.homogeneity_mod_border + self.cover_mod, 3)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_code": self.profile_code,
            "label": self.label,
            "homogeneity_category": self.homogeneity_category,
            "cover_category": self.cover_category,
            "distinct_commodities": self.distinct_commodities,
            "total_weight": round(self.total_weight, 2),
            "dominant_commodity": self.dominant_commodity,
            "dominant_share": round(self.dominant_share, 3),
            "bulky_cover_commodities": list(self.bulky_cover_commodities),
            "bulky_cover_share": round(self.bulky_cover_share, 3),
            "high_tariff_commodities": list(self.high_tariff_commodities),
            "mod_70": self.mod_70,
            "mod_40": self.mod_40,
            "mod_border_smuggle": self.mod_border_smuggle,
        }


def calculate_cargo_obfuscation(
    player_or_inventory: Any,
    contraband_goods: Optional[List[str]] = None,
) -> CargoPackingProfile:
    """
    Evaluates a wagon's physical cargo homogeneity and bulky cover-cargo layering
    (by actual stone weight across distinct commodities):
      1. Homogeneous / Single-Good Load (1 good or dominant >= 85% weight):
         +12% risk on 70% declaration, +30% on 40% declaration, +20% on border smuggle.
      2. Varied Mixed Manifest (>= 3 distinct goods, no single good > 60% weight):
         -15% risk on under-declarations and border smuggling.
      3. Bulky Cover Layering (Grain/Timber/Seasoned Planks >= 35% weight alongside
         High-Tariff Goods or Contraband):
         -15% cover bonus; pure unmasked High-Tariff Goods (0% bulky cover): +10% scrutiny.
    """
    if isinstance(player_or_inventory, dict):
        inv = player_or_inventory
    else:
        inv = getattr(player_or_inventory, "inventory", {}) or {}

    weights: Dict[str, float] = {}
    for comm, qty in inv.items():
        if qty and qty > 0.001:
            w = round(float(qty) * get_commodity_weight(comm), 4)
            if w > 0.001:
                weights[comm] = w

    total_weight = round(sum(weights.values()), 2)
    distinct_count = len(weights)

    if distinct_count == 0 or total_weight <= 0.001:
        return CargoPackingProfile(
            profile_code="EMPTY",
            label="Empty Wagon Bed (Nothing to inspect)",
            homogeneity_category="EMPTY",
            cover_category="NEUTRAL",
            distinct_commodities=0,
            total_weight=0.0,
            dominant_commodity=None,
            dominant_share=0.0,
        )

    dominant_comm, dominant_weight = max(weights.items(), key=lambda kv: kv[1])
    dominant_share = dominant_weight / total_weight

    bulky_comms = [c for c in weights if c in BULKY_COVER_COMMODITIES]
    bulky_weight = sum(weights[c] for c in bulky_comms)
    bulky_share = bulky_weight / total_weight

    high_tariff_set = set(HIGH_TARIFF_COMMODITIES)
    if contraband_goods:
        high_tariff_set.update(contraband_goods)
    high_tariff_comms = [c for c in weights if c in high_tariff_set]
    has_high_tariff = len(high_tariff_comms) > 0

    # 1. Homogeneity / Variety Modifier
    if distinct_count == 1 or dominant_share >= 0.85:
        homog_cat = "HOMOGENEOUS"
        h_mod_70 = 0.12
        h_mod_40 = 0.30
        h_mod_border = 0.20
    elif distinct_count >= 3 and dominant_share <= 0.60:
        homog_cat = "MIXED_MANIFEST"
        h_mod_70 = -0.15
        h_mod_40 = -0.15
        h_mod_border = -0.15
    else:
        homog_cat = "STANDARD_MIX"
        h_mod_70 = 0.0
        h_mod_40 = 0.0
        h_mod_border = 0.0

    # 2. Bulky Cover Layering Modifier
    if has_high_tariff and bulky_share >= 0.35:
        cover_cat = "COVER_LAYERED"
        cover_mod = -0.15
    elif has_high_tariff and bulky_weight <= 0.001:
        cover_cat = "UNMASKED_HIGH_TARIFF"
        cover_mod = 0.10
    else:
        cover_cat = "NEUTRAL"
        cover_mod = 0.0

    # 3. Physical Packing Description (player-observable, zero fog-of-war leak)
    cover_names = " & ".join(bulky_comms[:2])
    target_names = " & ".join(high_tariff_comms[:2])

    if homog_cat == "HOMOGENEOUS" and cover_cat == "UNMASKED_HIGH_TARIFF":
        profile_code = "UNMASKED_UNIFORM_STACK"
        label = f"Unmasked Uniform {dominant_comm} Stack (Easy for clerks to count & draws scrutiny)"
    elif homog_cat == "HOMOGENEOUS":
        profile_code = "UNIFORM_SINGLE_GOOD"
        label = f"Uniform Single-Good Stack ({dominant_comm}; easy for clerks to eyeball)"
    elif homog_cat == "MIXED_MANIFEST" and cover_cat == "COVER_LAYERED":
        profile_code = "LAYERED_MIXED_CARGO"
        label = f"Layered Mixed Cargo ({cover_names} masking lower {target_names} chests)"
    elif cover_cat == "COVER_LAYERED":
        profile_code = "COVER_LAYERED_LOAD"
        label = f"Cover-Layered Load ({cover_names} concealing {target_names} chests)"
    elif homog_cat == "MIXED_MANIFEST" and cover_cat == "UNMASKED_HIGH_TARIFF":
        profile_code = "UNMASKED_MIXED_CARGO"
        label = f"Varied Mixed Manifest (Hard to count, but unmasked {target_names} draw eyes)"
    elif homog_cat == "MIXED_MANIFEST":
        profile_code = "VARIED_MIXED_MANIFEST"
        label = f"Varied Mixed Manifest ({distinct_count} goods; tedious for bailiffs to unpack)"
    elif cover_cat == "UNMASKED_HIGH_TARIFF":
        profile_code = "UNMASKED_HIGH_VALUE"
        label = f"Unmasked High-Value Cargo ({target_names} with no bulky Grain/Timber cover)"
    else:
        profile_code = "STANDARD_MIXED_LOAD"
        label = f"Standard Mixed Load ({distinct_count} commodities)"

    return CargoPackingProfile(
        profile_code=profile_code,
        label=label,
        homogeneity_category=homog_cat,
        cover_category=cover_cat,
        distinct_commodities=distinct_count,
        total_weight=total_weight,
        dominant_commodity=dominant_comm,
        dominant_share=dominant_share,
        bulky_cover_commodities=bulky_comms,
        bulky_cover_share=bulky_share,
        high_tariff_commodities=high_tariff_comms,
        homogeneity_mod_70=h_mod_70,
        homogeneity_mod_40=h_mod_40,
        homogeneity_mod_border=h_mod_border,
        cover_mod=cover_mod,
    )


@dataclass
class GateTariffItem:
    commodity: str
    quantity: float
    base_price: float
    tariff_rate: float
    unit_toll: float
    line_toll: float
    exemption_reason: Optional[str] = None


@dataclass
class GatehouseInspection:
    city_id: str
    city_name: str
    day: int
    tier: SettlementTier
    posture: CustomsPosture
    items: List[GateTariffItem]
    nominal_toll: float
    has_safe_conduct: bool = False
    effective_nominal_toll: float = 0.0
    expired_visa: bool = False
    expired_visa_fine: float = 0.0
    expired_visa_realm_name: str = ""
    expired_visa_detention_days: int = 0
    packing_profile: Optional[CargoPackingProfile] = None
    bitter_rival_tipoff: Optional[str] = None

    def __post_init__(self):
        if self.effective_nominal_toll <= 0.0:
            rate_mult = 0.5 if self.has_safe_conduct else 1.0
            self.effective_nominal_toll = round(self.nominal_toll * rate_mult, 2)
        if self.packing_profile is None and self.items:
            inv = {item.commodity: item.quantity for item in self.items if item.quantity > 0.001}
            self.packing_profile = calculate_cargo_obfuscation(inv)

    def resolve_expired_visa_penalty(
        self, player: Any, city: City, ledger: CausalLedger, day: int
    ) -> Dict[str, Any]:
        """
        Enforces chancery fine & detention when arriving at a foreign city gate
        with an expired Salvus Conductus pass.
        """
        if not self.expired_visa or self.expired_visa_fine <= 0.0:
            return {"penalized": False, "fine_paid": 0.0, "detention_days": 0}

        fine = self.expired_visa_fine
        paid = min(player.gold, fine)
        player.gold = max(0.0, round(player.gold - paid, 2))
        city.wealth = round(city.wealth + paid, 2)
        detention_days = max(1, self.expired_visa_detention_days)

        summary = (
            f"EXPIRED SALVUS CONDUCTUS: Gate wardens in {city.name} ({self.expired_visa_realm_name}) "
            f"flagged your expired Safe-Conduct Pass! Levied a {fine:.1f}g chancery fine (paid {paid:.1f}g) "
            f"and detained the caravan for {detention_days} day(s)."
        )
        if ledger:
            ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="EXPIRED_VISA_PENALTY",
                mechanical_delta={
                    "realm_id": city.realm_id,
                    "realm_name": self.expired_visa_realm_name,
                    "fine": fine,
                    "paid": paid,
                    "detention_days": detention_days,
                },
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[player.name, f"{city.name} Chancery Wardens"],
            )
        player.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="EXPIRED_VISA_PENALTY",
            summary=summary,
            details={"fine": fine, "paid": paid, "detention_days": detention_days},
        )
        return {"penalized": True, "fine": fine, "fine_paid": paid, "detention_days": detention_days, "summary": summary}

    def _resolve_packing_profile(
        self,
        inventory: Optional[Dict[str, float]] = None,
        packing_profile: Optional[CargoPackingProfile] = None,
    ) -> CargoPackingProfile:
        if packing_profile is not None:
            return packing_profile
        if inventory is not None:
            return calculate_cargo_obfuscation(inventory)
        if self.packing_profile is not None:
            return self.packing_profile
        if self.items:
            inv = {item.commodity: item.quantity for item in self.items if item.quantity > 0.001}
            return calculate_cargo_obfuscation(inv)
        return calculate_cargo_obfuscation({})

    def calculate_audit_probability(
        self,
        declaration: CustomsDeclaration,
        cargo_weight: float,
        mercenaries: List[Any],
        wagon_upgrades: Optional[Any] = None,
        inventory: Optional[Dict[str, float]] = None,
        packing_profile: Optional[CargoPackingProfile] = None,
        bitter_rival_tipoff: Optional[str] = None,
    ) -> Tuple[float, Dict[str, Any]]:
        """
        Calculates audit risk based on declaration tier, customs posture,
        axle-weight depression, cargo homogeneity & cover layering,
        mercenary retainer traits, wagon upgrades, and BITTER_RIVAL tip-offs (+25%).
        """
        prof = self._resolve_packing_profile(inventory=inventory, packing_profile=packing_profile)
        tipoff_captain = bitter_rival_tipoff if bitter_rival_tipoff is not None else self.bitter_rival_tipoff

        if declaration == CustomsDeclaration.FULL_100:
            return 0.0, {
                "base_risk": 0.0,
                "axle_modifier": 0.0,
                "trait_modifier": 0.0,
                "upgrade_modifier": 0.0,
                "homogeneity_modifier": 0.0,
                "cover_modifier": 0.0,
                "packing_modifier": 0.0,
                "rival_tipoff_modifier": 0.0,
                "bitter_rival_tipoff": tipoff_captain,
                "packing_profile": prof.to_dict(),
                "triggering_merc": None,
                "final_prob": 0.0,
            }

        # 1. Base Risk by Posture and Declaration
        if declaration == CustomsDeclaration.CUSTOMARY_70:
            if self.posture == CustomsPosture.LAX:
                base_risk = 0.0
            elif self.posture == CustomsPosture.CUSTOMARY:
                base_risk = 0.05
            else:  # CRACKDOWN
                base_risk = 0.45
        else:  # AGGRESSIVE_40
            if self.posture == CustomsPosture.LAX:
                base_risk = 0.15
            elif self.posture == CustomsPosture.CUSTOMARY:
                base_risk = 0.40
            else:  # CRACKDOWN
                base_risk = 0.85

        # 2. Axle-Weight Discrepancy Modifier
        axle_mod = 0.0
        if declaration == CustomsDeclaration.CUSTOMARY_70 and cargo_weight > 50.0:
            axle_mod = 0.05
        elif declaration == CustomsDeclaration.AGGRESSIVE_40:
            if cargo_weight > 60.0:
                axle_mod = 0.20
            elif cargo_weight > 30.0:
                axle_mod = 0.10

        # 3. Mercenary Retainer Trait Modifiers
        trait_mod = 0.0
        triggering_merc = None
        for merc in mercenaries:
            m_traits = getattr(merc, "traits", [])
            if "Silver-Tongued" in m_traits or "Smuggler" in m_traits:
                trait_mod -= 0.15
                triggering_merc = merc.name
            elif "Loose-Lipped" in m_traits or "Nervous" in m_traits:
                trait_mod += 0.15
                triggering_merc = merc.name

        # 4. Wagon Craft Upgrades (Hidden Smuggler Compartment)
        upgrade_mod = 0.0
        if wagon_upgrades and (
            "HIDDEN_SMUGGLER_COMPARTMENT" in wagon_upgrades
            or "WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT" in wagon_upgrades
        ):
            upgrade_mod = -0.15

        # 5. Cargo Homogeneity & Bulky Cover Layering Modifiers
        homog_mod = prof.homogeneity_mod_70 if declaration == CustomsDeclaration.CUSTOMARY_70 else prof.homogeneity_mod_40
        cover_mod = prof.cover_mod
        packing_mod = round(homog_mod + cover_mod, 3)

        # 6. BITTER_RIVAL Gatehouse Tip-Off (+25% audit risk!)
        rival_tipoff_mod = 0.25 if tipoff_captain else 0.0

        final_prob = max(0.0, min(0.95, base_risk + axle_mod + trait_mod + upgrade_mod + packing_mod + rival_tipoff_mod))
        details = {
            "base_risk": round(base_risk, 3),
            "axle_modifier": round(axle_mod, 3),
            "trait_modifier": round(trait_mod, 3),
            "upgrade_modifier": round(upgrade_mod, 3),
            "homogeneity_modifier": round(homog_mod, 3),
            "cover_modifier": round(cover_mod, 3),
            "packing_modifier": packing_mod,
            "rival_tipoff_modifier": round(rival_tipoff_mod, 3),
            "bitter_rival_tipoff": tipoff_captain,
            "packing_profile": prof.to_dict(),
            "triggering_merc": triggering_merc,
            "final_prob": round(final_prob, 3),
        }
        return final_prob, details

    def resolve_declaration(
        self,
        player: Any,
        city: City,
        ledger: CausalLedger,
        day: int,
        declaration: CustomsDeclaration,
    ) -> Dict[str, Any]:
        """
        Executes cargo declaration at the gatehouse.
        Handles audit checks, fines, confiscation, packing profile attribution,
        and blind crackdown logging.
        """
        dec_pct = 1.0 if declaration == CustomsDeclaration.FULL_100 else (0.70 if declaration == CustomsDeclaration.CUSTOMARY_70 else 0.40)
        declared_toll = round(self.effective_nominal_toll * dec_pct, 2)
        cargo_weight = player.get_inventory_weight()
        wagon_upgrades = getattr(player, "wagon_upgrades", None)
        packing_prof = calculate_cargo_obfuscation(player)
        self.packing_profile = packing_prof
        packing_dict = packing_prof.to_dict()

        prob, audit_details = self.calculate_audit_probability(
            declaration,
            cargo_weight,
            player.mercenaries,
            wagon_upgrades=wagon_upgrades,
            packing_profile=packing_prof,
        )
        roll = random.random()
        caught = (roll < prob)

        known_posture = player.known_market_data.get(city.city_id, {}).get("known_customs_posture", "UNKNOWN")
        blind_crackdown = (self.posture == CustomsPosture.CRACKDOWN and known_posture != CustomsPosture.CRACKDOWN.value)

        # Update player direct customs knowledge to live
        player.known_market_data[city.city_id]["known_customs_posture"] = self.posture.value
        player.known_market_data[city.city_id]["customs_intel_day"] = day
        player.known_market_data[city.city_id]["customs_intel_source"] = "Direct Physical Inspection"

        if not caught:
            # Bluff passed or full 100% declared
            actual_paid = min(player.gold, declared_toll)
            player.gold = round(player.gold - actual_paid, 2)
            city.wealth = round(city.wealth + actual_paid, 2)

            packing_note = ""
            if declaration != CustomsDeclaration.FULL_100:
                if packing_prof.cover_category == "COVER_LAYERED":
                    cover_desc = " & ".join(packing_prof.bulky_cover_commodities[:2]) or "bulky staples"
                    packing_note = f" Layered cover cargo ({cover_desc}) helped obscure the true manifest from gate clerks."
                elif packing_prof.homogeneity_category == "MIXED_MANIFEST":
                    packing_note = f" The varied mixed manifest ({packing_prof.distinct_commodities} goods) discouraged clerks from unpacking the wagon."

            pass_summary = (
                f"Gatehouse customs passed in {city.name} under {declaration.value} declaration; "
                f"paid {actual_paid:.1f}g duty.{packing_note}"
            )
            saved_duty = round(max(0.0, self.effective_nominal_toll - declared_toll), 2)

            if declaration != CustomsDeclaration.FULL_100 and ledger:
                ledger.record_event(
                    day=day,
                    location_id=city.city_id,
                    event_type="GATE_DECLARATION_ACCEPTED",
                    mechanical_delta={
                        "declaration": declaration.value,
                        "declared_toll": declared_toll,
                        "nominal_toll": self.effective_nominal_toll,
                        "saved_duty": saved_duty,
                        "has_safe_conduct": self.has_safe_conduct,
                        "packing_modifier": audit_details.get("packing_modifier", 0.0),
                        "packing_profile": packing_dict,
                    },
                    truth_summary=pass_summary,
                    parent_event_id=None,
                    discovered_by_player=True,
                    actors_involved=[player.name, city.name],
                )

            player.log_journey(
                day=day,
                location_id=city.city_id,
                action_type="GATE_DECLARATION_ACCEPTED" if declaration != CustomsDeclaration.FULL_100 else "GATE_TOLL_PAID",
                summary=pass_summary,
                details={
                    "declaration": declaration.value,
                    "declared_toll": declared_toll,
                    "nominal_toll": self.effective_nominal_toll,
                    "saved_duty": saved_duty,
                    "has_safe_conduct": self.has_safe_conduct,
                    "packing_profile": packing_dict,
                },
            )
            return {
                "success": True,
                "caught": False,
                "declared_toll": declared_toll,
                "paid_gold": actual_paid,
                "declaration": declaration.value,
                "blind_crackdown": False,
                "packing_profile": packing_dict,
                "packing_note": packing_note.strip(),
            }

        # --- AUDIT TRIGGERED: CUSTOMS_AUDIT_CAUGHT ---
        evaded_duty = round(self.effective_nominal_toll - declared_toll, 2)
        punitive_fine = round(evaded_duty * 1.5, 2)
        total_due = round(declared_toll + evaded_duty + punitive_fine, 2)

        # Trait revelation if nervous/loose-lipped merc caused suspicion
        revealed_merc_trait = None
        for merc in player.mercenaries:
            m_traits = getattr(merc, "traits", [])
            for bad_trait in ["Nervous", "Loose-Lipped"]:
                if bad_trait in m_traits and bad_trait not in merc.discovered_traits:
                    merc.reveal_trait(bad_trait, f"Day {day}: Betrayed false manifest under gatehouse audit")
                    revealed_merc_trait = (merc.name, bad_trait)
                    break

        paid_cash = 0.0
        confiscated: Dict[str, float] = {}

        if player.gold >= total_due:
            player.gold = round(player.gold - total_due, 2)
            city.wealth = round(city.wealth + total_due, 2)
            paid_cash = total_due
        else:
            # Pay all available gold down to 0, seize cargo for the remainder
            paid_cash = max(0.0, player.gold)
            player.gold = 0.0
            city.wealth = round(city.wealth + paid_cash, 2)
            shortfall = total_due - paid_cash

            # Seize cargo based on spot prices to satisfy shortfall
            for comm in Commodity:
                c_name = comm.value
                qty_avail = player.inventory.get(c_name, 0.0)
                if qty_avail > 0.0 and shortfall > 0.01:
                    unit_val = max(1.0, city.current_prices.get(c_name, 10.0))
                    needed_qty = min(qty_avail, round(shortfall / unit_val, 2))
                    if needed_qty > 0:
                        player.inventory[c_name] = max(0.0, round(player.inventory[c_name] - needed_qty, 2))
                        city.inventory[c_name] = round(city.inventory.get(c_name, 0.0) + needed_qty, 2)
                        recovered_val = round(needed_qty * unit_val, 2)
                        confiscated[c_name] = needed_qty
                        shortfall = max(0.0, shortfall - recovered_val)

        # Record Causal Event with packing profile context
        audit_packing_note = ""
        if packing_prof.homogeneity_category == "HOMOGENEOUS":
            audit_packing_note = f" The uniform {packing_prof.dominant_commodity} stack was trivial for gate clerks to eyeball and count."
        elif packing_prof.cover_category == "UNMASKED_HIGH_TARIFF":
            audit_packing_note = " Unmasked high-value cargo without bulky dunnage drew immediate clerk scrutiny."

        audit_truth = (
            f"Customs audit caught under-declaration ({declaration.value}) by {player.name} at {city.name} gatehouse. "
            f"Evaded tariff: {evaded_duty:.1f}g, Punitive fine: {punitive_fine:.1f}g (Total: {total_due:.1f}g).{audit_packing_note}"
        )
        if blind_crackdown:
            audit_truth += " [Caravan walked blindly into an unannounced Crackdown!]"
        if audit_details.get("bitter_rival_tipoff"):
            audit_truth += f" [Suspected Tip-Off: Bitter rival {audit_details['bitter_rival_tipoff']} whispered to gate clerks!]"

        audit_evt = ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="CUSTOMS_AUDIT_CAUGHT",
            mechanical_delta={
                "declaration": declaration.value,
                "nominal_toll": self.effective_nominal_toll,
                "evaded_duty": evaded_duty,
                "punitive_fine": punitive_fine,
                "total_penalty": total_due,
                "paid_cash": paid_cash,
                "confiscated_cargo": confiscated,
                "blind_crackdown": blind_crackdown,
                "revealed_trait": revealed_merc_trait,
                "packing_modifier": audit_details.get("packing_modifier", 0.0),
                "packing_profile": packing_dict,
                "bitter_rival_tipoff": audit_details.get("bitter_rival_tipoff"),
            },
            truth_summary=audit_truth,
            parent_event_id=None,
            discovered_by_player=True,
            actors_involved=[player.name, city.name],
        )

        player.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="CUSTOMS_AUDIT_CAUGHT",
            summary=audit_truth,
            details={
                "event_id": audit_evt.event_id,
                "declaration": declaration.value,
                "penalty": total_due,
                "paid_cash": paid_cash,
                "confiscated": confiscated,
                "blind_crackdown": blind_crackdown,
                "packing_profile": packing_dict,
            },
        )

        return {
            "success": False,
            "caught": True,
            "declaration": declaration.value,
            "evaded_duty": evaded_duty,
            "punitive_fine": punitive_fine,
            "total_due": total_due,
            "paid_cash": paid_cash,
            "confiscated": confiscated,
            "blind_crackdown": blind_crackdown,
            "revealed_trait": revealed_merc_trait,
            "packing_profile": packing_dict,
            "packing_note": audit_packing_note.strip(),
        }

    def resolve_pay_in_kind(
        self,
        player: Any,
        city: City,
        ledger: CausalLedger,
        day: int,
    ) -> Dict[str, Any]:
        """
        Resolves gate duty via physical in-kind prisage.
        Cargo units are deducted from player inventory and transferred to city stocks
        based on statutory base charter prices.
        """
        remaining_toll = self.effective_nominal_toll
        transferred: Dict[str, float] = {}

        # Prioritize seizing non-shortage cargo
        for item in self.items:
            if remaining_toll <= 0.01:
                break
            c_name = item.commodity
            avail = player.inventory.get(c_name, 0.0)
            if avail > 0.0 and item.base_price > 0.0:
                units_needed = min(avail, round(remaining_toll / item.base_price, 2))
                if units_needed > 0:
                    player.inventory[c_name] = max(0.0, round(player.inventory[c_name] - units_needed, 2))
                    city.inventory[c_name] = round(city.inventory.get(c_name, 0.0) + units_needed, 2)
                    cleared_val = round(units_needed * item.base_price, 2)
                    transferred[c_name] = units_needed
                    remaining_toll = max(0.0, round(remaining_toll - cleared_val, 2))

        # Update direct customs knowledge to live
        player.known_market_data[city.city_id]["known_customs_posture"] = self.posture.value
        player.known_market_data[city.city_id]["customs_intel_day"] = day
        player.known_market_data[city.city_id]["customs_intel_source"] = "Direct Physical Inspection"

        prisage_summary = (
            f"Paid gate prisage in {city.name} in kind: transferred "
            + ", ".join([f"{q:.1f} {c}" for c, q in transferred.items()])
            + f" (satisfying {self.effective_nominal_toll - remaining_toll:.1f}g statutory toll)."
        )

        ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="GATEHOUSE_PRISAGE",
            mechanical_delta={"prisage_goods": transferred, "statutory_value": self.effective_nominal_toll},
            truth_summary=prisage_summary,
            parent_event_id=None,
            discovered_by_player=True,
            actors_involved=[player.name, city.name],
        )

        player.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="GATEHOUSE_PRISAGE",
            summary=prisage_summary,
            details={"prisage_goods": transferred, "remaining_toll": remaining_toll},
        )

        return {
            "success": True,
            "transferred": transferred,
            "remaining_toll": remaining_toll,
        }

    def resolve_bonded_transit(
        self,
        player: Any,
        city: City,
        ledger: CausalLedger,
        day: int,
    ) -> Dict[str, Any]:
        toll_cost = round(self.effective_nominal_toll * 0.20, 2)
        remaining_duty = round(self.effective_nominal_toll * 0.80, 2)

        if player.gold < toll_cost:
            return {"success": False, "reason": "INSUFFICIENT_FUNDS", "toll_cost": toll_cost}

        player.gold = round(player.gold - toll_cost, 2)
        city.wealth = round(city.wealth + toll_cost, 2)
        player.enter_bonded_transit(city.city_id, remaining_duty, day=day)

        # Update direct customs knowledge to live
        player.known_market_data[city.city_id]["known_customs_posture"] = self.posture.value
        player.known_market_data[city.city_id]["customs_intel_day"] = day
        player.known_market_data[city.city_id]["customs_intel_source"] = "Direct Physical Inspection"

        summary = (
            f"Entered {city.name} under Bonded Transit (Travers). Paid 20% road-maintenance toll ({toll_cost:.1f}g). "
            f"Cargo sealed under lead stamps; municipal selling forbidden without unsealing ({remaining_duty:.1f}g duty)."
        )

        ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="BONDED_TRANSIT_ENTERED",
            mechanical_delta={
                "toll_cost": toll_cost,
                "remaining_duty": remaining_duty,
                "city_id": city.city_id,
            },
            truth_summary=summary,
            parent_event_id=None,
            discovered_by_player=True,
            actors_involved=[player.name, city.name, "Customs Bailiff"],
        )

        player.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="BONDED_TRANSIT",
            summary=summary,
            details={"toll_cost": toll_cost, "remaining_duty": remaining_duty},
        )

        return {
            "success": True,
            "toll_paid": toll_cost,
            "remaining_duty": remaining_duty,
        }

    def resolve_ring_road_bypass(
        self,
        player: Any,
        city: City,
        ledger: CausalLedger,
        day: int,
    ) -> Dict[str, Any]:
        if "Crag" in city.biome or "Highland" in city.biome:
            return {
                "success": False,
                "reason": "HIGH_CRAG_STRASSENZWANG",
                "message": (
                    f"STRASSENZWANG: The sheer gorge and mountain cliffs around {city.name} make a wayside bypass physically impossible! "
                    f"The stone gatehouse and fortress walls span the entire defile."
                ),
            }

        summary = (
            f"Caravan detoured around the fortified walls of {city.name} along the wayside common ring-road, "
            f"bypassing municipal customs and paying zero gate toll."
        )

        ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="RING_ROAD_BYPASS",
            mechanical_delta={"city_id": city.city_id, "toll_paid": 0.0},
            truth_summary=summary,
            parent_event_id=None,
            discovered_by_player=True,
            actors_involved=[player.name, city.name],
        )

        player.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="RING_ROAD_BYPASS",
            summary=summary,
            details={"toll_paid": 0.0},
        )

        return {"success": True, "bypassed": True}

    def resolve_smuggler_bypass(
        self,
        player: Any,
        city: City,
        ledger: CausalLedger,
        day: int,
    ) -> Dict[str, Any]:
        # Wear penalty: base 10%, reduced to 5% with Scout
        has_scout = any("Scout" in getattr(m, "traits", []) for m in player.mercenaries)
        wear_penalty = 5.0 if has_scout else 10.0
        player.wagon_condition = max(0.0, round(player.wagon_condition - wear_penalty, 1))

        # Check interception risk
        base_risk = 0.55 if self.posture == CustomsPosture.CRACKDOWN else 0.30
        has_smuggler = any("Smuggler" in getattr(m, "traits", []) for m in player.mercenaries)
        if has_smuggler:
            base_risk *= 0.50

        caught = (random.random() < base_risk)

        if caught:
            fine = round(self.effective_nominal_toll * 2.0, 2)
            paid_cash = 0.0
            confiscated: Dict[str, float] = {}

            if player.gold >= fine:
                player.gold = round(player.gold - fine, 2)
                city.wealth = round(city.wealth + fine, 2)
                paid_cash = fine
            else:
                paid_cash = max(0.0, player.gold)
                player.gold = 0.0
                city.wealth = round(city.wealth + paid_cash, 2)
                shortfall = fine - paid_cash
                for comm in Commodity:
                    c_name = comm.value
                    qty_avail = player.inventory.get(c_name, 0.0)
                    if qty_avail > 0.0 and shortfall > 0.01:
                        unit_val = max(1.0, city.current_prices.get(c_name, 10.0))
                        needed_qty = min(qty_avail, round(shortfall / unit_val, 2))
                        if needed_qty > 0:
                            player.inventory[c_name] = max(0.0, round(player.inventory[c_name] - needed_qty, 2))
                            city.inventory[c_name] = round(city.inventory.get(c_name, 0.0) + needed_qty, 2)
                            shortfall = max(0.0, shortfall - round(needed_qty * unit_val, 2))
                            confiscated[c_name] = needed_qty

            summary = (
                f"SMUGGLER BYPASS INTERCEPTED: Outriding customs riders ambushed {player.name} on the mountain goat track "
                f"skirting {city.name}! Assessed 200% contraband penalty ({fine:.1f}g) and suffered -{wear_penalty:.1f}% wagon damage."
            )

            ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="SMUGGLER_BYPASS_CAUGHT",
                mechanical_delta={
                    "fine": fine,
                    "paid_cash": paid_cash,
                    "confiscated": confiscated,
                    "wear_penalty": wear_penalty,
                },
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[player.name, f"{city.name} Outriders"],
            )

            player.log_journey(
                day=day,
                location_id=city.city_id,
                action_type="SMUGGLER_BYPASS_CAUGHT",
                summary=summary,
                details={"penalty": fine, "wear_penalty": wear_penalty},
            )

            return {
                "success": False,
                "caught": True,
                "penalty": fine,
                "paid_cash": paid_cash,
                "confiscated": confiscated,
                "wear_penalty": wear_penalty,
            }
        else:
            summary = (
                f"Caravan navigated treacherous ravine trails and outlaw paths around {city.name} undetected, "
                f"evading all customs tolls! Suffered -{wear_penalty:.1f}% wagon damage from rough terrain."
            )

            ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="SMUGGLER_BYPASS_SUCCESS",
                mechanical_delta={"wear_penalty": wear_penalty, "toll_evaded": self.effective_nominal_toll},
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[player.name],
            )

            player.log_journey(
                day=day,
                location_id=city.city_id,
                action_type="SMUGGLER_BYPASS_SUCCESS",
                summary=summary,
                details={"wear_penalty": wear_penalty},
            )

            return {
                "success": True,
                "caught": False,
                "wear_penalty": wear_penalty,
                "days_added": 1,
            }


@dataclass
class ReeveEncounter:
    """
    Village Reeve / Headman arrival checkpoint.
    Villages do not maintain itemized cargo tariffs. Instead, merchants pay a modest
    flat customary hospitality gift to open trading on the village green.
    """
    city_id: str
    city_name: str
    day: int
    fee_gold: float = 5.0
    fee_commodity: str = "Grain"
    fee_quantity: float = 1.0
    is_xenophobic: bool = False
    reputation_passed: bool = False

    def __post_init__(self):
        if self.is_xenophobic:
            self.fee_gold = 10.0
            self.fee_quantity = 2.0

    def resolve_pay_coin(self, player: Any, city: City, ledger: CausalLedger, day: int) -> Dict[str, Any]:
        cost = min(player.gold, self.fee_gold)
        player.gold = round(player.gold - cost, 2)
        city.wealth = round(city.wealth + cost, 2)
        player.village_standing[city.city_id] = player.village_standing.get(city.city_id, 0) + 1

        summary = f"Paid the Village Reeve of {city.name} a customary hospitality gift of {cost:.1f}g to trade on the green."
        player.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="REEVE_GIFT_PAID",
            summary=summary,
            details={"type": "coin", "gold": cost},
        )
        return {"success": True, "type": "coin", "gold": cost}

    def resolve_pay_food(self, player: Any, city: City, ledger: CausalLedger, day: int) -> Dict[str, Any]:
        comm = self.fee_commodity
        if player.inventory.get(comm, 0.0) < self.fee_quantity:
            # Fallback to Salt/Spice or whatever food cargo is on hand
            for alt in ["Salt/Spice", "Grain"]:
                if player.inventory.get(alt, 0.0) >= self.fee_quantity:
                    comm = alt
                    break

        qty = min(player.inventory.get(comm, 0.0), self.fee_quantity)
        player.inventory[comm] = max(0.0, round(player.inventory.get(comm, 0.0) - qty, 2))
        city.inventory[comm] = round(city.inventory.get(comm, 0.0) + qty, 2)
        player.village_standing[city.city_id] = player.village_standing.get(city.city_id, 0) + 1

        summary = f"Presented the Village Reeve of {city.name} with {qty:.1f} units of {comm} as a hospitality offering."
        player.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="REEVE_GIFT_PAID",
            summary=summary,
            details={"type": "food", "commodity": comm, "quantity": qty},
        )
        return {"success": True, "type": "food", "commodity": comm, "quantity": qty}

    def resolve_silver_tongue(self, player: Any, city: City, ledger: CausalLedger, day: int) -> Tuple[bool, Dict[str, Any]]:
        has_persuasive = any("Silver-Tongued" in getattr(m, "traits", []) for m in player.mercenaries)
        if has_persuasive or random.random() < 0.60:
            player.village_standing[city.city_id] = player.village_standing.get(city.city_id, 0) + 1
            summary = f"Your silver-tongued words disarmed the Reeve of {city.name}. The hospitality fee was graciously waived!"
            player.log_journey(
                day=day,
                location_id=city.city_id,
                action_type="REEVE_GIFT_WAIVED",
                summary=summary,
                details={"method": "persuasion"},
            )
            return True, {"success": True, "waived": True}
        return False, {"success": False, "waived": False}

    def resolve_reputation_pass(self, player: Any, city: City, ledger: CausalLedger, day: int) -> Dict[str, Any]:
        summary = f"The Village Reeve of {city.name} recognized your caravan from past fair dealings and welcomed you freely to the green."
        player.log_journey(
            day=day,
            location_id=city.city_id,
            action_type="REEVE_GIFT_WAIVED",
            summary=summary,
            details={"method": "reputation"},
        )
        return {"success": True, "waived": True, "method": "reputation"}


@dataclass
class RuinScavengeCheck:
    """
    Abandoned Ruin arrival safety check.
    No customs clerks or markets exist. Checks caravan mercenary combat rating
    against ruin hazards.
    """
    city_id: str
    city_name: str
    day: int

    def resolve(self, player: Any, city: City, ledger: CausalLedger, day: int) -> Dict[str, Any]:
        total_combat = sum(getattr(m, "combat_skill", 4) for m in player.mercenaries)
        if total_combat >= 8:
            # Safe perimeter secured: salvage forgotten treasures
            found_gold = round(random.uniform(25.0, 60.0), 1)
            player.gold = round(player.gold + found_gold, 2)
            salvage_comm = random.choice([Commodity.IRON_ORE.value, Commodity.TIMBER.value, Commodity.WEAPONS.value])
            salvage_qty = round(random.uniform(2.0, 5.0), 1)

            rem_cap = max(0.0, player.capacity - player.get_inventory_weight())
            salvage_qty = min(salvage_qty, rem_cap)
            if salvage_qty > 0:
                player.inventory[salvage_comm] = round(player.inventory.get(salvage_comm, 0.0) + salvage_qty, 2)

            truth = (
                f"{player.name}'s armed escort secured the perimeter of {city.name} ruins (Combat: {total_combat}). "
                f"Salvaged {found_gold:.1f} gold and {salvage_qty:.1f} units of {salvage_comm}."
            )
            ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="RUIN_SALVAGE_SUCCESS",
                mechanical_delta={"gold_found": found_gold, "commodity": salvage_comm, "quantity": salvage_qty},
                truth_summary=truth,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[player.name, city.name],
            )
            player.log_journey(day=day, location_id=city.city_id, action_type="RUIN_SALVAGE", summary=truth, details={"gold": found_gold})
            return {"success": True, "gold": found_gold, "commodity": salvage_comm, "quantity": salvage_qty}
        else:
            # Low combat rating: squatter/bandit ambush
            loss_gold = min(player.gold, round(random.uniform(10.0, 25.0), 1))
            player.gold = round(player.gold - loss_gold, 2)
            for m in player.mercenaries:
                m.morale = max(10, m.morale - 10)

            truth = (
                f"Squatters and outlaws ambushed {player.name}'s caravan in the desolate ruins of {city.name}! "
                f"Lost {loss_gold:.1f} gold and retinue suffered morale drop."
            )
            ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="RUIN_AMBUSH_LOSS",
                mechanical_delta={"loss_gold": loss_gold},
                truth_summary=truth,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[player.name, "Ruin Squatters"],
            )
            player.log_journey(day=day, location_id=city.city_id, action_type="RUIN_AMBUSH", summary=truth, details={"loss_gold": loss_gold})
            return {"success": False, "loss_gold": loss_gold}


@dataclass
class BorderCrossingInspection:
    """
    Medieval 'Papers, Please'-style Border Warden Document & Cargo Inspection
    conducted at a fortified BORDER_GATE node before crossing into a Foreign Realm.
    Checks:
      1. Realm Visa / Salvus Conductus (valid 25 days; expired triggers fines/detention)
      2. Guild Letter of Surety (player_standing >= 1) OR Refundable Cash Surety Bond
      3. Dynamic Contraband Bans (e.g., Weapons or Grain under Martial Law)
    """
    gate_city_id: str
    gate_city_name: str
    target_realm_id: str
    target_realm_name: str
    target_realm_ethos: RealmEthos
    day: int
    visa_status: str  # "VALID", "EXPIRED", "MISSING"
    visa_expiry_day: Optional[int] = None
    requires_guild_surety: bool = False
    has_guild_surety: bool = False
    has_posted_bond: bool = False
    surety_bond_amount: float = 100.0
    contraband_rules: List[str] = field(default_factory=list)
    contraband_found: Dict[str, float] = field(default_factory=dict)
    realm_standing: int = 0
    packing_profile: Optional[CargoPackingProfile] = None

    def is_legally_clear(self, willing_to_post_bond: bool = False, player_gold: float = 0.0) -> Tuple[bool, List[str]]:
        """
        Evaluates whether all border documents & cargo rules are satisfied.
        Returns (is_clear, list_of_rejection_codes).
        """
        issues: List[str] = []
        if self.realm_standing < 0:
            issues.append("HOSTILE_STANDING")
        if self.visa_status == "MISSING":
            issues.append("MISSING_VISA")
        elif self.visa_status == "EXPIRED":
            issues.append("EXPIRED_VISA")

        if self.requires_guild_surety and not (self.has_guild_surety or self.has_posted_bond):
            if not (willing_to_post_bond and player_gold >= self.surety_bond_amount):
                issues.append("MISSING_SURETY")

        if self.contraband_found:
            issues.append("CONTRABAND_DETECTED")

        return (len(issues) == 0), issues

    def calculate_smuggling_detection_risk(self, player: Any) -> Tuple[float, Dict[str, Any]]:
        """
        Computes detection probability for a Forged Manifest / Smuggler's Border Run,
        incorporating cargo homogeneity and bulky cover-cargo layering over contraband.
        """
        base_risk = 0.55
        if self.target_realm_ethos in (RealmEthos.MARTIAL_LAW, RealmEthos.XENOPHOBIC):
            base_risk += 0.15
        if self.contraband_found:
            base_risk += 0.15

        upgrade_mod = 0.0
        upgrades = getattr(player, "wagon_upgrades", set())
        if "HIDDEN_SMUGGLER_COMPARTMENT" in upgrades or "WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT" in upgrades:
            upgrade_mod = -0.15

        trait_mod = 0.0
        for merc in getattr(player, "mercenaries", []):
            m_traits = getattr(merc, "traits", [])
            if "Smuggler" in m_traits or "Silver-Tongued" in m_traits:
                trait_mod -= 0.15
            elif "Nervous" in m_traits or "Loose-Lipped" in m_traits:
                trait_mod += 0.15

        prof = calculate_cargo_obfuscation(player, contraband_goods=self.contraband_rules)
        self.packing_profile = prof
        packing_mod = prof.mod_border_smuggle

        final_risk = max(0.10, min(0.95, round(base_risk + upgrade_mod + trait_mod + packing_mod, 3)))
        return final_risk, {
            "base_risk": round(base_risk, 3),
            "upgrade_mod": round(upgrade_mod, 3),
            "trait_mod": round(trait_mod, 3),
            "homogeneity_modifier": round(prof.homogeneity_mod_border, 3),
            "cover_modifier": round(prof.cover_mod, 3),
            "packing_modifier": packing_mod,
            "packing_profile": prof.to_dict(),
            "final_risk": final_risk,
        }

    def resolve_legal_crossing(
        self,
        player: Any,
        gate_city: City,
        world: Any,
        ledger: CausalLedger,
        day: int,
        post_cash_bond: bool = False,
    ) -> Dict[str, Any]:
        """
        Attempts a legal crossing through the BORDER_GATE.
        - If presenting an EXPIRED Salvus Conductus: levies expired-pass fine & detention and denies crossing.
        - If missing visa, missing surety, or carrying banned contraband: denies crossing without generating foreign realm.
        - If all checks pass: generates the Foreign Realm (on first entry), unveils its main highway network
          on PlayerKnowledge, and clears the caravan to cross!
        """
        # Handle expired visa penalty immediately if presented at border desk
        if self.visa_status == "EXPIRED":
            fine = 60.0
            paid = min(player.gold, fine)
            player.gold = max(0.0, round(player.gold - paid, 2))
            gate_city.wealth = round(gate_city.wealth + paid, 2)
            summary = (
                f"BORDER DETENTION (EXPIRED VISA): The Border Warden at {gate_city.name} seized your "
                f"expired Salvus Conductus for {self.target_realm_name} (expired Day {self.visa_expiry_day}). "
                f"Assessed {fine:.1f}g chancery fine (paid {paid:.1f}g) and barred crossing until renewed!"
            )
            if ledger:
                ledger.record_event(
                    day=day,
                    location_id=gate_city.city_id,
                    event_type="EXPIRED_VISA_PENALTY",
                    mechanical_delta={
                        "realm_id": self.target_realm_id,
                        "fine": fine,
                        "paid": paid,
                        "detention_days": 1,
                    },
                    truth_summary=summary,
                    parent_event_id=None,
                    discovered_by_player=True,
                    actors_involved=[player.name, f"{gate_city.name} Border Warden"],
                )
            player.log_journey(
                day=day,
                location_id=gate_city.city_id,
                action_type="EXPIRED_VISA_PENALTY",
                summary=summary,
                details={"fine": fine, "paid": paid, "realm_id": self.target_realm_id},
            )
            return {
                "success": False,
                "reasons": ["EXPIRED_VISA"],
                "fine_paid": paid,
                "detention_days": 1,
                "message": summary,
            }

        is_clear, issues = self.is_legally_clear(willing_to_post_bond=post_cash_bond, player_gold=player.gold)
        if not is_clear:
            return {
                "success": False,
                "reasons": issues,
                "contraband_found": dict(self.contraband_found),
                "message": f"Border Warden refused crossing into {self.target_realm_name}: {', '.join(issues)}.",
            }

        # Post refundable cash bond if used in lieu of Guild Letter of Surety
        bond_posted = 0.0
        if self.requires_guild_surety and not self.has_guild_surety and not self.has_posted_bond and post_cash_bond:
            bond_posted = self.surety_bond_amount
            player.gold = round(player.gold - bond_posted, 2)
            player.posted_surety_bonds[self.target_realm_id] = round(
                player.posted_surety_bonds.get(self.target_realm_id, 0.0) + bond_posted, 2
            )
            gate_city.wealth = round(gate_city.wealth + bond_posted, 2)

        # All checks passed -> Generate Foreign Realm on first crossing & unveil its main highway network!
        target_realm = world.get_realm(self.target_realm_id)
        was_generated = bool(target_realm and target_realm.is_generated)
        realm, gateway_city, border_road, realm_cities, realm_roads = world.generate_foreign_realm(
            gate_city.city_id, ledger=ledger, day=day
        )

        unveiled = []
        if hasattr(player, "unveil_realm_network"):
            unveiled = player.unveil_realm_network(realm, gate_city, world, day=day)

        summary = (
            f"Border Warden at {gate_city.name} stamped your Salvus Conductus for {realm.name}. "
            + (f"Posted {bond_posted:.0f}g refundable surety bond. " if bond_posted > 0 else "")
            + f"Crossed into {realm.name} ({realm.size.value}, {realm.wealth_tier.value}); "
            f"unveiled highway network to {gateway_city.name} and {max(0, len(realm_cities) - 1)} sister town(s)!"
        )
        if ledger:
            ledger.record_event(
                day=day,
                location_id=gate_city.city_id,
                event_type="BORDER_CROSSING_CLEARED",
                mechanical_delta={
                    "gate_city_id": gate_city.city_id,
                    "realm_id": realm.realm_id,
                    "realm_name": realm.name,
                    "newly_generated": not was_generated,
                    "bond_posted": bond_posted,
                    "gateway_city_id": gateway_city.city_id,
                    "unveiled_count": len(unveiled),
                },
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[player.name, f"{gate_city.name} Border Warden", realm.name],
            )
        player.log_journey(
            day=day,
            location_id=gate_city.city_id,
            action_type="BORDER_CROSSING_CLEARED",
            summary=summary,
            details={
                "realm_id": realm.realm_id,
                "gateway_city_id": gateway_city.city_id,
                "bond_posted": bond_posted,
                "newly_generated": not was_generated,
            },
        )
        return {
            "success": True,
            "smuggled": False,
            "newly_generated": not was_generated,
            "realm": realm,
            "gateway_city": gateway_city,
            "border_road": border_road,
            "unveiled_cities": unveiled,
            "bond_posted": bond_posted,
            "message": summary,
        }

    def resolve_forged_manifest_run(
        self,
        player: Any,
        gate_city: City,
        world: Any,
        ledger: CausalLedger,
        day: int,
        rng: Optional[random.Random] = None,
    ) -> Dict[str, Any]:
        """
        High-risk Forged Manifest / Smuggler's Border Run:
        Attempts to slip past the Border Warden without valid papers or while carrying
        banned strategic contraband.
        """
        risk, details = self.calculate_smuggling_detection_risk(player)
        packing_dict = details.get("packing_profile", {})
        roll = rng.random() if rng else random.random()
        caught = (roll < risk)

        if caught:
            confiscated: Dict[str, float] = {}
            # Seize all banned contraband cargo immediately
            for comm, qty in self.contraband_found.items():
                seized = player.inventory.get(comm, 0.0)
                if seized > 0:
                    player.inventory[comm] = 0.0
                    gate_city.inventory[comm] = round(gate_city.inventory.get(comm, 0.0) + seized, 2)
                    confiscated[comm] = seized

            fine = 120.0 if self.contraband_found else 80.0
            paid_cash = min(player.gold, fine)
            player.gold = max(0.0, round(player.gold - paid_cash, 2))
            gate_city.wealth = round(gate_city.wealth + paid_cash, 2)

            # Lower standing with target realm -> hostile!
            if hasattr(player, "realm_standing"):
                player.realm_standing[self.target_realm_id] = player.realm_standing.get(self.target_realm_id, 0) - 1

            summary = (
                f"SMUGGLER'S BORDER RUN INTERCEPTED at {gate_city.name}! Border Wardens exposed the forged manifest "
                f"for {self.target_realm_name}. Confiscated contraband {confiscated or 'none'}, levied {fine:.0f}g fine "
                f"(paid {paid_cash:.1f}g), and marked your caravan hostile in {self.target_realm_name}!"
            )
            if ledger:
                ledger.record_event(
                    day=day,
                    location_id=gate_city.city_id,
                    event_type="BORDER_SMUGGLING_CAUGHT",
                    mechanical_delta={
                        "realm_id": self.target_realm_id,
                        "fine": fine,
                        "paid_cash": paid_cash,
                        "confiscated": confiscated,
                        "detection_risk": risk,
                        "packing_modifier": details.get("packing_modifier", 0.0),
                        "packing_profile": packing_dict,
                    },
                    truth_summary=summary,
                    parent_event_id=None,
                    discovered_by_player=True,
                    actors_involved=[player.name, f"{gate_city.name} Border Wardens"],
                )
            player.log_journey(
                day=day,
                location_id=gate_city.city_id,
                action_type="BORDER_SMUGGLING_CAUGHT",
                summary=summary,
                details={
                    "fine": fine,
                    "paid_cash": paid_cash,
                    "confiscated": confiscated,
                    "packing_profile": packing_dict,
                },
            )
            return {
                "success": False,
                "caught": True,
                "smuggled": True,
                "fine": fine,
                "paid_cash": paid_cash,
                "confiscated": confiscated,
                "detention_days": 2,
                "detection_risk": risk,
                "packing_profile": packing_dict,
                "message": summary,
            }

        # Succeeded! Slipped across on forged papers / night track
        wear_penalty = 8.0
        player.wagon_condition = max(0.0, round(player.wagon_condition - wear_penalty, 1))
        target_realm = world.get_realm(self.target_realm_id)
        was_generated = bool(target_realm and target_realm.is_generated)
        realm, gateway_city, border_road, realm_cities, realm_roads = world.generate_foreign_realm(
            gate_city.city_id, ledger=ledger, day=day
        )

        unveiled = []
        if hasattr(player, "unveil_realm_network"):
            unveiled = player.unveil_realm_network(realm, gate_city, world, day=day)

        summary = (
            f"FORGED MANIFEST BORDER RUN SUCCEEDED! Your wagons slipped past {gate_city.name} into {realm.name} "
            f"under cover of fog and forged wax seals (-{wear_penalty:.0f}% wagon wear), unveiling the road to {gateway_city.name}!"
        )
        if ledger:
            ledger.record_event(
                day=day,
                location_id=gate_city.city_id,
                event_type="BORDER_SMUGGLING_SUCCESS",
                mechanical_delta={
                    "realm_id": realm.realm_id,
                    "contraband_smuggled": dict(self.contraband_found),
                    "wear_penalty": wear_penalty,
                    "detection_risk": risk,
                    "packing_modifier": details.get("packing_modifier", 0.0),
                    "packing_profile": packing_dict,
                },
                truth_summary=summary,
                parent_event_id=None,
                discovered_by_player=True,
                actors_involved=[player.name, realm.name],
            )
        player.log_journey(
            day=day,
            location_id=gate_city.city_id,
            action_type="BORDER_SMUGGLING_SUCCESS",
            summary=summary,
            details={"realm_id": realm.realm_id, "wear_penalty": wear_penalty, "packing_profile": packing_dict},
        )
        return {
            "success": True,
            "caught": False,
            "smuggled": True,
            "newly_generated": not was_generated,
            "realm": realm,
            "gateway_city": gateway_city,
            "border_road": border_road,
            "unveiled_cities": unveiled,
            "wear_penalty": wear_penalty,
            "days_added": 1,
            "packing_profile": packing_dict,
            "message": summary,
        }


class GatehouseEngine:
    """
    Core static engine handling customs assessment across all settlement tiers,
    fortified BORDER_GATE Papers-Please inspections, Border Inn intel,
    statutory charter rates, relief exemptions, and outpost barter settlements.
    """

    calculate_cargo_obfuscation = staticmethod(calculate_cargo_obfuscation)

    @classmethod
    def gather_border_tavern_intel(
        cls,
        gate_city: City,
        world: Any,
        player: Any,
        day: int,
        cost: float = 5.0,
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Border Tavern Intelligence (Pre-Entry):
        Player talks to foreign carters in the Border Inn at a BORDER_GATE node
        WITHOUT crossing yet, learning the foreign country's name, size, wealth,
        political ethos, rumored shortages, and exact Entry Paperwork & Contraband Rules.
        """
        if gate_city.tier != SettlementTier.BORDER_GATE or not gate_city.border_to_realm_id:
            return False, "No foreign border checkpoint operates here.", {}

        target_realm: Optional[Realm] = world.get_realm(gate_city.border_to_realm_id)
        if not target_realm:
            return False, "No neighboring realm data available beyond this gate.", {}

        if player.gold < cost:
            return False, f"Not enough coin to buy the foreign carters a round ({cost:.0f}g needed).", {}

        player.gold = round(player.gold - cost, 2)
        target_realm.border_intel_discovered = True

        # Record subjective foreign realm intel into PlayerKnowledge (epistemic isolation for cartographer)
        if getattr(player, "knowledge", None) is not None:
            player.knowledge.record_foreign_realm_intel(gate_city, target_realm, day=day)

        surety_text = (
            f"REQUIRED: Guild Letter of Surety (Standing >= 1) OR {target_realm.surety_bond_amount:.0f}g refundable cash bond"
            if target_realm.requires_guild_surety
            else "Not required (Open entry)"
        )
        contraband_text = (
            ", ".join(target_realm.contraband_goods)
            if target_realm.contraband_goods
            else "None currently banned"
        )
        shortage_text = (
            ", ".join(target_realm.rumored_shortages)
            if target_realm.rumored_shortages
            else "Balanced staples"
        )

        intel = {
            "realm_id": target_realm.realm_id,
            "realm_name": target_realm.name,
            "size": target_realm.size.value,
            "wealth_tier": target_realm.wealth_tier.value,
            "ethos": target_realm.ethos.value,
            "entry_visa_cost": target_realm.entry_visa_cost,
            "visa_duration_days": target_realm.visa_duration_days,
            "requires_guild_surety": target_realm.requires_guild_surety,
            "surety_bond_amount": target_realm.surety_bond_amount,
            "contraband_goods": list(target_realm.contraband_goods),
            "rumored_shortages": list(target_realm.rumored_shortages),
            "description": target_realm.description,
        }

        summary = (
            f"Foreign carters at {gate_city.name}'s Border Inn shared live intelligence on {target_realm.name} "
            f"({target_realm.size.value}, {target_realm.wealth_tier.value}, {target_realm.ethos.value}): "
            f"Salvus Conductus ({target_realm.visa_duration_days}d): ~{target_realm.entry_visa_cost:.0f}g | "
            f"Surety: {surety_text} | Banned Contraband: [{contraband_text}] | Rumored Shortages: [{shortage_text}]."
        )
        player.log_journey(
            day=day,
            location_id=gate_city.city_id,
            action_type="BORDER_TAVERN_INTEL",
            summary=summary,
            details=intel,
        )
        return True, summary, intel

    @classmethod
    def assess_border_crossing(
        cls,
        gate_city: City,
        world: Any,
        player: Any,
        day: int,
    ) -> BorderCrossingInspection:
        """
        Builds a Papers-Please BorderCrossingInspection for crossing a BORDER_GATE
        into its target Foreign Realm.
        """
        if gate_city.tier != SettlementTier.BORDER_GATE or not gate_city.border_to_realm_id:
            raise ValueError(f"City '{gate_city.city_id}' is not a valid BORDER_GATE.")

        target_realm: Realm = world.get_realm(gate_city.border_to_realm_id)
        if not target_realm:
            raise ValueError(f"Target realm '{gate_city.border_to_realm_id}' not found.")

        # 1. Salvus Conductus Visa Check
        visa: Optional[SalvusConductus] = getattr(player, "realm_visas", {}).get(target_realm.realm_id)
        if visa is None:
            visa_status = "MISSING"
            visa_expiry = None
        elif visa.is_valid(day):
            visa_status = "VALID"
            visa_expiry = visa.expiry_day
        else:
            visa_status = "EXPIRED"
            visa_expiry = visa.expiry_day

        # 2. Guild Letter of Surety Check (standing >= 1 in any non-defaulted guild OR carried letter)
        has_surety = False
        if getattr(player, "guild_surety_letters", None):
            has_surety = len(player.guild_surety_letters) > 0
        if not has_surety and hasattr(player, "guild_standing"):
            for gid, st in player.guild_standing.items():
                if int(st) >= 1 and not getattr(player, "is_defaulted_debtor", {}).get(gid, False):
                    has_surety = True
                    break

        has_posted_bond = getattr(player, "posted_surety_bonds", {}).get(target_realm.realm_id, 0.0) >= target_realm.surety_bond_amount

        # 3. Dynamic Contraband Cargo Scan
        contraband_found: Dict[str, float] = {}
        for banned in target_realm.contraband_goods:
            qty = player.inventory.get(banned, 0.0)
            if qty > 0.01:
                contraband_found[banned] = round(qty, 2)

        realm_standing = getattr(player, "realm_standing", {}).get(target_realm.realm_id, 0)

        packing_prof = calculate_cargo_obfuscation(player, contraband_goods=target_realm.contraband_goods)

        return BorderCrossingInspection(
            gate_city_id=gate_city.city_id,
            gate_city_name=gate_city.name,
            target_realm_id=target_realm.realm_id,
            target_realm_name=target_realm.name,
            target_realm_ethos=target_realm.ethos,
            day=day,
            visa_status=visa_status,
            visa_expiry_day=visa_expiry,
            requires_guild_surety=target_realm.requires_guild_surety,
            has_guild_surety=has_surety,
            has_posted_bond=has_posted_bond,
            surety_bond_amount=target_realm.surety_bond_amount,
            contraband_rules=list(target_realm.contraband_goods),
            contraband_found=contraband_found,
            realm_standing=realm_standing,
            packing_profile=packing_prof,
        )

    @classmethod
    def refund_surety_bond_on_exit(
        cls,
        gate_city: City,
        world: Any,
        player: Any,
        day: int,
    ) -> float:
        """
        Refunds a posted cash surety bond when returning cleanly through a BORDER_GATE.
        """
        rid = gate_city.border_to_realm_id
        if not rid or not hasattr(player, "posted_surety_bonds"):
            return 0.0
        bond = player.posted_surety_bonds.pop(rid, 0.0)
        if bond > 0.0:
            player.gold = round(player.gold + bond, 2)
            gate_city.wealth = max(100.0, round(gate_city.wealth - bond, 2))
            player.log_journey(
                day=day,
                location_id=gate_city.city_id,
                action_type="SURETY_BOND_REFUNDED",
                summary=f"Border Warden at {gate_city.name} returned your {bond:.1f}g refundable cash surety bond upon clean exit.",
                details={"realm_id": rid, "bond_refunded": bond},
            )
        return bond

    @classmethod
    def assess_arrival(
        cls,
        city: City,
        player: Any,
        cargo: Dict[str, float],
        day: int,
    ) -> Optional[Any]:
        """
        Assesses caravan arrival based on SettlementTier.
        - BORDER_GATE: None (enter Border Post / Border Inn freely; crossing inspection happens explicitly)
        - OUTPOST: None (0 toll, free entry)
        - VILLAGE: ReeveEncounter (flat gift or reputation pass)
        - TOWN / METROPOLIS: GatehouseInspection (itemized statutory charter + foreign expired visa check)
        - ABANDONED_RUIN: RuinScavengeCheck
        """
        tier = city.tier

        # Border Gate: Enter Border Post & Border Inn freely before deciding to cross
        if tier == SettlementTier.BORDER_GATE:
            return None

        # Outpost: Zero toll, enter freely
        if tier == SettlementTier.OUTPOST:
            return None

        # Abandoned Ruin: Salvage/Hazard check
        if tier == SettlementTier.ABANDONED_RUIN:
            return RuinScavengeCheck(city_id=city.city_id, city_name=city.name, day=day)

        # Village: Reeve Encounter
        has_cargo = any(q > 0.001 for q in cargo.values())
        if tier == SettlementTier.VILLAGE:
            if not has_cargo:
                return None  # Empty wagon enters village freely
            standing = player.village_standing.get(city.city_id, 0)
            is_xeno = city.has_civic_trait(CivicTrait.XENOPHOBIC_CLANS)
            rep_pass = (standing >= 1 and not is_xeno)
            return ReeveEncounter(
                city_id=city.city_id,
                city_name=city.name,
                day=day,
                is_xenophobic=is_xeno,
                reputation_passed=rep_pass,
            )

        # Check Expired Foreign Salvus Conductus in foreign TOWN / METROPOLIS
        expired_visa = False
        expired_visa_fine = 0.0
        expired_visa_realm = ""
        expired_detention = 0
        realm_visas = getattr(player, "realm_visas", {})
        city_realm_id = getattr(city, "realm_id", "realm_home")
        if city_realm_id in realm_visas:
            visa = realm_visas[city_realm_id]
            if visa.is_expired(day):
                expired_visa = True
                expired_visa_fine = 75.0 if tier == SettlementTier.METROPOLIS else 50.0
                expired_visa_realm = visa.realm_name or getattr(city, "realm_name", city_realm_id)
                expired_detention = 1

        # Town / Metropolis: Full Gatehouse Checkpoint
        if not has_cargo and not expired_visa:
            return None  # Empty wagon with valid/domestic papers enters town freely

        base_rate = EconomyEngine.get_city_brokerage_spread(city)
        items: List[GateTariffItem] = []
        total_nominal_toll = 0.0

        for comm in Commodity:
            c_name = comm.value
            qty = cargo.get(c_name, 0.0)
            if qty <= 0.001:
                continue

            statutory_base_p = city.base_prices.get(c_name, 20.0)
            curr_inv = city.inventory.get(c_name, 0.0)
            target_inv = city.target_inventory.get(c_name, 50.0)
            local_prod = city.base_production.get(c_name, 0.0)

            rate = base_rate
            reason = None

            # 1. Critical Shortage Relief: 0% toll
            if curr_inv <= target_inv * 0.40 or (c_name in ["Grain", "Weapons"] and curr_inv <= 15.0):
                rate = 0.0
                reason = "Shortage Relief (0%)"
            elif city.free_port_until >= day and c_name == "Grain":
                rate = 0.0
                reason = "Free Port Decree (0%)"
            # 2. Local Guild Protectionism (+50%)
            elif local_prod >= 10.0 or curr_inv >= target_inv * 1.20:
                rate = round(base_rate * 1.5, 3)
                reason = "Local Guild Protectionism (+50%)"
            # 3. Foreign Luxury (Salt/Spice)
            elif c_name == Commodity.SALT_SPICE.value:
                rate = round(base_rate * 1.5, 3)
                reason = "Foreign Luxury (+50%)"

            # 4. Punitive Gate Toll Decree (2x)
            if city.punitive_tolls_until >= day and rate > 0.0:
                rate = round(rate * 2.0, 3)
                reason = (reason + " | " if reason else "") + "Punitive Toll Decree (2x)"

            unit_toll = round(statutory_base_p * rate, 2)
            line_toll = round(qty * unit_toll, 2)
            total_nominal_toll += line_toll

            items.append(
                GateTariffItem(
                    commodity=c_name,
                    quantity=qty,
                    base_price=statutory_base_p,
                    tariff_rate=rate,
                    unit_toll=unit_toll,
                    line_toll=line_toll,
                    exemption_reason=reason,
                )
            )

        # Check 30-Day Safe-Conduct Charter
        has_safe_conduct = (player.safe_conduct_passes.get(city.city_id, 0) >= day)

        posture = getattr(city, "customs_posture", CustomsPosture.CUSTOMARY)
        packing_prof = calculate_cargo_obfuscation(cargo)

        # Detect any BITTER_RIVAL captain currently in town tipping off customs clerks (+25% audit risk)
        bitter_tipoff: Optional[str] = None
        w_ref = getattr(player, "_world_ref", None)
        if w_ref and hasattr(w_ref, "caravans"):
            for rc in w_ref.caravans:
                if (
                    getattr(rc, "status", "ACTIVE") != "BANKRUPT"
                    and getattr(rc, "current_city", None) == city.city_id
                    and hasattr(rc, "is_bitter_rival")
                    and rc.is_bitter_rival()
                ):
                    bitter_tipoff = getattr(rc, "captain_name", rc.name)
                    break

        return GatehouseInspection(
            city_id=city.city_id,
            city_name=city.name,
            day=day,
            tier=tier,
            posture=posture,
            items=items,
            nominal_toll=round(total_nominal_toll, 2),
            has_safe_conduct=has_safe_conduct,
            expired_visa=expired_visa,
            expired_visa_fine=expired_visa_fine,
            expired_visa_realm_name=expired_visa_realm,
            expired_visa_detention_days=expired_detention,
            packing_profile=packing_prof,
            bitter_rival_tipoff=bitter_tipoff,
        )

    @classmethod
    def resolve_outpost_barter(
        cls,
        city: City,
        player: Any,
        shortfall_gold: float,
    ) -> Dict[str, Any]:
        """
        Direct Barter Settlement for OUTPOST settlements with low cash liquidity.
        Settles shortfall by transferring surplus local extraction commodity to the
        player at a 20% discount on spot price.
        """
        if shortfall_gold <= 0.01:
            return {"barter_commodity": None, "quantity": 0.0, "valuation": 0.0}

        # Find top surplus raw extraction commodity in outpost inventory
        best_comm = None
        best_surplus = -999.0
        for c_name in RAW_COMMODITIES:
            surplus = city.inventory.get(c_name, 0.0) - city.target_inventory.get(c_name, 20.0)
            if surplus > best_surplus and city.inventory.get(c_name, 0.0) >= 1.0:
                best_surplus = surplus
                best_comm = c_name

        if not best_comm:
            # Fallback to whatever commodity outpost has the most of
            best_comm = max(city.inventory.keys(), key=lambda k: city.inventory[k])

        spot_p = max(1.0, city.current_prices.get(best_comm, 15.0))
        # 20% barter discount: valuation is 80% of spot price
        discount_unit_val = max(0.5, round(spot_p * 0.80, 2))

        needed_qty = round(shortfall_gold / discount_unit_val, 2)
        avail_stock = city.inventory.get(best_comm, 0.0)
        rem_cap_stone = max(0.0, player.capacity - player.get_inventory_weight())
        max_by_cap = rem_cap_stone / max(0.1, get_commodity_weight(best_comm))

        transferred_qty = min(needed_qty, avail_stock, max_by_cap)
        if transferred_qty > 0:
            city.inventory[best_comm] = max(0.0, round(city.inventory[best_comm] - transferred_qty, 2))
            player.inventory[best_comm] = round(player.inventory.get(best_comm, 0.0) + transferred_qty, 2)
            cleared_val = round(transferred_qty * discount_unit_val, 2)
            return {
                "barter_commodity": best_comm,
                "quantity": transferred_qty,
                "valuation": cleared_val,
                "unit_discount_price": discount_unit_val,
                "spot_price": spot_p,
            }

        return {"barter_commodity": None, "quantity": 0.0, "valuation": 0.0}
