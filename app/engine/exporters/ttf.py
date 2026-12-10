"""Read a TrueType font file and cut it down to the letters a PDF uses (for the mirror PDF).

Only what a PDF needs is read: the character map (Windows Unicode, formats 4 and 12), the
advance widths, the vertical metrics, the PostScript name and whether the licence allows
embedding (``OS/2`` fsType). :meth:`TrueType.subset` keeps the glyph numbers as they are
and empties every outline that is not used (letters built from other letters keep those
too), keeping only the tables a PDF reader needs, so a page of text carries a few
kilobytes of font instead of the whole file.
"""

from __future__ import annotations

import struct
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

# tables a PDF reader uses from an embedded TrueType font (ISO 32000-1, 9.9), plus the
# character map and OS/2 metrics, which some readers look at
KEEP_TABLES = ("OS/2", "cmap", "cvt ", "fpgm", "glyf", "head", "hhea", "hmtx", "loca",
               "maxp", "prep")
NO_EMBEDDING = 0x0002      # fsType: restricted licence ...
BITMAP_ONLY = 0x0200       # ... or outlines may not be embedded
EMBEDDING_ALLOWED = 0x000C  # ... unless preview/print or editable embedding is also set
# composite glyph flags
ARGS_ARE_WORDS = 0x0001
HAS_SCALE = 0x0008
MORE_COMPONENTS = 0x0020
HAS_XY_SCALE = 0x0040
HAS_TWO_BY_TWO = 0x0080
CHECKSUM_MAGIC = 0xB1B0AFBA


def _checksum(data: bytes) -> int:
    padded = data + b"\0" * (-len(data) % 4)
    return sum(struct.unpack(f">{len(padded) // 4}I", padded)) & 0xFFFFFFFF


class TrueType:
    """One TrueType font file (outlines in ``glyf``)."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        count = struct.unpack_from(">H", data, 4)[0]
        self.tables: dict[str, tuple[int, int]] = {}
        for i in range(count):
            tag, _, offset, length = struct.unpack_from(">4sIII", data, 12 + 16 * i)
            self.tables[tag.decode("latin-1")] = (offset, length)
        if "glyf" not in self.tables or "loca" not in self.tables:
            raise ValueError("not a TrueType font with outlines")
        head = self._table("head")
        self.units = struct.unpack_from(">H", head, 18)[0]
        self.bbox = struct.unpack_from(">4h", head, 36)
        self.long_loca = struct.unpack_from(">h", head, 50)[0] == 1
        hhea = self._table("hhea")
        self.ascent, self.descent = struct.unpack_from(">hh", hhea, 4)
        metrics = struct.unpack_from(">H", hhea, 34)[0]
        self.glyphs = struct.unpack_from(">H", self._table("maxp"), 4)[0]
        hmtx = self._table("hmtx")
        advances = [struct.unpack_from(">H", hmtx, 4 * i)[0] for i in range(metrics)]
        self.advances = advances + [advances[-1]] * (self.glyphs - metrics)
        os2 = self._table("OS/2") if "OS/2" in self.tables else b""
        self.fs_type = struct.unpack_from(">H", os2, 8)[0] if len(os2) >= 10 else 0
        self.weight = struct.unpack_from(">H", os2, 4)[0] if len(os2) >= 6 else 400
        self.cap_height = (struct.unpack_from(">h", os2, 88)[0] if len(os2) >= 90
                           else self.ascent)
        post = self._table("post") if "post" in self.tables else b""
        self.italic_angle = (struct.unpack_from(">i", post, 4)[0] / 65536.0
                             if len(post) >= 8 else 0.0)
        self.cmap = self._read_cmap()
        self.name = self._read_name()

    @property
    def embeddable(self) -> bool:
        """Whether the font's licence allows its outlines in a document."""
        if self.fs_type & BITMAP_ONLY:
            return False
        return not (self.fs_type & NO_EMBEDDING) or bool(self.fs_type & EMBEDDING_ALLOWED)

    def _table(self, tag: str) -> bytes:
        offset, length = self.tables[tag]
        return self.data[offset:offset + length]

    def _read_cmap(self) -> dict[int, int]:
        """Unicode code point to glyph number, from the Windows Unicode subtable."""
        cmap = self._table("cmap")
        count = struct.unpack_from(">H", cmap, 2)[0]
        found: dict[tuple[int, int], int] = {}
        for i in range(count):
            platform, encoding, offset = struct.unpack_from(">HHI", cmap, 4 + 8 * i)
            found[(platform, encoding)] = offset
        for key in ((3, 10), (0, 4), (3, 1), (0, 3)):
            if key in found:
                out = self._read_subtable(cmap, found[key])
                if out:
                    return out
        return {}

    @staticmethod
    def _read_subtable(cmap: bytes, offset: int) -> dict[int, int]:
        kind = struct.unpack_from(">H", cmap, offset)[0]
        out: dict[int, int] = {}
        if kind == 4:
            pairs = struct.unpack_from(">H", cmap, offset + 6)[0] // 2
            ends = offset + 14
            starts = ends + 2 * pairs + 2
            deltas = starts + 2 * pairs
            ranges = deltas + 2 * pairs
            for i in range(pairs):
                end = struct.unpack_from(">H", cmap, ends + 2 * i)[0]
                start = struct.unpack_from(">H", cmap, starts + 2 * i)[0]
                delta = struct.unpack_from(">h", cmap, deltas + 2 * i)[0]
                range_offset = struct.unpack_from(">H", cmap, ranges + 2 * i)[0]
                for code in range(start, min(end, 0xFFFE) + 1):
                    if range_offset == 0:
                        glyph = (code + delta) & 0xFFFF
                    else:
                        at = ranges + 2 * i + range_offset + 2 * (code - start)
                        glyph = struct.unpack_from(">H", cmap, at)[0]
                        glyph = (glyph + delta) & 0xFFFF if glyph else 0
                    if glyph:
                        out[code] = glyph
        elif kind == 12:
            groups = struct.unpack_from(">I", cmap, offset + 12)[0]
            for i in range(groups):
                start, end, first = struct.unpack_from(">III", cmap, offset + 16 + 12 * i)
                for code in range(start, end + 1):
                    out[code] = first + code - start
        return out

    def _read_name(self) -> str:
        """The PostScript name (name ID 6), letters and digits only."""
        if "name" not in self.tables:
            return ""
        table = self._table("name")
        count, strings = struct.unpack_from(">HH", table, 2)
        for i in range(count):
            platform, _, _, name_id, length, offset = struct.unpack_from(
                ">6H", table, 6 + 12 * i)
            if name_id != 6:
                continue
            raw = table[strings + offset:strings + offset + length]
            text = raw.decode("utf-16-be" if platform in (0, 3) else "latin-1",
                              errors="ignore")
            return "".join(ch for ch in text if ch.isascii() and (ch.isalnum() or ch == "-"))
        return ""

    def glyph(self, char: str) -> int:
        """The glyph number of ``char`` (0 when the font does not have it)."""
        return self.cmap.get(ord(char), 0)

    def width(self, glyph: int) -> float:
        """Advance width of ``glyph`` in thousandths of the font size."""
        return self.advances[glyph] * 1000.0 / self.units

    def _offsets(self) -> list[int]:
        loca = self._table("loca")
        if self.long_loca:
            return list(struct.unpack_from(f">{self.glyphs + 1}I", loca))
        return [2 * v for v in struct.unpack_from(f">{self.glyphs + 1}H", loca)]

    def _components(self, glyf: bytes, start: int, end: int) -> list[int]:
        """Glyphs a composite glyph is built from."""
        if end - start < 10 or struct.unpack_from(">h", glyf, start)[0] >= 0:
            return []
        out = []
        at = start + 10
        while True:
            flags, part = struct.unpack_from(">HH", glyf, at)
            out.append(part)
            at += 4 + (4 if flags & ARGS_ARE_WORDS else 2)
            if flags & HAS_SCALE:
                at += 2
            elif flags & HAS_XY_SCALE:
                at += 4
            elif flags & HAS_TWO_BY_TWO:
                at += 8
            if not flags & MORE_COMPONENTS:
                return out

    def subset(self, used: Iterable[int]) -> bytes:
        """The font with only ``used`` glyphs (and .notdef, and their parts) drawn."""
        glyf = self._table("glyf")
        offsets = self._offsets()
        keep = {0}
        todo = [g for g in used if 0 <= g < self.glyphs]
        while todo:
            glyph = todo.pop()
            if glyph in keep and glyph != 0:
                continue
            keep.add(glyph)
            todo.extend(g for g in self._components(glyf, offsets[glyph], offsets[glyph + 1])
                        if g not in keep and g < self.glyphs)
        outlines = bytearray()
        loca = [0]
        for glyph in range(self.glyphs):
            if glyph in keep:
                outlines += glyf[offsets[glyph]:offsets[glyph + 1]]
                outlines += b"\0" * (-len(outlines) % 4)
            loca.append(len(outlines))
        long_loca = self.long_loca or loca[-1] > 0x1FFFE
        new_loca = (struct.pack(f">{len(loca)}I", *loca) if long_loca
                    else struct.pack(f">{len(loca)}H", *(v // 2 for v in loca)))
        head = bytearray(self._table("head"))
        struct.pack_into(">I", head, 8, 0)               # checkSumAdjustment, set below
        struct.pack_into(">h", head, 50, 1 if long_loca else 0)
        tables = {tag: self._table(tag) for tag in KEEP_TABLES if tag in self.tables}
        tables.update({"glyf": bytes(outlines), "loca": new_loca, "head": bytes(head)})
        return _pack(tables)


def _pack(tables: dict[str, bytes]) -> bytes:
    """A font file from its tables (sorted, aligned, with checksums)."""
    tags = sorted(tables)
    count = len(tags)
    power = 1 << (count.bit_length() - 1)
    header = struct.pack(">IHHHH", 0x00010000, count, power * 16, power.bit_length() - 1,
                         count * 16 - power * 16)
    offset = 12 + 16 * count
    directory = bytearray()
    body = bytearray()
    head_at = 0
    for tag in tags:
        data = tables[tag]
        if tag == "head":
            head_at = offset + len(body)
        directory += struct.pack(">4sIII", tag.encode("latin-1"), _checksum(data),
                                 offset + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    font = bytearray(header + directory + body)
    if head_at:
        struct.pack_into(">I", font, head_at + 8,
                         (CHECKSUM_MAGIC - _checksum(bytes(font))) & 0xFFFFFFFF)
    return bytes(font)


@lru_cache(maxsize=32)
def load(path: Path) -> TrueType:
    """The font file at ``path`` (read once)."""
    return TrueType(path.read_bytes())
