"""The validation rules: these decide whether a person has to look at an invoice."""
import copy

import pytest

import checks

GOOD = {
    "vendor_name": "Acme Supplies",
    "invoice_number": "A-100",
    "invoice_date": "2026-11-01",
    "due_date": "2026-12-01",
    "currency": "USD",
    "bill_to": "Someone",
    "line_items": [
        {"description": "Paper", "quantity": 4, "unit_price": 52.99, "amount": 211.96},
        {"description": "Toner", "quantity": 2, "unit_price": 84.50, "amount": 169.00},
    ],
    "subtotal": 380.96,
    "tax": 27.62,
    "total": 408.58,
}


def invoice(**changes):
    inv = copy.deepcopy(GOOD)
    inv.update(changes)
    return inv


def test_a_correct_invoice_has_no_issues():
    assert checks.check_invoice(GOOD) == []


def test_line_math_error_is_reported_with_both_numbers():
    inv = invoice()
    inv["line_items"][1]["amount"] = 196.00
    inv["subtotal"], inv["total"] = 407.96, 435.58
    issues = checks.check_invoice(inv)
    assert issues == ["Line 2: 2 x 84.50 = 169.00, but the invoice says 196.00"]


def test_rounding_within_tolerance_is_accepted():
    assert checks.check_invoice(invoice(total=408.59)) == []


def test_subtotal_and_total_mismatches():
    issues = checks.check_invoice(invoice(subtotal=390.96, total=418.58))
    assert any("Line items add up to 380.96" in i for i in issues)
    issues = checks.check_invoice(invoice(total=500))
    assert any("but the total says 500.00" in i for i in issues)


@pytest.mark.parametrize("field, expected", [
    ("vendor_name", "Missing vendor"),
    ("invoice_number", "Missing invoice number"),
    ("invoice_date", "Missing invoice date"),
    ("currency", "Missing currency"),
])
def test_missing_fields(field, expected):
    assert expected in checks.check_invoice(invoice(**{field: ""}))


@pytest.mark.parametrize("currency", ["usd", "$", "EURO", "U5D"])
def test_currency_must_be_a_3_letter_code(currency):
    assert f"Currency '{currency}' isn't a 3-letter code" in checks.check_invoice(invoice(currency=currency))


def test_dates():
    assert "Invoice date '03/11/2026' isn't a valid date" in checks.check_invoice(invoice(invoice_date="03/11/2026"))
    assert "Due date is before the invoice date" in checks.check_invoice(invoice(due_date="2026-10-01"))
    assert checks.check_invoice(invoice(due_date="")) == []  # due date is optional


def test_no_line_items_and_non_positive_total():
    issues = checks.check_invoice(invoice(line_items=[], subtotal=0, tax=0, total=0))
    assert "No line items found" in issues
    assert "Total is zero or negative" in issues


def test_non_numeric_values_do_not_crash():
    inv = invoice()
    inv["line_items"][0]["quantity"] = "four"
    assert checks.check_invoice(inv)  # reported as a problem, not an exception


def test_duplicates_match_on_vendor_and_number_ignoring_case_and_spacing():
    records = [
        {"file": "a.pdf", "data": {"vendor_name": "Acme  Supplies", "invoice_number": "A-100"}},
        {"file": "b.pdf", "data": {"vendor_name": "acme supplies", "invoice_number": " a-100 "}},
        {"file": "c.pdf", "data": {"vendor_name": "Acme Supplies", "invoice_number": "A-101"}},
        {"file": "d.pdf", "data": {"vendor_name": "Other Co", "invoice_number": "A-100"}},
        {"file": "e.pdf", "data": {"vendor_name": "", "invoice_number": ""}},
        {"file": "f.pdf", "data": {"vendor_name": "", "invoice_number": ""}},
    ]
    assert checks.find_duplicates(records) == {"b.pdf": "a.pdf"}
