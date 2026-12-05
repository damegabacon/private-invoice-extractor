"""Private invoice extractor: invoices in a folder -> checked, structured Excel workbook.

    python extract.py run  inbox                 # process new files once
    python extract.py watch inbox --interval 30  # keep watching the folder
    python extract.py rebuild                    # re-apply checks and rewrite the workbook

Everything runs on this computer through a local Ollama model; no document leaves the machine.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

import checks
import documents
import llm
import report

SYSTEM = """You extract data from invoices for bookkeeping. Copy values exactly as the document shows them.
Rules:
- Numbers are plain decimals with a dot: no currency symbols, no thousands separators. European "1.234,50" means 1234.50.
- Never recalculate or correct the invoice's math. Copy each line amount, the subtotal, tax and total as printed, even if they look wrong.
- Dates are YYYY-MM-DD. Read day/month order from the document's locale (05.11.2026 on a German invoice is 2026-11-05).
- currency is an ISO 4217 code (USD, EUR, GBP, CAD, ...), inferred from symbols, wording and addresses.
- tax is the total tax/VAT/GST amount (0 if none); subtotal is the amount before tax.
- invoice_number is the invoice's own identifier, not a PO, customer or order number.
- If a text field is missing use an empty string; if a number is missing use 0. Never invent values."""

SCHEMA = {
    "type": "object",
    "properties": {
        "vendor_name": {"type": "string", "description": "Business that issued the invoice"},
        "invoice_number": {"type": "string"},
        "invoice_date": {"type": "string", "description": "YYYY-MM-DD"},
        "due_date": {"type": "string", "description": "YYYY-MM-DD, or empty"},
        "currency": {"type": "string", "description": "ISO 4217 code"},
        "bill_to": {"type": "string", "description": "Customer name"},
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit_price": {"type": "number"},
                    "amount": {"type": "number"},
                },
                "required": ["description", "quantity", "unit_price", "amount"],
            },
        },
        "subtotal": {"type": "number"},
        "tax": {"type": "number"},
        "total": {"type": "number"},
    },
    "required": ["vendor_name", "invoice_number", "invoice_date", "due_date", "currency",
                 "bill_to", "line_items", "subtotal", "tax", "total"],
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_store(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def save_store(path: Path, records: list[dict]) -> None:
    keep = ("file", "sha256", "processed_at", "read_as", "seconds", "data", "error")
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps({k: r.get(k) for k in keep}) + "\n" for r in records), encoding="utf-8")
    os.replace(tmp, path)


def finalize(records: list[dict]) -> None:
    """Attach issues, duplicate links and a status to every record (recomputed each run)."""
    dupes = checks.find_duplicates([r for r in records if not r.get("error")])
    for r in records:
        if r.get("error"):
            r["issues"], r["status"] = [], "FAILED"
            continue
        issues = checks.check_invoice(r["data"])
        r["duplicate_of"] = dupes.get(r["file"])
        if r["duplicate_of"]:
            issues.insert(0, f"Possible duplicate of {r['duplicate_of']} (same vendor and invoice number)")
        r["issues"], r["status"] = issues, ("REVIEW" if issues else "OK")


def process(path: Path, digest: str, model: str) -> dict:
    rec = {"file": path.name, "sha256": digest, "processed_at": datetime.now().isoformat(timespec="seconds")}
    t0 = time.time()
    try:
        doc = documents.load(path)
        rec["read_as"] = doc.kind
        if doc.images:
            prompt = "Extract the invoice shown in the attached image(s)."
        else:
            prompt = f"Extract the invoice in this document.\n\n<document>\n{doc.text}\n</document>"
        rec["data"] = llm.extract_json(SYSTEM, prompt, SCHEMA, images=doc.images or None, model=model)
    except llm.LLMError as e:
        if "Can't reach Ollama" in str(e) or "not installed" in str(e):
            raise  # environment problem: stop instead of marking every file as failed
        rec["error"] = str(e)
    except Exception as e:  # a broken or unreadable file shouldn't stop the batch
        rec["error"] = f"{type(e).__name__}: {e}"
    rec["seconds"] = time.time() - t0
    return rec


def write_workbook(records: list[dict], out: Path) -> Path:
    try:
        report.build(records, out)
        return out
    except PermissionError:  # usually: the workbook is open in Excel
        alt = out.with_name(f"{out.stem} {datetime.now():%Y-%m-%d %H%M%S}{out.suffix}")
        report.build(records, alt)
        print(f"  {out.name} is open in another program, so this run was saved as {alt.name}")
        return alt


def run_once(inbox: Path, out: Path, store: Path, model: str, move_done: bool) -> int:
    records = load_store(store)
    done = {r["sha256"] for r in records if not r.get("error")}
    files = sorted(p for p in inbox.iterdir() if p.is_file() and p.suffix.lower() in documents.SUPPORTED)
    todo = []
    for p in files:
        d = sha256(p)
        if d not in done:  # byte-identical copies are processed once
            done.add(d)
            todo.append((p, d))
    if not todo:
        return 0
    llm.check_model(model)

    for i, (path, digest) in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] {path.name} ... ", end="", flush=True)
        rec = process(path, digest, model)
        # replaces an earlier failure of the same content, or of a file with the same name
        records = [r for r in records
                   if r["sha256"] != digest and not (r.get("error") and r["file"] == path.name)] + [rec]
        save_store(store, records)
        finalize(records)
        detail = rec.get("error") or "; ".join(rec["issues"])
        print(f"{rec['status']} ({rec['seconds']:.0f}s, read as {rec.get('read_as', '?')})"
              + (f"\n      {detail}" if detail else ""))
        if move_done and rec["status"] != "FAILED":
            (inbox / "processed").mkdir(exist_ok=True)
            shutil.move(str(path), inbox / "processed" / path.name)

    finalize(records)
    saved = write_workbook(records, out)
    counts = {s: sum(r["status"] == s for r in records) for s in ("OK", "REVIEW", "FAILED")}
    print(f"Workbook: {saved}  (all invoices: {counts['OK']} OK, {counts['REVIEW']} to review, "
          f"{counts['FAILED']} failed)")
    return len(todo)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Extract invoices into a checked Excel workbook, locally.")
    ap.add_argument("command", choices=["run", "watch", "rebuild"])
    ap.add_argument("inbox", nargs="?", type=Path, help="Folder of invoices (PDF, PNG, JPG, TXT)")
    ap.add_argument("--out", type=Path, default=Path("output/invoices.xlsx"))
    ap.add_argument("--model", default=llm.MODEL)
    ap.add_argument("--interval", type=int, default=30, help="watch: seconds between checks")
    ap.add_argument("--move-done", action="store_true", help="Move processed files to inbox/processed")
    args = ap.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    store = args.out.with_name(args.out.stem + ".results.jsonl")

    if args.command == "rebuild":
        records = load_store(store)
        finalize(records)
        print(f"Rebuilt {write_workbook(records, args.out)} from {len(records)} stored results")
        return 0
    if not args.inbox or not args.inbox.is_dir():
        ap.error("give the folder of invoices to process")

    try:
        if args.command == "run":
            if run_once(args.inbox, args.out, store, args.model, args.move_done) == 0:
                print("No new invoices.")
            return 0
        print(f"Watching {args.inbox.resolve()} every {args.interval}s (Ctrl+C to stop)")
        while True:
            run_once(args.inbox, args.out, store, args.model, args.move_done)
            time.sleep(args.interval)
    except llm.LLMError as e:
        print(f"\nerror: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
