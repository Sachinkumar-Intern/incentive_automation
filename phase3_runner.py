import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

from config import DB_CONFIG, INPUT_DIR, UPLOAD_DIR, EXISTING_SCRIPTS


FILE_DESTINATIONS = {
    "Employee Master": "employee_master.xlsx",
    "Attendance": "attendance.xlsx",
    "Store Master": "store_master.xlsx",
    "Monthly GA Assignment": "monthly_ga_assignment.xlsx",
    "SOUTH Sales": "south_sales.xlsx",
    "GA-wise Sales": "ga_wise_sales.xlsx",
}

PIPELINE = [
    ("Employee Master / Attendance / Store Master", EXISTING_SCRIPTS["employee_attendance_store"]),
    ("Monthly GA Assignment", EXISTING_SCRIPTS["monthly_ga"]),
    ("GA-wise / SOUTH Sales", EXISTING_SCRIPTS["sales"]),
    ("Incentive Calculator", EXISTING_SCRIPTS["calculator"]),
]


def prepare_input_files(uploaded_files):
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    saved = {}
    for label, uploaded_file in uploaded_files.items():
        if uploaded_file is None:
            raise ValueError(f"Missing required file: {label}")

        destination_name = FILE_DESTINATIONS[label]
        destination = INPUT_DIR / destination_name
        with destination.open("wb") as handle:
            handle.write(uploaded_file.getbuffer())
        saved[label] = destination

    return saved


def archive_uploaded_files(month_value, uploaded_files, run_id):
    month_dir = UPLOAD_DIR / month_value.strftime("%Y-%m") / f"run_{run_id}"
    month_dir.mkdir(parents=True, exist_ok=True)

    archived = {}
    for label, uploaded_file in uploaded_files.items():
        destination_name = FILE_DESTINATIONS[label]
        destination = month_dir / destination_name
        with destination.open("wb") as handle:
            handle.write(uploaded_file.getbuffer())
        archived[label] = destination

    return month_dir, archived


def run_pipeline(month_value):
    """Run the existing working importers/calculator without changing their business logic."""
    env = os.environ.copy()
    env["INCENTIVE_DB_HOST"] = DB_CONFIG["host"]
    env["INCENTIVE_DB_PORT"] = str(DB_CONFIG["port"])
    env["INCENTIVE_DB_USER"] = DB_CONFIG["user"]
    env["INCENTIVE_DB_PASSWORD"] = DB_CONFIG["password"]
    env["INCENTIVE_DB_NAME"] = DB_CONFIG["database"]
    env["INCENTIVE_MONTH"] = month_value.strftime("01-%m-%Y")

    results = []
    for step_name, script_path in PIPELINE:
        if not script_path.exists():
            raise FileNotFoundError(f"Required script not found: {script_path}")

        completed = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=str(script_path.parent),
            env=env,
            capture_output=True,
            text=True,
            timeout=1800,
        )

        results.append(
            {
                "step": step_name,
                "return_code": completed.returncode,
                "stdout": completed.stdout or "",
                "stderr": completed.stderr or "",
            }
        )

        if completed.returncode != 0:
            error_text = completed.stderr.strip() or completed.stdout.strip() or "Step failed."
            raise RuntimeError(f"{step_name} failed: {error_text[-4000:]}")

    return results


def summarize_results(connection, month_value):
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT
                s.scheme_code,
                COUNT(*) AS employees,
                SUM(CASE WHEN ic.eligibility_status = 'ELIGIBLE' THEN 1 ELSE 0 END) AS eligible,
                COALESCE(SUM(ic.final_incentive), 0) AS total_incentive,
                COALESCE(AVG(ic.achievement_percent), 0) AS avg_achievement
            FROM incentive_calculation ic
            INNER JOIN incentive_scheme s ON s.scheme_id = ic.scheme_id
            WHERE ic.incentive_month = %s
            GROUP BY s.scheme_code
            ORDER BY s.scheme_code
            """,
            (month_value,),
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        connection.close()
