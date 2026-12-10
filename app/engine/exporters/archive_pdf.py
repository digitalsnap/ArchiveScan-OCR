"""Write the archive copy: a PDF/A file of the page pictures with the reviewed text behind.

Each page is the page picture checked in review (turned upright, straightened and cut to
the paper, in its own colours). A JPEG picture goes in byte for byte; a grey picture is
packed without loss. Behind it, invisible (text render mode 3), each reviewed word is
written at the place of the word read under it, stretched to that word's width, so the
file can be searched, selected and copied while it shows only the scan.

The file follows PDF/A for long-term keeping: fonts embedded (cut down to the letters
used), XMP metadata matching the document information, an sRGB output intent, no
transparency, no encryption. The archive copy is PDF/A-3b and carries each original scan
file untouched inside it as an attachment (``AFRelationship /Source``), with its SHA-256
in the attachment's description. A redacted copy is PDF/A-2b with no attachment, and its
pictures, with the black boxes burned in, are packed again so the hidden print is gone
from the file.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import os
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
from PIL import Image, ImageCms

from app import APP_NAME, __version__
from app.engine.document import EditableDocument
from app.engine.exporters.docx_exporter import DocxMetadata, clean_text
from app.engine.exporters.mirror_docx import JPEG_QUALITY
from app.engine.exporters.mirror_pdf import FALLBACK, PAGES, MirrorPdf, _Font, _num, _text
from app.engine.mirror_text import reviewed_text
from app.engine.ocr.base import OcrWord

TEXT_FAMILY = "Arial"   # the invisible text; FALLBACK for letters it lacks
TYPED_SIZE = 8.0        # points: paragraphs typed where nothing was read
SRGB_PROFILE = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / (
    r"System32\spool\drivers\color\sRGB Color Space Profile.icm")
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".tif": "image/tiff", ".tiff": "image/tiff", ".webp": "image/webp",
        ".pdf": "application/pdf"}

Box = tuple[int, int, int, int]  # left, top, width, height in page-picture pixels


@dataclass
class Placement:
    """Reviewed text written invisibly over one word read."""

    text: str
    left: float
    top: float
    width: float
    height: float
    line: tuple[int, int, int]  # (block, paragraph, line) of the word read
    glue: bool = False          # no space between it and the text before it


@dataclass
class ArchivePage:
    """One page: its picture (as stored, or as pixels) and the text behind it."""

    width: int    # picture pixels
    height: int
    dpi: float
    jpeg: bytes | None = None          # embedded as it is
    pixels: np.ndarray | None = None   # packed: grey without loss, colour as JPEG
    words: list[Placement] = field(default_factory=list)
    typed: list[str] = field(default_factory=list)


@dataclass
class ArchiveSource:
    """What one page of a record gives the archive copy."""

    words: Sequence[OcrWord]
    picture: Path          # the page picture checked in review
    dpi: int | None = None
    redact: list[Box] = field(default_factory=list)  # black boxes (redacted copies only)


@dataclass
class Attachment:
    """An original scan file carried inside the archive copy."""

    path: Path
    name: str
    sha256: str


def _picture_dpi(img: Image.Image, fallback: int | None) -> float:
    dpi = img.info.get("dpi")
    try:
        value = float(dpi[0]) if dpi else 0.0
    except (TypeError, ValueError, IndexError):
        value = 0.0
    return value if 30 <= value <= 4800 else float(fallback or 300)


def burn(picture: np.ndarray, boxes: Iterable[Box]) -> np.ndarray:
    """A copy of ``picture`` with each box filled black (the pixels under it are gone)."""
    out = np.array(picture, copy=True)
    height, width = out.shape[:2]
    for left, top, w, h in boxes:
        x0, y0 = max(0, int(left)), max(0, int(top))
        x1, y1 = min(width, int(left + w)), min(height, int(top + h))
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = 0
    return out


def covered(word: OcrWord, boxes: Iterable[Box], share: float = 0.4) -> bool:
    """Whether at least ``share`` of the word's box lies under the boxes."""
    area = max(1, word.width * word.height)
    hidden = 0
    for left, top, w, h in boxes:
        dx = min(word.right, left + w) - max(word.left, left)
        dy = min(word.bottom, top + h) - max(word.top, top)
        if dx > 0 and dy > 0:
            hidden += dx * dy
    return hidden >= share * area


def archive_pages(sources: Sequence[ArchiveSource], document: EditableDocument, *,
                  typed: bool = True) -> Iterator[ArchivePage]:
    """The archive pages of a record, one at a time (pictures are read as they are needed).

    Words under a redaction box are left out, and so is text typed where nothing was read
    unless ``typed`` (it has no place on the page that could be blacked out).
    """
    texts = reviewed_text(document, {n: source.words for n, source in enumerate(sources)})
    for n, source in enumerate(sources):
        text = texts.get(n)
        with Image.open(source.picture) as img:
            dpi = _picture_dpi(img, source.dpi)
            width, height = img.size
            if source.redact or img.format != "JPEG" or img.mode not in ("L", "RGB"):
                pixels = np.asarray(img.convert("L" if img.mode in ("L", "1", "I;16")
                                                else "RGB"))
                page = ArchivePage(width, height, dpi, pixels=burn(pixels, source.redact))
            else:
                page = ArchivePage(width, height, dpi, jpeg=source.picture.read_bytes())
        if text is not None:
            for index in sorted(text.words):
                placed = text.words[index]
                word = source.words[index]
                if placed.absorbed or not placed.text.strip():
                    continue
                if source.redact and covered(word, source.redact):
                    continue
                page.words.append(Placement(placed.text, word.left, word.top, word.width,
                                            word.height, (word.block, word.par, word.line),
                                            placed.glue))
            if typed:
                page.typed = [line for _, line in text.typed if line.strip()]
        page.words.sort(key=lambda p: (p.line, p.left))
        yield page


def srgb_profile() -> bytes:
    """An sRGB ICC profile: Windows' own (ICC v2), else one made by Little CMS."""
    try:
        data = SRGB_PROFILE.read_bytes()
        if len(data) > 128 and data[36:40] == b"acsp":
            return data
    except OSError:
        pass
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def _pdf_date(moment: dt.datetime) -> str:
    return moment.strftime("D:%Y%m%d%H%M%S+00'00'")


def _xmp_date(moment: dt.datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _ascii_name(name: str) -> str:
    keep = "".join(c if c.isascii() and c.isprintable() and c not in "()\\" else "_"
                   for c in name)
    return keep or "scan"


class ArchivePdf(MirrorPdf):
    """Builds a PDF/A file a page at a time."""

    def __init__(self, metadata: DocxMetadata, *, part: int = 3) -> None:
        super().__init__(metadata, highlight_weak=False)
        if part not in (2, 3):
            raise ValueError("PDF/A part 2 or 3")
        self.part = part
        self.created = dt.datetime.now(dt.UTC).replace(microsecond=0)
        self.files: list[tuple[str, int]] = []  # (name, file specification object)
        self.missing = 0  # letters no standard font has: left out of the text

    # ------------------------------------------------------------------ text
    def _glyphs(self, text: str) -> list[tuple[_Font, list[int]]]:
        """The text as glyphs, cut where the font changes; letters no font has are left out
        (PDF/A does not allow the empty glyph)."""
        main = self._main_font(TEXT_FAMILY, False)
        out: list[tuple[_Font, list[int]]] = []
        for char in clean_text(text):
            font, glyph = main, main.face.glyph(char)
            if not glyph:
                for name in FALLBACK:
                    other = self._font(name, False)
                    if other is not None and other.face.glyph(char):
                        font, glyph = other, other.face.glyph(char)
                        break
            if not glyph:
                self.missing += 1
                continue
            if glyph not in font.used or char == " ":
                font.used[glyph] = char
            if out and out[-1][0] is font:
                out[-1][1].append(glyph)
            else:
                out.append((font, [glyph]))
        return out

    def _natural(self, pieces: list[tuple[_Font, list[int]]], size: float) -> float:
        return sum(round(font.face.width(g)) / 1000 * size for font, glyphs in pieces
                   for g in glyphs)

    def _write_text(self, text: str, x: float, baseline: float, size: float,
                    ops: list[str], used: dict[str, _Font], fit: str = "",
                    width: float | None = None) -> None:
        """Write ``text`` from ``x`` on ``baseline``; with ``width``, stretched so ``fit``
        (the word without the space after it) fills that width."""
        pieces = self._glyphs(text)
        if not pieces:
            return
        scale = 100.0
        natural = self._natural(self._glyphs(fit) if fit else pieces, size)
        if width and natural > 0:
            scale = max(1.0, min(1000.0, width / natural * 100))
        ops.append(f"{_num(scale)} Tz 1 0 0 1 {_num(x)} {_num(baseline)} Tm")
        for font, glyphs in pieces:
            used[font.key] = font
            font.drawn = True
            hexed = "".join(f"{g:04X}" for g in glyphs)
            ops.append(f"/{font.key} {_num(size)} Tf <{hexed}> Tj")

    def _text_ops(self, page: ArchivePage, ops: list[str], used: dict[str, _Font]) -> None:
        points = 72.0 / page.dpi
        paper = page.height * points
        face = self._main_font(TEXT_FAMILY, False).face
        em = (face.ascent - face.descent) / face.units  # height one size covers
        below = -face.descent / face.units
        body = ["BT 3 Tr"]
        for _, group in groupby(page.words, key=lambda p: p.line):
            words = list(group)
            top = min(w.top for w in words) * points
            bottom = max(w.top + w.height for w in words) * points
            size = max(1.0, (bottom - top) / em)
            baseline = paper - bottom + below * size
            for i, word in enumerate(words):
                spaced = i < len(words) - 1 and not words[i + 1].glue
                self._write_text(word.text + (" " if spaced else ""), word.left * points,
                                 baseline, size, body, used, fit=word.text,
                                 width=word.width * points)
        y = paper - TYPED_SIZE * 1.5
        for line in page.typed:
            self._write_text(line, TYPED_SIZE, y, TYPED_SIZE, body, used)
            y -= TYPED_SIZE * 1.2
        body.append("ET")
        if len(body) > 2:
            ops.extend(body)

    # ------------------------------------------------------------------ pages
    def _jpeg(self, page: ArchivePage) -> int:
        assert page.jpeg is not None
        with Image.open(io.BytesIO(page.jpeg)) as img:
            space = "/DeviceGray" if img.mode == "L" else "/DeviceRGB"
        return self._new(self._stream(
            f" /Type /XObject /Subtype /Image /Width {page.width} /Height {page.height}"
            f" /ColorSpace {space} /BitsPerComponent 8 /Filter /DCTDecode",
            page.jpeg, compress=False))

    def _pixels(self, page: ArchivePage) -> int:
        assert page.pixels is not None
        picture = page.pixels
        if picture.ndim == 2:
            return self._new(self._stream(
                f" /Type /XObject /Subtype /Image /Width {page.width} /Height {page.height}"
                " /ColorSpace /DeviceGray /BitsPerComponent 8",
                np.ascontiguousarray(picture, dtype=np.uint8).tobytes()))
        out = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(picture, dtype=np.uint8)).save(
            out, format="JPEG", quality=JPEG_QUALITY)
        return self._new(self._stream(
            f" /Type /XObject /Subtype /Image /Width {page.width} /Height {page.height}"
            " /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
            out.getvalue(), compress=False))

    def add_archive_page(self, page: ArchivePage) -> None:
        """Pack one page: its picture, then its invisible text."""
        picture = self._jpeg(page) if page.jpeg is not None else self._pixels(page)
        points = 72.0 / page.dpi
        width, height = page.width * points, page.height * points
        ops = [f"q {_num(width)} 0 0 {_num(height)} 0 0 cm /Im1 Do Q"]
        used: dict[str, _Font] = {}
        self._text_ops(page, ops, used)
        content = self._new(self._stream("", "\n".join(ops).encode("latin-1")))
        fonts = " ".join(f"/{key} {font.number} 0 R" for key, font in sorted(used.items()))
        self.pages.append(self._new(
            f"<< /Type /Page /Parent {PAGES} 0 R /MediaBox [0 0 {_num(width)} {_num(height)}]"
            f" /Resources << /XObject << /Im1 {picture} 0 R >> /Font << {fonts} >> >>"
            f" /Contents {content} 0 R >>".encode("latin-1")))

    # ------------------------------------------------------------------ attachments
    def attach(self, attachment: Attachment) -> None:
        """Carry an original file inside the PDF, untouched (PDF/A-3 only)."""
        if self.part != 3:
            raise ValueError("only PDF/A-3 may carry other files")
        data = attachment.path.read_bytes()
        if hashlib.sha256(data).hexdigest() != attachment.sha256:
            raise ValueError("the original file does not match its fingerprint")
        mime = MIME.get(attachment.path.suffix.lower(), "application/octet-stream")
        modified = dt.datetime.fromtimestamp(attachment.path.stat().st_mtime, dt.UTC)
        checksum = hashlib.md5(data, usedforsecurity=False).hexdigest().upper()
        stream = self._new(self._stream(
            f" /Type /EmbeddedFile /Subtype /{mime.replace('/', '#2F')} /Params << /Size "
            f"{len(data)} /ModDate ({_pdf_date(modified)}) /CheckSum <{checksum}> >>", data))
        name = attachment.name
        description = f"Original scan, untouched. SHA-256 {attachment.sha256}"
        spec = self._new(
            f"<< /Type /Filespec /F ({_ascii_name(name)}) /UF {_text(name)} /Desc "
            f"{_text(description)} /AFRelationship /Source /EF << /F {stream} 0 R "
            f"/UF {stream} 0 R >> >>".encode("latin-1"))
        self.files.append((name, spec))

    # ------------------------------------------------------------------ the file
    def _entries(self) -> dict[str, str]:
        meta = self.metadata
        return {"Title": meta.title or meta.ref_no, "Author": meta.author or APP_NAME,
                "Subject": meta.doc_type, "Keywords": "; ".join(meta.tags),
                "Creator": APP_NAME, "Producer": f"{APP_NAME} {__version__}"}

    def _info(self) -> bytes:
        entries = self._entries()
        fields = " ".join(f"/{key} {_text(value)}" for key, value in entries.items() if value)
        stamp = _pdf_date(self.created)
        return f"<< {fields} /CreationDate ({stamp}) /ModDate ({stamp}) >>".encode("latin-1")

    def _xmp(self) -> bytes:
        entries = {k: escape(clean_text(v)) for k, v in self._entries().items()}
        stamp = _xmp_date(self.created)
        rows = [f"<pdfaid:part>{self.part}</pdfaid:part>",
                "<pdfaid:conformance>B</pdfaid:conformance>"]
        if entries["Title"]:
            rows.append("<dc:title><rdf:Alt><rdf:li xml:lang=\"x-default\">"
                        f"{entries['Title']}</rdf:li></rdf:Alt></dc:title>")
        if entries["Author"]:
            rows.append(f"<dc:creator><rdf:Seq><rdf:li>{entries['Author']}</rdf:li></rdf:Seq>"
                        "</dc:creator>")
        if entries["Subject"]:
            rows.append("<dc:description><rdf:Alt><rdf:li xml:lang=\"x-default\">"
                        f"{entries['Subject']}</rdf:li></rdf:Alt></dc:description>")
        if entries["Keywords"]:
            rows.append(f"<pdf:Keywords>{entries['Keywords']}</pdf:Keywords>")
        rows += [f"<pdf:Producer>{entries['Producer']}</pdf:Producer>",
                 f"<xmp:CreatorTool>{entries['Creator']}</xmp:CreatorTool>",
                 f"<xmp:CreateDate>{stamp}</xmp:CreateDate>",
                 f"<xmp:ModifyDate>{stamp}</xmp:ModifyDate>",
                 f"<xmp:MetadataDate>{stamp}</xmp:MetadataDate>"]
        body = "\n".join("   " + row for row in rows)
        xml = ("<?xpacket begin=\"\ufeff\" id=\"W5M0MpCehiHzreSzNTczkc9d\"?>\n"
               "<x:xmpmeta xmlns:x=\"adobe:ns:meta/\">\n"
               " <rdf:RDF xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\">\n"
               "  <rdf:Description rdf:about=\"\""
               " xmlns:pdfaid=\"http://www.aiim.org/pdfa/ns/id/\""
               " xmlns:dc=\"http://purl.org/dc/elements/1.1/\""
               " xmlns:xmp=\"http://ns.adobe.com/xap/1.0/\""
               " xmlns:pdf=\"http://ns.adobe.com/pdf/1.3/\">\n"
               f"{body}\n  </rdf:Description>\n </rdf:RDF>\n</x:xmpmeta>\n"
               "<?xpacket end=\"w\"?>")
        return xml.encode("utf-8")

    def _catalog_entries(self) -> str:
        xmp = self._xmp()
        metadata = self._new(self._stream(" /Type /Metadata /Subtype /XML", xmp,
                                          compress=False))
        profile = srgb_profile()
        icc = self._new(self._stream(" /N 3", profile))
        intent = self._new(
            b"<< /Type /OutputIntent /S /GTS_PDFA1 /OutputConditionIdentifier "
            b"(sRGB IEC61966-2.1) /Info (sRGB IEC61966-2.1) /DestOutputProfile "
            + f"{icc} 0 R >>".encode("latin-1"))
        entries = f" /Metadata {metadata} 0 R /OutputIntents [{intent} 0 R]"
        if self.files:
            ordered = sorted(self.files, key=lambda f: f[0].encode("utf-16-be"))
            names = " ".join(f"{_text(name)} {spec} 0 R" for name, spec in ordered)
            specs = " ".join(f"{spec} 0 R" for _, spec in self.files)
            entries += f" /Names << /EmbeddedFiles << /Names [{names}] >> >> /AF [{specs}]"
        return entries


def export_archive_pdf(pages: Iterable[ArchivePage], out_path: Path, metadata: DocxMetadata,
                       *, attachments: Sequence[Attachment] = (), part: int = 3) -> Path:
    """Write the archive (``part`` 3, with ``attachments``) or redacted (``part`` 2) copy."""
    pdf = ArchivePdf(metadata, part=part)
    for page in pages:
        pdf.add_archive_page(page)
    for attachment in attachments:
        pdf.attach(attachment)
    return pdf.save(out_path)

