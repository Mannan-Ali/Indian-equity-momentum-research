# Cross-Sectional Momentum Research (NSE: Nifty 100, Midcap 150, Smallcap 250)

A systematic cross-sectional momentum backtesting and evaluation framework across Indian equity market-cap segments (Large Cap, Mid Cap, and Small Cap) from **2021-01-01 to 2026-11-09**.

## Overview

This project evaluates whether systematic price momentum performs better in Large Caps (**Nifty 100**), Mid Caps (**Nifty Midcap 150**), or Small Caps (**Nifty Smallcap 250**), using point-in-time historical constituent tracking, corporate-action adjusted prices, volatility-parity sizing, and a macro regime filter.

### Key Strategy Parameters
- **Universes:** Point-in-time semi-annual AMFI classifications mapped to Nifty 100 (Ranks 1–100), Midcap 150 (Ranks 101–250), and Smallcap 250 (Ranks 251–500).
- **Momentum Signal:** 90-trading-day exponential regression slope of log prices scaled by $R^2$, with a minimum conviction threshold of `20.0`.
- **Portfolio Construction:** Top 30 qualifying stocks, weighted by 20-day inverse realized volatility with a `15%` single-stock cap. Unfilled slots remain in cash.
- **Regime Filter:** 200-day SMA on the respective benchmark index. New purchases are halted when `Index Close < 200 SMA`; existing holdings exit gradually if momentum falls below `20.0` or the stock exits the index.
- **Execution & Costs:** Monthly rebalancing on Day `T` close executed at Day `T+1` open, modeling `0.15%` friction per side (`30 bps` round-trip).

## Repository Structure

```text
.
├── db_setup.py                         # MySQL schema initialization (constituents, indices, stock prices)
├── ingest_constituents.py              # SCD Type 2 loader for semi-annual AMFI classification files
├── requirements.txt                    # Python dependencies
├── .env.example                        # Environment variable template
└── momentum_strategy/
    ├── momentum_data_loader.py         # Point-in-time constituent & price queries
    ├── systematic_momentum_strategy.py # Cross-sectional momentum ranking, vol weighting & regime rules
    ├── portfolio_simulator.py          # Chronological portfolio accounting, cash & trade execution engine
    ├── run_momentum_study.py           # CLI runner for single or multi-universe backtests
    └── resFiles(img)/                  # Generated performance, drawdown, regime & trade distribution plots
```

## Setup

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   Copy `.env.example` to `.env` and fill in your MySQL credentials and local AMFI Excel directory:
   ```bash
   cp .env.example .env
   ```

3. **Initialize MySQL database & load constituents:**
   ```bash
   python db_setup.py
   python ingest_constituents.py
   ```
   Historical daily benchmark index closes (NSE archives) and corporate-action adjusted stock OHLCV prices (Yahoo Finance, mapped by ISIN) are pre-fetched and stored in the MySQL tables created by `db_setup.py` (`2018-01-01` to `2026-11-10`).

## Running the Backtest

Run all three universes sequentially:
```bash
python momentum_strategy/run_momentum_study.py --universe all --start 2021-01-01 --end 2026-11-10 --capital 500000
```

## Empirical Summary (2021–2026)

| Metric | Large Cap (Nifty 100) | Mid Cap (Midcap 150) | Small Cap (Smallcap 250) |
| :--- | :---: | :---: | :---: |
| **Strategy CAGR** | 11.08% | 16.22% | 17.22% |
| **Annualized Volatility** | 12.71% | 15.94% | 18.65% |
| **Sharpe Ratio ($R_f = 6\%$)** | 0.40 | 0.64 | 0.60 |
| **Sortino Ratio ($R_f = 6\%$)** | 0.56 | 0.88 | 0.80 |
| **Max Drawdown** | -15.63% | -23.97% | -28.12% |
| **Rolling 3-Year Mean Return** | 12.70% | 18.60% | 16.20% |

Mid Cap achieved the highest risk-adjusted returns (Sharpe `0.64`, Sortino `0.88`) and strongest multi-year rolling consistency while avoiding the severe drawdowns and higher execution friction observed in Small Caps.

## Key Visuals

### Cumulative Wealth (Base = ₹100)
![Cumulative Wealth](momentum_strategy/resFiles%28img%29/Figure1_Cumulative_Wealth_Base100.png)

### Underwater Drawdown Profile
![Drawdown Profile](momentum_strategy/resFiles%28img%29/Figure2_Underwater_Drawdown_Profile.png)

### 200-Day SMA Regime Shield
![200 SMA Regime Shield](momentum_strategy/resFiles%28img%29/Figure3_Regime_Filter_200SMA_Shield.png)

### Trade PnL Distribution
![Trade PnL Distribution](momentum_strategy/resFiles%28img%29/Figure4_Trade_PnL_Distribution.png)
