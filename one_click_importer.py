"""
1_Click data importer for HRIS_ECOM, Omni_Orders_State_Report, Monthly_Store_Target, and Store_Master.

Place this file beside app.py and config.py.
It reuses DB_CONFIG from config.py and does not change PRERNA/DHOOM logic.

Expected MySQL tables:
  - one_click_hris_ecom
  - one_click_omni_orders
  - one_click_monthly_store_target
  - one_click_store_master

Can be used from Streamlit:
    from one_click_importer import render_one_click_importer
    render_one_click_importer()

Can also be imported by other modules:
    import_hris_ecom(uploaded_file)
    import_omni_orders(uploaded_file, replace_existing=False)
    import_monthly_store_target(uploaded_file, replace_existing=True)
    import_store_master(uploaded_file, replace_existing=False)
"""

from __future__ import annotations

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
        "Keep one_click_importer.py beside your existing config.py."
    ) from exc


HRIS_TABLE = "one_click_hris_ecom"
OMNI_TABLE = "one_click_omni_orders"
TARGET_TABLE = "one_click_monthly_store_target"
STORE_MASTER_TABLE = "one_click_store_master"
BATCH_SIZE = 1000

HRIS_COLUMNS = [
    "employee_code",
    "employment_status",
    "employee_name",
    "firstname",
    "lastname",
    "vertical",
    "department",
    "zone",
    "store",
    "official_email_address",
    "joining_date",
    "designation_name",
    "mobile_number",
]

OMNI_COLUMNS = [
    "orderid", "suborderid", "unique_item_id", "suborder_state",
    "order_commit_time", "uiproduct_id", "variant_id", "selling_price",
    "brand", "vendor_style_code", "awb", "transporter", "delivery_rto_date",
    "return_awb1", "return_transporter1", "vendor_delivery_date1",
    "return_awb2", "return_transporter2", "vendor_delivery_date2",
    "warehouseid", "warehousename", "warehousecity", "warehousepincode",
    "warehouse_region", "warehouse_zone", "return_reason", "is_returned",
    "warehouse_qc_reject_reason", "cancel_reason", "cancel_user",
    "is_refund_delayed", "spot_orders", "order_timestamp",
    "order_confirm_time", "invoicedate", "manifestdate",
    "first_attempt_date", "store_code", "store", "sitecode", "site_name",
    "region", "zone", "size", "inventory", "inventory_last_modified",
    "edd", "awb_activated", "customer_mobile", "city", "state",
    "self_checkout", "platform", "coupon_name", "item_cart_discount",
    "gmv", "eoss_offer_applied", "payment_gateway", "is_cod",
    "current_transaction_id", "employee_code", "undelivered_reason",
]

TARGET_COLUMNS = [
    "zone",
    "region",
    "site_name",
    "store",
    "type",
    "category",
    "month_target",
]

STORE_MASTER_COLUMNS = [
    "site_code",
    "store_name",
    "region",
    "zone",
    "store_type",
    "doo",
    "store_grade",
    "tier",
    "asm_code",
    "asm_name",
    "sm_code",
    "sm_name",
    "rm_code",
    "rm_name",
    "rom_code",
    "rom",
    "zbh_code",
    "zbh_name",
]

CREATE_STORE_MASTER_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS one_click_store_master (
    site_code VARCHAR(100) NOT NULL,
    store_name VARCHAR(255) DEFAULT NULL,
    region VARCHAR(150) DEFAULT NULL,
    zone VARCHAR(150) DEFAULT NULL,
    store_type VARCHAR(100) DEFAULT NULL,
    doo DATE DEFAULT NULL,
    store_grade VARCHAR(100) DEFAULT NULL,
    tier VARCHAR(100) DEFAULT NULL,
    asm_code VARCHAR(100) DEFAULT NULL,
    asm_name VARCHAR(255) DEFAULT NULL,
    sm_code VARCHAR(100) DEFAULT NULL,
    sm_name VARCHAR(255) DEFAULT NULL,
    rm_code VARCHAR(100) DEFAULT NULL,
    rm_name VARCHAR(255) DEFAULT NULL,
    rom_code VARCHAR(100) DEFAULT NULL,
    rom VARCHAR(255) DEFAULT NULL,
    zbh_code VARCHAR(100) DEFAULT NULL,
    zbh_name VARCHAR(255) DEFAULT NULL,

    PRIMARY KEY (site_code),
    KEY idx_store_master_store_name (store_name),
    KEY idx_store_master_region (region),
    KEY idx_store_master_zone (zone)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;
"""

HRIS_DATE_COLUMNS = {"joining_date"}
OMNI_DATETIME_COLUMNS = {
    "order_commit_time", "order_timestamp", "order_confirm_time",
    "invoicedate", "manifestdate", "first_attempt_date",
    "inventory_last_modified", "edd",
}
OMNI_NUMERIC_COLUMNS = {"selling_price", "item_cart_discount", "gmv"}
OMNI_DATE_TEXT_COLUMNS = {
    "delivery_rto_date", "vendor_delivery_date1", "vendor_delivery_date2"
}
TARGET_NUMERIC_COLUMNS = {"month_target"}
STORE_MASTER_DATE_COLUMNS = {"doo"}
STORE_MASTER_CODE_COLUMNS = {
    "site_code",
    "asm_code",
    "sm_code",
    "rm_code",
    "rom_code",
    "zbh_code",
}


def _normalise_header(value: Any) -> str:
    """Normalise spreadsheet headings without relying on uploaded filename."""
    text = str(value).strip().lower()
    text = text.replace("&", "and")
    text = re.sub(r"[/\-]+", "_", text)
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return re.sub(r"_+", "_", text).strip("_")


def _read_upload(uploaded_file, nrows: int | None = None) -> pd.DataFrame:
    """Read Excel or CSV content based on file bytes/extension."""
    if uploaded_file is None:
        raise ValueError("Please choose a file to import.")

    name = str(getattr(uploaded_file, "name", "")).lower()
    if hasattr(uploaded_file, "getvalue"):
        content = uploaded_file.getvalue()
    else:
        content = uploaded_file.read()

    if not content:
        raise ValueError("The uploaded file is empty.")

    from io import BytesIO

    if name.endswith((".csv", ".txt")):
        try:
            df = pd.read_csv(BytesIO(content), dtype=object, encoding="utf-8-sig", nrows=nrows)
        except UnicodeDecodeError:
            df = pd.read_csv(BytesIO(content), dtype=object, encoding="cp1252", nrows=nrows)
    elif name.endswith((".xlsx", ".xlsm")):
        df = pd.read_excel(BytesIO(content), dtype=object, engine="openpyxl", nrows=nrows)
    elif name.endswith(".xls"):
        df = pd.read_excel(BytesIO(content), dtype=object, nrows=nrows)
    else:
        # Filename is arbitrary; try Excel first, then CSV.
        try:
            df = pd.read_excel(BytesIO(content), dtype=object, nrows=nrows)
        except Exception:
            df = pd.read_csv(BytesIO(content), dtype=object, encoding="utf-8-sig", nrows=nrows)

    if df.empty:
        raise ValueError("The uploaded file has no data rows.")
    return df


def _prepare_columns(df: pd.DataFrame, expected_columns: list[str],
                     aliases: dict[str, str] | None = None,
                     required_columns: list[str] | None = None) -> pd.DataFrame:
    aliases = aliases or {}
    rename_map = {}
    for original in df.columns:
        normal = _normalise_header(original)
        target = aliases.get(normal, normal)
        rename_map[original] = target

    df = df.rename(columns=rename_map)
    # If the source contains duplicate headers that normalise to the same name,
    # fail rather than silently import the wrong column.
    duplicated = df.columns[df.columns.duplicated()].tolist()
    if duplicated:
        raise ValueError(
            "The file has duplicate/ambiguous column names after normalisation: "
            + ", ".join(sorted(set(duplicated)))
        )

    check_columns = required_columns if required_columns is not None else expected_columns
    missing = [c for c in check_columns if c not in df.columns]
    if missing:
        raise ValueError(
            "Missing required columns: " + ", ".join(missing)
            + "\n\nColumns detected in the uploaded file: "
            + ", ".join(map(str, df.columns))
        )

    for c in expected_columns:
        if c not in df.columns:
            df[c] = None

    return df[expected_columns].copy()


def _clean_text_series(series: pd.Series) -> list:
    cleaned = series.astype(str).str.strip()
    cleaned = cleaned.replace({"": None, "-": None, "--": None, "nan": None, "None": None, "nat": None, "null": None, "n/a": None, "na": None, "NA": None})
    return [None if (pd.isna(v) or v is None) else v for v in cleaned]


def _clean_employee_code_series(series: pd.Series) -> list:
    cleaned = series.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    cleaned = cleaned.replace({"": None, "-": None, "--": None, "nan": None, "None": None, "nat": None, "null": None, "n/a": None, "na": None, "NA": None})
    return [None if (pd.isna(v) or v is None) else v for v in cleaned]


def _clean_datetime_series(series: pd.Series) -> list:
    parsed = pd.to_datetime(series, errors="coerce", format="mixed")
    return [None if pd.isna(v) else (v.to_pydatetime().replace(tzinfo=None) if hasattr(v, "to_pydatetime") else v) for v in parsed]


def _clean_date_series(series: pd.Series) -> list:
    parsed = pd.to_datetime(series, errors="coerce", format="mixed")
    return [None if pd.isna(v) else v.date() for v in parsed]


def _clean_decimal_series(series: pd.Series) -> list:
    cleaned = (
        series.astype(str)
        .str.replace(",", "", regex=False)
        .str.replace("₹", "", regex=False)
        .str.replace("$", "", regex=False)
        .str.strip()
    )
    cleaned = cleaned.replace({"": None, "nan": None, "None": None, "nat": None, "null": None, "n/a": None, "na": None, "NA": None})
    num = pd.to_numeric(cleaned, errors="coerce")
    return [None if pd.isna(v) else Decimal(str(v)) for v in num]


def _clean_text(value: Any) -> str | None:
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text.lower() in {"", "nan", "none", "nat", "null", "n/a", "na"}:
        return None
    return text


def _clean_employee_code(value: Any) -> str | None:
    text = _clean_text(value)
    if text is None:
        return None
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    return text.strip()


def _clean_datetime(value: Any) -> datetime | None:
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return None
    parsed = pd.to_datetime(value, errors="coerce", dayfirst=True)
    if pd.isna(parsed):
        return None
    result = parsed.to_pydatetime() if hasattr(parsed, "to_pydatetime") else parsed
    if getattr(result, "tzinfo", None) is not None:
        result = result.replace(tzinfo=None)
    return result


def _clean_date(value: Any) -> date | None:
    parsed = _clean_datetime(value)
    return parsed.date() if parsed else None


def _clean_decimal(value: Any) -> Decimal | None:
    text = _clean_text(value)
    if text is None:
        return None
    text = text.replace(",", "").replace("₹", "").replace("$", "").strip()
    try:
        result = Decimal(text)
        if not result.is_finite():
            return None
        return result
    except (InvalidOperation, ValueError):
        return None


def _connection():
    return mysql.connector.connect(**DB_CONFIG)


def _chunks(items: list[tuple], size: int = BATCH_SIZE):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def _assert_table_exists(cursor, table_name: str) -> None:
    cursor.execute(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_name = %s",
        (table_name,),
    )
    row = cursor.fetchone()
    if not row or row[0] == 0:
        raise RuntimeError(
            f"MySQL table '{table_name}' was not found in the configured database. "
            "Run the CREATE TABLE SQL first and verify config.py points to "
            "incentive_automation."
        )


def _to_records(df: pd.DataFrame, columns: list[str]) -> list[tuple]:
    records = []
    for row in df[columns].itertuples(index=False, name=None):
        records.append(tuple(None if (v is None or (not isinstance(v, (list, dict)) and pd.isna(v))) else v for v in row))
    return records


def _get_table_char_limits(cursor, table_name: str) -> dict[str, int]:
    """Return {column_name_lower: max_char_len} for string columns in table_name."""
    cursor.execute(
        """
        SELECT LOWER(COLUMN_NAME), CHARACTER_MAXIMUM_LENGTH
        FROM information_schema.columns
        WHERE table_schema = DATABASE()
          AND table_name = %s
          AND CHARACTER_MAXIMUM_LENGTH IS NOT NULL
        """,
        (table_name,),
    )
    return {str(col): int(max_len) for col, max_len in cursor.fetchall() if max_len and int(max_len) > 0}


def clamp_records_to_table(cursor, records: list[tuple], columns: list[str], table_name: str) -> list[tuple]:
    """Truncate any string value exceeding its MySQL column max length to prevent Error 1406."""
    limits = _get_table_char_limits(cursor, table_name)
    col_limits = [limits.get(str(c).lower()) for c in columns]
    if not any(col_limits):
        return records
    out: list[tuple] = []
    for rec in records:
        changed = False
        vals = list(rec)
        for idx, limit in enumerate(col_limits):
            if limit is not None and vals[idx] is not None and not isinstance(vals[idx], (int, float, Decimal, date, datetime)):
                s_val = vals[idx] if isinstance(vals[idx], str) else str(vals[idx])
                if len(s_val) > limit:
                    vals[idx] = s_val[:limit]
                    changed = True
        out.append(tuple(vals) if changed else rec)
    return out


def _ensure_omni_column_widths(cursor, conn) -> None:
    """Ensure store_code and sitecode on one_click_omni_orders allow up to 255 chars."""
    limits = _get_table_char_limits(cursor, OMNI_TABLE)
    alters = []
    for col in ("store_code", "sitecode"):
        if col in limits and limits[col] < 255:
            alters.append(f"MODIFY COLUMN `{col}` VARCHAR(255) DEFAULT NULL")
    if alters:
        alter_body = ", ".join(alters)
        try:
            cursor.execute(f"ALTER TABLE `{OMNI_TABLE}` {alter_body}, ALGORITHM=INPLACE, LOCK=NONE")
        except Exception:
            cursor.execute(f"ALTER TABLE `{OMNI_TABLE}` {alter_body}")
        conn.commit()


def _hris_aliases() -> dict[str, str]:
    return {
        "employee_code": "employee_code",
        "employee_code_": "employee_code",
        "employeecode": "employee_code",
        "emp_code": "employee_code",
        "empcode": "employee_code",
        "emp_id": "employee_code",
        "empid": "employee_code",
        "employee_id": "employee_code",
        "employeeid": "employee_code",
        "code": "employee_code",
        "staff_id": "employee_code",
        "staff_code": "employee_code",
        "user_id": "employee_code",
        "employment_status": "employment_status",
        "status": "employment_status",
        "emp_status": "employment_status",
        "active_status": "employment_status",
        "employee_name": "employee_name",
        "employeename": "employee_name",
        "emp_name": "employee_name",
        "empname": "employee_name",
        "name": "employee_name",
        "full_name": "employee_name",
        "fullname": "employee_name",
        "staff_name": "employee_name",
        "firstname": "firstname",
        "first_name": "firstname",
        "fname": "firstname",
        "lastname": "lastname",
        "last_name": "lastname",
        "lname": "lastname",
        "surname": "lastname",
        "vertical": "vertical",
        "business_vertical": "vertical",
        "division": "vertical",
        "department": "department",
        "dept": "department",
        "department_name": "department",
        "dept_name": "department",
        "zone": "zone",
        "region_zone": "zone",
        "store": "store",
        "store_name": "store",
        "storename": "store",
        "store_code": "store",
        "storecode": "store",
        "site": "store",
        "site_name": "store",
        "sitename": "store",
        "site_code": "store",
        "sitecode": "store",
        "location": "store",
        "store_location": "store",
        "official_email_address": "official_email_address",
        "official_email": "official_email_address",
        "email": "official_email_address",
        "email_id": "official_email_address",
        "official_email_id": "official_email_address",
        "work_email": "official_email_address",
        "joining_date": "joining_date",
        "joiningdate": "joining_date",
        "doj": "joining_date",
        "date_of_joining": "joining_date",
        "date_of_join": "joining_date",
        "dateofjoining": "joining_date",
        "dateofjoin": "joining_date",
        "join_date": "joining_date",
        "joindate": "joining_date",
        "designation_name": "designation_name",
        "designation": "designation_name",
        "role": "designation_name",
        "position": "designation_name",
        "title": "designation_name",
        "job_title": "designation_name",
        "mobile_number": "mobile_number",
        "mobile": "mobile_number",
        "phone": "mobile_number",
        "contact": "mobile_number",
        "contact_number": "mobile_number",
        "phone_number": "mobile_number",
    }


def _omni_aliases() -> dict[str, str]:
    return {
        "orderid": "orderid",
        "order_id": "orderid",
        "orderno": "orderid",
        "order_no": "orderid",
        "order_number": "orderid",
        "suborderid": "suborderid",
        "sub_order_id": "suborderid",
        "suborderno": "suborderid",
        "sub_order_no": "suborderid",
        "delivery_rto_date": "delivery_rto_date",
        "delivery_rto_date_": "delivery_rto_date",
        "rto_date": "delivery_rto_date",
        "delivery_date": "delivery_rto_date",
        "employee_code": "employee_code",
        "emp_code": "employee_code",
        "empcode": "employee_code",
        "empid": "employee_code",
        "employee_id": "employee_code",
        "staff_id": "employee_code",
        "code": "employee_code",
        "uiproduct_id": "uiproduct_id",
        "unique_item_id": "unique_item_id",
        "item_cart_discount": "item_cart_discount",
        "cart_discount": "item_cart_discount",
        "discount": "item_cart_discount",
        "vendor_delivery_date1": "vendor_delivery_date1",
        "vendor_delivery_date2": "vendor_delivery_date2",
        "store": "store",
        "store_name": "store",
        "storename": "store",
        "store_code": "store_code",
        "storecode": "store_code",
        "site_name": "site_name",
        "sitename": "site_name",
        "site": "site_name",
        "sitecode": "sitecode",
        "site_code": "sitecode",
        "gmv": "gmv",
        "gross_merchandise_value": "gmv",
        "selling_price": "selling_price",
        "sellingprice": "selling_price",
        "sp": "selling_price",
        "price": "selling_price",
        "order_commit_time": "order_commit_time",
        "commit_time": "order_commit_time",
        "order_timestamp": "order_timestamp",
        "order_time": "order_timestamp",
        "order_date": "order_timestamp",
        "invoicedate": "invoicedate",
        "invoice_date": "invoicedate",
        "manifestdate": "manifestdate",
        "manifest_date": "manifestdate",
        "first_attempt_date": "first_attempt_date",
        "first_attempt": "first_attempt_date",
    }


def _target_aliases() -> dict[str, str]:
    return {
        "zone": "zone",
        "region": "region",
        "site_name": "site_name",
        "sitename": "site_name",
        "site": "site_name",
        "site_code": "site_name",
        "sitecode": "site_name",
        "store": "store",
        "store_name": "store",
        "storename": "store",
        "store_code": "store",
        "type": "type",
        "store_type": "type",
        "storetype": "type",
        "category": "category",
        "store_category": "category",
        "month_target": "month_target",
        "monthly_target": "month_target",
        "target": "month_target",
        "monthtarget": "month_target",
        "target_amount": "month_target",
        "monthlytarget": "month_target",
        "store_target": "month_target",
        "target_value": "month_target",
    }


def _store_master_aliases() -> dict[str, str]:
    return {
        "site_code": "site_code",
        "sitecode": "site_code",
        "site_id": "site_code",
        "siteid": "site_code",
        "store_code": "site_code",
        "storecode": "site_code",
        "store_id": "site_code",
        "storeid": "site_code",
        "store_no": "site_code",
        "storeno": "site_code",
        "site_no": "site_code",
        "siteno": "site_code",
        "code": "site_code",
        "store_name": "store_name",
        "storename": "store_name",
        "site_name": "store_name",
        "sitename": "store_name",
        "store": "store_name",
        "name": "store_name",
        "region": "region",
        "region_name": "region",
        "zone": "zone",
        "zone_name": "zone",
        "store_type": "store_type",
        "storetype": "store_type",
        "type": "store_type",
        "doo": "doo",
        "date_of_opening": "doo",
        "date_of_open": "doo",
        "opening_date": "doo",
        "open_date": "doo",
        "dateofopening": "doo",
        "dateofopen": "doo",
        "store_doo": "doo",
        "store_grade": "store_grade",
        "storegrade": "store_grade",
        "grade": "store_grade",
        "tier": "tier",
        "store_tier": "tier",
        "tier_type": "tier",
        "asm_code": "asm_code",
        "asmcode": "asm_code",
        "asm_id": "asm_code",
        "asmid": "asm_code",
        "asm_emp_code": "asm_code",
        "asm_name": "asm_name",
        "asmname": "asm_name",
        "asm": "asm_name",
        "sm_code": "sm_code",
        "smcode": "sm_code",
        "sm_id": "sm_code",
        "smid": "sm_code",
        "sm_emp_code": "sm_code",
        "sm_name": "sm_name",
        "smname": "sm_name",
        "sm": "sm_name",
        "rm_code": "rm_code",
        "rmcode": "rm_code",
        "rm_id": "rm_code",
        "rmid": "rm_code",
        "rm_emp_code": "rm_code",
        "rm_name": "rm_name",
        "rmname": "rm_name",
        "rm": "rm_name",
        "rom_code": "rom_code",
        "romcode": "rom_code",
        "rom_id": "rom_code",
        "romid": "rom_code",
        "rom_emp_code": "rom_code",
        "rom": "rom",
        "rom_name": "rom",
        "romname": "rom",
        "zbh_code": "zbh_code",
        "zbhcode": "zbh_code",
        "zbh_id": "zbh_code",
        "zbhid": "zbh_code",
        "zbh_emp_code": "zbh_code",
        "zbh_name": "zbh_name",
        "zbhname": "zbh_name",
        "zbh": "zbh_name",
    }


def import_hris_ecom(uploaded_file) -> dict[str, int]:
    """
    Import HRIS_ECOM. Existing employee rows are updated by employee_code.
    If duplicate employee codes exist in the file, the record with the latest
    Date of Joining is preserved and older duplicates are discarded.
    """
    df = _read_upload(uploaded_file)
    df = _prepare_columns(df, HRIS_COLUMNS, _hris_aliases(), required_columns=["employee_code"])

    df["employee_code"] = _clean_employee_code_series(df["employee_code"])
    df = df[df["employee_code"].notna()].copy()
    if df.empty:
        raise ValueError("No valid Employee Code values were found.")

    for col in HRIS_COLUMNS:
        if col == "employee_code":
            continue
        if col in HRIS_DATE_COLUMNS:
            df[col] = _clean_date_series(df[col])
        else:
            df[col] = _clean_text_series(df[col])

    # Deduplicate employee codes: keep the one with the latest Date of Joining
    initial_count = len(df)
    df["_sort_doj"] = pd.to_datetime(df["joining_date"], errors="coerce")
    df = df.sort_values(by=["employee_code", "_sort_doj"], ascending=[True, True], na_position="first")
    df = df.drop_duplicates(subset=["employee_code"], keep="last").drop(columns=["_sort_doj"]).copy()
    duplicates_removed = initial_count - len(df)

    records = _to_records(df, HRIS_COLUMNS)
    placeholders = ", ".join(["%s"] * len(HRIS_COLUMNS))
    updates = ", ".join(
        f"`{c}` = VALUES(`{c}`)" for c in HRIS_COLUMNS if c != "employee_code"
    )
    sql = (
        f"INSERT INTO `{HRIS_TABLE}` "
        f"({', '.join(f'`{c}`' for c in HRIS_COLUMNS)}) "
        f"VALUES ({placeholders}) ON DUPLICATE KEY UPDATE {updates}"
    )

    conn = _connection()
    try:
        cur = conn.cursor()
        _assert_table_exists(cur, HRIS_TABLE)
        records = clamp_records_to_table(cur, records, HRIS_COLUMNS, HRIS_TABLE)
        for batch in _chunks(records, size=2000):
            cur.executemany(sql, batch)
        conn.commit()
        return {
            "rows_read": initial_count,
            "rows_imported": len(records),
            "duplicates_removed": duplicates_removed,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def import_omni_orders(uploaded_file, replace_existing: bool = False) -> dict[str, int]:
    """
    Import Omni Orders rows and validate employee_code against HRIS_ECOM.
    By default this appends rows. Set replace_existing=True only when the uploaded
    file is a full replacement snapshot, not a partial/monthly append.
    """
    df = _read_upload(uploaded_file)
    df = _prepare_columns(df, OMNI_COLUMNS, _omni_aliases(), required_columns=["orderid"])

    df["employee_code"] = _clean_employee_code_series(df["employee_code"])
    for col in OMNI_COLUMNS:
        if col == "employee_code":
            continue
        if col in OMNI_DATETIME_COLUMNS:
            df[col] = _clean_datetime_series(df[col])
        elif col in OMNI_DATE_TEXT_COLUMNS:
            df[col] = _clean_text_series(df[col])
        elif col in OMNI_NUMERIC_COLUMNS:
            df[col] = _clean_decimal_series(df[col])
        else:
            df[col] = _clean_text_series(df[col])

    # Clean employee codes; treat empty/NaN values as None
    df.loc[df["employee_code"].isna(), "employee_code"] = None

    conn = _connection()
    try:
        cur = conn.cursor()
        _assert_table_exists(cur, HRIS_TABLE)
        _assert_table_exists(cur, OMNI_TABLE)

        # Distinct valid string employee codes to check against HRIS
        codes = sorted({
            str(c).strip()
            for c in df["employee_code"].dropna()
            if not pd.isna(c)
            and str(c).strip()
            and str(c).strip().lower() not in {"nan", "none", "null", "nat"}
        })
        missing_codes = []
        if codes:
            for code_batch in _chunks([(c,) for c in codes], 1000):
                placeholders = ",".join(["%s"] * len(code_batch))
                cur.execute(
                    f"SELECT employee_code FROM `{HRIS_TABLE}` "
                    f"WHERE employee_code IN ({placeholders})",
                    [x[0] for x in code_batch],
                )
                found = {str(row[0]).strip() for row in cur.fetchall()}
                missing_codes.extend(code for code in [x[0] for x in code_batch] if code not in found)

        unmatched_count = 0
        if missing_codes:
            # If 100% of employee codes fail to match, file may be wrong
            if len(missing_codes) == len(codes) and len(codes) > 0:
                preview = ", ".join(missing_codes[:20])
                suffix = " ..." if len(missing_codes) > 20 else ""
                raise ValueError(
                    f"None of the {len(missing_codes)} Employee Code value(s) in Omni Orders "
                    f"exist in {HRIS_TABLE}: {preview}{suffix}. "
                    "Please verify that the correct HRIS_ECOM file was imported first."
                )
            # Unlinked employee codes are set to None (NULL in MySQL) so the foreign key constraint succeeds
            missing_set = set(missing_codes)
            mask_unmatched = df["employee_code"].astype(str).str.strip().isin(missing_set)
            unmatched_count = int(mask_unmatched.sum())
            df.loc[mask_unmatched, "employee_code"] = None

        # Build records after unlinked employee codes have been set to NULL
        _ensure_omni_column_widths(cur, conn)
        records = _to_records(df, OMNI_COLUMNS)
        records = clamp_records_to_table(cur, records, OMNI_COLUMNS, OMNI_TABLE)

        if replace_existing:
            cur.execute(f"DELETE FROM `{OMNI_TABLE}`")

        placeholders = ", ".join(["%s"] * len(OMNI_COLUMNS))
        sql = (
            f"INSERT INTO `{OMNI_TABLE}` "
            f"({', '.join(f'`{c}`' for c in OMNI_COLUMNS)}) "
            f"VALUES ({placeholders})"
        )
        for batch in _chunks(records, size=2000):
            cur.executemany(sql, batch)

        conn.commit()
        return {
            "rows_read": len(df),
            "rows_imported": len(records),
            "unmatched_employee_codes": unmatched_count,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def import_monthly_store_target(uploaded_file, replace_existing: bool = True) -> dict[str, int]:
    """
    Import monthly store target records into one_click_monthly_store_target.
    By default replaces existing rows in the table.
    """
    df = _read_upload(uploaded_file)
    df = _prepare_columns(df, TARGET_COLUMNS, _target_aliases(), required_columns=["month_target"])

    for col in TARGET_COLUMNS:
        if col in TARGET_NUMERIC_COLUMNS:
            df[col] = _clean_decimal_series(df[col])
        else:
            df[col] = _clean_text_series(df[col])

    # Filter out empty rows where month_target, store, and site_name are all empty
    valid_rows = df["month_target"].notna() | df["store"].notna() | df["site_name"].notna()
    df = df[valid_rows].copy()
    if df.empty:
        raise ValueError("No valid store target rows found in the uploaded file.")

    records = _to_records(df, TARGET_COLUMNS)

    conn = _connection()
    try:
        cur = conn.cursor()
        _assert_table_exists(cur, TARGET_TABLE)
        records = clamp_records_to_table(cur, records, TARGET_COLUMNS, TARGET_TABLE)

        if replace_existing:
            cur.execute(f"TRUNCATE TABLE `{TARGET_TABLE}`")

        placeholders = ", ".join(["%s"] * len(TARGET_COLUMNS))
        sql = (
            f"INSERT INTO `{TARGET_TABLE}` "
            f"({', '.join(f'`{c}`' for c in TARGET_COLUMNS)}) "
            f"VALUES ({placeholders})"
        )
        for batch in _chunks(records, size=2000):
            cur.executemany(sql, batch)

        conn.commit()
        return {
            "rows_read": len(df),
            "rows_imported": len(records),
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def import_store_master(uploaded_file, replace_existing: bool = False) -> dict[str, int]:
    """
    Import Store Master records into one_click_store_master.
    Updates existing records on duplicate site_code by default, or truncates if replace_existing=True.
    """
    df = _read_upload(uploaded_file)
    aliases = _store_master_aliases()
    norm_cols = [_normalise_header(c) for c in df.columns]
    mapped_cols = {aliases.get(c, c) for c in norm_cols}

    req_cols = ["site_code"] if "site_code" in mapped_cols else ["store_name"]
    df = _prepare_columns(df, STORE_MASTER_COLUMNS, aliases, required_columns=req_cols)

    if df["site_code"].isna().all() and df["store_name"].notna().any():
        df["site_code"] = df["store_name"]

    df["site_code"] = _clean_employee_code_series(df["site_code"])
    df = df[df["site_code"].notna()].copy()
    if df.empty:
        raise ValueError("No valid site_code values were found in the Store Master file.")

    for col in STORE_MASTER_COLUMNS:
        if col == "site_code":
            continue
        if col in STORE_MASTER_DATE_COLUMNS:
            df[col] = _clean_date_series(df[col])
        elif col in STORE_MASTER_CODE_COLUMNS:
            df[col] = _clean_employee_code_series(df[col])
        else:
            df[col] = _clean_text_series(df[col])

    initial_count = len(df)
    df = df.drop_duplicates(subset=["site_code"], keep="last").copy()
    duplicates_removed = initial_count - len(df)

    records = _to_records(df, STORE_MASTER_COLUMNS)

    conn = _connection()
    try:
        cur = conn.cursor()
        cur.execute(CREATE_STORE_MASTER_TABLE_SQL)
        _assert_table_exists(cur, STORE_MASTER_TABLE)
        records = clamp_records_to_table(cur, records, STORE_MASTER_COLUMNS, STORE_MASTER_TABLE)

        if replace_existing:
            cur.execute(f"TRUNCATE TABLE `{STORE_MASTER_TABLE}`")

        placeholders = ", ".join(["%s"] * len(STORE_MASTER_COLUMNS))
        updates = ", ".join(
            f"`{c}` = VALUES(`{c}`)" for c in STORE_MASTER_COLUMNS if c != "site_code"
        )
        sql = (
            f"INSERT INTO `{STORE_MASTER_TABLE}` "
            f"({', '.join(f'`{c}`' for c in STORE_MASTER_COLUMNS)}) "
            f"VALUES ({placeholders}) ON DUPLICATE KEY UPDATE {updates}"
        )
        for batch in _chunks(records, size=2000):
            cur.executemany(sql, batch)

        conn.commit()
        return {
            "rows_read": initial_count,
            "rows_imported": len(records),
            "duplicates_removed": duplicates_removed,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def validate_one_click_file(uploaded_file, file_type: str) -> tuple[bool, str]:
    if uploaded_file is None:
        return False, "File not selected."
    try:
        # Fast header validation: only read first 5 rows to check column existence
        df = _read_upload(uploaded_file, nrows=5)
        if file_type == "HRIS":
            df = _prepare_columns(df, HRIS_COLUMNS, _hris_aliases(), required_columns=["employee_code"])
            return True, "Valid HRIS file header (Employee Code detected)."
        elif file_type == "OMNI":
            df = _prepare_columns(df, OMNI_COLUMNS, _omni_aliases(), required_columns=["orderid"])
            return True, "Valid Omni Orders file header (Order ID detected)."
        elif file_type == "TARGET":
            df = _prepare_columns(df, TARGET_COLUMNS, _target_aliases(), required_columns=["month_target"])
            return True, "Valid Monthly Store Target file header (Month Target detected)."
        elif file_type == "STORE_MASTER":
            aliases = _store_master_aliases()
            norm_cols = [_normalise_header(c) for c in df.columns]
            mapped_cols = {aliases.get(c, c) for c in norm_cols}
            req_cols = ["site_code"] if "site_code" in mapped_cols else ["store_name"]
            df = _prepare_columns(df, STORE_MASTER_COLUMNS, aliases, required_columns=req_cols)
            return True, "Valid Store Master file header (" + ("Site Code" if "site_code" in mapped_cols else "Store Name") + " detected)."
        return True, "Valid file header."
    except Exception as exc:
        return False, str(exc)


def render_month_year_selector(
    label: str = "Incentive Month",
    key: str = "incentive_month",
    default_date: date | None = None,
) -> date:
    """
    Render a Month-Year selector dropdown displaying 'Month Name - Year' (e.g., 'October - 2026')
    instead of DD/MM/YYYY. Returns a date object set to the 1st of the selected month.
    """
    today = default_date or date.today().replace(day=1)
    options: list[date] = []
    for y in range(today.year - 3, today.year + 1):
        for m in range(1, 13):
            d = date(y, m, 1)
            if d <= today:
                options.append(d)
    options.sort(reverse=True)
    idx = options.index(today) if today in options else 0
    return st.selectbox(
        label,
        options=options,
        index=idx,
        format_func=lambda d: d.strftime("%B - %Y"),
        key=key,
    )


def render_one_click_importer() -> None:
    """Render separate upload panels for the 1_Click input files."""
    month = render_month_year_selector("Incentive Month", key="one_click_month")

    from upload_templates import get_upload_template
    col1, col2, col3, col4 = st.columns(4, gap="medium")

    with col1:
        st.markdown("#### 1. HRIS_ECOM")
        hris_file = st.file_uploader(
            "Choose HRIS_ECOM file",
            type=["xlsx", "xls", "xlsm", "csv"],
            key="one_click_hris_upload",
        )
        fn, data, mime = get_upload_template("hris")
        st.download_button("Download HRIS_ECOM Template", data=data, file_name=fn, mime=mime, key="dl_tpl_oc_hris", use_container_width=False)

    with col2:
        st.markdown("#### 2. Omni Orders Report")
        omni_file = st.file_uploader(
            "Choose Omni Orders file",
            type=["xlsx", "xls", "xlsm", "csv"],
            key="one_click_omni_upload",
        )
        fn, data, mime = get_upload_template("omni_orders")
        st.download_button("Download Omni Orders Report Template", data=data, file_name=fn, mime=mime, key="dl_tpl_oc_omni", use_container_width=False)

    with col3:
        st.markdown("#### 3. Monthly Store Target")
        target_file = st.file_uploader(
            "Choose Monthly Target file",
            type=["xlsx", "xls", "xlsm", "csv"],
            key="one_click_target_upload",
        )
        fn, data, mime = get_upload_template("monthly_store_target")
        st.download_button("Download Monthly Store Target Template", data=data, file_name=fn, mime=mime, key="dl_tpl_oc_target", use_container_width=False)

    with col4:
        st.markdown("#### 4. Store Master")
        store_master_file = st.file_uploader(
            "Choose Store Master file",
            type=["xlsx", "xls", "xlsm", "csv"],
            key="one_click_store_master_upload",
        )
        fn, data, mime = get_upload_template("one_click_store_master")
        st.download_button("Download Store Master Template", data=data, file_name=fn, mime=mime, key="dl_tpl_oc_sm", use_container_width=False)

    # Render interactive dynamic slabs configuration
    from one_click_incentive_calculator import render_slabs_editor_ui
    store_slabs, rm_slabs = render_slabs_editor_ui()

    b1, b2 = st.columns(2)
    with b1:
        validate_clicked = st.button("Validate Files", key="one_click_validate", type="primary", use_container_width=True)
    with b2:
        run_clicked = st.button("Validate + Run Monthly Incentive", key="one_click_run", use_container_width=True)

    if validate_clicked or run_clicked:
        results = []
        if hris_file is not None:
            ok, msg = validate_one_click_file(hris_file, "HRIS")
            results.append({"File": "1. HRIS_ECOM", "Status": "OK" if ok else "ERROR", "Message": msg})
        else:
            results.append({"File": "1. HRIS_ECOM", "Status": "MISSING", "Message": "File not selected."})

        if omni_file is not None:
            ok, msg = validate_one_click_file(omni_file, "OMNI")
            results.append({"File": "2. Omni Orders Report", "Status": "OK" if ok else "ERROR", "Message": msg})
        else:
            results.append({"File": "2. Omni Orders Report", "Status": "MISSING", "Message": "File not selected."})

        if target_file is not None:
            ok, msg = validate_one_click_file(target_file, "TARGET")
            results.append({"File": "3. Monthly Store Target", "Status": "OK" if ok else "ERROR", "Message": msg})
        else:
            results.append({"File": "3. Monthly Store Target", "Status": "MISSING", "Message": "File not selected."})

        if store_master_file is not None:
            ok, msg = validate_one_click_file(store_master_file, "STORE_MASTER")
            results.append({"File": "4. Store Master", "Status": "OK" if ok else "ERROR", "Message": msg})
        else:
            results.append({"File": "4. Store Master", "Status": "MISSING", "Message": "File not selected."})

        st.session_state.one_click_validation = pd.DataFrame(results)

    val_df = st.session_state.get("one_click_validation")
    if val_df is not None:
        st.dataframe(val_df, use_container_width=True, hide_index=True, row_height=24)
        if validate_clicked and not run_clicked:
            if any(r["Status"] == "OK" for r in val_df.to_dict("records")):
                st.info("ℹ️ Validation successful! Click **Validate + Run Monthly Incentive** to write and save rows into MySQL.")

    if run_clicked:
        st.session_state.active_one_click_store_slabs = store_slabs
        st.session_state.active_one_click_rm_slabs = rm_slabs
        if val_df is None or not any(r["Status"] == "OK" for r in val_df.to_dict("records")):
            st.error("Please provide at least one valid 1Click file to proceed.")
        else:
            progress_bar = st.progress(0, text="Initializing 1Click monthly incentive data processing...")
            try:
                if store_master_file is not None:
                    progress_bar.progress(15, text="Processing & importing Store Master records...")
                    res_store = import_store_master(store_master_file)
                    if res_store.get("duplicates_removed", 0) > 0:
                        st.success(
                            f"✅ Store Master imported successfully: {res_store['rows_imported']:,} stores "
                            f"(resolved {res_store['duplicates_removed']:,} duplicates)."
                        )
                    else:
                        st.success(f"✅ Store Master imported successfully: {res_store['rows_imported']:,} rows.")

                if hris_file is not None:
                    progress_bar.progress(35, text="Processing & importing HRIS_ECOM records...")
                    res_hris = import_hris_ecom(hris_file)
                    if res_hris.get("duplicates_removed", 0) > 0:
                        st.success(
                            f"✅ HRIS_ECOM imported successfully: {res_hris['rows_imported']:,} unique employees "
                            f"(kept latest Date of Joining; resolved {res_hris['duplicates_removed']:,} duplicates)."
                        )
                    else:
                        st.success(f"✅ HRIS_ECOM imported successfully: {res_hris['rows_imported']:,} rows.")

                if omni_file is not None:
                    progress_bar.progress(65, text="Validating & importing Omni Orders records...")
                    res_omni = import_omni_orders(omni_file, replace_existing=False)
                    if res_omni.get("unmatched_employee_codes", 0) > 0:
                        st.success(
                            f"✅ Omni Orders imported successfully: {res_omni['rows_imported']:,} rows "
                            f"({res_omni['unmatched_employee_codes']:,} orders with unlinked employee codes set to NULL)."
                        )
                    else:
                        st.success(f"✅ Omni Orders imported successfully: {res_omni['rows_imported']:,} rows.")

                if target_file is not None:
                    progress_bar.progress(85, text="Processing & importing Monthly Store Target records...")
                    res_target = import_monthly_store_target(target_file, replace_existing=True)
                    st.success(f"✅ Monthly Store Target imported successfully: {res_target['rows_imported']:,} rows.")

                progress_bar.progress(90, text="Calculating & saving 1Click incentive results...")
                from one_click_incentive_calculator import (
                    load_and_process_all_1click_data,
                    prepare_1click_display_df,
                    save_1click_results_to_db,
                )
                m_str = month.strftime("%B %Y")
                merged_df, _, _, _ = load_and_process_all_1click_data(
                    incentive_month=m_str, store_slabs=store_slabs, rm_slabs=rm_slabs
                )
                display_df = prepare_1click_display_df(
                    merged_df, month_name=m_str, store_slabs=store_slabs, rm_slabs=rm_slabs
                )
                save_1click_results_to_db(display_df, m_str)

                progress_bar.progress(100, text="1Click monthly incentive processing complete!")
                st.session_state.one_click_validation = None
                st.cache_data.clear()
            except Exception as exc:
                progress_bar.empty()
                st.error(f"1Click processing error: {exc}")

