"""
1ClickApp Data Importer for Store Wise and EMP App Install files.

Tables managed:
  - one_click_app_store_wise
  - one_click_app_emp_install

Shared tables (reused from one_click_importer):
  - one_click_hris_ecom
  - one_click_store_master
"""

from __future__ import annotations

import io
import math
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import mysql.connector
import pandas as pd
import streamlit as st

try:
    from config import DB_CONFIG
except ImportError as exc:
    raise ImportError(
        "Could not import DB_CONFIG from config.py. "
        "Keep one_click_app_importer.py beside your existing config.py."
    ) from exc


# ---------------------------------------------------------------------------
# Table & Batch Constants
# ---------------------------------------------------------------------------
TABLE_APP_STORE_WISE = "one_click_app_store_wise"
TABLE_APP_EMP_INSTALL = "one_click_app_emp_install"
BATCH_SIZE = 1000

# Canonical columns for Store Wise file
STORE_WISE_CANONICAL_COLUMNS: list[str] = [
    "month_name",
    "zone",
    "region",
    "store",
    "store_type",
    "installs",
    "active_devices",
    "uninstall_devices",
    "uninstall_10_plus_days_devices",
    "incentive_eligible_device",
    "targets",
    "active_device_pct",
    "uninstall_device_pct",
    "app_achievement_pct",
    "aifb_pct",
    "enriched_device_count",
    "enriched_device_pct",
    "orders",
    "one_cfb_pct",
    "fashion_bills",
]

# Canonical columns for EMP App Install file
EMP_INSTALL_CANONICAL_COLUMNS: list[str] = [
    "month_name",
    "install_date",
    "employee_code",
    "install_devices",
    "active_devices",
    "uninstall_10_plus_days",
    "incentive_eligible_devices",
]

# ---------------------------------------------------------------------------
# DDL -- auto-created on first run/import
# ---------------------------------------------------------------------------
CREATE_APP_STORE_WISE_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS `{TABLE_APP_STORE_WISE}` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `month_name` VARCHAR(50) NOT NULL,
    `zone` VARCHAR(100) NULL,
    `region` VARCHAR(100) NULL,
    `store` VARCHAR(100) NOT NULL,
    `store_type` VARCHAR(50) NULL,
    `installs` DECIMAL(12, 2) DEFAULT 0,
    `active_devices` DECIMAL(12, 2) DEFAULT 0,
    `uninstall_devices` DECIMAL(12, 2) DEFAULT 0,
    `uninstall_10_plus_days_devices` DECIMAL(12, 2) DEFAULT 0,
    `incentive_eligible_device` DECIMAL(12, 2) DEFAULT 0,
    `targets` DECIMAL(14, 2) DEFAULT 0,
    `active_device_pct` DECIMAL(10, 4) DEFAULT 0,
    `uninstall_device_pct` DECIMAL(10, 4) DEFAULT 0,
    `app_achievement_pct` DECIMAL(10, 4) DEFAULT 0,
    `aifb_pct` DECIMAL(10, 4) DEFAULT 0,
    `enriched_device_count` DECIMAL(12, 2) DEFAULT 0,
    `enriched_device_pct` DECIMAL(10, 4) DEFAULT 0,
    `orders` DECIMAL(12, 2) DEFAULT 0,
    `one_cfb_pct` DECIMAL(10, 4) DEFAULT 0,
    `fashion_bills` DECIMAL(12, 2) DEFAULT 0,
    `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    `updated_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY `idx_app_store_month` (`month_name`),
    KEY `idx_app_store_store` (`store`),
    KEY `idx_app_store_month_store` (`month_name`, `store`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

CREATE_APP_EMP_INSTALL_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS `{TABLE_APP_EMP_INSTALL}` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `month_name` VARCHAR(50) NOT NULL,
    `install_date` DATE NULL,
    `employee_code` VARCHAR(50) NOT NULL,
    `install_devices` DECIMAL(12, 2) DEFAULT 0,
    `active_devices` DECIMAL(12, 2) DEFAULT 0,
    `uninstall_10_plus_days` DECIMAL(12, 2) DEFAULT 0,
    `incentive_eligible_devices` DECIMAL(12, 2) DEFAULT 0,
    `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    `updated_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY `idx_app_emp_month` (`month_name`),
    KEY `idx_app_emp_code` (`employee_code`),
    KEY `idx_app_emp_month_code` (`month_name`, `employee_code`),
    KEY `idx_app_emp_date` (`install_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""


# ---------------------------------------------------------------------------
# Database Utilities
# ---------------------------------------------------------------------------
def _connection():
    return mysql.connector.connect(**DB_CONFIG)


def init_1click_app_tables(conn=None) -> None:
    """Create 1ClickApp MySQL tables if they do not exist."""
    own = False
    if conn is None:
        conn = _connection()
        own = True
    try:
        cur = conn.cursor()
        cur.execute(CREATE_APP_STORE_WISE_TABLE_SQL)
        cur.execute(CREATE_APP_EMP_INSTALL_TABLE_SQL)
        conn.commit()
        cur.close()
    finally:
        if own:
            conn.close()


# ---------------------------------------------------------------------------
# Column Aliases & Normalization
# ---------------------------------------------------------------------------
def _norm_col(col_name: Any) -> str:
    """Convert column name to normalized lower string without punctuation."""
    c = str(col_name).strip().lower()
    c = re.sub(r"[\s\-_]+", " ", c)
    return c.strip()


STORE_WISE_ALIASES: dict[str, str] = {
    # zone
    "zone": "zone",
    # region
    "region": "region",
    # store
    "store": "store",
    "site name": "store",
    "store name": "store",
    "store code": "store",
    "store_name": "store",
    "site_name": "store",
    # store type
    "store type": "store_type",
    "store_type": "store_type",
    "type": "store_type",
    # installs
    "installs": "installs",
    "install": "installs",
    "total installs": "installs",
    # active devices
    "active devices": "active_devices",
    "active device": "active_devices",
    "active_devices": "active_devices",
    "activedevices": "active_devices",
    # uninstall devices
    "uninstall devices": "uninstall_devices",
    "uninstall device": "uninstall_devices",
    "uninstall_devices": "uninstall_devices",
    "uninstalldevices": "uninstall_devices",
    # uninstall 10plus days devices
    "uninstall 10plus days devices": "uninstall_10_plus_days_devices",
    "uninstall 10 plus days devices": "uninstall_10_plus_days_devices",
    "uninstall 10+ days devices": "uninstall_10_plus_days_devices",
    "uninstall 10 plus days": "uninstall_10_plus_days_devices",
    "uninstall 10plus days": "uninstall_10_plus_days_devices",
    "uninstall 10+ days": "uninstall_10_plus_days_devices",
    "uninstall_10plus_days_devices": "uninstall_10_plus_days_devices",
    "uninstall_10_plus_days_devices": "uninstall_10_plus_days_devices",
    # incentive eligible device
    "incentive eligible device": "incentive_eligible_device",
    "incentive eligible devices": "incentive_eligible_device",
    "incentive_eligible_device": "incentive_eligible_device",
    "incentive_eligible_devices": "incentive_eligible_device",
    "eligible device": "incentive_eligible_device",
    "eligible devices": "incentive_eligible_device",
    # targets
    "targets": "targets",
    "target": "targets",
    "monthly target": "targets",
    "store target": "targets",
    # active device %
    "active device %": "active_device_pct",
    "active device_%": "active_device_pct",
    "active device pct": "active_device_pct",
    "active device percentage": "active_device_pct",
    "active_device_%": "active_device_pct",
    "active device%": "active_device_pct",
    # uninstall device %
    "uninstall device %": "uninstall_device_pct",
    "uninstall device_%": "uninstall_device_pct",
    "uninstall device pct": "uninstall_device_pct",
    "uninstall_device_%": "uninstall_device_pct",
    "uninstall device%": "uninstall_device_pct",
    # app achievement %
    "app achievement %": "app_achievement_pct",
    "app achievement_%": "app_achievement_pct",
    "app achievement pct": "app_achievement_pct",
    "app_achievement_%": "app_achievement_pct",
    "app ach %": "app_achievement_pct",
    "achievement %": "app_achievement_pct",
    "app achievement%": "app_achievement_pct",
    "app ach%": "app_achievement_pct",
    # aifb%
    "aifb%": "aifb_pct",
    "aifb %": "aifb_pct",
    "aifb pct": "aifb_pct",
    "aifb": "aifb_pct",
    # enriched device count
    "enriched device count": "enriched_device_count",
    "enriched devices": "enriched_device_count",
    "enriched device": "enriched_device_count",
    "enriched_device_count": "enriched_device_count",
    # enriched device %
    "enriched device %": "enriched_device_pct",
    "enriched device_%": "enriched_device_pct",
    "enriched device pct": "enriched_device_pct",
    "enriched devices %": "enriched_device_pct",
    "enriched_device_%": "enriched_device_pct",
    "enriched device%": "enriched_device_pct",
    # orders
    "orders": "orders",
    "order": "orders",
    "total orders": "orders",
    # 1cfb %
    "1cfb %": "one_cfb_pct",
    "1cfb_%": "one_cfb_pct",
    "1 cfb %": "one_cfb_pct",
    "1 cfb_%": "one_cfb_pct",
    "1cfb pct": "one_cfb_pct",
    "1cfb": "one_cfb_pct",
    "1 cfb": "one_cfb_pct",
    "1cfb%": "one_cfb_pct",
    # fashion bills
    "fashion bills": "fashion_bills",
    "fashion bill": "fashion_bills",
    "fashion_bills": "fashion_bills",
}

EMP_INSTALL_ALIASES: dict[str, str] = {
    # install_date
    "install date": "install_date",
    "install_date": "install_date",
    "date": "install_date",
    "installation date": "install_date",
    # employee_code
    "employee code": "employee_code",
    "employee_code": "employee_code",
    "emp code": "employee_code",
    "emp_code": "employee_code",
    "empcode": "employee_code",
    "staff code": "employee_code",
    "staff_code": "employee_code",
    # install_devices
    "install devices": "install_devices",
    "install_devices": "install_devices",
    "installs": "install_devices",
    "install device": "install_devices",
    "install_device": "install_devices",
    # active_devices
    "active devices": "active_devices",
    "active_devices": "active_devices",
    "active device": "active_devices",
    "active_device": "active_devices",
    # uninstall_10_plus_days
    "uninstall 10 plus days": "uninstall_10_plus_days",
    "uninstall_10_plus_days": "uninstall_10_plus_days",
    "uninstall 10plus days": "uninstall_10_plus_days",
    "uninstall 10+ days": "uninstall_10_plus_days",
    "uninstall 10+days": "uninstall_10_plus_days",
    "uninstall_10plus_days": "uninstall_10_plus_days",
    "uninstall 10 days plus": "uninstall_10_plus_days",
    # incentive_eligible_devices
    "incentive eligible devices": "incentive_eligible_devices",
    "incentive_eligible_devices": "incentive_eligible_devices",
    "incentive eligible device": "incentive_eligible_devices",
    "incentive_eligible_device": "incentive_eligible_devices",
    "eligible devices": "incentive_eligible_devices",
    "eligible device": "incentive_eligible_devices",
    "eligible_devices": "incentive_eligible_devices",
}


# ---------------------------------------------------------------------------
# Data Cleaning Helpers
# ---------------------------------------------------------------------------
def _clean_text(value: Any) -> str | None:
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text.lower() in {"", "nan", "none", "nat", "null", "n/a", "na"}:
        return None
    return text


def _clean_employee_code(value: Any) -> str | None:
    """Clean employee code by stripping all non-digit characters (letters, symbols, punctuation)."""
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text.lower() in {"", "nan", "none", "nat", "null", "n/a", "na", "-", "--"}:
        return None
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    # Neglect all letters, symbols, punctuation; take only numbers
    digits = re.sub(r"\D", "", text)
    if not digits:
        return None
    return digits


def _clean_date(value: Any) -> date | None:
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return None
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.date() if hasattr(parsed, "date") else None


def _clean_decimal(value: Any, is_percentage: bool = False) -> Decimal | None:
    """Clean a value to Decimal. Strips %, commas, currency signs."""
    text = _clean_text(value)
    if text is None:
        return Decimal("0.00")
    text = (
        text.replace(",", "")
        .replace("₹", "")
        .replace("$", "")
        .replace("%", "")
        .strip()
    )
    try:
        val = Decimal(text)
        if not val.is_finite():
            return Decimal("0.00")
        return val
    except (InvalidOperation, ValueError):
        return Decimal("0.00")


# ---------------------------------------------------------------------------
# File Loader
# ---------------------------------------------------------------------------
def _load_raw_df(file_obj: Any) -> pd.DataFrame:
    """Read CSV or Excel uploaded file, path, or DataFrame into a pandas DataFrame."""
    if isinstance(file_obj, pd.DataFrame):
        return file_obj.copy()

    if hasattr(file_obj, "name"):
        name = file_obj.name.lower()
    elif isinstance(file_obj, str):
        name = file_obj.lower()
    else:
        name = ""

    if hasattr(file_obj, "seek"):
        file_obj.seek(0)

    if name.endswith(".csv"):
        try:
            return pd.read_csv(file_obj, dtype=str)
        except Exception:
            if hasattr(file_obj, "seek"):
                file_obj.seek(0)
            return pd.read_csv(file_obj, dtype=str, encoding="latin1")
    else:
        return pd.read_excel(file_obj, dtype=str)


# ---------------------------------------------------------------------------
# Validation Functions
# ---------------------------------------------------------------------------
def validate_1click_app_store_wise(file_obj: Any) -> tuple[bool, str, dict[str, Any]]:
    """
    Validate the Store Wise app report.
    Checks for the existence of required columns:
    Zone, Region, Store, Store Type, Installs, Active Devices, Uninstall Devices,
    Uninstall 10Plus Days Devices, Incentive Eligible Device, Targets, Active Device_%,
    Uninstall Device_%, App Achievement_%, AIFB%, Enriched Device Count, Enriched Device_%,
    Orders, 1CFB_%, Fashion Bills.
    """
    try:
        df = _load_raw_df(file_obj)
    except Exception as exc:
        return False, f"Could not read Store Wise file: {exc}", {}

    if df.empty:
        return False, "The file contains no data rows.", {}

    raw_cols = list(df.columns)
    col_mapping = {}
    for col in raw_cols:
        norm = _norm_col(col)
        canonical = STORE_WISE_ALIASES.get(norm)
        if canonical:
            col_mapping[canonical] = col

    # Required core columns
    required_canonicals = [
        "store",
        "installs",
        "active_devices",
        "uninstall_devices",
        "uninstall_10_plus_days_devices",
        "incentive_eligible_device",
        "targets",
    ]
    missing = [c for c in required_canonicals if c not in col_mapping]
    if missing:
        missing_labels = [c.replace("_", " ").title() for c in missing]
        return False, f"Missing essential columns: {', '.join(missing_labels)}", {
            "mapped": col_mapping,
            "raw_columns": raw_cols,
        }

    return True, f"Valid Store Wise App file with {len(df):,} rows and {len(col_mapping)} recognized columns.", {
        "mapped": col_mapping,
        "row_count": len(df),
        "raw_columns": raw_cols,
    }


def validate_1click_app_emp_install(file_obj: Any) -> tuple[bool, str, dict[str, Any]]:
    """
    Validate the EMP App Install file.
    Checks for:
    install_date, employee_code, install_devices, active_devices, uninstall_10_plus_days,
    and incentive_eligible_devices (if present, or computable).
    """
    try:
        df = _load_raw_df(file_obj)
    except Exception as exc:
        return False, f"Could not read EMP App Install file: {exc}", {}

    if df.empty:
        return False, "The file contains no data rows.", {}

    raw_cols = list(df.columns)
    col_mapping = {}
    for col in raw_cols:
        norm = _norm_col(col)
        canonical = EMP_INSTALL_ALIASES.get(norm)
        if canonical:
            col_mapping[canonical] = col

    required_canonicals = [
        "employee_code",
        "install_devices",
        "active_devices",
        "uninstall_10_plus_days",
    ]
    missing = [c for c in required_canonicals if c not in col_mapping]
    if missing:
        missing_labels = [c.replace("_", " ").title() for c in missing]
        return False, f"Missing required columns: {', '.join(missing_labels)}", {
            "mapped": col_mapping,
            "raw_columns": raw_cols,
        }

    has_eligible_col = "incentive_eligible_devices" in col_mapping
    note = "with direct 'incentive_eligible_devices'" if has_eligible_col else "(eligible devices will be computed as active - uninstall 10+ days)"
    return True, f"Valid EMP App Install file with {len(df):,} rows {note}.", {
        "mapped": col_mapping,
        "row_count": len(df),
        "has_eligible_column": has_eligible_col,
        "raw_columns": raw_cols,
    }


# ---------------------------------------------------------------------------
# Import Functions
# ---------------------------------------------------------------------------
def import_1click_app_store_wise(
    file_obj: Any,
    month_name: str,
    replace_existing: bool = True,
    conn=None,
) -> dict[str, Any]:
    """
    Import the Store Wise app report into one_click_app_store_wise table.
    """
    init_1click_app_tables(conn)
    df = _load_raw_df(file_obj)
    if df.empty:
        return {"rows_imported": 0, "status": "EMPTY"}

    # Map raw column names to canonical
    col_mapping = {}
    for col in df.columns:
        norm = _norm_col(col)
        can = STORE_WISE_ALIASES.get(norm)
        if can and can not in col_mapping:
            col_mapping[can] = col

    # Prepare rows
    records = []
    for _, row in df.iterrows():
        zone = _clean_text(row.get(col_mapping.get("zone")))
        region = _clean_text(row.get(col_mapping.get("region")))
        store = _clean_text(row.get(col_mapping.get("store")))
        if not store:
            continue

        store_type = _clean_text(row.get(col_mapping.get("store_type")))
        installs = _clean_decimal(row.get(col_mapping.get("installs")))
        active_devices = _clean_decimal(row.get(col_mapping.get("active_devices")))
        uninstall_devices = _clean_decimal(row.get(col_mapping.get("uninstall_devices")))
        uninstall_10_plus = _clean_decimal(row.get(col_mapping.get("uninstall_10_plus_days_devices")))
        eligible_device = _clean_decimal(row.get(col_mapping.get("incentive_eligible_device")))
        targets = _clean_decimal(row.get(col_mapping.get("targets")))
        active_dev_pct = _clean_decimal(row.get(col_mapping.get("active_device_pct")), is_percentage=True)
        uninstall_dev_pct = _clean_decimal(row.get(col_mapping.get("uninstall_device_pct")), is_percentage=True)
        app_ach_pct = _clean_decimal(row.get(col_mapping.get("app_achievement_pct")), is_percentage=True)
        aifb_pct = _clean_decimal(row.get(col_mapping.get("aifb_pct")), is_percentage=True)
        enriched_count = _clean_decimal(row.get(col_mapping.get("enriched_device_count")))
        enriched_pct = _clean_decimal(row.get(col_mapping.get("enriched_device_pct")), is_percentage=True)
        orders = _clean_decimal(row.get(col_mapping.get("orders")))
        one_cfb_pct = _clean_decimal(row.get(col_mapping.get("one_cfb_pct")), is_percentage=True)
        fashion_bills = _clean_decimal(row.get(col_mapping.get("fashion_bills")))

        records.append((
            month_name,
            zone,
            region,
            store,
            store_type,
            installs,
            active_devices,
            uninstall_devices,
            uninstall_10_plus,
            eligible_device,
            targets,
            active_dev_pct,
            uninstall_dev_pct,
            app_ach_pct,
            aifb_pct,
            enriched_count,
            enriched_pct,
            orders,
            one_cfb_pct,
            fashion_bills,
        ))

    if not records:
        return {"rows_imported": 0, "status": "NO_VALID_ROWS"}

    own = False
    if conn is None:
        conn = _connection()
        own = True

    try:
        cur = conn.cursor()
        if replace_existing:
            cur.execute(
                f"DELETE FROM `{TABLE_APP_STORE_WISE}` WHERE `month_name` = %s",
                (month_name,),
            )
            conn.commit()

        insert_sql = f"""
        INSERT INTO `{TABLE_APP_STORE_WISE}` (
            `month_name`,
            `zone`,
            `region`,
            `store`,
            `store_type`,
            `installs`,
            `active_devices`,
            `uninstall_devices`,
            `uninstall_10_plus_days_devices`,
            `incentive_eligible_device`,
            `targets`,
            `active_device_pct`,
            `uninstall_device_pct`,
            `app_achievement_pct`,
            `aifb_pct`,
            `enriched_device_count`,
            `enriched_device_pct`,
            `orders`,
            `one_cfb_pct`,
            `fashion_bills`
        ) VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s
        )
        """

        from one_click_importer import clamp_records_to_table
        records = clamp_records_to_table(cur, records, STORE_WISE_CANONICAL_COLUMNS, TABLE_APP_STORE_WISE)
        for i in range(0, len(records), BATCH_SIZE):
            batch = records[i : i + BATCH_SIZE]
            cur.executemany(insert_sql, batch)
            conn.commit()

        cur.close()
        return {"rows_imported": len(records), "status": "SUCCESS"}
    finally:
        if own:
            conn.close()


def import_1click_app_emp_install(
    file_obj: Any,
    month_name: str,
    replace_existing: bool = True,
    conn=None,
) -> dict[str, Any]:
    """
    Import the EMP App Install file into one_click_app_emp_install table.
    Ensures incentive_eligible_devices is populated (either directly or computed).
    """
    init_1click_app_tables(conn)
    df = _load_raw_df(file_obj)
    if df.empty:
        return {"rows_imported": 0, "status": "EMPTY"}

    col_mapping = {}
    for col in df.columns:
        norm = _norm_col(col)
        can = EMP_INSTALL_ALIASES.get(norm)
        if can and can not in col_mapping:
            col_mapping[can] = col

    has_eligible_col = "incentive_eligible_devices" in col_mapping

    records = []
    for _, row in df.iterrows():
        emp_code = _clean_employee_code(row.get(col_mapping.get("employee_code")))
        if not emp_code:
            continue

        install_dt = _clean_date(row.get(col_mapping.get("install_date")))
        install_devices = _clean_decimal(row.get(col_mapping.get("install_devices")))
        active_devices = _clean_decimal(row.get(col_mapping.get("active_devices")))
        uninstall_10_plus = _clean_decimal(row.get(col_mapping.get("uninstall_10_plus_days")))

        if has_eligible_col and row.get(col_mapping.get("incentive_eligible_devices")) is not None:
            incentive_eligible = _clean_decimal(row.get(col_mapping.get("incentive_eligible_devices")))
        else:
            # Fallback calculation if column not provided in file:
            # eligible = max(0, active_devices - uninstall_10_plus)
            calc_val = (active_devices or Decimal(0)) - (uninstall_10_plus or Decimal(0))
            incentive_eligible = max(Decimal(0), calc_val)

        records.append((
            month_name,
            install_dt,
            emp_code,
            install_devices,
            active_devices,
            uninstall_10_plus,
            incentive_eligible,
        ))

    if not records:
        return {"rows_imported": 0, "status": "NO_VALID_ROWS"}

    own = False
    if conn is None:
        conn = _connection()
        own = True

    try:
        cur = conn.cursor()
        if replace_existing:
            cur.execute(
                f"DELETE FROM `{TABLE_APP_EMP_INSTALL}` WHERE `month_name` = %s",
                (month_name,),
            )
            conn.commit()

        insert_sql = f"""
        INSERT INTO `{TABLE_APP_EMP_INSTALL}` (
            `month_name`,
            `install_date`,
            `employee_code`,
            `install_devices`,
            `active_devices`,
            `uninstall_10_plus_days`,
            `incentive_eligible_devices`
        ) VALUES (
            %s, %s, %s, %s, %s, %s, %s
        )
        """

        from one_click_importer import clamp_records_to_table
        records = clamp_records_to_table(cur, records, EMP_INSTALL_CANONICAL_COLUMNS, TABLE_APP_EMP_INSTALL)
        for i in range(0, len(records), BATCH_SIZE):
            batch = records[i : i + BATCH_SIZE]
            cur.executemany(insert_sql, batch)
            conn.commit()

        cur.close()
        return {"rows_imported": len(records), "status": "SUCCESS"}
    finally:
        if own:
            conn.close()


def get_1click_app_db_counts(month_name: str, conn=None) -> dict[str, int]:
    """Retrieve row counts for 1ClickApp tables for the selected month."""
    own = False
    if conn is None:
        conn = _connection()
        own = True
    counts = {"store_wise": 0, "emp_install": 0}
    try:
        cur = conn.cursor()
        init_1click_app_tables(conn)
        cur.execute(f"SELECT COUNT(*) FROM `{TABLE_APP_STORE_WISE}` WHERE `month_name` = %s", (month_name,))
        counts["store_wise"] = cur.fetchone()[0]

        cur.execute(f"SELECT COUNT(*) FROM `{TABLE_APP_EMP_INSTALL}` WHERE `month_name` = %s", (month_name,))
        counts["emp_install"] = cur.fetchone()[0]

        cur.close()
        return counts
    except Exception:
        return counts
    finally:
        if own:
            conn.close()


# ---------------------------------------------------------------------------
# Re-export Calculator & Slabs components from one_click_app_calculator
# (Separated for modular architecture and independent maintenance)
# ---------------------------------------------------------------------------
from one_click_app_calculator import (
    DEFAULT_1CLICK_APP_SLABS,
    save_1click_app_slabs_config,
    load_1click_app_slabs_config,
    reset_1click_app_slabs_config,
    render_1click_app_slabs_editor_ui,
    _find_matching_app_slab,
    _clean_employee_code,
    calculate_1click_app_incentives,
    ensure_1click_app_results_columns,
    save_1click_app_results_to_db,
    load_1click_app_summary_kpi_from_db,
    build_1click_app_excel_bytes,
    load_1click_app_results_from_db,
    calculate_and_save_1click_app_incentives,
)


# ---------------------------------------------------------------------------
# Streamlit Upload & Run Component for 1ClickApp
# ---------------------------------------------------------------------------
def render_1click_app_upload_page() -> None:
    """
    Render 1ClickApp File Upload & Run interface matching 1Click layout:
      - Interactive Slabs Editor at top
      - Month-Year selector
      - 4 files displayed in a clean 2x2 grid:
          1. HRIS (Shared)
          2. Store Master (Shared)
          3. Store Wise App Report
          4. EMP App Install Report
      - Two action buttons: Validate Files & Validate + Run 1ClickApp Incentive
      - Real-time calculation and saving to database
      - (MySQL Data Preview removed as requested)
    """
    from one_click_importer import (
        render_month_year_selector,
        import_hris_ecom,
        import_store_master,
        validate_one_click_file,
    )

    # 1. Interactive Slabs Editor at top
    slabs = render_1click_app_slabs_editor_ui()

    # 2. Month Selector
    month = render_month_year_selector("Incentive Month", key="1clickapp_upload_month")
    month_str = month.strftime("%B %Y") if month else ""

    # 3. 4 Files Definition matching 1Click 2x2 grid
    files_def = {
        "HRIS (Shared)": {
            "key": "1clickapp_hris",
            "type": "HRIS",
            "help": "Shared employee details file across schemes (designations, joining dates, status)",
        },
        "Store Master (Shared)": {
            "key": "1clickapp_store_master",
            "type": "STORE_MASTER",
            "help": "Shared store master mapping and leadership hierarchy (SM, ASM, RM mappings)",
        },
        "Store Wise App Report": {
            "key": "1clickapp_store_wise",
            "type": "APP_STORE_WISE",
            "help": "Store wise performance report (Zone, Region, Store, Installs, Active Devices, Incentive Eligible Device, Targets, etc.)",
        },
        "EMP App Install Report": {
            "key": "1clickapp_emp_install",
            "type": "APP_EMP_INSTALL",
            "help": "Employee app install file (install_date, employee_code, install_devices, active_devices, uninstall_10_plus_days, incentive_eligible_devices)",
        },
    }

    from upload_templates import get_upload_template
    template_type_map = {
        "HRIS": "hris",
        "STORE_MASTER": "one_click_store_master",
        "APP_STORE_WISE": "app_store_wise",
        "APP_EMP_INSTALL": "app_emp_install",
    }
    uploaded = {}
    cols = st.columns(2, gap="medium")
    for idx, (label, defn) in enumerate(files_def.items()):
        with cols[idx % 2]:
            uploaded[label] = st.file_uploader(
                label,
                type=["xlsx", "xls", "xlsm", "csv"],
                key=f"upload_{defn['key']}",
                help=defn.get("help"),
            )
            tpl_fn, tpl_bytes, tpl_mime = get_upload_template(template_type_map[defn["type"]])
            st.download_button(
                f"Download {label} Template",
                data=tpl_bytes,
                file_name=tpl_fn,
                mime=tpl_mime,
                key=f"dl_tpl_1clickapp_{defn['key']}",
                use_container_width=False,
            )

    b1, b2 = st.columns(2, gap="medium")
    with b1:
        validate_clicked = st.button("🔍 Validate Files", key="btn_val_1clickapp", type="primary", use_container_width=True)
    with b2:
        run_clicked = st.button("⚡ Validate + Run 1ClickApp Incentive", key="btn_run_1clickapp", use_container_width=True)

    # Validation handler
    if validate_clicked or run_clicked:
        results = []
        for label, defn in files_def.items():
            f = uploaded[label]
            if f is None:
                results.append({"File": label, "Status": "MISSING", "Message": "File not selected."})
            else:
                if defn["type"] == "APP_STORE_WISE":
                    ok, msg, _ = validate_1click_app_store_wise(f)
                elif defn["type"] == "APP_EMP_INSTALL":
                    ok, msg, _ = validate_1click_app_emp_install(f)
                else:
                    ok, msg = validate_one_click_file(f, defn["type"])
                results.append({"File": label, "Status": "OK" if ok else "ERROR", "Message": msg})

        val_df = pd.DataFrame(results)
        st.session_state.upload_1clickapp_validation = val_df

    val_df = st.session_state.get("upload_1clickapp_validation")
    if val_df is not None:
        st.dataframe(val_df, use_container_width=True, hide_index=True, row_height=26)

    # Execution handler for Validate + Run
    if run_clicked:
        # Check essential files: Store Wise and EMP Install are mandatory for fresh calculation
        sw_file = uploaded["Store Wise App Report"]
        emp_file = uploaded["EMP App Install Report"]

        if sw_file is None or emp_file is None:
            # Check if database already has Store Wise and EMP Install for this month
            counts = get_1click_app_db_counts(month_str)
            if counts["store_wise"] == 0 or counts["emp_install"] == 0:
                st.error("Please upload at least **Store Wise App Report** and **EMP App Install Report** for the selected month.")
                return

        if val_df is not None and (val_df["Status"] == "ERROR").any():
            st.error("Please fix invalid files before running the calculation.")
            return

        progress = st.progress(0, text="Initializing 1ClickApp incentive run...")
        try:
            step = 0
            # 1. Import Store Master (Shared) if uploaded
            if uploaded["Store Master (Shared)"] is not None:
                progress.progress(10, text="Importing Store Master (Shared)...")
                res_sm = import_store_master(uploaded["Store Master (Shared)"])
                st.success(f"Store Master: {res_sm.get('rows_imported', 0):,} rows.")
                step = 20

            # 2. Import HRIS (Shared) if uploaded
            if uploaded["HRIS (Shared)"] is not None:
                progress.progress(max(step, 20), text="Importing HRIS (Shared)...")
                res_hris = import_hris_ecom(uploaded["HRIS (Shared)"])
                st.success(f"HRIS: {res_hris.get('rows_imported', 0):,} rows.")
                step = 40

            # 3. Import Store Wise App Report
            if sw_file is not None:
                progress.progress(max(step, 40), text=f"Importing Store Wise App Report for {month_str}...")
                res_sw = import_1click_app_store_wise(sw_file, month_name=month_str, replace_existing=True)
                st.success(f"Store Wise App Report: {res_sw.get('rows_imported', 0):,} rows.")
                step = 60

            # 4. Import EMP App Install Report
            if emp_file is not None:
                progress.progress(max(step, 60), text=f"Importing EMP App Install Report for {month_str}...")
                res_emp = import_1click_app_emp_install(emp_file, month_name=month_str, replace_existing=True)
                st.success(f"EMP App Install Report: {res_emp.get('rows_imported', 0):,} rows.")
                step = 80

            # 5. Run Incentive Calculator
            progress.progress(85, text=f"Calculating 1ClickApp incentives for {month_str}...")
            active_slabs = st.session_state.get("active_1click_app_slabs") or slabs
            calc_df = calculate_and_save_1click_app_incentives(month_str, slabs=active_slabs)

            progress.progress(100, text="Calculation complete!")
            st.session_state.pop("upload_1clickapp_validation", None)
            st.cache_data.clear()

            if "Incentive Amount" in calc_df.columns:
                tot_pay = float(pd.to_numeric(calc_df["Incentive Amount"], errors="coerce").fillna(0).sum())
            elif "Payable Amount" in calc_df.columns:
                tot_pay = float(pd.to_numeric(calc_df["Payable Amount"], errors="coerce").fillna(0).sum())
            else:
                tot_pay = 0.0

            if "Eligible/Not Eligible" in calc_df.columns:
                elig_cnt = int((calc_df["Eligible/Not Eligible"].astype(str).str.upper() == "ELIGIBLE").sum())
            else:
                elig_cnt = 0

            st.success(
                f"🎉 **1ClickApp Calculation Completed Successfully for {month_str}!**  \n"
                f"• Total Records: **{len(calc_df):,}**  \n"
                f"• Eligible Employees: **{elig_cnt:,}**  \n"
                f"• Total Incentive Payable: **₹{tot_pay:,.0f}**"
            )
            st.info("👉 You can now view the **1ClickApp** report from the sidebar navigation.")
        except Exception as exc:
            progress.empty()
            st.error(f"1ClickApp calculation error: {exc}")


