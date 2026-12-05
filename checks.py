"""Sanity checks that decide whether an extracted invoice can be trusted or needs a human."""
from __future__ import annotations

from datetime import date

TOLERANCE = 0.02  # currency units; absorbs rounding on printed invoices


def parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        return None


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def check_invoice(inv: dict) -> list[str]:
    """Problems found in one invoice, as plain-English sentences. Empty means it looks right."""
    issues: list[str] = []
    for key, label in (("vendor_name", "vendor"), ("invoice_number", "invoice number"),
                       ("invoice_date", "invoice date")):
        if not str(inv.get(key, "")).strip():
            issues.append(f"Missing {label}")
    currency = str(inv.get("currency", "")).strip()
    if not (len(currency) == 3 and currency.isalpha() and currency.isupper()):
        issues.append(f"Currency '{currency}' isn't a 3-letter code" if currency else "Missing currency")

    issued = parse_date(inv.get("invoice_date", ""))
    if inv.get("invoice_date") and issued is None:
        issues.append(f"Invoice date '{inv['invoice_date']}' isn't a valid date")
    due_raw = str(inv.get("due_date", "")).strip()
    due = parse_date(due_raw) if due_raw else None
    if due_raw and due is None:
        issues.append(f"Due date '{due_raw}' isn't a valid date")
    if issued and due and due < issued:
        issues.append("Due date is before the invoice date")

    items = inv.get("line_items") or []
    if not items:
        issues.append("No line items found")
    for n, item in enumerate(items, 1):
        qty, unit, amount = _num(item.get("quantity")), _num(item.get("unit_price")), _num(item.get("amount"))
        if abs(qty * unit - amount) > TOLERANCE:
            issues.append(f"Line {n}: {qty:g} x {unit:,.2f} = {qty * unit:,.2f}, but the invoice says {amount:,.2f}")

    subtotal, tax, total = _num(inv.get("subtotal")), _num(inv.get("tax")), _num(inv.get("total"))
    items_sum = sum(_num(i.get("amount")) for i in items)
    if items and abs(items_sum - subtotal) > TOLERANCE:
        issues.append(f"Line items add up to {items_sum:,.2f}, but the subtotal says {subtotal:,.2f}")
    if abs(subtotal + tax - total) > TOLERANCE:
        issues.append(f"Subtotal {subtotal:,.2f} + tax {tax:,.2f} = {subtotal + tax:,.2f}, but the total says {total:,.2f}")
    if total <= 0:
        issues.append("Total is zero or negative")
    return issues


def find_duplicates(records: list[dict]) -> dict[str, str]:
    """Map file -> earlier file with the same vendor and invoice number (a likely double bill)."""
    first_seen: dict[tuple[str, str], str] = {}
    dupes: dict[str, str] = {}
    for rec in records:
        data = rec.get("data") or {}
        vendor = " ".join(str(data.get("vendor_name", "")).lower().split())
        number = str(data.get("invoice_number", "")).strip().lower()
        if not vendor or not number:
            continue
        key = (vendor, number)
        if key in first_seen:
            dupes[rec["file"]] = first_seen[key]
        else:
            first_seen[key] = rec["file"]
    return dupes
