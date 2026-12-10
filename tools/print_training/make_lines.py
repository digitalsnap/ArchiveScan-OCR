"""Make training lines for the small-print reading model (run once, on the build PC).

Made-up text as printed on bills, statements, receipts and office documents - labels,
amounts, dates, account and reference numbers, names, addresses, notices - set in common
Windows fonts at small print sizes, "scanned" or "photographed" (shrunk, blurred, JPEG),
then enlarged and cleaned the way the program does before reading small print. Nothing
comes from a real bill or a real person.

    python tools/print_training/make_lines.py OUT --tessdata DIR [--lines 20000] [--eval 1500]

``--tessdata`` is a folder holding the full-precision ``eng.traineddata`` (from
tesseract-ocr/tessdata_best). Writes OUT/lines/*.tif with their .gt.txt, .box and the
.lstmf files Tesseract trains on, and OUT/train.txt and OUT/eval.txt listing them. Then:

    python tools/id_training/train.py OUT --tessdata DIR --name eng_print
"""

from __future__ import annotations

import argparse
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "id_training"))
import make_lines as id_lines  # noqa: E402

from app.engine.preprocess import PreprocessOptions, enhance, to_gray  # noqa: E402

FONTS = Path(r"C:\Windows\Fonts")
TEXT_FONTS = (
    "arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf", "ARIALN.TTF", "ARIALNB.TTF",
    "ArialNova.ttf", "ArialNova-Bold.ttf", "ArialNova-Light.ttf", "ArialNovaCond.ttf",
    "ArialNovaCond-Bold.ttf", "calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibril.ttf",
    "tahoma.ttf", "tahomabd.ttf", "verdana.ttf", "verdanab.ttf", "VerdanaPro-CondRegular.ttf",
    "VerdanaPro-CondBold.ttf", "segoeui.ttf", "segoeuib.ttf", "segoeuil.ttf", "segoeuisl.ttf",
    "seguisb.ttf", "times.ttf", "timesbd.ttf", "timesi.ttf", "trebuc.ttf", "trebucbd.ttf",
    "micross.ttf", "georgia.ttf", "georgiab.ttf", "cambriab.ttf", "corbel.ttf", "corbelb.ttf",
    "Candara.ttf", "Candarab.ttf", "constan.ttf", "framd.ttf", "FRAMDCN.TTF", "GOTHIC.TTF",
    "GOTHICB.TTF", "CENTURY.TTF", "pala.ttf", "palab.ttf", "bahnschrift.ttf",
    "Roboto-Regular.ttf", "gadugi.ttf", "gadugib.ttf", "ebrima.ttf", "l_10646.ttf",
    "consola.ttf", "consolab.ttf", "cour.ttf", "courbd.ttf", "lucon.ttf", "LTYPE.TTF")

LABELS = (
    "Account Number", "Account No.", "Account Name", "Customer No.", "Customer Name",
    "Contract Account", "Service ID", "Service Address", "Billing Address", "Bill No.",
    "Bill Date", "Statement Date", "Billing Period", "Billing Period (mm/dd/yy)",
    "Period Covered", "Due Date", "Payment Due Date", "Please pay on or before",
    "Amount Due", "Total Amount Due", "Amount to Pay", "(Total Amount Due)",
    "Previous Balance", "Previous Bill Amount", "Payments", "Payment - Thank You",
    "Adjustments", "Remaining Balance", "Unpaid Balance", "Overdue Amount",
    "Current Charges", "Charges For This Month", "Total Current Charges", "Credit Limit (Php)",
    "Available Credit", "Minimum Amount Due", "Statement Summary", "Previous Bill Activity",
    "Monthly Recurring Fee (MRF)", "Monthly Service Fee", "Monthly Plan", "Plan Fee",
    "Add-ons", "Data Usage", "Calls and Texts", "Roaming Charges", "Late Payment Charge",
    "Reconnection Fee", "Installation Fee", "Device Installment", "Discounts", "Rebates",
    "Meter No.", "Meter Reading", "Present Reading", "Previous Reading", "Multiplier",
    "kWh Used", "Cu. M. Used", "Consumption", "Rate per kWh", "Generation Charge",
    "Transmission Charge", "System Loss Charge", "Distribution Charge", "Supply Charge",
    "Metering Charge", "Universal Charges", "Feed-in Tariff Allowance", "Lifeline Subsidy",
    "Senior Citizen Subsidy", "Franchise Tax", "Local Franchise Tax", "Real Property Tax",
    "Value Added Tax", "VAT (12%)", "VATable Sales", "VAT-Exempt Sales", "Zero-Rated Sales",
    "Subtotal", "Total", "Grand Total", "Amount Paid", "Change", "Cash", "Balance",
    "Official Receipt", "OR No.", "Invoice No.", "Sales Invoice", "Reference No.",
    "Transaction No.", "Transaction Date", "Date Posted", "Description", "Particulars",
    "Quantity", "Unit Price", "Amount", "Qty", "Unit", "Item", "Remarks", "Page 1 of 2",
    "Page 2 of 2", "TIN", "VAT Registered", "Non-VAT", "Permit No.", "Hotline",
    "Customer Service", "Branch", "Payment Channels", "Bills Payment", "Over the Counter",
    "Online Banking", "Mobile Wallet", "Auto-Debit Arrangement", "Water Charge",
    "Basic Charge", "Environmental Charge", "Sewerage Charge", "Maintenance Service Charge",
    "Interest", "Finance Charge", "Principal", "Outstanding Balance", "Loan Amount",
    "Monthly Amortization", "Account Summary", "Statement of Account", "Billing Statement",
    "Summary of Charges", "Breakdown of Charges", "Details of Charges", "Usage Summary",
    "Thank you for your payment.", "Keep this receipt.", "This serves as your official receipt.")
WORDS = (
    "the", "of", "and", "to", "a", "in", "is", "for", "on", "that", "by", "this", "with",
    "you", "your", "be", "are", "or", "as", "at", "from", "will", "may", "not", "if", "all",
    "any", "please", "pay", "payment", "payments", "made", "after", "before", "date", "due",
    "bill", "bills", "account", "accounts", "amount", "amounts", "charges", "charge", "shown",
    "statement", "service", "services", "customer", "customers", "within", "days", "day",
    "month", "monthly", "period", "billing", "reported", "considered", "correct", "notice",
    "send", "basic", "information", "credit", "bureau", "law", "allows", "learn", "more",
    "visit", "call", "our", "hotline", "branch", "nearest", "office", "office.", "receipt",
    "official", "inclusive", "applicable", "subject", "change", "without", "prior", "rates",
    "rate", "consumption", "usage", "disconnection", "avoid", "penalty", "late", "fee",
    "fees", "interest", "balance", "previous", "current", "total", "remaining", "unpaid",
    "outstanding", "discount", "senior", "citizen", "persons", "disability", "tax", "taxes",
    "government", "approved", "regulatory", "commission", "energy", "water", "internet",
    "plan", "data", "calls", "texts", "load", "promo", "subscribers", "subscriber", "line",
    "number", "numbers", "contact", "email", "update", "details", "inside", "pages", "page",
    "examine", "immediately", "discrepancy", "cut-off", "posted", "reflected", "next",
    "thank", "valued", "kindly", "disregard", "already", "paid", "settle", "full", "partial",
    "ang", "ng", "sa", "mga", "na", "at", "ay", "para", "inyong", "bayad", "bayarin",
    "petsa", "halaga", "kabuuan", "buwan", "salamat", "paalala", "huwag", "kalimutan",
    "magbayad", "bago", "huling", "araw", "singil", "kuryente", "tubig", "serbisyo",
    "certify", "certificate", "municipality", "province", "barangay", "resident", "record",
    "issued", "request", "purpose", "name", "address", "signature", "republic", "department",
    "philippines", "city", "municipal", "treasurer", "assessor", "civil", "registrar",
    "mayor", "secretary", "chairman", "punong", "kapitan", "residence", "community",
    "tax", "certificate.", "legal", "intents", "purposes", "whatever", "it", "serve")
COMPANIES = ("SAMPLE TELCO", "MADE-UP POWER", "EXAMPLE WATER DISTRICT", "DEMO BANK",
             "TEST CABLE", "FICTIONAL ELECTRIC COOPERATIVE", "PLACEHOLDER INSURANCE",
             "Sample Telco Inc.", "Demo Water Corp.", "Example Energy Co.", "Mock Bank")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
SHORT = tuple(m[:3] for m in MONTHS)


def _digits(rng: random.Random, n: int) -> str:
    return "".join(rng.choice("0123456789") for _ in range(n))


def _money(rng: random.Random) -> str:
    value = rng.choice((rng.uniform(0, 99), rng.uniform(0, 999), rng.uniform(0, 9999),
                        rng.uniform(0, 99999), rng.uniform(0, 999999)))
    text = f"{value:,.2f}"
    form = rng.randrange(9)
    if form == 0:
        return f"Php {text}"
    if form == 1:
        return f"PHP {text}"
    if form == 2:
        return f"({text})"
    if form == 3:
        return f"P {text}"
    if form == 4:
        return f"-{text}"
    if form == 5:
        return f"{value:.4f}"
    return text


def _date(rng: random.Random) -> str:
    y, m, d = rng.randint(2015, 2030), rng.randint(1, 12), rng.randint(1, 28)
    forms = (f"{m:02d}/{d:02d}/{y % 100:02d}", f"{m:02d}/{d:02d}/{y}", f"{y}-{m:02d}-{d:02d}",
             f"{MONTHS[m - 1]} {d}, {y}", f"{SHORT[m - 1]} {d:02d}, {y}",
             f"{d:02d} {SHORT[m - 1].upper()} {y}", f"{d:02d}-{SHORT[m - 1]}-{y % 100:02d}")
    one = rng.choice(forms)
    if rng.random() < 0.3:
        m2 = m % 12 + 1
        return f"{one} to {m2:02d}/{d:02d}/{y % 100:02d}" if "/" in one else \
            f"{one} - {MONTHS[m2 - 1]} {d}, {y}"
    return one


def _number(rng: random.Random) -> str:
    kind = rng.randrange(10)
    if kind == 0:
        return _digits(rng, rng.randint(8, 13))
    if kind == 1:
        return f"{_digits(rng, 3)}-{_digits(rng, 3)}-{_digits(rng, 3)}-{_digits(rng, 3)}"
    if kind == 2:
        return f"09{_digits(rng, 2)} {_digits(rng, 3)} {_digits(rng, 4)}"
    if kind == 3:
        return f"(02) 8{_digits(rng, 3)}-{_digits(rng, 4)}"
    if kind == 4:
        return f"{rng.choice(('REF', 'OR', 'SI', 'INV', 'TRN'))}-{rng.randint(2018, 2030)}-" \
               f"{_digits(rng, rng.randint(4, 8))}"
    if kind == 5:
        return f"{_digits(rng, 4)} {_digits(rng, 4)} {_digits(rng, 4)} {_digits(rng, 4)}"
    if kind == 6:
        return f"{''.join(rng.choice(id_lines.LETTERS) for _ in range(rng.randint(1, 3)))}" \
               f"{_digits(rng, rng.randint(5, 10))}"
    if kind == 7:
        return f"{rng.randint(1, 99999):,} kWh"
    if kind == 8:
        return f"{rng.randint(0, 100)}%"
    return f"No. {_digits(rng, rng.randint(3, 7))}"


def _name(rng: random.Random) -> str:
    title = rng.choice(("", "", "Mr. ", "Ms. ", "Mrs. ", "MR. ", "MS. "))
    given = rng.choice(id_lines.GIVEN)
    surname = rng.choice(id_lines.SURNAMES)
    middle = rng.choice(id_lines.SURNAMES)
    name = rng.choice((f"{given} {middle} {surname}", f"{given} {middle[0]}. {surname}",
                       f"{surname}, {given} {middle[0]}.", f"{given} {surname}"))
    return title + (name.title() if rng.random() < 0.6 else name)


def _address(rng: random.Random) -> str:
    street = rng.choice(id_lines.STREETS).title()
    place = rng.choice(id_lines.PLACES)
    place = place.title() if rng.random() < 0.6 else place
    return rng.choice((
        f"{rng.randint(1, 999)} {street} Street, {place}",
        f"Lot {rng.randint(1, 60)} Block {rng.randint(1, 40)} Phase {rng.randint(1, 5)}",
        f"{street} Subd., Barangay {rng.randint(1, 120)}",
        f"Brgy. {street}, {place} {rng.randint(1000, 9800)}",
        f"Purok {rng.randint(1, 9)}, {street} St.",
        f"Unit {rng.randint(1, 40)}{rng.choice('ABCDEF')}, {street} Bldg., {place}"))


def _sentence(rng: random.Random) -> str:
    words = [rng.choice(WORDS) for _ in range(rng.randint(4, 11))]
    line = " ".join(words)
    if rng.random() < 0.3:
        line += rng.choice((".", ",", ":", ";"))
    return line.capitalize() if rng.random() < 0.7 else line.upper()


def _web(rng: random.Random) -> str:
    name = rng.choice(("sample", "example", "demo", "test", "placeholder", "mock"))
    return rng.choice((f"www.{name}.invalid", f"help@{name}.invalid",
                       f"https://{name}.invalid/pay", f"billing@{name}-telco.invalid",
                       f"www.{name}.ph.invalid"))


def text_for(rng: random.Random) -> str:
    """One line of made-up bill or document text."""
    kind = rng.choices(("label", "label_amount", "amount", "date", "number", "name", "address",
                        "sentence", "web", "company", "row"),
                       (14, 16, 8, 8, 9, 5, 5, 20, 3, 2, 10))[0]
    if kind == "label":
        label = rng.choice(LABELS)
        return label.upper() if rng.random() < 0.2 else label
    if kind == "label_amount":
        gap = " " * rng.randint(1, 3)
        return f"{rng.choice(LABELS)}{gap}{rng.choice((_money, _date, _number))(rng)}"
    if kind == "amount":
        return _money(rng)
    if kind == "date":
        return _date(rng)
    if kind == "number":
        return _number(rng)
    if kind == "name":
        return _name(rng)
    if kind == "address":
        return _address(rng)
    if kind == "web":
        return _web(rng)
    if kind == "company":
        return rng.choice(COMPANIES)
    if kind == "row":  # a table row read across: several cells
        cells = [rng.choice((_money, _date, _number))(rng) for _ in range(rng.randint(2, 4))]
        return "  ".join(cells)
    return _sentence(rng)


def _paper(rng: random.Random) -> tuple[tuple[int, int, int], tuple[int, int, int], bool]:
    """Background and ink colours, and whether the text is light on a dark band."""
    roll = rng.random()
    if roll < 0.08:  # white text on a coloured banner or table header
        band = tuple(rng.randint(20, 150) for _ in range(3))
        return band, (255, 255, 255), True
    if roll < 0.30:  # a tinted table cell or form
        tint = tuple(rng.randint(205, 245) for _ in range(3))
        ink = rng.choice(((20, 20, 25), (40, 40, 45), (25, 30, 90), (90, 30, 30), (70, 70, 75)))
        return tint, ink, False
    paper = (rng.randint(238, 255),) * 3
    ink = rng.choice(((10, 10, 10), (30, 30, 35), (25, 30, 90), (60, 60, 65), (90, 20, 110),
                      (110, 110, 115)))
    return paper, ink, False


def render(rng: random.Random, text: str, target: float) -> tuple[np.ndarray, np.ndarray]:
    """The line printed, scanned or photographed small, then enlarged and cleaned as the
    program would; and where its glyphs are (a mask)."""
    name = rng.choice(TEXT_FONTS)
    scan_em = rng.choice((rng.uniform(9, 16), rng.uniform(12, 24), rng.uniform(20, 40)))
    big = 4  # drawn at four times the size, then shrunk as a scanner or camera would
    face = ImageFont.truetype(str(FONTS / name), round(scan_em * big))
    left, top, right, bottom = face.getbbox(text)
    pad_x, pad_y = rng.randint(4, 14) * big, rng.randint(3, 9) * big
    width, height = right - left + 2 * pad_x, bottom - top + 2 * pad_y
    background, ink, light = _paper(rng)
    image = Image.new("RGB", (width, height), background)
    ImageDraw.Draw(image).text((pad_x - left, pad_y - top), text, fill=ink, font=face)
    glyphs = Image.new("L", (width, height), 0)
    ImageDraw.Draw(glyphs).text((pad_x - left, pad_y - top), text, fill=255, font=face)
    out = np.asarray(image).astype(np.float32)
    angle = rng.uniform(-0.6, 0.6)
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
    out = cv2.warpAffine(out, matrix, (width, height), borderMode=cv2.BORDER_REPLICATE)
    mask = cv2.warpAffine(np.asarray(glyphs), matrix, (width, height))
    small = (max(1, round(width / big)), max(1, round(height / big)))
    out = cv2.resize(out, small, interpolation=cv2.INTER_AREA)
    if rng.random() < 0.6:
        out = cv2.GaussianBlur(out, (0, 0), rng.uniform(0.2, 0.9))
    noise = np.random.default_rng(rng.randrange(2 ** 32)).normal(0, rng.uniform(0, 5), out.shape)
    out = np.clip(out * rng.uniform(0.85, 1.03) + noise, 0, 255).astype(np.uint8)
    if rng.random() < 0.55:  # sent through a chat app, or a phone photo
        _, data = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(35, 92)])
        out = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    reading = target * rng.uniform(0.8, 1.3)  # the size the program reads small print at
    factor = min(4.0, max(1.0, reading / scan_em))  # the program's enlarging, then clean-up
    size = (round(small[0] * factor), round(small[1] * factor))
    if factor > 1.0:
        out = cv2.resize(out, size, interpolation=cv2.INTER_CUBIC)
    mask = cv2.resize(mask, size, interpolation=cv2.INTER_AREA) > 100
    gray = enhance(to_gray(out), PreprocessOptions(), [])
    if light and rng.random() < 0.7:  # the program turns a dark band to black on white;
        gray = 255 - gray                # a banner it may leave light on dark
    return gray, mask


def make_one(job: tuple[int, int, str, str, str, float]) -> str | None:
    """Write one line's files and its .lstmf; the .lstmf path, or None."""
    seed, index, split, out_dir, tessdata, target = job
    rng = random.Random(seed * 1_000_003 + index)
    text = text_for(rng)
    for _ in range(id_lines.TRIES):
        image, mask = render(rng, text, target)
        dark = image if image.mean() > 127 else 255 - image
        if id_lines.legible(dark, mask):
            break
    else:
        return None
    base = Path(out_dir) / "lines" / f"{split}_{index:05d}"
    Image.fromarray(image).save(base.with_suffix(".tif"), compression="tiff_lzw")
    base.with_suffix(".gt.txt").write_text(text + "\n", encoding="utf-8")
    height, width = image.shape[:2]
    base.with_suffix(".box").write_text(id_lines.line_box(text, width, height), encoding="utf-8")
    done = subprocess.run([str(id_lines.TESSERACT), str(base.with_suffix(".tif")), str(base),
                           "--tessdata-dir", tessdata, "-l", "eng", "--psm", "13",
                           str(id_lines.LSTM_CONFIG)], capture_output=True, check=False,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    lstmf = base.with_suffix(".lstmf")
    return str(lstmf) if done.returncode == 0 and lstmf.is_file() else None


def below_normal() -> None:
    """Run (and start Tesseract) at below-normal priority: the PC stays usable."""
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--tessdata", type=Path, required=True)
    parser.add_argument("--lines", type=int, default=20000)
    parser.add_argument("--eval", type=int, default=1500)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--target", type=float, default=48.0)  # font size in px when read
    args = parser.parse_args(argv)
    below_normal()
    (args.out / "lines").mkdir(parents=True, exist_ok=True)
    for split, count in (("train", args.lines), ("eval", args.eval)):
        jobs = [(args.seed + (split == "eval") * 7919, n, split, str(args.out),
                 str(args.tessdata), args.target) for n in range(count)]
        made = []
        with ProcessPoolExecutor(args.workers) as pool:
            for n, path in enumerate(pool.map(make_one, jobs, chunksize=16), 1):
                if path:
                    made.append(path)
                if n % 1000 == 0:
                    print(f"{split}: {n}/{count}", flush=True)
        (args.out / f"{split}.txt").write_bytes(("\n".join(made) + "\n").encode("utf-8"))
        print(f"{split}: {len(made)} lines ready of {count}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
