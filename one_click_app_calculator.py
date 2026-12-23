"""
1ClickApp Incentive Calculator

Handles:
  - Lime Road App Install Incentive slabs configuration & interactive editor
  - End-to-end 1ClickApp incentive calculation
  - Store token matching between HRIS and Store Wise report
  - Designation overrides (SM, ASM, RM from Store Master; CSA/FM from HRIS)
  - Results persistence (one_click_calculated_results) & fast DB retrieval
  - Excel export generation
"""

from __future__ import annotations

import io
import json
import math
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import mysql.connector
import pandas as pd
import streamlit as st

try:
    from config import DB_CONFIG
except ImportError as exc:
    raise ImportError(
        "Could not import DB_CONFIG from config.py. "
        "Keep one_click_app_calculator.py beside your existing config.py."
    ) from exc

from one_click_incentive_calculator import (
    clean_store_key,
    normalize_store_name,
    get_designation_group,
    build_store_master_lookups,
    is_active_status,
    parse_slab_range,
    _ensure_slabs_table,
    SLABS_CONFIG_TABLE,
    RESULTS_TABLE_1CLICK,
    GROUP_SM,
    GROUP_ASM,
    GROUP_CSA_FM,
    GROUP_RM,
)

# ---------------------------------------------------------------------------
# Constants & DB Helper
# ---------------------------------------------------------------------------
TABLE_APP_STORE_WISE = "one_click_app_store_wise"
TABLE_APP_EMP_INSTALL = "one_click_app_emp_install"
BATCH_SIZE = 1000


def _connection():
    return mysql.connector.connect(**DB_CONFIG)


def _clean_text(value: Any) -> str | None:
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text.lower() in {"", "nan", "none", "nat", "null", "n/a", "na"}:
        return None
    return text


def _clean_employee_code(value: Any) -> str | None:
    """Clean employee code by stripping all non-digit characters (letters, symbols, punctuation)."""
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text.lower() in {"", "nan", "none", "nat", "null", "n/a", "na", "-", "--"}:
        return None
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    # Neglect all letters, symbols, punctuation; take only numbers
    digits = re.sub(r"\D", "", text)
    if not digits:
        return None
    return digits


# ---------------------------------------------------------------------------
# Slabs Configuration & Management (Lime Road App Install Incentive)
# ---------------------------------------------------------------------------
DEFAULT_1CLICK_APP_SLABS: list[dict[str, Any]] = [
    {
        "Achievement Slab": "Below 80%",
        "CSA /FM": 0.0,
        "SM": 0.0,
        "ASM": 0.0,
        "RM": 0.0,
    },
    {
        "Achievement Slab": "80% - 150%",
        "CSA /FM": 5.0,
        "SM": 1.0,
        "ASM": 0.6,
        "RM": 0.2,
    },
    {
        "Achievement Slab": "150% - 200%",
        "CSA /FM": 7.0,
        "SM": 1.4,
        "ASM": 0.9,
        "RM": 0.3,
    },
    {
        "Achievement Slab": "Above 200%",
        "CSA /FM": 10.0,
        "SM": 2.0,
        "ASM": 1.2,
        "RM": 0.4,
    },
]


def save_1click_app_slabs_config(slabs: list[dict[str, Any]], conn=None) -> bool:
    """Save user-configured 1ClickApp slabs to MySQL database."""
    own_conn = False
    if conn is None:
        try:
            conn = _connection()
            own_conn = True
        except Exception:
            return False

    clean_slabs = [{k: v for k, v in r.items() if k not in ("", "#", "Select")} for r in slabs]
    try:
        cur = conn.cursor()
        _ensure_slabs_table(cur)
        payload = json.dumps({"slabs": clean_slabs})
        cur.execute(
            f"""
            INSERT INTO `{SLABS_CONFIG_TABLE}` (config_key, config_json)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE config_json = VALUES(config_json)
            """,
            ("active_1click_app_slabs", payload),
        )
        conn.commit()
        cur.close()
        return True
    except Exception:
        if conn:
            conn.rollback()
        return False
    finally:
        if own_conn and conn:
            conn.close()


def load_1click_app_slabs_config(conn=None) -> list[dict[str, Any]]:
    """Load user-configured 1ClickApp slabs from MySQL or return defaults if not found."""
    own_conn = False
    if conn is None:
        try:
            conn = _connection()
            own_conn = True
        except Exception:
            return [dict(x) for x in DEFAULT_1CLICK_APP_SLABS]

    try:
        cur = conn.cursor()
        _ensure_slabs_table(cur)
        cur.execute(
            f"SELECT config_json FROM `{SLABS_CONFIG_TABLE}` WHERE config_key = %s",
            ("active_1click_app_slabs",),
        )
        row = cur.fetchone()
        cur.close()
        if row and row[0]:
            data = json.loads(row[0])
            raw_slabs = data.get("slabs", [])
            if raw_slabs and isinstance(raw_slabs, list):
                clean_slabs = []
                for s in raw_slabs:
                    clean_slabs.append({
                        "Achievement Slab": str(s.get("Achievement Slab", s.get("Slab Name", "Slab"))),
                        "CSA /FM": float(s.get("CSA /FM", s.get("CSA/FM", 0.0))),
                        "SM": float(s.get("SM", 0.0)),
                        "ASM": float(s.get("ASM", 0.0)),
                        "RM": float(s.get("RM", 0.0)),
                    })
                return clean_slabs
        return [dict(x) for x in DEFAULT_1CLICK_APP_SLABS]
    except Exception:
        return [dict(x) for x in DEFAULT_1CLICK_APP_SLABS]
    finally:
        if own_conn and conn:
            conn.close()


def reset_1click_app_slabs_config(conn=None) -> list[dict[str, Any]]:
    """Reset 1ClickApp slabs in MySQL to default configuration."""
    defaults = [dict(x) for x in DEFAULT_1CLICK_APP_SLABS]
    save_1click_app_slabs_config(defaults, conn=conn)
    return defaults


def render_1click_app_slabs_editor_ui() -> list[dict[str, Any]]:
    """
    Render clean interactive table for 1ClickApp (Lime Road App Install) incentive slabs.
    Matches 1Click styling:
    - Checkbox positioned BEFORE count 0, 1...
    - Select column has blank heading and minimum possible width
    - Filters, toolbars, 3-dots, and corner bars hidden specifically for these tables
    - Confirm-before-delete functionality
    - Instant Reset button
    """
    st.markdown(
        """
        <style>
        .one-click-app-slabs-container [data-testid="stElementToolbar"],
        .one-click-app-slabs-container .stElementToolbar,
        .one-click-app-slabs-container [data-testid="stDataFrameToolbar"],
        .one-click-app-slabs-container [data-testid="stDataEditorToolbar"],
        .one-click-app-slabs-container [data-testid="search-input"],
        .one-click-app-slabs-container [data-testid="search-close-button"],
        .one-click-app-slabs-container [data-testid="search-result-area"],
        .one-click-app-slabs-container [data-testid*="ColumnMenu"],
        .one-click-app-slabs-container [data-testid*="ActionMenu"],
        .one-click-app-slabs-container .dvn-header-menu,
        .one-click-app-slabs-container .dvn-corner,
        .one-click-app-slabs-container .dvn-header-menu-indicator,
        .one-click-app-slabs-container button[aria-label*="Search" i],
        .one-click-app-slabs-container button[aria-label*="Filter" i],
        .one-click-app-slabs-container button[aria-label*="Download" i],
        .one-click-app-slabs-container button[aria-label*="Fullscreen" i] {
            display: none !important;
            visibility: hidden !important;
            opacity: 0 !important;
            pointer-events: none !important;
            height: 0px !important;
            width: 0px !important;
            max-height: 0px !important;
            max-width: 0px !important;
            overflow: hidden !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    if "one_click_app_slabs_version" not in st.session_state:
        st.session_state.one_click_app_slabs_version = 0

    if "one_click_app_slabs" not in st.session_state:
        st.session_state.one_click_app_slabs = load_1click_app_slabs_config()

    version = st.session_state.one_click_app_slabs_version

    with st.expander("📊 Lime Road App Install Incentive Slabs & Rates (Click to view or edit)", expanded=True):
        st.markdown('<div class="one-click-app-slabs-container">', unsafe_allow_html=True)
        st.caption("Configure achievement thresholds and ₹ per app install rates for each role")

        slabs_records = st.session_state.one_click_app_slabs
        clean_slab_data = []
        for idx, r in enumerate(slabs_records):
            clean_slab_data.append({
                "": bool(r.get("", r.get("Select", False))),
                "#": idx,
                "Achievement Slab": str(r.get("Achievement Slab", r.get("Slab Name", ""))),
                "CSA /FM": float(r.get("CSA /FM", r.get("CSA/FM", 0.0))),
                "SM": float(r.get("SM", 0.0)),
                "ASM": float(r.get("ASM", 0.0)),
                "RM": float(r.get("RM", 0.0)),
            })
        slab_df = pd.DataFrame(clean_slab_data)

        edited_df = st.data_editor(
            slab_df,
            hide_index=True,
            num_rows="fixed",
            use_container_width=True,
            key=f"app_slabs_editor_v_{version}",
            column_config={
                "": st.column_config.CheckboxColumn(" ", default=False, width=28),
                "#": st.column_config.NumberColumn("#", help="Row number", disabled=True, width=32, format="%d"),
                "Achievement Slab": st.column_config.TextColumn("Achievement Slab", required=True),
                "CSA /FM": st.column_config.NumberColumn("CSA /FM (₹/Install)", min_value=0.0, format="%.2f"),
                "SM": st.column_config.NumberColumn("SM (₹/Install)", min_value=0.0, format="%.2f"),
                "ASM": st.column_config.NumberColumn("ASM (₹/Install)", min_value=0.0, format="%.2f"),
                "RM": st.column_config.NumberColumn("RM (₹/Install)", min_value=0.0, format="%.2f"),
            },
        )
        st.session_state.one_click_app_slabs = edited_df.to_dict("records")

        # Buttons: Add Slab, Remove Slab
        col_add, col_del, _ = st.columns([1.2, 1.4, 4])
        with col_add:
            if st.button("➕ Add Slab", key=f"add_app_slab_btn_{version}"):
                st.session_state.one_click_app_slabs.append({
                    "": False,
                    "#": len(st.session_state.one_click_app_slabs),
                    "Achievement Slab": "New Slab",
                    "CSA /FM": 0.0,
                    "SM": 0.0,
                    "ASM": 0.0,
                    "RM": 0.0,
                })
                st.session_state.confirm_delete_app_slab = False
                st.session_state.app_slab_delete_warn = None
                st.session_state.one_click_app_slabs_version += 1
                st.rerun()

        with col_del:
            if st.button("🗑️ Remove Slab", key=f"del_app_slab_btn_{version}"):
                selected_rows = [r for r in st.session_state.one_click_app_slabs if bool(r.get("", r.get("Select", False)))]
                if not selected_rows:
                    st.session_state.app_slab_delete_warn = "Please check the box in front of the row you want to remove."
                    st.session_state.confirm_delete_app_slab = False
                else:
                    st.session_state.confirm_delete_app_slab = True
                    st.session_state.app_slab_delete_warn = None

        if st.session_state.get("confirm_delete_app_slab"):
            selected_names = [
                r.get("Achievement Slab", "Slab")
                for r in st.session_state.one_click_app_slabs
                if bool(r.get("", r.get("Select", False)))
            ]
            st.warning(f"⚠️ Are you sure you want to delete selected slab(s): **{', '.join(selected_names)}**?")
            c_y, c_n, _ = st.columns([1.2, 1.2, 4])
            with c_y:
                if st.button("Confirm Delete", key=f"conf_del_app_slab_{version}", type="primary"):
                    st.session_state.one_click_app_slabs = [
                        r for r in st.session_state.one_click_app_slabs if not bool(r.get("", r.get("Select", False)))
                    ]
                    st.session_state.confirm_delete_app_slab = False
                    st.session_state.one_click_app_slabs_version += 1
                    st.rerun()
            with c_n:
                if st.button("Cancel", key=f"cancel_del_app_slab_{version}"):
                    st.session_state.confirm_delete_app_slab = False
                    st.rerun()
        elif st.session_state.get("app_slab_delete_warn"):
            st.info(st.session_state.app_slab_delete_warn)

        # Bottom actions: Save and Reset
        c1, c2, _ = st.columns([1.5, 1.5, 3])
        with c1:
            if st.button("💾 Save Slabs Configuration", key=f"save_app_slabs_btn_{version}", use_container_width=True):
                clean_slabs = [{k: v for k, v in r.items() if k not in ("", "#", "Select")} for r in st.session_state.one_click_app_slabs]
                ok = save_1click_app_slabs_config(clean_slabs)
                if ok:
                    st.success("✅ 1ClickApp slabs configuration saved to database successfully!")
                else:
                    st.warning("⚠️ Saved to session state.")

        with c2:
            if st.button("↺ Reset to Defaults", key=f"reset_app_slabs_btn_{version}", use_container_width=True):
                reset_slabs = reset_1click_app_slabs_config()
                st.session_state.one_click_app_slabs = reset_slabs
                st.session_state.confirm_delete_app_slab = False
                st.session_state.one_click_app_slabs_version += 1
                st.rerun()

        st.markdown('</div>', unsafe_allow_html=True)

    clean_slabs_return = [{k: v for k, v in r.items() if k not in ("", "#", "Select")} for r in st.session_state.one_click_app_slabs]
    st.session_state["active_1click_app_slabs"] = clean_slabs_return
    return clean_slabs_return


def _find_matching_app_slab(ach_pct: float, slabs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Match achievement percentage to a slab row parsed from its Achievement Slab name."""
    if not slabs:
        return None

    parsed = []
    for s in slabs:
        title = s.get("Achievement Slab", s.get("Slab Name", ""))
        min_p, max_p = parse_slab_range(title)
        is_below = bool(re.search(r"(?:below|<=|<)\s*[\d\.]+", str(title).lower()))
        is_above = bool(re.search(r"(?:above|>=|>)\s*[\d\.]+|\b[\d\.]+\s*(?:%|\s)*(?:\+|and\s+above)", str(title).lower()))
        parsed.append((min_p, max_p, is_below, is_above, s))

    sorted_parsed = sorted(parsed, key=lambda x: x[0])

    for min_p, max_p, is_below, is_above, s in sorted_parsed:
        if is_below:
            if ach_pct < max_p or abs(ach_pct - max_p) < 0.001:
                return s
        elif is_above:
            if ach_pct >= min_p or abs(ach_pct - min_p) < 0.001:
                return s
        else:
            if (min_p <= ach_pct <= max_p) or abs(ach_pct - min_p) < 0.001 or abs(ach_pct - max_p) < 0.001:
                return s

    return None


# ---------------------------------------------------------------------------
# Calculation Logic for 1ClickApp Incentive
# ---------------------------------------------------------------------------
def calculate_1click_app_incentives(
    month_name: str,
    slabs: list[dict[str, Any]] | None = None,
    conn=None,
) -> pd.DataFrame:
    """
    Execute full end-to-end 1ClickApp incentive calculation:
      1. Load active slabs (Below 80%, 80%-150%, 150%-200%, Above 200%).
      2. Load Store Wise app performance from one_click_app_store_wise for month_name.
      3. Load EMP App Installs from one_click_app_emp_install for month_name.
      4. Load HRIS active employees and full roster for status lookup.
      5. Match achievement % and slab rates for each role:
         - CSA/FM: store achievement % -> slab rate * employee eligible devices.
         - SM: store achievement % -> slab rate * store eligible devices.
         - ASM: store achievement % -> slab rate * store eligible devices.
         - RM: region achievement % -> slab rate * region eligible devices.
      6. Output DataFrame matching exact 19 columns requested.
    """
    if slabs is None:
        slabs = load_1click_app_slabs_config(conn=conn)
    if not slabs:
        slabs = DEFAULT_1CLICK_APP_SLABS

    own_conn = False
    if conn is None:
        conn = _connection()
        own_conn = True

    try:
        # 1. Load Store Wise data
        store_wise_sql = f"""
            SELECT store, store_type, zone, region,
                   COALESCE(installs, 0) AS installs,
                   COALESCE(active_devices, 0) AS active_devices,
                   COALESCE(uninstall_devices, 0) AS uninstall_devices,
                   COALESCE(uninstall_10_plus_days_devices, 0) AS uninstall_10_plus,
                   COALESCE(incentive_eligible_device, 0) AS eligible_devices,
                   COALESCE(targets, 0) AS targets,
                   COALESCE(app_achievement_pct, 0) AS app_ach_pct
            FROM `{TABLE_APP_STORE_WISE}`
            WHERE `month_name` = %s
        """
        store_wise_df = pd.read_sql(store_wise_sql, conn, params=(month_name,))

        # 2. Load EMP App Install data aggregated per employee
        emp_install_sql = f"""
            SELECT employee_code,
                   SUM(COALESCE(install_devices, 0)) AS emp_installs,
                   SUM(COALESCE(active_devices, 0)) AS emp_active_devices,
                   SUM(COALESCE(uninstall_10_plus_days, 0)) AS emp_uninstall_10_plus,
                   SUM(COALESCE(incentive_eligible_devices, 0)) AS emp_eligible_devices
            FROM `{TABLE_APP_EMP_INSTALL}`
            WHERE `month_name` = %s
            GROUP BY employee_code
        """
        emp_install_df = pd.read_sql(emp_install_sql, conn, params=(month_name,))

        # 3. Load HRIS: Active and On Notice Period employees for incentive calculation
        hris_sql = """
            SELECT employee_code, employment_status, employee_name, designation_name,
                   store, zone, joining_date, NULL as date_of_leaving
            FROM one_click_hris_ecom
            WHERE UPPER(TRIM(COALESCE(employment_status, ''))) NOT IN ('EXITED', 'EXIT', '')
        """
        raw_hris_df = pd.read_sql(hris_sql, conn)
        # Filter strictly for active or on notice period employees
        hris_df = raw_hris_df[raw_hris_df["employment_status"].apply(is_active_status)].copy()

        all_hris_sql = """
            SELECT employee_code, employment_status, employee_name, designation_name,
                   store, zone
            FROM one_click_hris_ecom
        """
        all_hris_df = pd.read_sql(all_hris_sql, conn)

        # 4. Load Store Master
        store_master_sql = "SELECT * FROM one_click_store_master"
        store_master_df = pd.read_sql(store_master_sql, conn)
    finally:
        if own_conn and conn:
            conn.close()

    # -----------------------------------------------------------------------
    # Helper: Extract comprehensive matching tokens for store names
    # Matches patterns like '{some_number}-VMART {store_name}' or '{some_number}-VMART-{store_name}'
    # -----------------------------------------------------------------------
    def _extract_store_tokens(name: Any) -> set[str]:
        if not name or pd.isna(name):
            return set()
        s = str(name).strip().upper()
        tokens = {s}

        alphanumeric = re.sub(r"[^A-Z0-9]", "", s)
        if alphanumeric:
            tokens.add(alphanumeric)

        # Pattern: {some_number}-VMART {store_name} or {some_number}-VMART-{store_name}
        m = re.match(r"^(\d+)\s*[-_]?\s*(?:VMART)?\s*[-_]?\s*(.+)$", s)
        if m:
            num = m.group(1).strip()
            rest = m.group(2).strip()
            if num:
                tokens.add(num)
                try:
                    tokens.add(str(int(num)))
                except ValueError:
                    pass
            if rest:
                tokens.add(rest)
                tokens.add(re.sub(r"[^A-Z0-9]", "", rest))
                rest_clean = re.sub(r"^(?:VMART)?\s*[-_]?\s*", "", rest).strip()
                if rest_clean:
                    tokens.add(rest_clean)
                    tokens.add(re.sub(r"[^A-Z0-9]", "", rest_clean))
                # Add subparts if separated by hyphens/slashes
                for part in re.split(r"[-_/]+", rest):
                    part_clean = part.strip()
                    if len(part_clean) >= 3:
                        tokens.add(part_clean)
                        tokens.add(re.sub(r"[^A-Z0-9]", "", part_clean))

        # Pattern: VMART- {store_name} or VMART {store_name}
        m_vmart = re.match(r"^VMART\s*[-_]?\s*(.+)$", s)
        if m_vmart:
            v_rest = m_vmart.group(1).strip()
            if v_rest:
                tokens.add(v_rest)
                tokens.add(re.sub(r"[^A-Z0-9]", "", v_rest))
                for part in re.split(r"[-_/]+", v_rest):
                    part_clean = part.strip()
                    if len(part_clean) >= 3:
                        tokens.add(part_clean)
                        tokens.add(re.sub(r"[^A-Z0-9]", "", part_clean))

        # Pattern: site code prefix like DL01 - SAKET
        m_code = re.match(r"^[A-Z0-9]{2,6}\s*[-_]\s*(.+)$", s)
        if m_code:
            c_rest = m_code.group(1).strip()
            if c_rest:
                tokens.add(c_rest)
                tokens.add(re.sub(r"[^A-Z0-9]", "", c_rest))

        # Also add normalized core name and clean store key
        norm = normalize_store_name(s)
        if norm:
            tokens.add(norm)
            tokens.add(re.sub(r"[^A-Z0-9]", "", norm))

        # Add parts from raw name
        for part in re.split(r"[-_/]+", s):
            part_clean = part.strip()
            if len(part_clean) >= 3 and part_clean != "VMART":
                tokens.add(part_clean)
                tokens.add(re.sub(r"[^A-Z0-9]", "", part_clean))

        return {t for t in tokens if len(t) > 1}

    # Build store wise lookups, calculate store achievement % (installs / targets), and update if wrong
    store_token_map: dict[str, dict[str, Any]] = {}
    store_wise_list: list[dict[str, Any]] = []
    region_totals: dict[str, dict[str, float]] = {}
    stores_to_update_in_db: list[tuple[float, str, str]] = []

    for _, row in store_wise_df.iterrows():
        raw_st = str(row["store"]).strip()
        targets = float(row["targets"])
        installs = float(row["installs"])
        active_dev = float(row["active_devices"])
        uninstall_dev = float(row["uninstall_devices"])
        uninstall_10 = float(row["uninstall_10_plus"])
        eligible = float(row["eligible_devices"])
        existing_ach = float(row["app_ach_pct"])

        # Calculate store achievement % from installs and targets
        computed_ach = round((installs / targets) * 100.0, 2) if targets > 0 else 0.0

        # Check and update if found any wrong entry, otherwise take it as it is present
        if existing_ach == 0.0 and computed_ach > 0.0:
            final_ach = computed_ach
            stores_to_update_in_db.append((final_ach, month_name, raw_st))
        elif existing_ach > 0.0 and targets > 0:
            if existing_ach <= 2.5 and computed_ach >= 25.0 and abs(existing_ach * 100.0 - computed_ach) < 1.0:
                final_ach = computed_ach
                stores_to_update_in_db.append((final_ach, month_name, raw_st))
            elif abs(existing_ach - computed_ach) > 0.5:
                final_ach = computed_ach
                stores_to_update_in_db.append((final_ach, month_name, raw_st))
            else:
                final_ach = existing_ach
        else:
            final_ach = existing_ach if existing_ach > 0.0 else computed_ach

        reg = str(row.get("region") or "").strip()
        zone = str(row.get("zone") or "").strip()

        st_info = {
            "store_name": raw_st,
            "region": reg,
            "zone": zone,
            "store_type": str(row.get("store_type") or "").strip(),
            "targets": targets,
            "installs": installs,
            "active_devices": active_dev,
            "uninstall_devices": uninstall_dev,
            "uninstall_10_plus_days_devices": uninstall_10,
            "eligible_devices": eligible,
            "ach_pct": final_ach,
            "tokens": _extract_store_tokens(raw_st),
        }
        store_wise_list.append(st_info)
        for tok in st_info["tokens"]:
            store_token_map[tok] = st_info

        # Accumulate regional totals for RM calculation
        reg_key = reg.upper() if reg else "UNKNOWN"
        reg_norm = re.sub(r"[^A-Z0-9]", "", reg_key)
        for rk in {reg_key, reg_norm}:
            if not rk:
                continue
            if rk not in region_totals:
                region_totals[rk] = {
                    "targets": 0.0,
                    "installs": 0.0,
                    "active_devices": 0.0,
                    "uninstall_devices": 0.0,
                    "uninstall_10_plus": 0.0,
                    "eligible_devices": 0.0,
                }
            region_totals[rk]["targets"] += targets
            region_totals[rk]["installs"] += installs
            region_totals[rk]["active_devices"] += active_dev
            region_totals[rk]["uninstall_devices"] += uninstall_dev
            region_totals[rk]["uninstall_10_plus"] += uninstall_10
            region_totals[rk]["eligible_devices"] += eligible

    # If any wrong store achievement % entries were corrected, sync back to database
    if stores_to_update_in_db:
        try:
            up_conn = _connection()
            up_cur = up_conn.cursor()
            up_cur.executemany(
                f"UPDATE `{TABLE_APP_STORE_WISE}` SET `app_achievement_pct` = %s WHERE `month_name` = %s AND `store` = %s",
                stores_to_update_in_db,
            )
            up_conn.commit()
            up_cur.close()
            up_conn.close()
        except Exception:
            pass

    # Calculate regional achievement % (Installs / Targets)
    region_ach_map: dict[str, float] = {}
    for r_k, r_vals in region_totals.items():
        if r_vals["targets"] > 0:
            region_ach_map[r_k] = round((r_vals["installs"] / r_vals["targets"]) * 100.0, 2)
        else:
            region_ach_map[r_k] = 0.0

    # Build emp install map (count overall app installs from incentive_eligible_devices)
    emp_installs_map: dict[str, dict[str, float]] = {}
    for _, row in emp_install_df.iterrows():
        c_code = _clean_employee_code(row["employee_code"])
        if c_code:
            emp_installs_map[c_code] = {
                "emp_installs": float(row["emp_installs"]),
                "emp_active_devices": float(row["emp_active_devices"]),
                "emp_uninstall_10_plus": float(row["emp_uninstall_10_plus"]),
                "emp_eligible_devices": float(row["emp_eligible_devices"]),
            }

    # Build full HRIS lookup (to resolve status and metadata of any install code)
    all_hris_lookup: dict[str, dict[str, Any]] = {}
    for _, r in all_hris_df.iterrows():
        c_code = _clean_employee_code(r["employee_code"])
        if c_code and c_code not in all_hris_lookup:
            all_hris_lookup[c_code] = {
                "name": str(r.get("employee_name") or "").strip(),
                "designation": str(r.get("designation_name") or "").strip(),
                "store": str(r.get("store") or "").strip(),
                "zone": str(r.get("zone") or "").strip(),
                "status": str(r.get("employment_status") or "").strip(),
            }

    # Build Store Master Lookups with digit-cleaned employee codes (filtering out '0' / blank)
    sm_lookup, asm_lookup, rm_lookup, sm_store_map = build_store_master_lookups(store_master_df)
    clean_sm_lookup = {}
    for k, v in sm_lookup.items():
        ck = _clean_employee_code(k)
        if ck and ck != "0" and int(ck) > 0:
            clean_sm_lookup[ck] = v

    clean_asm_lookup = {}
    for k, v in asm_lookup.items():
        ck = _clean_employee_code(k)
        if ck and ck != "0" and int(ck) > 0:
            clean_asm_lookup[ck] = v

    clean_rm_lookup = {}
    for k, v in rm_lookup.items():
        ck = _clean_employee_code(k)
        if ck and ck != "0" and int(ck) > 0:
            clean_rm_lookup[ck] = v

    # Helper function to find store info matching HRIS store / Store Master store to Store Wise report
    def _lookup_store(hris_store_name: str, site_code: str | None = None, sm_store_name: str | None = None) -> dict[str, Any]:
        candidates = []
        if hris_store_name:
            candidates.append(hris_store_name)
        if sm_store_name and sm_store_name != hris_store_name:
            candidates.append(sm_store_name)

        for cand in candidates:
            h_tokens = _extract_store_tokens(cand)
            # 1. Direct token lookup
            for tok in h_tokens:
                if tok in store_token_map:
                    return store_token_map[tok]
            # 2. Check token overlap with any store in store_wise_list
            for st_info in store_wise_list:
                if st_info["tokens"] & h_tokens:
                    return st_info

        # Direct site_code lookup
        if site_code:
            sc_str = str(site_code).strip()
            sc_tokens = {sc_str}
            if sc_str.isdigit():
                sc_tokens.add(str(int(sc_str)))
            for tok in sc_tokens:
                if tok in store_token_map:
                    return store_token_map[tok]
            for st_info in store_wise_list:
                if st_info["tokens"] & sc_tokens:
                    return st_info

        # Substring containment check
        for cand in candidates:
            h_clean = re.sub(r"[^A-Z0-9]", "", str(cand).upper())
            if len(h_clean) >= 3:
                for st_info in store_wise_list:
                    for tok in st_info["tokens"]:
                        if len(tok) >= 4 and (tok in h_clean or h_clean in tok):
                            return st_info

        # Fallback through Store Master
        for cand in candidates:
            ck = clean_store_key(cand)
            if ck in sm_store_map:
                sm_info = sm_store_map[ck]
                sm_tokens = _extract_store_tokens(sm_info.get("store_name", "")) | _extract_store_tokens(sm_info.get("site_code", ""))
                for tok in sm_tokens:
                    if tok in store_token_map:
                        return store_token_map[tok]
                for st_info in store_wise_list:
                    if st_info["tokens"] & sm_tokens:
                        return st_info
                return sm_info

        return {}

    # Process employees
    records: list[dict[str, Any]] = []
    processed_codes: set[str] = set()

    # A. Process HRIS Active Employees
    for _, h_row in hris_df.iterrows():
        emp_code = _clean_employee_code(h_row["employee_code"])
        if not emp_code:
            continue
        processed_codes.add(emp_code)

        emp_status = str(h_row.get("employment_status") or "ACTIVE").strip()
        if not is_active_status(emp_status):
            continue

        emp_name = str(h_row.get("employee_name") or "").strip()
        hris_desg = str(h_row.get("designation_name") or "").strip()
        hris_store = str(h_row.get("store") or "").strip()
        emp_zone = str(h_row.get("zone") or "").strip()

        # Designation Overwrite rule (same as 1Click):
        # Priority 1: SM in Store Master -> overwrite designation to "Store Manager"
        # Priority 2: ASM in Store Master -> overwrite designation to "Asstt. Store Manager"
        # Priority 3: RM in Store Master -> overwrite designation to "Regional Manager"
        # Priority 4: If not in Store Master, check HRIS designation: if CSA/FM eligible, keep HRIS designation; else ineligible.
        sm_info = clean_sm_lookup.get(emp_code)
        asm_info = clean_asm_lookup.get(emp_code)
        rm_info = clean_rm_lookup.get(emp_code)

        if sm_info:
            role = GROUP_SM
            desg = "Store Manager"
            target_store_name = sm_info.get("store_name") or hris_store
            target_site_code = sm_info.get("site_code")
            fallback_region = sm_info.get("region") or ""
            fallback_zone = sm_info.get("zone") or emp_zone or ""
        elif asm_info:
            role = GROUP_ASM
            desg = "Asstt. Store Manager"
            target_store_name = asm_info.get("store_name") or hris_store
            target_site_code = asm_info.get("site_code")
            fallback_region = asm_info.get("region") or ""
            fallback_zone = asm_info.get("zone") or emp_zone or ""
        elif rm_info:
            role = GROUP_RM
            desg = "Regional Manager"
            target_store_name = rm_info.get("store_name") or hris_store
            target_site_code = rm_info.get("site_code")
            fallback_region = rm_info.get("region") or ""
            fallback_zone = rm_info.get("zone") or emp_zone or ""
        else:
            csa_grp = get_designation_group(hris_desg)
            if csa_grp == GROUP_CSA_FM:
                role = GROUP_CSA_FM
                desg = hris_desg if hris_desg else "Customer Service Associate"
            else:
                role = None
                desg = hris_desg
            target_store_name = hris_store
            target_site_code = None
            fallback_region = ""
            fallback_zone = emp_zone

        # Store & Region Resolution
        if role == GROUP_RM:
            st_region = fallback_region
            st_zone = fallback_zone
            st_name = f"Region {st_region}" if st_region else (hris_store or "All Stores")

            reg_norm = re.sub(r"[^A-Z0-9]", "", st_region.upper()) if st_region else ""
            reg_data = (
                region_totals.get(st_region.upper())
                or region_totals.get(reg_norm)
                or {}
            )
            st_targets = float(reg_data.get("targets", 0.0))
            st_installs = float(reg_data.get("installs", 0.0))
            st_active_devices = float(reg_data.get("active_devices", 0.0))
            st_uninstall_devices = float(reg_data.get("uninstall_devices", 0.0))
            st_uninstall_10_plus = float(reg_data.get("uninstall_10_plus", 0.0))
            st_eligible = float(reg_data.get("eligible_devices", 0.0))
            st_ach = float(region_ach_map.get(st_region.upper()) or region_ach_map.get(reg_norm) or 0.0)
            has_store = (st_targets > 0 or st_installs > 0 or st_eligible > 0)
        else:
            st_data = _lookup_store(target_store_name, site_code=target_site_code)
            if not st_data and target_store_name != hris_store:
                st_data = _lookup_store(hris_store)

            if st_data and "targets" in st_data:
                st_name = st_data.get("store_name", hris_store)
                st_region = st_data.get("region") or fallback_region
                st_zone = st_data.get("zone") or fallback_zone
                st_targets = float(st_data.get("targets", 0.0))
                st_installs = float(st_data.get("installs", 0.0))
                st_active_devices = float(st_data.get("active_devices", 0.0))
                st_uninstall_devices = float(st_data.get("uninstall_devices", 0.0))
                st_uninstall_10_plus = float(st_data.get("uninstall_10_plus_days_devices", 0.0))
                st_eligible = float(st_data.get("eligible_devices", 0.0))
                st_ach = float(st_data.get("ach_pct", 0.0))
                has_store = True
            else:
                st_name = target_store_name or hris_store
                st_region = fallback_region
                st_zone = fallback_zone
                st_targets = 0.0
                st_installs = 0.0
                st_active_devices = 0.0
                st_uninstall_devices = 0.0
                st_uninstall_10_plus = 0.0
                st_eligible = 0.0
                st_ach = 0.0
                has_store = False

        # Lookup Employee's own installs
        emp_inst = emp_installs_map.get(emp_code, {})
        emp_eligible_devs = emp_inst.get("emp_eligible_devices", 0.0)
        ind_sale = emp_eligible_devs

        # Calculate Incentive based on Role
        total_payout = 0.0
        eligible_status = "Not Eligible"
        rejection_reason = ""

        if role is None:
            rejection_reason = f"Designation '{hris_desg}' not eligible for 1ClickApp"
        elif role == GROUP_RM:
            slab = _find_matching_app_slab(st_ach, slabs)
            rate = float(slab.get("RM", 0.0)) if slab else 0.0

            if not has_store:
                rejection_reason = "Region not found in Store Wise report"
            elif st_ach < 80.0 or rate <= 0.0:
                rejection_reason = f"Region Achievement ({st_ach:.1f}%) < 80% threshold"
            else:
                total_payout = round(st_eligible * rate, 2)
                eligible_status = "Eligible"
                rejection_reason = ""

        elif role == GROUP_SM:
            slab = _find_matching_app_slab(st_ach, slabs)
            rate = float(slab.get("SM", 0.0)) if slab else 0.0

            if not has_store:
                rejection_reason = "Store not found in Store Wise report"
            elif st_ach < 80.0 or rate <= 0.0:
                rejection_reason = f"Store Achievement ({st_ach:.1f}%) < 80% threshold"
            else:
                total_payout = round(st_eligible * rate, 2)
                eligible_status = "Eligible"
                rejection_reason = ""

        elif role == GROUP_ASM:
            slab = _find_matching_app_slab(st_ach, slabs)
            rate = float(slab.get("ASM", 0.0)) if slab else 0.0

            if not has_store:
                rejection_reason = "Store not found in Store Wise report"
            elif st_ach < 80.0 or rate <= 0.0:
                rejection_reason = f"Store Achievement ({st_ach:.1f}%) < 80% threshold"
            else:
                total_payout = round(st_eligible * rate, 2)
                eligible_status = "Eligible"
                rejection_reason = ""

        else:
            # CSA / FM
            slab = _find_matching_app_slab(st_ach, slabs)
            rate = float(slab.get("CSA /FM", 0.0)) if slab else 0.0

            if not has_store:
                rejection_reason = "Store not found in Store Wise report"
            elif st_ach < 80.0 or rate <= 0.0:
                rejection_reason = f"Store Achievement ({st_ach:.1f}%) < 80% threshold"
            elif ind_sale <= 0:
                rejection_reason = "0 incentive eligible app installs recorded"
            else:
                total_payout = round(ind_sale * rate, 2)
                eligible_status = "Eligible"
                rejection_reason = ""

        # Resolve group designation code (SM, ASM, RM, CSA/FM, Other)
        if role == GROUP_SM:
            grp_desg = "SM"
        elif role == GROUP_ASM:
            grp_desg = "ASM"
        elif role == GROUP_RM:
            grp_desg = "RM"
        elif role == GROUP_CSA_FM:
            grp_desg = "CSA/FM"
        else:
            grp_desg = "Other"

        records.append({
            "Month": month_name,
            "Scheme": "1ClickApp",
            "Store": st_name,
            "Region": st_region,
            "Zone": st_zone,
            "Employee Code": emp_code,
            "Employee Name": emp_name,
            "Designation": desg,
            "Group/Designation": grp_desg,
            "Installs": st_installs,
            "Active Devices": st_active_devices,
            "Uninstall Devices": st_uninstall_devices,
            "Uninstall 10Plus Days Devices": st_uninstall_10_plus,
            "Incentive Eligible Device": st_eligible,
            "Targets": st_targets,
            "App_Achievement%": st_ach,
            "Individual Sale": ind_sale,
            "Incentive Amount": total_payout,
            "Eligible/Not Eligible": eligible_status,
            "Rejection Reason": rejection_reason,
        })

    # B. Any employee in install report who is not in active/notice period HRIS:
    # Initially reject employees whose status is Exited or not active/notice period in HRIS (or not in HRIS).
    # Do NOT import or show them in calculated results. Process ONLY active and on notice period employees.
    # (Unmapped and exited employees are completely omitted).

    display_df = pd.DataFrame(records)
    return display_df


def ensure_1click_app_results_columns(conn=None) -> None:
    """Ensure store-wise columns exist in one_click_calculated_results."""
    own = False
    if conn is None:
        conn = _connection()
        own = True
    try:
        cur = conn.cursor()
        cur.execute("SHOW COLUMNS FROM `one_click_calculated_results`")
        existing_cols = {row[0].lower() for row in cur.fetchall()}
        col_defs = [
            ("installs", "DECIMAL(12,2) DEFAULT 0"),
            ("active_devices", "DECIMAL(12,2) DEFAULT 0"),
            ("uninstall_devices", "DECIMAL(12,2) DEFAULT 0"),
            ("uninstall_10_plus_days_devices", "DECIMAL(12,2) DEFAULT 0"),
            ("incentive_eligible_device", "DECIMAL(12,2) DEFAULT 0"),
        ]
        for col_name, col_type in col_defs:
            if col_name not in existing_cols:
                cur.execute(f"ALTER TABLE `one_click_calculated_results` ADD COLUMN `{col_name}` {col_type}")
        conn.commit()
        cur.close()
    finally:
        if own:
            conn.close()


def save_1click_app_results_to_db(display_df: pd.DataFrame, month_name: str, conn=None) -> bool:
    """Save calculated 1ClickApp results dataframe to one_click_calculated_results table."""
    if display_df is None or display_df.empty:
        return False
    ensure_1click_app_results_columns(conn=conn)
    own_conn = False
    if conn is None:
        conn = _connection()
        own_conn = True
    try:
        cur = conn.cursor()
        # Delete existing 1ClickApp records for this month
        cur.execute(
            "DELETE FROM `one_click_calculated_results` WHERE `month_name` = %s AND LOWER(TRIM(`scheme`)) = '1clickapp'",
            (month_name,),
        )

        insert_sql = """
            INSERT INTO `one_click_calculated_results` (
                month_name, scheme, store_name, zone, region, site_name,
                employee_code, employee_name, designation, date_of_joining, date_of_leaving,
                target, sale, individual_sale, ach_pct, overall_orders, soh_orders, soh_pct, ssf_orders, ssf_pct,
                employment_status, group_desg,
                rm_amount, sm_amount, asm_amount, csa_amount,
                eligible_amount, payable_amount, eligible_status, remarks,
                installs, active_devices, uninstall_devices, uninstall_10_plus_days_devices, incentive_eligible_device
            ) VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s, %s
            )
        """
        rows_to_insert = []
        for _, r in display_df.iterrows():
            st_name = str(r.get("Store") or "").strip()
            payout = float(r.get("Incentive Amount") or 0.0)
            rows_to_insert.append((
                str(r.get("Month") or month_name),
                "1ClickApp",
                st_name,
                str(r.get("Zone") or "").strip(),
                str(r.get("Region") or "").strip(),
                st_name,
                str(r.get("Employee Code") or "").strip(),
                str(r.get("Employee Name") or "").strip(),
                str(r.get("Designation") or "").strip(),
                "",
                "",
                float(r.get("Targets") or 0.0),
                float(r.get("Incentive Eligible Device") or 0.0),
                float(r.get("Individual Sale") or 0.0),
                float(r.get("App_Achievement%") or 0.0),
                0, 0, 0.0, 0, 0.0,
                "ACTIVE",
                str(r.get("Group/Designation") or r.get("Group/Desg") or "").strip(),
                0.0, 0.0, 0.0, 0.0,
                payout,
                payout,
                str(r.get("Eligible/Not Eligible") or "Not Eligible"),
                str(r.get("Rejection Reason") or ""),
                float(r.get("Installs") or 0.0),
                float(r.get("Active Devices") or 0.0),
                float(r.get("Uninstall Devices") or 0.0),
                float(r.get("Uninstall 10Plus Days Devices") or 0.0),
                float(r.get("Incentive Eligible Device") or 0.0),
            ))

        from one_click_importer import clamp_records_to_table
        app_res_cols = [
            "month_name", "scheme", "store_name", "zone", "region", "site_name",
            "employee_code", "employee_name", "designation", "date_of_joining", "date_of_leaving",
            "target", "sale", "individual_sale", "ach_pct", "overall_orders", "soh_orders", "soh_pct", "ssf_orders", "ssf_pct",
            "employment_status", "group_desg",
            "rm_amount", "sm_amount", "asm_amount", "csa_amount",
            "eligible_amount", "payable_amount", "eligible_status", "remarks",
            "installs", "active_devices", "uninstall_devices", "uninstall_10_plus_days_devices", "incentive_eligible_device",
        ]
        rows_to_insert = clamp_records_to_table(cur, rows_to_insert, app_res_cols, "one_click_calculated_results")

        for i in range(0, len(rows_to_insert), BATCH_SIZE):
            batch = rows_to_insert[i : i + BATCH_SIZE]
            cur.executemany(insert_sql, batch)
        conn.commit()
        cur.close()
        return True
    except Exception:
        if conn:
            conn.rollback()
        return False
    finally:
        if own_conn and conn:
            conn.close()


def load_1click_app_results_from_db(month_name: str, conn=None) -> pd.DataFrame:
    """Load precalculated 1ClickApp employee records matching exact column order."""
    ensure_1click_app_results_columns(conn=conn)
    own_conn = False
    if conn is None:
        conn = _connection()
        own_conn = True
    try:
        sql = """
            SELECT 
                month_name AS `Month`,
                scheme AS `Scheme`,
                store_name AS `Store`,
                region AS `Region`,
                zone AS `Zone`,
                employee_code AS `Employee Code`,
                employee_name AS `Employee Name`,
                designation AS `Designation`,
                COALESCE(group_desg, '') AS `Group/Designation`,
                COALESCE(installs, 0) AS `Installs`,
                COALESCE(active_devices, 0) AS `Active Devices`,
                COALESCE(uninstall_devices, 0) AS `Uninstall Devices`,
                COALESCE(uninstall_10_plus_days_devices, 0) AS `Uninstall 10Plus Days Devices`,
                COALESCE(incentive_eligible_device, 0) AS `Incentive Eligible Device`,
                COALESCE(target, 0) AS `Targets`,
                COALESCE(ach_pct, 0) AS `App_Achievement%`,
                COALESCE(individual_sale, 0) AS `Individual Sale`,
                COALESCE(payable_amount, 0) AS `Incentive Amount`,
                eligible_status AS `Eligible/Not Eligible`,
                remarks AS `Rejection Reason`
            FROM `one_click_calculated_results`
            WHERE `month_name` = %s 
              AND LOWER(TRIM(`scheme`)) = '1clickapp'
              AND (remarks IS NULL OR (
                  remarks NOT LIKE '%Employee code not found in HRIS%'
                  AND remarks NOT LIKE '%Employee status is%in HRIS (Not Active)%'
                  AND remarks NOT LIKE '%Exited%'
              ))
            ORDER BY `Employee Code`
        """
        df = pd.read_sql(sql, conn, params=(month_name,))
        return df
    except Exception:
        return pd.DataFrame()
    finally:
        if own_conn and conn:
            conn.close()


def load_1click_app_summary_kpi_from_db(month_name: str, conn=None) -> dict[str, Any] | None:
    """Instant lookup of 1ClickApp KPI metrics (count, total, avg, eligible) directly from DB."""
    own_conn = False
    if conn is None:
        try:
            conn = _connection()
            own_conn = True
        except Exception:
            return None
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT 
                COUNT(*),
                COALESCE(SUM(payable_amount), 0.0),
                COALESCE(AVG(CASE WHEN ach_pct > 0 THEN ach_pct ELSE NULL END), 0.0),
                COALESCE(SUM(CASE WHEN eligible_status = 'Eligible' THEN 1 ELSE 0 END), 0)
            FROM `one_click_calculated_results`
            WHERE `month_name` = %s
              AND LOWER(TRIM(`scheme`)) = '1clickapp'
              AND (remarks IS NULL OR (
                  remarks NOT LIKE '%Employee code not found in HRIS%'
                  AND remarks NOT LIKE '%Employee status is%in HRIS (Not Active)%'
                  AND remarks NOT LIKE '%Exited%'
              ))
        """, (month_name,))
        row = cur.fetchone()
        cur.close()
        if row and row[0] > 0:
            return {
                "count": int(row[0]),
                "total": float(row[1]),
                "avg": round(float(row[2]), 2),
                "eligible": int(row[3]),
            }
        return None
    except Exception:
        return None
    finally:
        if own_conn and conn:
            conn.close()


def calculate_and_save_1click_app_incentives(
    month_name: str,
    slabs: list[dict[str, Any]] | None = None,
    conn=None,
) -> pd.DataFrame:
    """Calculate 1ClickApp incentives and persist to one_click_calculated_results table."""
    df = calculate_1click_app_incentives(month_name, slabs=slabs, conn=conn)
    if not df.empty:
        save_1click_app_results_to_db(df, month_name, conn=conn)
    return df


def build_1click_app_excel_bytes(display_df: pd.DataFrame, sheet_name: str = "1ClickApp") -> bytes:
    """Build downloadable Excel workbook with red header and autofilter for 1ClickApp."""
    from io import BytesIO
    from openpyxl.styles import PatternFill, Font, Alignment

    clean_sheet = str(sheet_name)[:31]
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        display_df.to_excel(writer, sheet_name=clean_sheet, index=False)
        ws = writer.book[clean_sheet]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        header_fill = PatternFill(start_color="B20000", end_color="B20000", fill_type="solid")
        header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        header_align = Alignment(horizontal="center", vertical="center", wrap_text=False)

        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_align

        for column_cells in ws.columns:
            col_letter = column_cells[0].column_letter
            max_len = max(len(str(c.value or "")) for c in column_cells)
            ws.column_dimensions[col_letter].width = min(40, max(12, max_len + 3))

    buffer.seek(0)
    return buffer.getvalue()

