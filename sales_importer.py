import os
from pathlib import Path

import pandas as pd
import mysql.connector


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "input"

try:
    from config import DB_CONFIG as _CFG_DB
except Exception:
    _CFG_DB = {}

MYSQL_CONFIG = {
    "host": os.getenv("INCENTIVE_DB_HOST") or _CFG_DB.get("host", "localhost"),
    "port": int(os.getenv("INCENTIVE_DB_PORT") or _CFG_DB.get("port", 3306)),
    "user": os.getenv("INCENTIVE_DB_USER") or _CFG_DB.get("user", "root"),
    "password": os.getenv("INCENTIVE_DB_PASSWORD") or _CFG_DB.get("password", ""),
    "database": os.getenv("INCENTIVE_DB_NAME") or _CFG_DB.get("database", "incentive_automation"),
}


# The two files are detected by these keywords.
# ROI is not used.
FILE_PATTERNS = {
    "GA": ["ga-wise", "ga wise", "gawise", "ga_wise"],
    "SOUTH": ["south"],
}


# ============================================================
# HELPERS
# ============================================================

def create_connection():
    conn = mysql.connector.connect(**MYSQL_CONFIG)
    print("MySQL connection successful.")
    return conn


def clean_text(value):
    """
    Convert Excel/database values to clean text.

    Blank / NaN / None / Null values return None.
    """

    if pd.isna(value):
        return None

    value = str(value).strip()

    if not value or value.lower() in {"nan", "none", "null"}:
        return None

    return value


def clean_number(value):
    """
    Convert Excel numbers such as:
        1,234.50
        ₹1,234.50
        25%
        -
    into float.
    """

    if pd.isna(value):
        return 0.0

    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()

    if not text or text.lower() in {
        "nan",
        "none",
        "null",
        "-",
    }:
        return 0.0

    text = (
        text.replace(",", "")
        .replace("₹", "")
        .replace("%", "")
        .strip()
    )

    try:
        return float(text)

    except ValueError:
        return 0.0


# ============================================================
# FIND SALES FILES
# ============================================================

def find_sales_files():
    """
    Find the GA-wise and SOUTH Excel files in input/.
    """

    excel_files = [
        p
        for p in INPUT_DIR.iterdir()
        if p.is_file()
        and p.suffix.lower() in {
            ".xlsx",
            ".xls",
            ".xlsm",
        }
    ]

    found = {}

    for source_type, patterns in FILE_PATTERNS.items():

        matches = []

        for path in excel_files:

            name = path.stem.lower()

            if any(pattern in name for pattern in patterns):
                matches.append(path)

        if len(matches) == 1:

            found[source_type] = matches[0]

        elif len(matches) == 0:

            raise FileNotFoundError(
                f"No {source_type} sales file found in "
                f"{INPUT_DIR}.\n"
                f"Expected filename to contain one of: {patterns}"
            )

        else:

            raise RuntimeError(
                f"Multiple possible {source_type} files found:\n"
                + "\n".join(
                    str(p.name)
                    for p in matches
                )
                + "\nPlease keep only one matching file."
            )

    return found


# ============================================================
# EXCEL HEADER NORMALIZATION
# ============================================================

def normalize_columns(df):
    """
    Trim Excel headers without changing business header names.
    """

    df.columns = [
        str(col).strip()
        for col in df.columns
    ]

    return df


def validate_headers(df, source_type):

    if source_type == "GA":

        required = [
            "Store Name",
            "GA Master.Group Alias",
            "Net Sales",
            "Target",
            "Achievement %",
        ]

    else:

        required = [
            "Region",
            "Store Name",
            "Net Sales",
            "Target",
            "Achievement %",
        ]

    missing = [
        col
        for col in required
        if col not in df.columns
    ]

    if missing:

        raise ValueError(
            f"{source_type} file is missing required "
            f"column(s): {missing}\n"
            f"Columns found: {list(df.columns)}"
        )


# ============================================================
# PERFORMANCE MONTH
# ============================================================

def get_performance_month(cursor):
    """
    Do not ask the user for the month.

    Use the latest attendance month already imported
    into employee_attendance.
    """

    configured_month = (os.getenv("INCENTIVE_MONTH") or "").strip()
    if configured_month:
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y-%m", "%B %Y", "%b-%y"):
            try:
                return pd.to_datetime(configured_month, format=fmt, errors="raise").date().replace(day=1)
            except Exception:
                continue
        return pd.to_datetime(configured_month, dayfirst=True).date().replace(day=1)

    cursor.execute(
        """
        SELECT MAX(attendance_month)
        FROM employee_attendance
        """
    )

    result = cursor.fetchone()

    if not result or result[0] is None:

        raise RuntimeError(
            "No attendance month exists in employee_attendance.\n"
            "Import the monthly Attendance first; the Sales "
            "importer uses its latest month automatically."
        )

    return result[0]


# ============================================================
# STORE MASTER LOOKUP
# ============================================================

def load_store_lookup(cursor):
    """
    Load all store names from store_master.

    Lookup key:
        UPPER(TRIM(store_name))
    """

    cursor.execute(
        """
        SELECT
            store_id,
            store_name
        FROM store_master
        WHERE store_name IS NOT NULL
          AND TRIM(store_name) <> ''
        """
    )

    lookup = {}

    duplicate_store_names = set()

    for store_id, store_name in cursor.fetchall():

        key = str(store_name).strip().upper()

        if key in lookup:

            duplicate_store_names.add(key)

        else:

            lookup[key] = store_id

    return lookup


# ============================================================
# READ SALES FILE
# ============================================================

def read_sales_file(path, source_type):

    print()
    print(
        f"Reading {source_type} Sales Excel..."
    )

    print(
        f"File: {path.name}"
    )

    df = pd.read_excel(path)

    df = normalize_columns(df)

    print(
        f"Rows found: {len(df)}"
    )

    validate_headers(
        df,
        source_type,
    )

    return df


# ============================================================
# STORE NAME FOR LOOKUP
# ============================================================

def get_store_name_for_lookup(store_name):
    """
    Determine which store name should be used to find
    store_id in store_master.

    IMPORTANT:
    The original Excel Store Name is never changed.

    Lookup sequence:

        1. Exact Store Name
        2. If exact match does not exist and the Store Name
           ends with " Total", remove the final " Total"
           and try again.

    Examples:

        ABC Store
            -> ABC Store

        ABC Store Total
            -> ABC Store

        XYZ Store
            -> XYZ Store

        XYZ Store Total
            -> XYZ Store

    This logic applies to BOTH GA and SOUTH.
    """

    if not store_name:
        return store_name

    store_name = str(store_name).strip()

    if not store_name:
        return store_name

    return store_name


def get_store_id_for_sales_row(
    store_lookup,
    original_store_name,
):
    """
    Find store_id for every sales row.

    IMPORTANT BUSINESS LOGIC:

    1. First check the COMPLETE Excel Store Name.

       Example:
           ABC Store
           ABC Store Total

       If either exact name exists in store_master,
       use that store_id.

    2. If exact Store Name is NOT found and the name ends
       with " Total", remove only the final " Total" and
       check the base Store Name.

       Example:
           ABC Store Total
                 ↓
           ABC Store
                 ↓
           store_master
                 ↓
           store_id

    3. If neither name exists, return None.

    This means all normal store rows and all Total rows
    can be imported.

    Returns:
        (store_id, lookup_name)
    """

    if not original_store_name:
        return None, None

    original_store_name = str(
        original_store_name
    ).strip()

    if not original_store_name:
        return None, None

    # --------------------------------------------------------
    # 1. FIRST: EXACT STORE NAME MATCH
    # --------------------------------------------------------

    original_key = original_store_name.upper()

    store_id = store_lookup.get(
        original_key
    )

    if store_id is not None:

        return (
            store_id,
            original_store_name,
        )

    # --------------------------------------------------------
    # 2. SECOND: REMOVE FINAL " TOTAL"
    #
    # Example:
    #
    # ABC Store Total
    #
    # becomes:
    #
    # ABC Store
    #
    # Only the final " Total" is removed.
    # --------------------------------------------------------

    if original_store_name.upper().endswith(" TOTAL"):

        base_store_name = original_store_name[:-6].strip()

        if base_store_name:

            base_key = base_store_name.upper()

            store_id = store_lookup.get(
                base_key
            )

            if store_id is not None:

                return (
                    store_id,
                    base_store_name,
                )

    # --------------------------------------------------------
    # 3. STORE NOT FOUND
    # --------------------------------------------------------

    return None, None


# ============================================================
# IMPORT SALES FILE
# ============================================================

def import_sales_file(
    cursor,
    df,
    source_type,
    performance_month,
    store_lookup,
):
    """
    Import every valid sales row.

    STORE MATCHING:

        Normal Store Name
            ↓
        exact store_master match
            ↓
        import

    OR

        Store Name Total
            ↓
        exact store_master match
            ↓
        if not found:
        remove final " Total"
            ↓
        match base Store Name
            ↓
        import

    GA:

        Every valid GA row is imported.

        Example:

            Store A       GA 1
            Store A       GA 2
            Store A Total TOTAL

        All three rows are processed.

    SOUTH:

        Every valid SOUTH row is processed using
        the same store-master lookup logic.

    ROI:

        Not used.
    """

    insert_sql = """
        INSERT INTO sales_performance
        (
            performance_month,
            store_id,
            region,
            source_type,
            ga_group_alias,
            net_sales,
            target_sales,
            achievement_percent
        )
        VALUES
        (
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s
        )
        ON DUPLICATE KEY UPDATE
            region = VALUES(region),
            net_sales = VALUES(net_sales),
            target_sales = VALUES(target_sales),
            achievement_percent = VALUES(achievement_percent),
            uploaded_at = CURRENT_TIMESTAMP
    """

    processed = 0
    imported = 0

    skipped_blank_store = 0

    skipped_unknown_store = []
    insert_values = []

    skipped_zero_target = 0

    total_rows_found = 0

    total_rows_imported = 0

    # --------------------------------------------------------
    # PROCESS EVERY EXCEL ROW
    # --------------------------------------------------------

    for _, row in df.iterrows():

        processed += 1

        # ----------------------------------------------------
        # ORIGINAL STORE NAME FROM EXCEL
        # ----------------------------------------------------

        original_store_name = clean_text(
            row["Store Name"]
        )

        if not original_store_name:

            skipped_blank_store += 1

            continue

        # ----------------------------------------------------
        # GA GROUP ALIAS / REGION
        # ----------------------------------------------------

        if source_type == "GA":

            ga_group_alias = clean_text(
                row["GA Master.Group Alias"]
            )

            region = None

        else:

            ga_group_alias = None

            region = clean_text(
                row["Region"]
            )

        # ----------------------------------------------------
        # DETECT GA TOTAL ROW
        #
        # This is ONLY for reporting.
        #
        # It does NOT control whether the row is imported.
        # ----------------------------------------------------

        if source_type == "GA":

            is_store_total = (
                original_store_name
                .upper()
                .endswith(" TOTAL")
            )

            is_alias_total = (
                ga_group_alias is not None
                and ga_group_alias
                .strip()
                .upper() == "TOTAL"
            )

            if is_store_total or is_alias_total:

                total_rows_found += 1

        # ----------------------------------------------------
        # STORE LOOKUP
        #
        # IMPORTANT:
        #
        # First exact Store Name.
        #
        # Then Store Name without final " Total".
        # ----------------------------------------------------

        store_name_for_lookup = (
            get_store_name_for_lookup(
                original_store_name
            )
        )

        store_id, matched_store_name = (
            get_store_id_for_sales_row(
                store_lookup=store_lookup,
                original_store_name=store_name_for_lookup,
            )
        )

        # ----------------------------------------------------
        # UNKNOWN STORE
        # ----------------------------------------------------

        if store_id is None:

            skipped_unknown_store.append(
                original_store_name
            )

            continue

        # ----------------------------------------------------
        # NET SALES
        # ----------------------------------------------------

        net_sales = clean_number(
            row["Net Sales"]
        )

        # ----------------------------------------------------
        # TARGET
        # ----------------------------------------------------

        target_sales = clean_number(
            row["Target"]
        )

        # ----------------------------------------------------
        # ACHIEVEMENT %
        # ----------------------------------------------------

        if target_sales != 0:

            achievement_percent = round(
                (
                    net_sales
                    / target_sales
                ) * 100,
                2,
            )

        else:

            achievement_percent = 0.0

            skipped_zero_target += 1

        # ----------------------------------------------------
        # INSERT / UPDATE
        # ----------------------------------------------------

        insert_values.append((
            performance_month,
            store_id,
            region,
            source_type,
            ga_group_alias,
            net_sales,
            target_sales,
            achievement_percent,
        ))

        imported += 1

        # Separate counter for readability.
        total_rows_imported += 1

    if insert_values:
        cursor.executemany(insert_sql, insert_values)

    return {
        "processed": processed,
        "imported": imported,
        "blank_store": skipped_blank_store,
        "unknown_stores": skipped_unknown_store,
        "zero_target": skipped_zero_target,
        "total_rows_found": total_rows_found,
        "total_rows_imported": total_rows_imported,
    }


# ============================================================
# MAIN
# ============================================================

def main():

    conn = None

    try:

        print("=" * 60)
        print("SALES PERFORMANCE IMPORTER")
        print("=" * 60)

        # ----------------------------------------------------
        # INPUT DIRECTORY
        # ----------------------------------------------------

        if not INPUT_DIR.exists():

            raise FileNotFoundError(
                f"Input folder not found: {INPUT_DIR}"
            )

        # ----------------------------------------------------
        # FIND GA AND SOUTH FILES
        #
        # ROI IS REMOVED.
        # ----------------------------------------------------

        sales_files = find_sales_files()

        print()
        print("Sales files detected:")

        for source_type in [
            "GA",
            "SOUTH",
        ]:

            print(
                f" - {source_type}: "
                f"{sales_files[source_type].name}"
            )

        # ----------------------------------------------------
        # MYSQL CONNECTION
        # ----------------------------------------------------

        conn = create_connection()

        cursor = conn.cursor()

        # ----------------------------------------------------
        # PERFORMANCE MONTH
        # ----------------------------------------------------

        performance_month = get_performance_month(
            cursor
        )

        print()

        print(
            "Performance month selected automatically: "
            f"{performance_month}"
        )

        # ----------------------------------------------------
        # LOAD STORE MASTER
        # ----------------------------------------------------

        store_lookup = load_store_lookup(
            cursor
        )

        print(
            f"Store names available in MySQL: "
            f"{len(store_lookup)}"
        )

        total_imported = 0

        # ----------------------------------------------------
        # IMPORT GA AND SOUTH
        # ----------------------------------------------------

        for source_type in [
            "GA",
            "SOUTH",
        ]:

            df = read_sales_file(
                sales_files[source_type],
                source_type,
            )

            result = import_sales_file(
                cursor=cursor,
                df=df,
                source_type=source_type,
                performance_month=performance_month,
                store_lookup=store_lookup,
            )

            total_imported += result[
                "imported"
            ]

            # =================================================
            # GA SUMMARY
            # =================================================

            if source_type == "GA":

                print()
                print(
                    "GA-WISE IMPORT SUMMARY"
                )

                print(
                    "-" * 60
                )

                print(
                    f"Rows processed: "
                    f"{result['processed']}"
                )

                print(
                    f"GA Total rows found: "
                    f"{result['total_rows_found']}"
                )

                print(
                    f"Rows imported/updated: "
                    f"{result['imported']}"
                )

                print(
                    f"Blank Store Name skipped: "
                    f"{result['blank_store']}"
                )

                print(
                    f"Zero Target rows: "
                    f"{result['zero_target']}"
                )

                print(
                    f"Unknown stores skipped: "
                    f"{len(result['unknown_stores'])}"
                )

            # =================================================
            # SOUTH SUMMARY
            # =================================================

            else:

                print()
                print(
                    "SOUTH IMPORT SUMMARY"
                )

                print(
                    "-" * 60
                )

                print(
                    f"Rows processed: "
                    f"{result['processed']}"
                )

                print(
                    f"Rows imported/updated: "
                    f"{result['imported']}"
                )

                print(
                    f"Blank Store Name skipped: "
                    f"{result['blank_store']}"
                )

                print(
                    f"Zero Target rows: "
                    f"{result['zero_target']}"
                )

                print(
                    f"Unknown stores skipped: "
                    f"{len(result['unknown_stores'])}"
                )

                # ------------------------------------------------
                # SHOW UNKNOWN STORES
                # ------------------------------------------------

                if result["unknown_stores"]:

                    print()
                    print(
                        "Unknown SOUTH Store Names:"
                    )

                    for store_name in sorted(
                        set(
                            result[
                                "unknown_stores"
                            ]
                        ),
                        key=str.upper,
                    ):

                        print(
                            f" - {store_name}"
                        )

        # ----------------------------------------------------
        # COMMIT
        # ----------------------------------------------------

        conn.commit()

        print()
        print("=" * 60)
        print(
            "SALES PERFORMANCE IMPORT COMPLETED"
        )
        print("=" * 60)

        print(
            f"Performance month: "
            f"{performance_month}"
        )

        print(
            f"Total rows imported/updated: "
            f"{total_imported}"
        )

        # ----------------------------------------------------
        # FINAL DATABASE SUMMARY
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                source_type,
                COUNT(*) AS record_count,
                SUM(net_sales) AS total_net_sales,
                SUM(target_sales) AS total_target_sales
            FROM sales_performance
            WHERE performance_month = %s
            GROUP BY source_type
            ORDER BY source_type
            """,
            (
                performance_month,
            ),
        )

        print()
        print(
            "MySQL summary for this month:"
        )

        rows = cursor.fetchall()

        if not rows:

            print(
                "  No sales_performance records found."
            )

        else:

            for row in rows:

                (
                    source_type,
                    count,
                    net_sales,
                    target_sales,
                ) = row

                print(
                    f"  {source_type}: "
                    f"{count} records | "
                    f"Net Sales = {net_sales} | "
                    f"Target = {target_sales}"
                )

        print()
        print(
            "Store matching logic used:"
        )

        print(
            "  1. Exact Store Name -> store_master"
        )

        print(
            "  2. If not found and name ends "
            "with ' Total' -> remove final ' Total'"
        )

        print(
            "  3. Check base Store Name -> store_master"
        )

        print(
            "  4. If still not found -> skip row"
        )

    except Exception as exc:

        if conn is not None:

            conn.rollback()

        print()
        print("ERROR:")
        print(exc)

        print()

        print(
            "Transaction rolled back. "
            "No partial sales import was saved."
        )

        raise

    finally:

        if (
            conn is not None
            and conn.is_connected()
        ):

            conn.close()

            print(
                "MySQL connection closed."
            )


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    main()