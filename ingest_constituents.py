import os
import re
from pathlib import Path
import pandas as pd
import mysql.connector
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

try:
    from db_setup import get_db_connection, create_tables
except ImportError:
    from .db_setup import get_db_connection, create_tables

FILES_DIR = os.getenv(
    "AMFI_FILES_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "amfi")
)

# Half-yearly AMFI classification schedule (SEBI rules):
# Jul-Dec data takes effect Jan 1 - Jun 30; Jan-Jun data takes effect Jul 1 - Dec 31.
AMFI_SCHEDULE = [
    {
        "filename": "Avg. Market Capitalization of listed companies during -Jul-Dec 2017.xlsx",
        "valid_from": "2018-01-01",
        "valid_till": "2018-06-30",
        "is_active": 0,
        "label": "2018 H1 (Jul-Dec 2017 data)"
    },
    {
        "filename": "Avg. Market Capitalization of listed companies during -Jan-June 2018.xlsx",
        "valid_from": "2018-07-01",
        "valid_till": "2018-12-31",
        "is_active": 0,
        "label": "2018 H2 (Jan-Jun 2018 data)"
    },
    {
        "filename": "Avg. Market Capitalization of listed companies during Jul-Dec 2018.xlsx",
        "valid_from": "2019-01-01",
        "valid_till": "2019-06-30",
        "is_active": 0,
        "label": "2019 H1 (Jul-Dec 2018 data)"
    },
    {
        "filename": "Avg. Market Capitalization of listed companies during -Jan-June 2019.xlsx",
        "valid_from": "2019-07-01",
        "valid_till": "2019-12-31",
        "is_active": 0,
        "label": "2019 H2 (Jan-Jun 2019 data)"
    },
    {
        "filename": "Avg. Market Capitalization of listed companies during Jul-Dec 2019.xlsx",
        "valid_from": "2020-01-01",
        "valid_till": "2020-06-30",
        "is_active": 0,
        "label": "2020 H1 (Jul-Dec 2019 data)"
    },
    {
        "filename": "Average Market Capitalization of Listed Companies during Jan - Jun 2020_Final.xlsx",
        "valid_from": "2020-07-01",
        "valid_till": "2020-12-31",
        "is_active": 0,
        "label": "2020 H2 (Jan-Jun 2020 data)"
    },
    {
        "filename": "Average Market Capitalization of Listed Companies during Jul - Dec 2020_Final.xlsx",
        "valid_from": "2021-01-01",
        "valid_till": "2021-06-30",
        "is_active": 0,
        "label": "2021 H1 (Jul-Dec 2020 data)"
    },
    {
        "filename": "Average Market Capitalization of List Companies during Jan-June 2021.xlsx",
        "valid_from": "2021-07-01",
        "valid_till": "2021-12-31",
        "is_active": 0,
        "label": "2021 H2 (Jan-Jun 2021 data)"
    },
    {
        "filename": "Average Market Capitalisation of Listed Companies during Jul - Dec 2021.xlsx",
        "valid_from": "2022-01-01",
        "valid_till": "2022-06-30",
        "is_active": 0,
        "label": "2022 H1 (Jul-Dec 2021 data)"
    },
    {
        "filename": "Average Market Capitalization of listed companies during the sixmonth sended 30 June 2022.xlsx",
        "valid_from": "2022-07-01",
        "valid_till": "2022-12-31",
        "is_active": 0,
        "label": "2022 H2 (Jan-Jun 2022 data)"
    },
    {
        "filename": "AverageMarketCapitalizationoflistedcompaniesduringthe sixmonth sended 31 Dec 2022.xlsx",
        "valid_from": "2023-01-01",
        "valid_till": "2023-06-30",
        "is_active": 0,
        "label": "2023 H1 (Jul-Dec 2022 data)"
    },
    {
        "filename": "AverageMarketCapitalizationoflistedcompaniesduringthe sixmonth sended 30 Jun 2023.xlsx",
        "valid_from": "2023-07-01",
        "valid_till": "2023-12-31",
        "is_active": 0,
        "label": "2023 H2 (Jan-Jun 2023 data)"
    },
    {
        "filename": "AverageMarketCapitalizationoflistedcompaniesduringthesixmonthsended31Dec2023.xlsx",
        "valid_from": "2024-01-01",
        "valid_till": "2024-06-30",
        "is_active": 0,
        "label": "2024 H1 (Jul-Dec 2023 data)"
    },
    {
        "filename": "Average_Market_Capitalization_30_Jun2024_2a1ab4c1d8.xlsx",
        "valid_from": "2024-07-01",
        "valid_till": "2024-12-31",
        "is_active": 0,
        "label": "2024 H2 (Jan-Jun 2024 data)"
    },
    {
        "filename": "AverageMarketCapitalizationoflistedcompaniesduringthesixmonthsended31Dec2024.xlsx",
        "valid_from": "2025-01-01",
        "valid_till": "2025-06-30",
        "is_active": 0,
        "label": "2025 H1 (Jul-Dec 2024 data)"
    },
    {
        "filename": "AverageMarketCapitalization30Jun2025.xlsx",
        "valid_from": "2025-07-01",
        "valid_till": "2025-12-31",
        "is_active": 0,
        "label": "2025 H2 (Jan-Jun 2025 data)"
    },
    {
        "filename": "AverageMarketCapitalization31Dec2025.xlsx",
        "valid_from": "2026-01-01",
        "valid_till": "2026-06-30",
        "is_active": 0,
        "label": "2026 H1 (Jul-Dec 2025 data)"
    },
    {
        "filename": "AverageMarketCapitalization30Jun2026.xlsx",
        "valid_from": "2026-07-01",
        "valid_till": None,  # Active period has valid_till as NULL
        "is_active": 1,
        "label": "2026 H2 (Jan-Jun 2026 data - CURRENTLY ACTIVE)"
    }
]

def find_header_row(file_path):
    """Dynamically finds the row index containing column headers."""
    sample = pd.read_excel(file_path, header=None, nrows=10)
    for idx, row in sample.iterrows():
        row_str = " ".join([str(v).lower() for v in row.values])
        if "sr" in row_str and ("isin" in row_str or "company" in row_str):
            return idx
    return 1 # Default standard AMFI header offset

def parse_amfi_file(file_path, valid_from, valid_till, is_active):
    """
    Parses an AMFI Excel file and extracts exactly the Top 500 stocks.
    Classifies ranks into Large Cap (1-100), Mid Cap (101-250), Small Cap (251-500).
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    header_idx = find_header_row(file_path)
    df = pd.read_excel(file_path, header=header_idx)

    # Clean and normalize column names
    col_map = {}
    for col in df.columns:
        c_str = str(col).strip().lower()
        if "sr" in c_str and ("no" in c_str or "sr." in c_str):
            col_map["rank"] = col
        elif "company" in c_str and "name" in c_str:
            col_map["company_name"] = col
        elif "isin" in c_str:
            col_map["isin"] = col
        elif "nse" in c_str and "symbol" in c_str:
            col_map["nse_symbol"] = col
        elif "bse" in c_str and "symbol" in c_str:
            col_map["bse_symbol"] = col
        elif "categorization" in c_str or "category" in c_str:
            col_map["category"] = col

    # Fallback rank extraction if column name varies
    if "rank" not in col_map:
        col_map["rank"] = df.columns[0]

    # Convert rank to numeric and filter Top 500
    df["clean_rank"] = pd.to_numeric(df[col_map["rank"]], errors="coerce")
    df = df.dropna(subset=["clean_rank"])
    df["clean_rank"] = df["clean_rank"].astype(int)
    top500 = df[df["clean_rank"] <= 500].copy()

    records = []
    for _, row in top500.iterrows():
        rank = int(row["clean_rank"])
        
        # Primary symbol: NSE symbol, fallback to BSE symbol
        symbol = str(row.get(col_map.get("nse_symbol"), "")).strip()
        if not symbol or symbol.lower() in ("nan", "none", "-", ""):
            symbol = str(row.get(col_map.get("bse_symbol"), "")).strip()

        # Clean ISIN
        isin = str(row.get(col_map.get("isin"), "")).strip()
        company_name = str(row.get(col_map.get("company_name"), "")).strip()

        # Category from rank (SEBI standard: 1-100 Large, 101-250 Mid, 251-500 Small)
        if rank <= 100:
            category = "Large Cap"
        elif rank <= 250:
            category = "Mid Cap"
        else:
            category = "Small Cap"

        if symbol and symbol.lower() not in ("nan", "none", "-"):
            records.append({
                "symbol": symbol,
                "isin": isin,
                "company_name": company_name,
                "market_cap_category": category,
                "market_cap_rank": rank,
                "valid_from": valid_from,
                "valid_till": valid_till,
                "is_active": is_active
            })

    return records

def ingest_all_periods(dry_run=False):
    """
    Ingests all 18 periods chronologically (past to future) into research_constituents.
    """
    create_tables()
    db = get_db_connection()
    cursor = db.cursor()

    sql = """
    INSERT INTO research_constituents 
        (symbol, isin, company_name, market_cap_category, market_cap_rank, valid_from, valid_till, is_active)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE
        symbol = VALUES(symbol),
        company_name = VALUES(company_name),
        market_cap_category = VALUES(market_cap_category),
        market_cap_rank = VALUES(market_cap_rank),
        valid_till = VALUES(valid_till),
        is_active = VALUES(is_active);
    """

    print("=" * 70)
    print("STARTING AMFI CONSTITUENTS INGESTION (CHRONOLOGICAL: 2018 -> 2026)")
    print("=" * 70)

    total_inserted = 0
    for idx, item in enumerate(AMFI_SCHEDULE, start=1):
        fpath = os.path.join(FILES_DIR, item["filename"])
        print(f"[{idx}/{len(AMFI_SCHEDULE)}] Processing: {item['label']}")
        print(f"   File: {item['filename']}")
        print(f"   Validity: {item['valid_from']} -> {item['valid_till'] or 'NULL (Currently Active)'}")

        records = parse_amfi_file(fpath, item["valid_from"], item["valid_till"], item["is_active"])
        print(f"   Extracted: {len(records)} stocks (Rank 1 to 500)")

        if not dry_run:
            data = [
                (
                    r["symbol"],
                    r["isin"],
                    r["company_name"],
                    r["market_cap_category"],
                    r["market_cap_rank"],
                    r["valid_from"],
                    r["valid_till"],
                    r["is_active"]
                )
                for r in records
            ]
            cursor.executemany(sql, data)
            db.commit()
            total_inserted += len(data)

    cursor.close()
    db.close()
    print("=" * 70)
    print(f"COMPLETED! Successfully ingested all {len(AMFI_SCHEDULE)} periods into research_constituents.")
    print("=" * 70)

if __name__ == "__main__":
    import sys
    dry_run_mode = "--dry-run" in sys.argv
    ingest_all_periods(dry_run=dry_run_mode)
