"""Generate synthetic LGU-style test scans with ground-truth text.

Every name, place and number is invented. Output (default ``tests/fixtures/samples``):

    <type>_<lang>_<nn>.<png|jpg|tif>   the "scan" at 300 DPI
    <type>_<lang>_<nn>.txt             the exact text in reading order
    manifest.json                      one entry per sample (type, language, font, file)

Sample types: clean, rotated (about 3 degrees), noisy, faded, twocolumn, border (dark scanner
edge) and table (simple ruled table).

Run:  python tools/make_samples.py [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DPI = 300
PAGE_W = 2480  # A4 width at 300 DPI
MARGIN = 220
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "tests" / "fixtures" / "samples"

FONT_CANDIDATES = {
    "serif": ["times.ttf", "Times New Roman.ttf", "DejaVuSerif.ttf", "LiberationSerif-Regular.ttf"],
    "serif_bold": ["timesbd.ttf", "Times New Roman Bold.ttf", "DejaVuSerif-Bold.ttf",
                   "LiberationSerif-Bold.ttf"],
    "sans": ["arial.ttf", "Arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"],
    "sans_bold": ["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf",
                  "LiberationSans-Bold.ttf"],
    "mono": ["cour.ttf", "Courier New.ttf", "DejaVuSansMono.ttf", "LiberationMono-Regular.ttf"],
    "mono_bold": ["courbd.ttf", "Courier New Bold.ttf", "DejaVuSansMono-Bold.ttf",
                  "LiberationMono-Bold.ttf"],
}
FONT_DIRS = [
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/Library/Fonts"),
    Path("/System/Library/Fonts/Supplemental"),
]

FIRST = ["Maria", "Jose", "Ana", "Ramon", "Teresita", "Eduardo", "Liza", "Ricardo", "Corazon",
         "Danilo", "Rosario", "Ernesto", "Lourdes", "Rogelio", "Marites", "Felipe"]
LAST = ["Dela Cruz", "Santos", "Reyes", "Bautista", "Villanueva", "Mendoza", "Garcia",
        "Castillo", "Navarro", "Pascual", "Salazar", "Ocampo", "Dimaculangan", "Magbanua"]
BRGY = ["Poblacion", "San Roque", "Santa Cruz", "Bagong Silang", "Malinis", "Maligaya",
        "Masagana", "Dalig", "Tabing Ilog", "Bagumbayan"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
MONTHS_FIL = ["Enero", "Pebrero", "Marso", "Abril", "Mayo", "Hunyo", "Hulyo", "Agosto",
              "Setyembre", "Oktubre", "Nobyembre", "Disyembre"]
MONTHS_CEB = ["Enero", "Pebrero", "Marso", "Abril", "Mayo", "Hunyo", "Hulyo", "Agosto",
              "Septiyembre", "Oktubre", "Nobyembre", "Disyembre"]


@dataclass
class Doc:
    """A document to render: centered header lines, a title, body paragraphs, a signature."""

    header: list[str]
    title: str
    paragraphs: list[str]
    signature: list[str] = field(default_factory=list)
    table: list[list[str]] | None = None


def find_font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    """Load the first available font of a family, or exit with a clear message."""
    for name in FONT_CANDIDATES[kind]:
        for folder in FONT_DIRS:
            path = folder / name
            if path.is_file():
                return ImageFont.truetype(str(path), size)
    sys.exit(f"No usable '{kind}' font found; install DejaVu or Liberation fonts.")


def pt(points: float) -> int:
    """Points to pixels at 300 DPI."""
    return round(points * DPI / 72)


def person(rng: random.Random) -> str:
    """Invented full name."""
    middle = rng.choice("ABCDEFGLMPRSTV")
    return f"{rng.choice(FIRST)} {middle}. {rng.choice(LAST)}"


def doc_english(rng: random.Random, kind: int) -> Doc:
    """English LGU document (civil registry certification, memorandum or resolution)."""
    year = rng.randint(1978, 2023)
    header = ["Republic of the Philippines", "Province of Nueva Esperanza",
              "Municipality of San Isidro"]
    if kind % 3 == 0:
        name, father, mother = person(rng), person(rng), person(rng)
        brgy = rng.choice(BRGY)
        return Doc(
            header=[*header, "OFFICE OF THE MUNICIPAL CIVIL REGISTRAR"],
            title="CERTIFICATION",
            paragraphs=[
                "TO WHOM IT MAY CONCERN:",
                f"This is to certify that, according to the records on file in this office, "
                f"the birth of {name} was registered on {rng.choice(MONTHS)} "
                f"{rng.randint(1, 28)}, {year} under Registry Number "
                f"{year}-{rng.randint(100, 999)}. "
                f"The child was born in Barangay {brgy}, San Isidro, to {father} and {mother}.",
                f"This certification is issued upon the request of {name} for employment "
                f"and other legal purposes.",
                f"Issued this {rng.randint(2, 28)}th day of {rng.choice(MONTHS)}, "
                f"{rng.randint(2019, 2025)} at San Isidro.",
            ],
            signature=[person(rng).upper(), "Municipal Civil Registrar"],
        )
    if kind % 3 == 1:
        return Doc(
            header=[*header, "OFFICE OF THE MUNICIPAL MAYOR"],
            title=f"MEMORANDUM ORDER NO. {rng.randint(10, 99)}, SERIES OF {year}",
            paragraphs=[
                "TO: All Department Heads and Barangay Officials",
                "SUBJECT: Schedule of the Annual Records Inventory",
                f"In line with the records management program of the municipality, all offices "
                f"are directed to complete the inventory of their paper records not later than "
                f"{rng.choice(MONTHS)} {rng.randint(1, 28)}, {year}. Each office shall list the "
                f"title, date, volume and location of every records series in its custody.",
                "Records that have reached the end of their retention period shall be reported "
                "to the Records Officer and shall not be disposed of without written approval.",
                "For strict compliance.",
            ],
            signature=[person(rng).upper(), "Municipal Mayor"],
        )
    return Doc(
        header=[*header, "OFFICE OF THE SANGGUNIANG BAYAN"],
        title=f"RESOLUTION NO. {rng.randint(100, 250)}-{year}",
        paragraphs=[
            "A RESOLUTION APPROVING THE DIGITIZATION OF THE MUNICIPAL LAND RECORDS",
            "WHEREAS, the land records of the municipality are kept on paper and are at risk of "
            "damage from flood, fire and age;",
            "WHEREAS, digital copies will allow faster service to the public while the original "
            "documents remain in the custody of the Municipal Assessor;",
            f"NOW THEREFORE, on motion of Hon. {person(rng)}, duly seconded, be it resolved as "
            f"it is hereby resolved to approve the digitization of all land records from "
            f"{year - 20} to {year}.",
        ],
        signature=[person(rng).upper(), "Secretary to the Sanggunian"],
    )


def doc_filipino(rng: random.Random, kind: int) -> Doc:
    """Filipino LGU document (barangay certificate or public notice)."""
    year = rng.randint(1985, 2024)
    brgy = rng.choice(BRGY)
    header = ["Republika ng Pilipinas", "Lalawigan ng Nueva Esperanza", "Bayan ng San Isidro"]
    if kind % 2 == 0:
        name = person(rng)
        return Doc(
            header=[*header, f"Barangay {brgy}", "TANGGAPAN NG PUNONG BARANGAY"],
            title="KATIBAYAN NG PANINIRAHAN",
            paragraphs=[
                "SA KINAUUKULAN:",
                f"Ito ay nagpapatunay na si {name}, {rng.randint(19, 80)} taong gulang, ay "
                f"naninirahan sa Purok {rng.randint(1, 7)}, Barangay {brgy}, Bayan ng San Isidro, "
                f"mula pa noong taong {year}. Siya ay kilala sa aming barangay bilang isang "
                f"mabuting mamamayan at walang nakatalang reklamo laban sa kanya.",
                "Ang katibayang ito ay ipinagkaloob sa kahilingan ng nabanggit na tao para sa "
                "anumang legal na layunin.",
                f"Ipinagkaloob ngayong ika-{rng.randint(2, 28)} ng {rng.choice(MONTHS_FIL)}, "
                f"{rng.randint(2019, 2025)} sa Barangay {brgy}.",
            ],
            signature=[person(rng).upper(), "Punong Barangay"],
        )
    return Doc(
        header=[*header, "TANGGAPAN NG PANLALAWIGANG TAGATASA"],
        title="PAUNAWA SA PUBLIKO",
        paragraphs=[
            f"Ipinababatid sa lahat ng may-ari ng lupa at gusali sa Barangay {brgy} na "
            f"magkakaroon ng pangkalahatang pagsusuri ng mga talaan ng ari-arian simula "
            f"{rng.choice(MONTHS_FIL)} {rng.randint(1, 28)}, {year}.",
            "Mangyaring dalhin ang orihinal na titulo, ang huling resibo ng amilyar at isang "
            "katibayan ng pagkakakilanlan. Ang mga hindi makadadalo ay maaaring magpadala ng "
            "kinatawan na may sulat ng pahintulot.",
            "Para sa karagdagang kaalaman, magtungo sa tanggapan mula Lunes hanggang Biyernes, "
            "ikawalo ng umaga hanggang ikalima ng hapon.",
        ],
        signature=[person(rng).upper(), "Panlalawigang Tagatasa"],
    )


def doc_cebuano(rng: random.Random) -> Doc:
    """Cebuano public notice."""
    brgy = rng.choice(BRGY)
    return Doc(
        header=["Republika sa Pilipinas", "Lalawigan sa Nueva Esperanza", "Lungsod sa San Isidro"],
        title="PAHIBALO SA KATAWHAN",
        paragraphs=[
            f"Gipahibalo ang tanan nga mga lumulupyo sa Barangay {brgy} nga adunay "
            f"pagparehistro sa mga natawhan nga wala pa marehistro sugod sa "
            f"{rng.choice(MONTHS_CEB)} {rng.randint(1, 28)}, {rng.randint(2019, 2025)}.",
            "Palihug dad-a ang sertipiko sa bunyag, usa ka balido nga ID ug duha ka "
            "saksi nga nakaila sa nangayo. Libre kini nga serbisyo sa lungsod.",
        ],
        signature=[person(rng).upper(), "Lungsodnong Rehistrador Sibil"],
    )


def table_doc(rng: random.Random, lang: str) -> Doc:
    """Document with a ruled table (list of real property tax payments)."""
    rows = [["No.", "Name", "Barangay", "Amount"] if lang == "eng"
            else ["Blg.", "Pangalan", "Barangay", "Halaga"]]
    for i in range(1, 6):
        rows.append([str(i), person(rng), rng.choice(BRGY),
                     f"{rng.randint(500, 9999):,}.{rng.randint(0, 99):02d}"])
    if lang == "eng":
        return Doc(header=["Municipality of San Isidro", "OFFICE OF THE MUNICIPAL TREASURER"],
                   title="SUMMARY OF COLLECTIONS",
                   paragraphs=["The following payments were received during the period."],
                   table=rows, signature=[person(rng).upper(), "Municipal Treasurer"])
    return Doc(header=["Bayan ng San Isidro", "TANGGAPAN NG INGAT-YAMANG BAYAN"],
               title="BUOD NG MGA KOLEKSYON",
               paragraphs=["Ang mga sumusunod na bayad ay natanggap sa panahong ito."],
               table=rows, signature=[person(rng).upper(), "Ingat-Yamang Bayan"])


def wrap(text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    """Greedy word wrap to a pixel width."""
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if font.getlength(trial) <= width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


@dataclass
class Fonts:
    """Font set for one sample."""

    body: ImageFont.FreeTypeFont
    bold: ImageFont.FreeTypeFont
    title: ImageFont.FreeTypeFont


def make_fonts(family: str, body_pt: float) -> Fonts:
    """Body, bold and title fonts for a family ('serif', 'sans' or 'mono')."""
    return Fonts(
        body=find_font(family, pt(body_pt)),
        bold=find_font(f"{family}_bold", pt(body_pt)),
        title=find_font(f"{family}_bold", pt(body_pt * 1.45)),
    )


def line_h(font: ImageFont.FreeTypeFont) -> int:
    """Line advance for a font (1.35 x size)."""
    return round(font.size * 1.35)


def render(doc: Doc, fonts: Fonts, columns: int = 1) -> tuple[Image.Image, list[str]]:
    """Render a document to a white grayscale page; return the image and ground-truth lines."""
    canvas = Image.new("L", (PAGE_W, 3508), 255)
    draw = ImageDraw.Draw(canvas)
    truth: list[str] = []
    y = MARGIN
    text_w = PAGE_W - 2 * MARGIN

    for line in doc.header:
        font = fonts.bold if line.isupper() else fonts.body
        x = (PAGE_W - font.getlength(line)) / 2
        draw.text((x, y), line, font=font, fill=0)
        truth.append(line)
        y += line_h(font)
    y += line_h(fonts.body)
    truth.append("")

    x = (PAGE_W - fonts.title.getlength(doc.title)) / 2
    draw.text((x, y), doc.title, font=fonts.title, fill=0)
    truth += [doc.title, ""]
    y += line_h(fonts.title) + line_h(fonts.body)

    if columns == 1:
        for para in doc.paragraphs:
            for line in wrap(para, fonts.body, text_w):
                draw.text((MARGIN, y), line, font=fonts.body, fill=0)
                truth.append(line)
                y += line_h(fonts.body)
            truth.append("")
            y += round(line_h(fonts.body) * 0.6)
    else:
        gutter = 140
        col_w = (text_w - gutter) // 2
        col_lines: list[str | None] = []
        for para in doc.paragraphs:
            col_lines += wrap(para, fonts.body, col_w)
            col_lines.append(None)
        half = (len(col_lines) + 1) // 2
        # break at a paragraph boundary near the middle so each column reads cleanly
        while half < len(col_lines) and col_lines[half - 1] is not None:
            half += 1
        top = y
        for idx, chunk in enumerate((col_lines[:half], col_lines[half:])):
            cy = top
            cx = MARGIN + idx * (col_w + gutter)
            for line in chunk:
                if line is None:
                    truth.append("")
                    cy += round(line_h(fonts.body) * 0.6)
                    continue
                draw.text((cx, cy), line, font=fonts.body, fill=0)
                truth.append(line)
                cy += line_h(fonts.body)
            y = max(y, cy)

    if doc.table:
        y = draw_table(draw, doc.table, fonts, y + line_h(fonts.body) // 2, truth)
        truth.append("")

    if doc.signature:
        y += line_h(fonts.body) * 2
        sx = PAGE_W - MARGIN - max(fonts.body.getlength(s) for s in doc.signature) - 40
        for i, line in enumerate(doc.signature):
            font = fonts.bold if i == 0 else fonts.body
            draw.text((sx, y), line, font=font, fill=0)
            truth.append(line)
            y += line_h(font)

    height = max(1700, y + MARGIN)
    page = canvas.crop((0, 0, PAGE_W, height))
    while truth and truth[-1] == "":
        truth.pop()
    return page, truth


def draw_table(draw: ImageDraw.ImageDraw, rows: list[list[str]], fonts: Fonts, top: int,
               truth: list[str]) -> int:
    """Draw a ruled table; append one ground-truth line per row; return the y below it."""
    pad = 24
    col_w = [max(fonts.body.getlength(r[c]) for r in rows) + 2 * pad for c in range(len(rows[0]))]
    row_h = line_h(fonts.body) + pad
    x0 = MARGIN
    x_edges = [x0]
    for w in col_w:
        x_edges.append(x_edges[-1] + round(w))
    y_edges = [top + i * row_h for i in range(len(rows) + 1)]
    for yy in y_edges:
        draw.line([(x_edges[0], yy), (x_edges[-1], yy)], fill=0, width=4)
    for xx in x_edges:
        draw.line([(xx, y_edges[0]), (xx, y_edges[-1])], fill=0, width=4)
    for r, row in enumerate(rows):
        font = fonts.bold if r == 0 else fonts.body
        for c, cell in enumerate(row):
            draw.text((x_edges[c] + pad, y_edges[r] + pad // 2 + 4), cell, font=font, fill=0)
        truth.append(" ".join(row))
    return y_edges[-1] + line_h(fonts.body)


def rotate(img: Image.Image, degrees: float) -> Image.Image:
    """Rotate counter-clockwise by ``degrees`` with a white fill."""
    return img.rotate(degrees, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)


def add_noise(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    """Scanner noise: gaussian grain, salt-and-pepper specks and a slight blur."""
    arr = np.asarray(img, dtype=np.float32)
    arr += rng.normal(0, 16, arr.shape)
    specks = rng.random(arr.shape)
    arr[specks < 0.0025] = 0
    arr[specks > 0.9975] = 255
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    return out.filter(ImageFilter.GaussianBlur(0.6))


def fade(img: Image.Image, rng: np.random.Generator) -> Image.Image:
    """Faded ink on yellowed paper: low contrast plus uneven lighting."""
    arr = np.asarray(img, dtype=np.float32) / 255.0
    ink, paper = 150.0, 228.0
    arr = ink + arr * (paper - ink)
    h, w = arr.shape
    gradient = np.linspace(-10, 8, w)[None, :] + np.linspace(-6, 6, h)[:, None]
    arr += gradient + rng.normal(0, 3, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def add_border(img: Image.Image) -> Image.Image:
    """Dark scanner-lid border on the left and top edges, with a soft shadow."""
    arr = np.asarray(img, dtype=np.uint8).copy()
    h, w = arr.shape
    pad_l, pad_t = 110, 70
    out = np.full((h + pad_t, w + pad_l), 25, dtype=np.uint8)
    out[pad_t:, pad_l:] = arr
    for i in range(18):  # shadow where the page meets the lid
        out[pad_t:, pad_l + i] = np.minimum(out[pad_t:, pad_l + i], 60 + i * 10)
        out[pad_t + i, pad_l:] = np.minimum(out[pad_t + i, pad_l:], 60 + i * 10)
    return Image.fromarray(out)


@dataclass
class Spec:
    """One sample to produce."""

    kind: str
    lang: str
    family: str
    ext: str
    doc_kind: int = 0
    body_pt: float = 12
    angle: float = 0.0


SPECS: list[Spec] = [
    Spec("clean", "eng", "serif", "png", 0),
    Spec("clean", "eng", "mono", "png", 1),
    Spec("clean", "fil", "sans", "png", 0),
    Spec("clean", "fil", "serif", "png", 1),
    Spec("clean", "ceb", "sans", "png", 0),
    Spec("rotated", "eng", "serif", "png", 2, angle=3.0),
    Spec("rotated", "fil", "sans", "png", 0, angle=-3.0),
    Spec("rotated", "eng", "sans", "png", 0, angle=3.0),
    Spec("noisy", "eng", "sans", "jpg", 1),
    Spec("noisy", "fil", "serif", "jpg", 1),
    Spec("noisy", "eng", "mono", "jpg", 2),
    Spec("faded", "eng", "serif", "jpg", 0),
    Spec("faded", "fil", "sans", "jpg", 0),
    Spec("faded", "eng", "mono", "jpg", 1),
    Spec("twocolumn", "eng", "serif", "png", 2, body_pt=11),
    Spec("twocolumn", "fil", "sans", "png", 1, body_pt=11),
    Spec("border", "eng", "serif", "tif", 1),
    Spec("border", "fil", "sans", "png", 0),
    Spec("table", "eng", "sans", "png"),
    Spec("table", "fil", "serif", "png"),
]


def build_doc(spec: Spec, rng: random.Random) -> Doc:
    """Pick the document content for a spec."""
    if spec.kind == "table":
        return table_doc(rng, spec.lang)
    if spec.lang == "fil":
        return doc_filipino(rng, spec.doc_kind)
    if spec.lang == "ceb":
        return doc_cebuano(rng)
    return doc_english(rng, spec.doc_kind)


def generate(out_dir: Path = DEFAULT_OUT) -> list[dict[str, str]]:
    """Write every sample and its ground truth to ``out_dir``; return the manifest entries."""
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, str]] = []
    counters: dict[tuple[str, str], int] = {}
    for index, spec in enumerate(SPECS):
        key = (spec.kind, spec.lang)
        counters[key] = counters.get(key, 0) + 1
        stem = f"{spec.kind}_{spec.lang}_{counters[key]:02d}"
        rng = random.Random(1000 + index)
        nrng = np.random.default_rng(2000 + index)
        doc = build_doc(spec, rng)
        page, truth = render(doc, make_fonts(spec.family, spec.body_pt),
                             columns=2 if spec.kind == "twocolumn" else 1)
        if spec.kind == "rotated":
            page = rotate(page, spec.angle)
        elif spec.kind == "noisy":
            page = add_noise(page, nrng)
        elif spec.kind == "faded":
            page = fade(page, nrng)
        elif spec.kind == "border":
            page = add_border(page)

        image_path = out_dir / f"{stem}.{spec.ext}"
        if spec.ext == "jpg":
            page.save(image_path, quality=82, dpi=(DPI, DPI))
        elif spec.ext == "tif":
            page.save(image_path, compression="tiff_lzw", dpi=(DPI, DPI))
        else:
            page.save(image_path, optimize=True, dpi=(DPI, DPI))
        (out_dir / f"{stem}.txt").write_text("\n".join(truth) + "\n", encoding="utf-8")
        manifest.append({"file": image_path.name, "truth": f"{stem}.txt", "type": spec.kind,
                         "language": spec.lang, "font": spec.family,
                         "angle": str(spec.angle)})
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder")
    args = parser.parse_args()
    entries = generate(args.out)
    print(f"Wrote {len(entries)} samples to {args.out}")


if __name__ == "__main__":
    main()
