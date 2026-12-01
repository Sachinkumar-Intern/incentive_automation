import os
import pandas as pd
import mysql.connector


# ============================================================
# CONFIGURATION
# ============================================================

try:
    from config import DB_CONFIG as _CFG_DB
except Exception:
    _CFG_DB = {}

DB_CONFIG = {
    "host": os.getenv("INCENTIVE_DB_HOST") or _CFG_DB.get("host", "localhost"),
    "port": int(os.getenv("INCENTIVE_DB_PORT") or _CFG_DB.get("port", 3306)),
    "user": os.getenv("INCENTIVE_DB_USER") or _CFG_DB.get("user", "root"),
    "password": os.getenv("INCENTIVE_DB_PASSWORD") or _CFG_DB.get("password", ""),
    "database": os.getenv("INCENTIVE_DB_NAME") or _CFG_DB.get("database", "incentive_automation"),
}

INPUT_FILE = os.path.join(
    "input",
    "monthly_ga_assignment.xlsx"
)

OUTPUT_DIR = "output"

DIAGNOSTIC_FILE = os.path.join(
    OUTPUT_DIR,
    "monthly_ga_assignment_validation.xlsx"
)


def _normalize_month_str(raw_val):
    s = (raw_val or "").strip()
    if not s:
        return "2026-08-01"
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y-%m", "%B %Y", "%b-%y"):
        try:
            dt = pd.to_datetime(s, format=fmt, errors="raise")
            return dt.date().replace(day=1).strftime("%Y-%m-%d")
        except Exception:
            continue
    dt = pd.to_datetime(s, dayfirst=True, errors="coerce")
    if pd.notna(dt):
        return dt.date().replace(day=1).strftime("%Y-%m-%d")
    return s


ASSIGNMENT_MONTH = _normalize_month_str(os.getenv("INCENTIVE_MONTH", "2026-08-01"))


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def normalize_text(value):
    """
    Normalize text for comparison.

    - Blank/NaN -> ""
    - Strip leading/trailing spaces
    - Convert to uppercase
    - Collapse multiple spaces
    """

    if pd.isna(value):
        return ""

    value = str(value).strip().upper()

    value = " ".join(value.split())

    return value


def clean_employee_code(value):
    """
    Clean Employee Code from Excel.

    Example:
        10095.0 -> 10095
    """

    if pd.isna(value):
        return ""

    value = str(value).strip()

    if value.endswith(".0"):
        value = value[:-2]

    return value


# ============================================================
# MAIN
# ============================================================

def main():

    print("=" * 60)
    print("MONTHLY GA ASSIGNMENT IMPORTER")
    print("=" * 60)

    print(f"Assignment month : {ASSIGNMENT_MONTH}")
    print(f"Input file       : {INPUT_FILE}")
    print()

    # ========================================================
    # CHECK MYSQL PASSWORD
    # ========================================================

    if not DB_CONFIG["password"]:

        print("ERROR: MYSQL_PASSWORD environment variable is not set.")
        print()
        print("Set the MySQL password before running the script.")
        print()
        print("Windows CMD example:")
        print('set MYSQL_PASSWORD=YOUR_MYSQL_PASSWORD')
        print()
        print("Then run:")
        print("py monthly_ga_assignment.py")
        print()

        return

    # ========================================================
    # CHECK INPUT FILE
    # ========================================================

    if not os.path.exists(INPUT_FILE):

        print("ERROR: Input file not found.")
        print(f"Expected file: {INPUT_FILE}")

        return

    # ========================================================
    # READ EXCEL
    # ========================================================

    try:

        df = pd.read_excel(
            INPUT_FILE
        )

    except Exception as e:

        print("ERROR: Could not read Excel file.")
        print(e)

        return

    print(
        f"Rows read        : {len(df)}"
    )

    print(
        f"Columns found    : {list(df.columns)}"
    )

    print()

    # ========================================================
    # REQUIRED COLUMNS
    # ========================================================
    #
    # Store Name is deliberately NOT required.
    #
    # The matching key is Employee Code.
    # Employee Name is validation only.
    # GA is the actual monthly assignment.
    #
    # GA Group is also deliberately ignored.
    #
    # ========================================================

    required_columns = [
        "Employee Code",
        "Employee Name",
        "GA"
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:

        print(
            "ERROR: Required columns missing:"
        )

        for column in missing_columns:

            print(
                f"  - {column}"
            )

        return

    # ========================================================
    # NORMALIZE EXCEL DATA
    # ========================================================

    df["Employee Code"] = (
        df["Employee Code"]
        .apply(clean_employee_code)
    )

    df["Employee Name"] = (
        df["Employee Name"]
        .apply(normalize_text)
    )

    df["GA"] = (
        df["GA"]
        .apply(normalize_text)
    )

    # ========================================================
    # MYSQL CONNECTION
    # ========================================================

    try:

        conn = mysql.connector.connect(
            **DB_CONFIG
        )

        print(
            "MySQL connection successful."
        )

        cursor = conn.cursor(
            dictionary=True
        )

    except mysql.connector.Error as e:

        print(
            "ERROR: MySQL connection failed."
        )

        print(e)

        return

    try:

        # ====================================================
        # LOAD EMPLOYEE MASTER
        # ====================================================

        cursor.execute("""
            SELECT
                employee_id,
                employee_code,
                employee_name,
                store_name
            FROM employee_master
        """)

        employee_rows = cursor.fetchall()

        employee_master = {}

        for row in employee_rows:

            employee_code = clean_employee_code(
                row["employee_code"]
            )

            if not employee_code:
                continue

            employee_master[employee_code] = {
                "employee_id": row["employee_id"],
                "employee_name": normalize_text(
                    row["employee_name"]
                ),
                "store_name": normalize_text(
                    row["store_name"]
                )
            }

        print(
            f"Employee Master records loaded : "
            f"{len(employee_master)}"
        )

        # ====================================================
        # LOAD STORE MASTER
        # ====================================================

        cursor.execute("""
            SELECT
                store_id,
                store_name
            FROM store_master
        """)

        store_rows = cursor.fetchall()

        store_master = {}

        for row in store_rows:

            store_name = normalize_text(
                row["store_name"]
            )

            if store_name:

                store_master[store_name] = (
                    row["store_id"]
                )

        print(
            f"Store Master records loaded    : "
            f"{len(store_master)}"
        )

        print()

        # ====================================================
        # COUNTERS
        # ====================================================

        rows_processed = 0

        assignments_inserted = 0
        assignment_values = []

        employee_not_found = 0

        employee_name_mismatches = 0

        employee_store_not_found = 0

        blank_ga = 0

        duplicate_employee_codes = 0

        # ====================================================
        # DIAGNOSTIC COLLECTIONS
        # ====================================================

        validation_rows = []

        name_mismatch_rows = []

        missing_employee_rows = []

        missing_store_rows = []

        blank_ga_rows = []

        # ====================================================
        # CHECK DUPLICATE EMPLOYEE CODES IN EXCEL
        # ====================================================

        duplicate_mask = (
            df["Employee Code"]
            .duplicated(
                keep=False
            )
            & (
                df["Employee Code"] != ""
            )
        )

        duplicate_df = df[
            duplicate_mask
        ].copy()

        if not duplicate_df.empty:

            duplicate_employee_codes = (
                duplicate_df["Employee Code"]
                .nunique()
            )

            print(
                f"WARNING: Duplicate Employee Codes "
                f"in assignment file: "
                f"{duplicate_employee_codes}"
            )

            print(
                "The importer will process them in file order."
            )

            print()

        # ====================================================
        # PROCESS EACH ROW
        # ====================================================

        for _, row in df.iterrows():

            rows_processed += 1

            employee_code = clean_employee_code(
                row["Employee Code"]
            )

            excel_employee_name = normalize_text(
                row["Employee Name"]
            )

            ga_alias = normalize_text(
                row["GA"]
            )

            # ------------------------------------------------
            # EMPLOYEE CODE IS THE PRIMARY MATCH
            # ------------------------------------------------

            employee = employee_master.get(
                employee_code
            )

            if employee is None:

                employee_not_found += 1

                missing_employee_rows.append({

                    "Employee Code":
                        employee_code,

                    "Employee Name":
                        excel_employee_name,

                    "GA":
                        ga_alias,

                    "Result":
                        "EMPLOYEE NOT FOUND"
                })

                validation_rows.append({

                    "Employee Code":
                        employee_code,

                    "Employee Name":
                        excel_employee_name,

                    "Master Employee Name":
                        "",

                    "GA":
                        ga_alias,

                    "Employee Match":
                        "NO",

                    "Employee Name Validation":
                        "NOT CHECKED",

                    "Store Source":
                        "",

                    "Store Master Match":
                        "NOT CHECKED",

                    "Import Status":
                        "SKIPPED - EMPLOYEE NOT FOUND"
                })

                continue

            employee_id = employee[
                "employee_id"
            ]

            master_employee_name = normalize_text(
                employee["employee_name"]
            )

            master_employee_store = normalize_text(
                employee["store_name"]
            )

            # ------------------------------------------------
            # EMPLOYEE NAME VALIDATION ONLY
            # ------------------------------------------------

            if (
                excel_employee_name
                and master_employee_name
                and excel_employee_name
                != master_employee_name
            ):

                employee_name_mismatches += 1

                name_mismatch_rows.append({

                    "Employee Code":
                        employee_code,

                    "Employee Name - GA File":
                        excel_employee_name,

                    "Employee Name - Master":
                        master_employee_name,

                    "GA":
                        ga_alias,

                    "Result":
                        "NAME MISMATCH - CONTINUING"
                })

                name_validation = (
                    "MISMATCH - CONTINUING"
                )

            else:

                name_validation = "MATCH"

            # ------------------------------------------------
            # GA VALIDATION
            # ------------------------------------------------

            if not ga_alias:

                blank_ga += 1

                blank_ga_rows.append({

                    "Employee Code":
                        employee_code,

                    "Employee Name":
                        excel_employee_name,

                    "GA":
                        ga_alias,

                    "Result":
                        "BLANK GA"
                })

                validation_rows.append({

                    "Employee Code":
                        employee_code,

                    "Employee Name":
                        excel_employee_name,

                    "Master Employee Name":
                        master_employee_name,

                    "GA":
                        ga_alias,

                    "Employee Match":
                        "YES",

                    "Employee Name Validation":
                        name_validation,

                    "Store Source":
                        master_employee_store,

                    "Store Master Match":
                        "NOT CHECKED",

                    "Import Status":
                        "SKIPPED - BLANK GA"
                })

                continue

            # ------------------------------------------------
            # STORE COMES FROM EMPLOYEE MASTER
            # ------------------------------------------------
            #
            # IMPORTANT:
            #
            # We DO NOT use Store Name from the
            # monthly GA file.
            #
            # Employee Master -> store_name
            # Store Master    -> store_id
            #
            # If Employee Master's store exists:
            #     use store_id.
            #
            # If it does NOT exist:
            #     store_id = None
            #     STILL IMPORT THE EMPLOYEE.
            #
            # ------------------------------------------------

            store_id = store_master.get(
                master_employee_store
            )

            if store_id is None:

                employee_store_not_found += 1

                missing_store_rows.append({

                    "Employee Code":
                        employee_code,

                    "Employee Name":
                        excel_employee_name,

                    "Employee Master Store":
                        master_employee_store,

                    "GA":
                        ga_alias,

                    "Result":
                        "STORE MASTER NOT FOUND - "
                        "IMPORTED WITH NULL STORE ID"
                })

                store_master_match = (
                    "NO - IMPORTED WITH NULL STORE ID"
                )

            else:

                store_master_match = "YES"

            # ------------------------------------------------
            # INSERT / UPDATE MONTHLY GA ASSIGNMENT
            # ------------------------------------------------

            assignment_values.append((
                ASSIGNMENT_MONTH, employee_id, store_id, ga_alias
            ))
            assignments_inserted += 1

            # ------------------------------------------------
            # VALIDATION RECORD
            # ------------------------------------------------

            validation_rows.append({

                "Employee Code":
                    employee_code,

                "Employee Name":
                    excel_employee_name,

                "Master Employee Name":
                    master_employee_name,

                "GA":
                    ga_alias,

                "Employee Match":
                    "YES",

                "Employee Name Validation":
                    name_validation,

                "Store Source":
                    master_employee_store,

                "Store Master Match":
                    store_master_match,

                "Import Status":
                    "IMPORTED"
            })

        # ====================================================
        # COMMIT
        # ====================================================

        if assignment_values:
            cursor.executemany("""
                INSERT INTO employee_ga_assignment (
                    assignment_month, employee_id, store_id, ga_alias
                )
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    store_id = VALUES(store_id),
                    ga_alias = VALUES(ga_alias)
            """, assignment_values)

        conn.commit()

        # ====================================================
        # FINAL DB COUNT
        # ====================================================

        cursor.execute("""
            SELECT COUNT(*)
            FROM employee_ga_assignment
            WHERE assignment_month = %s
        """, (
            ASSIGNMENT_MONTH,
        ))

        db_assignment_count = cursor.fetchone()[
            "COUNT(*)"
        ]

        # ====================================================
        # DISTINCT GA COUNT
        # ====================================================

        cursor.execute("""
            SELECT COUNT(DISTINCT ga_alias)
            FROM employee_ga_assignment
            WHERE assignment_month = %s
        """, (
            ASSIGNMENT_MONTH,
        ))

        distinct_ga_count = cursor.fetchone()[
            "COUNT(DISTINCT ga_alias)"
        ]

    except mysql.connector.Error as e:

        print()
        print("ERROR: MySQL operation failed.")
        print(e)

        conn.rollback()

        cursor.close()
        conn.close()

        raise

    except Exception as e:

        print()
        print("ERROR: Import failed.")
        print(e)

        conn.rollback()

        cursor.close()
        conn.close()

        raise

    finally:

        try:
            cursor.close()
        except Exception:
            pass

        try:
            conn.close()
        except Exception:
            pass

    # ========================================================
    # FINAL OUTPUT
    # ========================================================

    print()
    print("=" * 60)
    print("IMPORT COMPLETED")
    print("=" * 60)

    print(
        f"Excel rows processed         : "
        f"{rows_processed}"
    )

    print(
        f"Assignments inserted/updated : "
        f"{assignments_inserted}"
    )

    print(
        f"Employee not in master       : "
        f"{employee_not_found}"
    )

    print(
        f"Employee name mismatches     : "
        f"{employee_name_mismatches}"
    )

    print(
        f"Employee Master store lookup failed: "
        f"{employee_store_not_found}"
    )

    print(
        f"Blank GA values              : "
        f"{blank_ga}"
    )

    print(
        f"Duplicate employee codes     : "
        f"{duplicate_employee_codes}"
    )

    print(
        f"DB assignments for August    : "
        f"{db_assignment_count}"
    )

    print(
        f"Distinct GA aliases         : "
        f"{distinct_ga_count}"
    )

    print()

    print(
        "Store Name from the monthly "
        "GA file was NOT used for matching."
    )

    print(
        "Employee Code = primary match."
    )

    print(
        "Employee Name = validation only."
    )

    print(
        "GA = monthly assignment."
    )

    print(
        "Employee Master Store = source for store lookup."
    )

    print(
        "Missing Store Master match = imported with NULL store_id."
    )

    print()

    print(
        "Validation report:"
    )

    print(
        f"  {DIAGNOSTIC_FILE}"
    )

    print()

    print(
        "MySQL connection closed."
    )


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":
    main()