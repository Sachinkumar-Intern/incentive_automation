import os
import getpass
import hashlib
import secrets
import mysql.connector

DB_CONFIG = {
    "host": os.getenv("INCENTIVE_DB_HOST", "localhost"),
    "port": int(os.getenv("INCENTIVE_DB_PORT", "3306")),
    "user": os.getenv("INCENTIVE_DB_USER", "root"),
    "password": os.getenv("INCENTIVE_DB_PASSWORD", "Aug@2026"),
    "database": os.getenv("INCENTIVE_DB_NAME", "incentive_automation"),
}

ITERATIONS = 310_000


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        ITERATIONS,
    )
    return (
        f"pbkdf2_sha256${ITERATIONS}$"
        f"{salt.hex()}${digest.hex()}"
    )


username = input("Admin username [admin]: ").strip() or "admin"
display_name = input("Admin display name [Administrator]: ").strip() or "Administrator"
password = getpass.getpass("Admin password: ")

if not password:
    raise SystemExit("Password cannot be blank.")

conn = mysql.connector.connect(**DB_CONFIG)
try:
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO app_user
            (username, display_name, password_hash, role, is_active)
        VALUES
            (%s, %s, %s, 'ADMIN', TRUE)
        ON DUPLICATE KEY UPDATE
            display_name = VALUES(display_name),
            password_hash = VALUES(password_hash),
            role = 'ADMIN',
            is_active = TRUE
        """,
        (
            username,
            display_name,
            hash_password(password),
        ),
    )
    conn.commit()
    print("Admin user created/updated successfully.")
finally:
    conn.close()
