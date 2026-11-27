import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Automatically load environment variables from .env using standard library (no external package needed)
_env_path = BASE_DIR / ".env"
if _env_path.is_file():
    try:
        with open(_env_path, "r", encoding="utf-8") as _f:
            for _line in _f:
                _line = _line.strip()
                if _line and not _line.startswith("#") and "=" in _line:
                    _k, _v = _line.split("=", 1)
                    _k = _k.strip()
                    _v = _v.strip().strip("'\"")
                    if _k and _k not in os.environ:
                        os.environ[_k] = _v
    except Exception:
        pass

INPUT_DIR = BASE_DIR / "input"
UPLOAD_DIR = BASE_DIR / "uploaded_runs"
OUTPUT_DIR = BASE_DIR / "incentive_output"

for directory in (INPUT_DIR, UPLOAD_DIR, OUTPUT_DIR):
    directory.mkdir(parents=True, exist_ok=True)

DB_CONFIG = {
    "host": os.getenv("INCENTIVE_DB_HOST", "127.0.0.1"),
    "port": int(os.getenv("INCENTIVE_DB_PORT", "3306")),
    "user": os.getenv("INCENTIVE_DB_USER", "root"),
    "password": os.getenv("INCENTIVE_DB_PASSWORD", "Aug@2026"),
    "database": os.getenv("INCENTIVE_DB_NAME", "incentive_automation"),
}

# Existing project scripts. Change only these paths if your local filenames differ.
EXISTING_SCRIPTS = {
    "employee_attendance_store": BASE_DIR / "employee_attendance_store_importer.py",
    "monthly_ga": BASE_DIR / "monthly_ga_assignment.py",
    "sales": BASE_DIR / "sales_importer.py",
    "calculator": BASE_DIR / "incentive_calculator.py",
}

ALLOWED_UPLOAD_EXTENSIONS = {".xlsx", ".xls", ".xlsm", ".csv"}

if __name__ == "__main__":
    print(f"Base Directory: {BASE_DIR}")
    print(f"DB Host: {DB_CONFIG['host']}:{DB_CONFIG['port']}")
    print(f"DB Name: {DB_CONFIG['database']}")
    print(f"DB User: {DB_CONFIG['user']}")
    try:
        import mysql.connector
        conn = mysql.connector.connect(**DB_CONFIG)
        cur = conn.cursor()
        cur.execute("SELECT 1")
        row = cur.fetchone()
        conn.close()
        print(">> Database connection check: SUCCESS (SELECT 1 OK)")
    except Exception as e:
        print(f">> Database connection check: FAILED ({e})")
