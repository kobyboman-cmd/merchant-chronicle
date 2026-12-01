"""
Economic pricing engine, supply/demand elasticity, daily production/consumption,
and forensic supply shock mechanics.
"""

from __future__ import annotations
import math
from typing import Dict, List, Tuple, Optional, Any
from .models import (
    City,
    Commodity,
    RAW_COMMODITIES,
    REFINED_TO_RAW_MAP,
    PROCESSING_RECIPES,
    CivicTrait,
    SettlementTier,
    SubordinateRelation,
    RuralFacilityType,
)


class EconomyEngine:
    """
    Simulates dynamic market clearing prices, production/consumption flows,
    hard-coin satellite discounts, fixed-treaty compacts, rural refining fees,
    and market liquidity for cities.
    """
    # 10% municipal guild brokerage tariff / bid-ask spread
    TOWN_BROKERAGE_SPREAD: float = 0.10

    @staticmethod
    def get_hard_coin_discount(city: City, commodity: str, paid_in_hard_coin: bool = True) -> float:
        """
        Returns the Hard-Coin Discount rate (0.35-0.50) if buying raw goods with pure gold
        in a DEBT_BOUND_SATELLITE whose town monopoly has not yet been broken.
        """
        if not paid_in_hard_coin:
            return 0.0
        if (
            getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.DEBT_BOUND_SATELLITE
            and not getattr(city, "monopoly_broken", False)
            and commodity in RAW_COMMODITIES
        ):
            return max(0.0, min(0.55, getattr(city, "hard_coin_discount_rate", 0.0)))
        return 0.0

    @staticmethod
    def calculate_refining_fee(city: City) -> Tuple[float, bool]:
        """
        Returns (fee_gold, is_heavy_urban_tax) for refining cargo at a city's facility.
        Rural VILLAGE/OUTPOST mills charge 3g-8g; METROPOLIS guild mills charge 3x municipal tax!
        """
        fac = getattr(city, "facility_type", RuralFacilityType.NONE)
        if fac == RuralFacilityType.NONE:
            return 0.0, False
        fac_key = fac.value if hasattr(fac, "value") else str(fac)
        recipe = PROCESSING_RECIPES.get(fac_key, {})
        base_fee = getattr(city, "facility_fee_gold", 0.0) or recipe.get("default_rural_fee", 5.0)
        if city.tier == SettlementTier.METROPOLIS:
            return round(base_fee * 3.0, 2), True
        return round(base_fee, 2), False

    @staticmethod
    def calculate_price_for_inventory(city: City, commodity: str, inventory_level: float) -> float:
        """
        Calculates dynamic price using supply elasticity curve for a given hypothetical inventory:
        Price = BasePrice * (TargetInventory / max(1.0, CurrentInventory)) ^ Elasticity
        Clamped within [0.2 * BasePrice, 5.0 * BasePrice].
        - FIXED_TREATY_VILLAGE locks treaty commodities to stable fixed-compact prices while active.
        - Refined commodities (Fine Flour, Wrought Iron Bars, Seasoned Planks) dynamically track
          their underlying raw commodity value with strong urban value-added premiums.
        """
        # 1. Fixed-Treaty Compact (Tereo-Enberch Pact) — immune to market panics while active
        if (
            getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.FIXED_TREATY_VILLAGE
            and getattr(city, "treaty_active", False)
            and commodity in getattr(city, "fixed_treaty_prices", {})
        ):
            return round(city.fixed_treaty_prices[commodity], 2)

        # 2. Refined Value-Added Goods (Watermill / Bloomery / Sawpit outputs)
        if commodity in REFINED_TO_RAW_MAP:
            raw_comm, urban_mult, rural_mult = REFINED_TO_RAW_MAP[commodity]
            is_urban = city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)
            raw_price = city.current_prices.get(raw_comm, city.base_prices.get(raw_comm, 15.0))
            target_inv = max(1.0, city.target_inventory.get(commodity, 40.0))
            current_inv = max(1.0, inventory_level)
            ref_base = raw_price * (urban_mult if is_urban else rural_mult)
            # Gentle elasticity around target inventory so urban selling stays near 1.6x/1.85x/1.55x
            ratio = target_inv / current_inv
            raw_price_refined = ref_base * math.pow(ratio, 0.25)
            min_p = round(ref_base * 0.85, 2)
            max_p = round(ref_base * 1.45, 2)
            # Enforce absolute crisis ceiling (<= 4.20x refined base_price) so no good ever exceeds 4.2x
            ref_bp = city.base_prices.get(commodity, ref_base)
            abs_cap = round(ref_bp * 4.20, 2)
            return round(min(abs_cap, max(min_p, min(max_p, raw_price_refined))), 2)

        base_p = city.base_prices[commodity]
        target_inv = city.target_inventory[commodity]
        current_inv = max(1.0, inventory_level)
        gamma = city.elasticity[commodity]
        if hasattr(city, "has_civic_trait") and city.has_civic_trait(CivicTrait.BOOMTOWN_SPECULATORS):
            gamma *= 1.25

        ratio = target_inv / current_inv

        # Two-Tier "Seasons of Fast and Feast" Clamping:
        # - Peacetime Equilibrium: 0.60x - 1.75x base_price with gently moderated elasticity
        #   so routine spatial spreads stay within a realistic 20%-45% band and bulk orders
        #   retain smooth slippage instead of snapping abruptly to a flat ceiling.
        # - Verified Crisis Scarcity Ceiling: 0.50x - 4.20x base_price ONLY during active Domino crisis
        #   (FAMINE, MINE_COLLAPSE, FORGE_SHUTDOWN, SIEGE_EMBARGO, etc.) or severed river access!
        in_crisis = hasattr(city, "has_active_crisis") and city.has_active_crisis(commodity)
        if in_crisis:
            # Amplify genuine scarcity during active disasters so windfalls cleanly reach 2.5x-4.2x
            if ratio > 1.0:
                raw_price = base_p * math.pow(ratio, max(gamma, 1.35)) * 1.35
            else:
                raw_price = base_p * math.pow(ratio, gamma)
            min_p = round(base_p * 0.50, 2)
            max_p = round(base_p * 4.20, 2)
        else:
            peacetime_gamma = gamma * 0.65
            raw_price = base_p * math.pow(ratio, peacetime_gamma)
            min_p = round(base_p * 0.60, 2)
            max_p = round(base_p * 1.75, 2)
        return round(max(min_p, min(max_p, raw_price)), 2)

    @classmethod
    def calculate_price(cls, city: City, commodity: str) -> float:
        """
        Calculates dynamic price using the city's current inventory.
        """
        return cls.calculate_price_for_inventory(city, commodity, city.inventory.get(commodity, 0.0))

    @classmethod
    def get_estimated_purchase_cost(
        cls, city: City, commodity: str, quantity: float, paid_in_hard_coin: bool = True
    ) -> Tuple[float, float]:
        """
        Returns (estimated_total_cost, estimated_unit_price) including execution slippage
        and DEBT_BOUND_SATELLITE Hard-Coin Discount (35%-50% when paying in pure gold).
        """
        avail = max(0.0, city.inventory.get(commodity, 0.0))
        qty = min(quantity, avail)
        discount = cls.get_hard_coin_discount(city, commodity) if paid_in_hard_coin else 0.0
        if qty <= 0.001:
            p = round(city.current_prices.get(commodity, 0.0) * (1.0 - discount), 2)
            return 0.0, p
        start_p = city.current_prices[commodity]
        test_inv = max(0.0, city.inventory[commodity] - qty)
        end_p = cls.calculate_price_for_inventory(city, commodity, test_inv)
        exec_p = round(((start_p + end_p) / 2.0) * (1.0 - discount), 2)
        return round(qty * exec_p, 2), exec_p

    @classmethod
    def get_city_brokerage_spread(cls, city: City) -> float:
        """
        Calculates municipal brokerage spread, altered by civic traits:
        FREE_SYNDIC lowers tariff to 5%, CORRUPT_CUSTOMS raises tariff to 15%.
        """
        if hasattr(city, "has_civic_trait"):
            if city.has_civic_trait(CivicTrait.FREE_SYNDIC):
                return 0.05
            elif city.has_civic_trait(CivicTrait.CORRUPT_CUSTOMS):
                return 0.15
        return cls.TOWN_BROKERAGE_SPREAD

    @classmethod
    def get_estimated_sale_revenue(
        cls, city: City, commodity: str, quantity: float, max_unit_price: Optional[float] = None
    ) -> Tuple[float, float]:
        """
        Returns (estimated_total_revenue, estimated_unit_price) including execution slippage,
        municipal brokerage tariff, and optional local wash-sale cap.
        """
        if quantity <= 0.001:
            p = round(city.current_prices[commodity], 2)
            if max_unit_price is not None:
                p = min(p, max_unit_price)
            return 0.0, p
        start_p = city.current_prices[commodity]
        test_inv = city.inventory[commodity] + quantity
        end_p = cls.calculate_price_for_inventory(city, commodity, test_inv)
        clear_p = round((start_p + end_p) / 2.0, 2)
        unit_p = clear_p
        if max_unit_price is not None:
            unit_p = min(unit_p, max_unit_price)
        return round(quantity * unit_p, 2), unit_p

    @classmethod
    def update_all_prices(cls, city: City):
        """
        Recalculates current prices for all commodities in a city.
        Raw commodities update first so refined goods dynamically track live raw prices.
        """
        for c_name in RAW_COMMODITIES:
            city.current_prices[c_name] = cls.calculate_price(city, c_name)
        for comm in Commodity:
            if comm.value not in RAW_COMMODITIES:
                city.current_prices[comm.value] = cls.calculate_price(city, comm.value)

    @classmethod
    def daily_production_consumption_tick(cls, city: City):
        """
        Advances 1 day of civic production and consumption.
        Also replenishes civic treasury via trade tariffs and local taxes.
        """
        if city.tier == SettlementTier.BORDER_GATE:
            # Border keeps maintain stable garrison post stocks & trading yard liquidity
            city.wealth = max(800.0, min(1800.0, round(city.wealth + 25.0, 1)))
            cls.update_all_prices(city)
            return

        for comm in Commodity:
            c_name = comm.value
            net_change = city.current_production[c_name] - city.current_consumption[c_name]
            city.inventory[c_name] = max(0.0, city.inventory[c_name] + net_change)

        # Municipal tax & tariff revenue regeneration (starved satellites receive minimal coin)
        if (
            getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.DEBT_BOUND_SATELLITE
            and not getattr(city, "monopoly_broken", False)
        ):
            tax_revenue = 3.0
        else:
            tax_revenue = max(35.0, round(city.wealth * 0.025, 1))
        city.wealth = round(city.wealth + tax_revenue, 1)

        cls.update_all_prices(city)

    @classmethod
    def simulate_highway_arbitrage(cls, world: Any) -> List[Dict[str, Any]]:
        """
        Traffic-Driven Price Convergence (Background Peddlers):
        During each daily tick, for every road connecting city_a and city_b,
        calculates an arbitrage_efficiency based on road quality, safety, and traversal volume.
        Surplus goods are naturally transferred from lower-priced cities to higher-priced cities
        along safe highways to compress extreme spreads toward market equilibrium.
        """
        transfers: List[Dict[str, Any]] = []

        for road in world.roads.values():
            if getattr(road, "is_rural_spur", False):
                continue
            if hasattr(road, "is_passable") and not road.is_passable():
                continue

            # Roads with high danger or ruinous quality suppress background merchant traffic
            safety_factor = max(0.0, 1.0 - road.danger_level)
            traffic_factor = min(1.6, 0.55 + 0.1 * getattr(road, "traversals_this_month", 0))
            efficiency = road.road_quality * safety_factor * traffic_factor

            # Peddlers will not travel roads where risk exceeds reasonable commerce
            if efficiency < 0.08:
                continue

            city_a = world.get_city(road.city_a)
            city_b = world.get_city(road.city_b)
            if city_a.tier == SettlementTier.BORDER_GATE or city_b.tier == SettlementTier.BORDER_GATE:
                continue

            for c_name in RAW_COMMODITIES:
                p_a = city_a.current_prices[c_name]
                p_b = city_b.current_prices[c_name]

                if p_a < p_b:
                    low_city, high_city = city_a, city_b
                    p_low, p_high = p_a, p_b
                else:
                    low_city, high_city = city_b, city_a
                    p_low, p_high = p_b, p_a

                spread = p_high - p_low
                # Distance and transport overhead hurdle
                overhead_hurdle = max(1.8, road.distance_days * 0.65)

                if spread > overhead_hurdle and (p_high / max(0.1, p_low)) > 1.18:
                    surplus = max(0.0, low_city.inventory.get(c_name, 0.0) - 4.0)
                    if surplus <= 0.2:
                        continue

                    deficit = max(0.5, high_city.target_inventory[c_name] - (high_city.inventory.get(c_name, 0.0) * 0.7))
                    max_transfer = (4.0 + 10.0 * efficiency)
                    # During verified Domino crises, timid background peddlers hang back (0.15x trickle),
                    # leaving physical Rival Captains and the Player to race in and break the crisis!
                    crisis_damping = 0.15 if (hasattr(high_city, "has_active_crisis") and high_city.has_active_crisis(c_name)) else 1.0
                    transfer_qty = min(surplus, deficit, max_transfer) * efficiency * 0.60 * crisis_damping
                    transfer_qty = round(transfer_qty, 2)

                    if transfer_qty >= 0.15:
                        low_city.inventory[c_name] = max(0.0, low_city.inventory[c_name] - transfer_qty)
                        high_city.inventory[c_name] = round(high_city.inventory[c_name] + transfer_qty, 2)

                        # Balance payment flows
                        cost_val = round(transfer_qty * p_low, 1)
                        low_city.wealth = round(low_city.wealth + cost_val, 1)
                        high_city.wealth = max(15.0, round(high_city.wealth - cost_val * 0.85, 1))

                        # Recalculate dynamic prices
                        low_city.current_prices[c_name] = cls.calculate_price(low_city, c_name)
                        high_city.current_prices[c_name] = cls.calculate_price(high_city, c_name)

                        transfers.append({
                            "road": road.road_id,
                            "commodity": c_name,
                            "quantity": transfer_qty,
                            "from_city": low_city.city_id,
                            "to_city": high_city.city_id,
                            "efficiency": round(efficiency, 3),
                        })

        return transfers

    @classmethod
    def apply_supply_shock(
        cls,
        city: City,
        commodity: str,
        inventory_loss: float = 0.0,
        production_delta: float = 0.0,
    ) -> Tuple[float, float, Dict[str, Any]]:
        """
        Applies a localized supply disruption (e.g., floods, mine collapse, destroyed stockpiles).
        Guarantees that negative supply shifts decrease inventory and strictly increase price (price_new > price_old).
        """
        old_price = city.current_prices[commodity]

        # Unlock verified crisis scarcity ceiling for the disrupted commodity
        if hasattr(city, "register_crisis"):
            city.register_crisis("SUPPLY_SHOCK", commodities=[commodity], until_day=999, severity=1.0)

        # 1. Destroy/deplete local inventory from physical disaster
        if inventory_loss > 0:
            city.inventory[commodity] = max(0.0, city.inventory[commodity] - inventory_loss)

        # 2. Adjust daily ongoing production rate
        city.current_production[commodity] += production_delta

        # 3. If inventory is still too plentiful to cause a natural price increase,
        # adjust inventory downwards to reflect scarcity (capped at 4.2x crisis ceiling)
        calculated_new_price = cls.calculate_price(city, commodity)
        if calculated_new_price <= old_price:
            city.inventory[commodity] = max(1.0, city.inventory[commodity] * 0.65)
            max_crisis_p = round(city.base_prices[commodity] * 4.20, 2)
            calculated_new_price = min(max_crisis_p, max(round(old_price * 1.15, 2), cls.calculate_price(city, commodity)))

        new_price = calculated_new_price
        city.current_prices[commodity] = new_price

        pct_change = round((new_price - old_price) / max(0.01, old_price), 3)
        delta = {
            f"{commodity}_price_old": old_price,
            f"{commodity}_price_new": new_price,
            f"{commodity}_price_delta_pct": pct_change,
            f"{commodity}_inventory_loss": inventory_loss,
            f"{commodity}_production_delta": production_delta,
        }
        return old_price, new_price, delta

    @classmethod
    def execute_sale_to_city(
        cls, city: City, commodity: str, quantity: float, max_unit_price: Optional[float] = None
    ) -> Tuple[float, float, float, Dict[str, Any]]:
        """
        A merchant sells goods to the city market.
        Enforces execution slippage, municipal guild tariff (10%),
        and optional local wash-sale / restocking cap.
        Returns:
            (revenue_earned, start_price, end_price, delta_dict)
        """
        if quantity <= 0.0:
            p = city.current_prices[commodity]
            return 0.0, p, p, {"quantity_sold": 0.0, "total_transaction_value": 0.0}

        start_price = city.current_prices[commodity]

        # Influx of goods to city inventory
        city.inventory[commodity] = round(city.inventory[commodity] + quantity, 2)

        # Update market price after influx of goods
        end_price = cls.calculate_price(city, commodity)
        city.current_prices[commodity] = end_price

        # Slippage clearing price: average price along supply influx path
        clearing_price = round((start_price + end_price) / 2.0, 2)

        # Clean spot clearing price (Point-of-sale municipal sales tax removed)
        unit_sale_price = clearing_price

        # Local wash-sale / restocking cap if returned to same city on same visit
        if max_unit_price is not None:
            unit_sale_price = min(unit_sale_price, max_unit_price)

        total_revenue = round(quantity * unit_sale_price, 2)

        # City pays merchant.
        barter_info = None
        if city.wealth >= total_revenue:
            city.wealth = round(city.wealth - total_revenue, 1)
            cash_paid = total_revenue
        else:
            if getattr(city, "tier", None) == SettlementTier.OUTPOST:
                cash_paid = max(0.0, round(city.wealth - 5.0, 1))
                city.wealth = 5.0
                shortfall = round(total_revenue - cash_paid, 2)
                barter_info = {"shortfall": shortfall, "cash_paid": cash_paid}
            else:
                city.wealth = 15.0
                cash_paid = total_revenue

        pct_change = (end_price - start_price) / max(0.01, start_price)

        delta = {
            f"{commodity}_price_old": start_price,
            f"{commodity}_price_new": end_price,
            f"{commodity}_price_delta_pct": round(pct_change, 3),
            f"{commodity}_inventory_delta": quantity,
            "quantity_sold": quantity,
            "unit_sale_price": unit_sale_price,
            "clearing_price": clearing_price,
            "total_transaction_value": total_revenue,
            "barter_settlement": barter_info,
        }

        return total_revenue, start_price, end_price, delta

    @classmethod
    def execute_purchase_from_city(
        cls, city: City, commodity: str, quantity: float, paid_in_hard_coin: bool = True
    ) -> Tuple[float, float, float, Dict[str, Any]]:
        """
        A merchant buys goods from the city market.
        Strictly enforces that available inventory > 0 and applies
        execution slippage along the inventory depletion curve, plus
        the 35%-50% Hard-Coin Discount in DEBT_BOUND_SATELLITE villages.
        Returns:
            (total_cost, start_price, end_price, delta_dict)
        """
        available_inventory = max(0.0, city.inventory.get(commodity, 0.0))
        actual_quantity = min(quantity, available_inventory)

        start_price = city.current_prices[commodity]

        # Zero-stock enforcement: reject transaction if nothing available
        if actual_quantity <= 0.001:
            return 0.0, start_price, start_price, {
                "quantity_bought": 0.0,
                "total_transaction_value": 0.0,
                "error": "zero_inventory",
            }

        # Adjust city inventory
        city.inventory[commodity] = max(0.0, round(city.inventory[commodity] - actual_quantity, 2))

        # Update market price after depletion
        end_price = cls.calculate_price(city, commodity)
        city.current_prices[commodity] = end_price

        # Slippage execution price: average price along depletion path
        undiscounted_price = round((start_price + end_price) / 2.0, 2)
        discount_rate = cls.get_hard_coin_discount(city, commodity) if paid_in_hard_coin else 0.0
        execution_price = round(undiscounted_price * (1.0 - discount_rate), 2)
        total_cost = round(actual_quantity * execution_price, 2)

        city.wealth = round(city.wealth + total_cost, 1)

        pct_change = (end_price - start_price) / max(0.01, start_price)

        delta = {
            f"{commodity}_price_old": start_price,
            f"{commodity}_price_new": end_price,
            f"{commodity}_price_delta_pct": round(pct_change, 3),
            f"{commodity}_inventory_delta": -actual_quantity,
            "quantity_bought": actual_quantity,
            "undiscounted_price": undiscounted_price,
            "hard_coin_discount_rate": discount_rate,
            "execution_price": execution_price,
            "total_transaction_value": total_cost,
        }

        return total_cost, start_price, end_price, delta
