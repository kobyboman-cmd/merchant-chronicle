"""
World Graph representing cities (nodes), roads (edges), and trade routes.
Manages road quality improvement via caravan traffic and degradation via neglect.
"""

from __future__ import annotations
import math
import random
from typing import Dict, List, Optional, Tuple, Any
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
)
from .procgen import (
    classify_biome,
    ProceduralCityFactory,
    ProceduralClusterFactory,
    ProceduralRealmFactory,
    ProceduralRuralFactory,
    generate_region_name,
    BiomeType,
    PRIMARY_INDUSTRIES,
    derive_road_terrain,
    derive_road_crossing,
    derive_road_pontage,
    generate_procedural_guilds,
)
from .guilds import MerchantGuild


class WorldGraph:
    """
    Interconnected graph of sovereign Realms, cities, fortified BORDER_GATE checkpoints,
    subordinate rural villages, and trade route edges.
    """

    def __init__(self, seed: Optional[int] = None):
        self.seed = seed
        self.cities: Dict[str, City] = {}
        self.roads: Dict[str, Road] = {}
        self.guilds: Dict[str, MerchantGuild] = {}
        self.realms: Dict[str, Realm] = {}
        self.home_realm_id: str = "realm_oakhaven"
        self.caravans: List[Any] = []
        # Reset factory name registries per new WorldGraph instance for deterministic seeded builds
        ProceduralRealmFactory.reset_name_registries()
        if seed is None:
            self._setup_default_world()
        else:
            self._setup_procedural_world(seed)
        self.guilds = generate_procedural_guilds(self, seed=seed if seed is not None else 42)

    def get_realm(self, realm_id: str) -> Optional[Realm]:
        return self.realms.get(realm_id)

    def get_city_realm(self, city_id: str) -> Optional[Realm]:
        city = self.cities.get(city_id)
        if not city:
            return None
        return self.realms.get(city.realm_id)

    def get_border_gates(self) -> List[City]:
        return [c for c in self.cities.values() if c.tier == SettlementTier.BORDER_GATE]

    def get_subordinate_villages(self, parent_town_id: str) -> List[City]:
        return [c for c in self.cities.values() if getattr(c, "parent_town_id", None) == parent_town_id]

    def update_river_severance_flags(self, day: int = 1):
        """
        Checks deep-river highway bridge status for every settlement and prunes expired crises.
        If any primary deep-river bridge entering a city is DESTROYED, sets city.is_river_severed = True
        so the crisis scarcity ceiling unlocks until the bridge is restored.
        """
        for city in self.cities.values():
            if hasattr(city, "prune_expired_crises"):
                city.prune_expired_crises(day)
            if city.tier == SettlementTier.BORDER_GATE:
                city.is_river_severed = False
                continue
            connected = [r for r in self.get_roads_from(city.city_id) if not getattr(r, "is_rural_spur", False)]
            deep_river_roads = [r for r in connected if r.crossing_type == CrossingType.DEEP_RIVER]
            city.is_river_severed = any(r.bridge_status == BridgeStatus.DESTROYED for r in deep_river_roads)

    def record_player_market_sale(self, city_id: str, commodity: str, day: int, quantity: float, price_drop_pct: float):
        """Records a player market sale so arriving Rival Captains can detect being undercut."""
        if city_id in self.cities and hasattr(self.cities[city_id], "record_player_sale"):
            self.cities[city_id].record_player_sale(day, commodity, quantity, price_drop_pct)

    def generate_foreign_realm(
        self, gate_city_id: str, ledger: Optional[Any] = None, day: int = 1
    ) -> Tuple[Realm, City, Road, List[City], List[Road]]:
        """
        Dynamically generates and unveils the Foreign Realm beyond a BORDER_GATE
        on first crossing.
        """
        gate_city = self.get_city(gate_city_id)
        if gate_city.tier != SettlementTier.BORDER_GATE:
            raise ValueError(f"Settlement '{gate_city_id}' is not a BORDER_GATE.")
        return ProceduralRealmFactory.generate_foreign_realm(
            gate_city=gate_city,
            world=self,
            seed=self.seed or 42,
            day=day,
            ledger=ledger,
        )

    def get_guild(self, guild_id: str) -> Optional[MerchantGuild]:
        return self.guilds.get(guild_id)

    def get_guilds_in_city(self, city_id: str) -> List[MerchantGuild]:
        return [g for g in self.guilds.values() if g.has_presence_in(city_id)]

    def get_headquarter_guild(self, city_id: str) -> Optional[MerchantGuild]:
        for g in self.guilds.values():
            if g.headquarters_city_id == city_id:
                return g
        return None

    def _setup_default_world(self):
        """
        Creates the player's fully known Home Realm (The Kingdom of Oakhaven: 4 canonical
        settlements + established highways + 2 fortified BORDER_GATE checkpoints guarding
        ungenerated Foreign Realms).
        """
        self.home_realm_id = "realm_oakhaven"
        home_realm = Realm(
            realm_id=self.home_realm_id,
            name="The Kingdom of Oakhaven",
            ethos=RealmEthos.OPEN_MERCANTILE,
            size=RealmSize.DUCHY,
            wealth_tier=RealmWealth.MODEST,
            is_home_realm=True,
            is_generated=True,
            is_discovered=True,
            city_ids=["oakhaven", "kraghold", "dunmere", "vaelis"],
            border_gate_ids=[],
            entry_visa_cost=0.0,
            primary_biome="River Valley",
            anchor_x=1.0,
            anchor_y=1.0,
            border_intel_discovered=True,
            description="Your home realm of river valleys, iron crags, and coastal syndics.",
        )
        self.realms[home_realm.realm_id] = home_realm
        ProceduralRealmFactory.register_realm_name(home_realm.name)
        # 1. Oakhaven: Agricultural river town & breadbasket
        self.cities["oakhaven"] = City(
            city_id="oakhaven",
            name="Oakhaven",
            title_desc="Fertile river valley breadbasket and logging haven",
            inventory={
                Commodity.GRAIN.value: 250.0,
                Commodity.IRON_ORE.value: 30.0,
                Commodity.WEAPONS.value: 20.0,
                Commodity.TIMBER.value: 180.0,
                Commodity.SALT_SPICE.value: 25.0,
            },
            target_inventory={
                Commodity.GRAIN.value: 200.0,
                Commodity.IRON_ORE.value: 50.0,
                Commodity.WEAPONS.value: 35.0,
                Commodity.TIMBER.value: 150.0,
                Commodity.SALT_SPICE.value: 60.0,
            },
            base_production={
                Commodity.GRAIN.value: 38.0,
                Commodity.IRON_ORE.value: 2.0,
                Commodity.WEAPONS.value: 2.0,
                Commodity.TIMBER.value: 25.0,
                Commodity.SALT_SPICE.value: 1.0,
            },
            base_consumption={
                Commodity.GRAIN.value: 10.0,
                Commodity.IRON_ORE.value: 4.5,
                Commodity.WEAPONS.value: 2.5,
                Commodity.TIMBER.value: 6.0,
                Commodity.SALT_SPICE.value: 4.5,
            },
            current_production={
                Commodity.GRAIN.value: 38.0,
                Commodity.IRON_ORE.value: 2.0,
                Commodity.WEAPONS.value: 2.0,
                Commodity.TIMBER.value: 25.0,
                Commodity.SALT_SPICE.value: 1.0,
            },
            current_consumption={
                Commodity.GRAIN.value: 10.0,
                Commodity.IRON_ORE.value: 4.5,
                Commodity.WEAPONS.value: 2.5,
                Commodity.TIMBER.value: 6.0,
                Commodity.SALT_SPICE.value: 4.5,
            },
            base_prices={
                Commodity.GRAIN.value: 12.0,
                Commodity.IRON_ORE.value: 26.0,
                Commodity.WEAPONS.value: 56.0,
                Commodity.TIMBER.value: 16.0,
                Commodity.SALT_SPICE.value: 38.0,
            },
            current_prices={
                Commodity.GRAIN.value: 12.0,
                Commodity.IRON_ORE.value: 26.0,
                Commodity.WEAPONS.value: 56.0,
                Commodity.TIMBER.value: 16.0,
                Commodity.SALT_SPICE.value: 38.0,
            },
            elasticity={
                Commodity.GRAIN.value: 0.8,
                Commodity.IRON_ORE.value: 1.1,
                Commodity.WEAPONS.value: 1.3,
                Commodity.TIMBER.value: 0.9,
                Commodity.SALT_SPICE.value: 1.4,
            },
            wealth=1400.0,
            tier=SettlementTier.TOWN,
            population=1200,
            prosperity=65.0,
            civic_traits=[CivicTrait.FREE_SYNDIC, CivicTrait.BOOMTOWN_SPECULATORS],
            x=0,
            y=0,
            biome="River Valley",
            region_name="The Oakhaven Valley",
            realm_id=self.home_realm_id,
            realm_name=home_realm.name,
            uncharted_leads=[
                UnchartedLead(
                    lead_id="lead_sylvan_glade",
                    origin_city_id="oakhaven",
                    target_biome="Deep Sylvan Forest",
                    rumored_name="Sylvan Glade",
                    rumored_commodity="Timber",
                    scout_cost=20.0,
                    description="Debt-bound woodcutters along the upstream creek operate a low-tax rural sawpit.",
                    target_x=-1.0,
                    target_y=0.0,
                    direction="West",
                    is_rural_satellite=True,
                    rumored_relation=SubordinateRelation.DEBT_BOUND_SATELLITE.value,
                    rumored_facility=RuralFacilityType.SAWPIT.value,
                ),
                UnchartedLead(
                    lead_id="lead_tereo_mill",
                    origin_city_id="oakhaven",
                    target_biome="River Valley",
                    rumored_name="Tereo Millstead",
                    rumored_commodity="Grain",
                    scout_cost=18.0,
                    description="A coin-starved satellite grain village forced to sell barley cheaply to Oakhaven factors; boasts an old stone watermill.",
                    target_x=-0.65,
                    target_y=-0.65,
                    direction="Southwest",
                    is_rural_satellite=True,
                    rumored_relation=SubordinateRelation.DEBT_BOUND_SATELLITE.value,
                    rumored_facility=RuralFacilityType.WATERMILL.value,
                ),
            ],
        )

        # 2. Kraghold: Mountain iron-mining citadel and smithy
        self.cities["kraghold"] = City(
            city_id="kraghold",
            name="Kraghold",
            title_desc="Subterranean citadel of iron forges and stone masonry",
            inventory={
                Commodity.GRAIN.value: 60.0,
                Commodity.IRON_ORE.value: 280.0,
                Commodity.WEAPONS.value: 120.0,
                Commodity.TIMBER.value: 45.0,
                Commodity.SALT_SPICE.value: 20.0,
            },
            target_inventory={
                Commodity.GRAIN.value: 150.0,
                Commodity.IRON_ORE.value: 180.0,
                Commodity.WEAPONS.value: 70.0,
                Commodity.TIMBER.value: 120.0,
                Commodity.SALT_SPICE.value: 40.0,
            },
            base_production={
                Commodity.GRAIN.value: 3.0,
                Commodity.IRON_ORE.value: 19.0,
                Commodity.WEAPONS.value: 10.5,
                Commodity.TIMBER.value: 2.0,
                Commodity.SALT_SPICE.value: 0.5,
            },
            base_consumption={
                Commodity.GRAIN.value: 10.0,
                Commodity.IRON_ORE.value: 7.0,
                Commodity.WEAPONS.value: 2.5,
                Commodity.TIMBER.value: 8.0,
                Commodity.SALT_SPICE.value: 3.0,
            },
            current_production={
                Commodity.GRAIN.value: 3.0,
                Commodity.IRON_ORE.value: 19.0,
                Commodity.WEAPONS.value: 10.5,
                Commodity.TIMBER.value: 2.0,
                Commodity.SALT_SPICE.value: 0.5,
            },
            current_consumption={
                Commodity.GRAIN.value: 10.0,
                Commodity.IRON_ORE.value: 7.0,
                Commodity.WEAPONS.value: 2.5,
                Commodity.TIMBER.value: 8.0,
                Commodity.SALT_SPICE.value: 3.0,
            },
            base_prices={
                Commodity.GRAIN.value: 16.0,
                Commodity.IRON_ORE.value: 22.0,
                Commodity.WEAPONS.value: 46.0,
                Commodity.TIMBER.value: 20.0,
                Commodity.SALT_SPICE.value: 40.0,
            },
            current_prices={
                Commodity.GRAIN.value: 16.0,
                Commodity.IRON_ORE.value: 22.0,
                Commodity.WEAPONS.value: 46.0,
                Commodity.TIMBER.value: 20.0,
                Commodity.SALT_SPICE.value: 40.0,
            },
            elasticity={
                Commodity.GRAIN.value: 1.2,
                Commodity.IRON_ORE.value: 0.9,
                Commodity.WEAPONS.value: 1.1,
                Commodity.TIMBER.value: 1.3,
                Commodity.SALT_SPICE.value: 1.0,
            },
            wealth=1800.0,
            tier=SettlementTier.TOWN,
            population=1800,
            prosperity=55.0,
            civic_traits=[CivicTrait.XENOPHOBIC_CLANS, CivicTrait.MARTIAL_LAW],
            x=0,
            y=2,
            biome="Highland Crags",
            region_name="The High-Krag Marches",
            realm_id=self.home_realm_id,
            realm_name=home_realm.name,
            uncharted_leads=[
                UnchartedLead(
                    lead_id="lead_deep_delve",
                    origin_city_id="kraghold",
                    target_biome="Volcanic Crags",
                    rumored_name="Deep Delve",
                    rumored_commodity="Iron Ore",
                    scout_cost=30.0,
                    description="Debt-bound hillside miners tend a smoky charcoal bloomery smelting raw ore into wrought bars.",
                    target_x=-1.0,
                    target_y=2.0,
                    direction="West",
                    is_rural_satellite=True,
                    rumored_relation=SubordinateRelation.DEBT_BOUND_SATELLITE.value,
                    rumored_facility=RuralFacilityType.CHARCOAL_BLOOMERY.value,
                ),
                UnchartedLead(
                    lead_id="lead_enberch_vale",
                    origin_city_id="kraghold",
                    target_biome="River Valley",
                    rumored_name="Enberch Hollow",
                    rumored_commodity="Grain",
                    scout_cost=20.0,
                    description="A peaceful upland grain hamlet bound by an ancient fixed-price treaty compact with Kraghold.",
                    target_x=-0.65,
                    target_y=2.65,
                    direction="Northwest",
                    is_rural_satellite=True,
                    rumored_relation=SubordinateRelation.FIXED_TREATY_VILLAGE.value,
                    rumored_facility=RuralFacilityType.WATERMILL.value,
                ),
            ],
        )

        # 3. Dunmere: Militarized frontier fortress defending the border
        self.cities["dunmere"] = City(
            city_id="dunmere",
            name="Dunmere",
            title_desc="High stone garrison perched above the untamed northern frontier",
            inventory={
                Commodity.GRAIN.value: 55.0,
                Commodity.IRON_ORE.value: 40.0,
                Commodity.WEAPONS.value: 80.0,
                Commodity.TIMBER.value: 35.0,
                Commodity.SALT_SPICE.value: 15.0,
            },
            target_inventory={
                Commodity.GRAIN.value: 140.0,
                Commodity.IRON_ORE.value: 60.0,
                Commodity.WEAPONS.value: 90.0,
                Commodity.TIMBER.value: 70.0,
                Commodity.SALT_SPICE.value: 35.0,
            },
            base_production={
                Commodity.GRAIN.value: 2.0,
                Commodity.IRON_ORE.value: 2.0,
                Commodity.WEAPONS.value: 2.5,
                Commodity.TIMBER.value: 2.5,
                Commodity.SALT_SPICE.value: 0.5,
            },
            base_consumption={
                Commodity.GRAIN.value: 10.0,
                Commodity.IRON_ORE.value: 4.5,
                Commodity.WEAPONS.value: 7.5,  # High garrison wear & army requisition
                Commodity.TIMBER.value: 4.5,
                Commodity.SALT_SPICE.value: 3.0,
            },
            current_production={
                Commodity.GRAIN.value: 2.0,
                Commodity.IRON_ORE.value: 2.0,
                Commodity.WEAPONS.value: 2.5,
                Commodity.TIMBER.value: 2.5,
                Commodity.SALT_SPICE.value: 0.5,
            },
            current_consumption={
                Commodity.GRAIN.value: 10.0,
                Commodity.IRON_ORE.value: 4.5,
                Commodity.WEAPONS.value: 7.5,
                Commodity.TIMBER.value: 4.5,
                Commodity.SALT_SPICE.value: 3.0,
            },
            base_prices={
                Commodity.GRAIN.value: 15.0,
                Commodity.IRON_ORE.value: 26.0,
                Commodity.WEAPONS.value: 58.0,
                Commodity.TIMBER.value: 19.0,
                Commodity.SALT_SPICE.value: 40.0,
            },
            current_prices={
                Commodity.GRAIN.value: 15.0,
                Commodity.IRON_ORE.value: 26.0,
                Commodity.WEAPONS.value: 58.0,
                Commodity.TIMBER.value: 19.0,
                Commodity.SALT_SPICE.value: 40.0,
            },
            elasticity={
                Commodity.GRAIN.value: 1.3,
                Commodity.IRON_ORE.value: 1.0,
                Commodity.WEAPONS.value: 1.6,  # Very sensitive to military orders
                Commodity.TIMBER.value: 1.0,
                Commodity.SALT_SPICE.value: 1.1,
            },
            wealth=1200.0,
            tier=SettlementTier.VILLAGE,
            population=800,
            prosperity=40.0,
            civic_traits=[CivicTrait.MARTIAL_LAW, CivicTrait.CORRUPT_CUSTOMS],
            x=2,
            y=3,
            biome="Frozen Tundra",
            region_name="The Oakhaven Valley",
            realm_id=self.home_realm_id,
            realm_name=home_realm.name,
            uncharted_leads=[],
        )

        # 4. Vaelis: Wealthy coastal trade hub & mercantile syndicate
        self.cities["vaelis"] = City(
            city_id="vaelis",
            name="Vaelis",
            title_desc="Opulent maritime gateway, banking syndicates, and exotic spice wharves",
            inventory={
                Commodity.GRAIN.value: 120.0,
                Commodity.IRON_ORE.value: 60.0,
                Commodity.WEAPONS.value: 50.0,
                Commodity.TIMBER.value: 90.0,
                Commodity.SALT_SPICE.value: 220.0,
            },
            target_inventory={
                Commodity.GRAIN.value: 220.0,
                Commodity.IRON_ORE.value: 100.0,
                Commodity.WEAPONS.value: 60.0,
                Commodity.TIMBER.value: 160.0,
                Commodity.SALT_SPICE.value: 120.0,
            },
            base_production={
                Commodity.GRAIN.value: 4.0,
                Commodity.IRON_ORE.value: 1.5,
                Commodity.WEAPONS.value: 2.0,
                Commodity.TIMBER.value: 2.5,
                Commodity.SALT_SPICE.value: 17.5,  # Sea salt pans & overseas spice fleets
            },
            base_consumption={
                Commodity.GRAIN.value: 14.0,
                Commodity.IRON_ORE.value: 6.0,
                Commodity.WEAPONS.value: 3.5,
                Commodity.TIMBER.value: 10.5,  # Shipbuilding
                Commodity.SALT_SPICE.value: 6.0,
            },
            current_production={
                Commodity.GRAIN.value: 4.0,
                Commodity.IRON_ORE.value: 1.5,
                Commodity.WEAPONS.value: 2.0,
                Commodity.TIMBER.value: 2.5,
                Commodity.SALT_SPICE.value: 17.5,
            },
            current_consumption={
                Commodity.GRAIN.value: 14.0,
                Commodity.IRON_ORE.value: 6.0,
                Commodity.WEAPONS.value: 3.5,
                Commodity.TIMBER.value: 10.5,
                Commodity.SALT_SPICE.value: 6.0,
            },
            base_prices={
                Commodity.GRAIN.value: 15.0,
                Commodity.IRON_ORE.value: 27.0,
                Commodity.WEAPONS.value: 54.0,
                Commodity.TIMBER.value: 20.0,
                Commodity.SALT_SPICE.value: 32.0,  # Abundant local spices
            },
            current_prices={
                Commodity.GRAIN.value: 15.0,
                Commodity.IRON_ORE.value: 27.0,
                Commodity.WEAPONS.value: 54.0,
                Commodity.TIMBER.value: 20.0,
                Commodity.SALT_SPICE.value: 32.0,
            },
            elasticity={
                Commodity.GRAIN.value: 1.1,
                Commodity.IRON_ORE.value: 1.0,
                Commodity.WEAPONS.value: 0.9,
                Commodity.TIMBER.value: 1.3,
                Commodity.SALT_SPICE.value: 0.8,
            },
            wealth=3500.0,
            tier=SettlementTier.METROPOLIS,
            population=3500,
            prosperity=85.0,
            civic_traits=[CivicTrait.FREE_SYNDIC, CivicTrait.SMUGGLERS_COVE, CivicTrait.CORRUPT_CUSTOMS],
            x=3,
            y=0,
            biome="Coastal Estuary",
            region_name="The Pearl-Sound Reach",
            realm_id=self.home_realm_id,
            realm_name=home_realm.name,
            facility_type=RuralFacilityType.WATERMILL,
            facility_fee_gold=6.0,  # Metropolis guild mill levies 3x municipal tax (18g)!
            uncharted_leads=[
                UnchartedLead(
                    lead_id="lead_smugglers_cove",
                    origin_city_id="vaelis",
                    target_biome="Foggy Archipelago",
                    rumored_name="Blackwater Bay",
                    rumored_commodity="Timber",
                    scout_cost=24.0,
                    description="Boatwrights along the foggy creek dress ship timber at a hidden coastal sawpit.",
                    target_x=3.55,
                    target_y=-0.75,
                    direction="Southeast",
                    is_rural_satellite=True,
                    rumored_relation=SubordinateRelation.FIXED_TREATY_VILLAGE.value,
                    rumored_facility=RuralFacilityType.SAWPIT.value,
                )
            ],
        )

        # Interconnecting Roads
        self.roads["road_oakhaven_kraghold"] = Road(
            road_id="road_oakhaven_kraghold",
            name="The Foothill Byway",
            city_a="oakhaven",
            city_b="kraghold",
            distance_days=4.0,
            road_quality=0.65,
            danger_level=0.20,
            terrain_type=RoadTerrain.CRAG_HIGHLANDS,
            crossing_type=CrossingType.SHALLOW_FORD,
            crossing_river_name="Foothill Ford",
            bridge_status=BridgeStatus.UNBRIDGED_FORD,
            pontage_status=PontageStatus.FREE_UNTOLL,
        )

        self.roads["road_kraghold_dunmere"] = Road(
            road_id="road_kraghold_dunmere",
            name="The Iron Pass",
            city_a="kraghold",
            city_b="dunmere",
            distance_days=5.0,
            road_quality=0.40,
            danger_level=0.45,
            terrain_type=RoadTerrain.CRAG_HIGHLANDS,
            crossing_type=CrossingType.NONE,
            bridge_status=BridgeStatus.INTACT_BRIDGE,
            pontage_status=PontageStatus.FREE_UNTOLL,
        )

        self.roads["road_dunmere_vaelis"] = Road(
            road_id="road_dunmere_vaelis",
            name="The Eastern March",
            city_a="dunmere",
            city_b="vaelis",
            distance_days=6.0,
            road_quality=0.70,
            danger_level=0.30,
            terrain_type=RoadTerrain.FEN_MARSHLAND,
            crossing_type=CrossingType.SHALLOW_FORD,
            crossing_river_name="Blackwater Causeway",
            bridge_status=BridgeStatus.INTACT_BRIDGE,
            pontage_status=PontageStatus.HONEST_MAINTENANCE,
            pontage_toll_base=8.0,
            maintenance_fund=25.0,
        )

        self.roads["road_oakhaven_vaelis"] = Road(
            road_id="road_oakhaven_vaelis",
            name="The King's River Way",
            city_a="oakhaven",
            city_b="vaelis",
            distance_days=3.0,
            road_quality=0.85,
            danger_level=0.15,
            terrain_type=RoadTerrain.VALLEY_FLATLANDS,
            crossing_type=CrossingType.DEEP_RIVER,
            crossing_river_name="The King's River",
            bridge_status=BridgeStatus.INTACT_BRIDGE,
            pontage_status=PontageStatus.HONEST_MAINTENANCE,
            pontage_toll_base=12.0,
            maintenance_fund=60.0,
        )

        self.roads["road_oakhaven_dunmere"] = Road(
            road_id="road_oakhaven_dunmere",
            name="The Wild Moor Trail",
            city_a="oakhaven",
            city_b="dunmere",
            distance_days=7.0,
            road_quality=0.35,
            danger_level=0.55,
            terrain_type=RoadTerrain.DEEP_TIMBER,
            crossing_type=CrossingType.NONE,
            bridge_status=BridgeStatus.INTACT_BRIDGE,
            pontage_status=PontageStatus.FREE_UNTOLL,
        )

        # Fortified Frontier BORDER_GATE Checkpoints guarding ungenerated Foreign Realms
        # 1. Northern Frontier: The High-March Border Keep -> The Iron Margraviate of Kaelen (Martial Law, Impoverished Duchy)
        realm_kaelen = ProceduralRealmFactory.create_foreign_realm_stub(
            anchor_x=2.0,
            anchor_y=7.0,
            direction="North",
            seed=101,
            realm_id="realm_kaelen",
            forced_name="The Iron Margraviate of Kaelen",
            forced_ethos=RealmEthos.MARTIAL_LAW,
            forced_size=RealmSize.DUCHY,
            forced_wealth=RealmWealth.IMPOVERISHED,
            forced_contraband=[Commodity.WEAPONS.value],
            forced_shortages=[Commodity.GRAIN.value, Commodity.SALT_SPICE.value],
        )
        self.realms[realm_kaelen.realm_id] = realm_kaelen
        gate_north = ProceduralRealmFactory.create_border_gate_node(
            gate_id="gate_high_march",
            name="The High-March Border Keep",
            x=2.0,
            y=4.5,
            from_realm=home_realm,
            to_realm=realm_kaelen,
            direction="North",
            seed=101,
        )
        self.cities[gate_north.city_id] = gate_north
        self.roads["road_dunmere_gate_high_march"] = Road(
            road_id="road_dunmere_gate_high_march",
            name="The High-March Crown Causeway",
            city_a="dunmere",
            city_b="gate_high_march",
            distance_days=2.0,
            road_quality=0.78,
            danger_level=0.18,
            terrain_type=RoadTerrain.CRAG_HIGHLANDS,
            crossing_type=CrossingType.NONE,
            bridge_status=BridgeStatus.INTACT_BRIDGE,
            pontage_status=PontageStatus.FREE_UNTOLL,
        )

        # 2. Eastern Frontier: The River-Chain Crossing -> The Grand Kingdom of Vaelor (Xenophobic, Opulent Grand Kingdom)
        realm_vaelor = ProceduralRealmFactory.create_foreign_realm_stub(
            anchor_x=7.5,
            anchor_y=0.0,
            direction="East",
            seed=202,
            realm_id="realm_vaelor",
            forced_name="The Grand Kingdom of Vaelor",
            forced_ethos=RealmEthos.XENOPHOBIC,
            forced_size=RealmSize.GRAND_KINGDOM,
            forced_wealth=RealmWealth.OPULENT,
            forced_contraband=[],
            forced_shortages=[Commodity.IRON_ORE.value, Commodity.TIMBER.value],
        )
        self.realms[realm_vaelor.realm_id] = realm_vaelor
        gate_east = ProceduralRealmFactory.create_border_gate_node(
            gate_id="gate_river_chain",
            name="The River-Chain Crossing",
            x=4.8,
            y=0.0,
            from_realm=home_realm,
            to_realm=realm_vaelor,
            direction="East",
            seed=202,
        )
        self.cities[gate_east.city_id] = gate_east
        self.roads["road_vaelis_gate_river_chain"] = Road(
            road_id="road_vaelis_gate_river_chain",
            name="The River-Chain Royal Highway",
            city_a="vaelis",
            city_b="gate_river_chain",
            distance_days=2.0,
            road_quality=0.85,
            danger_level=0.12,
            terrain_type=RoadTerrain.VALLEY_FLATLANDS,
            crossing_type=CrossingType.DEEP_RIVER,
            crossing_river_name="The Chain-River Border",
            bridge_status=BridgeStatus.INTACT_BRIDGE,
            pontage_status=PontageStatus.HONEST_MAINTENANCE,
            pontage_toll_base=10.0,
            maintenance_fund=50.0,
        )

        # Synchronize dynamic market clearing prices across all cities
        from .economy import EconomyEngine
        for city in self.cities.values():
            EconomyEngine.update_all_prices(city)
            ProceduralCityFactory.register_existing_name(city.name)


    def get_city(self, city_id: str) -> City:
        if city_id not in self.cities:
            raise KeyError(f"City '{city_id}' not found.")
        return self.cities[city_id]

    def get_road(self, road_id: str) -> Road:
        if road_id not in self.roads:
            raise KeyError(f"Road '{road_id}' not found.")
        return self.roads[road_id]

    def get_roads_from(self, city_id: str) -> List[Road]:
        return [r for r in self.roads.values() if r.city_a == city_id or r.city_b == city_id]

    def get_roads_connected_to(self, city_id: str) -> List[Road]:
        return self.get_roads_from(city_id)

    def get_road_between(self, city_a: str, city_b: str) -> Optional[Road]:
        for r in self.roads.values():
            if r.connects(city_a, city_b):
                return r
        return None

    def get_neighbors(self, city_id: str) -> List[Tuple[str, Road]]:
        neighbors = []
        for r in self.get_roads_from(city_id):
            other = r.get_other_city(city_id)
            neighbors.append((other, r))
        return neighbors

    def record_road_traversal(self, road_id: str):
        """
        Caravan passage clears brush, packs down dirt, and deters bandits.
        Scaled by physical terrain improvement multiplier.
        """
        road = self.get_road(road_id)
        road.traversals_this_month += 1
        improve_mult, _ = road.get_terrain_multipliers()
        road.road_quality = min(1.0, round(road.road_quality + (0.02 * improve_mult), 3))
        road.danger_level = max(0.05, round(road.danger_level - (0.03 * improve_mult), 3))

    def tick_road_degradation(self, day: int = 1):
        """
        Daily tick: Unused or wild roads decay from weather and accumulate bandit hazards.
        Applies terrain decay multipliers, honest pontage maintenance repairs,
        tracks days destroyed for dead bridges, and expires player leases.
        """
        for road in self.roads.values():
            _, decay_mult = road.get_terrain_multipliers()
            road.road_quality = max(0.05, round(road.road_quality - (0.004 * decay_mult), 3))
            road.danger_level = min(0.95, round(road.danger_level + (0.006 * decay_mult), 3))

            # Honest pontage maintenance fund consumption
            if road.pontage_status == PontageStatus.HONEST_MAINTENANCE and road.maintenance_fund >= 2.0:
                road.maintenance_fund = round(road.maintenance_fund - 2.0, 2)
                road.road_quality = min(1.0, round(road.road_quality + 0.015, 3))
                road.danger_level = max(0.05, round(road.danger_level - 0.010, 3))

            # Embezzled status increases decay rate slightly
            elif road.pontage_status == PontageStatus.EMBEZZLED:
                road.road_quality = max(0.05, round(road.road_quality - 0.003, 3))
                road.danger_level = min(0.95, round(road.danger_level + 0.004, 3))

            # Player lease expiration
            if road.pontage_status == PontageStatus.PLAYER_LEASED:
                if road.pontage_lease_expiry > 0 and day >= road.pontage_lease_expiry:
                    road.pontage_status = PontageStatus.HONEST_MAINTENANCE

            # Track days destroyed for dead bridges
            if road.bridge_status == BridgeStatus.DESTROYED:
                road.days_destroyed += 1

    def _setup_procedural_world(self, seed: int):
        """
        Generates a procedural Home Realm (4 main settlements, established roads, rural leads)
        and 2 fortified BORDER_GATE checkpoints guarding ungenerated Foreign Realms.
        """
        rng = random.Random(seed)
        self.home_realm_id = f"realm_home_{seed}"
        home_realm_name = ProceduralRealmFactory.generate_realm_name(RealmSize.DUCHY, rng)
        home_realm = Realm(
            realm_id=self.home_realm_id,
            name=home_realm_name,
            ethos=RealmEthos.OPEN_MERCANTILE,
            size=RealmSize.DUCHY,
            wealth_tier=RealmWealth.MODEST,
            is_home_realm=True,
            is_generated=True,
            is_discovered=True,
            city_ids=[],
            border_gate_ids=[],
            entry_visa_cost=0.0,
            primary_biome="River Valley",
            anchor_x=1.0,
            anchor_y=1.0,
            border_intel_discovered=True,
            description=f"Your starting Home Realm of {home_realm_name}.",
        )
        self.realms[home_realm.realm_id] = home_realm

        city_defs = [
            {
                "city_id": "riverbend",
                "name": "Riverbend",
                "title_desc": "Sprawling river delta hub with fertile grain fields",
                "specialty": Commodity.GRAIN.value,
                "tier": SettlementTier.TOWN,
                "pop": 1300,
                "prosperity": 60.0,
                "wealth": 1400.0,
                "traits": [CivicTrait.FREE_SYNDIC, CivicTrait.BOOMTOWN_SPECULATORS],
                "x": 0,
                "y": 0,
                "biome": "River Valley",
                "lead": ("lead_whispering_woods", "Whispering Woods", Commodity.TIMBER.value, "Dense virgin pine forest", -0.8, 0.0, "West"),
            },
            {
                "city_id": "ironcrag",
                "name": "Ironcrag",
                "title_desc": "Grim mountain fortress hollowed into rich iron veins",
                "specialty": Commodity.IRON_ORE.value,
                "tier": SettlementTier.TOWN,
                "pop": 1600,
                "prosperity": 50.0,
                "wealth": 1600.0,
                "traits": [CivicTrait.MARTIAL_LAW, CivicTrait.XENOPHOBIC_CLANS],
                "x": 0,
                "y": 2,
                "biome": "Highland Crags",
                "lead": ("lead_ash_hollow", "Ash Hollow", Commodity.IRON_ORE.value, "Highland bloomery valley of outcast smelters", -0.8, 2.0, "West"),
            },
            {
                "city_id": "saltport",
                "name": "Saltport",
                "title_desc": "Sun-bleached coastal citadel with salt pans and maritime syndicates",
                "specialty": Commodity.SALT_SPICE.value,
                "tier": SettlementTier.METROPOLIS,
                "pop": 2800,
                "prosperity": 72.0,
                "wealth": 2400.0,
                "traits": [CivicTrait.CORRUPT_CUSTOMS, CivicTrait.SMUGGLERS_COVE],
                "x": 2,
                "y": 0,
                "biome": "Coastal Estuary",
                "lead": ("lead_corsair_isle", "Corsair Isle", Commodity.TIMBER.value, "Tidal sawpit hamlet along the misty sound", 2.6, -0.7, "Southeast"),
            },
            {
                "city_id": "glenwood",
                "name": "Glenwood",
                "title_desc": "Dense timberland settlement bustling with lumber mills and smithies",
                "specialty": Commodity.TIMBER.value,
                "tier": SettlementTier.TOWN,
                "pop": 1100,
                "prosperity": 55.0,
                "wealth": 1300.0,
                "traits": [CivicTrait.FREE_SYNDIC],
                "x": 1,
                "y": 2,
                "biome": "Deep Forest",
                "lead": ("lead_mossy_vale", "Mossy Vale", Commodity.GRAIN.value, "Secluded watermill valley bound by grain treaty", 1.7, 2.6, "Northeast"),
            },
        ]

        for cdef in city_defs:
            cid = cdef["city_id"]
            spec = cdef["specialty"]

            inv = {c: rng.uniform(30.0, 70.0) for c in RAW_COMMODITIES}
            target = {c: rng.uniform(80.0, 140.0) for c in RAW_COMMODITIES}
            prod = {c: rng.uniform(1.0, 3.0) for c in RAW_COMMODITIES}
            cons = {c: rng.uniform(3.0, 8.0) for c in RAW_COMMODITIES}
            base_p = {
                Commodity.GRAIN.value: 12.0,
                Commodity.IRON_ORE.value: 30.0,
                Commodity.WEAPONS.value: 55.0,
                Commodity.TIMBER.value: 20.0,
                Commodity.SALT_SPICE.value: 40.0,
            }
            elasticity = {c: round(rng.uniform(0.9, 1.3), 2) for c in RAW_COMMODITIES}

            # Boost specialty
            inv[spec] = round(inv[spec] * 3.5, 1)
            prod[spec] = round(prod[spec] * 5.0, 1)
            target[spec] = round(target[spec] * 1.5, 1)
            base_p[spec] = max(5.0, round(base_p[spec] * 0.55, 1))

            lead_info = cdef["lead"]
            leads = [
                UnchartedLead(
                    lead_id=lead_info[0],
                    origin_city_id=cid,
                    target_biome=lead_info[3],
                    rumored_name=lead_info[1],
                    rumored_commodity=lead_info[2],
                    scout_cost=round(rng.uniform(16.0, 26.0), 1),
                    description=lead_info[3],
                    target_x=lead_info[4],
                    target_y=lead_info[5],
                    direction=lead_info[6],
                    is_rural_satellite=True,
                )
            ]

            self.cities[cid] = City(
                city_id=cid,
                name=cdef["name"],
                title_desc=cdef["title_desc"],
                x=cdef["x"],
                y=cdef["y"],
                biome=cdef["biome"],
                region_name=home_realm.name,
                realm_id=self.home_realm_id,
                realm_name=home_realm.name,
                inventory=inv,
                target_inventory=target,
                base_production=dict(prod),
                base_consumption=dict(cons),
                current_production=dict(prod),
                current_consumption=dict(cons),
                base_prices=base_p,
                current_prices=dict(base_p),
                elasticity=elasticity,
                wealth=cdef["wealth"],
                tier=cdef["tier"],
                population=cdef["pop"],
                prosperity=cdef["prosperity"],
                civic_traits=cdef["traits"],
                uncharted_leads=leads,
            )
            home_realm.city_ids.append(cid)

        # Connect cities in a ring plus 1 cross route
        city_ids = [c["city_id"] for c in city_defs]
        connections = [
            (city_ids[0], city_ids[1], "Valley Road"),
            (city_ids[1], city_ids[2], "High Crag Path"),
            (city_ids[2], city_ids[3], "Coastal March"),
            (city_ids[3], city_ids[0], "Forest Way"),
            (city_ids[0], city_ids[2], "Old Imperial Byway"),
        ]

        for c_a, c_b, rname in connections:
            rid = f"road_{c_a}_{c_b}"
            dist = round(rng.uniform(3.5, 6.5), 1)
            qual = round(rng.uniform(0.55, 0.80), 2)
            dang = round(rng.uniform(0.15, 0.38), 2)
            city_a_obj = self.cities[c_a]
            city_b_obj = self.cities[c_b]
            terrain = derive_road_terrain(city_a_obj, city_b_obj, seed)
            crossing, b_status, r_river = derive_road_crossing(city_a_obj, city_b_obj, qual, seed)
            p_status, p_base, p_fund = derive_road_pontage(crossing, b_status, city_a_obj.tier, city_b_obj.tier)
            self.roads[rid] = Road(
                road_id=rid,
                name=rname,
                city_a=c_a,
                city_b=c_b,
                distance_days=dist,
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

        # Spawn 2 procedural BORDER_GATE checkpoints guarding ungenerated Foreign Realms
        gate_specs = [
            ("gate_proc_north", "glenwood", 1.0, 3.8, "North", 1.0, 6.5),
            ("gate_proc_east", "saltport", 3.8, 0.0, "East", 6.5, 0.0),
        ]
        for idx, (gid, origin_cid, gx, gy, direction, ax, ay) in enumerate(gate_specs):
            foreign_stub = ProceduralRealmFactory.create_foreign_realm_stub(
                anchor_x=ax,
                anchor_y=ay,
                direction=direction,
                seed=seed + 300 + idx * 53,
            )
            self.realms[foreign_stub.realm_id] = foreign_stub
            g_name = ProceduralRealmFactory.generate_gate_name(rng)
            gate_node = ProceduralRealmFactory.create_border_gate_node(
                gate_id=gid,
                name=g_name,
                x=gx,
                y=gy,
                from_realm=home_realm,
                to_realm=foreign_stub,
                direction=direction,
                seed=seed + idx,
            )
            self.cities[gid] = gate_node
            self.roads[f"road_{origin_cid}_{gid}"] = Road(
                road_id=f"road_{origin_cid}_{gid}",
                name=f"The {g_name} Royal Approach",
                city_a=origin_cid,
                city_b=gid,
                distance_days=2.0,
                road_quality=0.78,
                danger_level=0.16,
                terrain_type=derive_road_terrain(self.cities[origin_cid], gate_node, seed),
                crossing_type=CrossingType.NONE,
                bridge_status=BridgeStatus.INTACT_BRIDGE,
                pontage_status=PontageStatus.FREE_UNTOLL,
            )

        from .economy import EconomyEngine
        for city in self.cities.values():
            EconomyEngine.update_all_prices(city)
            ProceduralCityFactory.register_existing_name(city.name)

    def get_city_at(self, x: float, y: float) -> Optional[City]:
        """
        Returns the City residing at or within 0.25 units of coordinate (x, y), if one exists.
        """
        for city in self.cities.values():
            if math.hypot(city.x - x, city.y - y) < 0.25:
                return city
        return None

    def get_uncharted_leads(self, city_id: str) -> List[UnchartedLead]:
        """
        Returns active off-road rural satellite leads anchored around this settlement.
        Only TOWN and METROPOLIS hubs generate 1-2 rural countryside leads (subordinate
        villages & processing mills). Villages, Outposts, and Border Gates do not sprawl.
        """
        city = self.get_city(city_id)
        if city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
            return ProceduralRuralFactory.generate_rural_leads_for_town(
                city, self, seed=self.seed or 42, max_leads=2
            )
        return [l for l in city.uncharted_leads if not l.discovered]

    def discover_frontier_city(
        self,
        origin_city_id: str,
        lead_id: Optional[str] = None,
        ledger: Any = None,
        day: int = 1,
        direction: Optional[str] = None,
        target_coords: Optional[Tuple[int, int]] = None,
        force_cluster: Optional[bool] = None,
    ) -> Tuple[City, Road]:
        """
        Blazes a trail from an existing settlement into uncharted wilderness or toward an adjacent known node.
        If target contains an existing node, closes a trade circuit loop without spawning duplicate cities.
        Otherwise, procedurally generates either a settled Regional Cluster (Case B) or an isolated Outpost (Case A).
        """
        origin = self.get_city(origin_city_id)
        lead = None

        if lead_id:
            for l in origin.uncharted_leads:
                if l.lead_id == lead_id:
                    lead = l
                    break
            if not lead:
                self.get_uncharted_leads(origin_city_id)
                for l in origin.uncharted_leads:
                    if l.lead_id == lead_id:
                        lead = l
                        break
            if not lead:
                raise ValueError(f"Uncharted lead '{lead_id}' not found in {origin.name}.")
        elif direction or target_coords:
            leads = self.get_uncharted_leads(origin_city_id)
            for l in leads:
                if direction and l.direction.lower() == direction.lower():
                    lead = l
                    break
                if target_coords and (l.target_x, l.target_y) == target_coords:
                    lead = l
                    break
            if not lead:
                if target_coords:
                    tx, ty = target_coords
                else:
                    dir_offsets = {
                        "north": (0, 1), "south": (0, -1), "east": (1, 0), "west": (-1, 0),
                        "northeast": (1, 1), "northwest": (-1, 1), "southeast": (1, -1), "southwest": (-1, -1),
                    }
                    dx, dy = dir_offsets.get(direction.lower(), (0, 1))
                    tx, ty = origin.x + dx, origin.y + dy
                lead = UnchartedLead(
                    lead_id=f"lead_{origin.city_id}_{tx}_{ty}",
                    origin_city_id=origin.city_id,
                    target_biome="",
                    rumored_name="",
                    rumored_commodity="Grain",
                    scout_cost=20.0,
                    description=f"Pathfinder expedition toward ({tx}, {ty})",
                    discovered=False,
                    target_x=tx,
                    target_y=ty,
                    direction=direction or "",
                )
                origin.uncharted_leads.append(lead)
        else:
            raise ValueError("Must provide either lead_id, direction, or target_coords.")

        if lead.discovered:
            raise ValueError(f"Frontier territory for lead '{lead.lead_id}' has already been charted.")

        lead.discovered = True

        # Calculate target coordinates
        if target_coords:
            tx, ty = target_coords
        elif lead.target_x != 0 or lead.target_y != 0:
            tx, ty = lead.target_x, lead.target_y
        elif lead.direction:
            dir_offsets = {
                "north": (0, 1), "south": (0, -1), "east": (1, 0), "west": (-1, 0),
                "northeast": (1, 1), "northwest": (-1, 1), "southeast": (1, -1), "southwest": (-1, -1),
            }
            dx, dy = dir_offsets.get(lead.direction.lower(), (0, 1))
            tx, ty = origin.x + dx, origin.y + dy
        else:
            legacy_map = {
                "lead_sylvan_glade": (-1, 0),
                "lead_deep_delve": (-1, 2),
                "lead_frostpeak": (2, 4),
                "lead_smugglers_cove": (4, 0),
            }
            tx, ty = legacy_map.get(lead.lead_id, (origin.x + 1, origin.y))

        # Check for loop closure / existing city
        existing_city = self.get_city_at(tx, ty)
        if existing_city and existing_city.city_id != origin.city_id:
            road = self.get_road_between(origin.city_id, existing_city.city_id)
            if not road:
                dist_euclid = math.hypot(tx - origin.x, ty - origin.y)
                dist_days = max(2.5, round(dist_euclid * 2.5, 1))
                mid_dist = math.hypot((origin.x + tx) / 2, (origin.y + ty) / 2)
                danger = min(0.85, max(0.20, 0.25 + mid_dist * 0.08))
                quality = max(0.20, min(0.75, 0.65 - mid_dist * 0.05))
                road_id = f"road_{origin.city_id}_{existing_city.city_id}"
                road = Road(
                    road_id=road_id,
                    name=f"The {origin.name}-{existing_city.name} Circuit Road",
                    city_a=origin.city_id,
                    city_b=existing_city.city_id,
                    distance_days=dist_days,
                    road_quality=quality,
                    danger_level=danger,
                )
                self.roads[road_id] = road
                if ledger:
                    evt = ledger.record_event(
                        day=day,
                        parent_event_id=None,
                        location_id=existing_city.city_id,
                        event_type="CIRCUIT_ROAD_BLAZED",
                        mechanical_delta={
                            "origin_city_id": origin.city_id,
                            "target_city_id": existing_city.city_id,
                            "road_id": road_id,
                            "distance_days": dist_days,
                            "danger_level": danger,
                        },
                        truth_summary=f"Pathfinders connecting {origin.name} blazed a trail into {existing_city.name} ({road.name}), establishing a new trade circuit!",
                        discovered_by_player=True,
                        actors_involved=[origin.name, existing_city.name, "Pathfinders"],
                    )
                    existing_city.set_cause("traffic", evt.event_id)
                    road.set_cause("danger_level", evt.event_id)
            return existing_city, road

        # Explicit compatibility mode if force_cluster=True is explicitly requested
        if force_cluster is True:
            gateway_city, connector_road, cluster_cities, cluster_roads = ProceduralClusterFactory.create_cluster(
                gateway_x=tx,
                gateway_y=ty,
                origin_city_id=origin.city_id,
                world=self,
                seed=self.seed or 42,
                day=day,
                gateway_name=lead.rumored_name if (lead and lead.rumored_name) else None,
                ledger=ledger,
            )
            return gateway_city, connector_road

        # Default Repurposed Outrider Scouting:
        # ALWAYS spawns a Subordinate Rural Satellite VILLAGE or OUTPOST anchored to origin_city_id
        # (New town clusters ONLY generate when crossing a BORDER_GATE into a Foreign Realm!)
        is_legacy = lead and lead.lead_id in ["lead_sylvan_glade", "lead_deep_delve", "lead_frostpeak", "lead_smugglers_cove"]
        new_city, new_road = ProceduralRuralFactory.create_rural_satellite(
            parent_town=origin,
            lead=lead,
            tx=tx,
            ty=ty,
            world=self,
            seed=self.seed or 42,
            day=day,
            ledger=ledger,
            is_legacy_lead=bool(is_legacy),
        )
        return new_city, new_road

    def tick_settlement_lifecycle(self, ledger: Any, day: int):
        """
        Diurnal tick evaluating settlement demographics, food security,
        refugee migration, and potential collapse into abandoned ruins.
        """
        for city in list(self.cities.values()):
            if city.tier == SettlementTier.BORDER_GATE:
                continue
            if city.tier == SettlementTier.ABANDONED_RUIN:
                for comm in city.current_production:
                    city.current_production[comm] = 0.0
                for comm in city.current_consumption:
                    city.current_consumption[comm] = 0.0
                for r in self.get_roads_from(city.city_id):
                    r.danger_level = min(0.95, r.danger_level + 0.01)
                continue

            grain_inv = city.inventory.get(Commodity.GRAIN.value, 0.0)
            grain_prod = city.current_production.get(Commodity.GRAIN.value, 0.0)
            grain_cons = city.current_consumption.get(Commodity.GRAIN.value, 0.0)

            # Check Martial Law emergency grain requisitioning
            if city.has_civic_trait(CivicTrait.MARTIAL_LAW) and 2.0 < grain_inv < 15.0:
                city.current_consumption[Commodity.GRAIN.value] = max(
                    1.0, round(city.base_consumption[Commodity.GRAIN.value] * 0.5, 1)
                )
                grain_cons = city.current_consumption[Commodity.GRAIN.value]

            # Frontier settlement grace period check
            grace_active = day < getattr(city, "grace_period_until_day", 0)

            # Track famine stress days (accumulates when grain is low and local production cannot cover consumption)
            if grain_inv < 5.0 and grain_prod < grain_cons:
                city.famine_stress_days += 1
            else:
                city.famine_stress_days = max(0, city.famine_stress_days - 1)

            if grace_active and city.tier == SettlementTier.OUTPOST:
                city.famine_stress_days = min(city.famine_stress_days, 9)

            famine_event_id = None
            famine_cause = city.get_cause("inventory.Grain")

            # Starvation / Famine
            if grain_inv <= 2.0:
                city.consecutive_famine_days += 1
                loss_rate = min(0.20, 0.03 * city.consecutive_famine_days)
                refugee_count = int(city.population * loss_rate)

                # Maintain population floors based on tier until demoted
                tier_floor = 25
                if city.tier == SettlementTier.METROPOLIS:
                    tier_floor = 1800
                elif city.tier == SettlementTier.TOWN:
                    tier_floor = 600
                elif city.tier == SettlementTier.VILLAGE:
                    tier_floor = 150

                refugee_count = min(refugee_count, max(0, city.population - tier_floor))
                city.population = max(tier_floor if city.tier != SettlementTier.OUTPOST else 0, city.population - refugee_count)
                city.prosperity = max(0.0, round(city.prosperity - 2.5, 1))

                neighbors = self.get_neighbors(city.city_id)
                target_neighbor = None
                if neighbors:
                    sorted_neighbors = sorted(
                        neighbors,
                        key=lambda n: self.cities[n[0]].inventory.get(Commodity.GRAIN.value, 0.0),
                        reverse=True,
                    )
                    best_id = sorted_neighbors[0][0]
                    if self.cities[best_id].tier != SettlementTier.ABANDONED_RUIN:
                        target_neighbor = self.cities[best_id]
                        target_neighbor.population += refugee_count
                        target_neighbor.prosperity = max(0.0, round(target_neighbor.prosperity - 0.8, 1))

                if ledger and refugee_count > 0:
                    famine_evt = ledger.record_event(
                        day=day,
                        parent_event_id=famine_cause,
                        location_id=city.city_id,
                        event_type="REFUGEE_WAVE",
                        mechanical_delta={
                            "famine_days": city.consecutive_famine_days,
                            "refugee_count": refugee_count,
                            "destination_id": target_neighbor.city_id if target_neighbor else None,
                            "remaining_population": city.population,
                        },
                        truth_summary=(
                            f"Prolonged food shortage in {city.name} drove {refugee_count} refugees "
                            + (f"to flee toward {target_neighbor.name}." if target_neighbor else "into the wilderness.")
                        ),
                        discovered_by_player=False,
                        actors_involved=[city.name, "Refugees"],
                    )
                    famine_event_id = famine_evt.event_id
                    city.set_cause("population", famine_event_id)
                    if target_neighbor:
                        target_neighbor.set_cause("population", famine_event_id)
            else:
                # Well-fed settlement: growth and prosperity
                city.consecutive_famine_days = 0
                growth_mult = 2.0 if city.has_civic_trait(CivicTrait.BOOMTOWN_SPECULATORS) else 1.0
                pop_growth = int(max(1, city.population * 0.005 * growth_mult))
                city.population += pop_growth
                city.prosperity = min(100.0, round(city.prosperity + 0.2, 1))

                # Check tier upgrade progression
                old_tier = city.tier
                new_tier = old_tier
                if old_tier == SettlementTier.OUTPOST and city.population >= 600 and city.prosperity >= 40.0:
                    new_tier = SettlementTier.VILLAGE
                elif old_tier == SettlementTier.VILLAGE and city.population >= 1500 and city.prosperity >= 60.0:
                    new_tier = SettlementTier.TOWN
                elif old_tier == SettlementTier.TOWN and city.population >= 3000 and city.prosperity >= 80.0:
                    new_tier = SettlementTier.METROPOLIS

                if new_tier != old_tier:
                    city.tier = new_tier
                    for c_k in city.base_production:
                        city.base_production[c_k] = round(city.base_production[c_k] * 1.25, 1)
                        city.current_production[c_k] = round(city.current_production[c_k] * 1.25, 1)
                    for c_k in city.base_consumption:
                        city.base_consumption[c_k] = round(city.base_consumption[c_k] * 1.20, 1)
                        city.current_consumption[c_k] = round(city.current_consumption[c_k] * 1.20, 1)

                    if ledger:
                        upgrade_evt = ledger.record_event(
                            day=day,
                            parent_event_id=None,
                            location_id=city.city_id,
                            event_type="CITY_GROWTH_UPGRADE",
                            mechanical_delta={
                                "old_tier": old_tier.value,
                                "new_tier": new_tier.value,
                                "population": city.population,
                                "prosperity": city.prosperity,
                            },
                            truth_summary=f"{city.name} has grown significantly, upgrading its status from {old_tier.value} to {new_tier.value}!",
                            discovered_by_player=False,
                            actors_involved=[city.name],
                        )
                        upgrade_id = upgrade_evt.event_id
                        city.set_cause("tier", upgrade_id)

                        if old_tier == SettlementTier.VILLAGE and new_tier == SettlementTier.TOWN:
                            ledger.record_event(
                                day=day,
                                parent_event_id=upgrade_id,
                                location_id=city.city_id,
                                event_type="ROYAL_TOWN_CHARTER_GRANTED",
                                mechanical_delta={"charter_status": "GRANTED", "octroi_authority": True},
                                truth_summary=f"Having grown prosperous from trade, {city.name} erected a timber tollgate and received a charter to levy gate customs.",
                                discovered_by_player=False,
                                actors_involved=[city.name, "Crown Bailiff"],
                            )
                            # Guild branch expansion into newly chartered boomtown
                            for g in self.guilds.values():
                                if city.city_id not in g.branch_city_ids and city.city_id != g.headquarters_city_id:
                                    g.branch_city_ids.append(city.city_id)
                                    ledger.record_event(
                                        day=day,
                                        parent_event_id=upgrade_id,
                                        location_id=city.city_id,
                                        event_type="GUILD_BRANCH_OPENED",
                                        mechanical_delta={"guild_id": g.guild_id, "branch_city_id": city.city_id},
                                        truth_summary=f"{g.name} established a new counting-house branch in {city.name} to finance burgeoning commerce.",
                                        discovered_by_player=False,
                                        actors_involved=[city.name, g.name],
                                    )
                                    break

            # Step-by-step tier degradation on 10 consecutive famine stress days
            # Or if outpost population collapses past critical threshold without grace protection
            if city.famine_stress_days >= 10 or (city.tier == SettlementTier.OUTPOST and city.population <= 50 and not grace_active):
                old_tier = city.tier
                new_tier = old_tier
                if old_tier == SettlementTier.METROPOLIS:
                    new_tier = SettlementTier.TOWN
                    city.population = max(1800, int(city.population * 0.70))
                    city.prosperity = max(20.0, round(city.prosperity - 15.0, 1))
                elif old_tier == SettlementTier.TOWN:
                    new_tier = SettlementTier.VILLAGE
                    city.population = max(600, int(city.population * 0.65))
                    city.prosperity = max(15.0, round(city.prosperity - 15.0, 1))
                elif old_tier == SettlementTier.VILLAGE:
                    new_tier = SettlementTier.OUTPOST
                    city.population = max(150, int(city.population * 0.60))
                    city.prosperity = max(10.0, round(city.prosperity - 15.0, 1))
                elif old_tier == SettlementTier.OUTPOST and not grace_active:
                    new_tier = SettlementTier.ABANDONED_RUIN

                if new_tier != old_tier:
                    city.tier = new_tier
                    city.famine_stress_days = 0
                    if new_tier == SettlementTier.ABANDONED_RUIN:
                        for c_k in city.current_production:
                            city.current_production[c_k] = 0.0
                        for c_k in city.current_consumption:
                            city.current_consumption[c_k] = 0.0

                        if ledger:
                            collapse_evt = ledger.record_event(
                                day=day,
                                parent_event_id=famine_event_id or famine_cause,
                                location_id=city.city_id,
                                event_type="CITY_COLLAPSED_TO_RUINS",
                                mechanical_delta={
                                    "old_tier": old_tier.value,
                                    "new_tier": SettlementTier.ABANDONED_RUIN.value,
                                    "final_population": city.population,
                                },
                                truth_summary=f"{city.name} has suffered complete civic collapse. Its hearths are cold and its walls are now an abandoned ruin overrun by bandits.",
                                discovered_by_player=False,
                                actors_involved=[city.name],
                            )
                            collapse_id = collapse_evt.event_id
                            city.set_cause("tier", collapse_id)
                            for r in self.get_roads_from(city.city_id):
                                r.danger_level = min(0.95, max(0.55, r.danger_level + 0.30))
                                r.set_cause("danger_level", collapse_id)
                    else:
                        for c_k in city.base_production:
                            city.base_production[c_k] = max(0.1, round(city.base_production[c_k] * 0.80, 1))
                            city.current_production[c_k] = max(0.1, round(city.current_production[c_k] * 0.80, 1))
                        for c_k in city.base_consumption:
                            city.base_consumption[c_k] = max(0.1, round(city.base_consumption[c_k] * 0.80, 1))
                            city.current_consumption[c_k] = max(0.1, round(city.current_consumption[c_k] * 0.80, 1))

                        if ledger:
                            degrade_evt = ledger.record_event(
                                day=day,
                                parent_event_id=famine_event_id or famine_cause,
                                location_id=city.city_id,
                                event_type="SETTLEMENT_DEGRADED",
                                mechanical_delta={
                                    "old_tier": old_tier.value,
                                    "new_tier": new_tier.value,
                                    "population": city.population,
                                    "prosperity": city.prosperity,
                                },
                                truth_summary=f"Prolonged food shortages have degraded {city.name} from a {old_tier.value} to a {new_tier.value}.",
                                discovered_by_player=False,
                                actors_involved=[city.name],
                            )
                            degrade_id = degrade_evt.event_id
                            city.set_cause("tier", degrade_id)
