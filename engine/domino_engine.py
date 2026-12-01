"""
Domino Engine: Emergent, condition-driven reactive event and consequence simulation.
Replaces pre-scripted event chains with procedural root shocks and organic,
state-attributed causal cascades in the CausalLedger DAG.
"""

from __future__ import annotations
import random
from typing import Dict, List, Optional, Tuple, Any, Callable
from .models import (
    City,
    Road,
    Commodity,
    RAW_COMMODITIES,
    CausalEvent,
    SettlementTier,
    CivicTrait,
    CustomsPosture,
    CrossingType,
    BridgeStatus,
    PontageStatus,
    SubordinateRelation,
    RealmEthos,
)
from .world import WorldGraph
from .economy import EconomyEngine
from .ledger import CausalLedger
from .agents import RivalCaravan


class RootShockTemplate:
    """
    Template for generating unpredictable root shocks (parent_event_id = None).
    """

    def __init__(
        self,
        template_id: str,
        name: str,
        weight: float,
        execute_fn: Callable[[DominoEngine, int], CausalEvent],
    ):
        self.template_id = template_id
        self.name = name
        self.weight = weight
        self.execute_fn = execute_fn

    def execute(self, engine: DominoEngine, day: int) -> CausalEvent:
        return self.execute_fn(engine, day)


class ConsequenceRule:
    """
    Condition-driven reactive rule. Evaluates world state variables and triggers
    organic downstream events linked via obj.last_cause.
    """

    def __init__(
        self,
        rule_id: str,
        name: str,
        cooldown_days: int,
        evaluate_fn: Callable[[DominoEngine, int], Optional[List[CausalEvent]]],
    ):
        self.rule_id = rule_id
        self.name = name
        self.cooldown_days = cooldown_days
        self.evaluate_fn = evaluate_fn

    def evaluate(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        return self.evaluate_fn(engine, day)


class DominoEngine:
    """
    Orchestrates procedural root shock generation and condition-driven consequence cascades.
    """

    def __init__(
        self,
        world: WorldGraph,
        ledger: CausalLedger,
        caravans: Optional[List[RivalCaravan]] = None,
        seed: Optional[int] = None,
    ):
        self.world = world
        self.ledger = ledger
        self.caravans = caravans or []
        self.seed = seed
        self.rng = random.Random(seed)

        # Condition tracking across consecutive days: key -> count
        self.condition_durations: Dict[str, int] = {}
        # Rule cooldown tracking: rule_id -> last_fired_day
        self.rule_cooldowns: Dict[str, int] = {}

        # Procedural Major Economic Earthquake timing:
        # Rare tectonic disasters ("Seasons of Fast and Feast"): first shock Day 6-10, then every 12-18 days
        self.next_shock_day: int = self.rng.randint(6, 10)
        self.shock_history: List[str] = []

        self.root_templates: List[RootShockTemplate] = self._init_root_templates()
        self.consequence_rules: List[ConsequenceRule] = self._init_consequence_rules()

    # -------------------------------------------------------------------------
    # Procedural Root Shock Templates
    # -------------------------------------------------------------------------
    def _init_root_templates(self) -> List[RootShockTemplate]:
        return [
            RootShockTemplate(
                template_id="SHOCK_MINE_COLLAPSE",
                name="Mine Seam Collapse & Flooded Shafts",
                weight=1.5,
                execute_fn=self._execute_mine_collapse,
            ),
            RootShockTemplate(
                template_id="SHOCK_BUMPER_HARVEST",
                name="Bumper Grain Harvest",
                weight=1.2,
                execute_fn=self._execute_bumper_harvest,
            ),
            RootShockTemplate(
                template_id="SHOCK_CROP_BLIGHT",
                name="Ergot Crop Blight & Field Mold",
                weight=1.2,
                execute_fn=self._execute_crop_blight,
            ),
            RootShockTemplate(
                template_id="SHOCK_RIVER_FLOOD",
                name="King's River Flash Flood",
                weight=1.4,
                execute_fn=self._execute_river_flood,
            ),
            RootShockTemplate(
                template_id="SHOCK_CLAN_RAID",
                name="Northern Hill Clan Frontier Incursion",
                weight=1.3,
                execute_fn=self._execute_clan_raid,
            ),
            RootShockTemplate(
                template_id="SHOCK_SIEGE_MOBILIZATION",
                name="Frontier Fortress Siege Readiness Decree",
                weight=1.2,
                execute_fn=self._execute_siege_mobilization,
            ),
            RootShockTemplate(
                template_id="SHOCK_SPICE_EMBARGO",
                name="Southern Maritime Syndicate Embargo",
                weight=1.0,
                execute_fn=self._execute_spice_embargo,
            ),
            RootShockTemplate(
                template_id="SHOCK_FLEET_ARRIVAL",
                name="Grand Southern Merchant Flotilla Arrival",
                weight=1.1,
                execute_fn=self._execute_fleet_arrival,
            ),
            RootShockTemplate(
                template_id="SHOCK_COINAGE_DEBASEMENT",
                name="Crown Coinage Debasement & Treasury Surcharge",
                weight=0.9,
                execute_fn=self._execute_coinage_debasement,
            ),
        ]

    def _execute_mine_collapse(self, engine: DominoEngine, day: int) -> CausalEvent:
        city = self.world.get_city("kraghold")
        old_iron_prod = city.current_production[Commodity.IRON_ORE.value]
        city.current_production[Commodity.IRON_ORE.value] = max(2.0, round(old_iron_prod * 0.25, 1))
        city.current_production[Commodity.WEAPONS.value] = max(1.0, round(city.current_production[Commodity.WEAPONS.value] * 0.35, 1))
        city.inventory[Commodity.IRON_ORE.value] = max(8.0, round(city.inventory[Commodity.IRON_ORE.value] * 0.25, 1))
        # Spikes timber consumption for structural shaft shoring
        city.current_consumption[Commodity.TIMBER.value] += 8.0
        city.inventory[Commodity.TIMBER.value] = max(4.0, round(city.inventory[Commodity.TIMBER.value] * 0.25, 1))
        city.wealth = max(0.0, city.wealth - 300.0)
        city.register_crisis("MINE_COLLAPSE", commodities=[Commodity.TIMBER.value, Commodity.IRON_ORE.value, Commodity.WEAPONS.value], until_day=day + 14)
        EconomyEngine.update_all_prices(city)

        # Ripple weapons & iron scarcity to neighboring towns
        for n_cid, _ in self.world.get_neighbors(city.city_id):
            nc = self.world.get_city(n_cid)
            if nc.tier != SettlementTier.BORDER_GATE:
                nc.inventory[Commodity.IRON_ORE.value] = max(5.0, round(nc.inventory[Commodity.IRON_ORE.value] * 0.55, 1))
                nc.register_crisis("MINE_COLLAPSE", commodities=[Commodity.IRON_ORE.value, Commodity.WEAPONS.value], until_day=day + 10)
                EconomyEngine.update_all_prices(nc)

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={
                "earthquake": "DEEP_SHAFT_COLLAPSE",
                "production.Iron_Ore_delta": city.current_production[Commodity.IRON_ORE.value] - old_iron_prod,
                "consumption.Timber_delta": 8.0,
                "wealth_delta": -300.0,
            },
            truth_summary="ECONOMIC EARTHQUAKE (Deep-Shaft Collapse): A seismic rockburst ruptured Deepdelve shafts at Kraghold, crippling regional iron extraction and triggering urgent shoring-timber shortages across the marches.",
            parent_event_id=None,
            discovered_by_player=False,
            actors_involved=["Kraghold Mining Guild", "Deepdelve Wardens"],
        )
        city.set_cause("production.Iron Ore", evt.event_id)
        city.set_cause("inventory.Iron Ore", evt.event_id)
        city.set_cause("production.Weapons", evt.event_id)
        city.set_cause("consumption.Timber", evt.event_id)
        city.set_cause("inventory.Timber", evt.event_id)
        city.set_cause("wealth", evt.event_id)
        return evt

    def _execute_bumper_harvest(self, engine: DominoEngine, day: int) -> CausalEvent:
        city = self.world.get_city("oakhaven")
        city.current_production[Commodity.GRAIN.value] = round(city.current_production[Commodity.GRAIN.value] * 1.8, 1)
        city.inventory[Commodity.GRAIN.value] += 55.0
        city.wealth += 200.0
        city.clear_crisis("FAMINE")
        city.clear_crisis("CROP_BLIGHT")
        EconomyEngine.update_all_prices(city)

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={
                "production.Grain_multiplier": 1.8,
                "inventory.Grain_delta": 55.0,
                "wealth_delta": 200.0,
            },
            truth_summary="A warm, golden autumn brought a record grain harvest to Oakhaven's riverside farms, filling granaries to overflowing.",
            parent_event_id=None,
            discovered_by_player=False,
            actors_involved=["Oakhaven Farmers Co-op"],
        )
        city.set_cause("production.Grain", evt.event_id)
        city.set_cause("inventory.Grain", evt.event_id)
        city.set_cause("wealth", evt.event_id)
        return evt

    def _execute_crop_blight(self, engine: DominoEngine, day: int) -> CausalEvent:
        city = self.world.get_city("oakhaven")
        old_prod = city.current_production[Commodity.GRAIN.value]
        city.current_production[Commodity.GRAIN.value] = max(2.0, round(old_prod * 0.25, 1))
        city.inventory[Commodity.GRAIN.value] = max(8.0, round(city.inventory[Commodity.GRAIN.value] * 0.25, 1))
        city.register_crisis("CROP_BLIGHT", commodities=[Commodity.GRAIN.value, Commodity.FINE_FLOUR.value], until_day=day + 14)
        EconomyEngine.update_all_prices(city)

        # Ripple regional blight panic to neighboring granaries
        for n_cid, _ in self.world.get_neighbors(city.city_id):
            nc = self.world.get_city(n_cid)
            if nc.tier != SettlementTier.BORDER_GATE:
                nc.inventory[Commodity.GRAIN.value] = max(6.0, round(nc.inventory[Commodity.GRAIN.value] * 0.45, 1))
                nc.register_crisis("FAMINE", commodities=[Commodity.GRAIN.value, Commodity.FINE_FLOUR.value], until_day=day + 12)
                EconomyEngine.update_all_prices(nc)

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={
                "earthquake": "REGIONAL_BLIGHT",
                "production.Grain_delta": city.current_production[Commodity.GRAIN.value] - old_prod,
            },
            truth_summary="ECONOMIC EARTHQUAKE (Regional Blight): A foul black ergot blight swept Oakhaven's wheat valley and spoiled neighboring granaries, opening severe regional grain shortages!",
            parent_event_id=None,
            discovered_by_player=False,
            actors_involved=["Oakhaven Agrarian Council"],
        )
        city.set_cause("production.Grain", evt.event_id)
        city.set_cause("inventory.Grain", evt.event_id)
        return evt

    def _execute_river_flood(self, engine: DominoEngine, day: int) -> CausalEvent:
        city = self.world.get_city("oakhaven")
        road = self.world.get_road("road_oakhaven_kraghold")
        timber_lost = round(city.inventory[Commodity.TIMBER.value] * 0.65, 1)
        city.inventory[Commodity.TIMBER.value] = max(4.0, round(city.inventory[Commodity.TIMBER.value] - timber_lost, 1))
        city.current_production[Commodity.TIMBER.value] = max(2.0, round(city.current_production[Commodity.TIMBER.value] * 0.35, 1))
        road.road_quality = max(0.15, round(road.road_quality - 0.30, 2))
        road.danger_level = min(0.85, round(road.danger_level + 0.20, 2))
        city.register_crisis("FLOOD_DISRUPTION", commodities=[Commodity.TIMBER.value, Commodity.GRAIN.value], until_day=day + 14)

        # Great Flood washes out a deep river bridge!
        bridge_washed_name = ""
        for r in self.world.roads.values():
            if r.crossing_type == CrossingType.DEEP_RIVER and r.bridge_status == BridgeStatus.INTACT_BRIDGE:
                r.bridge_status = BridgeStatus.DESTROYED
                r.days_destroyed = 1
                bridge_washed_name = f" The great flood tore down the river bridge on {r.name}, severing direct wagon trade!"
                for ep_cid in (r.city_a, r.city_b):
                    ep = self.world.get_city(ep_cid)
                    if ep.tier != SettlementTier.BORDER_GATE:
                        ep.is_river_severed = True
                        ep.register_crisis("SEVERED_BRIDGE", commodities=list(RAW_COMMODITIES), until_day=day + 12)
                        EconomyEngine.update_all_prices(ep)
                break

        EconomyEngine.update_all_prices(city)

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={
                "earthquake": "GREAT_FLOOD",
                "inventory.Timber_washed_away": timber_lost,
                "production.Timber_delta": -5.0,
                "road_quality_delta": -0.30,
                "road_danger_delta": 0.20,
            },
            truth_summary=f"ECONOMIC EARTHQUAKE (Great Flood): Torrential rains caused the King's River to crest violently, sweeping away {timber_lost:.0f} lumber logs.{bridge_washed_name}",
            parent_event_id=None,
            discovered_by_player=False,
            actors_involved=["Oakhaven Lumber Guild", "River Wardens"],
        )
        city.set_cause("inventory.Timber", evt.event_id)
        city.set_cause("production.Timber", evt.event_id)
        road.set_cause("road_quality", evt.event_id)
        road.set_cause("danger_level", evt.event_id)
        return evt

    def _execute_clan_raid(self, engine: DominoEngine, day: int) -> CausalEvent:
        city = self.world.get_city("dunmere")
        road = self.world.get_road("road_oakhaven_dunmere")
        city.current_consumption[Commodity.WEAPONS.value] += 6.0
        city.current_consumption[Commodity.GRAIN.value] += 6.0
        city.inventory[Commodity.WEAPONS.value] = max(6.0, round(city.inventory[Commodity.WEAPONS.value] * 0.35, 1))
        city.wealth = max(0.0, city.wealth - 200.0)
        road.danger_level = min(0.90, round(road.danger_level + 0.35, 2))
        city.register_crisis("SIEGE_EMBARGO", commodities=[Commodity.WEAPONS.value, Commodity.GRAIN.value], until_day=day + 14)
        EconomyEngine.update_all_prices(city)

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={
                "earthquake": "BORDER_INCURSION",
                "consumption.Weapons_delta": 6.0,
                "consumption.Grain_delta": 6.0,
                "wealth_lost": 200.0,
                "road_danger_delta": 0.35,
            },
            truth_summary="ECONOMIC EARTHQUAKE (Northern Incursion): Hill clan raiders struck Dunmere's perimeter redoubts, forcing emergency arms and grain requisitioning!",
            parent_event_id=None,
            discovered_by_player=False,
            actors_involved=["Dunmere Cohort", "Northern Hill Clans"],
        )
        city.set_cause("consumption.Weapons", evt.event_id)
        city.set_cause("consumption.Grain", evt.event_id)
        city.set_cause("wealth", evt.event_id)
        road.set_cause("danger_level", evt.event_id)
        return evt

    def _execute_siege_mobilization(self, engine: DominoEngine, day: int) -> CausalEvent:
        city = self.world.get_city("dunmere")
        city.target_inventory[Commodity.WEAPONS.value] = 110.0
        city.current_consumption[Commodity.WEAPONS.value] = max(9.0, city.current_consumption[Commodity.WEAPONS.value] + 5.0)
        city.inventory[Commodity.WEAPONS.value] = max(8.0, round(city.inventory[Commodity.WEAPONS.value] * 0.40, 1))
        city.register_crisis("SIEGE_EMBARGO", commodities=[Commodity.WEAPONS.value, Commodity.IRON_ORE.value, Commodity.GRAIN.value], until_day=day + 14)
        EconomyEngine.update_all_prices(city)

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={
                "earthquake": "SIEGE_MOBILIZATION",
                "target_inventory.Weapons": 110.0,
                "consumption.Weapons_delta": 5.0,
                "mobilization_state": 1,
            },
            truth_summary="ECONOMIC EARTHQUAKE (Siege Mobilization): Dunmere's castellan declared war readiness across the frontier, emptying arsenals and driving emergency weapons prices skyward!",
            parent_event_id=None,
            discovered_by_player=False,
            actors_involved=["Dunmere Governor Sir Brand"],
        )
        city.set_cause("target_inventory.Weapons", evt.event_id)
        city.set_cause("consumption.Weapons", evt.event_id)
        city.set_cause("war_state", evt.event_id)
        return evt

    def _execute_spice_embargo(self, engine: DominoEngine, day: int) -> CausalEvent:
        city = self.world.get_city("vaelis")
        old_prod = city.current_production[Commodity.SALT_SPICE.value]
        city.current_production[Commodity.SALT_SPICE.value] = max(1.0, round(old_prod * 0.20, 1))
        city.inventory[Commodity.SALT_SPICE.value] = max(5.0, round(city.inventory[Commodity.SALT_SPICE.value] * 0.25, 1))
        city.register_crisis("TRADE_WAR", commodities=[Commodity.SALT_SPICE.value, Commodity.WEAPONS.value], until_day=day + 14)
        EconomyEngine.update_all_prices(city)

        # Ripple Guild Trade War spice/salt shock into connected hubs
        for n_cid, _ in self.world.get_neighbors(city.city_id):
            nc = self.world.get_city(n_cid)
            if nc.tier != SettlementTier.BORDER_GATE:
                nc.inventory[Commodity.SALT_SPICE.value] = max(4.0, round(nc.inventory[Commodity.SALT_SPICE.value] * 0.40, 1))
                nc.register_crisis("TRADE_WAR", commodities=[Commodity.SALT_SPICE.value], until_day=day + 12)
                EconomyEngine.update_all_prices(nc)

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={
                "earthquake": "GUILD_TRADE_WAR",
                "production.Salt_Spice_delta": city.current_production[Commodity.SALT_SPICE.value] - old_prod,
                "inventory.Salt_Spice_depleted": True,
            },
            truth_summary="ECONOMIC EARTHQUAKE (Guild Trade War): Rival maritime houses blockaded Vaelis's spice wharves, choking salt and spice imports across the realm!",
            parent_event_id=None,
            discovered_by_player=False,
            actors_involved=["Vaelis Maritime Guild", "Southern Syndicate"],
        )
        city.set_cause("production.Salt/Spice", evt.event_id)
        city.set_cause("inventory.Salt/Spice", evt.event_id)
        return evt

    def _execute_fleet_arrival(self, engine: DominoEngine, day: int) -> CausalEvent:
        city = self.world.get_city("vaelis")
        city.inventory[Commodity.SALT_SPICE.value] += 70.0
        city.wealth += 400.0
        EconomyEngine.update_all_prices(city)

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={
                "inventory.Salt_Spice_delta": 70.0,
                "wealth_delta": 400.0,
            },
            truth_summary="A gilded flotilla of deep-water galleasses made port at Vaelis, flooding docks with ocean salt, saffron, and exotic silks.",
            parent_event_id=None,
            discovered_by_player=False,
            actors_involved=["Vaelis Port Authority", "Silk Fleet Master"],
        )
        city.set_cause("inventory.Salt/Spice", evt.event_id)
        city.set_cause("wealth", evt.event_id)
        return evt

    def _execute_coinage_debasement(self, engine: DominoEngine, day: int) -> CausalEvent:
        eligible = [cid for cid, c in self.world.cities.items() if c.tier != SettlementTier.BORDER_GATE]
        target_cid = self.rng.choice(eligible or list(self.world.cities.keys()))
        city = self.world.get_city(target_cid)
        drained_wealth = round(city.wealth * 0.25, 1)
        city.wealth = max(50.0, city.wealth - drained_wealth)

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="ROOT_SHOCK",
            mechanical_delta={"civic_wealth_debased": drained_wealth},
            truth_summary=f"Royal mint-masters issued debased silver pennies in {city.name}, triggering civic inflation and draining treasury gold reserves.",
            parent_event_id=None,
            discovered_by_player=False,
            actors_involved=[f"{city.name} High Council", "Royal Mint"],
        )
        city.set_cause("wealth", evt.event_id)
        return evt

    # -------------------------------------------------------------------------
    # Modular Consequence Rules (The Dominoes)
    # -------------------------------------------------------------------------
    def _init_consequence_rules(self) -> List[ConsequenceRule]:
        return [
            ConsequenceRule(
                rule_id="RULE_INPUT_STARVATION",
                name="Industrial Input Starvation (Mine Props / Rations)",
                cooldown_days=6,
                evaluate_fn=self._eval_input_starvation,
            ),
            ConsequenceRule(
                rule_id="RULE_SMELTING_BOTTLENECK",
                name="Smelting Bottleneck & Forge Shutdown",
                cooldown_days=6,
                evaluate_fn=self._eval_smelting_bottleneck,
            ),
            ConsequenceRule(
                rule_id="RULE_MILITARY_TRUCE",
                name="Military Capitulation & Emergency Truce",
                cooldown_days=10,
                evaluate_fn=self._eval_military_truce,
            ),
            ConsequenceRule(
                rule_id="RULE_GARRISON_DEMOBILIZE",
                name="Garrison Demobilization & Mercenary Glut",
                cooldown_days=10,
                evaluate_fn=self._eval_garrison_demobilize,
            ),
            ConsequenceRule(
                rule_id="RULE_RIVAL_PANIC_DUMP",
                name="Rival Caravan Panic Liquidation",
                cooldown_days=4,
                evaluate_fn=self._eval_rival_panic_dump,
            ),
            ConsequenceRule(
                rule_id="RULE_BANDIT_BLOCKADE",
                name="Trade Route Abandonment & Brigand Blockade",
                cooldown_days=7,
                evaluate_fn=self._eval_bandit_blockade,
            ),
            ConsequenceRule(
                rule_id="RULE_BREAD_RIOTS",
                name="Famine & Civic Bread Riots",
                cooldown_days=7,
                evaluate_fn=self._eval_bread_riots,
            ),
            ConsequenceRule(
                rule_id="RULE_SALT_SPOILAGE",
                name="Salt Preservation & Food Spoilage Collapse",
                cooldown_days=6,
                evaluate_fn=self._eval_salt_spoilage,
            ),
            ConsequenceRule(
                rule_id="RULE_PUNITIVE_GATE_TOLL",
                name="Municipal Treasury Distress & Punitive Gate Toll Decree",
                cooldown_days=8,
                evaluate_fn=self._eval_punitive_gate_toll,
            ),
            ConsequenceRule(
                rule_id="RULE_EMERGENCY_FREE_PORT",
                name="Famine Scarcity & Emergency Free Port Decree",
                cooldown_days=8,
                evaluate_fn=self._eval_emergency_free_port,
            ),
            ConsequenceRule(
                rule_id="RULE_PONTAGE_EMBEZZLED",
                name="Municipal Fiscal Crisis & Pontage Embezzlement",
                cooldown_days=10,
                evaluate_fn=self._eval_pontage_embezzled,
            ),
            ConsequenceRule(
                rule_id="RULE_STORM_BRIDGE_COLLAPSE",
                name="Severe Storm & Neglected Bridge Collapse",
                cooldown_days=12,
                evaluate_fn=self._eval_storm_bridge_collapse,
            ),
            ConsequenceRule(
                rule_id="RULE_MUNICIPAL_BRIDGE_REPAIR",
                name="Municipal Bridge Reconstruction Project",
                cooldown_days=1,
                evaluate_fn=self._eval_municipal_bridge_repair,
            ),
            ConsequenceRule(
                rule_id="RULE_RIVAL_GUILD_BRIDGE_REPAIR",
                name="Rival Merchant Consortium Bridge Reconstruction",
                cooldown_days=10,
                evaluate_fn=self._eval_rival_guild_bridge_repair,
            ),
            ConsequenceRule(
                rule_id="RULE_GUILD_MARKET_CORNER",
                name="Specialty Scarcity & Cartel Market Corner",
                cooldown_days=8,
                evaluate_fn=self._eval_guild_market_corner,
            ),
            ConsequenceRule(
                rule_id="RULE_FAMINE_RELIEF",
                name="Famine Relieved by Grain Influx",
                cooldown_days=4,
                evaluate_fn=self._eval_famine_relief,
            ),
            ConsequenceRule(
                rule_id="RULE_FORGES_RELIT",
                name="Forges Relit & Mine Shafts Resupplied",
                cooldown_days=4,
                evaluate_fn=self._eval_forges_relit,
            ),
            ConsequenceRule(
                rule_id="RULE_VILLAGE_MONOPOLY_RESISTANCE",
                name="Debt-Bound Village Breaks Parent Town Monopoly",
                cooldown_days=1,
                evaluate_fn=self._eval_village_monopoly_resistance,
            ),
            ConsequenceRule(
                rule_id="RULE_FIXED_TREATY_INVALIDATION",
                name="Parent Town Shock Invalidates Village Fixed Treaty Pact",
                cooldown_days=5,
                evaluate_fn=self._eval_fixed_treaty_invalidation,
            ),
            ConsequenceRule(
                rule_id="RULE_BORDER_CONTRABAND_SHIFT",
                name="Wartime / Famine Dynamic Border Contraband Decree",
                cooldown_days=8,
                evaluate_fn=self._eval_border_contraband_shift,
            ),
        ]

    def _eval_input_starvation(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        city = self.world.get_city("kraghold")
        timber_stock = city.inventory[Commodity.TIMBER.value]
        grain_stock = city.inventory[Commodity.GRAIN.value]

        key = "kraghold_timber_starvation"
        if timber_stock < 12.0 or grain_stock < 8.0:
            self.condition_durations[key] = self.condition_durations.get(key, 0) + 1
        else:
            self.condition_durations[key] = 0
            return None

        # Check threshold duration (3+ consecutive days) and cooldown
        if self.condition_durations[key] >= 3:
            last_fired = self.rule_cooldowns.get("RULE_INPUT_STARVATION", -999)
            if day - last_fired < 6:
                return None

            # Determine triggering resource cause
            trigger_comm = Commodity.TIMBER.value if timber_stock < 12.0 else Commodity.GRAIN.value
            parent_id = city.get_cause(f"inventory.{trigger_comm}") or city.get_cause(f"consumption.{trigger_comm}")

            old_iron_prod = city.current_production[Commodity.IRON_ORE.value]
            old_weapon_prod = city.current_production[Commodity.WEAPONS.value]
            # Without shoring timbers or miner bread, subterranean ore extraction collapses
            city.current_production[Commodity.IRON_ORE.value] = max(1.0, round(old_iron_prod * 0.15, 1))
            city.current_production[Commodity.WEAPONS.value] = max(1.0, round(old_weapon_prod * 0.25, 1))
            city.inventory[Commodity.IRON_ORE.value] = max(1.0, round(city.inventory[Commodity.IRON_ORE.value] * 0.20, 1))
            city.register_crisis("MINE_COLLAPSE", commodities=[Commodity.IRON_ORE.value, Commodity.TIMBER.value, Commodity.WEAPONS.value], until_day=day + 12)
            EconomyEngine.update_all_prices(city)

            evt = self.ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="MINE_OUTPUT_HALVED",
                mechanical_delta={
                    "production.Iron_Ore_delta": city.current_production[Commodity.IRON_ORE.value] - old_iron_prod,
                    "production.Weapons_delta": city.current_production[Commodity.WEAPONS.value] - old_weapon_prod,
                    "trigger_commodity": trigger_comm,
                    "consecutive_starvation_days": self.condition_durations[key],
                },
                truth_summary=(
                    f"Starved of {trigger_comm.lower()} for timbering shafts and feeding subterranean work-crews, "
                    f"Kraghold's Deepdelve council halved mining quotas and banked smelting furnaces."
                ),
                parent_event_id=parent_id,
                discovered_by_player=False,
                actors_involved=["Kraghold Mining Council", "Deepdelve Shift Captains"],
            )
            city.set_cause("production.Iron Ore", evt.event_id)
            city.set_cause("inventory.Iron Ore", evt.event_id)
            city.set_cause("production.Weapons", evt.event_id)
            self.rule_cooldowns["RULE_INPUT_STARVATION"] = day
            return [evt]
        return None

    def _eval_smelting_bottleneck(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events: List[CausalEvent] = []
        for cid in ["kraghold", "dunmere"]:
            city = self.world.get_city(cid)
            iron_stock = city.inventory[Commodity.IRON_ORE.value]
            key = f"{cid}_iron_shortage"

            if iron_stock < 12.0 and city.current_production[Commodity.WEAPONS.value] > 0:
                self.condition_durations[key] = self.condition_durations.get(key, 0) + 1
            else:
                self.condition_durations[key] = 0
                continue

            if self.condition_durations[key] >= 2:
                last_fired = self.rule_cooldowns.get(f"RULE_SMELTING_BOTTLENECK_{cid}", -999)
                if day - last_fired < 6:
                    continue

                # Prioritize upstream production/mine collapse cause over routine inventory transactions
                parent_id = (
                    city.get_cause("production.Iron Ore")
                    or self.world.get_city("kraghold").get_cause("production.Iron Ore")
                    or city.get_cause("inventory.Iron Ore")
                )

                old_w_prod = city.current_production[Commodity.WEAPONS.value]
                city.current_production[Commodity.WEAPONS.value] = 0.0
                city.register_crisis("FORGE_SHUTDOWN", commodities=[Commodity.WEAPONS.value, Commodity.IRON_ORE.value], until_day=day + 12)
                EconomyEngine.update_all_prices(city)

                evt = self.ledger.record_event(
                    day=day,
                    location_id=city.city_id,
                    event_type="FORGE_SHUTDOWN",
                    mechanical_delta={
                        "production.Weapons_old": old_w_prod,
                        "production.Weapons_new": 0.0,
                        "Iron_Ore_stock": iron_stock,
                    },
                    truth_summary=(
                        f"Iron ore stocks in {city.name} were entirely depleted; armorers and blade-smiths were forced "
                        f"to extinguish forge hearths and cease arms production."
                    ),
                    parent_event_id=parent_id,
                    discovered_by_player=False,
                    actors_involved=[f"{city.name} Blacksmiths Guild"],
                )
                city.set_cause("production.Weapons", evt.event_id)
                self.rule_cooldowns[f"RULE_SMELTING_BOTTLENECK_{cid}"] = day
                events.append(evt)

        return events if events else None

    def _eval_military_truce(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        city = self.world.get_city("dunmere")
        w_stock = city.inventory[Commodity.WEAPONS.value]
        wealth = city.wealth

        key = "dunmere_military_crisis"
        if w_stock < 6.0 or wealth < 120.0:
            self.condition_durations[key] = self.condition_durations.get(key, 0) + 1
        else:
            self.condition_durations[key] = 0
            return None

        if self.condition_durations[key] >= 2:
            last_fired = self.rule_cooldowns.get("RULE_MILITARY_TRUCE", -999)
            if day - last_fired < 10:
                return None

            parent_id = (
                city.get_cause("production.Weapons")
                or self.world.get_city("kraghold").get_cause("production.Weapons")
                or city.get_cause("inventory.Weapons")
                or city.get_cause("consumption.Weapons")
                or city.get_cause("wealth")
            )

            evt = self.ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="EMERGENCY_TRUCE_SIGNED",
                mechanical_delta={
                    "Weapons_stock": w_stock,
                    "citadel_wealth": wealth,
                    "hostility_index": -0.85,
                },
                truth_summary=(
                    f"Exhausted of arms and treasury coin to sustain the northern march, Dunmere's military governor "
                    f"signed a formal emergency armistice with border clans."
                ),
                parent_event_id=parent_id,
                discovered_by_player=False,
                actors_involved=["Dunmere Governor Sir Brand", "Clan Chieftain Vorn"],
            )
            city.set_cause("war_state", evt.event_id)
            city.set_cause("hostility", evt.event_id)
            self.rule_cooldowns["RULE_MILITARY_TRUCE"] = day
            return [evt]
        return None

    def _eval_garrison_demobilize(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        city = self.world.get_city("dunmere")
        truce_cause = city.get_cause("hostility") or city.get_cause("war_state")

        # Triggers after truce signed if target inventory is still high
        if truce_cause and city.target_inventory[Commodity.WEAPONS.value] > 40.0:
            last_fired = self.rule_cooldowns.get("RULE_GARRISON_DEMOBILIZE", -999)
            if day - last_fired < 10:
                return None

            city.target_inventory[Commodity.WEAPONS.value] = 25.0
            city.current_consumption[Commodity.WEAPONS.value] = 1.0
            EconomyEngine.update_all_prices(city)

            evt = self.ledger.record_event(
                day=day,
                location_id=city.city_id,
                event_type="GARRISON_DEMOBILIZED",
                mechanical_delta={
                    "target_inventory.Weapons": 25.0,
                    "consumption.Weapons": 1.0,
                    "mercenaries_demobilized": 180,
                },
                truth_summary=(
                    "Following ratification of the armistice, Dunmere stood down 180 frontier sellswords, "
                    "slashing garrison weapons demand by 85% and flooding tavern taprooms with cheap retainers."
                ),
                parent_event_id=truce_cause,
                discovered_by_player=False,
                actors_involved=["Dunmere Quartermaster", "Frontier Sellswords"],
            )
            city.set_cause("target_inventory.Weapons", evt.event_id)
            city.set_cause("consumption.Weapons", evt.event_id)
            self.rule_cooldowns["RULE_GARRISON_DEMOBILIZE"] = day
            return [evt]
        return None

    def _eval_rival_panic_dump(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events: List[CausalEvent] = []
        for caravan in self.caravans:
            if caravan.state != "IN_CITY" or not caravan.current_city:
                continue

            city = self.world.get_city(caravan.current_city)
            for comm in Commodity:
                c_name = comm.value
                qty = caravan.cargo.get(c_name, 0.0)
                if qty >= 10.0:
                    current_p = city.current_prices[c_name]
                    base_p = city.base_prices[c_name]
                    # If local price crashed 35% below base price
                    if current_p < base_p * 0.65:
                        last_fired = self.rule_cooldowns.get(f"RULE_RIVAL_PANIC_DUMP_{caravan.caravan_id}", -999)
                        if day - last_fired < 4:
                            continue

                        parent_id = (
                            city.get_cause(f"target_inventory.{c_name}")
                            or city.get_cause(f"inventory.{c_name}")
                            or city.get_cause(f"price.{c_name}")
                        )

                        # Panic dump at 50% discount
                        dump_val = round(qty * current_p * 0.50, 2)
                        caravan.cargo[c_name] = 0.0
                        caravan.gold += dump_val
                        city.inventory[c_name] = round(city.inventory[c_name] + qty, 1)
                        old_p = current_p
                        new_p = EconomyEngine.calculate_price(city, c_name)
                        city.current_prices[c_name] = new_p

                        pct_drop = round((old_p - new_p) / max(0.01, old_p), 3)

                        evt = self.ledger.record_event(
                            day=day,
                            location_id=city.city_id,
                            event_type="RIVAL_PANIC_DUMP",
                            mechanical_delta={
                                "dumped_commodity": c_name,
                                "dumped_quantity": qty,
                                "price_old": old_p,
                                "price_new": new_p,
                                "price_pct_drop": pct_drop,
                                "caravan": caravan.name,
                            },
                            truth_summary=(
                                f"Fearing ruinous total depreciation, {caravan.name} dumped {qty:.0f} units of {c_name} "
                                f"onto {city.name}'s square, driving market prices down by {pct_drop * 100:.1f}%."
                            ),
                            parent_event_id=parent_id,
                            discovered_by_player=False,
                            actors_involved=[caravan.name, city.name],
                        )
                        city.set_cause(f"inventory.{c_name}", evt.event_id)
                        city.set_cause(f"price.{c_name}", evt.event_id)
                        caravan.set_cause(f"cargo.{c_name}", evt.event_id)
                        self.rule_cooldowns[f"RULE_RIVAL_PANIC_DUMP_{caravan.caravan_id}"] = day
                        events.append(evt)

        return events if events else None

    def _eval_bandit_blockade(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events: List[CausalEvent] = []
        for road_id, road in self.world.roads.items():
            key = f"{road_id}_abandonment"
            if road.traversals_this_month <= 1 and road.road_quality < 0.40:
                self.condition_durations[key] = self.condition_durations.get(key, 0) + 1
            else:
                self.condition_durations[key] = 0
                continue

            if self.condition_durations[key] >= 4:
                last_fired = self.rule_cooldowns.get(f"RULE_BANDIT_BLOCKADE_{road_id}", -999)
                if day - last_fired < 7:
                    continue

                parent_id = road.get_cause("road_quality") or road.get_cause("danger_level")

                old_danger = road.danger_level
                road.danger_level = min(0.95, round(road.danger_level + 0.35, 2))

                evt = self.ledger.record_event(
                    day=day,
                    location_id=road_id,
                    event_type="BANDIT_BLOCKADE_FORMED",
                    mechanical_delta={
                        "road_danger_old": old_danger,
                        "road_danger_new": road.danger_level,
                        "traversals_this_month": road.traversals_this_month,
                    },
                    truth_summary=(
                        f"Deserted by patrolled caravans and wrecked by erosion, {road.name} was seized by highway brigands, "
                        f"establishing fortified toll-points and spiking ambush hazard."
                    ),
                    parent_event_id=parent_id,
                    discovered_by_player=False,
                    actors_involved=["Highway Brigands", road.name],
                )
                road.set_cause("danger_level", evt.event_id)
                self.rule_cooldowns[f"RULE_BANDIT_BLOCKADE_{road_id}"] = day
                events.append(evt)

        return events if events else None

    def _eval_bread_riots(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events: List[CausalEvent] = []
        for cid, city in self.world.cities.items():
            if city.tier == SettlementTier.BORDER_GATE:
                continue
            grain_stock = city.inventory[Commodity.GRAIN.value]
            key = f"{cid}_grain_famine"

            if grain_stock < 8.0:
                self.condition_durations[key] = self.condition_durations.get(key, 0) + 1
            else:
                self.condition_durations[key] = 0
                continue

            if self.condition_durations[key] >= 4:
                last_fired = self.rule_cooldowns.get(f"RULE_BREAD_RIOTS_{cid}", -999)
                if day - last_fired < 7:
                    continue

                parent_id = city.get_cause("inventory.Grain") or city.get_cause("production.Grain")

                drained_wealth = min(city.wealth, 150.0)
                city.wealth = max(0.0, city.wealth - drained_wealth)
                city.register_crisis("FAMINE", commodities=[Commodity.GRAIN.value, Commodity.FINE_FLOUR.value], until_day=day + 10)
                EconomyEngine.update_all_prices(city)

                # Increase danger on roads leading into this city
                for r_id, road in self.world.roads.items():
                    if road.city_a == cid or road.city_b == cid:
                        road.danger_level = min(0.95, round(road.danger_level + 0.15, 2))

                evt = self.ledger.record_event(
                    day=day,
                    location_id=city.city_id,
                    event_type="BREAD_RIOTS_AND_BOUNTY",
                    mechanical_delta={
                        "civic_wealth_lost": drained_wealth,
                        "grain_stock": grain_stock,
                        "consecutive_famine_days": self.condition_durations[key],
                    },
                    truth_summary=(
                        f"Famished mobs in {city.name} ransacked municipal storehouses over flour shortages; magistrates "
                        f"dispatched emergency coin bounties for incoming grain caravans."
                    ),
                    parent_event_id=parent_id,
                    discovered_by_player=False,
                    actors_involved=[f"{city.name} Commoners", f"{city.name} Magistrates"],
                )
                city.set_cause("wealth", evt.event_id)
                self.rule_cooldowns[f"RULE_BREAD_RIOTS_{cid}"] = day
                events.append(evt)

        return events if events else None

    def _eval_salt_spoilage(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events: List[CausalEvent] = []
        for cid in ["oakhaven", "dunmere", "vaelis"]:
            city = self.world.get_city(cid)
            salt_stock = city.inventory[Commodity.SALT_SPICE.value]
            key = f"{cid}_salt_starvation"

            if salt_stock < 4.0:
                self.condition_durations[key] = self.condition_durations.get(key, 0) + 1
            else:
                self.condition_durations[key] = 0
                continue

            if self.condition_durations[key] >= 3:
                last_fired = self.rule_cooldowns.get(f"RULE_SALT_SPOILAGE_{cid}", -999)
                if day - last_fired < 6:
                    continue

                parent_id = city.get_cause("inventory.Salt/Spice") or city.get_cause("production.Salt/Spice")

                lost_grain = min(15.0, city.inventory[Commodity.GRAIN.value])
                city.inventory[Commodity.GRAIN.value] = max(0.0, city.inventory[Commodity.GRAIN.value] - lost_grain)
                city.current_consumption[Commodity.GRAIN.value] += 1.5
                EconomyEngine.update_all_prices(city)

                evt = self.ledger.record_event(
                    day=day,
                    location_id=city.city_id,
                    event_type="FOOD_PRESERVATION_COLLAPSE",
                    mechanical_delta={
                        "grain_spoiled": lost_grain,
                        "consumption_grain_increase": 1.5,
                        "salt_stock": salt_stock,
                    },
                    truth_summary=(
                        f"Lacking curing salt for brine casks, meat and fish stocks in {city.name} spoiled in storage, "
                        f"destroying {lost_grain:.0f} units of rations and tightening grain demand."
                    ),
                    parent_event_id=parent_id,
                    discovered_by_player=False,
                    actors_involved=[f"{city.name} Victualers"],
                )
                city.set_cause("inventory.Grain", evt.event_id)
                self.rule_cooldowns[f"RULE_SALT_SPOILAGE_{cid}"] = day
                events.append(evt)

        return events if events else None

    def _eval_punitive_gate_toll(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events = []
        for city in self.world.cities.values():
            if city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
                if city.wealth < 200.0 and city.punitive_tolls_until < day:
                    city.punitive_tolls_until = day + 7
                    city.customs_posture = CustomsPosture.CRACKDOWN
                    cause_id = city.get_cause("wealth")
                    evt = self.ledger.record_event(
                        day=day,
                        location_id=city.city_id,
                        event_type="PUNITIVE_GATE_TOLL_DECREE",
                        mechanical_delta={"punitive_multiplier": 2.0, "duration_days": 7, "posture": CustomsPosture.CRACKDOWN.value},
                        truth_summary=f"Drained municipal treasury in {city.name} ({city.wealth:.1f}g) prompted city bailiffs to issue a PUNITIVE_GATE_TOLL_DECREE, doubling octroi duties and initiating a CRACKDOWN on gate manifests for 7 days.",
                        parent_event_id=cause_id,
                        discovered_by_player=False,
                        actors_involved=[f"{city.name} Town Bailiff"],
                    )
                    city.set_cause("customs_posture", evt.event_id)
                    events.append(evt)
        return events if events else None

    def _eval_emergency_free_port(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events = []
        for city in self.world.cities.values():
            if city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
                grain_inv = city.inventory.get(Commodity.GRAIN.value, 50.0)
                if grain_inv < 20.0 and city.free_port_until < day:
                    city.free_port_until = day + 10
                    cause_id = city.get_cause("inventory.Grain")
                    evt = self.ledger.record_event(
                        day=day,
                        location_id=city.city_id,
                        event_type="EMERGENCY_FREE_PORT_DECREE",
                        mechanical_delta={"grain_tariff_exemption": True, "duration_days": 10},
                        truth_summary=f"Severe bread shortage in {city.name} ({grain_inv:.1f} units Grain) forced the municipal council to declare an EMERGENCY_FREE_PORT_DECREE, lifting all gate tariffs on incoming food for 10 days.",
                        parent_event_id=cause_id,
                        discovered_by_player=False,
                        actors_involved=[f"{city.name} High Council"],
                    )
                    city.set_cause("free_port", evt.event_id)
                    events.append(evt)
        return events if events else None

    def _eval_pontage_embezzled(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events = []
        for road in self.world.roads.values():
            if road.crossing_type != CrossingType.NONE and road.bridge_status == BridgeStatus.INTACT_BRIDGE:
                if road.pontage_status == PontageStatus.HONEST_MAINTENANCE:
                    city_a = self.world.get_city(road.city_a)
                    city_b = self.world.get_city(road.city_b)
                    distressed_city = None
                    if city_a.wealth < 200.0 or city_a.has_civic_trait(CivicTrait.CORRUPT_CUSTOMS) or city_a.punitive_tolls_until >= day:
                        distressed_city = city_a
                    elif city_b.wealth < 200.0 or city_b.has_civic_trait(CivicTrait.CORRUPT_CUSTOMS) or city_b.punitive_tolls_until >= day:
                        distressed_city = city_b

                    if distressed_city:
                        road.pontage_status = PontageStatus.EMBEZZLED
                        cause_id = distressed_city.get_cause("wealth") or distressed_city.get_cause("customs_posture")
                        evt = self.ledger.record_event(
                            day=day,
                            location_id=distressed_city.city_id,
                            event_type="PONTAGE_EMBEZZLED_BY_LORD",
                            mechanical_delta={
                                "road_id": road.road_id,
                                "old_pontage_status": "HONEST_MAINTENANCE",
                                "new_pontage_status": "EMBEZZLED",
                                "toll_hike": 1.5,
                            },
                            truth_summary=(
                                f"Faced with an empty municipal treasury, the lord of {distressed_city.name} seized control "
                                f"of pontage tolls on {road.crossing_river_name or 'the river crossing'}, hiking rates by 50% "
                                f"and diverting maintenance coffers directly into private accounts."
                            ),
                            parent_event_id=cause_id,
                            discovered_by_player=False,
                            actors_involved=[f"{distressed_city.name} Bailiff", "Toll Collectors"],
                        )
                        road.set_cause("pontage_status", evt.event_id)
                        events.append(evt)
        return events if events else None

    def _eval_storm_bridge_collapse(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events = []
        for road in self.world.roads.values():
            if road.crossing_type == CrossingType.DEEP_RIVER and road.bridge_status == BridgeStatus.INTACT_BRIDGE:
                # Bridge collapses if road quality is decayed (< 0.35) and unmaintained or after floods
                flood_shock = any(
                    e.event_type == "ROOT_SHOCK" and "flood" in e.truth_summary.lower() and (day - e.day <= 5)
                    for e in self.ledger.get_all_events()
                )
                decayed = road.road_quality < 0.35 and (road.pontage_status == PontageStatus.EMBEZZLED or road.maintenance_fund < 10.0)

                if decayed or (flood_shock and road.road_quality < 0.50):
                    road.bridge_status = BridgeStatus.DESTROYED
                    road.days_destroyed = 0
                    cause_id = road.get_cause("quality") or road.get_cause("pontage_status")
                    evt = self.ledger.record_event(
                        day=day,
                        location_id=road.city_a,
                        event_type="BRIDGE_COLLAPSED_IN_STORM",
                        mechanical_delta={
                            "road_id": road.road_id,
                            "bridge_status": BridgeStatus.DESTROYED.value,
                            "crossing_river": road.crossing_river_name,
                        },
                        truth_summary=(
                            f"Swollen river torrents and rotted timber pilings caused {road.crossing_river_name or 'the great river bridge'} "
                            f"on {road.road_id} to collapse into the churning waters, severing wagon transit."
                        ),
                        parent_event_id=cause_id,
                        discovered_by_player=False,
                        actors_involved=["Wayside Teamsters"],
                    )
                    road.set_cause("bridge_status", evt.event_id)
                    events.append(evt)
        return events if events else None

    def _eval_municipal_bridge_repair(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events = []
        for road in self.world.roads.values():
            if road.crossing_type != CrossingType.NONE:
                # 1. Advance active repair project
                if road.repair_days_remaining > 0:
                    road.repair_days_remaining -= 1
                    if road.repair_days_remaining == 0:
                        road.bridge_status = BridgeStatus.INTACT_BRIDGE
                        road.road_quality = max(0.70, road.road_quality)
                        road.days_destroyed = 0
                        road.pontage_status = PontageStatus.HONEST_MAINTENANCE
                        road.maintenance_fund = 40.0
                        investor_name = road.repair_investor or "Municipal Council"
                        road.repair_investor = None

                        evt = self.ledger.record_event(
                            day=day,
                            location_id=road.city_a,
                            event_type="MUNICIPAL_BRIDGE_REBUILT",
                            mechanical_delta={
                                "road_id": road.road_id,
                                "bridge_status": BridgeStatus.INTACT_BRIDGE.value,
                                "road_quality": road.road_quality,
                            },
                            truth_summary=(
                                f"Master stonemasons and carpenters sponsored by {investor_name} completed the reconstruction of "
                                f"{road.crossing_river_name or 'the river bridge'} on {road.road_id}, reopening safe passage."
                            ),
                            parent_event_id=road.get_cause("bridge_status"),
                            discovered_by_player=False,
                            actors_involved=[investor_name, "Master Bridge-Wrights"],
                        )
                        road.set_cause("bridge_status", evt.event_id)
                        events.append(evt)
                # 2. Check if a destroyed bridge can begin municipal repair
                elif road.bridge_status == BridgeStatus.DESTROYED:
                    city_a = self.world.get_city(road.city_a)
                    city_b = self.world.get_city(road.city_b)
                    qualifying_city = None
                    if city_a.wealth >= 300.0 and city_a.inventory.get(Commodity.TIMBER.value, 0.0) >= 15.0:
                        qualifying_city = city_a
                    elif city_b.wealth >= 300.0 and city_b.inventory.get(Commodity.TIMBER.value, 0.0) >= 15.0:
                        qualifying_city = city_b

                    if qualifying_city:
                        qualifying_city.wealth -= 300.0
                        qualifying_city.inventory[Commodity.TIMBER.value] -= 15.0
                        EconomyEngine.update_all_prices(qualifying_city)
                        road.repair_days_remaining = 4
                        road.repair_investor = qualifying_city.name
                        cause_id = road.get_cause("bridge_status") or qualifying_city.get_cause("wealth")

                        evt = self.ledger.record_event(
                            day=day,
                            location_id=qualifying_city.city_id,
                            event_type="MUNICIPAL_BRIDGE_PROJECT_BEGUN",
                            mechanical_delta={
                                "road_id": road.road_id,
                                "sponsor": qualifying_city.name,
                                "cost_gold": 300.0,
                                "cost_timber": 15.0,
                                "days_duration": 4,
                            },
                            truth_summary=(
                                f"{qualifying_city.name} council allocated 300g and 15 timbers to commission bridge-wrights "
                                f"to rebuild the fallen span over {road.crossing_river_name or 'the river'}."
                            ),
                            parent_event_id=cause_id,
                            discovered_by_player=False,
                            actors_involved=[f"{qualifying_city.name} High Council", "Bridge-Wrights Guild"],
                        )
                        road.set_cause("bridge_status", evt.event_id)
                        events.append(evt)
                    else:
                        # Check if stalled due to timber shortage
                        timber_stalled_city = None
                        if city_a.wealth >= 250.0 and city_a.inventory.get(Commodity.TIMBER.value, 0.0) < 15.0:
                            timber_stalled_city = city_a
                        elif city_b.wealth >= 250.0 and city_b.inventory.get(Commodity.TIMBER.value, 0.0) < 15.0:
                            timber_stalled_city = city_b

                        if timber_stalled_city:
                            cooldown_key = f"TIMBER_STALLED_{road.road_id}"
                            if day - self.rule_cooldowns.get(cooldown_key, -999) >= 6:
                                self.rule_cooldowns[cooldown_key] = day
                                # Spike timber demand
                                timber_stalled_city.current_consumption[Commodity.TIMBER.value] = (
                                    timber_stalled_city.current_consumption.get(Commodity.TIMBER.value, 8.0) + 3.0
                                )
                                EconomyEngine.update_all_prices(timber_stalled_city)
                                evt = self.ledger.record_event(
                                    day=day,
                                    location_id=timber_stalled_city.city_id,
                                    event_type="BRIDGE_REPAIR_STALLED_NO_TIMBER",
                                    mechanical_delta={
                                        "road_id": road.road_id,
                                        "timber_stock": timber_stalled_city.inventory.get(Commodity.TIMBER.value, 0.0),
                                        "timber_price": timber_stalled_city.current_prices.get(Commodity.TIMBER.value, 10.0),
                                    },
                                    truth_summary=(
                                        f"Bridge reconstruction on {road.road_id} stalled indefinitely as {timber_stalled_city.name} "
                                        f"completely exhausted its timber yards, driving timber purchase prices to soaring heights."
                                    ),
                                    parent_event_id=road.get_cause("bridge_status"),
                                    discovered_by_player=False,
                                    actors_involved=[f"{timber_stalled_city.name} High Council"],
                                )
                                timber_stalled_city.set_cause("production.Timber", evt.event_id)
                                events.append(evt)

        return events if events else None

    def _eval_rival_guild_bridge_repair(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events = []
        for road in self.world.roads.values():
            if road.crossing_type != CrossingType.NONE and road.bridge_status == BridgeStatus.DESTROYED:
                if road.days_destroyed >= 10 and road.repair_days_remaining == 0:
                    road.bridge_status = BridgeStatus.INTACT_BRIDGE
                    road.road_quality = max(0.60, road.road_quality)
                    road.days_destroyed = 0
                    road.pontage_status = PontageStatus.HONEST_MAINTENANCE
                    road.maintenance_fund = 50.0

                    cause_id = road.get_cause("bridge_status")
                    evt = self.ledger.record_event(
                        day=day,
                        location_id=road.city_a,
                        event_type="RIVAL_GUILD_REBUILT_BRIDGE",
                        mechanical_delta={
                            "road_id": road.road_id,
                            "bridge_status": BridgeStatus.INTACT_BRIDGE.value,
                            "days_destroyed": road.days_destroyed,
                        },
                        truth_summary=(
                            f"Frustrated by municipal paralysis after 10 days of severed trade, a consortium of rival merchant "
                            f"guilds financed private timber trestles over {road.crossing_river_name or 'the river crossing'}, "
                            f"reopening the route."
                        ),
                        parent_event_id=cause_id,
                        discovered_by_player=False,
                        actors_involved=["Iron Spire Merchant Consortium"],
                    )
                    road.set_cause("bridge_status", evt.event_id)
                    events.append(evt)
        return events if events else None

    def _eval_guild_market_corner(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        if not hasattr(self.world, "guilds") or not self.world.guilds:
            return None

        events: List[CausalEvent] = []
        for guild in self.world.guilds.values():
            if guild.cartel_embargo_until >= day:
                continue

            comm = guild.specialty_commodity
            candidate_cities = [guild.headquarters_city_id] + list(guild.branch_city_ids)
            for cid in candidate_cities:
                city = self.world.get_city(cid)
                if not city:
                    continue

                inv = city.inventory.get(comm, 0.0)
                target = city.target_inventory.get(comm, 100.0)

                # Scarcity threshold: inventory falls below 35% of target
                if inv < (0.35 * target):
                    key = f"scarcity_{guild.guild_id}_{cid}_{comm}"
                    self.condition_durations[key] = self.condition_durations.get(key, 0) + 1

                    if self.condition_durations[key] >= 2:
                        guild.cartel_embargo_until = day + 10
                        guild.embargoed_city_id = city.city_id
                        self.condition_durations[key] = 0

                        parent_cause = (
                            city.get_cause(f"inventory.{comm}")
                            or city.get_cause(f"production.{comm}")
                            or city.get_cause("wealth")
                        )
                        if parent_cause and parent_cause not in self.ledger.events:
                            parent_cause = None

                        evt = self.ledger.record_event(
                            day=day,
                            parent_event_id=parent_cause,
                            location_id=city.city_id,
                            event_type="GUILD_MARKET_CORNER",
                            mechanical_delta={
                                "guild_id": guild.guild_id,
                                "commodity": comm,
                                "embargo_duration_days": 10,
                                "cartel_surcharge": 0.25,
                                "city_id": city.city_id,
                            },
                            truth_summary=(
                                f"CARTEL CORNER: Acute scarcity of {comm} in {city.name} prompted {guild.name} "
                                f"to corner the market and impose a 10-day Outsider Embargo (+25% surcharge on non-members)."
                            ),
                            discovered_by_player=False,
                            actors_involved=[guild.name, f"{city.name} Factors"],
                        )
                        city.set_cause(f"cartel.{comm}", evt.event_id)
                        events.append(evt)
                        break
        return events if events else None

    def _eval_famine_relief(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events: List[CausalEvent] = []
        for city in self.world.cities.values():
            grain_stock = city.inventory.get(Commodity.GRAIN.value, 0.0)
            was_in_distress = (
                city.consecutive_famine_days > 0
                or getattr(city, "famine_stress_days", 0) > 0
                or city.tier == SettlementTier.ABANDONED_RUIN
            )
            if grain_stock >= 20.0 and was_in_distress:
                last_fired = self.rule_cooldowns.get(f"RULE_FAMINE_RELIEF_{city.city_id}", -999)
                if day - last_fired < 4:
                    continue
                evt = self._trigger_famine_relief(city, day, actor_name="Relief Caravans", qty_delivered=grain_stock)
                events.append(evt)
        return events if events else None

    def _trigger_famine_relief(
        self, city: City, day: int, actor_name: str = "Merchant Caravan", qty_delivered: float = 0.0
    ) -> CausalEvent:
        city.consecutive_famine_days = 0
        city.famine_stress_days = 0
        city.prosperity = min(100.0, round(city.prosperity + 25.0, 1))

        parent_id = city.get_cause("inventory.Grain") or city.get_cause("population")
        if parent_id and parent_id not in self.ledger.events:
            parent_id = None

        revived = False
        old_tier_val = city.tier.value if isinstance(city.tier, SettlementTier) else str(city.tier)
        if city.tier == SettlementTier.ABANDONED_RUIN:
            revived = True
            city.tier = SettlementTier.OUTPOST
            city.population = max(150, city.population)
            # Restore baseline outpost production & consumption
            for c_k in city.base_production:
                city.current_production[c_k] = max(0.5, round(city.base_production[c_k] * 0.5, 1))
            for c_k in city.base_consumption:
                city.current_consumption[c_k] = max(0.5, round(city.base_consumption[c_k] * 0.5, 1))
            for r in self.world.get_roads_from(city.city_id):
                r.danger_level = max(0.15, round(r.danger_level - 0.20, 2))

        city.clear_crisis("FAMINE")
        city.clear_crisis("CROP_BLIGHT")
        EconomyEngine.update_all_prices(city)

        truth_msg = (
            f"FAMINE RELIEF: Substantial grain shipments ({qty_delivered:.1f} units) delivered by {actor_name} "
            f"to {city.name} ended the deadly food shortage, filling grain bins and restoring public order."
        )
        if revived:
            truth_msg = (
                f"RUINS REVIVED: Life-saving grain caravans ({qty_delivered:.1f} units) led by {actor_name} "
                f"arrived at the abandoned ruins of {city.name}! Pioneer families have returned, relighting the hearths "
                f"and reclaiming the settlement as an active Outpost."
            )

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="FAMINE_RELIEVED_BY_MERCHANT",
            mechanical_delta={
                "city_id": city.city_id,
                "grain_stock": city.inventory.get(Commodity.GRAIN.value, 0.0),
                "famine_days_reset": 0,
                "famine_stress_days_reset": 0,
                "prosperity_bonus": 25.0,
                "revived_from_ruins": revived,
                "new_tier": city.tier.value,
                "actor": actor_name,
            },
            truth_summary=truth_msg,
            parent_event_id=parent_id,
            discovered_by_player=True,
            actors_involved=[city.name, actor_name],
        )

        city.set_cause("inventory.Grain", evt.event_id)
        city.set_cause("prosperity", evt.event_id)
        if revived:
            city.set_cause("tier", evt.event_id)

        self.rule_cooldowns[f"RULE_FAMINE_RELIEF_{city.city_id}"] = day
        return evt

    def _eval_forges_relit(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events: List[CausalEvent] = []
        for city in self.world.cities.values():
            needs_iron_restart = (
                city.current_production.get(Commodity.IRON_ORE.value, 0.0) < city.base_production.get(Commodity.IRON_ORE.value, 0.0)
                and city.inventory.get(Commodity.TIMBER.value, 0.0) >= 15.0
                and city.inventory.get(Commodity.GRAIN.value, 0.0) >= 15.0
            )
            needs_weapon_restart = (
                city.current_production.get(Commodity.WEAPONS.value, 0.0) < city.base_production.get(Commodity.WEAPONS.value, 0.0)
                and city.inventory.get(Commodity.IRON_ORE.value, 0.0) >= 15.0
            )

            if needs_iron_restart or needs_weapon_restart:
                last_fired = self.rule_cooldowns.get(f"RULE_FORGES_RELIT_{city.city_id}", -999)
                if day - last_fired < 4:
                    continue
                evt = self._trigger_forges_relit(city, day, actor_name="Supply Caravans")
                events.append(evt)
        return events if events else None

    def _trigger_forges_relit(
        self, city: City, day: int, actor_name: str = "Merchant Caravan", qty_delivered: float = 0.0
    ) -> CausalEvent:
        restored_iron = False
        restored_weapons = False

        if (
            city.current_production.get(Commodity.IRON_ORE.value, 0.0) < city.base_production.get(Commodity.IRON_ORE.value, 0.0)
            and city.inventory.get(Commodity.TIMBER.value, 0.0) >= 15.0
            and city.inventory.get(Commodity.GRAIN.value, 0.0) >= 15.0
        ):
            city.current_production[Commodity.IRON_ORE.value] = city.base_production[Commodity.IRON_ORE.value]
            restored_iron = True

        if (
            city.current_production.get(Commodity.WEAPONS.value, 0.0) < city.base_production.get(Commodity.WEAPONS.value, 0.0)
            and city.inventory.get(Commodity.IRON_ORE.value, 0.0) >= 15.0
        ):
            city.current_production[Commodity.WEAPONS.value] = city.base_production[Commodity.WEAPONS.value]
            restored_weapons = True

        if restored_iron:
            city.clear_crisis("MINE_COLLAPSE")
        if restored_weapons:
            city.clear_crisis("FORGE_SHUTDOWN")
        EconomyEngine.update_all_prices(city)

        parent_id = (
            city.get_cause("production.Iron Ore")
            or city.get_cause("production.Weapons")
            or city.get_cause("inventory.Timber")
            or city.get_cause("inventory.Iron Ore")
        )
        if parent_id and parent_id not in self.ledger.events:
            parent_id = None

        truth_msg = (
            f"FORGES RELIT: Critical industrial deliveries by {actor_name} resupplied {city.name}. "
            f"Colliers stoked the great blast furnaces and smiths resumed forging steel weapons."
        )

        evt = self.ledger.record_event(
            day=day,
            location_id=city.city_id,
            event_type="FORGES_RELIT_BY_SUPPLY",
            mechanical_delta={
                "city_id": city.city_id,
                "restored_iron_production": restored_iron,
                "restored_weapons_production": restored_weapons,
                "actor": actor_name,
            },
            truth_summary=truth_msg,
            parent_event_id=parent_id,
            discovered_by_player=True,
            actors_involved=[city.name, actor_name, f"{city.name} Guild of Smiths"],
        )

        if restored_iron:
            city.set_cause("production.Iron Ore", evt.event_id)
        if restored_weapons:
            city.set_cause("production.Weapons", evt.event_id)

        self.rule_cooldowns[f"RULE_FORGES_RELIT_{city.city_id}"] = day
        return evt

    def check_player_delivery_recovery(
        self, city: City, commodity: str, qty_sold: float, day: int, actor_name: str = "Merchant"
    ) -> List[CausalEvent]:
        """
        Immediately evaluates whether player cargo sale resolves a famine, revives ruins,
        or relights stalled mines/forges.
        """
        events: List[CausalEvent] = []

        # 1. Grain delivery to starving or ruined settlement
        if commodity == Commodity.GRAIN.value:
            grain_stock = city.inventory.get(Commodity.GRAIN.value, 0.0)
            was_in_distress = (
                city.consecutive_famine_days > 0
                or getattr(city, "famine_stress_days", 0) > 0
                or city.tier == SettlementTier.ABANDONED_RUIN
            )
            if grain_stock >= 20.0 and was_in_distress:
                evt = self._trigger_famine_relief(city, day, actor_name=actor_name, qty_delivered=qty_sold)
                events.append(evt)

        # 2. Timber or Iron Ore delivery relighting mines and forges
        if commodity in (Commodity.TIMBER.value, Commodity.IRON_ORE.value, Commodity.GRAIN.value):
            needs_iron = (
                city.current_production.get(Commodity.IRON_ORE.value, 0.0) < city.base_production.get(Commodity.IRON_ORE.value, 0.0)
                and city.inventory.get(Commodity.TIMBER.value, 0.0) >= 15.0
                and city.inventory.get(Commodity.GRAIN.value, 0.0) >= 15.0
            )
            needs_weapons = (
                city.current_production.get(Commodity.WEAPONS.value, 0.0) < city.base_production.get(Commodity.WEAPONS.value, 0.0)
                and city.inventory.get(Commodity.IRON_ORE.value, 0.0) >= 15.0
            )
            if needs_iron or needs_weapons:
                evt = self._trigger_forges_relit(city, day, actor_name=actor_name, qty_delivered=qty_sold)
                events.append(evt)

        return events

    @classmethod
    def trigger_satellite_monopoly_resistance(
        cls,
        village: City,
        world: WorldGraph,
        ledger: CausalLedger,
        day: int,
        player: Optional[Any] = None,
        actor_name: str = "Merchant",
    ) -> Optional[CausalEvent]:
        """
        Domino Consequence for DEBT_BOUND_SATELLITE ("Slave Village"):
        Once >= 300g of hard coin enters the village from the player, the village
        breaks its forced cheap tribute to its parent TOWN, spiking raw material
        prices in the parent TOWN and angering the town's merchants toward the player!
        """
        if (
            getattr(village, "subordinate_relation", SubordinateRelation.NONE) != SubordinateRelation.DEBT_BOUND_SATELLITE
            or getattr(village, "monopoly_broken", False)
            or getattr(village, "cash_injected_by_player", 0.0) < 300.0
        ):
            return None

        village.monopoly_broken = True
        village.subordinate_relation = SubordinateRelation.EMANCIPATED
        village.hard_coin_discount_rate = 0.0
        EconomyEngine.update_all_prices(village)

        parent_town: Optional[City] = None
        if village.parent_town_id and village.parent_town_id in world.cities:
            parent_town = world.get_city(village.parent_town_id)

        # Pick primary raw staple supplied by the satellite village
        raw_candidates = [Commodity.GRAIN.value, Commodity.TIMBER.value, Commodity.IRON_ORE.value]
        spiked_comm = max(raw_candidates, key=lambda c: village.base_production.get(c, 0.0))

        parent_old_p = 0.0
        parent_new_p = 0.0
        parent_name = "its former patron town"
        guild_demoted = None

        if parent_town:
            parent_name = parent_town.name
            inv_loss = max(15.0, round(parent_town.inventory.get(spiked_comm, 50.0) * 0.35, 1))
            prod_loss = -max(2.0, round(parent_town.current_production.get(spiked_comm, 5.0) * 0.25, 1))
            parent_old_p, parent_new_p, _ = EconomyEngine.apply_supply_shock(
                parent_town, spiked_comm, inventory_loss=inv_loss, production_delta=prod_loss
            )
            # Anger the parent town's merchants toward the player
            parent_town.merchant_hostility_surcharge = 0.20
            parent_town.merchant_angered_until_day = day + 20

            # Demote standing in parent town's HQ guild if player holds standing there
            if player is not None and hasattr(world, "get_headquarter_guild"):
                hq_guild = world.get_headquarter_guild(parent_town.city_id)
                if hq_guild and hasattr(player, "guild_standing"):
                    from .guilds import GuildStanding
                    cur_st = player.get_guild_standing(hq_guild.guild_id)
                    if cur_st > GuildStanding.OUTSIDER:
                        player.guild_standing[hq_guild.guild_id] = GuildStanding(int(cur_st) - 1)
                        guild_demoted = hq_guild.name

        truth_summary = (
            f"VILLAGE RESISTS TOWN MONOPOLY: Empowered by {village.cash_injected_by_player:.0f}g of hard gold "
            f"injected by {actor_name}, {village.name} broke free of {parent_name}'s debt monopoly and halted cheap "
            f"{spiked_comm} tribute! {spiked_comm} prices in {parent_name} spiked from {parent_old_p:.1f}g to {parent_new_p:.1f}g, "
            f"and {parent_name}'s merchants are furious (+20% hostility surcharge)."
        )

        evt = ledger.record_event(
            day=day,
            location_id=village.city_id,
            event_type="VILLAGE_RESISTS_TOWN_MONOPOLY",
            mechanical_delta={
                "village_id": village.city_id,
                "parent_town_id": parent_town.city_id if parent_town else None,
                "cash_injected": round(village.cash_injected_by_player, 2),
                "spiked_commodity": spiked_comm,
                "parent_price_old": parent_old_p,
                "parent_price_new": parent_new_p,
                "merchant_hostility_surcharge": 0.20,
                "guild_standing_demoted": guild_demoted,
                "actor": actor_name,
            },
            truth_summary=truth_summary,
            parent_event_id=None,
            discovered_by_player=True,
            actors_involved=[village.name, parent_name, actor_name],
        )

        village.set_cause("subordinate_relation", evt.event_id)
        if parent_town:
            parent_town.set_cause(f"price.{spiked_comm}", evt.event_id)
            parent_town.set_cause(f"inventory.{spiked_comm}", evt.event_id)
            parent_town.set_cause("merchant_hostility", evt.event_id)

        if player is not None and hasattr(player, "log_journey"):
            player.log_journey(
                day=day,
                location_id=village.city_id,
                action_type="VILLAGE_RESISTS_TOWN_MONOPOLY",
                summary=truth_summary,
                details={
                    "village_id": village.city_id,
                    "parent_town_id": parent_town.city_id if parent_town else None,
                    "cash_injected": round(village.cash_injected_by_player, 2),
                    "spiked_commodity": spiked_comm,
                },
            )
        return evt

    def _eval_village_monopoly_resistance(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        events: List[CausalEvent] = []
        for city in self.world.cities.values():
            if (
                getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.DEBT_BOUND_SATELLITE
                and not getattr(city, "monopoly_broken", False)
                and getattr(city, "cash_injected_by_player", 0.0) >= 300.0
            ):
                evt = self.trigger_satellite_monopoly_resistance(city, self.world, self.ledger, day)
                if evt:
                    events.append(evt)
        return events if events else None

    def _eval_fixed_treaty_invalidation(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        """
        Tereo-Enberch Pact Domino Rule:
        A FIXED_TREATY_VILLAGE maintains stable locked grain/timber prices UNLESS a severe
        Domino shock (famine, bread riots, ruinous treasury collapse, or fresh root shock)
        invalidates the old compact with its parent TOWN.
        """
        events: List[CausalEvent] = []
        for village in self.world.cities.values():
            if (
                getattr(village, "subordinate_relation", SubordinateRelation.NONE) != SubordinateRelation.FIXED_TREATY_VILLAGE
                or not getattr(village, "treaty_active", False)
                or not village.parent_town_id
                or village.parent_town_id not in self.world.cities
            ):
                continue

            parent = self.world.get_city(village.parent_town_id)
            recent_shock = next(
                (
                    e for e in reversed(self.ledger.get_all_events())
                    if e.location_id == parent.city_id
                    and e.event_type in ("ROOT_SHOCK", "BREAD_RIOTS_AND_BOUNTY", "PUNITIVE_GATE_TOLL_DECREE", "CITY_COLLAPSED_TO_RUINS")
                    and (day - e.day <= 3)
                ),
                None,
            )
            severe_distress = (
                parent.inventory.get(Commodity.GRAIN.value, 50.0) < 10.0
                or parent.wealth < 150.0
                or parent.tier == SettlementTier.ABANDONED_RUIN
                or recent_shock is not None
            )
            if not severe_distress:
                continue

            village.treaty_active = False
            EconomyEngine.update_all_prices(village)
            parent_cause = (
                recent_shock.event_id
                if recent_shock
                else (parent.get_cause("inventory.Grain") or parent.get_cause("wealth"))
            )
            if parent_cause and parent_cause not in self.ledger._events:
                parent_cause = None

            truth = (
                f"TREATY PACT INVALIDATED: Upheaval in {parent.name} shattered the old fixed-price grain and "
                f"timber compact with {village.name}. {village.name}'s markets have snapped to volatile open-market pricing!"
            )
            evt = self.ledger.record_event(
                day=day,
                location_id=village.city_id,
                event_type="TREATY_PACT_INVALIDATED",
                mechanical_delta={
                    "village_id": village.city_id,
                    "parent_town_id": parent.city_id,
                    "treaty_active": False,
                },
                truth_summary=truth,
                parent_event_id=parent_cause,
                discovered_by_player=False,
                actors_involved=[village.name, parent.name],
            )
            village.set_cause("treaty_active", evt.event_id)
            events.append(evt)
        return events if events else None

    def _eval_border_contraband_shift(self, engine: DominoEngine, day: int) -> Optional[List[CausalEvent]]:
        """
        Dynamic Contraband Bans:
        Realms under MARTIAL_LAW or wartime/famine tension dynamically enforce
        strategic contraband bans (Weapons during mobilization/raids, Grain during famine).
        """
        if not hasattr(self.world, "realms"):
            return None
        events: List[CausalEvent] = []
        for realm in self.world.realms.values():
            if realm.is_home_realm:
                continue
            cooldown_key = f"RULE_BORDER_CONTRABAND_{realm.realm_id}"
            if day - self.rule_cooldowns.get(cooldown_key, -999) < 8:
                continue

            # Check wartime mobilization or famine across realm cities (or global shock if Martial Law)
            has_famine = any(
                self.world.cities[cid].inventory.get(Commodity.GRAIN.value, 50.0) < 15.0
                for cid in realm.city_ids if cid in self.world.cities
            )
            recent_war = any(
                e.event_type in ("ROOT_SHOCK", "EMERGENCY_TRUCE_SIGNED")
                and ("raid" in e.truth_summary.lower() or "siege" in e.truth_summary.lower())
                and (day - e.day <= 4)
                for e in self.ledger.get_all_events()
            )

            added_ban = None
            if has_famine and Commodity.GRAIN.value not in realm.contraband_goods:
                realm.contraband_goods.append(Commodity.GRAIN.value)
                added_ban = Commodity.GRAIN.value
            elif (realm.ethos == RealmEthos.MARTIAL_LAW or recent_war) and Commodity.WEAPONS.value not in realm.contraband_goods:
                realm.contraband_goods.append(Commodity.WEAPONS.value)
                added_ban = Commodity.WEAPONS.value

            if added_ban:
                loc = realm.border_gate_ids[0] if realm.border_gate_ids else (realm.city_ids[0] if realm.city_ids else "oakhaven")
                evt = self.ledger.record_event(
                    day=day,
                    location_id=loc,
                    event_type="BORDER_CONTRABAND_DECREE",
                    mechanical_delta={
                        "realm_id": realm.realm_id,
                        "realm_name": realm.name,
                        "banned_commodity": added_ban,
                        "contraband_goods": list(realm.contraband_goods),
                    },
                    truth_summary=(
                        f"BORDER CONTRABAND DECREE: Border wardens of {realm.name} posted urgent wax-sealed notices "
                        f"banning all cross-border transport of {added_ban} under emergency edict!"
                    ),
                    parent_event_id=None,
                    discovered_by_player=False,
                    actors_involved=[f"{realm.name} Border Wardens"],
                )
                self.rule_cooldowns[cooldown_key] = day
                events.append(evt)
        return events if events else None


    # -------------------------------------------------------------------------
    # Main Daily Diurnal Tick
    # -------------------------------------------------------------------------
    def tick_day(self, day: int) -> List[CausalEvent]:
        """
        Advances 1 day of the Domino Engine:
        1. Checks whether a procedural Root Shock should fire.
        2. Evaluates all Consequence Rules and records any organic downstream cascades.
        3. Dynamically updates city customs enforcement postures.
        Returns all new events recorded today.
        """
        generated_events: List[CausalEvent] = []

        # 1. Procedural Major Economic Earthquake (every 12-18 days)
        if day >= self.next_shock_day:
            chosen_template = self._choose_root_template()
            if chosen_template:
                root_evt = chosen_template.execute(self, day)
                generated_events.append(root_evt)
                self.shock_history.append(chosen_template.template_id)
            # Schedule next Major Economic Earthquake 12 to 18 days in the future
            self.next_shock_day = day + self.rng.randint(12, 18)

        # 2. Condition-Driven Consequence Rules
        for rule in self.consequence_rules:
            res = rule.evaluate(self, day)
            if res:
                generated_events.extend(res)

        # 3. Dynamic Customs Enforcement Postures
        for city in self.world.cities.values():
            if city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
                if city.has_civic_trait(CivicTrait.MARTIAL_LAW) or city.wealth < 200.0 or city.punitive_tolls_until >= day:
                    city.customs_posture = CustomsPosture.CRACKDOWN
                elif city.has_civic_trait(CivicTrait.CORRUPT_CUSTOMS):
                    city.customs_posture = CustomsPosture.LAX
                else:
                    city.customs_posture = CustomsPosture.CUSTOMARY

        return generated_events

    def trigger_earthquake(self, template_id: str, day: int) -> Optional[CausalEvent]:
        """Manually triggers a specific Major Economic Earthquake template by ID."""
        for tmpl in self.root_templates:
            if tmpl.template_id == template_id:
                evt = tmpl.execute(self, day)
                self.shock_history.append(tmpl.template_id)
                return evt
        return None

    def _choose_root_template(self) -> Optional[RootShockTemplate]:
        if not self.root_templates:
            return None
        weights = [t.weight for t in self.root_templates]
        return self.rng.choices(self.root_templates, weights=weights, k=1)[0]
