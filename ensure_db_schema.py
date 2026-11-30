"""
Ensures all required MySQL tables for Incentive Automation exist.
Extracts table DDL from database_schema.sql and creates any missing tables safely.
"""

import os
import re
import mysql.connector
from config import DB_CONFIG, BASE_DIR

def ensure_all_tables():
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

        # Also ensure app_sessions table for auth persistence
        if "app_sessions" not in existing_tables:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS app_sessions (
                    session_token VARCHAR(64) PRIMARY KEY,
                    username VARCHAR(100) NOT NULL,
                    display_name VARCHAR(150),
                    role VARCHAR(50),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    INDEX idx_session_token (session_token),
                    INDEX idx_session_last_active (last_active)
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

        print(f"[SUCCESS] Database schema check complete. Created {created_count} missing table(s). Total tables: {len(existing_tables)}")
        return True
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    ensure_all_tables()

