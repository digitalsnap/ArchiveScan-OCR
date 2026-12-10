"""A made-up utility bill, drawn as an image and written as a PDF with real text.

For the mirror-copy and PDF-text tests. The bill belongs to an invented company
("MADE-UP TELCO") and an invented customer; every name, number and address is made up.
It has what real bills have: a gradient banner with white text and a logo, a grey strip,
a barcode, boxed totals, a ruled table, a photo with words inside it, a row of boxes with
one digit each, small print and a shaded box.

The page is a list of parts in points (1/72 inch, from the top left). The image and the
PDF are drawn from the same list, so the PDF's text is the ground truth for both.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from tests.form_photo import font

PAGE = (612.0, 792.0)       # Letter, in points
DARK = (35, 35, 35)
WHITE = (255, 255, 255)
PURPLE = (90, 60, 140)


@dataclass(frozen=True)
class Text:
    """One line of text: ``x`` and ``baseline`` in points, Helvetica (Arial) at ``size``."""

    text: str
    x: float
    baseline: float
    size: float
    bold: bool = False
    color: tuple[int, int, int] = DARK
    turned: bool = False  # written upwards (turned 90 degrees left), from (x, baseline)


@dataclass(frozen=True)
class Rect:
    """A box: filled with ``fill`` and/or outlined ``stroke`` points wide."""

    x0: float
    y0: float
    x1: float
    y1: float
    fill: tuple[int, int, int] | None = None
    stroke: float = 0.0
    color: tuple[int, int, int] = DARK


@dataclass(frozen=True)
class Picture:
    """A picture (RGB array) filling the box."""

    x0: float
    y0: float
    x1: float
    y1: float
    pixels: np.ndarray = field(compare=False, repr=False)


Part = Text | Rect | Picture


def _banner() -> np.ndarray:
    """Blue-to-purple gradient with a white ring-and-wave logo at its left."""
    height, width = 120, 918  # 150 pixels an inch
    t = np.linspace(0.0, 1.0, width)[None, :, None]
    left, right = np.array([20, 70, 170]), np.array([90, 50, 150])
    image = (left + (right - left) * t).repeat(height, axis=0).astype(np.uint8)
    pil = Image.fromarray(image)
    draw = ImageDraw.Draw(pil)
    draw.ellipse((40, 25, 110, 95), outline=WHITE, width=8)
    draw.arc((55, 40, 95, 80), 200, 340, fill=WHITE, width=6)
    return np.asarray(pil).copy()


def _barcode() -> np.ndarray:
    rng = np.random.default_rng(7)
    widths = rng.integers(1, 4, 160)
    bars = np.concatenate([np.full(w, 0 if i % 2 == 0 else 255, np.uint8)
                           for i, w in enumerate(widths)])
    return np.repeat(np.repeat(bars[None, :], 40, axis=0)[:, :, None], 3, axis=2)


def _photo() -> np.ndarray:
    """A made-up colour picture with words printed inside it (the words are part of it)."""
    height, width = 400, 450
    y = np.linspace(0.0, 1.0, height)[:, None, None]
    top, bottom = np.array([25, 35, 80]), np.array([120, 60, 90])
    image = (top + (bottom - top) * y).repeat(width, axis=1).astype(np.uint8)
    pil = Image.fromarray(image)
    draw = ImageDraw.Draw(pil)
    rng = np.random.default_rng(3)
    for _ in range(14):
        cx, cy, r = rng.integers(0, width), rng.integers(150, height), rng.integers(20, 70)
        colour = tuple(int(c) for c in rng.integers(60, 230, 3))
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=colour)
    draw.text((30, 30), "CONNECT", font=font(46, bold=True), fill=WHITE)
    draw.text((30, 85), "MORE.", font=font(46, bold=True), fill=WHITE)
    return np.asarray(pil).copy()


def _boxes(x: float, y: float, digits: str, cell: float = 12.0, tall: float = 15.0
           ) -> list[Part]:
    """A row of square boxes with one digit in each."""
    parts: list[Part] = []
    for i, digit in enumerate(digits):
        left = x + i * cell
        parts.append(Rect(left, y, left + cell, y + tall, stroke=0.8))
        parts.append(Text(digit, left + 3.0, y + tall - 3.5, 9.0))
    return parts


def bill_parts() -> list[Part]:
    """The whole page, back to front."""
    small = 6.5
    parts: list[Part] = [
        Picture(0, 0, PAGE[0], 80, _banner()),
        Text("MADE-UP TELCO", 90, 50, 24, bold=True, color=WHITE),
        Text("12 Sample Street, Sample City 1000", 380, 22, 7, color=WHITE),
        Text("help@example.invalid", 380, 34, 7, color=WHITE),
        Text("www.example.invalid", 380, 46, 7, color=WHITE),
        Text("Hotline 000-0000", 380, 58, 7, color=WHITE),
        Rect(0, 80, PAGE[0], 94, fill=(205, 205, 222)),
        Text("PERMIT No. 0000-000-00000", 10, 90, 7),
        Text("TIN: 000-111-222-000 VAT Registered", 420, 90, 7, color=PURPLE),
        Text("900000001", 30, 122, 9, bold=True),
        Picture(30, 127, 300, 145, _barcode()),
        Text("746000001", 20, 340, 6, bold=True, turned=True),
        Text("Ms. Maria Santos Reyes", 30, 175, 14),
        Text("21 Lot 9 Block 3 Phase 2", 60, 196, 9),
        Text("Mabini Subd Rizal Street", 60, 210, 9),
        Text("Barangay 12-B", 60, 224, 9),
        Text("Sample City, Province", 60, 238, 9),
        Text("1000", 60, 252, 9),
        Text("Bill no. 7", 385, 118, 9),
        Text("Page 1 of 2", 525, 118, 9),
        Rect(380, 124, 600, 170, stroke=1.0),
        Text("Amount to Pay", 388, 140, 10),
        Text("(Total Amount Due)", 462, 140, 6),
        Text("Php 1,250.00", 388, 162, 16, bold=True),
        Rect(380, 176, 600, 256, stroke=1.0),
        Rect(380, 216, 600, 216.8, fill=DARK),
        Rect(460, 176, 460.8, 216, fill=DARK),
        Rect(520, 176, 520.8, 256, fill=DARK),
        Text("Account Number", 385, 187, small),
        Text("900000001", 385, 203, 9, bold=True),
        Text("Service ID", 465, 187, small),
        Text("--", 465, 203, 9, bold=True),
        Text("Credit Limit (Php)", 525, 187, small),
        Text("2,500.00", 525, 203, 9, bold=True),
        Text("Billing Period (mm/dd/yy)", 385, 227, small),
        Text("01/06/24 to 02/05/24", 385, 244, 9, bold=True),
        Text("Due Date", 525, 227, small),
        Text("02/26/24", 525, 244, 9, bold=True),
        Rect(40, 300, 260, 318, stroke=1.0),
        Text("Plan 999 Fiber 50Mbps - Data Only", 45, 313, 8.5, bold=True),
        Picture(40, 325, 260, 520, _photo()),
        Text("Statement Summary", 290, 315, 11, bold=True),
        Rect(285, 325, 600, 392, stroke=1.0),
        Text("Charges For This Month", 292, 340, 8, bold=True),
        Rect(285, 347, 600, 347.8, fill=DARK),
        Text("Monthly Recurring Fee (MRF)", 295, 360, 7, bold=True),
        Text("1,250.00", 560, 360, 7),
        Text("Monthly Plan", 305, 370, 7),
        Text("1,250.00", 560, 370, 7),
        Rect(285, 376, 600, 376.8, fill=DARK),
        Text("Total", 292, 387, 8, bold=True),
        Text("Php 1,250.00", 545, 387, 8, bold=True),
        Rect(285, 402, 600, 472, stroke=1.0),
        Text("Previous Bill Activity", 292, 417, 8, bold=True),
        Text("Previous Bill Amount", 295, 432, 7, bold=True),
        Text("2,100.50", 560, 432, 7),
        Text("Less:", 295, 444, 7, bold=True),
        Text("Payment", 305, 454, 7),
        Text("(2,100.50)", 556, 454, 7),
        Text("Remaining Balance", 292, 467, 8, bold=True),
        Text("Php 0.00", 560, 467, 8, bold=True),
        Rect(285, 480, 600, 500, stroke=1.0),
        Text("Amount to pay", 292, 494, 8, bold=True),
        Text("Php 1,250.00", 545, 494, 8, bold=True),
        Text("Reference No.", 290, 545, 8),
        *_boxes(360, 533, "2024"),
        Text("Please examine your Statement of Account immediately. If no", 40, 535, 6,
             bold=True),
        Text("discrepancy is reported within 30 days from this bill cut-off date,", 40, 543,
             6, bold=True),
        Text("the contents of this statement will be considered correct.", 40, 551, 6,
             bold=True),
        Rect(40, 558, 262, 596, stroke=0.8),
        Text("This notice is made up for testing. We may send basic account", 44, 568, 6),
        Text("information to a credit bureau as the law allows. Learn more", 44, 577, 6),
        Text("at www.example.invalid.", 44, 586, 6),
        Text("For details of your charges please see inside pages.", 420, 700, 6, bold=True),
        Text("Payments made after your cut-off date may not be shown on this bill.", 380, 708,
             6, bold=True),
        Text("Amount is inclusive of VAT, if applicable.", 452, 716, 6, bold=True),
        Rect(420, 742, 600, 768, fill=(230, 230, 230), stroke=1.2),
        Text("Thank you for your payment.", 448, 759, 8, bold=True),
    ]
    return parts


def texts(parts: list[Part] | None = None, turned: bool = False) -> list[Text]:
    """The upright text lines of the bill (with ``turned``, also those written upwards)."""
    return [p for p in (parts or bill_parts())
            if isinstance(p, Text) and (turned or not p.turned)]


def render_bill(dpi: int = 300, parts: list[Part] | None = None) -> np.ndarray:
    """The bill as an RGB image at ``dpi`` (as a scanner or a PDF viewer would show it)."""
    scale = dpi / 72.0
    size = (round(PAGE[0] * scale), round(PAGE[1] * scale))
    page = Image.new("RGB", size, WHITE)
    draw = ImageDraw.Draw(page)
    for part in parts or bill_parts():
        if isinstance(part, Picture):
            box = [round(v * scale) for v in (part.x0, part.y0, part.x1, part.y1)]
            pil = Image.fromarray(part.pixels).resize((box[2] - box[0], box[3] - box[1]),
                                                      Image.Resampling.LANCZOS)
            page.paste(pil, (box[0], box[1]))
        elif isinstance(part, Rect):
            box = (part.x0 * scale, part.y0 * scale, part.x1 * scale - 1,
                   part.y1 * scale - 1)
            if part.fill is not None:
                draw.rectangle(box, fill=part.fill)
            if part.stroke:
                draw.rectangle(box, outline=part.color, width=max(1, round(part.stroke * scale)))
        elif part.turned:
            face = font(max(1, round(part.size * scale)), bold=part.bold)
            width = round(face.getlength(part.text)) + 4
            ascent, descent = face.getmetrics()
            strip = Image.new("RGBA", (width, ascent + descent), (0, 0, 0, 0))
            ImageDraw.Draw(strip).text((0, ascent), part.text, font=face,
                                       fill=(*part.color, 255), anchor="ls")
            turned = strip.rotate(90, expand=True)  # the baseline ends up on the right
            page.paste(turned, (round(part.x * scale) - ascent,
                                round(part.baseline * scale) - width), turned)
        else:
            face = font(max(1, round(part.size * scale)), bold=part.bold)
            draw.text((part.x * scale, part.baseline * scale), part.text, font=face,
                      fill=part.color, anchor="ls")
    return np.asarray(page).copy()


def write_bill_pdf(path: Path, parts: list[Part] | None = None, *,
                   invisible: bool = False) -> Path:
    """The bill as a one-page PDF with real text (Helvetica), rectangles and pictures.

    ``invisible``: every text object is drawn invisible (render mode 3), as a scanner's OCR
    layer is, over a picture of the page.
    """
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    parts = parts or bill_parts()
    pdf = pdfium.PdfDocument.new()
    page = pdf.new_page(*PAGE)
    height = PAGE[1]
    if invisible:  # a scan with an OCR layer: the page is one picture
        parts = [Picture(0, 0, PAGE[0], PAGE[1], render_bill(100, parts)),
                 *[p for p in parts if isinstance(p, Text)]]
    fonts = {False: raw.FPDFText_LoadStandardFont(pdf.raw, b"Helvetica"),
             True: raw.FPDFText_LoadStandardFont(pdf.raw, b"Helvetica-Bold")}
    for part in parts:
        if isinstance(part, Picture):
            image = pdfium.PdfImage.new(pdf)
            bitmap = pdfium.PdfBitmap.from_pil(Image.fromarray(part.pixels))
            image.set_bitmap(bitmap)
            width, tall = part.x1 - part.x0, part.y1 - part.y0
            image.set_matrix(pdfium.PdfMatrix().scale(width, tall)
                             .translate(part.x0, height - part.y1))
            page.insert_obj(image)
        elif isinstance(part, Rect):
            obj = raw.FPDFPageObj_CreateNewRect(part.x0, height - part.y1, part.x1 - part.x0,
                                                part.y1 - part.y0)
            if part.fill is not None:
                raw.FPDFPageObj_SetFillColor(obj, *part.fill, 255)
            if part.stroke:
                raw.FPDFPageObj_SetStrokeColor(obj, *part.color, 255)
                raw.FPDFPageObj_SetStrokeWidth(obj, part.stroke)
            raw.FPDFPath_SetDrawMode(obj, raw.FPDF_FILLMODE_WINDING if part.fill else 0,
                                     bool(part.stroke))
            raw.FPDFPage_InsertObject(page.raw, obj)
        else:
            obj = raw.FPDFPageObj_CreateTextObj(pdf.raw, fonts[part.bold], part.size)
            text = (part.text + "\0").encode("utf-16-le")
            buffer = ctypes.create_string_buffer(text, len(text))
            raw.FPDFText_SetText(obj, ctypes.cast(buffer, ctypes.POINTER(raw.FPDF_WCHAR)))
            if part.turned:  # 90 degrees left: x along the page's up direction
                raw.FPDFPageObj_Transform(obj, 0, 1, -1, 0, part.x, height - part.baseline)
            else:
                raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, part.x, height - part.baseline)
            raw.FPDFPageObj_SetFillColor(obj, *part.color, 255)
            if invisible:
                raw.FPDFTextObj_SetTextRenderMode(obj, raw.FPDF_TEXTRENDERMODE_INVISIBLE)
            raw.FPDFPage_InsertObject(page.raw, obj)
    page.gen_content()
    pdf.save(str(path))
    pdf.close()
    return path
