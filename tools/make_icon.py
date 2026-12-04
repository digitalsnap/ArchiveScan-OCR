"""Draw the application icon (resources/icons/archivescan.png and .ico) with Pillow.

A blue tile with a white page whose lower half is "scanned" into text lines.

    python tools/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "resources" / "icons"
BLUE = (29, 79, 145, 255)
LIGHT = (110, 168, 254, 255)
WHITE = (255, 255, 255, 255)
INK = (31, 42, 55, 255)
SIZE = 1024
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def draw(size: int = SIZE) -> Image.Image:
    """The icon at ``size`` pixels."""
    s = size / 1024
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle((40 * s, 40 * s, 984 * s, 984 * s), radius=190 * s, fill=BLUE)
    # page with a folded corner
    left, top, right, bottom, fold = 250 * s, 170 * s, 774 * s, 860 * s, 150 * s
    d.polygon([(left, top), (right - fold, top), (right, top + fold), (right, bottom),
               (left, bottom)], fill=WHITE)
    d.polygon([(right - fold, top), (right - fold, top + fold), (right, top + fold)],
              fill=LIGHT)
    # text lines
    for n, width in enumerate((330, 400, 360, 400, 260)):
        y = 330 * s + n * 95 * s
        d.rounded_rectangle((330 * s, y, (330 + width) * s, y + 38 * s), radius=19 * s,
                            fill=INK)
    # scan beam across the page
    beam = 520 * s
    d.rectangle((200 * s, beam - 14 * s, 824 * s, beam + 14 * s), fill=LIGHT)
    return image


def main() -> None:
    """Write the PNG (window icon) and the multi-size ICO (installer and .exe)."""
    OUT.mkdir(parents=True, exist_ok=True)
    big = draw()
    big.resize((256, 256), Image.Resampling.LANCZOS).save(OUT / "archivescan.png")
    big.save(OUT / "archivescan.ico", sizes=ICO_SIZES)
    print(f"Wrote {OUT / 'archivescan.png'} and {OUT / 'archivescan.ico'}")


if __name__ == "__main__":
    main()
