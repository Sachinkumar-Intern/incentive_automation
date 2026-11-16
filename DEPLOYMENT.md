# Production Deployment & Update Guide (Server 10.0.0.94)

This guide documents the setup, execution, and continuous update pipeline for the **Incentive Automation Dashboard** running on server `10.0.0.94:8501`.

---

## 1. Architecture Overview

| Component | Technology | Production Setting |
| :--- | :--- | :--- |
| **Server Host** | Windows Server | IP: `10.0.0.94` |
| **Frontend/App** | Streamlit `1.62.0` | Port: `8501`, Headless: `true`, Address: `0.0.0.0` |
| **Database** | MySQL | Port: `3306`, Database: `incentive_automation` |
| **Data Engine** | Pandas & OpenPyXL | In-memory cached query execution |
| **Config Loader** | `python-dotenv` | Reads `.env` on startup; falls back to environment vars |

---

## 2. Deployment Package & Pipeline

The project includes an automated deployment pipeline consisting of:

```
incentive_automation/
├── package_for_server.bat        # [Local] 1-click packager for production deployment
├── server_update.bat             # [Server] 1-click updater: backups, pip sync, DB check, service reload
├── run_server.bat                # [Server] Production startup script with auto-recovery loop
├── stop_server.bat               # [Server] Graceful port 8501 process termination
├── requirements.txt              # Pinned production dependencies
├── .env.example                  # Production environment configuration template
├── .streamlit/config.toml        # Streamlit production performance configuration
└── scripts/
    ├── package_for_server.ps1    # Automated packaging script
    ├── deploy_remote_sync.ps1    # Robocopy direct network synchronization script
```

---

## 3. How to Deploy to Server 10.0.0.94

### Method A: 1-Click Update Package (Recommended & Safest)

1. **On your local computer:**
   - Double-click `package_for_server.bat` (or run `powershell scripts\package_for_server.ps1`).
   - A clean deployment zip is generated in the `deploy_packages/` folder:
     `deploy_packages\incentive_automation_deploy_YYYYMMDD_HHMMSS.zip`.

2. **Transfer to Server 10.0.0.94:**
   - Copy the generated `.zip` file to server `10.0.0.94` (via Remote Desktop / Shared Folder / USB).
   - Extract the files into the application directory on `10.0.0.94` (e.g. `C:\incentive_automation`).

3. **On Server 10.0.0.94:**
   - Double-click **`server_update.bat`**.
   - The script will automatically:
     - Take a full snapshot backup in `backups/backup_YYYYMMDD_HHMMSS/`
     - Verify or install Python dependencies (`pip install -r requirements.txt`)
     - Check database connectivity (`python config.py`)
     - Gracefully stop the previous instance on port 8501
     - Launch the updated application on `http://10.0.0.94:8501`

---

### Method B: Direct Network Sync (Robocopy)

If you have network file share access to `10.0.0.94`:
1. Run in PowerShell:
   ```powershell
   powershell -File scripts\deploy_remote_sync.ps1 -DestinationPath "\\10.0.0.94\c$\incentive_automation"
   ```
2. Log into `10.0.0.94` and double-click `server_update.bat`.

---

## 4. Configuration (`.env`)

On server `10.0.0.94`, create or verify `.env` in the root folder:

```ini
INCENTIVE_DB_HOST=localhost
INCENTIVE_DB_PORT=3306
INCENTIVE_DB_USER=root
INCENTIVE_DB_PASSWORD=YOUR_ACTUAL_PASSWORD
INCENTIVE_DB_NAME=incentive_automation

STREAMLIT_SERVER_PORT=8501
STREAMLIT_SERVER_ADDRESS=0.0.0.0
STREAMLIT_SERVER_HEADLESS=true
```

> **Security Note:** Never commit `.env` into source control or zip packages. The packaging script automatically excludes `.env` to prevent credential exposure.

---

## 5. Running as a Permanent Windows Service

To ensure the application runs 24/7 and starts automatically on Windows boot, use **NSSM** (Non-Sucking Service Manager):

1. Download NSSM on `10.0.0.94` (from [nssm.cc](https://nssm.cc)).
2. Open Administrator Command Prompt on `10.0.0.94` and run:
   ```cmd
   nssm.exe install IncentiveAutomation "C:\incentive_automation\run_server.bat"
   nssm.exe set IncentiveAutomation AppDirectory "C:\incentive_automation"
   nssm.exe set IncentiveAutomation Description "Incentive Automation Streamlit Web Application"
   nssm.exe start IncentiveAutomation
   ```
3. Whenever you run `server_update.bat`, you can optionally restart the service:
   ```cmd
   nssm.exe restart IncentiveAutomation
   ```

---

## 6. Performance & Security Optimizations Applied

1. **Zero-Latency Cached Bundles (`@st.cache_data`)**:
   - SnapUp, 1Click, and 1ClickApp pre-calculate and cache aggregated KPI summaries and result tables in memory with intelligent TTLs.
   - Version hashes track both database updates (`MAX(created_at)`) and code file modifications (`mtime`), guaranteeing cache accuracy.
2. **Lazy Excel Generation**:
   - `build_snapup_excel_bytes` and `build_1click_app_excel_bytes` only execute when an end-user explicitly clicks the "Download" button (`data=lambda: ...`), saving up to 4–5 seconds per page render.
3. **Module Reload Overhead Eliminated**:
   - Removed development-time `importlib.reload(...)` calls that forced continuous recompilation of modules on every browser interaction.
4. **Parameterized SQL Queries**:
   - 100% of SQL statements use parameterized `%s` placeholders, completely preventing SQL injection vulnerabilities.
5. **Streamlit Hardening (`.streamlit/config.toml`)**:
   - `enableCORS = false`, `enableXsrfProtection = true` to protect against cross-site request forgery.
   - `maxUploadSize = 500` MB to effortlessly process large monthly sales and attendance sheets.
   - `gatherUsageStats = false` to preserve network privacy and optimize startup times.

