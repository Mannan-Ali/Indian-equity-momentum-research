import sys
import os
import argparse
from pathlib import Path

# Add current directory to path
CURRENT_DIR = Path(__file__).resolve().parent
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

import pandas as pd
import numpy as np

from momentum_data_loader import (
    UNIVERSE_CONFIG,
    get_universe_constituents,
    get_historical_stock_data,
    get_benchmark_historical_data
)
from systematic_momentum_strategy import SystematicMomentumStrategy
from portfolio_simulator import PortfolioSimulator

RESULTS_DIR = CURRENT_DIR / "resultFiles"

def ensure_results_dir():
    try:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass

def run_single_universe(universe_key, start_date='2018-01-01', end_date='2026-11-10', 
                       initial_capital=100000.0, portfolio_size=30, friction_rate=0.0015):
    """
    Runs the systematic momentum backtest on a single universe (largecap, midcap, or smallcap).
    """
    cfg = UNIVERSE_CONFIG.get(universe_key.lower())
    if not cfg:
        print(f"[ERROR] Invalid universe '{universe_key}'. Options: {list(UNIVERSE_CONFIG.keys())}")
        return None

    display_name = cfg['display_name']
    bench_name = cfg['benchmark_name']
    prefix = cfg['prefix']

    print("\n" + "=" * 65)
    print(f"   WINVEST RESEARCH BACKTEST: {display_name.upper()}")
    print("=" * 65)
    
    # 1-year calendar buffer (~250 trading days) for 200 SMA / 90-day lookback warm-up
    WARMUP_BUFFER_DAYS = 365
    DATA_START_DATE = (pd.to_datetime(start_date) - pd.Timedelta(days=WARMUP_BUFFER_DAYS)).strftime('%Y-%m-%d')
    print(f"Target Trading Window : {start_date} to {end_date}")
    print(f"Data Window (Warm-up) : {DATA_START_DATE} to {end_date}")
    print(f"Universe Benchmark    : {bench_name}")
    print(f"Starting Capital      : Rs. {initial_capital:,.2f}")
    print(f"Portfolio Slots       : {portfolio_size} stocks (Inverse Volatility Weighted, max 15%)\n")

    print(f"[1/4] Fetching Point-in-Time Constituents for {cfg['category']}...")
    df_constituents, isin_map = get_universe_constituents(universe_key, start_date=DATA_START_DATE, end_date=end_date)

    if df_constituents.empty:
        print(f"[CRITICAL ERROR] No constituent data found for {cfg['category']}. Check database.")
        return None

    super_universe = df_constituents.columns.tolist()
    print(f"      Found {len(super_universe)} unique stocks that entered this universe over the period.")

    print(f"\n[2/4] Loading Price Series for Super Universe ({len(super_universe)} stocks)...")
    price_data_list = []
    loaded_count = 0

    for idx, symbol in enumerate(super_universe, 1):
        canonical_isin = isin_map.get(symbol)
        df_stock = get_historical_stock_data(symbol, isin=canonical_isin, start_date=DATA_START_DATE, end_date=end_date)
        if not df_stock.empty:
            df_stock['ticker'] = symbol
            df_stock = df_stock.reset_index().rename(columns={'trade_date': 'date'})
            price_data_list.append(df_stock)
            loaded_count += 1
            
        if idx % 50 == 0 or idx == len(super_universe):
            print(f"      Loaded [{idx}/{len(super_universe)}] stocks...")

    if not price_data_list:
        print(f"[CRITICAL ERROR] Failed to load price data for universe {universe_key}.")
        return None

    df_prices = pd.concat(price_data_list, ignore_index=True)
    print(f"      Successfully loaded price series for {loaded_count} stocks.")

    df_index_raw = get_benchmark_historical_data(universe_key, start_date=DATA_START_DATE, end_date=end_date)
    df_index = df_index_raw.reset_index().rename(columns={'trade_date': 'date'}) if not df_index_raw.empty else pd.DataFrame(columns=['date', 'close'])

    if df_index.empty:
        print(f"[WARNING] Benchmark index data for {bench_name} is empty. 200 SMA regime filter may default to red.")

    print(f"\n[3/4] Executing Systematic Momentum Strategy ({display_name})...")
    strategy = SystematicMomentumStrategy(
        momentum_window=90,
        vola_window=20,
        index_window=200,
        min_momentum=20.0,
        portfolio_size=portfolio_size,
        max_weight=0.15
    )

    df_target_weights = strategy.generate_weights(df_prices, df_index, df_constituents, backtest_start_date=start_date)

    print(f"\n[4/4] Running Portfolio Simulation (0.15% friction)...")
    df_sim_prices = df_prices[df_prices['date'] >= start_date].copy()
    simulator = PortfolioSimulator(starting_capital=initial_capital, friction_rate=friction_rate)
    results_df = simulator.run(df_sim_prices, df_target_weights, df_index=df_index)

    results_df.holdings_df = simulator.holdings_df
    results_df.trades_df = simulator.trades_df

    if results_df is not None and not results_df.empty:
        val = results_df['portfolio_value']
        trading_val = val.iloc[1:]
        n_trading_days = len(trading_val)
        n_years = n_trading_days / 252.0

        # 1. Cumulative & Annualized Returns (CAGR)
        tot_ret = (val.iloc[-1] / initial_capital - 1) * 100
        cagr = (np.power(val.iloc[-1] / initial_capital, 1.0 / n_years) - 1) * 100 if n_years > 0 else tot_ret

        # 2. Risk & Volatility
        daily_returns = results_df['daily_return'].iloc[1:]
        ann_vol = daily_returns.std() * np.sqrt(252) * 100

        # 3. Peak-to-Trough Drawdown
        peak = val.cummax()
        drawdown = (val - peak) / peak
        max_dd = drawdown.min() * 100

        # 4. Sharpe Ratio (Indian Standard Rf = 6.5% T-Bill yield)
        rf_rate = 6.5
        sharpe = (cagr - rf_rate) / ann_vol if ann_vol > 0 else 0.0

        # 5. Benchmark Performance
        bench_ret, bench_cagr, bench_vol, bench_sharpe = None, None, None, None
        if 'benchmark_close' in results_df.columns:
            bench_series = results_df['benchmark_close'].dropna()
            if not bench_series.empty:
                bench_start = bench_series.iloc[0]
                bench_end = bench_series.iloc[-1]
                bench_ret = (bench_end / bench_start - 1) * 100
                bench_cagr = (np.power(bench_end / bench_start, 1.0 / n_years) - 1) * 100 if n_years > 0 else bench_ret
                bench_daily = bench_series.pct_change().dropna()
                bench_vol = bench_daily.std() * np.sqrt(252) * 100 if len(bench_daily) > 1 else 0.0
                bench_sharpe = (bench_cagr - rf_rate) / bench_vol if bench_vol > 0 else 0.0

        # Dynamic Active Horizon Detection
        active_mask = results_df['invested'] > 0
        has_warmup = active_mask.any() and (results_df.index.get_loc(results_df[active_mask].index[0]) > 1 if isinstance(results_df.index, pd.Index) else False)
        strat_act_cagr, bench_act_ret, bench_act_cagr = None, None, None
        active_days, first_trade_d = None, None

        if active_mask.any():
            first_trade_d = results_df[active_mask].index[0]
            active_results = results_df.loc[first_trade_d:]
            active_days = len(active_results)
            active_years = active_days / 252.0
            strat_act_cagr = (np.power(val.iloc[-1] / initial_capital, 1.0 / active_years) - 1) * 100 if active_years > 0 else tot_ret
            if 'benchmark_close' in results_df.columns:
                bench_act = active_results['benchmark_close'].dropna()
                if not bench_act.empty:
                    bench_act_ret = (bench_act.iloc[-1] / bench_act.iloc[0] - 1) * 100
                    bench_act_cagr = (np.power(bench_act.iloc[-1] / bench_act.iloc[0], 1.0 / active_years) - 1) * 100 if active_years > 0 else bench_act_ret

        # 6. Trade Execution Performance
        trades = simulator.trades_df
        total_records = len(trades)
        total_realized_pnl = trades['realized_pnl'].sum() if total_records > 0 else 0.0

        exits = trades[trades['action'] == 'EXIT'] if total_records > 0 else pd.DataFrame()
        total_exits = len(exits)
        exit_wins = exits[exits['realized_pnl'] > 0] if total_exits > 0 else pd.DataFrame()
        exit_losses = exits[exits['realized_pnl'] < 0] if total_exits > 0 else pd.DataFrame()
        exit_win_rate = (len(exit_wins) / total_exits * 100) if total_exits > 0 else 0.0
        exit_avg_win = exit_wins['pnl_pct'].mean() if not exit_wins.empty else 0.0
        exit_avg_loss = exit_losses['pnl_pct'].mean() if not exit_losses.empty else 0.0
        exit_gross_win = exit_wins['realized_pnl'].sum() if not exit_wins.empty else 0.0
        exit_gross_loss = abs(exit_losses['realized_pnl'].sum()) if not exit_losses.empty else 0.0
        exit_profit_factor = (exit_gross_win / exit_gross_loss) if exit_gross_loss > 0 else (exit_gross_win if exit_gross_win > 0 else 0.0)

        total_trims = len(trades[trades['action'] == 'TRIM']) if total_records > 0 else 0
        total_buys = len(trades[trades['action'] == 'BUY']) if total_records > 0 else 0

        print("\n========================================================")
        print(f"     QUANTSUMMARY: {display_name.upper()}     ")
        print("========================================================")
        print(f"Backtest Duration   : {n_trading_days} Trading Days ({n_years:.2f} Years)")
        print(f"Initial Capital     : Rs. {initial_capital:,.2f}")  
        print(f"Final Portfolio     : Rs. {val.iloc[-1]:,.2f}")
        print(f"Net Realized PnL    : Rs. {total_realized_pnl:+,.2f}")
        print("--------------------------------------------------------")
        print(f"Strategy Return     : {tot_ret:+.2f}% (Cumulative)")
        print(f"Strategy CAGR       : {cagr:+.2f}% (Annualized)")
        if bench_ret is not None:
            print(f"{bench_name} Return    : {bench_ret:+.2f}% (Cumulative)")
            print(f"{bench_name} CAGR      : {bench_cagr:+.2f}% (Annualized)")
            print(f"Alpha (Cumulative)  : {(tot_ret - bench_ret):+.2f}%")
            print(f"Alpha (Annualized)  : {(cagr - bench_cagr):+.2f}%")
        print("--------------------------------------------------------")
        if has_warmup and strat_act_cagr is not None and bench_act_cagr is not None:
            trade_d_str = first_trade_d.strftime('%Y-%m-%d') if hasattr(first_trade_d, 'strftime') else str(first_trade_d)
            print("---------------- ACTIVE TRADING HORIZON ----------------")
            print(f"Active Window       : {active_days} Trading Days (First Trade: {trade_d_str})")
            print(f"Strategy Active CAGR: {strat_act_cagr:+.2f}%")
            print(f"{bench_name} Active Ret: {bench_act_ret:+.2f}%  |  Active CAGR: {bench_act_cagr:+.2f}%")
            print(f"Active Alpha        : {(strat_act_cagr - bench_act_cagr):+.2f}% (Annualized)")
            print("--------------------------------------------------------")
        if bench_vol is not None and bench_sharpe is not None:
            print(f"Annualized Volatility: {ann_vol:.2f}%  |  {bench_name}: {bench_vol:.2f}%")
            print(f"Max Drawdown        : {max_dd:.2f}%")
            print(f"Sharpe Ratio (Rf=6.5%): {sharpe:.2f}  |  {bench_name}: {bench_sharpe:.2f}")
        else:
            print(f"Annualized Volatility: {ann_vol:.2f}%")
            print(f"Max Drawdown        : {max_dd:.2f}%")
            print(f"Sharpe Ratio (Rf=6.5%): {sharpe:.2f}")
        print("----------------- TRADE EXECUTION STATS ----------------")
        print(f"Total Completed Exits: {total_exits} (Plus {total_trims} Rebalance Trims | {total_buys} Buys)")
        print(f"Exit Win Rate        : {exit_win_rate:.1f}% ({len(exit_wins)} Wins / {len(exit_losses)} Losses)")
        print(f"Average Win (Exits)  : {exit_avg_win:+.2f}%")
        print(f"Average Loss (Exits) : {exit_avg_loss:+.2f}%")
        print(f"Exit Profit Factor   : {exit_profit_factor:.2f}")
        print("========================================================\n")

        # SAVE THE 3 OUTPUT CSV FILES
        ensure_results_dir()
        out_summary = RESULTS_DIR / f"{prefix}_result_df.csv"
        out_holdings = RESULTS_DIR / f"{prefix}_daily_holdings.csv"
        out_trades = RESULTS_DIR / f"{prefix}_trade_log.csv"

        results_df.to_csv(out_summary)
        print(f"[EXPORT] Daily summary saved to  : {out_summary}")

        if not simulator.holdings_df.empty:
            simulator.holdings_df.to_csv(out_holdings, index=False)
            print(f"[EXPORT] Daily holdings saved to : {out_holdings}")

        if not simulator.trades_df.empty:
            simulator.trades_df.to_csv(out_trades, index=False)
            print(f"[EXPORT] Executed trade log to   : {out_trades}")

        print("--------------------------------------------------------\n")

    return results_df

def main():
    parser = argparse.ArgumentParser(description="Winvest Research Momentum Backtester (Per-Universe)")
    parser.add_argument('--universe', choices=['largecap', 'midcap', 'smallcap', 'all'], 
                        help="Universe to backtest (largecap, midcap, smallcap, all)")
    parser.add_argument('--start', default='2021-01-01', help="Start date (YYYY-MM-DD)")
    parser.add_argument('--end', default='2026-11-10', help="End date (YYYY-MM-DD)")
    parser.add_argument('--capital', type=float, default=500000.0, help="Initial capital in Rs.")
    parser.add_argument('--size', type=int, default=30, help="Number of portfolio slots")
    parser.add_argument('--friction', type=float, default=0.0015, help="Friction rate per trade (default 0.15%%)")

    args = parser.parse_args()

    # Interactive menu fallback if --universe not passed
    target_universe = args.universe
    if not target_universe:
        print("\n========================================================")
        print("      WINVEST RESEARCH: SYSTEMATIC MOMENTUM ENGINE      ")
        print("========================================================")
        print("Select Universe to Backtest:")
        print("  [1] Large Cap (Nifty 100)")
        print("  [2] Mid Cap   (Nifty Midcap 150)")
        print("  [3] Small Cap (Nifty Smallcap 250)")
        print("  [4] Run All Three in Sequence")
        print("  [q] Quit")
        choice = input("\nEnter choice [1-4 or q]: ").strip().lower()

        if choice == '1':
            target_universe = 'largecap'
        elif choice == '2':
            target_universe = 'midcap'
        elif choice == '3':
            target_universe = 'smallcap'
        elif choice == '4':
            target_universe = 'all'
        else:
            print("Exiting.")
            return

    if target_universe == 'all':
        for u in ['largecap', 'midcap', 'smallcap']:
            run_single_universe(u, start_date=args.start, end_date=args.end, 
                                initial_capital=args.capital, portfolio_size=args.size, 
                                friction_rate=args.friction)
    else:
        run_single_universe(target_universe, start_date=args.start, end_date=args.end, 
                            initial_capital=args.capital, portfolio_size=args.size, 
                            friction_rate=args.friction)

if __name__ == '__main__':
    main()
