import argparse
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "resultFiles"

UNIVERSES = [
    {
        "key": "largecap",
        "name": "Large Cap (Nifty 100)",
        "result_file": "nifty100_result_df.csv",
        "trade_file": "nifty100_trade_log.csv",
        "holdings_file": "nifty100_daily_holdings.csv",
    },
    {
        "key": "midcap",
        "name": "Mid Cap (Midcap 150)",
        "result_file": "nifty_midcap150_result_df.csv",
        "trade_file": "nifty_midcap150_trade_log.csv",
        "holdings_file": "nifty_midcap150_daily_holdings.csv",
    },
    {
        "key": "smallcap",
        "name": "Small Cap (Smallcap 250)",
        "result_file": "nifty_smallcap250_result_df.csv",
        "trade_file": "nifty_smallcap250_trade_log.csv",
        "holdings_file": "nifty_smallcap250_daily_holdings.csv",
    },
]

RISK_FREE_RATE = 6.0
INITIAL_CAPITAL = 500000.0


def compute_universe_metrics(cfg, rf_rate=RISK_FREE_RATE, initial_capital=INITIAL_CAPITAL):
    res_path = RESULTS_DIR / cfg["result_file"]
    trd_path = RESULTS_DIR / cfg["trade_file"]
    hld_path = RESULTS_DIR / cfg["holdings_file"]

    if not res_path.exists():
        raise FileNotFoundError(f"Result file not found: {res_path}")

    df_res = pd.read_csv(res_path)
    df_res["date"] = pd.to_datetime(df_res["date"])
    val = df_res["portfolio_value"]
    bench_val = df_res["benchmark_value"]
    rets = df_res["daily_return"].iloc[1:]

    n_days = len(rets)
    n_years = n_days / 252.0

    v_start = val.iloc[0]
    v_end = val.iloc[-1]
    total_return_pct = (v_end / v_start - 1.0) * 100.0
    final_wealth_base100 = (v_end / v_start) * 100.0
    strategy_cagr = ((v_end / v_start) ** (1.0 / n_years) - 1.0) * 100.0

    b_start = bench_val.iloc[0]
    b_end = bench_val.iloc[-1]
    benchmark_cagr = ((b_end / b_start) ** (1.0 / n_years) - 1.0) * 100.0
    annualized_alpha = strategy_cagr - benchmark_cagr

    ann_volatility = rets.std() * np.sqrt(252) * 100.0

    peak = val.cummax()
    drawdown_series = (val - peak) / peak
    max_drawdown = drawdown_series.min() * 100.0

    # Downside deviation over all trading days (target = 0%)
    downside_deviations = np.minimum(rets, 0.0)
    downside_volatility = np.sqrt(np.mean(downside_deviations ** 2)) * np.sqrt(252) * 100.0

    sharpe_ratio = (strategy_cagr - rf_rate) / ann_volatility
    sortino_ratio = (strategy_cagr - rf_rate) / downside_volatility
    mar_ratio = strategy_cagr / abs(max_drawdown)

    dd_durations = []
    current_streak = 0
    for d in drawdown_series:
        if d < 0:
            current_streak += 1
        else:
            if current_streak > 0:
                dd_durations.append(current_streak)
            current_streak = 0
    if current_streak > 0:
        dd_durations.append(current_streak)
    max_dd_duration = max(dd_durations) if dd_durations else 0

    time_underwater = (drawdown_series < 0).mean() * 100.0

    rolling_1y = (val / val.shift(252) - 1.0).dropna() * 100.0
    rolling_3y_cagr = (((val / val.shift(756)) ** (1.0 / 3.0)) - 1.0).dropna() * 100.0
    rolling_5y_cagr = (((val / val.shift(1260)) ** (1.0 / 5.0)) - 1.0).dropna() * 100.0

    zero_cash_days = int((df_res["invested"] == 0).sum())
    avg_deployment = ((df_res["invested"] / df_res["portfolio_value"]) * 100.0).mean()

    avg_stocks_all_days = 0.0
    if hld_path.exists():
        df_hld = pd.read_csv(hld_path)
        stocks_per_day = df_hld.groupby("date")["ticker"].nunique().to_dict()
        all_day_counts = [
            stocks_per_day.get(d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d), 0)
            for d in df_res["date"]
        ]
        avg_stocks_all_days = float(np.mean(all_day_counts))

    total_trades = 0
    total_friction = 0.0
    friction_pct_capital = 0.0
    exit_win_rate = 0.0
    if trd_path.exists():
        df_trd = pd.read_csv(trd_path)
        total_trades = len(df_trd)
        total_friction = df_trd["friction"].sum()
        friction_pct_capital = (total_friction / initial_capital) * 100.0
        exits = df_trd[df_trd["action"] == "EXIT"]
        if len(exits) > 0:
            exit_win_rate = (len(exits[exits["realized_pnl"] > 0]) / len(exits)) * 100.0

    return {
        "Universe": cfg["name"],
        "Trading Days": n_days,
        "Final Wealth (Base 100)": round(final_wealth_base100, 2),
        "Total Return (%)": round(total_return_pct, 2),
        "Strategy CAGR (%)": round(strategy_cagr, 2),
        "Benchmark CAGR (%)": round(benchmark_cagr, 2),
        "Annualized Alpha (%)": round(annualized_alpha, 2),
        "Annualized Volatility (%)": round(ann_volatility, 2),
        "Downside Volatility (%)": round(downside_volatility, 2),
        "Sharpe Ratio": round(sharpe_ratio, 2),
        "Sortino Ratio": round(sortino_ratio, 2),
        "MAR Ratio": round(mar_ratio, 2),
        "Max Drawdown (%)": round(max_drawdown, 2),
        "Max Drawdown Duration (Days)": max_dd_duration,
        "Time Underwater (%)": round(time_underwater, 2),
        "Rolling 1Y Mean (%)": round(rolling_1y.mean(), 2),
        "Rolling 3Y Mean (%)": round(rolling_3y_cagr.mean(), 2),
        "Rolling 5Y Mean (%)": round(rolling_5y_cagr.mean(), 2),
        "Worst 1Y Rolling (%)": round(rolling_1y.min(), 2),
        "Best 1Y Rolling (%)": round(rolling_1y.max(), 2),
        "Days in 100% Cash": zero_cash_days,
        "Avg Deployment (%)": round(avg_deployment, 2),
        "Avg Stocks Held": round(avg_stocks_all_days, 2),
        "Total Trades": total_trades,
        "Total Friction (INR)": round(total_friction, 2),
        "Friction (% of Capital)": round(friction_pct_capital, 2),
        "Exit Win Rate (%)": round(exit_win_rate, 2),
    }


def main():
    parser = argparse.ArgumentParser(description="Compute summary metrics from backtest CSV outputs.")
    parser.add_argument("--rf", type=float, default=RISK_FREE_RATE, help="Annual risk-free rate in %% (default: 6.0)")
    parser.add_argument("--export", action="store_true", help="Export summary CSV to resultFiles/metrics_summary.csv")
    args = parser.parse_args()

    rows = [compute_universe_metrics(cfg, rf_rate=args.rf) for cfg in UNIVERSES]
    df_summary = pd.DataFrame(rows).set_index("Universe").T

    print("\nCROSS-UNIVERSE PERFORMANCE & RISK SUMMARY")
    print("=" * 82)
    print(df_summary.to_string())
    print("=" * 82)

    if args.export:
        out_path = RESULTS_DIR / "metrics_summary.csv"
        df_summary.to_csv(out_path)
        print(f"\nSaved metrics summary to: {out_path}")


if __name__ == "__main__":
    main()
