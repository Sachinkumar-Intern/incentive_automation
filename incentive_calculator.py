import os
import calendar
import math
from decimal import Decimal, ROUND_HALF_UP
from datetime import date, datetime

import mysql.connector
import pandas as pd


# ============================================================
# DATABASE CONFIGURATION
# ============================================================
try:
    from config import DB_CONFIG as _CFG_DB
except Exception:
    _CFG_DB = {}

DB_CONFIG = {
    "host": os.getenv("INCENTIVE_DB_HOST") or _CFG_DB.get("host", "localhost"),
    "port": int(os.getenv("INCENTIVE_DB_PORT") or _CFG_DB.get("port", 3306)),
    "user": os.getenv("INCENTIVE_DB_USER") or _CFG_DB.get("user", "root"),
    "password": os.getenv("INCENTIVE_DB_PASSWORD") or _CFG_DB.get("password", "Aug@2026"),
    "database": os.getenv("INCENTIVE_DB_NAME") or _CFG_DB.get("database", "incentive_automation"),
}


# ============================================================
# CONSTANTS
# ============================================================
PRERNA = "PRERNA"
DHOOM = "DHOOM"

FT = "FT"
PT = "PT"

ELIGIBLE = "ELIGIBLE"
NOT_ELIGIBLE = "NOT_ELIGIBLE"


# ============================================================
# PRERNA DESIGNATION RULES
# ============================================================
PRERNA_DESIGNATION_RULES = {
    "STORE MANAGER": {
        "achievement_basis": "Store Target",
        "group_des": "SM",
        "ga_group": "Admin",
    },
    "DEPARTMENT MANAGER": {
        "achievement_basis": "Store Target",
        "group_des": "SM",
        "ga_group": "Admin",
    },
    "ASSTT. STORE MANAGER": {
        "achievement_basis": "Store Target",
        "group_des": "ASM/MT",
        "ga_group": "Admin",
    },
    "ASST. STORE MANAGER": {
        "achievement_basis": "Store Target",
        "group_des": "ASM/MT",
        "ga_group": "Admin",
    },
    "ASSTT STORE MANAGER": {
        "achievement_basis": "Store Target",
        "group_des": "ASM/MT",
        "ga_group": "Admin",
    },
    "ASST STORE MANAGER": {
        "achievement_basis": "Store Target",
        "group_des": "ASM/MT",
        "ga_group": "Admin",
    },
    "ASSTT. STORE MANAGER-FMCG": {
        "achievement_basis": "Store Target",
        "group_des": "ASM/MT",
        "ga_group": "Admin",
    },
    "ASST. STORE MANAGER-FMCG": {
        "achievement_basis": "Store Target",
        "group_des": "ASM/MT",
        "ga_group": "Admin",
    },
    "MANAGEMENT TRAINEE": {
        "achievement_basis": "Store Target",
        "group_des": "ASM/MT",
        "ga_group": "Admin",
    },
    "HEAD CASHIER": {
        "achievement_basis": "Store Target",
        "group_des": "HC/FM",
        "ga_group": "Admin",
    },
    "VM-STORE": {
        "achievement_basis": "Store Target",
        "group_des": "HC/FM",
        "ga_group": "Admin",
    },
    "VM - STORE": {
        "achievement_basis": "Store Target",
        "group_des": "HC/FM",
        "ga_group": "Admin",
    },
    "FMCG-PURCHASER": {
        "achievement_basis": "Group Alias Target",
        "group_des": "HC/FM",
        "ga_group": "FMCG",
    },
    "FLOOR MANAGER": {
        "achievement_basis": "Group Alias Target",
        "group_des": "HC/FM",
        "ga_group": "FM",
    },
    "SR. ASSOCIATE": {
        "achievement_basis": "Group Alias Target",
        "group_des": "Rest",
        "ga_group": "Admin",
    },
    "ASSOCIATE": {
        "achievement_basis": "Group Alias Target",
        "group_des": "Rest",
        "ga_group": "GA",
    },
    "RETAIL TRAINEE ASSOCIATE": {
        "achievement_basis": "Group Alias Target",
        "group_des": "Rest",
        "ga_group": "GA",
    },
    "PRO": {
        "achievement_basis": "Store Target",
        "group_des": "Rest",
        "ga_group": "Admin",
    },
    "ASSOCIATE UTILITY": {
        "achievement_basis": "Store Target",
        "group_des": "Rest",
        "ga_group": "Admin",
    },
    "ASSOCIATE BILLING": {
        "achievement_basis": "Store Target",
        "group_des": "Rest",
        "ga_group": "Admin",
    },
    "ASSOCIATE ALTERATION": {
        "achievement_basis": "Store Target",
        "group_des": "Rest",
        "ga_group": "Admin",
    },
    "HOUSE KEEPING": {
        "achievement_basis": "Store Target",
        "group_des": "Rest",
        "ga_group": "Admin",
    },
    "WAREHOUSE COORDINATOR": {
        "achievement_basis": "Store Target",
        "group_des": "Rest",
        "ga_group": "Admin",
    },
    "SUPPORT STAFF": {
        "achievement_basis": "Store Target",
        "group_des": "Rest",
        "ga_group": "Admin",
    },
    "FM-WAREHOUSE": {
        "achievement_basis": "Store Target",
        "group_des": "HC/FM",
        "ga_group": "Admin",
    },
    "RETAIL TRAINEE": {
        "achievement_basis": "Group Alias Target",
        "group_des": "Rest",
        "ga_group": "Admin",
    },
    "ASSOCIATE SLP": {
        "achievement_basis": "Group Alias Target",
        "group_des": "Rest",
        "ga_group": "GA",
    },
}


# ============================================================
# PRERNA INCENTIVE AMOUNTS
# ============================================================
PRERNA_INCENTIVE_AMOUNTS = {
    FT: {
        "STORE MANAGER": 3000,
        "ASSTT. STORE MANAGER": 2000,
        "ASST. STORE MANAGER": 2000,
        "ASSTT STORE MANAGER": 2000,
        "ASST STORE MANAGER": 2000,
        "DEPARTMENT MANAGER":2000,
        "ASSTT. STORE MANAGER-FMCG": 2000,
        "ASST. STORE MANAGER-FMCG": 2000,
        "MANAGEMENT TRAINEE": 2000,
        "HEAD CASHIER": 750,
        "VM-STORE": 750,
        "VM - STORE": 750,
        "FMCG-PURCHASER": 750,
        "FLOOR MANAGER": 750,
        "SR. ASSOCIATE": 500,
        "ASSOCIATE": 500,
        "RETAIL TRAINEE ASSOCIATE": 500,
        "PRO": 500,
        "ASSOCIATE UTILITY": 500,
        "ASSOCIATE BILLING": 500,
        "ASSOCIATE ALTERATION": 500,
        "HOUSE KEEPING": 500,
        "WAREHOUSE COORDINATOR": 500,
        "SUPPORT STAFF": 500,
        "FM-WAREHOUSE": 750,
        "RETAIL TRAINEE": 500,
        "ASSOCIATE SLP": 500,
    },
    PT: {
        "SR. ASSOCIATE": 250,
        "ASSOCIATE": 250,
        "RETAIL TRAINEE ASSOCIATE": 250,
        "PRO": 250,
        "ASSOCIATE UTILITY": 250,
        "ASSOCIATE BILLING": 250,
        "ASSOCIATE ALTERATION": 250,
        "HOUSE KEEPING": 250,
        "WAREHOUSE COORDINATOR": 250,
        "SUPPORT STAFF": 250,
        "RETAIL TRAINEE": 250,
        "ASSOCIATE SLP": 250,
    },
}


# ============================================================
# DHOOM SLABS
# ============================================================
DHOOM_SLABS = {
    "CUSTOMER SERVICE ASSOCIATE": {
        "A+": {100: 2400, 110: 4800},
        "A": {100: 1600, 110: 3200},
        "B": {100: 1400, 110: 2800},
        "C": {100: 1000, 110: 2000},
    },
    "DEPARTMENT MANAGER": {
        "A+": {100: 4800, 110: 9600},
        "A": {100: 3200, 110: 6400},
        "B": {100: 2800, 110: 5600},
        "C": {100: 1600, 110: 3200},
    },
    "STORE MANAGER": {
        "A+": {100: 9600, 110: 19200},
        "A": {100: 6400, 110: 12800},
        "B": {100: 5600, 110: 11200},
        "C": {100: 3200, 110: 6400},
    },
}


# ============================================================
# EXCEL REPORTING
# ============================================================
def export_incentive_report(prerna_rows, dhoom_rows, incentive_month):
    """
    Export one Excel workbook with separate PRERNA and DHOOM sheets.
    """

    output_dir = "incentive_output"
    os.makedirs(output_dir, exist_ok=True)

    output_file = os.path.join(
        output_dir,
        f"incentive_report_{incentive_month.strftime('%Y-%m')}.xlsx",
    )

    prerna_columns = [
        "Code",
        "Name",
        "Designation",
        "Employee Grade",
        "Work Type",
        "DOJ",
        "Store Name",
        "Store Zone",
        "DOO",
        "GA",
        "GA Group",
        "Paid Days",
        "Achievement %",
        "Incentive To Be Paid",
        "Eligibility Status",
        "Rejection Reason",
        "NAPS Continuation",
        "Old Employee Code(s)",
    ]

    dhoom_columns = [
        "Code",
        "Name",
        "Designation",
        "Employee Grade",
        "Work Type",
        "DOJ",
        "Store Name",
        "Store Zone",
        "DOO",
        "Paid Days",
        "Achievement %",
        "Incentive To Be Paid",
        "Eligibility Status",
        "Rejection Reason",
        "NAPS Continuation",
        "Old Employee Code(s)",
    ]

    prerna_df = pd.DataFrame(
        prerna_rows,
        columns=prerna_columns,
    )

    dhoom_df = pd.DataFrame(
        dhoom_rows,
        columns=dhoom_columns,
    )

    with pd.ExcelWriter(
        output_file,
        engine="openpyxl",
    ) as writer:

        prerna_df.to_excel(
            writer,
            sheet_name="PRERNA",
            index=False,
        )

        dhoom_df.to_excel(
            writer,
            sheet_name="DHOOM",
            index=False,
        )

        for sheet_name in ["PRERNA", "DHOOM"]:

            ws = writer.book[sheet_name]

            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions

            # Header formatting
            for cell in ws[1]:
                cell.font = cell.font.copy(bold=True)

            # Auto width
            for column_cells in ws.columns:
                max_length = 0
                column_letter = column_cells[0].column_letter

                for cell in column_cells:
                    value = (
                        ""
                        if cell.value is None
                        else str(cell.value)
                    )

                    max_length = max(
                        max_length,
                        len(value),
                    )

                ws.column_dimensions[
                    column_letter
                ].width = min(
                    max(max_length + 2, 12),
                    35,
                )

            # =================================================
            # IMPORTANT FIX:
            # Achievement % is COLUMN K = 11
            #
            # A Name
            # B Code
            # C DOJ
            # D Store Name
            # E Store Zone
            # F DOO
            # G Designation
            # H Employee Grade
            # I Work Type
            # J Paid Days
            # K Achievement %
            # =================================================
            achievement_col = 11

            for row in range(
                2,
                ws.max_row + 1,
            ):
                ws.cell(
                    row=row,
                    column=achievement_col,
                ).number_format = "0.00"

    print()
    print("=======================================================")
    print("EXCEL REPORT GENERATED")
    print("=======================================================")
    print(
        f"Report file : {os.path.abspath(output_file)}"
    )
    print(
        f"PRERNA rows : {len(prerna_df)}"
    )
    print(
        f"DHOOM rows  : {len(dhoom_df)}"
    )

    return output_file


# ============================================================
# DATABASE CONNECTION
# ============================================================
def get_connection():

    if not DB_CONFIG["password"]:
        raise RuntimeError(
            "MYSQL_PASSWORD is not set."
        )

    connection = mysql.connector.connect(
        **DB_CONFIG
    )

    print("MySQL connection successful.")

    return connection


# ============================================================
# GENERAL HELPERS
# ============================================================
def normalize_text(value):

    if value is None:
        return ""

    try:
        if pd.isna(value):
            return ""
    except Exception:
        pass

    return str(value).strip()


def normalize_key(value):

    text = normalize_text(value).upper()

    text = " ".join(
        text.split()
    )

    return text


def normalize_grade(value):
    return normalize_key(value)


def to_float(value, default=0.0):

    if value is None:
        return default

    try:
        if pd.isna(value):
            return default
    except Exception:
        pass

    try:
        return float(value)
    except (
        TypeError,
        ValueError,
    ):
        return default


def round_achievement_for_display(value):

    if value is None:
        return None

    achievement = to_float(
        value,
        default=None,
    )

    if achievement is None:
        return None

    return float(
        Decimal(
            str(achievement)
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )
    )


# ============================================================
# ROBUST DATE CONVERSION
# ============================================================
def to_date(value):
    """
    Convert MySQL/Pandas/Excel/text date values safely.

    Handles:
      - None
      - NaN / NaT
      - datetime
      - date
      - pandas Timestamp
      - Excel serial dates
      - text dates
      - blank / '-' / NULL / 0 values

    Returns:
        datetime.date or None
    """

    if value is None:
        return None

    # Pandas NaT / NaN
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass

    # Python datetime
    if isinstance(value, datetime):
        return value.date()

    # Python date
    if isinstance(value, date):
        return value

    # Pandas Timestamp
    if isinstance(value, pd.Timestamp):
        return value.date()

    # String values
    if isinstance(value, str):

        text = value.strip()

        if not text:
            return None

        invalid_values = {
            "NA",
            "N/A",
            "NAN",
            "NAT",
            "-",
            "--",
            "NULL",
            "NONE",
            "0",
            "0.0",
        }

        if text.upper() in invalid_values:
            return None

        parsed = pd.to_datetime(
            text,
            errors="coerce",
            dayfirst=True,
        )

        if pd.isna(parsed):
            return None

        return parsed.date()

    # Excel numeric serial date
    if isinstance(value, (int, float)):

        if value == 0:
            return None

        parsed = pd.to_datetime(
            value,
            unit="D",
            origin="1899-12-30",
            errors="coerce",
        )

        if pd.isna(parsed):
            return None

        return parsed.date()

    # Final fallback
    try:

        parsed = pd.to_datetime(
            value,
            errors="coerce",
            dayfirst=True,
        )

        if pd.isna(parsed):
            return None

        return parsed.date()

    except Exception:
        return None


def get_days_in_month(incentive_month):

    return calendar.monthrange(
        incentive_month.year,
        incentive_month.month,
    )[1]


# ============================================================
# ACHIEVEMENT
# ============================================================
def calculate_achievement(
    actual_amount,
    target_amount,
):

    actual = to_float(
        actual_amount
    )

    target = to_float(
        target_amount
    )

    if target <= 0:
        return 0.0

    return (
        actual / target
    ) * 100.0


def calculate_eligibility_achievement(
    achievement_percent,
):
    """
    Eligibility/band rounding:

    1. Round exact achievement to one decimal.
    2. .5 or above rounds upward.
    3. Below .5 rounds downward.

    Examples:
        99.4567 -> 99.5 -> 100
        100.4512 -> 100.5 -> 101
        109.4567 -> 109.5 -> 110
        110.4567 -> 110.5 -> 111
    """

    achievement = to_float(
        achievement_percent
    )

    one_decimal = Decimal(
        str(achievement)
    ).quantize(
        Decimal("0.1"),
        rounding=ROUND_HALF_UP,
    )

    return float(
        math.floor(
            one_decimal
            + Decimal("0.5")
        )
    )


# ============================================================
# WORK TYPE
# ============================================================
def determine_work_type(employee_type):

    value = normalize_key(
        employee_type
    )

    if value == "PART-TIME":
        return PT

    return FT


# ============================================================
# SCHEME
# ============================================================
def determine_scheme(zone):

    if (
        normalize_key(zone)
        == "SOUTH"
    ):
        return DHOOM

    return PRERNA


# ============================================================
# PRERNA RULE LOOKUP
# ============================================================
def get_prerna_rule(designation):

    d = normalize_key(
        designation
    )

    if d in PRERNA_DESIGNATION_RULES:
        return PRERNA_DESIGNATION_RULES[d]

    variants = {
        "ASSTT STORE MANAGER":
            "ASSTT. STORE MANAGER",

        "ASST STORE MANAGER":
            "ASSTT. STORE MANAGER",
            
        "DEPARTMENT MANAGER":
            "DEPARTMENT MANAGER",

        "ASSTT STORE MANAGER-FMCG":
            "ASSTT. STORE MANAGER-FMCG",

        "ASST STORE MANAGER-FMCG":
            "ASSTT. STORE MANAGER-FMCG",

        "VM STORE":
            "VM-STORE",

        "FMCG PURCHASER":
            "FMCG-PURCHASER",

        "FM WAREHOUSE":
            "FM-WAREHOUSE",

        "HOUSEKEEPING":
            "HOUSE KEEPING",
    }

    mapped = variants.get(d)

    if mapped:
        return PRERNA_DESIGNATION_RULES.get(
            mapped
        )

    return None


# ============================================================
# PRERNA BASE INCENTIVE
# ============================================================
def get_prerna_base_incentive(
    work_type,
    designation,
):

    d = normalize_key(
        designation
    )

    amounts = PRERNA_INCENTIVE_AMOUNTS.get(
        work_type,
        {},
    )

    if d in amounts:
        return float(
            amounts[d]
        )

    variants = {
        "ASSTT STORE MANAGER":
            "ASSTT. STORE MANAGER",

        "ASST STORE MANAGER":
            "ASSTT. STORE MANAGER",
            
        "DEPARTMENT MANAGER":
            "DEPARTMENT MANAGER",

        "ASSTT STORE MANAGER-FMCG":
            "ASSTT. STORE MANAGER-FMCG",

        "ASST STORE MANAGER-FMCG":
            "ASSTT. STORE MANAGER-FMCG",

        "VM STORE":
            "VM-STORE",

        "FMCG PURCHASER":
            "FMCG-PURCHASER",

        "FM WAREHOUSE":
            "FM-WAREHOUSE",

        "HOUSEKEEPING":
            "HOUSE KEEPING",
    }

    mapped = variants.get(d)

    if mapped:
        return float(
            amounts.get(
                mapped,
                0,
            )
        )

    return 0.0


# ============================================================
# DHOOM DESIGNATION
# ============================================================
def get_dhoom_designation(
    designation
):

    d = normalize_key(
        designation
    )

    if d == "STORE MANAGER":
        return (
            "SM",
            "STORE MANAGER",
        )

    if d in {
        "ASSTT. STORE MANAGER",
        "ASST STORE MANAGER",
        "ASSTT STORE MANAGER",
        "MANAGEMENT TRAINEE",
        "DEPARTMENT MANAGER",
        "ASSTT. STORE MANAGER-FMCG",
        "ASST STORE MANAGER-FMCG",
        "ASSTT STORE MANAGER-FMCG",
    }:
        return (
            "ASM/MT",
            "DEPARTMENT MANAGER",
        )

    dhoom_grouping = {
        "FLOOR MANAGER": "HC/FM",
        "HEAD CASHIER": "HC/FM",
        "FMCG-PURCHASER": "HC/FM",
        "VM-STORE": "HC/FM",
        "ASSOCIATE": "Rest",
        "TRAINEE": "Rest",
        "ASSOCIATE BILLING": "Rest",
        "RETAIL TRAINEE ASSOCIATE": "Rest",
        "ASSOCIATE ALTERATION": "Rest",
        "ASSOCIATE UTILITY": "Rest",
        "SR. ASSOCIATE": "Rest",
        "PRO": "Rest",
        "ASSOCIATE SLP": "Rest",
    }

    group_des = dhoom_grouping.get(
        d
    )

    if group_des is not None:
        return (
            group_des,
            "CUSTOMER SERVICE ASSOCIATE",
        )

    variants = {
        "ASSTT STORE MANAGER":
            "ASSTT. STORE MANAGER",

        "ASST STORE MANAGER":
            "ASSTT. STORE MANAGER",

        "ASSTT STORE MANAGER-FMCG":
            "ASSTT. STORE MANAGER-FMCG",

        "ASST STORE MANAGER-FMCG":
            "ASSTT. STORE MANAGER-FMCG",

        "VM STORE":
            "VM-STORE",

        "FMCG PURCHASER":
            "FMCG-PURCHASER",

        "SR ASSOCIATE":
            "SR. ASSOCIATE",
    }

    mapped = variants.get(
        d
    )

    if (
        mapped
        and mapped in dhoom_grouping
    ):
        return (
            dhoom_grouping[mapped],
            "CUSTOMER SERVICE ASSOCIATE",
        )

    return None


# ============================================================
# LATEST ATTENDANCE MONTH
# ============================================================
def get_latest_attendance_month(
    connection
):

    configured_month = (os.getenv("INCENTIVE_MONTH") or "").strip()
    if configured_month:
        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y-%m", "%B %Y", "%b-%y"):
            try:
                dt = pd.to_datetime(configured_month, format=fmt, errors="raise")
                return dt.date().replace(day=1)
            except Exception:
                continue
        try:
            dt = pd.to_datetime(configured_month, dayfirst=True, errors="raise")
            return dt.date().replace(day=1)
        except Exception:
            pass

    cursor = connection.cursor()

    cursor.execute(
        """
        SELECT MAX(attendance_month)
        FROM employee_attendance
        """
    )

    row = cursor.fetchone()

    cursor.close()

    if (
        not row
        or row[0] is None
    ):
        raise RuntimeError(
            "No attendance month found in employee_attendance."
        )

    value = row[0]

    if isinstance(
        value,
        datetime,
    ):
        return value.date()

    return value


# ============================================================
# SCHEME IDS
# ============================================================
def get_scheme_ids(
    connection
):

    cursor = connection.cursor(
        dictionary=True
    )

    cursor.execute(
        """
        SELECT
            scheme_id,
            scheme_code
        FROM incentive_scheme
        WHERE active = 1
          AND UPPER(TRIM(scheme_code))
              IN ('PRERNA', 'DHOOM')
        """
    )

    rows = cursor.fetchall()

    cursor.close()

    result = {}

    for row in rows:

        result[
            normalize_key(
                row["scheme_code"]
            )
        ] = row["scheme_id"]

    if PRERNA not in result:
        raise RuntimeError(
            "Active scheme not found: PRERNA"
        )

    if DHOOM not in result:
        raise RuntimeError(
            "Active scheme not found: DHOOM"
        )

    return result


# ============================================================
# RULE LOOKUP
# ============================================================
def get_rule_value(
    connection,
    scheme_id,
    rule_code,
    default=None,
):

    cursor = connection.cursor()

    cursor.execute(
        """
        SELECT
            numeric_value,
            text_value
        FROM incentive_rule
        WHERE scheme_id = %s
          AND rule_code = %s
          AND active = 1
        LIMIT 1
        """,
        (
            scheme_id,
            rule_code,
        ),
    )

    row = cursor.fetchone()

    cursor.close()

    if not row:
        return default

    numeric_value, text_value = row

    if numeric_value is not None:
        return numeric_value

    return (
        text_value
        if text_value is not None
        else default
    )


def get_numeric_rule(
    connection,
    scheme_id,
    rule_code,
    default=None,
):

    value = get_rule_value(
        connection,
        scheme_id,
        rule_code,
        default=default,
    )

    if value is None:

        if default is not None:
            return float(default)

        raise RuntimeError(
            f"Rule not found or has no value: "
            f"{rule_code}"
        )

    try:
        return float(value)

    except (
        TypeError,
        ValueError,
    ):

        raise RuntimeError(
            f"Rule {rule_code} is not numeric: "
            f"{value}"
        )


# ============================================================
# LOAD EMPLOYEE + ATTENDANCE
# ============================================================
def load_employee_attendance(
    connection,
    incentive_month,
):

    cursor = connection.cursor(
        dictionary=True
    )

    cursor.execute(
        """
        SELECT
            e.employee_id,
            e.employee_code,
            e.employee_name,
            e.employee_type,
            e.naps_to_pt,
            e.designation,
            e.grade,
            e.date_of_joining,
            e.date_of_leaving,
            e.zone,
            e.region,
            e.store_name,

            a.attendance_month,
            a.total_days,
            a.present_days,
            a.leave_days,
            a.absent_days,
            a.half_days,
            a.wo_days,
            a.holiday_days,
            a.paid_days AS paid_days

        FROM employee_master e

        LEFT JOIN employee_attendance a
            ON a.employee_id = e.employee_id
           AND a.attendance_month = %s

        WHERE a.employee_id IS NOT NULL

           -- Include every OLD code that has NAPS TO PT populated,
           -- even if that old code has no attendance row for this month.
           OR (
                e.naps_to_pt IS NOT NULL
                AND TRIM(e.naps_to_pt) <> ''
           )

           -- Include every NEW code referenced by another employee's
           -- NAPS TO PT value, even if the NEW code has no attendance row.
           OR EXISTS (
                SELECT 1
                FROM employee_master old_e
                WHERE old_e.naps_to_pt IS NOT NULL
                  AND TRIM(old_e.naps_to_pt) <> ''
                  AND TRIM(old_e.naps_to_pt) = TRIM(e.employee_code)
           )

        ORDER BY e.employee_id
        """,
        (
            incentive_month,
        ),
    )

    rows = cursor.fetchall()
    cursor.close()
    return rows


# ============================================================
# NAPS TO PT / EMPLOYEE CODE CONTINUATION
# ============================================================
def build_naps_continuations(employees, incentive_month):
    """
    Build NAPS TO PT old-code -> new-code links.

    IMPORTANT BUSINESS RULE:
      If the old employee record has NAPS TO PT populated, that value is
      the NEW employee code of the same logical employee.  For the current
      incentive calculation, old + new attendance is combined and the
      incentive is calculated ONLY against the NEW employee code.

      We intentionally do NOT reject the NAPS employee because the old code
      has a same-month Date Of Leaving or the new code has a same-month
      Date Of Joining.  NAPS is an employee-code continuation, not a genuine
      new joiner.
    """
    by_code = {}

    for employee in employees:
        code = normalize_key(employee.get("employee_code"))
        if code:
            by_code[code] = employee

    continuations = {}
    old_codes = set()

    for old_employee in employees:
        old_code = normalize_key(old_employee.get("employee_code"))
        new_code = normalize_key(old_employee.get("naps_to_pt"))

        if not old_code or not new_code or old_code == new_code:
            continue

        # NAPS TO PT itself is the source of truth for the code continuation.
        # Do not make this dependent on DOJ/DOL dates because those dates are
        # exactly what caused the normal joining/exit rules to reject NAPS.
        if new_code not in by_code:
            continue

        continuations[old_code] = new_code
        old_codes.add(old_code)

    return continuations, old_codes


def resolve_final_employee_code(employee_code, continuations):
    """Resolve an employee code to the final/current code."""
    code = normalize_key(employee_code)
    visited = set()

    while code in continuations and code not in visited:
        visited.add(code)
        code = continuations[code]

    return code


def aggregate_attendance(rows):
    """
    Combine monthly attendance measures for linked old/new employee codes.

    Paid Days is deliberately summed because the business rule requires
    old-code Paid Days + new-code Paid Days for the transition month.
    """
    numeric_fields = [
        "total_days",
        "present_days",
        "leave_days",
        "absent_days",
        "half_days",
        "wo_days",
        "holiday_days",
        "paid_days",
    ]

    result = {}

    for field in numeric_fields:
        result[field] = sum(
            to_float(row.get(field))
            for row in rows
        )

    result["attendance_month"] = (
        rows[0].get("attendance_month")
        if rows
        else None
    )

    return result


def prepare_naps_employee_records(employees, incentive_month):
    """
    Prepare the logical employees that the incentive engine will process.

    IMPORTANT:
      NAPS TO PT is the source of truth for an old-code -> new-code
      employee-code continuation.

    For every valid NAPS link:
      - old and new employee records are identified from Employee Master
      - old and new attendance are combined when available
      - only the NEW code is processed for incentive/report output
      - NEW code's Employee Master data is used
      - NEW code's GA assignment is used
      - NEW code's target is used
      - old code receives no separate incentive result
      - the report shows NAPS Continuation = YES and the old code on
        the NEW employee row

    Employees without NAPS TO PT continue through normal processing.
    """
    by_code = {}

    for employee in employees:
        code = normalize_key(employee.get("employee_code"))
        if code:
            by_code[code] = employee

    continuations, old_codes = build_naps_continuations(
        employees,
        incentive_month,
    )

    # Group attendance by final/current code.
    grouped = {}
    source_codes = {}

    for employee in employees:
        source_code = normalize_key(
            employee.get("employee_code")
        )

        if not source_code:
            continue

        final_code = resolve_final_employee_code(
            source_code,
            continuations,
        )

        grouped.setdefault(final_code, []).append(employee)
        source_codes.setdefault(final_code, []).append(
            employee.get("employee_code")
        )

    prepared = []

    for final_code, source_rows in grouped.items():
        final_employee = by_code.get(final_code)

        if final_employee is None:
            continue

        is_continuation = (
            final_code in {
                normalize_key(code)
                for code in continuations.values()
            }
            and any(
                normalize_key(code) != final_code
                for code in source_codes.get(final_code, [])
                if code is not None
            )
        )

        # Only a genuine NAPS transition gets combined attendance.
        # If the final code is not the target of a valid transition,
        # this remains an ordinary one-code employee.
        combined_attendance = aggregate_attendance(source_rows)

        prepared.append({
            "employee": final_employee,
            "attendance": combined_attendance,
            "is_naps_continuation": is_continuation,
            "source_employee_codes": [
                str(code).strip()
                for code in source_codes.get(final_code, [])
                if code is not None
                and str(code).strip()
            ],
        })

    return prepared, continuations, old_codes


def cleanup_old_naps_calculations(
    connection,
    incentive_month,
    old_codes,
    employees,
):
    """
    Remove any old-code calculation rows for the transition month.

    This prevents an old-code payout from remaining in the database when
    the same logical employee is now being paid under the new code.
    """
    if not old_codes:
        return 0

    employee_ids = []

    for employee in employees:
        code = normalize_key(
            employee.get("employee_code")
        )

        if (
            code in old_codes
            and employee.get("employee_id") is not None
        ):
            employee_ids.append(
                employee["employee_id"]
            )

    if not employee_ids:
        return 0

    placeholders = ",".join(
        ["%s"] * len(employee_ids)
    )

    query = f"""
        DELETE FROM incentive_calculation
        WHERE incentive_month = %s
          AND employee_id IN ({placeholders})
    """

    cursor = connection.cursor()

    cursor.execute(
        query,
        [incentive_month] + employee_ids,
    )

    deleted = cursor.rowcount

    cursor.close()

    return deleted


# ============================================================
# STORE MASTER
# ============================================================
def load_store_lookup(
    connection
):

    cursor = connection.cursor(
        dictionary=True
    )

    cursor.execute(
        """
        SELECT
            store_id,
            store_name,
            zone,
            region,
            store_grade,
            store_type,
            doo
        FROM store_master
        """
    )

    rows = cursor.fetchall()

    cursor.close()

    lookup = {}

    for row in rows:

        key = normalize_key(
            row["store_name"]
        )

        if not key:
            continue

        if key not in lookup:
            lookup[key] = row

    return lookup


# ============================================================
# PRERNA COMPOSITE GA GROUPS
# ============================================================
# These are assignment-level GA groups. They are NOT physical sales
# aliases in sales_performance. When an employee is assigned one of
# these groups, the component GA rows for that store are combined.
#
# Direct GA assignments remain unchanged:
#   FOOD -> FOOD only
#   INFT -> INFT only
#
# Composite assignments:
#   FMCG      -> FOOD + N-FOOD + STPLS
#   FM-KIDS   -> INFT + K-ACC + KB-LWR + KB-SETS + KB-UPR
#                + KG-LWR + KG-SETS + KG-UPR
#   FM-LADIES -> L-ACC + L-LOW + LU-ETN + LU-TOP + SAR
#   FM-MENS   -> M-ACC + M-ETN + M-LWR + MU-SHRT + MU-TEE
COMPOSITE_GA_COMPONENTS = {
    "FMCG": [
        "FOOD",
        "N-FOOD",
        "STPLS",
    ],
    "FM-KIDS": [
        "INFT",
        "K-ACC",
        "KB-LWR",
        "KB-SETS",
        "KB-UPR",
        "KG-LWR",
        "KG-SETS",
        "KG-UPR",
    ],
    "FM-LADIES": [
        "L-ACC",
        "L-LOW",
        "LU-ETN",
        "LU-TOP",
        "SAR",
    ],
    "FM-MENS": [
        "M-ACC",
        "M-ETN",
        "M-LWR",
        "MU-SHRT",
        "MU-TEE",
    ],
}

COMPOSITE_GA_ALIASES = {
    "FMCG": "FMCG",
    "FM-KIDS": "FM-KIDS",
    "FK-KIDS": "FM-KIDS",
    "FM KIDS": "FM-KIDS",
    "FM-LADIES": "FM-LADIES",
    "FM LADIES": "FM-LADIES",
    "FM-MENS": "FM-MENS",
    "FM MENS": "FM-MENS",
}


def canonical_ga_alias(value):
    alias = normalize_key(value)
    return COMPOSITE_GA_ALIASES.get(alias, alias)


def build_composite_ga_sales(rows, incentive_month):
    """Create store-wise synthetic sales rows for composite GA assignments."""
    combined = {}

    for row in rows:
        if normalize_key(row.get("source_type")) != "GA":
            continue

        store_id = row.get("store_id")
        source_alias = normalize_key(row.get("ga_group_alias"))

        if not store_id or not source_alias:
            continue

        for composite_alias, components in COMPOSITE_GA_COMPONENTS.items():
            if source_alias not in components:
                continue

            key = (store_id, composite_alias)

            if key not in combined:
                combined[key] = {
                    "net_sales": 0.0,
                    "target_sales": 0.0,
                }

            combined[key]["net_sales"] += to_float(
                row.get("net_sales")
            )
            combined[key]["target_sales"] += to_float(
                row.get("target_sales")
            )

    result = {}

    for (store_id, composite_alias), totals in combined.items():
        actual = totals["net_sales"]
        target = totals["target_sales"]

        result[(store_id, composite_alias)] = {
            "performance_id": None,
            "performance_month": incentive_month,
            "store_id": store_id,
            "region": None,
            "source_type": "GA",
            "ga_group_alias": composite_alias,
            "net_sales": actual,
            "target_sales": target,
            "achievement_percent": calculate_achievement(
                actual,
                target,
            ),
        }

    return result


# ============================================================
# SALES
# ============================================================
def load_sales_lookup(
    connection,
    incentive_month,
):

    cursor = connection.cursor(
        dictionary=True
    )

    cursor.execute(
        """
        SELECT
            performance_id,
            performance_month,
            store_id,
            region,
            source_type,
            ga_group_alias,
            net_sales,
            target_sales,
            achievement_percent

        FROM sales_performance

        WHERE performance_month = %s
        """,
        (
            incentive_month,
        ),
    )

    rows = cursor.fetchall()

    cursor.close()

    result = {
        "ROI": {},
        "SOUTH": {},
        "GA": {},
    }

    for row in rows:

        source = normalize_key(
            row["source_type"]
        )

        store_id = row["store_id"]

        if not store_id:
            continue

        if source == "ROI":

            result["ROI"][
                store_id
            ] = row

        elif source == "SOUTH":

            result["SOUTH"][
                store_id
            ] = row

        elif source == "GA":

            alias = normalize_key(
                row["ga_group_alias"]
            )

            if not alias:
                continue

            key = (
                store_id,
                alias,
            )

            if key not in result["GA"]:
                result["GA"][key] = row

    # Create synthetic rows for composite GA assignments.
    # No database row named FM-KIDS/FMCG/etc. is required.
    result["GA"].update(
        build_composite_ga_sales(
            rows,
            incentive_month,
        )
    )

    return result


# ============================================================
# MONTHLY GA ASSIGNMENTS
# ============================================================
def load_monthly_ga_assignments(
    connection,
    incentive_month,
):

    cursor = connection.cursor(
        dictionary=True
    )

    cursor.execute(
        """
        SELECT
            a.employee_id,
            e.employee_code,
            e.employee_name,
            a.store_id,
            a.ga_alias

        FROM employee_ga_assignment a

        INNER JOIN employee_master e
            ON e.employee_id = a.employee_id

        WHERE a.assignment_month = %s
        """,
        (
            incentive_month,
        ),
    )

    rows = cursor.fetchall()

    cursor.close()

    lookup = {}

    for row in rows:

        code = normalize_key(
            row["employee_code"]
        )

        alias = normalize_key(
            row["ga_alias"]
        )

        if not code or not alias:
            continue

        lookup[code] = {
            "employee_id":
                row["employee_id"],

            "employee_code":
                row["employee_code"],

            "employee_name":
                row["employee_name"],

            "store_id":
                row["store_id"],

            "ga_alias":
                alias,
        }

    return lookup


# ============================================================
# STORE MONTHLY STATUS
# ============================================================
def load_store_monthly_status(
    connection,
    incentive_month,
):

    cursor = connection.cursor(
        dictionary=True
    )

    cursor.execute(
        """
        SELECT
            store_id,
            incentive_month,
            is_nso,
            days_operated,
            total_days_in_month,
            store_grade_override

        FROM store_monthly_status

        WHERE incentive_month = %s
        """,
        (
            incentive_month,
        ),
    )

    rows = cursor.fetchall()

    cursor.close()

    return {
        row["store_id"]: row
        for row in rows
    }


# ============================================================
# STORE NSO
# ============================================================
def is_store_nso(
    store,
    monthly_status,
):

    """
    Store is NSO when:

      1. store_monthly_status explicitly says is_nso = 1

      OR

      2. Store Master store_type indicates NSO/new store
         AND DOO is in the incentive month.

    The actual incentive-month comparison is performed
    by get_nso_details().
    """

    if monthly_status is not None:
        return bool(
            monthly_status.get(
                "is_nso"
            )
        )

    if not store:
        return False

    store_type = normalize_key(
        store.get("store_type")
    )

    return store_type in {
        "NSO",
        "NEW STORE",
        "NEWSTORE",
        "NEW STORE OPENING",
        "NEW STORE - NSO",
    }


def get_nso_details(
    store,
    monthly_status,
    incentive_month,
    days_in_month,
):

    if not store:

        return {
            "is_nso": False,
            "days_operated":
                float(days_in_month),
            "total_days":
                float(days_in_month),
            "grade_override": None,
        }

    doo = to_date(
        store.get("doo")
    )

    store_type = normalize_key(
        store.get("store_type")
    )

    explicit_nso = (
        bool(
            monthly_status.get(
                "is_nso"
            )
        )
        if monthly_status is not None
        else False
    )

    type_is_nso = store_type in {
        "NSO",
        "NEW STORE",
        "NEWSTORE",
        "NEW STORE OPENING",
        "NEW STORE - NSO",
    }

    opened_this_month = (
        doo is not None
        and doo.year
            == incentive_month.year
        and doo.month
            == incentive_month.month
    )

    is_nso = (
        explicit_nso
        or (
            type_is_nso
            and opened_this_month
        )
    )

    if (
        monthly_status is not None
        and is_nso
    ):

        days_operated = to_float(
            monthly_status.get(
                "days_operated"
            ),
            days_in_month,
        )

        total_days = to_float(
            monthly_status.get(
                "total_days_in_month"
            ),
            days_in_month,
        )

        grade_override = (
            monthly_status.get(
                "store_grade_override"
            )
        )

    elif (
        is_nso
        and doo is not None
    ):

        days_operated = max(
            0,
            days_in_month
            - doo.day
            + 1,
        )

        total_days = float(
            days_in_month
        )

        grade_override = None

    else:

        days_operated = float(
            days_in_month
        )

        total_days = float(
            days_in_month
        )

        grade_override = None

    return {
        "is_nso": is_nso,
        "days_operated":
            days_operated,
        "total_days":
            total_days,
        "grade_override":
            grade_override,
    }


# ============================================================
# ELIGIBILITY
# ============================================================
def check_eligibility(
    employee,
    attendance,
    incentive_month,
    scheme_code,
    connection,
    scheme_id,
    is_naps_continuation=False,
):

    """
    Eligibility rules:

      FT = every employee type except Part-time.
      PT = Part-time only.

      FT minimum Paid Days = 20.
      PT minimum Paid Days = 10.

      New joiners after 11th are rejected.
      Same-month joiners are rejected.
      Same-month exits are rejected.
      Following-month exit/on-notice remains eligible.

    IMPORTANT:
      date_of_leaving is read from employee_master.
      This function does NOT modify Paid Days.
    """

    # ========================================================
    # SAME-MONTH EXIT
    # ========================================================
    leaving_date = to_date(
        employee.get(
            "date_of_leaving"
        )
    )

    if (
        not is_naps_continuation
        and leaving_date is not None
        and leaving_date.year
            == incentive_month.year
        and leaving_date.month
            == incentive_month.month
    ):

        return (
            False,
            "Employee exited during incentive month",
        )

    # ========================================================
    # WORK TYPE / PAID DAYS
    # ========================================================
    work_type = determine_work_type(
        employee.get(
            "employee_type"
        )
    )

    paid_days = to_float(
        attendance.get(
            "paid_days"
        )
    )

    minimum_paid_days = (
        10.0
        if work_type == PT
        else 20.0
    )

    if (
        paid_days
        < minimum_paid_days
    ):

        return (
            False,
            "Paid days below minimum requirement "
        )

    # ========================================================
    # JOINING DATE
    # ========================================================
    joining_date = to_date(
        employee.get(
            "date_of_joining"
        )
    )

    if joining_date is not None and not is_naps_continuation:

        # PRERNA: a join date after the 12th makes the employee
        # ineligible for the immediately following month.
        # The employee can be considered from the month after that,
        # subject to all existing eligibility conditions.
        # NAPS continuation is excluded from this check.
        if scheme_code == PRERNA:

            # Same-month joining: reject with the existing reason.
            # Do this before the cutoff-date check so the same-month
            # employee is not rejected by the cutoff rule instead.
            if (
                joining_date.year
                    == incentive_month.year
                and joining_date.month
                    == incentive_month.month
            ):

                return (
                    False,
                    "Employee joined during incentive month",
                )

            # Immediately following month + DOJ after 12th.
            is_next_month = (
                (
                    incentive_month.year
                    == joining_date.year
                    and incentive_month.month
                    == joining_date.month + 1
                )
                or (
                    joining_date.month == 12
                    and incentive_month.year
                        == joining_date.year + 1
                    and incentive_month.month == 1
                )
            )

            if (
                is_next_month
                and joining_date.day > 12
            ):

                return (
                    False,
                    "Employee joined after 12th; "
                    "not eligible for next month incentive",
                )

            # Existing PRERNA cutoff-date logic remains unchanged
            # for all other joining-date cases.
            cutoff_day = 11

            rule_code = (
                "PRERNA_JOINING_CUTOFF_DAY"
            )

        else:

            # Existing DHOOM joining-date logic remains unchanged.
            cutoff_day = 11

            rule_code = (
                "DHOOM_JOINING_CUTOFF_DAY"
            )

        configured_cutoff = (
            get_rule_value(
                connection,
                scheme_id,
                rule_code,
                default=cutoff_day,
            )
        )

        try:
            cutoff_day = int(
                float(
                    configured_cutoff
                )
            )

        except (
            TypeError,
            ValueError,
        ):
            cutoff_day = 11

        cutoff_date = date(
            incentive_month.year,
            incentive_month.month,
            cutoff_day,
        )

        if (
            joining_date
            > cutoff_date
        ):

            return (
                False,
                "Employee joined after cutoff date "
                f"({joining_date} > "
                f"{cutoff_date})",
            )

        # Same-month joining for DHOOM remains unchanged.
        if (
            scheme_code != PRERNA
            and joining_date.year
                == incentive_month.year
            and joining_date.month
                == incentive_month.month
        ):

            return (
                False,
                "Employee joined during incentive month",
            )

    return True, None


# ============================================================
# PRERNA CALCULATION
# ============================================================
def calculate_prerna(
    employee,
    store,
    sales,
    ga_assignment,
    incentive_month,
    scheme_id,
    connection,
    monthly_status,
    days_in_month,
):

    result = {
        "target_amount": 0.0,
        "actual_amount": 0.0,
        "achievement_percent": 0.0,
        "base_incentive": 0.0,
        "attendance_factor": 1.0,
        "pt_factor": 1.0,
        "nso_factor": 1.0,
        "gross_incentive": 0.0,
        "final_incentive": 0.0,
        "store_grade":
            store.get(
                "store_grade"
            )
            if store
            else None,
        "group_des": None,
        "ga_group": None,
        "ga_alias": None,
        "achievement_basis": None,
        "rejection_reason": None,
    }

    rule = get_prerna_rule(
        employee["designation"]
    )

    if rule is None:

        result[
            "rejection_reason"
        ] = (
            "Designation not covered by "
            "PRERNA grading: "
            f"'{employee['designation']}'"
        )

        return result

    result["group_des"] = (
        rule["group_des"]
    )

    result["ga_group"] = (
        rule["ga_group"]
    )

    result["achievement_basis"] = (
        rule["achievement_basis"]
    )

    work_type = determine_work_type(
        employee["employee_type"]
    )

    # ========================================================
    # ADMIN / STORE GA VALIDATION
    # ========================================================
    # PRERNA rule:
    # If the employee is assigned ADMIN or STORE, first check the
    # designation rule.
    #
    # - achievement_basis == "Store Target"
    #       -> use the existing Store Target calculation.
    #
    # - any other achievement basis
    #       -> assigned GA is wrong.
    #
    # Direct GAs and composite GAs do NOT enter this block.
    assigned_ga = canonical_ga_alias(
        ga_assignment.get("ga_alias")
    ) if ga_assignment else ""

    if assigned_ga in {"ADMIN", "STORE"}:
        if rule.get("achievement_basis") != "Store Target":
            result["rejection_reason"] = "Wrong GA"
            return result

        result["achievement_basis"] = "Store Target"

    # ========================================================
    # STORE TARGET
    # ========================================================
    if (
        result["achievement_basis"]
        == "Store Target"
    ):

        if not store:

            result[
                "rejection_reason"
            ] = (
                "Store not found in store_master; "
                "store target cannot be calculated"
            )

            return result

        store_id = store[
            "store_id"
        ]

        sales_row = sales[
            "ROI"
        ].get(
            store_id
        )

        if sales_row is None:

            result[
                "rejection_reason"
            ] = (
                "ROI store sales record not found for store"
            )

            return result

        target = to_float(
            sales_row[
                "target_sales"
            ]
        )

        actual = to_float(
            sales_row[
                "net_sales"
            ]
        )

        achievement = (
            calculate_achievement(
                actual,
                target,
            )
        )

        result[
            "target_amount"
        ] = target

        result[
            "actual_amount"
        ] = actual

        result[
            "achievement_percent"
        ] = achievement

        minimum_achievement = (
            get_numeric_rule(
                connection,
                scheme_id,
                "PRERNA_MIN_ACHIEVEMENT",
                default=100,
            )
        )

        eligibility_achievement = (
            calculate_eligibility_achievement(
                achievement
            )
        )

        if (
            eligibility_achievement
            < minimum_achievement
        ):

            result[
                "rejection_reason"
            ] = (
                "Achievement below minimum requirement "
            )

            return result

    # ========================================================
    # GROUP ALIAS TARGET
    # ========================================================
    else:

        if not ga_assignment:

            result[
                "rejection_reason"
            ] = (
                "Monthly GA assignment not available "
            )

            return result

        ga_alias = canonical_ga_alias(
            ga_assignment[
                "ga_alias"
            ]
        )

        if not ga_alias:

            result[
                "rejection_reason"
            ] = (
                "Monthly GA assignment is blank for employee "
            )

            return result

        result[
            "ga_alias"
        ] = ga_alias

        if not store:

            result[
                "rejection_reason"
            ] = (
                "Store not found in store_master; "
                "GA sales row cannot be located"
            )

            return result

        store_id = store[
            "store_id"
        ]

        # Direct GA assignments use their own row. Composite assignments
        # use the synthetic combined row created by load_sales_lookup().
        effective_ga_alias = canonical_ga_alias(
            ga_alias
        )

        sales_row = sales[
            "GA"
        ].get(
            (
                store_id,
                effective_ga_alias,
            )
        )

        if sales_row is None:

            result[
                "rejection_reason"
            ] = (
                "GA sales record not found for assigned GA "
                f"'{ga_alias}'"
            )

            return result

        target = to_float(
            sales_row[
                "target_sales"
            ]
        )

        actual = to_float(
            sales_row[
                "net_sales"
            ]
        )

        achievement = (
            calculate_achievement(
                actual,
                target,
            )
        )

        result[
            "target_amount"
        ] = target

        result[
            "actual_amount"
        ] = actual

        result[
            "achievement_percent"
        ] = achievement

        minimum_ga_target = (
            get_numeric_rule(
                connection,
                scheme_id,
                "PRERNA_GA_MIN_TARGET",
                default=75000,
            )
        )

        if (
            target
            < minimum_ga_target
        ):

            result[
                "rejection_reason"
            ] = (
                "GA target below minimum requirement "
            )

            return result

        minimum_achievement = (
            get_numeric_rule(
                connection,
                scheme_id,
                "PRERNA_MIN_ACHIEVEMENT",
                default=100,
            )
        )

        eligibility_achievement = (
            calculate_eligibility_achievement(
                achievement
            )
        )

        if (
            eligibility_achievement
            < minimum_achievement
        ):

            result[
                "rejection_reason"
            ] = (
                "Achievement below minimum requirement "
            )

            return result

    # ========================================================
    # BASE INCENTIVE
    # ========================================================
    base = get_prerna_base_incentive(
        work_type,
        employee["designation"],
    )

    if base <= 0:

        result[
            "rejection_reason"
        ] = (
            "No PRERNA incentive amount found for "
            f"{work_type} / "
            f"{employee['designation']}"
        )

        return result

    result[
        "base_incentive"
    ] = base

    if work_type == PT:
        result[
            "pt_factor"
        ] = 0.50

    # ========================================================
    # NSO
    # ========================================================
    nso = get_nso_details(
        store,
        monthly_status,
        incentive_month,
        days_in_month,
    )

    if nso["is_nso"]:

        minimum_nso_days = (
            get_numeric_rule(
                connection,
                scheme_id,
                "PRERNA_NSO_MIN_DAYS",
                default=7,
            )
        )

        if (
            nso["days_operated"]
            <= minimum_nso_days
        ):

            result[
                "rejection_reason"
            ] = (
                "NSO operating days not above minimum requirement "
                f"({nso['days_operated']:.0f} <= "
                f"{minimum_nso_days:.0f})"
            )

            return result

        if (
            nso["total_days"]
            > 0
        ):

            result[
                "nso_factor"
            ] = (
                nso["days_operated"]
                / nso["total_days"]
            )

    result[
        "gross_incentive"
    ] = (
        result["base_incentive"]
        * result["attendance_factor"]
        * result["pt_factor"]
        * result["nso_factor"]
    )

    result[
        "final_incentive"
    ] = result[
        "gross_incentive"
    ]

    return result


# ============================================================
# DHOOM CALCULATION
# ============================================================
def calculate_dhoom(
    employee,
    store,
    sales,
    incentive_month,
    scheme_id,
    connection,
    monthly_status,
    days_in_month,
):

    result = {
        "target_amount": 0.0,
        "actual_amount": 0.0,
        "achievement_percent": 0.0,
        "base_incentive": 0.0,
        "attendance_factor": 1.0,
        "pt_factor": 1.0,
        "nso_factor": 1.0,
        "gross_incentive": 0.0,
        "final_incentive": 0.0,
        "store_grade":
            store.get(
                "store_grade"
            )
            if store
            else None,
        "group_des": None,
        "ga_group": None,
        "ga_alias": None,
        "achievement_basis":
            "Store Target",
        "rejection_reason": None,
    }

    if not store:

        result[
            "rejection_reason"
        ] = (
            "Store not found in store_master"
        )

        return result

    dhoom_mapping = (
        get_dhoom_designation(
            employee["designation"]
        )
    )

    if dhoom_mapping is None:

        result[
            "rejection_reason"
        ] = (
            "Designation not covered by DHOOM: "
            f"'{employee['designation']}'"
        )

        return result

    dhoom_group, dhoom_slab_designation = (
        dhoom_mapping
    )

    result[
        "group_des"
    ] = dhoom_group

    result[
        "ga_group"
    ] = "SOUTH"

    store_id = store[
        "store_id"
    ]

    sales_row = sales[
        "SOUTH"
    ].get(
        store_id
    )

    if sales_row is None:

        result[
            "rejection_reason"
        ] = (
            "SOUTH sales record not found for store"
        )

        return result

    target = to_float(
        sales_row[
            "target_sales"
        ]
    )

    actual = to_float(
        sales_row[
            "net_sales"
        ]
    )

    achievement = (
        calculate_achievement(
            actual,
            target,
        )
    )

    result[
        "target_amount"
    ] = target

    result[
        "actual_amount"
    ] = actual

    result[
        "achievement_percent"
    ] = achievement

    minimum_achievement = (
        get_numeric_rule(
            connection,
            scheme_id,
            "DHOOM_MIN_ACHIEVEMENT",
            default=100,
        )
    )

    eligibility_achievement = (
        calculate_eligibility_achievement(
            achievement
        )
    )

    if (
        eligibility_achievement
        < minimum_achievement
    ):

        result[
            "rejection_reason"
        ] = (
            "Achievement below minimum requirement "
        )

        return result

    grade = normalize_grade(
        store.get(
            "store_grade"
        )
    )

    nso = get_nso_details(
        store,
        monthly_status,
        incentive_month,
        days_in_month,
    )

    # ========================================================
    # NSO GRADE DEFAULT
    # ========================================================
    if nso["is_nso"]:

        configured_grade = (
            nso.get(
                "grade_override"
            )
        )

        if configured_grade:
            grade = normalize_grade(
                configured_grade
            )
        else:
            grade = "A"

    result[
        "store_grade"
    ] = grade

    # ========================================================
    # ACHIEVEMENT BAND
    # ========================================================
    if nso["is_nso"]:

        achievement_band = 100

    else:

        achievement_band = (
            110
            if eligibility_achievement >= 110
            else 100
        )

    slabs_for_designation = (
        DHOOM_SLABS.get(
            dhoom_slab_designation,
            {},
        )
    )

    grade_slabs = (
        slabs_for_designation.get(
            grade
        )
    )

    if not grade_slabs:

        result[
            "rejection_reason"
        ] = (
            "No DHOOM slab found for incentive category "
            f"'{dhoom_slab_designation}' "
            f"and grade '{grade}'"
        )

        return result

    base = grade_slabs.get(
        achievement_band
    )

    if base is None:

        result[
            "rejection_reason"
        ] = (
            "No DHOOM incentive amount found for "
            f"achievement band "
            f"{achievement_band}%"
        )

        return result

    result[
        "base_incentive"
    ] = float(base)

    work_type = determine_work_type(
        employee["employee_type"]
    )

    if work_type == PT:

        result[
            "pt_factor"
        ] = 0.50

    # ========================================================
    # NSO
    # ========================================================
    if nso["is_nso"]:

        minimum_nso_days = (
            get_numeric_rule(
                connection,
                scheme_id,
                "DHOOM_NSO_MIN_DAYS",
                default=7,
            )
        )

        if (
            nso["days_operated"]
            <= minimum_nso_days
        ):

            result[
                "rejection_reason"
            ] = (
                "NSO operating days not above minimum requirement "
                f"({nso['days_operated']:.0f} <= "
                f"{minimum_nso_days:.0f})"
            )

            return result

        if (
            nso["total_days"]
            > 0
        ):

            result[
                "nso_factor"
            ] = (
                nso["days_operated"]
                / nso["total_days"]
            )

    result[
        "gross_incentive"
    ] = (
        result["base_incentive"]
        * result["attendance_factor"]
        * result["pt_factor"]
        * result["nso_factor"]
    )

    result[
        "final_incentive"
    ] = result[
        "gross_incentive"
    ]

    return result


# ============================================================
# SAVE CALCULATION
# ============================================================
def save_calculation(
    connection,
    employee,
    attendance,
    store,
    incentive_month,
    scheme_id,
    eligible,
    rejection_reason,
    calculation,
):

    work_type = determine_work_type(
        employee["employee_type"]
    )

    store_id = (
        store["store_id"]
        if store is not None
        else None
    )

    store_grade = calculation.get(
        "store_grade"
    )

    if (
        store_grade is None
        and store
    ):
        store_grade = store.get(
            "store_grade"
        )

    # IMPORTANT:
    # Paid Days is taken directly from attendance.
    paid_days = to_float(
        attendance.get(
            "paid_days"
        )
    )

    status = (
        ELIGIBLE
        if eligible
        else NOT_ELIGIBLE
    )

    final_reason = (
        rejection_reason
    )

    if (
        eligible
        and calculation.get(
            "rejection_reason"
        )
    ):

        status = NOT_ELIGIBLE

        final_reason = calculation[
            "rejection_reason"
        ]

    cursor = connection.cursor()

    query = """
        INSERT INTO incentive_calculation
        (
            employee_id,
            incentive_month,
            scheme_id,
            designation,
            employee_type,
            work_type,
            store_id,
            store_grade,
            present_days,
            target_amount,
            actual_amount,
            achievement_percent,
            base_incentive,
            attendance_factor,
            pt_factor,
            nso_factor,
            gross_incentive,
            final_incentive,
            eligibility_status,
            rejection_reason,
            nap_status,
            ras_status,
            calculated_at,
            group_des,
            ga_group,
            ga_alias,
            achievement_basis
        )

        VALUES
        (
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s,
            NULL, NULL,
            CURRENT_TIMESTAMP,
            %s, %s, %s, %s
        )

        ON DUPLICATE KEY UPDATE

            designation =
                VALUES(designation),

            employee_type =
                VALUES(employee_type),

            work_type =
                VALUES(work_type),

            store_id =
                VALUES(store_id),

            store_grade =
                VALUES(store_grade),

            present_days =
                VALUES(present_days),

            target_amount =
                VALUES(target_amount),

            actual_amount =
                VALUES(actual_amount),

            achievement_percent =
                VALUES(achievement_percent),

            base_incentive =
                VALUES(base_incentive),

            attendance_factor =
                VALUES(attendance_factor),

            pt_factor =
                VALUES(pt_factor),

            nso_factor =
                VALUES(nso_factor),

            gross_incentive =
                VALUES(gross_incentive),

            final_incentive =
                VALUES(final_incentive),

            eligibility_status =
                VALUES(eligibility_status),

            rejection_reason =
                VALUES(rejection_reason),

            nap_status = NULL,

            ras_status = NULL,

            calculated_at =
                CURRENT_TIMESTAMP,

            group_des =
                VALUES(group_des),

            ga_group =
                VALUES(ga_group),

            ga_alias =
                VALUES(ga_alias),

            achievement_basis =
                VALUES(achievement_basis)
    """

    values = (
        employee["employee_id"],
        incentive_month,
        scheme_id,
        employee["designation"],
        employee["employee_type"],
        work_type,
        store_id,
        store_grade,
        paid_days,
        calculation.get(
            "target_amount",
            0.0,
        ),
        calculation.get(
            "actual_amount",
            0.0,
        ),
        calculation.get(
            "achievement_percent",
            0.0,
        ),
        calculation.get(
            "base_incentive",
            0.0,
        ),
        calculation.get(
            "attendance_factor",
            1.0,
        ),
        calculation.get(
            "pt_factor",
            1.0,
        ),
        calculation.get(
            "nso_factor",
            1.0,
        ),
        calculation.get(
            "gross_incentive",
            0.0,
        ),
        calculation.get(
            "final_incentive",
            0.0,
        ),
        status,
        final_reason,
        calculation.get(
            "group_des"
        ),
        calculation.get(
            "ga_group"
        ),
        calculation.get(
            "ga_alias"
        ),
        calculation.get(
            "achievement_basis"
        ),
    )

    cursor.execute(
        query,
        values,
    )

    cursor.close()


# ============================================================
# CONSOLE ELIGIBILITY / CALCULATION LOGIC DISPLAY
# ============================================================
#
# PURPOSE:
#   Prints the eligibility and incentive calculation conditions
#   applied by PRERNA and DHOOM.
#
# IMPORTANT:
#   - This function is DISPLAY ONLY.
#   - It does NOT calculate, modify, save, or change any result.
#   - It does NOT print employee details or store names.
#
# EASY TO REMOVE LATER:
#   1. Remove this entire function.
#   2. Remove the single print_eligibility_and_calculation_logic()
#      call from main().
#
# ============================================================
def print_eligibility_and_calculation_logic():

    print()
    print("=======================================================")
    print("       ELIGIBILITY / CALCULATION LOGIC APPLIED")
    print("=======================================================")

    print()
    print("PRERNA")
    print("-------------------------------------------------------")
    print("1. FT -> Minimum 20 Paid Days")
    print("2. PT -> Minimum 10 Paid Days")
    print("3. Leaving during the incentive month -> NOT ELIGIBLE")
    print("   NAPS continuation is excluded from this rejection.")
    print("4. Leaving after the incentive month / following-month exit")
    print("   remains eligible under the exit-date condition.")
    print("5. Joining after the configured cutoff date -> NOT ELIGIBLE")
    print("   Default cutoff = 11th day of the incentive month.")
    print("6. Joining during the incentive month -> NOT ELIGIBLE")
    print("   NAPS continuation is excluded from this rejection.")
    print("7. Employee designation must be covered by PRERNA rules")
    print("   otherwise -> NOT ELIGIBLE.")
    print("8. Store Target roles:")
    print("   - Store must exist in Store Master.")
    print("   - Applicable store sales record must exist.")
    print("   - Target and Net Sales are used for achievement.")
    print("9. Store Target achievement:")
    print("   - Achievement % = Net Sales / Target x 100")
    print("   - Eligibility Achievement uses the configured rounding logic.")
    print("   - Minimum Achievement = 100% by default.")
    print("   - Below minimum -> NOT ELIGIBLE.")
    print("10. Group Alias Target roles:")
    print("    - Monthly GA assignment is required.")
    print("    - GA assignment must not be blank.")
    print("    - Store must exist in Store Master.")
    print("    - Applicable GA sales record must exist.")
    print("11. GA Target:")
    print("    - Minimum GA Target = 75,000 by default.")
    print("    - Below minimum -> NOT ELIGIBLE.")
    print("12. GA Achievement:")
    print("    - Achievement % = Net Sales / Target x 100")
    print("    - Eligibility Achievement uses the configured rounding logic.")
    print("    - Minimum Achievement = 100% by default.")
    print("    - Below minimum -> NOT ELIGIBLE.")
    print("13. PRERNA incentive amount must exist for Work Type + Designation")
    print("    otherwise -> NOT ELIGIBLE.")
    print("14. PT calculation factor -> 50% of applicable base incentive.")
    print("15. NSO condition:")
    print("    - NSO is identified from monthly NSO status or applicable")
    print("      new-store/NSO conditions with opening in the incentive month.")
    print("    - Operating days must be greater than the configured minimum.")
    print("    - Default minimum NSO operating days = 7.")
    print("    - If the condition fails -> NOT ELIGIBLE.")
    print("    - If eligible, the NSO factor is applied.")

    print()
    print("DHOOM")
    print("-------------------------------------------------------")
    print("1. FT -> Minimum 20 Paid Days")
    print("2. PT -> Minimum 10 Paid Days")
    print("3. Leaving during the incentive month -> NOT ELIGIBLE")
    print("   NAPS continuation is excluded from this rejection.")
    print("4. Leaving after the incentive month / following-month exit")
    print("   remains eligible under the exit-date condition.")
    print("5. Joining after the configured cutoff date -> NOT ELIGIBLE")
    print("   Default cutoff = 11th day of the incentive month.")
    print("6. Joining during the incentive month -> NOT ELIGIBLE")
    print("   NAPS continuation is excluded from this rejection.")
    print("7. Employee designation must be covered by DHOOM rules")
    print("   otherwise -> NOT ELIGIBLE.")
    print("8. Store must exist in Store Master")
    print("   otherwise -> NOT ELIGIBLE.")
    print("9. SOUTH Sales record must exist")
    print("   otherwise -> NOT ELIGIBLE.")
    print("10. Target and Net Sales are taken from SOUTH Sales.")
    print("11. Achievement:")
    print("    - Achievement % = Net Sales / Target x 100")
    print("    - Eligibility Achievement uses the configured rounding logic.")
    print("    - Minimum Achievement = 100% by default.")
    print("    - Below minimum -> NOT ELIGIBLE.")
    print("12. Achievement Band:")
    print("    - 100% band applies from minimum achievement.")
    print("    - 110% band applies when Eligibility Achievement >= 110%.")
    print("    - NSO stores use the 100% band.")
    print("13. Store Grade is required for DHOOM slab calculation.")
    print("    - NSO may use the configured grade override.")
    print("    - Otherwise NSO grade defaults to A.")
    print("14. A DHOOM incentive slab must exist for the applicable")
    print("    incentive category + Store Grade + Achievement Band.")
    print("    Otherwise -> NOT ELIGIBLE.")
    print("15. PT calculation factor -> 50% of applicable base incentive.")
    print("16. NSO condition:")
    print("    - Operating days must be greater than the configured minimum.")
    print("    - Default minimum NSO operating days = 7.")
    print("    - If the condition fails -> NOT ELIGIBLE.")
    print("    - If eligible, the NSO factor is applied.")

    print()
    print("NAPS TO PT / CONTINUATION")
    print("-------------------------------------------------------")
    print("- NAPS continuation is handled as a continuation case.")
    print("- Same-month exit rejection is excluded for NAPS continuation.")
    print("- Same-month joining rejection is excluded for NAPS continuation.")
    print("- The final/new employee code is used for incentive processing.")

    print()
    print("NOTE")
    print("-------------------------------------------------------")
    print("- Target / sales / GA / designation / slab / NSO failures")
    print("  occurring during calculation are converted to NOT ELIGIBLE")
    print("  when a calculation rejection reason is returned.")
    print("- This section only displays the existing logic; it does not")
    print("  introduce or change any eligibility rule.")
    print("=======================================================")


# ============================================================
# MAIN
# ============================================================
def main():

    connection = None

    try:

        connection = get_connection()

        print()
        print(
            "======================================================="
        )
        print(
            "INCENTIVE CALCULATION ENGINE"
        )
        print(
            "======================================================="
        )

        # ====================================================
        # INCENTIVE MONTH
        # ====================================================
        incentive_month = (
            get_latest_attendance_month(
                connection
            )
        )

        days_in_month = (
            get_days_in_month(
                incentive_month
            )
        )

        scheme_ids = (
            get_scheme_ids(
                connection
            )
        )

        print(
            f"Incentive month        : "
            f"{incentive_month}"
        )

        print(
            f"Days in month         : "
            f"{days_in_month}"
        )

        print(
            f"PRERNA scheme ID      : "
            f"{scheme_ids[PRERNA]}"
        )

        print(
            f"DHOOM scheme ID       : "
            f"{scheme_ids[DHOOM]}"
        )

        # ====================================================
        # CONSOLE ELIGIBILITY / CALCULATION LOGIC DISPLAY
        # ====================================================
        # Remove the function above and this single call later
        # if this console-only information is no longer required.
        print_eligibility_and_calculation_logic()

        # ====================================================
        # LOAD DATA
        # ====================================================
        employees = (
            load_employee_attendance(
                connection,
                incentive_month,
            )
        )

        store_lookup = (
            load_store_lookup(
                connection
            )
        )

        sales = (
            load_sales_lookup(
                connection,
                incentive_month,
            )
        )

        ga_assignments = (
            load_monthly_ga_assignments(
                connection,
                incentive_month,
            )
        )

        monthly_status = (
            load_store_monthly_status(
                connection,
                incentive_month,
            )
        )

        print()

        print(
            "Employee + attendance records : "
            f"{len(employees)}"
        )

        print(
            "Store Master records          : "
            f"{len(store_lookup)}"
        )

        print(
            "ROI sales records             : "
            f"{len(sales['ROI'])}"
        )

        print(
            "SOUTH sales records           : "
            f"{len(sales['SOUTH'])}"
        )

        print(
            "GA sales records              : "
            f"{len(sales['GA'])}"
        )

        print(
            "Monthly GA assignments        : "
            f"{len(ga_assignments)}"
        )

        print(
            "Store monthly status records  : "
            f"{len(monthly_status)}"
        )

        # ====================================================
        # COUNTERS
        # ====================================================
        processed = 0
        eligible_count = 0
        not_eligible_count = 0

        prerna_eligible = 0
        dhoom_eligible = 0

        missing_store = 0
        missing_ga_assignment = 0

        payout_count = 0
        total_payout = 0.0

        prerna_report_rows = []
        dhoom_report_rows = []

        # ====================================================
        # NAPS TO PT CONTINUATION PREPARATION
        # ====================================================
        prepared_employees, naps_continuations, old_naps_codes = (
            prepare_naps_employee_records(
                employees,
                incentive_month,
            )
        )

        deleted_old_results = cleanup_old_naps_calculations(
            connection=connection,
            incentive_month=incentive_month,
            old_codes=old_naps_codes,
            employees=employees,
        )

        print(
            f"NAPS continuation links       : {len(naps_continuations)}"
        )
        print(
            f"NAPS old-code results cleaned : {deleted_old_results}"
        )

        print(
            f"Logical employees to process : {len(prepared_employees)}"
        )

        # ====================================================
        # PROCESS LOGICAL EMPLOYEES
        # ====================================================
        for prepared in prepared_employees:

            employee = prepared["employee"]
            attendance = prepared["attendance"]
            is_naps_continuation = prepared["is_naps_continuation"]
            source_employee_codes = prepared["source_employee_codes"]

            processed += 1

            scheme_code = determine_scheme(employee.get("zone"))
            scheme_id = scheme_ids[scheme_code]

            actual_paid_days = attendance.get("paid_days")

            # =================================================
            # STORE
            # =================================================
            store_key = normalize_key(employee.get("store_name"))
            store = store_lookup.get(store_key)

            if store is None:
                missing_store += 1

            # =================================================
            # ELIGIBILITY
            # =================================================
            eligible, rejection_reason = check_eligibility(
                employee,
                attendance,
                incentive_month,
                scheme_code,
                connection,
                scheme_id,
                is_naps_continuation=is_naps_continuation,
            )

            # =================================================
            # DEFAULT CALCULATION
            # =================================================
            calculation = {
                "target_amount": 0.0,
                "actual_amount": 0.0,
                "achievement_percent": 0.0,
                "base_incentive": 0.0,
                "attendance_factor": 1.0,
                "pt_factor": 1.0,
                "nso_factor": 1.0,
                "gross_incentive": 0.0,
                "final_incentive": 0.0,
                "store_grade": store.get("store_grade") if store else None,
                "group_des": None,
                "ga_group": None,
                "ga_alias": None,
                "achievement_basis": None,
                "rejection_reason": None,
            }

            # =================================================
            # MONTHLY GA ASSIGNMENT -- USE FINAL/NEW CODE
            # =================================================
            employee_code_key = normalize_key(employee.get("employee_code"))
            ga_assignment = ga_assignments.get(employee_code_key)

            prerna_rule = get_prerna_rule(employee["designation"])

            if (
                scheme_code == PRERNA
                and prerna_rule
                and prerna_rule["achievement_basis"] == "Group Alias Target"
                and ga_assignment is None
            ):
                missing_ga_assignment += 1

            # =================================================
            # CALCULATE
            # =================================================
            if eligible:
                if scheme_code == PRERNA:
                    calculation = calculate_prerna(
                        employee=employee,
                        store=store,
                        sales=sales,
                        ga_assignment=ga_assignment,
                        incentive_month=incentive_month,
                        scheme_id=scheme_id,
                        connection=connection,
                        monthly_status=(
                            monthly_status.get(store["store_id"])
                            if store
                            else None
                        ),
                        days_in_month=days_in_month,
                    )
                else:
                    calculation = calculate_dhoom(
                        employee=employee,
                        store=store,
                        sales=sales,
                        incentive_month=incentive_month,
                        scheme_id=scheme_id,
                        connection=connection,
                        monthly_status=(
                            monthly_status.get(store["store_id"])
                            if store
                            else None
                        ),
                        days_in_month=days_in_month,
                    )

                if calculation.get("rejection_reason"):
                    eligible = False
                    rejection_reason = calculation["rejection_reason"]

            # =================================================
            # SAVE MYSQL RESULT -- ONLY FINAL/NEW CODE IS SAVED
            # =================================================
            save_calculation(
                connection=connection,
                employee=employee,
                attendance=attendance,
                store=store,
                incentive_month=incentive_month,
                scheme_id=scheme_id,
                eligible=eligible,
                rejection_reason=rejection_reason,
                calculation=calculation,
            )

            # =================================================
            # REPORT DATA
            # =================================================
            employee_code = employee.get("employee_code")
            employee_name = employee.get("employee_name")
            designation = employee.get("designation")
            work_type = determine_work_type(employee.get("employee_type"))
            doj = to_date(employee.get("date_of_joining"))
            
            store_name = employee.get("store_name")
            store_zone = (
                store.get("zone")
                if store and store.get("zone")
                else employee.get("zone")
            )
            doo = (
                to_date(store.get("doo"))
                if store
                else None
            )

            
            
            paid_days = to_float(actual_paid_days)

            achievement_percent = to_float(
                calculation.get("achievement_percent")
            )
            achievement_percent_display = round_achievement_for_display(
                achievement_percent
            )

            incentive_to_be_paid = (
                to_float(calculation.get("final_incentive"))
                if eligible
                else 0.0
            )

            status = ELIGIBLE if eligible else NOT_ELIGIBLE

            report_rejection_reason = (
                rejection_reason
                or calculation.get("rejection_reason")
                or ""
            )

            naps_flag = "YES" if is_naps_continuation else "NO"
            old_code_display = ", ".join(
                str(code)
                for code in source_employee_codes
                if normalize_key(code) != employee_code_key
            )

            # =================================================
            # PRERNA REPORT
            # =================================================
            if scheme_code == PRERNA:
                ga_group = (
                    prerna_rule.get("ga_group")
                    if prerna_rule
                    else calculation.get("ga_group")
                )

                ga = (
                    ga_assignment.get("ga_alias")
                    if ga_assignment
                    else calculation.get("ga_alias")
                )

                prerna_report_rows.append([
                    employee_code,
                    employee_name,
                    designation,
                    doj,
                    employee.get("grade"),
                    work_type,
                    ga or "",
                    ga_group or "",
                    store_name,
                    store_zone,
                    doo,
                    paid_days,
                    achievement_percent_display,
                    incentive_to_be_paid,
                    status,
                    report_rejection_reason,
                    naps_flag,
                    old_code_display,
                ])

            # =================================================
            # DHOOM REPORT
            # =================================================
            else:
                dhoom_report_rows.append([
                    employee_code,
                    employee_name,
                    designation,
                    employee.get("grade"),
                    work_type,
                    doj,
                    store_name,
                    store_zone,
                    doo, 
                    paid_days,
                    achievement_percent_display,
                    incentive_to_be_paid,
                    status,
                    report_rejection_reason,
                    naps_flag,
                    old_code_display,
                ])

            # =================================================
            # COUNTERS
            # =================================================
            if eligible:
                eligible_count += 1

                if scheme_code == PRERNA:
                    prerna_eligible += 1
                else:
                    dhoom_eligible += 1

                payout = to_float(calculation.get("final_incentive"))

                if payout > 0:
                    payout_count += 1
                    total_payout += payout
            else:
                not_eligible_count += 1

        # ====================================================
        # COMMIT
        # ====================================================
        connection.commit()

        # ====================================================
        # EXPORT
        # ====================================================
        export_incentive_report(
            prerna_report_rows,
            dhoom_report_rows,
            incentive_month,
        )

        # ====================================================
        # FINAL SUMMARY
        # ====================================================
        print()

        print(
            "======================================================="
        )

        print(
            "INCENTIVE CALCULATION COMPLETED"
        )

        print(
            "======================================================="
        )

        print(
            f"Total processed          : "
            f"{processed}"
        )

        print(
            f"Eligible                 : "
            f"{eligible_count}"
        )

        print(
            f"Not eligible             : "
            f"{not_eligible_count}"
        )

        print(
            f"Missing store match      : "
            f"{missing_store}"
        )

        print(
            f"Missing monthly GA       : "
            f"{missing_ga_assignment}"
        )

        print(
            f"NAPS continuation links   : "
            f"{len(naps_continuations)}"
        )

        print(
            f"PRERNA eligible          : "
            f"{prerna_eligible}"
        )

        print(
            f"DHOOM eligible           : "
            f"{dhoom_eligible}"
        )

        print(
            f"Employees with payout    : "
            f"{payout_count}"
        )

        print(
            f"Total final incentive    : "
            f"{total_payout:,.2f}"
        )

        print()

        print(
            "Results saved in "
            "incentive_calculation."
        )

    except Exception as exc:

        if connection:

            connection.rollback()

        print()

        print(
            "======================================================="
        )

        print(
            "ERROR"
        )

        print(
            "======================================================="
        )

        print(
            str(exc)
        )

    finally:

        if (
            connection
            and connection.is_connected()
        ):

            connection.close()

            print()

            print(
                "MySQL connection closed."
            )


# ============================================================
# PROGRAM START
# ============================================================
if __name__ == "__main__":
    main()