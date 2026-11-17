"""Excel settlement reports: every order delivered in a day, week or month.

An order is in the report of the day it was marked Delivered (wasl_orders.delivered_at).
Changing its status away from Delivered clears delivered_at (backend/store_orders.py), so
it leaves the report by itself; marking it Delivered again puts it in that day's report.
The total is the products' value after any coupon: the delivery fee is shown, not added.
"""

import re
from datetime import date, timedelta
from io import BytesIO
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill

from backend.auth import require_permission
from backend.database import open_database
from backend.permissions import Permission

router = APIRouter(prefix="/api/store", tags=["store"])

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEADER = [
    "Order ref",
    "Customer",
    "Product SKU",
    "Product",
    "Product value (IQD)",
    "Delivery fee (IQD)",
    "Delivered at",
]
WIDTHS = [21, 22, 18, 26, 23, 23, 22]
MONEY = "#,##0"


def report_period(kind: str, day: date) -> tuple[date, date]:
    """The first day and the day after the last, in Baghdad dates.

    Weeks run Saturday to Friday; months are calendar months.
    """
    if kind == "daily":
        return day, day + timedelta(days=1)
    if kind == "weekly":
        start = day - timedelta(days=(day.weekday() - 5) % 7)  # back to Saturday
        return start, start + timedelta(days=7)
    start = day.replace(day=1)
    return start, (start + timedelta(days=32)).replace(day=1)


def file_name_part(text: str) -> str:
    """The store name made safe for a file name: dashes for spaces, no \\ / : * ? " < > |."""
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", text)
    return "-".join(cleaned.split())[:80]


def download_header(filename: str) -> str:
    """Content-Disposition that keeps non-English names, e.g. Arabic store names.

    Browsers use filename* (UTF-8); filename= is a plain-letters fallback.
    """
    fallback = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip("-")
    if fallback.startswith("settlements-") or not fallback:
        fallback = "store-" + (fallback or "settlements.xlsx")
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"


def put_cell(sheet, row: int, column: int, value):
    """Write a cell. Text is always kept as text: openpyxl would turn text starting with
    "=" (a customer's or product's name) into a formula that runs when Excel opens it."""
    if isinstance(value, str):
        # Control characters (e.g. in a customer's name) aren't allowed in a workbook.
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
    cell = sheet.cell(row, column, value)
    if isinstance(value, str) and cell.data_type == "f":
        cell.data_type = "s"
    return cell


def build_workbook(*, kind, start, end, store_name, rows) -> bytes:
    last_day = end - timedelta(days=1)
    label = (
        start.isoformat()
        if kind == "daily"
        else start.isoformat()[:7]
        if kind == "monthly"
        else f"{start.isoformat()} to {last_day.isoformat()}"
    )
    total = sum(row[4] or 0 for row in rows)

    book = Workbook()
    sheet = book.active
    sheet.title = "Settlements"
    sheet["A1"] = "Mooda settlement report"
    sheet["A1"].font = Font(bold=True, size=14)
    for row_number, (name, value) in enumerate(
        [
            ("Store", store_name),
            ("Report", f"{kind.capitalize()}: {label}"),
            ("From", start.isoformat()),
            ("Through", last_day.isoformat()),
            ("Delivered orders", len(rows)),
            ("Total product value (IQD)", total),
        ],
        start=2,
    ):
        sheet.cell(row_number, 1, name)
        put_cell(sheet, row_number, 2, value)
    sheet["B7"].number_format = MONEY

    header_font = Font(bold=True, color="FFFFFFFF")
    header_fill = PatternFill("solid", fgColor="FF0E654F")
    for column, name in enumerate(HEADER, start=1):
        cell = sheet.cell(9, column, name)
        cell.font, cell.fill = header_font, header_fill
        sheet.column_dimensions[cell.column_letter].width = WIDTHS[column - 1]
    sheet.freeze_panes = "A10"

    for row_number, row in enumerate(rows, start=10):
        for column, value in enumerate(row, start=1):
            put_cell(sheet, row_number, column, value)
        for column in (5, 6):
            sheet.cell(row_number, column).number_format = MONEY
        sheet.cell(row_number, 7).number_format = "yyyy-mm-dd hh:mm"
    if rows:
        sheet.auto_filter.ref = f"A9:G{9 + len(rows)}"
    else:
        sheet["A10"] = "No delivered orders in this period."

    total_row = 10 + max(len(rows), 1)
    sheet.cell(total_row, 4, "Total product value").font = Font(bold=True, size=14)
    sheet.cell(total_row, 5, total).number_format = MONEY

    output = BytesIO()
    book.save(output)
    return output.getvalue()


@router.get("/reports/settlements")
def settlement_report(
    period: Literal["daily", "weekly", "monthly"] = Query(),
    day: date = Query(alias="date"),
    identity: dict = Depends(require_permission(Permission.VIEW_SETTLEMENTS)),
):
    start, end = report_period(period, day)

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT name FROM wasl_stores WHERE id = %s AND deleted_at IS NULL",
                (identity["store_id"],),
            )
            store = cursor.fetchone()
            # One query for the whole period, newest first; times as Baghdad wall clock.
            cursor.execute(
                """
                SELECT o.reference,
                       o.data ->> 'customer',
                       (SELECT string_agg(l.sku, ', ' ORDER BY l.line)
                        FROM wasl_order_lines AS l
                        WHERE l.store_id = o.store_id AND l.order_reference = o.reference),
                       -- "T-shirt (Black, Medium) × 2, Cap": each product, its colour, size
                       -- and pieces, as named when it was ordered.
                       (SELECT string_agg(
                                   l.name
                                   || CASE WHEN l.color IS NULL AND l.size IS NULL THEN ''
                                           ELSE ' (' || concat_ws(', ', l.color, l.size) || ')'
                                      END
                                   || CASE WHEN l.quantity > 1 THEN ' × ' || l.quantity
                                           ELSE '' END,
                                   ', ' ORDER BY l.line)
                        FROM wasl_order_lines AS l
                        WHERE l.store_id = o.store_id AND l.order_reference = o.reference),
                       o.product_value_iqd, o.delivery_fee_iqd,
                       (o.delivered_at AT TIME ZONE 'Asia/Baghdad')::timestamp(0)
                FROM wasl_orders AS o
                WHERE o.store_id = %s
                  AND o.deleted_at IS NULL
                  AND o.status = 'Delivered'
                  AND o.delivered_at >= (%s::timestamp AT TIME ZONE 'Asia/Baghdad')
                  AND o.delivered_at < (%s::timestamp AT TIME ZONE 'Asia/Baghdad')
                ORDER BY o.delivered_at DESC, o.reference DESC
                """,
                (identity["store_id"], start, end),
            )
            rows = cursor.fetchall()

    store_name = store[0] if store else ""
    file_period = (
        start.isoformat()
        if period == "daily"
        else start.isoformat()[:7]
        if period == "monthly"
        else f"{start.isoformat()}_to_{(end - timedelta(days=1)).isoformat()}"
    )
    # Named after the store, e.g. "Baghdad-Shoes-settlements-daily-2026-10-27.xlsx".
    filename = f"{file_name_part(store_name) or 'store'}-settlements-{period}-{file_period}.xlsx"

    return Response(
        content=build_workbook(kind=period, start=start, end=end, store_name=store_name, rows=rows),
        media_type=XLSX_TYPE,
        headers={
            "Content-Disposition": download_header(filename),
            "Cache-Control": "private, no-store",
            "X-Settlement-Count": str(len(rows)),
        },
    )
