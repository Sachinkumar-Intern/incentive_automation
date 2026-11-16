# Incentive Automation — Phase 3 Production Workflow

## Included
- Home page with combined PRERNA + DHOOM summary
- Separate PRERNA and DHOOM pages
- Column-level filters directly inside employee records
- PRERNA/DHOOM zone summaries
- Colorful dark admin dashboard
- Existing login and role access
- Phase 3 monthly processing workflow with validation, archive, import and calculation
- Monthly run history with COMPLETED / FAILED / PROCESSING status
- Audit log page for administrator activity
- Zone, region and store access mappings
- Existing uploads and audit log
- Corrected incentive calculator
- Canonical employee/attendance, GA assignment and sales importers

## NAP / RAS change
NAP and RAS conditions/status fields are not used by the incentive calculation and are not displayed in dashboard result columns or Excel report columns. Existing database columns may remain for schema compatibility and are not populated by the calculator.

NAPS / NAPS TO PT is separate and remains fully supported. NAPS TO PT employee-code continuation, combined attendance, final/new employee-code processing, and NAPS Continuation reporting remain enabled.

## Database credentials
Set these in the same Command Prompt before running the app/scripts:

```cmd
set INCENTIVE_DB_HOST=localhost
set INCENTIVE_DB_PORT=3306
set INCENTIVE_DB_USER=root
set INCENTIVE_DB_PASSWORD=YOUR_REAL_MYSQL_PASSWORD
set INCENTIVE_DB_NAME=incentive_automation
```

Do not commit your real password to source control.

## Install
```cmd
pip install -r requirements.txt
```

## Run
```cmd
streamlit run app.py
```

The admin account is created with `seed_admin.py` if needed.

## Phase 3 workflow

1. Log in as ADMIN.
2. Open **Upload & Run**.
3. Select the incentive month.
4. Upload all six monthly source files.
5. Click **Validate Files**.
6. Click **Validate + Run Monthly Incentive** only after all six files show OK.
7. Phase 3 archives the source files, places the working copies in `input/`, then runs the existing working importers and incentive calculator in this order:
   - Employee Master / Attendance / Store Master
   - Monthly GA Assignment
   - GA-wise / SOUTH Sales
   - Incentive Calculator
8. The dashboard records the run in `upload_run` and records the activity in `audit_log`.
9. Use **Run History** to review processing history and audit activity.

The existing calculation business rules are retained. Phase 3 adds the production workflow around them rather than replacing the PRERNA/DHOOM calculation engine.
