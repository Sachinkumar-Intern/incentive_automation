"""
Employee Incentive Tracker Module
---------------------------------
Provides:
  1. Employee authentication with password rule: Vmart@{employeeCode}
  2. Employee master lookup across employee_master and one_click_hris_ecom
  3. Dynamic scheme registry (employee_tracker_schemes) with Admin management
  4. Aggregation of calculated incentives across all dashboard schemes (PRERNA, DHOOM, 1Click, SnapUp)
     and custom/manual schemes (M-Scheme, U-Scheme, EOSS Week, etc.)
  5. HTML & Excel generator matching the user's Incentive Tracker design.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

import mysql.connector
import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from config import DB_CONFIG


def _get_connection():
    return mysql.connector.connect(**DB_CONFIG)


# =============================================================================
# DATABASE INITIALIZATION
# =============================================================================

def init_employee_tracker_tables(conn=None) -> None:
    """Initialize database tables for Employee Tracker schemes and custom entries."""
    own_conn = False
    if conn is None:
        conn = _get_connection()
        own_conn = True
    try:
        cur = conn.cursor()

        # 1. Scheme Registry Table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS `employee_tracker_schemes` (
                `id` INT AUTO_INCREMENT PRIMARY KEY,
                `scheme_key` VARCHAR(64) NOT NULL UNIQUE,
                `display_name` VARCHAR(128) NOT NULL,
                `source_type` VARCHAR(64) NOT NULL DEFAULT 'CUSTOM',
                `display_order` INT NOT NULL DEFAULT 10,
                `is_active` TINYINT(1) NOT NULL DEFAULT 1,
                `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                `updated_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        # 2. Custom/Manual Scheme Entries Table (for M-Scheme, U-Scheme, EOSS Week, etc.)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS `employee_tracker_custom_entries` (
                `id` INT AUTO_INCREMENT PRIMARY KEY,
                `employee_code` VARCHAR(50) NOT NULL,
                `month_name` VARCHAR(50) NOT NULL,
                `scheme_name` VARCHAR(100) NOT NULL,
                `payable_amount` DECIMAL(12, 2) DEFAULT 0.00,
                `remarks` VARCHAR(255) DEFAULT '',
                `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY `uq_emp_month_scheme` (`employee_code`, `month_name`, `scheme_name`)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)

        # Check if default schemes are already seeded
        cur.execute("SELECT COUNT(*) FROM `employee_tracker_schemes`")
        count = cur.fetchone()[0]
        if count == 0:
            # Seed standard default schemes matching the user's dashboard & picture
            default_schemes = [
                ("1CLICK", "1Click", "SYSTEM_1CLICK", 1),
                ("1CLICK_APP", "1Click App", "CUSTOM", 2),
                ("DHOOM", "Dhoom", "SYSTEM_DHOOM", 3),
                ("GIFT_CARD", "Gift Card", "CUSTOM", 4),
                ("PRERNA", "Prerna", "SYSTEM_PRERNA", 5),
                ("SKS", "SKS", "CUSTOM", 6),
                ("SNAPUP", "Snapup", "SYSTEM_SNAPUP", 7),
                ("M_SCHEME", "M-Scheme", "CUSTOM", 8),
                ("U_SCHEME", "U-Scheme", "CUSTOM", 9),
                ("EOSS_WEEK_SOUTH", "EOSS Week/South", "CUSTOM", 10),
                ("EOSS_WEEK_EAST_JHK", "EOSS Week/East/JHK", "CUSTOM", 11),
                ("EOSS_WEEK_SOUTH_EAST_JHK", "EOSS Week/South-EAST-JHK", "CUSTOM", 12),
                ("EOSS_WEEK_ALL_STORE", "EOSS Week-All Store", "CUSTOM", 13),
            ]
            cur.executemany("""
                INSERT INTO `employee_tracker_schemes` 
                    (`scheme_key`, `display_name`, `source_type`, `display_order`, `is_active`)
                VALUES (%s, %s, %s, %s, 1)
            """, default_schemes)

        conn.commit()
        cur.close()
    finally:
        if own_conn:
            conn.close()


# =============================================================================
# SCHEME REGISTRY CRUD (FOR ADMIN)
# =============================================================================

def get_all_tracker_schemes(active_only: bool = False) -> list[dict[str, Any]]:
    """Retrieve all tracker schemes ordered by display_order."""
    init_employee_tracker_tables()
    conn = _get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        if active_only:
            cur.execute("""
                SELECT id, scheme_key, display_name, source_type, display_order, is_active
                FROM employee_tracker_schemes
                WHERE is_active = 1
                ORDER BY display_order ASC, id ASC
            """)
        else:
            cur.execute("""
                SELECT id, scheme_key, display_name, source_type, display_order, is_active
                FROM employee_tracker_schemes
                ORDER BY display_order ASC, id ASC
            """)
        rows = cur.fetchall()
        cur.close()
        return rows
    finally:
        conn.close()


def resequence_tracker_schemes(cur) -> None:
    """Normalize display_order so all schemes have a clean 1, 2, 3... sequence with no duplicates."""
    cur.execute("SELECT id FROM employee_tracker_schemes ORDER BY display_order ASC, id ASC")
    ids = [r[0] for r in cur.fetchall()]
    for new_order, s_id in enumerate(ids, start=1):
        cur.execute("UPDATE employee_tracker_schemes SET display_order = %s WHERE id = %s", (new_order, s_id))

def add_tracker_scheme(display_name: str, source_type: str = "CUSTOM", display_order: int = 10, is_active: bool = True) -> int:
    """Add a new scheme. If order N is chosen, existing schemes at >= N shift to N+1, N+2..."""
    init_employee_tracker_tables()
    conn = _get_connection()
    try:
        cur = conn.cursor()
        key_base = re.sub(r"[^A-Za-z0-9]+", "_", display_name.strip()).upper()
        scheme_key = key_base
        idx = 1
        while True:
            cur.execute("SELECT COUNT(*) FROM employee_tracker_schemes WHERE scheme_key = %s", (scheme_key,))
            if cur.fetchone()[0] == 0:
                break
            scheme_key = f"{key_base}_{idx}"
            idx += 1

        target_order = max(1, int(display_order))

        # Shift existing schemes to make room for the new scheme at target_order
        cur.execute("""
            UPDATE employee_tracker_schemes 
            SET display_order = display_order + 1 
            WHERE display_order >= %s
        """, (target_order,))

        cur.execute("""
            INSERT INTO employee_tracker_schemes (scheme_key, display_name, source_type, display_order, is_active)
            VALUES (%s, %s, %s, %s, %s)
        """, (scheme_key, display_name.strip(), source_type, target_order, 1 if is_active else 0))
        new_id = cur.lastrowid

        # Normalize sequence so there are no duplicate order numbers
        resequence_tracker_schemes(cur)

        conn.commit()
        cur.close()
        return new_id
    finally:
        conn.close()


def update_tracker_scheme(scheme_id: int, display_name: str, source_type: str, display_order: int, is_active: bool) -> None:
    """Update an existing tracker scheme."""
    conn = _get_connection()
    try:
        cur = conn.cursor()
        cur.execute("""
            UPDATE employee_tracker_schemes
            SET display_name = %s, source_type = %s, display_order = %s, is_active = %s
            WHERE id = %s
        """, (display_name.strip(), source_type, int(display_order), 1 if is_active else 0, int(scheme_id)))
        conn.commit()
        cur.close()
    finally:
        conn.close()


def delete_tracker_scheme(scheme_id: int) -> None:
    """Delete a scheme from the tracker registry and resequence remaining schemes."""
    conn = _get_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM employee_tracker_schemes WHERE id = %s", (int(scheme_id),))
        resequence_tracker_schemes(cur)
        conn.commit()
        cur.close()
    finally:
        conn.close()


def toggle_tracker_scheme(scheme_id: int) -> bool:
    """Toggle the active/inactive status of a tracker scheme."""
    conn = _get_connection()
    try:
        cur = conn.cursor()
        cur.execute("UPDATE employee_tracker_schemes SET is_active = IF(is_active = 1, 0, 1) WHERE id = %s", (int(scheme_id),))
        conn.commit()
        cur.execute("SELECT is_active FROM employee_tracker_schemes WHERE id = %s", (int(scheme_id),))
        row = cur.fetchone()
        cur.close()
        return bool(row and row[0] == 1)
    finally:
        conn.close()


# =============================================================================
# EMPLOYEE AUTHENTICATION & LOOKUP
# =============================================================================

def clean_employee_code(code: Any) -> str:
    """Clean and standardize employee code string."""
    if code is None:
        return ""
    val = str(code).strip()
    if val.endswith(".0"):
        val = val[:-2]
    return val


def lookup_employee(code: str, conn=None) -> dict[str, Any] | None:
    """Lookup employee details across employee_master and one_click_hris_ecom."""
    raw_code = clean_employee_code(code)
    if not raw_code:
        return None
    stripped_code = raw_code.lstrip("0") or raw_code

    own_conn = False
    if conn is None:
        conn = _get_connection()
        own_conn = True
    try:
        cur = conn.cursor(dictionary=True)

        # 1. Primary check in employee_master
        cur.execute("""
            SELECT 
                employee_id,
                employee_code,
                employee_name,
                designation,
                store_name,
                zone,
                region,
                status,
                date_of_joining,
                date_of_leaving
            FROM employee_master
            WHERE TRIM(employee_code) IN (%s, %s)
            LIMIT 1
        """, (raw_code, stripped_code))
        row = cur.fetchone()
        if row:
            cur.close()
            return {
                "source": "employee_master",
                "employee_id": row.get("employee_id"),
                "employee_code": str(row.get("employee_code", "")).strip(),
                "employee_name": str(row.get("employee_name", "") or "").strip().upper(),
                "designation": str(row.get("designation", "") or "").strip(),
                "store_name": str(row.get("store_name", "") or "").strip().upper(),
                "zone": str(row.get("zone", "") or "").strip(),
                "region": str(row.get("region", "") or "").strip(),
                "status": str(row.get("status", "") or "").strip(),
                "date_of_joining": row.get("date_of_joining"),
                "date_of_leaving": row.get("date_of_leaving"),
            }

        # 2. Fallback check in one_click_hris_ecom
        cur.execute("""
            SELECT 
                employee_code,
                employee_name,
                designation_name,
                store,
                zone,
                employment_status,
                joining_date
            FROM one_click_hris_ecom
            WHERE TRIM(employee_code) IN (%s, %s)
            LIMIT 1
        """, (raw_code, stripped_code))
        row = cur.fetchone()
        cur.close()
        if row:
            return {
                "source": "one_click_hris_ecom",
                "employee_id": None,
                "employee_code": str(row.get("employee_code", "")).strip(),
                "employee_name": str(row.get("employee_name", "") or "").strip().upper(),
                "designation": str(row.get("designation_name", "") or "").strip(),
                "store_name": str(row.get("store", "") or "").strip().upper(),
                "zone": str(row.get("zone", "") or "").strip(),
                "region": "",
                "status": str(row.get("employment_status", "") or "").strip(),
                "date_of_joining": row.get("joining_date"),
                "date_of_leaving": None,
            }
        return None
    finally:
        if own_conn:
            conn.close()


def authenticate_employee(employee_code: str, password: str) -> tuple[bool, str, dict[str, Any] | None]:
    """
    Authenticate an employee with their code and password rule:
      Password must be Vmart@{employeeCode} (e.g., Vmart@389)
    Returns:
      (is_authenticated, message, employee_data_dict)
    """
    raw_code = clean_employee_code(employee_code)
    if not raw_code:
        return False, "Please enter your Employee Code.", None

    stripped_code = raw_code.lstrip("0") or raw_code

    if not password:
        return False, "Please enter your password.", None

    # Expected password formats (Vmart@{code} or Vmart@{stripped_code})
    expected_pass_raw = f"Vmart@{raw_code}"
    expected_pass_stripped = f"Vmart@{stripped_code}"
    entered_pass = password.strip()

    if entered_pass.lower() not in (expected_pass_raw.lower(), expected_pass_stripped.lower()):
        return False, f"Incorrect password. Default password format is Vmart@{raw_code} (e.g. Vmart@{raw_code})", None

    emp = lookup_employee(raw_code)
    if not emp:
        return False, f"Employee code '{raw_code}' was not found in Employee Master. Please contact HR / Administrator.", None

    return True, "Login successful", emp


# =============================================================================
# INCENTIVE DATA AGGREGATION FOR TRACKER
# =============================================================================

def get_employee_tracker_data(employee_code: str, selected_month_date: date) -> dict[str, Any]:
    """
    Aggregates incentive earnings for a given employee and month across all active schemes.
    Matches the layout of the user's uploaded Incentive Tracker picture.
    """
    init_employee_tracker_tables()
    emp = lookup_employee(employee_code)
    if not emp:
        return {}

    emp_c = emp["employee_code"]
    emp_stripped = emp_c.lstrip("0") or emp_c
    emp_id = emp.get("employee_id")

    if hasattr(selected_month_date, "strftime"):
        m_date_val = selected_month_date
        month_str = selected_month_date.strftime("%B %Y")
        month_disp = selected_month_date.strftime("%b-%y")  # e.g. Jul-26
        period_disp = selected_month_date.strftime("01-%b-%y")  # e.g. 01-Jul-26
    else:
        dt = pd.to_datetime(str(selected_month_date))
        m_date_val = dt.date()
        month_str = dt.strftime("%B %Y")
        month_disp = dt.strftime("%b-%y")
        period_disp = dt.strftime("01-%b-%y")

    active_schemes = get_all_tracker_schemes(active_only=True)

    conn = _get_connection()
    try:
        cur = conn.cursor(dictionary=True)

        rows = []
        total_payable = 0.0

        for scheme in active_schemes:
            s_name = scheme["display_name"]
            s_key = scheme.get("scheme_key", "")
            s_type = scheme["source_type"]
            payable_amt: float | None = None
            remarks: str = ""

            # -----------------------------------------------------------------
            # 1. PRERNA
            # -----------------------------------------------------------------
            if s_type == "SYSTEM_PRERNA":
                if emp_id:
                    cur.execute("""
                        SELECT ic.final_incentive, ic.eligibility_status, ic.rejection_reason
                        FROM incentive_calculation ic
                        WHERE ic.scheme_id = 1 
                          AND ic.incentive_month = %s 
                          AND ic.employee_id = %s
                        LIMIT 1
                    """, (m_date_val, emp_id))
                else:
                    cur.execute("""
                        SELECT ic.final_incentive, ic.eligibility_status, ic.rejection_reason
                        FROM incentive_calculation ic
                        JOIN employee_master em ON ic.employee_id = em.employee_id
                        WHERE ic.scheme_id = 1 
                          AND ic.incentive_month = %s 
                          AND TRIM(em.employee_code) IN (%s, %s)
                        LIMIT 1
                    """, (m_date_val, emp_c, emp_stripped))
                rec = cur.fetchone()
                if rec:
                    val = float(rec["final_incentive"] or 0.0)
                    payable_amt = val
                    if val > 0 and str(rec.get("eligibility_status", "")).upper() == "ELIGIBLE":
                        remarks = "Ok for Payment"
                    elif val > 0:
                        remarks = str(rec.get("rejection_reason") or "Ok for Payment")
                    else:
                        remarks = str(rec.get("rejection_reason") or "TG Not Achieved")
                else:
                    payable_amt = None
                    remarks = ""

            # -----------------------------------------------------------------
            # 2. DHOOM
            # -----------------------------------------------------------------
            elif s_type == "SYSTEM_DHOOM":
                if emp_id:
                    cur.execute("""
                        SELECT ic.final_incentive, ic.eligibility_status, ic.rejection_reason
                        FROM incentive_calculation ic
                        WHERE ic.scheme_id = 2 
                          AND ic.incentive_month = %s 
                          AND ic.employee_id = %s
                        LIMIT 1
                    """, (m_date_val, emp_id))
                else:
                    cur.execute("""
                        SELECT ic.final_incentive, ic.eligibility_status, ic.rejection_reason
                        FROM incentive_calculation ic
                        JOIN employee_master em ON ic.employee_id = em.employee_id
                        WHERE ic.scheme_id = 2 
                          AND ic.incentive_month = %s 
                          AND TRIM(em.employee_code) IN (%s, %s)
                        LIMIT 1
                    """, (m_date_val, emp_c, emp_stripped))
                rec = cur.fetchone()
                if rec:
                    val = float(rec["final_incentive"] or 0.0)
                    payable_amt = val
                    if val > 0 and str(rec.get("eligibility_status", "")).upper() == "ELIGIBLE":
                        remarks = "Ok for Payment"
                    elif val > 0:
                        remarks = str(rec.get("rejection_reason") or "Ok for Payment")
                    else:
                        remarks = str(rec.get("rejection_reason") or "TG Not Achieved")
                else:
                    payable_amt = None
                    remarks = ""

            # -----------------------------------------------------------------
            # 3. 1CLICK & 1CLICK APP
            # -----------------------------------------------------------------
            elif s_type in ("SYSTEM_1CLICK", "SYSTEM_1CLICK_APP") or (s_key in ("1CLICK", "1CLICK_APP", "1CLICKAPP") and s_type != "CUSTOM") or (s_type == "CUSTOM" and s_name.lower().strip() in ("1click app", "1clickapp", "1click")):
                cur_scheme = "1ClickApp" if ("APP" in s_key or "app" in s_name.lower()) else "1Click"
                cur.execute("""
                    SELECT payable_amount, eligible_status, remarks
                    FROM one_click_calculated_results
                    WHERE month_name = %s 
                      AND (LOWER(TRIM(scheme)) = LOWER(TRIM(%s)) OR (LOWER(TRIM(%s)) = '1click' AND (scheme IS NULL OR TRIM(scheme) = '')))
                      AND TRIM(employee_code) IN (%s, %s)
                    LIMIT 1
                """, (month_str, cur_scheme, cur_scheme, emp_c, emp_stripped))
                rec = cur.fetchone()
                if rec:
                    val = float(rec["payable_amount"] or 0.0)
                    payable_amt = val
                    status_up = str(rec.get("eligible_status", "")).upper()
                    if val > 0 and status_up == "ELIGIBLE":
                        remarks = "Ok for Payment"
                    elif val > 0:
                        remarks = str(rec.get("remarks") or "Ok for Payment")
                    else:
                        remarks = str(rec.get("remarks") or "TG Not Achieved")
                else:
                    payable_amt = None
                    remarks = ""

            # -----------------------------------------------------------------
            # 4. SNAPUP
            # -----------------------------------------------------------------
            elif s_type == "SYSTEM_SNAPUP":
                cur.execute("""
                    SELECT payable_amount, eligible_status, remarks
                    FROM snapup_calculated_results
                    WHERE month_name = %s 
                      AND TRIM(employee_code) IN (%s, %s)
                    LIMIT 1
                """, (month_str, emp_c, emp_stripped))
                rec = cur.fetchone()
                if rec:
                    val = float(rec["payable_amount"] or 0.0)
                    payable_amt = val
                    status_up = str(rec.get("eligible_status", "")).upper()
                    if val > 0 and status_up == "ELIGIBLE":
                        remarks = "Ok for Payment"
                    elif val > 0:
                        remarks = str(rec.get("remarks") or "Ok for Payment")
                    else:
                        remarks = str(rec.get("remarks") or "TG Not Achieved")
                else:
                    payable_amt = None
                    remarks = ""

            # -----------------------------------------------------------------
            # 5. CUSTOM SCHEMES (M-Scheme, U-Scheme, EOSS Week, Gift Card, etc.)
            # -----------------------------------------------------------------
            else:
                cur.execute("""
                    SELECT payable_amount, remarks
                    FROM employee_tracker_custom_entries
                    WHERE month_name = %s 
                      AND TRIM(employee_code) IN (%s, %s)
                      AND scheme_name = %s
                    LIMIT 1
                """, (month_str, emp_c, emp_stripped, s_name))
                rec = cur.fetchone()
                if rec:
                    payable_amt = float(rec["payable_amount"] or 0.0)
                    remarks = str(rec.get("remarks") or ("Ok for Payment" if payable_amt > 0 else ""))
                else:
                    payable_amt = None
                    remarks = ""

            if payable_amt is not None:
                total_payable += payable_amt

            rows.append({
                "scheme": s_name,
                "payable_amount": payable_amt,
                "remarks": remarks,
            })

        cur.close()

        return {
            "employee_code": emp_c,
            "employee_name": emp["employee_name"],
            "month_display": month_disp,
            "month_full": month_str,
            "period_display": period_disp,
            "designation": emp["designation"],
            "location": emp["store_name"],
            "zone": emp["zone"],
            "region": emp["region"],
            "rows": rows,
            "total_payable": total_payable,
        }
    finally:
        conn.close()


# =============================================================================
# HTML CARD RENDERER (EXACT MATCH WITH UPLOADED IMAGE)
# =============================================================================

def render_employee_tracker_html(data: dict[str, Any]) -> str:
    """Generate compact visual HTML representation fitting comfortably on screen with no scroll."""
    emp_code = data.get("employee_code", "")
    emp_name = data.get("employee_name", "")
    month_disp = data.get("month_display", "")
    period_disp = data.get("period_display", "")
    desig = data.get("designation", "")
    loc = data.get("location", "")
    zone = data.get("zone", "")
    rows = data.get("rows", [])
    total_payable = data.get("total_payable", 0.0)

    rows_html = []
    for r in rows:
        amt_str = f"{r['payable_amount']:,.0f}" if r["payable_amount"] is not None else ""
        rem_str = r.get("remarks", "") or ""
        
        # Color code remarks
        if "Ok" in rem_str:
            rem_style = "color:#0f766e;font-weight:700;"
        elif rem_str:
            rem_style = "color:#64748b;font-weight:600;"
        else:
            rem_style = ""

        rows_html.append(f"""
            <tr style="border-bottom:1px solid #e2e8f0;">
                <td style="padding:3px 8px;border:1px solid #cbd5e1;font-size:11px;font-weight:600;color:#1e293b;text-align:center;line-height:1.15;">{r['scheme']}</td>
                <td style="padding:3px 8px;border:1px solid #cbd5e1;font-size:11px;font-weight:700;color:#0f172a;text-align:center;line-height:1.15;">{amt_str}</td>
                <td style="padding:3px 8px;border:1px solid #cbd5e1;font-size:11px;text-align:center;line-height:1.15;{rem_style}">{rem_str}</td>
            </tr>
        """)

    table_rows_str = "\n".join(rows_html)

    html = f"""
    <div style="max-width:700px;margin:4px auto;font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;background:#ffffff;border:1px solid #cbd5e1;box-shadow:0 2px 8px rgba(0,0,0,0.05);border-radius:6px;overflow:hidden;">
        <!-- Top Header Bar: Compact Dark Slate with Teal Accents -->
        <div style="background:#2b3a4a;padding:7px 14px;display:flex;align-items:center;justify-content:space-between;border-bottom:2px solid #4db6ac;">
            <div style="display:flex;align-items:center;gap:8px;">
                <div style="background:#4db6ac;color:#ffffff;font-size:11px;font-weight:800;padding:3px 7px;border-radius:4px;letter-spacing:0.5px;">VM</div>
                <div>
                    <div style="color:#ffffff;font-size:13px;font-weight:800;letter-spacing:0.5px;line-height:1.1;">INCENTIVE TRACKER</div>
                    <div style="color:#94a3b8;font-size:10px;line-height:1.1;">Monthly Performance Payout Status</div>
                </div>
            </div>
            <div style="background:#1e293b;border:1px solid #334155;border-radius:4px;padding:3px 10px;display:flex;align-items:center;gap:6px;">
                <span style="font-size:11px;font-weight:700;color:#94a3b8;letter-spacing:0.5px;">Employee Code:</span>
                <span style="font-size:12px;font-weight:800;color:#4db6ac;">{emp_code}</span>
            </div>
        </div>

        <!-- Employee Metadata Table: Compact 2-column key-value pairs -->
        <table style="width:100%;border-collapse:collapse;margin:0;padding:0;background:#ffffff;">
            <tr>
                <td style="width:20%;background:#2b3a4a;color:#ffffff;font-size:10px;font-weight:700;padding:3px 8px;border:1px solid #cbd5e1;text-align:center;">Employee Name</td>
                <td style="width:30%;background:#f8fafc;padding:3px 8px;border:1px solid #cbd5e1;font-size:11px;font-weight:700;color:#0f172a;text-align:center;">{emp_name}</td>
                <td style="width:20%;background:#2b3a4a;color:#ffffff;font-size:10px;font-weight:700;padding:3px 8px;border:1px solid #cbd5e1;text-align:center;">Designation</td>
                <td style="width:30%;background:#f8fafc;padding:3px 8px;border:1px solid #cbd5e1;font-size:11px;font-weight:700;color:#0f172a;text-align:center;">{desig}</td>
            </tr>
            <tr>
                <td style="background:#2b3a4a;color:#ffffff;font-size:10px;font-weight:700;padding:3px 8px;border:1px solid #cbd5e1;text-align:center;">Location/Store</td>
                <td style="background:#f8fafc;padding:3px 8px;border:1px solid #cbd5e1;font-size:11px;font-weight:700;color:#0f172a;text-align:center;">{loc}</td>
                <td style="background:#2b3a4a;color:#ffffff;font-size:10px;font-weight:700;padding:3px 8px;border:1px solid #cbd5e1;text-align:center;">Zone</td>
                <td style="background:#f8fafc;padding:3px 8px;border:1px solid #cbd5e1;font-size:11px;font-weight:700;color:#0f172a;text-align:center;">{zone}</td>
            </tr>
            <tr>
                <td style="background:#2b3a4a;color:#ffffff;font-size:10px;font-weight:700;padding:3px 8px;border:1px solid #cbd5e1;text-align:center;">Month</td>
                <td style="background:#f8fafc;padding:3px 8px;border:1px solid #cbd5e1;font-size:11px;font-weight:700;color:#0f172a;text-align:center;">{month_disp}</td>
                <td style="background:#2b3a4a;color:#ffffff;font-size:10px;font-weight:700;padding:3px 8px;border:1px solid #cbd5e1;text-align:center;">Period</td>
                <td style="background:#f8fafc;padding:3px 8px;border:1px solid #cbd5e1;font-size:11px;font-weight:700;color:#0f172a;text-align:center;">{period_disp}</td>
            </tr>
        </table>

        <!-- Scheme Table Header: Teal Accent #4db6ac -->
        <table style="width:100%;border-collapse:collapse;margin:0;padding:0;background:#ffffff;">
            <thead>
                <tr>
                    <th style="width:36%;background:#4db6ac;color:#ffffff;font-size:11px;font-weight:800;padding:4px 8px;border:1px solid #cbd5e1;text-align:center;letter-spacing:0.5px;">Scheme</th>
                    <th style="width:26%;background:#4db6ac;color:#ffffff;font-size:11px;font-weight:800;padding:4px 8px;border:1px solid #cbd5e1;text-align:center;letter-spacing:0.5px;">Payable Amount</th>
                    <th style="width:38%;background:#4db6ac;color:#ffffff;font-size:11px;font-weight:800;padding:4px 8px;border:1px solid #cbd5e1;text-align:center;letter-spacing:0.5px;">Remarks</th>
                </tr>
            </thead>
            <tbody>
                {table_rows_str}
            </tbody>
            <tfoot>
                <tr style="background:#e0f2f1;border-top:2px solid #4db6ac;">
                    <td style="padding:4px 8px;border:1px solid #b2dfdb;font-size:11px;font-weight:800;color:#004d40;text-align:center;">Total Payable Incentive</td>
                    <td style="padding:4px 8px;border:1px solid #b2dfdb;font-size:12px;font-weight:800;color:#004d40;text-align:center;">₹{total_payable:,.0f}</td>
                    <td style="padding:4px 8px;border:1px solid #b2dfdb;font-size:10px;font-weight:700;color:#00796b;text-align:center;">Net Approved Payout</td>
                </tr>
            </tfoot>
        </table>
    </div>
    """
    return html


# =============================================================================
# EXCEL EXPORT (EXACT FORMAT MATCHING TEAL/SLATE THEME)
# =============================================================================

def build_employee_tracker_excel(data: dict[str, Any]) -> bytes:
    """Build downloadable Excel spreadsheet formatted in the teal/slate theme."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Incentive_Tracker"

    # Styling definitions
    slate_fill = PatternFill(start_color="2B3A4A", end_color="2B3A4A", fill_type="solid")
    teal_fill = PatternFill(start_color="4DB6AC", end_color="4DB6AC", fill_type="solid")
    light_teal_fill = PatternFill(start_color="E0F2F1", end_color="E0F2F1", fill_type="solid")
    gray_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

    white_bold = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    white_title = Font(name="Calibri", size=12, bold=True, color="FFFFFF")
    black_bold = Font(name="Calibri", size=10, bold=True, color="000000")
    black_regular = Font(name="Calibri", size=9, bold=False, color="000000")
    green_bold = Font(name="Calibri", size=10, bold=True, color="004D40")

    thin_border_side = Side(style="thin", color="CBD5E1")
    cell_border = Border(left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side)
    center_align = Alignment(horizontal="center", vertical="center")

    # Row 1: INCENTIVE TRACKER & Employee Code Badge
    ws.merge_cells("A1:B1")
    c1 = ws["A1"]
    c1.value = "INCENTIVE TRACKER"
    c1.fill = slate_fill
    c1.font = white_title
    c1.alignment = center_align

    ws["C1"].value = "Employee Code"
    ws["C1"].fill = slate_fill
    ws["C1"].font = white_bold
    ws["C1"].alignment = center_align

    # Row 2: Code value
    ws.merge_cells("A2:B2")
    ws["A2"].value = "Performance & Incentive Tracking System"
    ws["A2"].fill = gray_fill
    ws["A2"].font = black_regular
    ws["A2"].alignment = center_align

    ws["C2"].value = data.get("employee_code", "")
    ws["C2"].font = black_bold
    ws["C2"].alignment = center_align

    # Metadata rows (Rows 3 - 8)
    meta_fields = [
        ("Employee Name", data.get("employee_name", "")),
        ("Designation", data.get("designation", "")),
        ("Location/Store", data.get("location", "")),
        ("Zone", data.get("zone", "")),
        ("Month", data.get("month_display", "")),
        ("Period", data.get("period_display", "")),
    ]

    curr_row = 3
    for label, val in meta_fields:
        ws.cell(row=curr_row, column=1, value=label).fill = slate_fill
        ws.cell(row=curr_row, column=1).font = white_bold
        ws.cell(row=curr_row, column=1).alignment = center_align

        ws.merge_cells(start_row=curr_row, start_column=2, end_row=curr_row, end_column=3)
        c = ws.cell(row=curr_row, column=2, value=val)
        c.fill = gray_fill
        c.font = black_bold
        c.alignment = center_align
        curr_row += 1

    # Scheme Table Header (Teal Fill)
    headers = ["Scheme", "Payable Amount", "Remarks"]
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=curr_row, column=col_idx, value=h)
        cell.fill = teal_fill
        cell.font = white_bold
        cell.alignment = center_align
    curr_row += 1

    # Scheme Data Rows
    for r in data.get("rows", []):
        ws.cell(row=curr_row, column=1, value=r["scheme"]).alignment = center_align
        ws.cell(row=curr_row, column=1).font = black_bold

        amt_cell = ws.cell(row=curr_row, column=2, value=r["payable_amount"])
        amt_cell.alignment = center_align
        if r["payable_amount"] is not None:
            amt_cell.number_format = '#,##0'
            amt_cell.font = black_bold

        rem_cell = ws.cell(row=curr_row, column=3, value=r.get("remarks", ""))
        rem_cell.alignment = center_align
        rem_cell.font = black_regular

        curr_row += 1

    # Total Row
    ws.cell(row=curr_row, column=1, value="Total Payable Incentive").fill = light_teal_fill
    ws.cell(row=curr_row, column=1).font = green_bold
    ws.cell(row=curr_row, column=1).alignment = center_align

    tot_cell = ws.cell(row=curr_row, column=2, value=data.get("total_payable", 0.0))
    tot_cell.fill = light_teal_fill
    tot_cell.font = green_bold
    tot_cell.number_format = '₹#,##0.00'
    tot_cell.alignment = center_align

    rem_tot = ws.cell(row=curr_row, column=3, value="Net Approved Payout")
    rem_tot.fill = light_teal_fill
    rem_tot.font = black_regular
    rem_tot.alignment = center_align

    # Apply borders and column widths
    for row in ws.iter_rows(min_row=1, max_row=curr_row, min_col=1, max_col=3):
        for cell in row:
            cell.border = cell_border

    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 30

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()