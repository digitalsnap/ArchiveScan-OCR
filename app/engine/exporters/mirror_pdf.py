"""Write the mirror copy as a PDF: each page its own picture with the text drawn back over it.

The pages are those of the Word mirror copy (``app.engine.mirror``). The page picture, with
the lifted text taken out, fills the paper from its top left corner. Each line is drawn
over it as real text, on the printed baseline, in the fitted font, size, weight, colour,
character spacing and stretch, so it can be searched, selected and copied. The fonts are
embedded, cut down to the letters used (``ttf``), so the copy looks the same on any
computer. A letter the line's font does not have is drawn in the first standard font that
has it.

Before approval, words to check are highlighted yellow and words automatic correction
changed are shaded and underlined, as in the Word copy. The footer note is drawn small and
grey at each page's bottom edge.

The file is written directly, with no PDF library. There is one Type0 font per font file;
its glyph numbers are the character codes, and a ToUnicode map makes copied text the
typed text.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import zlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path

import numpy as np
from PIL import Image

from app import APP_NAME, __version__
from app.engine import fontfit
from app.engine.exporters import ttf
from app.engine.exporters.docx_exporter import AI_MARK_FILL, AI_MARK_LINE, DocxMetadata, clean_text
from app.engine.exporters.mirror_docx import JPEG_QUALITY, NOTE, _mark, _note_line
from app.engine.mirror import MirrorLine, MirrorPage
from app.fsutil import atomic_path

FALLBACK = ("Segoe UI", "Arial", "Times New Roman", "Tahoma")  # for letters a font lacks
WEAK_FILL = "FFFF00"     # Word's yellow highlight
MARK_LINE = 0.06         # font sizes: the dotted line under an AI change, thickness ...
MARK_DROP = 0.12         # ... and depth under the baseline
BFCHAR_BLOCK = 100       # ToUnicode entries per block (the most a block may hold)
CATALOG, PAGES, INFO = 1, 2, 3


def _num(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _colour(hex_rgb: str) -> str:
    return " ".join(_num(int(hex_rgb[i:i + 2], 16) / 255) for i in (0, 2, 4))


def _text(value: str) -> str:
    """A PDF text string (UTF-16 with its byte order mark)."""
    return "<FEFF" + clean_text(value).encode("utf-16-be").hex().upper() + ">"


def _grey(picture: np.ndarray) -> bool:
    return picture.ndim == 2 or bool((picture[..., 0] == picture[..., 1]).all()
                                     and (picture[..., 1] == picture[..., 2]).all())


@dataclass
class _Font:
    """One embedded font file: its resource name and the glyphs drawn from it."""

    number: int
    key: str
    face: ttf.TrueType
    used: dict[int, str] = field(default_factory=dict)  # glyph: the text it stands for
    drawn: bool = False  # some page draws with it (a font only looked in is not written)


@dataclass
class _Piece:
    """Letters of a line drawn from one font, and whether they are marked."""

    font: _Font
    glyphs: list[int]
    mark: str


class MirrorPdf:
    """Builds the PDF a page at a time (each page picture is packed as soon as it is added)."""

    def __init__(self, metadata: DocxMetadata, *, highlight_weak: bool = True,
                 note: str = NOTE) -> None:
        self.metadata = metadata
        self.highlight = highlight_weak
        self.note = clean_text(note) or NOTE
        self.objects: list[bytes | None] = [None, None, None]  # catalog, pages, info
        self.pages: list[int] = []
        self.fonts: dict[Path, _Font] = {}

    # ------------------------------------------------------------------ objects
    def _new(self, data: bytes | None = None) -> int:
        self.objects.append(data)
        return len(self.objects)

    def _put(self, number: int, data: bytes) -> None:
        self.objects[number - 1] = data

    @staticmethod
    def _stream(entries: str, data: bytes, compress: bool = True) -> bytes:
        if compress:
            data = zlib.compress(data, 9)
            entries += " /Filter /FlateDecode"
        return (f"<<{entries} /Length {len(data)}>>\nstream\n".encode("latin-1") + data
                + b"\nendstream")

    # ------------------------------------------------------------------ fonts
    def _font(self, family: str, bold: bool) -> _Font | None:
        """The embedded font for ``family`` (None when its file is missing or may not be
        embedded)."""
        regular, heavy, _ = fontfit.FONTS.get(family, fontfit.FONTS[fontfit.DEFAULT_FAMILY])
        path = fontfit.FONT_DIR / (heavy if bold else regular)
        if path in self.fonts:
            return self.fonts[path]
        if not path.is_file():
            return None
        try:
            face = ttf.load(path)
        except (OSError, ValueError, IndexError):
            return None
        if not face.embeddable:
            return None
        font = _Font(self._new(), f"F{len(self.fonts) + 1}", face)
        self.fonts[path] = font
        return font

    def _main_font(self, family: str, bold: bool) -> _Font:
        for name in (family, fontfit.DEFAULT_FAMILY, *FALLBACK):
            font = self._font(name, bold)
            if font is not None:
                return font
        raise FileNotFoundError("no standard Windows font that may be embedded was found")

    def _pieces(self, line: MirrorLine) -> list[_Piece]:
        """The line's letters as glyphs, cut where the font or the mark changes."""
        fit = line.fit
        main = self._main_font(fit.family, fit.bold)
        out: list[_Piece] = []
        for mark, group in groupby(line.runs, key=lambda run: _mark(run, self.highlight)):
            for char in clean_text("".join(run.text for run in group)):
                font, glyph = main, main.face.glyph(char)
                if not glyph and not char.isspace():
                    for name in FALLBACK:
                        other = self._font(name, fit.bold)
                        if other is not None and other.face.glyph(char):
                            font, glyph = other, other.face.glyph(char)
                            break
                if glyph and (glyph not in font.used or char == " "):
                    font.used[glyph] = char  # a space, not a no-break space, when both
                if out and out[-1].font is font and out[-1].mark == mark:
                    out[-1].glyphs.append(glyph)
                else:
                    out.append(_Piece(font, [glyph], mark))
        return out

    # ------------------------------------------------------------------ pages
    def _picture(self, picture: np.ndarray) -> int:
        """The page picture as an image object: JPEG when in colour, lossless when grey."""
        height, width = picture.shape[:2]
        if _grey(picture):
            plain = picture if picture.ndim == 2 else picture[..., 0]
            return self._new(self._stream(
                f" /Type /XObject /Subtype /Image /Width {width} /Height {height}"
                " /ColorSpace /DeviceGray /BitsPerComponent 8",
                np.ascontiguousarray(plain, dtype=np.uint8).tobytes()))
        out = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(picture)).save(out, format="JPEG",
                                                           quality=JPEG_QUALITY)
        return self._new(self._stream(
            f" /Type /XObject /Subtype /Image /Width {width} /Height {height}"
            " /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
            out.getvalue(), compress=False))

    def _draw(self, line: MirrorLine, paper_height: float, ops: list[str],
              used: dict[str, _Font]) -> None:
        """One line: its marks behind, then its letters."""
        fit = line.fit
        pieces = self._pieces(line)
        if not pieces:
            return
        stretch = fit.scale / 100.0
        face = pieces[0].font.face
        top = fit.baseline - face.ascent / face.units * fit.size
        bottom = fit.baseline - face.descent / face.units * fit.size
        x = fit.x
        for piece in pieces:
            used[piece.font.key] = piece.font
            piece.font.drawn = True
            width = sum(round(piece.font.face.width(g)) / 1000 * fit.size * stretch
                        + fit.spacing for g in piece.glyphs)
            if piece.mark:
                fill = WEAK_FILL if piece.mark == "weak" else AI_MARK_FILL
                ops.append(f"{_colour(fill)} rg {_num(x)} {_num(paper_height - bottom)} "
                           f"{_num(width)} {_num(bottom - top)} re f")
            if piece.mark == "ai":
                thick = MARK_LINE * fit.size
                y = paper_height - fit.baseline - MARK_DROP * fit.size
                ops.append(f"q {_colour(AI_MARK_LINE)} RG {_num(thick)} w [{_num(thick)}] 0 d "
                           f"{_num(x)} {_num(y)} m {_num(x + width)} {_num(y)} l S Q")
            x += width
        ops.append(f"BT {_colour(line.color)} rg {_num(fit.spacing / stretch)} Tc "
                   f"{fit.scale} Tz 1 0 0 1 {_num(fit.x)} {_num(paper_height - fit.baseline)} Tm")
        for piece in pieces:
            hexed = "".join(f"{g:04X}" for g in piece.glyphs)
            ops.append(f"/{piece.font.key} {_num(fit.size)} Tf <{hexed}> Tj")
        ops.append("ET")

    def add_page(self, page: MirrorPage) -> None:
        """Pack one page: its picture, its lines and the footer note."""
        picture = self._picture(page.background)
        ops = [f"q {_num(page.image_width)} 0 0 {_num(page.image_height)} 0 "
               f"{_num(page.height - page.image_height)} cm /Im1 Do Q"]
        used: dict[str, _Font] = {}
        for line in page.lines:
            if line.text.strip():
                self._draw(line, page.height, ops, used)
        self._draw(_note_line(self.note, page), page.height, ops, used)  # never marked
        content = self._new(self._stream("", "\n".join(ops).encode("latin-1")))
        fonts = " ".join(f"/{key} {font.number} 0 R" for key, font in sorted(used.items()))
        self.pages.append(self._new(
            f"<< /Type /Page /Parent {PAGES} 0 R /MediaBox [0 0 {_num(page.width)} "
            f"{_num(page.height)}] /Resources << /XObject << /Im1 {picture} 0 R >> "
            f"/Font << {fonts} >> >> /Contents {content} 0 R >>".encode("latin-1")))

    def take(self, pages: Iterable[MirrorPage]) -> Iterator[MirrorPage]:
        """Pack each page as it passes (so the Word copy can be built from the same pages)."""
        for page in pages:
            self.add_page(page)
            yield page

    # ------------------------------------------------------------------ the file
    def _write_font(self, font: _Font) -> None:
        face = font.face
        glyphs = sorted(font.used)
        tag = "".join(chr(65 + b % 26) for b in hashlib.sha1(
            repr((face.name, glyphs)).encode("ascii")).digest()[:6])
        name = f"{tag}+{face.name or 'Font' + font.key}"
        scale = 1000.0 / face.units
        program = face.subset(glyphs)
        program_ref = self._new(self._stream(f" /Length1 {len(program)}", program))
        flags = 32 | (64 if face.italic_angle else 0)
        bbox = " ".join(_num(v * scale) for v in face.bbox)
        descriptor = self._new(
            f"<< /Type /FontDescriptor /FontName /{name} /Flags {flags} /FontBBox [{bbox}] "
            f"/ItalicAngle {_num(face.italic_angle)} /Ascent {_num(face.ascent * scale)} "
            f"/Descent {_num(face.descent * scale)} /CapHeight {_num(face.cap_height * scale)} "
            f"/StemV {140 if face.weight >= 600 else 80} /FontFile2 {program_ref} 0 R >>"
            .encode("latin-1"))
        widths = " ".join(f"{g} [{round(face.width(g))}]" for g in glyphs)  # whole numbers,
        # as readers take them
        descendant = self._new(
            f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{name} /CIDSystemInfo "
            f"<< /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /FontDescriptor "
            f"{descriptor} 0 R /DW {round(face.width(0))} /W [{widths}] /CIDToGIDMap /Identity >>"
            .encode("latin-1"))
        entries = [f"<{g:04X}> <{font.used[g].encode('utf-16-be').hex().upper()}>"
                   for g in glyphs]
        blocks = "\n".join(
            f"{len(entries[i:i + BFCHAR_BLOCK])} beginbfchar\n"
            + "\n".join(entries[i:i + BFCHAR_BLOCK]) + "\nendbfchar"
            for i in range(0, len(entries), BFCHAR_BLOCK))
        cmap = ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
                "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
                "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
                "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
                f"{blocks}\nendcmap\nCMapName currentdict /CMap defineresource pop\n"
                "end\nend\n")
        to_unicode = self._new(self._stream("", cmap.encode("ascii")))
        self._put(font.number, (
            f"<< /Type /Font /Subtype /Type0 /BaseFont /{name} /Encoding /Identity-H "
            f"/DescendantFonts [{descendant} 0 R] /ToUnicode {to_unicode} 0 R >>"
        ).encode("latin-1"))

    def _info(self) -> bytes:
        meta = self.metadata
        stamp = dt.datetime.now(dt.UTC).strftime("D:%Y%m%d%H%M%SZ")
        entries = {"Title": meta.title or meta.ref_no, "Author": meta.author or APP_NAME,
                   "Subject": meta.doc_type, "Keywords": "; ".join(meta.tags),
                   "Creator": APP_NAME, "Producer": f"{APP_NAME} {__version__}"}
        fields = " ".join(f"/{key} {_text(value)}" for key, value in entries.items() if value)
        return f"<< {fields} /CreationDate ({stamp}) /ModDate ({stamp}) >>".encode("latin-1")

    def _catalog_entries(self) -> str:
        """More entries for the document catalog (written last, after the pages and fonts)."""
        return ""

    def to_bytes(self) -> bytes:
        """The whole file."""
        if not self.pages:
            raise ValueError("a PDF needs at least one page")
        for font in list(self.fonts.values()):
            if font.drawn:
                self._write_font(font)
        kids = " ".join(f"{n} 0 R" for n in self.pages)
        self._put(PAGES, f"<< /Type /Pages /Kids [{kids}] /Count {len(self.pages)} >>"
                  .encode("latin-1"))
        extra = self._catalog_entries()
        self._put(CATALOG, f"<< /Type /Catalog /Pages {PAGES} 0 R{extra} >>".encode("latin-1"))
        self._put(INFO, self._info())
        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, data in enumerate(self.objects, start=1):
            if data is None:  # a font looked in but never drawn with
                data = b"null"
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode("latin-1") + data + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(self.objects) + 1}\n0000000000 65535 f \n".encode("latin-1")
        out += b"".join(f"{offset:010d} 00000 n \n".encode("latin-1") for offset in offsets)
        file_id = hashlib.md5(bytes(out), usedforsecurity=False).hexdigest().upper()
        out += (f"trailer\n<< /Size {len(self.objects) + 1} /Root {CATALOG} 0 R /Info {INFO} 0 R "
                f"/ID [<{file_id}> <{file_id}>] >>\nstartxref\n{xref}\n%%EOF\n").encode("latin-1")
        return bytes(out)

    def save(self, out_path: Path) -> Path:
        """Write ``out_path`` atomically."""
        data = self.to_bytes()
        with atomic_path(out_path) as tmp:
            tmp.write_bytes(data)
        return out_path


def export_mirror_pdf(pages: Iterable[MirrorPage], out_path: Path, metadata: DocxMetadata,
                      *, highlight_weak: bool = True, note: str = NOTE) -> Path:
    """Write the mirror copy of ``pages`` as a PDF at ``out_path``."""
    pdf = MirrorPdf(metadata, highlight_weak=highlight_weak, note=note)
    for page in pages:
        pdf.add_page(page)
    return pdf.save(out_path)
