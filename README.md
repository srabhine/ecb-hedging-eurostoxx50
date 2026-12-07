# Hedging a European Equity Portfolio Around ECB Decisions

**Question.** A manager holds EUR 100m of EURO STOXX 50 exposure and wants to limit losses around the 17 December 2026 ECB decision, with a premium budget fixed in advance (45 bp) and upside retained. Which hedge, and at what price should we give up on it?

*Fictional mandate, academic project. Prices as of 4 December 2026 (delayed quotes). Not investment advice.*

## Answer

**Buy 1,578 Dec-26 6150/5900 put spreads at 28.5 points (EUR 450k, 45 bp, 98% of notional). Walk away above 33.0 points.**

| | 6150 put | 6150/5900 put spread |
|---|---|---|
| Premium per unit / contracts | 38.1 pts / 1,181 | 28.5 pts / 1,578 |
| Notional covered | 74% | **98%** |
| Hawkish surprise, index -5% (unhedged: -500 bp) | -282 bp | **-222 bp** |
| Stress, index -10% (unhedged: -1,000 bp) | **-414 bp** | -651 bp |

**Main residual risk:** the spread stops protecting below 5900 (-5.4%). Below 5816 (-6.8%) at expiry, the outright put would have done better.

![Net P&L by scenario](assets/scenarios.png)

![Net P&L at expiry](assets/expiry_profile.png)

## Where to look

| If you have | Open |
|---|---|
| 1 minute | [Client note (1 page)](reports/ECB_hedge_client_note.pdf) |
| 5 minutes | [Notebook](notebooks/ECB_hedge_analysis.ipynb): data, assumptions, pricing, scenarios, sensitivities |
| Your own assumptions | [Excel tool](excel/ECB_hedge_tool.xlsx) (download it): budget, strikes, maturity, prices and shocks are editable |

## Method

1. **Risk:** hawkish, priced-in and dovish ECB scenarios on short rates, index and implied volatility, plus two tests where equities react the opposite way and a -10% stress.
2. **Instruments:** unhedged, put and put spread under the same premium budget, with contracts adjusted.
3. **Pricing:** Black-76 on strike-by-strike implied volatility; bought leg at the ask, sold leg at the bid.
4. **Decision:** delta, gamma, vega, P&L at the ECB close and at expiry, execution-cost sensitivity, walk-away price.

## Repository

```
├── reports/     one-page client note (PDF)
├── notebooks/   reproducible analysis
├── excel/       formula-based comparison tool
├── src/         pricing engine (hedge.py) and builders
├── data/        option quotes and settlements, with sources
└── assets/      README charts
```

## Reproduce

```bash
pip install -r requirements.txt
python run_all.py                                  # Excel, client note, charts
jupyter notebook notebooks/ECB_hedge_analysis.ipynb
```

## Limitations

Delayed, transcribed quotes; judgmental scenarios without probabilities; no backtest of past ECB days; sticky-strike volatility with a parallel shock; beta of 1; no dividends, fees or market impact. The 18 December expiry leaves less than a day of time value after the decision; if the same shock hit on 4 December, the outright put would initially do better than the spread.

Sources, timestamps and caveats for every input are listed in [data/README.md](data/README.md).
