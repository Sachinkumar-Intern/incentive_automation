"""
SnapUp Incentive Calculator - Engine and Report Processor.

Calculates SnapUp incentives for:
  - Associates (salesperson_no): Qty * Associate Rate, subject to Store Target Qualification (Store Qty >= Store Target)
  - Store Managers (SM): Qty * SM Rate on store offline employee sales
  - Assistant Store Managers (ASM): Qty * SM Rate on store offline employee sales
  - Regional Managers (RM): Qty * RM Rate on region offline employee sales
  - Regional Operations Managers (ROM): Qty * ROM Rate on regional/zone offline employee sales (strictly assigned stores)
  - Zonal Business Heads (ZBH): Qty * ZBH Rate on zone offline employee sales

Employee Matching & Overwrite Rules:
  1. salesperson_no from sales file is matched against Store Master file columns:
     - ASM Code -> Designation overwritten as 'ASM', Group as 'ASM'
     - SM Code  -> Designation overwritten as 'SM', Group as 'SM'
     - RM Code  -> Designation overwritten as 'RM', Group as 'RM'
     - ROM Code -> Designation overwritten as 'ROM', Group as 'ROM'
     - ZBH Code -> Designation overwritten as 'ZBH', Group as 'ZBH'
  2. If NOT in Store Master:
     - Checked against HRIS (one_click_hris_ecom):
       - Must be ACTIVE in HRIS (status != Exited). Exited employees are REJECTED.
       - Designation must be in eligible associate group (CSA/FM, Associate, Billing, Cashier, etc.).
       - If designation is something else, REJECTED (Not Eligible, ₹0).
  3. Store Sale Calculation:
     - For the sale of the store, employee code is taken from Salesperson no column.
     - Each employee's total sale is computed.
     - Total sales of those employees who belong to the same store are summed to obtain the store's total sale.
     - The store's overall sale is matched against store target to determine eligibility.
  4. Upper Hierarchy:
     - Region sale = sum of store/employee sales in that region.
     - ROM sale = sum of store/employee sales for ROM-assigned stores only.
     - Zone sale = sum of store/employee sales in that zone.
  5. Output records and Excel export formatted with exact 1Click / PRERNA standard properties.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

import mysql.connector
import numpy as np
import pandas as pd

try:
    from config import DB_CONFIG
except ImportError:
    DB_CONFIG = {
        "host": "localhost",
        "port": 3306,
        "user": "root",
        "password": "",
        "database": "incentive_automation",
    }

from one_click_incentive_calculator import (
    clean_employee_code,
    is_active_status,
    get_designation_group,
    GROUP_CSA_FM,
    GROUP_SM,
    GROUP_ASM,
    GROUP_RM,
)


def _clean_str(val: Any) -> str:
    """Helper to convert any value to string, turning None, NaN, and 'nan' into empty string."""
    if val is None or pd.isna(val):
        return ""
    s = str(val).strip()
    return "" if s.lower() == "nan" else s


# ==============================================================================
# DEFAULT SNAPUP RATES (From the rate sheet)
# ==============================================================================

DEFAULT_SNAPUP_RATES: list[dict[str, Any]] = [
    # Charger
    {
        "category": "Charger",
        "model": "Charger ₹229/-& 249/-",
        "zbh": 0.0, "rom": 0.0, "rm": 0.0, "sm": 2.0, "associate": 4.0, "total": 6.0,
        "sp": 229.0, "min_sp": 200.0, "max_sp": 260.0,
    },
    # Combo
    {
        "category": "Combo",
        "model": "Smart Watch & Neck Band ₹1299/-",
        "zbh": 2.5, "rom": 2.5, "rm": 5.0, "sm": 10.0, "associate": 19.0, "total": 39.0,
        "sp": 1299.0, "min_sp": 1250.0, "max_sp": 1349.0,
        "combo_pair": ("Smart Watch", "Neck Band"),
    },
    {
        "category": "Combo",
        "model": "Smart Watch & Neck Band ₹1399/-",
        "zbh": 2.5, "rom": 2.5, "rm": 5.0, "sm": 12.0, "associate": 20.0, "total": 42.0,
        "sp": 1399.0, "min_sp": 1350.0, "max_sp": 1449.0,
        "combo_pair": ("Smart Watch", "Neck Band"),
    },
    {
        "category": "Combo",
        "model": "Smart Watch & TWS ₹1499/-",
        "zbh": 3.0, "rom": 3.0, "rm": 5.0, "sm": 13.0, "associate": 21.0, "total": 45.0,
        "sp": 1499.0, "min_sp": 1450.0, "max_sp": 1549.0,
        "combo_pair": ("Smart Watch", "TWS/Pod"),
    },
    {
        "category": "Combo",
        "model": "Smart Watch & TWS ₹1599/-",
        "zbh": 3.0, "rom": 3.0, "rm": 5.0, "sm": 14.0, "associate": 22.0, "total": 47.0,
        "sp": 1599.0, "min_sp": 1550.0, "max_sp": 1649.0,
        "combo_pair": ("Smart Watch", "TWS/Pod"),
    },
    {
        "category": "Combo",
        "model": "Smart Watch & Smart Watch ₹3499/-",
        "zbh": 5.0, "rom": 5.0, "rm": 10.0, "sm": 35.0, "associate": 50.0, "total": 105.0,
        "sp": 3499.0, "min_sp": 3300.0, "max_sp": 3700.0,
        "combo_pair": ("Smart Watch", "Smart Watch"),
    },
    # Data Cable
    {
        "category": "Data Cable",
        "model": "Charging Cord ₹99/-",
        "zbh": 0.0, "rom": 0.0, "rm": 0.0, "sm": 1.0, "associate": 2.0, "total": 3.0,
        "sp": 99.0, "min_sp": 80.0, "max_sp": 110.0,
    },
    {
        "category": "Data Cable",
        "model": "Charging Cord ₹129/-",
        "zbh": 0.0, "rom": 0.0, "rm": 0.0, "sm": 1.0, "associate": 2.0, "total": 3.0,
        "sp": 129.0, "min_sp": 111.0, "max_sp": 160.0,
    },
    # Headphone
    {
        "category": "Headphone",
        "model": "Headphone ₹799/-",
        "zbh": 1.5, "rom": 1.5, "rm": 2.0, "sm": 6.0, "associate": 12.0, "total": 23.0,
        "sp": 799.0, "min_sp": 650.0, "max_sp": 899.0,
    },
    {
        "category": "Headphone",
        "model": "Headphone ₹999/-",
        "zbh": 2.0, "rom": 2.0, "rm": 3.0, "sm": 8.0, "associate": 15.0, "total": 30.0,
        "sp": 999.0, "min_sp": 900.0, "max_sp": 1200.0,
    },
    # Neck Band
    {
        "category": "Neck Band",
        "model": "Neck Band ₹399/-",
        "zbh": 0.75, "rom": 0.75, "rm": 1.0, "sm": 3.0, "associate": 6.0, "total": 11.5,
        "sp": 399.0, "min_sp": 300.0, "max_sp": 449.0,
    },
    {
        "category": "Neck Band",
        "model": "Neck Band ₹499/-",
        "zbh": 1.0, "rom": 1.0, "rm": 1.0, "sm": 4.0, "associate": 8.0, "total": 15.0,
        "sp": 499.0, "min_sp": 450.0, "max_sp": 600.0,
    },
    # Power Bank
    {
        "category": "Power Bank",
        "model": "Power Bank ₹799/-",
        "zbh": 2.0, "rom": 2.0, "rm": 2.0, "sm": 6.0, "associate": 12.0, "total": 24.0,
        "sp": 799.0, "min_sp": 650.0, "max_sp": 999.0,
    },
    {
        "category": "Power Bank",
        "model": "Power Bank ₹1199/-",
        "zbh": 3.0, "rom": 3.0, "rm": 3.0, "sm": 8.0, "associate": 19.0, "total": 36.0,
        "sp": 1199.0, "min_sp": 1000.0, "max_sp": 1500.0,
    },
    # Smart Watch
    {
        "category": "Smart Watch",
        "model": "Smart Watch ₹699/-",
        "zbh": 1.0, "rom": 1.0, "rm": 2.0, "sm": 5.0, "associate": 10.0, "total": 19.0,
        "sp": 699.0, "min_sp": 600.0, "max_sp": 849.0,
    },
    {
        "category": "Smart Watch",
        "model": "Smart Watch ₹999/-",
        "zbh": 2.0, "rom": 2.0, "rm": 3.0, "sm": 8.0, "associate": 15.0, "total": 30.0,
        "sp": 999.0, "min_sp": 850.0, "max_sp": 1099.0,
    },
    {
        "category": "Smart Watch",
        "model": "Smart Watch ₹1149/-",
        "zbh": 2.5, "rom": 2.5, "rm": 3.0, "sm": 8.0, "associate": 19.0, "total": 35.0,
        "sp": 1149.0, "min_sp": 1100.0, "max_sp": 1174.0,
    },
    {
        "category": "Smart Watch",
        "model": "Smart Watch ₹1199/-",
        "zbh": 3.0, "rom": 3.0, "rm": 3.0, "sm": 8.0, "associate": 19.0, "total": 36.0,
        "sp": 1199.0, "min_sp": 1175.0, "max_sp": 1349.0,
    },
    {
        "category": "Smart Watch",
        "model": "Smart Watch ₹1499/-",
        "zbh": 3.0, "rom": 3.0, "rm": 5.0, "sm": 13.0, "associate": 21.0, "total": 45.0,
        "sp": 1499.0, "min_sp": 1350.0, "max_sp": 1999.0,
    },
    # Speakers
    {
        "category": "Speakers",
        "model": "Speakers ₹399/-",
        "zbh": 1.0, "rom": 1.0, "rm": 2.0, "sm": 2.0, "associate": 5.0, "total": 12.0,
        "sp": 399.0, "min_sp": 300.0, "max_sp": 449.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹499/-& 549/-& 599/-",
        "zbh": 1.0, "rom": 1.0, "rm": 2.0, "sm": 4.0, "associate": 8.0, "total": 16.0,
        "sp": 549.0, "min_sp": 450.0, "max_sp": 624.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹649/-",
        "zbh": 1.0, "rom": 1.0, "rm": 2.0, "sm": 5.0, "associate": 10.0, "total": 19.0,
        "sp": 649.0, "min_sp": 625.0, "max_sp": 674.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹699/-",
        "zbh": 1.0, "rom": 1.0, "rm": 2.0, "sm": 5.0, "associate": 11.0, "total": 20.0,
        "sp": 699.0, "min_sp": 675.0, "max_sp": 749.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹799/-",
        "zbh": 2.0, "rom": 2.0, "rm": 2.0, "sm": 6.0, "associate": 12.0, "total": 24.0,
        "sp": 799.0, "min_sp": 750.0, "max_sp": 824.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹899/-",
        "zbh": 2.0, "rom": 2.0, "rm": 2.0, "sm": 6.0, "associate": 13.0, "total": 25.0,
        "sp": 849.0, "min_sp": 825.0, "max_sp": 949.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹999/-",
        "zbh": 2.0, "rom": 2.0, "rm": 3.0, "sm": 8.0, "associate": 15.0, "total": 30.0,
        "sp": 999.0, "min_sp": 950.0, "max_sp": 1049.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹1099/-",
        "zbh": 2.0, "rom": 2.0, "rm": 3.0, "sm": 8.0, "associate": 16.0, "total": 31.0,
        "sp": 1099.0, "min_sp": 1050.0, "max_sp": 1149.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹1199/-",
        "zbh": 3.0, "rom": 3.0, "rm": 3.0, "sm": 8.0, "associate": 19.0, "total": 36.0,
        "sp": 1199.0, "min_sp": 1150.0, "max_sp": 1749.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹2299/-",
        "zbh": 4.0, "rom": 4.0, "rm": 7.0, "sm": 15.0, "associate": 40.0, "total": 70.0,
        "sp": 2299.0, "min_sp": 1750.0, "max_sp": 2399.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹2499/-& 2799/-",
        "zbh": 5.0, "rom": 5.0, "rm": 7.0, "sm": 20.0, "associate": 42.0, "total": 79.0,
        "sp": 2499.0, "min_sp": 2400.0, "max_sp": 2849.0,
    },
    {
        "category": "Speakers",
        "model": "Speakers ₹2899/-",
        "zbh": 5.5, "rom": 5.5, "rm": 8.0, "sm": 22.0, "associate": 46.0, "total": 87.0,
        "sp": 2899.0, "min_sp": 2850.0, "max_sp": 99999.0,
    },
    # Strap
    {
        "category": "Strap",
        "model": "Strap ₹99/-",
        "zbh": 0.0, "rom": 0.0, "rm": 0.0, "sm": 1.0, "associate": 2.0, "total": 3.0,
        "sp": 99.0, "min_sp": 70.0, "max_sp": 120.0,
    },
    # TWS/Pod
    {
        "category": "TWS/Pod",
        "model": "TWS/Pod ₹499/-",
        "zbh": 1.0, "rom": 1.0, "rm": 1.0, "sm": 4.0, "associate": 8.0, "total": 15.0,
        "sp": 499.0, "min_sp": 400.0, "max_sp": 599.0,
    },
    {
        "category": "TWS/Pod",
        "model": "TWS/Pod ₹699/-",
        "zbh": 1.0, "rom": 1.0, "rm": 2.0, "sm": 5.0, "associate": 11.0, "total": 20.0,
        "sp": 699.0, "min_sp": 600.0, "max_sp": 749.0,
    },
    {
        "category": "TWS/Pod",
        "model": "TWS/Pod ₹799/-",
        "zbh": 2.0, "rom": 2.0, "rm": 2.0, "sm": 6.0, "associate": 12.0, "total": 24.0,
        "sp": 799.0, "min_sp": 750.0, "max_sp": 899.0,
    },
    {
        "category": "TWS/Pod",
        "model": "TWS/Pod ₹999/-",
        "zbh": 2.0, "rom": 2.0, "rm": 3.0, "sm": 8.0, "associate": 15.0, "total": 30.0,
        "sp": 999.0, "min_sp": 900.0, "max_sp": 99999.0,
    },
    # Wired Earphone
    {
        "category": "Wired Earphone",
        "model": "Wired Earphone ₹129/-",
        "zbh": 0.0, "rom": 0.0, "rm": 0.0, "sm": 1.0, "associate": 2.0, "total": 3.0,
        "sp": 99.0, "min_sp": 70.0, "max_sp": 200.0,
    },
]


# ==============================================================================
# DATABASE SCHEMA SETUP
# ==============================================================================

CREATE_SNAPUP_RATES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS snapup_rates_config (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    category        VARCHAR(100) NOT NULL,
    model           VARCHAR(255) NOT NULL,
    zbh_rate        DECIMAL(10,2) DEFAULT 0.00,
    rom_rate        DECIMAL(10,2) DEFAULT 0.00,
    rm_rate         DECIMAL(10,2) DEFAULT 0.00,
    sm_rate         DECIMAL(10,2) DEFAULT 0.00,
    associate_rate  DECIMAL(10,2) DEFAULT 0.00,
    total_rate      DECIMAL(10,2) DEFAULT 0.00,
    sp              DECIMAL(10,2) DEFAULT 0.00,
    min_sp          DECIMAL(10,2) DEFAULT 0.00,
    max_sp          DECIMAL(10,2) DEFAULT 0.00,
    combo_item1     VARCHAR(100) DEFAULT NULL,
    combo_item2     VARCHAR(100) DEFAULT NULL,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_snapup_rate_cat (category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
"""

CREATE_SNAPUP_RESULTS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS snapup_calculated_results (
    id                BIGINT AUTO_INCREMENT PRIMARY KEY,
    month_name        VARCHAR(50)   NOT NULL,
    scheme            VARCHAR(50)   DEFAULT 'SnapUp',
    store_name        VARCHAR(255)  DEFAULT NULL,
    zone              VARCHAR(150)  DEFAULT NULL,
    region            VARCHAR(150)  DEFAULT NULL,
    site_code         VARCHAR(100)  DEFAULT NULL,
    employee_code     VARCHAR(50)   NOT NULL,
    employee_name     VARCHAR(255)  DEFAULT NULL,
    designation       VARCHAR(150)  DEFAULT NULL,
    role_group        VARCHAR(50)   DEFAULT NULL,
    date_of_joining   VARCHAR(50)   DEFAULT NULL,
    date_of_leaving   VARCHAR(50)   DEFAULT NULL,
    target            DECIMAL(15,2) DEFAULT 0.00,
    sale              DECIMAL(15,2) DEFAULT 0.00,
    individual_sale   DECIMAL(15,2) DEFAULT 0.00,
    ach_pct           DECIMAL(10,2) DEFAULT 0.00,
    zbh_amount        DECIMAL(15,2) DEFAULT 0.00,
    rom_amount        DECIMAL(15,2) DEFAULT 0.00,
    rm_amount         DECIMAL(15,2) DEFAULT 0.00,
    sm_amount         DECIMAL(15,2) DEFAULT 0.00,
    associate_amount  DECIMAL(15,2) DEFAULT 0.00,
    eligible_amount   DECIMAL(15,2) DEFAULT 0.00,
    payable_amount    DECIMAL(15,2) DEFAULT 0.00,
    eligible_status   VARCHAR(50)   DEFAULT NULL,
    remarks           TEXT          DEFAULT NULL,
    created_at        TIMESTAMP     DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_snapup_res_month (month_name),
    INDEX idx_snapup_res_emp   (employee_code),
    INDEX idx_snapup_res_site  (site_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
"""


def _get_connection():
    return mysql.connector.connect(**DB_CONFIG)


def init_snapup_tables(conn=None) -> None:
    """Ensure snapup_rates_config and snapup_calculated_results tables exist."""
    close_conn = False
    if conn is None:
        conn = _get_connection()
        close_conn = True
    try:
        cur = conn.cursor()
        cur.execute(CREATE_SNAPUP_RATES_TABLE_SQL)
        cur.execute(CREATE_SNAPUP_RESULTS_TABLE_SQL)

        # Ensure role_group exists in snapup_calculated_results
        try:
            cur.execute("SELECT role_group FROM snapup_calculated_results LIMIT 1")
            cur.fetchone()
        except Exception:
            try:
                cur.execute("ALTER TABLE snapup_calculated_results ADD COLUMN role_group VARCHAR(50) DEFAULT NULL AFTER designation")
                conn.commit()
            except Exception:
                pass

        cur.execute("SELECT COUNT(*) FROM snapup_rates_config")
        count = cur.fetchone()[0]
        if count == 0:
            insert_sql = """
                INSERT INTO snapup_rates_config
                (category, model, zbh_rate, rom_rate, rm_rate, sm_rate, associate_rate, total_rate, sp, min_sp, max_sp, combo_item1, combo_item2)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            rows = []
            for r in DEFAULT_SNAPUP_RATES:
                pair = r.get("combo_pair")
                c1 = pair[0] if pair else None
                c2 = pair[1] if pair else None
                rows.append((
                    r["category"], r["model"],
                    r["zbh"], r["rom"], r["rm"], r["sm"], r["associate"], r["total"],
                    r["sp"], r["min_sp"], r["max_sp"], c1, c2
                ))
            cur.executemany(insert_sql, rows)
            conn.commit()

        cur.close()
    finally:
        if close_conn:
            conn.close()


def load_snapup_rates(conn=None) -> list[dict[str, Any]]:
    """Load SnapUp rates from DB or fallback to defaults."""
    init_snapup_tables(conn)
    close_conn = False
    if conn is None:
        conn = _get_connection()
        close_conn = True
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM snapup_rates_config ORDER BY category, sp")
        rows = cur.fetchall()
        cur.close()
        if rows:
            rates = []
            for row in rows:
                pair = None
                if row.get("combo_item1") and row.get("combo_item2"):
                    pair = (row["combo_item1"], row["combo_item2"])
                rates.append({
                    "category": row["category"],
                    "model": row["model"],
                    "zbh": float(row["zbh_rate"]),
                    "rom": float(row["rom_rate"]),
                    "rm": float(row["rm_rate"]),
                    "sm": float(row["sm_rate"]),
                    "associate": float(row["associate_rate"]),
                    "total": float(row["total_rate"]),
                    "sp": float(row["sp"]),
                    "min_sp": float(row["min_sp"]),
                    "max_sp": float(row["max_sp"]),
                    "combo_pair": pair,
                })
            return rates
        return DEFAULT_SNAPUP_RATES
    except Exception:
        return DEFAULT_SNAPUP_RATES
    finally:
        if close_conn:
            conn.close()


# ==============================================================================
# CATEGORY NORMALIZATION
# ==============================================================================

CATEGORY_SYNONYMS: dict[str, str] = {
    "CHARGER": "Charger",
    "CHARGERS": "Charger",
    "ADAPTER": "Charger",
    "DATA CABLE": "Data Cable",
    "DATA CABLES": "Data Cable",
    "CABLE": "Data Cable",
    "CHARGING CORD": "Data Cable",
    "CORD": "Data Cable",
    "HEADPHONE": "Headphone",
    "HEADPHONES": "Headphone",
    "EARPHONE": "Wired Earphone",
    "EARPHONES": "Wired Earphone",
    "WIRED EARPHONE": "Wired Earphone",
    "WIRED EARPHONES": "Wired Earphone",
    "NECK BAND": "Neck Band",
    "NECKBAND": "Neck Band",
    "NECK BANDS": "Neck Band",
    "POWER BANK": "Power Bank",
    "POWERBANK": "Power Bank",
    "POWER BANKS": "Power Bank",
    "SMART WATCH": "Smart Watch",
    "SMARTWATCH": "Smart Watch",
    "SMART WATCHES": "Smart Watch",
    "WATCH": "Smart Watch",
    "WATCHES": "Smart Watch",
    "SPEAKER": "Speakers",
    "SPEAKERS": "Speakers",
    "STRAP": "Strap",
    "STRAPS": "Strap",
    "TWS": "TWS/Pod",
    "POD": "TWS/Pod",
    "PODS": "TWS/Pod",
    "TWS/POD": "TWS/Pod",
    "TWS / POD": "TWS/Pod",
    "EARBUDS": "TWS/Pod",
    "AIRPOD": "TWS/Pod",
    "COMBO": "Combo",
}


def normalize_category(raw_val: Any) -> str:
    """Normalize department/category string to canonical rate categories."""
    if raw_val is None or pd.isna(raw_val):
        return ""
    text = str(raw_val).strip().upper()
    text = re.sub(r"[^A-Z0-9/ ]+", " ", text).strip()
    if text in CATEGORY_SYNONYMS:
        return CATEGORY_SYNONYMS[text]
    for syn, canonical in CATEGORY_SYNONYMS.items():
        if syn in text:
            return canonical
    return str(raw_val).strip()


def find_rate_for_item(category: str, rsp: float, rates: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Find rate for a single (non-combo) item based on Category and RSP."""
    cat_rates = [r for r in rates if r["category"].lower() == category.lower()]
    if not cat_rates:
        return None
    for r in cat_rates:
        if r["min_sp"] <= rsp <= r["max_sp"]:
            return r
    return min(cat_rates, key=lambda r: abs(r["sp"] - rsp))


# ==============================================================================
# CALCULATION PIPELINE
# ==============================================================================

def calculate_snapup_incentives(
    month_name: str,
    rates: list[dict[str, Any]] | None = None,
) -> pd.DataFrame:
    """
    Run complete SnapUp Incentive Calculation for a given month.

    Matching & Calculation Rules:
      1. Incentive Amount is applicable as per Model in snapup_rates_config (Single items & Combos).
      2. Store Sale Calculation:
         - From online/offline column, only OFFLINE sales are counted.
         - Check Salesperson no column, take employee code, and calculate each employee's total sale.
         - Count / sum the total sales of those employees who belong to the same store -> this gives the total sale of the store!
         - Store Target is matched against this store overall sale (sum of employee sales belonging to the store).
         - If store achieves target (store_sale >= store_target or store_target <= 0),
           employees of this store are eligible; otherwise NOT eligible (payable = ₹0).
      3. Store Name Resolution:
         - Taken cleanly from HRIS or Store Master so it is NEVER shown as NaN.
      4. Salesperson matching to HRIS & Store Master:
         - Clean employee code (digits only).
         - Inactive/Exited employees in HRIS are initially rejected / omitted.
         - Priority designation overwrite if matched in Store Master:
             * SM Code  -> 'SM'
             * ASM Code -> 'ASM'
             * RM Code  -> 'RM'
             * ROM Code -> 'ROM'
             * ZBH Code -> 'ZBH'
         - If not in Store Master: check HRIS designation:
             * CSA/FM group -> 'CSA/FM' (eligible associate)
             * Other -> 'Other' (Not eligible)
      5. Store Managers (SM) & Assistant Store Managers (ASM):
         - Added for each store from Store Master, subject to store target qualification and active HRIS.
         - Sale = store total employee sale.
      6. Regional Managers (RM):
         - Region offline sale = sum of store/employee sales in that region.
         - Qualified if region sale >= region target (or region target <= 0).
      7. Regional Operations Managers (ROM):
         - STRICTLY counted only for stores where rom_code is assigned in Store Master.
         - Aggregates offline employee sales and targets for assigned stores only.
      8. Zonal Business Heads (ZBH):
         - Zone offline sale = sum of store/employee sales in that zone.
      9. Group/Designation column is included right after Designation (SM, ASM, RM, ROM, ZBH, CSA/FM, Other).
    """
    if rates is None:
        rates = load_snapup_rates()

    combo_rates = [r for r in rates if r["category"] == "Combo"]
    single_rates = [r for r in rates if r["category"] != "Combo"]

    conn = _get_connection()
    try:
        sales_query = """
            SELECT
                month_name,
                source_short_name,
                bill_no,
                salesperson_no,
                salesperson,
                department,
                article_name,
                qty,
                amount,
                rsp,
                online_offline,
                store_target
            FROM snapup_sales
            WHERE month_name = %s
              AND UPPER(TRIM(online_offline)) = 'OFFLINE'
        """
        sales_df = pd.read_sql(sales_query, conn, params=(month_name,))
        sm_df = pd.read_sql("SELECT * FROM one_click_store_master", conn)
        hris_df = pd.read_sql("SELECT * FROM one_click_hris_ecom", conn)
    finally:
        conn.close()

    if sales_df.empty:
        return pd.DataFrame()

    # -------------------------------------------------------------------------
    # 1. Fast Vector / Array Rate Matching
    # -------------------------------------------------------------------------
    sales_df["qty"] = pd.to_numeric(sales_df["qty"], errors="coerce").fillna(0.0)
    sales_df["amount"] = pd.to_numeric(sales_df["amount"], errors="coerce").fillna(0.0)
    sales_df["rsp"] = pd.to_numeric(sales_df["rsp"], errors="coerce").fillna(0.0)
    sales_df["store_target"] = pd.to_numeric(sales_df["store_target"], errors="coerce").fillna(0.0)
    sales_df["norm_cat"] = sales_df["department"].apply(normalize_category)
    sales_df["store_code"] = sales_df["source_short_name"].astype(str).str.strip()
    sales_df["emp_code"] = sales_df["salesperson_no"].apply(clean_employee_code)

    n_rows = len(sales_df)
    zbh_rates = [0.0] * n_rows
    rom_rates = [0.0] * n_rows
    rm_rates = [0.0] * n_rows
    sm_rates = [0.0] * n_rows
    assoc_rates = [0.0] * n_rows
    matched_models = [""] * n_rows

    bill_indices: dict[str, list[int]] = {}
    bill_vals = sales_df["bill_no"].tolist()
    for idx, b in enumerate(bill_vals):
        if b not in bill_indices:
            bill_indices[b] = []
        bill_indices[b].append(idx)

    cats = sales_df["norm_cat"].tolist()
    rsps = sales_df["rsp"].tolist()
    amounts = sales_df["amount"].tolist()
    matched_set: set[int] = set()

    # Match combo bills (bills with >= 2 items)
    if combo_rates:
        for b, idx_list in bill_indices.items():
            if len(idx_list) < 2:
                continue
            for cr in combo_rates:
                p1, p2 = cr["combo_pair"]
                idx1 = None
                idx2 = None
                for i in idx_list:
                    if i in matched_set:
                        continue
                    c = cats[i]
                    if idx1 is None and c == p1:
                        idx1 = i
                    elif idx2 is None and c == p2:
                        idx2 = i
                if idx1 is not None and idx2 is not None:
                    tot_amt = amounts[idx1] + amounts[idx2]
                    if cr["min_sp"] <= tot_amt <= cr["max_sp"] or abs(tot_amt - cr["sp"]) <= 100:
                        matched_set.add(idx1)
                        matched_set.add(idx2)
                        zbh_rates[idx1] = cr["zbh"]
                        rom_rates[idx1] = cr["rom"]
                        rm_rates[idx1] = cr["rm"]
                        sm_rates[idx1] = cr["sm"]
                        assoc_rates[idx1] = cr["associate"]
                        matched_models[idx1] = cr["model"]
                        matched_models[idx2] = f"Part of {cr['model']}"
                        break

    # Match single items
    for i in range(n_rows):
        if i in matched_set:
            continue
        r = find_rate_for_item(cats[i], rsps[i], single_rates)
        if r:
            zbh_rates[i] = r["zbh"]
            rom_rates[i] = r["rom"]
            rm_rates[i] = r["rm"]
            sm_rates[i] = r["sm"]
            assoc_rates[i] = r["associate"]
            matched_models[i] = r["model"]

    sales_df["zbh_rate"] = zbh_rates
    sales_df["rom_rate"] = rom_rates
    sales_df["rm_rate"] = rm_rates
    sales_df["sm_rate"] = sm_rates
    sales_df["associate_rate"] = assoc_rates
    sales_df["matched_model"] = matched_models

    sales_df["associate_inc"] = sales_df["qty"] * sales_df["associate_rate"]
    sales_df["sm_inc"] = sales_df["qty"] * sales_df["sm_rate"]
    sales_df["rm_inc"] = sales_df["qty"] * sales_df["rm_rate"]
    sales_df["rom_inc"] = sales_df["qty"] * sales_df["rom_rate"]
    sales_df["zbh_inc"] = sales_df["qty"] * sales_df["zbh_rate"]

    # -------------------------------------------------------------------------
    # 2. Build HRIS & Store Master Maps
    # -------------------------------------------------------------------------
    hris_df["clean_code"] = hris_df["employee_code"].apply(clean_employee_code)
    hris_lookup = hris_df[hris_df["clean_code"].notna()].set_index("clean_code").to_dict(orient="index")
    hris_emp_store = {k: _clean_str(v.get("store")) for k, v in hris_lookup.items()}

    def norm_s(s: Any) -> str:
        if not s or pd.isna(s):
            return ""
        return re.sub(r"[^A-Z0-9]+", "", str(s).upper().strip())

    sm_lookup: dict[str, dict[str, Any]] = {}
    for _, r in sm_df.iterrows():
        r_dict = r.to_dict()
        sc = norm_s(r.get("site_code"))
        if sc:
            sm_lookup[sc] = r_dict
        sn = norm_s(r.get("store_name"))
        if sn:
            sm_lookup[sn] = r_dict
        sm_c = clean_employee_code(r.get("sm_code"))
        if sm_c in hris_emp_store and hris_emp_store[sm_c]:
            sm_lookup[norm_s(hris_emp_store[sm_c])] = r_dict
        asm_c = clean_employee_code(r.get("asm_code"))
        if asm_c in hris_emp_store and hris_emp_store[asm_c]:
            sm_lookup[norm_s(hris_emp_store[asm_c])] = r_dict

    # Map each store in sales_df to Store Master hierarchy
    store_to_sm: dict[str, dict[str, Any]] = {}
    distinct_stores = sales_df["store_code"].unique()
    for st in distinct_stores:
        nst = norm_s(st)
        if nst in sm_lookup:
            store_to_sm[st] = sm_lookup[nst]
        else:
            emps = sales_df[sales_df["store_code"] == st]["emp_code"].dropna()
            found = None
            for ec in emps:
                h_st = hris_emp_store.get(ec)
                if h_st and norm_s(h_st) in sm_lookup:
                    found = sm_lookup[norm_s(h_st)]
                    break
            if found:
                store_to_sm[st] = found
            else:
                words = [w for w in re.split(r"[^A-Z0-9]+", str(st).upper()) if len(w) >= 4 and w not in ("ROAD", "NEAR", "VMART", "MART")]
                for w in words:
                    for k, val in sm_lookup.items():
                        if w in k:
                            store_to_sm[st] = val
                            break
                    if st in store_to_sm:
                        break

    def get_store_meta(st_c: str, emp_c: str | None = None) -> dict[str, Any]:
        """
        Extract clean store hierarchy metadata.
        Resolves store_name from Store Master or HRIS, guaranteeing it is NEVER 'nan'.
        """
        sm_meta = store_to_sm.get(st_c, {})
        sm_code = clean_employee_code(sm_meta.get("sm_code"))
        asm_code = clean_employee_code(sm_meta.get("asm_code"))

        # 1. Resolve clean store name:
        resolved_name = _clean_str(sm_meta.get("store_name"))
        if not resolved_name:
            # Try HRIS via SM code
            resolved_name = hris_emp_store.get(sm_code, "")
        if not resolved_name:
            # Try HRIS via ASM code
            resolved_name = hris_emp_store.get(asm_code, "")
        if not resolved_name and emp_c:
            # Try HRIS via employee code
            resolved_name = hris_emp_store.get(emp_c, "")
        if not resolved_name:
            # Fallback to source store code from sales file
            resolved_name = _clean_str(st_c)

        # 2. Resolve clean site code:
        resolved_site = _clean_str(sm_meta.get("site_code"))
        if not resolved_site:
            resolved_site = _clean_str(st_c)

        return {
            "site_code": resolved_site,
            "store_name": resolved_name,
            "region": _clean_str(sm_meta.get("region")),
            "zone": _clean_str(sm_meta.get("zone")),
            "sm_code": sm_code,
            "sm_name": _clean_str(sm_meta.get("sm_name")),
            "asm_code": asm_code,
            "asm_name": _clean_str(sm_meta.get("asm_name")),
            "rm_code": clean_employee_code(sm_meta.get("rm_code")),
            "rm_name": _clean_str(sm_meta.get("rm_name")),
            "rom_code": clean_employee_code(sm_meta.get("rom_code")),
            "rom_name": _clean_str(sm_meta.get("rom")),
            "zbh_code": clean_employee_code(sm_meta.get("zbh_code")),
            "zbh_name": _clean_str(sm_meta.get("zbh_name")),
        }

    # Store Master employee role map (priority overwrite)
    store_master_emp_map: dict[str, dict[str, Any]] = {}
    for _, row in sm_df.iterrows():
        st_code = _clean_str(row.get("site_code"))
        st_name = _clean_str(row.get("store_name"))
        st_reg = _clean_str(row.get("region"))
        st_zone = _clean_str(row.get("zone"))
        sm_c = clean_employee_code(row.get("sm_code"))
        asm_c = clean_employee_code(row.get("asm_code"))

        if not st_name:
            st_name = hris_emp_store.get(sm_c) or hris_emp_store.get(asm_c) or ""

        # 1. SM
        if sm_c and sm_c not in store_master_emp_map:
            store_master_emp_map[sm_c] = {
                "role": "SM", "designation": "SM", "name": _clean_str(row.get("sm_name")),
                "site_code": st_code, "store_name": st_name, "region": st_reg, "zone": st_zone
            }
        # 2. ASM
        if asm_c and asm_c not in store_master_emp_map:
            store_master_emp_map[asm_c] = {
                "role": "ASM", "designation": "ASM", "name": _clean_str(row.get("asm_name")),
                "site_code": st_code, "store_name": st_name, "region": st_reg, "zone": st_zone
            }
        # 3. RM
        rm_c = clean_employee_code(row.get("rm_code"))
        if rm_c and rm_c not in store_master_emp_map:
            store_master_emp_map[rm_c] = {
                "role": "RM", "designation": "RM", "name": _clean_str(row.get("rm_name")),
                "site_code": st_code, "store_name": st_name, "region": st_reg, "zone": st_zone
            }
        # 4. ROM
        rom_c = clean_employee_code(row.get("rom_code"))
        if rom_c and rom_c not in store_master_emp_map:
            store_master_emp_map[rom_c] = {
                "role": "ROM", "designation": "ROM", "name": _clean_str(row.get("rom")),
                "site_code": st_code, "store_name": st_name, "region": st_reg, "zone": st_zone
            }
        # 5. ZBH
        zbh_c = clean_employee_code(row.get("zbh_code"))
        if zbh_c and zbh_c not in store_master_emp_map:
            store_master_emp_map[zbh_c] = {
                "role": "ZBH", "designation": "ZBH", "name": _clean_str(row.get("zbh_name")),
                "site_code": st_code, "store_name": st_name, "region": st_reg, "zone": st_zone
            }

    # -------------------------------------------------------------------------
    # 3. Employee-Level Aggregation & Store Sale Calculation
    # User requirement:
    # "for the sale of the store we have to check Salesperson no column we have to take employee code
    # and than their total sale than we count the total sales of those employee belongs to the same store
    # and this we get the total sale fo th store, same with theupper heirachy as described before"
    # -------------------------------------------------------------------------
    store_target_map = sales_df.groupby("store_code")["store_target"].max().to_dict()

    # Filter sales to rows that have a valid salesperson code
    valid_sales = sales_df[sales_df["emp_code"].notna() & (sales_df["emp_code"] != "")].copy()

    # Aggregate individual sales and role incentives per employee per store
    assoc_grp = valid_sales.groupby(["store_code", "emp_code"]).agg(
        emp_name=("salesperson", "first"),
        individual_sale=("qty", "sum"),
        total_assoc_inc=("associate_inc", "sum"),
        total_sm_inc=("sm_inc", "sum"),
        total_rm_inc=("rm_inc", "sum"),
        total_rom_inc=("rom_inc", "sum"),
        total_zbh_inc=("zbh_inc", "sum"),
    ).reset_index()

    # Sum employee total sales belonging to the same store to get the store total sale:
    store_summary = assoc_grp.groupby("store_code").agg(
        store_sale=("individual_sale", "sum"),
        total_sm_inc=("total_sm_inc", "sum"),
        total_rm_inc=("total_rm_inc", "sum"),
        total_rom_inc=("total_rom_inc", "sum"),
        total_zbh_inc=("total_zbh_inc", "sum"),
    ).reset_index()

    # Add any store from sales_df that might have had 0 employee sales
    all_sales_stores = set(sales_df["store_code"].unique())
    existing_summary_stores = set(store_summary["store_code"].unique())
    missing_stores = all_sales_stores - existing_summary_stores
    if missing_stores:
        missing_rows = pd.DataFrame([{
            "store_code": st,
            "store_sale": 0.0,
            "total_sm_inc": 0.0,
            "total_rm_inc": 0.0,
            "total_rom_inc": 0.0,
            "total_zbh_inc": 0.0,
        } for st in missing_stores])
        store_summary = pd.concat([store_summary, missing_rows], ignore_index=True)

    store_summary["store_target"] = store_summary["store_code"].map(store_target_map).fillna(0.0)
    store_summary["ach_pct"] = np.where(
        store_summary["store_target"] > 0,
        (store_summary["store_sale"] / store_summary["store_target"]) * 100.0,
        100.0
    )
    store_summary["is_qualified"] = (
        (store_summary["store_target"] <= 0) |
        (store_summary["store_sale"] >= store_summary["store_target"])
    )
    store_qual_map = store_summary.set_index("store_code").to_dict(orient="index")

    results: list[dict[str, Any]] = []
    processed_emp_codes: set[str] = set()

    # -------------------------------------------------------------------------
    # 4. Process Salespersons (salesperson_no)
    # -------------------------------------------------------------------------
    for _, row in assoc_grp.iterrows():
        st_code = str(row["store_code"]).strip()
        emp_c = str(row["emp_code"]).strip()
        if not emp_c:
            continue

        hris_entry = hris_lookup.get(emp_c)
        in_sm = emp_c in store_master_emp_map

        # Reject/skip employees not found in HRIS and not in Store Master
        if not hris_entry and not in_sm:
            continue

        emp_status = _clean_str(hris_entry.get("employment_status") if hris_entry else "")
        # Initial rejection: omit exited employees in HRIS
        if hris_entry and not is_active_status(emp_status):
            continue

        q_info = store_qual_map.get(st_code, {"store_sale": 0.0, "store_target": 0.0, "ach_pct": 0.0, "is_qualified": False})
        s_meta = get_store_meta(st_code, emp_c)
        target_qty = float(q_info["store_target"])
        store_sold_qty = float(q_info["store_sale"])
        ach = round(float(q_info["ach_pct"]), 2)
        is_qual = q_info["is_qualified"]

        emp_name = _clean_str(hris_entry.get("employee_name") if hris_entry else "") or _clean_str(row["emp_name"])
        hris_desig = _clean_str(hris_entry.get("designation_name") if hris_entry else "")
        doj = _clean_str(hris_entry.get("joining_date") if hris_entry else "")
        dol = emp_status

        zbh_amt = 0.0
        rom_amt = 0.0
        rm_amt = 0.0
        sm_amt = 0.0
        assoc_amt = 0.0

        if in_sm:
            sm_rec = store_master_emp_map[emp_c]
            role_group = sm_rec["role"]
            final_desig = role_group

            if role_group in ("SM", "ASM"):
                sm_amt = round(float(row["total_sm_inc"]), 2)
                eligible_amt = sm_amt
            elif role_group == "RM":
                rm_amt = round(float(row["total_rm_inc"]), 2)
                eligible_amt = rm_amt
            elif role_group == "ROM":
                rom_amt = round(float(row["total_rom_inc"]), 2)
                eligible_amt = rom_amt
            elif role_group == "ZBH":
                zbh_amt = round(float(row["total_zbh_inc"]), 2)
                eligible_amt = zbh_amt
            else:
                assoc_amt = round(float(row["total_assoc_inc"]), 2)
                eligible_amt = assoc_amt

            if is_qual:
                payable_amt = eligible_amt
                status_str = "Eligible"
                remarks = f"Store Achieved {ach}% ({store_sold_qty:,.0f}/{target_qty:,.0f} units)" if target_qty > 0 else "Target not set / Qualified"
            else:
                payable_amt = 0.0
                status_str = "Not Eligible"
                remarks = f"Store Achieved {ach}% ({store_sold_qty:,.0f}/{target_qty:,.0f} units) - Store target not met"

        else:
            desg_group = get_designation_group(hris_desig)
            is_valid_assoc = (desg_group == GROUP_CSA_FM) or any(
                w in hris_desig.upper() for w in ["ASSOCIATE", "CASHIER", "FLOOR MANAGER", "TRAINEE", "CSA", "PRO", "VM"]
            )
            if is_valid_assoc:
                final_desig = hris_desig or "Associate"
                role_group = "CSA/FM"
                assoc_amt = round(float(row["total_assoc_inc"]), 2)
                eligible_amt = assoc_amt

                if is_qual:
                    payable_amt = eligible_amt
                    status_str = "Eligible"
                    remarks = f"Store Achieved {ach}% ({store_sold_qty:,.0f}/{target_qty:,.0f} units)" if target_qty > 0 else "Target not set / Qualified"
                else:
                    payable_amt = 0.0
                    status_str = "Not Eligible"
                    remarks = f"Store Achieved {ach}% ({store_sold_qty:,.0f}/{target_qty:,.0f} units) - Store target not met"
            else:
                final_desig = hris_desig or "Other"
                role_group = "Other"
                assoc_amt = round(float(row["total_assoc_inc"]), 2)
                eligible_amt = assoc_amt
                payable_amt = 0.0
                status_str = "Not Eligible"
                remarks = f"Rejected: Designation '{final_desig}' is not eligible"

        results.append({
            "month_name": month_name,
            "scheme": "SnapUp",
            "store_name": s_meta["store_name"],
            "zone": s_meta["zone"],
            "region": s_meta["region"],
            "site_code": s_meta["site_code"],
            "employee_code": emp_c,
            "employee_name": emp_name,
            "designation": final_desig,
            "role_group": role_group,
            "Group/Designation": role_group,
            "date_of_joining": doj,
            "date_of_leaving": dol,
            "target": target_qty,
            "sale": store_sold_qty,
            "individual_sale": float(row["individual_sale"]),
            "ach_pct": ach,
            "zbh_amount": zbh_amt,
            "rom_amount": rom_amt,
            "rm_amount": rm_amt,
            "sm_amount": sm_amt,
            "associate_amount": assoc_amt,
            "eligible_amount": eligible_amt,
            "payable_amount": payable_amt,
            "eligible_status": status_str,
            "remarks": remarks,
        })
        processed_emp_codes.add(emp_c)

    # -------------------------------------------------------------------------
    # 5. Store Managers (SM) & Assistant Store Managers (ASM)
    # -------------------------------------------------------------------------
    for st_code, q_info in store_qual_map.items():
        s_meta = get_store_meta(st_code)
        target_qty = float(q_info["store_target"])
        store_sold_qty = float(q_info["store_sale"])
        ach = round(float(q_info["ach_pct"]), 2)
        is_qual = q_info["is_qualified"]
        sm_inc = round(float(q_info["total_sm_inc"]), 2)

        # Process SM
        sm_code = s_meta["sm_code"]
        if sm_code and sm_code not in processed_emp_codes:
            h_info = hris_lookup.get(sm_code, {})
            emp_status = _clean_str(h_info.get("employment_status"))
            if not h_info or is_active_status(emp_status):
                emp_n = _clean_str(h_info.get("employee_name")) or s_meta["sm_name"]
                if is_qual:
                    status_str = "Eligible"
                    payable_amt = sm_inc
                    remarks = f"Store Achieved {ach}% ({store_sold_qty:,.0f}/{target_qty:,.0f} units)" if target_qty > 0 else "Target not set / Qualified"
                else:
                    status_str = "Not Eligible"
                    payable_amt = 0.0
                    remarks = f"Store Achieved {ach}% ({store_sold_qty:,.0f}/{target_qty:,.0f} units) - Store target not met"

                results.append({
                    "month_name": month_name, "scheme": "SnapUp", "store_name": s_meta["store_name"],
                    "zone": s_meta["zone"], "region": s_meta["region"], "site_code": s_meta["site_code"],
                    "employee_code": sm_code, "employee_name": emp_n, "designation": "SM", "role_group": "SM",
                    "Group/Designation": "SM",
                    "date_of_joining": _clean_str(h_info.get("joining_date")), "date_of_leaving": emp_status,
                    "target": target_qty, "sale": store_sold_qty, "individual_sale": 0.0, "ach_pct": ach,
                    "zbh_amount": 0.0, "rom_amount": 0.0, "rm_amount": 0.0, "sm_amount": sm_inc, "associate_amount": 0.0,
                    "eligible_amount": sm_inc, "payable_amount": payable_amt, "eligible_status": status_str, "remarks": remarks,
                })
                processed_emp_codes.add(sm_code)

        # Process ASM
        asm_code = s_meta["asm_code"]
        if asm_code and asm_code not in processed_emp_codes:
            h_info = hris_lookup.get(asm_code, {})
            emp_status = _clean_str(h_info.get("employment_status"))
            if not h_info or is_active_status(emp_status):
                emp_n = _clean_str(h_info.get("employee_name")) or s_meta["asm_name"]
                if is_qual:
                    status_str = "Eligible"
                    payable_amt = sm_inc
                    remarks = f"Store Achieved {ach}% ({store_sold_qty:,.0f}/{target_qty:,.0f} units)" if target_qty > 0 else "Target not set / Qualified"
                else:
                    status_str = "Not Eligible"
                    payable_amt = 0.0
                    remarks = f"Store Achieved {ach}% ({store_sold_qty:,.0f}/{target_qty:,.0f} units) - Store target not met"

                results.append({
                    "month_name": month_name, "scheme": "SnapUp", "store_name": s_meta["store_name"],
                    "zone": s_meta["zone"], "region": s_meta["region"], "site_code": s_meta["site_code"],
                    "employee_code": asm_code, "employee_name": emp_n, "designation": "ASM", "role_group": "ASM",
                    "Group/Designation": "ASM",
                    "date_of_joining": _clean_str(h_info.get("joining_date")), "date_of_leaving": emp_status,
                    "target": target_qty, "sale": store_sold_qty, "individual_sale": 0.0, "ach_pct": ach,
                    "zbh_amount": 0.0, "rom_amount": 0.0, "rm_amount": 0.0, "sm_amount": sm_inc, "associate_amount": 0.0,
                    "eligible_amount": sm_inc, "payable_amount": payable_amt, "eligible_status": status_str, "remarks": remarks,
                })
                processed_emp_codes.add(asm_code)

    # -------------------------------------------------------------------------
    # 6. Regional Managers (RM) from Store Master
    # Aggregated from store/employee sales in that region
    # -------------------------------------------------------------------------
    region_targets: dict[str, dict[str, float]] = {}
    for st_code, q_info in store_qual_map.items():
        reg = get_store_meta(st_code)["region"]
        if reg:
            if reg not in region_targets:
                region_targets[reg] = {"target": 0.0, "sale": 0.0, "rm_inc": 0.0}
            region_targets[reg]["target"] += float(q_info["store_target"])
            region_targets[reg]["sale"] += float(q_info["store_sale"])
            region_targets[reg]["rm_inc"] += float(q_info["total_rm_inc"])

    rm_meta_map: dict[str, dict[str, Any]] = {}
    for _, row in sm_df.iterrows():
        rm_c = clean_employee_code(row.get("rm_code"))
        reg = _clean_str(row.get("region"))
        if rm_c and reg:
            if rm_c not in rm_meta_map:
                rm_meta_map[rm_c] = {
                    "rm_name": _clean_str(row.get("rm_name")),
                    "region": reg,
                    "zone": _clean_str(row.get("zone")),
                }

    for rm_c, r_meta in rm_meta_map.items():
        if rm_c in processed_emp_codes:
            continue
        h_info = hris_lookup.get(rm_c, {})
        emp_status = _clean_str(h_info.get("employment_status"))
        if h_info and not is_active_status(emp_status):
            continue

        reg = r_meta["region"]
        reg_data = region_targets.get(reg, {"target": 0.0, "sale": 0.0, "rm_inc": 0.0})
        reg_tgt = reg_data["target"]
        reg_sale = reg_data["sale"]
        rm_inc = round(reg_data["rm_inc"], 2)
        reg_ach = round((reg_sale / reg_tgt * 100.0) if reg_tgt > 0 else 100.0, 2)
        is_qual = (reg_tgt <= 0) or (reg_sale >= reg_tgt)

        emp_n = _clean_str(h_info.get("employee_name")) or r_meta["rm_name"]
        if is_qual:
            status_str = "Eligible"
            payable_amt = rm_inc
            remarks = f"Region Achieved {reg_ach}% ({reg_sale:,.0f}/{reg_tgt:,.0f} units)" if reg_tgt > 0 else "Target not set / Qualified"
        else:
            status_str = "Not Eligible"
            payable_amt = 0.0
            remarks = f"Region Achieved {reg_ach}% ({reg_sale:,.0f}/{reg_tgt:,.0f} units) - Region target not met"

        results.append({
            "month_name": month_name, "scheme": "SnapUp", "store_name": f"Region {reg}",
            "zone": r_meta["zone"], "region": reg, "site_code": "REGION",
            "employee_code": rm_c, "employee_name": emp_n, "designation": "RM", "role_group": "RM",
            "Group/Designation": "RM",
            "date_of_joining": _clean_str(h_info.get("joining_date")), "date_of_leaving": emp_status,
            "target": reg_tgt, "sale": reg_sale, "individual_sale": 0.0, "ach_pct": reg_ach,
            "zbh_amount": 0.0, "rom_amount": 0.0, "rm_amount": rm_inc, "sm_amount": 0.0, "associate_amount": 0.0,
            "eligible_amount": rm_inc, "payable_amount": payable_amt, "eligible_status": status_str, "remarks": remarks,
        })
        processed_emp_codes.add(rm_c)

    # -------------------------------------------------------------------------
    # 7. Regional Operations Managers (ROM)
    # STRICTLY counted only for stores where rom_code is assigned in Store Master!
    # Aggregated from assigned stores employee sales
    # -------------------------------------------------------------------------
    rom_assigned_stores: dict[str, dict[str, Any]] = {}
    for _, row in sm_df.iterrows():
        rom_c = clean_employee_code(row.get("rom_code"))
        sc = _clean_str(row.get("site_code"))
        if rom_c:
            if rom_c not in rom_assigned_stores:
                rom_assigned_stores[rom_c] = {
                    "rom_name": _clean_str(row.get("rom")),
                    "region": _clean_str(row.get("region")),
                    "zone": _clean_str(row.get("zone")),
                    "site_codes": set(),
                }
            rom_assigned_stores[rom_c]["site_codes"].add(sc)

    for rom_c, r_meta in rom_assigned_stores.items():
        if rom_c in processed_emp_codes:
            continue
        h_info = hris_lookup.get(rom_c, {})
        emp_status = _clean_str(h_info.get("employment_status"))
        if h_info and not is_active_status(emp_status):
            continue

        rom_tgt = 0.0
        rom_sale = 0.0
        rom_inc = 0.0
        st_count = 0

        for st_code, q_info in store_qual_map.items():
            s_meta = get_store_meta(st_code)
            if s_meta["site_code"] in r_meta["site_codes"]:
                rom_tgt += float(q_info["store_target"])
                rom_sale += float(q_info["store_sale"])
                rom_inc += float(q_info["total_rom_inc"])
                st_count += 1

        rom_inc = round(rom_inc, 2)
        rom_ach = round((rom_sale / rom_tgt * 100.0) if rom_tgt > 0 else 100.0, 2)
        is_qual = (rom_tgt <= 0) or (rom_sale >= rom_tgt)

        emp_n = _clean_str(h_info.get("employee_name")) or r_meta["rom_name"]
        if is_qual:
            status_str = "Eligible"
            payable_amt = rom_inc
            remarks = f"Assigned stores ({st_count}) Achieved {rom_ach}% ({rom_sale:,.0f}/{rom_tgt:,.0f} units)" if rom_tgt > 0 else "Target not set / Qualified"
        else:
            status_str = "Not Eligible"
            payable_amt = 0.0
            remarks = f"Assigned stores ({st_count}) Achieved {rom_ach}% ({rom_sale:,.0f}/{rom_tgt:,.0f} units) - Target not met"

        results.append({
            "month_name": month_name, "scheme": "SnapUp", "store_name": f"ROM Assigned Stores ({st_count})",
            "zone": r_meta["zone"], "region": r_meta["region"], "site_code": "ROM_ASSIGNED",
            "employee_code": rom_c, "employee_name": emp_n, "designation": "ROM", "role_group": "ROM",
            "Group/Designation": "ROM",
            "date_of_joining": _clean_str(h_info.get("joining_date")), "date_of_leaving": emp_status,
            "target": rom_tgt, "sale": rom_sale, "individual_sale": 0.0, "ach_pct": rom_ach,
            "zbh_amount": 0.0, "rom_amount": rom_inc, "rm_amount": 0.0, "sm_amount": 0.0, "associate_amount": 0.0,
            "eligible_amount": rom_inc, "payable_amount": payable_amt, "eligible_status": status_str, "remarks": remarks,
        })
        processed_emp_codes.add(rom_c)

    # -------------------------------------------------------------------------
    # 8. Zonal Business Heads (ZBH) from Store Master
    # Aggregated by Zone across all stores/employees in that zone
    # -------------------------------------------------------------------------
    zone_targets: dict[str, dict[str, float]] = {}
    for st_code, q_info in store_qual_map.items():
        zn = get_store_meta(st_code)["zone"]
        if zn:
            if zn not in zone_targets:
                zone_targets[zn] = {"target": 0.0, "sale": 0.0, "zbh_inc": 0.0}
            zone_targets[zn]["target"] += float(q_info["store_target"])
            zone_targets[zn]["sale"] += float(q_info["store_sale"])
            zone_targets[zn]["zbh_inc"] += float(q_info["total_zbh_inc"])

    zbh_meta_map: dict[str, dict[str, Any]] = {}
    for _, row in sm_df.iterrows():
        zbh_c = clean_employee_code(row.get("zbh_code"))
        zn = _clean_str(row.get("zone"))
        if zbh_c and zn:
            if zbh_c not in zbh_meta_map:
                zbh_meta_map[zbh_c] = {
                    "zbh_name": _clean_str(row.get("zbh_name")),
                    "zone": zn,
                }

    for zbh_c, z_meta in zbh_meta_map.items():
        if zbh_c in processed_emp_codes:
            continue
        h_info = hris_lookup.get(zbh_c, {})
        emp_status = _clean_str(h_info.get("employment_status"))
        if h_info and not is_active_status(emp_status):
            continue

        zn = z_meta["zone"]
        zn_data = zone_targets.get(zn, {"target": 0.0, "sale": 0.0, "zbh_inc": 0.0})
        zn_tgt = zn_data["target"]
        zn_sale = zn_data["sale"]
        zbh_inc = round(zn_data["zbh_inc"], 2)
        zn_ach = round((zn_sale / zn_tgt * 100.0) if zn_tgt > 0 else 100.0, 2)
        is_qual = (zn_tgt <= 0) or (zn_sale >= zn_tgt)

        emp_n = _clean_str(h_info.get("employee_name")) or z_meta["zbh_name"]
        if is_qual:
            status_str = "Eligible"
            payable_amt = zbh_inc
            remarks = f"Zone Achieved {zn_ach}% ({zn_sale:,.0f}/{zn_tgt:,.0f} units)" if zn_tgt > 0 else "Target not set / Qualified"
        else:
            status_str = "Not Eligible"
            payable_amt = 0.0
            remarks = f"Zone Achieved {zn_ach}% ({zn_sale:,.0f}/{zn_tgt:,.0f} units) - Zone target not met"

        results.append({
            "month_name": month_name, "scheme": "SnapUp", "store_name": f"Zone {zn}",
            "zone": zn, "region": "", "site_code": "ZONE",
            "employee_code": zbh_c, "employee_name": emp_n, "designation": "ZBH", "role_group": "ZBH",
            "Group/Designation": "ZBH",
            "date_of_joining": _clean_str(h_info.get("joining_date")), "date_of_leaving": emp_status,
            "target": zn_tgt, "sale": zn_sale, "individual_sale": 0.0, "ach_pct": zn_ach,
            "zbh_amount": zbh_inc, "rom_amount": 0.0, "rm_amount": 0.0, "sm_amount": 0.0, "associate_amount": 0.0,
            "eligible_amount": zbh_inc, "payable_amount": payable_amt, "eligible_status": status_str, "remarks": remarks,
        })
        processed_emp_codes.add(zbh_c)

    out_df = pd.DataFrame(results)
    return out_df


def save_snapup_results_to_db(df: pd.DataFrame, month_name: str) -> int:
    """Save calculated SnapUp results into snapup_calculated_results table."""
    if df.empty:
        return 0

    init_snapup_tables()
    conn = _get_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM snapup_calculated_results WHERE month_name = %s", (month_name,))

        cols = [
            "month_name", "scheme", "store_name", "zone", "region", "site_code",
            "employee_code", "employee_name", "designation", "role_group", "date_of_joining",
            "date_of_leaving", "target", "sale", "individual_sale", "ach_pct",
            "zbh_amount", "rom_amount", "rm_amount", "sm_amount", "associate_amount",
            "eligible_amount", "payable_amount", "eligible_status", "remarks"
        ]

        placeholders = ", ".join(["%s"] * len(cols))
        cols_sql = ", ".join([f"`{c}`" for c in cols])
        insert_sql = f"INSERT INTO snapup_calculated_results ({cols_sql}) VALUES ({placeholders})"

        records = []
        for _, row in df[cols].iterrows():
            record = tuple(None if pd.isna(v) else v for v in row)
            records.append(record)

        from one_click_importer import clamp_records_to_table
        records = clamp_records_to_table(cur, records, cols, "snapup_calculated_results")
        cur.executemany(insert_sql, records)
        conn.commit()
        inserted_count = len(records)
        cur.close()
    finally:
        conn.close()

    return inserted_count


def load_snapup_results_from_db(month_name: str) -> pd.DataFrame:
    """Load calculated results from snapup_calculated_results for display/reporting."""
    init_snapup_tables()
    conn = _get_connection()
    try:
        query = """
            SELECT
                month_name AS `Month`,
                scheme AS `Scheme`,
                store_name AS `Store Name`,
                zone AS `Zone`,
                region AS `Region`,
                site_code AS `Site Name`,
                employee_code AS `Emp Code`,
                employee_name AS `Emp Name`,
                designation AS `Designation`,
                role_group AS `Group/Designation`,
                date_of_joining AS `Date Of Joining`,
                date_of_leaving AS `DOL`,
                target AS `Target`,
                sale AS `Sale`,
                individual_sale AS `Individual Sale`,
                ach_pct AS `Ach%`,
                zbh_amount AS `ZBH`,
                rom_amount AS `ROM`,
                rm_amount AS `RM`,
                sm_amount AS `SM`,
                associate_amount AS `Associate`,
                eligible_amount AS `Eligible Amount`,
                payable_amount AS `Payable Amount`,
                eligible_status AS `Eligible/Not Eligible`,
                remarks AS `Remarks`
            FROM snapup_calculated_results
            WHERE month_name = %s
            ORDER BY `Payable Amount` DESC, `Emp Name` ASC
        """
        df = pd.read_sql(query, conn, params=(month_name,))
        return df
    finally:
        conn.close()


_SNAPUP_TABLES_INIT_DONE = False

def load_snapup_summary_kpi_from_db(month_name: str, conn=None) -> dict[str, Any]:
    """Instant lookup of SnapUp KPI metrics (count, total, avg, eligible) directly from DB."""
    global _SNAPUP_TABLES_INIT_DONE
    own_conn = False
    if conn is None:
        conn = _get_connection()
        own_conn = True
    try:
        cur = conn.cursor()
        if not _SNAPUP_TABLES_INIT_DONE:
            try:
                init_snapup_tables(conn)
                _SNAPUP_TABLES_INIT_DONE = True
            except Exception:
                pass
        cur.execute("""
            SELECT 
                COUNT(*),
                COALESCE(SUM(payable_amount), 0.0),
                COALESCE(AVG(CASE WHEN ach_pct > 0 THEN ach_pct ELSE NULL END), 0.0),
                COALESCE(SUM(CASE WHEN eligible_status = 'Eligible' THEN 1 ELSE 0 END), 0)
            FROM `snapup_calculated_results`
            WHERE `month_name` = %s
        """, (month_name,))
        row = cur.fetchone()
        cur.close()
        if row and row[0] > 0:
            return {
                "count": int(row[0]),
                "total": float(row[1]),
                "avg": float(row[2]),
                "eligible": int(row[3]),
            }
        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}
    except Exception:
        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}
    finally:
        if own_conn:
            conn.close()


def build_snapup_excel_bytes(display_df: pd.DataFrame) -> bytes:
    """Build downloadable Excel workbook with red header and autofilter matching 1Click / PRERNA."""
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        display_df.to_excel(writer, sheet_name="SnapUp", index=False)
        ws = writer.book["SnapUp"]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        from openpyxl.styles import PatternFill, Font, Alignment
        header_fill = PatternFill(start_color="B20000", end_color="B20000", fill_type="solid")
        header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        header_align = Alignment(horizontal="center", vertical="center", wrap_text=False)

        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_align

        # Format number and currency cells
        currency_cols = {"ZBH", "ROM", "RM", "SM", "Associate", "Eligible Amount", "Payable Amount"}
        int_cols = {"Target", "Sale", "Individual Sale"}
        pct_cols = {"Ach%"}

        col_names = [c.value for c in ws[1]]
        for col_idx, col_name in enumerate(col_names, start=1):
            if col_name in currency_cols:
                for row_idx in range(2, ws.max_row + 1):
                    cell = ws.cell(row=row_idx, column=col_idx)
                    if cell.value is not None:
                        cell.number_format = '₹#,##0.00'
            elif col_name in int_cols:
                for row_idx in range(2, ws.max_row + 1):
                    cell = ws.cell(row=row_idx, column=col_idx)
                    if cell.value is not None:
                        cell.number_format = '#,##0'
            elif col_name in pct_cols:
                for row_idx in range(2, ws.max_row + 1):
                    cell = ws.cell(row=row_idx, column=col_idx)
                    if cell.value is not None:
                        cell.number_format = '0.00"%"'

        for column_cells in ws.columns:
            col_letter = column_cells[0].column_letter
            max_len = max(len(str(c.value or "")) for c in column_cells)
            ws.column_dimensions[col_letter].width = min(40, max(12, max_len + 3))

    buffer.seek(0)
    return buffer.getvalue()
