"""
SnapUp data importer for the SnapUp Sales File.

Place this file beside app.py and config.py.
It reuses DB_CONFIG from config.py and does NOT touch PRERNA/DHOOM or 1Click logic.

Expected MySQL table (auto-created on first import):
  - snapup_sales            -- raw sales rows from the SnapUp Sales File

Shared tables (created by one_click_importer.py, reused here):
  - one_click_hris_ecom     -- shared HRIS data
  - one_click_store_master  -- shared Store Master data

Usage from Streamlit:
    from snapup_importer import render_snapup_importer
    render_snapup_importer()

Can also be imported by other modules:
    import_snapup_sales(uploaded_file, month_name, replace_existing=True)
    validate_snapup_file(uploaded_file)
"""

from __future__ import annotations

import re
from typing import Any

import mysql.connector
import pandas as pd
import streamlit as st

try:
    from config import DB_CONFIG
except ImportError as exc:
    raise ImportError(
        "Could not import DB_CONFIG from config.py. "
        "Keep snapup_importer.py beside your existing config.py."
    ) from exc


# ---------------------------------------------------------------------------
# Table / column constants
# ---------------------------------------------------------------------------

SNAPUP_SALES_TABLE = "snapup_sales"
BATCH_SIZE = 1000

# Canonical snake_case column names for the snapup_sales table.
# Order matches the column list supplied by the user (with month_name prepended).
SNAPUP_SALES_COLUMNS: list[str] = [
    "month_name",            # added: incentive month so data is per-month
    "udfstring01",
    "qty",
    "amount",
    "tax_amount_sum",
    "margin_after_tax",
    "cogs",
    "promo_amount_sum",
    "total_discount_amount_sum",
    "division_group",
    "division",
    "source_zone",
    "section",
    "department",
    "source_short_name",
    "brand",
    "article_code",
    "article_name",
    "item_code",
    "barcode",
    "bill_no",
    "salesperson",
    "salesperson_no",
    "desc1",
    "rsp",
    "online_offline",
    "concat",
    "concat_sheet_department",
    "concat_sheet_group",
    "store_target",
]

# Numeric columns that should be cast to DECIMAL in the DB
SNAPUP_NUMERIC_COLUMNS: set[str] = {
    "qty",
    "amount",
    "tax_amount_sum",
    "margin_after_tax",
    "cogs",
    "promo_amount_sum",
    "total_discount_amount_sum",
    "rsp",
    "store_target",
}

# ---------------------------------------------------------------------------
# DDL -- auto-created on first import
# ---------------------------------------------------------------------------

CREATE_SNAPUP_SALES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS snapup_sales (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    month_name      VARCHAR(20)  NOT NULL,
    udfstring01     VARCHAR(255) DEFAULT NULL,
    qty             DECIMAL(18,4) DEFAULT NULL,
    amount          DECIMAL(18,4) DEFAULT NULL,
    tax_amount_sum  DECIMAL(18,4) DEFAULT NULL,
    margin_after_tax DECIMAL(18,4) DEFAULT NULL,
    cogs            DECIMAL(18,4) DEFAULT NULL,
    promo_amount_sum DECIMAL(18,4) DEFAULT NULL,
    total_discount_amount_sum DECIMAL(18,4) DEFAULT NULL,
    division_group  VARCHAR(255) DEFAULT NULL,
    division        VARCHAR(255) DEFAULT NULL,
    source_zone     VARCHAR(255) DEFAULT NULL,
    section         VARCHAR(255) DEFAULT NULL,
    department      VARCHAR(255) DEFAULT NULL,
    source_short_name VARCHAR(255) DEFAULT NULL,
    brand           VARCHAR(255) DEFAULT NULL,
    article_code    VARCHAR(100) DEFAULT NULL,
    article_name    VARCHAR(500) DEFAULT NULL,
    item_code       VARCHAR(100) DEFAULT NULL,
    barcode         VARCHAR(100) DEFAULT NULL,
    bill_no         VARCHAR(100) DEFAULT NULL,
    salesperson     VARCHAR(255) DEFAULT NULL,
    salesperson_no  VARCHAR(100) DEFAULT NULL,
    desc1           VARCHAR(500) DEFAULT NULL,
    rsp             DECIMAL(18,4) DEFAULT NULL,
    online_offline  VARCHAR(50)  DEFAULT NULL,
    concat          VARCHAR(500) DEFAULT NULL,
    concat_sheet_department VARCHAR(255) DEFAULT NULL,
    concat_sheet_group      VARCHAR(255) DEFAULT NULL,
    store_target    DECIMAL(18,4) DEFAULT NULL,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_snapup_month    (month_name),
    INDEX idx_snapup_bill_no  (bill_no),
    INDEX idx_snapup_brand    (brand),
    INDEX idx_snapup_article  (article_code),
    INDEX idx_snapup_zone     (source_zone),
    INDEX idx_snapup_division (division)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;
"""


# ---------------------------------------------------------------------------
# Header normalisation helpers
# ---------------------------------------------------------------------------

def _normalise_header(value: Any) -> str:
    """Normalise a spreadsheet column heading to a clean snake_case token."""
    text = str(value).strip().lower()
    text = text.replace("&", "and")
    text = re.sub(r"[/\-]+", "_", text)
    text = re.sub(r"[^a-z0-9_.]+", "_", text)
    text = re.sub(r"_+", "_", text)
    return text.strip("_")


def _snapup_sales_aliases() -> dict[str, str]:
    """
    Map every plausible raw spreadsheet heading to its canonical DB column.
    Keys are normalised versions of what might appear in the actual file headers.
    """
    return {
        "udfstring01": "udfstring01",
        "udf_string01": "udfstring01",
        "qty": "qty",
        "quantity": "qty",
        "amount": "amount",
        "tax_amount_sum": "tax_amount_sum",
        "tax_amount": "tax_amount_sum",
        "taxamountsum": "tax_amount_sum",
        "margin_after_tax": "margin_after_tax",
        "marginaftertax": "margin_after_tax",
        "cogs": "cogs",
        "cost_of_goods_sold": "cogs",
        "promo_amount_sum": "promo_amount_sum",
        "promoamountsum": "promo_amount_sum",
        "promo_amount": "promo_amount_sum",
        "total_discount_amount_sum": "total_discount_amount_sum",
        "totaldiscountamountsum": "total_discount_amount_sum",
        "total_discount_amount": "total_discount_amount_sum",
        "division_group": "division_group",
        "divisiongroup": "division_group",
        "division": "division",
        "source_zone": "source_zone",
        "sourcezone": "source_zone",
        "zone": "source_zone",
        "section": "section",
        "department": "department",
        "dept": "department",
        "source_short_name": "source_short_name",
        "sourceshortname": "source_short_name",
        "short_name": "source_short_name",
        "brand": "brand",
        "article_code": "article_code",
        "articlecode": "article_code",
        "article_name": "article_name",
        "articlename": "article_name",
        "item_code": "item_code",
        "itemcode": "item_code",
        "barcode": "barcode",
        "bill_no": "bill_no",
        "billno": "bill_no",
        "bill_number": "bill_no",
        "salesperson": "salesperson",
        "sales_person": "salesperson",
        "salesperson_no": "salesperson_no",
        "salespersonno": "salesperson_no",
        "salesperson_number": "salesperson_no",
        "desc1": "desc1",
        "description": "desc1",
        "description1": "desc1",
        "rsp": "rsp",
        "retail_selling_price": "rsp",
        "online_offline": "online_offline",
        "onlineoffline": "online_offline",
        "online_or_offline": "online_offline",
        "concat": "concat",
        "concat_sheet_department": "concat_sheet_department",
        "concat_sheet.department": "concat_sheet_department",
        "concatsheetdepartment": "concat_sheet_department",
        "concat_sheet_group": "concat_sheet_group",
        "concat_sheet.group": "concat_sheet_group",
        "concatsheetgroup": "concat_sheet_group",
        "store_target": "store_target",
        "storetarget": "store_target",
    }


# ---------------------------------------------------------------------------
# Internal utilities
# ---------------------------------------------------------------------------

def _db_connection():
    return mysql.connector.connect(**DB_CONFIG)


def _read_upload(uploaded_file, nrows=None):
    """Read Excel or CSV from a Streamlit UploadedFile."""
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
        df = pd.read_excel(BytesIO(content), dtype=object, engine="xlrd", nrows=nrows)
    else:
        try:
            df = pd.read_excel(BytesIO(content), dtype=object, engine="openpyxl", nrows=nrows)
        except Exception:
            df = pd.read_csv(BytesIO(content), dtype=object, encoding="utf-8-sig", nrows=nrows)

    df.columns = [_normalise_header(c) for c in df.columns]
    return df


def _prepare_columns(df, target_columns, aliases, required_columns=None):
    """Rename raw normalised headers to canonical DB column names."""
    rename_map = {}
    for raw_col in df.columns:
        canonical = aliases.get(raw_col)
        if canonical and canonical in target_columns:
            rename_map[raw_col] = canonical

    df = df.rename(columns=rename_map)

    if required_columns:
        missing = [c for c in required_columns if c not in df.columns]
        if missing:
            raise ValueError(
                f"Required column(s) not found in file: {', '.join(missing)}. "
                f"Available (normalised) headers: {', '.join(df.columns.tolist()[:15])}"
            )

    for col in target_columns:
        if col not in df.columns:
            df[col] = None

    return df[target_columns]


def _to_records(df, columns):
    """Convert DataFrame to list of tuples for executemany."""
    import math

    def _clean(val):
        if val is None:
            return None
        if isinstance(val, float):
            if math.isnan(val) or math.isinf(val):
                return None
        s = str(val).strip()
        return None if s in ("", "nan", "None", "NaT", "NaN") else s

    records = []
    for row in df.itertuples(index=False, name=None):
        records.append(tuple(_clean(v) for v in row))
    return records


def _cast_numeric(df, numeric_cols):
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def _assert_table_exists(cur, table_name):
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_name = %s",
        (table_name,),
    )
    count = cur.fetchone()[0]
    if count == 0:
        raise RuntimeError(
            f"Table '{table_name}' does not exist after CREATE TABLE attempt. "
            "Check MySQL user permissions."
        )


# ---------------------------------------------------------------------------
# Public: validate
# ---------------------------------------------------------------------------

def validate_snapup_file(uploaded_file):
    """
    Validate that the uploaded file looks like a SnapUp Sales File.
    Returns (ok: bool, message: str).
    """
    try:
        df = _read_upload(uploaded_file, nrows=5)
    except Exception as exc:
        return False, f"Could not read file: {exc}"

    aliases = _snapup_sales_aliases()
    mapped_cols = set()
    for raw_col in df.columns:
        canonical = aliases.get(raw_col)
        if canonical:
            mapped_cols.add(canonical)

    required_present = {"amount", "bill_no", "salesperson"}
    missing = required_present - mapped_cols
    if missing:
        return False, (
            f"SnapUp Sales File missing expected column(s): "
            f"{', '.join(sorted(missing))}. "
            f"Detected headers (normalised): {', '.join(df.columns.tolist()[:20])}"
        )

    found_count = len(mapped_cols)
    total_expected = len(SNAPUP_SALES_COLUMNS) - 1  # exclude month_name
    return True, (
        f"Valid SnapUp Sales File -- {found_count}/{total_expected} expected columns detected."
    )


# ---------------------------------------------------------------------------
# Public: import
# ---------------------------------------------------------------------------

def import_snapup_sales(uploaded_file, month_name, replace_existing=True):
    """
    Import SnapUp Sales File into snapup_sales table.

    Args:
        uploaded_file: Streamlit UploadedFile object.
        month_name: e.g. "October 2026" -- stored in the month_name column.
        replace_existing: If True, deletes existing rows for this month before inserting.

    Returns:
        dict with keys: rows_imported, rows_deleted
    """
    df = _read_upload(uploaded_file)
    aliases = _snapup_sales_aliases()
    target_cols_no_month = [c for c in SNAPUP_SALES_COLUMNS if c != "month_name"]
    df = _prepare_columns(df, target_cols_no_month, aliases, required_columns=["amount", "bill_no"])
    df = _cast_numeric(df, SNAPUP_NUMERIC_COLUMNS)
    df.insert(0, "month_name", month_name)
    records = _to_records(df, SNAPUP_SALES_COLUMNS)

    rows_deleted = 0
    rows_imported = 0

    conn = _db_connection()
    try:
        cur = conn.cursor()
        cur.execute(CREATE_SNAPUP_SALES_TABLE_SQL)
        _assert_table_exists(cur, SNAPUP_SALES_TABLE)
        try:
            from one_click_importer import clamp_records_to_table
            records = clamp_records_to_table(cur, records, SNAPUP_SALES_COLUMNS, SNAPUP_SALES_TABLE)
        except Exception:
            pass

        if replace_existing:
            cur.execute(
                f"DELETE FROM `{SNAPUP_SALES_TABLE}` WHERE month_name = %s",
                (month_name,),
            )
            rows_deleted = cur.rowcount

        placeholders = ", ".join(["%s"] * len(SNAPUP_SALES_COLUMNS))
        cols_sql = ", ".join(f"`{c}`" for c in SNAPUP_SALES_COLUMNS)
        insert_sql = f"INSERT INTO `{SNAPUP_SALES_TABLE}` ({cols_sql}) VALUES ({placeholders})"

        for i in range(0, len(records), BATCH_SIZE):
            batch = records[i: i + BATCH_SIZE]
            cur.executemany(insert_sql, batch)
            rows_imported += len(batch)

        conn.commit()
        cur.close()
    finally:
        conn.close()

    return {"rows_imported": rows_imported, "rows_deleted": rows_deleted}


# ---------------------------------------------------------------------------
# Public: Streamlit UI renderer (combined 1Click + SnapUp view)
# ---------------------------------------------------------------------------


def _cached_validate_file(file_obj, schema_type: str) -> tuple[bool, str]:
    """Fast cached validation to prevent heavy re-parsing on every Streamlit rerun."""
    if file_obj is None:
        return True, ""
    cache_key = f"val_{schema_type}_{getattr(file_obj, 'name', '')}_{getattr(file_obj, 'size', '')}"
    if cache_key in st.session_state:
        return st.session_state[cache_key]
    if schema_type == "SNAPUP":
        res = validate_snapup_file(file_obj)
    elif schema_type == "APP_STORE_WISE":
        from one_click_app_importer import validate_1click_app_store_wise
        ok, msg, _ = validate_1click_app_store_wise(file_obj)
        res = (ok, msg)
    elif schema_type == "APP_EMP_INSTALL":
        from one_click_app_importer import validate_1click_app_emp_install
        ok, msg, _ = validate_1click_app_emp_install(file_obj)
        res = (ok, msg)
    else:
        from one_click_importer import validate_one_click_file
        res = validate_one_click_file(file_obj, schema_type)
    st.session_state[cache_key] = res
    return res

def render_snapup_importer(mode: str = "ALL") -> None:
    """Delegate to the appropriate scheme upload page based on mode."""
    if mode == "1Click":
        render_1click_upload_page()
    elif mode == "1ClickApp":
        render_1click_app_upload_page()
    elif mode == "SnapUp":
        render_snapup_upload_page()
    else:
        render_1click_upload_page()


def render_1click_upload_page() -> None:
    """Render 1Click File Upload & Run page matching PRERNA/DHOOM layout."""
    from one_click_importer import (
        validate_one_click_file,
        render_month_year_selector,
    )
    from one_click_incentive_calculator import render_slabs_editor_ui

    # Achievement Slabs & Rates editor on the upload and run section
    render_slabs_editor_ui()

    month = render_month_year_selector("Incentive Month", key="1click_upload_month")
    month_str = month.strftime("%B %Y") if month else ""

    files_def = {
        "HRIS (Shared)": {
            "key": "1click_hris",
            "type": "HRIS",
            "template_key": "hris",
            "help": "Shared employee details file across schemes",
        },
        "Store Master (Shared)": {
            "key": "1click_store_master",
            "type": "STORE_MASTER",
            "template_key": "one_click_store_master",
            "help": "Shared store master mapping and leadership hierarchy",
        },
        "Omni Orders Report": {
            "key": "1click_omni",
            "type": "OMNI",
            "template_key": "omni_orders",
            "help": "Raw omni orders report with sales and delivery statuses",
        },
        "Monthly Store Target": {
            "key": "1click_target",
            "type": "TARGET",
            "template_key": "monthly_store_target",
            "help": "Store and region monthly targets file",
        },
    }

    from upload_templates import get_upload_template
    uploaded = {}
    cols = st.columns(2, gap="medium")
    for idx, (label, defn) in enumerate(files_def.items()):
        with cols[idx % 2]:
            uploaded[label] = st.file_uploader(
                label,
                type=["xlsx", "xls", "xlsm", "csv"],
                key=f"upload_1click_{defn['key']}",
                help=defn.get("help"),
            )
            tpl_fn, tpl_bytes, tpl_mime = get_upload_template(defn["template_key"])
            st.download_button(
                f"Download {label} Template",
                data=tpl_bytes,
                file_name=tpl_fn,
                mime=tpl_mime,
                key=f"dl_tpl_1click_{defn['key']}",
                use_container_width=False,
            )

    b1, b2 = st.columns(2)
    with b1:
        validate_clicked = st.button("Validate Files", key="btn_val_1click", type="primary", use_container_width=True)
    with b2:
        run_clicked = st.button("Validate + Run 1Click Incentive", key="btn_run_1click", use_container_width=True)

    if validate_clicked or run_clicked:
        results = []
        for label, defn in files_def.items():
            f = uploaded[label]
            if f is None:
                results.append({"File": label, "Status": "MISSING", "Message": "File not selected."})
            else:
                ok, msg = _cached_validate_file(f, defn["type"])
                results.append({"File": label, "Status": "OK" if ok else "ERROR", "Message": msg})
        st.session_state.upload_1click_validation = pd.DataFrame(results)

    val_df = st.session_state.get("upload_1click_validation")
    if val_df is not None:
        st.dataframe(val_df, use_container_width=True, hide_index=True, row_height=24)

    if run_clicked:
        if val_df is not None and (val_df["Status"] == "ERROR").any():
            st.error("Please fix invalid files before running calculation.")
        else:
            _run_1click_incentive(
                hris_file=uploaded["HRIS (Shared)"],
                store_master_file=uploaded["Store Master (Shared)"],
                omni_file=uploaded["Omni Orders Report"],
                target_file=uploaded["Monthly Store Target"],
                month=month,
                month_str=month_str,
            )


def render_1click_app_upload_page() -> None:
    """Render 1ClickApp File Upload & Run page matching PRERNA/DHOOM layout."""
    import one_click_app_importer
    one_click_app_importer.render_1click_app_upload_page()


def render_snapup_upload_page() -> None:
    """Render SnapUp File Upload & Run page matching PRERNA/DHOOM layout."""
    from one_click_importer import (
        validate_one_click_file,
        render_month_year_selector,
    )

    month = render_month_year_selector("Incentive Month", key="snapup_upload_month")
    month_str = month.strftime("%B %Y") if month else ""

    files_def = {
        "HRIS (Shared)": {
            "key": "snapup_hris",
            "type": "HRIS",
            "template_key": "hris",
            "help": "Shared employee details file across schemes",
        },
        "Store Master (Shared)": {
            "key": "snapup_store_master",
            "type": "STORE_MASTER",
            "template_key": "one_click_store_master",
            "help": "Shared store master mapping and leadership hierarchy",
        },
        "SnapUp Sales File": {
            "key": "snapup_sales",
            "type": "SNAPUP",
            "template_key": "snapup_sales",
            "help": "SnapUp offline sales file for the month",
        },
    }

    from upload_templates import get_upload_template
    uploaded = {}
    cols = st.columns(2, gap="medium")
    for idx, (label, defn) in enumerate(files_def.items()):
        with cols[idx % 2]:
            uploaded[label] = st.file_uploader(
                label,
                type=["xlsx", "xls", "xlsm", "csv"],
                key=f"upload_snapup_{defn['key']}",
                help=defn.get("help"),
            )
            tpl_fn, tpl_bytes, tpl_mime = get_upload_template(defn["template_key"])
            st.download_button(
                f"Download {label} Template",
                data=tpl_bytes,
                file_name=tpl_fn,
                mime=tpl_mime,
                key=f"dl_tpl_snapup_{defn['key']}",
                use_container_width=False,
            )

    b1, b2 = st.columns(2)
    with b1:
        validate_clicked = st.button("Validate Files", key="btn_val_snapup", type="primary", use_container_width=True)
    with b2:
        run_clicked = st.button("Validate + Run SnapUp Incentive", key="btn_run_snapup", use_container_width=True)

    if validate_clicked or run_clicked:
        results = []
        for label, defn in files_def.items():
            f = uploaded[label]
            if f is None:
                results.append({"File": label, "Status": "MISSING", "Message": "File not selected."})
            else:
                ok, msg = _cached_validate_file(f, defn["type"])
                results.append({"File": label, "Status": "OK" if ok else "ERROR", "Message": msg})
        st.session_state.upload_snapup_validation = pd.DataFrame(results)

    val_df = st.session_state.get("upload_snapup_validation")
    if val_df is not None:
        st.dataframe(val_df, use_container_width=True, hide_index=True, row_height=24)

    if run_clicked:
        if val_df is not None and (val_df["Status"] == "ERROR").any():
            st.error("Please fix invalid files before running calculation.")
        else:
            _run_snapup_incentive(
                snapup_sales_file=uploaded["SnapUp Sales File"],
                hris_file=uploaded["HRIS (Shared)"],
                store_master_file=uploaded["Store Master (Shared)"],
                month_str=month_str,
            )


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _run_1click_incentive(hris_file, store_master_file, omni_file, target_file, month, month_str):
    """Import 1Click-specific files then run ONLY 1Click incentive calculator."""
    from one_click_importer import (
        import_hris_ecom,
        import_omni_orders,
        import_monthly_store_target,
        import_store_master,
    )
    from one_click_incentive_calculator import (
        load_and_process_all_1click_data,
        prepare_1click_display_df,
        save_1click_results_to_db,
    )

    progress = st.progress(0, text="Starting 1Click incentive calculation...")
    try:
        store_slabs = st.session_state.get("active_one_click_store_slabs")
        rm_slabs = st.session_state.get("active_one_click_rm_slabs")

        step = 0
        if store_master_file is not None:
            progress.progress(10, text="Importing Store Master...")
            res = import_store_master(store_master_file)
            st.success(f"Store Master: {res['rows_imported']:,} rows.")
            step = 15

        if hris_file is not None:
            progress.progress(max(step, 15), text="Importing HRIS...")
            res = import_hris_ecom(hris_file)
            st.success(f"HRIS: {res['rows_imported']:,} rows.")
            step = 30

        if omni_file is not None:
            progress.progress(max(step, 30), text="Importing Omni Orders...")
            res = import_omni_orders(omni_file, replace_existing=False)
            st.success(f"Omni Orders: {res['rows_imported']:,} rows.")
            step = 55

        if target_file is not None:
            progress.progress(max(step, 55), text="Importing Monthly Store Target...")
            res = import_monthly_store_target(target_file, replace_existing=True)
            st.success(f"Monthly Store Target: {res['rows_imported']:,} rows.")

        progress.progress(75, text="Calculating 1Click incentive results...")
        merged_df_1click, _, _, _ = load_and_process_all_1click_data(
            incentive_month=month_str, store_slabs=store_slabs, rm_slabs=rm_slabs, scheme_name="1Click"
        )
        display_df_1click = prepare_1click_display_df(
            merged_df_1click, month_name=month_str, store_slabs=store_slabs, rm_slabs=rm_slabs, scheme_name="1Click"
        )
        save_1click_results_to_db(display_df_1click, month_str)

        progress.progress(100, text="1Click calculation complete!")
        st.session_state.pop("upload_1click_validation", None)
        st.cache_data.clear()

        tot_1click = float(pd.to_numeric(display_df_1click["Payable Amount"], errors="coerce").fillna(0).sum())
        elig_1click = int((display_df_1click["Eligible/Not Eligible"] == "Eligible").sum())

        st.success(
            f"🎉 **1Click Calculation Completed Successfully!**  \n"
            f"• Records: **{len(display_df_1click):,}**  \n"
            f"• Eligible Employees: **{elig_1click:,}**  \n"
            f"• Total Incentive: **₹{tot_1click:,.0f}**"
        )
        st.info("👉 You can now view the **1Click** report from the sidebar navigation.")
    except Exception as exc:
        progress.empty()
        st.error(f"1Click calculation error: {exc}")


def _run_1click_app_incentive(hris_file, store_master_file, omni_file, target_file, month, month_str):
    """Import 1ClickApp-specific files then run ONLY 1ClickApp incentive calculator."""
    from one_click_importer import (
        import_hris_ecom,
        import_omni_orders,
        import_monthly_store_target,
        import_store_master,
    )
    from one_click_incentive_calculator import (
        load_and_process_all_1click_data,
        prepare_1click_display_df,
        save_1click_results_to_db,
    )

    progress = st.progress(0, text="Starting 1ClickApp incentive calculation...")
    try:
        store_slabs = st.session_state.get("active_one_click_store_slabs")
        rm_slabs = st.session_state.get("active_one_click_rm_slabs")

        step = 0
        if store_master_file is not None:
            progress.progress(10, text="Importing Store Master...")
            res = import_store_master(store_master_file)
            st.success(f"Store Master: {res['rows_imported']:,} rows.")
            step = 15

        if hris_file is not None:
            progress.progress(max(step, 15), text="Importing HRIS...")
            res = import_hris_ecom(hris_file)
            st.success(f"HRIS: {res['rows_imported']:,} rows.")
            step = 30

        if omni_file is not None:
            progress.progress(max(step, 30), text="Importing 1ClickApp Orders...")
            res = import_omni_orders(omni_file, replace_existing=False)
            st.success(f"Orders: {res['rows_imported']:,} rows.")
            step = 55

        if target_file is not None:
            progress.progress(max(step, 55), text="Importing Monthly Store Target...")
            res = import_monthly_store_target(target_file, replace_existing=True)
            st.success(f"Monthly Store Target: {res['rows_imported']:,} rows.")

        progress.progress(75, text="Calculating 1ClickApp incentive results...")
        merged_df_app, _, _, _ = load_and_process_all_1click_data(
            incentive_month=month_str, store_slabs=store_slabs, rm_slabs=rm_slabs, scheme_name="1ClickApp", platform_filter="app_order"
        )
        display_df_app = prepare_1click_display_df(
            merged_df_app, month_name=month_str, store_slabs=store_slabs, rm_slabs=rm_slabs, scheme_name="1ClickApp"
        )
        save_1click_results_to_db(display_df_app, month_str)

        progress.progress(100, text="1ClickApp calculation complete!")
        st.session_state.pop("upload_1clickapp_validation", None)
        st.cache_data.clear()

        tot_app = float(pd.to_numeric(display_df_app["Payable Amount"], errors="coerce").fillna(0).sum())
        elig_app = int((display_df_app["Eligible/Not Eligible"] == "Eligible").sum())

        st.success(
            f"🎉 **1ClickApp Calculation Completed Successfully!**  \n"
            f"• Records: **{len(display_df_app):,}**  \n"
            f"• Eligible Employees: **{elig_app:,}**  \n"
            f"• Total Incentive: **₹{tot_app:,.0f}**"
        )
        st.info("👉 You can now view the **1ClickApp** report from the sidebar navigation.")
    except Exception as exc:
        progress.empty()
        st.error(f"1ClickApp calculation error: {exc}")


def _run_snapup_incentive(snapup_sales_file, hris_file, store_master_file, month_str):
    """Import SnapUp Sales + shared files, then run SnapUp incentive calculator."""
    from one_click_importer import import_hris_ecom, import_store_master
    from snapup_incentive_calculator import calculate_snapup_incentives, save_snapup_results_to_db

    conn = _db_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM snapup_sales WHERE month_name = %s", (month_str,))
    existing_sales_count = cur.fetchone()[0]
    cur.close()
    conn.close()

    if snapup_sales_file is None and existing_sales_count == 0:
        st.error(f"Please select or upload a SnapUp Sales File for **{month_str}** before running the calculator.")
        return

    progress = st.progress(0, text="Starting SnapUp incentive calculation...")
    try:
        if store_master_file is not None:
            progress.progress(10, text="Importing Store Master (shared)...")
            res = import_store_master(store_master_file)
            st.success(f"Store Master: {res['rows_imported']:,} rows imported.")

        if hris_file is not None:
            progress.progress(25, text="Importing HRIS (shared)...")
            res = import_hris_ecom(hris_file)
            st.success(f"HRIS: {res['rows_imported']:,} rows imported.")

        if snapup_sales_file is not None:
            progress.progress(50, text=f"Importing SnapUp Sales for {month_str}...")
            res = import_snapup_sales(snapup_sales_file, month_str, replace_existing=True)
            deleted_note = (
                f" (replaced {res['rows_deleted']:,} previous rows for {month_str})"
                if res["rows_deleted"] > 0
                else ""
            )
            st.success(f"SnapUp Sales: {res['rows_imported']:,} rows imported{deleted_note}.")
        else:
            progress.progress(50, text=f"Using {existing_sales_count:,} existing SnapUp Sales rows for {month_str}...")

        progress.progress(75, text="Calculating SnapUp incentives (matching combos, models, store targets)...")
        calc_df = calculate_snapup_incentives(month_name=month_str)

        if calc_df.empty:
            progress.empty()
            st.warning(f"No offline sales found for {month_str} in snapup_sales table.")
            return

        progress.progress(90, text="Saving calculated records to database...")
        saved_count = save_snapup_results_to_db(calc_df, month_name=month_str)

        progress.progress(100, text="SnapUp incentive calculation complete!")
        st.cache_data.clear()

        total_payable = float(pd.to_numeric(calc_df["payable_amount"], errors="coerce").fillna(0).sum())
        eligible_count = int((calc_df["eligible_status"].astype(str).str.upper() == "ELIGIBLE").sum())

        st.success(
            f"🎉 **SnapUp Incentive Calculation Completed Successfully!**  \n"
            f"• Employees Processed: **{saved_count:,}**  \n"
            f"• Eligible Employees: **{eligible_count:,}**  \n"
            f"• Total Payable Incentive: **₹{total_payable:,.0f}**"
        )
        st.info("👉 You can view the full employee-level report and download Excel in the **SnapUp** tab in the sidebar.")
    except Exception as exc:
        progress.empty()
        st.error(f"SnapUp calculation error: {exc}")
