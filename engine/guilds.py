"""
Merchant Guilds, Counting-House Banking, Credit Leverage, & Tallage Audits.
Inspired by Spice and Wolf (the Rowen Guild, Milone Company, and Latpaeron credit crisis).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum, IntEnum
import random
from typing import Dict, List, Optional, Any, Tuple

from .models import Commodity, SettlementTier, CivicTrait, CausalEvent


class GuildEthos(str, Enum):
    BANKING_SYNDICATE = "Banking Syndicate"     # Specializes in letters of credit, lower loan interest (10%)
    FRONTIER_PIONEERS = "Frontier Pioneers"     # High-yield supply contracts, aggressive branch expansion
    MONOPOLY_CARTEL = "Monopoly Cartel"         # High margin surcharges, steep outsider fees, strict corners


class GuildStanding(IntEnum):
    OUTSIDER = 0           # Standard customer; subject to cartel surcharges
    ASSOCIATE_FACTOR = 1   # Access to credit loans, courier board, wholesale pricing
    SENIOR_SYNDIC = 2      # Max credit limit (2.5x), discounted wire fees, council voting rights


@dataclass
class GuildContract:
    """
    Commercial supply contract offered by a merchant guild.
    e.g. Deliver 20 units of Iron Ore to Kraghold Branch within 10 days for a +20% bonus.
    """
    contract_id: str
    guild_id: str
    origin_city_id: str
    target_city_id: str
    commodity: str
    quantity: float
    bonus_multiplier: float = 0.20  # +20% price bonus over market
    standing_reward: int = 1
    issued_day: int = 1
    deadline_day: int = 11
    completed: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_id": self.contract_id,
            "guild_id": self.guild_id,
            "origin_city_id": self.origin_city_id,
            "target_city_id": self.target_city_id,
            "commodity": self.commodity,
            "quantity": self.quantity,
            "bonus_multiplier": self.bonus_multiplier,
            "standing_reward": self.standing_reward,
            "issued_day": self.issued_day,
            "deadline_day": self.deadline_day,
            "completed": self.completed,
        }


@dataclass
class PromissoryLoan:
    """
    12-day promissory margin loan issued by a counting-house.
    """
    loan_id: str
    guild_id: str
    principal: float
    interest_rate: float
    total_due: float
    borrowed_day: int
    due_day: int
    status: str = "ACTIVE"  # "ACTIVE", "REPAID_IN_FULL", "DEFAULTED"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "loan_id": self.loan_id,
            "guild_id": self.guild_id,
            "principal": round(self.principal, 2),
            "interest_rate": round(self.interest_rate, 3),
            "total_due": round(self.total_due, 2),
            "borrowed_day": self.borrowed_day,
            "due_day": self.due_day,
            "status": self.status,
        }


@dataclass
class MerchantGuild:
    """
    A commercial trade guild operating counting-houses and branch networks.
    """
    guild_id: str
    name: str
    motto: str
    ethos: GuildEthos
    specialty_commodity: str
    headquarters_city_id: str
    branch_city_ids: List[str] = field(default_factory=list)
    rival_caravan_ids: List[str] = field(default_factory=list)
    treasury_wealth: float = 5000.0
    cartel_embargo_until: int = 0
    embargoed_city_id: Optional[str] = None
    active_contracts: List[GuildContract] = field(default_factory=list)

    def has_presence_in(self, city_id: str) -> bool:
        return city_id == self.headquarters_city_id or city_id in self.branch_city_ids

    def get_interest_rate(self) -> float:
        if self.ethos == GuildEthos.BANKING_SYNDICATE:
            return 0.10
        elif self.ethos == GuildEthos.MONOPOLY_CARTEL:
            return 0.15
        return 0.12

    def to_dict(self) -> Dict[str, Any]:
        return {
            "guild_id": self.guild_id,
            "name": self.name,
            "motto": self.motto,
            "ethos": self.ethos.value if isinstance(self.ethos, GuildEthos) else str(self.ethos),
            "specialty_commodity": self.specialty_commodity,
            "headquarters_city_id": self.headquarters_city_id,
            "branch_city_ids": list(self.branch_city_ids),
            "rival_caravan_ids": list(self.rival_caravan_ids),
            "treasury_wealth": round(self.treasury_wealth, 1),
            "cartel_embargo_until": self.cartel_embargo_until,
            "embargoed_city_id": self.embargoed_city_id,
            "active_contracts": [c.to_dict() for c in self.active_contracts],
        }


# ---------------------------------------------------------------------------
# Business Logic: Banking, Loans, Defaults, and Tallage
# ---------------------------------------------------------------------------

def calculate_player_net_worth(player: Any, world: Any) -> float:
    """
    Calculates total merchant net worth:
    Pouch Gold + Guild Bank Balances + Current Market Valuation of Cargo.
    """
    city = world.get_city(player.current_city) if player.current_city in world.cities else None
    cargo_val = 0.0
    if city:
        for comm, qty in player.inventory.items():
            if qty > 0 and comm in city.current_prices:
                cargo_val += city.current_prices[comm] * qty

    bank_total = sum(player.guild_bank_balances.values()) if hasattr(player, "guild_bank_balances") else 0.0
    return player.gold + bank_total + cargo_val


def calculate_borrowing_limit(player: Any, guild: MerchantGuild, world: Any) -> float:
    """
    Calculates maximum margin loan principal based on net worth and guild standing:
    - Associate Factor (Standing == 1): up to 1.5x net worth
    - Senior Syndic (Standing >= 2): up to 2.5x net worth
    - Outsider (Standing == 0): 0.0 (must join or be promoted)
    """
    standing = player.get_guild_standing(guild.guild_id)
    if standing < GuildStanding.ASSOCIATE_FACTOR:
        # Outsiders cannot borrow on commercial margin
        return 0.0

    net_worth = calculate_player_net_worth(player, world)
    multiplier = 1.5 if standing == GuildStanding.ASSOCIATE_FACTOR else 2.5
    return round(net_worth * multiplier, 2)


def issue_promissory_loan(
    player: Any,
    guild: MerchantGuild,
    amount: float,
    day: int,
    world: Any,
    ledger: Any,
) -> Tuple[bool, str, Optional[PromissoryLoan]]:
    """
    Issues a 12-day commercial promissory loan to the player.
    """
    if player.active_loan is not None:
        return False, "You already have an outstanding promissory loan! Repay your current debt before securing new credit.", None

    if player.is_defaulted_debtor.get(guild.guild_id, False):
        return False, f"The counting-house masters of {guild.name} refuse credit to a defaulted debtor.", None

    standing = player.get_guild_standing(guild.guild_id)
    if standing < GuildStanding.ASSOCIATE_FACTOR:
        return False, f"Only Associate Factors or Senior Syndics of {guild.name} hold borrowing privileges.", None

    max_limit = calculate_borrowing_limit(player, guild, world)
    if amount <= 0 or amount > max_limit:
        return False, f"Loan amount must be between 1g and your credit limit ({max_limit:.1f}g).", None

    rate = guild.get_interest_rate()
    total_due = round(amount * (1.0 + rate), 2)
    due_day = day + 12

    loan = PromissoryLoan(
        loan_id=f"loan_{guild.guild_id}_{day:02d}",
        guild_id=guild.guild_id,
        principal=amount,
        interest_rate=rate,
        total_due=total_due,
        borrowed_day=day,
        due_day=due_day,
        status="ACTIVE",
    )

    player.active_loan = loan
    player.gold += amount
    player.loan_history.append(loan)

    city_id = player.current_city or "unknown"
    if ledger:
        ledger.record_event(
            day=day,
            parent_event_id=None,
            location_id=city_id,
            event_type="PROMISSORY_LOAN_ISSUED",
            mechanical_delta={
                "principal": amount,
                "interest_rate": rate,
                "total_due": total_due,
                "due_day": due_day,
                "guild_id": guild.guild_id,
            },
            truth_summary=(
                f"{player.name} signed a 12-day promissory bill of {amount:.1f}g with {guild.name} "
                f"at {rate*100:.0f}% interest, with {total_due:.1f}g due by Day {due_day}."
            ),
            discovered_by_player=True,
            actors_involved=[player.name, guild.name],
        )

    player.log_journey(
        day=day,
        location_id=city_id,
        action_type="LOAN_TAKEN",
        summary=f"Secured a {amount:.1f}g promissory loan from {guild.name} counting-house (Total due: {total_due:.1f}g by Day {due_day}).",
        details={"principal": amount, "total_due": total_due, "due_day": due_day, "guild": guild.name},
    )

    return True, f"Issued promissory note: {amount:.1f}g credited to purse. {total_due:.1f}g due on Day {due_day}.", loan


def repay_promissory_loan(
    player: Any,
    guild: MerchantGuild,
    ledger: Any,
    day: int,
) -> Tuple[bool, str]:
    """
    Repays the active promissory loan in full from player's purse or bank balance.
    """
    loan = player.active_loan
    if not loan:
        return False, "You do not have any active loans to repay."

    if loan.guild_id != guild.guild_id:
        return False, f"This loan was issued by {loan.guild_id}. It must be repaid at that guild's branch."

    total_due = loan.total_due
    available_funds = player.gold + player.guild_bank_balances.get(guild.guild_id, 0.0)

    if available_funds < total_due:
        return False, f"Insufficient funds to settle debt! Total due: {total_due:.1f}g, but you hold only {available_funds:.1f}g across purse and bank."

    # Pay from purse first, remainder from bank
    if player.gold >= total_due:
        player.gold -= total_due
    else:
        remainder = total_due - player.gold
        player.gold = 0.0
        cur_bal = player.guild_bank_balances.get(guild.guild_id, 0.0)
        player.guild_bank_balances[guild.guild_id] = max(0.0, round(cur_bal - remainder, 2))

    loan.status = "REPAID_IN_FULL"
    player.active_loan = None

    # If player was previously a defaulted debtor with this guild, clear delinquency
    if player.is_defaulted_debtor.get(guild.guild_id, False):
        player.is_defaulted_debtor[guild.guild_id] = False

    city_id = player.current_city or "unknown"
    if ledger:
        ledger.record_event(
            day=day,
            parent_event_id=None,
            location_id=city_id,
            event_type="PROMISSORY_LOAN_REPAID",
            mechanical_delta={"total_repaid": total_due, "guild_id": guild.guild_id},
            truth_summary=f"{player.name} honored promissory note #{loan.loan_id}, repaying {total_due:.1f}g in full to {guild.name}.",
            discovered_by_player=True,
            actors_involved=[player.name, guild.name],
        )

    player.log_journey(
        day=day,
        location_id=city_id,
        action_type="LOAN_REPAID",
        summary=f"Repaid promissory debt of {total_due:.1f}g to {guild.name} in full. Credit reputation intact.",
        details={"repaid_amount": total_due, "guild": guild.name},
    )

    return True, f"Debt cleared in full! Paid {total_due:.1f}g to {guild.name} Counting-House."


def process_loan_default(
    player: Any,
    guild: MerchantGuild,
    world: Any,
    ledger: Any,
    day: int,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    The Default Guillotine:
    When day > loan.due_day and debt remains unpaid, the guild seizes bank deposits
    and repossesses wagon cargo at a brutal 50% fire-sale valuation.
    """
    loan = player.active_loan
    if not loan or loan.status != "ACTIVE":
        return False, "No active loan found.", {}

    total_due = loan.total_due
    city_id = player.current_city or guild.headquarters_city_id
    city = world.get_city(city_id) if city_id in world.cities else world.get_city(guild.headquarters_city_id)

    # 1. Seize guild bank balance
    bank_balance = player.guild_bank_balances.get(guild.guild_id, 0.0)
    seized_bank = min(total_due, bank_balance)
    if seized_bank > 0.0:
        player.guild_bank_balances[guild.guild_id] = max(0.0, round(bank_balance - seized_bank, 2))
    remaining_debt = total_due - seized_bank

    # 2. Fire-sale cargo repossession at 50% valuation
    repossessed_cargo: Dict[str, float] = {}
    repossessed_value = 0.0

    if remaining_debt > 0:
        for comm, qty in list(player.inventory.items()):
            if qty <= 0:
                continue
            spot_price = city.current_prices.get(comm, 20.0)
            fire_sale_price = spot_price * 0.50
            needed_qty = remaining_debt / fire_sale_price

            taken_qty = min(qty, needed_qty)
            val = taken_qty * fire_sale_price

            player.inventory[comm] -= taken_qty
            repossessed_cargo[comm] = round(taken_qty, 1)
            repossessed_value += val
            remaining_debt -= val

            if remaining_debt <= 0.01:
                remaining_debt = 0.0
                break

    # 3. Penalties
    loan.status = "DEFAULTED"
    player.active_loan = None
    player.guild_standing[guild.guild_id] = GuildStanding.OUTSIDER
    player.is_defaulted_debtor[guild.guild_id] = True

    default_details = {
        "loan_id": loan.loan_id,
        "guild_id": guild.guild_id,
        "original_debt": total_due,
        "seized_bank": round(seized_bank, 2),
        "repossessed_cargo": repossessed_cargo,
        "repossessed_value": round(repossessed_value, 2),
        "uncovered_debt": round(max(0.0, remaining_debt), 2),
    }

    if ledger:
        ledger.record_event(
            day=day,
            parent_event_id=None,
            location_id=city_id,
            event_type="PLAYER_LOAN_DEFAULT",
            mechanical_delta=default_details,
            truth_summary=(
                f"DEFAULT GUILLOTINE: {player.name} failed to honor promissory debt of {total_due:.1f}g to {guild.name}. "
                f"Guild reeves seized {seized_bank:.1f}g in bank deposits and repossessed cargo at 50% liquidation value "
                f"({repossessed_value:.1f}g). Standing stripped to Outsider."
            ),
            discovered_by_player=True,
            actors_involved=[player.name, guild.name, "Guild Bailiff"],
        )

    summary_msg = (
        f"DEFAULT GUILLOTINE: {guild.name} seized {seized_bank:.1f}g bank deposits and "
        f"repossessed wagon cargo ({repossessed_cargo}) at 50% distress valuation. Stripped of Guild Standing!"
    )

    player.log_journey(
        day=day,
        location_id=city_id,
        action_type="LOAN_DEFAULT",
        summary=summary_msg,
        details=default_details,
    )

    return True, summary_msg, default_details


def deposit_guild_bank(
    player: Any,
    guild: MerchantGuild,
    amount: float,
    day: int,
) -> Tuple[bool, str]:
    """
    Deposits gold from the player's purse into the safe counting-house ledger.
    100% immune to road banditry and highway tolls.
    """
    if amount <= 0:
        return False, "Deposit amount must be positive."

    if player.gold < amount:
        return False, f"Insufficient pouch gold ({player.gold:.1f}g) to deposit {amount:.1f}g."

    player.gold -= amount
    player.guild_bank_balances[guild.guild_id] = player.guild_bank_balances.get(guild.guild_id, 0.0) + amount

    loc = player.current_city or "unknown"
    player.log_journey(
        day=day,
        location_id=loc,
        action_type="BANK_DEPOSIT",
        summary=f"Deposited {amount:.1f}g into {guild.name} Counting-House (Protected from road theft).",
        details={"deposited": amount, "balance": player.guild_bank_balances[guild.guild_id]},
    )

    return True, f"Deposited {amount:.1f}g. New balance with {guild.name}: {player.guild_bank_balances[guild.guild_id]:.1f}g."


def withdraw_guild_bank(
    player: Any,
    guild: MerchantGuild,
    amount: float,
    current_city_id: str,
    day: int,
) -> Tuple[bool, str]:
    """
    Withdraws gold from the guild bank.
    If withdrawing outside the guild headquarters, charges a 2% inter-branch wire fee
    (1% for Senior Syndics).
    """
    balance = player.guild_bank_balances.get(guild.guild_id, 0.0)
    if amount <= 0:
        return False, "Withdrawal amount must be positive."

    if balance < amount:
        return False, f"Insufficient bank balance ({balance:.1f}g) to withdraw {amount:.1f}g."

    standing = player.get_guild_standing(guild.guild_id)
    is_interbranch = (current_city_id != guild.headquarters_city_id)

    wire_fee_rate = 0.0
    if is_interbranch:
        wire_fee_rate = 0.01 if standing >= GuildStanding.SENIOR_SYNDIC else 0.02

    wire_fee = round(amount * wire_fee_rate, 2)
    net_received = round(amount - wire_fee, 2)

    player.guild_bank_balances[guild.guild_id] = max(
        0.0, round(player.guild_bank_balances.get(guild.guild_id, 0.0) - amount, 2)
    )
    player.gold += net_received

    msg = f"Withdrew {amount:.1f}g from {guild.name}."
    if wire_fee > 0:
        msg += f" Paid {wire_fee:.1f}g ({wire_fee_rate*100:.0f}%) inter-branch dispatch fee. Net coin: +{net_received:.1f}g."

    player.log_journey(
        day=day,
        location_id=current_city_id,
        action_type="BANK_WITHDRAW",
        summary=msg,
        details={"withdrawn": amount, "wire_fee": wire_fee, "net_received": net_received},
    )

    return True, msg


# ---------------------------------------------------------------------------
# Day 30 Counting-House Tallage & Tax Sheltering
# ---------------------------------------------------------------------------

def conduct_tallage_assessment(
    player: Any,
    world: Any,
    ledger: Any,
    declaration_type: str,  # "HONEST_100", "CUSTOMARY_65", "AGGRESSIVE_30"
    day: int = 30,
    rng: Optional[random.Random] = None,
) -> Dict[str, Any]:
    """
    Executes the Day-30 Counting-House Tallage & Net Worth Tithe.
    Tithe: 10% of merchant wealth.
    Transparent assets: guild_bank_balances (100% visible, taxed automatically).
    Self-declared assets: Physical cargo + purse gold.
    """
    if rng is None:
        rng = random.Random(day + 77)

    city_id = player.current_city or "oakhaven"
    city = world.get_city(city_id) if city_id in world.cities else list(world.cities.values())[0]

    # Calculate true values
    true_cargo_val = sum(city.current_prices.get(comm, 20.0) * qty for comm, qty in player.inventory.items() if qty > 0)
    true_purse_gold = player.gold
    true_physical_assets = true_cargo_val + true_purse_gold
    transparent_bank_total = sum(player.guild_bank_balances.values())
    true_total_net_worth = transparent_bank_total + true_physical_assets

    # Transparent bank tax: 10% automatically deducted from bank
    bank_tax = round(transparent_bank_total * 0.10, 2)
    # Deduct from banks proportionally
    for gid, b_bal in list(player.guild_bank_balances.items()):
        if transparent_bank_total > 0:
            deduct = round((b_bal / transparent_bank_total) * bank_tax, 2)
            player.guild_bank_balances[gid] = max(0.0, b_bal - deduct)

    # Identify the conducting Guild (independent from municipal city administration)
    local_guilds = world.get_guilds_in_city(city_id) if hasattr(world, "get_guilds_in_city") else []
    assessing_guild = None
    if local_guilds:
        for g in local_guilds:
            if player.get_guild_standing(g.guild_id) > GuildStanding.OUTSIDER:
                assessing_guild = g
                break
        if not assessing_guild:
            assessing_guild = local_guilds[0]
    elif hasattr(world, "guilds") and world.guilds:
        assessing_guild = list(world.guilds.values())[0]

    gid = assessing_guild.guild_id if assessing_guild else ""
    standing = player.get_guild_standing(gid) if gid else GuildStanding.OUTSIDER

    # Self-declaration calculation
    declared_rate = 1.0
    audit_risk = 0.0
    sheltered_wealth = 0.0

    if declaration_type == "HONEST_100":
        declared_rate = 1.0
        audit_risk = 0.0
    elif declaration_type == "CUSTOMARY_65":
        # The classic Spice and Wolf write-down of "damaged/weathered inventory".
        # This is an internal guild assessment, independent of municipal city customs.
        declared_rate = 0.65
        base_risk = 0.06
        # Guild ethos modifier: Monopoly Cartels are hawk-eyed, Frontier Pioneers are lenient
        if assessing_guild:
            if assessing_guild.ethos == GuildEthos.MONOPOLY_CARTEL:
                base_risk += 0.04
            elif assessing_guild.ethos == GuildEthos.FRONTIER_PIONEERS:
                base_risk -= 0.02

        # Standing modifier: Senior Syndics enjoy fellow council trust; defaulted debtors get extra scrutiny
        if standing >= GuildStanding.SENIOR_SYNDIC:
            base_risk -= 0.04
        if getattr(player, "is_defaulted_debtor", False):
            base_risk += 0.10

        audit_risk = max(0.01, min(0.40, base_risk))

    elif declaration_type == "AGGRESSIVE_30":
        declared_rate = 0.30
        base_risk = 0.55
        if assessing_guild and assessing_guild.ethos == GuildEthos.MONOPOLY_CARTEL:
            base_risk += 0.10
        if getattr(player, "is_defaulted_debtor", False):
            base_risk += 0.15
        if standing >= GuildStanding.SENIOR_SYNDIC:
            base_risk -= 0.15

        audit_risk = max(0.20, min(0.90, base_risk))
    else:
        declared_rate = 1.0
        audit_risk = 0.0

    declared_physical_val = true_physical_assets * declared_rate
    undeclared_physical_val = true_physical_assets - declared_physical_val
    physical_tax = round(declared_physical_val * 0.10, 2)

    # Pay physical tax from purse
    tax_paid_purse = min(player.gold, physical_tax)
    player.gold -= tax_paid_purse
    total_tax_paid = bank_tax + tax_paid_purse

    is_audited = (rng.random() < audit_risk) if audit_risk > 0 else False
    audit_caught = False
    punitive_fine = 0.0

    if is_audited and undeclared_physical_val > 10.0:
        audit_caught = True
        back_taxes = round(undeclared_physical_val * 0.10, 2)
        punitive_fine = round(back_taxes * 0.50, 2)
        penalty_total = back_taxes + punitive_fine

        # Deduct penalty from gold or bank
        if player.gold >= penalty_total:
            player.gold -= penalty_total
        else:
            rem = penalty_total - player.gold
            player.gold = 0.0
            for gid in player.guild_bank_balances:
                if player.guild_bank_balances[gid] >= rem:
                    player.guild_bank_balances[gid] -= rem
                    rem = 0.0
                    break
                else:
                    rem -= player.guild_bank_balances[gid]
                    player.guild_bank_balances[gid] = 0.0

        total_tax_paid += penalty_total

        # Strip standing in local guilds
        for gid in player.guild_standing:
            player.guild_standing[gid] = GuildStanding.OUTSIDER

        if ledger:
            ledger.record_event(
                day=day,
                parent_event_id=None,
                location_id=city_id,
                event_type="GUILD_TALLAGE_AUDIT_CAUGHT",
                mechanical_delta={
                    "undeclared_value": undeclared_physical_val,
                    "back_taxes": back_taxes,
                    "punitive_fine": punitive_fine,
                },
                truth_summary=(
                    f"TALLAGE FRAUD EXPOSED: Guild Assessors inspected {player.name}'s warehouse and cargo logs, "
                    f"discovering {undeclared_physical_val:.1f}g in hidden inventory. Slapped with {back_taxes:.1f}g back-tithe "
                    f"and {punitive_fine:.1f}g punitive fine. Guild standing stripped!"
                ),
                discovered_by_player=True,
                actors_involved=[player.name, "Guild Tallage Assessor"],
            )

        player.log_journey(
            day=day,
            location_id=city_id,
            action_type="TALLAGE_AUDIT_CAUGHT",
            summary=f"Guild Assessors exposed under-declared cargo! Levied {back_taxes:.1f}g back-taxes + {punitive_fine:.1f}g fine. Stripped of standing.",
            details={"undeclared": undeclared_physical_val, "back_taxes": back_taxes, "fine": punitive_fine},
        )
    elif declaration_type == "HONEST_100":
        # Raise guild standing
        for gid in player.guild_standing:
            if player.guild_standing[gid] < GuildStanding.SENIOR_SYNDIC:
                player.guild_standing[gid] = GuildStanding(player.guild_standing[gid] + 1)
        player.log_journey(
            day=day,
            location_id=city_id,
            action_type="TALLAGE_HONEST_PAID",
            summary=f"Paid full 10% Tallage tithe ({total_tax_paid:.1f}g) with clean books. Guild standing elevated!",
            details={"total_tax_paid": total_tax_paid},
        )
    else:
        # Successfully sheltered wealth!
        sheltered_wealth = undeclared_physical_val
        saved_tax = sheltered_wealth * 0.10
        player.log_journey(
            day=day,
            location_id=city_id,
            action_type="TALLAGE_SHELTERED",
            summary=(
                f"Successfully concluded Day-30 Tallage assessment via {declaration_type}. "
                f"Sheltered ~{sheltered_wealth:.1f}g in physical inventory; saved {saved_tax:.1f}g in guild tithes."
            ),
            details={"sheltered_wealth": sheltered_wealth, "saved_tax": saved_tax, "tax_paid": total_tax_paid},
        )

    result = {
        "day": day,
        "assessed_net_worth": round(true_total_net_worth, 2),
        "transparent_bank_total": round(transparent_bank_total, 2),
        "true_physical_assets": round(true_physical_assets, 2),
        "declaration_type": declaration_type,
        "declared_rate": declared_rate,
        "declared_physical_val": round(declared_physical_val, 2),
        "wealth_sheltered": round(sheltered_wealth, 2),
        "tithe_paid": round(total_tax_paid, 2),
        "is_audited": is_audited,
        "audit_caught": audit_caught,
        "punitive_fine": round(punitive_fine, 2),
        "audit_result": "AUDIT_CAUGHT_PENALIZED" if audit_caught else ("PASSED_AUDIT" if is_audited else "PASSED_UNNOTICED"),
    }

    player.tallage_history.append(result)
    return result
