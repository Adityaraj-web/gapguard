"""Integer port of F05 `contracts/src/market/LiquidationMath.sol` (itself a line-by-line port of Aave V4 at aave/aave-v4
c1856d5). Every function keeps the Solidity name (snake_case) and operation order; formula ids F1–F21 as in
docs/notes/aave-v4-liquidation.md. Proven by tests/test_replay_aavemath.py against all 155 liquidation vectors.

Units: prices 8 decimals; Value 1e26 = $1; HF in WAD; CF, bonus, fee and bonus factor in BPS (bonus above 10,000);
debt in asset units scaled by RAY. Python ints do not overflow: where Solidity would revert on overflow, inputs here
never come close (the replay's amounts are < 2^128).
"""
from __future__ import annotations

from dataclasses import dataclass

WAD = 10**18
RAY = 10**27
PERCENTAGE_FACTOR = 10**4
WAD_DECIMALS = 18
HEALTH_FACTOR_LIQUIDATION_THRESHOLD = 10**18
DUST_LIQUIDATION_THRESHOLD = 1000 * 10**26
VIRTUAL_ASSETS = 10**6
VIRTUAL_SHARES = 10**6
UINT_MAX = 2**256 - 1


class MustNotLeaveDust(Exception):
    """LL L684–688 (F14)."""


@dataclass(frozen=True)
class LiquidationConfig:
    target_hf: int          # WAD
    hf_for_max_bonus: int   # WAD
    bonus_factor: int       # BPS


@dataclass(frozen=True)
class HubTotals:
    added_assets: int = 0
    added_shares: int = 0


@dataclass(frozen=True)
class CollateralValueIn:
    assets: int
    price: int
    decimals: int
    collateral_factor: int


@dataclass(frozen=True)
class DebtValueIn:
    debt_ray: int
    price: int
    decimals: int


@dataclass(frozen=True)
class AccountData:
    health_factor: int
    total_collateral_value: int
    total_debt_value_ray: int
    active_collateral_count: int
    borrow_count: int
    weighted: int = 0       # sum(cf * value): avgCollateralFactor before normalisation (diagnostics)


@dataclass(frozen=True)
class CoreParams:
    collateral_hub: HubTotals
    supplied_shares: int
    collateral_asset_decimals: int
    collateral_asset_price: int
    drawn_shares: int
    premium_debt_ray: int
    drawn_index: int
    total_debt_value_ray: int
    debt_asset_decimals: int
    debt_asset_price: int
    debt_to_cover: int
    collateral_factor: int
    health_factor_for_max_bonus: int
    liquidation_bonus_factor: int
    max_liquidation_bonus: int
    target_health_factor: int
    health_factor: int
    liquidation_fee: int


@dataclass(frozen=True)
class Amounts:
    liquidation_bonus: int
    collateral_shares_to_liquidate: int
    collateral_shares_to_liquidator: int
    drawn_shares_to_liquidate: int
    premium_debt_ray_to_liquidate: int
    repay: int
    seized: int
    to_liquidator: int
    protocol_fee: int


@dataclass(frozen=True)
class MarketCollateral:
    amount: int
    price: int
    decimals: int
    collateral_factor: int
    max_liquidation_bonus: int
    liquidation_fee: int


# ---------------------------------------------------------------- helpers (WRM, PM, MU, SU, SM)
def ceil_div(a: int, b: int) -> int:
    return -((-a) // b)


def mul_div(a: int, b: int, c: int, up: bool = False) -> int:
    return ceil_div(a * b, c) if up else a * b // c


def percent_mul_down(value: int, pct: int) -> int:
    return value * pct // PERCENTAGE_FACTOR


def percent_mul_up(value: int, pct: int) -> int:
    return ceil_div(value * pct, PERCENTAGE_FACTOR)


def ray_mul_up(a: int, b: int) -> int:
    return ceil_div(a * b, RAY)


def to_wad(a: int) -> int:
    return a * WAD


def to_ray(a: int) -> int:
    return a * RAY


def from_ray_up(a: int) -> int:
    return ceil_div(a, RAY)


def bps_to_wad(a: int) -> int:
    return a * (WAD // PERCENTAGE_FACTOR)


def round_ray_up(a: int) -> int:
    return ceil_div(a, RAY) * RAY


def div_up(a: int, b: int) -> int:
    if b == 0:
        raise ZeroDivisionError("divUp")
    return ceil_div(a, b)


def to_value(amount: int, decimals: int, price: int) -> int:
    """F1, SU.toValue."""
    if decimals > WAD_DECIMALS:
        raise ValueError("decimals > 18")
    return amount * price * 10 ** (WAD_DECIMALS - decimals)


def preview_add_by_assets(h: HubTotals, assets: int) -> int:
    return mul_div(assets, h.added_shares + VIRTUAL_SHARES, h.added_assets + VIRTUAL_ASSETS)


def preview_add_by_shares(h: HubTotals, shares: int) -> int:
    return mul_div(shares, h.added_assets + VIRTUAL_ASSETS, h.added_shares + VIRTUAL_SHARES, up=True)


def preview_remove_by_shares(h: HubTotals, shares: int) -> int:
    return mul_div(shares, h.added_assets + VIRTUAL_ASSETS, h.added_shares + VIRTUAL_SHARES)


# ---------------------------------------------------------------- health factor (F2–F4)
def account_data(colls: list[CollateralValueIn], debts: list[DebtValueIn]) -> AccountData:
    weighted = tcv = tdv = n_coll = n_debt = 0
    for c in colls:
        if c.collateral_factor > 0 and c.assets > 0:
            v = to_value(c.assets, c.decimals, c.price)
            tcv += v
            weighted += c.collateral_factor * v
            n_coll += 1
    for d in debts:
        if d.debt_ray > 0:
            tdv += to_value(d.debt_ray, d.decimals, d.price)
            n_debt += 1
    hf = mul_div(bps_to_wad(weighted), RAY, tdv) if tdv > 0 else UINT_MAX
    return AccountData(hf, tcv, tdv, n_coll, n_debt, weighted)


# ---------------------------------------------------------------- bonus (F7)
def liquidation_bonus(hf_for_max_bonus: int, bonus_factor: int, hf: int, max_bonus: int) -> int:
    if hf <= hf_for_max_bonus:
        return max_bonus
    min_bonus = percent_mul_down(max_bonus - PERCENTAGE_FACTOR, bonus_factor) + PERCENTAGE_FACTOR
    return min_bonus + mul_div(max_bonus - min_bonus, HEALTH_FACTOR_LIQUIDATION_THRESHOLD - hf,
                               HEALTH_FACTOR_LIQUIDATION_THRESHOLD - hf_for_max_bonus)


# ---------------------------------------------------------------- amounts (F8–F17)
def debt_to_target_health_factor(total_debt_value_ray: int, debt_unit: int, debt_price: int, cf: int, bonus: int,
                                 hf: int, target_hf: int) -> int:
    """F8."""
    penalty = percent_mul_up(bps_to_wad(bonus), cf)
    return mul_div(total_debt_value_ray, debt_unit * (target_hf - hf), (target_hf - penalty) * to_wad(debt_price), up=True)


def _debt_to_liquidate(p: CoreParams, debt_unit: int, bonus: int) -> tuple[int, int]:
    """F9–F11."""
    to_target = debt_to_target_health_factor(p.total_debt_value_ray, debt_unit, p.debt_asset_price, p.collateral_factor,
                                             bonus, p.health_factor, p.target_health_factor)
    premium = min(round_ray_up(to_target), p.premium_debt_ray)
    if p.debt_to_cover < from_ray_up(premium):
        premium = to_ray(p.debt_to_cover)
    drawn = 0
    if premium == p.premium_debt_ray and premium < to_target:
        shares_to_target = div_up(to_target - premium, p.drawn_index)
        shares_to_cover = mul_div(p.debt_to_cover - from_ray_up(premium), RAY, p.drawn_index)
        drawn = min(shares_to_target, shares_to_cover, p.drawn_shares)
    remaining = (p.drawn_shares - drawn) * p.drawn_index + p.premium_debt_ray - premium
    if drawn < p.drawn_shares and to_value(remaining, p.debt_asset_decimals, p.debt_asset_price) < to_ray(DUST_LIQUIDATION_THRESHOLD):
        drawn, premium = p.drawn_shares, p.premium_debt_ray
    return drawn, premium


def _collateral_to_liquidate(p: CoreParams, coll_unit: int, debt_unit: int, drawn: int, premium: int, bonus: int) -> int:
    """F12."""
    debt_ray = drawn * p.drawn_index + premium
    c = mul_div(debt_ray, p.debt_asset_price * coll_unit * bonus,
                debt_unit * p.collateral_asset_price * PERCENTAGE_FACTOR * RAY)
    return preview_add_by_assets(p.collateral_hub, c)


def calculate(p: CoreParams) -> Amounts:
    coll_unit, debt_unit = 10 ** p.collateral_asset_decimals, 10 ** p.debt_asset_decimals
    bonus = liquidation_bonus(p.health_factor_for_max_bonus, p.liquidation_bonus_factor, p.health_factor,
                              p.max_liquidation_bonus)
    drawn, premium = _debt_to_liquidate(p, debt_unit, bonus)
    shares = _collateral_to_liquidate(p, coll_unit, debt_unit, drawn, premium, bonus)

    coll_dust = False                                                     # F13
    if shares < p.supplied_shares:
        rem = preview_remove_by_shares(p.collateral_hub, p.supplied_shares - shares)
        coll_dust = to_value(rem, p.collateral_asset_decimals, p.collateral_asset_price) < DUST_LIQUIDATION_THRESHOLD
    if shares > p.supplied_shares or (coll_dust and drawn < p.drawn_shares):
        shares = p.supplied_shares
        debt_ray = mul_div(preview_add_by_shares(p.collateral_hub, shares),
                           p.collateral_asset_price * debt_unit * PERCENTAGE_FACTOR * RAY,
                           p.debt_asset_price * coll_unit * bonus, up=True)
        if debt_ray <= p.premium_debt_ray:
            premium = min(round_ray_up(debt_ray), p.premium_debt_ray)
            drawn = 0
        else:
            premium = p.premium_debt_ray
            drawn = div_up(debt_ray - premium, p.drawn_index)
            if drawn > p.drawn_shares:
                drawn = p.drawn_shares
                shares = min(_collateral_to_liquidate(p, coll_unit, debt_unit, drawn, premium, bonus), p.supplied_shares)

    repay = ray_mul_up(drawn, p.drawn_index) + from_ray_up(premium)        # F14, F16
    if p.debt_to_cover < repay:
        raise MustNotLeaveDust()
    to_liq_shares = shares - mul_div(shares, p.liquidation_fee * (bonus - PERCENTAGE_FACTOR),     # F15
                                     bonus * PERCENTAGE_FACTOR, up=True)
    seized = preview_remove_by_shares(p.collateral_hub, shares)          # F17
    to_liq = 0
    if to_liq_shares > 0:
        to_liq = preview_remove_by_shares(p.collateral_hub, to_liq_shares) if to_liq_shares < shares else seized
    return Amounts(bonus, shares, to_liq_shares, drawn, premium, repay, seized, to_liq, seized - to_liq)


def is_deficit(coll_empty: bool, debt_empty: bool, active_collateral_count: int, borrow_count: int) -> bool:
    """F18, LL._evaluateDeficit."""
    if not coll_empty or active_collateral_count > 1:
        return False
    return (not debt_empty) or borrow_count > 1


# ---------------------------------------------------------------- market wrapper (identity mode)
def market_account_data(colls: list[MarketCollateral], debt: int, debt_price: int, debt_decimals: int,
                        extra: list[CollateralValueIn] = ()) -> AccountData:
    """F2–F4 in identity mode (debtRay = debt * RAY). `extra` adds collateral terms that are never seized (SPCX, A4)."""
    cv = [CollateralValueIn(c.amount, c.price, c.decimals, c.collateral_factor) for c in colls] + list(extra)
    return account_data(cv, [DebtValueIn(debt * RAY, debt_price, debt_decimals)])


def market_liquidation(colls: list[MarketCollateral], idx: int, debt: int, debt_price: int, debt_decimals: int,
                       max_repay: int, cfg: LiquidationConfig,
                       extra: list[CollateralValueIn] = ()) -> tuple[Amounts, AccountData]:
    acct = market_account_data(colls, debt, debt_price, debt_decimals, extra)
    c = colls[idx]
    a = calculate(CoreParams(
        collateral_hub=HubTotals(0, 0), supplied_shares=c.amount, collateral_asset_decimals=c.decimals,
        collateral_asset_price=c.price, drawn_shares=debt, premium_debt_ray=0, drawn_index=RAY,
        total_debt_value_ray=acct.total_debt_value_ray, debt_asset_decimals=debt_decimals, debt_asset_price=debt_price,
        debt_to_cover=max_repay, collateral_factor=c.collateral_factor,
        health_factor_for_max_bonus=cfg.hf_for_max_bonus, liquidation_bonus_factor=cfg.bonus_factor,
        max_liquidation_bonus=c.max_liquidation_bonus, target_health_factor=cfg.target_hf,
        health_factor=acct.health_factor, liquidation_fee=c.liquidation_fee))
    return a, acct
