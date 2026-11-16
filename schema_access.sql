CREATE DATABASE IF NOT EXISTS incentive_automation;
USE incentive_automation;

-- ============================================================
-- APPLICATION USERS
-- ============================================================

CREATE TABLE IF NOT EXISTS app_user (
    user_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(100) NOT NULL,
    display_name VARCHAR(150) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'ADMIN',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uq_app_user_username UNIQUE (username),
    INDEX idx_app_user_role (role)
);

-- ============================================================
-- ROLE-BASED ACCESS
--
-- ADMIN  : unrestricted, full system access
-- VIEWER  : unrestricted read-only result access; no upload/run/user management
-- ZONE    : can see only assigned zones
-- REGION  : can see only assigned regions
-- STORE   : can see only assigned stores
-- ============================================================

CREATE TABLE IF NOT EXISTS user_zone_access (
    user_id BIGINT NOT NULL,
    zone VARCHAR(50) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, zone),
    CONSTRAINT fk_user_zone_user
        FOREIGN KEY (user_id)
        REFERENCES app_user(user_id)
        ON DELETE CASCADE,
    INDEX idx_user_zone_zone (zone)
);

CREATE TABLE IF NOT EXISTS user_region_access (
    user_id BIGINT NOT NULL,
    region VARCHAR(100) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, region),
    CONSTRAINT fk_user_region_user
        FOREIGN KEY (user_id)
        REFERENCES app_user(user_id)
        ON DELETE CASCADE,
    INDEX idx_user_region_region (region)
);

-- Store access is included now so the database does not need redesign later.
-- The dashboard UI can remain disabled until Phase 5.
CREATE TABLE IF NOT EXISTS user_store_access (
    user_id BIGINT NOT NULL,
    store_id BIGINT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, store_id),
    CONSTRAINT fk_user_store_user
        FOREIGN KEY (user_id)
        REFERENCES app_user(user_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_user_store_store
        FOREIGN KEY (store_id)
        REFERENCES store_master(store_id)
        ON DELETE CASCADE,
    INDEX idx_user_store_store (store_id)
);

-- ============================================================
-- UPLOAD RUNS
-- Keeps an audit trail for files uploaded by an administrator.
-- ============================================================

CREATE TABLE IF NOT EXISTS upload_run (
    upload_run_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    incentive_month DATE NOT NULL,
    uploaded_by BIGINT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'UPLOADED',
    employee_master_file VARCHAR(255),
    attendance_file VARCHAR(255),
    store_master_file VARCHAR(255),
    monthly_ga_file VARCHAR(255),
    roi_sales_file VARCHAR(255),
    ga_sales_file VARCHAR(255),
    store_status_file VARCHAR(255),
    error_message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_upload_run_user
        FOREIGN KEY (uploaded_by)
        REFERENCES app_user(user_id)
        ON DELETE SET NULL,
    INDEX idx_upload_run_month (incentive_month),
    INDEX idx_upload_run_status (status)
);

-- ============================================================
-- SECURITY / AUDIT LOG
-- ============================================================

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id BIGINT NULL,
    action VARCHAR(100) NOT NULL,
    details TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_audit_user
        FOREIGN KEY (user_id)
        REFERENCES app_user(user_id)
        ON DELETE SET NULL,
    INDEX idx_audit_created_at (created_at),
    INDEX idx_audit_action (action)
);

-- If upload_run already exists from an earlier Phase 3 installation,
-- run these once in MySQL Workbench before using permanent user deletion:
-- ALTER TABLE upload_run MODIFY uploaded_by BIGINT NULL;
-- ALTER TABLE upload_run DROP FOREIGN KEY fk_upload_run_user;
-- ALTER TABLE upload_run ADD CONSTRAINT fk_upload_run_user FOREIGN KEY (uploaded_by) REFERENCES app_user(user_id) ON DELETE SET NULL;
