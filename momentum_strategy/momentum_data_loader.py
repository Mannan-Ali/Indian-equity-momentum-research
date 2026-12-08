import os
import warnings
from pathlib import Path
import mysql.connector
import pandas as pd
import numpy as np
from dotenv import load_dotenv
from mysql.connector import Error

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

warnings.filterwarnings('ignore', category=UserWarning)

DB_CONFIG = {
    'host': os.getenv('DB_HOST', os.getenv('RESEARCH_DB_HOST', 'localhost')),
    'user': os.getenv('DB_USER', os.getenv('RESEARCH_DB_USER', 'root')),
    'password': os.getenv('DB_PASSWORD', os.getenv('RESEARCH_DB_PASSWORD', '')),
    'database': os.getenv('DB_NAME', os.getenv('RESEARCH_DB_NAME', 'winvest_research_db'))
}

UNIVERSE_CONFIG = {
    'largecap': {
        'category': 'Large Cap',
        'benchmark_table': 'index_prices_nifty100',
        'benchmark_name': 'NIFTY 100',
        'prefix': 'nifty100',
        'display_name': 'Large Cap (Nifty 100)'
    },
    'midcap': {
        'category': 'Mid Cap',
        'benchmark_table': 'index_prices_nifty_midcap150',
        'benchmark_name': 'NIFTY MIDCAP 150',
        'prefix': 'nifty_midcap150',
        'display_name': 'Mid Cap (Nifty Midcap 150)'
    },
    'smallcap': {
        'category': 'Small Cap',
        'benchmark_table': 'index_prices_nifty_smallcap250',
        'benchmark_name': 'NIFTY SMALLCAP 250',
        'prefix': 'nifty_smallcap250',
        'display_name': 'Small Cap (Nifty Smallcap 250)'
    }
}

def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)

def get_universe_constituents(universe_key, start_date=None, end_date=None):
    """
    Fetches Point-in-Time constituents for a specific market-cap category.
    Returns:
      1. df_mask: Boolean DataFrame (Index = Date, Columns = Symbols)
      2. canonical_isin_map: Dict {symbol: canonical_isin}
    """
    cfg = UNIVERSE_CONFIG.get(universe_key.lower())
    if not cfg:
        raise ValueError(f"Unknown universe '{universe_key}'. Choose from: {list(UNIVERSE_CONFIG.keys())}")
        
    category = cfg['category']
    conn = get_db_connection()
    try:
        # Fetch all intervals for this market cap category
        query = """
            SELECT symbol, isin, valid_from, valid_till 
            FROM research_constituents 
            WHERE market_cap_category = %s
            ORDER BY valid_from ASC
        """
        df_intervals = pd.read_sql(query, conn, params=(category,))
        
        if df_intervals.empty:
            print(f"[WARNING] No constituent data found for category '{category}'.")
            return pd.DataFrame(), {}
            
        df_intervals['valid_from'] = pd.to_datetime(df_intervals['valid_from'])
        df_intervals['valid_till'] = pd.to_datetime(df_intervals['valid_till'])
        
        max_date = pd.to_datetime(end_date) if end_date else pd.to_datetime('today')
        df_intervals['valid_till'] = df_intervals['valid_till'].fillna(max_date)
        
        min_date = pd.to_datetime(start_date) if start_date else df_intervals['valid_from'].min()
        dates = pd.date_range(start=min_date, end=max_date, freq='D')
        
        # Build canonical ISIN map (picks latest valid ISIN for each symbol)
        canonical_isin_map = {}
        for _, row in df_intervals.sort_values('valid_from', ascending=True).iterrows():
            canonical_isin_map[row['symbol']] = row['isin']
            
        # Build daily Boolean mask (Index = Date, Columns = Symbols)
        symbols = df_intervals['symbol'].unique()
        df_mask = pd.DataFrame(False, index=dates, columns=symbols)
        
        for _, row in df_intervals.iterrows():
            sym = row['symbol']
            s_date = max(row['valid_from'], min_date)
            e_date = min(row['valid_till'], max_date)
            if s_date <= e_date:
                df_mask.loc[s_date:e_date, sym] = True
                
        return df_mask, canonical_isin_map
        
    except Error as e:
        print(f"[DB ERROR] get_universe_constituents: {e}")
        return pd.DataFrame(), {}
    finally:
        if conn.is_connected():
            conn.close()

def get_historical_stock_data(symbol, isin=None, start_date=None, end_date=None):
    """
    Fetches adjusted OHLCV data for a given stock from research_stock_prices.
    Prioritizes querying by canonical ISIN. Fallback to symbol if needed.
    Returns DataFrame indexed by trade_date with columns ['open', 'high', 'low', 'close', 'adjusted_close', 'volume'].
    """
    conn = get_db_connection()
    try:
        query = """
            SELECT 
                trade_date,
                open_price AS open,
                high_price AS high,
                low_price AS low,
                close_price AS close,
                adjusted_close,
                volume
            FROM research_stock_prices
            WHERE 
        """
        if isin:
            query += "isin = %s"
            params = [isin]
        else:
            query += "symbol = %s"
            params = [symbol]

        if start_date:
            query += " AND trade_date >= %s"
            params.append(start_date)
        if end_date:
            query += " AND trade_date <= %s"
            params.append(end_date)
            
        query += " ORDER BY trade_date ASC"

        df = pd.read_sql(query, conn, params=tuple(params))
        
        # Secondary fallback: If ISIN returned empty, try querying by Symbol
        if df.empty and isin:
            fb_query = """
                SELECT 
                    trade_date,
                    open_price AS open,
                    high_price AS high,
                    low_price AS low,
                    close_price AS close,
                    adjusted_close,
                    volume
                FROM research_stock_prices
                WHERE symbol = %s
            """
            fb_params = [symbol]
            if start_date:
                fb_query += " AND trade_date >= %s"
                fb_params.append(start_date)
            if end_date:
                fb_query += " AND trade_date <= %s"
                fb_params.append(end_date)
            fb_query += " ORDER BY trade_date ASC"
            df = pd.read_sql(fb_query, conn, params=tuple(fb_params))

        if df.empty:
            return df
            
        # Deduplicate by trade_date in Python (guarantees strictly 1 row per date, immune to SQL 1055)
        df = df.drop_duplicates(subset=['trade_date'], keep='last')
            
        df['trade_date'] = pd.to_datetime(df['trade_date'])
        df.set_index('trade_date', inplace=True)
        
        float_cols = ['open', 'high', 'low', 'close', 'adjusted_close']
        df[float_cols] = df[float_cols].astype(float)
        df['volume'] = df['volume'].fillna(0).astype(int)
        
        return df
        
    except Error as e:
        print(f"[DB ERROR] get_historical_stock_data for {symbol} ({isin}): {e}")
        return pd.DataFrame()
    finally:
        if conn.is_connected():
            conn.close()

def get_benchmark_historical_data(universe_key, start_date=None, end_date=None):
    """
    Fetches official index price data for the specified universe's benchmark index.
    Returns DataFrame indexed by trade_date with ['open', 'high', 'low', 'close', 'volume'].
    """
    cfg = UNIVERSE_CONFIG.get(universe_key.lower())
    if not cfg:
        raise ValueError(f"Unknown universe '{universe_key}'. Choose from: {list(UNIVERSE_CONFIG.keys())}")
        
    tbl = cfg['benchmark_table']
    conn = get_db_connection()
    try:
        query = f"""
            SELECT 
                trade_date,
                open_price AS open,
                high_price AS high,
                low_price AS low,
                close_price AS close,
                volume
            FROM {tbl}
            WHERE 1=1
        """
        params = []
        if start_date:
            query += " AND trade_date >= %s"
            params.append(start_date)
        if end_date:
            query += " AND trade_date <= %s"
            params.append(end_date)
            
        query += " ORDER BY trade_date ASC"

        df = pd.read_sql(query, conn, params=tuple(params) if params else None)
        
        if df.empty:
            print(f"[WARNING] No benchmark data found in '{tbl}'.")
            return df
            
        df['trade_date'] = pd.to_datetime(df['trade_date'])
        df.set_index('trade_date', inplace=True)
        
        float_cols = ['open', 'high', 'low', 'close']
        df[float_cols] = df[float_cols].astype(float)
        df['volume'] = df['volume'].fillna(0).astype(int)
        
        return df
        
    except Error as e:
        print(f"[DB ERROR] get_benchmark_historical_data from {tbl}: {e}")
        return pd.DataFrame()
    finally:
        if conn.is_connected():
            conn.close()
