import os
from pathlib import Path
import mysql.connector
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", os.getenv("RESEARCH_DB", "winvest_research_db")),
}

def get_server_connection():
    """Connect to MySQL without selecting a database."""
    cfg = DB_CONFIG.copy()
    cfg.pop("database", None)
    return mysql.connector.connect(**cfg)

def get_db_connection():
    """Connect to the research MySQL database."""
    return mysql.connector.connect(**DB_CONFIG)

def create_database_if_not_exists():
    """Create the research database if it does not already exist."""
    server = get_server_connection()
    cursor = server.cursor()
    cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DB_CONFIG['database']} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
    server.commit()
    cursor.close()
    server.close()
    print(f"Database '{DB_CONFIG['database']}' is ready.")

def create_tables():
    """
    Creates:
    1. research_constituents: SCD Type 2 table storing top 500 stocks across Large, Mid, Small caps.
    2. index_prices_nifty100
    3. index_prices_nifty_midcap150
    4. index_prices_nifty_smallcap250
    5. index_prices_nifty500
    """
    create_database_if_not_exists()
    db = get_db_connection()
    cursor = db.cursor()

    # SCD Type 2 constituents table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS research_constituents (
        id INT AUTO_INCREMENT PRIMARY KEY,
        symbol VARCHAR(50) NOT NULL,
        isin VARCHAR(20) NOT NULL,
        company_name VARCHAR(255),
        market_cap_category VARCHAR(50) NOT NULL,  -- 'Large Cap', 'Mid Cap', 'Small Cap'
        market_cap_rank INT NOT NULL,              -- 1 to 500
        valid_from DATE NOT NULL,
        valid_till DATE DEFAULT NULL,              -- NULL for active period
        is_active BOOLEAN NOT NULL DEFAULT 1,
        UNIQUE KEY uq_isin_valid_from (isin, valid_from),
        KEY idx_symbol (symbol),
        KEY idx_category_dates (market_cap_category, valid_from, valid_till),
        KEY idx_isin_dates (isin, valid_from, valid_till),
        KEY idx_rank (market_cap_rank)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """)
    print("Table 'research_constituents' created or already exists.")

    # Benchmark index tables
    index_tables = [
        "index_prices_nifty100",
        "index_prices_nifty_midcap150",
        "index_prices_nifty_smallcap250",
        "index_prices_nifty500"
    ]

    for tbl in index_tables:
        cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS {tbl} (
            trade_date DATE PRIMARY KEY,
            open_price DECIMAL(15, 2),
            high_price DECIMAL(15, 2),
            low_price DECIMAL(15, 2),
            close_price DECIMAL(15, 2),
            volume BIGINT DEFAULT 0
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        print(f"Table '{tbl}' created or already exists.")

    # Historical stock prices keyed by ISIN
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS research_stock_prices (
        isin VARCHAR(20) NOT NULL,
        symbol VARCHAR(50) NOT NULL,
        trade_date DATE NOT NULL,
        open_price DECIMAL(12, 4) DEFAULT NULL,
        high_price DECIMAL(12, 4) DEFAULT NULL,
        low_price DECIMAL(12, 4) DEFAULT NULL,
        close_price DECIMAL(12, 4) NOT NULL,
        adjusted_close DECIMAL(12, 4) NOT NULL,
        volume BIGINT DEFAULT 0,
        PRIMARY KEY (isin, trade_date),
        KEY idx_symbol_date (symbol, trade_date),
        KEY idx_date (trade_date),
        KEY idx_isin (isin)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """)
    print("Table 'research_stock_prices' created or already exists.")

    db.commit()
    cursor.close()
    db.close()
    print("All research tables setup successfully.")

if __name__ == "__main__":
    create_tables()
