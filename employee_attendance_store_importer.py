import os
import pandas as pd
import mysql.connector
from mysql.connector import Error


# ============================================================
# MYSQL CONFIGURATION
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


# ============================================================
# MYSQL CONNECTION
# ============================================================

def create_connection():

    try:

        connection = mysql.connector.connect(**DB_CONFIG)

        if connection.is_connected():
            print("MySQL connection successful.")
            return connection

    except Error as e:

        print(f"MySQL connection failed: {e}")

    return None


# ============================================================
# ROBUST EXCEL DATE CLEANER
# ============================================================

def clean_excel_date(value):
    """
    Convert Excel/Pandas date values into Python date.

    Handles:
        - Excel dates
        - pandas Timestamp
        - Python datetime/date
        - Excel serial numbers
        - text dates
        - blank cells
        - "-"
        - 0
        - NaN
        - NaT
        - None
        - NULL
        - N/A

    Blank/invalid dates become None so MySQL stores NULL.
    """

    if value is None:
        return None

    # --------------------------------------------------------
    # Pandas missing value
    # --------------------------------------------------------

    try:

        if pd.isna(value):
            return None

    except Exception:
        pass

    # --------------------------------------------------------
    # Pandas Timestamp
    # --------------------------------------------------------

    if isinstance(value, pd.Timestamp):

        return value.date()

    # --------------------------------------------------------
    # Python datetime/date
    # --------------------------------------------------------

    if hasattr(value, "date") and not isinstance(value, str):

        try:
            return value.date()

        except Exception:
            pass

    # --------------------------------------------------------
    # Numeric Excel serial date
    # --------------------------------------------------------

    if isinstance(value, (int, float)):

        if value == 0:
            return None

        try:

            parsed = pd.to_datetime(
                value,
                unit="D",
                origin="1899-12-30",
                errors="coerce"
            )

            if pd.isna(parsed):
                return None

            return parsed.date()

        except Exception:

            return None

    # --------------------------------------------------------
    # Text date
    # --------------------------------------------------------

    if isinstance(value, str):

        text = value.strip()

        if text.upper() in {
            "",
            "-",
            "0",
            "0.0",
            "NAN",
            "NAT",
            "NONE",
            "NULL",
            "NA",
            "N/A"
        }:
            return None

        try:

            parsed = pd.to_datetime(
                text,
                errors="coerce",
                dayfirst=True
            )

            if pd.isna(parsed):
                return None

            return parsed.date()

        except Exception:

            return None

    # --------------------------------------------------------
    # Final fallback
    # --------------------------------------------------------

    try:

        parsed = pd.to_datetime(
            value,
            errors="coerce",
            dayfirst=True
        )

        if pd.isna(parsed):
            return None

        return parsed.date()

    except Exception:

        return None


# ============================================================
# EMPLOYEE MASTER IMPORT
# ============================================================

def import_employee_master(connection):

    file_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "input",
        "employee_master.xlsx"
    )

    print("\nReading Employee Master Excel...")

    try:

        df = pd.read_excel(file_path)

    except Exception as e:

        print(f"Could not read Excel file: {e}")
        return

    print(f"Rows found: {len(df)}")

    print("\nColumns found in Excel:")

    for column in df.columns:
        print(f" - {column}")

    # --------------------------------------------------------
    # REQUIRED COLUMNS
    # --------------------------------------------------------

    required_columns = [
        "Employee Type",
        "Employee Code",
        "NAPS TO PT",
        "Employee Name",
        "Grade",
        "Designation",
        "Date Of joining",
        "Date Of Leaving",
        "Zone",
        "Region",
        "Store Name"
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:

        print("\nERROR: Missing Employee Master columns:")

        for column in missing_columns:
            print(f" - {column}")

        return

    # --------------------------------------------------------
    # RENAME COLUMNS
    # --------------------------------------------------------

    df = df.rename(
        columns={
            "Employee Type": "employee_type",
            "Employee Code": "employee_code",
            "NAPS TO PT": "naps_to_pt",
            "Employee Name": "employee_name",
            "Grade": "grade",
            "Designation": "designation",
            "Date Of joining": "date_of_joining",
            "Date Of Leaving": "date_of_leaving",
            "Zone": "zone",
            "Region": "region",
            "Store Name": "store_name"
        }
    )

    # --------------------------------------------------------
    # CLEAN EMPLOYEE CODE
    # --------------------------------------------------------

    df["employee_code"] = (
        df["employee_code"]
        .astype(str)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )

    df.loc[
        df["employee_code"].isin(
            ["nan", "None", "NaT", "NULL"]
        ),
        "employee_code"
    ] = ""

    # --------------------------------------------------------
    # CLEAN TEXT COLUMNS
    # --------------------------------------------------------

    text_columns = [
        "employee_type",
        "naps_to_pt",
        "employee_name",
        "grade",
        "designation",
        "zone",
        "region",
        "store_name"
    ]

    for column in text_columns:

        df[column] = (
            df[column]
            .fillna("")
            .astype(str)
            .str.strip()
        )

    # --------------------------------------------------------
    # CLEAN NAPS TO PT CODE
    # --------------------------------------------------------
    # NAPS TO PT is an employee-code identifier, not a number.
    # Excel may read a code such as 89432 as 89432.0.
    # Store the normalized code as 89432 in MySQL.
    df["naps_to_pt"] = (
        df["naps_to_pt"]
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )

    df.loc[
        df["naps_to_pt"].isin(
            ["nan", "None", "NaT", "NULL", "N/A", "NA"]
        ),
        "naps_to_pt"
    ] = ""

    # --------------------------------------------------------
    # NAPS TO PT SUMMARY
    # --------------------------------------------------------

    naps_count = (
        df["naps_to_pt"].ne("")
        .sum()
    )

    print(
        f"\nNAPS TO PT values found: {naps_count}"
    )

    if naps_count > 0:
        print("Sample normalized NAPS TO PT codes:")
        print(
            df.loc[
                df["naps_to_pt"] != "",
                ["employee_code", "naps_to_pt"]
            ].head(10).to_string(index=False)
        )

    # --------------------------------------------------------
    # CLEAN DATES
    # --------------------------------------------------------

    print("\nCleaning Employee Master dates...")

    df["date_of_joining"] = (
        df["date_of_joining"]
        .apply(clean_excel_date)
    )

    df["date_of_leaving"] = (
        df["date_of_leaving"]
        .apply(clean_excel_date)
    )

    # --------------------------------------------------------
    # DATE SUMMARY
    # --------------------------------------------------------

    leaving_date_count = (
        df["date_of_leaving"]
        .notna()
        .sum()
    )

    blank_leaving_count = (
        df["date_of_leaving"]
        .isna()
        .sum()
    )

    print(
        f"Employees with Date Of Leaving: "
        f"{leaving_date_count}"
    )

    print(
        f"Employees with blank Date Of Leaving: "
        f"{blank_leaving_count}"
    )

    # --------------------------------------------------------
    # REMOVE EMPTY EMPLOYEE CODES
    # --------------------------------------------------------

    df = df[
        df["employee_code"] != ""
    ].copy()

    # --------------------------------------------------------
    # CHECK DUPLICATE EMPLOYEE CODES
    # --------------------------------------------------------

    duplicate_codes = df[
        df["employee_code"].duplicated(
            keep=False
        )
    ]

    if not duplicate_codes.empty:

        print(
            "\nWARNING: Duplicate Employee Codes found:"
        )

        print(
            duplicate_codes[
                [
                    "employee_code",
                    "employee_name"
                ]
            ].to_string(index=False)
        )

        print(
            "\nImport stopped. "
            "Please resolve duplicate employee codes first."
        )

        return

    # --------------------------------------------------------
    # INSERT / UPDATE MYSQL
    # --------------------------------------------------------

    cursor = connection.cursor()

    sql = """
        INSERT INTO employee_master
        (
            employee_code,
            employee_name,
            employee_type,
            naps_to_pt,
            designation,
            grade,
            date_of_joining,
            date_of_leaving,
            zone,
            region,
            store_name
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
            %s,
            %s,
            %s,
            %s
        )
        ON DUPLICATE KEY UPDATE

            employee_name = VALUES(employee_name),

            employee_type = VALUES(employee_type),

            naps_to_pt = VALUES(naps_to_pt),

            designation = VALUES(designation),

            grade = VALUES(grade),

            date_of_joining = VALUES(date_of_joining),

            date_of_leaving = VALUES(date_of_leaving),

            zone = VALUES(zone),

            region = VALUES(region),

            store_name = VALUES(store_name)
    """

    processed = 0

    try:

        values = [
            (row["employee_code"], row["employee_name"], row["employee_type"],
             row["naps_to_pt"], row["designation"], row["grade"],
             row["date_of_joining"], row["date_of_leaving"], row["zone"],
             row["region"], row["store_name"])
            for _, row in df.iterrows()
        ]
        cursor.executemany(sql, values)
        processed = len(values)
        connection.commit()

    except Exception as e:

        connection.rollback()

        print(
            f"\nERROR during Employee Master import: {e}"
        )

        cursor.close()

        return

    cursor.close()

    print(
        "\nEmployee Master import completed."
    )

    print(
        f"Records processed: {processed}"
    )


# ============================================================
# ATTENDANCE IMPORT
# ============================================================

def import_attendance(connection):

    file_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "input",
        "attendance.xlsx"
    )

    print("\nReading Attendance Excel...")

    try:

        df = pd.read_excel(file_path)

    except Exception as e:

        print(
            f"Could not read Attendance Excel: {e}"
        )

        return

    print(f"Rows found: {len(df)}")

    print("\nColumns found in Excel:")

    for column in df.columns:
        print(f" - {column}")

    # --------------------------------------------------------
    # REQUIRED COLUMNS
    # --------------------------------------------------------

    required_columns = [
        "Employee Code",
        "Designation",
        "Employee Name",
        "LV",
        "A",
        "WO",
        "HD",
        "HL",
        "P",
        "Total Days",
        "Paid Days"
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:

        print(
            "\nERROR: Missing Attendance columns:"
        )

        for column in missing_columns:
            print(f" - {column}")

        return

    # --------------------------------------------------------
    # RENAME COLUMNS
    # --------------------------------------------------------

    df = df.rename(
        columns={
            "Employee Code": "employee_code",
            "Designation": "designation",
            "Employee Name": "employee_name",
            "LV": "leave_days",
            "A": "absent_days",
            "WO": "wo_days",
            "HD": "half_days",
            "HL": "holiday_days",
            "P": "present_days",
            "Total Days": "total_days",
            "Paid Days": "paid_days"
        }
    )

    # --------------------------------------------------------
    # CLEAN EMPLOYEE CODE
    # --------------------------------------------------------

    df["employee_code"] = (
        df["employee_code"]
        .astype(str)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )

    df.loc[
        df["employee_code"].isin(
            ["nan", "None", "NaT", "NULL"]
        ),
        "employee_code"
    ] = ""

    # --------------------------------------------------------
    # CLEAN NUMERIC COLUMNS
    # --------------------------------------------------------

    numeric_columns = [
        "leave_days",
        "absent_days",
        "half_days",
        "wo_days",
        "holiday_days",
        "present_days",
        "total_days",
        "paid_days"
    ]

    for column in numeric_columns:

        df[column] = (
            pd.to_numeric(
                df[column],
                errors="coerce"
            )
            .fillna(0)
        )

    # --------------------------------------------------------
    # REMOVE EMPTY EMPLOYEE CODES
    # --------------------------------------------------------

    df = df[
        df["employee_code"] != ""
    ].copy()

    # --------------------------------------------------------
    # CHECK DUPLICATE EMPLOYEE CODES
    # --------------------------------------------------------

    duplicate_codes = df[
        df["employee_code"].duplicated(
            keep=False
        )
    ]

    if not duplicate_codes.empty:

        print(
            "\nERROR: Duplicate Employee Codes found:"
        )

        print(
            duplicate_codes[
                [
                    "employee_code",
                    "employee_name"
                ]
            ].to_string(index=False)
        )

        print(
            "\nAttendance import stopped."
            "\nThere should be only one attendance row "
            "per employee in this monthly summary."
        )

        raise ValueError("Duplicate Employee Codes found in attendance.xlsx.")

    # --------------------------------------------------------
    # CHECK EMPLOYEES EXIST IN EMPLOYEE MASTER
    # --------------------------------------------------------

    cursor = connection.cursor()

    unknown_employees = []

    check_sql = """
        SELECT employee_id
        FROM employee_master
        WHERE employee_code = %s
    """

    employee_codes = [row["employee_code"] for _, row in df.iterrows()]
    if employee_codes:
        placeholders = ",".join(["%s"] * len(employee_codes))
        cursor.execute(
            f"SELECT employee_code FROM employee_master WHERE employee_code IN ({placeholders})",
            employee_codes,
        )
        known_codes = {row[0] for row in cursor.fetchall()}
        unknown_employees = [code for code in employee_codes if code not in known_codes]

    if unknown_employees:

        print(
            "\nWARNING: Employee Codes in Attendance "
            "not found in Employee Master:"
        )

        for code in unknown_employees:
            print(f" - {code}")

        print(
            f"\nUnknown employees skipped: "
            f"{len(unknown_employees)}"
        )

        print(
            "Attendance import will continue "
            "for matching employees."
        )

        df = df[
            ~df["employee_code"].isin(
                unknown_employees
            )
        ].copy()

        print(
            f"Attendance rows remaining for import: "
            f"{len(df)}"
        )

    if df.empty:

        print(
            "\nNo matching Attendance records to import."
        )

        cursor.close()

        return

    # --------------------------------------------------------
    # ATTENDANCE MONTH
    # --------------------------------------------------------

    # Use the month selected in the Upload & Run dashboard.
    # Fall back to manual input only when this script is run directly.
    attendance_month_input = (os.getenv("INCENTIVE_MONTH") or "").strip()

    if not attendance_month_input:

        attendance_month_input = input(
            "\nEnter attendance month (YYYY-MM-01): "
        ).strip()

    attendance_month = None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y-%m", "%B %Y", "%b-%y"):
        try:
            dt = pd.to_datetime(attendance_month_input, format=fmt, errors="raise")
            attendance_month = dt.date().replace(day=1)
            break
        except Exception:
            continue

    if attendance_month is None:
        try:
            dt = pd.to_datetime(attendance_month_input, dayfirst=True, errors="raise")
            attendance_month = dt.date().replace(day=1)
        except Exception:
            print(
                f"\nERROR: Invalid month '{attendance_month_input}'."
                "\nPlease use format YYYY-MM-01."
            )
            cursor.close()
            raise RuntimeError(f"Invalid INCENTIVE_MONTH for attendance import: {attendance_month_input}")

    # --------------------------------------------------------
    # INSERT / UPDATE ATTENDANCE
    # --------------------------------------------------------

    sql = """
        INSERT INTO employee_attendance
        (
            employee_id,
            employee_code,
            employee_name,
            attendance_month,
            total_days,
            present_days,
            leave_days,
            absent_days,
            half_days,
            wo_days,
            holiday_days,
            paid_days,
            source_employee_code
        )
        SELECT
            employee_id,
            employee_code,
            employee_name,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            employee_code
        FROM employee_master
        WHERE employee_code = %s

        ON DUPLICATE KEY UPDATE

            employee_code = VALUES(employee_code),

            employee_name = VALUES(employee_name),

            total_days = VALUES(total_days),

            present_days = VALUES(present_days),

            leave_days = VALUES(leave_days),

            absent_days = VALUES(absent_days),

            half_days = VALUES(half_days),

            wo_days = VALUES(wo_days),

            holiday_days = VALUES(holiday_days),

            paid_days = VALUES(paid_days),

            source_employee_code =
                VALUES(source_employee_code)
    """

    processed = 0

    try:

        values = [
            (attendance_month, row["total_days"], row["present_days"],
             row["leave_days"], row["absent_days"], row["half_days"],
             row["wo_days"], row["holiday_days"], row["paid_days"],
             row["employee_code"])
            for _, row in df.iterrows()
        ]
        cursor.executemany(sql, values)
        processed = len(values)
        connection.commit()

    except Exception as e:

        connection.rollback()

        print(
            f"\nERROR during Attendance import: {e}"
        )

        cursor.close()

        raise

    cursor.close()

    print(
        "\nAttendance import completed."
    )

    print(
        f"Records processed: {processed}"
    )

    print(
        f"Attendance month: {attendance_month}"
    )


# ============================================================
# STORE MASTER IMPORT
# ============================================================

def import_store_master(connection):
    """
    Import Store Master from:
        input/store_master.xlsx

    Excel columns:
        Store Name
        REGION
        Zone
        Store Type
        DOO
        Store Grade
    """

    print("\nReading Store Master Excel...")

    file_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "input",
        "store_master.xlsx"
    )

    if not os.path.exists(file_path):

        raise FileNotFoundError(
            f"Store Master file not found: {file_path}"
        )

    df = pd.read_excel(file_path)

    print("\nDOO values as Python reads them:")

    print(
        df["DOO"]
        .head(10)
        .to_list()
    )

    print("\nDOO data type:")

    print(df["DOO"].dtype)

    print(
        f"\nRows found: {len(df)}"
    )

    print(
        "Columns found in Excel:"
    )

    for col in df.columns:
        print(f" - {col}")

    # --------------------------------------------------------
    # REQUIRED COLUMNS
    # --------------------------------------------------------

    required_columns = [
        "Store Name",
        "REGION",
        "Zone",
        "Store Type",
        "DOO",
        "Store Grade"
    ]

    missing_columns = [
        col
        for col in required_columns
        if col not in df.columns
    ]

    if missing_columns:

        raise ValueError(
            "Missing required Store Master columns: "
            f"{missing_columns}"
        )

    # --------------------------------------------------------
    # KEEP REQUIRED COLUMNS
    # --------------------------------------------------------

    df = df[
        required_columns
    ].copy()

    # --------------------------------------------------------
    # CLEAN TEXT COLUMNS
    # --------------------------------------------------------

    text_columns = [
        "Store Name",
        "REGION",
        "Zone",
        "Store Type",
        "Store Grade"
    ]

    for col in text_columns:

        df[col] = (
            df[col]
            .fillna("")
            .astype(str)
            .str.strip()
        )

    missing_text_values = [
        "",
        "-",
        "nan",
        "NaN",
        "None",
        "NULL"
    ]

    for col in text_columns:

        df[col] = df[col].replace(
            missing_text_values,
            ""
        )

    # --------------------------------------------------------
    # VALIDATE STORE NAME
    # --------------------------------------------------------

    blank_store_names = df[
        df["Store Name"] == ""
    ]

    if len(blank_store_names) > 0:

        print(
            f"\nWARNING: "
            f"{len(blank_store_names)} rows "
            "have blank Store Name."
        )

        df = df[
            df["Store Name"] != ""
        ].copy()

        print(
            "Rows remaining after removing "
            f"blank Store Names: {len(df)}"
        )

    # --------------------------------------------------------
    # CHECK DUPLICATE STORE NAMES
    # --------------------------------------------------------

    duplicate_mask = (
        df["Store Name"]
        .duplicated(keep=False)
    )

    duplicate_stores = df[
        duplicate_mask
    ].copy()

    if len(duplicate_stores) > 0:

        print(
            "\nWARNING: Duplicate Store Names found:"
        )

        print(
            duplicate_stores[
                [
                    "Store Name",
                    "REGION",
                    "Zone",
                    "Store Type",
                    "DOO",
                    "Store Grade"
                ]
            ].to_string(index=False)
        )

        raise ValueError(
            "\nDuplicate Store Names found "
            "in store_master.xlsx. "
            "Please resolve them before importing."
        )

    # --------------------------------------------------------
    # CLEAN DOO
    # --------------------------------------------------------

    df["DOO"] = df["DOO"].apply(
        clean_excel_date
    )

    # --------------------------------------------------------
    # SHOW STORE GRADE VALUES
    # --------------------------------------------------------

    print("\nStore Grade values found:")

    grade_values = sorted(
        [
            value
            for value in df["Store Grade"].unique()
            if value != ""
        ]
    )

    for grade in grade_values:

        count = (
            df["Store Grade"] == grade
        ).sum()

        print(
            f" - {grade}: {count}"
        )

    # --------------------------------------------------------
    # SHOW STORE TYPE VALUES
    # --------------------------------------------------------

    print("\nStore Type values found:")

    store_type_values = sorted(
        [
            value
            for value in df["Store Type"].unique()
            if value != ""
        ]
    )

    for store_type in store_type_values:

        count = (
            df["Store Type"] == store_type
        ).sum()

        print(
            f" - {store_type}: {count}"
        )

    # --------------------------------------------------------
    # IMPORT INTO MYSQL
    # --------------------------------------------------------

    cursor = connection.cursor()

    insert_sql = """
        INSERT INTO store_master
        (
            store_name,
            region,
            zone,
            store_type,
            doo,
            store_grade
        )
        VALUES
        (
            %s,
            %s,
            %s,
            %s,
            %s,
            %s
        )
        ON DUPLICATE KEY UPDATE

            region = VALUES(region),

            zone = VALUES(zone),

            store_type = VALUES(store_type),

            doo = VALUES(doo),

            store_grade = VALUES(store_grade)
    """

    records_processed = 0

    try:

        values = [
            (row["Store Name"], row["REGION"], row["Zone"],
             row["Store Type"], row["DOO"], row["Store Grade"])
            for _, row in df.iterrows()
        ]
        cursor.executemany(insert_sql, values)
        records_processed = len(values)
        connection.commit()

    except Exception as e:

        connection.rollback()

        print(
            "\nERROR during Store Master import:"
        )

        print(e)

        raise

    finally:

        cursor.close()


# ============================================================
# MAIN PROGRAM
# ============================================================

if __name__ == "__main__":

    connection = create_connection()

    if connection:

        try:

            # ------------------------------------------------
            # 1. EMPLOYEE MASTER
            # ------------------------------------------------

            import_employee_master(
                connection
            )

            # ------------------------------------------------
            # 2. ATTENDANCE
            # ------------------------------------------------

            import_attendance(
                connection
            )

            # ------------------------------------------------
            # 3. STORE MASTER
            # ------------------------------------------------

            import_store_master(
                connection
            )

        finally:

            connection.close()

            print(
                "\nMySQL connection closed."
            )
