# Private Invoice Extractor

[![tests](https://github.com/damegabacon/private-invoice-extractor/actions/workflows/tests.yml/badge.svg)](https://github.com/damegabacon/private-invoice-extractor/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Drop invoices into a folder: PDFs, scans, or phone photos. You get a clean Excel workbook with
every invoice, every line item, and a spend summary. The math is checked automatically, and
anything that doesn't add up or looks like a double bill is flagged for a person to review.

**It runs entirely on your own computer.** The AI model runs locally through
[Ollama](https://ollama.com), so invoices, prices and client names never go to a cloud service,
and there is no per-document API fee.

![The Invoices sheet after a run on the six sample invoices](docs/preview.png)

## What it handles

| Input | How it's read |
|---|---|
| Digital PDFs (most emailed invoices) | Text layer |
| Scanned PDFs with no text layer | Pages rendered to images, read by the vision model |
| Phone photos (PNG/JPG), tilted or noisy | Vision model |
| Different layouts and languages, European formats (`1.234,50 €`, `05.11.2026`) | Normalized to `1234.50` and `2026-11-05` |

## What it checks

The model copies numbers exactly as printed and never corrects them, so the checks can catch
mistakes in the invoice itself, not just extraction errors:

- Each line: quantity × unit price = line amount
- Line items add up to the subtotal; subtotal + tax = total
- Missing vendor, invoice number, date or currency; invalid dates; due date before invoice date
- **Possible duplicates**: same vendor and invoice number in two files (for example a re-sent
  reminder), which is how double payments happen

Each invoice ends up `OK`, `REVIEW` (with the reasons in plain English) or `FAILED` (unreadable).

## Sample run

The `samples/` folder generates six fictional invoices that cover every case above:

```
[1/6] brightline_BL-20417.pdf ... OK (41s, read as text)
[2/6] brightline_reminder.pdf ... REVIEW (19s, read as text)
      Possible duplicate of brightline_BL-20417.pdf (same vendor and invoice number)
[3/6] gruenwerk_RE-2026-1187.pdf ... OK (14s, read as text)    <- German layout, EUR, 19% VAT
[4/6] harbor_receipt_photo.png ... OK (142s, read as image)    <- tilted phone photo, CAD
[5/6] juniper_scan.pdf ... OK (203s, read as image)            <- scanner PDF, no text layer
[6/6] kestrel_KIT-0932.pdf ... REVIEW (13s, read as text)
      Line 2: 3 x 125.00 = 375.00, but the invoice says 450.00
Workbook: output\invoices.xlsx  (all invoices: 4 OK, 2 to review, 0 failed)
```

On this run all 54 checked fields (vendor, number, dates, currency, subtotal, tax, total and
line count for each invoice) matched the source documents, using the 9B model on a laptop.
The hardest input was this phone photo: tilted, noisy, with the currency only mentioned in a
note at the bottom (it was read correctly as CAD).

<img src="samples/inbox/harbor_receipt_photo.png" alt="Tilted phone photo of a catering invoice" width="360">

The workbook has three sheets: **Invoices** (one row each, colour-coded status, issues),
**Line items** (one row per line, ready for a pivot table) and **Spend by vendor**
(duplicates and failed reads left out).

## Quick start (Windows)

1. Install [Ollama](https://ollama.com/download) and pull a model that can read images:
   ```powershell
   ollama pull qwen3.5:9b
   ```
   About 6 GB; runs well on an 8 GB graphics card. On a machine with lots of free memory, a
   larger vision model (set `INVOICE_MODEL`) will be more accurate on poor-quality photos.
   Text PDFs work even with a 7B text-only model.
2. Install and try it:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe samples\make_samples.py
   .\.venv\Scripts\python.exe extract.py run samples\inbox
   ```
   The workbook is written to `output\invoices.xlsx`.

## Everyday use

```powershell
# Process whatever is new in a folder (already-processed files are skipped by content hash)
python extract.py run "C:\Invoices\Inbox"

# Keep watching the folder; move finished files into Inbox\processed
python extract.py watch "C:\Invoices\Inbox" --interval 60 --move-done

# Changed a check? Re-apply all checks and rewrite the workbook without re-reading anything
python extract.py rebuild
```

If the workbook is open in Excel, the run is saved under a timestamped name instead of failing.
Files that failed are retried automatically on the next run.

| Setting | Default |
|---|---|
| `--out` | `output\invoices.xlsx` (results are also kept in `invoices.results.jsonl` next to it) |
| `INVOICE_MODEL` | `qwen3.5:9b` |
| `INVOICE_CTX` | `16384` tokens |
| `OLLAMA_HOST` | `127.0.0.1:11434` |

## How it works

```
inbox/ ──> documents.py ──> llm.py ──────────────> checks.py ──> report.py ──> invoices.xlsx
           text layer, or     local model returns     math, dates,   3 sheets,
           page images        JSON; keys validated,   duplicates     colour-coded
                              one corrective retry
```

The reply is validated in code rather than trusting the model server to enforce the JSON
schema, because that enforcement isn't reliable for every model (Qwen3.5 in Ollama 0.30
ignores it with thinking turned off).

- `extract.py`: command line, run/watch loop, result store
- `documents.py`: PDF text, scanned-PDF rendering, image loading
- `llm.py`: small Ollama client: sends the document, validates the JSON reply, retries once
- `checks.py`: validation rules, the place to add client-specific ones
- `report.py`: Excel output
- `tests/`: 31 tests that run without a model (see below)
- `docs/make_preview.py`: renders the image at the top of this page from a workbook

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest
```

The tests need no model and no GPU, so they also run on GitHub Actions (Windows and Linux):

- every validation rule in `checks.py`, including duplicate matching
- the model client against a fake Ollama: the key skeleton in the prompt, fenced or chatty
  replies, the corrective retry, giving up cleanly, refusing images for a text-only model
- the run loop: byte-identical copies read once, failures retried on the next run, a replaced
  file taking the place of its old failure, `--move-done`
- a replay of the real sample run (`tests/fixtures/sample_run.jsonl`, the replies the 9B model
  actually gave) through the checks and the workbook, so a change to the rules can't silently
  break the verdicts above

## Limitations

- Accuracy depends on the model. Photos and scans are slower and less reliable than text PDFs,
  which is why every number is cross-checked and doubtful rows go to `REVIEW`. It's built to
  save a person most of the typing, not to pay bills unattended.
- Speed on a laptop (RTX 4070, 8 GB, 9B model): about 15-40 s per text PDF and 2-4 minutes
  per photo or scan. Fine for a folder watched in the background, not for thousands of
  documents an hour.
- Multi-page invoices are read up to 4 pages.

## Adapting it for a business

Typical changes for a client: their own columns (GL code, cost centre, project), vendor-name
cleanup, rules like "flag anything over $5,000", pushing rows into QuickBooks or Google
Sheets instead of Excel, or watching an email inbox instead of a folder.
