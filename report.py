"""Build the Excel workbook: one row per invoice, one per line item, and a spend summary."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from checks import parse_date

MONEY = "#,##0.00"
HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
STATUS_FILL = {
    "OK": PatternFill("solid", fgColor="C6EFCE"),
    "REVIEW": PatternFill("solid", fgColor="FFEB9C"),
    "FAILED": PatternFill("solid", fgColor="FFC7CE"),
}


def _sheet(wb: Workbook, title: str, headers: list[str], widths: list[int], first: bool = False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    ws.append(headers)
    for col, width in enumerate(widths, 1):
        cell = ws.cell(row=1, column=col)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A2"
    return ws


def build(records: list[dict], out_path: Path) -> None:
    wb = Workbook()
    inv = _sheet(
        wb, "Invoices",
        ["Status", "File", "Vendor", "Invoice #", "Invoice date", "Due date", "Currency",
         "Subtotal", "Tax", "Total", "Issues", "Read as", "Seconds"],
        [10, 30, 28, 14, 13, 13, 9, 12, 11, 12, 70, 8, 8], first=True,
    )
    lines = _sheet(
        wb, "Line items",
        ["File", "Vendor", "Invoice #", "Line", "Description", "Qty", "Unit price", "Amount", "Currency"],
        [30, 28, 14, 6, 44, 8, 12, 12, 9],
    )
    spend: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0, 0.0, 0])  # count, total, to review

    for rec in records:
        d = rec.get("data") or {}
        status = rec["status"]
        issued, due = parse_date(d.get("invoice_date", "")), parse_date(d.get("due_date", ""))
        inv.append([
            status, rec["file"], d.get("vendor_name", ""), d.get("invoice_number", ""),
            issued or d.get("invoice_date", ""), due or d.get("due_date", ""), d.get("currency", ""),
            d.get("subtotal"), d.get("tax"), d.get("total"),
            "; ".join(rec.get("issues") or []) or rec.get("error", ""),
            rec.get("read_as", ""), round(rec.get("seconds", 0)),
        ])
        row = inv.max_row
        inv.cell(row=row, column=1).fill = STATUS_FILL[status]
        inv.cell(row=row, column=11).alignment = Alignment(wrap_text=True, vertical="top")
        for col in (5, 6):
            inv.cell(row=row, column=col).number_format = "yyyy-mm-dd"
        for col in (8, 9, 10):
            inv.cell(row=row, column=col).number_format = MONEY

        for n, item in enumerate(d.get("line_items") or [], 1):
            lines.append([rec["file"], d.get("vendor_name", ""), d.get("invoice_number", ""), n,
                          item.get("description", ""), item.get("quantity"), item.get("unit_price"),
                          item.get("amount"), d.get("currency", "")])
            for col in (7, 8):
                lines.cell(row=lines.max_row, column=col).number_format = MONEY

        if status != "FAILED" and not rec.get("duplicate_of"):
            key = (d.get("vendor_name", "") or "(unknown)", d.get("currency", ""))
            spend[key][0] += 1
            spend[key][1] += float(d.get("total") or 0)
            spend[key][2] += status == "REVIEW"

    summary = _sheet(wb, "Spend by vendor", ["Vendor", "Currency", "Invoices", "Total", "Still to review"],
                     [32, 10, 10, 14, 15])
    for (vendor, currency), (count, total, review) in sorted(spend.items(), key=lambda kv: -kv[1][1]):
        summary.append([vendor, currency, count, round(total, 2), review or None])
        summary.cell(row=summary.max_row, column=4).number_format = MONEY
    summary.append([])
    summary.append(["Duplicates and failed reads are left out of these totals."])
    summary.cell(row=summary.max_row, column=1).font = Font(italic=True, color="666666")

    for ws in (inv, lines):
        ws.auto_filter.ref = ws.dimensions
    wb.save(out_path)
