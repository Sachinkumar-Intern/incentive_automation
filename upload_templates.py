"""
Centralized Excel template generator for every upload section across the application.
Templates are cached in memory for zero-latency download button rendering.
"""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


EXCEL_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _build_excel_bytes(
    sheet_name: str,
    headers: list[str],
    sample_rows: list[list[Any]],
) -> bytes:
    """Create a formatted .xlsx workbook in memory with header styling and sample rows."""
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]

    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="0F172A")
    center_align = Alignment(horizontal="center", vertical="center")
    left_align = Alignment(horizontal="left", vertical="center")
    thin_side = Side(style="thin", color="CBD5E1")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = center_align
        cell.border = border

    ws.row_dimensions[1].height = 24

    for row_idx, row_vals in enumerate(sample_rows, start=2):
        for col_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.font = body_font
            cell.alignment = center_align if isinstance(val, (int, float)) else left_align
            cell.border = border
        ws.row_dimensions[row_idx].height = 20

    for col_idx, header in enumerate(headers, start=1):
        max_len = len(str(header))
        for row_vals in sample_rows:
            if col_idx - 1 < len(row_vals) and row_vals[col_idx - 1] is not None:
                max_len = max(max_len, len(str(row_vals[col_idx - 1])))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 14), 38)

    ws.freeze_panes = "A2"
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


TEMPLATE_SPECS: dict[str, tuple[str, str, list[str], list[list[Any]]]] = {
    # ------------------------------------------------------------------
    # PRERNA / DHOOM Templates
    # ------------------------------------------------------------------
    "employee_master": (
        "employee_master_template.xlsx",
        "Employee_Master",
        [
            "Employee Type", "Employee Code", "NAPS TO PT", "Employee Name",
            "Grade", "Designation", "Date Of joining", "Date Of Leaving",
            "Zone", "Region", "Store Name",
        ],
        [
            ["FT", "10595", "", "RAJNIKANT", "G1", "Associate", "2022-06-01", "", "North", "DELHI NCR", "LAXMINAGAR"],
        ],
    ),
    "attendance": (
        "attendance_template.xlsx",
        "Attendance",
        [
            "Employee Code", "Designation", "Employee Name",
            "LV", "A", "WO", "HD", "HL", "P", "Total Days", "Paid Days",
        ],
        [
            ["10595", "Associate", "RAJNIKANT", 1, 0, 4, 0, 1, 24, 30, 30],
        ],
    ),
    "store_master": (
        "store_master_template.xlsx",
        "Store_Master",
        ["Store Name", "REGION", "Zone", "Store Type", "DOO", "Store Grade"],
        [["LAXMINAGAR", "DELHI NCR", "North", "V-Mart", "2018-04-15", "A"]],
    ),
    "monthly_ga": (
        "monthly_ga_assignment_template.xlsx",
        "Monthly_GA_Assignment",
        ["Employee Code", "Employee Name", "GA"],
        [["10595", "RAJNIKANT", "M-ETN"]],
    ),
    "south_sales": (
        "south_sales_template.xlsx",
        "SOUTH_Sales",
        ["Region", "Store Name", "Net Sales", "Target", "Achievement %"],
        [["TAMIL NADU", "VELLORE", 5250000, 5000000, 105.0]],
    ),
    "ga_sales": (
        "ga_wise_sales_template.xlsx",
        "GA_Wise_Sales",
        ["Store Name", "GA Master.Group Alias", "Net Sales", "Target", "Achievement %"],
        [["LAXMINAGAR", "M-ETN", 350000, 300000, 116.67]],
    ),
    # ------------------------------------------------------------------
    # Shared 1Click / 1ClickApp / SnapUp Templates
    # ------------------------------------------------------------------
    "hris": (
        "hris_ecom_template.xlsx",
        "HRIS_ECOM",
        [
            "Employee Code", "Employment Status", "Employee Name", "Firstname", "Lastname",
            "Vertical", "Department", "Zone", "Store", "Official Email Address",
            "Joining Date", "Designation Name", "Mobile Number",
        ],
        [
            [
                "10595", "Active", "RAJNIKANT", "RAJNIKANT", "",
                "Retail", "Store Operations", "North", "LAXMINAGAR", "10595@vmartretail.com",
                "2022-06-01", "Associate", "9876543210",
            ],
        ],
    ),
    "one_click_store_master": (
        "store_master_1click_template.xlsx",
        "Store_Master",
        [
            "Site Code", "Store Name", "Region", "Zone", "Store Type", "DOO",
            "Store Grade", "Tier", "ASM Code", "ASM Name", "SM Code", "SM Name",
            "RM Code", "RM Name", "ROM Code", "ROM", "ZBH Code", "ZBH Name",
        ],
        [
            [
                "DL01", "LAXMINAGAR", "DELHI NCR", "North", "V-Mart", "2018-04-15",
                "A", "Tier 1", "20101", "AMIT SHARMA", "20102", "ROHIT VERMA",
                "20103", "SURESH GUPTA", "20104", "VIKAS MEHTA", "20105", "ANIL KAPOOR",
            ],
        ],
    ),
    "omni_orders": (
        "omni_orders_report_template.xlsx",
        "Omni_Orders_Report",
        [
            "orderid", "suborderid", "unique_item_id", "suborder_state",
            "order_commit_time", "uiproduct_id", "variant_id", "selling_price",
            "brand", "vendor_style_code", "awb", "transporter", "delivery_rto_date",
            "return_awb1", "return_transporter1", "vendor_delivery_date1",
            "return_awb2", "return_transporter2", "vendor_delivery_date2",
            "warehouseid", "warehousename", "warehousecity", "warehousepincode",
            "warehouse_region", "warehouse_zone", "return_reason", "is_returned",
            "warehouse_qc_reject_reason", "cancel_reason", "cancel_user",
            "is_refund_delayed", "spot_orders", "order_timestamp",
            "order_confirm_time", "invoicedate", "manifestdate",
            "first_attempt_date", "store_code", "store", "sitecode", "site_name",
            "region", "zone", "size", "inventory", "inventory_last_modified",
            "edd", "awb_activated", "customer_mobile", "city", "state",
            "self_checkout", "platform", "coupon_name", "item_cart_discount",
            "gmv", "eoss_offer_applied", "payment_gateway", "is_cod",
            "current_transaction_id", "employee_code", "undelivered_reason",
        ],
        [
            [
                "ORD100001", "SUB100001", "ITEM100001", "ORDER_DELIVERED",
                "2026-09-10 14:30:00", "UIP1001", "VAR1001", 999.00,
                "VMART", "STYLE01", "AWB123456", "Delhivery", "2026-09-14",
                "", "", "",
                "", "", "",
                "WH01", "WH DELHI", "Delhi", "110092",
                "DELHI NCR", "North", "", "false",
                "", "", "",
                "false", "false", "2026-09-10 14:25:00",
                "2026-09-10 14:28:00", "2026-09-11 10:00:00", "2026-09-11 15:00:00",
                "2026-09-13 12:00:00", "DL01", "LAXMINAGAR", "DL01", "LAXMINAGAR",
                "DELHI NCR", "North", "L", "SOH", "2026-09-10 14:20:00",
                "2026-09-15 18:00:00", "true", "9999999999", "Delhi", "Delhi",
                "false", "web", "", 0.00,
                999.00, "false", "razorpay", "false",
                "TXN100001", "10595", "",
            ],
        ],
    ),
    "monthly_store_target": (
        "monthly_store_target_template.xlsx",
        "Monthly_Store_Target",
        ["Zone", "Region", "Site Name", "Store", "Type", "Category", "Month Target"],
        [["North", "DELHI NCR", "LAXMINAGAR", "DL01", "V-Mart", "A", 150]],
    ),
    # ------------------------------------------------------------------
    # 1ClickApp Templates
    # ------------------------------------------------------------------
    "app_store_wise": (
        "store_wise_app_report_template.xlsx",
        "Store_Wise_App_Report",
        [
            "Zone", "Region", "Store", "Store Type", "Installs", "Active Devices",
            "Uninstall Devices", "Uninstall 10Plus Days Devices", "Incentive Eligible Device",
            "Targets", "Active Device %", "Uninstall Device %", "App Achievement %",
            "AIFB%", "Enriched Device Count", "Enriched Device %", "Orders",
            "1CFB %", "Fashion Bills",
        ],
        [
            [
                "North", "DELHI NCR", "DL01-VMART LAXMINAGAR", "V-Mart", 250, 220,
                30, 10, 210, 200, 88.0, 12.0, 125.0,
                15.0, 180, 72.0, 95, 18.0, 520,
            ],
        ],
    ),
    "app_emp_install": (
        "emp_app_install_report_template.xlsx",
        "EMP_App_Install_Report",
        [
            "Install Date", "Employee Code", "Install Devices",
            "Active Devices", "Uninstall 10+ Days", "Incentive Eligible Devices",
        ],
        [
            ["2026-09-10", "10595", 25, 22, 2, 20],
        ],
    ),
    # ------------------------------------------------------------------
    # SnapUp Templates
    # ------------------------------------------------------------------
    "snapup_sales": (
        "snapup_sales_file_template.xlsx",
        "SnapUp_Sales",
        [
            "UDFSTRING01", "QTY", "AMOUNT", "Tax Amount Sum", "Margin After Tax",
            "COGS", "Promo Amount Sum", "Total Discount Amount Sum", "Division Group",
            "Division", "Source Zone", "Section", "Department", "Source Short Name",
            "Brand", "Article Code", "Article Name", "Item Code", "Barcode",
            "Bill No", "Salesperson", "Salesperson No", "Desc1", "RSP",
            "Online Offline", "Concat", "Concat Sheet.Department", "Concat Sheet.Group",
            "Store Target",
        ],
        [
            [
                "", 1, 999.00, 152.39, 350.00,
                496.61, 0.00, 0.00, "Electronics",
                "Accessories", "North", "Audio", "TWS/Pod", "DL01",
                "SnapUp", "ART1001", "SnapUp TWS Pod 999", "ITM1001", "8901234567890",
                "BILL10001", "RAJNIKANT", "10595", "TWS Earbuds", 999.00,
                "Offline", "TWS/Pod_999", "TWS/Pod", "Electronics",
                25000.00,
            ],
        ],
    ),
}


@lru_cache(maxsize=None)
def get_upload_template(template_key: str) -> tuple[str, bytes, str]:
    """Return (filename, xlsx_bytes, mime_type) for a given template key."""
    if template_key not in TEMPLATE_SPECS:
        raise KeyError(f"Unknown upload template key: {template_key}")
    filename, sheet_name, headers, sample_rows = TEMPLATE_SPECS[template_key]
    data = _build_excel_bytes(sheet_name, headers, sample_rows)
    return filename, data, EXCEL_MIME

