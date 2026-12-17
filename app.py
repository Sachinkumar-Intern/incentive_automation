import hashlib
import hmac
import json
import os
import secrets
import subprocess
import threading
from io import BytesIO
from datetime import date, datetime, timedelta
from pathlib import Path

import mysql.connector
import pandas as pd
import streamlit as st

try:
    from st_aggrid import AgGrid, GridOptionsBuilder, GridUpdateMode, JsCode
    AGGRID_AVAILABLE = True
except ImportError:
    AGGRID_AVAILABLE = False

from phase3_runner import archive_uploaded_files, prepare_input_files, run_pipeline, summarize_results
from one_click_importer import render_one_click_importer, render_month_year_selector

from config import (
    DB_CONFIG,
    EXISTING_SCRIPTS,
    INPUT_DIR,
    OUTPUT_DIR,
    UPLOAD_DIR,
)

st.set_page_config(
    page_title="V MART | Performance Incentive",
    page_icon="💼",
    layout="wide",
    initial_sidebar_state="expanded",
)

# V MART brand logo used on the login page and sidebar navigation.
LOGO_PATH = Path(__file__).with_name("vmart_logo.png")
UNLIMITED_LOGO_PATH = Path(__file__).with_name("unlimited_logo.png")
LIMEROAD_LOGO_PATH = Path(__file__).with_name("limeroad_logo.png")

@st.cache_data(show_spinner=False)
def _logo_data_uri(path_str, crop_white=False):
    path = Path(path_str)
    if not path.exists():
        return None
    import base64
    image_bytes = path.read_bytes()
    if crop_white:
        try:
            from PIL import Image
            image = Image.open(BytesIO(image_bytes)).convert("RGBA")
            # Treat near-white pixels as background and trim the outer whitespace.
            pixels = image.load()
            for y in range(image.height):
                for x in range(image.width):
                    r, g, b, a = pixels[x, y]
                    if a > 0 and r >= 245 and g >= 245 and b >= 245:
                        pixels[x, y] = (255, 255, 255, 0)
            alpha = image.getchannel("A")
            bbox = alpha.getbbox()
            if bbox:
                image = image.crop(bbox)
            output = BytesIO()
            image.save(output, format="PNG")
            image_bytes = output.getvalue()
        except Exception:
            # Keep the original logo if Pillow is unavailable or image processing fails.
            pass
    return "data:image/png;base64," + base64.b64encode(image_bytes).decode("ascii")

vmart_logo_uri = _logo_data_uri(str(LOGO_PATH))
unlimited_logo_uri = _logo_data_uri(str(UNLIMITED_LOGO_PATH))
limeroad_logo_uri = _logo_data_uri(str(LIMEROAD_LOGO_PATH), crop_white=True)

# ============================================================
# VISUAL THEME (LIGHT THEME DEFAULT)
# ============================================================

def render_html(html_str: str, **kwargs) -> None:
    """Render HTML in Streamlit ensuring no lines have leading spaces that trigger markdown code blocks."""
    cleaned = "\n".join(line.strip() for line in html_str.strip().splitlines())
    st.markdown(cleaned, unsafe_allow_html=True)


def inject_custom_css():
    render_html(
        """
        <style>
            :root {
                --bg: #f4f6fb;
                --panel: #ffffff;
                --panel-2: #f8fafc;
                --border: rgba(100, 116, 139, .22);
                --text: #0f172a;
                --text-color: #0f172a;
                --muted: #475569;
                --blue: #2563eb;
                --cyan: #0284c7;
                --purple: #7c3aed;
                --pink: #db2777;
                --green: #10b981;
                --orange: #ea580c;
                --red: #ef4444;
            }

            .stApp {
                background:
                    radial-gradient(circle at 85% 8%, rgba(91, 55, 255, .05), transparent 26%),
                    radial-gradient(circle at 40% 0%, rgba(0, 188, 255, .04), transparent 24%),
                    #f4f6fb !important;
                color: #0f172a !important;
                font-size: 13.5px !important;
            }

            [data-testid="stMarkdownContainer"] p,
            [data-testid="stMarkdownContainer"] li {
                font-size: 13.5px;
            }
            [data-testid="stMarkdownContainer"] h2 {
                font-size: 20px !important;
            }
            [data-testid="stMarkdownContainer"] h3 {
                font-size: 17px !important;
            }
            [data-testid="stMarkdownContainer"] h4 {
                font-size: 14.5px !important;
            }

            [data-testid="stHeader"] {
                background: transparent !important;
            }

            [data-testid="stSidebar"] {
                background: linear-gradient(180deg, #ffffff 0%, #f8fafc 55%, #f1f5f9 100%) !important;
                border-right: 1px solid rgba(203, 213, 225, .80) !important;
            }

            [data-testid="stSidebar"] * {
                color: #0f172a;
            }

            [data-testid="stSidebar"] > div:first-child {
                padding-top: 1rem;
            }

            .block-container {
                padding-top: 1.4rem;
                padding-bottom: 3rem;
                max-width: 1800px;
            }

            .brand {
                padding: 4px 6px 12px 6px;
                border-bottom: 1px solid rgba(203, 213, 225, .80);
                margin-bottom: 10px;
            }

            .brand-title {
                font-size: 17px;
                line-height: 1.05;
                font-weight: 800;
                letter-spacing: -.4px;
                color: #0f172a !important;
            }

            .brand-subtitle {
                margin-top: 4px;
                color: #64748b !important;
                font-size: 11px;
            }

            .page-title {
                font-size: 32px;
                line-height: 1.08;
                font-weight: 800;
                letter-spacing: -0.9px;
                margin-bottom: 4px;
                color: #0f172a !important;
            }

            .page-subtitle {
                color: #475569 !important;
                font-size: 13.5px;
                margin-bottom: 14px;
            }

            .section-shell {
                border: 1px solid rgba(203, 213, 225, .90);
                border-radius: 18px;
                padding: 18px;
                margin: 18px 0 26px 0;
                background: #ffffff;
                box-shadow: 0 4px 20px rgba(0, 0, 0, .05);
            }

            .prerna-shell {
                border-color: rgba(124, 58, 237, .40);
                background: linear-gradient(145deg, #fdfbfe, #f5edff);
                box-shadow: 0 4px 20px rgba(124, 58, 237, .07);
            }

            .dhoom-shell {
                border-color: rgba(2, 132, 199, .40);
                background: linear-gradient(145deg, #fbfdfe, #ebf7ff);
                box-shadow: 0 4px 20px rgba(2, 132, 199, .07);
            }

            .section-title {
                font-size: 21px;
                font-weight: 800;
                margin: 0;
                color: #0f172a !important;
            }

            .section-caption {
                color: #64748b !important;
                font-size: 12px;
                margin-top: 3px;
                margin-bottom: 12px;
            }

            .section-icon {
                width: 46px;
                height: 46px;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                border-radius: 50%;
                font-size: 23px;
                margin-right: 10px;
                vertical-align: middle;
            }

            .prerna-icon {
                background: linear-gradient(135deg, #9d45ff, #5527ff);
                box-shadow: 0 0 20px rgba(117, 55, 255, .25);
                color: white;
            }

            .dhoom-icon {
                background: linear-gradient(135deg, #0ea5e9, #0284c7);
                box-shadow: 0 0 20px rgba(2, 132, 199, .25);
                color: white;
            }

            .kpi-card {
                border-radius: 13px;
                padding: 13px 15px 11px 15px;
                min-height: 98px;
                color: #0f172a !important;
                box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04), 0 1px 2px rgba(15, 23, 42, 0.02);
                border: 1px solid #e2e8f0;
                transition: all 0.22s cubic-bezier(0.4, 0, 0.2, 1);
                cursor: pointer;
                position: relative;
            }

            .kpi-card:hover {
                transform: translateY(-4px);
                box-shadow: 0 12px 24px rgba(15, 23, 42, 0.08), 0 4px 8px rgba(15, 23, 42, 0.04);
            }

            .kpi-blue {
                background: linear-gradient(180deg, #f0f6ff 0%, #e8f0fe 100%);
                border: 1px solid #c7d9f8;
                border-left: 4px solid #3b82f6;
            }
            .kpi-blue:hover {
                border-color: #3b82f6;
                background: linear-gradient(180deg, #ebf3ff 0%, #e0ecfd 100%);
            }

            .kpi-green {
                background: linear-gradient(180deg, #f0fdf9 0%, #e6f7f4 100%);
                border: 1px solid #b6e6df;
                border-left: 4px solid #4eb7a8;
            }
            .kpi-green:hover {
                border-color: #4eb7a8;
                background: linear-gradient(180deg, #e7faf6 0%, #ddf3ef 100%);
            }

            .kpi-purple {
                background: linear-gradient(180deg, #faf5ff 0%, #f3e8ff 100%);
                border: 1px solid #e9d5ff;
                border-left: 4px solid #8b5cf6;
            }
            .kpi-purple:hover {
                border-color: #8b5cf6;
                background: linear-gradient(180deg, #f5ebff 0%, #edd9ff 100%);
            }

            .kpi-orange {
                background: linear-gradient(180deg, #fffbf5 0%, #ffedd5 100%);
                border: 1px solid #fed7aa;
                border-left: 4px solid #f97316;
            }
            .kpi-orange:hover {
                border-color: #f97316;
                background: linear-gradient(180deg, #fff6eb 0%, #ffe4c2 100%);
            }

            .kpi-label {
                font-size: 10.5px;
                color: #64748b !important;
                font-weight: 700;
                letter-spacing: 0.4px;
                text-transform: uppercase;
            }

            .kpi-value {
                font-size: 19px;
                line-height: 1.15;
                font-weight: 800;
                margin-top: 4px;
                letter-spacing: -0.3px;
                color: #0f172a !important;
            }

            .kpi-foot {
                margin-top: 5px;
                color: #64748b !important;
                font-size: 10.5px;
                font-weight: 500;
            }

            .summary-title {
                font-size: 13px;
                font-weight: 750;
                margin: 1px 0 4px 0;
                color: #0f172a !important;
            }

            .record-title {
                font-size: 16px;
                font-weight: 750;
                margin: 14px 0 6px 0;
                color: #0f172a !important;
            }

            .record-count {
                color: #64748b !important;
                font-size: 12px;
                margin-bottom: 7px;
            }

            .status-pill {
                display: inline-block;
                padding: 5px 12px;
                border-radius: 999px;
                font-size: 11px;
                font-weight: 800;
                letter-spacing: .3px;
            }

            .success-box {
                border: 1px solid rgba(16, 185, 129, .40);
                background: rgba(16, 185, 129, .08);
                border-radius: 12px;
                padding: 10px 13px;
                color: #065f46;
            }

            .topbar-card {
                border: 1px solid rgba(37, 99, 235, .25);
                background: linear-gradient(135deg, #eff6ff, #f8fafc);
                border-radius: 14px;
                padding: 11px 14px;
                box-shadow: 0 2px 8px rgba(0,0,0,0.03);
                transition: all 0.22s cubic-bezier(0.4, 0, 0.2, 1);
                cursor: pointer;
            }
            .topbar-card:hover {
                transform: translateY(-3px);
                box-shadow: 0 10px 22px rgba(15, 23, 42, 0.08);
            }

            /* Seamless invisible overlay button for home scheme cards */
            div[class*="st-key-nav_card_"] {
                position: relative !important;
            }
            div[class*="st-key-nav_card_"] div[data-testid="stButton"],
            div[class*="st-key-btn_nav_"] {
                position: absolute !important;
                top: 0 !important;
                left: 0 !important;
                width: 100% !important;
                height: 100% !important;
                margin: 0 !important;
                padding: 0 !important;
                z-index: 10 !important;
            }
            div[class*="st-key-nav_card_"] div[data-testid="stButton"] button,
            div[class*="st-key-btn_nav_"] button {
                width: 100% !important;
                height: 100% !important;
                opacity: 0 !important;
                cursor: pointer !important;
                border: none !important;
                background: transparent !important;
                padding: 0 !important;
                margin: 0 !important;
            }
            div[class*="st-key-nav_card_"] div[data-testid="stButton"] button:hover,
            div[class*="st-key-btn_nav_"] button:hover {
                background: transparent !important;
                border: none !important;
            }
            div[class*="st-key-nav_card_"]:hover .topbar-card {
                transform: translateY(-3px);
                box-shadow: 0 10px 22px rgba(15, 23, 42, 0.08);
            }

            div[data-testid="stMetric"] {
                background: #ffffff !important;
                border: 1px solid #e2e8f0 !important;
                border-radius: 12px;
                padding: 8px 12px;
                box-shadow: 0 2px 6px rgba(0,0,0,0.04);
            }
            div[data-testid="stMetric"] label p {
                color: #475569 !important;
            }
            div[data-testid="stMetric"] div[data-testid="stMetricValue"] {
                color: #0f172a !important;
            }

            /* --- BUTTONS: LIGHT MODE (HIGH CONTRAST & VISIBLE LABELS) --- */
            /* Primary Button */
            button[kind="primary"],
            button[data-testid="baseButton-primary"] {
                background: linear-gradient(135deg, #2563eb, #1d4ed8) !important;
                color: #ffffff !important;
                border: 1px solid #1d4ed8 !important;
                border-radius: 10px !important;
                box-shadow: 0 2px 8px rgba(37, 99, 235, .25) !important;
            }
            button[kind="primary"] p,
            button[kind="primary"] span,
            button[kind="primary"] div,
            button[data-testid="baseButton-primary"] p,
            button[data-testid="baseButton-primary"] span,
            button[data-testid="baseButton-primary"] div {
                color: #ffffff !important;
                font-weight: 700 !important;
                font-size: 12.5px !important;
            }
            button[kind="primary"]:hover,
            button[data-testid="baseButton-primary"]:hover {
                background: linear-gradient(135deg, #1d4ed8, #1e40af) !important;
                border-color: #1e40af !important;
                color: #ffffff !important;
            }

            /* Secondary Button */
            button[kind="secondary"],
            button[data-testid="baseButton-secondary"],
            div[data-testid="stButton"] button:not([kind="primary"]),
            div[data-testid="stDownloadButton"] button:not([kind="primary"]),
            div[data-testid="stFormSubmitButton"] button:not([kind="primary"]) {
                background: #ffffff !important;
                color: #0f172a !important;
                border: 1px solid #cbd5e1 !important;
                border-radius: 10px !important;
                box-shadow: 0 1px 3px rgba(0,0,0,0.05) !important;
            }
            button[kind="secondary"] p,
            button[kind="secondary"] span,
            button[kind="secondary"] div,
            button[data-testid="baseButton-secondary"] p,
            button[data-testid="baseButton-secondary"] span,
            button[data-testid="baseButton-secondary"] div,
            div[data-testid="stButton"] button:not([kind="primary"]) p,
            div[data-testid="stDownloadButton"] button:not([kind="primary"]) p,
            div[data-testid="stFormSubmitButton"] button:not([kind="primary"]) p,
            div[data-testid="stPopover"] button p {
                color: #0f172a !important;
                font-weight: 650 !important;
                font-size: 12.5px !important;
            }
            button[data-baseweb="tab"] p {
                font-size: 13px !important;
            }
            button[kind="secondary"]:hover,
            button[data-testid="baseButton-secondary"]:hover,
            div[data-testid="stButton"] button:not([kind="primary"]):hover,
            div[data-testid="stDownloadButton"] button:not([kind="primary"]):hover {
                background: #f1f5f9 !important;
                border-color: #2563eb !important;
            }
            button[kind="secondary"]:hover p,
            button[data-testid="baseButton-secondary"]:hover p,
            div[data-testid="stButton"] button:not([kind="primary"]):hover p {
                color: #2563eb !important;
            }

            button:disabled,
            button[disabled] {
                opacity: 0.55 !important;
                cursor: not-allowed !important;
            }
            button:disabled p,
            button[disabled] p {
                color: #94a3b8 !important;
            }

            /* File Uploader button label & hide extra drag-and-drop instructions text */
            div[data-testid="stFileUploader"] button p,
            div[data-testid="stFileUploader"] button span {
                color: #0f172a !important;
                font-weight: 600 !important;
                font-size: 12.5px !important;
            }
            div[data-testid="stFileUploaderDropzoneInstructions"] {
                display: none !important;
            }
            div[data-testid="stFileUploaderDropzone"] {
                padding: 8px 12px !important;
                min-height: 0 !important;
            }

            /* Template Download Links under each Upload box (link only, no card/button box) */
            div[class*="st-key-dl_tpl_"],
            div[class*="st-key-emp_tracker_template_dl_btn"] {
                display: flex !important;
                justify-content: flex-end !important;
                width: 100% !important;
                margin-top: -10px !important;
                margin-bottom: 4px !important;
            }
            div[class*="st-key-dl_tpl_"] div[data-testid="stDownloadButton"],
            div[class*="st-key-emp_tracker_template_dl_btn"] div[data-testid="stDownloadButton"] {
                width: auto !important;
            }
            div[class*="st-key-dl_tpl_"] div[data-testid="stDownloadButton"] button,
            div[class*="st-key-emp_tracker_template_dl_btn"] div[data-testid="stDownloadButton"] button {
                background: transparent !important;
                border: none !important;
                box-shadow: none !important;
                border-radius: 0 !important;
                padding: 0 2px !important;
                min-height: 0 !important;
                height: auto !important;
                width: auto !important;
            }
            div[class*="st-key-dl_tpl_"] div[data-testid="stDownloadButton"] button p,
            div[class*="st-key-dl_tpl_"] div[data-testid="stDownloadButton"] button span,
            div[class*="st-key-emp_tracker_template_dl_btn"] div[data-testid="stDownloadButton"] button p,
            div[class*="st-key-emp_tracker_template_dl_btn"] div[data-testid="stDownloadButton"] button span {
                color: #8b0000 !important;
                font-size: 11.5px !important;
                font-weight: 600 !important;
                line-height: 1.2 !important;
            }
            div[class*="st-key-dl_tpl_"] div[data-testid="stDownloadButton"] button:hover,
            div[class*="st-key-emp_tracker_template_dl_btn"] div[data-testid="stDownloadButton"] button:hover {
                background: transparent !important;
                border: none !important;
                box-shadow: none !important;
            }
            div[class*="st-key-dl_tpl_"] div[data-testid="stDownloadButton"] button:hover p,
            div[class*="st-key-emp_tracker_template_dl_btn"] div[data-testid="stDownloadButton"] button:hover p {
                color: #b91c1c !important;
                text-decoration: underline !important;
            }

            .hierarchy-kpi-label {
                color: #64748b !important;
                font-size: 9px;
                line-height: 1.05;
                white-space: nowrap;
            }
            .hierarchy-kpi-value {
                color: #0f172a !important;
                font-size: 13px;
                line-height: 1.08;
                font-weight: 800;
                white-space: nowrap;
                overflow: visible;
                text-overflow: clip;
                letter-spacing: -0.15px;
                margin-top: 3px;
            }
            .admin-hierarchy-card button p {
                white-space: nowrap !important;
                overflow: hidden !important;
                text-overflow: ellipsis !important;
                font-size: 12px !important;
                font-weight: 800 !important;
                color: #0f172a !important;
            }
            .admin-hierarchy-card button {
                min-height: 30px !important;
                padding: 3px 7px !important;
            }

            [data-testid="stSidebar"] [role="radiogroup"] {
                gap: 2px !important;
            }
            [data-testid="stSidebar"] [role="radiogroup"] label {
                border: 1px solid rgba(203, 213, 225, .85) !important;
                border-radius: 6px !important;
                margin: 1px 0 !important;
                padding: 2px 7px !important;
                background: #ffffff !important;
                min-height: 28px !important;
                gap: 6px !important;
            }
            [data-testid="stSidebar"] [role="radiogroup"] label div[data-baseweb="radio"] {
                margin-right: 3px !important;
            }
            [data-testid="stSidebar"] [role="radiogroup"] label div[data-baseweb="radio"] > div {
                width: 13px !important;
                height: 13px !important;
            }
            [data-testid="stSidebar"] [role="radiogroup"] label div[data-baseweb="radio"] svg {
                width: 7px !important;
                height: 7px !important;
            }
            [data-testid="stSidebar"] [role="radiogroup"] label p {
                color: #0f172a !important;
                font-weight: 600 !important;
                font-size: 12.5px !important;
                line-height: 1.25 !important;
                margin: 0 !important;
            }
            [data-testid="stSidebar"] [role="radiogroup"] label:hover {
                background: #f1f5f9 !important;
                border-color: #2563eb !important;
            }

            /* Inputs & Dropdowns - High visibility with crisp borders in Light Mode */
            label[data-testid="stWidgetLabel"] p {
                color: #1e293b !important;
                font-weight: 650 !important;
                font-size: 13px !important;
            }
            div[data-testid="stCheckbox"] label p {
                color: #1e293b !important;
            }
            div[data-baseweb="input"] {
                border: 1.5px solid #94a3b8 !important;
                border-radius: 8px !important;
                background-color: #ffffff !important;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04) !important;
                transition: border-color 0.15s ease, box-shadow 0.15s ease !important;
            }
            div[data-baseweb="base-input"] {
                border: none !important;
                box-shadow: none !important;
                background-color: transparent !important;
            }
            div[data-baseweb="input"]:focus-within {
                border-color: #2563eb !important;
                box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.18) !important;
            }
            div[data-baseweb="base-input"]:focus-within {
                border: none !important;
                box-shadow: none !important;
            }
            div[data-baseweb="input"] input,
            div[data-baseweb="base-input"] input {
                color: #0f172a !important;
                font-size: 13.5px !important;
            }
            div[data-baseweb="select"] > div {
                border: 1.5px solid #94a3b8 !important;
                border-radius: 8px !important;
                background-color: #ffffff !important;
            }

            /* Container border wrapper */
            div[data-testid="stVerticalBlockBorderWrapper"] {
                background: #ffffff !important;
                border-color: #e2e8f0 !important;
                box-shadow: 0 4px 14px rgba(0,0,0,0.04);
            }

            div[data-testid="stModal"] > div,
            div[role="dialog"] {
                background: #ffffff !important;
                color: #0f172a !important;
            }
            div[data-testid="stModal"] h2,
            div[role="dialog"] h2 {
                color: #0f172a !important;
            }

            [data-testid="stDataFrame"] {
                border-radius: 6px;
                overflow: hidden;
                margin: 0 !important;
                border: 1px solid #e2e8f0;
            }
            [data-testid="stDataFrame"] [role="columnheader"] {
                font-size: 11px !important;
            }
            [data-testid="stDataFrame"] [role="gridcell"] {
                font-size: 11px !important;
            }
            .compact-table-gap {
                margin: 0 !important;
                padding: 0 !important;
            }

            /* Hide Streamlit top-right deploy button and three-dot MainMenu completely while preserving toolbar for sidebar toggle */
            #MainMenu,
            [data-testid="stMainMenu"],
            [data-testid="stAppDeployButton"],
            .stAppDeployButton,
            [data-testid="stToolbarActions"],
            header [data-testid="stToolbarActions"],
            [data-testid="stHeader"] [data-testid="stToolbarActions"],
            button[title="View app options"],
            button[title="Options"],
            [data-testid="stDecoration"],
            footer {
                display: none !important;
                visibility: hidden !important;
            }

            /* Ensure header and toolbar remain transparent and allow the sidebar expand/open button to be visible and clickable */
            header,
            [data-testid="stHeader"],
            [data-testid="stToolbar"] {
                background: transparent !important;
                visibility: visible !important;
                display: flex !important;
            }

            /* Sidebar Collapse (Close) and Expand (Open) Arrow Buttons */
            button[data-testid="stExpandSidebarButton"],
            [data-testid="stSidebarCollapseButton"] button,
            [data-testid="collapsedControl"] button,
            [data-testid="stSidebarCollapsedControl"] button,
            button[aria-label="Expand sidebar"],
            button[aria-label="Collapse sidebar"] {
                display: flex !important;
                visibility: visible !important;
                opacity: 1 !important;
                align-items: center !important;
                justify-content: center !important;
                background: #ffffff !important;
                border: 1.5px solid #cbd5e1 !important;
                border-radius: 8px !important;
                color: #0f172a !important;
                box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08) !important;
                cursor: pointer !important;
                transition: all 0.2s ease !important;
                min-width: 34px !important;
                min-height: 34px !important;
                width: 34px !important;
                height: 34px !important;
                padding: 0 !important;
            }

            button[data-testid="stExpandSidebarButton"]:hover,
            [data-testid="stSidebarCollapseButton"] button:hover,
            [data-testid="collapsedControl"] button:hover,
            [data-testid="stSidebarCollapsedControl"] button:hover,
            button[aria-label="Expand sidebar"]:hover,
            button[aria-label="Collapse sidebar"]:hover {
                background: #f1f5f9 !important;
                border-color: #2563eb !important;
                color: #2563eb !important;
                box-shadow: 0 4px 12px rgba(37, 99, 235, 0.20) !important;
                transform: scale(1.05) !important;
            }

            button[data-testid="stExpandSidebarButton"] svg,
            button[data-testid="stExpandSidebarButton"] span,
            [data-testid="stSidebarCollapseButton"] button svg,
            [data-testid="stSidebarCollapseButton"] button span,
            [data-testid="collapsedControl"] button svg,
            [data-testid="stSidebarCollapsedControl"] button svg {
                color: #0f172a !important;
                fill: #0f172a !important;
                font-size: 22px !important;
                line-height: 1 !important;
            }

            button[data-testid="stExpandSidebarButton"]:hover svg,
            button[data-testid="stExpandSidebarButton"]:hover span,
            [data-testid="stSidebarCollapseButton"] button:hover svg,
            [data-testid="stSidebarCollapseButton"] button:hover span {
                color: #2563eb !important;
                fill: #2563eb !important;
            }

            /* Floating expand arrow button position when navigation sidebar is closed */
            button[data-testid="stExpandSidebarButton"],
            [data-testid="collapsedControl"],
            [data-testid="stSidebarCollapsedControl"],
            div[data-testid="stToolbar"] > div:first-child button[data-testid="stExpandSidebarButton"] {
                position: fixed !important;
                top: 14px !important;
                left: 14px !important;
                z-index: 999999 !important;
                display: flex !important;
                visibility: visible !important;
                opacity: 1 !important;
            }

            /* All buttons: fully clickable across entire border & content area */
            button,
            button[kind="primary"],
            button[kind="secondary"],
            div[data-testid="stButton"] > button,
            div[data-testid="stDownloadButton"] > button,
            div[data-testid="stFormSubmitButton"] > button,
            div[data-testid="stPopover"] > button {
                cursor: pointer !important;
                box-sizing: border-box !important;
            }
            button *,
            div[data-testid="stButton"] button *,
            div[data-testid="stDownloadButton"] button *,
            div[data-testid="stFormSubmitButton"] button *,
            div[data-testid="stPopover"] button * {
                pointer-events: none !important;
                cursor: pointer !important;
            }

            /* Login Form: Teal Button & Crisp Input Border (Matching Reference) */
            div[data-testid="stForm"] button[kind="primary"],
            div[data-testid="stForm"] button[data-testid="baseButton-primary"] {
                background: linear-gradient(135deg, #4db6ac, #3b9e94) !important;
                background-color: #4db6ac !important;
                border: 1px solid #368f86 !important;
                color: #ffffff !important;
                font-weight: 700 !important;
                letter-spacing: 0.5px !important;
                box-shadow: 0 2px 6px rgba(77, 182, 172, .35) !important;
                border-radius: 6px !important;
                font-size: 13px !important;
                padding: 6px 16px !important;
            }
            div[data-testid="stForm"] button[kind="primary"] *,
            div[data-testid="stForm"] button[data-testid="baseButton-primary"] * {
                color: #ffffff !important;
                font-weight: 700 !important;
                letter-spacing: 0.5px !important;
                font-size: 13px !important;
            }
            div[data-testid="stForm"] button[kind="primary"]:hover,
            div[data-testid="stForm"] button[data-testid="baseButton-primary"]:hover {
                background: linear-gradient(135deg, #3fa399, #2e857c) !important;
                background-color: #3fa399 !important;
                border-color: #2e857c !important;
            }
            div[data-testid="stForm"] div[data-baseweb="input"] {
                border: 1px solid #f1f5f9 !important;
                border-radius: 8px !important;
                background-color: #f8fafc !important;
                box-shadow: none !important;
            }
            div[data-testid="stForm"] div[data-baseweb="base-input"] {
                border: none !important;
                box-shadow: none !important;
                background-color: transparent !important;
            }
            div[data-testid="stForm"] div[data-baseweb="input"]:hover {
                border-color: #cbd5e1 !important;
            }
            div[data-testid="stForm"] div[data-baseweb="input"]:focus-within {
                border-color: #4db6ac !important;
                box-shadow: 0 0 0 2px rgba(77, 182, 172, 0.20) !important;
            }
            div[data-testid="stForm"] div[data-baseweb="base-input"]:focus-within {
                border: none !important;
                box-shadow: none !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )


inject_custom_css()



# ============================================================
# ADMIN PAGE UI HELPERS
# ============================================================

def render_admin_kpi_cards(cards):
    cols = st.columns(len(cards), gap="medium")
    for col, (label, value, foot, css_class) in zip(cols, cards):
        with col:
            render_html(
                f"""
                <div class="kpi-card {css_class}" title="{label}: {value} • {foot}">
                    <div class="kpi-label">{label}</div>
                    <div class="kpi-value">{value}</div>
                    <div class="kpi-foot">{foot}</div>
                </div>
                """
            )


def role_badge(role):
    styles = {
        "ADMIN": ("#7a45ff", "Admin"),
        "1CLICK_ADMIN": ("#0ea5e9", "1Click Admin"),
        "ZONE": ("#16c784", "Zone"),
        "REGION": ("#16c6e8", "Region"),
        "STORE": ("#ff9f2f", "Store"),
        "VIEWER": ("#64748b", "Viewer"),
    }
    bg, label = styles.get(str(role).upper(), ("#64748b", str(role)))
    return f'<span style="display:inline-block;padding:5px 11px;border-radius:999px;background:{bg};color:#fff;font-size:11px;font-weight:800;">{label}</span>'


def active_badge(active):
    if active:
        return '<span style="display:inline-block;padding:5px 11px;border-radius:999px;background:#16c784;color:#fff;font-size:11px;font-weight:800;">ACTIVE</span>'
    return '<span style="display:inline-block;padding:5px 11px;border-radius:999px;background:#ff4d62;color:#fff;font-size:11px;font-weight:800;">INACTIVE</span>'


# ============================================================
# SECURITY
# ============================================================

PBKDF2_ITERATIONS = 310_000

_DB_POOL = None
_POOL_LOCK = threading.Lock()


def get_db_pool():
    global _DB_POOL
    if _DB_POOL is None:
        with _POOL_LOCK:
            if _DB_POOL is None:
                try:
                    import mysql.connector.pooling
                    pool_cfg = DB_CONFIG.copy()
                    if pool_cfg.get("host") in ("localhost", None, ""):
                        pool_cfg["host"] = "127.0.0.1"
                    _DB_POOL = mysql.connector.pooling.MySQLConnectionPool(
                        pool_name="app_conn_pool",
                        pool_size=10,
                        pool_reset_session=True,
                        **pool_cfg,
                    )
                except Exception:
                    _DB_POOL = False
    return _DB_POOL if _DB_POOL else None


def db_connection():
    pool = get_db_pool()
    if pool:
        try:
            return pool.get_connection()
        except Exception:
            pass
    conn_cfg = DB_CONFIG.copy()
    if conn_cfg.get("host") in ("localhost", None, ""):
        conn_cfg["host"] = "127.0.0.1"
    return mysql.connector.connect(**conn_cfg)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations, salt_hex, digest_hex = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except Exception:
        return False


def get_user(username: str):
    conn = db_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT user_id, username, display_name, password_hash, role, is_active
            FROM app_user
            WHERE username = %s
            """,
            (username.strip(),),
        )
        return cursor.fetchone()
    finally:
        conn.close()


def audit(user_id, action, details=""):
    conn = db_connection()
    try:
        cursor = conn.cursor()
        safe_uid = None
        if isinstance(user_id, int):
            cursor.execute("SELECT user_id FROM app_user WHERE user_id = %s", (user_id,))
            row = cursor.fetchone()
            if row:
                safe_uid = user_id
        cursor.execute(
            """
            INSERT INTO audit_log (user_id, action, details)
            VALUES (%s, %s, %s)
            """,
            (safe_uid, action, str(details)[:255]),
        )
        conn.commit()
    except Exception:
        # Never crash login or logout due to audit logging constraints
        pass
    finally:
        conn.close()


# ============================================================
# PERSISTENT SESSION MANAGEMENT (Across Page Refresh & Tabs)
# ============================================================

_SESSION_CACHE: dict[str, dict] = {}


def init_session_table():
    """Ensure app_sessions table exists in MySQL."""
    try:
        conn = db_connection()
        cur = conn.cursor()
        cur.execute("""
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
        cur.close()
        conn.close()
    except Exception:
        pass


def create_auth_session(user_dict: dict, days: int = 7) -> str:
    """Generate a secure session token, store in-memory and in MySQL."""
    token = secrets.token_hex(24)
    exp_dt = datetime.now() + timedelta(days=days)
    _SESSION_CACHE[token] = {
        "user": user_dict,
        "expires_at": exp_dt.timestamp(),
    }
    try:
        init_session_table()
        conn = db_connection()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO app_sessions (session_token, user_id, username, display_name, role, user_data, expires_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE user_data = VALUES(user_data), expires_at = VALUES(expires_at)
        """, (
            token,
            str(user_dict.get("user_id", "")),
            str(user_dict.get("username", "")),
            str(user_dict.get("display_name", "")),
            str(user_dict.get("role", "")),
            json.dumps(user_dict),
            exp_dt.strftime("%Y-%m-%d %H:%M:%S")
        ))
        conn.commit()
        cur.close()
        conn.close()
    except Exception:
        pass
    return token


def get_auth_session(token: str) -> dict | None:
    """Retrieve user object for a session token from memory or MySQL."""
    if not token:
        return None
    token = str(token).strip()
    now_ts = datetime.now().timestamp()
    if token in _SESSION_CACHE:
        entry = _SESSION_CACHE[token]
        if entry["expires_at"] > now_ts:
            return entry["user"]
        else:
            _SESSION_CACHE.pop(token, None)
    try:
        conn = db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT user_data, expires_at FROM app_sessions
            WHERE session_token = %s AND expires_at > NOW()
        """, (token,))
        row = cur.fetchone()
        cur.close()
        conn.close()
        if row and row.get("user_data"):
            raw_data = row["user_data"]
            u_data = json.loads(raw_data) if isinstance(raw_data, str) else raw_data
            exp_ts = row["expires_at"].timestamp() if hasattr(row["expires_at"], "timestamp") else now_ts + 86400
            _SESSION_CACHE[token] = {
                "user": u_data,
                "expires_at": exp_ts,
            }
            return u_data
    except Exception:
        pass
    return None


def destroy_auth_session(token: str):
    """Revoke a session token from memory and MySQL."""
    if not token:
        return
    token = str(token).strip()
    _SESSION_CACHE.pop(token, None)
    try:
        conn = db_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM app_sessions WHERE session_token = %s", (token,))
        conn.commit()
        cur.close()
        conn.close()
    except Exception:
        pass


def sync_session_cookie(token: str | None = None):
    """Clear legacy browser cookies to ensure every new browser visit requires explicit authentication."""
    try:
        import streamlit.components.v1 as components
        js = """
        <script>
        try {
            document.cookie = "st_auth=; path=/; max-age=0; expires=Thu, 01 Jan 1970 00:00:00 GMT; SameSite=Lax";
            if (window.parent && window.parent.document) {
                window.parent.document.cookie = "st_auth=; path=/; max-age=0; expires=Thu, 01 Jan 1970 00:00:00 GMT; SameSite=Lax";
            }
        } catch(e) {}
        </script>
        """
        components.html(js, height=0, width=0)
    except Exception:
        pass


def logout_user(user_id=None, audit_msg=""):
    """Completely log out user, clear session token, cookie, and reload to login screen."""
    auth_token = None
    try:
        auth_token = st.query_params.pop("auth", None)
    except Exception:
        pass
    if auth_token:
        destroy_auth_session(str(auth_token))
    sync_session_cookie(None)
    if user_id:
        audit(user_id, "LOGOUT", audit_msg)
    st.session_state.pop("user", None)
    st.session_state.pop("nav_radio_page", None)
    try:
        st.query_params.clear()
    except Exception:
        pass
    st.rerun()


def create_user(username, display_name, password, role):
    conn = db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO app_user
                (username, display_name, password_hash, role)
            VALUES
                (%s, %s, %s, %s)
            """,
            (username.strip(), display_name.strip(), hash_password(password), role),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def save_access(user_id, zones, regions):
    conn = db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM user_zone_access WHERE user_id = %s", (user_id,))
        cursor.execute("DELETE FROM user_region_access WHERE user_id = %s", (user_id,))
        for zone in zones:
            cursor.execute(
                "INSERT INTO user_zone_access (user_id, zone) VALUES (%s, %s)",
                (user_id, zone),
            )
        for region in regions:
            cursor.execute(
                "INSERT INTO user_region_access (user_id, region) VALUES (%s, %s)",
                (user_id, region),
            )
        conn.commit()
    finally:
        conn.close()


def list_users():
    conn = db_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT user_id, username, display_name, role, is_active, created_at
            FROM app_user
            ORDER BY username
            """
        )
        return cursor.fetchall()
    finally:
        conn.close()


def set_user_active(user_id, is_active):
    conn = db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE app_user SET is_active=%s WHERE user_id=%s",
            (bool(is_active), user_id),
        )
        conn.commit()
    finally:
        conn.close()


def delete_user(user_id):
    conn = db_connection()
    try:
        cursor = conn.cursor()
        # Keep historical upload records; remove the user relationship from them.
        cursor.execute("UPDATE upload_run SET uploaded_by=NULL WHERE uploaded_by=%s", (user_id,))
        cursor.execute("DELETE FROM app_user WHERE user_id=%s", (user_id,))
        conn.commit()
    finally:
        conn.close()


def get_access_values(user_id):
    conn = db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT zone FROM user_zone_access WHERE user_id = %s ORDER BY zone",
            (user_id,),
        )
        zones = [row[0] for row in cursor.fetchall()]
        cursor.execute(
            "SELECT region FROM user_region_access WHERE user_id = %s ORDER BY region",
            (user_id,),
        )
        regions = [row[0] for row in cursor.fetchall()]
        return zones, regions
    finally:
        conn.close()


# ============================================================
# DATA ACCESS
# ============================================================


def get_allowed_filters(user):
    role = str(user.get("role", "")).upper()

    if role in {"ADMIN", "VIEWER"}:
        return {"zones": None, "regions": None, "store_ids": None}

    conn = db_connection()
    try:
        cursor = conn.cursor()

        if role == "ZONE":
            cursor.execute(
                "SELECT zone FROM user_zone_access WHERE user_id = %s",
                (user["user_id"],),
            )
            zones = [r[0] for r in cursor.fetchall()]
            return {"zones": zones, "regions": None, "store_ids": None}

        if role == "REGION":
            cursor.execute(
                "SELECT region FROM user_region_access WHERE user_id = %s",
                (user["user_id"],),
            )
            regions = [r[0] for r in cursor.fetchall()]
            return {"zones": None, "regions": regions, "store_ids": None}

        if role == "STORE":
            cursor.execute(
                "SELECT store_id FROM user_store_access WHERE user_id = %s",
                (user["user_id"],),
            )
            store_ids = [r[0] for r in cursor.fetchall()]
            return {"zones": None, "regions": None, "store_ids": store_ids}

        return {"zones": [], "regions": None, "store_ids": None}
    finally:
        conn.close()


@st.cache_data(ttl=300, show_spinner=False)
def get_scheme_table_version(month_value, scheme_code) -> str:
    try:
        conn = db_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT MAX(ic.calculated_at)
            FROM incentive_calculation ic
            INNER JOIN incentive_scheme s ON s.scheme_id = ic.scheme_id
            WHERE ic.incentive_month = %s AND s.scheme_code = %s
            """,
            (month_value, scheme_code),
        )
        row = cur.fetchone()
        conn.close()
        return str(row[0]) if row and row[0] else ""
    except Exception:
        return ""


@st.cache_data(ttl=300, show_spinner=False)
def _load_result_data_impl(month_value, scheme_code, allowed, version):
    conn = db_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        where = ["ic.incentive_month = %s", "s.scheme_code = %s"]
        params = [month_value, scheme_code]

        if allowed["zones"] is not None:
            if not allowed["zones"]:
                return pd.DataFrame()
            placeholders = ",".join(["%s"] * len(allowed["zones"]))
            where.append(f"UPPER(TRIM(em.zone)) IN ({placeholders})")
            params.extend([str(value).strip().upper() for value in allowed["zones"]])

        if allowed["regions"] is not None:
            if not allowed["regions"]:
                return pd.DataFrame()
            placeholders = ",".join(["%s"] * len(allowed["regions"]))
            where.append(f"UPPER(TRIM(em.region)) IN ({placeholders})")
            params.extend([str(value).strip().upper() for value in allowed["regions"]])

        if allowed.get("store_ids") is not None:
            if not allowed["store_ids"]:
                return pd.DataFrame()
            placeholders = ",".join(["%s"] * len(allowed["store_ids"]))
            where.append(f"ic.store_id IN ({placeholders})")
            params.extend(allowed["store_ids"])

        sql = f"""
            SELECT
                ic.incentive_month AS `Incentive Month`,
                s.scheme_code AS `Scheme`,
                ic.work_type AS `Work Type`,
                em.employee_type AS `Employee Type`,
                em.employee_code AS `Employee Code`,
                em.employee_name AS `Employee Name`,
                em.designation AS `Designation`,
                em.grade AS `Grade`,
                em.date_of_joining AS `DOJ`,
                em.date_of_leaving AS `DOL`,
                em.store_name AS `Store Name`,
                em.zone AS `Zone`,
                em.region AS `Region`,
                sm.doo AS `DOO`,
                sm.store_type AS `Store Type`,
                COALESCE(ic.store_grade, sm.store_grade) AS `Store Grade`,
                CASE
                    WHEN s.scheme_code = 'PRERNA' THEN COALESCE(ega.ga_alias, '')
                    ELSE ''
                END AS `GA`,
                COALESCE(
                    NULLIF(TRIM(ic.ga_group), ''),
                    CASE UPPER(TRIM(em.designation))
                        WHEN 'FMCG-PURCHASER' THEN 'FMCG'
                        WHEN 'FMCG PURCHASER' THEN 'FMCG'
                        WHEN 'FLOOR MANAGER' THEN 'FM'
                        WHEN 'ASSOCIATE' THEN 'GA'
                        WHEN 'RETAIL TRAINEE ASSOCIATE' THEN 'GA'
                        WHEN 'ASSOCIATE SLP' THEN 'GA'
                        ELSE 'Admin'
                    END
                ) AS `GA Group`,
                ic.present_days AS `Attendance`,
                ic.actual_amount AS `Net Sale`,
                ic.target_amount AS `Target`,
                ic.achievement_percent AS `Achievement %`,
                ic.final_incentive AS `Incentive To Be Paid`,
                ic.eligibility_status AS `Eligibility`,
                ic.rejection_reason AS `Rejection Reason`,
                '' AS `Group`,
                '' AS `Achievement Basis`,
                ic.present_days AS `Paid Days`,
                ic.target_amount AS `Target Amount`,
                ic.actual_amount AS `Actual Amount`,
                ic.eligibility_status AS `Eligibility Status`
            FROM incentive_calculation ic
            INNER JOIN employee_master em
                ON em.employee_id = ic.employee_id
            INNER JOIN incentive_scheme s
                ON s.scheme_id = ic.scheme_id
            LEFT JOIN store_master sm
                ON sm.store_id = ic.store_id
            LEFT JOIN employee_ga_assignment ega
                ON ega.employee_id = ic.employee_id
                AND ega.assignment_month = ic.incentive_month
            WHERE {" AND ".join(where)}
            ORDER BY em.employee_code
        """
        cursor.execute(sql, params)
        return pd.DataFrame(cursor.fetchall())
    finally:
        conn.close()


def load_result_data(month_value, scheme_code, allowed):
    version = get_scheme_table_version(month_value, scheme_code)
    return _load_result_data_impl(month_value, scheme_code, allowed, version)


@st.cache_data(ttl=300, show_spinner=False)
def get_months():
    conn = db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SHOW TABLES")
        existing_tables = {r[0].lower() for r in cursor.fetchall()}

        subqueries = []
        if 'upload_run' in existing_tables:
            subqueries.append(
                "SELECT incentive_month AS month_date, MAX(updated_at) AS last_run FROM upload_run WHERE status = 'COMPLETED' GROUP BY incentive_month"
            )
        if 'one_click_calculated_results' in existing_tables:
            subqueries.append(
                "SELECT STR_TO_DATE(CONCAT('01 ', month_name), '%d %M %Y') AS month_date, MAX(created_at) AS last_run FROM one_click_calculated_results GROUP BY month_name"
            )
        if 'incentive_calculation' in existing_tables:
            subqueries.append(
                "SELECT incentive_month AS month_date, MAX(calculated_at) AS last_run FROM incentive_calculation GROUP BY incentive_month"
            )
        if 'snapup_calculated_results' in existing_tables:
            subqueries.append(
                "SELECT STR_TO_DATE(CONCAT('01 ', month_name), '%d %M %Y') AS month_date, MAX(created_at) AS last_run FROM snapup_calculated_results GROUP BY month_name"
            )
        if 'one_click_app_store_wise' in existing_tables:
            subqueries.append(
                "SELECT STR_TO_DATE(CONCAT('01 ', month_name), '%d %M %Y') AS month_date, MAX(created_at) AS last_run FROM one_click_app_store_wise GROUP BY month_name"
            )
        if 'employee_tracker_uploads' in existing_tables:
            subqueries.append(
                "SELECT month_date, MAX(created_at) AS last_run FROM employee_tracker_uploads WHERE month_date IS NOT NULL GROUP BY month_date"
            )

        if subqueries:
            union_sql = " UNION ALL ".join(subqueries)
            query = f"""
                SELECT month_date
                FROM ({union_sql}) AS all_runs
                WHERE month_date IS NOT NULL
                GROUP BY month_date
                ORDER BY month_date DESC
            """
            cursor.execute(query)
            rows = [r[0] for r in cursor.fetchall() if r[0] is not None]
            if rows:
                rows.sort(
                    key=lambda d: d.date() if isinstance(d, datetime) else d,
                    reverse=True,
                )
                return rows

        if 'incentive_calculation' in existing_tables:
            cursor.execute(
                """
                SELECT DISTINCT incentive_month
                FROM incentive_calculation
                ORDER BY incentive_month DESC
                """
            )
            return [r[0] for r in cursor.fetchall() if r[0] is not None]
        return []
    except Exception:
        return []
    finally:
        conn.close()


def get_latest_run_month_str():
    months = get_months()
    return months[0].strftime("%B %Y") if months else "August 2026"


# ============================================================
# UPLOAD VALIDATION
# ============================================================

FILE_DEFINITIONS = {
    "Employee Master": {
        "key": "employee_master",
        "required": [
            "Employee Type", "Employee Code", "Employee Name",
            "Grade", "Designation", "Date Of joining", "Date Of Leaving",
            "Zone", "Region", "Store Name",
        ],
        "filename": "employee_master.xlsx",
    },
    "Attendance": {
        "key": "attendance",
        "required": [
            "Employee Code", "Designation", "Employee Name", "LV", "A", "WO",
            "HD", "HL", "P", "Total Days", "Paid Days",
        ],
        "filename": "attendance.xlsx",
    },
    "Store Master": {
        "key": "store_master",
        "required": [
            "Store Name", "REGION", "Zone", "Store Type", "DOO", "Store Grade",
        ],
        "filename": "store_master.xlsx",
    },
    "Monthly GA Assignment": {
        "key": "monthly_ga",
        "required": ["Employee Code", "Employee Name", "GA"],
        "filename": "monthly_ga_assignment.xlsx",
    },
    "SOUTH Sales": {
        "key": "south_sales",
        "required": ["Region", "Store Name", "Net Sales", "Target", "Achievement %"],
        "filename": "south_sales.xlsx",
    },
    "GA-wise Sales": {
        "key": "ga_sales",
        "required": [
            "Store Name", "GA Master.Group Alias", "Net Sales", "Target", "Achievement %",
        ],
        "filename": "ga_wise_sales.xlsx",
    },
}


def validate_uploaded_file(uploaded_file, required_columns):
    if uploaded_file is None:
        return False, "File not selected.", None
    suffix = Path(uploaded_file.name).suffix.lower()
    if suffix not in {".xlsx", ".xls", ".xlsm", ".csv"}:
        return False, "Only Excel/CSV files are allowed.", None
    try:
        if suffix == ".csv":
            df = pd.read_csv(uploaded_file, nrows=5)
        else:
            df = pd.read_excel(uploaded_file, nrows=5)
        df.columns = [str(c).strip() for c in df.columns]
        missing = [c for c in required_columns if c not in df.columns]
        if missing:
            return False, f"Missing required columns: {', '.join(missing)}", list(df.columns)
        return True, "Header validation passed.", list(df.columns)
    except Exception as exc:
        return False, f"Could not read file: {exc}", None


def save_uploaded_file(uploaded_file, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(uploaded_file.getbuffer())


# ============================================================
# DASHBOARD HELPERS
# ============================================================


def kpis(df):
    if df.empty:
        return 0, 0.0, 0.0, 0

    eligible = df["Eligibility Status"].astype(str).str.upper().eq("ELIGIBLE").sum()
    total = pd.to_numeric(df["Incentive To Be Paid"], errors="coerce").fillna(0).sum()
    achievement = pd.to_numeric(df["Achievement %"], errors="coerce").fillna(0)
    return len(df), float(total), float(achievement.mean()), int(eligible)


def make_zone_summary(df):
    if df.empty:
        return pd.DataFrame(columns=["Zone", "Employees", "Incentive", "Avg Achievement", "Eligible"])

    temp = df.copy()
    temp["Incentive To Be Paid"] = pd.to_numeric(temp["Incentive To Be Paid"], errors="coerce").fillna(0)
    temp["Achievement %"] = pd.to_numeric(temp["Achievement %"], errors="coerce").fillna(0)
    temp["Eligible Flag"] = temp["Eligibility Status"].astype(str).str.upper().eq("ELIGIBLE").astype(int)

    summary = (
        temp.groupby("Zone", dropna=False)
        .agg(
            Employees=("Employee Code", "count"),
            Incentive=("Incentive To Be Paid", "sum"),
            Avg_Achievement=("Achievement %", "mean"),
            Eligible=("Eligible Flag", "sum"),
        )
        .reset_index()
        .rename(columns={"Avg_Achievement": "Avg Achievement"})
    )

    total_row = pd.DataFrame(
        [{
            "Zone": "TOTAL",
            "Employees": int(summary["Employees"].sum()),
            "Incentive": float(summary["Incentive"].sum()),
            "Avg Achievement": float(temp["Achievement %"].mean()),
            "Eligible": int(summary["Eligible"].sum()),
        }]
    )
    return pd.concat([summary, total_row], ignore_index=True)


def format_zone_summary(df):
    if df.empty:
        return df
    styled = df.style.format({
        "Employees": "{:,.0f}",
        "Incentive": "₹{:,.0f}",
        "Avg Achievement": "{:.2f}%",
        "Eligible": "{:,.0f}",
    })
    return styled


def render_kpi_cards(df, scheme_code):
    count, total, _, eligible = kpis(df)

    # Keep the top-card achievement on the same basis as the hierarchy cards:
    # Store = sales/target; Zone/Region = eligible employees / employee records.
    if not df.empty and "Store Name" in df.columns:
        store_count = df["Store Name"].dropna().astype(str).str.strip().str.upper().replace("", pd.NA).dropna().nunique()
    else:
        store_count = 0

    if store_count == 1 and {"Target Amount", "Actual Amount"}.issubset(df.columns):
        sales = df[["Target Amount", "Actual Amount"]].copy()
        sales["Target Amount"] = pd.to_numeric(sales["Target Amount"], errors="coerce").fillna(0.0)
        sales["Actual Amount"] = pd.to_numeric(sales["Actual Amount"], errors="coerce").fillna(0.0)
        sales = sales.drop_duplicates()
        target = float(sales["Target Amount"].sum())
        actual = float(sales["Actual Amount"].sum())
        avg = (actual / target) * 100.0 if target > 0 else 0.0
    else:
        avg = (float(eligible) / float(count)) * 100.0 if count > 0 else 0.0

    cards = [
        ("Employees", f"{count:,}", "Active records", "kpi-blue"),
        ("Incentive", f"₹{total:,.0f}", "Final incentive", "kpi-green"),
        ("Avg Achievement", f"{avg:.2f}%", "Average achievement", "kpi-purple"),
        ("Eligible", f"{eligible:,}", "Eligible employees", "kpi-orange"),
    ]
    cols = st.columns(4, gap="medium")
    for col, (label, value, foot, css) in zip(cols, cards):
        with col:
            render_html(
                f"""
                <div class="kpi-card {css}" title="{label}: {value} • {foot}">
                    <div class="kpi-label">{label}</div>
                    <div class="kpi-value">{value}</div>
                    <div class="kpi-foot">{foot}</div>
                </div>
                """
            )


def render_zone_summary(df, scheme_code):
    st.markdown(
        f'<div class="summary-title">📊 {scheme_code} Zone Summary</div>',
        unsafe_allow_html=True,
    )
    summary = make_zone_summary(df)
    st.dataframe(
        format_zone_summary(summary),
        use_container_width=True,
        hide_index=True,
        row_height=24,
        height=min(320, 42 + max(1, len(summary)) * 42),
        column_config={
            "Zone": st.column_config.TextColumn("Zone", width="medium"),
            "Employees": st.column_config.NumberColumn("Employees", format="%d"),
            "Incentive": st.column_config.NumberColumn("Incentive", format="₹%.0f"),
            "Avg Achievement": st.column_config.NumberColumn("Avg Achievement", format="%.2f%%"),
            "Eligible": st.column_config.NumberColumn("Eligible", format="%d"),
        },
    )


def _aggrid_badge_renderer():
    return JsCode(
        """
        function(params) {
            if (!params.value) return '';
            const v = String(params.value).toUpperCase();
            const ok = v === 'ELIGIBLE';
            const bg = ok ? '#16c784' : '#ff4d62';
            return `<span style="display:inline-block;padding:4px 11px;border-radius:999px;background:${bg};color:#fff;font-weight:800;font-size:11px;letter-spacing:.2px;">${params.value}</span>`;
        }
        """
    )


def _aggrid_zone_renderer():
    return JsCode(
        """
        function(params) {
            if (!params.value) return '';
            const palette = ['#247cff','#13b87b','#ff9d27','#7a45ff','#16c6e8'];
            let h = 0;
            for (let i=0; i<String(params.value).length; i++) h = (h * 31 + String(params.value).charCodeAt(i)) >>> 0;
            const bg = palette[h % palette.length];
            return `<span style="display:inline-block;padding:4px 10px;border-radius:999px;background:${bg};color:#fff;font-weight:750;font-size:11px;">${params.value}</span>`;
        }
        """
    )


def render_records_grid(df, scheme_code, key_suffix):
    # Keep the same employee-result columns, but hide hierarchy columns that
    # are unnecessary for the logged-in user's scope.
    role = str(st.session_state.user.get("role", "")).upper()

    if role in {"ADMIN", "VIEWER"}:
        # Excel-like requested column order for ADMIN and VIEWER on both
        # PRERNA and DHOOM scheme pages. KPI cards are not affected.
        display_columns = [
            "Incentive Month", "Scheme", "Work Type", "Employee Type",
            "Employee Code", "Employee Name", "Designation", "Grade",
            "DOJ", "DOL", "Store Name", "Zone", "Region", "DOO",
            "Store Type", "Store Grade", "Attendance",
            "Net Sale", "Target", "Achievement %", "Incentive To Be Paid",
            "Eligibility", "Rejection Reason",
        ]
        # GA and GA Group apply only to PRERNA, not DHOOM.
        if scheme_code == "PRERNA":
            ga_insert_at = display_columns.index("Attendance")
            display_columns[ga_insert_at:ga_insert_at] = ["GA", "GA Group"]
    else:
        display_columns = [
            "Employee Name", "Employee Code", "DOJ",
            "Store Name", "Zone", "Region",
            "Designation", "Grade", "Employee Type", "Work Type", "Paid Days",
            "Achievement %", "Incentive To Be Paid", "Eligibility Status",
            "Rejection Reason", "NAPS Continuation", "Old Employee Code(s)",
        ]

    # Hide the user's own scope and all levels above it inside the employee
    # table. Lower-level information remains available where applicable.
    if role == "ZONE":
        hidden_hierarchy_columns = {"Zone"}
    elif role == "REGION":
        hidden_hierarchy_columns = {"Zone", "Region"}
    elif role == "STORE":
        hidden_hierarchy_columns = {"Zone", "Region", "Store Name"}
    else:
        # ADMIN and VIEWER can see the complete hierarchy columns.
        hidden_hierarchy_columns = set()

    display_columns = [
        column for column in display_columns
        if column not in hidden_hierarchy_columns
    ]

    # GA and GA Group are PRERNA-only columns. DHOOM is South-zone based
    # and does not need these columns.
    if scheme_code == "PRERNA" and role not in {"ADMIN", "VIEWER"}:
        display_columns.extend(["GA", "GA Group"])

    available = [c for c in display_columns if c in df.columns]
    grid_df = df[available].copy()

    for date_column in ["Incentive Month", "DOJ", "DOL", "DOO"]:
        if date_column in grid_df.columns:
            grid_df[date_column] = pd.to_datetime(
                grid_df[date_column], errors="coerce"
            ).dt.strftime("%d-%m-%Y").fillna("")

    for column in ["Paid Days", "Attendance", "Net Sale", "Target", "Achievement %", "Incentive To Be Paid"]:
        if column in grid_df.columns:
            grid_df[column] = pd.to_numeric(
                grid_df[column], errors="coerce"
            ).fillna(0)

    # Prevent None/NaN values from producing blank-looking cells in the
    # important text columns while preserving the actual database values.
    text_columns = [
        "Employee Code","Employee Name", "Designation", "Grade",
        "Employee Type", "Work Type", "GA", "GA Group",
        "Store Name", "Zone", "Region", "Store Type", "Scheme", "Eligibility", "Eligibility Status",
        "Rejection Reason", "NAPS Continuation",
        "Old Employee Code(s)",
    ]
    for column in text_columns:
        if column in grid_df.columns:
            grid_df[column] = grid_df[column].fillna("").astype(str)

    # Keep the filtered dataset available even while the expander is closed.
    # The download icon remains visible at all times.
    filtered_df = grid_df.copy()

    # Download button sits above the records bar, aligned to the right, matching
    # the primary download styling used on the Home page.
    download_row_left, download_row_right = st.columns([0.78, 0.22], gap="small")
    with download_row_right:
        st.download_button(
            "⬇️ Download",
            data=lambda: grid_df.to_csv(index=False).encode("utf-8"),
            file_name=f"{scheme_code.lower()}_employee_records.csv",
            mime="text/csv",
            key=f"download_records_{scheme_code}_{key_suffix}",
            help="Download employee records as CSV",
            use_container_width=True,
            type="primary",
        )

    record_col = st.container()
    toggle_key = f"records_open_{scheme_code}_{key_suffix}"
    if toggle_key not in st.session_state:
        st.session_state[toggle_key] = False

    with record_col:
        arrow = "▼" if st.session_state[toggle_key] else "▶"
        if st.button(
            f"{arrow} 👥 {scheme_code} Employee Records  •  {len(grid_df):,} records",
            key=f"toggle_{scheme_code}_{key_suffix}",
            use_container_width=True,
        ):
            st.session_state[toggle_key] = not st.session_state[toggle_key]
            st.rerun()

        if st.session_state[toggle_key]:

            if not AGGRID_AVAILABLE:
                st.warning(
                    "The enhanced record grid requires streamlit-aggrid. "
                    "Run: py -m pip install streamlit-aggrid"
                )
                st.dataframe(
                    grid_df,
                    use_container_width=True,
                    hide_index=True,
                    row_height=24,
                    height=600,
                )
                filtered_df = grid_df.copy()
            else:
                gb = GridOptionsBuilder.from_dataframe(grid_df)

                # Excel-like compact header and row styling: clear readable column headings
                # and clean, small filter menus without vertical clutter.
                gb.configure_default_column(
                    sortable=True,
                    resizable=True,
                    filter=True,
                    floatingFilter=False,
                    minWidth=75,
                    rowHeight=25,
                    headerHeight=28,
                    wrapHeaderText=False,
                    autoHeaderHeight=False,
                    suppressHeaderMenuButton=False,
                    menuTabs=["filterMenuTab"],
                    tooltipField=None,
                )

                number_filter_columns = {"Paid Days", "Attendance", "Net Sale", "Target", "Achievement %", "Incentive To Be Paid"}

                for column in grid_df.columns:
                    if column in number_filter_columns:
                        gb.configure_column(
                            column,
                            filter="agNumberColumnFilter",
                            filterParams={
                                "buttons": ["reset", "apply"],
                                "closeOnApply": True,
                            },
                        )
                    else:
                        gb.configure_column(
                            column,
                            filter="agTextColumnFilter",
                            filterParams={
                                "buttons": ["reset", "apply"],
                                "closeOnApply": True,
                            },
                        )

                # Compact, readable column widths that fit both title and filter icon comfortably.
                widths = {
                    "Employee Name": 140,
                    "Employee Code": 105,
                    "DOJ": 85,
                    "Store Name": 140,
                    "Zone": 80,
                    "Region": 95,
                    "Designation": 135,
                    "Grade": 75,
                    "Employee Type": 95,
                    "Work Type": 85,
                    "Paid Days": 85,
                    "Attendance": 85,
                    "Achievement %": 110,
                    "Incentive To Be Paid": 135,
                    "Eligibility Status": 110,
                    "Eligibility": 100,
                    "Rejection Reason": 160,
                    "NAPS Continuation": 115,
                    "Old Employee Code(s)": 130,
                    "GA": 80,
                    "GA Group": 85,
                    "Store Type": 90,
                    "Store Grade": 85,
                    "Incentive Month": 100,
                    "Net Sale": 100,
                    "Target": 100,
                }
                for column, width in widths.items():
                    if column in grid_df.columns:
                        gb.configure_column(column, width=width, minWidth=width)

                if "Achievement %" in grid_df.columns:
                    gb.configure_column(
                        "Achievement %",
                        type=["numericColumn"],
                        valueFormatter="params.value != null ? Number(params.value).toFixed(2) + '%' : ''",
                        width=110,
                        minWidth=110,
                    )

                if "Incentive To Be Paid" in grid_df.columns:
                    gb.configure_column(
                        "Incentive To Be Paid",
                        type=["numericColumn"],
                        valueFormatter="params.value != null ? '₹' + Number(params.value).toLocaleString('en-IN', {maximumFractionDigits:0}) : ''",
                        width=135,
                        minWidth=135,
                    )

                if "Paid Days" in grid_df.columns:
                    gb.configure_column(
                        "Paid Days",
                        type=["numericColumn"],
                        valueFormatter="params.value != null ? Number(params.value).toFixed(2) : ''",
                        width=85,
                        minWidth=85,
                    )

                for column in ["Zone", "GA", "GA Group", "Eligibility Status", "Rejection Reason"]:
                    if column in grid_df.columns:
                        gb.configure_column(
                            column,
                            cellStyle={
                                "whiteSpace": "nowrap",
                                "textOverflow": "ellipsis",
                            },
                        )

                gb.configure_pagination(
                    paginationAutoPageSize=False,
                    paginationPageSize=25,
                )
                gb.configure_grid_options(
                    rowHeight=25,
                    headerHeight=28,
                    animateRows=True,
                    suppressMenuHide=False,
                    enableCellTextSelection=True,
                    rowSelection="single",
                    suppressHorizontalScroll=False,
                )

                grid_options = gb.build()
                grid_options["domLayout"] = "normal"

                grid_custom_css = {
                    ".ag-header": {
                        "height": "28px !important",
                        "min-height": "28px !important",
                    },
                    ".ag-header-row": {
                        "height": "28px !important",
                    },
                    ".ag-header-cell": {
                        "padding-left": "6px !important",
                        "padding-right": "4px !important",
                    },
                    ".ag-header-cell-label": {
                        "font-size": "11px !important",
                        "font-weight": "700 !important",
                    },
                    ".ag-header-cell-text": {
                        "font-size": "11px !important",
                        "font-weight": "700 !important",
                        "white-space": "nowrap !important",
                        "overflow": "hidden !important",
                        "text-overflow": "ellipsis !important",
                    },
                    ".ag-header-cell-menu-button": {
                        "opacity": "0.85 !important",
                    },
                    ".ag-cell": {
                        "font-size": "11px !important",
                        "line-height": "24px !important",
                        "padding-left": "6px !important",
                        "padding-right": "6px !important",
                    },
                }

                response = AgGrid(
                    grid_df,
                    gridOptions=grid_options,
                    update_mode=GridUpdateMode.FILTERING_CHANGED,
                    data_return_mode="filtered_and_sorted",
                    allow_unsafe_jscode=True,
                    theme="balham",
                    custom_css=grid_custom_css,
                    height=650,
                    fit_columns_on_grid_load=False,
                    key=f"grid_{scheme_code}_{key_suffix}",
                )

                filtered_df = pd.DataFrame(response.get("data", grid_df))

    return filtered_df

def render_scheme_section(df, scheme_code):
    shell_class = "prerna-shell" if scheme_code == "PRERNA" else "dhoom-shell"
    icon_class = "prerna-icon" if scheme_code == "PRERNA" else "dhoom-icon"
    icon = "⭐" if scheme_code == "PRERNA" else "🎯"
    caption = (
        "Performance • Reward • Growth"
        if scheme_code == "PRERNA"
        else "Drive • Achieve • Excel"
    )

    st.markdown(f'<div class="section-shell {shell_class}">', unsafe_allow_html=True)
    render_html(
        f"""
        <div>
            <span class="section-icon {icon_class}">{icon}</span>
            <span class="section-title">{scheme_code}</span>
        </div>
        <div class="section-caption">{caption}</div>
        """
    )

    render_kpi_cards(df, scheme_code)
    render_records_grid(df, scheme_code, "dashboard")
    render_zone_summary(df, scheme_code)
    st.markdown("</div>", unsafe_allow_html=True)


# ============================================================
# LOGIN
# ============================================================


def login_screen():
    # Purge any stale browser cookie from past sessions
    sync_session_cookie(None)

    # Brand logos OUTSIDE the box on the top with a little bigger size
    if vmart_logo_uri and unlimited_logo_uri and limeroad_logo_uri:
        st.markdown(
            f'<div style="display:flex;justify-content:center;align-items:center;gap:18px;margin:28px 0 16px 0;">'
            f'<img src="{vmart_logo_uri}" style="height:54px;object-fit:contain;display:block;">'
            f'<img src="{unlimited_logo_uri}" style="height:54px;object-fit:contain;display:block;">'
            f'<img src="{limeroad_logo_uri}" style="height:54px;object-fit:contain;display:block;">'
            f'</div>',
            unsafe_allow_html=True,
        )

    # Compact, small, elegant Login Card
    _, center, _ = st.columns([0.85, 1.3, 0.85])
    with center:
        # Dark Slate banner directly on top of the card
        st.markdown(
            """
            <div style="background:#2c3b4d;padding:8px 14px;border-radius:8px 8px 0 0;display:flex;align-items:center;justify-content:space-between;box-shadow:0 2px 6px rgba(0,0,0,0.06);">
                <div style="display:flex;align-items:center;gap:8px;">
                    <div style="background:#4db6ac;color:#ffffff;font-size:11px;font-weight:800;padding:3px 7px;border-radius:5px;">VM</div>
                    <div style="color:#ffffff;font-size:13px;font-weight:700;letter-spacing:0.5px;">Incentive Portal</div>
                </div>
                <div style="color:#4db6ac;font-size:11px;font-weight:800;letter-spacing:1px;">INCENTIVE</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            tab_emp, tab_admin = st.tabs(["Employee Login", "Admin Login"])

            with tab_emp:
                with st.form("emp_login_form"):
                    emp_code = st.text_input("Login ID", placeholder="")
                    emp_pass = st.text_input("Password", type="password", placeholder="")
                    st.markdown("<div style='height:4px;'></div>", unsafe_allow_html=True)
                    emp_submitted = st.form_submit_button("LOGIN", use_container_width=True, type="primary")

                if emp_submitted:
                    from employee_tracker import authenticate_employee
                    ok, msg, emp = authenticate_employee(emp_code, emp_pass)
                    if ok and emp:
                        emp_user = {
                            "user_id": f"EMP_{emp['employee_code']}",
                            "username": str(emp['employee_code']),
                            "display_name": emp['employee_name'],
                            "role": "EMPLOYEE",
                            "emp_code": str(emp['employee_code']),
                            "designation": emp.get("designation") or "",
                            "store_name": emp.get("store_name") or "",
                            "zone": emp.get("zone") or "",
                            "region": emp.get("region") or "",
                        }
                        st.session_state.user = emp_user
                        auth_token = create_auth_session(emp_user)
                        try:
                            st.query_params["auth"] = auth_token
                        except Exception:
                            pass
                        audit(None, "EMPLOYEE_LOGIN", f"Employee login: {emp['employee_name']} ({emp['employee_code']})")
                        st.rerun()
                    else:
                        st.error(msg)

            with tab_admin:
                with st.form("admin_login_form"):
                    username = st.text_input("Login ID", placeholder="")
                    password = st.text_input("Password", type="password", placeholder="")
                    st.markdown("<div style='height:4px;'></div>", unsafe_allow_html=True)
                    submitted = st.form_submit_button("LOGIN", use_container_width=True, type="primary")

                if submitted:
                    if not username or not password:
                        st.error("Enter Login ID and password.")
                        return
                    try:
                        user = get_user(username)
                    except Exception as exc:
                        st.error(f"Database connection error: {exc}")
                        return
                    if user and user["is_active"] and verify_password(password, user["password_hash"]):
                        admin_user = {
                            "user_id": user["user_id"],
                            "username": user["username"],
                            "display_name": user["display_name"],
                            "role": user["role"],
                        }
                        st.session_state.user = admin_user
                        auth_token = create_auth_session(admin_user)
                        try:
                            st.query_params["auth"] = auth_token
                        except Exception:
                            pass
                        audit(user["user_id"], "LOGIN", f"Successful login for {user['username']}")
                        st.rerun()
                    else:
                        st.error("Invalid Login ID/password or inactive account.")



# ============================================================
# ADMIN USER MANAGEMENT
# ============================================================


def admin_user_management():
    if st.session_state.user.get("role") != "ADMIN":
        st.error("Only ADMIN users can manage users and access.")
        return

    st.markdown('<div class="page-title">User & Access Management</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="page-subtitle">Create users, control account status, and assign result visibility for Zone, Region and Store users.</div>',
        unsafe_allow_html=True,
    )

    users = list_users()
    total_users = len(users)
    active_users = sum(bool(u["is_active"]) for u in users)
    inactive_users = total_users - active_users
    admin_users = sum(u["role"] == "ADMIN" for u in users)
    scoped_users = sum(u["role"] in {"ZONE", "REGION", "STORE"} for u in users)
    viewer_users = sum(u["role"] == "VIEWER" for u in users)

    render_admin_kpi_cards([
        ("Total Users", f"{total_users:,}", "All accounts", "kpi-blue"),
        ("Active Users", f"{active_users:,}", "Currently enabled", "kpi-green"),
        ("Inactive Users", f"{inactive_users:,}", "Currently disabled", "kpi-orange"),
        ("Admin / Scoped / Viewer", f"{admin_users:,} / {scoped_users:,} / {viewer_users:,}", "Full / Assigned / Read-only", "kpi-purple"),
    ])

    tab_users, tab_valid_upload, tab_schemes, tab_preview = st.tabs([
        "👥 User Accounts & Access", 
        "📤 Valid Incentive Upload",
        "📋 Tracker Schemes Config",
        "🔍 Employee Tracker Preview"
    ])

    with tab_users:

        # Load assignment choices once for the Add New User section.
        conn = db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT MIN(TRIM(zone)) AS zone FROM store_master WHERE zone IS NOT NULL AND TRIM(zone) <> '' GROUP BY UPPER(TRIM(zone)) ORDER BY UPPER(TRIM(zone))")
            all_zones = [r[0] for r in cursor.fetchall()]
            cursor.execute("SELECT MIN(TRIM(region)) AS region FROM store_master WHERE region IS NOT NULL AND TRIM(region) <> '' GROUP BY UPPER(TRIM(region)) ORDER BY UPPER(TRIM(region))")
            all_regions = [r[0] for r in cursor.fetchall()]
            cursor.execute("""
                SELECT MIN(store_id) AS store_id,
                       MIN(TRIM(store_name)) AS store_name
                FROM store_master
                WHERE store_name IS NOT NULL
                  AND TRIM(store_name) <> ''
                GROUP BY UPPER(TRIM(store_name))
                ORDER BY UPPER(TRIM(store_name))
            """)
            all_stores = cursor.fetchall()
        finally:
            conn.close()

        st.markdown('<div class="section-shell">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">👥 Users</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-caption">Account status and access scope at a glance.</div>', unsafe_allow_html=True)

        if users:
            rows = []
            for u in users:
                if u["role"] == "ADMIN":
                    scope = "Full System Access"
                elif u["role"] == "1CLICK_ADMIN":
                    scope = "1Click & 1ClickApp (Pages + Upload & Run)"
                elif u["role"] == "VIEWER":
                    scope = "Full Read-Only Access"
                else:
                    scope = f"{u['role'].title()} assignment"
                rows.append({
                    "User": u["display_name"],
                    "Username": u["username"],
                    "Role": u["role"],
                    "Access Scope": scope,
                    "Status": "ACTIVE" if u["is_active"] else "INACTIVE",
                    "Created": u["created_at"],
                })
            users_df = pd.DataFrame(rows)
            st.dataframe(
                users_df,
                use_container_width=True,
                hide_index=True,
                row_height=24,
                height=min(430, 90 + max(1, len(users_df)) * 38),
                column_config={
                    "User": st.column_config.TextColumn("User", width="medium"),
                    "Username": st.column_config.TextColumn("Username", width="medium"),
                    "Role": st.column_config.TextColumn("Role", width="small"),
                    "Access Scope": st.column_config.TextColumn("Access Scope", width="large"),
                    "Status": st.column_config.TextColumn("Status", width="small"),
                    "Created": st.column_config.DatetimeColumn("Created", width="medium"),
                },
            )
        else:
            st.info("No users found.")
        st.markdown('</div>', unsafe_allow_html=True)

        with st.popover("➕ Add New User", use_container_width=True):
            st.caption("Create the account first, then assign result access according to the selected Access Type.")

            c1, c2 = st.columns(2)
            with c1:
                username = st.text_input("Username", key="new_username")
                display_name = st.text_input("Display name", key="new_display_name")
            with c2:
                password = st.text_input("Temporary password", type="password", key="new_password")
                role = st.selectbox(
                    "Access type",
                    ["ADMIN", "1CLICK_ADMIN", "VIEWER", "ZONE", "REGION", "STORE"],
                    key="new_role",
                )

            st.markdown("### 🔐 Result Access")

            new_zones = []
            new_regions = []
            new_stores = []

            if role == "ADMIN":
                st.success("ADMIN has full system access. No Zone, Region or Store selection is required.")

            elif role == "1CLICK_ADMIN":
                st.success("1CLICK_ADMIN has full access to 1Click & 1ClickApp pages and their Upload & Run tabs.")

            elif role == "VIEWER":
                st.info("VIEWER has read-only access to the same PRERNA, DHOOM and Home results available to ADMIN. Upload, Run History and User Access controls are not available.")

            elif role == "ZONE":
                st.caption("Select the Zone(s) this user is allowed to see.")
                new_zones = st.multiselect(
                    "Zone",
                    all_zones,
                    key="new_user_zones",
                    placeholder="Select one or more zones",
                )

            elif role == "REGION":
                st.caption("Select the Region(s) this user is allowed to see.")
                new_regions = st.multiselect(
                    "Region",
                    all_regions,
                    key="new_user_regions",
                    placeholder="Select one or more regions",
                )

            elif role == "STORE":
                st.caption("Select the Store(s) this user is allowed to see.")
                store_options = {name: store_id for store_id, name in all_stores}
                new_stores = st.multiselect(
                    "Store Name",
                    list(store_options.keys()),
                    key="new_user_stores",
                    placeholder="Select one or more stores",
                )

            submitted = st.button("Create User", type="primary", use_container_width=True, key="create_user_button")

            if submitted:
                if not username or not display_name or not password:
                    st.error("Username, display name and password are required.")
                elif role == "ZONE" and not new_zones:
                    st.error("Select at least one Zone for a ZONE user.")
                elif role == "REGION" and not new_regions:
                    st.error("Select at least one Region for a REGION user.")
                elif role == "STORE" and not new_stores:
                    st.error("Select at least one Store for a STORE user.")
                else:
                    try:
                        new_user_id = create_user(username, display_name, password, role)

                        store_ids = []
                        if role == "STORE":
                            store_options = {name: store_id for store_id, name in all_stores}
                            store_ids = [store_options[name] for name in new_stores]

                        conn = db_connection()
                        try:
                            cursor = conn.cursor()
                            for zone in new_zones:
                                cursor.execute(
                                    "INSERT INTO user_zone_access (user_id, zone) VALUES (%s,%s)",
                                    (new_user_id, zone),
                                )
                            for region in new_regions:
                                cursor.execute(
                                    "INSERT INTO user_region_access (user_id, region) VALUES (%s,%s)",
                                    (new_user_id, region),
                                )
                            for store_id in store_ids:
                                cursor.execute(
                                    "INSERT INTO user_store_access (user_id, store_id) VALUES (%s,%s)",
                                    (new_user_id, store_id),
                                )
                            conn.commit()
                        finally:
                            conn.close()

                        audit(
                            st.session_state.user["user_id"],
                            "USER_CREATED",
                            f"username={username}; role={role}",
                        )
                        st.success("User created successfully with the selected result access.")
                        st.rerun()
                    except mysql.connector.IntegrityError:
                        st.error("Username already exists.")
                    except Exception as exc:
                        st.error(str(exc))

        if not users:
            return

        selectable = [u for u in users if u["user_id"] != st.session_state.user["user_id"]]
        if not selectable:
            st.info("No other users available for management.")
            return

        st.markdown('<div class="section-shell">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">⚙️ Manage User</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-caption">Select a user to change account status. Result access is assigned when the user is created.</div>', unsafe_allow_html=True)

        options = {
            f"{u['display_name']} ({u['username']}) — {u['role']} — {'ACTIVE' if u['is_active'] else 'INACTIVE'}": u
            for u in selectable
        }
        selected_label = st.selectbox("Select user", list(options.keys()), key="manage_user")
        selected_user = options[selected_label]

        info1, info2, info3 = st.columns(3)
        with info1:
            st.markdown(f"**Role**  \n{selected_user['role']}")
        with info2:
            st.markdown(f"**Status**  \n{'ACTIVE' if selected_user['is_active'] else 'INACTIVE'}")
        with info3:
            if selected_user["role"] == "ADMIN":
                scope_text = "Full System Access"
            elif selected_user["role"] == "1CLICK_ADMIN":
                scope_text = "1Click & 1ClickApp Admin"
            elif selected_user["role"] == "VIEWER":
                scope_text = "Full Read-Only Access"
            else:
                scope_text = f"{selected_user['role'].title()} assignment"
            st.markdown(f"**Access Scope**  \n{scope_text}")

        a1, a2, a3 = st.columns(3)
        with a1:
            if st.button("✓  Activate User", use_container_width=True, disabled=bool(selected_user["is_active"])):
                set_user_active(selected_user["user_id"], True)
                audit(st.session_state.user["user_id"], "USER_ACTIVATED", f"user_id={selected_user['user_id']}")
                st.success("User activated.")
                st.rerun()
        with a2:
            if st.button("⏸  Deactivate User", use_container_width=True, disabled=not bool(selected_user["is_active"])):
                set_user_active(selected_user["user_id"], False)
                audit(st.session_state.user["user_id"], "USER_DEACTIVATED", f"user_id={selected_user['user_id']}")
                st.success("User deactivated.")
                st.rerun()
        with a3:
            delete_confirm = st.checkbox("Confirm permanent delete", key=f"delete_confirm_{selected_user['user_id']}")
            if st.button("🗑  Delete User", use_container_width=True, disabled=not delete_confirm):
                try:
                    delete_user(selected_user["user_id"])
                    audit(st.session_state.user["user_id"], "USER_DELETED", f"user_id={selected_user['user_id']}; username={selected_user['username']}")
                    st.success("User deleted.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not delete user: {exc}")



    with tab_valid_upload:
        st.markdown('<div class="section-shell">', unsafe_allow_html=True)
        from employee_tracker import render_employee_tracker_upload_section
        render_employee_tracker_upload_section()
        st.markdown('</div>', unsafe_allow_html=True)

    with tab_schemes:
        st.markdown('<div class="section-shell">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">📋 Configured Tracker Schemes</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-caption">Manage schemes visible in every employee incentive tracker sheet. Add new schemes or toggle active/inactive status.</div>', unsafe_allow_html=True)

        from employee_tracker import get_all_tracker_schemes, add_tracker_scheme, toggle_tracker_scheme, delete_tracker_scheme
        all_schemes = get_all_tracker_schemes(active_only=False)

        if all_schemes:
            sdf = pd.DataFrame(all_schemes)
            sdf["Status"] = sdf["is_active"].apply(lambda a: "ACTIVE" if a else "INACTIVE")
            disp_df = sdf[["display_order", "display_name", "source_type", "Status"]]
            disp_df.columns = ["Order", "Scheme Name", "Calculation Engine / Source", "Status"]
            st.dataframe(disp_df, use_container_width=True, hide_index=True)

            st.markdown("<div style='margin-top:12px;'></div>", unsafe_allow_html=True)
            col_t1, col_t2 = st.columns([0.6, 0.4])
            with col_t1:
                scheme_to_toggle = st.selectbox(
                    "Select Scheme to Toggle Status / Delete",
                    all_schemes,
                    format_func=lambda s: f"[{s['display_order']}] {s['display_name']} ({'ACTIVE' if s['is_active'] else 'INACTIVE'})",
                    key="scheme_manage_select"
                )
            with col_t2:
                st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                btn_c1, btn_c2 = st.columns(2)
                with btn_c1:
                    new_st = "Deactivate" if scheme_to_toggle["is_active"] else "Activate"
                    if st.button(f"🔄 {new_st}", key="btn_toggle_scheme", use_container_width=True):
                        toggle_tracker_scheme(scheme_to_toggle["id"])
                        st.success(f"Scheme '{scheme_to_toggle['display_name']}' status updated!")
                        st.rerun()
                with btn_c2:
                    if st.button("🗑️ Delete", key="btn_delete_scheme", use_container_width=True, type="secondary"):
                        delete_tracker_scheme(scheme_to_toggle["id"])
                        st.success(f"Scheme '{scheme_to_toggle['display_name']}' deleted!")
                        st.rerun()

        st.markdown("---")
        st.markdown('<div class="section-title">➕ Add New Scheme to Employee Tracker</div>', unsafe_allow_html=True)
        with st.form("form_add_tracker_scheme", clear_on_submit=True):
            col_a1, col_a2 = st.columns(2)
            with col_a1:
                new_s_name = st.text_input("Scheme Name", placeholder="e.g. Festive Special Scheme")
                new_s_type = st.selectbox("Calculation Engine / Source", ["CUSTOM", "SYSTEM_1CLICK", "SYSTEM_SNAPUP", "SYSTEM_PRERNA", "SYSTEM_DHOOM"])
            with col_a2:
                new_s_order = st.number_input("Display Order", min_value=1, max_value=999, value=len(all_schemes)+1 if all_schemes else 1)
                new_s_active = st.checkbox("Active Immediately", value=True)

            add_submitted = st.form_submit_button("Add Scheme to Tracker", type="primary", use_container_width=True)
            if add_submitted:
                if not new_s_name.strip():
                    st.error("Please enter a scheme name.")
                else:
                    add_tracker_scheme(new_s_name, new_s_type, new_s_order, new_s_active)
                    st.success(f"Added '{new_s_name}' to Employee Incentive Tracker!")
                    st.rerun()
        st.markdown('</div>', unsafe_allow_html=True)

    with tab_preview:
        st.markdown('<div class="section-shell">', unsafe_allow_html=True)

        st.markdown('<div class="section-title">📋 Employee Incentive Tracker Live Preview</div>', unsafe_allow_html=True)

        from employee_tracker import get_employee_tracker_data, render_employee_tracker_html, build_employee_tracker_excel

        col_p1, col_p2, col_p3 = st.columns([0.4, 0.4, 0.2])
        with col_p1:
            prev_emp_code = st.text_input("Employee Code", value="389", placeholder="e.g. 389", key="prev_emp_input")
        with col_p2:
            prev_months = get_months()
            prev_month = st.selectbox("Incentive Month", prev_months, format_func=lambda x: x.strftime("%B %Y"), key="prev_month_select")
        with col_p3:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            btn_prev = st.button("Preview Tracker", type="primary", use_container_width=True)

        if prev_emp_code:
            prev_data = get_employee_tracker_data(prev_emp_code.strip(), prev_month)
            if prev_data:
                col_dl, _ = st.columns([0.35, 0.65])
                with col_dl:
                    prev_excel = build_employee_tracker_excel(prev_data)
                    st.download_button(
                        "📥 Download Employee Excel Sheet",
                        data=prev_excel,
                        file_name=f"incentive_tracker_{prev_emp_code}_{prev_month.strftime('%b_%Y').lower()}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="download_admin_prev_excel",
                        use_container_width=True,
                    )
                prev_html = render_employee_tracker_html(prev_data)
                render_html(prev_html)
            else:
                st.warning(f"No records found for Employee Code '{prev_emp_code}' in Employee Master.")
        st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('</div>', unsafe_allow_html=True)


# ============================================================
# UPLOAD
# ============================================================


def _create_upload_run(month, user_id, uploaded):
    conn = db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO upload_run
            (incentive_month, uploaded_by, status, employee_master_file,
             attendance_file, store_master_file, monthly_ga_file,
             roi_sales_file, ga_sales_file)
            VALUES (%s,%s,'UPLOADED',%s,%s,%s,%s,%s,%s)
            """,
            (
                month, user_id,
                FILE_DEFINITIONS["Employee Master"]["filename"],
                FILE_DEFINITIONS["Attendance"]["filename"],
                FILE_DEFINITIONS["Store Master"]["filename"],
                FILE_DEFINITIONS["Monthly GA Assignment"]["filename"],
                FILE_DEFINITIONS["SOUTH Sales"]["filename"],
                FILE_DEFINITIONS["GA-wise Sales"]["filename"],
            ),
        )
        run_id = cursor.lastrowid
        conn.commit()
        return run_id
    finally:
        conn.close()


def _update_upload_run(run_id, status, error_message=None):
    conn = db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE upload_run SET status=%s, error_message=%s WHERE upload_run_id=%s",
            (status, error_message, run_id),
        )
        conn.commit()
    finally:
        conn.close()


@st.cache_data(ttl=30, show_spinner=False)
def _load_upload_history(limit=50):
    conn = db_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT ur.upload_run_id, ur.incentive_month, ur.status, ur.created_at,
                   ur.updated_at, au.username, au.display_name, ur.error_message
            FROM upload_run ur
            LEFT JOIN app_user au ON au.user_id = ur.uploaded_by
            ORDER BY ur.created_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        return cursor.fetchall()
    finally:
        conn.close()


@st.cache_data(ttl=30, show_spinner=False)
def _load_audit_history(limit=100):
    conn = db_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT al.audit_id, al.created_at, au.username, au.display_name,
                   al.action, al.details
            FROM audit_log al
            LEFT JOIN app_user au ON au.user_id = al.user_id
            ORDER BY al.created_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        return cursor.fetchall()
    finally:
        conn.close()


@st.cache_data(show_spinner=False)
def _get_template_file_data():
    app_folder = Path(__file__).resolve().parent
    template_candidates = [
        item for item in app_folder.iterdir()
        if item.is_file()
        and "template" in item.stem.casefold()
        and item.suffix.casefold() in {".xlsx", ".xls", ".xlsm", ".csv", ".pdf", ".png", ".jpg", ".jpeg"}
    ]
    template_candidates.sort(key=lambda item: (item.suffix.casefold() not in {".xlsx", ".xls", ".xlsm"}, item.name.casefold()))
    if template_candidates:
        template_file = template_candidates[0]
        mime_map = {
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".xls": "application/vnd.ms-excel",
            ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
            ".csv": "text/csv",
            ".pdf": "application/pdf",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
        }
        return template_file.name, template_file.read_bytes(), mime_map.get(template_file.suffix.casefold(), "application/octet-stream")
    return None, None, None


def _render_upload_tab_1click():
    _, logic_col = st.columns([0.72, 0.28])
    with logic_col:
        from incentive_logic_docs import get_logic_file_bundle
        l_name, l_bytes, l_mime = get_logic_file_bundle("1CLICK")
        st.download_button(
            "📄 1Click Incentive Logic",
            data=l_bytes,
            file_name=l_name,
            mime=l_mime,
            use_container_width=True,
            key="upload_1click_logic_download",
            help="Download detailed conditions, slabs, and calculation logic for 1Click",
        )
    try:
        import snapup_importer
        snapup_importer.render_1click_upload_page()
    except Exception as exc:
        st.error(f"Error loading 1Click upload section: {exc}")


def _render_upload_tab_1clickapp():
    _, logic_col = st.columns([0.72, 0.28])
    with logic_col:
        from incentive_logic_docs import get_logic_file_bundle
        l_name, l_bytes, l_mime = get_logic_file_bundle("1CLICKAPP")
        st.download_button(
            "📄 1ClickApp Incentive Logic",
            data=l_bytes,
            file_name=l_name,
            mime=l_mime,
            use_container_width=True,
            key="upload_1clickapp_logic_download",
            help="Download detailed conditions, slabs, and calculation logic for 1ClickApp",
        )
    try:
        import snapup_importer
        snapup_importer.render_1click_app_upload_page()
    except Exception as exc:
        st.error(f"Error loading 1ClickApp upload section: {exc}")


def admin_upload_page():
    user_role = str(st.session_state.user.get("role", "")).upper()
    if user_role not in {"ADMIN", "1CLICK_ADMIN"}:
        st.error("Only ADMIN users can upload files or run incentives.")
        return

    if "upload_scheme_selection" not in st.session_state:
        st.session_state.upload_scheme_selection = "1Click" if user_role == "1CLICK_ADMIN" else "PRERNA"

    st.markdown('<div class="page-title">Upload & Run</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-subtitle">Upload input files, validate formats, configure slabs, and execute monthly incentive calculations.</div>', unsafe_allow_html=True)

    if user_role == "1CLICK_ADMIN":
        tab_1click, tab_1clickapp = st.tabs([
            "⚡ 1Click",
            "📱 1ClickApp",
        ])
        with tab_1click:
            _render_upload_tab_1click()
        with tab_1clickapp:
            _render_upload_tab_1clickapp()
        return

    # Four distinct tabs for instant, frictionless scheme navigation
    tab_prerna, tab_1click, tab_1clickapp, tab_snapup = st.tabs([
        "📁 PRERNA / DHOOM",
        "⚡ 1Click",
        "📱 1ClickApp",
        "🎯 SnapUp",
    ])

    with tab_prerna:
        month_col, tpl_col, logic_col = st.columns([0.46, 0.27, 0.27], gap="small", vertical_alignment="bottom")
        with month_col:
            month = render_month_year_selector("Incentive Month", key="phase3_month")
        with tpl_col:
            tpl_name, tpl_bytes, tpl_mime = _get_template_file_data()
            if tpl_name and tpl_bytes:
                st.download_button(
                    "⬇️ PRERNA / DHOOM Template",
                    data=tpl_bytes,
                    file_name=tpl_name,
                    mime=tpl_mime,
                    use_container_width=True,
                    type="primary",
                    key="upload_run_template_download",
                )
            else:
                st.caption("Add a file containing 'template' in its name to input folder.")
        with logic_col:
            from incentive_logic_docs import get_logic_file_bundle
            l_name, l_bytes, l_mime = get_logic_file_bundle("PRERNA_DHOOM")
            st.download_button(
                "📄 PRERNA / DHOOM Logic",
                data=l_bytes,
                file_name=l_name,
                mime=l_mime,
                use_container_width=True,
                key="upload_prerna_logic_download",
                help="Download detailed conditions and calculation logic for PRERNA & DHOOM",
            )

        from upload_templates import get_upload_template
        uploaded = {}
        columns = st.columns(2, gap="medium")
        for index, (label, definition) in enumerate(FILE_DEFINITIONS.items()):
            with columns[index % 2]:
                uploaded[label] = st.file_uploader(
                    label, type=["xlsx", "xls", "xlsm", "csv"], key=f"phase3_{definition['key']}"
                )
                tpl_fn, tpl_bytes, tpl_mime = get_upload_template(definition["key"])
                st.download_button(
                    f"Download {label} Template",
                    data=tpl_bytes,
                    file_name=tpl_fn,
                    mime=tpl_mime,
                    key=f"dl_tpl_phase3_{definition['key']}",
                    use_container_width=False,
                )

        b1, b2 = st.columns(2)
        with b1:
            validate_clicked = st.button("Validate Files", key="btn_val_prerna", type="primary", use_container_width=True)
        with b2:
            run_clicked = st.button("Validate + Run Monthly Incentive", key="btn_run_prerna", use_container_width=True)

        if validate_clicked or run_clicked:
            results = []
            for label, definition in FILE_DEFINITIONS.items():
                file_obj = uploaded[label]
                if file_obj is None:
                    results.append({"File": label, "Status": "MISSING", "Message": "File not selected."})
                    continue
                ok, message, _ = validate_uploaded_file(file_obj, definition["required"])
                results.append({"File": label, "Status": "OK" if ok else "ERROR", "Message": message})
            st.session_state.upload_validation = pd.DataFrame(results)

        validation = st.session_state.get("upload_validation")
        if validation is not None:
            st.dataframe(validation, use_container_width=True, hide_index=True, row_height=24)

        if run_clicked:
            if validation is None or (validation["Status"] != "OK").any():
                st.error("All six files must pass validation before the monthly run can start.")
            else:
                user = st.session_state.user
                progress_bar = st.progress(0, text="Initializing monthly incentive calculation...")
                run_id = _create_upload_run(month, user["user_id"], uploaded)
                try:
                    progress_bar.progress(20, text="Archiving uploaded source files...")
                    archive_dir, _ = archive_uploaded_files(month, uploaded, run_id)

                    progress_bar.progress(40, text="Preparing input files for calculation pipeline...")
                    prepare_input_files(uploaded)
                    _update_upload_run(run_id, "PROCESSING")
                    audit(user["user_id"], "CALCULATION_STARTED", f"upload_run_id={run_id}; month={month}")

                    progress_bar.progress(65, text="Running incentive calculation pipeline...")
                    results = run_pipeline(month)

                    progress_bar.progress(88, text="Summarizing calculation results...")
                    summary = summarize_results(db_connection(), month)
                    _update_upload_run(run_id, "COMPLETED")
                    audit(user["user_id"], "CALCULATION_COMPLETED", f"upload_run_id={run_id}; month={month}")

                    progress_bar.progress(100, text="Monthly incentive calculation completed successfully!")
                    st.success(f"Monthly incentive run completed successfully for {month.strftime('%B %Y')}.")
                    st.caption(f"Archived source files: {archive_dir}")
                    st.dataframe(pd.DataFrame(summary), use_container_width=True, hide_index=True, row_height=24)
                    st.session_state.upload_validation = None
                    st.cache_data.clear()
                except Exception as exc:
                    progress_bar.empty()
                    _update_upload_run(run_id, "FAILED", str(exc))
                    audit(user["user_id"], "CALCULATION_FAILED", f"upload_run_id={run_id}; month={month}; error={exc}")
                    st.error(str(exc))

        st.markdown("---")
        st.subheader("Monthly Run History")
        history = _load_upload_history()
        if history:
            st.dataframe(pd.DataFrame(history), use_container_width=True, hide_index=True, row_height=24)
        else:
            st.info("No monthly runs recorded yet.")

    with tab_1click:
        _render_upload_tab_1click()

    with tab_1clickapp:
        _render_upload_tab_1clickapp()

    with tab_snapup:
        _, logic_col = st.columns([0.72, 0.28])
        with logic_col:
            from incentive_logic_docs import get_logic_file_bundle
            l_name, l_bytes, l_mime = get_logic_file_bundle("SNAPUP")
            st.download_button(
                "📄 SnapUp Incentive Logic",
                data=l_bytes,
                file_name=l_name,
                mime=l_mime,
                use_container_width=True,
                key="upload_snapup_logic_download",
                help="Download detailed conditions, rate cards, and calculation logic for SnapUp",
            )
        try:
            import snapup_importer
            snapup_importer.render_snapup_upload_page()
        except Exception as exc:
            st.error(f"Error loading SnapUp upload section: {exc}")




def admin_history_page():
    if st.session_state.user.get("role") != "ADMIN":
        st.error("Only ADMIN users can view run history and audit logs.")
        return

    st.markdown('<div class="page-title">Run History & Audit</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-subtitle">A clean operational view of monthly incentive runs and administrator activity.</div>', unsafe_allow_html=True)

    history = _load_upload_history(100)
    audit_rows = _load_audit_history(200)

    completed = sum(str(r["status"]).upper() == "COMPLETED" for r in history)
    failed = sum(str(r["status"]).upper() == "FAILED" for r in history)
    processing = sum(str(r["status"]).upper() == "PROCESSING" for r in history)
    uploaded = sum(str(r["status"]).upper() == "UPLOADED" for r in history)

    last_run = "—"
    if history and history[0].get("created_at"):
        last_run = history[0]["created_at"].strftime("%d %b %Y, %I:%M %p") if hasattr(history[0]["created_at"], "strftime") else str(history[0]["created_at"])

    render_admin_kpi_cards([
        ("Total Runs", f"{len(history):,}", "Latest 100 runs", "kpi-blue"),
        ("Completed", f"{completed:,}", "Successfully finished", "kpi-green"),
        ("Failed / Processing", f"{failed:,} / {processing:,}", "Needs attention / running", "kpi-orange"),
        ("Last Run", last_run, f"Uploaded / pending: {uploaded}", "kpi-purple"),
    ])

    st.markdown('<div class="section-shell">', unsafe_allow_html=True)
    st.markdown('<div class="section-title">🕘 Monthly Processing History</div>', unsafe_allow_html=True)

    if history:
        hdf = pd.DataFrame(history)
        hdf["Uploaded By"] = hdf["display_name"].fillna(hdf["username"]).fillna("Deleted User")
        hdf["Month"] = pd.to_datetime(hdf["incentive_month"], errors="coerce").dt.strftime("%B %Y")
        hdf["Created"] = pd.to_datetime(hdf["created_at"], errors="coerce")
        hdf["Updated"] = pd.to_datetime(hdf["updated_at"], errors="coerce")
        hdf["Status"] = hdf["status"].astype(str).str.upper()

        hdf["_month_dt"] = pd.to_datetime(hdf["incentive_month"], errors="coerce")
        hdf = hdf.sort_values(by=["_month_dt", "Created"], ascending=[False, False], na_position="last")

        filter_cols = st.columns(3, gap="medium")
        with filter_cols[0]:
            unique_months = (
                hdf.dropna(subset=["Month"])
                .drop_duplicates(subset=["Month"])
                .sort_values(by="_month_dt", ascending=False)["Month"]
                .tolist()
            )
            month_options = ["All"] + unique_months
            month_filter = st.selectbox("Month", month_options, key="history_month_filter")
        with filter_cols[1]:
            status_options = ["All"] + sorted(hdf["Status"].unique().tolist())
            status_filter = st.selectbox("Status", status_options, key="history_status_filter")
        with filter_cols[2]:
            uploader_options = ["All"] + sorted(hdf["Uploaded By"].astype(str).unique().tolist())
            uploader_filter = st.selectbox("Uploaded By", uploader_options, key="history_uploader_filter")

        filtered = hdf.copy()
        if month_filter != "All":
            filtered = filtered[filtered["Month"] == month_filter]
        if status_filter != "All":
            filtered = filtered[filtered["Status"] == status_filter]
        if uploader_filter != "All":
            filtered = filtered[filtered["Uploaded By"] == uploader_filter]

        display = filtered[["upload_run_id", "Month", "Uploaded By", "Status", "Created", "Updated"]].copy()
        display.columns = ["Run ID", "Incentive Month", "Uploaded By", "Status", "Created", "Updated"]
        st.dataframe(
            display,
            use_container_width=True,
            hide_index=True,
            row_height=24,
            height=min(470, 100 + max(1, len(display)) * 38),
            column_config={
                "Run ID": st.column_config.NumberColumn("Run ID", format="%d", width="small"),
                "Incentive Month": st.column_config.TextColumn("Incentive Month", width="medium"),
                "Uploaded By": st.column_config.TextColumn("Uploaded By", width="medium"),
                "Status": st.column_config.TextColumn("Status", width="medium"),
                "Created": st.column_config.DatetimeColumn("Created", format="DD MMM YYYY, hh:mm A", width="medium"),
                "Updated": st.column_config.DatetimeColumn("Updated", format="DD MMM YYYY, hh:mm A", width="medium"),
            },
        )

    else:
        st.info("No monthly runs recorded yet.")
    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div class="section-shell">', unsafe_allow_html=True)
    st.markdown('<div class="section-title">🛡️ Audit Log</div>', unsafe_allow_html=True)
    st.markdown('<div class="section-caption">Administrative actions such as login, uploads, calculation runs and user-management changes.</div>', unsafe_allow_html=True)

    if audit_rows:
        adf = pd.DataFrame(audit_rows)
        adf["User"] = adf["display_name"].fillna(adf["username"]).fillna("System / Deleted User")
        adf["Action"] = adf["action"].astype(str)
        adf["Created"] = pd.to_datetime(adf["created_at"], errors="coerce")
        adf = adf[["audit_id", "Created", "User", "Action", "details"]]
        adf.columns = ["Audit ID", "Created", "User", "Action", "Details"]

        action_options = ["All"] + sorted(adf["Action"].unique().tolist())
        audit_action_filter = st.selectbox("Filter Action", action_options, key="audit_action_filter")
        audit_filtered = adf if audit_action_filter == "All" else adf[adf["Action"] == audit_action_filter]

        st.dataframe(
            audit_filtered,
            use_container_width=True,
            hide_index=True,
            row_height=24,
            height=min(500, 100 + max(1, len(audit_filtered)) * 34),
            column_config={
                "Audit ID": st.column_config.NumberColumn("Audit ID", format="%d", width="small"),
                "Created": st.column_config.DatetimeColumn("Created", format="DD MMM YYYY, hh:mm A", width="medium"),
                "User": st.column_config.TextColumn("User", width="medium"),
                "Action": st.column_config.TextColumn("Action", width="medium"),
                "Details": st.column_config.TextColumn("Details", width="large"),
            },
        )
    else:
        st.info("No audit entries recorded yet.")
    st.markdown('</div>', unsafe_allow_html=True)




def applicable_schemes(prerna, dhoom):
    result = []
    if not prerna.empty:
        result.append(("PRERNA", prerna))
    if not dhoom.empty:
        result.append(("DHOOM", dhoom))
    return result



def hierarchy_eligibility_achievement(df):
    """Achievement % for Zone/Region hierarchy cards."""
    if df is None or df.empty:
        return 0.0

    total = len(df)
    if "Eligibility Status" not in df.columns:
        return 0.0

    eligible = int(
        df["Eligibility Status"]
        .astype(str)
        .str.strip()
        .str.upper()
        .eq("ELIGIBLE")
        .sum()
    )
    return (eligible / total) * 100.0 if total else 0.0


@st.cache_data(show_spinner=False)
def make_hierarchy_summary(df, level):
    """Build hierarchy summary metrics.

    Store: actual store sales / target * 100.
    Region/Zone: eligible employees / total employees * 100.
    """
    if df is None or df.empty or level not in df.columns:
        return pd.DataFrame()

    rows = []
    working = df.copy()
    key_col = "__normalized_hierarchy_key__"
    working[key_col] = working[level].map(lambda value: "" if pd.isna(value) else str(value).strip().upper())
    display_names = {}
    for raw_value in working[level]:
        if pd.isna(raw_value):
            continue
        normalized = str(raw_value).strip().upper()
        if normalized and normalized not in display_names:
            display_names[normalized] = str(raw_value).strip()
    for normalized_name, group in working.groupby(key_col, dropna=False, sort=True):
        name = display_names.get(normalized_name, "")

        total_employees = len(group)
        eligible_employees = (
            int(
                group["Eligibility Status"]
                .astype(str)
                .str.strip()
                .str.upper()
                .eq("ELIGIBLE")
                .sum()
            )
            if "Eligibility Status" in group.columns
            else 0
        )

        incentive = (
            pd.to_numeric(group["Incentive To Be Paid"], errors="coerce")
            .fillna(0)
            .sum()
            if "Incentive To Be Paid" in group.columns
            else 0
        )

        if level == "Store Name":
            if {"Target Amount", "Actual Amount"}.issubset(group.columns):
                sales = group[["Target Amount", "Actual Amount"]].copy()
                sales["Target Amount"] = pd.to_numeric(
                    sales["Target Amount"], errors="coerce"
                ).fillna(0.0)
                sales["Actual Amount"] = pd.to_numeric(
                    sales["Actual Amount"], errors="coerce"
                ).fillna(0.0)
                sales = sales.drop_duplicates()

                target = float(sales["Target Amount"].sum())
                actual = float(sales["Actual Amount"].sum())
                achievement = (actual / target) * 100.0 if target > 0 else 0.0
            else:
                achievement = 0.0
        else:
            achievement = (
                (eligible_employees / total_employees) * 100.0
                if total_employees > 0
                else 0.0
            )

        rows.append(
            {
                level: name,
                "Employees": total_employees,
                "Incentive": float(incentive),
                "Avg Achievement": achievement,
                "Eligible": eligible_employees,
            }
        )

    return pd.DataFrame(rows)
def render_hierarchy_table(df, level, title, key):
    summary = make_hierarchy_summary(df, level)
    if summary.empty:
        st.info(f"No {level.lower()} details available for this access scope.")
        return None
    st.markdown(f"<div class=\"summary-title\">{title}</div>", unsafe_allow_html=True)
    try:
        event = st.dataframe(
            summary,
            use_container_width=True,
            hide_index=True,
            row_height=24,
            height=min(300, 38 + max(1, len(summary)) * 35),
            selection_mode="single-row",
            on_select="rerun",
            key=key,
            column_config={
                level: st.column_config.TextColumn(level, width="medium"),
                "Employees": st.column_config.NumberColumn("Total Employees", format="%d"),
                "Incentive": st.column_config.NumberColumn("Incentive", format="₹%.0f"),
                "Eligible": st.column_config.NumberColumn("Eligible", format="%d"),
            },
        )
        rows = list(getattr(getattr(event, "selection", None), "rows", []) or [])
    except (TypeError, AttributeError):
        st.dataframe(summary, use_container_width=True, hide_index=True, height=min(300, 38 + len(summary) * 35 + 4))
        rows = []
    return summary.iloc[rows[0]][level] if rows else None


def render_scope_kpis(df, role, scope_name, employee_count):
    _, total, avg, eligible = kpis(df)
    cards = [
        (role.title(), scope_name or "Access Scope", "Current access", "kpi-blue"),
        ("Total Employees", f"{employee_count:,}", "Employee Master", "kpi-purple"),
        ("Eligible", f"{eligible:,}", "Eligible employees", "kpi-green"),
        ("Incentive", f"₹{total:,.0f}", f"Avg achievement {avg:.2f}%", "kpi-orange"),
    ]
    cols = st.columns(4, gap="medium")
    for col, (label, value, foot, css) in zip(cols, cards):
        with col:
            st.markdown(f"<div class=\"kpi-card {css}\" title=\"{label}: {value} • {foot}\"><div class=\"kpi-label\">{label}</div><div class=\"kpi-value\">{value}</div><div class=\"kpi-foot\">{foot}</div></div>", unsafe_allow_html=True)


def render_prerna_ga_kpis(df, title="PRERNA — GA Assignment Summary"):
    if df is None or df.empty or "GA" not in df.columns:
        return

    temp = df.copy()
    temp["GA"] = temp["GA"].fillna("").astype(str).str.strip()
    temp = temp[temp["GA"] != ""].copy()
    if temp.empty:
        return

    temp["Eligible Flag"] = temp["Eligibility Status"].astype(str).str.upper().eq("ELIGIBLE").astype(int)
    ga_summary = (
        temp.groupby("GA", dropna=False)
        .agg(Employees=("Employee Code", "nunique"), Eligible=("Eligible Flag", "sum"))
        .reset_index()
        .sort_values("GA")
        .reset_index(drop=True)
    )

    st.markdown(f'<div class="summary-title">📌 {title}</div>', unsafe_allow_html=True)

    # Compact GA matrix: GA names are columns and measures are rows.
    # Width is fixed to the amount needed for the values, with horizontal
    # scrolling only when the number of GAs exceeds the available space.
    ga_widths = []
    for _, item in ga_summary.iterrows():
        ga_text = str(item["GA"])
        ga_widths.append(max(58, min(88, len(ga_text) * 7 + 14)))
    label_width = 86
    min_width = label_width + sum(ga_widths)
    grid_template = f'{label_width}px ' + ' '.join(f'{w}px' for w in ga_widths)

    header_cells = [
        '<div style="position:sticky;left:0;z-index:2;background:#ede9fe;'
        'font-size:10px;font-weight:800;color:#5b21b6;padding:6px 6px;'
        'border-right:1px solid #ddd6fe;letter-spacing:0.5px;">GA</div>'
    ]
    for _, item in ga_summary.iterrows():
        header_cells.append(
            f'<div style="font-size:10px;font-weight:800;color:#5b21b6;padding:6px 4px;'
            f'text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;'
            f'border-right:1px solid #e9d5ff;background:#f5f3ff;">{item["GA"]}</div>'
        )

    employee_cells = [
        '<div style="position:sticky;left:0;z-index:1;background:#f8fafc;font-size:10px;'
        'font-weight:700;color:#475569;padding:6px 6px;'
        'border-right:1px solid #e2e8f0;white-space:nowrap;letter-spacing:0.3px;">ASSIGNED</div>'
    ]
    eligible_cells = [
        '<div style="position:sticky;left:0;z-index:1;background:#f8fafc;font-size:10px;'
        'font-weight:700;color:#047857;padding:6px 6px;'
        'border-right:1px solid #e2e8f0;white-space:nowrap;letter-spacing:0.3px;">ELIGIBLE</div>'
    ]
    for _, item in ga_summary.iterrows():
        employee_cells.append(
            f'<div style="font-size:11px;font-weight:800;color:#0f172a;padding:6px 4px;'
            f'text-align:center;border-right:1px solid #f1f5f9;background:#ffffff;">{int(item["Employees"]):,}</div>'
        )
        eligible_cells.append(
            f'<div style="font-size:11px;font-weight:800;color:#059669;padding:6px 4px;'
            f'text-align:center;border-right:1px solid #f1f5f9;background:#f0fdf9;">{int(item["Eligible"]):,}</div>'
        )

    inner = (
        f'<div style="min-width:{min_width}px;display:grid;grid-template-columns:{grid_template};'
        'align-items:center;line-height:1.15;border:1px solid #e2e8f0;border-radius:8px;overflow:hidden;">'
        + ''.join(header_cells)
        + ''.join(employee_cells)
        + ''.join(eligible_cells)
        + '</div>'
    )

    render_html(
        '<div class="kpi-card" style="min-height:0;padding:8px 10px;overflow:hidden;background:#ffffff;border:1px solid #e2e8f0;">'
        '<div style="max-width:100%;overflow-x:auto;overflow-y:hidden;border-radius:8px;">'
        + inner
        + '</div></div>'
    )


def set_dashboard_detail(param_name, value):
    downstream = {
        "zone_detail": ["region_detail", "store_detail"],
        "region_detail": ["store_detail"],
        "prerna_zone_detail": ["prerna_region_detail", "prerna_store_detail"],
        "prerna_region_detail": ["prerna_store_detail"],
        "dhoom_region_detail": ["dhoom_store_detail"],
    }
    for child in downstream.get(param_name, []):
        try:
            del st.query_params[child]
        except Exception:
            pass
    st.query_params[param_name] = str(value)
    st.rerun()


def reset_dashboard_details():
    st.session_state.pop("admin_hierarchy_path", None)
    st.session_state.pop("admin_hierarchy_source_df", None)
    for param_name in (
        "zone_detail", "region_detail", "store_detail",
        "prerna_zone_detail", "prerna_region_detail", "prerna_store_detail",
        "dhoom_region_detail", "dhoom_store_detail",
    ):
        try:
            del st.query_params[param_name]
        except Exception:
            pass
    st.rerun()


def get_query_detail(param_name):
    try:
        value = st.query_params.get(param_name)
    except Exception:
        value = None
    return str(value) if value else None


def _render_eligible_ga_details(df, title="📌 Eligible GA Details"):
    """Render one compact GA section showing only GAs with eligible employees."""
    if df is None or df.empty or "GA" not in df.columns or "Eligibility Status" not in df.columns:
        return

    ga_df = df.copy()
    ga_df["GA"] = ga_df["GA"].fillna("").astype(str).str.strip()
    ga_df = ga_df[
        (ga_df["GA"] != "")
        & ga_df["Eligibility Status"].astype(str).str.upper().eq("ELIGIBLE")
    ].copy()
    if ga_df.empty:
        return

    eligible_counts = (
        ga_df.groupby("GA", dropna=False)["Employee Code"]
        .nunique()
        .reset_index(name="Eligible Employees")
        .sort_values("GA")
        .reset_index(drop=True)
    )

    cells = []
    for idx, row in eligible_counts.iterrows():
        accent, tint = _hierarchy_card_colors(idx)
        cells.append(
            f'<div style="min-width:130px;flex:0 1 auto;padding:6px 10px;'
            f'border-left:3px solid {accent};background:{tint};border-radius:7px;'
            f'white-space:nowrap;">'
            f'<span style="font-size:11px;font-weight:850;">{str(row["GA"])}</span>'
            f'<span style="font-size:10px;opacity:.72;margin-left:8px;">'
            f'Eligible: <b>{int(row["Eligible Employees"]):,}</b></span>'
            f'</div>'
        )

    st.markdown(
        f'<div style="font-size:12px;font-weight:800;margin:10px 0 5px 0;">{title}</div>'
        f'<div class="admin-hierarchy-card" style="border:1px solid rgba(128,128,128,.30);'
        f'border-radius:10px;padding:7px 9px;background:rgba(128,128,128,.05);overflow-x:auto;">'
        f'<div style="display:flex;gap:7px;flex-wrap:wrap;align-items:stretch;">'
        + "".join(cells) +
        '</div></div>',
        unsafe_allow_html=True,
    )


def _hierarchy_metric_html(item):
    return (
        f'<div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;'
        f'align-items:end;margin-top:7px;min-width:0;">'
        f'<div style="min-width:0;"><div class="hierarchy-kpi-label">Employees</div><div class="hierarchy-kpi-value">{int(item["Employees"]):,}</div></div>'
        f'<div style="min-width:0;"><div class="hierarchy-kpi-label">Incentive</div><div class="hierarchy-kpi-value">₹{float(item["Incentive"]):,.0f}</div></div>'
        f'<div style="min-width:0;"><div class="hierarchy-kpi-label">Achievement</div><div class="hierarchy-kpi-value">{float(item["Avg Achievement"]):.2f}%</div></div>'
        f'<div style="min-width:0;"><div class="hierarchy-kpi-label">Eligible</div><div class="hierarchy-kpi-value">{int(item["Eligible"]):,}</div></div>'
        f'</div>'
    )


def _hierarchy_card_colors(index):
    palette = [
        ("#2487ff", "rgba(36,135,255,.14)"),
        ("#7a45ff", "rgba(122,69,255,.14)"),
        ("#16c6e8", "rgba(22,198,232,.13)"),
        ("#16c784", "rgba(22,199,132,.13)"),
        ("#ff9f2f", "rgba(255,159,47,.13)"),
        ("#c43cff", "rgba(196,60,255,.13)"),
    ]
    return palette[index % len(palette)]


def _render_hierarchy_cards(summary, title, level, source_df, key_prefix):
    if summary.empty:
        return

    st.markdown(
        f'<div style="font-size:13px;font-weight:800;margin:0 0 5px 0;line-height:1.1;">{title}</div>',
        unsafe_allow_html=True,
    )

    cols_per_row = 4
    rows = [summary.iloc[i:i + cols_per_row] for i in range(0, len(summary), cols_per_row)]
    for row_no, row in enumerate(rows):
        cols = st.columns(cols_per_row, gap=0)
        for col_no, (_, item) in enumerate(row.iterrows()):
            with cols[col_no]:
                name = str(item[level]).strip()
                accent, tint = _hierarchy_card_colors(row_no * cols_per_row + col_no)
                with st.container(border=True):
                    st.markdown(
                        f'<div style="height:2px;background:{accent};border-radius:3px;margin:-2px 0 3px 0;opacity:.9;"></div>',
                        unsafe_allow_html=True,
                    )
                    with st.popover(name, use_container_width=True):
                        st.markdown(
                            f'<div style="font-size:14px;font-weight:800;margin-bottom:5px;">{name}</div>',
                            unsafe_allow_html=True,
                        )
                        if level == "Zone":
                            child_df = filter_scope_df(source_df, "Zone", name)
                            child_summary = make_hierarchy_summary(child_df, "Region")
                            if not child_summary.empty:
                                _render_hierarchy_cards(
                                    child_summary,
                                    f"📍 {name} — Region Details",
                                    "Region",
                                    child_df,
                                    f"{key_prefix}_zone_{row_no}_{col_no}_region",
                                )
                            else:
                                st.caption("No region details available.")
                        elif level == "Region":
                            child_df = filter_scope_df(source_df, "Region", name)
                            child_summary = make_hierarchy_summary(child_df, "Store Name")
                            if not child_summary.empty:
                                _render_hierarchy_cards(
                                    child_summary,
                                    f"📍 {name} — Store Details",
                                    "Store Name",
                                    child_df,
                                    f"{key_prefix}_region_{row_no}_{col_no}_store",
                                )
                            else:
                                st.caption("No store details available.")
                        else:
                            store_df = filter_scope_df(source_df, "Store Name", name)
                            count, total, avg, eligible = kpis(store_df)

                            if {"Target Amount", "Actual Amount"}.issubset(store_df.columns):
                                store_sales = store_df[
                                    ["Target Amount", "Actual Amount"]
                                ].copy()
                                store_sales["Target Amount"] = pd.to_numeric(
                                    store_sales["Target Amount"], errors="coerce"
                                ).fillna(0.0)
                                store_sales["Actual Amount"] = pd.to_numeric(
                                    store_sales["Actual Amount"], errors="coerce"
                                ).fillna(0.0)
                                store_sales = store_sales.drop_duplicates()

                                store_target = float(store_sales["Target Amount"].sum())
                                store_actual = float(store_sales["Actual Amount"].sum())
                                store_achievement = (
                                    (store_actual / store_target) * 100.0
                                    if store_target > 0
                                    else 0.0
                                )
                            else:
                                store_achievement = 0.0

                            st.markdown(
                                f'<div style="display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;">'
                                f'<div><div class="hierarchy-kpi-label">Employees</div><div class="hierarchy-kpi-value">{count:,}</div></div>'
                                f'<div><div class="hierarchy-kpi-label">Incentive</div><div class="hierarchy-kpi-value">₹{total:,.0f}</div></div>'
                                f'<div><div class="hierarchy-kpi-label">Achievement</div><div class="hierarchy-kpi-value">{store_achievement:.2f}%</div></div>'
                                f'<div><div class="hierarchy-kpi-label">Eligible</div><div class="hierarchy-kpi-value">{eligible:,}</div></div>'
                                f'</div>',
                                unsafe_allow_html=True,
                            )
                            _render_eligible_ga_details(store_df)
                    st.markdown(_hierarchy_metric_html(item), unsafe_allow_html=True)


def render_clickable_summary_table(summary, level, query_param, key_prefix):
    """Backward-compatible compact hierarchy renderer; now uses KPI cards/popovers."""
    return _render_hierarchy_cards(summary, f"{level} Details", level, summary, key_prefix)


def render_clickable_summary_card(summary, title, level, query_param, key_prefix, source_df=None):
    """Render compact colorful KPI cards. Clicking an entity opens a Streamlit popover."""
    if summary.empty:
        return None
    if source_df is None:
        source_df = summary
    return _render_hierarchy_cards(summary, title, level, source_df, key_prefix)


def filter_scope_df(df, level, value):
    if df.empty or value is None:
        return df
    return df[df[level].astype(str).str.strip().str.upper() == str(value).strip().upper()].copy()


def get_scoped_applicable_schemes(user, allowed):
    """Return only schemes applicable to a scoped user's assigned geography."""
    role = str(user.get("role", "")).upper()
    if role in {"ADMIN", "VIEWER"}:
        return ["PRERNA", "DHOOM"]

    conn = db_connection()
    try:
        cursor = conn.cursor()
        where = []
        params = []

        if allowed.get("zones") is not None:
            if not allowed["zones"]:
                return []
            placeholders = ",".join(["%s"] * len(allowed["zones"]))
            where.append(f"UPPER(TRIM(sm.zone)) IN ({placeholders})")
            params.extend([str(value).strip().upper() for value in allowed["zones"]])

        if allowed.get("regions") is not None:
            if not allowed["regions"]:
                return []
            placeholders = ",".join(["%s"] * len(allowed["regions"]))
            where.append(f"UPPER(TRIM(sm.region)) IN ({placeholders})")
            params.extend([str(value).strip().upper() for value in allowed["regions"]])

        if allowed.get("store_ids") is not None:
            if not allowed["store_ids"]:
                return []
            placeholders = ",".join(["%s"] * len(allowed["store_ids"]))
            where.append(f"sm.store_id IN ({placeholders})")
            params.extend(allowed["store_ids"])

        if not where:
            return []

        cursor.execute(
            "SELECT DISTINCT UPPER(TRIM(sm.zone)) FROM store_master sm WHERE " + " AND ".join(where),
            params,
        )
        zones = {str(r[0]).strip() for r in cursor.fetchall() if r[0] is not None}

        schemes = []
        if "SOUTH" in zones:
            schemes.append("DHOOM")
        if zones - {"SOUTH"}:
            schemes.append("PRERNA")
        return schemes
    finally:
        conn.close()


def render_scoped_home(prerna, dhoom, allowed, user):
    role = str(user.get("role", "")).upper()
    applicable = get_scoped_applicable_schemes(user, allowed)
    frames = []
    if "PRERNA" in applicable and not prerna.empty:
        frames.append(prerna)
    if "DHOOM" in applicable and not dhoom.empty:
        frames.append(dhoom)
    combined = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    if combined.empty:
        return

    if role == "STORE":
        store_names = sorted(combined["Store Name"].dropna().astype(str).str.strip().drop_duplicates().tolist())
        scope_name = " / ".join(store_names) if store_names else "Store"
        render_scope_kpis(combined, role, scope_name, get_employee_master_count(allowed))
        store_summary = make_hierarchy_summary(combined, "Store Name")
        if not store_summary.empty:
            # Use the exact same Home hierarchy card appearance and the same
            # close/back hierarchy-details dialog used by the scheme pages.
            # Admin Home is intentionally untouched.
            _render_report_hierarchy_cards(
                store_summary,
                "🏬 Store Details",
                "Store Name",
                combined,
                "scoped_store",
                "PRERNA",
            )
        for scheme in applicable:
            df = prerna if scheme == "PRERNA" else dhoom
            if not df.empty:
                st.markdown(f'<div class="summary-title">{scheme} Employee Records</div>', unsafe_allow_html=True)
                render_records_grid(df, scheme, f"store_{scheme}")
        return

    if role == "ZONE":
        zones = allowed.get("zones") or []
        render_scope_kpis(combined, role, " / ".join(str(z) for z in zones), get_employee_master_count(allowed))
        zone_df = combined[combined["Zone"].astype(str).str.strip().isin([str(z).strip() for z in zones])].copy()
        zone_summary = make_hierarchy_summary(zone_df, "Zone")
        if not zone_summary.empty:
            _render_report_hierarchy_cards(
                zone_summary,
                "🌐 Zone Details",
                "Zone",
                zone_df,
                "scoped_zone",
                "PRERNA",
            )
        return

    if role == "REGION":
        regions = allowed.get("regions") or []
        scope_name = " / ".join(str(r) for r in regions) if regions else "Region"
        render_scope_kpis(combined, role, scope_name, get_employee_master_count(allowed))
        region_df = combined[combined["Region"].astype(str).str.strip().isin([str(r).strip() for r in regions])].copy()
        region_summary = make_hierarchy_summary(region_df, "Region")
        if not region_summary.empty:
            _render_report_hierarchy_cards(
                region_summary,
                "📍 Region Details",
                "Region",
                region_df,
                "scoped_region",
                "PRERNA",
            )
        return


def scoped_home_page():
    user = st.session_state.user
    allowed = get_allowed_filters(user)
    months = get_months()
    if not months:
        st.info("No calculated incentive results exist yet.")
        return
    title_col, month_col = st.columns([3.7, 1.3], gap="medium")
    with title_col:
        st.markdown('<div class="page-title">Home</div>', unsafe_allow_html=True)
        st.markdown('<div class="page-subtitle">Access-scoped incentive dashboard</div>', unsafe_allow_html=True)
    with month_col:
        selected_month = st.selectbox("Incentive Month", months, format_func=lambda x: x.strftime("%B %Y"), key="scoped_home_month")
    previous_month = st.session_state.get("scoped_hierarchy_month")
    if previous_month != selected_month:
        st.session_state.pop("scoped_hierarchy_month", None)
        st.session_state["scoped_hierarchy_month"] = selected_month
    prerna = load_result_data(selected_month, "PRERNA", allowed)
    dhoom = load_result_data(selected_month, "DHOOM", allowed)
    render_scoped_home(prerna, dhoom, allowed, user)

# ============================================================
# HOME / OVERALL SUMMARY
# ============================================================


@st.cache_data(ttl=300, show_spinner=False)
def get_hris_active_employee_count(allowed=None):
    """Return count of active HRIS employee population (employment_status != 'Exited')."""
    allowed = allowed or {}
    conn = db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SHOW TABLES LIKE 'one_click_hris_ecom'")
        has_hris_table = cursor.fetchone() is not None

        if has_hris_table:
            where = [
                "h.employee_code IS NOT NULL",
                "TRIM(h.employee_code) <> ''",
                "(UPPER(TRIM(COALESCE(h.employment_status, ''))) IN ('ACTIVE', 'ON NOTICE PERIOD', 'NOTICE PERIOD') "
                " OR (UPPER(TRIM(COALESCE(h.employment_status, ''))) NOT IN ('EXITED', 'INACTIVE', 'LEFT', 'TERMINATED', 'RESIGNED') AND TRIM(COALESCE(h.employment_status, '')) <> ''))"
            ]
            params = []
            if allowed.get("zones"):
                placeholders = ",".join(["%s"] * len(allowed["zones"]))
                where.append(f"UPPER(TRIM(h.zone)) IN ({placeholders})")
                params.extend([str(v).strip().upper() for v in allowed["zones"]])
            if allowed.get("regions"):
                placeholders = ",".join(["%s"] * len(allowed["regions"]))
                where.append(
                    f"EXISTS (SELECT 1 FROM store_master sm "
                    f"WHERE UPPER(TRIM(sm.store_name)) = UPPER(TRIM(h.store)) "
                    f"AND UPPER(TRIM(sm.region)) IN ({placeholders}))"
                )
                params.extend([str(v).strip().upper() for v in allowed["regions"]])
            if allowed.get("store_ids"):
                placeholders = ",".join(["%s"] * len(allowed["store_ids"]))
                where.append(
                    f"EXISTS (SELECT 1 FROM store_master sm "
                    f"WHERE sm.store_id IN ({placeholders}) "
                    f"AND UPPER(TRIM(sm.store_name)) = UPPER(TRIM(h.store)))"
                )
                params.extend(allowed["store_ids"])

            cursor.execute(f"SELECT COUNT(DISTINCT TRIM(h.employee_code)) FROM one_click_hris_ecom h WHERE {' AND '.join(where)}", params)
            row = cursor.fetchone()
            count = int(row[0] or 0)
            if count > 0:
                return count

        # Fallback to employee_master
        where = [
            "em.employee_code IS NOT NULL",
            "TRIM(em.employee_code) <> ''",
            "(em.status IS NULL OR TRIM(em.status) = '' OR UPPER(TRIM(em.status)) NOT IN ('EXITED', 'INACTIVE', 'LEFT', 'TERMINATED', 'RESIGNED'))"
        ]
        params = []
        if allowed.get("zones"):
            placeholders = ",".join(["%s"] * len(allowed["zones"]))
            where.append(f"UPPER(TRIM(em.zone)) IN ({placeholders})")
            params.extend([str(v).strip().upper() for v in allowed["zones"]])
        if allowed.get("regions"):
            placeholders = ",".join(["%s"] * len(allowed["regions"]))
            where.append(f"UPPER(TRIM(em.region)) IN ({placeholders})")
            params.extend([str(v).strip().upper() for v in allowed["regions"]])
        if allowed.get("store_ids"):
            placeholders = ",".join(["%s"] * len(allowed["store_ids"]))
            where.append(
                f"EXISTS (SELECT 1 FROM store_master sm "
                f"WHERE sm.store_id IN ({placeholders}) "
                f"AND UPPER(TRIM(sm.store_name)) = UPPER(TRIM(em.store_name)))"
            )
            params.extend(allowed["store_ids"])

        cursor.execute(f"SELECT COUNT(DISTINCT TRIM(em.employee_code)) FROM employee_master em WHERE {' AND '.join(where)}", params)
        row = cursor.fetchone()
        return int(row[0] or 0)
    finally:
        conn.close()


@st.cache_data(show_spinner=False)
def get_employee_master_count(allowed):
    """Return unique Employee Master population for the current access scope."""
    return get_hris_active_employee_count(allowed)


@st.cache_data(ttl=300, show_spinner=False)
def get_overall_unique_eligible_count(month_str, allowed=None):
    """Return count of distinct employees eligible across all 5 schemes (no double counting)."""
    eligible_codes = set()
    allowed = allowed or {}
    conn = db_connection()
    try:
        cursor = conn.cursor()

        # 1. PRERNA & DHOOM from incentive_calculation
        try:
            m_dt = datetime.strptime(month_str, "%B %Y").date().replace(day=1)
            where_pd = [
                "ic.incentive_month = %s",
                "UPPER(TRIM(ic.eligibility_status)) = 'ELIGIBLE'",
                "em.employee_code IS NOT NULL",
                "TRIM(em.employee_code) <> ''"
            ]
            params_pd = [m_dt]
            if allowed.get("zones"):
                placeholders = ",".join(["%s"] * len(allowed["zones"]))
                where_pd.append(f"UPPER(TRIM(sm.zone)) IN ({placeholders})")
                params_pd.extend([str(v).strip().upper() for v in allowed["zones"]])
            if allowed.get("regions"):
                placeholders = ",".join(["%s"] * len(allowed["regions"]))
                where_pd.append(f"UPPER(TRIM(sm.region)) IN ({placeholders})")
                params_pd.extend([str(v).strip().upper() for v in allowed["regions"]])
            if allowed.get("store_ids"):
                placeholders = ",".join(["%s"] * len(allowed["store_ids"]))
                where_pd.append(f"ic.store_id IN ({placeholders})")
                params_pd.extend(allowed["store_ids"])

            cursor.execute(
                f"SELECT DISTINCT UPPER(TRIM(em.employee_code)) "
                f"FROM incentive_calculation ic "
                f"JOIN employee_master em ON em.employee_id = ic.employee_id "
                f"LEFT JOIN store_master sm ON sm.store_id = ic.store_id "
                f"WHERE {' AND '.join(where_pd)}",
                params_pd
            )
            for r in cursor.fetchall():
                if r[0]: eligible_codes.add(str(r[0]).strip().upper())
        except Exception:
            pass

        # 2. 1Click & 1ClickApp from one_click_calculated_results
        try:
            where_oc = [
                "month_name = %s",
                "UPPER(TRIM(eligible_status)) = 'ELIGIBLE'",
                "employee_code IS NOT NULL",
                "TRIM(employee_code) <> ''"
            ]
            params_oc = [month_str]
            if allowed.get("zones"):
                placeholders = ",".join(["%s"] * len(allowed["zones"]))
                where_oc.append(f"UPPER(TRIM(zone)) IN ({placeholders})")
                params_oc.extend([str(v).strip().upper() for v in allowed["zones"]])
            if allowed.get("regions"):
                placeholders = ",".join(["%s"] * len(allowed["regions"]))
                where_oc.append(f"UPPER(TRIM(region)) IN ({placeholders})")
                params_oc.extend([str(v).strip().upper() for v in allowed["regions"]])
            if allowed.get("store_ids"):
                placeholders = ",".join(["%s"] * len(allowed["store_ids"]))
                where_oc.append(
                    f"EXISTS (SELECT 1 FROM store_master sm WHERE sm.store_id IN ({placeholders}) "
                    f"AND UPPER(TRIM(sm.store_name)) = UPPER(TRIM(one_click_calculated_results.store_name)))"
                )
                params_oc.extend(allowed["store_ids"])

            cursor.execute(
                f"SELECT DISTINCT UPPER(TRIM(employee_code)) FROM one_click_calculated_results WHERE {' AND '.join(where_oc)}",
                params_oc
            )
            for r in cursor.fetchall():
                if r[0]: eligible_codes.add(str(r[0]).strip().upper())
        except Exception:
            pass

        # 3. SnapUp from snapup_calculated_results
        try:
            where_su = [
                "month_name = %s",
                "UPPER(TRIM(eligible_status)) = 'ELIGIBLE'",
                "employee_code IS NOT NULL",
                "TRIM(employee_code) <> ''"
            ]
            params_su = [month_str]
            if allowed.get("zones"):
                placeholders = ",".join(["%s"] * len(allowed["zones"]))
                where_su.append(f"UPPER(TRIM(zone)) IN ({placeholders})")
                params_su.extend([str(v).strip().upper() for v in allowed["zones"]])
            if allowed.get("regions"):
                placeholders = ",".join(["%s"] * len(allowed["regions"]))
                where_su.append(f"UPPER(TRIM(region)) IN ({placeholders})")
                params_su.extend([str(v).strip().upper() for v in allowed["regions"]])
            if allowed.get("store_ids"):
                placeholders = ",".join(["%s"] * len(allowed["store_ids"]))
                where_su.append(
                    f"EXISTS (SELECT 1 FROM store_master sm WHERE sm.store_id IN ({placeholders}) "
                    f"AND UPPER(TRIM(sm.store_name)) = UPPER(TRIM(snapup_calculated_results.store_name)))"
                )
                params_su.extend(allowed["store_ids"])

            cursor.execute(
                f"SELECT DISTINCT UPPER(TRIM(employee_code)) FROM snapup_calculated_results WHERE {' AND '.join(where_su)}",
                params_su
            )
            for r in cursor.fetchall():
                if r[0]: eligible_codes.add(str(r[0]).strip().upper())
        except Exception:
            pass

    except Exception:
        pass
    finally:
        conn.close()

    return len(eligible_codes)


def overall_kpis(prerna, dhoom, allowed):
    employee_count = get_hris_active_employee_count(allowed)

    frames = [df for df in (prerna, dhoom) if not df.empty]
    if not frames:
        return employee_count, 0.0, 0.0, 0

    combined = pd.concat(frames, ignore_index=True)
    _, total, avg, eligible = kpis(combined)
    return employee_count, total, avg, eligible


def make_overall_zone_summary(prerna, dhoom):
    frames = [df for df in (prerna, dhoom) if not df.empty]
    if not frames:
        return pd.DataFrame(columns=["Zone", "Employees", "Incentive", "Avg Achievement", "Eligible"])

    combined = pd.concat(frames, ignore_index=True)
    return make_zone_summary(combined)


def render_overall_kpi_cards(prerna, dhoom, allowed, month_str=None, one_click_summary=None, snapup_summary=None, one_click_app_summary=None):
    # 1. Total Active Employees from HRIS
    emp_count = get_hris_active_employee_count(allowed)

    # 2. Total Incentive across ALL 5 schemes
    p_total = float(pd.to_numeric(prerna.get("Incentive To Be Paid", prerna.get("final_incentive", 0)), errors="coerce").fillna(0.0).sum()) if prerna is not None and not prerna.empty else 0.0
    d_total = float(pd.to_numeric(dhoom.get("Incentive To Be Paid", dhoom.get("final_incentive", 0)), errors="coerce").fillna(0.0).sum()) if dhoom is not None and not dhoom.empty else 0.0
    c_total = float(one_click_summary.get("total", 0.0)) if isinstance(one_click_summary, dict) else (float(pd.to_numeric(one_click_summary.get("Payable Amount", 0), errors="coerce").fillna(0).sum()) if isinstance(one_click_summary, pd.DataFrame) and not one_click_summary.empty else 0.0)
    a_total = float(one_click_app_summary.get("total", 0.0)) if isinstance(one_click_app_summary, dict) else (float(pd.to_numeric(one_click_app_summary.get("Incentive Amount", one_click_app_summary.get("Payable Amount", 0)), errors="coerce").fillna(0).sum()) if isinstance(one_click_app_summary, pd.DataFrame) and not one_click_app_summary.empty else 0.0)
    s_total = float(snapup_summary.get("total", 0.0)) if isinstance(snapup_summary, dict) else (float(pd.to_numeric(snapup_summary.get("Payable Amount", 0), errors="coerce").fillna(0).sum()) if isinstance(snapup_summary, pd.DataFrame) and not snapup_summary.empty else 0.0)

    overall_total_inc = p_total + d_total + c_total + a_total + s_total

    # 3. Total Unique Eligible Employees across ALL 5 schemes (deduplicated: no employee counted twice)
    unique_eligible = get_overall_unique_eligible_count(month_str, allowed) if month_str else 0

    # 4. Avg Achievement: Unique eligible ratio against total active HRIS employees
    avg = (float(unique_eligible) / float(emp_count)) * 100.0 if emp_count > 0 else 0.0

    cards = [
        ("Total Employees", f"{emp_count:,}", "Active in HRIS", "kpi-blue"),
        ("Total Incentive", f"₹{overall_total_inc:,.0f}", "All 5 schemes combined", "kpi-green"),
        ("Avg Achievement", f"{avg:.2f}%", "Overall eligible ratio", "kpi-purple"),
        ("Total Eligible", f"{unique_eligible:,}", "Unique eligible employees", "kpi-orange"),
    ]
    cols = st.columns(4, gap="medium")
    for col, (label, value, foot, css) in zip(cols, cards):
        with col:
            render_html(
                f"""
                <div class="kpi-card {css}" title="{label}: {value} • {foot}">
                    <div class="kpi-label">{label}</div>
                    <div class="kpi-value">{value}</div>
                    <div class="kpi-foot">{foot}</div>
                </div>
                """
            )


def render_home_scheme_summary(prerna, dhoom, one_click_summary=None, snapup_summary=None, one_click_app_summary=None):
    st.markdown('<div class="summary-title">📌 Scheme Summary</div>', unsafe_allow_html=True)

    def _calc_stats(df, scheme_code):
        if df is None or df.empty:
            return 0, 0.0, 0.0, 0
        count, total, _, eligible = kpis(df)
        if "Store Name" in df.columns:
            store_count = df["Store Name"].dropna().astype(str).str.strip().str.upper().replace("", pd.NA).dropna().nunique()
        else:
            store_count = 0

        if store_count == 1 and {"Target Amount", "Actual Amount"}.issubset(df.columns):
            sales = df[["Target Amount", "Actual Amount"]].copy()
            sales["Target Amount"] = pd.to_numeric(sales["Target Amount"], errors="coerce").fillna(0.0)
            sales["Actual Amount"] = pd.to_numeric(sales["Actual Amount"], errors="coerce").fillna(0.0)
            sales = sales.drop_duplicates()
            target = float(sales["Target Amount"].sum())
            actual = float(sales["Actual Amount"].sum())
            avg = (actual / target) * 100.0 if target > 0 else 0.0
        else:
            avg = (float(eligible) / float(count)) * 100.0 if count > 0 else 0.0
        return count, total, avg, eligible

    p_count, p_total, p_avg, p_eligible = _calc_stats(prerna, "PRERNA")
    d_count, d_total, d_avg, d_eligible = _calc_stats(dhoom, "DHOOM")

    if isinstance(one_click_summary, dict):
        c_count = one_click_summary.get("count", 0)
        c_total = one_click_summary.get("total", 0.0)
        c_avg = one_click_summary.get("avg", 0.0)
        c_eligible = one_click_summary.get("eligible", 0)
    elif isinstance(one_click_summary, pd.DataFrame) and not one_click_summary.empty:
        c_count = len(one_click_summary)
        c_total = float(pd.to_numeric(one_click_summary.get("Payable Amount", 0), errors="coerce").fillna(0).sum())
        ach_series = pd.to_numeric(one_click_summary.get("Ach%", 0), errors="coerce").fillna(0)
        c_avg = float(ach_series[ach_series > 0].mean()) if (ach_series > 0).any() else 0.0
        c_eligible = int((one_click_summary.get("Eligible/Not Eligible", "").astype(str).str.upper() == "ELIGIBLE").sum())
    else:
        c_count, c_total, c_avg, c_eligible = 0, 0.0, 0.0, 0

    if isinstance(one_click_app_summary, dict):
        a_count = one_click_app_summary.get("count", 0)
        a_total = one_click_app_summary.get("total", 0.0)
        a_avg = one_click_app_summary.get("avg", 0.0)
        a_eligible = one_click_app_summary.get("eligible", 0)
    elif isinstance(one_click_app_summary, pd.DataFrame) and not one_click_app_summary.empty:
        a_count = len(one_click_app_summary)
        pay_col = "Incentive Amount" if "Incentive Amount" in one_click_app_summary.columns else "Payable Amount"
        if pay_col in one_click_app_summary.columns:
            a_total = float(pd.to_numeric(one_click_app_summary[pay_col], errors="coerce").fillna(0).sum())
        else:
            a_total = 0.0
        ach_col = "App_Achievement%" if "App_Achievement%" in one_click_app_summary.columns else "Ach%"
        if ach_col in one_click_app_summary.columns:
            ach_series = pd.to_numeric(one_click_app_summary[ach_col], errors="coerce").fillna(0)
            a_avg = float(ach_series[ach_series > 0].mean()) if (ach_series > 0).any() else 0.0
        else:
            a_avg = 0.0
        if "Eligible/Not Eligible" in one_click_app_summary.columns:
            a_eligible = int((one_click_app_summary["Eligible/Not Eligible"].astype(str).str.upper() == "ELIGIBLE").sum())
        else:
            a_eligible = 0
    else:
        a_count, a_total, a_avg, a_eligible = 0, 0.0, 0.0, 0

    if isinstance(snapup_summary, dict):
        s_count = snapup_summary.get("count", 0)
        s_total = snapup_summary.get("total", 0.0)
        s_avg = snapup_summary.get("avg", 0.0)
        s_eligible = snapup_summary.get("eligible", 0)
    elif isinstance(snapup_summary, pd.DataFrame) and not snapup_summary.empty:
        s_count = len(snapup_summary)
        s_total = float(pd.to_numeric(snapup_summary.get("Payable Amount", 0), errors="coerce").fillna(0).sum())
        ach_series = pd.to_numeric(snapup_summary.get("Ach%", 0), errors="coerce").fillna(0)
        s_avg = float(ach_series[ach_series > 0].mean()) if (ach_series > 0).any() else 0.0
        s_eligible = int((snapup_summary.get("Eligible/Not Eligible", "").astype(str).str.upper() == "ELIGIBLE").sum())
    else:
        s_count, s_total, s_avg, s_eligible = 0, 0.0, 0.0, 0

    def _render_scheme_card(scheme_name, container_key, btn_key, border_color, count, total, avg, eligible):
        with st.container(key=container_key):
            render_html(
                f"""
                <div class="topbar-card" style="border-color:{border_color}; margin-bottom: 6px;">
                    <div style="font-size:20px;font-weight:800;margin-bottom:10px;">{scheme_name}</div>
                    <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px;">
                        <div><div style="color:#94a2be;font-size:11px;">Employees</div><div style="font-size:20px;font-weight:800;">{count:,}</div></div>
                        <div><div style="color:#94a2be;font-size:11px;">Incentive</div><div style="font-size:20px;font-weight:800;">₹{total:,.0f}</div></div>
                        <div><div style="color:#94a2be;font-size:11px;">Achievement</div><div style="font-size:20px;font-weight:800;">{avg:.2f}%</div></div>
                        <div><div style="color:#94a2be;font-size:11px;">Eligible</div><div style="font-size:20px;font-weight:800;">{eligible:,}</div></div>
                    </div>
                </div>
                """
            )
            if st.button(f"View {scheme_name} Details →", key=btn_key, use_container_width=True, type="secondary"):
                st.session_state["nav_target"] = scheme_name
                st.rerun()

    # Sequence: PRERNA -> DHOOM -> 1Click -> 1ClickApp -> SnapUp in continuous flow without vacant space
    # Row 1: PRERNA & DHOOM
    r1_col1, r1_col2 = st.columns(2, gap="large")
    with r1_col1:
        _render_scheme_card("PRERNA", "nav_card_prerna", "btn_nav_prerna", "#7a45ff55", p_count, p_total, p_avg, p_eligible)
    with r1_col2:
        _render_scheme_card("DHOOM", "nav_card_dhoom", "btn_nav_dhoom", "#16c6e855", d_count, d_total, d_avg, d_eligible)

    st.markdown('<div style="margin-top:14px;"></div>', unsafe_allow_html=True)

    # Row 2: 1Click & 1ClickApp
    r2_col1, r2_col2 = st.columns(2, gap="large")
    with r2_col1:
        _render_scheme_card("1Click", "nav_card_1click", "btn_nav_1click", "#ff6b3555", c_count, c_total, c_avg, c_eligible)
    with r2_col2:
        _render_scheme_card("1ClickApp", "nav_card_1click_app", "btn_nav_1click_app", "#eab30855", a_count, a_total, a_avg, a_eligible)

    st.markdown('<div style="margin-top:14px;"></div>', unsafe_allow_html=True)

    # Row 3: SnapUp (Spanning across full container without vacant space)
    _render_scheme_card("SnapUp", "nav_card_snapup", "btn_nav_snapup", "#10b98155", s_count, s_total, s_avg, s_eligible)


def build_excel_bytes(prerna_df, dhoom_df):
    """Build the downloadable incentive workbook in memory.

    No output/incentive_output folder is created. The workbook is generated
    only when the user requests a download, and the data is already filtered
    according to the logged-in user's access.
    """
    display_columns = [
        "Employee Code", "Employee Name", "Designation", "Grade", 
        "DOJ", "Employee Type", "Work Type", "Paid Days",
        "Store Name", "Zone", "Region",
        "Achievement %", "Incentive To Be Paid", "Eligibility Status",
        "Rejection Reason", "NAPS Continuation", "Old Employee Code(s)",
    ]

    def prepare(df, scheme_code):
        columns = display_columns.copy()
        if scheme_code == "PRERNA":
            columns.extend(["GA", "GA Group"])
        out = df[[c for c in columns if c in df.columns]].copy()
        if "DOJ" in out.columns:
            out["DOJ"] = pd.to_datetime(out["DOJ"], errors="coerce").dt.strftime("%d-%m-%Y").fillna("")
        for col in ["Paid Days", "Achievement %", "Incentive To Be Paid"]:
            if col in out.columns:
                out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0)
        return out

    prerna_out = prepare(prerna_df, "PRERNA")
    dhoom_out = prepare(dhoom_df, "DHOOM")

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        prerna_out.to_excel(writer, sheet_name="PRERNA", index=False)
        dhoom_out.to_excel(writer, sheet_name="DHOOM", index=False)
        for ws in writer.book.worksheets:
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for cell in ws[1]:
                cell.font = cell.font.copy(bold=True)
            for column_cells in ws.columns:
                max_length = max(len(str(cell.value or "")) for cell in column_cells)
                ws.column_dimensions[column_cells[0].column_letter].width = min(35, max(12, max_length + 2))
            if "Achievement %" in [cell.value for cell in ws[1]]:
                achievement_col = [cell.value for cell in ws[1]].index("Achievement %") + 1
                for row in ws.iter_rows(min_row=2, min_col=achievement_col, max_col=achievement_col):
                    row[0].number_format = "0.00"
    buffer.seek(0)
    return buffer.getvalue()


def build_single_scheme_excel_bytes(df, scheme_code):
    empty_other = pd.DataFrame()
    if scheme_code == "PRERNA":
        return build_excel_bytes(df, empty_other)
    return build_excel_bytes(empty_other, df)


def _dismiss_admin_hierarchy():
    st.session_state.pop("admin_hierarchy_path", None)
    st.session_state.pop("admin_hierarchy_source_df", None)


@st.dialog("Hierarchy Details", width="large", on_dismiss=_dismiss_admin_hierarchy)
def _admin_hierarchy_dialog():
    state = st.session_state
    path = state.get("admin_hierarchy_path") or []
    source_df = state.get("admin_hierarchy_source_df")
    if not path or source_df is None:
        return

    # Step back one hierarchy level instead of forcing the user all the way
    # back to the Home page. The dialog's normal close icon can still close
    # the complete hierarchy view.
    if len(path) > 1:
        if st.button("← Back", key="admin_hierarchy_back", use_container_width=False):
            state["admin_hierarchy_path"] = path[:-1]
            st.rerun()

    # Keep every selected level visible. Each new selection is appended below
    # the previous level instead of replacing it.
    for path_no, entry in enumerate(path):
        level = entry["level"]
        name = entry["name"]
        if level == "Zone":
            current_df = filter_scope_df(source_df, "Zone", name)
            title = f"🌐 {name} — Zone Details"
        elif level == "Region":
            current_df = filter_scope_df(source_df, "Region", name)
            title = f"📍 {name} — Region Details"
        else:
            current_df = filter_scope_df(source_df, "Store Name", name)
            title = f"🏬 {name} — Store Details"

        st.markdown(
            f'<div style="font-size:14px;font-weight:850;line-height:1.15;'
            f'margin:2px 0 7px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">'
            f'{title}</div>',
            unsafe_allow_html=True,
        )

        count, total, avg, eligible = kpis(current_df)
        # Keep Achievement identical to the value shown on the card that opened this level.
        avg = float(entry.get("achievement", avg))
        extra_label = None
        extra_value = None
        if level == "Zone":
            extra_label = "Total Regions"
            extra_value = int(current_df["Region"].dropna().astype(str).str.strip().str.upper().replace("", pd.NA).dropna().nunique()) if "Region" in current_df.columns else 0
        elif level == "Region":
            extra_label = "Total Stores"
            extra_value = int(current_df["Store Name"].dropna().astype(str).str.strip().str.upper().replace("", pd.NA).dropna().nunique()) if "Store Name" in current_df.columns else 0
        accent, tint = _hierarchy_card_colors(path_no)
        metric_cells = (
            f'<div><div class="hierarchy-kpi-label">Employees</div><div class="hierarchy-kpi-value">{count:,}</div></div>'
            f'<div><div class="hierarchy-kpi-label">Incentive</div><div class="hierarchy-kpi-value">₹{total:,.0f}</div></div>'
            f'<div><div class="hierarchy-kpi-label">Achievement</div><div class="hierarchy-kpi-value">{avg:.2f}%</div></div>'
            f'<div><div class="hierarchy-kpi-label">Eligible</div><div class="hierarchy-kpi-value">{eligible:,}</div></div>'
        )
        if extra_label is not None:
            metric_cells += f'<div><div class="hierarchy-kpi-label">{extra_label}</div><div class="hierarchy-kpi-value">{extra_value:,}</div></div>'
        st.markdown(
            f'<div class="admin-hierarchy-card" style="border:1px solid {accent};'
            f'border-radius:11px;padding:9px 11px;background:{tint};min-width:0;">'
            f'<div style="font-size:13px;font-weight:850;white-space:nowrap;overflow:hidden;'
            f'text-overflow:ellipsis;margin-bottom:9px;">{name}</div>'
            f'<div style="display:grid;grid-template-columns:repeat({5 if extra_label is not None else 4},minmax(0,1fr));gap:12px;align-items:end;min-width:0;">'
            f'{metric_cells}'
            f'</div></div>',
            unsafe_allow_html=True,
        )

        # Only the last selected level can be drilled into. Earlier levels stay
        # visible and therefore do not close when the next level is selected.
        if path_no != len(path) - 1:
            continue

        if level == "Zone":
            child_level = "Region"
            child_df = current_df
            child_summary = make_hierarchy_summary(child_df, child_level)
            child_title = f"📍 {name} — Region Details"
        elif level == "Region":
            child_level = "Store Name"
            child_df = current_df
            child_summary = make_hierarchy_summary(child_df, child_level)
            child_title = f"🏬 {name} — Store Details"
        else:
            child_summary = pd.DataFrame()
            child_level = None
            child_title = ""

            # PRERNA store drill-down: show only GAs that have eligible
            # employees in this store. DHOOM rows have no GA and are ignored.
            _render_eligible_ga_details(current_df)

        if child_level and not child_summary.empty:
            st.markdown(
                f'<div style="font-size:13px;font-weight:800;margin:10px 0 6px 0;">{child_title}</div>',
                unsafe_allow_html=True,
            )
            # Keep hierarchy cards wide enough to prevent any KPI overlap.
            # Three cards per row is the compact layout for drill-down levels.
            cols_per_row = 3
            rows = [child_summary.iloc[i:i + cols_per_row] for i in range(0, len(child_summary), cols_per_row)]
            for row_no, row in enumerate(rows):
                cols = st.columns(cols_per_row, gap="small")
                for col_no, (_, item) in enumerate(row.iterrows()):
                    with cols[col_no]:
                        child_name = str(item[child_level]).strip()
                        child_accent, child_tint = _hierarchy_card_colors(row_no * cols_per_row + col_no)
                        st.markdown(
                            f'<div class="admin-hierarchy-card" style="border:1px solid {child_accent};'
                            f'border-radius:11px;padding:8px 9px;background:{child_tint};min-width:0;">',
                            unsafe_allow_html=True,
                        )
                        if st.button(
                            child_name,
                            key=f"admin_dialog_child_{path_no}_{row_no}_{col_no}_{child_name}",
                            use_container_width=True,
                        ):
                            state["admin_hierarchy_path"] = path + [{
                                "level": child_level,
                                "name": child_name,
                                "achievement": float(item.get("Avg Achievement", 0.0)),
                            }]
                            st.rerun()
                        st.markdown(_hierarchy_metric_html(item), unsafe_allow_html=True)
                        st.markdown('</div>', unsafe_allow_html=True)
        elif child_level:
            st.caption("No details available.")


def render_admin_hierarchy(prerna, dhoom):
    """Admin Home hierarchy with persistent Zone -> Region -> Store dialog drill-down."""
    frames = [df for df in (prerna, dhoom) if not df.empty]
    if not frames:
        return

    combined = pd.concat(frames, ignore_index=True)
    zone_summary = make_hierarchy_summary(combined, "Zone")
    if zone_summary.empty:
        return

    st.markdown(
        '<div style="font-size:13px;font-weight:800;margin:14px 0 5px 0;line-height:1.1;">🌐 Overall Zone Summary</div>',
        unsafe_allow_html=True,
    )
    # Three cards per row keeps the four KPI values readable on smaller screens.
    cols_per_row = 3
    rows = [zone_summary.iloc[i:i + cols_per_row] for i in range(0, len(zone_summary), cols_per_row)]
    for row_no, row in enumerate(rows):
        cols = st.columns(cols_per_row, gap="small")
        for col_no, (_, item) in enumerate(row.iterrows()):
            with cols[col_no]:
                name = str(item["Zone"]).strip()
                accent, tint = _hierarchy_card_colors(row_no * cols_per_row + col_no)
                st.markdown(
                    f'<div class="admin-hierarchy-card" style="border:1px solid {accent};border-radius:11px;'
                    f'padding:8px 9px;background:{tint};min-width:0;">',
                    unsafe_allow_html=True,
                )
                if st.button(
                    name,
                    key=f"admin_zone_{row_no}_{col_no}_{name}",
                    use_container_width=True,
                ):
                    st.session_state["admin_hierarchy_path"] = [{
                        "level": "Zone",
                        "name": name,
                        "achievement": float(item.get("Avg Achievement", 0.0)),
                    }]
                    st.session_state["admin_hierarchy_source_df"] = combined
                    st.rerun()
                st.markdown(_hierarchy_metric_html(item), unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)

    if st.session_state.get("admin_hierarchy_path"):
        _admin_hierarchy_dialog()


@st.cache_data(ttl=300, show_spinner=False)
def get_1click_table_version(month_name: str) -> str:
    try:
        conn = db_connection()
        cur = conn.cursor()
        cur.execute("SELECT MAX(created_at) FROM one_click_calculated_results WHERE month_name = %s", (month_name,))
        row = cur.fetchone()
        conn.close()
        return str(row[0]) if row and row[0] else ""
    except Exception:
        return ""


def get_cached_1click_summary(month_str=None):
    """Fast lookup of 1Click KPI metrics for Home page without loading the full dataframe."""
    m_name = month_str or get_latest_run_month_str()
    try:
        from one_click_incentive_calculator import load_1click_summary_kpi_from_db
        summary = load_1click_summary_kpi_from_db(m_name)
        if summary and summary.get("count", 0) > 0:
            return summary
    except Exception:
        pass
    if not month_str:
        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}
    try:
        summary, _ = get_cached_1click_bundle(m_name)
        return summary
    except Exception:
        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}


@st.cache_data(ttl=300, show_spinner=False)
def _get_cached_1click_bundle_impl(m_name, version, force_recompute=False):
    try:
        from one_click_incentive_calculator import (
            load_1click_results_from_db,
            save_1click_results_to_db,
            load_and_process_all_1click_data,
            prepare_1click_display_df,
        )

        if not force_recompute:
            # Fast path: load precalculated results directly from DB
            display_df = load_1click_results_from_db(m_name)
            if display_df is not None and not display_df.empty:
                count = len(display_df)
                total = float(display_df["Payable Amount"].sum())
                ach_series = display_df[display_df["Ach%"] > 0]["Ach%"]
                avg = float(ach_series.mean()) if not ach_series.empty else 0.0
                eligible = int((display_df["Eligible/Not Eligible"] == "Eligible").sum())
                summary = {
                    "count": count,
                    "total": total,
                    "avg": round(avg, 2),
                    "eligible": eligible,
                }
                return summary, display_df

        # Only if explicitly forced or database is truly empty, calculate fresh
        merged_df, _, _, _ = load_and_process_all_1click_data(incentive_month=m_name)
        display_df = prepare_1click_display_df(merged_df, month_name=m_name)
        save_1click_results_to_db(display_df, m_name)

        count = len(display_df)
        total = float(display_df["Payable Amount"].sum())
        ach_series = display_df[display_df["Ach%"] > 0]["Ach%"]
        avg = float(ach_series.mean()) if not ach_series.empty else 0.0
        eligible = int((display_df["Eligible/Not Eligible"] == "Eligible").sum())
        summary = {
            "count": count,
            "total": total,
            "avg": round(avg, 2),
            "eligible": eligible,
        }
        return summary, display_df
    except Exception:
        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}, pd.DataFrame()


def get_cached_1click_bundle(month_str=None, force_recompute=False):
    m_name = month_str or get_latest_run_month_str()
    version = get_1click_table_version(m_name)
    return _get_cached_1click_bundle_impl(m_name, version, force_recompute=force_recompute)


def get_cached_1click_excel(month_str=None):
    _, display_df = get_cached_1click_bundle(month_str)
    from one_click_incentive_calculator import build_1click_excel_bytes
    return build_1click_excel_bytes(display_df, sheet_name="1Click")


def get_cached_1click_app_summary(month_str=None):
    """Fast lookup of 1ClickApp KPI metrics for Home page without loading full dataframe."""
    m_name = month_str or get_latest_run_month_str()
    try:
        from one_click_incentive_calculator import load_1click_summary_kpi_from_db
        summary = load_1click_summary_kpi_from_db(m_name, scheme_name="1ClickApp")
        if summary and summary.get("count", 0) > 0:
            return summary
    except Exception:
        pass
    if not month_str:
        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}
    try:
        summary, _ = get_cached_1click_app_bundle(m_name)
        return summary
    except Exception:
        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}


@st.cache_data(ttl=300, show_spinner=False)
def _get_cached_1click_app_bundle_impl(m_name, version, force_recompute=False):
    try:
        from one_click_app_calculator import (
            load_1click_app_results_from_db,
            calculate_and_save_1click_app_incentives,
        )

        if not force_recompute:
            display_df = load_1click_app_results_from_db(m_name)
            if display_df is not None and not display_df.empty:
                count = len(display_df)
                total = float(display_df.get("Incentive Amount", display_df.get("Payable Amount", 0)).sum())
                ach_col = "App_Achievement%" if "App_Achievement%" in display_df.columns else "Ach%"
                ach_series = display_df[display_df[ach_col] > 0][ach_col]
                avg = float(ach_series.mean()) if not ach_series.empty else 0.0
                eligible = int((display_df["Eligible/Not Eligible"] == "Eligible").sum())
                summary = {
                    "count": count,
                    "total": total,
                    "avg": round(avg, 2),
                    "eligible": eligible,
                }
                return summary, display_df

        # Only if explicitly forced or database is empty, calculate fresh
        display_df = calculate_and_save_1click_app_incentives(m_name)
        if display_df is not None and not display_df.empty:
            count = len(display_df)
            total = float(display_df.get("Incentive Amount", display_df.get("Payable Amount", 0)).sum())
            ach_col = "App_Achievement%" if "App_Achievement%" in display_df.columns else "Ach%"
            ach_series = display_df[display_df[ach_col] > 0][ach_col]
            avg = float(ach_series.mean()) if not ach_series.empty else 0.0
            eligible = int((display_df["Eligible/Not Eligible"] == "Eligible").sum())
            summary = {
                "count": count,
                "total": total,
                "avg": round(avg, 2),
                "eligible": eligible,
            }
            return summary, display_df

        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}, pd.DataFrame()
    except Exception:
        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}, pd.DataFrame()


def get_cached_1click_app_bundle(month_str=None, force_recompute=False):
    m_name = month_str or get_latest_run_month_str()
    version = get_1click_table_version(m_name)
    return _get_cached_1click_app_bundle_impl(m_name, version, force_recompute=force_recompute)


def get_cached_1click_app_excel(month_str=None):
    _, display_df = get_cached_1click_app_bundle(month_str)
    from one_click_app_calculator import build_1click_app_excel_bytes
    return build_1click_app_excel_bytes(display_df, sheet_name="1ClickApp")


@st.cache_data(ttl=300, show_spinner=False)
def get_snapup_table_version(month_name: str) -> str:
    try:
        conn = db_connection()
        cur = conn.cursor()
        cur.execute("SELECT UNIX_TIMESTAMP(MAX(created_at)) FROM snapup_calculated_results WHERE month_name = %s", (month_name,))
        row = cur.fetchone()
        conn.close()
        return str(row[0]) if row and row[0] else "0"
    except Exception:
        return ""


@st.cache_data(ttl=300, show_spinner=False)
def _get_cached_snapup_bundle_impl(m_name, version, force_recompute=False):
    try:
        from snapup_incentive_calculator import (
            load_snapup_results_from_db,
            calculate_snapup_incentives,
            save_snapup_results_to_db,
        )

        if not force_recompute:
            display_df = load_snapup_results_from_db(m_name)
            if display_df is not None and not display_df.empty:
                count = len(display_df)
                total = float(pd.to_numeric(display_df.get("Payable Amount", 0), errors="coerce").fillna(0.0).sum())
                ach_series = pd.to_numeric(display_df.get("Ach%", 0), errors="coerce").fillna(0.0)
                avg = float(ach_series[ach_series > 0].mean()) if (ach_series > 0).any() else 0.0
                eligible = int((display_df.get("Eligible/Not Eligible", "").astype(str).str.upper() == "ELIGIBLE").sum())
                summary = {
                    "count": count,
                    "total": total,
                    "avg": round(avg, 2),
                    "eligible": eligible,
                }
                return summary, display_df

        # Recalculate fresh and persist
        calc_df = calculate_snapup_incentives(m_name)
        if calc_df is not None and not calc_df.empty:
            save_snapup_results_to_db(calc_df, m_name)
            display_df = calc_df
            count = len(display_df)
            total = float(pd.to_numeric(display_df.get("Payable Amount", 0), errors="coerce").fillna(0.0).sum())
            ach_series = pd.to_numeric(display_df.get("Ach%", 0), errors="coerce").fillna(0.0)
            avg = float(ach_series[ach_series > 0].mean()) if (ach_series > 0).any() else 0.0
            eligible = int((display_df.get("Eligible/Not Eligible", "").astype(str).str.upper() == "ELIGIBLE").sum())
            summary = {
                "count": count,
                "total": total,
                "avg": round(avg, 2),
                "eligible": eligible,
            }
            return summary, display_df

        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}, pd.DataFrame()
    except Exception:
        return {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}, pd.DataFrame()


def get_cached_snapup_bundle(month_str=None, force_recompute=False):
    m_name = month_str or get_latest_run_month_str()
    version = get_snapup_table_version(m_name)
    return _get_cached_snapup_bundle_impl(m_name, version, force_recompute=force_recompute)


@st.cache_data(ttl=600, show_spinner=False)
def get_cached_snapup_excel(month_str=None):
    _, display_df = get_cached_snapup_bundle(month_str)
    from snapup_incentive_calculator import build_snapup_excel_bytes
    return build_snapup_excel_bytes(display_df) if not display_df.empty else b""


def home_page():
    user = st.session_state.user
    if str(user.get("role", "")).upper() in {"ZONE", "REGION", "STORE"}:
        scoped_home_page()
        return
    allowed = get_allowed_filters(user)
    months = get_months()

    title_col, month_col = st.columns([3.7, 1.3], gap="large")
    with title_col:
        st.markdown('<div class="page-title">Home</div>', unsafe_allow_html=True)
        st.markdown('<div class="page-subtitle">Overall Incentive Performance Summary</div>', unsafe_allow_html=True)
    with month_col:
        if months:
            selected_month = st.selectbox(
                "Incentive Month",
                months,
                format_func=lambda x: x.strftime("%B %Y"),
                key="home_month",
            )
        else:
            selected_month = None

    previous_month = st.session_state.get("admin_hierarchy_month")
    if previous_month != selected_month:
        st.session_state.pop("admin_hierarchy_path", None)
        st.session_state.pop("admin_hierarchy_source_df", None)
        st.session_state["admin_hierarchy_month"] = selected_month

    if selected_month is None:
        st.info("No calculated incentive results exist yet.")
        return

    prerna = load_result_data(selected_month, "PRERNA", allowed)
    dhoom = load_result_data(selected_month, "DHOOM", allowed)

    # Prepare the single monthly Excel download for the Total Eligible card.
    report_role = str(user.get("role", "")).upper()
    report_icon = "📥"

    if report_role == "ADMIN":
        report_label = "Incentive Report"
        report_prefix = "Incentive Report"
    else:
        # Show the actual assigned access scope on the Home download button.
        if report_role == "ZONE":
            scope_values = [str(v).strip() for v in (allowed.get("zones") or []) if str(v).strip()]
            scope_name = " / ".join(scope_values) if scope_values else "Zone"
        elif report_role == "REGION":
            scope_values = [str(v).strip() for v in (allowed.get("regions") or []) if str(v).strip()]
            scope_name = " / ".join(scope_values) if scope_values else "Region"
        else:  # STORE
            conn = db_connection()
            try:
                cursor = conn.cursor()
                store_ids = allowed.get("store_ids") or []
                if store_ids:
                    placeholders = ",".join(["%s"] * len(store_ids))
                    cursor.execute(
                        f"SELECT TRIM(store_name) AS store_name FROM store_master "
                        f"WHERE store_id IN ({placeholders}) "
                        f"AND store_name IS NOT NULL AND TRIM(store_name) <> '' "
                        f"GROUP BY UPPER(TRIM(store_name)) "
                        f"ORDER BY UPPER(TRIM(store_name))",
                        tuple(store_ids),
                    )
                    scope_values = [str(row[0]).strip() for row in cursor.fetchall() if row[0]]
                else:
                    scope_values = []
            finally:
                conn.close()
            scope_name = " / ".join(scope_values) if scope_values else "Store"

        report_label = f"{scope_name} Report"
        report_prefix = scope_name

    # Excel is generated lazily only when the user clicks Download.
    report_file_name = f"{report_prefix} - {selected_month.strftime('%B %Y')}.xlsx"

    m_str = selected_month.strftime("%B %Y") if selected_month else None
    one_click_summary = get_cached_1click_summary(m_str)
    one_click_app_summary = get_cached_1click_app_summary(m_str)
    try:
        from snapup_incentive_calculator import load_snapup_summary_kpi_from_db
        snapup_summary = load_snapup_summary_kpi_from_db(m_str) if m_str else None
        if not snapup_summary or snapup_summary.get("count", 0) == 0:
            snapup_summary = {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}
    except Exception:
        snapup_summary = {"count": 0, "total": 0.0, "avg": 0.0, "eligible": 0}

    st.markdown('<div class="section-shell">', unsafe_allow_html=True)
    st.markdown('<div class="section-title">📊 Overall Summary</div>', unsafe_allow_html=True)
    render_overall_kpi_cards(prerna, dhoom, allowed, m_str, one_click_summary, snapup_summary, one_click_app_summary)

    # Keep the download beside the Incentive Month selector, while leaving
    # the Total Eligible KPI in its original fourth-card position.
    with month_col:
        st.download_button(
            f"{report_icon} {report_label}",
            data=lambda: build_excel_bytes(prerna, dhoom),
            file_name=report_file_name,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
            type="primary",
            key="home_download_report",
            help=(
                "Download complete PRERNA and DHOOM incentive report."
                if report_role == "ADMIN"
                else "Download only the records allowed for your access."
            ),
        )

    render_home_scheme_summary(prerna, dhoom, one_click_summary, snapup_summary, one_click_app_summary)
    if report_role != "ADMIN":
        render_admin_hierarchy(prerna, dhoom)




# ============================================================
# REPORT PAGES
# ============================================================


def _render_report_ga_details(store_df):
    """Show PRERNA store-level GA details with eligible employee counts."""
    if (
        store_df is None
        or store_df.empty
        or "GA" not in store_df.columns
        or "Eligibility Status" not in store_df.columns
    ):
        return

    ga_df = store_df.copy()
    ga_df["GA"] = ga_df["GA"].fillna("").astype(str).str.strip()
    ga_df = ga_df[
        (ga_df["GA"] != "")
        & ga_df["Eligibility Status"].astype(str).str.upper().eq("ELIGIBLE")
    ].copy()
    if ga_df.empty:
        return

    if "Employee Code" in ga_df.columns:
        ga_summary = (
            ga_df.groupby("GA", dropna=False)["Employee Code"]
            .nunique()
            .reset_index(name="Eligible Employees")
            .sort_values("GA")
            .reset_index(drop=True)
        )
    else:
        ga_summary = (
            ga_df.groupby("GA", dropna=False)
            .size()
            .reset_index(name="Eligible Employees")
            .sort_values("GA")
            .reset_index(drop=True)
        )

    st.markdown(
        '<div style="font-size:13px;font-weight:800;margin:12px 0 6px 0;line-height:1.1;">'
        '📌 Eligible GA Details</div>',
        unsafe_allow_html=True,
    )

    cols_per_row = 3
    rows = [
        ga_summary.iloc[i:i + cols_per_row]
        for i in range(0, len(ga_summary), cols_per_row)
    ]
    for row_no, row in enumerate(rows):
        cols = st.columns(cols_per_row, gap="small")
        for col_no, (_, ga_item) in enumerate(row.iterrows()):
            with cols[col_no]:
                ga_name = str(ga_item["GA"]).strip()
                accent, tint = _hierarchy_card_colors(
                    row_no * cols_per_row + col_no
                )
                st.markdown(
                    f'<div class="admin-hierarchy-card" style="border:1px solid {accent};'
                    f'border-radius:11px;padding:8px 9px;background:{tint};min-width:0;">'
                    f'<div style="font-size:13px;font-weight:850;white-space:nowrap;'
                    f'overflow:hidden;text-overflow:ellipsis;margin-bottom:7px;">{ga_name}</div>'
                    f'<div style="font-size:10px;color:#94a2be;">Eligible Employees</div>'
                    f'<div style="font-size:17px;font-weight:850;">{int(ga_item["Eligible Employees"]):,}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )


def _dismiss_report_hierarchy():
    st.session_state.pop("report_hierarchy_path", None)
    st.session_state.pop("report_hierarchy_source_df", None)
    st.session_state.pop("report_hierarchy_scheme", None)


@st.dialog("Hierarchy Details", width="large", on_dismiss=_dismiss_report_hierarchy)
def _report_hierarchy_dialog():
    """PRERNA/DHOOM hierarchy detail view matching the Admin Home dialog."""
    state = st.session_state
    path = state.get("report_hierarchy_path") or []
    source_df = state.get("report_hierarchy_source_df")
    scheme_code = state.get("report_hierarchy_scheme", "PRERNA")

    if not path or source_df is None:
        return

    # Same one-level-back behavior as the Admin Home hierarchy dialog.
    if len(path) > 1:
        if st.button("← Back", key="report_hierarchy_back", use_container_width=False):
            state["report_hierarchy_path"] = path[:-1]
            st.rerun()

    # Keep the selected hierarchy levels visible, exactly like Admin Home.
    for path_no, entry in enumerate(path):
        level = entry["level"]
        name = entry["name"]

        if level == "Zone":
            current_df = filter_scope_df(source_df, "Zone", name)
            title = f"🌐 {name} — Zone Details"
        elif level == "Region":
            current_df = filter_scope_df(source_df, "Region", name)
            title = f"📍 {name} — Region Details"
        else:
            current_df = filter_scope_df(source_df, "Store Name", name)
            title = f"🏬 {name} — Store Details"

        st.markdown(
            f'<div style="font-size:14px;font-weight:850;line-height:1.15;'
            f'margin:2px 0 7px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">'
            f'{title}</div>',
            unsafe_allow_html=True,
        )

        count, total, avg, eligible = kpis(current_df)
        # Keep Achievement identical to the value shown on the card that opened this level.
        avg = float(entry.get("achievement", avg))
        extra_label = None
        extra_value = None

        if level == "Zone":
            extra_label = "Total Regions"
            extra_value = (
                int(current_df["Region"].dropna().astype(str).str.strip()
                    .replace("", pd.NA).dropna().nunique())
                if "Region" in current_df.columns else 0
            )
        elif level == "Region":
            extra_label = "Total Stores"
            extra_value = (
                int(current_df["Store Name"].dropna().astype(str).str.strip()
                    .replace("", pd.NA).dropna().nunique())
                if "Store Name" in current_df.columns else 0
            )

        accent, tint = _hierarchy_card_colors(path_no)
        metric_cells = (
            f'<div><div class="hierarchy-kpi-label">Employees</div><div class="hierarchy-kpi-value">{count:,}</div></div>'
            f'<div><div class="hierarchy-kpi-label">Incentive</div><div class="hierarchy-kpi-value">₹{total:,.0f}</div></div>'
            f'<div><div class="hierarchy-kpi-label">Achievement</div><div class="hierarchy-kpi-value">{avg:.2f}%</div></div>'
            f'<div><div class="hierarchy-kpi-label">Eligible</div><div class="hierarchy-kpi-value">{eligible:,}</div></div>'
        )
        if extra_label is not None:
            metric_cells += (
                f'<div><div class="hierarchy-kpi-label">{extra_label}</div>'
                f'<div class="hierarchy-kpi-value">{extra_value:,}</div></div>'
            )

        st.markdown(
            f'<div class="admin-hierarchy-card" style="border:1px solid {accent};'
            f'border-radius:11px;padding:9px 11px;background:{tint};min-width:0;">'
            f'<div style="font-size:13px;font-weight:850;white-space:nowrap;overflow:hidden;'
            f'text-overflow:ellipsis;margin-bottom:9px;">{name}</div>'
            f'<div style="display:grid;grid-template-columns:repeat('
            f'{5 if extra_label is not None else 4},minmax(0,1fr));gap:12px;'
            f'align-items:end;min-width:0;">{metric_cells}</div></div>',
            unsafe_allow_html=True,
        )

        # Only the last selected level gets the next level, matching Home.
        if path_no != len(path) - 1:
            continue

        if level == "Zone":
            child_level = "Region"
            child_df = current_df
            child_summary = make_hierarchy_summary(child_df, child_level)
            child_title = f"📍 {name} — Region Details"
        elif level == "Region":
            child_level = "Store Name"
            child_df = current_df
            child_summary = make_hierarchy_summary(child_df, child_level)
            child_title = f"🏬 {name} — Store Details"
        else:
            child_level = None
            child_summary = pd.DataFrame()
            child_title = ""

            # PRERNA uses the same eligible-GA section shown at the lowest
            # hierarchy level on Home. DHOOM has no GA hierarchy.
            if scheme_code == "PRERNA":
                _render_eligible_ga_details(current_df)

        if child_level and not child_summary.empty:
            st.markdown(
                f'<div style="font-size:13px;font-weight:800;margin:10px 0 6px 0;">'
                f'{child_title}</div>',
                unsafe_allow_html=True,
            )

            cols_per_row = 3
            rows = [
                child_summary.iloc[i:i + cols_per_row]
                for i in range(0, len(child_summary), cols_per_row)
            ]

            for row_no, row in enumerate(rows):
                cols = st.columns(cols_per_row, gap="small")
                for col_no, (_, item) in enumerate(row.iterrows()):
                    with cols[col_no]:
                        child_name = str(item[child_level]).strip()
                        child_accent, child_tint = _hierarchy_card_colors(
                            row_no * cols_per_row + col_no
                        )

                        st.markdown(
                            f'<div class="admin-hierarchy-card" style="border:1px solid '
                            f'{child_accent};border-radius:11px;padding:8px 9px;'
                            f'background:{child_tint};min-width:0;">',
                            unsafe_allow_html=True,
                        )

                        if st.button(
                            child_name,
                            key=(
                                f"report_dialog_child_{scheme_code}_{path_no}_"
                                f"{row_no}_{col_no}_{child_name}"
                            ),
                            use_container_width=True,
                        ):
                            state["report_hierarchy_path"] = (
                                path + [{
                                    "level": child_level,
                                    "name": child_name,
                                    "achievement": float(item.get("Avg Achievement", 0.0)),
                                }]
                            )
                            st.rerun()

                        st.markdown(_hierarchy_metric_html(item), unsafe_allow_html=True)
                        st.markdown('</div>', unsafe_allow_html=True)

        elif child_level:
            st.caption("No details available.")


def _render_report_hierarchy_cards(summary, title, level, source_df, key_prefix, scheme_code):
    """Render report hierarchy cards; clicking a card opens the Home-style dialog."""
    if summary is None or summary.empty:
        return

    st.markdown(
        f'<div style="font-size:13px;font-weight:800;margin:14px 0 5px 0;line-height:1.1;">'
        f'{title}</div>',
        unsafe_allow_html=True,
    )

    cols_per_row = 3
    rows = [
        summary.iloc[i:i + cols_per_row]
        for i in range(0, len(summary), cols_per_row)
    ]

    for row_no, row in enumerate(rows):
        cols = st.columns(cols_per_row, gap="small")
        for col_no, (_, item) in enumerate(row.iterrows()):
            with cols[col_no]:
                name = str(item[level]).strip()
                accent, tint = _hierarchy_card_colors(
                    row_no * cols_per_row + col_no
                )

                st.markdown(
                    f'<div class="admin-hierarchy-card" style="border:1px solid {accent};'
                    f'border-radius:11px;padding:8px 9px;background:{tint};min-width:0;">',
                    unsafe_allow_html=True,
                )

                if st.button(
                    name,
                    key=f"{key_prefix}_{row_no}_{col_no}_{name}",
                    use_container_width=True,
                ):
                    st.session_state["report_hierarchy_path"] = [{
                        "level": level,
                        "name": name,
                        "achievement": float(item.get("Avg Achievement", 0.0)),
                    }]
                    st.session_state["report_hierarchy_source_df"] = source_df
                    st.session_state["report_hierarchy_scheme"] = scheme_code
                    st.rerun()

                st.markdown(_hierarchy_metric_html(item), unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)

    if st.session_state.get("report_hierarchy_path"):
        _report_hierarchy_dialog()

def render_scheme_hierarchy_summary(df, scheme_code):
    """Render only the hierarchy level immediately below the user's assigned scope.

    ADMIN and VIEWER retain the existing Zone -> Region -> Store hierarchy.
    Scoped users never see an upper-level hierarchy card.
    """
    if df is None or df.empty:
        return

    role = str(st.session_state.user.get("role", "")).upper()

    # IMPORTANT: Do not change ADMIN or VIEWER behavior.
    if role in {"ADMIN", "VIEWER"}:
        zone_summary = make_hierarchy_summary(df, "Zone")
        if zone_summary.empty:
            return
        _render_report_hierarchy_cards(
            zone_summary,
            f"🌐 {scheme_code} — Zone Summary",
            "Zone",
            df,
            f"{scheme_code.lower()}_zone_summary",
            scheme_code,
        )
        return

    # ZONE user: Zone itself is the assigned scope, so show only the level
    # immediately below it — Region.
    if role == "ZONE":
        region_summary = make_hierarchy_summary(df, "Region")
        if region_summary.empty:
            return
        _render_report_hierarchy_cards(
            region_summary,
            f"📍 {scheme_code} — Region Details",
            "Region",
            df,
            f"{scheme_code.lower()}_region_summary",
            scheme_code,
        )
        return

    # REGION user: Region is the assigned scope, so show only Stores.
    if role == "REGION":
        store_summary = make_hierarchy_summary(df, "Store Name")
        if store_summary.empty:
            return
        _render_report_hierarchy_cards(
            store_summary,
            f"🏬 {scheme_code} — Store Details",
            "Store Name",
            df,
            f"{scheme_code.lower()}_store_summary",
            scheme_code,
        )
        return

    # STORE user: the Store is already the assigned scope, so do not show
    # PRERNA/DHOOM Zone Summary or any upper-level hierarchy. At the lowest
    # level, PRERNA shows the same Eligible GA Details used by Home.
    if role == "STORE":
        if scheme_code == "PRERNA":
            _render_eligible_ga_details(df)
        # DHOOM: no separate Store Details card.
        return


def report_page(scheme_code):
    user = st.session_state.user
    allowed = get_allowed_filters(user)
    months = get_months()

    st.markdown(f'<div class="page-title">{scheme_code}</div>', unsafe_allow_html=True)

    if not months:
        st.info("No calculated results available.")
        return

    selected_month = st.selectbox(
        "Incentive Month",
        months,
        format_func=lambda x: x.strftime("%B %Y"),
        key=f"{scheme_code}_month",
    )

    df = load_result_data(selected_month, scheme_code, allowed)
    if df.empty:
        st.info("No records available for your access.")
        return

    render_kpi_cards(df, scheme_code)
    if scheme_code == "PRERNA":
        render_prerna_ga_kpis(df)
    render_scheme_hierarchy_summary(df, scheme_code)
    filtered = render_records_grid(df, scheme_code, "report")


def one_click_page():
    user = st.session_state.user
    months = get_months()

    st.markdown('<div class="page-title">1Click</div>', unsafe_allow_html=True)

    if not months:
        st.info("No calculated results available.")
        return

    selected_month = st.selectbox(
        "Incentive Month",
        months,
        format_func=lambda x: x.strftime("%B %Y"),
        key="1Click_month",
    )
    selected_month_str = selected_month.strftime("%B %Y")

    force_recompute = st.session_state.pop("force_1click_recompute", False)
    toggle_key = "records_open_1Click_report"
    records_open = st.session_state.get(toggle_key, False)

    # Ultra-fast KPI lookup in < 2ms without loading full dataset
    summary = get_cached_1click_summary(selected_month_str)
    count = summary.get("count", 0)
    total = summary.get("total", 0.0)
    avg = summary.get("avg", 0.0)
    eligible = summary.get("eligible", 0)

    if force_recompute:
        with st.spinner("Calculating 1Click incentives..."):
            summary, _ = get_cached_1click_bundle(selected_month_str, force_recompute=True)
            count = summary.get("count", 0)
            total = summary.get("total", 0.0)
            avg = summary.get("avg", 0.0)
            eligible = summary.get("eligible", 0)

    if count == 0 and not force_recompute:
        st.info("No calculated results available for this month.")
        return

    # 4 KPI Cards at top of 1Click page
    cards = [
        ("Employees", f"{count:,}", "Active records", "kpi-blue"),
        ("Incentive", f"₹{total:,.0f}", "Final incentive", "kpi-green"),
        ("Avg Achievement", f"{avg:.2f}%", "Average achievement", "kpi-purple"),
        ("Eligible", f"{eligible:,}", "Eligible employees", "kpi-orange"),
    ]
    cols = st.columns(4, gap="medium")
    for col, (label, value, foot, css) in zip(cols, cards):
        with col:
            render_html(
                f"""
                <div class="kpi-card {css}" title="{label}: {value} • {foot}">
                    <div class="kpi-label">{label}</div>
                    <div class="kpi-value">{value}</div>
                    <div class="kpi-foot">{foot}</div>
                </div>
                """
            )

    st.markdown("<div style='margin-bottom:14px;'></div>", unsafe_allow_html=True)

    # Download button sits above the records bar, aligned to the right, matching PRERNA and DHOOM
    download_row_left, download_row_right = st.columns([0.72, 0.28], gap="small")
    with download_row_left:
        col_r1, _ = st.columns([0.45, 0.55])
        with col_r1:
            if st.button("🔄 Recalculate & Refresh", key="btn_refresh_1click", type="secondary"):
                st.cache_data.clear()
                st.session_state["force_1click_recompute"] = True
                st.rerun()
    with download_row_right:
        st.download_button(
            "⬇️ Download",
            data=lambda: get_cached_1click_excel(selected_month_str),
            file_name=f"1click_employee_records_{selected_month_str.replace(' ', '_').lower()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="download_records_1Click_report",
            help="Download 1Click employee records as Excel",
            use_container_width=True,
            type="primary",
            disabled=(count == 0),
        )

    record_col = st.container()
    if toggle_key not in st.session_state:
        st.session_state[toggle_key] = False

    with record_col:
        arrow = "▼" if records_open else "▶"
        if st.button(
            f"{arrow} 👥 1Click Employee Records  •  {count:,} records",
            key="toggle_1Click_report",
            use_container_width=True,
        ):
            st.session_state[toggle_key] = not records_open
            st.rerun()

        if records_open:
            with st.spinner("Loading records table..."):
                _, display_df = get_cached_1click_bundle(selected_month_str)
            if display_df.empty:
                st.info("No records available.")
            elif not AGGRID_AVAILABLE:
                st.dataframe(
                    display_df,
                    use_container_width=True,
                    hide_index=True,
                    row_height=24,
                    height=650,
                )
            else:
                gb = GridOptionsBuilder.from_dataframe(display_df)
                gb.configure_default_column(
                    sortable=True,
                    resizable=True,
                    filter=True,
                    floatingFilter=False,
                    minWidth=75,
                    rowHeight=25,
                    headerHeight=28,
                    wrapHeaderText=False,
                    autoHeaderHeight=False,
                    suppressHeaderMenuButton=False,
                    menuTabs=["filterMenuTab"],
                )

                number_filter_columns = {"Target", "Sale", "Individual Sale", "Ach%", "Overall Orders", "SOH Orders", "SOH%", "SSF Orders", "SSF%", "RM", "SM", "ASM", "CSA", "Eligible Amount", "Payable Amount"}

                for column in display_df.columns:
                    if column in number_filter_columns:
                        gb.configure_column(
                            column,
                            filter="agNumberColumnFilter",
                            filterParams={
                                "buttons": ["reset", "apply"],
                                "closeOnApply": True,
                            },
                        )
                    else:
                        gb.configure_column(
                            column,
                            filter="agTextColumnFilter",
                            filterParams={
                                "buttons": ["reset", "apply"],
                                "closeOnApply": True,
                            },
                        )

                widths = {
                    "Month": 95, "Scheme": 75, "Store Name": 160,
                    "Zone": 90, "Region": 110, "Site Name": 160, "Emp Code": 95,
                    "Emp Name": 150, "Designation": 150, "Date Of Joining": 100, "DOL": 85,
                    "Target": 90, "Sale": 85, "Individual Sale": 110, "Ach%": 95, "Overall Orders": 105, "SOH Orders": 95, "SOH%": 85, "SSF Orders": 95, "SSF%": 85, "Emp Status": 95, "Group/Desg": 95,
                    "RM": 95, "SM": 95, "ASM": 95, "CSA": 95,
                    "Eligible Amount": 110, "Payable Amount": 120, "Eligible/Not Eligible": 110,
                    "Remarks": 280,
                }
                for col, w in widths.items():
                    if col in display_df.columns:
                        gb.configure_column(col, width=w, minWidth=w)

                for cur_col in ["RM", "SM", "ASM", "CSA", "Eligible Amount", "Payable Amount"]:
                    if cur_col in display_df.columns:
                        gb.configure_column(
                            cur_col,
                            type=["numericColumn"],
                            valueFormatter="params.value != null ? '₹' + Number(params.value).toLocaleString('en-IN', {maximumFractionDigits:2}) : ''",
                        )

                for num_col in ["Target", "Sale", "Individual Sale", "Overall Orders", "SOH Orders", "SSF Orders"]:
                    if num_col in display_df.columns:
                        gb.configure_column(
                            num_col,
                            type=["numericColumn"],
                            valueFormatter="params.value != null ? Number(params.value).toLocaleString('en-IN', {maximumFractionDigits:0}) : ''",
                        )

                for pct_col in ["Ach%", "SOH%", "SSF%"]:
                    if pct_col in display_df.columns:
                        gb.configure_column(
                            pct_col,
                            type=["numericColumn"],
                            valueFormatter="params.value != null ? Number(params.value).toFixed(2) + '%' : ''",
                        )
                if "Eligible/Not Eligible" in display_df.columns:
                    elig_style = JsCode(
                        """
                        function(params) {
                            if (!params.value) return {};
                            const ok = String(params.value).toUpperCase() === 'ELIGIBLE';
                            return {
                                color: ok ? '#10b981' : '#f43f5e',
                                fontWeight: '700',
                            };
                        }
                        """
                    )
                    gb.configure_column(
                        "Eligible/Not Eligible",
                        cellStyle=elig_style,
                    )

                for col in ["Store Name", "Site Name", "Emp Name", "Designation", "Remarks"]:
                    if col in display_df.columns:
                        gb.configure_column(
                            col,
                            cellStyle={
                                "whiteSpace": "nowrap",
                                "textOverflow": "ellipsis",
                            },
                        )

                gb.configure_pagination(
                    paginationAutoPageSize=False,
                    paginationPageSize=25,
                )
                gb.configure_grid_options(
                    rowHeight=25,
                    headerHeight=28,
                    animateRows=True,
                    suppressMenuHide=False,
                    enableCellTextSelection=True,
                    rowSelection="single",
                    suppressHorizontalScroll=False,
                )

                grid_options = gb.build()
                grid_options["domLayout"] = "normal"

                grid_custom_css = {
                    ".ag-header": {
                        "height": "28px !important",
                        "min-height": "28px !important",
                    },
                    ".ag-header-row": {
                        "height": "28px !important",
                    },
                    ".ag-header-cell": {
                        "padding-left": "6px !important",
                        "padding-right": "4px !important",
                    },
                    ".ag-header-cell-label": {
                        "font-size": "11px !important",
                        "font-weight": "700 !important",
                    },
                    ".ag-header-cell-text": {
                        "font-size": "11px !important",
                        "font-weight": "700 !important",
                        "white-space": "nowrap !important",
                        "overflow": "hidden !important",
                        "text-overflow": "ellipsis !important",
                    },
                    ".ag-header-cell-menu-button": {
                        "opacity": "0.85 !important",
                    },
                    ".ag-cell": {
                        "font-size": "11px !important",
                        "line-height": "24px !important",
                        "padding-left": "6px !important",
                        "padding-right": "6px !important",
                    },
                }

                AgGrid(
                    display_df,
                    gridOptions=grid_options,
                    update_mode=GridUpdateMode.NO_UPDATE,
                    data_return_mode="as_input",
                    allow_unsafe_jscode=True,
                    theme="balham",
                    custom_css=grid_custom_css,
                    height=650,
                    fit_columns_on_grid_load=False,
                    key="aggrid_1click_records",
                )


def one_click_app_page():
    user = st.session_state.user
    months = get_months()

    st.markdown('<div class="page-title">1ClickApp</div>', unsafe_allow_html=True)

    if not months:
        st.info("No calculated results available.")
        return

    selected_month = st.selectbox(
        "Incentive Month",
        months,
        format_func=lambda x: x.strftime("%B %Y"),
        key="1ClickApp_month",
    )
    selected_month_str = selected_month.strftime("%B %Y")

    force_recompute = st.session_state.pop("force_1click_app_recompute", False)
    toggle_key = "records_open_1ClickApp_report"
    records_open = st.session_state.get(toggle_key, False)

    # Ultra-fast KPI lookup in < 2ms without loading full dataset
    summary = get_cached_1click_app_summary(selected_month_str)
    count = summary.get("count", 0)
    total = summary.get("total", 0.0)
    avg = summary.get("avg", 0.0)
    eligible = summary.get("eligible", 0)

    if force_recompute:
        with st.spinner("Calculating 1ClickApp incentives..."):
            summary, _ = get_cached_1click_app_bundle(selected_month_str, force_recompute=True)
            count = summary.get("count", 0)
            total = summary.get("total", 0.0)
            avg = summary.get("avg", 0.0)
            eligible = summary.get("eligible", 0)

    if count == 0 and not force_recompute:
        st.info("No calculated results available for this month.")
        return

    # 4 KPI Cards at top of 1ClickApp page
    cards = [
        ("Employees", f"{count:,}", "Active records", "kpi-blue"),
        ("Incentive", f"₹{total:,.0f}", "Final incentive", "kpi-green"),
        ("Avg Achievement", f"{avg:.2f}%", "Average achievement", "kpi-purple"),
        ("Eligible", f"{eligible:,}", "Eligible employees", "kpi-orange"),
    ]
    cols = st.columns(4, gap="medium")
    for col, (label, value, foot, css) in zip(cols, cards):
        with col:
            render_html(
                f"""
                <div class="kpi-card {css}" title="{label}: {value} • {foot}">
                    <div class="kpi-label">{label}</div>
                    <div class="kpi-value">{value}</div>
                    <div class="kpi-foot">{foot}</div>
                </div>
                """
            )

    st.markdown("<div style='margin-bottom:14px;'></div>", unsafe_allow_html=True)

    # Download button sits above the records bar, aligned to the right
    download_row_left, download_row_right = st.columns([0.72, 0.28], gap="small")
    with download_row_left:
        col_r1, _ = st.columns([0.45, 0.55])
        with col_r1:
            if st.button("🔄 Recalculate & Refresh", key="btn_refresh_1click_app", type="secondary"):
                st.cache_data.clear()
                st.session_state["force_1click_app_recompute"] = True
                st.rerun()
    with download_row_right:
        st.download_button(
            "⬇️ Download",
            data=lambda: get_cached_1click_app_excel(selected_month_str),
            file_name=f"1clickapp_employee_records_{selected_month_str.replace(' ', '_').lower()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="download_records_1ClickApp_report",
            help="Download 1ClickApp employee records as Excel",
            use_container_width=True,
            type="primary",
            disabled=(count == 0),
        )

    record_col = st.container()
    if toggle_key not in st.session_state:
        st.session_state[toggle_key] = False

    with record_col:
        arrow = "▼" if records_open else "▶"
        if st.button(
            f"{arrow} 👥 1ClickApp Employee Records  •  {count:,} records",
            key="toggle_1ClickApp_report",
            use_container_width=True,
        ):
            st.session_state[toggle_key] = not records_open
            st.rerun()

        if records_open:
            with st.spinner("Loading records table..."):
                _, display_df = get_cached_1click_app_bundle(selected_month_str)
            if display_df.empty:
                st.info("No records available.")
            elif not AGGRID_AVAILABLE:
                st.dataframe(
                    display_df,
                    use_container_width=True,
                    hide_index=True,
                    row_height=24,
                    height=650,
                )
            else:
                gb = GridOptionsBuilder.from_dataframe(display_df)
                gb.configure_default_column(
                    sortable=True,
                    resizable=True,
                    filter=True,
                    floatingFilter=False,
                    minWidth=75,
                    rowHeight=25,
                    headerHeight=28,
                    wrapHeaderText=False,
                    autoHeaderHeight=False,
                    suppressHeaderMenuButton=False,
                    menuTabs=["filterMenuTab"],
                )

                number_filter_columns = {
                    "Installs",
                    "Active Devices",
                    "Uninstall Devices",
                    "Uninstall 10Plus Days Devices",
                    "Incentive Eligible Device",
                    "Targets",
                    "App_Achievement%",
                    "Individual Sale",
                    "Incentive Amount",
                    "Target",
                    "Sale",
                    "Ach%",
                    "Payable Amount",
                }

                for column in display_df.columns:
                    if column in number_filter_columns:
                        gb.configure_column(
                            column,
                            filter="agNumberColumnFilter",
                            filterParams={
                                "buttons": ["reset", "apply"],
                                "closeOnApply": True,
                            },
                        )
                    else:
                        gb.configure_column(
                            column,
                            filter="agTextColumnFilter",
                            filterParams={
                                "buttons": ["reset", "apply"],
                                "closeOnApply": True,
                            },
                        )

                widths = {
                    "Month": 95,
                    "Scheme": 95,
                    "Store": 175,
                    "Region": 110,
                    "Zone": 90,
                    "Employee Code": 105,
                    "Employee Name": 160,
                    "Designation": 150,
                    "Installs": 95,
                    "Active Devices": 105,
                    "Uninstall Devices": 115,
                    "Uninstall 10Plus Days Devices": 165,
                    "Incentive Eligible Device": 150,
                    "Targets": 95,
                    "App_Achievement%": 125,
                    "Individual Sale": 110,
                    "Incentive Amount": 120,
                    "Eligible/Not Eligible": 125,
                    "Rejection Reason": 280,
                }
                for col, w in widths.items():
                    if col in display_df.columns:
                        gb.configure_column(col, width=w, minWidth=w)

                for cur_col in ["Incentive Amount", "Payable Amount"]:
                    if cur_col in display_df.columns:
                        gb.configure_column(
                            cur_col,
                            type=["numericColumn"],
                            valueFormatter="params.value != null ? '₹' + Number(params.value).toLocaleString('en-IN', {maximumFractionDigits:2}) : ''",
                        )

                for num_col in [
                    "Installs",
                    "Active Devices",
                    "Uninstall Devices",
                    "Uninstall 10Plus Days Devices",
                    "Incentive Eligible Device",
                    "Targets",
                    "Individual Sale",
                    "Target",
                    "Sale",
                ]:
                    if num_col in display_df.columns:
                        gb.configure_column(
                            num_col,
                            type=["numericColumn"],
                            valueFormatter="params.value != null ? Number(params.value).toLocaleString('en-IN', {maximumFractionDigits:0}) : ''",
                        )

                for pct_col in ["App_Achievement%", "Ach%"]:
                    if pct_col in display_df.columns:
                        gb.configure_column(
                            pct_col,
                            type=["numericColumn"],
                            valueFormatter="params.value != null ? Number(params.value).toFixed(2) + '%' : ''",
                        )

                if "Eligible/Not Eligible" in display_df.columns:
                    elig_style = JsCode(
                        """
                        function(params) {
                            if (!params.value) return {};
                            const ok = String(params.value).toUpperCase() === 'ELIGIBLE';
                            return {
                                color: ok ? '#10b981' : '#f43f5e',
                                fontWeight: '700',
                            };
                        }
                        """
                    )
                    gb.configure_column(
                        "Eligible/Not Eligible",
                        cellStyle=elig_style,
                    )

                for col in ["Store", "Store Name", "Site Name", "Employee Name", "Emp Name", "Designation", "Rejection Reason", "Remarks"]:
                    if col in display_df.columns:
                        gb.configure_column(
                            col,
                            cellStyle={
                                "whiteSpace": "nowrap",
                                "textOverflow": "ellipsis",
                            },
                        )

                gb.configure_pagination(
                    paginationAutoPageSize=False,
                    paginationPageSize=25,
                )
                gb.configure_grid_options(
                    rowHeight=25,
                    headerHeight=28,
                    animateRows=True,
                    suppressMenuHide=False,
                    enableCellTextSelection=True,
                    rowSelection="single",
                    suppressHorizontalScroll=False,
                )

                grid_options = gb.build()
                grid_options["domLayout"] = "normal"

                grid_custom_css = {
                    ".ag-header": {
                        "height": "28px !important",
                        "min-height": "28px !important",
                    },
                    ".ag-header-row": {
                        "height": "28px !important",
                    },
                    ".ag-header-cell": {
                        "padding-left": "6px !important",
                        "padding-right": "4px !important",
                    },
                    ".ag-header-cell-label": {
                        "font-size": "11px !important",
                        "font-weight": "700 !important",
                    },
                    ".ag-header-cell-text": {
                        "font-size": "11px !important",
                        "font-weight": "700 !important",
                        "white-space": "nowrap !important",
                        "overflow": "hidden !important",
                        "text-overflow": "ellipsis !important",
                    },
                    ".ag-header-cell-menu-button": {
                        "opacity": "0.85 !important",
                    },
                    ".ag-cell": {
                        "font-size": "11px !important",
                        "line-height": "24px !important",
                        "padding-left": "6px !important",
                        "padding-right": "6px !important",
                    },
                }

                AgGrid(
                    display_df,
                    gridOptions=grid_options,
                    update_mode=GridUpdateMode.NO_UPDATE,
                    data_return_mode="as_input",
                    allow_unsafe_jscode=True,
                    theme="balham",
                    custom_css=grid_custom_css,
                    height=650,
                    fit_columns_on_grid_load=False,
                    key="aggrid_1click_app_records",
                )


def snap_up_page():
    user = st.session_state.user
    months = get_months()
    from snapup_incentive_calculator import load_snapup_rates

    st.markdown('<div class="page-title">SnapUp</div>', unsafe_allow_html=True)

    if not months:
        st.info("No calculated results available.")
        return

    selected_month = st.selectbox(
        "Incentive Month",
        months,
        format_func=lambda x: x.strftime("%B %Y"),
        key="SnapUp_month",
    )
    selected_month_str = selected_month.strftime("%B %Y")

    force_recompute = st.session_state.pop("force_snapup_recompute", False)
    toggle_key = "records_open_SnapUp_report"
    records_open = st.session_state.get(toggle_key, False)

    # Ultra-fast KPI lookup in < 2ms without loading full dataset
    from snapup_incentive_calculator import load_snapup_summary_kpi_from_db
    summary = load_snapup_summary_kpi_from_db(selected_month_str)
    emp_count = summary.get("count", 0)
    total_inc = summary.get("total", 0.0)
    avg_ach = summary.get("avg", 0.0)
    eligible_count = summary.get("eligible", 0)

    if force_recompute:
        with st.spinner("Calculating SnapUp incentives..."):
            summary, _ = get_cached_snapup_bundle(selected_month_str, force_recompute=True)
            emp_count = summary.get("count", 0)
            total_inc = summary.get("total", 0.0)
            avg_ach = summary.get("avg", 0.0)
            eligible_count = summary.get("eligible", 0)

    if emp_count == 0 and not force_recompute:
        st.info("No calculated SnapUp results available for this month.")
        return

    # 4 KPI Cards at top of SnapUp page
    cards = [
        ("Employees", f"{emp_count:,}", "Active records", "kpi-blue"),
        ("Incentive", f"\u20b9{total_inc:,.0f}", "Final incentive", "kpi-green"),
        ("Avg Achievement", f"{avg_ach:.2f}%", "Average achievement", "kpi-purple"),
        ("Eligible", f"{eligible_count:,}", "Eligible employees", "kpi-orange"),
    ]
    cols = st.columns(4, gap="medium")
    for col, (label, value, foot, css) in zip(cols, cards):
        with col:
            render_html(
                f"""
                <div class="kpi-card {css}" title="{label}: {value}   {foot}">
                    <div class="kpi-label">{label}</div>
                    <div class="kpi-value">{value}</div>
                    <div class="kpi-foot">{foot}</div>
                </div>
                """
            )

    st.markdown("<div style='margin-bottom:14px;'></div>", unsafe_allow_html=True)

    # Download and refresh row
    download_row_left, download_row_right = st.columns([0.72, 0.28], gap="small")
    with download_row_left:
        col_r1, _ = st.columns([0.45, 0.55])
        with col_r1:
            if st.button("🔄 Recalculate & Refresh", key="btn_refresh_snapup", type="secondary"):
                st.cache_data.clear()
                st.session_state["force_snapup_recompute"] = True
                st.rerun()

    with download_row_right:
        st.download_button(
            "📥 Download",
            data=lambda: get_cached_snapup_excel(selected_month_str),
            file_name=f"snapup_employee_records_{selected_month_str.replace(' ', '_').lower()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="download_records_SnapUp_report",
            help="Download SnapUp employee records as Excel",
            use_container_width=True,
            type="primary",
            disabled=(emp_count == 0),
        )

    # Employee Records Section
    record_col = st.container()
    if toggle_key not in st.session_state:
        st.session_state[toggle_key] = False

    with record_col:
        arrow = "▼" if records_open else "▶"
        if st.button(
            f"{arrow} 📋 SnapUp Employee Records     {emp_count:,} records",
            key="toggle_SnapUp_report",
            use_container_width=True,
        ):
            st.session_state[toggle_key] = not records_open
            st.rerun()

        if records_open:
            with st.spinner("Loading records table..."):
                _, results_df = get_cached_snapup_bundle(selected_month_str)
            if results_df.empty:
                st.info("No SnapUp records calculated yet for this month. Upload a SnapUp Sales file in 'Upload & Run' to generate incentive reports.")
            elif not AGGRID_AVAILABLE:
                st.dataframe(
                    results_df,
                    use_container_width=True,
                    hide_index=True,
                    row_height=24,
                    height=650,
                )
            else:
                gb = GridOptionsBuilder.from_dataframe(results_df)
                gb.configure_default_column(
                    sortable=True,
                    resizable=True,
                    filter=True,
                    floatingFilter=False,
                    minWidth=75,
                    rowHeight=25,
                    headerHeight=28,
                    wrapHeaderText=False,
                    autoHeaderHeight=False,
                    suppressHeaderMenuButton=False,
                    menuTabs=["filterMenuTab"],
                )

                number_filter_columns = {
                    "Target", "Sale", "Individual Sale", "Ach%",
                    "ZBH", "ROM", "RM", "SM", "Associate",
                    "Eligible Amount", "Payable Amount",
                }

                for column in results_df.columns:
                    if column in number_filter_columns:
                        gb.configure_column(
                            column,
                            filter="agNumberColumnFilter",
                            filterParams={
                                "buttons": ["reset", "apply"],
                                "closeOnApply": True,
                            },
                        )
                    else:
                        gb.configure_column(
                            column,
                            filter="agTextColumnFilter",
                            filterParams={
                                "buttons": ["reset", "apply"],
                                "closeOnApply": True,
                            },
                        )

                widths = {
                    "Month": 95, "Scheme": 80, "Store Name": 160,
                    "Zone": 90, "Region": 110, "Site Name": 160, "Emp Code": 95,
                    "Emp Name": 150, "Designation": 150, "Date Of Joining": 100, "DOL": 85,
                    "Target": 90, "Sale": 85, "Individual Sale": 110, "Ach%": 95,
                    "ZBH": 95, "ROM": 95, "RM": 95, "SM": 95, "Associate": 95,
                    "Eligible Amount": 110, "Payable Amount": 120, "Eligible/Not Eligible": 110,
                    "Remarks": 280,
                }
                for col, w in widths.items():
                    if col in results_df.columns:
                        gb.configure_column(col, width=w, minWidth=w)

                for cur_col in ["ZBH", "ROM", "RM", "SM", "Associate", "Eligible Amount", "Payable Amount"]:
                    if cur_col in results_df.columns:
                        gb.configure_column(
                            cur_col,
                            type=["numericColumn"],
                            valueFormatter="params.value != null ? '\u20b9' + Number(params.value).toLocaleString('en-IN', {maximumFractionDigits:2}) : ''",
                        )

                for num_col in ["Target", "Sale", "Individual Sale"]:
                    if num_col in results_df.columns:
                        gb.configure_column(
                            num_col,
                            type=["numericColumn"],
                            valueFormatter="params.value != null ? Number(params.value).toLocaleString('en-IN', {maximumFractionDigits:0}) : ''",
                        )

                if "Ach%" in results_df.columns:
                    gb.configure_column(
                        "Ach%",
                        type=["numericColumn"],
                        valueFormatter="params.value != null ? Number(params.value).toFixed(2) + '%' : ''",
                    )

                if "Eligible/Not Eligible" in results_df.columns:
                    elig_style = JsCode(
                        """
                        function(params) {
                            if (!params.value) return {};
                            const ok = String(params.value).toUpperCase() === 'ELIGIBLE';
                            return {
                                color: ok ? '#10b981' : '#f43f5e',
                                fontWeight: '700',
                            };
                        }
                        """
                    )
                    gb.configure_column(
                        "Eligible/Not Eligible",
                        cellStyle=elig_style,
                    )

                for col in ["Store Name", "Site Name", "Emp Name", "Designation", "Remarks"]:
                    if col in results_df.columns:
                        gb.configure_column(
                            col,
                            cellStyle={
                                "whiteSpace": "nowrap",
                                "textOverflow": "ellipsis",
                            },
                        )

                gb.configure_pagination(
                    paginationAutoPageSize=False,
                    paginationPageSize=25,
                )
                gb.configure_grid_options(
                    rowHeight=25,
                    headerHeight=28,
                    animateRows=True,
                    suppressMenuHide=False,
                    enableCellTextSelection=True,
                    rowSelection="single",
                    suppressHorizontalScroll=False,
                )

                grid_options = gb.build()
                grid_options["domLayout"] = "normal"

                grid_custom_css = {
                    ".ag-header": {
                        "height": "28px !important",
                        "min-height": "28px !important",
                    },
                    ".ag-header-row": {
                        "height": "28px !important",
                    },
                    ".ag-header-cell": {
                        "padding-left": "6px !important",
                        "padding-right": "4px !important",
                    },
                    ".ag-header-cell-label": {
                        "font-size": "11px !important",
                        "font-weight": "700 !important",
                    },
                    ".ag-header-cell-text": {
                        "font-size": "11px !important",
                        "font-weight": "700 !important",
                        "white-space": "nowrap !important",
                        "overflow": "hidden !important",
                        "text-overflow": "ellipsis !important",
                    },
                    ".ag-header-cell-menu-button": {
                        "opacity": "0.85 !important",
                    },
                    ".ag-cell": {
                        "font-size": "11px !important",
                        "line-height": "24px !important",
                        "padding-left": "6px !important",
                        "padding-right": "6px !important",
                    },
                }

                AgGrid(
                    results_df,
                    gridOptions=grid_options,
                    update_mode=GridUpdateMode.NO_UPDATE,
                    data_return_mode="as_input",
                    allow_unsafe_jscode=True,
                    theme="balham",
                    custom_css=grid_custom_css,
                    height=650,
                    fit_columns_on_grid_load=False,
                    key="aggrid_snapup_records",
                )

    with st.expander("📋 SnapUp Incentive Rate Card & Model Slabs", expanded=False):
        from snapup_incentive_calculator import load_snapup_rates
        rates = load_snapup_rates()
        if rates:
            rate_disp = pd.DataFrame(rates)[["category", "model", "zbh", "rom", "rm", "sm", "associate", "total", "sp"]]
            rate_disp.columns = ["Category", "Model", "ZBH (\u20b9)", "ROM (\u20b9)", "RM (\u20b9)", "SM (\u20b9)", "Associate (\u20b9)", "Total (\u20b9)", "SP (\u20b9)"]
            st.dataframe(rate_disp, use_container_width=True, hide_index=True)



# ============================================================
# DEVELOPMENT CALCULATOR
# ============================================================


def run_existing_calculator_page():
    st.markdown('<div class="page-title">Run Calculator</div>', unsafe_allow_html=True)
    st.warning(
        "The current uploaded calculator is a command-line program. It is kept here as a development utility until the Phase 3 integration refactor is completed."
    )

    calculator_path = EXISTING_SCRIPTS["calculator"]
    if not calculator_path.exists():
        st.error(f"Calculator script not found: {calculator_path}")
        return

    st.code(str(calculator_path))
    if st.button("Run Existing Calculator (development only)", type="secondary"):
        try:
            result = subprocess.run(
                ["python", str(calculator_path)],
                cwd=str(calculator_path.parent),
                capture_output=True,
                text=True,
                timeout=900,
            )
            if result.stdout:
                st.text_area("Calculator output", result.stdout, height=400)
            if result.returncode != 0:
                st.error(result.stderr or "Calculator returned a non-zero exit code.")
            else:
                st.success("Calculator completed.")
        except subprocess.TimeoutExpired:
            st.error("Calculator timed out.")
        except Exception as exc:
            st.error(str(exc))


# ============================================================
# MAIN
# ============================================================



# ============================================================
# EMPLOYEE INCENTIVE TRACKER PAGE
# ============================================================

def employee_incentive_tracker_page():
    user = st.session_state.user
    role = str(user.get("role", "")).upper()
    is_employee = (role == "EMPLOYEE")

    from employee_tracker import get_employee_tracker_data, render_employee_tracker_html, build_employee_tracker_excel

    months = get_months()
    if not months:
        st.info("No incentive calculation months found in the system.")
        return

    if is_employee:
        emp_code = str(user.get("emp_code") or user.get("username", "")).strip()
        with st.sidebar:
            if vmart_logo_uri and unlimited_logo_uri and limeroad_logo_uri:
                st.markdown(
                    f'<div style="display:flex;justify-content:center;align-items:center;gap:0.5px;line-height:0;">'
                    f'<img src="{vmart_logo_uri}" style="width:48px;height:48px;object-fit:contain;display:block;">'
                    f'<img src="{unlimited_logo_uri}" style="width:48px;height:48px;object-fit:contain;display:block;">'
                    f'<img src="{limeroad_logo_uri}" style="width:48px;height:48px;object-fit:contain;display:block;">'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            render_html(
                f"""
                <div class="brand">
                    <div class="brand-title">V MART<br>Incentive Tracker</div>
                    <div class="brand-subtitle">Employee Self-Service Portal</div>
                </div>
                """
            )
            st.markdown(f"**👤 {user['display_name']}**")
            st.caption(f"Employee Code: **{emp_code}**")
            if user.get("designation"):
                st.caption(f"Designation: **{user['designation']}**")
            if user.get("store_name"):
                st.caption(f"Location: **{user['store_name']}**")
            if user.get("zone"):
                st.caption(f"Zone: **{user['zone']}**")

            st.markdown("<div style='margin-top:20px;'></div>", unsafe_allow_html=True)
            if st.button("🚪 Logout", use_container_width=True, type="secondary"):
                logout_user(None, f"Employee logout for {emp_code}")

        st.markdown('<div class="page-title">My Incentive Tracker</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="page-subtitle">Track your approved incentive payout details across all schemes.</div>',
            unsafe_allow_html=True,
        )

        col_m, col_btn = st.columns([0.65, 0.35], gap="medium", vertical_alignment="bottom")
        with col_m:
            selected_month = st.selectbox(
                "Select Incentive Month",
                months,
                format_func=lambda x: x.strftime("%B %Y"),
                key="emp_tracker_month",
            )
    else:
        st.markdown('<div class="page-title">Employee Incentive Tracker</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="page-subtitle">View and verify approved employee incentive payout details across all schemes.</div>',
            unsafe_allow_html=True,
        )
        col_search, col_m, col_btn = st.columns([0.35, 0.35, 0.30], gap="medium", vertical_alignment="bottom")
        with col_search:
            default_c = st.session_state.get("admin_emp_search_code", "10595")
            emp_code = st.text_input("Search Employee Code", value=default_c, key="admin_emp_search_input").strip()
            st.session_state["admin_emp_search_code"] = emp_code
        with col_m:
            selected_month = st.selectbox(
                "Select Incentive Month",
                months,
                format_func=lambda x: x.strftime("%B %Y"),
                key="admin_tracker_month",
            )

    tracker_data = get_employee_tracker_data(emp_code, selected_month)

    with col_btn:
        if tracker_data:
            excel_bytes = build_employee_tracker_excel(tracker_data)
            st.download_button(
                "📥 Download Incentive Sheet",
                data=excel_bytes,
                file_name=f"incentive_tracker_{emp_code}_{selected_month.strftime('%b_%Y').lower()}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="download_emp_tracker_excel",
                use_container_width=True,
                type="primary",
            )

    if not tracker_data:
        st.warning(f"No profile or records found for Employee Code '{emp_code}'.")
        return

    # Render tracker card matching user image
    tracker_html = render_employee_tracker_html(tracker_data)
    render_html(tracker_html)


def main():
    # 1. Check for authenticated session in active tab session_state or tab query params
    if "user" not in st.session_state:
        auth_token = None
        try:
            auth_token = st.query_params.get("auth")
        except Exception:
            pass

        if auth_token:
            user_data = get_auth_session(str(auth_token))
            if user_data:
                st.session_state.user = user_data

    # 2. If not authenticated, require login - NO access granted without credentials
    if "user" not in st.session_state:
        login_screen()
        return

    user = st.session_state.user

    # Employee Role routing: Dedicated Incentive Tracker View ONLY!
    if str(user.get("role", "")).upper() == "EMPLOYEE":
        employee_incentive_tracker_page()
        return

    with st.sidebar:
        # Show brand logos with minimal hairline spacing and centered at the top of the navigation sidebar.
        if vmart_logo_uri and unlimited_logo_uri and limeroad_logo_uri:
            st.markdown(
                f'<div style="display:flex;justify-content:center;align-items:center;gap:0.5px;line-height:0;">'
                f'<img src="{vmart_logo_uri}" style="width:48px;height:48px;object-fit:contain;display:block;">'
                f'<img src="{unlimited_logo_uri}" style="width:48px;height:48px;object-fit:contain;display:block;">'
                f'<img src="{limeroad_logo_uri}" style="width:48px;height:48px;object-fit:contain;display:block;">'
                f'</div>',
                unsafe_allow_html=True,
            )
        render_html(
            f"""
            <div class="brand">
                <div class="brand-title">V MART<br>Performance Incentive</div>
                <div class="brand-subtitle">Performance & Incentive Control Center</div>
            </div>
            <div style="margin: 3px 0 7px 0;">
                <div style="font-weight: 700; font-size: 13.5px; color: #0f172a; line-height: 1.2;">{user['display_name']}</div>
                <div style="font-size: 11.5px; color: #64748b; font-weight: 500; margin-top: 1px;">Role: {user['role']}</div>
            </div>
            <div style="font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; color: #64748b; margin-bottom: 3px;">Navigation</div>
            """
        )

        if user["role"] == "ADMIN":
            page_options = ["Home", "PRERNA", "DHOOM", "1Click", "1ClickApp", "SnapUp", "Employee Tracker", "Upload & Run", "Run History", "User Access"]
        elif user["role"] == "1CLICK_ADMIN":
            page_options = ["1Click", "1ClickApp", "Upload & Run"]
        elif user["role"] == "VIEWER":
            page_options = ["Home", "PRERNA", "DHOOM", "1Click", "1ClickApp", "SnapUp", "Employee Tracker"]
        else:
            allowed_nav = get_allowed_filters(user)
            applicable_nav = get_scoped_applicable_schemes(user, allowed_nav)
            # Non-ADMIN users do not get a Home page. They see only the
            # scheme(s) applicable to their assigned Zone / Region / Store.
            page_options = applicable_nav

        # 1. Handle card navigation requests from Home page
        if "nav_target" in st.session_state:
            target_nav = st.session_state.pop("nav_target")
            if target_nav in page_options:
                st.session_state["nav_radio_page"] = target_nav
                if target_nav == "Upload & Run":
                    st.session_state.upload_scheme_selection = "PRERNA"
                try:
                    st.query_params["page"] = target_nav
                except Exception:
                    pass

        # 2. Handle initial page load from URL query params (e.g. browser refresh or direct link)
        elif "_nav_initialized" not in st.session_state:
            st.session_state["_nav_initialized"] = True
            qp_val = st.query_params.get("page")
            if qp_val and qp_val in page_options:
                st.session_state["nav_radio_page"] = qp_val
                if qp_val == "Upload & Run":
                    st.session_state.upload_scheme_selection = "PRERNA"

        # 3. Ensure a valid active page is selected in session state
        if "nav_radio_page" not in st.session_state or st.session_state["nav_radio_page"] not in page_options:
            st.session_state["nav_radio_page"] = page_options[0]

        # 4. Render the sidebar navigation radio
        page = st.radio("Navigation", page_options, key="nav_radio_page", label_visibility="collapsed")
        try:
            if st.query_params.get("page") != page:
                st.query_params["page"] = page
        except Exception:
            pass

        last_page = st.session_state.get("_last_visited_nav_page")
        if last_page != page:
            st.session_state["_last_visited_nav_page"] = page

        if st.button("Logout", use_container_width=True):
            logout_user(user.get("user_id"), "")

    if page == "Home":
        home_page()
    elif page == "PRERNA":
        report_page("PRERNA")
    elif page == "DHOOM":
        report_page("DHOOM")
    elif page == "1Click":
        one_click_page()
    elif page == "1ClickApp":
        one_click_app_page()
    elif page == "SnapUp":
        snap_up_page()
    elif page == "Employee Tracker":
        employee_incentive_tracker_page()
    elif page == "Upload & Run":
        admin_upload_page()
    elif page == "Run History":
        admin_history_page()
    elif page == "User Access":
        admin_user_management()


if __name__ == "__main__":
    main()
