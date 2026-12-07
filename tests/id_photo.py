"""Synthetic ID pages and phone photos of them, for the ID tests.

Everything is made up: the ICAO specimen state "UTO" (Utopia), invented names and numbers,
generic labels in Filipino and English, a fine coloured pattern behind the text and a grey
box where the holder's photo goes. No real document's layout, seal or person is copied.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.engine.idcard import check_digit
from tests.form_photo import FONT_DIRS, font, photograph

MONO = ("courbd.ttf", "DejaVuSansMono-Bold.ttf", "LiberationMono-Bold.ttf")
INK = (25, 30, 45)


def mono(size: int) -> ImageFont.FreeTypeFont:
    """A bold monospaced font for the MRZ, or skip the test when the computer has none."""
    for name in MONO:
        for folder in FONT_DIRS:
            if (folder / name).is_file():
                return ImageFont.truetype(str(folder / name), size)
    pytest.skip("no monospaced TrueType font installed")


@dataclass
class IdPage:
    """A rendered ID page and what is printed on it."""

    image: np.ndarray            # uint8 RGB
    values: list[str]            # the holder's data as printed (the MRZ rows included)
    labels: list[str]
    mrz: tuple[str, ...] = ()


def td3(surname: str, given: str, number: str, birth: str, sex: str, expiry: str,
        optional: str = "") -> tuple[str, str]:
    """A passport's two MRZ rows (ICAO 9303 TD3) with their check digits."""
    names = f"{surname}<<{given}".replace(" ", "<")
    row1 = f"P<UTO{names}".ljust(44, "<")[:44]
    number = number.ljust(9, "<")
    optional = optional.ljust(14, "<")
    opt_check = check_digit(optional)
    body = (f"{number}{check_digit(number)}UTO{birth}{check_digit(birth)}{sex}"
            f"{expiry}{check_digit(expiry)}{optional}{opt_check}")
    composite = check_digit(body[0:10] + body[13:20] + body[21:43])
    return row1, body + composite


def pattern(width: int, height: int, seed: int = 3) -> np.ndarray:
    """A pale paper with fine wavy security lines in two colours and a little grain."""
    rng = np.random.default_rng(seed)
    out = np.empty((height, width, 3), np.float32)
    out[:] = (236, 240, 230)
    xs = np.arange(width, dtype=np.float32)
    for colour, step, wave in (((200, 214, 204), 7, 5.0), ((222, 200, 210), 11, 8.0)):
        phase = rng.uniform(0, 6.3)
        for y0 in range(-20, height + 20, step):
            ys = y0 + wave * np.sin(xs / 37.0 + phase + y0 / 50.0)
            points = np.stack([xs, ys], axis=1).astype(np.int32)
            cv2.polylines(out, [points], False, colour, 1, cv2.LINE_AA)
    out += rng.normal(0, 3, out.shape)
    return np.clip(out, 0, 255).astype(np.uint8)


def _photo_box(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=(150, 150, 155))
    cx, w, shade = (x0 + x1) // 2, x1 - x0, (115, 115, 120)
    draw.ellipse((cx - w // 4, y0 + w // 6, cx + w // 4, y0 + w // 6 + w // 2), fill=shade)
    draw.ellipse((x0 + w // 8, y0 + w * 2 // 3, x1 - w // 8, y1 + w // 3), fill=shade)


PASSPORT_FIELDS = (
    ("Apelyido/Surname", "REYES"),
    ("Pangalan/Given names", "MARIA CLARA"),
    ("Panggitnang apelyido/Middle name", "SANTOS"),
    ("Petsa ng kapanganakan/Date of birth", "12 MAR 1985"),
    ("Kasarian/Sex", "F"),
    ("Lugar ng kapanganakan/Place of birth", "SAN JOSE"),
    ("Petsa ng pagkakaloob/Date of issue", "05 JAN 2020"),
    ("Petsa ng pagkawalang bisa/Valid until", "04 JAN 2030"),
)
PASSPORT_NUMBER = "P3071952A"  # a letter, seven digits, a letter (A and 4 look alike)


def render_passport(px_per_mm: float = 12.0, seed: int = 3) -> IdPage:
    """A passport data page, 125 x 88 mm."""
    mm = px_per_mm
    w, h = round(125 * mm), round(88 * mm)
    page = Image.fromarray(pattern(w, h, seed))
    draw = ImageDraw.Draw(page)
    small, value, title = font(round(1.9 * mm)), font(round(3.0 * mm), bold=True), font(
        round(3.6 * mm), bold=True)
    draw.text((round(40 * mm), round(4 * mm)), "REPUBLIKA NG UTOPIA / REPUBLIC OF UTOPIA",
              fill=INK, font=title)
    draw.text((round(40 * mm), round(9 * mm)), "PASAPORTE / PASSPORT", fill=INK, font=title)
    _photo_box(draw, (round(5 * mm), round(16 * mm), round(36 * mm), round(56 * mm)))
    labels, values = ["Pasaporte blg./Passport no."], [PASSPORT_NUMBER]
    draw.text((round(40 * mm), round(15 * mm)), labels[0], fill=INK, font=small)
    draw.text((round(40 * mm), round(17.5 * mm)), PASSPORT_NUMBER, fill=INK, font=value)
    y = 23.0
    for label, text in PASSPORT_FIELDS:
        draw.text((round(40 * mm), round(y * mm)), label, fill=INK, font=small)
        draw.text((round(40 * mm), round((y + 2.4) * mm)), text, fill=INK, font=value)
        labels.append(label)
        values.append(text)
        y += 6.4
    rows = td3("REYES", "MARIA CLARA", PASSPORT_NUMBER, "850312", "F", "300104")
    face = mono(round(4.2 * mm))
    for n, row in enumerate(rows):
        draw.text((round(5 * mm), round((74 + 6 * n) * mm)), row, fill=INK, font=face)
    return IdPage(np.asarray(page).copy(), values + list(rows), labels, rows)


LICENSE_FIELDS = (
    ("Last Name, First Name, Middle Name", "REYES, MARIA CLARA SANTOS"),
    ("Nationality", "UTO"), ("Sex", "F"), ("Date of Birth", "1985/03/12"),
    ("Weight (kg)", "55"), ("Height (m)", "1.60"),
    ("Address", "B12 L7 P2 SAMPAGUITA SUBD., BRGY. 56"),
    ("License No.", "N03-12-345678"), ("Expiration Date", "2030/03/12"),
    ("Agency Code", "N03"), ("Blood Type", "O+"), ("Eyes Color", "BLACK"),
)


def render_license(px_per_mm: float = 12.0, seed: int = 5) -> IdPage:
    """A driver's license card, 85.6 x 54 mm."""
    mm = px_per_mm
    w, h = round(85.6 * mm), round(54 * mm)
    page = Image.fromarray(pattern(w, h, seed))
    draw = ImageDraw.Draw(page)
    small, value = font(round(1.6 * mm)), font(round(2.4 * mm), bold=True)
    title = font(round(3.2 * mm), bold=True)
    draw.text((round(24 * mm), round(2 * mm)), "REPUBLIC OF UTOPIA", fill=INK, font=small)
    draw.text((round(24 * mm), round(4.5 * mm)), "DRIVER'S LICENSE", fill=INK, font=title)
    _photo_box(draw, (round(3 * mm), round(10 * mm), round(21 * mm), round(34 * mm)))
    labels, values = [], []
    spots = [(24, 10, 60), (24, 16, 18), (36, 16, 10), (46, 16, 20), (66, 16, 10),
             (76, 16, 10), (24, 22, 60), (24, 28, 25), (50, 28, 20), (72, 28, 12),
             (24, 34, 15), (40, 34, 15)]
    for (label, text), (x, y, _) in zip(LICENSE_FIELDS, spots, strict=True):
        draw.text((round(x * mm), round(y * mm)), label, fill=INK, font=small)
        draw.text((round(x * mm), round((y + 1.9) * mm)), text, fill=INK, font=value)
        labels.append(label)
        values.append(text)
    return IdPage(np.asarray(page).copy(), values, labels)


def snapshot(page: IdPage, seed: int = 1, quality: int = 80) -> np.ndarray:
    """The page photographed on a table, slightly turned, with lamp light, blur and the
    phone's JPEG compression."""
    ph, pw = page.image.shape[:2]
    size = (round(pw * 1.12), round(ph * 1.16))
    mx, my = 0.05 * size[0], 0.06 * size[1]
    corners = [(mx + 0.01 * size[0], my), (size[0] - mx, my + 0.008 * size[1]),
               (size[0] - mx - 0.004 * size[0], size[1] - my),
               (mx - 0.006 * size[0], size[1] - my - 0.004 * size[1])]
    shot = photograph(page.image, corners, size, kind="table", seed=seed).image
    ok, data = cv2.imencode(".jpg", shot, [cv2.IMWRITE_JPEG_QUALITY, quality])
    assert ok
    return cv2.imdecode(data, cv2.IMREAD_UNCHANGED)


def save(image: np.ndarray, path: Path) -> Path:
    """Write an RGB image to ``path`` (for looking at a test page by hand)."""
    Image.fromarray(image).save(path)
    return path
