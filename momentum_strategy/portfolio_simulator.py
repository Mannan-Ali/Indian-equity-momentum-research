import pandas as pd
import math
import numpy as np

class PortfolioSimulator:
    def __init__(self, starting_capital=100000.0, friction_rate=0.0015):
        """
        A Cross-Sectional Portfolio Simulator.
        Loops through time chronologically, manages a single master cash pool, 
        and executes trades across a universe of stocks simultaneously based on target weights.
        """
        self.starting_capital = starting_capital
        self.friction_rate = friction_rate
        
        # Portfolio ledger state
        self.current_cash = starting_capital
        self.positions = {}
        self.position_tracking = {}
        
        self.daily_metrics = []
        self.daily_holdings = []
        self.trades_log = []
        
        self.holdings_df = pd.DataFrame()
        self.trades_df = pd.DataFrame()

    def run(self, df_prices, df_target_weights, df_index=None):
        """
        df_prices: columns ['date', 'ticker', 'open', 'close']
        df_target_weights: columns ['date', 'ticker', 'target_weight'] (optional 'reason'),
                           stamped for T+1 execution based on T close signals.
        df_index: optional columns ['date', 'close'] for benchmark tracking.
        """
        print("Starting Portfolio Simulation...")
        
        self.current_cash = self.starting_capital
        self.positions = {}
        self.position_tracking = {}
        self.daily_metrics = []
        self.daily_holdings = []
        self.trades_log = []
        last_known_price = {}
        
        df_prices = df_prices.sort_values('date')
        unique_dates = df_prices['date'].dropna().unique()
        
        # Record initial baseline before first trading day
        if len(unique_dates) > 0:
            day0_date = pd.to_datetime(unique_dates[0]) - pd.Timedelta(days=1)
            self.daily_metrics.append({
                'date': day0_date,
                'portfolio_value': self.starting_capital,
                'cash': self.starting_capital,
                'invested': 0.0
            })
        
        prices_by_date = df_prices.set_index(['date', 'ticker'])
        weights_by_date = df_target_weights.set_index(['date', 'ticker']) if not df_target_weights.empty else None

        for current_date in unique_dates:
            try:
                todays_prices = prices_by_date.loc[current_date]
            except KeyError:
                continue
                
            todays_weights = {}
            todays_reasons = {}
            if weights_by_date is not None:
                try:
                    todays_weight_slice = weights_by_date.loc[current_date]
                    if isinstance(todays_weight_slice, pd.Series):
                        todays_weights = {todays_weight_slice.name: todays_weight_slice['target_weight']}
                        if 'reason' in todays_weight_slice.index:
                            todays_reasons = {todays_weight_slice.name: todays_weight_slice['reason']}
                    else:
                        todays_weights = todays_weight_slice['target_weight'].to_dict()
                        if 'reason' in todays_weight_slice.columns:
                            todays_reasons = todays_weight_slice['reason'].to_dict()
                except KeyError:
                    pass

            # Mark-to-market at morning open
            portfolio_value_open = self.current_cash
            for ticker, shares in self.positions.items():
                if ticker in todays_prices.index:
                    px = todays_prices.loc[ticker, 'open']
                    last_known_price[ticker] = px
                    portfolio_value_open += shares * px
                else:
                    px = last_known_price.get(ticker, 0.0)
                    portfolio_value_open += shares * px

            # Execute rebalance trades
            if todays_weights:
                target_dollars = {t: portfolio_value_open * w for t, w in todays_weights.items()}
                is_full_rebalance = any(w > 0 for w in todays_weights.values())
                
                # Execute sells first to free cash
                for ticker, current_shares in list(self.positions.items()):
                    if ticker not in todays_prices.index:
                        continue
                    
                    if not is_full_rebalance and ticker not in target_dollars:
                        continue
                    
                    open_price = todays_prices.loc[ticker, 'open']
                    current_value = current_shares * open_price
                    target_val = target_dollars.get(ticker, 0.0)
                    
                    if target_val < current_value:
                        if target_val == 0.0:
                            shares_to_sell = current_shares
                        else:
                            value_to_sell = current_value - target_val
                            shares_to_sell = math.floor(value_to_sell / open_price)
                        
                        if shares_to_sell > current_shares:
                            shares_to_sell = current_shares
                            
                        if shares_to_sell > 0:
                            trade_val = shares_to_sell * open_price
                            friction = trade_val * self.friction_rate
                            self.current_cash += (trade_val - friction)
                            self.positions[ticker] -= shares_to_sell
                            
                            # Record closed trade in Trade Ledger
                            entry_meta = self.position_tracking.get(ticker, {})
                            entry_price = entry_meta.get('entry_price', open_price)
                            entry_date = entry_meta.get('entry_date', current_date)
                            entry_friction = shares_to_sell * entry_price * self.friction_rate
                            total_trade_friction = friction + entry_friction
                            
                            realized_pnl = (open_price - entry_price) * shares_to_sell - total_trade_friction
                            entry_cost = shares_to_sell * entry_price
                            realized_pnl_pct = (realized_pnl / entry_cost * 100) if entry_cost > 0 else 0.0
                            holding_days = (pd.to_datetime(current_date) - pd.to_datetime(entry_date)).days
                            
                            is_full_exit = (self.positions[ticker] == 0)
                            action_type = 'EXIT' if is_full_exit else 'TRIM'
                            
                            default_reason = "Liquidated (Rank/Trend Failed)" if target_val == 0.0 else "Weight Trimmed"
                            exit_reason = todays_reasons.get(ticker, default_reason)
                            
                            self.trades_log.append({
                                'ticker': ticker,
                                'action': action_type,
                                'entry_date': pd.to_datetime(entry_date).strftime('%Y-%m-%d'),
                                'exit_date': pd.to_datetime(current_date).strftime('%Y-%m-%d'),
                                'entry_price': round(entry_price, 2),
                                'exit_price': round(open_price, 2),
                                'shares': int(shares_to_sell),
                                'trade_value': round(trade_val, 2),
                                'friction': round(total_trade_friction, 2),
                                'realized_pnl': round(realized_pnl, 2),
                                'pnl_pct': round(realized_pnl_pct, 2),
                                'holding_days': max(0, holding_days),
                                'exit_reason': exit_reason
                            })
                            
                            if self.positions[ticker] == 0:
                                del self.positions[ticker]
                                if ticker in self.position_tracking:
                                    del self.position_tracking[ticker]
                            else:
                                if ticker in self.position_tracking:
                                    self.position_tracking[ticker]['shares'] -= shares_to_sell

                # --- PHASE 2: EXECUTE BUYS ---
                for ticker, target_val in target_dollars.items():
                    if ticker not in todays_prices.index:
                        continue
                        
                    open_price = todays_prices.loc[ticker, 'open']
                    current_shares = self.positions.get(ticker, 0)
                    current_value = current_shares * open_price
                    
                    if target_val > current_value:
                        value_to_buy = target_val - current_value
                        actual_investment = min(value_to_buy, self.current_cash)
                        
                        cost_per_share = open_price * (1 + self.friction_rate)
                        shares_to_buy = math.floor(actual_investment / cost_per_share)
                        
                        if shares_to_buy > 0:
                            trade_val = shares_to_buy * open_price
                            friction = trade_val * self.friction_rate
                            self.current_cash -= (trade_val + friction)
                            self.positions[ticker] = self.positions.get(ticker, 0) + shares_to_buy
                            
                            prev_entry = self.position_tracking.get(ticker)
                            is_initial_buy = (prev_entry is None or prev_entry.get('shares', 0) == 0)
                            buy_reason = "Initial Entry" if is_initial_buy else "Weight Added (Rebalance)"
                            
                            self.trades_log.append({
                                'ticker': ticker,
                                'action': 'BUY',
                                'entry_date': pd.to_datetime(current_date).strftime('%Y-%m-%d'),
                                'exit_date': pd.to_datetime(current_date).strftime('%Y-%m-%d'),
                                'entry_price': round(open_price, 2),
                                'exit_price': round(open_price, 2),
                                'shares': int(shares_to_buy),
                                'trade_value': round(trade_val, 2),
                                'friction': round(friction, 2),
                                'realized_pnl': 0.0,
                                'pnl_pct': 0.0,
                                'holding_days': 0,
                                'exit_reason': buy_reason
                            })
                            
                            if prev_entry and prev_entry['shares'] > 0:
                                prev_shares = prev_entry['shares']
                                prev_cost = prev_shares * prev_entry['entry_price']
                                new_cost = prev_cost + trade_val
                                total_shares = prev_shares + shares_to_buy
                                avg_price = new_cost / total_shares
                                self.position_tracking[ticker] = {
                                    'entry_date': prev_entry['entry_date'],
                                    'entry_price': avg_price,
                                    'shares': total_shares
                                }
                            else:
                                self.position_tracking[ticker] = {
                                    'entry_date': current_date,
                                    'entry_price': open_price,
                                    'shares': shares_to_buy
                                }

            # 5. Mark-To-Market (Evening Close)
            portfolio_value_close = self.current_cash
            todays_invested = 0.0
            daily_holdings_today = []
            
            for ticker, shares in self.positions.items():
                if ticker in todays_prices.index:
                    px = todays_prices.loc[ticker, 'close']
                    last_known_price[ticker] = px
                else:
                    px = last_known_price.get(ticker, 0.0)
                    
                pos_val = shares * px
                portfolio_value_close += pos_val
                todays_invested += pos_val
                
                entry_meta = self.position_tracking.get(ticker, {})
                entry_px = entry_meta.get('entry_price', px)
                unrealized_pnl = (px - entry_px) * shares
                unrealized_pnl_pct = ((px / entry_px - 1) * 100) if entry_px > 0 else 0.0
                
                daily_holdings_today.append({
                    'date': current_date,
                    'ticker': ticker,
                    'shares': int(shares),
                    'close_price': round(px, 2),
                    'position_value': round(pos_val, 2),
                    'cost_price': round(entry_px, 2),
                    'unrealized_pnl': round(unrealized_pnl, 2),
                    'unrealized_pnl_pct': round(unrealized_pnl_pct, 2)
                })
            
            for h in daily_holdings_today:
                h['weight_pct'] = round((h['position_value'] / portfolio_value_close * 100), 2) if portfolio_value_close > 0 else 0.0
                self.daily_holdings.append(h)
                    
            self.daily_metrics.append({
                'date': current_date,
                'portfolio_value': portfolio_value_close,
                'cash': self.current_cash,
                'invested': todays_invested
            })

        # --- POST-SIMULATION ANALYSIS ---
        results_df = pd.DataFrame(self.daily_metrics)
        self.holdings_df = pd.DataFrame(self.daily_holdings)
        self.trades_df = pd.DataFrame(self.trades_log)
        
        if not results_df.empty:
            results_df = results_df.set_index('date')
            results_df['daily_return'] = results_df['portfolio_value'].pct_change().fillna(0)
            
            # Incorporate benchmark index data if provided
            if df_index is not None and not df_index.empty:
                idx_copy = df_index.copy()
                if 'date' in idx_copy.columns:
                    idx_copy = idx_copy.set_index('date')
                idx_copy = idx_copy[['close']].rename(columns={'close': 'benchmark_close'})
                
                results_df = results_df.join(idx_copy, how='left')
                results_df['benchmark_close'] = results_df['benchmark_close'].ffill()
                
                first_bench_val = results_df['benchmark_close'].dropna()
                if not first_bench_val.empty:
                    base_bench = first_bench_val.iloc[0]
                    results_df['benchmark_value'] = (results_df['benchmark_close'] / base_bench) * self.starting_capital
                    results_df['benchmark_return'] = results_df['benchmark_close'].pct_change().fillna(0)
            
            final_val = results_df['portfolio_value'].iloc[-1]
            print(f"Simulation Complete. Initial: Rs. {self.starting_capital:,.2f} | Final: Rs. {final_val:,.2f}")
            print(f"Captured: {len(self.trades_df)} Trades Executed | {len(self.holdings_df)} Daily Position Records")
        else:
            print("Simulation Complete: No valid trading days found.")
            
        return results_df
