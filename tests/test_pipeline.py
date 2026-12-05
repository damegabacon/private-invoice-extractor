"""End to end without a model: recorded model output, and a fake model for the run loop."""
import json
from pathlib import Path

import openpyxl

import extract
import llm

FIXTURE = Path(__file__).parent / "fixtures" / "sample_run.jsonl"


def test_recorded_sample_run_gets_the_expected_verdicts(tmp_path):
    """sample_run.jsonl is what qwen3.5:9b actually returned for the six files in samples/inbox."""
    records = extract.load_store(FIXTURE)
    extract.finalize(records)
    status = {r["file"]: r["status"] for r in records}
    assert status == {
        "brightline_BL-20417.pdf": "OK",
        "brightline_reminder.pdf": "REVIEW",
        "gruenwerk_RE-2026-1187.pdf": "OK",
        "harbor_receipt_photo.png": "OK",
        "juniper_scan.pdf": "OK",
        "kestrel_KIT-0932.pdf": "REVIEW",
    }
    issues = {r["file"]: r["issues"] for r in records}
    assert issues["brightline_reminder.pdf"] == [
        "Possible duplicate of brightline_BL-20417.pdf (same vendor and invoice number)"]
    assert issues["kestrel_KIT-0932.pdf"] == ["Line 2: 3 x 125.00 = 375.00, but the invoice says 450.00"]

    out = extract.write_workbook(records, tmp_path / "invoices.xlsx")
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Invoices", "Line items", "Spend by vendor"]
    assert wb["Invoices"].max_row == 1 + 6
    spend = {row[0]: row for row in wb["Spend by vendor"].iter_rows(min_row=2, values_only=True) if row[0]}
    # the duplicate reminder is not counted twice
    assert spend["Brightline Office Supply Co."][2] == 1


def write(folder: Path, name: str, text: str) -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def fake_invoice(number: str) -> dict:
    return {"vendor_name": "Acme", "invoice_number": number, "invoice_date": "2026-11-01",
            "due_date": "", "currency": "USD", "bill_to": "",
            "line_items": [{"description": "Thing", "quantity": 1, "unit_price": 10, "amount": 10}],
            "subtotal": 10, "tax": 0, "total": 10}


def test_run_once_skips_processed_files_and_retries_failures(tmp_path, monkeypatch):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    out = tmp_path / "out" / "invoices.xlsx"
    out.parent.mkdir()
    store = out.with_name("invoices.results.jsonl")

    calls = []
    fail_once = {"B-2"}  # the model has a bad moment on this one the first time

    def fake_extract(system, prompt, schema, images=None, model=None):
        number = prompt.split("Invoice ")[1].split()[0]
        calls.append(number)
        if number in fail_once or "UNREADABLE" in prompt:
            fail_once.discard(number)
            raise llm.LLMError("Model reply unusable after 2 tries: it isn't valid JSON")
        return fake_invoice(number)

    monkeypatch.setattr(llm, "check_model", lambda model: [])
    monkeypatch.setattr(llm, "extract_json", fake_extract)

    write(inbox, "a.txt", "Invoice A-1")
    write(inbox, "copy of a.txt", "Invoice A-1")  # byte-identical: read once
    write(inbox, "b.txt", "Invoice B-2")
    write(inbox, "c.txt", "Invoice C-3 UNREADABLE")
    write(inbox, "notes.docx", "not a supported type")

    assert extract.run_once(inbox, out, store, "m", move_done=False) == 3
    assert sorted(calls) == ["A-1", "B-2", "C-3"]
    records = {r["file"]: r for r in extract.load_store(store)}
    assert set(records) == {"a.txt", "b.txt", "c.txt"}
    assert records["b.txt"]["error"] and records["c.txt"]["error"]
    assert out.exists()

    # second run: the good file is skipped, the same failed file is tried again,
    # and a replaced file takes the place of its old failure
    calls.clear()
    write(inbox, "c.txt", "Invoice C-3 rescanned")
    assert extract.run_once(inbox, out, store, "m", move_done=True) == 2
    assert sorted(calls) == ["B-2", "C-3"]
    records = extract.load_store(store)
    assert sorted(r["file"] for r in records) == ["a.txt", "b.txt", "c.txt"]
    assert not any(r.get("error") for r in records)
    assert (inbox / "processed" / "b.txt").exists()

    # third run: nothing new
    assert extract.run_once(inbox, out, store, "m", move_done=False) == 0


def test_store_round_trip_keeps_only_stored_fields(tmp_path):
    path = tmp_path / "s.jsonl"
    extract.save_store(path, [{"file": "x.pdf", "sha256": "abc", "data": {"a": 1}, "status": "OK", "issues": []}])
    line = json.loads(path.read_text(encoding="utf-8"))
    assert line["file"] == "x.pdf" and "status" not in line and "issues" not in line
