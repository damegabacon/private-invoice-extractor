"""Generate fictional demo invoices that exercise every path of the extractor.

    python samples/make_samples.py            # writes into samples/inbox

All businesses and people here are made up, and every page is marked as a sample.
Includes: two layouts, a European number/date format, an arithmetic mistake,
a re-sent duplicate, a phone-photo PNG and a scanned (image-only) PDF.
"""
from __future__ import annotations

import random
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent / "inbox"
FOOTER = "SAMPLE DOCUMENT - fictional business, generated for a software demo"


def money(value: float, style: str, symbol: str) -> str:
    us = f"{value:,.2f}"
    if style == "eu":  # 1.234,50 €
        return us.replace(",", "X").replace(".", ",").replace("X", ".") + f" {symbol}"
    return f"{symbol}{us}"


def classic(path: Path, inv: dict) -> None:
    """Plain US-style invoice."""
    c = canvas.Canvas(str(path), pagesize=LETTER)
    w, h = LETTER
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, h - 60, inv["vendor"])
    c.setFont("Helvetica", 9)
    for i, line in enumerate(inv["vendor_addr"]):
        c.drawString(50, h - 76 - i * 12, line)
    c.setFont("Helvetica-Bold", 24)
    c.drawRightString(w - 50, h - 62, "INVOICE")
    c.setFont("Helvetica", 10)
    meta = [("Invoice #", inv["number"]), ("Date", inv["date"]), ("Due", inv["due"])]
    if inv.get("po"):
        meta.append(("PO number", inv["po"]))
    for i, (k, v) in enumerate(meta):
        c.drawRightString(w - 140, h - 90 - i * 14, k + ":")
        c.drawRightString(w - 50, h - 90 - i * 14, v)

    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, h - 160, "Bill To")
    c.setFont("Helvetica", 10)
    for i, line in enumerate(inv["bill_to"]):
        c.drawString(50, h - 175 - i * 13, line)

    y = h - 250
    c.setFillColor(colors.HexColor("#E8EEF4"))
    c.rect(45, y - 5, w - 90, 20, fill=1, stroke=0)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    for x, label, right in ((50, "Description", False), (370, "Qty", True), (460, "Unit Price", True),
                            (w - 55, "Amount", True)):
        (c.drawRightString if right else c.drawString)(x, y, label)
    c.setFont("Helvetica", 10)
    sym, style = inv["symbol"], inv.get("style", "us")
    for desc, qty, unit, *override in inv["items"]:
        y -= 20
        amount = override[0] if override else qty * unit
        c.drawString(50, y, desc)
        c.drawRightString(370, y, f"{qty:g}")
        c.drawRightString(460, y, money(unit, style, sym))
        c.drawRightString(w - 55, y, money(amount, style, sym))
    y -= 15
    c.line(300, y, w - 50, y)
    subtotal = inv.get("subtotal") or sum(q * u for _, q, u, *_ in inv["items"])
    tax = round(subtotal * inv["tax_rate"], 2)
    for label, value, bold in (("Subtotal", subtotal, False), (inv["tax_label"], tax, False),
                               ("Total Due", subtotal + tax, True)):
        y -= 18
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 11 if bold else 10)
        c.drawRightString(460, y, label)
        c.drawRightString(w - 55, y, money(value, style, sym))
    if inv.get("stamp"):
        c.saveState()
        c.setFillColor(colors.HexColor("#C0392B"))
        c.setFont("Helvetica-Bold", 30)
        c.translate(w / 2, h / 2 + 40)
        c.rotate(18)
        c.drawCentredString(0, 0, inv["stamp"])
        c.restoreState()
    c.setFont("Helvetica", 9)
    c.drawString(50, 90, inv.get("note", "Thank you for your business."))
    c.setFont("Helvetica-Oblique", 7)
    c.setFillColor(colors.grey)
    c.drawCentredString(w / 2, 30, FOOTER)
    c.save()


def modern(path: Path, inv: dict) -> None:
    """European 'Rechnung'-style layout: header band, different labels and order."""
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    c.setFillColor(colors.HexColor("#14532D"))
    c.rect(0, h - 90, w, 90, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(40, h - 50, inv["vendor"])
    c.setFont("Helvetica", 9)
    c.drawString(40, h - 68, " | ".join(inv["vendor_addr"]))
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, h - 130, "Rechnung / Invoice")
    c.setFont("Helvetica", 10)
    c.drawString(40, h - 160, "Kunde / Customer:")
    for i, line in enumerate(inv["bill_to"]):
        c.drawString(40, h - 174 - i * 13, line)
    for i, (k, v) in enumerate((("Rechnungsnr.", inv["number"]), ("Datum", inv["date"]),
                                ("Zahlbar bis", inv["due"]), ("Kundennr.", inv["customer_no"]))):
        c.drawString(w - 230, h - 160 - i * 14, k)
        c.drawRightString(w - 40, h - 160 - i * 14, v)

    y = h - 260
    c.setFont("Helvetica-Bold", 10)
    for x, label, right in ((40, "Pos.", False), (75, "Leistung", False), (380, "Std./Menge", True),
                            (470, "Satz", True), (w - 40, "Betrag", True)):
        (c.drawRightString if right else c.drawString)(x, y, label)
    c.line(40, y - 6, w - 40, y - 6)
    c.setFont("Helvetica", 10)
    sym = inv["symbol"]
    for n, (desc, qty, unit) in enumerate(inv["items"], 1):
        y -= 20
        c.drawString(40, y, str(n))
        c.drawString(75, y, desc)
        c.drawRightString(380, y, f"{qty:g}".replace(".", ","))
        c.drawRightString(470, y, money(unit, "eu", sym))
        c.drawRightString(w - 40, y, money(qty * unit, "eu", sym))
    net = sum(q * u for _, q, u in inv["items"])
    vat = round(net * inv["tax_rate"], 2)
    y -= 16
    c.line(330, y, w - 40, y)
    for label, value, bold in (("Nettobetrag", net, False), (inv["tax_label"], vat, False),
                               ("Gesamtbetrag", net + vat, True)):
        y -= 18
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 10)
        c.drawRightString(470, y, label)
        c.drawRightString(w - 40, y, money(value, "eu", sym))
    c.setFont("Helvetica", 9)
    c.drawString(40, 110, "Bitte überweisen Sie den Betrag innerhalb von 14 Tagen.")
    c.setFont("Helvetica-Oblique", 7)
    c.setFillColor(colors.grey)
    c.drawCentredString(w / 2, 30, FOOTER)
    c.save()


def photo_of(pdf: Path, png: Path, seed: int) -> None:
    """Fake a phone photo: render the PDF, tilt it, warm grey background, a little noise."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageFilter

    rng = random.Random(seed)
    doc = pdfium.PdfDocument(str(pdf))
    page = doc[0].render(scale=1.6).to_pil().convert("RGB")
    doc.close()
    page = page.rotate(-2.2, expand=True, fillcolor=(205, 200, 190), resample=Image.BICUBIC)
    bg = Image.new("RGB", (page.width + 80, page.height + 80), (190, 184, 172))
    bg.paste(page, (40, 46))
    px = bg.load()
    for _ in range(bg.width * bg.height // 60):
        x, y = rng.randrange(bg.width), rng.randrange(bg.height)
        r, g, b = px[x, y]
        d = rng.randint(-28, 28)
        px[x, y] = (max(0, min(255, r + d)), max(0, min(255, g + d)), max(0, min(255, b + d)))
    bg.filter(ImageFilter.GaussianBlur(0.6)).save(png, quality=85)


def scanned_pdf(png: Path, pdf: Path) -> None:
    """Wrap an image in a PDF with no text layer, like an office scanner produces."""
    c = canvas.Canvas(str(pdf), pagesize=LETTER)
    w, h = LETTER
    c.drawImage(ImageReader(str(png)), 20, 20, width=w - 40, height=h - 40, preserveAspectRatio=True)
    c.save()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT.parent / "_build"
    tmp.mkdir(exist_ok=True)

    brightline = dict(
        vendor="Brightline Office Supply Co.", vendor_addr=["418 Cedar Ave, Suite 2", "Dayton, OH 45402", "(937) 555-0148"],
        number="BL-20417", date="November 3, 2026", due="December 3, 2026", po="PO-7731",
        bill_to=["Ridgeview Dental Group", "Attn: Accounts Payable", "92 Lakeshore Dr, Dayton, OH 45409"],
        symbol="$", tax_rate=0.0725, tax_label="Sales Tax (7.25%)",
        items=[("Copy paper, letter, 10-ream case", 4, 52.99), ("Black toner cartridge TN-660", 2, 84.50),
               ("Gel pens, blue, box of 12", 6, 11.25), ("Desk organizer, mesh", 3, 18.40)],
    )
    classic(OUT / "brightline_BL-20417.pdf", brightline)

    # Same invoice sent again as a reminder: different file, same vendor + number -> duplicate.
    classic(OUT / "brightline_reminder.pdf", {**brightline, "stamp": "PAYMENT REMINDER",
                                              "note": "Second notice - please disregard if already paid."})

    # Arithmetic mistake: line 2 printed as 450.00 instead of 3 x 125.00 = 375.00.
    classic(OUT / "kestrel_KIT-0932.pdf", dict(
        vendor="Kestrel IT Services LLC", vendor_addr=["77 Harbor Point Blvd", "Tampa, FL 33602"],
        number="KIT-0932", date="11/12/2026", due="11/26/2026",
        bill_to=["Ridgeview Dental Group", "92 Lakeshore Dr, Dayton, OH 45409"],
        symbol="$", tax_rate=0.0, tax_label="Tax",
        items=[("Managed IT support - November", 1, 640.00), ("On-site visit (hours)", 3, 125.00, 450.00),
               ("Firewall license renewal (annual)", 1, 289.00)],
        subtotal=1379.00,
    ))

    # European formats: "1.234,50 €", dd.mm.yyyy dates, German labels, 19% VAT.
    modern(OUT / "gruenwerk_RE-2026-1187.pdf", dict(
        vendor="Grünwerk Gartenbau GmbH", vendor_addr=["Lindenstraße 14", "80331 München", "USt-IdNr. DE000000000"],
        number="RE-2026-1187", date="05.11.2026", due="19.11.2026", customer_no="K-4410",
        bill_to=["Hotel Seeblick (sample)", "Uferweg 3", "82319 Starnberg"],
        symbol="€", tax_rate=0.19, tax_label="USt. 19%",
        items=[("Heckenschnitt Außenanlage", 12, 58.00), ("Grünschnittentsorgung (m³)", 4.5, 42.50),
               ("Rasendünger, 25 kg Sack", 6, 39.90)],
    ))

    # Phone photo of a Canadian invoice (read with vision).
    harbor = dict(
        vendor="Harbor & Pine Catering", vendor_addr=["1209 Water St", "Vancouver, BC V6B 1A1"],
        number="HP-5521", date="2026-11-20", due="2026-12-04",
        bill_to=["Ridgeview Dental Group - Holiday Party", "Vancouver, BC"],
        symbol="$", tax_rate=0.05, tax_label="GST (5%)", note="All prices in Canadian dollars (CAD).",
        items=[("Canape platter (serves 20)", 3, 145.00), ("Hot buffet, per guest", 42, 28.50),
               ("Service staff (hours)", 10, 35.00)],
    )
    classic(tmp / "harbor.pdf", harbor)
    photo_of(tmp / "harbor.pdf", OUT / "harbor_receipt_photo.png", seed=7)

    # Office-scanner PDF with no text layer (read with vision).
    classic(tmp / "juniper.pdf", dict(
        vendor="Juniper Cleaning Co.", vendor_addr=["55 Mill Road", "Dayton, OH 45410"],
        number="JC-1043", date="Nov 28, 2026", due="Dec 12, 2026",
        bill_to=["Ridgeview Dental Group", "92 Lakeshore Dr, Dayton, OH 45409"],
        symbol="$", tax_rate=0.0, tax_label="Tax",
        items=[("Weekly office cleaning (4 visits)", 4, 180.00), ("Carpet deep clean, exam rooms", 1, 260.00)],
    ))
    photo_of(tmp / "juniper.pdf", tmp / "juniper_scan.png", seed=11)
    scanned_pdf(tmp / "juniper_scan.png", OUT / "juniper_scan.pdf")

    for f in tmp.iterdir():
        f.unlink()
    tmp.rmdir()
    print(f"Wrote {len(list(OUT.iterdir()))} sample invoices to {OUT}")


if __name__ == "__main__":
    main()
