"""Render the Invoices sheet of a workbook to a PNG for the README (docs/preview.png).

    python docs/make_preview.py output/invoices.xlsx docs/preview.png
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import openpyxl
from PIL import Image, ImageDraw, ImageFont

COLUMNS = [  # (header in the workbook, label shown, width in px, alignment)
    ("Status", "Status", 92, "c"),
    ("File", "File", 250, "l"),
    ("Vendor", "Vendor", 250, "l"),
    ("Invoice #", "Invoice #", 135, "l"),
    ("Invoice date", "Date", 108, "l"),
    ("Currency", "Cur.", 58, "c"),
    ("Total", "Total", 105, "r"),
    ("Issues", "Issues", 470, "l"),
]
STATUS_BG = {"OK": "#C6EFCE", "REVIEW": "#FFEB9C", "FAILED": "#FFC7CE"}
STATUS_FG = {"OK": "#006100", "REVIEW": "#7A5B00", "FAILED": "#9C0006"}
HEADER_BG, GRID, TEXT = "#1F3A5F", "#D0D7DE", "#1F2328"
PAD, ROW_H, LINE_H, SCALE = 10, 34, 19, 2


def font(bold: bool = False, size: int = 14) -> ImageFont.FreeTypeFont:
    names = ["segoeuib.ttf" if bold else "segoeui.ttf", "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"]
    for name in names:
        try:
            return ImageFont.truetype(name, size * SCALE)
        except OSError:
            continue
    return ImageFont.load_default(size * SCALE)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if draw.textlength(candidate, font=fnt) <= width or not line:
            line = candidate
        else:
            lines.append(line)
            line = word
    return lines + ([line] if line else [])


def cell_text(value, header: str) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if header == "Total":
        return f"{value:,.2f}"
    return str(value)


def render(xlsx: Path, out: Path) -> None:
    ws = openpyxl.load_workbook(xlsx)["Invoices"]
    headers = [c.value for c in ws[1]]
    rows = [dict(zip(headers, r)) for r in ws.iter_rows(min_row=2, values_only=True) if any(r)]

    regular, bold, title_font = font(), font(bold=True), font(bold=True, size=17)
    scratch = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    s = SCALE
    table_w = sum(w for _, _, w, _ in COLUMNS)

    heights = []
    for row in rows:
        issue_lines = wrap(scratch, cell_text(row.get("Issues"), "Issues"), regular, (COLUMNS[-1][2] - 2 * PAD) * s)
        heights.append(max(ROW_H, 2 * PAD + LINE_H * max(1, len(issue_lines))))

    margin, title_h = 24, 56
    width = table_w + 2 * margin
    height = title_h + ROW_H + sum(heights) + margin + 30
    img = Image.new("RGB", (width * s, height * s), "white")
    d = ImageDraw.Draw(img)

    counts = {k: sum(r.get("Status") == k for r in rows) for k in ("OK", "REVIEW", "FAILED")}
    d.text((margin * s, 16 * s), f"{xlsx.name}  ·  Invoices sheet", font=title_font, fill=TEXT)
    summary = f"{counts['OK']} OK   {counts['REVIEW']} to review   {counts['FAILED']} failed"
    d.text(((width - margin) * s, 20 * s), summary, font=regular, fill="#57606A", anchor="ra")

    y = title_h
    x = margin
    d.rectangle([x * s, y * s, (x + table_w) * s, (y + ROW_H) * s], fill=HEADER_BG)
    for _, label, w, align in COLUMNS:
        tx = {"l": x + PAD, "c": x + w / 2, "r": x + w - PAD}[align]
        d.text((tx * s, (y + ROW_H / 2) * s), label, font=bold, fill="white", anchor={"l": "lm", "c": "mm", "r": "rm"}[align])
        x += w
    y += ROW_H

    for row, h in zip(rows, heights):
        x = margin
        for header, _, w, align in COLUMNS:
            text = cell_text(row.get(header), header)
            if header == "Status":
                d.rectangle([x * s, y * s, (x + w) * s, (y + h) * s], fill=STATUS_BG.get(text, "white"))
                d.text(((x + w / 2) * s, (y + h / 2) * s), text, font=bold, fill=STATUS_FG.get(text, TEXT), anchor="mm")
            elif header == "Issues":
                for i, line in enumerate(wrap(d, text, regular, (w - 2 * PAD) * s)):
                    d.text(((x + PAD) * s, (y + PAD + i * LINE_H) * s), line, font=regular, fill="#9A3412")
            else:
                tx = {"l": x + PAD, "c": x + w / 2, "r": x + w - PAD}[align]
                clipped = text
                while clipped and d.textlength(clipped, font=regular) > (w - 2 * PAD) * s:
                    clipped = clipped[:-2] + "…"
                d.text((tx * s, (y + h / 2) * s), clipped, font=regular, fill=TEXT, anchor={"l": "lm", "c": "mm", "r": "rm"}[align])
            x += w
        d.line([margin * s, (y + h) * s, (margin + table_w) * s, (y + h) * s], fill=GRID, width=s)
        y += h

    x = margin
    for _, _, w, _ in COLUMNS:
        d.line([x * s, title_h * s, x * s, y * s], fill=GRID, width=s)
        x += w
    d.line([x * s, title_h * s, x * s, y * s], fill=GRID, width=s)
    d.text((margin * s, (y + 12) * s), "Also in the workbook: Line items, Spend by vendor",
           font=font(size=12), fill="#57606A")

    img = img.resize((width * 3 // 2, height * 3 // 2), Image.LANCZOS)  # 1.5x: sharp on high-DPI screens
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    print(f"Wrote {out} ({img.width}x{img.height})")


if __name__ == "__main__":
    render(Path(sys.argv[1] if len(sys.argv) > 1 else "output/invoices.xlsx"),
           Path(sys.argv[2] if len(sys.argv) > 2 else "docs/preview.png"))
