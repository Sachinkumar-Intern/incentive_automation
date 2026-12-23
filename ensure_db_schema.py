"""
Ensures all required MySQL tables and master rule/slab configurations exist.
Extracts table DDL from database_schema.sql, creates any missing tables safely,
and seeds PRERNA / DHOOM / 1Click / 1ClickApp / SnapUp master rules & slabs
so local and server produce identical calculation results.
"""

import json
import re
import sys
import mysql.connector
from config import DB_CONFIG, BASE_DIR


MASTER_SCHEMES = [
    (1, "PRERNA", "Prerna Incentive Scheme", "Monthly Prerna incentive scheme", 1),
    (2, "DHOOM", "Dhoom Incentive Scheme", "Monthly Dhoom incentive scheme", 1),
]

MASTER_RULES = [
    (1, 1, "PRERNA_FT_MIN_PRESENT", "Minimum present days required for Full Time employee", 20.0, None, 1),
    (2, 1, "PRERNA_PT_MIN_PRESENT", "Minimum present days required for Part Time employee", 10.0, None, 1),
    (3, 1, "PRERNA_PT_FACTOR", "Part Time incentive payout factor", 0.5, None, 1),
    (4, 1, "PRERNA_MIN_ACHIEVEMENT", "Minimum achievement percentage required", 100.0, None, 1),
    (5, 1, "PRERNA_GA_MIN_TARGET", "Minimum GA target required for GA based incentive", 75000.0, None, 1),
    (6, 1, "PRERNA_JOINING_CUTOFF_DAY", "Joining day cutoff for monthly eligibility", 11.0, None, 1),
    (7, 1, "PRERNA_JOIN_AFTER_CUTOFF_DELAY", "Eligibility delay in months when joining after cutoff day", 2.0, None, 1),
    (8, 1, "PRERNA_JOIN_ON_OR_BEFORE_CUTOFF_DELAY", "Eligibility delay in months when joining on or before cutoff day", 1.0, None, 1),
    (9, 1, "PRERNA_NSO_MIN_DAYS", "Minimum operating days required for NSO incentive", 7.0, None, 1),
    (10, 1, "PRERNA_NSO_DEFAULT_GRADE", "Default store grade for NSO store", None, "A", 1),
    (11, 1, "PRERNA_NSO_PRORATE", "NSO incentive is prorated according to operating days", 1.0, None, 1),
    (12, 1, "PRERNA_SAME_MONTH_EXIT_PAYOUT", "Payout allowed when employee exits in the same month", 0.0, None, 1),
    (13, 1, "PRERNA_SCHEME_ZONE", "Applicable zone classification", None, "ROI", 1),
    (14, 1, "PRERNA_NAP_REQUIRED", "NAP verification required before final payout approval", 1.0, None, 1),
    (15, 1, "PRERNA_RAS_REQUIRED", "RAS verification required before final payout approval", 1.0, None, 1),
    (16, 2, "DHOOM_FT_MIN_PRESENT", "Minimum present days required for Full Time employee", 20.0, None, 1),
    (17, 2, "DHOOM_PT_MIN_PRESENT", "Minimum present days required for Part Time employee", 10.0, None, 1),
    (18, 2, "DHOOM_PT_FACTOR", "Part Time incentive payout factor", 0.5, None, 1),
    (19, 2, "DHOOM_MIN_ACHIEVEMENT", "Minimum achievement percentage required", 100.0, None, 1),
    (20, 2, "DHOOM_HIGH_ACHIEVEMENT", "Achievement percentage required for higher incentive slab", 110.0, None, 1),
    (21, 2, "DHOOM_JOINING_CUTOFF_DAY", "Joining day cutoff for monthly eligibility", 11.0, None, 1),
    (22, 2, "DHOOM_JOIN_AFTER_CUTOFF_DELAY", "Eligibility delay in months when joining after cutoff day", 2.0, None, 1),
    (23, 2, "DHOOM_JOIN_ON_OR_BEFORE_CUTOFF_DELAY", "Eligibility delay in months when joining on or before cutoff day", 1.0, None, 1),
    (24, 2, "DHOOM_NSO_MIN_DAYS", "Minimum operating days required for NSO incentive", 7.0, None, 1),
    (25, 2, "DHOOM_NSO_DEFAULT_GRADE", "Default store grade for NSO store", None, "A", 1),
    (26, 2, "DHOOM_NSO_PRORATE", "NSO incentive is prorated according to operating days", 1.0, None, 1),
    (27, 2, "DHOOM_NSO_MAX_ACHIEVEMENT_SLAB", "NSO employees are restricted to the 100 percent slab", 100.0, None, 1),
    (28, 2, "DHOOM_SAME_MONTH_EXIT_PAYOUT", "Payout allowed when employee exits in the same month", 0.0, None, 1),
    (29, 2, "DHOOM_SCHEME_ZONE", "Applicable zone classification", None, "SOUTH", 1),
    (30, 2, "DHOOM_NAP_REQUIRED", "NAP verification required before final payout approval", 1.0, None, 1),
    (31, 2, "DHOOM_RAS_REQUIRED", "RAS verification required before final payout approval", 1.0, None, 1),
]

MASTER_SLABS = [
    (1, 1, "Store Manager", None, 100.0, 999999.99, 3000.0, 1),
    (2, 1, "ASM", None, 100.0, 999999.99, 2000.0, 1),
    (3, 1, "Management Trainee", None, 100.0, 999999.99, 2000.0, 1),
    (4, 1, "Head Cashier", None, 100.0, 999999.99, 750.0, 1),
    (5, 1, "VM - Store", None, 100.0, 999999.99, 750.0, 1),
    (6, 1, "Admin Staff & Others", None, 100.0, 999999.99, 500.0, 1),
    (7, 1, "FMCG Purchaser", None, 100.0, 999999.99, 750.0, 1),
    (8, 1, "Floor Manager", None, 100.0, 999999.99, 750.0, 1),
    (9, 1, "Associate", None, 100.0, 999999.99, 500.0, 1),
    (10, 2, "Customer Service Associate", "A+", 100.0, 109.99, 2400.0, 1),
    (11, 2, "Customer Service Associate", "A+", 110.0, 999999.99, 4800.0, 1),
    (12, 2, "Customer Service Associate", "A", 100.0, 109.99, 1600.0, 1),
    (13, 2, "Customer Service Associate", "A", 110.0, 999999.99, 3200.0, 1),
    (14, 2, "Customer Service Associate", "B", 100.0, 109.99, 1400.0, 1),
    (15, 2, "Customer Service Associate", "B", 110.0, 999999.99, 2800.0, 1),
    (16, 2, "Customer Service Associate", "C", 100.0, 109.99, 1000.0, 1),
    (17, 2, "Customer Service Associate", "C", 110.0, 999999.99, 2000.0, 1),
    (18, 2, "Department Manager", "A+", 100.0, 109.99, 4800.0, 1),
    (19, 2, "Department Manager", "A+", 110.0, 999999.99, 9600.0, 1),
    (20, 2, "Department Manager", "A", 100.0, 109.99, 3200.0, 1),
    (21, 2, "Department Manager", "A", 110.0, 999999.99, 6400.0, 1),
    (22, 2, "Department Manager", "B", 100.0, 109.99, 2800.0, 1),
    (23, 2, "Department Manager", "B", 110.0, 999999.99, 5600.0, 1),
    (24, 2, "Department Manager", "C", 100.0, 109.99, 1600.0, 1),
    (25, 2, "Department Manager", "C", 110.0, 999999.99, 3200.0, 1),
    (26, 2, "Store Manager", "A+", 100.0, 109.99, 9600.0, 1),
    (27, 2, "Store Manager", "A+", 110.0, 999999.99, 19200.0, 1),
    (28, 2, "Store Manager", "A", 100.0, 109.99, 6400.0, 1),
    (29, 2, "Store Manager", "A", 110.0, 999999.99, 12800.0, 1),
    (30, 2, "Store Manager", "B", 100.0, 109.99, 5600.0, 1),
    (31, 2, "Store Manager", "B", 110.0, 999999.99, 11200.0, 1),
    (32, 2, "Store Manager", "C", 100.0, 109.99, 3200.0, 1),
    (33, 2, "Store Manager", "C", 110.0, 999999.99, 6400.0, 1),
]

ACTIVE_1CLICK_SLABS_PAYLOAD = {
    "store_slabs": [
        {"Achievement Slab": "Above 74.4%", "CSA /FM": 40.0, "SM": 8.0, "ASM": 4.8},
    ],
    "rm_slabs": [
        {"Achievement Slab": "74.5% - 99.9%", "Incentive": 2.0},
        {"Achievement Slab": "100% - 150%", "Incentive": 4.0},
        {"Achievement Slab": ">150% of target (Exceed Target)", "Incentive": 7.0},
    ],
}

ACTIVE_1CLICK_APP_SLABS_PAYLOAD = {
    "slabs": [
        {"Achievement Slab": "Below 80%", "CSA /FM": 0.0, "SM": 0.0, "ASM": 0.0, "RM": 0.0},
        {"Achievement Slab": "80% - 150%", "CSA /FM": 5.0, "SM": 1.0, "ASM": 0.6, "RM": 0.2},
        {"Achievement Slab": "150% - 200%", "CSA /FM": 7.0, "SM": 1.4, "ASM": 0.9, "RM": 0.3},
        {"Achievement Slab": "Above 200%", "CSA /FM": 10.0, "SM": 2.0, "ASM": 1.2, "RM": 0.4},
    ]
}


def sync_master_configs(cursor, conn, force_sync=False):
    """Ensure scheme, rule, slab, and rate tables match local baseline."""
    # 1. incentive_scheme
    cursor.execute("SELECT COUNT(*) FROM incentive_scheme")
    if cursor.fetchone()[0] == 0 or force_sync:
        cursor.executemany(
            """
            INSERT INTO incentive_scheme (scheme_id, scheme_code, scheme_name, description, active)
            VALUES (%s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                scheme_code = VALUES(scheme_code),
                scheme_name = VALUES(scheme_name),
                description = VALUES(description),
                active = VALUES(active)
            """,
            MASTER_SCHEMES,
        )
        conn.commit()
        print("  [OK] Synced 'incentive_scheme' (2 schemes).")

    # 2. incentive_rule
    cursor.execute("SELECT COUNT(*) FROM incentive_rule")
    if cursor.fetchone()[0] == 0 or force_sync:
        cursor.executemany(
            """
            INSERT INTO incentive_rule (rule_id, scheme_id, rule_code, rule_name, numeric_value, text_value, active)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                scheme_id = VALUES(scheme_id),
                rule_code = VALUES(rule_code),
                rule_name = VALUES(rule_name),
                numeric_value = VALUES(numeric_value),
                text_value = VALUES(text_value),
                active = VALUES(active)
            """,
            MASTER_RULES,
        )
        conn.commit()
        print("  [OK] Synced 'incentive_rule' (31 rules).")

    # 3. incentive_slab
    cursor.execute("SELECT COUNT(*) FROM incentive_slab")
    if cursor.fetchone()[0] == 0 or force_sync:
        cursor.executemany(
            """
            INSERT INTO incentive_slab (slab_id, scheme_id, designation, store_grade, achievement_min, achievement_max, incentive_amount, active)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                scheme_id = VALUES(scheme_id),
                designation = VALUES(designation),
                store_grade = VALUES(store_grade),
                achievement_min = VALUES(achievement_min),
                achievement_max = VALUES(achievement_max),
                incentive_amount = VALUES(incentive_amount),
                active = VALUES(active)
            """,
            MASTER_SLABS,
        )
        conn.commit()
        print("  [OK] Synced 'incentive_slab' (33 slabs).")

    # 4. one_click_slabs_config
    for cfg_key, payload in (
        ("active_slabs", ACTIVE_1CLICK_SLABS_PAYLOAD),
        ("active_1click_app_slabs", ACTIVE_1CLICK_APP_SLABS_PAYLOAD),
    ):
        cursor.execute("SELECT config_json FROM one_click_slabs_config WHERE config_key = %s", (cfg_key,))
        row = cursor.fetchone()
        payload_str = json.dumps(payload)
        if not row or force_sync:
            cursor.execute(
                """
                INSERT INTO one_click_slabs_config (config_key, config_json)
                VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE config_json = VALUES(config_json)
                """,
                (cfg_key, payload_str),
            )
            conn.commit()
            print(f"  [OK] Synced 'one_click_slabs_config' -> {cfg_key}.")
        elif row[0] != payload_str and cfg_key == "active_slabs":
            # Detect stale old defaults (Below 50% / 50% - 75%) vs local active_slabs
            if "Below 50%" in str(row[0]):
                cursor.execute(
                    "UPDATE one_click_slabs_config SET config_json = %s WHERE config_key = %s",
                    (payload_str, cfg_key),
                )
                conn.commit()
                print("  [OK] Updated stale 1Click 'active_slabs' to match local configuration.")

    # 5. snapup_rates_config & snapup tables
    try:
        from snapup_incentive_calculator import init_snapup_tables
        init_snapup_tables(conn)
    except Exception as exc:
        print(f"  [WARN] Could not initialize SnapUp tables: {exc}")

    # 6. employee_tracker tables & schemes
    try:
        from employee_tracker import init_employee_tracker_tables
        init_employee_tracker_tables(conn)
    except Exception as exc:
        print(f"  [WARN] Could not initialize Employee Tracker tables: {exc}")

    # 7. Widen narrow string columns on one_click_omni_orders (prevents 1406 Data too long)
    try:
        from one_click_importer import _ensure_omni_column_widths
        _ensure_omni_column_widths(cursor, conn)
    except Exception as exc:
        print(f"  [WARN] Could not widen one_click_omni_orders columns: {exc}")


def ensure_all_tables(force_sync=False):
    schema_file = BASE_DIR / "database_schema.sql"
    if not schema_file.exists():
        print(f"[WARN] Schema file {schema_file} not found.")
        return False

    print("Connecting to database to verify schema tables...")
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        cursor = conn.cursor()
    except Exception as e:
        print(f"[ERROR] Could not connect to database: {e}")
        return False

    try:
        cursor.execute("SHOW TABLES")
        existing_tables = {r[0].lower() for r in cursor.fetchall()}
        print(f"Current tables in database: {len(existing_tables)}")

        # Read database_schema.sql (supports utf-16le and utf-8)
        content = ""
        try:
            with open(schema_file, "r", encoding="utf-16le", errors="ignore") as f:
                content = f.read()
        except Exception:
            with open(schema_file, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()

        # Extract CREATE TABLE statements
        matches = re.findall(r'CREATE TABLE\s+\x60(\w+)\x60\s*\((.*?)\)\s*ENGINE\s*=\s*\w+[^;]*;', content, re.DOTALL | re.IGNORECASE)
        print(f"Schema defines {len(matches)} tables.")

        created_count = 0
        for table_name, body in matches:
            t_lower = table_name.lower()
            if t_lower not in existing_tables:
                print(f"  -> Table '{table_name}' is missing. Creating...")
                ddl = f"CREATE TABLE IF NOT EXISTS `{table_name}` ({body}) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"
                try:
                    cursor.execute(ddl)
                    conn.commit()
                    created_count += 1
                    existing_tables.add(t_lower)
                    print(f"  [OK] Table '{table_name}' created successfully.")
                except Exception as err:
                    print(f"  [WARN] Failed to create table '{table_name}': {err}")

        # Ensure app_sessions table matches app.py schema
        if "app_sessions" not in existing_tables:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS app_sessions (
                    session_token VARCHAR(64) PRIMARY KEY,
                    user_id VARCHAR(100) NOT NULL,
                    username VARCHAR(100) NOT NULL,
                    display_name VARCHAR(150) NOT NULL,
                    role VARCHAR(50) NOT NULL,
                    user_data JSON NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    expires_at TIMESTAMP NOT NULL,
                    INDEX idx_app_sess_exp (expires_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """)
            conn.commit()
            print("  [OK] Table 'app_sessions' created.")

        # Ensure employee_tracker_uploads table
        if "employee_tracker_uploads" not in existing_tables:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS `employee_tracker_uploads` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `month_str` VARCHAR(50) NOT NULL,
                    `month_display` VARCHAR(50) DEFAULT NULL,
                    `month_date` DATE DEFAULT NULL,
                    `scheme_name` VARCHAR(150) NOT NULL,
                    `period` VARCHAR(100) DEFAULT NULL,
                    `employee_code` VARCHAR(50) NOT NULL,
                    `employee_name` VARCHAR(255) DEFAULT NULL,
                    `designation` VARCHAR(150) DEFAULT NULL,
                    `doj` VARCHAR(50) DEFAULT NULL,
                    `zone` VARCHAR(150) DEFAULT NULL,
                    `region` VARCHAR(150) DEFAULT NULL,
                    `location` VARCHAR(255) DEFAULT NULL,
                    `payable_amount` DECIMAL(12, 2) DEFAULT 0.00,
                    `payment_status` VARCHAR(255) DEFAULT NULL,
                    `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    `updated_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    INDEX `idx_emp_month` (`employee_code`, `month_str`),
                    INDEX `idx_month` (`month_str`),
                    INDEX `idx_month_date` (`month_date`)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """)
            conn.commit()
            print("  [OK] Table 'employee_tracker_uploads' created.")

        # Ensure master rules, slabs, schemes, and rate cards match local
        sync_master_configs(cursor, conn, force_sync=force_sync)

        print(f"[SUCCESS] Database schema check complete. Created {created_count} missing table(s). Total tables: {len(existing_tables)}")
        return True
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    sync_flag = "--sync-config" in sys.argv
    ensure_all_tables(force_sync=sync_flag)
