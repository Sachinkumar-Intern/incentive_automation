# Incentive Automation - Complete Setup & Network Access Guide

This package contains the complete, deployment-ready **Incentive Automation Dashboard** including all calculator engines, database schemas, and networking utilities.

---

## 1. Quick Start on Any Windows Computer

### Prerequisites
1. **Python 3.10 to 3.13**:
   - Download and install from [python.org](https://www.python.org/).
   - **Crucial**: During installation, check the box **"Add Python to PATH"**.
2. **MySQL Database**:
   - Install MySQL Server (or XAMPP / MariaDB), OR point to an existing MySQL server (e.g., your server `10.0.0.94` or main PC).

---

### Step 1: Run 1-Click Setup
Double-click:
```
setup.bat
```
This automatically:
- Checks Python installation
- Creates an isolated virtual environment (`.venv`)
- Upgrades `pip` and installs all dependencies from `requirements.txt`
- Generates your `.env` configuration file
- Creates required project runtime folders (`input`, `uploaded_runs`, `incentive_output`)

---

### Step 2: Database Configuration
1. Open `.env` in Notepad or any text editor.
2. Update your database connection details:
   ```env
   INCENTIVE_DB_HOST=localhost       # Or remote IP, e.g., 10.0.0.94 or 192.168.31.110
   INCENTIVE_DB_PORT=3306
   INCENTIVE_DB_USER=root
   INCENTIVE_DB_PASSWORD=YOUR_PASSWORD
   INCENTIVE_DB_NAME=incentive_automation
   ```
3. If setting up a **new local database**:
   - Open MySQL Command Line or Workbench and create the database:
     ```sql
     CREATE DATABASE incentive_automation;
     ```
   - Import the included database schema and baseline configs:
     ```cmd
     mysql -u root -p incentive_automation < database_schema.sql
     ```
   - Create the default administrator account (if needed):
     ```cmd
     python seed_admin.py
     ```

---

### Step 3: Run the Dashboard
Double-click:
```
run.bat
```
This starts the application and automatically opens your browser at:
- **Local machine URL**: `http://localhost:8501`

---

## 2. Accessing from Another Computer on the Same Local Network (LAN / Wi-Fi)

To access the app from other laptops or phones connected to the **same Wi-Fi or office network**:
1. Find the host computer's IP address (run `ipconfig` in Command Prompt, look for IPv4 Address, e.g., `192.168.31.110`).
2. On any other computer on that network, open a web browser and go to:
   ```
   http://192.168.31.110:8501
   ```
3. *If the other computer cannot connect*, Windows Firewall may be blocking port 8501. Allow it by running this command in **PowerShell (Run as Administrator)**:
   ```powershell
   New-NetFirewallRule -DisplayName "Incentive Automation App" -Direction Inbound -LocalPort 8501 -Protocol TCP -Action Allow
   ```

---

## 3. Accessing from Another Network (Home, Remote Offices, Outside Internet)

When a computer is on a **completely different network** (such as from home, mobile data, or another branch), local IPs (`192.168.x.x`) cannot be reached directly.

We have included two seamless methods to access the app from anywhere:

### Method A (Recommended): 1-Click Cloudflare Tunnel
1. Double-click:
   ```
   start_public_url.bat
   ```
2. Cloudflare will create an instant, encrypted HTTPS tunnel to your running dashboard.
3. Look for the output line:
   ```
   Your quick Tunnel has been created! Visit it at:
   https://random-words.trycloudflare.com
   ```
4. **Share that HTTPS URL with anyone on ANY network** (even mobile devices anywhere in the world).
5. No router configuration, no port-forwarding, and completely free.

### Method B: ngrok
1. Download **ngrok** from [ngrok.com](https://ngrok.com/).
2. Run:
   ```cmd
   ngrok http 8501
   ```
3. Share the generated `https://xxxx.ngrok-free.app` link.

### Method C: Central Server Deployment (e.g. 10.0.0.94)
- Copy this zip package to your central server (`10.0.0.94`).
- Extract the package into `C:\Incentive_Automation`.
- Run `setup.bat` then `run_server.bat`.
- Any computer connected to the corporate LAN or VPN can access:
  ```
  http://10.0.0.94:8501
  ```

---

## 4. Package Contents
- `app.py`: Main Streamlit application and UI
- `config.py`: Centralized configuration and database connection manager
- `requirements.txt`: Complete Python dependency specifications
- `setup.bat`: One-click environment builder and dependency installer
- `run.bat`: One-click dashboard launcher
- `start_public_url.bat`: 1-Click public HTTPS tunnel for remote network access
- `database_schema.sql`: Full database structure and initial configurations
- `one_click_incentive_calculator.py`: 1Click & PRERNA calculation engines
- `snapup_incentive_calculator.py`: SnapUp scheme calculation engine (with initial sales logic)
- `employee_tracker.py`: Real-time employee tracking and scheme qualification
- Logos and assets (`vmart_logo.png`, `limeroad_logo.png`, `unlimited_logo.png`)

