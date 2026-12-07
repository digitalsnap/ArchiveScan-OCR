"""Make training lines for the ID reading model (run once, on the build PC).

Text as it is printed on IDs - made-up names, addresses, dates and numbers, the usual
field labels in Filipino and English, MRZ rows, and some ordinary words so the model does
not forget them - rendered in common Windows fonts at small sizes on fine coloured
patterns, "photographed" (tilt, blur, low resolution, glare, JPEG) and then cleaned the
way the program cleans a page before reading. Nothing comes from a real person's ID.

    python tools/id_training/make_lines.py OUT --tessdata DIR [--lines 10000] [--eval 1000]

``--tessdata`` is a folder holding the full-precision ``eng.traineddata`` (from
tesseract-ocr/tessdata_best). Writes OUT/lines/*.tif with their .gt.txt, .box and the
.lstmf files Tesseract trains on, and OUT/train.txt and OUT/eval.txt listing them.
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
from app.engine.idcard import check_digit  # noqa: E402
from app.engine.preprocess import PreprocessOptions, enhance, to_gray  # noqa: E402

TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
LSTM_CONFIG = TESSERACT.parent / "tessdata" / "configs" / "lstm.train"
FONTS = Path(r"C:\Windows\Fonts")
TEXT_FONTS = ("arial.ttf", "arialbd.ttf", "ariali.ttf", "ARIALN.TTF", "ARIALNB.TTF",
              "calibri.ttf", "calibrib.ttf", "calibrii.ttf", "tahoma.ttf", "tahomabd.ttf",
              "verdana.ttf", "verdanab.ttf", "verdanai.ttf", "segoeui.ttf", "segoeuib.ttf",
              "segoeuii.ttf", "times.ttf", "timesbd.ttf", "timesi.ttf", "trebuc.ttf",
              "trebucbd.ttf", "micross.ttf", "ArialNovaCond.ttf", "ArialNovaCond-Bold.ttf")
MRZ_FONTS = ("courbd.ttf", "consolab.ttf", "lucon.ttf", "OCRAEXT.TTF", "cour.ttf")

SURNAMES = ("DELA CRUZ", "SANTOS", "REYES", "GARCIA", "MENDOZA", "RAMOS", "BAUTISTA",
            "VILLANUEVA", "CASTRO", "FERNANDEZ", "LOPEZ", "TORRES", "FLORES", "GONZALES",
            "NAVARRO", "DIAZ", "MORALES", "CRUZ", "PASCUAL", "DOMINGO", "SALVADOR", "MERCADO",
            "AGUILAR", "DALISAY", "MAGBANUA", "OCAMPO", "TOLENTINO", "SORIANO", "VALDEZ",
            "CABRERA", "ESPIRITU", "LACSON", "MANALO", "PADILLA", "QUIMPO", "SISON",
            "UMALI", "YAP", "ZAMORA", "BERNARDO", "CORPUZ", "GATCHALIAN", "JIMENEZ")
GIVEN = ("JUAN", "MARIA", "JOSE", "ANA", "PEDRO", "ROSARIO", "CARLO", "LIZA", "MARK",
         "JOY", "JERICHO", "KRISTINE", "ROMEO", "LEA", "MICHAEL", "GRACE", "RAMON",
         "TERESITA", "ARNEL", "JOCELYN", "RODEL", "MARICEL", "DANILO", "CRISTINA",
         "BENJAMIN", "LORNA", "VICENTE", "ANGELICA", "RONALD", "IMELDA", "NESTOR", "CLARA",
         "FRANCIS", "PRECIOUS", "JUNREY", "RIZALINA", "WILFREDO", "ESTRELLA", "GERALD")
PLACES = ("ORMOC CITY", "CEBU CITY", "DAVAO CITY", "MANILA",
          "QUEZON CITY", "ILOILO CITY", "BACOLOD CITY", "CALBAYOG CITY", "CATBALOGAN CITY",
          "BORONGAN CITY", "MAASIN CITY", "PALO, LEYTE", "TANAUAN, LEYTE", "BAYBAY CITY",
          "LAPU-LAPU CITY", "MANDAUE CITY", "CAGAYAN DE ORO CITY", "ZAMBOANGA CITY",
          "GENERAL SANTOS CITY", "BAGUIO CITY", "DUMAGUETE CITY", "LEGAZPI CITY",
          "NAGA CITY", "PASIG CITY", "MAKATI CITY", "CALOOCAN CITY", "SAN JOSE", "TAGUM",
          "BUTUAN CITY", "SURIGAO CITY", "TAGBILARAN CITY", "ROXAS CITY", "PUERTO PRINCESA")
STREETS = ("SAMPAGUITA", "RIZAL", "MABINI", "BONIFACIO", "LUNA", "ACACIA", "NARRA",
           "MAGSAYSAY", "BURGOS", "DEL PILAR", "JASMIN", "CAMIA", "ILANG-ILANG", "MAHOGANY")
LABELS = (
    "Apelyido/Surname", "Pangalan/Given names", "Panggitnang apelyido/Middle name",
    "Petsa ng kapanganakan/Date of birth", "Nasyonalidad/Nationality", "Kasarian/Sex",
    "Lugar ng kapanganakan/Place of birth", "Petsa ng pagkakaloob/Date of issue",
    "Petsa ng pagkawalang bisa/Valid until", "Maykapangyarihang nagkaloob/Issuing authority",
    "Uri/Type", "Kodigo ng bansa/Country code", "Pasaporte blg./Passport no.",
    "REPUBLIKA NG PILIPINAS", "REPUBLIC OF THE PHILIPPINES", "PASAPORTE", "PASSPORT",
    "Last Name, First Name, Middle Name", "Nationality", "Sex", "Date of Birth",
    "Weight (kg)", "Height (m)", "Address", "License No.", "Expiration Date",
    "Agency Code", "Blood Type", "Eyes Color", "Restrictions", "Conditions",
    "Signature of Licensee", "Assistant Secretary", "DRIVER'S LICENSE",
    "NON-PROFESSIONAL", "PROFESSIONAL", "Civil Status", "Place of Birth", "ID No.",
    "Valid Until", "Date of Issue", "Signature", "Maka-Diyos, Maka-Tao, Makakalikasan",
    "at Makabansa.", "Tirahan/Address", "Petsa ng Kapanganakan", "Kasarian")
WORDS = ("the", "of", "and", "to", "in", "is", "for", "on", "that", "by", "this", "with",
         "certify", "office", "municipality", "province", "barangay", "resident", "record",
         "issued", "request", "purpose", "date", "name", "address", "signature", "holder",
         "valid", "card", "number", "government", "republic", "department", "official",
         "ang", "ng", "sa", "mga", "na", "at", "ay", "para", "kanyang", "lungsod",
         "lalawigan", "bayan", "pangalan", "petsa", "taon", "buwan", "araw", "tirahan")
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MIN_SIZE = 14     # font size in pixels below which a photographed line is not legible
INKED = 0.55      # share of the glyphs that must still be dark after the clean-up
TRIES = 4         # photographs of one line tried before it is left out


def _date(rng: random.Random) -> str:
    y, m, d = rng.randint(1940, 2035), rng.randint(1, 12), rng.randint(1, 28)
    form = rng.randrange(5)
    if form == 0:
        return f"{d:02d} {MONTHS[m - 1]} {y}"
    if form == 1:
        return f"{y}/{m:02d}/{d:02d}"
    if form == 2:
        return f"{m:02d}/{d:02d}/{y}"
    if form == 3:
        return f"{y}-{m:02d}-{d:02d}"
    return f"{d} {MONTHS[m - 1].title()} {y}"


def _digits(rng: random.Random, n: int) -> str:
    return "".join(rng.choice("0123456789") for _ in range(n))


def _name(rng: random.Random) -> str:
    first = " ".join(rng.sample(GIVEN, rng.choice((1, 1, 2))))
    return rng.choice((f"{rng.choice(SURNAMES)}, {first} {rng.choice(SURNAMES)}",
                       f"{rng.choice(SURNAMES)}", first, f"{first} {rng.choice(LETTERS)}. "
                       f"{rng.choice(SURNAMES)}"))


def _number(rng: random.Random) -> str:
    kind = rng.randrange(6)
    if kind == 0:
        return f"{rng.choice(LETTERS)}{_digits(rng, 2)}-{_digits(rng, 2)}-{_digits(rng, 6)}"
    if kind == 1:
        return f"P{_digits(rng, 7)}{rng.choice(LETTERS)}"
    if kind == 2:
        return f"{_digits(rng, 4)}-{_digits(rng, 4)}-{_digits(rng, 4)}"
    if kind == 3:
        return f"{_digits(rng, 3)}-{_digits(rng, 3)}-{_digits(rng, 3)}-{_digits(rng, 3)}"
    if kind == 4:
        return f"{rng.choice(LETTERS)}{_digits(rng, 2)}"
    return f"{rng.choice(('A', 'B', 'AB', 'O'))}{rng.choice('+-')} " \
           f"{rng.randint(1, 2)}.{_digits(rng, 2)} {rng.randint(40, 110)}"


def _address(rng: random.Random) -> str:
    return rng.choice((
        f"B{rng.randint(1, 40)} L{rng.randint(1, 60)} P{rng.randint(1, 9)} "
        f"{rng.choice(STREETS)} SUBD., BRGY. {rng.randint(1, 120)}",
        f"BLK {rng.randint(1, 40)} LOT {rng.randint(1, 60)}, {rng.choice(STREETS)} ST.",
        f"PUROK {rng.randint(1, 9)}, BRGY. {rng.choice(STREETS)}, {rng.choice(PLACES)}",
        f"{rng.randint(1, 999)} {rng.choice(STREETS)} ST., {rng.choice(PLACES)}",
        f"DFA {rng.choice(PLACES).replace(' CITY', '')}"))


def _mrz(rng: random.Random) -> str:
    if rng.random() < 0.5:
        names = f"{rng.choice(SURNAMES)}<<{' '.join(rng.sample(GIVEN, 2))}".replace(" ", "<")
        return f"P<PHL{names}".ljust(44, "<")[:44]
    number = f"P{_digits(rng, 7)}{rng.choice(LETTERS)}"
    birth, expiry = _digits(rng, 6), _digits(rng, 6)
    body = (f"{number}{check_digit(number)}PHL{birth}{check_digit(birth)}"
            f"{rng.choice('MF')}{expiry}{check_digit(expiry)}{'<' * 14}0")
    return body + check_digit(body[0:10] + body[13:20] + body[21:43])


def text_for(rng: random.Random) -> tuple[str, bool]:
    """One line of text, and whether it is an MRZ row (set in a monospaced font)."""
    kind = rng.choices(("label", "name", "date", "number", "address", "mrz", "words",
                        "place"), (24, 16, 12, 12, 10, 8, 12, 6))[0]
    if kind == "label":
        return rng.choice(LABELS), False
    if kind == "name":
        return _name(rng), False
    if kind == "date":
        return _date(rng), False
    if kind == "number":
        return _number(rng), False
    if kind == "address":
        return _address(rng), False
    if kind == "mrz":
        return _mrz(rng), True
    if kind == "place":
        return rng.choice(PLACES), False
    words = [rng.choice(WORDS) for _ in range(rng.randint(3, 8))]
    line = " ".join(words)
    return (line.capitalize() if rng.random() < 0.5 else line.upper()), False


def _background(rng: random.Random, width: int, height: int) -> np.ndarray:
    base = np.array([rng.randint(215, 250) for _ in range(3)], np.float32)
    out = np.empty((height, width, 3), np.float32)
    out[:] = base
    xs = np.arange(width, dtype=np.float32)
    for _ in range(rng.randint(0, 3)):
        colour = tuple(float(c) for c in base - np.array([rng.randint(10, 45) for _ in range(3)]))
        step, wave, phase = rng.randint(4, 12), rng.uniform(2, 10), rng.uniform(0, 6.3)
        period = rng.uniform(15, 60)
        for y0 in range(-12, height + 12, step):
            ys = y0 + wave * np.sin(xs / period + phase + y0 / 40.0)
            cv2.polylines(out, [np.stack([xs, ys], axis=1).astype(np.int32)], False, colour, 1,
                          cv2.LINE_AA)
    return out


def render(rng: random.Random, text: str, mrz: bool) -> tuple[np.ndarray, np.ndarray]:
    """The line printed small on a patterned card and photographed (RGB uint8), and where
    its glyphs are (a mask, for :func:`legible`)."""
    name = rng.choice(MRZ_FONTS if mrz else TEXT_FONTS)
    size = rng.randint(18, 34) if mrz else rng.randint(14, 40)
    face = ImageFont.truetype(str(FONTS / name), size)
    left, top, right, bottom = face.getbbox(text)
    pad_x, pad_y = rng.randint(4, 14), rng.randint(3, 10)
    width, height = right - left + 2 * pad_x, bottom - top + 2 * pad_y
    image = Image.fromarray(np.clip(_background(rng, width, height), 0, 255).astype(np.uint8))
    ink = rng.choice(((20, 20, 25), (35, 35, 45), (25, 30, 80), (60, 60, 65), (10, 10, 10)))
    ImageDraw.Draw(image).text((pad_x - left, pad_y - top), text, fill=ink, font=face)
    glyphs = Image.new("L", (width, height), 0)
    ImageDraw.Draw(glyphs).text((pad_x - left, pad_y - top), text, fill=255, font=face)
    out = np.asarray(image).astype(np.float32)
    angle = rng.uniform(-1.2, 1.2)
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
    out = cv2.warpAffine(out, matrix, (width, height), borderMode=cv2.BORDER_REPLICATE)
    mask = cv2.warpAffine(np.asarray(glyphs), matrix, (width, height)) > 127
    seen = size  # the font size as the phone's camera resolves it
    if rng.random() < 0.5 and size * 0.85 > MIN_SIZE:  # a phone's low resolution
        f = rng.uniform(max(0.45, MIN_SIZE / size), 0.85)
        small = cv2.resize(out, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        out = cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)
        seen = size * f
    out = cv2.GaussianBlur(out, (0, 0), rng.uniform(0.3, min(1.3, seen / 16)))
    if rng.random() < 0.3:  # glare from a lamp or the laminate
        cx, cy = rng.uniform(0, width), rng.uniform(0, height)
        ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
        spread = rng.uniform(0.2, 0.8) * width
        glare = np.exp(-((xs - cx) ** 2 + (ys - cy) ** 2) / (2 * spread ** 2))
        out = out + glare[..., None] * rng.uniform(30, 110)
    noise = np.random.default_rng(rng.randrange(2 ** 32)).normal(0, rng.uniform(0, 6), out.shape)
    out = out * rng.uniform(0.7, 1.05) + noise
    out = np.clip(out, 0, 255).astype(np.uint8)
    ok, data = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(35, 92)])
    assert ok
    return cv2.imdecode(data, cv2.IMREAD_UNCHANGED), mask


def cleaned(rgb: np.ndarray) -> np.ndarray:
    """What the program gives Tesseract: denoised, contrast as the page needs, thresholded
    unless grainy."""
    return enhance(to_gray(rgb), PreprocessOptions(), [])


def legible(image: np.ndarray, mask: np.ndarray) -> bool:
    """Whether enough of the glyphs survived the photograph and the clean-up to be read: a
    line that came out blank would teach the model to see text in nothing."""
    near = cv2.dilate(mask.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    return int((near & (image < 128)).sum()) >= INKED * int(mask.sum())


def line_box(text: str, width: int, height: int) -> str:
    """A box file for a whole line (Tesseract's WordStr format)."""
    rows = [f"WordStr 0 0 {width} {height} 0 #{text}"]
    rows.append(f"\t {width} 0 {width + 1} {height} 0")
    return "\n".join(rows) + "\n"


def make_one(job: tuple[int, int, str, str, str]) -> str | None:
    """Write one line's files and its .lstmf; the .lstmf path, or None if Tesseract failed."""
    seed, index, split, out_dir, tessdata = job
    rng = random.Random(seed * 1_000_003 + index)
    text, mrz = text_for(rng)
    for _ in range(TRIES):
        rgb, mask = render(rng, text, mrz)
        # the MRZ is read again from the grey photo too, so the model sees both
        image = to_gray(rgb) if mrz and rng.random() < 0.5 else cleaned(rgb)
        if legible(image, mask):
            break
    else:
        return None
    base = Path(out_dir) / "lines" / f"{split}_{index:05d}"
    Image.fromarray(image).save(base.with_suffix(".tif"))
    base.with_suffix(".gt.txt").write_text(text + "\n", encoding="utf-8")
    height, width = image.shape[:2]
    base.with_suffix(".box").write_text(line_box(text, width, height), encoding="utf-8")
    done = subprocess.run([str(TESSERACT), str(base.with_suffix(".tif")), str(base),
                           "--tessdata-dir", tessdata, "-l", "eng", "--psm", "13",
                           str(LSTM_CONFIG)], capture_output=True, check=False,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    lstmf = base.with_suffix(".lstmf")
    return str(lstmf) if done.returncode == 0 and lstmf.is_file() else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--tessdata", type=Path, required=True)
    parser.add_argument("--lines", type=int, default=10000)
    parser.add_argument("--eval", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args(argv)
    (args.out / "lines").mkdir(parents=True, exist_ok=True)
    for split, count in (("train", args.lines), ("eval", args.eval)):
        jobs = [(args.seed + (split == "eval") * 7919, n, split, str(args.out),
                 str(args.tessdata)) for n in range(count)]
        made = []
        with ProcessPoolExecutor(args.workers) as pool:
            for n, path in enumerate(pool.map(make_one, jobs, chunksize=16), 1):
                if path:
                    made.append(path)
                if n % 500 == 0:
                    print(f"{split}: {n}/{count}", flush=True)
        # Tesseract's trainer takes a Windows line ending as part of the file name
        (args.out / f"{split}.txt").write_bytes(("\n".join(made) + "\n").encode("utf-8"))
        print(f"{split}: {len(made)} lines ready of {count}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
