"""
1_Click Incentive Calculator - Designations and Dynamic Incentive Slabs.

Defines the designation hierarchy, grouping, and configurable rate tiers for:
  - SM (Store Manager)
  - ASM (Asstt. Store Manager, Department Manager)
  - CSA/FM (Floor Manager, Head Cashier, Associates, etc.)
  - RM (Regional Manager)

Supports dynamic user input from Streamlit dashboard with persistence in MySQL.
"""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any, Literal

import mysql.connector
import numpy as np
import pandas as pd
import streamlit as st

try:
    from config import DB_CONFIG
except ImportError:
    DB_CONFIG = {
        "host": "localhost",
        "user": "root",
        "password": "",
        "database": "incentive_automation",
    }

# ==============================================================================
# DESIGNATION GROUP IDENTIFIERS
# ==============================================================================
GROUP_SM = "SM"
GROUP_ASM = "ASM"
GROUP_CSA_FM = "CSA/FM"
GROUP_RM = "RM"

DesignationGroup = Literal["SM", "ASM", "CSA/FM", "RM"]

# ==============================================================================
# DESIGNATION MAPPING
# Maps normalized HRIS designation strings to their incentive group.
# ==============================================================================
DESIGNATION_GROUP_MAP: dict[str, DesignationGroup] = {
    # Store Manager (SM)
    "STORE MANAGER": GROUP_SM,
    
    # Asstt. Store Manager & Department Manager (ASM)
    "ASSTT. STORE MANAGER": GROUP_ASM,
    "ASST. STORE MANAGER": GROUP_ASM,
    "ASSTT STORE MANAGER": GROUP_ASM,
    "ASST STORE MANAGER": GROUP_ASM,
    "ASSISTANT STORE MANAGER": GROUP_ASM,
    "DEPARTMENT MANAGER": GROUP_ASM,

    # CSA / FM Group
    "FLOOR MANAGER": GROUP_CSA_FM,
    "HEAD CASHIER": GROUP_CSA_FM,
    "FMCG-PURCHASER": GROUP_CSA_FM,
    "FMCG - PURCHASER": GROUP_CSA_FM,
    "FMCG PURCHASER": GROUP_CSA_FM,
    "VM-STORE": GROUP_CSA_FM,
    "VM - STORE": GROUP_CSA_FM,
    "VM STORE": GROUP_CSA_FM,
    "ASSOCIATE": GROUP_CSA_FM,
    "TRAINEE": GROUP_CSA_FM,
    "ASSOCIATE BILLING": GROUP_CSA_FM,
    "RETAIL TRAINEE ASSOCIATE": GROUP_CSA_FM,
    "ASSOCIATE ALTERATION": GROUP_CSA_FM,
    "ASSOCIATE UTILITY": GROUP_CSA_FM,
    "SR. ASSOCIATE": GROUP_CSA_FM,
    "SR ASSOCIATE": GROUP_CSA_FM,
    "SENIOR ASSOCIATE": GROUP_CSA_FM,
    "PRO": GROUP_CSA_FM,
    "ASSTT. STORE MANAGER-FMCG": GROUP_CSA_FM,
    "ASST. STORE MANAGER-FMCG": GROUP_CSA_FM,
    "ASSTT STORE MANAGER-FMCG": GROUP_CSA_FM,
    "ASST STORE MANAGER-FMCG": GROUP_CSA_FM,
    "ASSISTANT STORE MANAGER-FMCG": GROUP_CSA_FM,
    "MANAGEMENT TRAINEE": GROUP_CSA_FM,
    "ASSOCIATE SLP": GROUP_CSA_FM,
}

# ==============================================================================
# DEFAULT SLABS CONFIGURATION (Displayed without Min % / Max % columns)
# ==============================================================================
DEFAULT_STORE_SLABS: list[dict[str, Any]] = [
    {
        "Achievement Slab": "Above 74.4%",
        "CSA /FM": 40.0,
        "SM": 8.0,
        "ASM": 4.8,
    },
]

DEFAULT_RM_SLABS: list[dict[str, Any]] = [
    {
        "Achievement Slab": "74.5% - 99.9%",
        "Incentive": 2.0,
    },
    {
        "Achievement Slab": "100% - 150%",
        "Incentive": 4.0,
    },
    {
        "Achievement Slab": ">150% of target (Exceed Target)",
        "Incentive": 7.0,
    },
]

SLABS_CONFIG_TABLE = "one_click_slabs_config"


def _ensure_slabs_table(cur) -> None:
    cur.execute(
        f"""
        CREATE TABLE IF NOT EXISTS `{SLABS_CONFIG_TABLE}` (
            config_key VARCHAR(100) NOT NULL PRIMARY KEY,
            config_json LONGTEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
        """
    )


def save_slabs_config(
    store_slabs: list[dict[str, Any]],
    rm_slabs: list[dict[str, Any]],
    conn=None,
) -> bool:
    """Save user-configured slabs to MySQL database (stripping temporary UI fields like '', '#', 'Select')."""
    own_conn = False
    if conn is None:
        try:
            conn = mysql.connector.connect(**DB_CONFIG)
            own_conn = True
        except Exception:
            return False

    clean_store = [{k: v for k, v in r.items() if k not in ("", "#", "Select")} for r in store_slabs]
    clean_rm = [{k: v for k, v in r.items() if k not in ("", "#", "Select")} for r in rm_slabs]

    try:
        cur = conn.cursor()
        _ensure_slabs_table(cur)
        payload = json.dumps({"store_slabs": clean_store, "rm_slabs": clean_rm})
        cur.execute(
            f"""
            INSERT INTO `{SLABS_CONFIG_TABLE}` (config_key, config_json)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE config_json = VALUES(config_json)
            """,
            ("active_slabs", payload),
        )
        conn.commit()
        return True
    except Exception:
        if conn:
            conn.rollback()
        return False
    finally:
        if own_conn and conn:
            conn.close()


def load_slabs_config(conn=None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load user-configured slabs from MySQL or return defaults if not found."""
    own_conn = False
    if conn is None:
        try:
            conn = mysql.connector.connect(**DB_CONFIG)
            own_conn = True
        except Exception:
            return [dict(x) for x in DEFAULT_STORE_SLABS], [dict(x) for x in DEFAULT_RM_SLABS]

    try:
        cur = conn.cursor()
        _ensure_slabs_table(cur)
        cur.execute(
            f"SELECT config_json FROM `{SLABS_CONFIG_TABLE}` WHERE config_key = %s",
            ("active_slabs",),
        )
        row = cur.fetchone()
        if row and row[0]:
            data = json.loads(row[0])
            raw_store = data.get("store_slabs", [])
            raw_rm = data.get("rm_slabs", [])
            if raw_store and isinstance(raw_store, list):
                clean_store = []
                for s in raw_store:
                    clean_store.append({
                        "Achievement Slab": s.get("Achievement Slab", s.get("Slab Name", "Slab")),
                        "CSA /FM": float(s.get("CSA /FM", s.get("CSA/FM", 0.0))),
                        "SM": float(s.get("SM", 0.0)),
                        "ASM": float(s.get("ASM", 0.0)),
                    })
                clean_rm = []
                for r in raw_rm:
                    clean_rm.append({
                        "Achievement Slab": r.get("Achievement Slab", r.get("Slab Name", "Slab")),
                        "Incentive": float(r.get("Incentive", r.get("rate", 0.0))),
                    })
                return clean_store, clean_rm
    except Exception:
        pass
    finally:
        if own_conn and conn:
            conn.close()

    return [dict(x) for x in DEFAULT_STORE_SLABS], [dict(x) for x in DEFAULT_RM_SLABS]


def reset_slabs_config(conn=None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Reset configuration to default slabs."""
    store_slabs = [dict(x) for x in DEFAULT_STORE_SLABS]
    rm_slabs = [dict(x) for x in DEFAULT_RM_SLABS]
    save_slabs_config(store_slabs, rm_slabs, conn=conn)
    return store_slabs, rm_slabs


def normalize_designation(designation: str | None) -> str:
    """Normalize designation text for standard matching."""
    if not designation:
        return ""
    text = str(designation).strip().upper()
    text = re.sub(r"\s+", " ", text)
    return text


def get_designation_group(designation: str | None) -> DesignationGroup | None:
    """
    Resolve a given designation string to its incentive group:
    'SM', 'ASM', 'CSA/FM', or None if not eligible.
    """
    norm = normalize_designation(designation)
    if norm in DESIGNATION_GROUP_MAP:
        return DESIGNATION_GROUP_MAP[norm]
    for key, group in DESIGNATION_GROUP_MAP.items():
        if norm == key or norm.replace("-", " ") == key.replace("-", " "):
            return group
    return None


def parse_slab_range(name: str) -> tuple[float, float]:
    """
    Extract minimum and maximum percentages directly from slab names
    such as 'Below 50%', '50% - 75%', 'Above 75%', '50% - 99.9%', '>150% of target', 'Above 74.4%'.
    """
    text = str(name).strip().lower()

    m_below = re.search(r"(?:below|<=|<)\s*([\d\.]+)", text)
    if m_below:
        return 0.0, float(m_below.group(1))

    m_above = re.search(r"(?:above|>=|>)\s*([\d\.]+)|\b([\d\.]+)\s*(?:%|\s)*(?:\+|and\s+above)", text)
    if m_above:
        val = m_above.group(1) or m_above.group(2)
        return float(val), 999999.0

    m_range = re.search(r"([\d\.]+)\s*(?:%|\s)*(?:-|to)\s*([\d\.]+)", text)
    if m_range:
        min_v = float(m_range.group(1))
        max_v = float(m_range.group(2))
        return min_v, max_v

    m_single = re.search(r"^\s*([\d\.]+)\s*%\s*$", text)
    if m_single:
        return float(m_single.group(1)), 999999.0

    return 0.0, 999999.0


def _find_matching_slab(achievement_pct: float | Decimal, slabs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Match achievement percentage to a slab row parsed from its Achievement Slab name."""
    if not slabs:
        return None
    try:
        ach = float(achievement_pct)
    except (ValueError, TypeError):
        return None

    parsed = []
    for s in slabs:
        title = s.get("Achievement Slab", s.get("Slab Name", ""))
        min_p, max_p = parse_slab_range(title)
        is_below = bool(re.search(r"(?:below|<=|<)\s*[\d\.]+", str(title).lower()))
        is_above = bool(re.search(r"(?:above|>=|>)\s*[\d\.]+|\b[\d\.]+\s*(?:%|\s)*(?:\+|and\s+above)", str(title).lower()))
        parsed.append((min_p, max_p, is_below, is_above, s))

    # Sort by minimum percentage ascending
    sorted_parsed = sorted(parsed, key=lambda x: x[0])

    for min_p, max_p, is_below, is_above, s in sorted_parsed:
        if is_below:
            if ach < max_p or abs(ach - max_p) < 0.001:
                return s
        elif is_above:
            if ach >= min_p or abs(ach - min_p) < 0.001:
                return s
        else:
            # Range slab: min_p <= ach <= max_p
            if (min_p <= ach <= max_p) or abs(ach - min_p) < 0.001 or abs(ach - max_p) < 0.001:
                return s

    return None


def get_store_qualification_threshold(store_slabs: list[dict[str, Any]] | None = None) -> float:
    """
    Extract the minimum achievement % required to qualify for store employee incentive
    from the store slabs entered directly through the dashboard.
    Any store with achievement % < this threshold receives no incentive.
    """
    if store_slabs is None:
        store_slabs, _ = load_slabs_config()
    if not store_slabs:
        store_slabs = DEFAULT_STORE_SLABS

    qualifying_min_pcts = []
    all_min_pcts = []

    for s in store_slabs:
        title = s.get("Achievement Slab", s.get("Slab Name", ""))
        min_p, _ = parse_slab_range(title)
        all_min_pcts.append(min_p)

        # Check if this slab gives incentive (rate > 0 for at least one role)
        rates = []
        for k in ("CSA /FM", "CSA/FM", "SM", "ASM"):
            if k in s:
                try:
                    rates.append(float(s[k]))
                except (ValueError, TypeError):
                    pass
        if not rates:
            for k, v in s.items():
                if k not in ("Achievement Slab", "Slab Name", "", "#", "Select"):
                    try:
                        rates.append(float(v))
                    except (ValueError, TypeError):
                        pass

        if any(r > 0.0 for r in rates):
            qualifying_min_pcts.append(min_p)

    if qualifying_min_pcts:
        return min(qualifying_min_pcts)
    if all_min_pcts:
        return min(all_min_pcts)
    return 74.4


def get_rm_qualification_threshold(rm_slabs: list[dict[str, Any]] | None = None) -> float:
    """
    Extract the minimum regional achievement % required for RM to qualify from rm_slabs.
    """
    if rm_slabs is None:
        _, rm_slabs = load_slabs_config()
    if not rm_slabs:
        rm_slabs = DEFAULT_RM_SLABS

    qualifying_min_pcts = []
    for s in rm_slabs:
        title = s.get("Achievement Slab", s.get("Slab Name", ""))
        min_p, _ = parse_slab_range(title)
        rate = 0.0
        for k in ("Incentive", "Incentive (₹)", "rate"):
            if k in s:
                try:
                    rate = float(s[k])
                    break
                except (ValueError, TypeError):
                    pass
        if rate > 0.0:
            qualifying_min_pcts.append(min_p)

    if qualifying_min_pcts:
        return min(qualifying_min_pcts)
    return 74.5


def get_store_order_rate(
    group: DesignationGroup | str,
    achievement_pct: float | Decimal,
    store_slabs: list[dict[str, Any]] | None = None,
) -> Decimal:
    """
    Return Rs per order for store leadership and staff (SM, ASM, CSA/FM)
    based on Store Achievement Percentage using dynamic slabs.
    If the store does not achieve the qualification threshold, returns Decimal("0.0").
    """
    if store_slabs is None:
        store_slabs, _ = load_slabs_config()
    slabs = store_slabs if store_slabs else DEFAULT_STORE_SLABS
    slab = _find_matching_slab(achievement_pct, slabs)
    if not slab:
        return Decimal("0.0")

    key = str(group).strip()
    if key in slab:
        val = slab[key]
    elif key == GROUP_CSA_FM and "CSA /FM" in slab:
        val = slab["CSA /FM"]
    elif key == GROUP_CSA_FM and "CSA/FM" in slab:
        val = slab["CSA/FM"]
    else:
        val = slab.get(key, 0.0)

    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0.0")


def get_rm_order_rate(
    achievement_pct: float | Decimal,
    rm_slabs: list[dict[str, Any]] | None = None,
) -> Decimal:
    """
    Return Rs per order for Regional Manager (RM)
    based on Region Achievement Percentage using dynamic slabs.
    If regional achievement does not qualify, returns Decimal("0.0").
    """
    if rm_slabs is None:
        _, rm_slabs = load_slabs_config()
    slabs = rm_slabs if rm_slabs else DEFAULT_RM_SLABS
    slab = _find_matching_slab(achievement_pct, slabs)
    if not slab:
        return Decimal("0.0")

    val = slab.get("Incentive", slab.get("Incentive (₹)", slab.get("rate", 0.0)))
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0.0")


def get_participation_multiplier(participation_pct: float | Decimal) -> Decimal:
    """
    Return participation multiplier based on Monthly Average Store Participation %:
      - < 20%: 0% of Eligible Incentive (0.00 multiplier)
      - 20% to 30%: 50% of Eligible Incentive (0.50 multiplier)
      - >30% to <= 50%: 100% of Eligible Incentive (1.00 multiplier)
      - >50%: 105% of Eligible Incentive (1.05 multiplier)
    """
    try:
        pct = float(participation_pct)
    except (ValueError, TypeError):
        return Decimal("0.00")

    if pct < 20.0:
        return Decimal("0.00")
    elif pct <= 30.0:
        return Decimal("0.50")
    elif pct <= 50.0:
        return Decimal("1.00")
    else:
        return Decimal("1.05")


# ==============================================================================
# 1-CLICK PIPELINE: EMPLOYEE FILTERING, ROLE OVERWRITE & TARGET LOOKUP
# ==============================================================================
STATUS_PROCEED = "PROCEED"
STATUS_REJECTED = "REJECTED"
STATUS_NEGLECTED = "NEGLECTED"


def clean_employee_code(value: Any) -> str | None:
    """Normalize employee code into a clean string (stripping whitespace, trailing .0)."""
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null", "-", "--", "n/a"}:
        return None
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    return text.strip()


def normalize_store_name(name: Any) -> str:
    """Normalize store name for reliable lookup."""
    if name is None or pd.isna(name):
        return ""
    text = str(name).strip().upper()
    text = re.sub(r"^\d+\s*[-_]?\s*(?:VMART|UL|LIMEROAD)?\s*[-_]?\s*", "", text)
    text = text.replace("_", " ").replace("-", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_store_key(name: Any) -> str:
    """Normalize store name into an alphanumeric uppercase token for robust matching."""
    if name is None or pd.isna(name):
        return ""
    text = str(name).strip().upper()
    text = re.sub(r"^\d+\s*[-_]?\s*(?:VMART|UL|LIMEROAD)?\s*[-_]?\s*", "", text)
    text = re.sub(r"[^A-Z0-9]", "", text)
    return text


def is_active_status(status: Any) -> bool:
    """Check if employee status is 'ACTIVE' or 'ON NOTICE PERIOD'."""
    if status is None or pd.isna(status):
        return False
    norm = str(status).strip().upper()
    return (
        norm in {"ACTIVE", "ON NOTICE PERIOD", "NOTICE PERIOD", "NOTICE"}
        or norm.startswith("ACTIVE")
        or "NOTICE" in norm
    )


def is_soh_inventory(value: Any) -> bool:
    """
    Check if inventory value represents a valid Stock on Hand (SOH) record:
      - Values that are blank ('', ' ', None, NaN) or '0', '0.0' are neglected (False).
      - Any other inventory value (e.g. 1, 2, 4, etc.) is valid SOH (True).
    """
    if value is None or pd.isna(value):
        return False
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        return False
    try:
        val = float(text)
        return val != 0.0
    except (ValueError, TypeError):
        return text != "0"


def parse_inventory_num(value: Any) -> float:
    """
    Parse numeric inventory value:
      - Returns 0.0 if blank, '0', or non-numeric.
      - Returns float value if valid SOH.
    """
    if not is_soh_inventory(value):
        return 0.0
    try:
        val = float(value)
        return val if val != 0.0 else 0.0
    except (ValueError, TypeError):
        return 0.0



def _get_col_idx(cols: dict[str, int], *aliases: str) -> int | None:
    """Retrieve index of first matching column alias from dictionary of lower-case column names."""
    for a in aliases:
        if a in cols:
            return cols[a]
    return None


def find_store_master_match(raw_st: Any, sm_store_map: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Robustly match an HRIS or raw store string to Store Master record."""
    if not raw_st or not sm_store_map:
        return None
    raw_st = str(raw_st).strip()
    clean = clean_store_key(raw_st)
    if raw_st.upper() in sm_store_map:
        return sm_store_map[raw_st.upper()]
    if clean in sm_store_map:
        return sm_store_map[clean]
    norm = normalize_store_name(raw_st)
    if norm in sm_store_map:
        return sm_store_map[norm]
    # Check substring containment for multi-word or city names
    if clean and len(clean) >= 4:
        for k, v in sm_store_map.items():
            if len(k) >= 4 and (clean in k or k in clean):
                return v
    return None


def build_store_master_lookups(store_master_df: pd.DataFrame) -> tuple[
    dict[str, dict[str, Any]],  # sm_lookup: emp_code -> store info
    dict[str, dict[str, Any]],  # asm_lookup: emp_code -> store info
    dict[str, dict[str, Any]],  # rm_lookup: emp_code -> region & stores info
    dict[str, dict[str, Any]],  # sm_store_map: store lookup by clean, norm, upper, sitecode
]:
    """
    Extract SM, ASM, and RM employee code assignments and store master mappings.
    """
    sm_lookup: dict[str, dict[str, Any]] = {}
    asm_lookup: dict[str, dict[str, Any]] = {}
    rm_lookup: dict[str, dict[str, Any]] = {}
    sm_store_map: dict[str, dict[str, Any]] = {}

    if store_master_df is None or store_master_df.empty:
        return sm_lookup, asm_lookup, rm_lookup, sm_store_map

    cols = {str(c).strip().lower(): c for c in store_master_df.columns}

    c_site = cols.get("site_code") or cols.get("sitecode") or cols.get("store_id")
    c_store = cols.get("store_name") or cols.get("store") or cols.get("name")
    c_region = cols.get("region") or cols.get("region_name")
    c_zone = cols.get("zone") or cols.get("zone_name")

    c_sm_code = cols.get("sm_code") or cols.get("smcode") or cols.get("sm_id")
    c_sm_name = cols.get("sm_name") or cols.get("smname") or cols.get("sm")

    c_asm_code = cols.get("asm_code") or cols.get("asmcode") or cols.get("asm_id")
    c_asm_name = cols.get("asm_name") or cols.get("asmname") or cols.get("asm")

    c_rm_code = cols.get("rm_code") or cols.get("rmcode") or cols.get("rm_id") or cols.get("rm  code")
    c_rm_name = cols.get("rm_name") or cols.get("rmname") or cols.get("rm") or cols.get("rm ")

    for _, row in store_master_df.iterrows():
        store_name = str(row[c_store]).strip() if c_store and pd.notna(row[c_store]) else ""
        site_code = str(row[c_site]).strip() if c_site and pd.notna(row[c_site]) else ""
        region = str(row[c_region]).strip() if c_region and pd.notna(row[c_region]) else ""
        zone = str(row[c_zone]).strip() if c_zone and pd.notna(row[c_zone]) else ""

        store_info = {
            "store_name": store_name,
            "site_code": site_code,
            "region": region,
            "zone": zone,
        }
        if store_name:
            sm_store_map[store_name.upper()] = store_info
            sm_store_map[clean_store_key(store_name)] = store_info
            sm_store_map[normalize_store_name(store_name)] = store_info
        if site_code:
            sm_store_map[site_code.upper()] = store_info

        # SM assignment
        if c_sm_code and pd.notna(row[c_sm_code]):
            sm_code = clean_employee_code(row[c_sm_code])
            sm_name = str(row[c_sm_name]).strip() if c_sm_name and pd.notna(row[c_sm_name]) else None
            if sm_code:
                sm_lookup[sm_code] = {
                    "role": GROUP_SM,
                    "designation": "Store Manager",
                    "employee_name": sm_name,
                    "store_name": store_name,
                    "site_code": site_code,
                    "region": region,
                    "zone": zone,
                }

        # ASM assignment
        if c_asm_code and pd.notna(row[c_asm_code]):
            asm_code = clean_employee_code(row[c_asm_code])
            asm_name = str(row[c_asm_name]).strip() if c_asm_name and pd.notna(row[c_asm_name]) else None
            if asm_code:
                asm_lookup[asm_code] = {
                    "role": GROUP_ASM,
                    "designation": "Asstt. Store Manager",
                    "employee_name": asm_name,
                    "store_name": store_name,
                    "site_code": site_code,
                    "region": region,
                    "zone": zone,
                }

        # RM assignment (RM can cover multiple stores across a region)
        if c_rm_code and pd.notna(row[c_rm_code]):
            rm_code = clean_employee_code(row[c_rm_code])
            rm_name = str(row[c_rm_name]).strip() if c_rm_name and pd.notna(row[c_rm_name]) else None
            if rm_code:
                if rm_code not in rm_lookup:
                    rm_lookup[rm_code] = {
                        "role": GROUP_RM,
                        "designation": "Regional Manager",
                        "employee_name": rm_name,
                        "store_name": store_name,  # From store master file
                        "site_code": site_code,
                        "region": region,
                        "zone": zone,
                        "stores": [],
                    }
                if store_name and store_name not in rm_lookup[rm_code]["stores"]:
                    rm_lookup[rm_code]["stores"].append(store_name)

    return sm_lookup, asm_lookup, rm_lookup, sm_store_map


def build_store_target_lookup(target_df: pd.DataFrame) -> tuple[
    dict[str, Decimal],  # store_targets: normalized store name -> target
    dict[str, Decimal],  # region_targets: normalized region -> sum of store targets
]:
    """
    Extract monthly store targets from the target file under the monthly_target column.
    """
    store_targets: dict[str, Decimal] = {}
    region_targets: dict[str, Decimal] = {}

    if target_df is None or target_df.empty:
        return store_targets, region_targets

    cols = {str(c).strip().lower(): c for c in target_df.columns}

    c_target = (
        cols.get("monthly_target")
        or cols.get("month_target")
        or cols.get("target")
        or cols.get("store_target")
    )
    c_store = cols.get("store") or cols.get("store_name") or cols.get("name")
    c_site = cols.get("site_name") or cols.get("sitename") or cols.get("site_code")
    c_region = cols.get("region") or cols.get("region_name")

    for _, row in target_df.iterrows():
        raw_val = row[c_target] if c_target and pd.notna(row[c_target]) else 0.0
        try:
            target_val = Decimal(str(raw_val)).quantize(Decimal("0.01"))
        except Exception:
            target_val = Decimal("0.00")

        # By store name
        if c_store and pd.notna(row[c_store]):
            raw_store = str(row[c_store]).strip()
            norm_st = normalize_store_name(raw_store)
            clean_st = clean_store_key(raw_store)
            exact_st = raw_store.upper()
            if exact_st:
                store_targets[exact_st] = target_val
            if norm_st and norm_st not in store_targets:
                store_targets[norm_st] = target_val
            if clean_st and clean_st not in store_targets:
                store_targets[clean_st] = target_val

        # By site_name (fallback)
        if c_site and pd.notna(row[c_site]):
            raw_site = str(row[c_site]).strip()
            norm_site = normalize_store_name(raw_site)
            clean_site = clean_store_key(raw_site)
            exact_site = raw_site.upper()
            if exact_site and exact_site not in store_targets:
                store_targets[exact_site] = target_val
            if norm_site and norm_site not in store_targets:
                store_targets[norm_site] = target_val
            if clean_site and clean_site not in store_targets:
                store_targets[clean_site] = target_val

        # Region total target
        if c_region and pd.notna(row[c_region]):
            reg = str(row[c_region]).strip().upper()
            clean_reg = re.sub(r"[\s\-_]+", "", reg)
            if reg:
                region_targets[reg] = region_targets.get(reg, Decimal("0.00")) + target_val
            if clean_reg and clean_reg != reg:
                region_targets[clean_reg] = region_targets.get(clean_reg, Decimal("0.00")) + target_val

    return store_targets, region_targets


def build_store_target_info_lookup(target_df: pd.DataFrame) -> dict[str, dict[str, str]]:
    """
    Extract store metadata (region, zone, site_name, store) from target DataFrame.
    """
    info_map: dict[str, dict[str, str]] = {}
    if target_df is None or target_df.empty:
        return info_map

    cols = {str(c).strip().lower(): c for c in target_df.columns}
    c_store = cols.get("store") or cols.get("store_name") or cols.get("name")
    c_site = cols.get("site_name") or cols.get("sitename") or cols.get("site_code")
    c_region = cols.get("region") or cols.get("region_name")
    c_zone = cols.get("zone") or cols.get("zone_name")

    for _, row in target_df.iterrows():
        reg = str(row[c_region]).strip() if c_region and pd.notna(row[c_region]) else ""
        zone = str(row[c_zone]).strip() if c_zone and pd.notna(row[c_zone]) else ""
        st_val = str(row[c_store]).strip() if c_store and pd.notna(row[c_store]) else ""
        site_val = str(row[c_site]).strip() if c_site and pd.notna(row[c_site]) else ""

        meta = {"region": reg, "zone": zone, "site_name": site_val, "store": st_val}

        for raw in [st_val, site_val]:
            if raw:
                info_map[raw.upper()] = meta
                norm = normalize_store_name(raw)
                clean = clean_store_key(raw)
                if norm and norm not in info_map:
                    info_map[norm] = meta
                if clean and clean not in info_map:
                    info_map[clean] = meta
    return info_map


def filter_and_prepare_employees(
    hris_df: pd.DataFrame,
    store_master_df: pd.DataFrame,
    target_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Execute 1-Click Initial Conditions:
      1. Check HRIS for employee status:
         - If ACTIVE: proceed.
         - Otherwise: reject (REJECTED).
      2. Take employee code, designation, and store name.
      3. Designation check & Store Master matching:
         - If employee code is in Store Master as SM, ASM, or RM:
           overwrite designation as in Store Master.
         - Else if designation in HRIS falls under CSA/FM:
           continue as CSA/FM.
         - If any other active employee remains after checking Store Master:
           neglect (NEGLECTED).
      4. Check store target from Monthly Store Target file under monthly_target column:
         - Attach store target for store-level roles (CSA/FM, SM, ASM).
         - Attach regional target for RM.
    """
    if hris_df is None or hris_df.empty:
        return pd.DataFrame()

    sm_lookup, asm_lookup, rm_lookup, sm_store_map = build_store_master_lookups(store_master_df)
    store_targets, region_targets = build_store_target_lookup(target_df)
    target_info_map = build_store_target_info_lookup(target_df)

    cols = {str(c).strip().lower(): idx for idx, c in enumerate(hris_df.columns)}
    idx_emp_code = _get_col_idx(cols, "employee_code", "emp_code", "employeecode", "emp_id", "code")
    idx_status = _get_col_idx(cols, "employment_status", "status", "emp_status")
    idx_name = _get_col_idx(cols, "employee_name", "emp_name", "name")
    idx_desig = _get_col_idx(cols, "designation_name", "designation", "role")
    idx_store = _get_col_idx(cols, "store", "store_name", "location")
    idx_region = _get_col_idx(cols, "region")
    idx_zone = _get_col_idx(cols, "zone")
    idx_doj = _get_col_idx(cols, "joining_date", "doj", "date_of_joining")
    idx_dol = _get_col_idx(cols, "date_of_leaving", "dol", "leaving_date")

    results: list[dict[str, Any]] = []

    for row in hris_df.itertuples(index=False, name=None):
        raw_code = row[idx_emp_code] if idx_emp_code is not None else None
        emp_code = clean_employee_code(raw_code)
        raw_status = row[idx_status] if idx_status is not None and pd.notna(row[idx_status]) else ""
        emp_name = str(row[idx_name]).strip() if idx_name is not None and pd.notna(row[idx_name]) else None
        hris_desig = str(row[idx_desig]).strip() if idx_desig is not None and pd.notna(row[idx_desig]) else ""
        hris_store = str(row[idx_store]).strip() if idx_store is not None and pd.notna(row[idx_store]) else ""
        row_region = str(row[idx_region]).strip() if idx_region is not None and pd.notna(row[idx_region]) else None
        row_zone = str(row[idx_zone]).strip() if idx_zone is not None and pd.notna(row[idx_zone]) else None
        row_doj = str(row[idx_doj]).strip() if idx_doj is not None and pd.notna(row[idx_doj]) else ""
        row_dol = str(row[idx_dol]).strip() if idx_dol is not None and pd.notna(row[idx_dol]) else ""

        # Condition 1: Check employee status in HRIS (only take status other than exited)
        if not is_active_status(raw_status):
            continue

        # Active Employee: Check Store Master overwrite & Designation Group
        final_designation = hris_desig
        designation_group: DesignationGroup | None = None
        assigned_store = hris_store
        assigned_region = row_region or ""
        assigned_zone = row_zone or ""
        mapped_sc: str | None = None
        mapped_sm_name: str | None = None
        status = STATUS_PROCEED
        reason = ""

        # Priority 1: Check if employee code is in Store Master as SM
        if emp_code and emp_code in sm_lookup:
            sm_info = sm_lookup[emp_code]
            final_designation = sm_info.get("designation", "Store Manager")
            designation_group = GROUP_SM
            assigned_store = sm_info.get("store_name") or hris_store
            assigned_region = sm_info.get("region") or ""
            assigned_zone = sm_info.get("zone") or row_zone or ""
            mapped_sc = sm_info.get("site_code")
            mapped_sm_name = sm_info.get("store_name")
            status = STATUS_PROCEED
            reason = "Active in HRIS; matched in Store Master as SM (overwrote designation)"

        # Priority 2: Check if employee code is in Store Master as ASM
        elif emp_code and emp_code in asm_lookup:
            asm_info = asm_lookup[emp_code]
            final_designation = asm_info.get("designation", "Asstt. Store Manager")
            designation_group = GROUP_ASM
            assigned_store = asm_info.get("store_name") or hris_store
            assigned_region = asm_info.get("region") or ""
            assigned_zone = asm_info.get("zone") or row_zone or ""
            mapped_sc = asm_info.get("site_code")
            mapped_sm_name = asm_info.get("store_name")
            status = STATUS_PROCEED
            reason = "Active in HRIS; matched in Store Master as ASM (overwrote designation)"

        # Priority 3: Check if employee code is in Store Master as RM
        elif emp_code and emp_code in rm_lookup:
            rm_info = rm_lookup[emp_code]
            final_designation = rm_info.get("designation", "Regional Manager")
            designation_group = GROUP_RM
            assigned_store = rm_info.get("store_name") or hris_store
            assigned_region = rm_info.get("region") or ""
            assigned_zone = rm_info.get("zone") or row_zone or ""
            mapped_sc = rm_info.get("site_code")
            mapped_sm_name = rm_info.get("store_name")
            status = STATUS_PROCEED
            reason = "Active in HRIS; matched in Store Master as RM (overwrote designation)"

        # Priority 4: Check if HRIS designation falls under CSA/FM
        else:
            csa_group = get_designation_group(hris_desig)
            if csa_group == GROUP_CSA_FM:
                final_designation = hris_desig
                designation_group = GROUP_CSA_FM
                assigned_store = hris_store  # TAKE store name from HRIS file store column!
                sm_match = find_store_master_match(hris_store, sm_store_map)
                tgt_info = (
                    target_info_map.get(str(hris_store).strip().upper())
                    or target_info_map.get(normalize_store_name(hris_store))
                    or target_info_map.get(clean_store_key(hris_store))
                    or {}
                )
                sm_reg = sm_match.get("region") if sm_match else None
                tgt_reg = tgt_info.get("region") if tgt_info else None
                assigned_region = sm_reg or tgt_reg or (row_region or "")

                sm_zone = sm_match.get("zone") if sm_match else None
                tgt_zone = tgt_info.get("zone") if tgt_info else None
                assigned_zone = sm_zone or tgt_zone or (row_zone or "")

                mapped_sc = sm_match.get("site_code") if sm_match else None
                mapped_sm_name = sm_match.get("store_name") if sm_match else None
                status = STATUS_PROCEED
                reason = "Active in HRIS; eligible CSA/FM designation"
            else:
                # Active employee remaining after checking store master -> NEGLECT
                final_designation = hris_desig
                designation_group = None
                assigned_store = hris_store
                assigned_region = ""
                assigned_zone = row_zone or ""
                mapped_sc = None
                mapped_sm_name = None
                status = STATUS_NEGLECTED
                reason = f"Designation '{hris_desig}' is not CSA/FM and not in Store Master as SM/ASM/RM"

        assigned_site_name = ""
        tgt_info = (
            target_info_map.get(str(assigned_store).strip().upper())
            or target_info_map.get(normalize_store_name(assigned_store))
            or target_info_map.get(clean_store_key(assigned_store))
            or (target_info_map.get(str(mapped_sm_name).strip().upper()) if mapped_sm_name else None)
            or (target_info_map.get(clean_store_key(mapped_sm_name)) if mapped_sm_name else None)
            or (target_info_map.get(str(mapped_sc).strip().upper()) if mapped_sc else None)
            or {}
        )
        if tgt_info.get("site_name"):
            assigned_site_name = str(tgt_info["site_name"]).strip()
        elif "VMART" in str(assigned_store).upper():
            assigned_site_name = str(assigned_store).strip()

        if status == STATUS_PROCEED and not assigned_region and assigned_store:
            if tgt_info.get("region"):
                assigned_region = tgt_info["region"]
            if not assigned_zone and tgt_info.get("zone"):
                assigned_zone = tgt_info["zone"]

        # Condition 4: Lookup Store Target under monthly_target column
        monthly_target = Decimal("0.00")
        if designation_group == GROUP_RM:
            reg_key = str(assigned_region).strip().upper() if assigned_region else ""
            clean_reg_key = re.sub(r"[\s\-_]+", "", reg_key)
            direct_rt = region_targets.get(reg_key) or region_targets.get(clean_reg_key)
            if direct_rt:
                monthly_target = direct_rt
            else:
                sub_regs = [s.strip() for s in re.split(r"[/,&]", reg_key) if s.strip()]
                tot_sub_tgt = Decimal("0.00")
                for s in sub_regs:
                    c_s = re.sub(r"[\s\-_]+", "", s.upper())
                    tot_sub_tgt += region_targets.get(s.upper()) or region_targets.get(c_s, Decimal("0.00"))
                monthly_target = tot_sub_tgt
        else:
            st_exact = str(assigned_store).strip().upper()
            st_norm = normalize_store_name(assigned_store)
            st_clean = clean_store_key(assigned_store)
            sm_clean = clean_store_key(mapped_sm_name) if mapped_sm_name else ""
            target_candidates = [st_exact, st_norm, st_clean]
            if assigned_site_name:
                target_candidates.insert(0, assigned_site_name.upper())
                target_candidates.append(clean_store_key(assigned_site_name))
            if sm_clean:
                target_candidates.append(sm_clean)
            if mapped_sm_name:
                target_candidates.append(str(mapped_sm_name).upper())
            if mapped_sc:
                target_candidates.append(str(mapped_sc).upper())

            for cand in target_candidates:
                if cand in store_targets:
                    monthly_target = store_targets[cand]
                    break

        results.append({
            "employee_code": emp_code,
            "employee_name": emp_name,
            "employment_status": raw_status,
            "hris_designation": hris_desig,
            "final_designation": final_designation,
            "designation_group": designation_group,
            "store_name": assigned_store,
            "site_name": assigned_site_name or assigned_store,
            "region": assigned_region,
            "zone": assigned_zone,
            "mapped_site_code": mapped_sc,
            "mapped_store_master_name": mapped_sm_name,
            "date_of_joining": row_doj,
            "date_of_leaving": row_dol,
            "monthly_target": monthly_target,
            "status": status,
            "status_reason": reason,
        })

    return pd.DataFrame(results)


def load_and_filter_employees_from_db(conn=None) -> pd.DataFrame:
    """Load data from 1-Click MySQL tables and execute initial employee filtering conditions."""
    own_conn = False
    if conn is None:
        conn = mysql.connector.connect(**DB_CONFIG)
        own_conn = True

    try:
        hris_df = pd.read_sql(
            "SELECT employee_code, employment_status, employee_name, designation_name, store, zone, joining_date FROM one_click_hris_ecom",
            conn,
        )
        store_master_df = pd.read_sql("SELECT * FROM one_click_store_master", conn)
        target_df = pd.read_sql("SELECT * FROM one_click_monthly_store_target", conn)
        return filter_and_prepare_employees(hris_df, store_master_df, target_df)
    finally:
        if own_conn and conn:
            conn.close()


def is_ne_region(region: Any) -> bool:
    """Check if region is NE 1 or NE 2 (Northeast regions)."""
    if not region or pd.isna(region):
        return False
    norm = re.sub(r"[\s\-_]+", "", str(region).strip().upper())
    return norm in {"NE1", "NE2", "NORTHEAST1", "NORTHEAST2"}


def process_omni_orders(
    omni_df: pd.DataFrame,
    gmv_min_threshold: float = 200.0,
    incentive_month: str | None = None,
    store_staff_roll: dict[str, int] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Apply Omni Orders incentive & delivery conditions:
      1. Neither OrderID nor SuborderID is constrained to be unique (every delivered product/item under an order is counted).
      2. Filter suborder_state == 'ORDER_DELIVERED' (Cancelled, Returned, RTO excluded).
      3. Filter payment_gateway != 'cod' / 'cash_on_delivery' and is_cod != 'true' (COD excluded).
      4. Fulfillment Check:
         - For HD orders (self_checkout != 'true'): warehouseid != store_code (must be cross-store).
         - For Self Checkout orders (self_checkout == 'true'): valid within store.
      5. For each OrderID, sum GMV of valid unique delivered suborders:
         - If total delivered GMV < 200: not eligible.
         - If total delivered GMV >= 200: eligible!
      6. Achievement % Eligibility (Net Sales in Sale Column):
         - All eligible delivered items/products (both HD and Self Checkout) without requiring orderId or suborderId to be unique.
      7. Incentive Payout Applicability:
         - Payout is applicable ONLY on HD (Home Delivery) orders net delivery across all regions.
         - Self Checkout orders do NOT receive payout (adjusted out).
      8. Store Staff Participation % (Weekly aggregated):
         - WK1 (days 1-7), WK2 (days 8-14), WK3 (days 15-21), WK4 (days 22+)
         - Store Participation % = Contributing Store Staff ÷ Total Staff on Roll in Store
         - Monthly Average Participation % = (WK1 + WK2 + WK3 + WK4) ÷ 4
         - Multipliers: 20-30% -> 50%, >30-50% -> 100%, >50% -> 105%, <20% -> 0%
      9. Aggregations:
         - By employee_code (HD orders, SC orders, GMV).
         - By store_name (Store HD orders, SC orders, Achievement orders, Payout orders, Weekly Participation).
         - By region (Region HD orders, SC orders, Achievement orders, Payout orders).
    """
    if omni_df is None or omni_df.empty:
        empty_sub = pd.DataFrame()
        empty_emp = pd.DataFrame(
            columns=["employee_code", "hd_delivered_orders", "hd_delivered_suborders", "hd_delivered_gmv", "sc_delivered_orders", "sc_delivered_gmv", "total_delivered_orders", "payout_orders", "store_name", "region"]
        )
        empty_store = pd.DataFrame(
            columns=["store_clean", "store_name", "region", "is_ne", "store_hd_orders", "store_sc_orders", "store_achievement_orders", "store_payout_orders", "store_delivered_gmv", "store_hd_gmv", "staff_on_roll", "monthly_avg_participation_pct", "participation_multiplier"]
        )
        empty_reg = pd.DataFrame(
            columns=["region", "is_ne", "region_hd_orders", "region_sc_orders", "region_achievement_orders", "region_payout_orders", "region_delivered_gmv"]
        )
        return empty_sub, empty_emp, empty_store, empty_reg

    cols = {str(c).strip().lower(): c for c in omni_df.columns}

    c_orderid = cols.get("orderid") or cols.get("order_id")
    c_suborderid = cols.get("suborderid") or cols.get("sub_order_id")
    c_unique_item = cols.get("unique_item_id") or cols.get("item_id") or cols.get("uniqueitemid")
    c_state = cols.get("suborder_state") or cols.get("state")
    c_gmv = cols.get("gmv") or cols.get("gross_merchandise_value")
    c_sp = cols.get("selling_price") or cols.get("sellingprice")
    c_pg = cols.get("payment_gateway") or cols.get("payment_mode")
    c_cod = cols.get("is_cod")
    c_wh = cols.get("warehouseid") or cols.get("warehouse_id")
    c_sitecode = cols.get("sitecode") or cols.get("site_code")
    c_sc = cols.get("store_code") or cols.get("storecode") or cols.get("sitecode")
    c_site_name = cols.get("site_name") or cols.get("sitename")
    c_store = cols.get("store") or cols.get("store_name") or cols.get("site_name")
    c_region = cols.get("region") or cols.get("region_name")
    c_self_checkout = (
        cols.get("self_checkout")
        or cols.get("selfcheckout")
        or cols.get("is_self_checkout")
        or cols.get("is_selfcheckout")
        or cols.get("self_check_out")
        or cols.get("self checkout")
    )
    c_emp = cols.get("employee_code") or cols.get("emp_code")
    c_inv = cols.get("inventory") or cols.get("inv")
    c_returned = cols.get("is_returned")
    c_cancel_reason = cols.get("cancel_reason")

    # Step 1: Clean and standardize basic columns
    df = omni_df.copy()
    df["_orderid"] = df[c_orderid].fillna("").astype(str).str.strip() if c_orderid else pd.Series("", index=df.index)
    if c_suborderid and c_suborderid in df.columns:
        sub_s = df[c_suborderid].fillna("").astype(str).str.strip()
        sub_s = sub_s.replace({"nan": "", "None": "", "null": "", "NaT": ""})
        df["_suborderid"] = np.where(sub_s != "", sub_s, df["_orderid"])
    else:
        df["_suborderid"] = df["_orderid"]
    if c_unique_item and c_unique_item in df.columns:
        df["_unique_item_id"] = df[c_unique_item].fillna("").astype(str).str.strip()
    else:
        df["_unique_item_id"] = ""
    df["_emp_code"] = df[c_emp].apply(clean_employee_code) if c_emp else None
    df["_state"] = df[c_state].astype(str).str.strip().str.upper() if c_state else ""
    df["_pg"] = df[c_pg].astype(str).str.strip().str.lower() if c_pg else ""
    df["_is_cod"] = df[c_cod].astype(str).str.strip().str.lower() if c_cod else "false"
    df["_wh"] = df[c_wh].astype(str).str.strip().str.upper() if c_wh else ""
    df["_sc"] = df[c_sc].astype(str).str.strip().str.upper() if c_sc else ""
    df["_sitecode"] = df[c_sitecode].astype(str).str.strip().str.upper() if c_sitecode else df["_sc"]
    df["_site_name"] = df[c_site_name].astype(str).str.strip() if c_site_name else ""
    df["_store"] = df[c_store].astype(str).str.strip() if c_store else ""
    df["_store_clean"] = df["_store"].apply(clean_store_key)
    df["_canonical_site"] = np.where(
        df["_site_name"] != "",
        df["_site_name"],
        np.where(df["_sitecode"] != "", df["_sitecode"], df["_store_clean"]),
    )
    df["_region"] = df[c_region].astype(str).str.strip() if c_region else ""
    if c_self_checkout and c_self_checkout in df.columns:
        sc_clean = df[c_self_checkout].fillna("").astype(str).str.strip().str.lower()
        df["_is_sc"] = sc_clean.isin(["true", "t", "1", "yes", "y"])
    else:
        df["_is_sc"] = False
    df["_inventory"] = df[c_inv] if c_inv else None
    df["_is_soh"] = df["_inventory"].apply(is_soh_inventory)
    df["_inv_num"] = df["_inventory"].apply(parse_inventory_num)
    ret_str = df[c_returned].fillna("").astype(str).str.strip().str.lower() if c_returned else pd.Series("", index=df.index)
    df["_is_returned"] = ret_str.isin(["t", "true", "1", "yes", "y"])
    cancel_str = df[c_cancel_reason].fillna("").astype(str).str.strip().str.lower() if c_cancel_reason else pd.Series("", index=df.index)
    df["_is_cancelled"] = ~cancel_str.isin(["", "nan", "none", "null", "nat", "-"])
    df["_cancel_reason"] = np.where(df["_is_cancelled"], cancel_str, "")

    # Order placement date resolution:
    # Use column 'order_commit_time' to confirm order placement date
    c_commit = (
        cols.get("order_commit_time")
        or cols.get("ordercommittime")
        or cols.get("commit_time")
        or cols.get("committime")
        or cols.get("order_commit_date")
    )
    if c_commit and c_commit in df.columns:
        df["_placement_date"] = pd.to_datetime(df[c_commit], errors="coerce")
    else:
        # Fallback if order_commit_time column is absent from uploaded schema
        placement_series = None
        for d_col in ["order_confirm_time", "invoicedate", "order_timestamp"]:
            if d_col in cols and cols[d_col] in df.columns:
                parsed = pd.to_datetime(df[cols[d_col]], errors="coerce")
                placement_series = parsed if placement_series is None else placement_series.fillna(parsed)
        df["_placement_date"] = placement_series if placement_series is not None else pd.Series(pd.NaT, index=df.index)

    # Week determination for store participation (WK1: 1-7, WK2: 8-14, WK3: 15-21, WK4: 22+)
    df["_day"] = df["_placement_date"].dt.day

    def _get_wk(day):
        if pd.isna(day):
            return "WK1"
        d = int(day)
        if d <= 7:
            return "WK1"
        if d <= 14:
            return "WK2"
        if d <= 21:
            return "WK3"
        return "WK4"

    df["_wk"] = df["_day"].apply(_get_wk)

    # Clean numeric GMV (falling back to selling_price if GMV is null/0)
    raw_gmv = pd.to_numeric(df[c_gmv], errors="coerce") if c_gmv else 0.0
    raw_sp = pd.to_numeric(df[c_sp], errors="coerce") if c_sp else 0.0
    df["_gmv"] = raw_gmv.fillna(raw_sp).fillna(0.0)

    # Strict Placement Month Enforcement:
    # Only count orders placed during the incentive month (1st to 30th/31st of the incentive month).
    # For all orders placed within this month window, their delivered, return, and cancellation status
    # is evaluated across the full lifecycle (including during the 15-day post-month return/maturation window).
    # Any order placed outside the target incentive month belongs to that other month's order count.
    if incentive_month and df["_placement_date"].notna().any():
        try:
            m_dt = pd.to_datetime(incentive_month)
            y = m_dt.year
            m = m_dt.month
            m_start = pd.Timestamp(year=y, month=m, day=1)
            if m == 12:
                m_end = pd.Timestamp(year=y + 1, month=1, day=1) - pd.Timedelta(seconds=1)
            else:
                m_end = pd.Timestamp(year=y, month=m + 1, day=1) - pd.Timedelta(seconds=1)

            in_month_mask = (df["_placement_date"] >= m_start) & (df["_placement_date"] <= m_end)
            df = df[in_month_mask].copy()
        except Exception:
            pass
    elif df["_placement_date"].notna().any():
        # If no incentive_month is explicitly specified, infer the primary month from the data
        try:
            primary_month = df["_placement_date"].dropna().dt.to_period("M").mode()[0]
            m_start = primary_month.to_timestamp()
            m_end = (primary_month + 1).to_timestamp() - pd.Timedelta(seconds=1)
            in_month_mask = (df["_placement_date"] >= m_start) & (df["_placement_date"] <= m_end)
            df = df[in_month_mask].copy()
        except Exception:
            pass

    # Step 2: Remove unique condition on both orderId and suborderId.
    # Every delivered item/product is counted without requiring unique orderId or suborderId.
    # Deduplicate only repeated identical records (e.g. from repeated file/DB imports) via unique_item_id or all columns.
    if "_unique_item_id" in df.columns and (df["_unique_item_id"] != "").any():
        df_unique = df.drop_duplicates(subset=["_unique_item_id"]).copy()
    else:
        df_unique = df.drop_duplicates().copy()

    # Step 3: Classify suborders:
    # Physical delivered store orders: Net sales after adjusting cancelled and returned-to-origin orders
    cond_store_delivered = (
        (df_unique["_state"] == "ORDER_DELIVERED")
        & (~df_unique["_is_cancelled"])
    )
    # Delivered suborders eligible for Net Sales (ORDER_DELIVERED, not returned, not cancelled, and non-COD)
    cond_payout_delivered = cond_store_delivered & (~df_unique["_is_returned"])
    cond_delivered = cond_store_delivered

    # Exclude all COD (Cash on Delivery) orders across payment_gateway and is_cod
    cod_pg_set = {"cod", "cash_on_delivery", "cash on delivery", "cash_delivery"}
    cond_non_cod = (~df_unique["_pg"].isin(cod_pg_set)) & (~df_unique["_is_cod"].isin(["true", "t", "1", "yes", "y"]))

    # Tag same-store fulfillment suborders (for store-level penalty tracking: >5% same store penalty on SM/ASM)
    df_unique["is_same_store"] = (
        (~df_unique["_is_sc"])
        & (~df_unique["_wh"].isin(["", "NAN", "NONE", "NULL"]))
        & (~df_unique["_sc"].isin(["", "NAN", "NONE", "NULL"]))
        & (df_unique["_wh"] == df_unique["_sc"])
    )

    # Valid suborders: ORDER_DELIVERED, not returned, not cancelled, non-COD
    df_unique["suborder_valid"] = cond_payout_delivered & cond_non_cod

    # Step 4: Order-level GMV calculation (summing GMV of valid unique delivered suborders)
    valid_suborders = df_unique[df_unique["suborder_valid"]].copy()
    order_delivered_gmv = valid_suborders.groupby("_orderid")["_gmv"].sum().to_dict()

    df_unique["order_delivered_gmv"] = df_unique["_orderid"].map(order_delivered_gmv).fillna(0.0)
    # Order GMV threshold check: GMV < 200 excluded
    df_unique["order_gmv_eligible"] = df_unique["order_delivered_gmv"] >= gmv_min_threshold
    df_unique["order_eligible"] = df_unique["suborder_valid"] & df_unique["order_gmv_eligible"]

    # Region check for self-checkout exception (NE 1 & NE 2)
    df_unique["is_ne"] = df_unique["_region"].apply(is_ne_region)

    # Achievement % eligibility (Net Sales count in Sale column):
    # ONLY condition: distinct orderid with self_checkout as false (all other conditions removed).
    df_unique["counts_for_achievement"] = (df_unique["_orderid"] != "") & (~df_unique["_is_sc"])

    # Payout eligibility: ONLY HD orders (self checkout orders excluded from payout across all regions)
    df_unique["eligible_for_payout"] = df_unique["order_eligible"] & (~df_unique["_is_sc"])

    # Provide clear reasons for diagnostics (vectorized & fast)
    reasons = pd.Series("Eligible HD Delivered Order (counted for Achievement % and Payout)", index=df_unique.index)

    mask_sc = df_unique["order_eligible"] & df_unique["_is_sc"]
    reasons[mask_sc] = "Self-Checkout (excluded from Net Sales and Payout)"

    mask_low_gmv = df_unique["suborder_valid"] & (~df_unique["order_gmv_eligible"])
    reasons[mask_low_gmv] = "Order GMV < " + str(gmv_min_threshold)

    mask_not_delivered = df_unique["_state"] != "ORDER_DELIVERED"
    reasons[mask_not_delivered] = "State not ORDER_DELIVERED (" + df_unique["_state"] + ")"

    mask_returned = (df_unique["_state"] == "ORDER_DELIVERED") & df_unique["_is_returned"]
    reasons[mask_returned] = "Order returned"

    mask_cancelled = (df_unique["_state"] == "ORDER_DELIVERED") & (~df_unique["_is_returned"]) & df_unique["_is_cancelled"]
    reasons[mask_cancelled] = "Order cancelled: " + df_unique["_cancel_reason"]

    mask_cod = (
        (df_unique["_state"] == "ORDER_DELIVERED")
        & (~df_unique["_is_returned"])
        & (~df_unique["_is_cancelled"])
        & (df_unique["_pg"].isin(cod_pg_set) | df_unique["_is_cod"].isin(["true", "t", "1", "yes", "y"]))
    )
    reasons[mask_cod] = "COD order excluded from Net Sales"

    df_unique["reason"] = reasons

    # Step 5: Employee Aggregation (vectorized with distinct orderid)
    emp_elig_mask = df_unique["counts_for_achievement"] & df_unique["_emp_code"].notna()
    df_emp = df_unique[emp_elig_mask]
    if not df_emp.empty:
        total_orders = df_emp.groupby("_emp_code")["_orderid"].nunique()
        emp_index = total_orders.index

        hd_df = df_emp[df_emp["eligible_for_payout"]]
        hd_orders = hd_df.groupby("_emp_code")["_orderid"].nunique().reindex(emp_index, fill_value=0)
        hd_sub = hd_df.groupby("_emp_code")["_suborderid"].nunique().reindex(emp_index, fill_value=0)
        hd_gmv = hd_df.groupby("_emp_code")["_gmv"].sum().reindex(emp_index, fill_value=0.0).apply(lambda x: Decimal(str(x)).quantize(Decimal("0.01")))

        sc_orders = pd.Series(0, index=emp_index)
        sc_gmv = pd.Series(Decimal("0.00"), index=emp_index)

        # Employee SOH% = (Employee Total SOH Orders Count / Employee Overall Orders Count) * 100
        # Evaluated across all non-self-checkout order rows placed under that employee_code (overall count, not distinct)
        df_emp_non_sc = df_unique[df_unique["_emp_code"].notna() & (~df_unique["_is_sc"])]
        emp_overall_tot = df_emp_non_sc.groupby("_emp_code")["_orderid"].count().reindex(emp_index, fill_value=0)
        emp_soh_tot = df_emp_non_sc[df_emp_non_sc["_is_soh"]].groupby("_emp_code")["_orderid"].count().reindex(emp_index, fill_value=0)

        emp_soh_orders = emp_soh_tot
        emp_soh_pct = ((emp_soh_orders / emp_overall_tot.replace(0, np.nan)) * 100.0).round(2).fillna(0.0)
        emp_soh_pen_pct = (emp_soh_pct - 10.0).clip(lower=0.0).round(2)

        st_series = df_emp.groupby("_emp_code")["_store"].first().reindex(emp_index, fill_value="")
        reg_series = df_emp.groupby("_emp_code")["_region"].first().reindex(emp_index, fill_value="")

        emp_summary = pd.DataFrame({
            "employee_code": emp_index,
            "hd_delivered_orders": hd_orders.values,
            "hd_delivered_suborders": hd_sub.values,
            "hd_delivered_gmv": hd_gmv.values,
            "sc_delivered_orders": sc_orders.values,
            "sc_delivered_gmv": sc_gmv.values,
            "total_delivered_orders": total_orders.values,
            "total_orders": emp_overall_tot.values,
            "payout_orders": hd_orders.values,
            "employee_soh_orders": emp_soh_orders.values,
            "employee_soh_pct": emp_soh_pct.values,
            "employee_soh_penalty_pct": emp_soh_pen_pct.values,
            "store_name": st_series.values,
            "region": reg_series.values,
        })
    else:
        emp_summary = pd.DataFrame(
            columns=[
                "employee_code", "hd_delivered_orders", "hd_delivered_suborders", "hd_delivered_gmv",
                "sc_delivered_orders", "sc_delivered_gmv", "total_delivered_orders", "total_orders", "payout_orders",
                "employee_soh_orders", "employee_soh_pct", "employee_soh_penalty_pct", "store_name", "region",
            ]
        )

    # Precompute net delivered orders per store/site and region satisfying Net Sales conditions (distinct orderid, self_checkout == False)
    ach_unique = df_unique[df_unique["counts_for_achievement"]]
    store_net_orders = ach_unique.groupby("_canonical_site")["_orderid"].nunique().to_dict()
    region_net_orders = ach_unique[ach_unique["_region"] != ""].groupby("_region")["_orderid"].nunique().to_dict()

    # Precompute overall orders count and total SOH orders count per store/site and region (overall count, not distinct)
    df_non_sc = df_unique[~df_unique["_is_sc"]]
    store_total_orders_map = df_non_sc.groupby("_canonical_site")["_orderid"].count().to_dict()
    store_soh_orders_map = df_non_sc[df_non_sc["_is_soh"]].groupby("_canonical_site")["_orderid"].count().to_dict()

    # Step 6: Store Aggregation (Unified by canonical sitecode / store, vectorized)
    st_net_idx = ach_unique["_canonical_site"].unique()
    st_elig_idx = df_unique[df_unique["order_eligible"]]["_canonical_site"].unique()
    st_all_idx = df_non_sc["_canonical_site"].unique()
    st_combined = np.unique(np.concatenate([st_net_idx, st_elig_idx, st_all_idx]))
    st_index = [s for s in st_combined if s != ""]

    if st_index:
        df_ach_st = ach_unique[ach_unique["_canonical_site"].isin(st_index)]
        df_elig_st = df_unique[df_unique["order_eligible"] & df_unique["_canonical_site"].isin(st_index)]
        df_all_st = df_unique[df_unique["_canonical_site"].isin(st_index)]

        hd_df = df_elig_st[df_elig_st["eligible_for_payout"]]
        st_hd_orders = hd_df.groupby("_canonical_site")["_orderid"].nunique().reindex(st_index, fill_value=0)

        sc_df = df_ach_st[df_ach_st["_is_sc"]]
        st_sc_orders = sc_df.groupby("_canonical_site")["_orderid"].nunique().reindex(st_index, fill_value=0)

        soh_suborders = df_non_sc[df_non_sc["_canonical_site"].isin(st_index) & df_non_sc["_is_soh"]]
        st_soh_orders = soh_suborders.groupby("_canonical_site")["_orderid"].count().reindex(st_index, fill_value=0)
        st_soh_inv = soh_suborders.groupby("_canonical_site")["_inv_num"].sum().reindex(st_index, fill_value=0.0).astype(float)

        st_reg_s = df_all_st.groupby("_canonical_site")["_region"].first().reindex(st_index, fill_value="")
        st_store_s = df_all_st.groupby("_canonical_site")["_store"].first().reindex(st_index, fill_value="")
        st_sitecode_s = df_all_st.groupby("_canonical_site")["_sitecode"].first().reindex(st_index, fill_value="")
        st_site_name_s = df_all_st.groupby("_canonical_site")["_site_name"].first().reindex(st_index, fill_value="")
        st_gmv_s = df_ach_st.groupby("_canonical_site")["_gmv"].sum().reindex(st_index, fill_value=0.0).apply(lambda x: Decimal(str(x)).quantize(Decimal("0.01")))
        st_hd_gmv_s = hd_df.groupby("_canonical_site")["_gmv"].sum().reindex(st_index, fill_value=0.0).apply(lambda x: Decimal(str(x)).quantize(Decimal("0.01")))

        # SSF order count per store (total order count where warehouseid == store_code and self_checkout as false)
        same_suborders = df_non_sc[df_non_sc["_canonical_site"].isin(st_index) & df_non_sc["is_same_store"]]
        st_same_orders = same_suborders.groupby("_canonical_site")["_orderid"].count().reindex(st_index, fill_value=0)

        # Weekly participation per store
        emp_st = df_ach_st[df_ach_st["_emp_code"].notna()]
        wk_counts = emp_st.groupby(["_canonical_site", "_wk"])["_emp_code"].nunique().unstack(fill_value=0)
        for w in ["WK1", "WK2", "WK3", "WK4"]:
            if w not in wk_counts.columns:
                wk_counts[w] = 0

        store_rows = []
        for st_clean in st_index:
            ach_o = int(store_net_orders.get(st_clean, 0))  # Full net delivered sales for that store/site
            tot_o = int(store_total_orders_map.get(st_clean, 0))  # Store's overall orders (Total order Sales of that Store)
            soh_o = int(store_soh_orders_map.get(st_clean, 0))    # Store total SOH (without 0, blank) orders
            hd_o = int(st_hd_orders[st_clean])
            sc_o = int(st_sc_orders[st_clean])
            soh_inv = float(st_soh_inv[st_clean])
            st_reg = str(st_reg_s[st_clean])
            st_site = str(st_sitecode_s[st_clean]) or st_clean
            st_sitename = str(st_site_name_s[st_clean])
            st_display = str(st_store_s[st_clean]) or st_sitename or st_clean

            # Store SOH% = (Store Total SOH Orders / Store Overall Orders) * 100
            st_soh_pct = round((soh_o / tot_o) * 100.0, 2) if tot_o > 0 else 0.0
            st_soh_pen_pct = round(max(0.0, min(100.0, st_soh_pct - 10.0)), 2)
            st_soh_mult = Decimal(str(round(max(0.0, 1.0 - (st_soh_pen_pct / 100.0)), 4)))

            # SSF% calculation:
            # Check if warehouseid and store_code are same. Count orders with same warehouseid & store_code
            # SSF% = (total orders where warehouseid == storecode / total order sales of that store) * 100
            # Tolerance limit: 5%. If SSF% > 5%, penalty is 50%.
            same_o = int(st_same_orders[st_clean])
            st_same_pct = round((same_o / tot_o) * 100.0, 2) if tot_o > 0 else 0.0
            st_same_pen_pct = 50.0 if st_same_pct > 5.0 else 0.0

            w1_cnt = int(wk_counts.loc[st_clean, "WK1"]) if st_clean in wk_counts.index else 0
            w2_cnt = int(wk_counts.loc[st_clean, "WK2"]) if st_clean in wk_counts.index else 0
            w3_cnt = int(wk_counts.loc[st_clean, "WK3"]) if st_clean in wk_counts.index else 0
            w4_cnt = int(wk_counts.loc[st_clean, "WK4"]) if st_clean in wk_counts.index else 0

            roll = store_staff_roll.get(st_clean, 0) or store_staff_roll.get(clean_store_key(st_display), 0) if store_staff_roll else 0
            p1 = (w1_cnt / roll * 100) if roll > 0 else 0.0
            p2 = (w2_cnt / roll * 100) if roll > 0 else 0.0
            p3 = (w3_cnt / roll * 100) if roll > 0 else 0.0
            p4 = (w4_cnt / roll * 100) if roll > 0 else 0.0
            avg_part = (p1 + p2 + p3 + p4) / 4.0
            part_mult = get_participation_multiplier(avg_part)

            store_rows.append({
                "store_clean": st_clean,
                "store_name": st_display,
                "site_name": st_sitename,
                "site_code": st_site,
                "region": st_reg,
                "is_ne": is_ne_region(st_reg),
                "store_total_orders": tot_o,
                "store_hd_orders": hd_o,
                "store_sc_orders": sc_o,
                "store_achievement_orders": ach_o,
                "store_payout_orders": hd_o,
                "store_soh_orders": soh_o,
                "store_soh_inv_value": soh_inv,
                "store_soh_pct": st_soh_pct,
                "soh_tolerance_pct": 10.0,
                "store_soh_penalty_pct": st_soh_pen_pct,
                "store_soh_multiplier": st_soh_mult,
                "store_total_hd_suborders": ach_o,
                "store_same_store_suborders": same_o,
                "store_same_store_pct": st_same_pct,
                "same_store_tolerance_pct": 5.0,
                "store_same_store_penalty_pct": st_same_pen_pct,
                "store_delivered_gmv": st_gmv_s[st_clean],
                "store_hd_gmv": st_hd_gmv_s[st_clean],
                "staff_on_roll": roll,
                "wk1_active_staff": w1_cnt,
                "wk2_active_staff": w2_cnt,
                "wk3_active_staff": w3_cnt,
                "wk4_active_staff": w4_cnt,
                "wk1_participation_pct": round(p1, 2),
                "wk2_participation_pct": round(p2, 2),
                "wk3_participation_pct": round(p3, 2),
                "wk4_participation_pct": round(p4, 2),
                "monthly_avg_participation_pct": round(avg_part, 2),
                "participation_multiplier": part_mult,
            })
        store_summary = pd.DataFrame(store_rows)
    else:
        store_summary = pd.DataFrame(
            columns=[
                "store_clean", "store_name", "site_name", "site_code", "region", "is_ne", "store_total_orders", "store_hd_orders", "store_sc_orders",
                "store_achievement_orders", "store_payout_orders", "store_soh_orders", "store_soh_inv_value",
                "store_soh_pct", "soh_tolerance_pct", "store_soh_penalty_pct", "store_soh_multiplier",
                "store_total_hd_suborders", "store_same_store_suborders", "store_same_store_pct",
                "same_store_tolerance_pct", "store_same_store_penalty_pct",
                "store_delivered_gmv", "store_hd_gmv", "staff_on_roll", "monthly_avg_participation_pct",
                "participation_multiplier",
            ]
        )

    # Step 7: Region Aggregation (vectorized)
    df_reg_all = df_unique[(df_unique["_region"] != "") & (~df_unique["_is_sc"])]
    if not df_reg_all.empty:
        reg_index = df_reg_all["_region"].unique()

        reg_total_orders = df_reg_all.groupby("_region")["_orderid"].count().reindex(reg_index, fill_value=0)
        reg_soh_orders = df_reg_all[df_reg_all["_is_soh"]].groupby("_region")["_orderid"].count().reindex(reg_index, fill_value=0)

        hd_reg = df_reg_all[df_reg_all["eligible_for_payout"]]
        reg_hd_orders = hd_reg.groupby("_region")["_orderid"].nunique().reindex(reg_index, fill_value=0)

        sc_reg = df_unique[(df_unique["_region"] != "") & df_unique["_is_sc"] & df_unique["counts_for_achievement"]]
        reg_sc_orders = sc_reg.groupby("_region")["_orderid"].nunique().reindex(reg_index, fill_value=0)

        reg_gmv = df_reg_all[df_reg_all["counts_for_achievement"]].groupby("_region")["_gmv"].sum().reindex(reg_index, fill_value=0.0).apply(lambda x: Decimal(str(x)).quantize(Decimal("0.01")))
        reg_same_orders = df_reg_all[df_reg_all["is_same_store"]].groupby("_region")["_orderid"].count().reindex(reg_index, fill_value=0)

        region_rows = []
        for r_name in reg_index:
            ach_o = int(region_net_orders.get(r_name, 0))  # Full net delivered sales for that region
            reg_tot_o = int(reg_total_orders[r_name])       # Region total orders
            reg_hd_o = int(reg_hd_orders[r_name])
            reg_soh_o = int(reg_soh_orders[r_name])         # Region total SOH orders
            # Region SOH% = (Region Aggregate SOH Orders / Region Total Orders) * 100
            reg_soh_pct = round((reg_soh_o / reg_tot_o) * 100.0, 2) if reg_tot_o > 0 else 0.0
            reg_pen_pct = round(max(0.0, min(100.0, reg_soh_pct - 10.0)), 2)

            reg_same_o = int(reg_same_orders[r_name])
            # Region SSF% = (Region Total Same-Store Orders / Region Total Orders) * 100
            reg_ss_pct = round((reg_same_o / reg_tot_o * 100.0), 2) if reg_tot_o > 0 else 0.0

            region_rows.append({
                "region": r_name,
                "is_ne": is_ne_region(r_name),
                "region_total_orders": reg_tot_o,
                "region_hd_orders": reg_hd_o,
                "region_sc_orders": int(reg_sc_orders.get(r_name, 0)),
                "region_achievement_orders": ach_o,
                "region_payout_orders": reg_hd_o,
                "region_soh_orders": reg_soh_o,
                "region_soh_inv_value": 0.0,
                "region_soh_pct": reg_soh_pct,
                "soh_tolerance_pct": 10.0,
                "region_soh_penalty_pct": reg_pen_pct,
                "region_total_hd_suborders": ach_o,
                "region_same_store_suborders": reg_same_o,
                "region_same_store_pct": reg_ss_pct,
                "region_delivered_gmv": reg_gmv[r_name],
            })
        region_summary = pd.DataFrame(region_rows)
    else:
        region_summary = pd.DataFrame(
            columns=[
                "region", "is_ne", "region_total_orders", "region_hd_orders", "region_sc_orders", "region_achievement_orders",
                "region_payout_orders", "region_soh_orders", "region_soh_inv_value", "region_soh_pct",
                "soh_tolerance_pct", "region_soh_penalty_pct",
                "region_total_hd_suborders", "region_same_store_suborders", "region_same_store_pct",
                "region_delivered_gmv",
            ]
        )

    return df_unique, emp_summary, store_summary, region_summary


def merge_employee_orders(
    prepared_employees_df: pd.DataFrame,
    emp_order_summary_df: pd.DataFrame,
    store_order_summary_df: pd.DataFrame | None = None,
    region_order_summary_df: pd.DataFrame | None = None,
    store_targets: dict[str, Decimal] | None = None,
    region_targets: dict[str, Decimal] | None = None,
    store_slabs: list[dict[str, Any]] | None = None,
    rm_slabs: list[dict[str, Any]] | None = None,
    soh_multiplier: Decimal | float = Decimal("1.00"),
) -> pd.DataFrame:
    """
    Merge prepared employee records with their personal and store-level delivered order metrics,
    and compute Store/Region Target vs. Achievement % and net incentive payouts.

    RM (Regional Manager) Rules:
      1. Aggregate regional target achievement must be a minimum of 74.5% to qualify (otherwise Rs 0).
      2. Store-level Achievement Threshold:
         - Each store in the region must individually achieve a minimum of 74.5% target achievement.
         - If a store achieves < 74.5%, orders from that store are not counted in the RM incentive.
         - Only Net Delivered HD orders from eligible stores (>= 74.5%) count.
      3. Store Participation Multiplier:
         - Store Participation % = Contributing Store Staff ÷ Total Staff on Roll in Store
         - Weekly Store Staff Contribution % aggregated: (WK1 + WK2 + WK3 + WK4) ÷ 4 = Monthly Avg Participation %
         - Payout Multipliers: 20-30% -> 50%, >30-50% -> 100%, >50% -> 105%, <20% -> 0%
         - Applied based on the average participation % of eligible stores in the region.
      4. Regional Aggregate SOH Penalty:
         - Aggregate of all stores in that region: (Region Aggregate SOH Orders ÷ Region Total Orders) * 100
         - Tolerance limit 10%: excess % (Region SOH % - 10%) deducted from earned incentive.

    Store Roles (SM & ASM) Penalties:
      1. Overall Incentive: Calculated as Net Delivered HD Orders * Slab Rate (without penalties).
      2. Store-level SOH Penalty: Tolerance 10%. If SOH% > 10%, excess % is deducted from the overall incentive.
      3. Same Store Fulfillment (SSF) Penalty:
         - Same store fulfillment: (Total orders where warehouseid == store_code ÷ Total order sales of that store) * 100.
         - Tolerance limit: 5%. If SSF > 5%, a 50% penalty is applied to the incentive remaining AFTER deducting SOH penalty.
    """
    if prepared_employees_df is None or prepared_employees_df.empty:
        return pd.DataFrame()

    merged = prepared_employees_df.copy()

    # Build employee metrics map
    emp_map: dict[str, dict[str, Any]] = {}
    if emp_order_summary_df is not None and not emp_order_summary_df.empty:
        for r in emp_order_summary_df.to_dict("records"):
            code = clean_employee_code(r.get("employee_code"))
            if code:
                emp_map[code] = r

    # Build store metrics map (supporting site_code, store_name, site_name, clean, and norm)
    store_map: dict[str, dict[str, Any]] = {}
    if store_order_summary_df is not None and not store_order_summary_df.empty:
        for r in store_order_summary_df.to_dict("records"):
            st = str(r.get("store_name", "")).strip().upper()
            sn = str(r.get("site_name", "")).strip().upper()
            sc = str(r.get("site_code", "")).strip().upper()
            st_clean = str(r.get("store_clean", "")).strip().upper()

            if sc:
                store_map[sc] = r
            if st_clean:
                store_map[st_clean] = r
            if st:
                store_map[st] = r
                norm_st = normalize_store_name(st)
                clean_st = clean_store_key(st)
                if norm_st and norm_st not in store_map:
                    store_map[norm_st] = r
                if clean_st and clean_st not in store_map:
                    store_map[clean_st] = r
            if sn and sn != st:
                store_map[sn] = r
                norm_sn = normalize_store_name(sn)
                clean_sn = clean_store_key(sn)
                if norm_sn and norm_sn not in store_map:
                    store_map[norm_sn] = r
                if clean_sn and clean_sn not in store_map:
                    store_map[clean_sn] = r

    # Build region metrics map and store-by-region lookup
    region_map: dict[str, dict[str, Any]] = {}
    if region_order_summary_df is not None and not region_order_summary_df.empty:
        for r in region_order_summary_df.to_dict("records"):
            reg = str(r.get("region", "")).strip().upper()
            norm_reg = re.sub(r"[\s\-_]+", "", reg)
            if reg:
                region_map[reg] = r
            if norm_reg:
                region_map[norm_reg] = r

    stores_by_region: dict[str, list[dict[str, Any]]] = {}
    if store_order_summary_df is not None and not store_order_summary_df.empty:
        for s_row in store_order_summary_df.to_dict("records"):
            s_reg = str(s_row.get("region", "")).strip().upper()
            if s_reg:
                clean_reg = re.sub(r"[\s\-_]+", "", s_reg)
                stores_by_region.setdefault(clean_reg, []).append(s_row)

    if store_slabs is None or rm_slabs is None:
        db_store, db_rm = load_slabs_config()
        if store_slabs is None:
            store_slabs = db_store
        if rm_slabs is None:
            rm_slabs = db_rm

    store_target_threshold = get_store_qualification_threshold(store_slabs)
    rm_regional_threshold = get_rm_qualification_threshold(rm_slabs)

    soh_mult_dec = Decimal(str(soh_multiplier))

    records = []
    for row in merged.itertuples(index=False):
        emp_dict = row._asdict()
        code = clean_employee_code(emp_dict.get("employee_code"))
        grp = emp_dict.get("designation_group")
        st_name = str(emp_dict.get("store_name", "")).strip()
        reg_name = str(emp_dict.get("region", "")).strip()
        target_val = float(emp_dict.get("monthly_target") or 0.0)
        status = emp_dict.get("status")

        # Employee orders
        e_info = emp_map.get(code, {})
        emp_hd_orders = int(e_info.get("hd_delivered_orders", 0)) if e_info else 0
        emp_sc_orders = int(e_info.get("sc_delivered_orders", 0)) if e_info else 0
        emp_total_orders = int(e_info.get("total_delivered_orders", 0)) if e_info else 0
        emp_hd_gmv = e_info.get("hd_delivered_gmv", Decimal("0.00")) if e_info else Decimal("0.00")
        emp_soh_orders = int(e_info.get("employee_soh_orders", 0)) if e_info else 0
        emp_soh_pct = float(e_info.get("employee_soh_pct", 0.0)) if e_info else 0.0
        emp_soh_pen_pct = float(e_info.get("employee_soh_penalty_pct", 0.0)) if e_info else 0.0
        emp_soh_inv_val = 0.0

        # Store orders (resolve via exact, clean, norm, mapped site_code, or mapped store master name)
        mapped_sc = str(emp_dict.get("mapped_site_code") or "").strip().upper()
        mapped_sm_name = str(emp_dict.get("mapped_store_master_name") or "").strip()
        emp_site_name = str(emp_dict.get("site_name") or "").strip().upper()

        st_info = (
            (store_map.get(emp_site_name) if emp_site_name else None)
            or (store_map.get(clean_store_key(emp_site_name)) if emp_site_name else None)
            or (store_map.get(normalize_store_name(emp_site_name)) if emp_site_name else None)
            or (store_map.get(mapped_sc) if mapped_sc else None)
            or (store_map.get(mapped_sm_name.upper()) if mapped_sm_name else None)
            or (store_map.get(normalize_store_name(mapped_sm_name)) if mapped_sm_name else None)
            or (store_map.get(clean_store_key(mapped_sm_name)) if mapped_sm_name else None)
            or store_map.get(st_name.upper())
            or store_map.get(clean_store_key(st_name))
            or store_map.get(normalize_store_name(st_name))
            or {}
        )
        if not st_info:
            for cand_st in [emp_site_name, st_name, mapped_sm_name]:
                clean_check = clean_store_key(cand_st)
                if clean_check and len(clean_check) >= 4:
                    for k, v in store_map.items():
                        if len(k) >= 4 and (clean_check in k or k in clean_check):
                            st_info = v
                            break
                    if st_info:
                        break
        st_tot_orders = int(st_info.get("store_total_orders", 0)) if st_info else 0
        st_hd_orders = int(st_info.get("store_hd_orders", 0)) if st_info else 0
        st_sc_orders = int(st_info.get("store_sc_orders", 0)) if st_info else 0
        st_ach_orders = int(st_info.get("store_achievement_orders", 0)) if st_info else 0
        st_hd_gmv = st_info.get("store_hd_gmv", Decimal("0.00")) if st_info else Decimal("0.00")
        st_soh_orders = int(st_info.get("store_soh_orders", 0)) if st_info else 0
        st_soh_inv_val = float(st_info.get("store_soh_inv_value", 0.0)) if st_info else 0.0
        st_soh_pct = float(st_info.get("store_soh_pct", 0.0)) if st_info else 0.0
        st_soh_penalty_pct = float(st_info.get("store_soh_penalty_pct", 0.0)) if st_info else 0.0
        st_soh_mult = float(st_info.get("store_soh_multiplier", 1.0)) if st_info else 1.0
        st_tot_hd_sub = int(st_info.get("store_total_hd_suborders", 0)) if st_info else 0
        st_same_st_sub = int(st_info.get("store_same_store_suborders", 0)) if st_info else 0
        st_same_st_pct = float(st_info.get("store_same_store_pct", 0.0)) if st_info else 0.0
        st_same_st_pen_pct = float(st_info.get("store_same_store_penalty_pct", 0.0)) if st_info else 0.0

        # Region orders and store targets for RM
        clean_reg = re.sub(r"[\s\-_]+", "", reg_name.upper()) if reg_name else ""
        reg_info = region_map.get(reg_name.upper()) or region_map.get(clean_reg)
        reg_stores_list: list[dict[str, Any]] = []

        if grp == GROUP_RM:
            if reg_info:
                reg_hd_orders = int(reg_info.get("region_hd_orders", 0))
                reg_sc_orders = int(reg_info.get("region_sc_orders", 0))
                reg_ach_orders = int(reg_info.get("region_achievement_orders", 0))
                reg_soh_orders = int(reg_info.get("region_soh_orders", 0))
                reg_soh_inv_val = float(reg_info.get("region_soh_inv_value", 0.0))
                reg_soh_pct = float(reg_info.get("region_soh_pct", 0.0))
                reg_soh_pen_pct = float(reg_info.get("region_soh_penalty_pct", 0.0))
                reg_ss_pct = float(reg_info.get("region_same_store_pct", 0.0))
                reg_total_orders = int(reg_info.get("region_total_orders", 0))
                reg_same_orders = int(reg_info.get("region_same_store_suborders", 0))
                reg_stores_list = list(stores_by_region.get(clean_reg, []))
            else:
                # Handle composite regions (e.g. 'Chhattisgarh/JHK3', 'KER-1/TN-1')
                sub_regs = [s.strip() for s in re.split(r"[/,&]", reg_name) if s.strip()] if reg_name else []
                tot_hd = 0
                tot_sc = 0
                tot_ach = 0
                tot_tot = 0
                tot_soh = 0
                tot_same = 0
                combined_stores = []
                seen_stores = set()
                for sub in sub_regs:
                    c_sub = re.sub(r"[\s\-_]+", "", sub.upper())
                    s_info = region_map.get(sub.upper()) or region_map.get(c_sub, {})
                    tot_tot += int(s_info.get("region_total_orders", 0))
                    tot_hd += int(s_info.get("region_hd_orders", 0))
                    tot_sc += int(s_info.get("region_sc_orders", 0))
                    tot_ach += int(s_info.get("region_achievement_orders", 0))
                    tot_soh += int(s_info.get("region_soh_orders", 0))
                    tot_same += int(s_info.get("region_same_store_suborders", 0))
                    for st_item in stores_by_region.get(c_sub, []):
                        st_k = st_item.get("store_clean") or clean_store_key(st_item.get("store_name", ""))
                        if st_k and st_k not in seen_stores:
                            seen_stores.add(st_k)
                            combined_stores.append(st_item)

                reg_total_orders = tot_tot
                reg_hd_orders = tot_hd
                reg_sc_orders = tot_sc
                reg_ach_orders = tot_ach
                reg_soh_orders = tot_soh
                reg_soh_inv_val = 0.0
                reg_soh_pct = round((tot_soh / tot_tot) * 100.0, 2) if tot_tot > 0 else 0.0
                reg_soh_pen_pct = round(max(0.0, min(100.0, reg_soh_pct - 10.0)), 2)
                reg_ss_pct = round((tot_same / tot_tot * 100.0), 2) if tot_tot > 0 else 0.0
                reg_same_orders = tot_same
                reg_stores_list = combined_stores

            # Target resolution for RM
            if region_targets:
                raw_rt = region_targets.get(reg_name.upper()) or region_targets.get(clean_reg)
                if raw_rt:
                    target_val = float(raw_rt)
                else:
                    sub_regs = [s.strip() for s in re.split(r"[/,&]", reg_name) if s.strip()] if reg_name else []
                    tot_tgt = Decimal("0.00")
                    for sub in sub_regs:
                        c_sub = re.sub(r"[\s\-_]+", "", sub.upper())
                        tot_tgt += region_targets.get(sub.upper()) or region_targets.get(c_sub, Decimal("0.00"))
                    if tot_tgt > Decimal("0.00"):
                        target_val = float(tot_tgt)
        else:
            reg_total_orders = int(reg_info.get("region_total_orders", 0)) if reg_info else 0
            reg_same_orders = int(reg_info.get("region_same_store_suborders", 0)) if reg_info else 0
            reg_hd_orders = int(reg_info.get("region_hd_orders", 0)) if reg_info else 0
            reg_sc_orders = int(reg_info.get("region_sc_orders", 0)) if reg_info else 0
            reg_ach_orders = int(reg_info.get("region_achievement_orders", 0)) if reg_info else 0
            reg_soh_orders = int(reg_info.get("region_soh_orders", 0)) if reg_info else 0
            reg_soh_inv_val = float(reg_info.get("region_soh_inv_value", 0.0)) if reg_info else 0.0
            reg_soh_pct = float(reg_info.get("region_soh_pct", 0.0)) if reg_info else 0.0
            reg_soh_pen_pct = float(reg_info.get("region_soh_penalty_pct", 0.0)) if reg_info else 0.0
            reg_ss_pct = float(reg_info.get("region_same_store_pct", 0.0)) if reg_info else 0.0

            # Store-level target resolution fallback
            if target_val <= 0.0 and store_targets:
                candidates = []
                if st_info:
                    candidates.extend([
                        st_info.get("site_name"),
                        st_info.get("store_name"),
                        st_info.get("site_code"),
                        st_info.get("store_clean"),
                    ])
                candidates.extend([emp_site_name, mapped_sm_name, mapped_sc, st_name])
                for cand in candidates:
                    if not cand:
                        continue
                    cand_str = str(cand).strip()
                    for c_k in [cand_str.upper(), normalize_store_name(cand_str), clean_store_key(cand_str)]:
                        if c_k and c_k in store_targets:
                            target_val = float(store_targets[c_k])
                            break
                    if target_val > 0.0:
                        break

        is_ne = is_ne_region(reg_name) or bool(st_info.get("is_ne", False) if st_info else False)

        store_ach_pct = round((st_ach_orders / target_val) * 100, 2) if target_val > 0 else 0.0
        region_ach_pct = round((reg_ach_orders / target_val) * 100, 2) if target_val > 0 else 0.0
        ach_pct_used = region_ach_pct if grp == GROUP_RM else store_ach_pct

        # Payout and Rate determination
        slab_rate = Decimal("0.00")
        payout_orders = 0
        base_incentive = Decimal("0.00")
        soh_penalty_rs = Decimal("0.00")
        soh_penalty_pct = 0.0
        incentive_after_soh = Decimal("0.00")
        same_store_penalty_rs = Decimal("0.00")
        same_store_penalty_pct = 0.0
        incentive_payout = Decimal("0.00")
        is_rm_qualified: bool | None = None
        rm_qualification_reason: str | None = None
        rm_eligible_stores_cnt: int | None = None
        rm_total_stores_cnt: int | None = None
        rm_avg_part_pct: float | None = None
        rm_part_multiplier: float | None = None
        rm_soh_mult_val: float | None = None

        if status == STATUS_PROCEED:
            if grp == GROUP_RM:
                # Condition 1: Regional Qualification minimum threshold from rm_slabs
                is_rm_qualified = region_ach_pct >= rm_regional_threshold

                if not is_rm_qualified:
                    slab_rate = Decimal("0.00")
                    payout_orders = 0
                    base_incentive = Decimal("0.00")
                    soh_penalty_rs = Decimal("0.00")
                    incentive_payout = Decimal("0.00")
                    rm_qualification_reason = f"Not Qualified: Regional achievement ({region_ach_pct:.2f}%) < {rm_regional_threshold:.1f}% minimum qualification threshold"
                    rm_eligible_stores_cnt = 0
                    rm_total_stores_cnt = 0
                    rm_avg_part_pct = 0.0
                    rm_part_multiplier = 0.0
                    rm_soh_mult_val = 0.0
                else:
                    slab_rate = get_rm_order_rate(region_ach_pct, rm_slabs)

                    # Condition 2: Store-level Target Achievement (minimum threshold from store_slabs)
                    # In RM incentive, orders from stores that did not achieve target achievement% are not counted.
                    rm_reg_clean = re.sub(r"[\s\-_]+", "", reg_name.upper())
                    region_stores = reg_stores_list if reg_stores_list else stores_by_region.get(rm_reg_clean, [])

                    rm_total_stores_cnt = len(region_stores)
                    eligible_store_hd_orders = 0
                    eligible_participations = []
                    eligible_cnt = 0

                    for s_row in region_stores:
                        s_name = s_row.get("store_name", "")
                        s_clean = s_row.get("store_clean") or clean_store_key(s_name)

                        # Store target lookup
                        s_tgt = 0.0
                        if store_targets:
                            raw_tgt = (
                                store_targets.get(s_name.upper())
                                or store_targets.get(normalize_store_name(s_name))
                                or store_targets.get(s_clean)
                            )
                            if raw_tgt:
                                s_tgt = float(raw_tgt)

                        s_ach_orders = int(s_row.get("store_achievement_orders", 0))
                        s_ach_pct = round((s_ach_orders / s_tgt) * 100, 2) if s_tgt > 0 else 0.0

                        if s_ach_pct >= store_target_threshold:
                            eligible_cnt += 1
                            eligible_store_hd_orders += int(s_row.get("store_hd_orders", 0))
                            eligible_participations.append(float(s_row.get("monthly_avg_participation_pct", 0.0)))

                    rm_eligible_stores_cnt = eligible_cnt
                    payout_orders = eligible_store_hd_orders

                    # Condition 3: Participation Multiplier (based on average of eligible stores)
                    if eligible_participations:
                        rm_avg_part_pct = round(sum(eligible_participations) / len(eligible_participations), 2)
                    elif region_stores:
                        rm_avg_part_pct = round(
                            sum(float(s.get("monthly_avg_participation_pct", 0.0)) for s in region_stores) / len(region_stores),
                            2,
                        )
                    else:
                        rm_avg_part_pct = 0.0

                    part_mult_dec = get_participation_multiplier(rm_avg_part_pct)
                    rm_part_multiplier = float(part_mult_dec)

                    # Condition 4: Regional Aggregate SOH Penalty
                    # Calculated as aggregate of all stores in that region:
                    # Region SOH % = (Region SOH Inv Value / Region Achievement Orders) * 100
                    # Tolerance limit: 10%. Excess % deducted from earned incentive.
                    base_incentive = Decimal(str(payout_orders)) * slab_rate
                    incentive_after_part = (base_incentive * part_mult_dec).quantize(Decimal("0.01"))

                    soh_penalty_pct = reg_soh_pen_pct
                    if soh_penalty_pct > 0.0 and incentive_after_part > Decimal("0.00"):
                        soh_penalty_rs = (incentive_after_part * Decimal(str(soh_penalty_pct / 100.0))).quantize(Decimal("0.01"))
                    else:
                        soh_penalty_rs = Decimal("0.00")

                    incentive_after_soh = max(Decimal("0.00"), incentive_after_part - soh_penalty_rs)
                    incentive_payout = incentive_after_soh
                    rm_soh_mult_val = round(max(0.0, 1.0 - (soh_penalty_pct / 100.0)), 4)

                    if eligible_cnt == 0:
                        rm_qualification_reason = f"Qualified at region level ({region_ach_pct:.2f}%), but 0 of {rm_total_stores_cnt} stores achieved >= {store_target_threshold:.1f}% target (0 orders eligible)"
                    else:
                        rm_qualification_reason = f"Qualified: {eligible_cnt}/{rm_total_stores_cnt} stores achieved >= {store_target_threshold:.1f}% target; RM Avg Part = {rm_avg_part_pct:.1f}% ({float(part_mult_dec)*100:.0f}% multiplier); Region SOH = {reg_soh_pct:.2f}% (Penalty = {soh_penalty_pct:.2f}%)"

            elif grp in (GROUP_SM, GROUP_ASM):
                ach_pct_used = store_ach_pct
                if store_ach_pct < store_target_threshold:
                    # Store did not achieve target achievement% entered in dashboard -> no incentive given
                    slab_rate = Decimal("0.00")
                    payout_orders = 0
                    base_incentive = Decimal("0.00")
                    soh_penalty_rs = Decimal("0.00")
                    same_store_penalty_rs = Decimal("0.00")
                    incentive_after_soh = Decimal("0.00")
                    incentive_payout = Decimal("0.00")
                else:
                    slab_rate = get_store_order_rate(grp, store_ach_pct, store_slabs)
                    payout_orders = st_hd_orders  # Applicable ONLY for HD orders
                    # Step 1: Calculate overall base incentive without applying any penalty
                    base_incentive = Decimal(str(payout_orders)) * slab_rate

                    # Step 2: Check SOH condition. If SOH% > 10%, extra % (>10%) is applied as penalty to overall incentive
                    soh_penalty_pct = st_soh_penalty_pct
                    if soh_penalty_pct > 0.0 and base_incentive > Decimal("0.00"):
                        soh_penalty_rs = (base_incentive * Decimal(str(soh_penalty_pct / 100.0))).quantize(Decimal("0.01"))
                    else:
                        soh_penalty_rs = Decimal("0.00")
                    incentive_after_soh = max(Decimal("0.00"), base_incentive - soh_penalty_rs)

                    # Step 3: Check Same Store Fulfillment penalty (SM and ASM only).
                    # Tolerance limit: 5%. If SSF% > 5%, penalty is 50% applied to the remaining incentive AFTER SOH penalty.
                    same_store_penalty_pct = st_same_st_pen_pct
                    if same_store_penalty_pct > 0.0 and incentive_after_soh > Decimal("0.00"):
                        same_store_penalty_rs = (incentive_after_soh * Decimal("0.50")).quantize(Decimal("0.01"))
                    else:
                        same_store_penalty_rs = Decimal("0.00")

                    # Final incentive payout after deducting SSF penalty from post-SOH incentive
                    incentive_payout = max(Decimal("0.00"), incentive_after_soh - same_store_penalty_rs)

            elif grp == GROUP_CSA_FM:
                ach_pct_used = store_ach_pct
                if store_ach_pct < store_target_threshold:
                    # Store did not achieve target achievement% entered in dashboard -> no incentive given
                    slab_rate = Decimal("0.00")
                    payout_orders = 0
                    base_incentive = Decimal("0.00")
                    soh_penalty_rs = Decimal("0.00")
                    same_store_penalty_rs = Decimal("0.00")
                    incentive_after_soh = Decimal("0.00")
                    incentive_payout = Decimal("0.00")
                else:
                    slab_rate = get_store_order_rate(GROUP_CSA_FM, store_ach_pct, store_slabs)
                    payout_orders = emp_hd_orders  # Applicable ONLY for HD orders
                    base_incentive = Decimal(str(payout_orders)) * slab_rate

                    # Employee-level SOH Penalty for CSA/FM:
                    # If Employee SOH% <= 10%: no penalty. If > 10%: deduct (Employee SOH% - 10%) from base incentive
                    soh_penalty_pct = emp_soh_pen_pct
                    if soh_penalty_pct > 0.0 and base_incentive > Decimal("0.00"):
                        soh_penalty_rs = (base_incentive * Decimal(str(soh_penalty_pct / 100.0))).quantize(Decimal("0.01"))
                    else:
                        soh_penalty_rs = Decimal("0.00")
                    incentive_after_soh = max(Decimal("0.00"), base_incentive - soh_penalty_rs)

                    # CSA/FM is not subject to same-store penalty (only SM and ASM)
                    same_store_penalty_pct = 0.0
                    same_store_penalty_rs = Decimal("0.00")
                    incentive_payout = incentive_after_soh

        res = dict(emp_dict)
        final_site_name = str(st_info.get("site_name") or emp_dict.get("site_name") or st_name).strip()
        display_soh_pct = reg_soh_pct if grp == GROUP_RM else (emp_soh_pct if grp == GROUP_CSA_FM else st_soh_pct)
        display_overall_orders = reg_total_orders if grp == GROUP_RM else (emp_total_orders if grp == GROUP_CSA_FM else st_tot_orders)
        display_soh_orders = reg_soh_orders if grp == GROUP_RM else (emp_soh_orders if grp == GROUP_CSA_FM else st_soh_orders)
        display_ssf_orders = reg_same_orders if grp == GROUP_RM else st_same_st_sub
        res.update({
            "site_name": final_site_name,
            "monthly_target": target_val,
            "is_ne_region": is_ne,
            "overall_orders": display_overall_orders,
            "soh_orders": display_soh_orders,
            "ssf_orders": display_ssf_orders,
            "store_total_orders": st_tot_orders,
            "region_total_orders": reg_total_orders if grp == GROUP_RM else None,
            "employee_hd_orders": emp_hd_orders,
            "employee_sc_orders": emp_sc_orders,
            "employee_total_orders": emp_total_orders,
            "employee_hd_gmv": emp_hd_gmv,
            "employee_soh_orders": emp_soh_orders,
            "employee_soh_inv_value": 0.0,
            "employee_soh_pct": emp_soh_pct,
            "employee_soh_penalty_pct": emp_soh_pen_pct,
            "store_hd_orders": st_hd_orders,
            "store_sc_orders": st_sc_orders,
            "store_achievement_orders": st_ach_orders,
            "store_achievement_pct": store_ach_pct,
            "store_soh_orders": st_soh_orders,
            "store_soh_inv_value": 0.0,
            "store_soh_pct": st_soh_pct,
            "store_soh_penalty_pct": st_soh_penalty_pct,
            "soh_pct": display_soh_pct,
            "region_soh_pct": reg_soh_pct if grp == GROUP_RM else None,
            "region_soh_penalty_pct": reg_soh_pen_pct if grp == GROUP_RM else None,
            "soh_tolerance_pct": 10.0,
            "soh_penalty_pct": soh_penalty_pct,
            "store_total_hd_suborders": st_tot_hd_sub,
            "store_same_store_suborders": st_same_st_sub,
            "store_same_store_pct": st_same_st_pct,
            "ssf_pct": reg_ss_pct if grp == GROUP_RM else st_same_st_pct,
            "same_store_tolerance_pct": 5.0,
            "same_store_penalty_pct": same_store_penalty_pct,
            "same_store_penalty_rs": same_store_penalty_rs,
            "region_achievement_orders": reg_ach_orders if grp == GROUP_RM else None,
            "region_hd_orders": reg_hd_orders if grp == GROUP_RM else None,
            "region_achievement_pct": region_ach_pct if grp == GROUP_RM else None,
            "applicable_achievement_pct": ach_pct_used,
            "payout_orders": payout_orders,
            "slab_rate_rs": slab_rate,
            "base_incentive_rs": base_incentive,
            "soh_penalty_rs": soh_penalty_rs,
            "incentive_after_soh_rs": incentive_after_soh,
            "incentive_payout_rs": incentive_payout,
            "is_rm_qualified": is_rm_qualified,
            "rm_qualification_reason": rm_qualification_reason,
            "rm_eligible_stores_count": rm_eligible_stores_cnt,
            "rm_total_stores_count": rm_total_stores_cnt,
            "rm_avg_store_participation_pct": rm_avg_part_pct,
            "rm_participation_multiplier": rm_part_multiplier,
            "rm_soh_multiplier": rm_soh_mult_val,
        })
        records.append(res)

    return pd.DataFrame(records)


def build_rm_stores_breakdown(
    region_name: str,
    store_order_summary_df: pd.DataFrame,
    store_targets: dict[str, Decimal] | None = None,
    rm_rate: Decimal = Decimal("2.00"),
    target_df: pd.DataFrame | None = None,
    store_slabs: list[dict[str, Any]] | None = None,
) -> pd.DataFrame:
    """
    Generate store-by-store achievement, weekly participation, and RM order eligibility breakdown for an RM region.
    Covers all stores assigned to the region (both active and 0-order stores).
    """
    store_target_threshold = get_store_qualification_threshold(store_slabs)
    clean_reg = re.sub(r"[\s\-_]+", "", str(region_name).strip().upper())
    match_regs = {clean_reg}
    if "/" in str(region_name) or "," in str(region_name) or "&" in str(region_name):
        for sub in re.split(r"[/,&]", str(region_name)):
            sub_c = re.sub(r"[\s\-_]+", "", sub.strip().upper())
            if sub_c:
                match_regs.add(sub_c)
    
    # Map stores from store_order_summary_df for this region
    store_map: dict[str, dict[str, Any]] = {}
    if store_order_summary_df is not None and not store_order_summary_df.empty:
        for s in store_order_summary_df.to_dict("records"):
            s_reg = str(s.get("region", "")).strip().upper()
            if re.sub(r"[\s\-_]+", "", s_reg) in match_regs:
                st_cln = s.get("store_clean") or clean_store_key(s.get("store_name", ""))
                if st_cln:
                    store_map[st_cln] = s

    # Discover all target stores for this region
    all_store_keys: set[str] = set(store_map.keys())
    target_store_names: dict[str, str] = {}
    target_store_targets: dict[str, float] = {}

    if target_df is not None and not target_df.empty:
        c_cols = {str(c).strip().lower(): c for c in target_df.columns}
        c_tgt = c_cols.get("monthly_target") or c_cols.get("month_target") or c_cols.get("target") or c_cols.get("store_target")
        c_site = c_cols.get("site_name") or c_cols.get("sitename")
        c_st = c_cols.get("store") or c_cols.get("store_name") or c_cols.get("name")
        c_reg = c_cols.get("region") or c_cols.get("region_name")

        for _, tr in target_df.iterrows():
            tr_reg = str(tr[c_reg]).strip().upper() if c_reg and pd.notna(tr[c_reg]) else ""
            if re.sub(r"[\s\-_]+", "", tr_reg) in match_regs:
                st_site = str(tr[c_site]).strip() if c_site and pd.notna(tr[c_site]) else ""
                st_store = str(tr[c_st]).strip() if c_st and pd.notna(tr[c_st]) else ""
                st_raw = st_site if st_site else st_store
                st_cln = clean_store_key(st_site) if st_site else clean_store_key(st_store)
                if st_cln:
                    all_store_keys.add(st_cln)
                    target_store_names[st_cln] = st_raw
                    try:
                        target_store_targets[st_cln] = float(tr[c_tgt]) if c_tgt and pd.notna(tr[c_tgt]) else 0.0
                    except Exception:
                        target_store_targets[st_cln] = 0.0

    if not all_store_keys:
        return pd.DataFrame()

    rows = []
    for st_clean in sorted(all_store_keys):
        s = store_map.get(st_clean, {})
        st_name = s.get("store_name") or target_store_names.get(st_clean, st_clean)

        st_target = target_store_targets.get(st_clean, 0.0)
        if st_target == 0.0 and store_targets:
            for cand in [st_name, s.get("site_name"), s.get("site_code"), st_clean]:
                if not cand:
                    continue
                cand_str = str(cand).strip()
                for k in [cand_str.upper(), normalize_store_name(cand_str), clean_store_key(cand_str)]:
                    if k in store_targets:
                        st_target = float(store_targets[k])
                        break
                if st_target > 0.0:
                    break

        st_ach_orders = int(s.get("store_achievement_orders", 0))
        st_hd_orders = int(s.get("store_hd_orders", 0))
        st_ach_pct = round((st_ach_orders / st_target) * 100, 2) if st_target > 0 else 0.0
        is_eligible = st_ach_pct >= store_target_threshold
        eligible_orders = st_hd_orders if is_eligible else 0

        avg_part = float(s.get("monthly_avg_participation_pct", 0.0))
        part_mult = get_participation_multiplier(avg_part)
        st_soh_orders = int(s.get("store_soh_orders", 0))
        st_soh_inv_val = float(s.get("store_soh_inv_value", 0.0))
        st_soh_pct = float(s.get("store_soh_pct", 0.0))
        st_soh_penalty_pct = float(s.get("store_soh_penalty_pct", 0.0))
        st_soh_mult = float(s.get("store_soh_multiplier", 1.0))
        st_tot_hd_sub = int(s.get("store_total_hd_suborders", 0))
        st_same_hd_sub = int(s.get("store_same_store_suborders", 0))
        st_same_pct = float(s.get("store_same_store_pct", 0.0))
        st_same_pen_pct = float(s.get("store_same_store_penalty_pct", 0.0))

        # User Condition: if SOH is 0% then same store allocation is also 0
        if st_soh_pct == 0.0:
            st_same_hd_sub = 0
            st_same_pct = 0.0
            st_same_pen_pct = 0.0

        st_incentive = (
            (Decimal(str(eligible_orders)) * rm_rate * part_mult * Decimal(str(st_soh_mult))).quantize(Decimal("0.01"))
            if is_eligible
            else Decimal("0.00")
        )

        rows.append({
            "store_name": st_name,
            "region": region_name,
            "store_target": st_target,
            "store_achievement_orders": st_ach_orders,
            "store_achievement_pct": st_ach_pct,
            "is_eligible_for_rm": is_eligible,
            "eligibility_status": f"ELIGIBLE (>= {store_target_threshold:.1f}%)" if is_eligible else f"INELIGIBLE (< {store_target_threshold:.1f}%)",
            "staff_on_roll": s.get("staff_on_roll", 0),
            "wk1_participation_pct": s.get("wk1_participation_pct", 0.0),
            "wk2_participation_pct": s.get("wk2_participation_pct", 0.0),
            "wk3_participation_pct": s.get("wk3_participation_pct", 0.0),
            "wk4_participation_pct": s.get("wk4_participation_pct", 0.0),
            "monthly_avg_participation_pct": avg_part,
            "participation_multiplier": float(part_mult),
            "store_soh_orders": st_soh_orders,
            "store_soh_inv_value": st_soh_inv_val,
            "store_soh_pct": st_soh_pct,
            "soh_tolerance_pct": 10.0,
            "store_soh_penalty_pct": st_soh_penalty_pct,
            "soh_penalty_pct": st_soh_penalty_pct,
            "store_soh_multiplier": st_soh_mult,
            "store_total_hd_suborders": st_tot_hd_sub,
            "store_same_store_suborders": st_same_hd_sub,
            "store_same_store_pct": st_same_pct,
            "same_store_tolerance_pct": 5.0,
            "same_store_penalty_pct": st_same_pen_pct,
            "net_delivered_hd_orders": st_hd_orders,
            "orders_counted_for_rm": eligible_orders,
            "rm_rate_rs": rm_rate,
            "store_rm_incentive_rs": st_incentive,
        })

    return pd.DataFrame(rows)


def load_and_process_omni_orders_from_db(
    conn=None,
    gmv_min_threshold: float = 200.0,
    incentive_month: str | None = None,
    store_staff_roll: dict[str, int] | None = None,
    platform_filter: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load Omni Orders from MySQL and execute order-level filtering conditions."""
    own_conn = False
    if conn is None:
        conn = mysql.connector.connect(**DB_CONFIG)
        own_conn = True

    try:
        query = """
            SELECT orderid, suborderid, unique_item_id, suborder_state, gmv, selling_price,
                   payment_gateway, is_cod, warehouseid, store_code, sitecode, site_name, employee_code,
                   store, region, self_checkout, order_timestamp, order_commit_time,
                   order_confirm_time, invoicedate, delivery_rto_date, is_returned, cancel_reason,
                   inventory
            FROM one_click_omni_orders
            WHERE (self_checkout IS NULL OR LOWER(TRIM(self_checkout)) != 'true')
        """
        params = []
        if incentive_month:
            try:
                m_dt = pd.to_datetime(incentive_month)
                y = m_dt.year
                m = m_dt.month
                m_start = f"{y:04d}-{m:02d}-01 00:00:00"
                if m == 12:
                    m_end = f"{y+1:04d}-01-01 00:00:00"
                else:
                    m_end = f"{y:04d}-{m+1:02d}-01 00:00:00"
                query += " AND order_commit_time >= %s AND order_commit_time < %s"
                params = [m_start, m_end]
            except Exception:
                pass

        if platform_filter:
            query += " AND LOWER(TRIM(platform)) = LOWER(TRIM(%s))"
            params.append(platform_filter)

        omni_df = pd.read_sql(query, conn, params=params if params else None)
        return process_omni_orders(
            omni_df,
            gmv_min_threshold=gmv_min_threshold,
            incentive_month=incentive_month,
            store_staff_roll=store_staff_roll,
        )
    finally:
        if own_conn and conn:
            conn.close()


def load_and_process_all_1click_data(
    conn=None,
    gmv_min_threshold: float = 200.0,
    incentive_month: str | None = None,
    store_slabs: list[dict[str, Any]] | None = None,
    rm_slabs: list[dict[str, Any]] | None = None,
    soh_multiplier: Decimal | float = Decimal("1.00"),
    scheme_name: str = "1Click",
    platform_filter: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Execute full end-to-end 1-Click incentive pipeline:
      1. Load targets from one_click_monthly_store_target.
      2. Load and filter employees (Active + Notice Period, Store Master role overwrite, CSA/FM check, target lookup).
      3. Compute store staff on roll (Active + Notice employees per store).
      4. Load and process Omni Orders (delivered, non-COD, cross-store, order GMV >= 200, HD vs Self-Checkout for NE 1/NE 2, weekly participation).
      5. Merge employee records with delivered orders, Target vs. Achievement %, and net incentive payouts.
    """
    own_conn = False
    if conn is None:
        conn = mysql.connector.connect(**DB_CONFIG)
        own_conn = True

    try:
        target_df = pd.read_sql("SELECT * FROM one_click_monthly_store_target", conn)
        store_targets, region_targets = build_store_target_lookup(target_df)

        hris_df = pd.read_sql(
            """
            SELECT employee_code, employment_status, employee_name, designation_name, store, zone, joining_date
            FROM one_click_hris_ecom
            WHERE UPPER(TRIM(COALESCE(employment_status, ''))) NOT IN ('EXITED', 'EXIT', '')
            """,
            conn,
        )
        store_master_df = pd.read_sql("SELECT * FROM one_click_store_master", conn)
        prep_emp_df = filter_and_prepare_employees(hris_df, store_master_df, target_df)
        if own_conn and conn:
            try:
                conn.close()
            except Exception:
                pass
            conn = None

        # Compute store staff on roll (active + notice period staff per clean store key)
        store_staff_roll: dict[str, int] = {}
        if not hris_df.empty:
            active_mask = hris_df["employment_status"].apply(is_active_status)
            active_hris = hris_df[active_mask].copy()
            active_hris["_emp"] = active_hris["employee_code"].apply(clean_employee_code)
            active_hris["_st_clean"] = active_hris["store"].apply(clean_store_key)
            valid_active = active_hris[active_hris["_emp"].notna() & (active_hris["_st_clean"] != "")]
            store_staff_roll = valid_active.groupby("_st_clean")["_emp"].nunique().to_dict()

        if store_slabs is None or rm_slabs is None:
            db_store, db_rm = load_slabs_config(conn=conn)
            if store_slabs is None:
                store_slabs = db_store
            if rm_slabs is None:
                rm_slabs = db_rm

        # If scheme is 1ClickApp and platform_filter not explicitly set, filter for app_order
        if platform_filter is None and str(scheme_name).strip().lower().replace(" ", "").replace("_", "") in ("1clickapp", "app"):
            platform_filter = "app_order"

        sub_df, emp_orders_df, store_orders_df, reg_orders_df = load_and_process_omni_orders_from_db(
            conn=None,
            gmv_min_threshold=gmv_min_threshold,
            incentive_month=incentive_month,
            store_staff_roll=store_staff_roll,
            platform_filter=platform_filter,
        )
        merged_df = merge_employee_orders(
            prep_emp_df,
            emp_orders_df,
            store_orders_df,
            reg_orders_df,
            store_targets=store_targets,
            region_targets=region_targets,
            store_slabs=store_slabs,
            rm_slabs=rm_slabs,
            soh_multiplier=soh_multiplier,
        )
        return merged_df, emp_orders_df, store_orders_df, reg_orders_df
    finally:
        if own_conn and conn:
            conn.close()


def prepare_1click_display_df(
    merged_df: pd.DataFrame,
    month_name: str = "August 2026",
    store_slabs: list[dict[str, Any]] | None = None,
    rm_slabs: list[dict[str, Any]] | None = None,
    scheme_name: str = "1Click",
) -> pd.DataFrame:
    """
    Format calculated 1Click incentive records into the standard column format:
      Month | Scheme | Store Name | Zone | Region | Site Name |
      Emp Code | Emp Name | Designation | Date Of Joining | DOL |
      Target | Sale | Individual Sale | Ach% | SOH% | SSF% | Emp Status | Group/Desg |
      RM | SM | ASM | CSA | Eligible Amount | Payable Amount |
      Eligible/Not Eligible | Remarks
    """
    if merged_df is None or merged_df.empty:
        return pd.DataFrame(columns=[
            "Month", "Scheme", "Store Name", "Zone", "Region", "Site Name",
            "Emp Code", "Emp Name", "Designation", "Date Of Joining", "DOL",
            "Target", "Sale", "Individual Sale", "Ach%",
            "Overall Orders", "SOH Orders", "SOH%", "SSF Orders", "SSF%",
            "Emp Status", "Group/Desg",
            "RM", "SM", "ASM", "CSA", "Eligible Amount", "Payable Amount",
            "Eligible/Not Eligible", "Remarks",
        ])

    if store_slabs is None or rm_slabs is None:
        db_store, db_rm = load_slabs_config()
        if store_slabs is None:
            store_slabs = db_store
        if rm_slabs is None:
            rm_slabs = db_rm

    store_target_threshold = get_store_qualification_threshold(store_slabs)
    rm_regional_threshold = get_rm_qualification_threshold(rm_slabs)

    df = merged_df
    grp = df.get("designation_group", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    status = df.get("status", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    emp_status = df.get("employment_status", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    hris_desg = df.get("hris_designation", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    fin_desg = df.get("final_designation", pd.Series("", index=df.index)).fillna(hris_desg).astype(str).str.strip()
    fin_desg = np.where(fin_desg != "", fin_desg, hris_desg)

    zero_series = pd.Series(0.0, index=df.index)
    base_val = pd.to_numeric(df["base_incentive_rs"] if "base_incentive_rs" in df.columns else zero_series, errors="coerce").fillna(0.0).round(2)
    payout_val = pd.to_numeric(df["incentive_payout_rs"] if "incentive_payout_rs" in df.columns else zero_series, errors="coerce").fillna(0.0).round(2)
    ach_pct = pd.to_numeric(df["applicable_achievement_pct"] if "applicable_achievement_pct" in df.columns else zero_series, errors="coerce").fillna(0.0).round(2)
    target_val = pd.to_numeric(df["monthly_target"] if "monthly_target" in df.columns else zero_series, errors="coerce").fillna(0.0).round(2)
    soh_pct = pd.to_numeric(
        df["soh_pct"] if "soh_pct" in df.columns 
        else (df["store_soh_pct"] if "store_soh_pct" in df.columns else zero_series), 
        errors="coerce"
    ).fillna(0.0).round(2)
    ssf_pct = pd.to_numeric(
        df["ssf_pct"] if "ssf_pct" in df.columns 
        else (df["store_same_store_pct"] if "store_same_store_pct" in df.columns else zero_series), 
        errors="coerce"
    ).fillna(0.0).round(2)

    overall_orders = pd.to_numeric(df["overall_orders"] if "overall_orders" in df.columns else zero_series, errors="coerce").fillna(0).astype(int)
    soh_orders = pd.to_numeric(df["soh_orders"] if "soh_orders" in df.columns else zero_series, errors="coerce").fillna(0).astype(int)
    ssf_orders = pd.to_numeric(df["ssf_orders"] if "ssf_orders" in df.columns else zero_series, errors="coerce").fillna(0).astype(int)

    reg_ach_orders = pd.to_numeric(df["region_achievement_orders"] if "region_achievement_orders" in df.columns else zero_series, errors="coerce").fillna(0).astype(int)
    st_ach_orders = pd.to_numeric(df["store_achievement_orders"] if "store_achievement_orders" in df.columns else zero_series, errors="coerce").fillna(0).astype(int)
    emp_hd_orders = pd.to_numeric(df["employee_hd_orders"] if "employee_hd_orders" in df.columns else zero_series, errors="coerce").fillna(0).astype(int)

    # In the 'Sale' column: show overall net delivered sales achieved by the store (only ORDER_DELIVERED orders)
    # for all store staff (SM, ASM, CSA/FM, and associates), and region achievement orders for RM.
    sale_orders = np.where(
        grp == GROUP_RM,
        reg_ach_orders,
        st_ach_orders,
    )

    # In the 'Individual Sale' column: show individual employee delivered HD orders for associates (CSA/FM, etc.),
    # and 0 for SM, ASM, and RM.
    indiv_sale_orders = np.where(
        grp.isin([GROUP_SM, GROUP_ASM, GROUP_RM]),
        0,
        emp_hd_orders,
    )

    payout_orders = pd.to_numeric(df["payout_orders"] if "payout_orders" in df.columns else zero_series, errors="coerce").fillna(0)
    soh_pen_rs = pd.to_numeric(df["soh_penalty_rs"] if "soh_penalty_rs" in df.columns else zero_series, errors="coerce").fillna(0.0)
    same_pen_rs = pd.to_numeric(df["same_store_penalty_rs"] if "same_store_penalty_rs" in df.columns else zero_series, errors="coerce").fillna(0.0)

    rm_inc = np.where(grp == GROUP_RM, payout_val, 0.0)
    sm_inc = np.where(grp == GROUP_SM, payout_val, 0.0)
    asm_inc = np.where(grp == GROUP_ASM, payout_val, 0.0)
    csa_inc = np.where(grp == GROUP_CSA_FM, payout_val, 0.0)

    is_eligible = (status == STATUS_PROCEED) & (payout_val > 0.0)
    elig_status = np.where(is_eligible, "Eligible", "Not Eligible")

    # Vectorized remarks generation without 'rejected' or 'neglected'
    conds = [
        status == STATUS_REJECTED,
        status == STATUS_NEGLECTED,
        (grp == GROUP_RM) & is_eligible,
        (grp == GROUP_RM) & (~is_eligible) & (ach_pct < rm_regional_threshold),
        (grp == GROUP_RM) & (~is_eligible) & (base_val > 0) & (payout_val <= 0),
        (grp == GROUP_RM) & (~is_eligible),
        is_eligible & (soh_pen_rs > 0) & (same_pen_rs > 0),
        is_eligible & (soh_pen_rs > 0),
        is_eligible & (same_pen_rs > 0),
        is_eligible,
        (~is_eligible) & (ach_pct < store_target_threshold),
        (~is_eligible) & (payout_orders == 0),
        (~is_eligible) & (base_val > 0) & (payout_val <= 0),
    ]
    choices = [
        "Status '" + emp_status + "' is not Active/Notice",
        "Designation '" + hris_desg + "' not eligible for 1Click",
        f"Eligible (Meets Regional >= {rm_regional_threshold:.1f}% target & participation)",
        "Regional Achievement (" + ach_pct.astype(str) + f"%) < {rm_regional_threshold:.1f}% minimum threshold",
        "Incentive zeroed by penalties",
        "Regional achievement criteria not met",
        "Eligible (SOH and Same-store penalties applied)",
        "Eligible (SOH penalty applied)",
        "Eligible (Same-store penalty applied)",
        "Eligible",
        "Store Target Achievement (" + ach_pct.astype(str) + f"%) < {store_target_threshold:.1f}% minimum threshold",
        "No eligible delivered HD orders",
        "Incentive zeroed by penalties",
    ]
    remarks = np.select(conds, choices, default="Not Eligible")

    st_name = df.get("store_name", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    site_col = df.get("site_name", pd.Series("", index=df.index)).fillna("").astype(str).str.strip()
    site_display = np.where(site_col != "", site_col, st_name)

    return pd.DataFrame({
        "Month": month_name,
        "Scheme": scheme_name,
        "Store Name": st_name,
        "Zone": df.get("zone", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
        "Region": df.get("region", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
        "Site Name": site_display,
        "Emp Code": df.get("employee_code", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
        "Emp Name": df.get("employee_name", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
        "Designation": fin_desg,
        "Date Of Joining": df.get("date_of_joining", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
        "DOL": df.get("date_of_leaving", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
        "Target": target_val,
        "Sale": sale_orders,
        "Individual Sale": indiv_sale_orders,
        "Ach%": ach_pct,
        "Overall Orders": overall_orders,
        "SOH Orders": soh_orders,
        "SOH%": soh_pct,
        "SSF Orders": ssf_orders,
        "SSF%": ssf_pct,
        "Emp Status": emp_status,
        "Group/Desg": np.where(grp != "", grp, "Other"),
        "RM": rm_inc,
        "SM": sm_inc,
        "ASM": asm_inc,
        "CSA": csa_inc,
        "Eligible Amount": base_val,
        "Payable Amount": payout_val,
        "Eligible/Not Eligible": elig_status,
        "Remarks": remarks,
    })


def build_1click_excel_bytes(display_df: pd.DataFrame, sheet_name: str = "1Click") -> bytes:
    """Build downloadable Excel workbook with red header and autofilter for 1Click / 1ClickApp."""
    clean_sheet = str(sheet_name)[:31]
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        display_df.to_excel(writer, sheet_name=clean_sheet, index=False)
        ws = writer.book[clean_sheet]
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        from openpyxl.styles import PatternFill, Font, Alignment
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


# ==============================================================================
# 1CLICK CALCULATED RESULTS DATABASE PERSISTENCE
# ==============================================================================
RESULTS_TABLE_1CLICK = "one_click_calculated_results"


def _ensure_1click_results_table(cur) -> None:
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS `{RESULTS_TABLE_1CLICK}` (
            `id` INT AUTO_INCREMENT PRIMARY KEY,
            `month_name` VARCHAR(50) NOT NULL,
            `scheme` VARCHAR(50) DEFAULT '1Click',
            `store_name` VARCHAR(255) DEFAULT '',
            `zone` VARCHAR(150) DEFAULT '',
            `region` VARCHAR(150) DEFAULT '',
            `site_name` VARCHAR(255) DEFAULT '',
            `employee_code` VARCHAR(50) DEFAULT '',
            `employee_name` VARCHAR(255) DEFAULT '',
            `designation` VARCHAR(150) DEFAULT '',
            `date_of_joining` VARCHAR(50) DEFAULT '',
            `date_of_leaving` VARCHAR(50) DEFAULT '',
            `target` DECIMAL(15,2) DEFAULT 0.00,
            `sale` DECIMAL(15,2) DEFAULT 0.00,
            `individual_sale` DECIMAL(15,2) DEFAULT 0.00,
            `ach_pct` DECIMAL(10,2) DEFAULT 0.00,
            `overall_orders` INT DEFAULT 0,
            `soh_orders` INT DEFAULT 0,
            `soh_pct` DECIMAL(10,2) DEFAULT 0.00,
            `ssf_orders` INT DEFAULT 0,
            `ssf_pct` DECIMAL(10,2) DEFAULT 0.00,
            `employment_status` VARCHAR(50) DEFAULT '',
            `group_desg` VARCHAR(50) DEFAULT '',
            `rm_amount` DECIMAL(15,2) DEFAULT 0.00,
            `sm_amount` DECIMAL(15,2) DEFAULT 0.00,
            `asm_amount` DECIMAL(15,2) DEFAULT 0.00,
            `csa_amount` DECIMAL(15,2) DEFAULT 0.00,
            `eligible_amount` DECIMAL(15,2) DEFAULT 0.00,
            `payable_amount` DECIMAL(15,2) DEFAULT 0.00,
            `eligible_status` VARCHAR(50) DEFAULT '',
            `remarks` TEXT,
            `created_at` TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            KEY `idx_month` (`month_name`),
            KEY `idx_emp` (`employee_code`),
            KEY `idx_store` (`store_name`),
            KEY `idx_region` (`region`)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
    """)
    try:
        cur.execute(f"""
            SELECT COUNT(*) FROM information_schema.COLUMNS 
            WHERE TABLE_SCHEMA = DATABASE() 
              AND TABLE_NAME = '{RESULTS_TABLE_1CLICK}' 
              AND COLUMN_NAME = 'individual_sale'
        """)
        res = cur.fetchone()
        if res and res[0] == 0:
            cur.execute(f"ALTER TABLE `{RESULTS_TABLE_1CLICK}` ADD COLUMN `individual_sale` DECIMAL(15,2) DEFAULT 0.00 AFTER `sale`")
    except Exception:
        pass
    try:
        cur.execute(f"""
            SELECT COUNT(*) FROM information_schema.COLUMNS 
            WHERE TABLE_SCHEMA = DATABASE() 
              AND TABLE_NAME = '{RESULTS_TABLE_1CLICK}' 
              AND COLUMN_NAME = 'soh_pct'
        """)
        res = cur.fetchone()
        if res and res[0] == 0:
            cur.execute(f"ALTER TABLE `{RESULTS_TABLE_1CLICK}` ADD COLUMN `soh_pct` DECIMAL(10,2) DEFAULT 0.00 AFTER `ach_pct`")
    except Exception:
        pass
    try:
        cur.execute(f"""
            SELECT COUNT(*) FROM information_schema.COLUMNS 
            WHERE TABLE_SCHEMA = DATABASE() 
              AND TABLE_NAME = '{RESULTS_TABLE_1CLICK}' 
              AND COLUMN_NAME = 'ssf_pct'
        """)
        res = cur.fetchone()
        if res and res[0] == 0:
            cur.execute(f"ALTER TABLE `{RESULTS_TABLE_1CLICK}` ADD COLUMN `ssf_pct` DECIMAL(10,2) DEFAULT 0.00 AFTER `soh_pct`")
    except Exception:
        pass
    try:
        cur.execute(f"""
            SELECT COUNT(*) FROM information_schema.COLUMNS 
            WHERE TABLE_SCHEMA = DATABASE() 
              AND TABLE_NAME = '{RESULTS_TABLE_1CLICK}' 
              AND COLUMN_NAME = 'overall_orders'
        """)
        res = cur.fetchone()
        if res and res[0] == 0:
            cur.execute(f"ALTER TABLE `{RESULTS_TABLE_1CLICK}` ADD COLUMN `overall_orders` INT DEFAULT 0 AFTER `ach_pct`")
    except Exception:
        pass
    try:
        cur.execute(f"""
            SELECT COUNT(*) FROM information_schema.COLUMNS 
            WHERE TABLE_SCHEMA = DATABASE() 
              AND TABLE_NAME = '{RESULTS_TABLE_1CLICK}' 
              AND COLUMN_NAME = 'soh_orders'
        """)
        res = cur.fetchone()
        if res and res[0] == 0:
            cur.execute(f"ALTER TABLE `{RESULTS_TABLE_1CLICK}` ADD COLUMN `soh_orders` INT DEFAULT 0 AFTER `overall_orders`")
    except Exception:
        pass
    try:
        cur.execute(f"""
            SELECT COUNT(*) FROM information_schema.COLUMNS 
            WHERE TABLE_SCHEMA = DATABASE() 
              AND TABLE_NAME = '{RESULTS_TABLE_1CLICK}' 
              AND COLUMN_NAME = 'ssf_orders'
        """)
        res = cur.fetchone()
        if res and res[0] == 0:
            cur.execute(f"ALTER TABLE `{RESULTS_TABLE_1CLICK}` ADD COLUMN `ssf_orders` INT DEFAULT 0 AFTER `soh_pct`")
    except Exception:
        pass


def save_1click_results_to_db(display_df: pd.DataFrame, month_name: str, conn=None) -> bool:
    """Save calculated 1Click or 1ClickApp display dataframe to one_click_calculated_results table."""
    if display_df is None or display_df.empty:
        return False
    own_conn = False
    if conn is None:
        conn = mysql.connector.connect(**DB_CONFIG)
        own_conn = True
    try:
        cur = conn.cursor()
        _ensure_1click_results_table(cur)
        scheme_name = str(display_df["Scheme"].iloc[0]).strip() if not display_df.empty and "Scheme" in display_df.columns else "1Click"
        cur.execute(
            f"DELETE FROM `{RESULTS_TABLE_1CLICK}` WHERE `month_name` = %s AND (LOWER(TRIM(`scheme`)) = LOWER(TRIM(%s)) OR (LOWER(TRIM(%s)) = '1click' AND (`scheme` IS NULL OR TRIM(`scheme`) = '')))",
            (month_name, scheme_name, scheme_name),
        )

        insert_sql = f"""
            INSERT INTO `{RESULTS_TABLE_1CLICK}` (
                month_name, scheme, store_name, zone, region, site_name,
                employee_code, employee_name, designation, date_of_joining, date_of_leaving,
                target, sale, individual_sale, ach_pct, overall_orders, soh_orders, soh_pct, ssf_orders, ssf_pct, employment_status, group_desg,
                rm_amount, sm_amount, asm_amount, csa_amount,
                eligible_amount, payable_amount, eligible_status, remarks
            ) VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s
            )
        """
        rows_to_insert = []
        for r in display_df.itertuples(index=False):
            rows_to_insert.append((
                str(r[0]), str(r[1]), str(r[2]), str(r[3]), str(r[4]), str(r[5]),
                str(r[6]), str(r[7]), str(r[8]), str(r[9]), str(r[10]),
                float(r[11]), float(r[12]), float(r[13]), float(r[14]),
                int(r[15]), int(r[16]), float(r[17]), int(r[18]), float(r[19]),
                str(r[20]), str(r[21]),
                float(r[22]), float(r[23]), float(r[24]), float(r[25]),
                float(r[26]), float(r[27]), str(r[28]), str(r[29])
            ))
        from one_click_importer import clamp_records_to_table
        res_cols = [
            "month_name", "scheme", "store_name", "zone", "region", "site_name",
            "employee_code", "employee_name", "designation", "date_of_joining", "date_of_leaving",
            "target", "sale", "individual_sale", "ach_pct", "overall_orders", "soh_orders", "soh_pct", "ssf_orders", "ssf_pct", "employment_status", "group_desg",
            "rm_amount", "sm_amount", "asm_amount", "csa_amount",
            "eligible_amount", "payable_amount", "eligible_status", "remarks",
        ]
        rows_to_insert = clamp_records_to_table(cur, rows_to_insert, res_cols, RESULTS_TABLE_1CLICK)
        cur.executemany(insert_sql, rows_to_insert)
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        if own_conn and conn:
            conn.close()


_1CLICK_RESULTS_TABLE_ENSURED = False

def load_1click_summary_kpi_from_db(month_name: str, scheme_name: str = "1Click", conn=None) -> dict[str, Any] | None:
    """Instant lookup of 1Click / 1ClickApp KPI metrics (count, total, avg, eligible) directly from DB."""
    global _1CLICK_RESULTS_TABLE_ENSURED
    own_conn = False
    if conn is None:
        conn = mysql.connector.connect(**DB_CONFIG)
        own_conn = True
    try:
        cur = conn.cursor()
        if not _1CLICK_RESULTS_TABLE_ENSURED:
            try:
                _ensure_1click_results_table(cur)
                _1CLICK_RESULTS_TABLE_ENSURED = True
            except Exception:
                pass
        cur.execute(f"""
            SELECT 
                COUNT(*),
                COALESCE(SUM(payable_amount), 0.0),
                COALESCE(AVG(CASE WHEN ach_pct > 0 THEN ach_pct ELSE NULL END), 0.0),
                COALESCE(SUM(CASE WHEN eligible_status = 'Eligible' THEN 1 ELSE 0 END), 0)
            FROM `{RESULTS_TABLE_1CLICK}`
            WHERE `month_name` = %s
              AND (LOWER(TRIM(`scheme`)) = LOWER(TRIM(%s)) OR (LOWER(TRIM(%s)) = '1click' AND (`scheme` IS NULL OR TRIM(`scheme`) = '')))
        """, (month_name, scheme_name, scheme_name))
        row = cur.fetchone()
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


def load_1click_results_from_db(month_name: str, scheme_name: str = "1Click", conn=None) -> pd.DataFrame:
    """Fast load of precalculated 1Click / 1ClickApp display dataframe from database."""
    own_conn = False
    if conn is None:
        conn = mysql.connector.connect(**DB_CONFIG)
        own_conn = True
    try:
        cur = conn.cursor()
        _ensure_1click_results_table(cur)
        sql = f"""
            SELECT 
                month_name AS `Month`,
                scheme AS `Scheme`,
                store_name AS `Store Name`,
                zone AS `Zone`,
                region AS `Region`,
                site_name AS `Site Name`,
                employee_code AS `Emp Code`,
                employee_name AS `Emp Name`,
                designation AS `Designation`,
                date_of_joining AS `Date Of Joining`,
                date_of_leaving AS `DOL`,
                target AS `Target`,
                sale AS `Sale`,
                individual_sale AS `Individual Sale`,
                ach_pct AS `Ach%`,
                overall_orders AS `Overall Orders`,
                soh_orders AS `SOH Orders`,
                soh_pct AS `SOH%`,
                ssf_orders AS `SSF Orders`,
                ssf_pct AS `SSF%`,
                employment_status AS `Emp Status`,
                group_desg AS `Group/Desg`,
                rm_amount AS `RM`,
                sm_amount AS `SM`,
                asm_amount AS `ASM`,
                csa_amount AS `CSA`,
                eligible_amount AS `Eligible Amount`,
                payable_amount AS `Payable Amount`,
                eligible_status AS `Eligible/Not Eligible`,
                remarks AS `Remarks`
            FROM `{RESULTS_TABLE_1CLICK}`
            WHERE `month_name` = %s
              AND (LOWER(TRIM(`scheme`)) = LOWER(TRIM(%s)) OR (LOWER(TRIM(%s)) = '1click' AND (`scheme` IS NULL OR TRIM(`scheme`) = '')))
            ORDER BY `Emp Code`
        """
        df = pd.read_sql(sql, conn, params=(month_name, scheme_name, scheme_name))
        return df
    except Exception:
        return pd.DataFrame()
    finally:
        if own_conn and conn:
            conn.close()


# STREAMLIT DASHBOARD UI COMPONENT
# ==============================================================================
def render_slabs_editor_ui() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Render clean tables for Store Roles and RM slabs on the 1Click dashboard.
    - Checkbox positioned BEFORE count 0, 1...
    - Select column has blank heading and minimum possible width
    - Filters, toolbars, 3-dots, and corner bars hidden specifically for these tables
    - Confirm-before-delete functionality
    - Instant Reset button
    """
    # Hide hover toolbars, search/filter icons, 3-dots, and corner menus ONLY from these slabs tables
    st.markdown(
        """
        <style>
        /* Scoped strictly to 1Click Slabs tables */
        .one-click-slabs-container [data-testid="stElementToolbar"],
        .one-click-slabs-container .stElementToolbar,
        .one-click-slabs-container [data-testid="stDataFrameToolbar"],
        .one-click-slabs-container [data-testid="stDataEditorToolbar"],
        .one-click-slabs-container [data-testid="search-input"],
        .one-click-slabs-container [data-testid="search-close-button"],
        .one-click-slabs-container [data-testid="search-result-area"],
        .one-click-slabs-container [data-testid*="ColumnMenu"],
        .one-click-slabs-container [data-testid*="ActionMenu"],
        .one-click-slabs-container .dvn-header-menu,
        .one-click-slabs-container .dvn-corner,
        .one-click-slabs-container .dvn-header-menu-indicator,
        .one-click-slabs-container button[aria-label*="Search" i],
        .one-click-slabs-container button[aria-label*="Filter" i],
        .one-click-slabs-container button[aria-label*="Download" i],
        .one-click-slabs-container button[aria-label*="Fullscreen" i],
        [data-testid="stExpander"] [data-testid="stElementToolbar"],
        [data-testid="stExpander"] .stElementToolbar,
        [data-testid="stExpander"] [data-testid="stDataFrameToolbar"],
        [data-testid="stExpander"] [data-testid="stDataEditorToolbar"],
        [data-testid="stExpander"] [data-testid="search-input"],
        [data-testid="stExpander"] [data-testid="search-close-button"],
        [data-testid="stExpander"] [data-testid="search-result-area"],
        [data-testid="stExpander"] [data-testid*="ColumnMenu"],
        [data-testid="stExpander"] [data-testid*="ActionMenu"],
        [data-testid="stExpander"] .dvn-header-menu,
        [data-testid="stExpander"] .dvn-corner,
        [data-testid="stExpander"] .dvn-header-menu-indicator,
        [data-testid="stExpander"] button[aria-label*="Search" i],
        [data-testid="stExpander"] button[aria-label*="Filter" i],
        [data-testid="stExpander"] button[aria-label*="Download" i],
        [data-testid="stExpander"] button[aria-label*="Fullscreen" i] {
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

    if "one_click_slabs_version" not in st.session_state:
        st.session_state.one_click_slabs_version = 0

    if "one_click_store_slabs" not in st.session_state or "one_click_rm_slabs" not in st.session_state:
        saved_store, saved_rm = load_slabs_config()
        st.session_state.one_click_store_slabs = saved_store
        st.session_state.one_click_rm_slabs = saved_rm

    version = st.session_state.one_click_slabs_version

    with st.expander("📊 1Click Incentive Slabs & Rates (Click to view or edit)", expanded=True):
        st.markdown('<div class="one-click-slabs-container">', unsafe_allow_html=True)
        st.markdown("Configure achievement thresholds and ₹ per order rates")

        tab1, tab2 = st.tabs([
            "🏪 Store Roles Slabs (CSA/FM, SM, ASM)",
            "🗺️ Regional Manager (RM) Slabs",
        ])

        with tab1:
            store_records = st.session_state.one_click_store_slabs
            clean_store_data = []
            for idx, r in enumerate(store_records):
                clean_store_data.append({
                    "": bool(r.get("", r.get("Select", False))),
                    "#": idx,
                    "Achievement Slab": str(r.get("Achievement Slab", r.get("Slab Name", ""))),
                    "CSA /FM": float(r.get("CSA /FM", r.get("CSA/FM", 0.0))),
                    "SM": float(r.get("SM", 0.0)),
                    "ASM": float(r.get("ASM", 0.0)),
                })
            store_df = pd.DataFrame(clean_store_data)

            edited_store_df = st.data_editor(
                store_df,
                hide_index=True,
                num_rows="fixed",
                use_container_width=True,
                key=f"store_slabs_editor_v_{version}",
                column_config={
                    "": st.column_config.CheckboxColumn(" ", default=False, width=28),
                    "#": st.column_config.NumberColumn("#", help="Row number", disabled=True, width=32, format="%d"),
                    "Achievement Slab": st.column_config.TextColumn("Achievement Slab", required=True),
                    "CSA /FM": st.column_config.NumberColumn("CSA /FM", min_value=0.0, format="%.2f"),
                    "SM": st.column_config.NumberColumn("SM", min_value=0.0, format="%.2f"),
                    "ASM": st.column_config.NumberColumn("ASM", min_value=0.0, format="%.2f"),
                },
            )
            st.session_state.one_click_store_slabs = edited_store_df.to_dict("records")

            # Store Roles: Add Slab and Remove Slab buttons
            col_add, col_del, _ = st.columns([1.2, 1.4, 4])
            with col_add:
                if st.button("➕ Add Slab", key=f"add_store_slab_btn_{version}"):
                    st.session_state.one_click_store_slabs.append({
                        "": False,
                        "#": len(st.session_state.one_click_store_slabs),
                        "Achievement Slab": "New Slab",
                        "CSA /FM": 0.0,
                        "SM": 0.0,
                        "ASM": 0.0,
                    })
                    st.session_state.confirm_delete_store = False
                    st.session_state.store_delete_warn = None
                    st.session_state.one_click_slabs_version += 1
                    st.rerun()

            with col_del:
                if st.button("🗑️ Remove Slab", key=f"del_store_slab_btn_{version}"):
                    selected_rows = [r for r in st.session_state.one_click_store_slabs if bool(r.get("", r.get("Select", False)))]
                    if not selected_rows:
                        st.session_state.store_delete_warn = "Please check the box in front of the row you want to remove."
                        st.session_state.confirm_delete_store = False
                    else:
                        st.session_state.confirm_delete_store = True
                        st.session_state.store_delete_warn = None

            # Confirm delete dialog for Store Roles
            if st.session_state.get("confirm_delete_store"):
                selected_names = [
                    r.get("Achievement Slab", "Slab")
                    for r in st.session_state.one_click_store_slabs
                    if bool(r.get("", r.get("Select", False)))
                ]
                st.warning(f"⚠️ Are you sure you want to delete selected slab(s): **{', '.join(selected_names)}**?")
                c_y, c_n, _ = st.columns([1.2, 1.2, 4])
                with c_y:
                    if st.button("Confirm Delete", key=f"conf_del_store_{version}", type="primary"):
                        st.session_state.one_click_store_slabs = [
                            r for r in st.session_state.one_click_store_slabs if not bool(r.get("", r.get("Select", False)))
                        ]
                        st.session_state.confirm_delete_store = False
                        st.session_state.one_click_slabs_version += 1
                        st.rerun()
                with c_n:
                    if st.button("Cancel", key=f"cancel_del_store_{version}"):
                        st.session_state.confirm_delete_store = False
                        st.rerun()
            elif st.session_state.get("store_delete_warn"):
                st.info(st.session_state.store_delete_warn)

        with tab2:
            rm_records = st.session_state.one_click_rm_slabs
            clean_rm_data = []
            for idx, r in enumerate(rm_records):
                clean_rm_data.append({
                    "": bool(r.get("", r.get("Select", False))),
                    "#": idx,
                    "Achievement Slab": str(r.get("Achievement Slab", r.get("Slab Name", ""))),
                    "Incentive": float(r.get("Incentive", r.get("rate", 0.0))),
                })
            rm_df = pd.DataFrame(clean_rm_data)

            edited_rm_df = st.data_editor(
                rm_df,
                hide_index=True,
                num_rows="fixed",
                use_container_width=True,
                key=f"rm_slabs_editor_v_{version}",
                column_config={
                    "": st.column_config.CheckboxColumn(" ", default=False, width=28),
                    "#": st.column_config.NumberColumn("#", help="Row number", disabled=True, width=32, format="%d"),
                    "Achievement Slab": st.column_config.TextColumn("Achievement Slab", required=True),
                    "Incentive": st.column_config.NumberColumn("Incentive (Rs Per Order)", min_value=0.0, format="%.2f"),
                },
            )
            st.session_state.one_click_rm_slabs = edited_rm_df.to_dict("records")

            # RM Roles: Add Slab and Remove Slab buttons
            col_rm_add, col_rm_del, _ = st.columns([1.2, 1.4, 4])
            with col_rm_add:
                if st.button("➕ Add Slab", key=f"add_rm_slab_btn_{version}"):
                    st.session_state.one_click_rm_slabs.append({
                        "": False,
                        "#": len(st.session_state.one_click_rm_slabs),
                        "Achievement Slab": "New Slab",
                        "Incentive": 0.0,
                    })
                    st.session_state.confirm_delete_rm = False
                    st.session_state.rm_delete_warn = None
                    st.session_state.one_click_slabs_version += 1
                    st.rerun()

            with col_rm_del:
                if st.button("🗑️ Remove Slab", key=f"del_rm_slab_btn_{version}"):
                    selected_rm_rows = [r for r in st.session_state.one_click_rm_slabs if bool(r.get("", r.get("Select", False)))]
                    if not selected_rm_rows:
                        st.session_state.rm_delete_warn = "Please check the box in front of the row you want to remove."
                        st.session_state.confirm_delete_rm = False
                    else:
                        st.session_state.confirm_delete_rm = True
                        st.session_state.rm_delete_warn = None

            # Confirm delete dialog for RM Roles
            if st.session_state.get("confirm_delete_rm"):
                selected_rm_names = [
                    r.get("Achievement Slab", "Slab")
                    for r in st.session_state.one_click_rm_slabs
                    if bool(r.get("", r.get("Select", False)))
                ]
                st.warning(f"⚠️ Are you sure you want to delete selected slab(s): **{', '.join(selected_rm_names)}**?")
                c_rm_y, c_rm_n, _ = st.columns([1.2, 1.2, 4])
                with c_rm_y:
                    if st.button("Confirm Delete", key=f"conf_del_rm_{version}", type="primary"):
                        st.session_state.one_click_rm_slabs = [
                            r for r in st.session_state.one_click_rm_slabs if not bool(r.get("", r.get("Select", False)))
                        ]
                        st.session_state.confirm_delete_rm = False
                        st.session_state.one_click_slabs_version += 1
                        st.rerun()
                with c_rm_n:
                    if st.button("Cancel", key=f"cancel_del_rm_{version}"):
                        st.session_state.confirm_delete_rm = False
                        st.rerun()
            elif st.session_state.get("rm_delete_warn"):
                st.info(st.session_state.rm_delete_warn)

        # Bottom actions: Save and Reset
        c1, c2, _ = st.columns([1.5, 1.5, 3])
        with c1:
            if st.button("💾 Save Slabs Configuration", key=f"save_slabs_btn_{version}", use_container_width=True):
                clean_store = [{k: v for k, v in r.items() if k not in ("", "#", "Select")} for r in st.session_state.one_click_store_slabs]
                clean_rm = [{k: v for k, v in r.items() if k not in ("", "#", "Select")} for r in st.session_state.one_click_rm_slabs]
                ok = save_slabs_config(clean_store, clean_rm)
                if ok:
                    st.success("✅ Slabs configuration saved to database successfully!")
                else:
                    st.warning("⚠️ Saved to session state.")

        with c2:
            if st.button("↺ Reset to Defaults", key=f"reset_slabs_btn_{version}", use_container_width=True):
                reset_store, reset_rm = reset_slabs_config()
                st.session_state.one_click_store_slabs = reset_store
                st.session_state.one_click_rm_slabs = reset_rm
                st.session_state.confirm_delete_store = False
                st.session_state.confirm_delete_rm = False
                st.session_state.one_click_slabs_version += 1
                st.rerun()

        st.markdown('</div>', unsafe_allow_html=True)

    clean_store_return = [{k: v for k, v in r.items() if k not in ("", "#", "Select")} for r in st.session_state.one_click_store_slabs]
    clean_rm_return = [{k: v for k, v in r.items() if k not in ("", "#", "Select")} for r in st.session_state.one_click_rm_slabs]
    return clean_store_return, clean_rm_return
