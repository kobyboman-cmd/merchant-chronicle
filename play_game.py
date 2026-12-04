"""
Interactive Terminal Game for Merchant Chronicle.
Features:
- True Information Asymmetry (Stale Market Ledger & Tavern Gossip)
- Forensic Market Inquiries (Tier 1 & Tier 2 DAG investigations)
- Named Mercenary Retainers with distinct traits (Greedy, Stoic, Superstitious, Veteran)
- Day-by-Day Road Travel & Non-Combat Executive Crisis Decisions
- End-of-Month Counting-House Summary & Live AI Story Generation
"""

from __future__ import annotations
import os
import sys
import random
import time
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional, Any

# Ensure UTF-8 output across Windows consoles
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.prompt import Prompt, Confirm

from engine.models import (
    Commodity,
    City,
    Road,
    SettlementTier,
    CustomsPosture,
    CivicTrait,
    RoadTerrain,
    CrossingType,
    BridgeStatus,
    PontageStatus,
    WeatherType,
    CaravanPace,
    WagonUpgrade,
    DraftAnimalType,
    AnimalHealthStatus,
    DRAFT_ANIMAL_PROFILES,
    ActiveScoutMission,
    SubordinateRelation,
    RuralFacilityType,
    RealmEthos,
    PROCESSING_RECIPES,
    get_commodity_weight,
)
from engine.simulation import SimulationEngine
from engine.economy import EconomyEngine
from engine.speculation import ActiveTownFever
from engine.mercenaries import (
    Mercenary,
    MercenaryTrait,
    generate_city_mercenaries,
    calculate_mercenary_overhead,
)
from engine.crises import RoadCrisis, resolve_road_crisis
from engine.rivals import (
    RivalCaptain,
    RivalArchetype,
    RoadEncounter,
    resolve_road_encounter,
)
from engine.gatehouse import (
    GatehouseEngine,
    CustomsDeclaration,
    GatehouseInspection,
    BorderCrossingInspection,
    ReeveEncounter,
    RuinScavengeCheck,
)
from engine.guilds import (
    MerchantGuild,
    GuildEthos,
    GuildStanding,
    GuildContract,
    PromissoryLoan,
    calculate_borrowing_limit,
    calculate_player_net_worth,
)
from chronicler_exporter import export_chronicle_payload
from chronicler_narrator import generate_chronicle
from engine.cartographer import render_parchment_map, render_ascii_itinerary_map

console = Console()


class MerchantGameCLI:
    def __init__(self, seed: Optional[int] = None):
        self.engine = SimulationEngine(seed=seed)
        self.world = self.engine.world
        self.player = self.engine.player
        self.ledger = self.engine.ledger

        # Phase 3 Emergent Simulation: The engine's procedural DominoEngine
        # autonomously generates root shocks and condition-driven consequence cascades.

        # Local recruit pools per city
        self.city_recruits: Dict[str, List[Mercenary]] = {
            cid: generate_city_mercenaries(cid, day=1) for cid in self.world.cities
        }

        # Initial render of merchant parchment map
        try:
            render_parchment_map(self.player, current_day=self.engine.current_day)
        except Exception:
            pass

    def render_header(self):
        curr_city = self.world.get_city(self.player.current_city) if self.player.current_city else None
        if curr_city:
            traits_display = ", ".join([t.value for t in curr_city.discovered_civic_traits]) if curr_city.discovered_civic_traits else "Uncharted Governance"
            realm_tag = f" | Realm: [bold magenta]{curr_city.realm_name}[/bold magenta]" if getattr(curr_city, "realm_name", "") else ""
            curr_loc_str = f"[bold yellow]{curr_city.name}[/bold yellow] [{curr_city.x:.1f}, {curr_city.y:.1f}] ([italic cyan]{curr_city.tier.value}[/italic cyan] - {curr_city.biome}, Pop: {curr_city.population}, Traits: {traits_display}){realm_tag}"
        else:
            curr_loc_str = f"Traveling on {self.world.get_road(self.player.current_road).name}"

        wages, rations, overhead = calculate_mercenary_overhead(self.player.mercenaries)

        bank_total = sum(self.player.guild_bank_balances.values()) if hasattr(self.player, "guild_bank_balances") else 0.0
        bank_str = f" | Vault: [bold blue]{bank_total:.1f}g[/bold blue]" if bank_total > 0 else ""
        debt_str = ""
        if getattr(self.player, "active_loan", None):
            loan = self.player.active_loan
            debt_str = f" | Debt: [bold red]{loan.total_due:.1f}g (Due D{loan.due_day})[/bold red]"

        # Wagon Condition, Upgrades, & Scout Missions
        w_cond = getattr(self.player, "wagon_condition", 100.0)
        w_style = "green" if w_cond >= 75.0 else ("yellow" if w_cond >= 40.0 else "red")
        w_status = "" if w_cond >= 75.0 else (" [Worn]" if w_cond >= 40.0 else " [CRITICAL]")

        upgrade_tags = []
        if "IRON_REINFORCED_AXLES" in getattr(self.player, "wagon_upgrades", set()):
            upgrade_tags.append("Iron Axles")
        if "WAXED_CANVAS_TILT" in getattr(self.player, "wagon_upgrades", set()):
            upgrade_tags.append("Waxed Tilt")
        if "HIDDEN_SMUGGLER_COMPARTMENT" in getattr(self.player, "wagon_upgrades", set()):
            upgrade_tags.append("Smuggler Hold")
        upg_str = f" [{', '.join(upgrade_tags)}]" if upgrade_tags else ""

        scout_missions = getattr(self.player, "active_scout_missions", [])
        en_route = [m for m in scout_missions if m.status == "EN_ROUTE"]
        scout_str = ""
        if en_route:
            earliest = min(m.return_day for m in en_route)
            scout_str = f" | Scouts: [bold yellow]{len(en_route)} out (Returns D{earliest:02d})[/bold yellow]"

        # Salvus Conductus Visas & Active Tax-Farm Leases
        extras = []
        visas = getattr(self.player, "realm_visas", {})
        if visas:
            v_tags = []
            for v in visas.values():
                rem = v.days_remaining(self.engine.current_day)
                if rem < 0:
                    v_tags.append(f"[bold red]{v.realm_name} EXPIRED ({abs(rem)}d)[/bold red]")
                else:
                    v_tags.append(f"[green]{v.realm_name} ({rem}d)[/green]")
            extras.append("Visas: " + ", ".join(v_tags))

        active_leases = [l for l in getattr(self.player, "active_tax_leases", []) if l.status == "ACTIVE"]
        if active_leases:
            l_tags = [f"[yellow]{l.tax_title} ({max(0, l.expiry_day - self.engine.current_day)}d, Net {l.net_profit:+.0f}g)[/yellow]" for l in active_leases]
            extras.append("Tax Leases: " + ", ".join(l_tags))

        extra_line = ("\n" + " | ".join(extras)) if extras else ""

        da = getattr(self.player, "draft_animal", None)
        draft_line = ""
        if da:
            st_col = "green" if da.stamina >= 50.0 else ("yellow" if da.stamina >= 25.0 else "red")
            sh_col = "green" if da.shoe_condition >= 50.0 else ("yellow" if da.shoe_condition >= 25.0 else "red")
            da_tags = []
            if da.is_well_fed(self.engine.current_day):
                da_tags.append("[bold green]Well-Fed +10%[/bold green]")
            if da.thrown_shoe:
                da_tags.append("[bold red]THROWN SHOE -15%[/bold red]")
            if da.health_status == AnimalHealthStatus.FOOTSORE:
                da_tags.append("[bold yellow]FOOTSORE -30%[/bold yellow]")
            elif da.health_status == AnimalHealthStatus.LAME:
                da_tags.append("[bold red]LAME -45%[/bold red]")
            da_tag_str = (" " + " ".join(da_tags)) if da_tags else ""
            draft_line = (
                f"\nDraft: [bold]{da.name}[/bold] ({da.animal_type.value}) | "
                f"Stamina: [{st_col}]{da.stamina:.0f}%[/{st_col}] | "
                f"Shoes: [{sh_col}]{da.shoe_condition:.0f}%[/{sh_col}]{da_tag_str}"
            )

        header_text = (
            f"[bold cyan]Day {self.engine.current_day:02d}[/bold cyan] | "
            f"Location: {curr_loc_str}\n"
            f"Purse: [bold green]{self.player.gold:.1f}g[/bold green]{bank_str}{debt_str} | "
            f"Cargo: [bold]{self.player.get_inventory_weight():.1f}/{self.player.capacity:.0f} stone[/bold] | "
            f"Wagon: [bold {w_style}]{w_cond:.1f}%{w_status}[/bold {w_style}]{upg_str}{scout_str}\n"
            f"Retinue: [bold magenta]{len(self.player.mercenaries)} swords[/bold magenta] (Upkeep: {overhead:.1f}g/day)"
            f"{draft_line}"
            f"{extra_line}"
        )
        console.print(Panel(header_text, title="[bold]THE MERCHANT CHRONICLE[/bold]", border_style="cyan"))

    def render_market_board(self):
        """
        Renders market prices.
        CRITICAL: Distant cities display STALE believed data, NEVER live omniscient data!
        """
        curr_city = self.world.get_city(self.player.current_city)
        table = Table(title=f"Market Registry - {curr_city.name} Marketplace", border_style="blue")
        table.add_column("Commodity", style="bold white", width=20)
        table.add_column(f"Buy (Ask)\n[dim]({curr_city.name})[/dim]", style="bold green", justify="right")
        table.add_column(f"Sell (Bid)\n[dim](Spot Price)[/dim]", style="bold yellow", justify="right")
        table.add_column("Stock", justify="right", style="cyan")

        # Other known cities (prioritize same-realm non-gate markets, cap at 5 columns for readability)
        other_cids = [
            cid for cid in self.player.known_market_data
            if cid != curr_city.city_id and cid in self.world.cities
            and self.world.get_city(cid).tier != SettlementTier.BORDER_GATE
        ]
        other_cids.sort(key=lambda cid: (0 if self.world.get_city(cid).realm_id == curr_city.realm_id else 1, self.world.get_city(cid).name))
        other_cids = other_cids[:5]

        for cid in other_cids:
            city_name = self.world.get_city(cid).name
            info = self.player.known_market_data.get(cid, {})
            age = self.engine.current_day - info.get("last_updated_day", 0)
            src = info.get("source", "Unknown")
            col_label = f"{city_name}\n[dim]({age}d old, {src})[/dim]"
            table.add_column(col_label, justify="right", style="yellow")

        for comm in Commodity:
            c_name = comm.value
            uw = get_commodity_weight(c_name)
            comm_label = f"{c_name} ({uw:.2f}st)" if uw != 1.0 else c_name
            ask_price = curr_city.current_prices[c_name]
            disc = EconomyEngine.get_hard_coin_discount(curr_city, c_name, paid_in_hard_coin=True)
            eff_ask = ask_price * (1.0 - disc)
            if getattr(curr_city, "merchant_angered_until_day", 0) >= self.engine.current_day:
                eff_ask *= 1.20
            bid_price = ask_price
            local_ask = f"{eff_ask:.1f}g" + (f" (-{int(disc*100)}%)" if disc > 0 else "")
            local_bid = f"{bid_price:.1f}g"
            local_stock = f"{curr_city.inventory[c_name]:.0f}"

            row_cells = [comm_label, local_ask, local_bid, local_stock]
            for cid in other_cids:
                info = self.player.known_market_data.get(cid, {})
                prices = info.get("prices", {})
                believed_p = prices.get(c_name)
                if believed_p is not None:
                    row_cells.append(f"{believed_p:.1f}g")
                else:
                    row_cells.append("???")

            table.add_row(*row_cells)

        console.print(table)

    def render_inventory(self):
        table = Table(title="Caravan Wagon Inventory", border_style="green")
        table.add_column("Commodity", style="bold")
        table.add_column("Quantity", justify="right")
        table.add_column("Unit Wt", justify="right", style="dim")
        table.add_column("Total Weight (stone)", justify="right")

        has_cargo = False
        for comm, qty in self.player.inventory.items():
            if qty > 0:
                has_cargo = True
                uw = get_commodity_weight(comm)
                table.add_row(comm, f"{qty:.1f}", f"{uw:.2f}", f"{qty * uw:.1f}")

        if not has_cargo:
            table.add_row("[dim]Empty[/dim]", "0.0", "-", "0.0")

        console.print(table)

    def main_city_loop(self):
        while self.player.current_city:
            if self.engine.current_day >= 30:
                self.handle_end_of_month()
                return

            city = self.world.get_city(self.player.current_city)
            if city.tier == SettlementTier.BORDER_GATE:
                should_quit = self.border_gate_menu(city)
                if should_quit:
                    return
                continue

            console.clear()
            self.render_header()
            self.render_market_board()
            self.render_inventory()

            console.print(f"\n[italic dim]{city.title_desc}[/italic dim]")
            if hasattr(city, "has_active_crisis") and city.has_active_crisis():
                crises_list = list(city.active_crises.keys())
                if city.is_river_severed and "SEVERED_BRIDGE" not in crises_list:
                    crises_list.append("SEVERED_BRIDGE")
                console.print(
                    f"[bold red]⚠ SEASON OF FEAST (ACTIVE CRISIS):[/bold red] {', '.join(crises_list)} — "
                    f"Severe scarcity pricing active until trade equalizes supply!"
                )
            # Visible In-City Rival Captains parked in square or drinking ruined at tavern
            rivals_here = [
                r for r in getattr(self.engine, "caravans", [])
                if (getattr(r, "current_city", None) == city.city_id and getattr(r, "status", "ACTIVE") != "BANKRUPT")
                or getattr(r, "bankrupt_tavern_city_id", None) == city.city_id
            ]
            if rivals_here:
                rival_snippets = []
                for rv in rivals_here:
                    st = rv.get_standing_label() if hasattr(rv, "get_standing_label") else "NEUTRAL"
                    st_col = "bold red" if st == "BITTER_RIVAL" else ("bold green" if st == "RESPECTED_PEER" else "yellow")
                    w_txt = f"{getattr(rv, 'wagon_count', 1)} Wagon" + ("s" if getattr(rv, "wagon_count", 1) != 1 else "")
                    act_txt = rv.get_square_status_tag() if hasattr(rv, "get_square_status_tag") else "In Port"
                    rival_snippets.append(f"[{st_col}]{getattr(rv, 'captain_name', rv.name)}[/{st_col}] ({w_txt} — {act_txt})")
                console.print("[bold cyan]Parked in Square:[/bold cyan] " + " | ".join(rival_snippets))
                # Bitter rival mercenary poaching check (max once every 5 days)
                for rv in rivals_here:
                    if hasattr(rv, "is_bitter_rival") and rv.is_bitter_rival() and (self.engine.current_day - getattr(rv, "last_poach_day", -99)) >= 5:
                        rec_pool = self.city_recruits.get(city.city_id, [])
                        if len(rec_pool) > 1:
                            poached = rec_pool.pop(0)
                            rv.last_poach_day = self.engine.current_day
                            rv.guards += 1
                            console.print(f"[bold red]⚠ Bitter Rival Sabotage:[/bold red] {rv.captain_name} outbid you at the barracks and poached {poached.name}!")

            if getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.DEBT_BOUND_SATELLITE:
                disc_pct = int(round(getattr(city, "hard_coin_discount_rate", 0.40) * 100))
                console.print(
                    f"[bold yellow]✦ Subordinate Debt-Bound Village:[/bold yellow] Hard gold coin commands a "
                    f"[bold green]{disc_pct}% discount[/bold green] on raw staples! "
                    f"(Coin injected: {city.cash_injected_by_player:.0f}g / 300g toward breaking parent town monopoly)"
                )
            elif getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.FIXED_TREATY_VILLAGE:
                console.print(
                    "[bold cyan]✦ Fixed-Treaty Satellite Pact:[/bold cyan] Staple prices are locked by ancestral charter with the parent town."
                )

            active_fever: Optional[ActiveTownFever] = (
                self.engine.fever_manager.get_active_fever(city.city_id)
                if hasattr(self.engine, "fever_manager") else None
            )
            if active_fever:
                rem_days = max(0, active_fever.expiry_day - self.engine.current_day)
                console.print(
                    f"[bold magenta]✦ TOWN FEVER ({rem_days}d left): {active_fever.title}[/bold magenta] — {active_fever.subtitle}"
                )

            # Active Layover Timers Banner (parallel asynchronous orders & scouts)
            timer_parts: List[str] = []
            wo = getattr(self.player, "active_wagon_order", None)
            lo = getattr(self.player, "active_livery_order", None)
            mo = getattr(self.player, "active_mill_order", None)
            if wo:
                rem_w = max(1, wo["completion_day"] - self.engine.current_day)
                timer_parts.append(f"[yellow]Wagon:[/yellow] {wo['description']} ({rem_w}d left)")
            if lo:
                rem_l = max(1, lo["completion_day"] - self.engine.current_day)
                timer_parts.append(f"[yellow]Horse:[/yellow] {lo['description']} ({rem_l}d left)")
            if mo:
                rem_m = max(1, mo["completion_day"] - self.engine.current_day)
                timer_parts.append(f"[cyan]Mill:[/cyan] {mo['description']} ({rem_m}d left)")
            en_route_scouts = [m for m in getattr(self.player, "active_scout_missions", []) if m.status == "EN_ROUTE"]
            if en_route_scouts:
                soonest = max(1, min(m.return_day for m in en_route_scouts) - self.engine.current_day)
                timer_parts.append(f"[green]Scouts:[/green] {len(en_route_scouts)} out ({soonest}d left)")
            if timer_parts:
                console.print(Panel(
                    " | ".join(timer_parts),
                    title="[bold cyan]Active Layover Timers (Ticking in Parallel)[/bold cyan]",
                    border_style="cyan",
                ))

            is_dep_locked, _ = self.player.has_departure_lock() if hasattr(self.player, "has_departure_lock") else (False, [])
            gate_tag = " [bold red][LOCKED — Gear in Shop][/bold red]" if is_dep_locked else ""

            console.print("\n[bold yellow]What is your next enterprise?[/bold yellow]")
            console.print("  [1] Marketplace (Buy / Sell Commodities)")
            console.print("  [2] The Tavern (Road Gossip, Rural Satellite Leads & Forensic Inquiries)")
            console.print("  [3] The Barracks (Inspect Retinue & Hire Mercenaries)")
            console.print(f"  [4] Gatehouse (Select Trade Route & Depart){gate_tag}")
            console.print("  [5] Spend 1 Day in Town (Inn Rest, Shore-Leave, Hustle, Forensics & Fever)")
            console.print("  [6] Inspect Ledger & Chronicle Log")

            guilds_present = self.world.get_guilds_in_city(city.city_id)
            has_chancery_or_hall = bool(guilds_present) or city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)
            if has_chancery_or_hall:
                hall_desc = "Banking, Credit, Visas & Tax-Farming" if city.tier == SettlementTier.TOWN else "Banking, Credit & Chancery Visas"
                console.print(f"  [7] The Counting-House, Chancery & Town Hall ({hall_desc})")
            console.print("  [8] The Wheelwright's Yard & City Layover (Wagon Repairs, Upgrades, & Productive Lays)")

            has_livery = (city.tier != SettlementTier.ABANDONED_RUIN)
            if has_livery:
                console.print("  [L] Livery Stable, Farrier & Horse-Fair (Rest Draft Team, Iron Shoes, Swap Team)")

            if active_fever:
                rem_days = max(0, active_fever.expiry_day - self.engine.current_day)
                console.print(f"  [F] [bold magenta]Town Fever Exchange:[/bold magenta] {active_fever.title} ({rem_days}d left)")

            has_facility = getattr(city, "facility_type", RuralFacilityType.NONE) != RuralFacilityType.NONE
            if has_facility:
                fee, is_urban = EconomyEngine.calculate_refining_fee(city)
                tax_tag = " [red](3x Metropolis Tax!)[/red]" if is_urban else " [green](Low Rural Fee)[/green]"
                console.print(f"  [P] {city.facility_type.value} Processing Facility (Refine Raw Cargo — {fee:.0f}g, 1 Day){tax_tag}")

            console.print("  [M] Consult Parchment Itinerary Map (Open Visual Map in Browser)")
            console.print("  [Q] Retire from Mercantile Life (Quit)")

            valid_choices = ["1", "2", "3", "4", "5", "6", "8", "w", "W", "m", "M", "q", "Q"]
            if has_chancery_or_hall:
                valid_choices.extend(["7", "g", "G"])
            if has_livery:
                valid_choices.extend(["l", "L"])
            if active_fever:
                valid_choices.extend(["f", "F"])
            if has_facility:
                valid_choices.extend(["p", "P"])

            choice = Prompt.ask("\nChoose an action", choices=valid_choices, default="1")

            if choice == "1":
                self.marketplace_menu()
            elif choice == "2":
                self.tavern_menu()
            elif choice == "3":
                self.barracks_menu()
            elif choice == "4":
                if self.travel_selection_menu():
                    self.execute_travel_loop()
            elif choice == "5":
                self.rest_one_day()
            elif choice == "6":
                self.view_chronicler_log()
            elif choice in ("7", "g", "G"):
                self.counting_house_menu()
            elif choice in ("8", "w", "W"):
                self.wheelwright_menu()
            elif choice in ("l", "L") and has_livery:
                self.livery_stable_menu()
            elif choice in ("f", "F") and active_fever:
                self.town_fever_menu(active_fever)
            elif choice in ("p", "P") and has_facility:
                self.rural_processing_menu(city)
            elif choice in ("m", "M"):
                self.open_cartographer_map()
            elif choice.lower() == "q":
                console.print("\n[bold red]Merchant retired to a quiet country estate. Farewell![/bold red]")
                return

    def border_gate_menu(self, gate_city: City) -> bool:
        """
        Dedicated Fortified BORDER_GATE Checkpoint Menu:
        Allows pre-entry Border Inn intelligence, purchasing Salvus Conductus passes,
        trading contraband at the Border Yard, and initiating Papers-Please Border Crossing.
        Returns True if the player chose to Quit.
        """
        console.clear()
        self.render_header()
        self.render_inventory()

        target_realm = self.world.get_realm(gate_city.border_to_realm_id) if gate_city.border_to_realm_id else None
        is_crossed = bool(target_realm and target_realm.is_generated)
        intel_known = bool(target_realm and (target_realm.border_intel_discovered or target_realm.is_discovered))

        if target_realm and intel_known:
            bans = ", ".join(target_realm.contraband_goods) if target_realm.contraband_goods else "None"
            shorts = ", ".join(target_realm.rumored_shortages) if target_realm.rumored_shortages else "Balanced staples"
            surety_str = f"REQUIRED (Guild Standing >= 1 or {target_realm.surety_bond_amount:.0f}g refundable bond)" if target_realm.requires_guild_surety else "Not required"
            border_banner = (
                f"[bold yellow]FORTIFIED BORDER CHECKPOINT — {gate_city.name.upper()}[/bold yellow]\n"
                f"Beyond the Iron Portcullis: [bold cyan]{target_realm.name}[/bold cyan] "
                f"({target_realm.size.value} • {target_realm.wealth_tier.value} • {target_realm.ethos.value})\n"
                f"  * Salvus Conductus Visa (25d): [yellow]{round(target_realm.entry_visa_cost * 1.15, 1):.1f}g[/yellow] at Warden's Office "
                f"([dim]{target_realm.entry_visa_cost:.1f}g at Metropolis/Guild Chancery[/dim])\n"
                f"  * Guild Surety: [cyan]{surety_str}[/cyan]\n"
                f"  * Contraband Bans: [bold red]{bans}[/bold red] | Rumored Shortages: [green]{shorts}[/green]\n"
                f"  * Border Passage Status: {'[bold green]OPEN (Foreign Highways Unveiled)[/bold green]' if is_crossed else '[bold yellow]CLOSED — Present Papers to Cross & Unveil Realm[/bold yellow]'}"
            )
        else:
            border_banner = (
                f"[bold yellow]FORTIFIED BORDER CHECKPOINT — {gate_city.name.upper()}[/bold yellow]\n"
                f"High curtain walls and crossbow slits bar the road into an [italic]Unmapped Foreign Realm[/italic] ({gate_city.border_direction}).\n"
                f"[dim]Visit the Border Inn to buy foreign carters a round and learn entry paperwork, visa fees, and contraband bans before approaching the Warden![/dim]"
            )
        console.print(Panel(border_banner, border_style="yellow"))

        console.print("\n[bold yellow]Border Keep Options:[/bold yellow]")
        console.print("  [1] Border Post Trading Yard (Sell Contraband / Buy Provisions)")
        console.print("  [2] The Border Inn — Question Foreign Carters (Cost: 5g -> Learn Foreign Rules & Shortages)")
        console.print("  [3] Border Warden's Office — Purchase / Renew 25-Day Salvus Conductus Visa")
        console.print("  [4] Present Papers & Cross Border into Foreign Realm (Papers, Please Inspection)")
        console.print("  [5] Gatehouse — Depart Along Known Highways")
        console.print("  [6] The Barracks (Inspect Retinue & Hire Guards)")
        console.print("  [7] Rest One Day")
        console.print("  [8] Inspect Ledger & Chronicle Log")
        console.print("  [M] Consult Parchment Itinerary Map")
        console.print("  [Q] Retire (Quit)")

        choice = Prompt.ask("\nChoose an action", choices=["1", "2", "3", "4", "5", "6", "7", "8", "m", "M", "q", "Q"], default="2")
        if choice == "1":
            self.marketplace_menu()
        elif choice == "2":
            ok, msg, intel = GatehouseEngine.gather_border_tavern_intel(
                gate_city, self.world, self.player, self.engine.current_day, cost=5.0
            )
            if ok:
                try:
                    render_parchment_map(self.player, current_day=self.engine.current_day)
                except Exception:
                    pass
                console.print(Panel(f"[bold green]Foreign Carters' Dossier Acquired![/bold green]\n\n{msg}", title="The Border Inn", border_style="green"))
            else:
                console.print(f"[red]{msg}[/red]")
            Prompt.ask("\nPress Enter to continue")
        elif choice == "3":
            if not target_realm:
                console.print("[red]No foreign realm jurisdiction lies beyond this gate.[/red]")
                Prompt.ask("Press Enter to continue")
            else:
                ok, msg, visa = self.player.purchase_salvus_conductus(
                    target_realm.realm_id, self.world, self.ledger, self.engine.current_day
                )
                if ok:
                    try:
                        render_parchment_map(self.player, current_day=self.engine.current_day)
                    except Exception:
                        pass
                    console.print(Panel(f"[bold green]SALVUS CONDUCTUS ISSUED![/bold green]\n\n{msg}", title="Border Warden's Office", border_style="green"))
                else:
                    console.print(f"[red]{msg}[/red]")
                Prompt.ask("\nPress Enter to continue")
        elif choice == "4":
            self.border_crossing_menu(gate_city)
        elif choice == "5":
            if self.travel_selection_menu():
                self.execute_travel_loop()
        elif choice == "6":
            self.barracks_menu()
        elif choice == "7":
            self.rest_one_day()
        elif choice == "8":
            self.view_chronicler_log()
        elif choice.lower() == "m":
            self.open_cartographer_map()
        elif choice.lower() == "q":
            console.print("\n[bold red]Merchant retired to a quiet country estate. Farewell![/bold red]")
            return True
        return False

    def border_crossing_menu(self, gate_city: City):
        """
        Interactive Medieval 'Papers, Please' Border Warden Document & Cargo Inspection.
        """
        inspection: BorderCrossingInspection = GatehouseEngine.assess_border_crossing(
            gate_city, self.world, self.player, self.engine.current_day
        )
        console.clear()
        self.render_header()

        visa_disp = (
            f"[bold green]VALID (Expires Day {inspection.visa_expiry_day})[/bold green]"
            if inspection.visa_status == "VALID"
            else (
                f"[bold red]EXPIRED (Expired Day {inspection.visa_expiry_day}!)[/bold red]"
                if inspection.visa_status == "EXPIRED"
                else "[bold red]MISSING[/bold red]"
            )
        )
        if inspection.requires_guild_surety:
            surety_disp = (
                "[bold green]VERIFIED (Guild Letter / Standing >= 1)[/bold green]"
                if inspection.has_guild_surety
                else (
                    "[bold green]CASH BOND POSTED[/bold green]"
                    if inspection.has_posted_bond
                    else f"[bold yellow]REQUIRED — Post {inspection.surety_bond_amount:.0f}g Refundable Cash Bond or Guild Surety[/bold yellow]"
                )
            )
        else:
            surety_disp = "[green]Not Required[/green]"

        if inspection.contraband_found:
            contra_items = ", ".join([f"{q:.1f} {c}" for c, q in inspection.contraband_found.items()])
            contra_disp = f"[bold red]BANNED CARGO DETECTED: {contra_items}[/bold red]"
        elif inspection.contraband_rules:
            contra_disp = f"[green]Clean[/green] (Banned: {', '.join(inspection.contraband_rules)})"
        else:
            contra_disp = "[green]No active bans[/green]"

        risk, _ = inspection.calculate_smuggling_detection_risk(self.player)
        pack_prof = inspection.packing_profile or GatehouseEngine.calculate_cargo_obfuscation(
            self.player, contraband_goods=inspection.contraband_rules
        )
        if pack_prof.mod_border_smuggle < 0:
            pack_disp = f"[green]{pack_prof.label}[/green]"
        elif pack_prof.mod_border_smuggle > 0:
            pack_disp = f"[yellow]{pack_prof.label}[/yellow]"
        else:
            pack_disp = f"[dim]{pack_prof.label}[/dim]"

        console.print(Panel(
            f"[bold yellow]BORDER WARDEN DOCUMENT & CARGO INSPECTION[/bold yellow]\n"
            f"Destination Realm: [bold cyan]{inspection.target_realm_name}[/bold cyan] ({inspection.target_realm_ethos.value})\n\n"
            f"  1. Salvus Conductus Visa: {visa_disp}\n"
            f"  2. Guild Surety Vouch:    {surety_disp}\n"
            f"  3. Contraband Cargo Scan: {contra_disp}\n"
            f"  4. Realm Standing:        {'[red]HOSTILE[/red]' if inspection.realm_standing < 0 else '[green]Acceptable[/green]'}\n"
            f"  5. Wagon Packing Profile: {pack_disp}",
            title=f"Papers, Please — {gate_city.name}",
            border_style="yellow",
        ))

        console.print("\n[bold]Choose your action at the Portcullis:[/bold]")
        console.print("  [1] Present Official Documents for Legal Border Crossing")
        if inspection.requires_guild_surety and not (inspection.has_guild_surety or inspection.has_posted_bond):
            console.print(f"  [2] Post {inspection.surety_bond_amount:.0f}g Refundable Cash Surety Bond & Present Papers")
        console.print(f"  [S] Attempt Forged Manifest / Smuggler's Border Run (Detection Risk: [bold red]{risk*100:.0f}%[/bold red])")
        console.print("  [B] Turn Back to the Border Yard (Unload contraband or purchase visa)")

        choices = ["1", "s", "S", "b", "B"]
        if inspection.requires_guild_surety and not (inspection.has_guild_surety or inspection.has_posted_bond):
            choices.append("2")

        pick = Prompt.ask("\nIssue your order", choices=choices, default="1").lower()
        if pick == "b":
            return

        if pick in ("1", "2"):
            res = inspection.resolve_legal_crossing(
                self.player, gate_city, self.world, self.ledger, self.engine.current_day,
                post_cash_bond=(pick == "2"),
            )
            if res.get("success"):
                for cid in self.world.cities:
                    if cid not in self.city_recruits:
                        self.city_recruits[cid] = generate_city_mercenaries(cid, day=self.engine.current_day)
                try:
                    render_parchment_map(self.player, current_day=self.engine.current_day)
                except Exception:
                    pass
                unveiled_str = ", ".join(res.get("unveiled_cities", [])) or "Existing network"
                console.print(Panel(
                    f"[bold green]BORDER CROSSING CLEARED![/bold green]\n\n{res['message']}\n\n"
                    f"[cyan]Foreign Highways Unveiled:[/cyan] {unveiled_str}\n"
                    f"[dim]You may now depart into {res['gateway_city'].name} via the Gatehouse![/dim]",
                    title="Welcome to a New Realm",
                    border_style="green",
                ))
            else:
                if res.get("detention_days", 0) > 0:
                    for _ in range(res["detention_days"]):
                        self.engine.step_one_day(skip_crisis_check=True)
                console.print(Panel(
                    f"[bold red]BORDER CROSSING DENIED![/bold red]\n\n{res['message']}",
                    title="Papers Rejected",
                    border_style="red",
                ))
            Prompt.ask("\nPress Enter to continue")

        elif pick == "s":
            res = inspection.resolve_forged_manifest_run(
                self.player, gate_city, self.world, self.ledger, self.engine.current_day
            )
            if res.get("success"):
                for cid in self.world.cities:
                    if cid not in self.city_recruits:
                        self.city_recruits[cid] = generate_city_mercenaries(cid, day=self.engine.current_day)
                if res.get("days_added", 0) > 0:
                    for _ in range(res["days_added"]):
                        self.engine.step_one_day(skip_crisis_check=True)
                try:
                    render_parchment_map(self.player, current_day=self.engine.current_day)
                except Exception:
                    pass
                console.print(Panel(
                    f"[bold green]SMUGGLER'S BORDER RUN SUCCEEDED![/bold green]\n\n{res['message']}",
                    title="Border Evaded",
                    border_style="green",
                ))
            else:
                if res.get("detention_days", 0) > 0:
                    for _ in range(res["detention_days"]):
                        self.engine.step_one_day(skip_crisis_check=True)
                console.print(Panel(
                    f"[bold red]INTERCEPTED BY BORDER WARDENS![/bold red]\n\n{res['message']}",
                    title="Smuggling Caught",
                    border_style="red",
                ))
            Prompt.ask("\nPress Enter to continue")

    def rural_processing_menu(self, city: City):
        """
        Value-Added Processing Facility (Watermill, Charcoal Bloomery, Sawpit).
        """
        fac = city.facility_type
        recipe = PROCESSING_RECIPES.get(fac.value)
        if not recipe:
            console.print("[red]No active milling recipe available here.[/red]")
            Prompt.ask("Press Enter to continue")
            return

        while True:
            console.clear()
            self.render_header()
            fee, is_urban_taxed = EconomyEngine.calculate_refining_fee(city)
            in_comm = recipe["input_commodity"]
            out_comm = recipe["output_commodity"]
            fuel_comm = recipe["fuel_commodity"]
            fuel_ratio = recipe["fuel_ratio"]

            owned_in = self.player.inventory.get(in_comm, 0.0)
            owned_fuel = self.player.inventory.get(fuel_comm, 0.0) if fuel_comm else 9999.0
            max_by_fuel = int(owned_fuel / fuel_ratio) if (fuel_comm and fuel_ratio > 0) else int(owned_in)
            max_refine = min(int(owned_in), max_by_fuel)

            in_wt = get_commodity_weight(in_comm)
            out_wt = get_commodity_weight(out_comm)
            wt_drop = int(round((1.0 - out_wt / in_wt) * 100))

            tax_banner = (
                f"[bold red]WARNING: Metropolis Guild Milling Tax active (3x rural rate -> {fee:.1f}g)! Rural villages charge 3g–8g.[/bold red]"
                if is_urban_taxed
                else f"[bold green]Low-Tax Rural Processing Rate: {fee:.1f}g flat fee (1 Day)[/bold green]"
            )
            fuel_line = f"\n  * Fuel Required:  [yellow]{fuel_ratio:.1f} {fuel_comm}[/yellow] per unit (You carry: {owned_fuel:.1f})" if fuel_comm else ""
            console.print(Panel(
                f"[bold cyan]{fac.value.upper()} — {city.name}[/bold cyan]\n"
                f"{tax_banner}\n\n"
                f"  * Input Raw Good: [bold]{in_comm}[/bold] ({in_wt:.2f} stone/unit) — You carry: {owned_in:.1f}{fuel_line}\n"
                f"  * Refined Output: [bold green]{out_comm}[/bold green] ({out_wt:.2f} stone/unit -> [bold]-{wt_drop}% cargo weight![/bold])\n"
                f"  * Local Urban Value: Refined goods command 1.55x–1.85x raw prices in Town & Metropolis markets!",
                title="Rural Value-Added Processing",
                border_style="cyan",
            ))

            mo = getattr(self.player, "active_mill_order", None)
            if mo:
                rem_m = max(1, mo["completion_day"] - self.engine.current_day)
                console.print(
                    f"[bold yellow]Active Mill Order:[/bold yellow] {mo['description']} at {mo['city_name']} "
                    f"(Ready Day {mo['completion_day']}, {rem_m}d left). Spend days in town to collect."
                )
                Prompt.ask("\nPress Enter to return")
                break

            if max_refine <= 0:
                console.print(f"[yellow]You lack sufficient {in_comm}" + (f" or {fuel_comm} fuel" if fuel_comm else "") + " to refine a batch.[/yellow]")
                Prompt.ask("\nPress Enter to return")
                break

            qty_str = Prompt.ask(f"Enter quantity of {in_comm} to drop off for refining (Max: {max_refine}, 0 to return)", default=str(max_refine))
            if qty_str == "0":
                break
            try:
                qty = float(qty_str)
                if qty > 0:
                    ok, msg = self.player.start_mill_order(
                        city=city,
                        quantity=qty,
                        day=self.engine.current_day,
                    )
                    if ok:
                        console.print(Panel(f"[bold green]Mill Batch Dropped Off (0 Instant Days)[/bold green]\n\n{msg}", border_style="green"))
                    else:
                        console.print(f"[red]{msg}[/red]")
                    Prompt.ask("Press Enter to continue")
            except ValueError:
                console.print("[red]Invalid number.[/red]")
                Prompt.ask("Press Enter to continue")

    def marketplace_menu(self):
        city = self.world.get_city(self.player.current_city)
        while True:
            console.clear()
            self.render_header()

            market_notes = [f"City Treasury: [green]{city.wealth:.1f}g[/green]"]
            if getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.DEBT_BOUND_SATELLITE:
                disc_pct = int(round(getattr(city, "hard_coin_discount_rate", 0.40) * 100))
                market_notes.append(
                    f"[bold yellow]Hard-Coin Discount Active:[/bold yellow] [green]-{disc_pct}%[/green] on raw staples! "
                    f"Cash Injected: [bold]{city.cash_injected_by_player:.0f}g / 300g[/bold]"
                )
            elif getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.FIXED_TREATY_VILLAGE:
                market_notes.append("[cyan]Fixed-Treaty Village:[/cyan] Staple prices locked by ancestral compact.")
            if getattr(city, "merchant_angered_until_day", 0) >= self.engine.current_day:
                market_notes.append(
                    f"[bold red]HOSTILE LOCAL MERCHANTS:[/bold red] +20% purchase surcharge until Day {city.merchant_angered_until_day}!"
                )
            console.print(Panel(f"[bold cyan]MARKETPLACE - {city.name}[/bold cyan]\n" + "\n".join(market_notes)))

            self.render_market_board()
            self.render_inventory()

            console.print("\n[bold]Trade Actions:[/bold] [B]uy, [S]ell, or [R]eturn to Square")
            action = Prompt.ask("Select action", choices=["b", "B", "s", "S", "r", "R"], default="r").lower()

            if action == "r":
                break

            if action == "b":
                comm_choices = [c.value for c in Commodity]
                console.print("\nAvailable Commodities: " + ", ".join([f"[{i+1}] {c}" for i, c in enumerate(comm_choices)]))
                comm_idx = Prompt.ask("Select commodity number to buy", choices=[str(i+1) for i in range(len(comm_choices))] + ["0"], default="0")
                if comm_idx == "0":
                    continue
                chosen_comm = comm_choices[int(comm_idx) - 1]

                unit_p = city.current_prices[chosen_comm]
                disc = EconomyEngine.get_hard_coin_discount(city, chosen_comm, paid_in_hard_coin=True)
                eff_unit_p = unit_p * (1.0 - disc)
                if getattr(city, "merchant_angered_until_day", 0) >= self.engine.current_day:
                    eff_unit_p *= 1.20
                unit_wt = get_commodity_weight(chosen_comm)
                stock = city.inventory[chosen_comm]
                max_afford = int(self.player.gold / eff_unit_p) if eff_unit_p > 0 else 0
                free_stone = max(0.0, self.player.capacity - self.player.get_inventory_weight())
                max_cap = int(free_stone / unit_wt) if unit_wt > 0 else 0
                max_buyable = min(stock, max_afford, max_cap)

                disc_note = f" [green](-{int(disc*100)}% Hard-Coin Discount!)[/green]" if disc > 0 else ""
                console.print(f"\n{chosen_comm} Unit Ask: {eff_unit_p:.1f}g{disc_note} ({unit_wt:.2f} st/unit) | In Stock: {stock:.0f} | Affordable: {max_afford} | Free Space: {max_cap}")
                if max_buyable <= 0:
                    console.print("[red]Cannot purchase any units (zero stock, no space, or insufficient coin)![/red]")
                    Prompt.ask("Press Enter to continue")
                    continue

                qty_str = Prompt.ask(f"Enter quantity to buy (Max: {max_buyable:.0f})", default=str(min(5, int(max_buyable))))
                try:
                    qty = float(qty_str)
                    if qty > 0:
                        was_debt_bound = (getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.DEBT_BOUND_SATELLITE)
                        est_cost, est_unit_p = EconomyEngine.get_estimated_purchase_cost(city, chosen_comm, qty, paid_in_hard_coin=True)
                        if getattr(city, "merchant_angered_until_day", 0) >= self.engine.current_day:
                            est_cost = round(est_cost * 1.20, 2)
                            est_unit_p = round(est_unit_p * 1.20, 2)
                        success = self.player.buy_goods(chosen_comm, qty, self.world, self.ledger, self.engine.current_day)
                        if success:
                            console.print(f"[green]Successfully purchased {qty:.1f} {chosen_comm} for ~{est_cost:.1f}g (~{est_unit_p:.1f}g/unit avg)![/green]")
                            if was_debt_bound and getattr(city, "subordinate_relation", SubordinateRelation.NONE) == SubordinateRelation.EMANCIPATED:
                                try:
                                    render_parchment_map(self.player, current_day=self.engine.current_day)
                                except Exception:
                                    pass
                                console.print(Panel(
                                    f"[bold yellow]VILLAGE RESISTS TOWN MONOPOLY![/bold yellow]\n\n"
                                    f"Your flood of hard gold coin ({city.cash_injected_by_player:.0f}g) has broken {city.name}'s debt bondage!\n"
                                    f"The villagers have repudiated cheap tribute to their parent town—spiking raw commodity prices "
                                    f"in the parent town and enraging its merchant guilds against your caravan!",
                                    title="Economic Domino Cascade",
                                    border_style="yellow",
                                ))
                        else:
                            console.print("[red]Purchase rejected: invalid quantity, insufficient coin with slippage, or stock depleted.[/red]")
                except ValueError:
                    console.print("[red]Invalid number.[/red]")
                Prompt.ask("Press Enter to continue")

            elif action == "s":
                if self.player.is_in_bonded_transit(city.city_id):
                    rem_duty = self.player.bonded_remaining_duty
                    console.print(Panel(
                        f"[bold red]CUSTOMS TRANSIT SEALS AFFIXED![/bold red]\n\n"
                        f"Your cargo wagons are registered under [bold]Bonded Transit (Travers)[/bold].\n"
                        f"Lead seals prevent opening or selling cargo in {city.name}'s municipal stalls.\n"
                        f"To sell goods locally, you must unseal your cargo by paying the remaining 80% municipal import duty ([bold yellow]{rem_duty:.1f}g[/bold yellow]).\n"
                        f"[dim](If you do not unseal, you may still depart with your cargo along any outbound road without paying further duty).[/dim]",
                        title="Bonded Transit Lock",
                        border_style="yellow",
                    ))
                    if self.player.gold >= rem_duty:
                        unseal = Confirm.ask(f"Pay {rem_duty:.1f}g to break customs seals and trade freely in {city.name}?", default=False)
                        if unseal:
                            paid = self.player.pay_unseal_bonded_duty()
                            city.wealth = round(city.wealth + paid, 2)
                            console.print(f"[bold green]Seals broken! Paid {paid:.1f}g duty into city treasury. You may now sell goods.[/bold green]")
                        else:
                            Prompt.ask("Press Enter to continue")
                            continue
                    else:
                        console.print(f"[red]You do not have enough coin ({self.player.gold:.1f}g / {rem_duty:.1f}g) to unseal cargo.[/red]")
                        Prompt.ask("Press Enter to continue")
                        continue

                owned_comms = [c for c, q in self.player.inventory.items() if q > 0]
                if not owned_comms:
                    console.print("[yellow]You have no goods in your wagons to sell![/yellow]")
                    Prompt.ask("Press Enter to continue")
                    continue

                console.print("\nYour Goods: " + ", ".join([f"[{i+1}] {c} ({self.player.inventory[c]:.1f})" for i, c in enumerate(owned_comms)]))
                comm_idx = Prompt.ask("Select cargo number to sell", choices=[str(i+1) for i in range(len(owned_comms))] + ["0"], default="0")
                if comm_idx == "0":
                    continue
                chosen_comm = owned_comms[int(comm_idx) - 1]

                max_sell = self.player.inventory[chosen_comm]

                # Pre-calculate estimated sale revenue
                local_info = self.player.local_visit_purchases.get(chosen_comm)
                max_repurchase_p = None
                if local_info and local_info.get("city_id") == city.city_id and local_info.get("quantity", 0) > 0.001:
                    avg_cost = local_info["total_cost"] / max(0.001, local_info["quantity"])
                    max_repurchase_p = round(avg_cost * (1.0 - EconomyEngine.TOWN_BROKERAGE_SPREAD), 2)
                    console.print(
                        f"\n[yellow]Notice: {local_info['quantity']:.1f} units were purchased locally in {city.name} during this visit.\n"
                        f"Guild Restocking Rule: Local returns are capped at 90% of purchase price ({max_repurchase_p:.1f}g/unit).[/yellow]"
                    )

                est_rev, est_unit_p = EconomyEngine.get_estimated_sale_revenue(city, chosen_comm, max_sell, max_unit_price=max_repurchase_p)
                console.print(f"\nSelling {chosen_comm}: Spot Bid Price: ~{est_unit_p:.1f}g/unit | You own: {max_sell:.1f}")
                if city.tier == SettlementTier.OUTPOST:
                    console.print("[dim]Notice: Frontier Outpost has low coin liquidity. Sales exceeding town wealth trigger Direct Barter Settlement with surplus extraction goods at a 20% discount.[/dim]")

                qty_str = Prompt.ask(f"Enter quantity to sell (Max: {max_sell:.1f})", default=str(int(max_sell)))
                try:
                    qty = float(qty_str)
                    if qty > 0:
                        success = self.player.sell_goods(chosen_comm, qty, self.world, self.ledger, self.engine.current_day)
                        if success:
                            console.print(f"[green]Successfully sold {qty:.1f} {chosen_comm}![/green]")
                            # Check positive domino engine reactions (famine relief, forges relit, ruins revival)
                            if hasattr(self.engine, "domino") and self.engine.domino:
                                recovery_events = self.engine.domino.check_player_delivery_recovery(
                                    city=city,
                                    commodity=chosen_comm,
                                    qty_sold=qty,
                                    day=self.engine.current_day,
                                    actor_name=self.player.name,
                                )
                                for rev_evt in recovery_events:
                                    console.print(Panel(
                                        f"[bold green]{rev_evt.truth_summary}[/bold green]",
                                        title=f"Civic & Economic Recovery - {rev_evt.event_type}",
                                        border_style="green",
                                    ))
                        else:
                            console.print("[red]Sale failed.[/red]")
                except ValueError:
                    console.print("[red]Invalid number.[/red]")
                Prompt.ask("Press Enter to continue")

    def tavern_menu(self):
        city = self.world.get_city(self.player.current_city)
        while True:
            console.clear()
            self.render_header()
            panel_text = (
                f"[bold yellow]THE BOAR & BEAKER TAVERN - {city.name}[/bold yellow]\n"
                "The air is thick with roasting mutton, pipe smoke, and whispered road rumors.\n"
                "Distant travelers, carters, and guild couriers warm themselves by the hearth."
            )
            console.print(Panel(panel_text, border_style="yellow"))

            # Check for completed outrider reconnaissance reports delivered to this tavern
            delivered_reports = self.player.check_and_deliver_waiting_scout_reports(
                self.player.current_city, self.world, self.engine.current_day
            )
            if delivered_reports:
                try:
                    render_parchment_map(self.player, current_day=self.engine.current_day)
                except Exception:
                    pass
                for rep in delivered_reports:
                    c_name = self.world.get_city(rep.discovered_city_id).name if rep.discovered_city_id in self.world.cities else rep.target_name
                    console.print(Panel(
                        f"[bold green]Outrider Reconnaissance Report Delivered![/bold green]\n\n"
                        f"Your scouts have returned from the uncharted wilderness around [yellow]{rep.target_name}[/yellow].\n"
                        f"The survey confirms a viable approach to [bold cyan]{c_name}[/bold cyan]!\n"
                        f"Fresh cartography and zero-day market intelligence have been logged in your ledger.",
                        title="Tavern Outrider Return",
                        border_style="green",
                    ))

            undiscovered_leads = [
                lead for lead in self.world.get_uncharted_leads(city.city_id)
                if not getattr(lead, "is_being_scouted", False)
            ]
            active_scouts = [
                m for m in getattr(self.player, "active_scout_missions", [])
                if m.origin_city_id == city.city_id and m.status == "EN_ROUTE"
            ]

            rivals_in_town = [
                r for r in getattr(self.engine, "caravans", [])
                if (getattr(r, "current_city", None) == city.city_id and getattr(r, "status", "ACTIVE") != "BANKRUPT")
                or getattr(r, "bankrupt_tavern_city_id", None) == city.city_id
            ]

            console.print("\n[bold]Tavern Inquiries & Outland Expeditions:[/bold]")
            console.print("  [1] Buy a round of ale for traveling teamsters (Cost: 5g) -> Gather Road Gossip")
            console.print("  [2] Tier 1 Market Inquiry (Cost: 15g) -> Uncover local price shocks & immediate causes")
            console.print("  [3] Tier 2 Deep Forensic Inquiry (Cost: 40g) -> Bribe clerks & cross-reference toll manifests")
            if undiscovered_leads:
                console.print(f"  [4] Scout Off-Road Rural Satellite Villages & Mills ({len(undiscovered_leads)} lead(s) around {city.name})")
            if rivals_in_town:
                console.print(f"  [R] Approach Rival Merchant Captains in Town ({len(rivals_in_town)} captain(s) here — Size up, Gossip, or Trade)")
            if active_scouts:
                console.print(f"      [dim yellow]Notice: {len(active_scouts)} outrider party(ies) currently surveying rural lanes.[/dim yellow]")
            console.print("  [B] Return to city square")

            valid_choices = ["1", "2", "3", "b", "B"]
            if undiscovered_leads:
                valid_choices.append("4")
            if rivals_in_town:
                valid_choices.extend(["r", "R"])

            choice = Prompt.ask("\nChoose an option", choices=valid_choices, default="b")
            if choice.lower() == "b":
                break

            if choice.lower() == "r" and rivals_in_town:
                self.tavern_rival_menu(city, rivals_in_town)
                continue

            if choice == "1":
                success, summary, reports = self.player.gather_road_gossip(self.world, self.engine.current_day, cost=5.0)
                if success:
                    try:
                        render_parchment_map(self.player, current_day=self.engine.current_day)
                    except Exception:
                        pass
                    console.print(Panel(f"[bold green]Tavern Rumors Acquired![/bold green]\n{summary}", title="Road Gossip"))
                    console.print("[dim]Your ledger and itinerary map have been updated with fresh rumors and bridge intel![/dim]")
                else:
                    console.print(f"[red]{summary}[/red]")
                Prompt.ask("\nPress Enter to continue")

            elif choice in ["2", "3"]:
                tier = 1 if choice == "2" else 2
                success, summary, events = self.player.forensic_market_inquiry(
                    tier=tier, world=self.world, ledger=self.ledger, day=self.engine.current_day
                )
                if success:
                    console.print(Panel(f"[bold cyan]Forensic Report (Tier {tier})[/bold cyan]\n\n{summary}", title="Merchant Guild Intelligence"))
                    if events:
                        console.print("\n[bold]Causal Provenance Nodes Uncovered:[/bold]")
                        for e in events:
                            console.print(f"  * [bold]Day {e.day:02d}[/bold] [{e.location_id.upper()} | {e.event_type}]: {e.truth_summary}")
                    else:
                        console.print("[dim]No abnormal shocks or price collapses have struck this market recently.[/dim]")
                else:
                    console.print(f"[red]{summary}[/red]")
                Prompt.ask("\nPress Enter to continue")

            elif choice == "4" and undiscovered_leads:
                console.print(f"\n[bold cyan]Off-Road Subordinate Villages & Rural Mills Around {city.name}:[/bold cyan]")
                for idx, lead in enumerate(undiscovered_leads, 1):
                    dir_str = f" to the {lead.direction}" if lead.direction else ""
                    fac_str = f" | Rumored Facility: [bold cyan]{lead.rumored_facility}[/bold cyan]" if getattr(lead, "rumored_facility", "") else ""
                    console.print(
                        f"  [{idx}] [bold]{lead.rumored_name}[/bold]{dir_str} ({lead.target_biome}) - Raw Focus: {lead.rumored_commodity}{fac_str}\n"
                        f"      [dim]{lead.description}[/dim] (Outrider Fee: [green]{lead.scout_cost:.0f}g[/green])"
                    )
                lead_pick = Prompt.ask("\nSelect trail to scout (or [0] to cancel)", choices=[str(i) for i in range(len(undiscovered_leads) + 1)], default="0")
                if lead_pick != "0":
                    chosen_lead = undiscovered_leads[int(lead_pick) - 1]
                    success, summary, result = self.player.scout_frontier_trail(
                        chosen_lead.lead_id, self.world, self.ledger, self.engine.current_day, immediate=False
                    )
                    if success:
                        try:
                            render_parchment_map(self.player, current_day=self.engine.current_day)
                        except Exception:
                            pass
                        if isinstance(result, ActiveScoutMission):
                            console.print(Panel(
                                f"[bold cyan]Outrider Scout Dispatched![/bold cyan]\n\n{summary}\n\n"
                                f"[yellow]Target:[/yellow] {chosen_lead.rumored_name} ({chosen_lead.target_biome})\n"
                                f"[yellow]Expected Return:[/yellow] Day {result.return_day:02d} ({result.round_trip_days} days round-trip)\n"
                                f"[dim]The outrider will survey the wilderness and return to {city.name} with cartography and 0-day market intel.\n"
                                f"You may conduct business or travel while you wait.[/dim]",
                                title="Outrider Expedition",
                                border_style="cyan",
                            ))
                        else:
                            new_city, new_road = result
                            self.city_recruits[new_city.city_id] = generate_city_mercenaries(new_city.city_id, day=self.engine.current_day)
                            console.print(Panel(
                                f"[bold green]Frontier Trail Blazed![/bold green]\n\n{summary}\n\n"
                                f"[cyan]New Outpost:[/cyan] {new_city.name} ({new_city.tier.value}, Population: {new_city.population})\n"
                                f"[cyan]New Connecting Road:[/cyan] {new_road.name} ({new_road.distance_days:.1f} days, Danger: {new_road.danger_level:.2f})\n"
                                f"[dim]You can now trade with {new_city.name} or travel along this rough path from the Gatehouse![/dim]",
                                title="Frontier Discovery",
                            ))
                    else:
                        console.print(f"[red]{summary}[/red]")
                    Prompt.ask("\nPress Enter to continue")

    def barracks_menu(self):
        city = self.world.get_city(self.player.current_city)
        while True:
            console.clear()
            self.render_header()
            console.print(Panel(
                f"[bold magenta]MERCENARY GUILDHALL & BARRACKS - {city.name}[/bold magenta]\n"
                "Inspect your retinue, vet candidates with the barkeep, and manage payroll.",
                border_style="magenta",
            ))

            # Current Retinue Table
            merc_table = Table(title="Your Hired Retinue", border_style="magenta")
            merc_table.add_column("#", width=3)
            merc_table.add_column("Name", style="bold")
            merc_table.add_column("Wage", justify="right")
            merc_table.add_column("Skill", justify="center")
            merc_table.add_column("Morale", justify="center")
            merc_table.add_column("Discovered Traits", style="cyan")
            merc_table.add_column("Time Served", justify="center")
            merc_table.add_column("Specialty / Description")

            for i, m in enumerate(self.player.mercenaries, 1):
                discovered_str = ", ".join(m.discovered_traits) if m.discovered_traits else "[dim][??? Hidden][/dim]"
                hidden_count = len(m.traits) - len(m.discovered_traits)
                if hidden_count > 0 and m.discovered_traits:
                    discovered_str += f" [dim](+{hidden_count} hidden)[/dim]"

                merc_table.add_row(
                    str(i),
                    m.name,
                    f"{m.daily_wage:.1f}g",
                    f"{m.combat_skill}/10",
                    f"{m.morale}%",
                    discovered_str,
                    f"{m.days_with_player} days",
                    m.description,
                )
            console.print(merc_table)

            # Available recruits
            recruits = self.city_recruits.get(city.city_id, [])
            rec_table = Table(title=f"Mercenaries Available for Contract in {city.name}", border_style="green")
            rec_table.add_column("ID", width=3)
            rec_table.add_column("Candidate", style="bold")
            rec_table.add_column("Daily Wage", justify="right")
            rec_table.add_column("Combat Rating", style="yellow")
            rec_table.add_column("Known Traits (Fog of War)", style="cyan")
            rec_table.add_column("First Impression at the Tavern")

            for i, r in enumerate(recruits, 1):
                if r.discovered_traits:
                    known_str = ", ".join(r.discovered_traits)
                    hidden_c = len(r.traits) - len(r.discovered_traits)
                    if hidden_c > 0:
                        known_str += f" [dim](+{hidden_c} hidden)[/dim]"
                else:
                    known_str = f"[dim][??? {len(r.traits)} Hidden Traits][/dim]"

                rec_table.add_row(
                    str(i),
                    r.name,
                    f"{r.daily_wage:.1f}g",
                    f"{r.get_skill_title()} (~{r.combat_skill})",
                    known_str,
                    r.first_impression or r.description,
                )
            console.print(rec_table)

            console.print("\n[bold]Options:[/bold] [H]ire Recruit, [V]et Candidate with Barkeep (5g), [D]ismiss Mercenary, or [B]ack to City")
            cmd = Prompt.ask("Action", choices=["h", "H", "v", "V", "d", "D", "b", "B"], default="b").lower()
            if cmd == "b":
                break

            if cmd == "h":
                if not recruits:
                    console.print("[yellow]No recruits looking for work in this city today.[/yellow]")
                    Prompt.ask("Press Enter to continue")
                    continue
                rec_idx = Prompt.ask("Select recruit number to hire", choices=[str(i) for i in range(1, len(recruits) + 1)] + ["0"], default="0")
                if rec_idx != "0":
                    rec = recruits.pop(int(rec_idx) - 1)
                    self.player.hire_mercenary(rec, day=self.engine.current_day, location_id=city.city_id)
                    console.print(f"[green]Hired {rec.name} for {rec.daily_wage:.1f}g/day![/green]")
                    Prompt.ask("Press Enter to continue")

            elif cmd == "v":
                if not recruits:
                    console.print("[yellow]No recruits available to vet.[/yellow]")
                    Prompt.ask("Press Enter to continue")
                    continue
                rec_idx = Prompt.ask("Select candidate # to vet with the barkeep (5g)", choices=[str(i) for i in range(1, len(recruits) + 1)] + ["0"], default="0")
                if rec_idx != "0":
                    candidate = recruits[int(rec_idx) - 1]
                    success, summary, trait = self.player.vet_mercenary_candidate(candidate, day=self.engine.current_day, cost=5.0)
                    if success:
                        console.print(Panel(summary, title="[bold yellow]The Barkeep's Confidence[/bold yellow]", border_style="yellow"))
                    else:
                        console.print(f"[yellow]{summary}[/yellow]")
                    Prompt.ask("Press Enter to continue")

            elif cmd == "d":
                if not self.player.mercenaries:
                    console.print("[yellow]You have no mercenaries to dismiss.[/yellow]")
                    Prompt.ask("Press Enter to continue")
                    continue
                m_idx = Prompt.ask("Select mercenary # to dismiss", choices=[str(i) for i in range(1, len(self.player.mercenaries) + 1)] + ["0"], default="0")
                if m_idx != "0":
                    dismissed = self.player.dismiss_mercenary(int(m_idx) - 1, day=self.engine.current_day, location_id=city.city_id)
                    if dismissed:
                        console.print(f"[yellow]Dismissed {dismissed.name} from caravan service.[/yellow]")
                    Prompt.ask("Press Enter to continue")

    def counting_house_menu(self):
        city = self.world.get_city(self.player.current_city)
        guilds = self.world.get_guilds_in_city(city.city_id)
        if not guilds and city.tier not in (SettlementTier.TOWN, SettlementTier.METROPOLIS):
            console.print("[red]No merchant guild counting-houses or town halls operate in this settlement.[/red]")
            Prompt.ask("Press Enter to return")
            return

        guild = guilds[0] if guilds else None
        if len(guilds) > 1:
            console.clear()
            self.render_header()
            console.print(Panel(f"[bold cyan]COUNTING-HOUSES OF {city.name.upper()}[/bold cyan]", border_style="blue"))
            console.print("Select which Guildhall to enter:")
            for idx, g in enumerate(guilds, 1):
                st = self.player.get_guild_standing(g.guild_id)
                st_name = "Senior Syndic" if st == 2 else ("Associate Factor" if st == 1 else "Outsider")
                console.print(f"  [{idx}] {g.name} ({g.ethos.value}) - Standing: [bold]{st_name}[/bold]")
            g_idx = Prompt.ask("Choose guildhall", choices=[str(i) for i in range(1, len(guilds)+1)], default="1")
            guild = guilds[int(g_idx) - 1]

        while True:
            console.clear()
            self.render_header()

            if guild:
                standing = self.player.get_guild_standing(guild.guild_id)
                st_name = "Senior Syndic" if standing == 2 else ("Associate Factor" if standing == 1 else "Outsider")
                vault_bal = self.player.guild_bank_balances.get(guild.guild_id, 0.0)

                active_debt_str = "[green]None[/green]"
                if self.player.active_loan and self.player.active_loan.guild_id == guild.guild_id:
                    loan = self.player.active_loan
                    active_debt_str = f"[bold red]{loan.total_due:.1f}g due by Day {loan.due_day}[/bold red] (Principal: {loan.principal:.1f}g)"

                default_warning = ""
                if self.player.is_defaulted_debtor.get(guild.guild_id, False):
                    default_warning = "\n[bold red]⚠ NOTICE: You are branded as a DEFAULTED DEBTOR. Credit is refused and trade fees apply.[/bold red]"

                embargo_str = ""
                if guild.cartel_embargo_until >= self.engine.current_day:
                    embargo_str = f"\n[bold magenta]✦ CARTEL CORNER ACTIVE: 25% Outsider Surcharge on {guild.specialty_commodity} (Days left: {guild.cartel_embargo_until - self.engine.current_day + 1})[/bold magenta]"

                is_hq = (city.city_id == guild.headquarters_city_id)
                branch_label = "Grand Counting-House (Headquarters)" if is_hq else f"Branch Office (HQ: {guild.headquarters_city_id.title()})"

                guild_panel = (
                    f"[bold yellow]{guild.name.upper()}[/bold yellow] - {branch_label}\n"
                    f"[italic dim]\"{guild.motto}\"[/italic dim]\n"
                    f"Ethos: [cyan]{guild.ethos.value}[/cyan] | Specialty: [bold]{guild.specialty_commodity}[/bold]\n"
                    f"Your Standing: [{'bold green' if standing >= 1 else 'yellow'}]{st_name}[/] | "
                    f"Vault Safe Deposit: [bold blue]{vault_bal:.1f}g[/bold blue] (Immune to Highway Theft)\n"
                    f"Active Commercial Debt: {active_debt_str}"
                    f"{default_warning}{embargo_str}"
                )
                console.print(Panel(guild_panel, border_style="gold1"))
            else:
                console.print(Panel(
                    f"[bold yellow]{city.name.upper()} TOWN HALL & CHANCERY[/bold yellow]\n"
                    f"Municipal Bailiffs oversee tax-farming auctions and chancery dispatches for {city.realm_name}.",
                    border_style="gold1",
                ))

            console.print("\n[bold]Counting-House, Chancery & Town Hall Services:[/bold]")
            valid_choices = ["r", "R"]
            if guild:
                console.print("  [1] Letters of Credit: Safe Deposit (Move purse coin into vault)")
                console.print("  [2] Letters of Credit: Withdraw Coin (Collect gold from vault)")
                console.print("  [3] Promissory Margin Loan (12-Day Commercial Credit Line)")
                console.print("  [4] Repay Promissory Debt")
                console.print("  [5] Fast-Rider Courier Dispatch Board (Inspect Market & Road Reports)")
                console.print("  [6] Commercial Supply Contracts (Accept / Deliver Orders)")
                console.print("  [8] Request Guild Letter of Surety (Requires Standing >= 1; waives foreign border cash bonds)")
                valid_choices.extend(["1", "2", "3", "4", "5", "6", "8"])

            if city.tier == SettlementTier.METROPOLIS or guild:
                console.print("  [7] Chancery Visa Office — Purchase 25-Day Salvus Conductus for Foreign Realms")
                valid_choices.append("7")

            if city.tier == SettlementTier.TOWN:
                console.print("  [9] Town Hall Auction — 15-Day Municipal Tax-Farm Lease (Speculative Yield)")
                valid_choices.append("9")

            console.print("  [L] Regional Merchant Standings (Leaderboard of Rival Captains & Fleet Worth)")
            valid_choices.extend(["l", "L"])
            console.print("  [R] Return to City Square")

            sub_choice = Prompt.ask("\nSelect service", choices=valid_choices, default="r").lower()
            if sub_choice == "r":
                break
            elif sub_choice == "l":
                self._handle_merchant_standings()
            elif sub_choice == "1" and guild:
                self._handle_guild_deposit(guild)
            elif sub_choice == "2" and guild:
                self._handle_guild_withdraw(guild, city.city_id)
            elif sub_choice == "3" and guild:
                self._handle_guild_loan(guild)
            elif sub_choice == "4" and guild:
                self._handle_guild_repay(guild)
            elif sub_choice == "5" and guild:
                self._handle_guild_courier_board(guild)
            elif sub_choice == "6" and guild:
                self._handle_guild_contracts(guild, city.city_id)
            elif sub_choice == "7":
                self._handle_chancery_visa_office()
            elif sub_choice == "8" and guild:
                ok, msg = self.player.obtain_guild_surety_letter(guild.guild_id, self.engine.current_day)
                console.print(f"[green]✓ {msg}[/green]" if ok else f"[red]{msg}[/red]")
                Prompt.ask("Press Enter to continue")
            elif sub_choice == "9" and city.tier == SettlementTier.TOWN:
                self._handle_tax_farm_menu(city)

    def _handle_chancery_visa_office(self):
        """Chancery office for purchasing 25-day Salvus Conductus Realm Visas."""
        foreign_realms = [
            r for r in getattr(self.world, "realms", {}).values()
            if not r.is_home_realm and (r.border_intel_discovered or r.is_discovered)
        ]
        if not foreign_realms:
            console.print("[yellow]No foreign realms are currently on file at the Chancery. Visit a Border Gate Inn first to learn neighboring realm names![/yellow]")
            Prompt.ask("Press Enter to continue")
            return

        table = Table(title="Chancery Salvus Conductus (25-Day Realm Visa) Registry", border_style="cyan")
        table.add_column("#", width=3)
        table.add_column("Foreign Realm", style="bold yellow")
        table.add_column("Ethos", style="cyan")
        table.add_column("Visa Fee", justify="right", style="green")
        table.add_column("Current Status")

        for idx, r in enumerate(foreign_realms, 1):
            v = self.player.realm_visas.get(r.realm_id)
            if v and v.is_valid(self.engine.current_day):
                v_str = f"[green]Valid ({v.days_remaining(self.engine.current_day)}d left)[/green]"
            elif v:
                v_str = f"[bold red]EXPIRED ({abs(v.days_remaining(self.engine.current_day))}d ago)[/bold red]"
            else:
                v_str = "[dim]None[/dim]"
            table.add_row(str(idx), r.name, r.ethos.value, f"{r.entry_visa_cost:.1f}g", v_str)
        console.print(table)

        pick = Prompt.ask("Select realm # to purchase/renew 25-day Salvus Conductus (0 to cancel)", choices=[str(i) for i in range(len(foreign_realms) + 1)], default="0")
        if pick != "0":
            chosen = foreign_realms[int(pick) - 1]
            ok, msg, _ = self.player.purchase_salvus_conductus(
                chosen.realm_id, self.world, self.ledger, self.engine.current_day
            )
            if ok:
                try:
                    render_parchment_map(self.player, current_day=self.engine.current_day)
                except Exception:
                    pass
                console.print(f"[green]✓ {msg}[/green]")
            else:
                console.print(f"[red]{msg}[/red]")
            Prompt.ask("Press Enter to continue")

    def _handle_tax_farm_menu(self, city: City):
        """Town Hall 15-Day Municipal Tax-Farming Auction menu."""
        offer = self.player.get_town_tax_farm_offer(city, self.engine.current_day)
        active_here = [l for l in self.player.active_tax_leases if l.city_id == city.city_id and l.status == "ACTIVE"]

        if active_here:
            l = active_here[0]
            console.print(Panel(
                f"[bold yellow]ACTIVE TAX-FARM LEASE — {l.tax_title}[/bold yellow]\n"
                f"Upfront Bid Paid: {l.upfront_bid:.1f}g | Collected to Date: [green]{l.total_collected:.1f}g[/green] "
                f"| Net P&L: [{'green' if l.net_profit >= 0 else 'red'}]{l.net_profit:+.1f}g[/]\n"
                f"Days Collected: {l.days_collected}/15 (Expires Day {l.expiry_day})",
                border_style="yellow",
            ))
            Prompt.ask("Press Enter to continue")
            return

        if not offer:
            console.print("[red]No municipal tax-farming auction is open here.[/red]")
            Prompt.ask("Press Enter to continue")
            return

        console.print(Panel(
            f"[bold yellow]MUNICIPAL TAX-FARMING AUCTION — {city.name.upper()}[/bold yellow]\n\n"
            f"  * Charter Lot:       [bold cyan]{offer['tax_title']}[/bold cyan]\n"
            f"  * Lease Term:        [bold]15 Days[/bold]\n"
            f"  * Reserve Lump Sum:  [bold green]{offer['reserve_bid']:.1f}g[/bold green] (paid upfront directly into {city.name}'s treasury)\n"
            f"  * Est. Normal Yield: ~{offer['est_daily_yield']:.1f}g/day (~{offer['est_15d_yield']:.1f}g over 15 days)\n\n"
            f"[dim]Profit handsomely if {city.name}'s trade and population boom—or suffer sharp losses if famine or unrest makes tightfisted locals refuse your collectors![/dim]",
            title="Town Hall Tax Auction",
            border_style="gold1",
        ))
        bid_str = Prompt.ask(f"Enter lump-sum bid (Min: {offer['reserve_bid']:.1f}g, 0 to cancel)", default=str(offer["reserve_bid"]))
        if bid_str != "0":
            try:
                bid = float(bid_str)
                ok, msg, _ = self.player.acquire_tax_farm_lease(
                    city=city,
                    bid_amount=bid,
                    tax_title=offer["tax_title"],
                    world=self.world,
                    ledger=self.ledger,
                    day=self.engine.current_day,
                )
                if ok:
                    try:
                        render_parchment_map(self.player, current_day=self.engine.current_day)
                    except Exception:
                        pass
                    console.print(Panel(f"[bold green]Tax-Farm Charter Won![/bold green]\n\n{msg}", border_style="green"))
                else:
                    console.print(f"[red]{msg}[/red]")
            except ValueError:
                console.print("[red]Invalid bid amount.[/red]")
            Prompt.ask("Press Enter to continue")

    def _handle_guild_deposit(self, guild: MerchantGuild):
        if self.player.gold <= 0.01:
            console.print("[red]You have no gold in your traveling purse to deposit![/red]")
            Prompt.ask("Press Enter to continue")
            return
        amt_str = Prompt.ask(f"Enter amount to deposit (Max: {self.player.gold:.1f}g)", default=str(int(self.player.gold)))
        try:
            amt = float(amt_str)
            success, msg = self.player.deposit_guild_bank(guild, amt, self.engine.current_day)
            if success:
                console.print(f"[green]✓ {msg}[/green]")
            else:
                console.print(f"[red]{msg}[/red]")
        except ValueError:
            console.print("[red]Invalid number.[/red]")
        Prompt.ask("Press Enter to continue")

    def _handle_guild_withdraw(self, guild: MerchantGuild, current_city_id: str):
        bal = self.player.guild_bank_balances.get(guild.guild_id, 0.0)
        if bal <= 0.01:
            console.print("[red]No gold deposited in this guild's counting-houses.[/red]")
            Prompt.ask("Press Enter to continue")
            return
        amt_str = Prompt.ask(f"Enter amount to withdraw (Vault Balance: {bal:.1f}g)", default=str(int(bal)))
        try:
            amt = float(amt_str)
            success, msg = self.player.withdraw_guild_bank(guild, amt, current_city_id, self.engine.current_day)
            if success:
                console.print(f"[green]✓ {msg}[/green]")
            else:
                console.print(f"[red]{msg}[/red]")
        except ValueError:
            console.print("[red]Invalid number.[/red]")
        Prompt.ask("Press Enter to continue")

    def _handle_guild_loan(self, guild: MerchantGuild):
        standing = self.player.get_guild_standing(guild.guild_id)
        if standing < GuildStanding.ASSOCIATE_FACTOR:
            console.print("[red]Borrowing privileges are strictly reserved for sworn Associate Factors and Senior Syndics.[/red]")
            join = Confirm.ask(f"Would you like to petition {guild.name} for Associate Factor standing (Cost: 50g initiation tithe)?", default=False)
            if join:
                if self.player.gold >= 50.0:
                    self.player.gold -= 50.0
                    self.player.guild_standing[guild.guild_id] = GuildStanding.ASSOCIATE_FACTOR
                    console.print(f"[green]✓ Admitted to {guild.name} as Associate Factor! Commercial credit line unlocked.[/green]")
                else:
                    console.print("[red]Insufficient coin for initiation tithe (50g required).[/red]")
            Prompt.ask("Press Enter to continue")
            return

        if self.player.active_loan:
            console.print(f"[red]You already have an outstanding promissory note (#{self.player.active_loan.loan_id}: {self.player.active_loan.total_due:.1f}g due Day {self.player.active_loan.due_day}). Settle your existing debt first![/red]")
            Prompt.ask("Press Enter to continue")
            return

        limit = calculate_borrowing_limit(self.player, guild, self.world)
        rate = guild.get_interest_rate()
        due_d = self.engine.current_day + 12

        console.print(f"\nCommercial Credit Underwriting:")
        console.print(f"  * Available Credit Line: [bold green]{limit:.1f}g[/bold green]")
        console.print(f"  * Interest Rate:         [bold]{rate*100:.0f}%[/bold]")
        console.print(f"  * Term:                  [bold]12 Days (Due Day {due_d})[/bold]")
        console.print(f"  * Default Warning:       [dim red]Unpaid loans trigger immediate vault seizure and cargo fire-sale repossession at 50% valuation.[/dim red]")

        amt_str = Prompt.ask(f"\nEnter principal to borrow (1 - {limit:.0f}g, 0 to cancel)", default="0")
        try:
            amt = float(amt_str)
            if amt > 0:
                success, msg, loan = self.player.take_promissory_loan(guild, amt, self.world, self.ledger, self.engine.current_day)
                if success:
                    console.print(f"[green]✓ {msg}[/green]")
                else:
                    console.print(f"[red]{msg}[/red]")
        except ValueError:
            console.print("[red]Invalid number.[/red]")
        Prompt.ask("Press Enter to continue")

    def _handle_guild_repay(self, guild: MerchantGuild):
        if not self.player.active_loan:
            console.print("[green]You have no active loans.[/green]")
            Prompt.ask("Press Enter to continue")
            return

        loan = self.player.active_loan
        if loan.guild_id != guild.guild_id:
            console.print(f"[red]This promissory note was issued by {loan.guild_id}. It must be repaid at that guild's branch.[/red]")
            Prompt.ask("Press Enter to continue")
            return

        console.print(f"Active Promissory Note: #{loan.loan_id}")
        console.print(f"Total Due: [bold red]{loan.total_due:.1f}g[/bold red] (Due Day: {loan.due_day}, Current Day: {self.engine.current_day})")
        avail = self.player.gold + self.player.guild_bank_balances.get(guild.guild_id, 0.0)
        console.print(f"Available Funds: {avail:.1f}g (Purse: {self.player.gold:.1f}g, Vault: {self.player.guild_bank_balances.get(guild.guild_id, 0.0):.1f}g)")

        confirm = Confirm.ask("Settle debt in full now?", default=True)
        if confirm:
            success, msg = self.player.repay_promissory_loan(guild, self.ledger, self.engine.current_day)
            if success:
                console.print(f"[green]✓ {msg}[/green]")
            else:
                console.print(f"[red]{msg}[/red]")
        Prompt.ask("Press Enter to continue")

    def _handle_guild_courier_board(self, guild: MerchantGuild):
        standing = self.player.get_guild_standing(guild.guild_id)
        cost_desc = "Free for Associate Factors and Senior Syndics" if standing >= GuildStanding.ASSOCIATE_FACTOR else "8.0g registry fee for outsiders"
        console.print(f"\nFast-Rider Courier Board ({cost_desc}):")
        console.print("Guild couriers gallop between branch counting-houses, relaying fresh commodity spot prices and road conditions.")
        confirm = Confirm.ask("Inspect courier dispatches?", default=True)
        if confirm:
            success, msg = self.player.inspect_courier_board(guild, self.world, self.engine.current_day)
            if success:
                console.print(f"[green]✓ {msg}[/green]")
            else:
                console.print(f"[red]{msg}[/red]")
        Prompt.ask("Press Enter to continue")

    def _handle_guild_contracts(self, guild: MerchantGuild, current_city_id: str):
        # 1. Check turning in existing contracts
        fulfilled_any = False
        for c in list(self.player.guild_contracts):
            if not c.completed and c.target_city_id == current_city_id and c.guild_id == guild.guild_id:
                owned = self.player.inventory.get(c.commodity, 0.0)
                if owned >= c.quantity:
                    fulfill = Confirm.ask(f"Fulfill active delivery contract #{c.contract_id} ({c.quantity:.0f} {c.commodity} for +20% guild bonus)?", default=True)
                    if fulfill:
                        success, msg = self.player.complete_guild_contract(c, self.world, self.ledger, self.engine.current_day)
                        if success:
                            console.print(f"[green]✓ {msg}[/green]")
                            fulfilled_any = True
                        else:
                            console.print(f"[red]{msg}[/red]")

        # 2. View available contracts to accept
        available = [c for c in guild.active_contracts if not c.completed and not any(pc.contract_id == c.contract_id for pc in self.player.guild_contracts)]
        if not available:
            if not fulfilled_any:
                console.print("[dim]No new delivery contracts currently posted on the guild board.[/dim]")
            Prompt.ask("Press Enter to continue")
            return

        table = Table(title=f"Commercial Supply Contracts - {guild.name}", border_style="gold1")
        table.add_column("#", width=3)
        table.add_column("Commodity", style="bold yellow")
        table.add_column("Quantity", justify="right")
        table.add_column("Destination", style="cyan")
        table.add_column("Deadline", justify="center")
        table.add_column("Reward Bonus")

        for idx, c in enumerate(available, 1):
            dest_name = self.world.get_city(c.target_city_id).name if c.target_city_id in self.world.cities else c.target_city_id
            table.add_row(
                str(idx),
                c.commodity,
                f"{c.quantity:.0f} units",
                dest_name,
                f"Day {c.deadline_day} ({c.deadline_day - self.engine.current_day}d left)",
                f"+{int(c.bonus_multiplier*100)}% Market Payout + Standing",
            )
        console.print(table)

        c_choice = Prompt.ask("\nSelect contract # to accept (0 to cancel)", choices=[str(i) for i in range(len(available) + 1)], default="0")
        if c_choice != "0":
            contract = available[int(c_choice) - 1]
            success, msg = self.player.accept_guild_contract(contract, self.engine.current_day)
            if success:
                console.print(f"[green]✓ {msg}[/green]")
            else:
                console.print(f"[red]{msg}[/red]")
        Prompt.ask("Press Enter to continue")

    def travel_selection_menu(self) -> bool:
        city = self.world.get_city(self.player.current_city)
        locked, lock_reasons = self.player.has_departure_lock() if hasattr(self.player, "has_departure_lock") else (False, [])
        if locked:
            console.clear()
            self.render_header()
            console.print(Panel(
                "[bold red]DEPARTURE LOCKED — GEAR STILL IN TOWN SHOPS[/bold red]\n\n"
                + "\n".join(f"  * {r}" for r in lock_reasons)
                + "\n\n[dim]Pass time in town via [5] Spend 1 Day in Town while these timers finish in parallel, "
                "or force an emergency pull-out if a Guild loan deadline threatens.[/dim]",
                border_style="red",
            ))
            console.print("\n  [P] Emergency Override: Pull Gear Out of Shop Early (Forfeits remaining work!)")
            console.print("  [B] Return to City Square and pass time")
            pick = Prompt.ask("Choose action", choices=["p", "P", "b", "B"], default="b")
            if pick.lower() == "p":
                if Confirm.ask("Pull gear out early and forfeit unfinished repairs/stamina recovery?"):
                    _, pull_msg = self.player.pull_gear_out_early(self.engine.current_day, self.ledger)
                    console.print(Panel(f"[yellow]{pull_msg}[/yellow]", border_style="yellow"))
                    Prompt.ask("Press Enter to continue")
                else:
                    return False
            else:
                return False

        neighbors = self.world.get_neighbors(city.city_id)

        console.clear()
        self.render_header()
        route_table = Table(title=f"Outbound Roads from {city.name}", border_style="cyan")
        route_table.add_column("#", width=3)
        route_table.add_column("Destination", style="bold yellow")
        route_table.add_column("Route Name")
        route_table.add_column("Terrain Profile", style="cyan")
        route_table.add_column("Crossing / River", style="magenta")
        route_table.add_column("Span / Pontage", justify="center")
        route_table.add_column("Dist", justify="right")
        route_table.add_column("Quality", justify="center")
        route_table.add_column("Danger", justify="center")

        for idx, (target_cid, road) in enumerate(neighbors, 1):
            target_city = self.world.get_city(target_cid)
            dest_name = f"{target_city.name} [{target_city.x}, {target_city.y}]"
            danger_str = f"[red]{road.danger_level:.2f}[/red]" if road.danger_level > 0.4 else f"[green]{road.danger_level:.2f}[/green]"
            quality_str = f"[green]{road.road_quality:.2f}[/green]" if road.road_quality > 0.6 else f"[yellow]{road.road_quality:.2f}[/yellow]"
            terrain_str = road.terrain_type.value if hasattr(road.terrain_type, "value") else str(road.terrain_type)
            crossing_str = road.crossing_river_name or (road.crossing_type.value if hasattr(road.crossing_type, "value") else str(road.crossing_type))
            
            intel = self.player.knowledge.known_road_status.get(road.road_id, {}) if self.player.knowledge else {}
            b_status = intel.get("believed_bridge_status", road.bridge_status.value)
            pontage_str = f"{b_status} ({road.pontage_status.value})"

            route_table.add_row(
                str(idx),
                dest_name,
                road.name,
                terrain_str,
                crossing_str,
                pontage_str,
                f"{road.distance_days:.1f}d",
                quality_str,
                danger_str,
            )

        console.print(route_table)

        # Check if any connecting road has a destroyed bridge that player can rebuild
        destroyed_roads = [r for _, r in neighbors if r.bridge_status == BridgeStatus.DESTROYED]
        if destroyed_roads:
            timber_owned = self.player.inventory.get(Commodity.TIMBER.value, 0.0)
            console.print(f"\n[bold yellow]Wayside Engineer Notice:[/bold yellow] {len(destroyed_roads)} connecting bridge(s) have collapsed!")
            if self.player.gold >= 120.0 and timber_owned >= 8.0:
                console.print("  [R] Rebuild fallen bridge (Cost: 120g + 8 Timber -> Grants 15-Day Pontage Lease!)")

        console.print("\n[dim]Note: Road travel will advance 1 day at a time. Midpoint rivers and road crises may require executive decisions.[/dim]")
        valid_choices = [str(i) for i in range(len(neighbors) + 1)]
        if destroyed_roads:
            valid_choices.extend(["r", "R"])

        choice = Prompt.ask("\nSelect destination route # (or [0] to cancel)", choices=valid_choices, default="0")

        if choice.lower() == "r" and destroyed_roads:
            target_r = destroyed_roads[0]
            success, msg = self.player.fund_bridge_repair(target_r, self.world, self.ledger, self.engine.current_day)
            if success:
                console.print(Panel(f"[bold green]Bridge Reconstructed![/bold green]\n\n{msg}", title="Pontage Lease Granted", border_style="green"))
            else:
                console.print(f"[red]{msg}[/red]")
            Prompt.ask("\nPress Enter to continue")
            return False

        if choice == "0":
            return False

        target_cid, road = neighbors[int(choice) - 1]
        dest_name = self.world.get_city(target_cid).name

        # Pace Selection
        console.print("\n[bold]Select Caravan Pace:[/bold]")
        console.print("  [1] Steady (1.0x speed, standard hazard rate)")
        console.print("  [2] Forced March (+35% speed, +25% hazard risk, -2 morale/day)")
        console.print("  [3] Cautious (-25% speed, -40% hazard risk)")
        pace_pick = Prompt.ask("Choose pace", choices=["1", "2", "3"], default="1")
        chosen_pace = CaravanPace.STEADY
        if pace_pick == "2":
            chosen_pace = CaravanPace.FORCED_MARCH
        elif pace_pick == "3":
            chosen_pace = CaravanPace.CAUTIOUS

        # Draft Animal & Active Town Fever Warnings
        da = getattr(self.player, "draft_animal", None)
        if da and (da.stamina < 25.0 or da.thrown_shoe or da.health_status != AnimalHealthStatus.SOUND):
            console.print(
                f"[bold yellow]⚠ Stable Warning:[/bold yellow] {da.name} is {da.health_status.value} "
                f"(Stamina: {da.stamina:.0f}%, Shoes: {da.shoe_condition:.0f}%"
                + (", Thrown Shoe!" if da.thrown_shoe else "")
                + "). Consider resting at the Livery Stable before hitting the road."
            )

        active_fever = (
            self.engine.fever_manager.get_active_fever(city.city_id)
            if hasattr(self.engine, "fever_manager") else None
        )
        if active_fever and active_fever.has_open_player_position():
            console.print(
                f"[bold red]⚠ Town Fever Warning:[/bold red] You still hold open local positions in "
                f"'{active_fever.title}'. Departing town will close/liquidate them at a gate curb-side discount!"
            )

        confirm = Confirm.ask(f"Depart {city.name} for {dest_name} along {road.name} at {chosen_pace.value} pace?")
        if confirm:
            if active_fever and active_fever.has_open_player_position():
                dep_msg = active_fever.on_player_depart_city(
                    self.player, self.world, self.ledger, self.engine.current_day
                )
                if dep_msg:
                    console.print(f"[yellow]{dep_msg}[/yellow]")
            self.player.start_travel(target_cid, self.world, self.engine.current_day, pace=chosen_pace)
            return True
        return False

    def execute_travel_loop(self):
        """
        Advances the simulation day-by-day along the chosen edge.
        Prompts for executive decisions whenever a RoadCrisis triggers.
        """
        while self.player.current_road:
            road = self.world.get_road(self.player.current_road)
            dest_city = self.world.get_city(self.player.target_city)

            console.clear()
            self.render_header()

            # Travel Progress Bar
            progress = min(road.distance_days, self.player.road_progress_days)
            pct = int((progress / max(0.1, road.distance_days)) * 20)
            bar = "=" * pct + "." * (20 - pct)
            console.print(Panel(
                f"[bold cyan]Journeying along {road.name}[/bold cyan] [{road.terrain_type.value}]\n"
                f"Destination: [bold yellow]{dest_city.name}[/bold yellow] | Pace: [bold]{self.player.caravan_pace.value}[/bold] | Weather: [bold]{self.player.current_weather.value}[/bold]\n"
                f"Crossing: [magenta]{road.crossing_river_name or road.crossing_type.value}[/magenta] ({road.bridge_status.value} - {road.pontage_status.value})\n"
                f"Progress: [{bar}] {progress:.1f} / {road.distance_days:.1f} days\n"
                f"Road Quality: {road.road_quality:.2f} | Danger: {road.danger_level:.2f}",
                title=f"Travel - Day {self.engine.current_day:02d}",
                border_style="yellow"
            ))

            # Step 1 day
            telemetry = self.engine.step_one_day(skip_crisis_check=False)
            crisis: Optional[RoadCrisis] = telemetry.get("road_crisis")
            road_encounter: Optional[RoadEncounter] = telemetry.get("road_encounter")

            if crisis:
                self.handle_interactive_road_crisis(crisis, road)

            if road_encounter:
                self.handle_interactive_road_encounter(road_encounter)

            if getattr(self.player, "stranded_breakdown", None):
                self.handle_interactive_breakdown(road)

            if telemetry.get("player_arrived"):
                dest = self.world.get_city(self.player.current_city)
                self.handle_interactive_arrival(dest)
                break
            else:
                time.sleep(0.4)

    def handle_interactive_arrival(self, dest_city: City):
        console.clear()
        self.render_header()
        try:
            render_parchment_map(self.player, current_day=self.engine.current_day)
        except Exception:
            pass
        tier = dest_city.tier

        if tier == SettlementTier.BORDER_GATE:
            console.print(Panel(
                f"[bold yellow]FORTIFIED BORDER KEEP: {dest_city.name.upper()}[/bold yellow]\n\n"
                f"Massive stone gate towers and iron portcullises command the sovereign frontier.\n"
                f"Customs bailiffs leave your wagons unmolested on the domestic yard side.\n"
                f"[dim]Visit the Border Inn to question foreign carters for visa & contraband rules before presenting papers to cross![/dim]",
                title="Frontier Keep Arrival",
                border_style="yellow",
            ))
            Prompt.ask("\nPress Enter to enter the border yard")
            return

        if tier == SettlementTier.OUTPOST:
            console.print(Panel(
                f"[bold green]FRONTIER OUTPOST: {dest_city.name.upper()}[/bold green]\n\n"
                f"You ride past the rough log palisade without stone walls, iron portcullis, or customs clerks.\n"
                f"[bold]Gate Tax:[/bold] [green]0 gold (Free Entry)[/green]\n"
                f"[dim]The frontier barter economy is active: this extraction camp has low gold liquidity,\n"
                f"and large cargo sales will be settled in direct barter using local surplus extraction goods.[/dim]",
                title="Frontier Camp Arrival",
                border_style="green",
            ))
            Prompt.ask("\nPress Enter to enter the outpost")
            return

        if tier == SettlementTier.ABANDONED_RUIN:
            total_combat = sum(getattr(m, "combat_skill", 4) for m in self.player.mercenaries)
            console.print(Panel(
                f"[bold red]ABANDONED RUIN: {dest_city.name.upper()}[/bold red]\n\n"
                f"The masonry walls have crumbled, and weeds choke the shattered plaza. No market or clerks remain.\n"
                f"Your mercenary retinue conducts an immediate perimeter security sweep (Combat Rating: [bold]{total_combat}[/bold]).",
                title="Ruin Hazard Check",
                border_style="red",
            ))
            Prompt.ask("\nPress Enter to conduct salvage reconnaissance")
            return

        if tier == SettlementTier.VILLAGE:
            has_cargo = self.player.get_inventory_weight() > 0.001
            if not has_cargo:
                console.print(Panel(
                    f"[bold green]VILLAGE: {dest_city.name.upper()}[/bold green]\n\n"
                    f"With an empty wagon, you ride freely onto the village green with zero toll.",
                    title="Village Arrival",
                    border_style="green",
                ))
                Prompt.ask("\nPress Enter to enter the village green")
                return

            standing = self.player.village_standing.get(dest_city.city_id, 0)
            is_xeno = dest_city.has_civic_trait(CivicTrait.XENOPHOBIC_CLANS)

            if standing >= 1 and not is_xeno:
                console.print(Panel(
                    f"[bold green]VILLAGE REEVE GREETING - {dest_city.name.upper()}[/bold green]\n\n"
                    f"The Village Reeve tips his hat as your wagon rattles onto the cobbles:\n"
                    f"[italic]'Welcome back, merchant! Your past fair trade is remembered here. The village green is yours!'[/italic]\n\n"
                    f"[bold]Customary Gift:[/bold] [green]Waived (Reputation Standing: {standing})[/green]",
                    title="Village Hospitality",
                    border_style="green",
                ))
                Prompt.ask("\nPress Enter to open trading on the green")
                return

            fee_gold = 10.0 if is_xeno else 5.0
            xeno_note = "\n[red]Notice: Xenophobic Clans rule this village. The Reeve is deeply suspicious of outsiders.[/red]" if is_xeno else ""

            while True:
                console.clear()
                self.render_header()
                console.print(Panel(
                    f"[bold yellow]THE VILLAGE REEVE - {dest_city.name.upper()}[/bold yellow]\n\n"
                    f"Before the village elders permit you to open your wagon tarps on the common green,\n"
                    f"the Village Reeve steps forward with a wooden hospitality bowl.{xeno_note}\n\n"
                    f"To trade here, customary tradition calls for a modest hospitality offering.",
                    title="Village Green Checkpoint",
                    border_style="yellow",
                ))

                console.print("\n[bold]Select an offering for the Village Elders:[/bold]")
                console.print(f"  [1] Pay customary hospitality gift in coin ({fee_gold:.0f}g)")
                console.print("  [2] Offer 1 unit of Grain or Salt/Spice from your cargo")
                console.print("  [3] Speak with the Reeve (Persuasion check / Silver-Tongued retinue)")
                console.print("  [4] Turn wagon around and depart")

                choice = Prompt.ask("\nChoose your action", choices=["1", "2", "3", "4"], default="1")
                if choice == "1":
                    cost = min(self.player.gold, fee_gold)
                    self.player.gold = round(self.player.gold - cost, 2)
                    dest_city.wealth = round(dest_city.wealth + cost, 2)
                    self.player.village_standing[dest_city.city_id] = self.player.village_standing.get(dest_city.city_id, 0) + 1
                    console.print(f"[green]Paid {cost:.1f}g to the Reeve. The village green is now open for trade![/green]")
                    Prompt.ask("Press Enter to continue")
                    break
                elif choice == "2":
                    food_comm = "Grain" if self.player.inventory.get("Grain", 0) >= 1.0 else ("Salt/Spice" if self.player.inventory.get("Salt/Spice", 0) >= 1.0 else None)
                    if not food_comm:
                        console.print("[red]You have no Grain or Salt/Spice in your cargo wagon to offer![/red]")
                        Prompt.ask("Press Enter to continue")
                        continue
                    self.player.inventory[food_comm] -= 1.0
                    dest_city.inventory[food_comm] = round(dest_city.inventory.get(food_comm, 0) + 1.0, 1)
                    self.player.village_standing[dest_city.city_id] = self.player.village_standing.get(dest_city.city_id, 0) + 1
                    console.print(f"[green]Presented 1 unit of {food_comm} to the Reeve. The village green is open![/green]")
                    Prompt.ask("Press Enter to continue")
                    break
                elif choice == "3":
                    has_silver = any("Silver-Tongued" in getattr(m, "traits", []) for m in self.player.mercenaries)
                    success_chance = 0.85 if has_silver else (0.35 if is_xeno else 0.60)
                    if random.random() < success_chance:
                        self.player.village_standing[dest_city.city_id] = self.player.village_standing.get(dest_city.city_id, 0) + 1
                        console.print("[bold green]Success! Your diplomatic persuasion won over the elders. The fee is waived![/bold green]")
                        Prompt.ask("Press Enter to continue")
                        break
                    else:
                        console.print("[red]The Reeve frowns sternly: 'Words do not fill our granary or mend our mill, merchant.'[/red]")
                        Prompt.ask("Press Enter to continue")
                elif choice == "4":
                    console.print("[yellow]You hitch up your team and prepare to depart.[/yellow]")
                    Prompt.ask("Press Enter to continue")
                    break
            return

        # Tier is TOWN or METROPOLIS: Full Gatehouse Checkpoint + Expired Salvus Conductus Check
        pending_enc = getattr(self.player, "pending_arrival_encounter", None)
        if isinstance(pending_enc, GatehouseInspection) and getattr(pending_enc, "expired_visa", False):
            console.print(Panel(
                f"[bold red]CHANCERY DETENTION: EXPIRED SALVUS CONDUCTUS![/bold red]\n\n"
                f"Gate clerks in {dest_city.name} flagged your expired Salvus Conductus for {pending_enc.expired_visa_realm_name}!\n"
                f"[yellow]Fine Assessed:[/yellow] {pending_enc.expired_visa_fine:.1f}g | "
                f"[yellow]Gate Detention:[/yellow] +{pending_enc.expired_visa_detention_days} day(s)\n"
                f"[dim]Renew your Salvus Conductus at a Metropolis Chancery, Guildhall, or Border Warden's Office.[/dim]",
                title="Expired Foreign Visa Penalty",
                border_style="red",
            ))
            for _ in range(getattr(pending_enc, "expired_visa_detention_days", 0)):
                self.engine.step_one_day(skip_crisis_check=True)
            Prompt.ask("\nPress Enter to continue to gate clearance")

        inspection: Optional[GatehouseInspection] = GatehouseEngine.assess_arrival(
            dest_city, self.player, self.player.inventory, self.engine.current_day
        )

        has_cargo = self.player.get_inventory_weight() > 0.001
        if not has_cargo:
            console.print(Panel(
                f"[bold green]{dest_city.name.upper()} GATEHOUSE[/bold green]\n\n"
                f"The customs guards glance at your empty wagon beds and wave you through the portcullis without fee.",
                title="Gatehouse Clearance",
                border_style="green",
            ))
            Prompt.ask("\nPress Enter to enter the city")
            return

        if not inspection or not inspection.items:
            return

        while True:
            console.clear()
            self.render_header()

            # Fog-of-War customs intel
            intel = self.player.known_market_data.get(dest_city.city_id, {})
            known_posture = intel.get("known_customs_posture", "UNKNOWN")
            intel_day = intel.get("customs_intel_day", 0)
            staleness = self.engine.current_day - intel_day
            src = intel.get("customs_intel_source", "Unreported")

            if known_posture == "UNKNOWN":
                posture_display = "[bold red]UNKNOWN[/bold red] [dim](No recent reports from teamsters)[/dim]"
            else:
                posture_display = f"[bold cyan]{known_posture}[/bold cyan] [dim]({staleness}d old via {src})[/dim]"

            # Itemized Tariff Table
            toll_table = Table(title=f"Official Customs Manifest - {dest_city.name} Gatehouse", border_style="cyan")
            toll_table.add_column("Commodity", style="bold")
            toll_table.add_column("Cargo Qty", justify="right")
            toll_table.add_column("Charter Base", justify="right")
            toll_table.add_column("Duty Rate", justify="center")
            toll_table.add_column("Line Toll", justify="right", style="yellow")
            toll_table.add_column("Exemption / Surcharge Notes", style="dim")

            for item in inspection.items:
                toll_table.add_row(
                    item.commodity,
                    f"{item.quantity:.1f}",
                    f"{item.base_price:.1f}g",
                    f"{item.tariff_rate * 100:.0f}%",
                    f"{item.line_toll:.1f}g",
                    item.exemption_reason or "Standard Charter Duty",
                )

            console.print(toll_table)

            pass_str = " [green](Safe-Conduct 50% Active)[/green]" if inspection.has_safe_conduct else ""
            pack_prof = GatehouseEngine.calculate_cargo_obfuscation(self.player)
            if pack_prof.mod_70 < 0:
                pack_style = "green"
            elif pack_prof.mod_70 > 0:
                pack_style = "yellow"
            else:
                pack_style = "dim"
            console.print(Panel(
                f"[bold]Total Nominal Gate Duty:[/bold] [bold yellow]{inspection.effective_nominal_toll:.1f}g[/bold yellow]{pass_str}\n"
                f"[bold]Known Customs Posture:[/bold] {posture_display}\n"
                f"[bold]Packing Profile:[/bold] [{pack_style}]{pack_prof.label}[/{pack_style}]\n"
                f"[dim]Wagon Cargo Weight: {self.player.get_inventory_weight():.1f} stone | Your Purse: {self.player.gold:.1f}g[/dim]",
                title=f"Customs Assessment - {dest_city.name}",
                border_style="yellow",
            ))

            console.print("\n[bold]Select your customs action:[/bold]")
            console.print("  [1] Declare 100% Honest Cargo Manifest (0% audit risk, full statutory toll)")
            console.print("  [2] Declare 70% Customary Merchant Under-Report (Polite merchant lie)")
            console.print("  [3] Declare 40% Aggressive Under-Declaration (High suspicion; axle-weight scrutiny)")
            console.print("  [4] Halt at Wayside Camp & Scout Gatehouse (Cost: 5g + 0.5 Days) -> Reveals exact live posture")
            console.print("  [5] Pay In-Kind Prisage (Transfers cargo units directly into city stocks)")
            if dest_city.tier == SettlementTier.METROPOLIS:
                console.print("  [6] Purchase 30-Day Safe-Conduct Charter (Cost: 150g -> Halves all gate duties for 30 days)")
            console.print("  [T] Bonded Transit (Travers): Pay 20% road toll, seals affixed (market sales locked)")
            console.print("  [W] Wayside Ring-Road Bypass: Skips gatehouse entirely (0g toll, cannot visit city; blocked in Crags)")
            console.print("  [S] Smuggler's Bypass: Dangerous goat-track detour (0g toll, +1 day, -10% wagon wear, patrol risk)")
            console.print("  [B] Turn wagon around and depart without entering")

            choices = ["1", "2", "3", "4", "5", "t", "T", "w", "W", "s", "S", "b", "B"]
            if dest_city.tier == SettlementTier.METROPOLIS:
                choices.append("6")

            action = Prompt.ask("\nIssue your declaration", choices=choices, default="1")
            if action.lower() == "b":
                console.print("[yellow]You turned the team around and departed the gatehouse.[/yellow]")
                Prompt.ask("Press Enter to continue")
                return

            if action.lower() == "t":
                res = inspection.resolve_bonded_transit(self.player, dest_city, self.ledger, self.engine.current_day)
                if not res.get("success"):
                    console.print(f"[red]Insufficient coin ({self.player.gold:.1f}g) to pay the 20% road toll ({res.get('toll_cost', 0):.1f}g).[/red]")
                    Prompt.ask("Press Enter to continue")
                    continue
                else:
                    console.print(Panel(
                        f"[bold green]BONDED TRANSIT (TRAVERS) GRANTED![/bold green]\n\n"
                        f"Paid 20% road-maintenance toll: [bold yellow]{res['toll_paid']:.1f}g[/bold yellow]\n"
                        f"Customs bailiffs affixed lead seals to your cargo wagon tailgates.\n"
                        f"You may freely enter {dest_city.name} to visit the tavern, recruit guards, consult guilds, or repair wagons.\n"
                        f"[bold yellow]Municipal marketplace selling is locked[/bold yellow] unless you unseal cargo by paying the remaining 80% duty ({res['remaining_duty']:.1f}g).\n"
                        f"[dim]Seals will automatically clear upon outbound road departure.[/dim]",
                        title="Bonded Transit Cleared",
                        border_style="green",
                    ))
                    Prompt.ask("Press Enter to enter the city")
                    return

            elif action.lower() == "w":
                res = inspection.resolve_ring_road_bypass(self.player, dest_city, self.ledger, self.engine.current_day)
                if not res.get("success"):
                    console.print(Panel(
                        f"[bold red]{res.get('message')}[/bold red]",
                        title="Compulsory Road Law (Straßenzwang)",
                        border_style="red",
                    ))
                    Prompt.ask("Press Enter to continue")
                    continue
                else:
                    console.print(Panel(
                        f"[bold green]WAYSIDE RING-ROAD BYPASS COMPLETED![/bold green]\n\n"
                        f"Your caravan detoured along the common perimeter road outside the fortified walls of {dest_city.name}.\n"
                        f"Paid [bold yellow]0.0g[/bold yellow] toll. You bypass the city gatehouse entirely and remain outside the walls.",
                        title="Ring-Road Detour",
                        border_style="green",
                    ))
                    Prompt.ask("Press Enter to proceed to road departure")
                    return

            elif action.lower() == "s":
                res = inspection.resolve_smuggler_bypass(self.player, dest_city, self.ledger, self.engine.current_day)
                if res.get("caught"):
                    confisc_str = ", ".join([f"{q:.1f} {c}" for c, q in res.get("confiscated", {}).items()]) if res.get("confiscated") else "None"
                    console.print(Panel(
                        f"[bold red]SMUGGLER BYPASS INTERCEPTED: PATROL AMBUSH![/bold red]\n\n"
                        f"Mounted outriders spotted your caravan crawling through the ravine goat tracks!\n"
                        f"Assessed 200% Contraband Penalty: [bold red]{res.get('penalty', 0):.1f}g[/bold red]\n"
                        f"Cash Paid: {res.get('paid_cash', 0):.1f}g | Confiscated Cargo: {confisc_str}\n"
                        f"Wagon damage from boulder scree: [red]-{res.get('wear_penalty', 0):.1f}%[/red]",
                        title="Contraband Interception",
                        border_style="red",
                    ))
                else:
                    self.engine.step_day(self.player)
                    console.print(Panel(
                        f"[bold green]SMUGGLER BYPASS SUCCESS![/bold green]\n\n"
                        f"Your teamsters carefully guided the wagons through treacherous ravines and dried washouts.\n"
                        f"Evaded all gate customs! Saved [bold yellow]{inspection.effective_nominal_toll:.1f}g[/bold yellow] duty.\n"
                        f"Wagon wear from boulder trails: [yellow]-{res.get('wear_penalty', 0):.1f}%[/yellow] | Travel delay: [dim]+1 Day[/dim]",
                        title="Outlaw Pass Traversed",
                        border_style="green",
                    ))
                Prompt.ask("Press Enter to proceed to road departure")
                return

            if action in ["1", "2", "3"]:
                decl = CustomsDeclaration.FULL_100 if action == "1" else (CustomsDeclaration.CUSTOMARY_70 if action == "2" else CustomsDeclaration.AGGRESSIVE_40)
                res = inspection.resolve_declaration(self.player, dest_city, self.ledger, self.engine.current_day, decl)
                pack_note_str = f"\n[italic cyan]{res['packing_note']}[/italic cyan]" if res.get("packing_note") else ""
                if not res.get("caught"):
                    console.print(Panel(
                        f"[bold green]CUSTOMS CLEARANCE GRANTED![/bold green]\n\n"
                        f"The customs sergeant stamped your manifest under {decl.value} declaration.\n"
                        f"Paid [bold yellow]{res.get('paid_gold', 0):.1f}g[/bold yellow] duty into the city treasury.\n"
                        f"The heavy iron portcullis raises and your wagons enter {dest_city.name}.{pack_note_str}",
                        title="Gatehouse Passed",
                        border_style="green",
                    ))
                else:
                    blind_msg = "\n[bold red]WARNING: You walked blindly into an unannounced CRACKDOWN due to missing/outdated intelligence![/bold red]" if res.get("blind_crackdown") else ""
                    confisc_str = ", ".join([f"{q:.1f} {c}" for c, q in res.get("confiscated", {}).items()]) if res.get("confiscated") else "None"
                    console.print(Panel(
                        f"[bold red]CUSTOMS AUDIT TRIGGERED: UNDER-DECLARATION CAUGHT![/bold red]\n\n"
                        f"Guards unhitched the wagons and weighed the axles. The manifest discrepancy was uncovered!{pack_note_str}\n"
                        f"Evaded Tariff: [yellow]{res.get('evaded_duty', 0):.1f}g[/yellow] | Punitive Fine (1.5x): [red]{res.get('punitive_fine', 0):.1f}g[/red]\n"
                        f"Total Penalty: [bold red]{res.get('total_due', 0):.1f}g[/bold red]\n"
                        f"Cash Paid: {res.get('paid_cash', 0):.1f}g | Confiscated Cargo: {confisc_str}{blind_msg}",
                        title="Customs Seizure & Penalty",
                        border_style="red",
                    ))
                Prompt.ask("Press Enter to enter the city")
                return

            elif action == "4":
                success, summary, info = self.player.scout_wayside_customs(dest_city, self.engine.current_day, cost=5.0)
                if success:
                    console.print(Panel(
                        f"[bold green]WAYSIDE CAMP SCOUTING REPORT[/bold green]\n\n"
                        f"{summary}\n\n"
                        f"[bold]Confirmed Live Posture:[/bold] [bold cyan]{info.get('posture')}[/bold cyan]",
                        title="Customs Intelligence",
                        border_style="green",
                    ))
                else:
                    console.print(f"[red]{summary}[/red]")
                Prompt.ask("Press Enter to re-evaluate your gate declaration")

            elif action == "5":
                res = inspection.resolve_pay_in_kind(self.player, dest_city, self.ledger, self.engine.current_day)
                trans_str = ", ".join([f"{q:.1f} {c}" for c, q in res.get("transferred", {}).items()])
                console.print(Panel(
                    f"[bold green]PRISAGE SETTLED IN KIND![/bold green]\n\n"
                    f"The customs clerk drew physical goods from your wagon beds:\n"
                    f"[yellow]{trans_str}[/yellow]\n"
                    f"Satisfied statutory charter requirements. Your caravan is cleared to enter {dest_city.name}.",
                    title="Prisage Satisfied",
                    border_style="green",
                ))
                Prompt.ask("Press Enter to enter the city")
                return

            elif action == "6":
                if self.player.gold < 150.0:
                    console.print("[red]A 30-Day Guild Safe-Conduct Charter costs 150 gold coin.[/red]")
                    Prompt.ask("Press Enter to continue")
                else:
                    self.player.gold = round(self.player.gold - 150.0, 2)
                    dest_city.wealth = round(dest_city.wealth + 150.0, 2)
                    self.player.safe_conduct_passes[dest_city.city_id] = self.engine.current_day + 30
                    inspection.has_safe_conduct = True
                    inspection.effective_nominal_toll = round(inspection.nominal_toll * 0.5, 2)
                    console.print(Panel(
                        f"[bold green]GUILD SAFE-CONDUCT CHARTER PURCHASED![/bold green]\n\n"
                        f"The Metropolitan Guild Registry issued you a wax-sealed Safe-Conduct Roll for {dest_city.name}.\n"
                        f"All gate duties at {dest_city.name} are now [bold]HALVED (50% discount)[/bold] until Day {self.engine.current_day + 30}!",
                        title="Charter Acquired",
                        border_style="green",
                    ))
                    Prompt.ask("Press Enter to re-evaluate your gate declaration")

    def tavern_rival_menu(self, city: City, rivals_here: List[RivalCaptain]):
        """Interactive face-to-face tavern conversation & direct wagon-to-wagon trading with Rival Captains."""
        while True:
            console.clear()
            self.render_header()
            console.print(Panel(f"[bold yellow]RIVAL MERCHANT CAPTAINS IN {city.name.upper()}[/bold yellow]", border_style="yellow"))
            for idx, rv in enumerate(rivals_here, 1):
                st = rv.get_standing_label()
                st_col = "bold red" if st == "BITTER_RIVAL" else ("bold green" if st == "RESPECTED_PEER" else "yellow")
                status_tag = "[red]BANKRUPT — Drinking at Bar[/red]" if rv.status == "BANKRUPT" else f"[cyan]{rv.wagon_count} Wagon(s) • {rv.archetype.value}[/cyan]"
                console.print(
                    f"  [{idx}] [bold]{rv.captain_name}[/bold] ({rv.name}) — {status_tag} | "
                    f"Standing: [{st_col}]{st} ({rv.player_relation:+d})[/{st_col}]"
                )
            console.print("  [0] Step back to the tavern hearth")
            pick = Prompt.ask("Select captain to approach", choices=[str(i) for i in range(len(rivals_here) + 1)], default="0")
            if pick == "0":
                return

            rv = rivals_here[int(pick) - 1]
            grudge_lines = "\n".join([f"    • [red]{g.reason}[/red]" for g in rv.grudges[-3:]]) or "    • [dim]None recorded[/dim]"
            coup_lines = "\n".join([f"    • [green]{c}[/green]" for c in rv.recent_coups[-2:]]) or "    • [dim]Quiet season so far[/dim]"
            console.print(Panel(
                f"[bold yellow]{rv.captain_name}[/bold yellow] — [bold]{rv.name}[/bold]\n"
                f"Archetype: [cyan]{rv.archetype.value}[/cyan] | Traits: {', '.join(rv.personality_traits)}\n"
                f"Past History: [italic]{rv.past_history}[/italic]\n"
                f"Caravan Banner: {rv.banner_impression}\n"
                f"Fleet: {rv.wagon_count} wagon(s) ({rv.capacity:.0f} stone) | Escort: {rv.guards} swords | Est. Worth: {rv.estimate_net_worth(self.world):.0f}g\n"
                f"Relation: {rv.player_relation:+d} ({rv.get_standing_label()})\n"
                f"Grudges Against Lawrence:\n{grudge_lines}\n"
                f"Recent Coups:\n{coup_lines}",
                title="Merchant Dossier",
                border_style="gold1",
            ))

            if rv.status == "BANKRUPT":
                console.print("  [1] Buy the ruined captain a spiced wine (10g) -> Hear honest market & crisis tips")
                console.print("  [0] Leave them to their cup")
                act = Prompt.ask("Action", choices=["1", "0"], default="0")
                if act == "1":
                    if self.player.gold >= 10.0:
                        self.player.gold = round(self.player.gold - 10.0, 2)
                        rv.adjust_relation(+15)
                        others = [c for c in self.world.cities.values() if c.city_id != city.city_id and c.tier != SettlementTier.BORDER_GATE]
                        if others:
                            t_city = others[0]
                            comm = max(Commodity, key=lambda c: t_city.current_prices.get(c.value, 0.0)).value
                            live_p = t_city.current_prices[comm]
                            if t_city.city_id in self.player.known_market_data:
                                self.player.known_market_data[t_city.city_id]["prices"][comm] = live_p
                                self.player.known_market_data[t_city.city_id]["last_updated_day"] = self.engine.current_day
                                self.player.known_market_data[t_city.city_id]["source"] = f"Ruined Rival ({rv.captain_name})"
                            console.print(f"[green]'{rv.captain_name} sighs over their cup: Take my advice—{comm} is fetching {live_p:.1f}g in {t_city.name} right now.'[/green]")
                    else:
                        console.print("[red]Not enough coin (10g required).[/red]")
                    Prompt.ask("Press Enter to continue")
            else:
                console.print("  [1] Share Tankards & Trade Road Intelligence (5g)")
                console.print("  [2] Wagon-to-Wagon Direct Trade (Buy from their parked cargo)")
                console.print("  [0] Part ways")
                act = Prompt.ask("Action", choices=["1", "2", "0"], default="0")
                if act == "1":
                    if self.player.gold >= 5.0:
                        self.player.gold = round(self.player.gold - 5.0, 2)
                        src_cid = rv.origin_city_id or rv.home_city_id
                        src_city = self.world.cities.get(src_cid)
                        if src_city and src_city.city_id != city.city_id:
                            comm = random.choice([c.value for c in Commodity])
                            real_p = src_city.current_prices[comm]
                            if rv.is_bitter_rival() or (rv.archetype == RivalArchetype.CUTTHROAT_SYNDIC and not rv.is_respected_peer()):
                                reported_p = round(real_p * random.choice([1.55, 0.60]), 1)
                            else:
                                reported_p = round(real_p, 1)
                                rv.adjust_relation(+6)
                            if src_city.city_id in self.player.known_market_data:
                                self.player.known_market_data[src_city.city_id]["prices"][comm] = reported_p
                                self.player.known_market_data[src_city.city_id]["last_updated_day"] = self.engine.current_day
                                self.player.known_market_data[src_city.city_id]["source"] = f"Tavern Talk ({rv.captain_name})"
                            console.print(f"[cyan]{rv.captain_name} leans in: 'Word from {src_city.name} is {comm} moved at {reported_p:.1f}g.'[/cyan]")
                        else:
                            rv.adjust_relation(+4)
                            console.print(f"[cyan]Shared a civil drink with {rv.captain_name} (Relation: {rv.player_relation:+d}).[/cyan]")
                    else:
                        console.print("[red]Insufficient coin (5g needed).[/red]")
                    Prompt.ask("Press Enter to continue")
                elif act == "2":
                    avail = [(c, q) for c, q in rv.cargo.items() if q >= 1.0]
                    if not avail:
                        console.print(f"[yellow]{rv.captain_name}'s wagons are currently empty.[/yellow]")
                    else:
                        mult = 0.92 if rv.is_respected_peer() else (1.20 if rv.is_bitter_rival() else 1.02)
                        for idx_c, (c_name, q_val) in enumerate(avail, 1):
                            ask_p = round(city.current_prices.get(c_name, 20.0) * mult, 1)
                            console.print(f"  [{idx_c}] {c_name}: {q_val:.1f} units @ {ask_p:.1f}g/unit")
                        cpick = Prompt.ask("Choose commodity # to buy (0 to cancel)", choices=[str(i) for i in range(len(avail) + 1)], default="0")
                        if cpick != "0":
                            c_name, q_avail = avail[int(cpick) - 1]
                            ask_p = round(city.current_prices.get(c_name, 20.0) * mult, 1)
                            max_wt_units = max(0.0, (self.player.capacity - self.player.get_inventory_weight()) / max(0.1, get_commodity_weight(c_name)))
                            max_q = int(min(q_avail, max_wt_units, self.player.gold / max(0.1, ask_p)))
                            if max_q > 0:
                                q_str = Prompt.ask(f"Quantity to buy (Max {max_q})", default=str(min(5, max_q)))
                                try:
                                    q_buy = min(float(q_str), float(max_q))
                                    if q_buy > 0:
                                        cost = round(q_buy * ask_p, 2)
                                        self.player.gold = round(self.player.gold - cost, 2)
                                        rv.gold = round(rv.gold + cost, 2)
                                        rv.cargo[c_name] = max(0.0, round(rv.cargo[c_name] - q_buy, 1))
                                        self.player.inventory[c_name] = round(self.player.inventory.get(c_name, 0.0) + q_buy, 1)
                                        rv.adjust_relation(+5)
                                        console.print(f"[green]Bought {q_buy:.1f} {c_name} straight from {rv.captain_name}'s wagon for {cost:.1f}g![/green]")
                                except ValueError:
                                    console.print("[red]Invalid quantity.[/red]")
                            else:
                                console.print("[red]Insufficient gold or wagon space.[/red]")
                    Prompt.ask("Press Enter to continue")

    def _handle_merchant_standings(self):
        """Displays the Guild Counting-House Regional Merchant Standings leaderboard."""
        rows = []
        p_net = calculate_player_net_worth(self.player, self.world)
        rows.append({
            "name": f"★ {self.player.name} (YOU)",
            "archetype": "Independent Factor",
            "wagons": 1,
            "net_worth": p_net,
            "standing": "SELF",
            "note": f"Purse {self.player.gold:.0f}g | Vault {sum(self.player.guild_bank_balances.values()):.0f}g",
        })
        for rv in getattr(self.engine, "caravans", []):
            note = rv.recent_coups[-1] if rv.recent_coups else ("Bankrupt in Tavern" if rv.status == "BANKRUPT" else f"Location: {rv.current_city or rv.current_road}")
            rows.append({
                "name": f"{rv.captain_name} ({rv.name})",
                "archetype": rv.archetype.value,
                "wagons": rv.wagon_count,
                "net_worth": rv.estimate_net_worth(self.world),
                "standing": f"{rv.get_standing_label()} ({rv.player_relation:+d})",
                "note": note,
            })
        rows.sort(key=lambda r: r["net_worth"], reverse=True)

        table = Table(title="Counting-House Regional Merchant Standings", border_style="gold1")
        table.add_column("Rank", width=4, justify="right")
        table.add_column("Merchant Captain & House", style="bold")
        table.add_column("Archetype", style="cyan")
        table.add_column("Fleet", justify="center")
        table.add_column("Est. Net Worth", justify="right", style="bold green")
        table.add_column("Standing", justify="center")
        table.add_column("Recent Coup / Status", style="dim")

        for rank, row in enumerate(rows, 1):
            table.add_row(
                f"#{rank}",
                row["name"],
                row["archetype"],
                f"{row['wagons']}W",
                f"{row['net_worth']:.0f}g",
                row["standing"],
                row["note"],
            )
        console.print(table)
        Prompt.ask("\nPress Enter to return to Counting-House")

    def handle_interactive_road_encounter(self, encounter: RoadEncounter):
        """Interactive mid-road meeting with a Rival Merchant Captain."""
        console.clear()
        self.render_header()
        rv = encounter.rival
        st = rv.get_standing_label()
        st_col = "bold red" if st == "BITTER_RIVAL" else ("bold green" if st == "RESPECTED_PEER" else "yellow")

        title_map = {
            "CROSSING_PATHS": "Roadside Encounter — Crossing Paths",
            "OVERTAKING_RACE": "Roadside Encounter — Racing Toward the Same Gate",
            "STRANDED_DISTRESS": "Roadside Encounter — Stranded Rival Caravan",
        }
        console.print(Panel(
            f"[bold yellow]{rv.captain_name}[/bold yellow] ([bold]{rv.name}[/bold]) — [{st_col}]{st} ({rv.player_relation:+d})[/{st_col}]\n"
            f"[dim]{rv.past_history}[/dim]\n\n"
            f"[bold]What Your Outriders Observe:[/bold]\n"
            f"  {encounter.visual_clues}",
            title=title_map.get(encounter.encounter_type, "Roadside Caravan Encounter"),
            border_style="cyan",
        ))

        console.print("\n[bold yellow]How do you hail this rival caravan?[/bold yellow]")
        console.print("  [1] Hail & Exchange Road Gossip (Fresh bridge/market news — beware Cutthroat bluffs!)")
        valid = ["1", "0"]
        if encounter.same_direction and encounter.encounter_type != "STRANDED_DISTRESS":
            console.print(f"  [2] Push Forced March to Beat Them to {encounter.rival_heading_city_name} (+0.6d lead, -5% wear, -3 morale)")
            valid.append("2")
            if not rv.is_bitter_rival():
                console.print(f"  [5] Ride Together in Convoy (Pool +{rv.guards} allied escort guards for remainder of road)")
                valid.append("5")
        if encounter.encounter_type == "STRANDED_DISTRESS":
            console.print("  [3] Roadside Distress Rescue (Sell repair Timber at +65% markup / lend tools -> Coin + Goodwill)")
            console.print("  [4] Ruthless Distress Buyout (Buy their stranded cargo at -40% discount -> Profit + Grudge)")
            valid.extend(["3", "4"])
        console.print("  [0] Tip Hat & Ride On")

        pick = Prompt.ask("Choose action", choices=valid, default="1")
        choice_map = {
            "1": "HAIL_GOSSIP",
            "2": "FORCED_MARCH_RACE",
            "3": "DISTRESS_HELP",
            "4": "DISTRESS_VULTURE",
            "5": "JOIN_CONVOY",
            "0": "RIDE_ON",
        }
        res = resolve_road_encounter(
            encounter=encounter,
            choice=choice_map[pick],
            player=self.player,
            world=self.world,
            ledger=self.ledger,
            day=self.engine.current_day - 1,
        )
        console.print(Panel(res.get("summary", "Caravans parted ways."), title="Roadside Encounter Outcome", border_style="green"))
        Prompt.ask("Press Enter to resume travel")

    def handle_interactive_road_crisis(self, crisis: RoadCrisis, road: Road):
        console.clear()
        self.render_header()
        console.print(Panel(
            f"[bold red]CRISIS ENCOUNTER: {crisis.title.upper()}[/bold red]\n\n"
            f"{crisis.description}\n\n"
            f"[dim]Hazard Severity: {crisis.danger_level:.2f}[/dim]",
            title="Road Hazard Interruption",
            border_style="red"
        ))

        console.print("\n[bold yellow]Executive Merchant Decisions:[/bold yellow]")
        for opt in crisis.options:
            console.print(f"  [[bold cyan]{opt.option_id}[/bold cyan]] [bold]{opt.title}[/bold]")
            console.print(f"      {opt.description}")
            console.print(f"      [dim italic]Tactical Assessment: {opt.cost_summary}[/dim italic]\n")

        valid_choices = [str(opt.option_id) for opt in crisis.options]
        choice = Prompt.ask("Issue your executive order", choices=valid_choices, default="1")

        resolution = resolve_road_crisis(
            crisis=crisis,
            option_id=int(choice),
            player=self.player,
            road=road,
            day=self.engine.current_day - 1,
        )

        console.print(Panel(
            f"[bold green]DECISION OUTCOME[/bold green]\n\n"
            f"{resolution.outcome_summary}\n\n"
            + ("\n".join([f"[yellow]* {r}[/yellow]" for r in resolution.trait_reactions]) if resolution.trait_reactions else "")
            + (f"\n\n[red]Gold Lost: {resolution.gold_lost:.1f}g | Travel Delay: +{resolution.travel_delay_days:.1f} days[/red]" if resolution.gold_lost or resolution.travel_delay_days else ""),
            title="Crisis Resolved",
            border_style="green"
        ))
        Prompt.ask("Press Enter to resume travel")

    def handle_interactive_breakdown(self, road: Road):
        console.clear()
        self.render_header()
        breakdown_info = self.player.stranded_breakdown or {}
        b_type = breakdown_info.get("type", "SNAPPED_AXLE")
        cond = breakdown_info.get("condition", self.player.wagon_condition)

        panel_text = (
            f"[bold red]CATASTROPHIC WAGON BREAKDOWN: {b_type.replace('_', ' ')}![/bold red]\n\n"
            f"A violent crack echoes through the wilderness as metal and seasoned wood give way under the load!\n"
            f"Current Wagon Condition: [bold red]{cond:.1f}%[/bold red]\n"
            f"Location: [bold yellow]{road.name}[/bold yellow] ({road.terrain_type.value})\n\n"
            "Your trade wagon is stranded by the wayside. You cannot continue rolling toward your destination until repairs are made."
        )
        console.print(Panel(panel_text, title="Roadside Emergency", border_style="red"))

        console.print("\n[bold]Select Emergency Action:[/bold]")
        console.print("  [1] Wilderness Jury-Rig (Spend 2 Days roadside)")
        console.print("      * Hews green roadside saplings and binds cracked timbers with hemp rope.")
        console.print("      * Advances the simulation by 2 days (rations consumed, mercenary wages tick, loan deadlines advance).")
        console.print("      * Restores wagon condition to a fragile 40.0% cap.")
        console.print("  [2] Emergency Cargo Jettison (Limp on three wheels)")
        console.print("      * Dumps 30% of cargo weight onto the road verge to relieve extreme load pressure.")
        console.print("      * Takes 0 extra days; wagon limps forward at 15.0% condition.")

        choice = Prompt.ask("\nChoose your resolution", choices=["1", "2"], default="1")
        if choice == "1":
            console.print("[dim]Caravan halts while teamsters fell saplings and forge a makeshift wooden skid...[/dim]")
            for _ in range(2):
                self.engine.step_one_day(skip_crisis_check=True)
            success, msg = self.player.jury_rig_wagon_wilderness(self.engine.current_day, self.world, self.ledger)
            console.print(Panel(f"[bold green]Axle Spliced & Bound[/bold green]\n\n{msg}", title="Wilderness Jury-Rig", border_style="green"))
        else:
            success, msg = self.player.jettison_cargo_breakdown(self.engine.current_day, self.world, self.ledger)
            console.print(Panel(f"[bold yellow]Cargo Lightened[/bold yellow]\n\n{msg}", title="Emergency Jettison", border_style="yellow"))
        Prompt.ask("\nPress Enter to resume travel")

    def wheelwright_menu(self):
        city = self.world.get_city(self.player.current_city)
        while True:
            console.clear()
            self.render_header()

            cond = self.player.wagon_condition
            cond_color = "bold green" if cond >= 75.0 else ("bold yellow" if cond >= 40.0 else "bold red")
            cond_status = "OPTIMAL" if cond >= 75.0 else ("WORN" if cond >= 40.0 else "CRITICAL")
            upgrades_str = ", ".join(sorted(list(self.player.wagon_upgrades))) if self.player.wagon_upgrades else "None"

            panel_text = (
                f"[bold cyan]THE WHEELWRIGHT'S YARD & CITY LAYOVER - {city.name}[/bold cyan]\n"
                "The rhythmic clang of sledgehammers on iron tire rims and the scent of seasoned ash and pine pitch fill the air.\n"
                f"Wagon Condition: [{cond_color}]{cond:.1f}%[/] ({cond_status})\n"
                f"Craft Upgrades: [bold yellow]{upgrades_str}[/bold yellow]\n"
                f"Total Layover Days Spent This Season: [bold]{self.player.wheelwright_days_spent}[/bold] days"
            )
            console.print(Panel(panel_text, border_style="cyan"))

            console.print("\n[bold]Yard Services & Layover Options:[/bold]")
            console.print("  [1] Wagon Repairs & Wheel Truing (Patch-Up / Full Overhaul)")
            console.print("  [2] Wagon Craft Upgrades (Reinforced Axles, Waxed Tilt, Smuggler Hold)")
            console.print("  [3] Productive Multi-Day City Layovers (Tavern Shore-Leave, Archive Forensics, Brokerage)")
            console.print("  [B] Return to city square")

            choice = Prompt.ask("\nChoose an option", choices=["1", "2", "3", "b", "B"], default="b")
            if choice.lower() == "b":
                break
            elif choice == "1":
                self.wheelwright_repairs_menu()
            elif choice == "2":
                self.wheelwright_upgrades_menu()
            elif choice == "3":
                self.layover_activities_menu()

    def wheelwright_repairs_menu(self):
        city = self.world.get_city(self.player.current_city)
        while True:
            console.clear()
            self.render_header()
            cond = self.player.wagon_condition
            wo = getattr(self.player, "active_wagon_order", None)
            order_banner = ""
            if wo:
                rem = max(1, wo["completion_day"] - self.engine.current_day)
                order_banner = f"\n[bold yellow]Active Yard Work Order:[/bold yellow] {wo['description']} (Ready Day {wo['completion_day']}, {rem}d left)"

            console.print(Panel(
                f"[bold cyan]WHEELWRIGHT REPAIRS - {city.name}[/bold cyan]\n"
                f"Current Wagon Condition: [bold]{cond:.1f}%[/bold] (Cap: 100.0%)\n"
                f"Settlement Tier: [bold]{city.tier.value}[/bold]{order_banner}",
                border_style="cyan",
            ))

            is_settlement_town_or_metro = city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)

            # Check market scarcity for timber and iron ore
            timber_stock = city.inventory.get(Commodity.TIMBER.value, 0.0)
            iron_stock = city.inventory.get(Commodity.IRON_ORE.value, 0.0)
            has_scarcity = (timber_stock <= 0.0 or iron_stock <= 0.0)

            # Option 1: Patch-Up (available everywhere)
            console.print("\n[bold]Drop-Off Maintenance Packages (Ticks in Background):[/bold]")
            console.print("  [1] Drop Off for Quick Patch-Up (1 Day wait, 15.0g)")
            console.print("      * Greases spindles, tightens loose spokes, hammers wedge pins.")
            console.print("      * Restores [green]+20.0%[/green] condition (capped at [yellow]75.0%[/yellow]).")

            # Option 2: Full Overhaul (Town/Metropolis only)
            base_overhaul_cost = 60.0 if cond >= 30.0 else 80.0
            base_overhaul_days = 2 if cond >= 30.0 else 3
            if has_scarcity:
                overhaul_cost = round(base_overhaul_cost * 1.75, 1)
                overhaul_days = base_overhaul_days + 1
            else:
                overhaul_cost = base_overhaul_cost
                overhaul_days = base_overhaul_days

            if is_settlement_town_or_metro:
                scarcity_note = " [bold red](+75% Scarcity Surcharge: Timber/Iron depleted!)[/bold red]" if has_scarcity else ""
                console.print(f"  [2] Drop Off for Complete Overhaul ({overhaul_days} Days wait, {overhaul_cost:.1f}g){scarcity_note}")
                console.print("      * Strips wheels down to hubs, re-shoes iron tires in forge furnace, true axle alignment.")
                console.print("      * Restores condition to [bold green]100.0% (Pristine)[/bold green].")
            else:
                console.print("  [2] Drop Off for Complete Overhaul [dim](Requires a Town or Metropolis workshop)[/dim]")

            console.print("  [B] Back to Yard")

            choices = ["1", "b", "B"]
            if is_settlement_town_or_metro:
                choices.append("2")

            choice = Prompt.ask("\nSelect service", choices=choices, default="b")
            if choice.lower() == "b":
                break

            if choice == "1":
                if wo:
                    console.print("[yellow]Wagon already has an active Wheelwright order in progress.[/yellow]")
                    Prompt.ask("Press Enter to continue")
                    continue
                if self.player.gold < 15.0:
                    console.print("[red]Insufficient coin (15.0g required).[/red]")
                    Prompt.ask("Press Enter to continue")
                    continue
                if Confirm.ask("Drop off wagon for 1-day patch-up (15.0g, ticks while you pass time in town)?"):
                    ok, msg = self.player.start_wagon_order(
                        order_type="PATCH_UP",
                        city=city,
                        day=self.engine.current_day,
                        cost=15.0,
                        duration_days=1,
                        target_condition=75.0,
                        repair_amount=20.0,
                        description="Quick Patch-Up (+20% up to 75%)",
                    )
                    console.print(Panel(f"[bold green]Wagon Dropped Off (0 Instant Days)[/bold green]\n\n{msg}", border_style="green"))
                    Prompt.ask("Press Enter to continue")

            elif choice == "2" and is_settlement_town_or_metro:
                if wo:
                    console.print("[yellow]Wagon already has an active Wheelwright order in progress.[/yellow]")
                    Prompt.ask("Press Enter to continue")
                    continue
                if self.player.gold < overhaul_cost:
                    console.print(f"[red]Insufficient coin ({overhaul_cost:.1f}g required).[/red]")
                    Prompt.ask("Press Enter to continue")
                    continue
                if Confirm.ask(f"Drop off wagon for {overhaul_days}-day complete overhaul ({overhaul_cost:.1f}g)?"):
                    needed = max(0.0, 100.0 - self.player.wagon_condition)
                    ok, msg = self.player.start_wagon_order(
                        order_type="OVERHAUL",
                        city=city,
                        day=self.engine.current_day,
                        cost=overhaul_cost,
                        duration_days=overhaul_days,
                        target_condition=100.0,
                        repair_amount=needed,
                        description="Complete Overhaul (to 100%)",
                    )
                    console.print(Panel(f"[bold green]Wagon Dropped Off (0 Instant Days)[/bold green]\n\n{msg}", border_style="green"))
                    Prompt.ask("Press Enter to continue")

    def wheelwright_upgrades_menu(self):
        city = self.world.get_city(self.player.current_city)
        while True:
            console.clear()
            self.render_header()
            upgrades = self.player.wagon_upgrades
            is_town_or_metro = city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)
            wo = getattr(self.player, "active_wagon_order", None)

            console.print(Panel(
                f"[bold cyan]WAGON CRAFT UPGRADES - {city.name}[/bold cyan]\n"
                "Drop wagon off to fit specialized hardware, waterproofed tarpaulins, and concealed chambers."
                + (f"\n[bold yellow]Active Yard Order:[/bold yellow] {wo['description']} (Ready Day {wo['completion_day']})" if wo else ""),
                border_style="cyan",
            ))

            axles_owned = WagonUpgrade.IRON_REINFORCED_AXLES.value in upgrades
            tilt_owned = WagonUpgrade.WAXED_CANVAS_TILT.value in upgrades
            smuggler_owned = WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT.value in upgrades

            console.print("\n[bold]Masterwork Craft Upgrades (0 Instant Days — Parallel Wait):[/bold]")
            if axles_owned:
                console.print("  [1] Iron-Reinforced Axles [bold green][INSTALLED][/bold green]")
            elif not is_town_or_metro:
                console.print("  [1] Iron-Reinforced Axles [dim](Requires Town or Metropolis forge)[/dim]")
            else:
                console.print("  [1] Iron-Reinforced Axles (Cost: 120.0g, Wait: 2 Days)")
                console.print("      * Fitted wrought-iron braces reduce all travel wear by [bold green]-35%[/bold green].")

            if tilt_owned:
                console.print("  [2] Waxed Canvas Tilt [bold green][INSTALLED][/bold green]")
            else:
                console.print("  [2] Waxed Canvas Tilt (Cost: 60.0g, Wait: 1 Day)")
                console.print("      * Boiled-linseed tarpaulins 100% protect Grain and Salt/Spice from water damage during stormy river crossings.")

            if smuggler_owned:
                console.print("  [3] Hidden Smuggler Compartment [bold green][INSTALLED][/bold green]")
            elif not is_town_or_metro:
                console.print("  [3] Hidden Smuggler Compartment [dim](Requires Town or Metropolis carpenter)[/dim]")
            else:
                console.print("  [3] Hidden Smuggler Compartment (Cost: 90.0g, Wait: 2 Days)")
                console.print("      * False double floorboards reduce customs audit suspicion by [bold green]-15%[/bold green].")

            console.print("  [B] Back to Yard")

            choices = ["b", "B"]
            if not axles_owned and is_town_or_metro:
                choices.append("1")
            if not tilt_owned:
                choices.append("2")
            if not smuggler_owned and is_town_or_metro:
                choices.append("3")

            choice = Prompt.ask("\nChoose an upgrade", choices=choices, default="b")
            if choice.lower() == "b":
                break

            if wo:
                console.print("[yellow]Wagon already has an active Wheelwright order in progress.[/yellow]")
                Prompt.ask("Press Enter to continue")
                continue

            upgrade_specs = {
                "1": (WagonUpgrade.IRON_REINFORCED_AXLES.value, 120.0, 2, "Iron-Reinforced Axles"),
                "2": (WagonUpgrade.WAXED_CANVAS_TILT.value, 60.0, 1, "Waxed Canvas Tilt"),
                "3": (WagonUpgrade.HIDDEN_SMUGGLER_COMPARTMENT.value, 90.0, 2, "Hidden Smuggler Compartment"),
            }
            if choice in upgrade_specs:
                upg_val, cost, days, label = upgrade_specs[choice]
                if self.player.gold < cost:
                    console.print(f"[red]Insufficient gold ({cost:.1f}g required).[/red]")
                    Prompt.ask("Press Enter to continue")
                    continue
                if Confirm.ask(f"Drop wagon off to install {label} ({cost:.1f}g, {days}d wait)?"):
                    ok, msg = self.player.start_wagon_order(
                        order_type="UPGRADE",
                        city=city,
                        day=self.engine.current_day,
                        cost=cost,
                        duration_days=days,
                        upgrade_name=upg_val,
                        description=label,
                    )
                    console.print(Panel(f"[bold green]Upgrade Scheduled (0 Instant Days)[/bold green]\n\n{msg}", border_style="green"))
                    Prompt.ask("Press Enter to continue")

    def layover_activities_menu(self):
        city = self.world.get_city(self.player.current_city)
        while True:
            console.clear()
            self.render_header()
            console.print(Panel(
                f"[bold cyan]PRODUCTIVE CITY LAYOVERS - {city.name}[/bold cyan]\n"
                "While waiting on scouts, wagon repairs, horse rest, or market price swings, spend time in town.",
                border_style="cyan",
            ))

            console.print("\n[bold]Layover Endeavors:[/bold]")
            console.print("  [1] Tavern Shore-Leave & Fireside Camaraderie (Cost: 5g/day)")
            console.print("      * Buys hot stew and spiced wine for hired mercenaries (+10 morale).")
            console.print("      * Uncovers [bold yellow]1 hidden mercenary trait[/bold yellow] per day through fireside camaraderie.")
            console.print("  [2] Deep Archive & Municipal Forensics (Free, 1 Day)")
            console.print("      * Bribes town clerks and pores over toll archives to uncover upstream [bold cyan]CausalLedger mysteries[/bold cyan].")
            console.print("  [3] Counting-House Brokerage Hustle (+20g/day Stipend)")
            console.print("      * Assists local factors and counting-house clerks balancing bills of exchange to offset payroll burn.")
            console.print("  [B] Back to Yard")

            choice = Prompt.ask("\nChoose layover activity", choices=["1", "2", "3", "b", "B"], default="b")
            if choice.lower() == "b":
                break

            days_str = Prompt.ask("How many days to spend in this layover?", choices=["1", "2", "3", "4", "5"], default="1")
            num_days = int(days_str)

            for d in range(num_days):
                telemetry = self.engine.step_one_day(skip_crisis_check=True)
                curr_day = telemetry["day"]

                if choice == "1":
                    success, msg, trait_info = self.player.shore_leave_layover(curr_day, city.city_id)
                    console.print(f"[bold green]Day {curr_day}:[/bold green] {msg}")
                elif choice == "2":
                    success, msg, evt = self.player.archive_forensics_layover(curr_day, city.city_id, self.world, self.ledger)
                    console.print(f"[bold cyan]Day {curr_day}:[/bold cyan] {msg}")
                elif choice == "3":
                    success, msg = self.player.brokerage_hustle_layover(curr_day, city.city_id, earnings=20.0)
                    console.print(f"[bold yellow]Day {curr_day}:[/bold yellow] {msg}")
                for alert in telemetry.get("completed_orders", []):
                    console.print(f"[bold green]✦ READY FOR PICKUP:[/bold green] {alert}")

            Prompt.ask("\nPress Enter to conclude layover")

    def livery_stable_menu(self):
        """
        Dedicated Livery Stable, Farrier, and Horse-Fair UI:
        Non-blocking 0-day drop-offs that tick down in parallel while you kill time in town,
        plus instant farrier touch-ups and Horse-Fair swaps.
        """
        city = self.world.get_city(self.player.current_city)
        while True:
            if self.engine.current_day >= 30:
                break
            console.clear()
            self.render_header()
            da = self.player.draft_animal
            prof = da.get_profile()
            is_town_or_metro = city.tier in (SettlementTier.TOWN, SettlementTier.METROPOLIS)
            has_whisperer = any(m.has_trait(MercenaryTrait.MULE_WHISPERER.value) for m in self.player.mercenaries)
            farrier_cost = float(prof.get("farrier_cost", 8.0))
            shoe_label = "Replace Iron Shoes" if prof["requires_shoeing"] else "Trim & Oil Cleft Hooves"
            well_fed_note = f"[bold green]Active through Day {da.well_fed_until_day} (+10% speed)[/bold green]" if da.is_well_fed(self.engine.current_day) else "[dim]None[/dim]"
            lo = getattr(self.player, "active_livery_order", None)
            lo_note = (
                f"\n[bold yellow]Active Stabled Order:[/bold yellow] {lo['description']} (Ready Day {lo['completion_day']})"
                if lo else ""
            )

            console.print(Panel(
                f"[bold cyan]LIVERY STABLE, FARRIER & HORSE-FAIR - {city.name}[/bold cyan]\n"
                f"Team: [bold yellow]{da.name}[/bold yellow] ({da.animal_type.value}) — {prof['description']}\n"
                f"Stamina: [bold]{da.stamina:.0f}%[/bold] | Shoes/Hooves: [bold]{da.shoe_condition:.0f}%[/bold] | "
                f"Health: [bold]{da.health_status.value}[/bold]" + (" [bold red](THROWN SHOE!)[/bold red]" if da.thrown_shoe else "") + "\n"
                f"Well-Fed Buff: {well_fed_note}{lo_note}"
                + ("\n[bold green]✦ Mule-Whisperer Retainer Bonus Active:[/bold green] Calmer teams, lower stamina drain & road speed bonus!" if has_whisperer else ""),
                border_style="cyan",
            ))

            console.print("\n[bold yellow]Livery Drop-Offs & Stable Services:[/bold yellow]")
            console.print("  [1] Drop Off Horse — 1-Day Straw & Hay (Cost: 3.0g | +45% Stamina, clears Footsore, 0 instant days)")
            console.print("  [2] Drop Off Horse — 1-Day Prime Oats & Mash (Cost: 10.0g | +85% Stamina, cures Lameness, +10% 2d Well-Fed)")
            console.print(f"  [3] Drop Off Horse — 2-Day Full Recovery + Farrier (Cost: {16.0 + farrier_cost:.1f}g | 100% Stamina, Shoes 100%, 2d Well-Fed)")
            console.print(f"  [4] Instant Farrier Service — {shoe_label} (Cost: {farrier_cost:.1f}g | Restores Shoes to 100%)")
            if is_town_or_metro:
                console.print("  [5] Town Horse-Fair — Swap Draft Team (Cart-Horse / Heavy Ox-Team / Mountain Mules)")
            else:
                console.print("  [5] Town Horse-Fair [dim](Available only in Towns & Metropolises)[/dim]")
            console.print("  [B] Return to City Square")

            choices = ["1", "2", "3", "4", "b", "B"]
            if is_town_or_metro:
                choices.append("5")

            pick = Prompt.ask("\nSelect stable option", choices=choices, default="b")
            if pick.lower() == "b":
                break
            elif pick in ("1", "2", "3"):
                if lo:
                    console.print(f"[yellow]{da.name} is already stabled in Livery (ready Day {lo['completion_day']}).[/yellow]")
                    Prompt.ask("Press Enter to continue")
                    continue
                if pick == "1":
                    feed_tier, dur, farrier = "STANDARD", 1, False
                elif pick == "2":
                    feed_tier, dur, farrier = "PRIME_OATS", 1, False
                else:
                    feed_tier, dur, farrier = "PRIME_OATS", 2, True

                ok, msg = self.player.start_livery_order(
                    feed_type=feed_tier,
                    city=city,
                    day=self.engine.current_day,
                    duration_days=dur,
                    include_farrier=farrier,
                )
                style = "green" if ok else "red"
                console.print(Panel(f"[{style}]{msg}[/{style}]", border_style=style))
                Prompt.ask("Press Enter to continue")
            elif pick == "4":
                if lo:
                    console.print(f"[yellow]Cannot run separate farrier visit while {da.name} is stabled.[/yellow]")
                    Prompt.ask("Press Enter to continue")
                    continue
                ok, msg = self.player.farrier_shoe_animal(city, self.engine.current_day, self.ledger)
                style = "green" if ok else "red"
                console.print(Panel(f"[{style}]{msg}[/{style}]", border_style=style))
                Prompt.ask("Press Enter to continue")
            elif pick == "5" and is_town_or_metro:
                self._horse_fair_swap_menu(city)

    def _horse_fair_swap_menu(self, city: City):
        da = self.player.draft_animal
        old_prof = da.get_profile()
        trade_in = float(old_prof["trade_in_value"])
        console.print(f"\n[bold cyan]Horse-Fair Draft Exchange ({city.name})[/bold cyan] — Trade-in value for {da.name}: {trade_in:.0f}g")
        options = [DraftAnimalType.CART_HORSE, DraftAnimalType.HEAVY_OX_TEAM, DraftAnimalType.MOUNTAIN_MULES]
        for idx, atype in enumerate(options, 1):
            p = DRAFT_ANIMAL_PROFILES[atype.value]
            net = max(15.0, round(float(p["purchase_cost"]) - trade_in, 1))
            tag = " [bold green][CURRENT TEAM][/bold green]" if atype == da.animal_type else f" — Net Swap Cost: [yellow]{net:.1f}g[/yellow]"
            console.print(f"  [{idx}] {atype.value} (Cap: {p['capacity']:.0f}st, Speed: {p['speed_mult']:.2f}x){tag}\n      [dim]{p['description']}[/dim]")
        console.print("  [0] Cancel")

        pick = Prompt.ask("Select new draft team", choices=["0", "1", "2", "3"], default="0")
        if pick == "0":
            return
        chosen_type = options[int(pick) - 1]
        ok, msg = self.player.swap_draft_animal(chosen_type, city, self.engine.current_day, self.ledger)
        style = "green" if ok else "red"
        console.print(Panel(f"[{style}]{msg}[/{style}]", border_style=style))
        Prompt.ask("Press Enter to continue")

    def town_fever_menu(self, fever: ActiveTownFever):
        """
        100% Generic UI renderer for any registered ActiveTownFever event.
        Renders exclusively via `get_status_panel()`, `get_available_actions()`, and `execute_action()`.
        """
        while fever.status == "ACTIVE" and self.player.current_city == fever.city_id:
            if self.engine.current_day >= 30:
                break
            console.clear()
            self.render_header()

            panel_data = fever.get_status_panel(self.player, self.world, self.engine.current_day)
            lines: List[str] = [
                f"[bold magenta]{panel_data['title']}[/bold magenta] [dim]({panel_data.get('category', 'Town Fever')} | {panel_data.get('days_left', 0)}d remaining)[/dim]",
                f"[italic]{panel_data['subtitle']}[/italic]",
                "",
            ]
            for sline in panel_data.get("status_lines", []):
                lines.append(f"  {sline}")
            pos_lines = panel_data.get("position_lines", [])
            if pos_lines:
                lines.append("\n[bold yellow]Your Local Ledger Position:[/bold yellow]")
                for pl in pos_lines:
                    lines.append(f"  * {pl}")
            clues = panel_data.get("clues", [])
            if clues:
                lines.append("\n[bold cyan]Field Clues & Intelligence:[/bold cyan]")
                for cl in clues:
                    lines.append(f"  - {cl}")
            recent = panel_data.get("recent_logs", [])
            if recent:
                lines.append("\n[dim]Recent Exchange Activity:[/dim]")
                for rl in recent:
                    lines.append(f"  [dim]{rl}[/dim]")

            console.print(Panel("\n".join(lines), border_style="magenta"))

            actions = fever.get_available_actions(self.player, self.world, self.engine.current_day)
            if not actions:
                Prompt.ask("\nNo further local actions available. Press Enter")
                break

            console.print("\n[bold yellow]Available Fever Actions:[/bold yellow]")
            valid_keys = ["b", "B"]
            for idx, act in enumerate(actions, 1):
                key = str(idx)
                valid_keys.append(key)
                if act.enabled:
                    console.print(f"  [{key}] [{act.style}]{act.label}[/{act.style}]\n      [dim]{act.description}[/dim]")
                else:
                    console.print(f"  [{key}] [dim]{act.label} (Unavailable: {act.disabled_reason})[/dim]")
            console.print("  [B] Return to City Square")

            pick = Prompt.ask("\nSelect fever action", choices=valid_keys, default="b")
            if pick.lower() == "b":
                break

            chosen = actions[int(pick) - 1]
            if not chosen.enabled:
                console.print(f"[red]{chosen.disabled_reason or 'Action unavailable.'}[/red]")
                Prompt.ask("Press Enter to continue")
                continue

            amt = 1.0
            if chosen.requires_amount_input:
                raw_amt = Prompt.ask(
                    f"Enter amount ({chosen.min_amount:.0f} - {chosen.max_amount:.0f} {chosen.amount_unit})",
                    default=f"{min(chosen.max_amount, max(chosen.min_amount, 20.0 if chosen.amount_unit == 'gold' else 1.0)):.0f}",
                )
                try:
                    amt = float(raw_amt)
                except ValueError:
                    console.print("[red]Invalid numeric amount.[/red]")
                    Prompt.ask("Press Enter to continue")
                    continue
                amt = max(chosen.min_amount, min(chosen.max_amount, amt))

            res = fever.execute_action(
                chosen.action_id,
                self.player,
                self.world,
                self.ledger,
                self.engine.current_day,
                amount=amt,
                rng=self.engine._rng,
            )
            console.print(Panel(res.get("message", "Action completed."), border_style="cyan" if res.get("success") else "red"))
            if res.get("advances_day"):
                telemetry = self.engine.step_one_day(skip_crisis_check=True)
                self._print_day_telemetry(telemetry)
            Prompt.ask("Press Enter to continue")

        if fever.status != "ACTIVE" and fever.resolved_summary:
            console.print(Panel(
                f"[bold yellow]Town Fever Concluded[/bold yellow]\n\n{fever.resolved_summary}",
                border_style="yellow",
            ))
            Prompt.ask("Press Enter to return to City Square")

    def _print_day_telemetry(self, telemetry: Dict[str, Any]):
        wages, rations, overhead = calculate_mercenary_overhead(self.player.mercenaries)
        console.print(f"[green]Day {telemetry['day']} concluded. Paid {overhead:.1f}g in mercenary upkeep.[/green]")
        for alert in telemetry.get("completed_orders", []):
            console.print(f"[bold green]✦ LAYOVER ORDER READY: {alert}[/bold green]")
        for devt in telemetry.get("domino_events", []):
            color = "bold red" if devt.event_type == "ROOT_SHOCK" else "bold magenta"
            console.print(f"[{color}]✦ Realm Shift: {devt.truth_summary}[/{color}]")
        for tr in telemetry.get("tax_lease_reports", []):
            console.print(f"[yellow]✦ Tax-Farm Proceeds ({tr['city_id'].title()}): +{tr['proceeds']:.1f}g ({tr['note']})[/yellow]")
        for fu in telemetry.get("fever_updates", []):
            console.print(f"[magenta]✦ Town Fever Update: {fu}[/magenta]")

    def rest_one_day(self):
        """
        1-Day 'Killing Time' City Activity Menu:
        Lets the player choose how to spend a waiting day while async Wagon, Livery,
        Mill, and Scout timers tick down in parallel.
        """
        city = self.world.get_city(self.player.current_city)
        console.clear()
        self.render_header()

        active_fever: Optional[ActiveTownFever] = (
            self.engine.fever_manager.get_active_fever(city.city_id)
            if hasattr(self.engine, "fever_manager") else None
        )
        console.print(Panel(
            f"[bold cyan]SPEND 1 DAY IN {city.name.upper()}[/bold cyan]\n"
            "Pass one day in town while dropped-off horse, wagon, mill, and scout timers advance together.",
            border_style="cyan",
        ))

        console.print("\n[bold yellow]Choose Today's 1-Day City Activity:[/bold yellow]")
        console.print("  [1] Rest Overnight at the Inn (1 Day, 2.0g | Quiet sleep; free on wagon cot if low on coin)")
        console.print("  [2] Tavern Shore-Leave & Drinks with Guards (1 Day, 5.0g | +10 Morale & reveals 1 hidden trait)")
        console.print("  [3] Counting-House Brokerage Hustle (1 Day, +20.0g Stipend | Appraise cargo to offset guard wages)")
        console.print("  [4] Tavern Forensics & Rival Parley (1 Day | Uncover upstream CausalLedger mystery or parley with rivals)")
        if active_fever:
            console.print(f"  [5] Enter Town Fever: [magenta]{active_fever.title}[/magenta] (Play/Advance Fever Day)")
        console.print("  [B] Cancel")

        choices = ["1", "2", "3", "4", "b", "B"]
        if active_fever:
            choices.append("5")
        pick = Prompt.ask("\nHow will Lawrence spend today?", choices=choices, default="1")
        if pick.lower() == "b":
            return

        if pick == "5" and active_fever:
            self.town_fever_menu(active_fever)
            return

        if pick == "1":
            inn_fee = 2.0 if self.player.gold >= 2.0 else 0.0
            if inn_fee > 0:
                self.player.gold = round(self.player.gold - inn_fee, 2)
                city.wealth = round(city.wealth + inn_fee, 2)
            telemetry = self.engine.step_one_day(skip_crisis_check=True)
            msg = f"Rested overnight at {city.name}'s inn ({inn_fee:.0f}g)." if inn_fee > 0 else f"Camped by the wagon yard in {city.name} (0g)."
            console.print(f"\n[yellow]{msg}[/yellow]")
            self._print_day_telemetry(telemetry)
        elif pick == "2":
            telemetry = self.engine.step_one_day(skip_crisis_check=True)
            ok, msg, _ = self.player.shore_leave_layover(telemetry["day"], city.city_id)
            console.print(f"\n[bold green]Day {telemetry['day']}:[/bold green] {msg}")
            self._print_day_telemetry(telemetry)
        elif pick == "3":
            telemetry = self.engine.step_one_day(skip_crisis_check=True)
            ok, msg = self.player.brokerage_hustle_layover(telemetry["day"], city.city_id, earnings=20.0)
            console.print(f"\n[bold yellow]Day {telemetry['day']}:[/bold yellow] {msg}")
            self._print_day_telemetry(telemetry)
        elif pick == "4":
            telemetry = self.engine.step_one_day(skip_crisis_check=True)
            ok, msg, _ = self.player.archive_forensics_layover(telemetry["day"], city.city_id, self.world, self.ledger)
            console.print(f"\n[bold cyan]Day {telemetry['day']}:[/bold cyan] {msg}")
            self._print_day_telemetry(telemetry)

        Prompt.ask("\nPress Enter to continue")

    def view_chronicler_log(self):
        console.clear()
        self.render_header()
        table = Table(title="The Traveling Ledger - Chronicle Journey Log", border_style="cyan")
        table.add_column("Day", justify="right", width=4)
        table.add_column("Location", style="yellow")
        table.add_column("Action", style="cyan")
        table.add_column("Summary")

        for entry in self.player.journey_log[-12:]:
            loc_name = (
                self.world.get_city(entry.location_id).name
                if entry.location_id in self.world.cities
                else self.world.get_road(entry.location_id).name
                if entry.location_id in self.world.roads
                else entry.location_id
            )
            table.add_row(f"{entry.day:02d}", loc_name, entry.action_type, entry.summary)

        console.print(table)
        Prompt.ask("\nPress Enter to return to city square")

    def open_cartographer_map(self):
        console.clear()
        self.render_header()

        map_path = os.path.abspath("merchant_map.html")
        render_parchment_map(self.player, output_path=map_path, current_day=self.engine.current_day)

        try:
            webbrowser.open(Path(map_path).resolve().as_uri())
            browser_status = f"[bold green]Opened visual parchment map in browser:[/bold green] [cyan]{map_path}[/cyan]\n[dim](Auto-sync active: Keep this window open alongside your terminal!)[/dim]"
        except Exception:
            browser_status = f"[yellow]Parchment map rendered to:[/yellow] [cyan]{map_path}[/cyan]"

        ascii_map = render_ascii_itinerary_map(self.player, current_day=self.engine.current_day)
        console.print(Panel(
            f"{browser_status}\n\n{ascii_map}",
            title="[bold yellow]Merchant's Parchment Itinerary Map[/bold yellow]",
            border_style="yellow"
        ))
        Prompt.ask("\nPress [bold]Enter[/bold] to roll up your map and return to the town square")

    def handle_day_30_tallage(self, interactive: bool = True):
        city = self.world.get_city(self.player.current_city) if self.player.current_city in self.world.cities else list(self.world.cities.values())[0]
        bank_total = sum(self.player.guild_bank_balances.values()) if hasattr(self.player, "guild_bank_balances") else 0.0
        cargo_val = sum(city.current_prices.get(comm, 20.0) * qty for comm, qty in self.player.inventory.items() if qty > 0)
        purse_gold = self.player.gold
        physical_assets = cargo_val + purse_gold

        if not interactive:
            self.player.conduct_tallage_audit(self.world, self.ledger, declaration_type="CUSTOMARY_65", day=30)
            return

        console.clear()
        self.render_header()
        tallage_intro = (
            "[bold yellow]THE ANNUAL DAY-30 COUNTING-HOUSE TALLAGE ASSESSMENT[/bold yellow]\n\n"
            f"The Senior Guild Assessor of {city.name} convenes the annual tallage review.\n"
            "Under mercantile law, an annual 10% tithe is assessed upon merchant wealth to maintain\n"
            "trade road security, courier networks, and cartel arbitration.\n\n"
            f"  * Transparent Bank Deposits: [bold blue]{bank_total:.1f}g[/bold blue] (100% visible in ledgers -> {bank_total*0.10:.1f}g tithe automatic)\n"
            f"  * Physical Wagon Cargo:      [bold cyan]{cargo_val:.1f}g[/bold cyan] ({self.player.get_inventory_weight():.1f} stone in wagon)\n"
            f"  * Pouch Coin:                [bold green]{purse_gold:.1f}g[/bold green]\n"
            f"  * Total Physical Assets:     [bold]{physical_assets:.1f}g[/bold]\n\n"
            "The Assessor invites you to present your wagon manifest and self-declare your physical inventory:\n"
            "  [1] Honest Declaration (Declare 100% - Pay full tithe, 0% audit risk, +1 Guild Standing)\n"
            "  [2] Customary Book-Value Write-Down (Declare 65% - 'Damaged & Weathered Cargo'; shelters ~35% of wealth, low audit risk)\n"
            "  [3] Aggressive Tax Evasion (Declare 30% - Slashing tithes; 55% audit risk, back-tithe + 50% fine + standing stripped)"
        )
        console.print(Panel(tallage_intro, border_style="gold1"))

        choice = Prompt.ask("\nChoose declaration method", choices=["1", "2", "3"], default="2")
        decl_type = "HONEST_100" if choice == "1" else ("CUSTOMARY_65" if choice == "2" else "AGGRESSIVE_30")

        result = self.player.conduct_tallage_audit(self.world, self.ledger, declaration_type=decl_type, day=30)

        if result.get("audit_caught"):
            console.print(f"\n[bold red]AUDIT DISASTER! The Guild Assessor inspected your wagon and caught the discrepancies![/bold red]")
            console.print(f"[red]Slapped with {result['punitive_fine']:.1f}g fine and back-taxes. Total tithe extracted: {result['tithe_paid']:.1f}g. Stripped of Guild Standing![/red]")
        elif result.get("is_audited"):
            console.print(f"\n[bold yellow]The Assessor glanced over your manifests and accepted your book-value write-down without inquiry.[/bold yellow]")
            console.print(f"[green]Paid {result['tithe_paid']:.1f}g. Sheltered {result['wealth_sheltered']:.1f}g in cargo![/green]")
        elif decl_type == "HONEST_100":
            console.print(f"\n[bold green]Clean books praised by the Assessor! Paid {result['tithe_paid']:.1f}g. Standing elevated across merchant guilds![/bold green]")
        else:
            console.print(f"\n[bold green]Assessment concluded smoothly. Paid {result['tithe_paid']:.1f}g. Sheltered {result['wealth_sheltered']:.1f}g from guild tithes![/bold green]")

        Prompt.ask("\nPress Enter to proceed to Chronicle Reckoning")

    def handle_end_of_month(self, interactive: bool = True):
        if len(getattr(self.player, "tallage_history", [])) == 0:
            self.handle_day_30_tallage(interactive=interactive)

        console.clear()
        self.render_header()
        vault_total = sum(self.player.guild_bank_balances.values()) if hasattr(self.player, "guild_bank_balances") else 0.0
        total_net_worth = self.player.gold + vault_total
        profit = total_net_worth - 250.0

        eom_panel = (
            "[bold yellow]THE MONTH 1 COUNTING-HOUSE RECKONING[/bold yellow]\n\n"
            f"The thirty-day trade cycle has concluded. The Mercantile Guild summons {self.player.name} to close the books.\n\n"
            f"  * Starting Stake:   250.00 gold\n"
            f"  * Final Net Worth:  {total_net_worth:.2f} gold (Purse: {self.player.gold:.1f}g, Vault: {vault_total:.1f}g)\n"
            f"  * Net Profit / Loss: [{'bold green' if profit >= 0 else 'bold red'}]{profit:+.2f} gold[/]\n"
            f"  * Hired Retainers:  {len(self.player.mercenaries)} swords on payroll\n"
            f"  * Final Location:   {self.player.current_city.upper() if self.player.current_city else 'THE ROAD'}\n\n"
            "[cyan]Compiling month_1_chronicle_payload.json and invoking AI Chronicler...[/cyan]"
        )
        console.print(Panel(eom_panel, border_style="yellow"))

        # 1. Export JSON Payload
        payload = export_chronicle_payload(self.engine, output_filepath="month_1_chronicle_payload.json")
        console.print(f"[green]✓ Exported master JSON payload ({len(payload['player_journey_log'])} log entries, {len(payload['verified_causal_chains'])} verified chains, {len(payload['unresolved_mysteries'])} mysteries).[/green]")

        # 2. Invoke Chronicler Narrator
        generate_chronicle(
            payload_filepath="month_1_chronicle_payload.json",
            output_filepath="month_1_chronicle_story.md",
            preview_filepath="month_1_prompt_preview.txt",
        )

        if os.path.exists("month_1_chronicle_story.md"):
            with open("month_1_chronicle_story.md", "r", encoding="utf-8") as f:
                story_snippet = f.read()[:900]
            console.print(Panel(story_snippet + "\n\n[dim]... (Full chronicle preserved in month_1_chronicle_story.md)[/dim]", title="Month 1 Chronicle Chapter", border_style="green"))

        if not interactive:
            return

        cont = Confirm.ask("\nWould you like to extend your mercantile venture into Month 2?", default=True)
        if cont:
            console.print("[green]Resuming enterprise for Month 2![/green]")
            time.sleep(1)
        else:
            console.print("[bold cyan]Session archived. The realm remembers your trade roads.[/bold cyan]")
            sys.exit(0)


def run_automated_demo():
    """
    Non-interactive programmatic demonstration for headless verification and test runners.
    Simulates a full merchant enterprise from Day 1 to Day 30, testing stale ledgers,
    tavern gossip, road crises, forensic inquiries, and the End-of-Month Chronicler.
    """
    print("==================================================================")
    print("  RUNNING AUTOMATED PLAY_GAME.PY DEMONSTRATION")
    print("==================================================================")
    game = MerchantGameCLI(seed=42)

    # 1. Inspect initial stale ledger
    oakhaven = game.world.get_city("oakhaven")
    krag_data = game.player.known_market_data["kraghold"]
    print(f"Day 1: Player in {oakhaven.name}. Believed Kraghold Grain price: {krag_data['prices']['Grain']}g ({krag_data['source']})")

    # 2. Buy round in tavern to gather road gossip
    success, summary, gossip = game.player.gather_road_gossip(game.world, day=1, cost=5.0)
    print(f"\nTavern Gossip: {summary}")
    updated_krag = game.player.known_market_data["kraghold"]
    print(f"Updated Believed Kraghold Grain price: {updated_krag['prices']['Grain']:.1f}g ({updated_krag['source']})")

    # 3. Mercenary check & Dwarf Fortress multi-trait candidate vetting
    starter_merc = game.player.mercenaries[0]
    print(f"\nHired Retainers: {len(game.player.mercenaries)} swords ({starter_merc.name}, wage: {starter_merc.daily_wage}g)")
    print(f"Starter Retainer Traits: {starter_merc.traits} | Discovered: {starter_merc.discovered_traits}")

    recruits = game.city_recruits.get("oakhaven", [])
    if recruits:
        candidate = recruits[0]
        print(f"\nTavern Candidate Available: {candidate.name} ({candidate.get_skill_title()})")
        print(f"  First Impression: \"{candidate.first_impression}\"")
        print(f"  Pre-Vetting Discovered Traits: {candidate.discovered_traits} (Hidden: {len(candidate.traits) - len(candidate.discovered_traits)})")
        
        # Vet candidate with barkeep for 5g
        v_success, v_summary, v_trait = game.player.vet_mercenary_candidate(candidate, day=1, cost=5.0)
        print(f"  Barkeep Vetting (5g): {v_summary}")
        print(f"  Post-Vetting Discovered Traits: {candidate.discovered_traits}")

    # 4. Buy goods and travel to Kraghold
    game.player.buy_goods("Grain", 15.0, game.world, game.ledger, day=1)
    game.player.start_travel("kraghold", game.world, day=1)

    while game.player.current_road:
        telemetry = game.engine.step_one_day(skip_crisis_check=False)
        crisis = telemetry.get("road_crisis")
        if crisis:
            print(f"\n[Crisis Triggered on Day {telemetry['day']}]: {crisis.title}")
            res = resolve_road_crisis(crisis, 1, game.player, game.world.get_road(game.player.current_road), telemetry["day"])
            print(f"  Decision Outcome: {res.outcome_summary}")
        if telemetry.get("player_arrived"):
            print(f"Arrived safely in {game.world.get_city(game.player.current_city).name} on Day {game.engine.current_day - 1}!")
            break

    # 5. Sell cargo in Kraghold
    print(f"\nArrived in Kraghold. Selling 15.0 Grain...")
    game.player.sell_goods("Grain", 15.0, game.world, game.ledger, day=game.engine.current_day)
    print(f"Purse after sale: {game.player.gold:.1f}g")

    # 6. Forensic inquiry in Kraghold (Tier 1)
    success, inq_summary, events = game.player.forensic_market_inquiry(
        tier=1, world=game.world, ledger=game.ledger, day=game.engine.current_day
    )
    print(f"\nForensic Inquiry: {inq_summary}")

    # 7. Advance simulation to Day 30
    print("\nAdvancing simulation to Day 30 counting-house...")
    while game.engine.current_day < 30:
        game.engine.step_one_day(skip_crisis_check=True)

    # 8. Trigger End of Month Counting-House Reckoning (non-interactive)
    game.handle_end_of_month(interactive=False)

    print(f"\nPlayer Purse: {game.player.gold:.1f}g | Inventory: {game.player.inventory}")
    print("play_game.py demo run succeeded without errors.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="The Merchant Chronicle")
    parser.add_argument("--demo", "--test", action="store_true", help="Run automated 30-day headless verification demo")
    parser.add_argument("--cli", action="store_true", help="Run legacy Rich terminal CLI loop")
    parser.add_argument("--port", type=int, default=8080, help="Local web server port (default: 8080)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser")
    parser.add_argument("--seed", type=int, default=None, help="Optional world generation seed")
    args = parser.parse_args()

    if args.demo:
        run_automated_demo()
    elif args.cli:
        game = MerchantGameCLI(seed=args.seed)
        game.main_city_loop()
    else:
        from engine.web_server import start_web_server

        start_web_server(
            host="127.0.0.1",
            port=args.port,
            open_browser=not args.no_browser,
            seed=args.seed,
        )
