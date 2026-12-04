"""Hedging a EUR 100m EURO STOXX 50 portfolio around the 17 December 2026 ECB meeting.

Every number in the notebook, the Excel tool and the client note comes from this module
(the Excel tool re-implements the same formulas in cells).
"""
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm

DATA = Path(__file__).resolve().parents[1] / "data"


# --------------------------------------------------------------------------- assumptions
@dataclass(frozen=True)
class Config:
    notional: float = 100e6            # EUR, beta 1 to the EURO STOXX 50
    budget_bp: float = 45.0            # premium budget, bp of notional (fixed by the mandate)
    k_long: int = 6150                 # long put strike (both strategies)
    k_short: int = 5900                # short put strike (put spread)
    multiplier: float = 10.0           # EUR per index point (OESX)
    rate: float = 0.02444              # EUR STR, secondary source (see data/README.md)
    valuation: str = "2026-12-04 14:46"   # CET, latest trade shown on the delayed Eurex page
    event_close: str = "2026-12-17 17:30"  # CET, close on ECB day (decision 14:15)
    eve_close: str = "2026-12-16 17:30"
    expiry: str = "2026-12-18 12:00"      # OESX December monthly, final settlement
    min_coverage: float = 0.85         # walk-away rule: spread must cover >= 85% of notional

    @property
    def budget(self):
        return self.notional * self.budget_bp / 1e4


def yearfrac(start, end):
    return (pd.Timestamp(end) - pd.Timestamp(start)).total_seconds() / 86400 / 365


# --------------------------------------------------------------------------- pricing
def _d1d2(F, K, T, vol):
    d1 = (np.log(F / K) + 0.5 * vol**2 * T) / (vol * np.sqrt(T))
    return d1, d1 - vol * np.sqrt(T)


def black76(F, K, T, vol, r, cp):
    """European option on the forward. cp = +1 call, -1 put. T = 0 gives intrinsic value."""
    if T <= 0:
        return max(cp * (F - K), 0.0)
    d1, d2 = _d1d2(F, K, T, vol)
    return np.exp(-r * T) * cp * (F * norm.cdf(cp * d1) - K * norm.cdf(cp * d2))


def implied_vol(price, F, K, T, r, cp):
    return brentq(lambda v: black76(F, K, T, v, r, cp) - price, 1e-3, 3.0)


def put_greeks(S, K, T, vol, r):
    """Per index unit, spot greeks (no dividends before expiry). Vega per vol point, theta per day."""
    F = S * np.exp(r * T)
    d1, d2 = _d1d2(F, K, T, vol)
    delta = norm.cdf(d1) - 1
    gamma = norm.pdf(d1) / (S * vol * np.sqrt(T))
    vega = S * norm.pdf(d1) * np.sqrt(T) / 100
    theta = (-S * norm.pdf(d1) * vol / (2 * np.sqrt(T)) + r * K * np.exp(-r * T) * norm.cdf(-d2)) / 365
    return dict(delta=delta, gamma=gamma, vega=vega, theta=theta)


# --------------------------------------------------------------------------- market data
@dataclass
class Market:
    chain: pd.DataFrame   # indexed by strike: put bid/ask/mid, call bid/ask, implied vol
    forward: float
    spot: float
    T: float


def load_market(cfg=Config()):
    q = pd.read_csv(DATA / "oesx_18dec2026_quotes_20261204.csv", sep=";").set_index("strike")
    T = yearfrac(cfg.valuation, cfg.expiry)
    ch = q[["p_bid", "p_ask", "c_bid", "c_ask"]].copy()
    ch["p_mid"] = (ch.p_bid + ch.p_ask) / 2
    ch["c_mid"] = (ch.c_bid + ch.c_ask) / 2
    # forward from put-call parity on the three strikes around the money
    atm = ch.loc[[6200, 6225, 6250]]
    F = float(np.mean(atm.index + (atm.c_mid - atm.p_mid) * np.exp(cfg.rate * T)))
    # implied vol from the out-of-the-money option (tighter, fresher quotes)
    ch["iv"] = [implied_vol(row.p_mid if k < F else row.c_mid, F, k, T, cfg.rate, -1 if k < F else 1)
                for k, row in ch.iterrows()]
    return Market(ch, F, F * np.exp(-cfg.rate * T), T)


def implied_week_moves(cfg=Config()):
    """ATM vol and forward variance from the 3 Dec settlements: weekly 11 Dec vs monthly 18 Dec."""
    s = pd.read_csv(DATA / "oesx_settlements_20261203.csv", sep=";")
    out = {}
    for exp, g in s.groupby("expiry"):
        T = yearfrac("2026-12-03 17:30", exp + " 12:00")
        atm = g[g.strike.isin([6200, 6225, 6250])]
        F = float(np.mean(atm.strike + (atm.call_settle - atm.put_settle) * np.exp(cfg.rate * T)))
        near = g[g.strike.between(6200, 6275)]
        vols = [implied_vol(x.call_settle if x.strike > F else x.put_settle, F, x.strike, T, cfg.rate,
                            1 if x.strike > F else -1) for x in near.itertuples()]
        vol = float(np.interp(F, near.strike, vols))
        days = int(np.busday_count("2026-12-04", str((pd.Timestamp(exp) + pd.Timedelta(days=1)).date())))
        out[exp] = dict(forward=F, atm_vol=vol, trading_days=days, total_var=vol**2 * T)
    a, b = out["2026-12-11"], out["2026-12-18"]
    dv, dn = b["total_var"] - a["total_var"], b["trading_days"] - a["trading_days"]
    summary = pd.DataFrame({
        "window": ["4-11 Dec (includes FOMC)", "14-18 Dec (includes ECB, BoE, BoJ)"],
        "trading_days": [a["trading_days"], dn],
        "implied_sd_move_%": [100 * np.sqrt(a["total_var"]), 100 * np.sqrt(dv)],
        "implied_daily_sd_%": [100 * np.sqrt(a["total_var"] / a["trading_days"]), 100 * np.sqrt(dv / dn)],
    })
    return pd.DataFrame(out).T, summary


# --------------------------------------------------------------------------- strategies
@dataclass(frozen=True)
class Strategy:
    name: str
    legs: tuple          # ((strike, +1 long / -1 short), ...)
    premium: float       # index points paid per spread / put
    contracts: int


def entry_price(mkt, legs, mode="executable"):
    """executable: buy at ask, sell at bid. mid: both at mid. stress: one extra full spread per leg."""
    total = 0.0
    for k, side in legs:
        q = mkt.chain.loc[k]
        width = q.p_ask - q.p_bid
        if mode == "mid":
            px = q.p_mid
        else:
            px = q.p_ask if side > 0 else q.p_bid
            if mode == "stress":
                px += side * width
        total += side * px
    return float(total)


def make_strategy(name, legs, mkt, cfg, mode="executable", premium=None):
    premium = entry_price(mkt, legs, mode) if premium is None else premium
    n = int(cfg.budget // (premium * cfg.multiplier)) if legs else 0
    return Strategy(name, tuple(legs), premium, n)


def strategies(mkt, cfg=Config(), mode="executable"):
    return [
        Strategy("Unhedged", (), 0.0, 0),
        make_strategy("Put", [(cfg.k_long, 1)], mkt, cfg, mode),
        make_strategy("Put spread", [(cfg.k_long, 1), (cfg.k_short, -1)], mkt, cfg, mode),
    ]


def coverage(strat, mkt, cfg):
    return strat.contracts * cfg.multiplier * mkt.spot / cfg.notional


def cost_table(mkt, cfg=Config(), mode="executable"):
    rows = {}
    for s in strategies(mkt, cfg, mode)[1:]:
        spent = s.contracts * cfg.multiplier * s.premium
        rows[s.name] = {
            "premium_pts": s.premium,
            "contracts": s.contracts,
            "premium_EUR": spent,
            "premium_bp": spent / cfg.notional * 1e4,
            "notional_covered_%": 100 * coverage(s, mkt, cfg),
            "bp_for_100%_cover": s.premium / mkt.spot * 1e4,
        }
    return pd.DataFrame(rows).T


# --------------------------------------------------------------------------- scenarios
@dataclass(frozen=True)
class Scenario:
    key: str
    name: str
    story: str
    str_3m_bp: float     # move in 3M EUR STR OIS
    str_1y_bp: float     # move in 1Y EUR STR OIS
    spot_pct: float      # EURO STOXX 50, today -> close on ECB day
    vol_pts: float       # parallel shift of each strike's implied vol


SCENARIOS = (
    Scenario("A", "Hawkish surprise",
             "25bp hike to 2.75% plus a signal of faster tightening; higher discount rates and "
             "growth fears outweigh the bank-sector benefit", +8, +25, -5.0, +6.0),
    Scenario("B", "Priced-in hike",
             "25bp hike, data-dependent guidance; event risk premium evaporates", 0, 0, +0.5, -2.0),
    Scenario("C", "Dovish surprise",
             "No hike, or a hike presented as the last one; lower rates support equities",
             -20, -25, +2.5, -2.5),
    Scenario("D", "Inverse test: dovish sell-off",
             "ECB holds because growth is cracking: rates fall AND equities fall", -22, -35, -4.0, +7.0),
    Scenario("E", "Inverse test: hawkish rally",
             "Hawkish ECB read as restoring inflation credibility; banks lead a rally", +8, +20, +2.0, -2.0),
    Scenario("S", "Stress (beyond ECB)",
             "Energy / geopolitical shock on top of a hawkish ECB", +10, +30, -10.0, +14.0),
)


def scenario_table():
    return pd.DataFrame([s.__dict__ for s in SCENARIOS]).set_index("key")


def hedge_pnl(strat, scen, mkt, cfg=Config(), horizon="event", exit_cost=True):
    """EUR P&L of the option position (net of premium).

    horizon: 'event' = close on ECB day (18.5h before expiry), 'expiry' = intrinsic value with the
             index staying at its post-event level, 'instant' = shock applied today.
    """
    S1 = mkt.spot * (1 + scen.spot_pct / 100)
    r1 = cfg.rate + scen.str_3m_bp / 1e4
    T = {"event": yearfrac(cfg.event_close, cfg.expiry), "expiry": 0.0, "instant": mkt.T}[horizon]
    value = 0.0
    for k, side in strat.legs:
        q = mkt.chain.loc[k]
        v = black76(S1 * np.exp(r1 * T), k, T, max(q.iv + scen.vol_pts / 100, 0.03), r1, -1)
        if exit_cost and horizon != "expiry":      # unwind: sell long at bid, buy back short at ask
            v = max(v - side * (q.p_ask - q.p_bid) / 2, 0.0)
        value += side * v
    return strat.contracts * cfg.multiplier * (value - strat.premium)


def scenario_pnl(mkt, cfg=Config(), mode="executable", horizon="event", scenarios=SCENARIOS):
    """Net portfolio + hedge P&L in bp of notional."""
    rows = []
    for sc in scenarios:
        port = cfg.notional * sc.spot_pct / 100
        row = {"key": sc.key, "scenario": sc.name, "index_%": sc.spot_pct}
        for s in strategies(mkt, cfg, mode):
            row[s.name] = (port + hedge_pnl(s, sc, mkt, cfg, horizon)) / cfg.notional * 1e4
        rows.append(row)
    return pd.DataFrame(rows).set_index("key")


def greeks_table(mkt, cfg=Config(), asof=None):
    """Position greeks at today's spot and implied vols, `asof` before the event."""
    asof = asof or cfg.valuation
    T = yearfrac(asof, cfg.expiry)
    rows = {}
    for s in strategies(mkt, cfg):
        g = dict(delta=0.0, gamma=0.0, vega=0.0, theta=0.0)
        for k, side in s.legs:
            leg = put_greeks(mkt.spot, k, T, mkt.chain.loc[k].iv, cfg.rate)
            for key in g:
                g[key] += side * leg[key] * s.contracts * cfg.multiplier
        cash_delta = g["delta"] * mkt.spot
        rows[s.name] = {
            "hedge_cash_delta_EURm": cash_delta / 1e6,
            "net_delta_%_notional": 100 * (cfg.notional + cash_delta) / cfg.notional,
            "gamma_EURm_per_1%": g["gamma"] * mkt.spot**2 * 0.01 / 1e6,
            "vega_EUR_per_volpt": g["vega"],
            "theta_EUR_per_day": g["theta"],
        }
    return pd.DataFrame(rows).T


def expiry_profile(mkt, cfg=Config(), moves=None, mode="executable"):
    """Net P&L at expiry (bp) across index moves measured from today's level."""
    moves = np.round(np.arange(-12, 6.01, 0.25), 2) if moves is None else np.asarray(moves)
    ST = mkt.spot * (1 + moves / 100)
    out = pd.DataFrame(index=pd.Index(moves, name="index_move_%"))
    for s in strategies(mkt, cfg, mode):
        payoff = sum(side * np.maximum(k - ST, 0) for k, side in s.legs) if s.legs else 0
        out[s.name] = (cfg.notional * moves / 100
                       + s.contracts * cfg.multiplier * (payoff - s.premium)) / cfg.notional * 1e4
    return out


# --------------------------------------------------------------------------- decision
def key_levels(mkt, cfg=Config(), mode="executable"):
    _, put, spr = strategies(mkt, cfg, mode)
    width = cfg.k_long - cfg.k_short
    crossover = cfg.k_long - width * spr.contracts / put.contracts   # same P&L at expiry
    breakeven_put = cfg.k_long - put.premium
    breakeven_spr = cfg.k_long - spr.premium
    move = lambda level: 100 * (level / mkt.spot - 1)
    T = mkt.T
    prob = lambda k: float(norm.cdf(-_d1d2(mkt.forward, k, T, mkt.chain.loc[k].iv)[1]))
    max_debit = cfg.budget / (cfg.min_coverage * cfg.notional / mkt.spot)   # debit at that coverage
    return {
        "long_strike_move_%": move(cfg.k_long),
        "short_strike_move_%": move(cfg.k_short),
        "put_breakeven": breakeven_put, "put_breakeven_move_%": move(breakeven_put),
        "spread_breakeven": breakeven_spr, "spread_breakeven_move_%": move(breakeven_spr),
        "crossover_level": crossover, "crossover_move_%": move(crossover),
        "spread_max_payout_EUR": spr.contracts * cfg.multiplier * width,
        "walkaway_debit_pts": max_debit,
        "walkaway_debit_bp_full": max_debit / mkt.spot * 1e4,
        "rn_prob_below_long_%": 100 * prob(cfg.k_long),
        "rn_prob_below_short_%": 100 * prob(cfg.k_short),
    }


def put_preference_threshold(mkt, stress_move_pct, cfg=Config()):
    """Spread debit above which the outright put (at its ask) beats the spread at a given index fall,
    for the same premium budget. From (K1-S)/p > (K1-K2)/D  <=>  D > p (K1-K2)/(K1-S)."""
    S = mkt.spot * (1 + stress_move_pct / 100)
    p = entry_price(mkt, [(cfg.k_long, 1)])
    if S >= cfg.k_short:
        return p            # above the short strike the cheaper spread always wins
    return p * (cfg.k_long - cfg.k_short) / (cfg.k_long - S)


def debit_sensitivity(mkt, cfg=Config(), debits=(24, 26, 27.95, 28.5, 30, 33, 36)):
    put = strategies(mkt, cfg)[1]
    rows = []
    for d in debits:
        s = make_strategy("Put spread", [(cfg.k_long, 1), (cfg.k_short, -1)], mkt, cfg, premium=d)
        row = {"spread_debit_pts": d, "contracts": s.contracts,
               "coverage_%": 100 * coverage(s, mkt, cfg),
               "crossover_move_%": 100 * ((cfg.k_long - (cfg.k_long - cfg.k_short) * s.contracts
                                           / put.contracts) / mkt.spot - 1)}
        for sc in SCENARIOS:
            if sc.key in "ADS":
                row[f"net_bp_{sc.key}"] = (cfg.notional * sc.spot_pct / 100
                                           + hedge_pnl(s, sc, mkt, cfg)) / cfg.notional * 1e4
        rows.append(row)
    return pd.DataFrame(rows).set_index("spread_debit_pts")


def execution_sensitivity(mkt, cfg=Config()):
    """Same budget, four price sources."""
    st = pd.read_csv(DATA / "oesx_settlements_20261203.csv", sep=";")
    st = st[st.expiry == "2026-12-18"].set_index("strike").put_settle
    legs = {"Put": [(cfg.k_long, 1)], "Put spread": [(cfg.k_long, 1), (cfg.k_short, -1)]}
    sources = [("Mid", "mid"), ("Executable (ask / bid)", "executable"),
               ("Stress (+1 spread per leg)", "stress"), ("3 Dec settlement (stale)", None)]
    rows = []
    for label, mode in sources:
        for name, lg in legs.items():
            premium = None if mode else float(sum(side * st.loc[k] for k, side in lg))
            s = make_strategy(name, lg, mkt, cfg, mode or "executable", premium)
            row = {"price_source": label, "strategy": name, "premium_pts": s.premium,
                   "contracts": s.contracts, "coverage_%": 100 * coverage(s, mkt, cfg)}
            for sc in SCENARIOS:
                if sc.key in "ABDS":
                    row[f"net_bp_{sc.key}"] = (cfg.notional * sc.spot_pct / 100
                                               + hedge_pnl(s, sc, mkt, cfg)) / cfg.notional * 1e4
            rows.append(row)
    return pd.DataFrame(rows).set_index(["price_source", "strategy"])


def strike_screen(mkt, cfg=Config(), longs=(6100, 6150, 6200), shorts=(5800, 5850, 5900, 5950, 6000)):
    rows = []
    for k1 in longs:
        for k2 in shorts:
            c = replace(cfg, k_long=k1, k_short=k2)
            s = strategies(mkt, c)[2]
            pnl = scenario_pnl(mkt, c)["Put spread"]
            rows.append({"strikes": f"{k1}/{k2}", "debit_pts": s.premium,
                         "coverage_%": 100 * coverage(s, mkt, c), "A_bp": pnl["A"], "B_bp": pnl["B"],
                         "D_bp": pnl["D"], "S_bp": pnl["S"]})
    return pd.DataFrame(rows).set_index("strikes")


# --------------------------------------------------------------------------- charts
COLORS = {"Unhedged": "#8a8984", "Put": "#2a78d6", "Put spread": "#eb6834"}
INK, MUTED, GRID = "#1a1a19", "#6b6a65", "#e4e3de"


def _style(ax):
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.7)
    ax.set_axisbelow(True)


def plot_scenarios(mkt, cfg=Config(), keys="ABCD", ax=None, labels=None):
    import matplotlib.pyplot as plt
    pnl = scenario_pnl(mkt, cfg).loc[list(keys)]
    ax = ax or plt.subplots(figsize=(9, 3.8))[1]
    x, w = np.arange(len(pnl)), 0.26
    for i, name in enumerate(COLORS):
        bars = ax.bar(x + (i - 1) * w, pnl[name], w - 0.025, color=COLORS[name], label=name)
        ax.bar_label(bars, labels=[f"{v:+.0f}" for v in pnl[name]], padding=2, fontsize=8, color=INK)
    labels = labels or [f"{k}. {pnl.scenario[k]}\nindex {pnl['index_%'][k]:+.1f}%" for k in pnl.index]
    ax.set_xticks(x, labels, fontsize=8)
    ax.axhline(0, color=MUTED, linewidth=0.8)
    ax.set_ylabel("Net P&L (bp)", color=MUTED, fontsize=8)
    ax.tick_params(axis="y", labelsize=8)
    ax.margins(y=0.15)
    ax.legend(frameon=False, fontsize=8, ncol=3, loc="lower right", bbox_to_anchor=(1, 1.0))
    _style(ax)
    return ax


def plot_expiry(mkt, cfg=Config(), ax=None):
    import matplotlib.pyplot as plt
    prof = expiry_profile(mkt, cfg)
    lv = key_levels(mkt, cfg)
    ax = ax or plt.subplots(figsize=(9, 4))[1]
    for name in COLORS:
        ax.plot(prof.index, prof[name], color=COLORS[name], linewidth=2, label=name)
    for x, text in ((lv["short_strike_move_%"], f"short strike {cfg.k_short}"),
                    (lv["crossover_move_%"], f"put beats spread below {lv['crossover_level']:.0f}")):
        ax.axvline(x, color=MUTED, linestyle=":", linewidth=1)
        ax.annotate(text, (x, 0.97), xycoords=("data", "axes fraction"), rotation=90, va="top",
                    ha="right", fontsize=8, color=MUTED)
    ax.axhline(0, color=MUTED, linewidth=0.8)
    ax.set_xlabel("EURO STOXX 50 move to expiry, % from today", color=MUTED, fontsize=8)
    ax.set_ylabel("Net P&L, bp of portfolio", color=MUTED, fontsize=8)
    ax.tick_params(labelsize=8)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    _style(ax)
    return ax
