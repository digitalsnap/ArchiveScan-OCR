"""Rich-text editor for the OCR result.

Each word keeps its OCR reference (``"page:index"``) and weak flag as custom character
properties, so a click in the text can highlight the word on the scan and the edited text can
be turned back into an :class:`EditableDocument`. A weak word stops being weak as soon as its
text is changed or the user marks it as checked. A word automatic correction changed keeps
what the scan was read as (shown in its tooltip) until the user changes that word.

Pictures cut from the scan are inline images: a picture line is a paragraph of images, and a
letterhead row is a borderless three-cell table (pictures | text | pictures). They can be
removed with Delete/Backspace or the right-click menu.

A form row keeps its tab stops, so its labels sit where they do on the paper; a tab to a
dotted stop is drawn with a dotted underline (Qt has no tab leaders), the way Word draws the
fill-in line. Headings printed white on a dark bar are shown that way.
"""

from __future__ import annotations

import dataclasses
import functools
import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QImage,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QTextBlock,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextImageFormat,
    QTextLength,
    QTextOption,
    QTextTable,
    QTextTableCell,
    QTextTableFormat,
)
from PySide6.QtWidgets import QTextEdit, QWidget

from app.engine.document import Block, EditableDocument, Picture, Run
from app.engine.drawing import INK as PRINT_INK
from app.engine.geometry import WORD_LINE, PageSetup, Shape
from app.ui.theme import AI_MARK_BG, AI_MARK_LINE, INK, MUTED, PAPER, RULE, WEAK_BG

_USER = QTextFormat.Property.UserProperty.value
REF = _USER + 1
WEAK = _USER + 2
PAGE_BREAK = _USER + 3
SIDE_ROW = _USER + 4       # table property: letterhead row (pictures | text | pictures)
PICTURE_ALIGN = _USER + 5  # image properties: the Picture the image came from
PICTURE_WIDTH = _USER + 6
PICTURE_HEIGHT = _USER + 7
PICTURE_DPI = _USER + 8
SPACE_BEFORE = _USER + 9   # block properties: spacing measured on the scan (points)
LINE_SPACING = _USER + 10
INDENT = _USER + 11
FIRST_INDENT = _USER + 12
ALIGNMENT = _USER + 13
COLUMN_WIDTHS = _USER + 14  # table property: column widths in points, comma-separated
AI_FROM = _USER + 15       # word changed automatically: what the scan was read as
AI_TEXT = _USER + 16       # ... and the word it was changed to (the mark goes when edited)
TABS = _USER + 17          # block property: form tab stops, "points:dotted;..." from the margin
FONT_SIZE = _USER + 18     # block property: font size measured on the paper (points)
BAR = _USER + 19           # character property: printed white on a dark bar
BAR_SIZE = _USER + 20      # block property: font size of the words on a dark bar (points)
SHAPES = _USER + 21        # block property: the row's lines and bars to draw (JSON)
CELL_REFS = _USER + 22     # table property: each cell's words on the page (JSON)
OBJECT = "￼"          # character Qt uses for an inline image
SCREEN_DPI = 96
LINE_PICTURE_PX = 500      # widest picture on its own line (fits a 1366-pixel screen)
SIDE_PICTURE_PX = 130      # widest picture beside text
ALIGN = {"left": Qt.AlignmentFlag.AlignLeft, "center": Qt.AlignmentFlag.AlignHCenter,
         "right": Qt.AlignmentFlag.AlignRight, "justify": Qt.AlignmentFlag.AlignJustify}
PT_TO_PX = SCREEN_DPI / 72
MAX_INDENT_PX = 320  # deeper indents (signature blocks) are shown shallower on screen
LINE_BREAK = " "  # soft line break inside a paragraph (Shift+Enter)
BAR_INK = "#" + PRINT_INK  # dark heading bars, as in the Word file (not the window's ink)
HEADING_SIZES = {1: 16.0, 2: 13.5, 3: 12.5}


def _set_spacing(fmt: QTextBlockFormat, block: Block) -> None:
    """Keep the block's measured spacing on the text block; show indents and alignment."""
    if block.space_before is not None:
        fmt.setProperty(SPACE_BEFORE, float(block.space_before))
    if block.line_spacing is not None:
        fmt.setProperty(LINE_SPACING, float(block.line_spacing))
    if block.indent:
        fmt.setProperty(INDENT, float(block.indent))
        fmt.setLeftMargin(min(MAX_INDENT_PX, block.indent * PT_TO_PX))
    if block.first_indent:
        fmt.setProperty(FIRST_INDENT, float(block.first_indent))
        fmt.setTextIndent(block.first_indent * PT_TO_PX)
    if block.alignment:
        fmt.setProperty(ALIGNMENT, block.alignment)
        if block.alignment in ALIGN:
            fmt.setAlignment(ALIGN[block.alignment])


def _encode_shapes(shapes: list[Shape]) -> str:
    return json.dumps([dataclasses.asdict(s) for s in shapes], separators=(",", ":"))


def _decode_shapes(text: str) -> list[Shape]:
    try:
        return [Shape.from_dict(s) for s in json.loads(text)] if text else []
    except (ValueError, TypeError, KeyError):
        return []


@functools.lru_cache(maxsize=256)
def _painted_shapes(text: str) -> tuple[Shape, ...]:
    """The same for painting: asked for every row of a form each time it is drawn."""
    return tuple(_decode_shapes(text))


def _seen(shapes: tuple[Shape, ...], baseline: float, top: float, bottom: float) -> bool:
    """True when any of a row's shapes reaches into the part of the text being painted."""
    ys = [point[1] * PT_TO_PX for s in shapes for path in s.paths for point in path]
    return bool(ys) and baseline + min(ys) <= bottom + 2 and baseline + max(ys) >= top - 2


def _encode_tabs(tabs: list[tuple[float, bool]]) -> str:
    return ";".join(f"{position:g}:{int(dotted)}" for position, dotted in tabs)


def _decode_tabs(text: str) -> list[tuple[float, bool]]:
    tabs = []
    for part in text.split(";") if text else []:
        position, _, dotted = part.partition(":")
        try:
            tabs.append((float(position), dotted == "1"))
        except ValueError:
            return []
    return tabs


def _set_tabs(fmt: QTextBlockFormat, block: Block) -> None:
    """Form tab stops. Word measures them from the margin, Qt from the paragraph's indent.

    A form row is also spaced as on the paper (space above it, a line as tall as its
    letters need), so the lines and bars drawn behind it sit where they are printed.
    """
    if block.font_size:
        fmt.setProperty(FONT_SIZE, float(block.font_size))
        size = max(block.font_size, block.bar_size or 0.0)
        fmt.setTopMargin((block.space_before or 0.0) * PT_TO_PX)
        fmt.setBottomMargin(0)
        fmt.setLineHeight(WORD_LINE * size * PT_TO_PX,
                          QTextBlockFormat.LineHeightTypes.MinimumHeight.value)
    if block.bar_size:
        fmt.setProperty(BAR_SIZE, float(block.bar_size))
    if block.shapes:
        fmt.setProperty(SHAPES, _encode_shapes(block.shapes))
    if not block.tabs:
        return
    fmt.setProperty(TABS, _encode_tabs(block.tabs))
    shift = fmt.leftMargin()
    fmt.setTabPositions([QTextOption.Tab(position * PT_TO_PX - shift,
                                         QTextOption.TabType.LeftTab)
                         for position, _ in block.tabs if position * PT_TO_PX > shift])


def _spacing_of(fmt: QTextFormat) -> dict:
    """Spacing fields of a Block, read back from a text block (or table) format."""
    return {"space_before": fmt.doubleProperty(SPACE_BEFORE)
            if fmt.hasProperty(SPACE_BEFORE) else None,
            "line_spacing": fmt.doubleProperty(LINE_SPACING)
            if fmt.hasProperty(LINE_SPACING) else None,
            "indent": fmt.doubleProperty(INDENT), "first_indent": fmt.doubleProperty(FIRST_INDENT),
            "alignment": fmt.stringProperty(ALIGNMENT),
            "tabs": _decode_tabs(fmt.stringProperty(TABS)),
            "font_size": fmt.doubleProperty(FONT_SIZE) if fmt.hasProperty(FONT_SIZE) else None,
            "bar_size": fmt.doubleProperty(BAR_SIZE) if fmt.hasProperty(BAR_SIZE) else None,
            "shapes": _decode_shapes(fmt.stringProperty(SHAPES))}


def _column_widths(table: QTextTable) -> list[float]:
    """Measured column widths of a table, while it still has that many columns."""
    text = table.format().stringProperty(COLUMN_WIDTHS)
    try:
        widths = [float(w) for w in text.split(",")] if text else []
    except ValueError:
        return []
    return widths if len(widths) == table.columns() else []


def _cell_refs(table) -> list[list[list[str]]]:  # type: ignore[no-untyped-def]
    """The words read into each cell of a table, as stored with it (empty when not)."""
    text = table.format().stringProperty(CELL_REFS)
    if not text:
        return []
    try:
        refs = json.loads(text)
    except ValueError:
        return []
    return refs if isinstance(refs, list) else []


def _char_format(ref: str | None = None, weak: bool = False, heading: int = 0,
                 size: float | None = None, bar: bool = False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    if ref:
        fmt.setProperty(REF, ref)
    if bar:  # white on dark, as printed (a word still to check shows its yellow mark instead)
        fmt.setProperty(BAR, True)
        fmt.setFontWeight(QFont.Weight.Bold)
        if not weak:
            fmt.setBackground(QColor(BAR_INK))
            fmt.setForeground(QColor(PAPER))
    if weak:
        fmt.setProperty(WEAK, True)
        fmt.setBackground(QColor(WEAK_BG))
    if heading:
        fmt.setFontWeight(QFont.Weight.Bold)
        fmt.setFontPointSize(HEADING_SIZES.get(heading, 12.5))
    if size:
        fmt.setFontPointSize(size)
    return fmt


def _tab_format(dotted: bool, size: float | None) -> QTextCharFormat:
    """A tab; along a fill-in line it gets a dotted underline, like Word's dotted leader."""
    fmt = QTextCharFormat()
    if dotted:
        fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.DotLine)
        fmt.setUnderlineColor(QColor(MUTED))
    if size:
        fmt.setFontPointSize(size)
    return fmt


def _ref_of(fmt: QTextCharFormat) -> str | None:
    return fmt.stringProperty(REF) if fmt.hasProperty(REF) else None


class DocumentEditor(QTextEdit):
    """Shows an EditableDocument and turns the edited text back into one."""

    word_activated = Signal(str)  # ref of the word under the cursor

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("documentEditor")
        self.setAcceptRichText(False)
        self.setTabChangesFocus(False)
        self._ocr_text: dict[str, str] = {}
        self._image_root: Path | None = None
        self._page_setups: list[PageSetup | None] = []
        self._loading = False
        self._updating = False
        self._last_ref: str | None = None
        self.document().contentsChange.connect(self._on_contents_change)
        self.cursorPositionChanged.connect(self._on_cursor_moved)

    # ----------------------------------------------------------------- load
    def load(self, document: EditableDocument, ocr_text: dict[str, str],
             image_root: Path | None = None) -> None:
        """Show ``document``. ``ocr_text`` maps refs to the text the OCR engine read;
        picture paths are relative to ``image_root`` (the record folder)."""
        self._loading = True
        try:
            self._ocr_text = dict(ocr_text)
            self._image_root = image_root
            self._page_setups = list(document.page_setups)  # paper and margins: not edited
            self.clear()
            cursor = QTextCursor(self.document())
            cursor.beginEditBlock()  # laid out once, not after each word
            try:
                self._insert_blocks(cursor, document.blocks)
            finally:
                cursor.endEditBlock()  # still loading: the words keep their marks
            self.document().setModified(False)
            self.document().clearUndoRedoStacks()
            self.moveCursor(QTextCursor.MoveOperation.Start)
        finally:
            self._loading = False
        self._last_ref = None

    def _insert_blocks(self, cursor: QTextCursor, blocks: list[Block]) -> None:
        """Write the blocks of a document, in order."""
        first = True
        for block in blocks:
            if block.kind == "table" or (block.pictures and block.kind != "picture"):
                if block.kind == "table":
                    self._insert_table(cursor, block, first)
                else:
                    self._insert_side_row(cursor, block, first)
                first = True  # reuse the empty block Qt leaves after a table
                continue
            if block.kind == "page_break":
                self._insert_page_break(cursor, first)
            elif block.kind == "picture":
                self._insert_picture_line(cursor, block, first)
            else:
                self._insert_text_block(cursor, block, first)
            first = False

    def _new_block(self, cursor: QTextCursor, first: bool, fmt: QTextBlockFormat) -> None:
        if first:
            cursor.setBlockFormat(fmt)
            cursor.setBlockCharFormat(QTextCharFormat())
        else:
            cursor.insertBlock(fmt, QTextCharFormat())

    @staticmethod
    def _text_format(block: Block) -> QTextBlockFormat:
        fmt = QTextBlockFormat()
        fmt.setBottomMargin(8)
        heading = block.level if block.kind == "heading" else 0
        if heading:
            fmt.setHeadingLevel(heading)
            if heading == 1:
                fmt.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        _set_spacing(fmt, block)
        _set_tabs(fmt, block)
        return fmt

    def _insert_runs(self, cursor: QTextCursor, block: Block) -> None:
        heading = block.level if block.kind == "heading" else 0
        tab = 0  # which of the block's tab stops the next tab goes to
        for run in block.runs:
            text = run.text.replace("\r\n", "\n").replace("\n", LINE_BREAK).replace(OBJECT, "")
            for n, piece in enumerate(text.split("\t")):
                if n:
                    dotted = tab < len(block.tabs) and block.tabs[tab][1]
                    cursor.insertText("\t", _tab_format(dotted, block.font_size))
                    tab += 1
                if not piece:
                    continue
                fmt = _char_format(run.ref, run.weak, heading, block.size_of(run), run.bar)
                if run.ai_from and run.ref and not run.weak:
                    self._mark_ai_change(fmt, run.ai_from, piece)
                cursor.insertText(piece, fmt)

    def _mark_ai_change(self, fmt: QTextCharFormat, reading: str, text: str) -> None:
        """Lavender with a dotted underline; the tooltip says what the scan was read as."""
        fmt.setProperty(AI_FROM, reading)
        fmt.setProperty(AI_TEXT, text)
        fmt.setBackground(QColor(AI_MARK_BG))
        if fmt.boolProperty(BAR):  # dark letters on the mark; white again once it goes
            fmt.setForeground(QColor(INK))
        fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.DotLine)
        fmt.setUnderlineColor(QColor(AI_MARK_LINE))
        fmt.setToolTip(self.tr("Changed automatically. The scan was read as: {reading}")
                       .format(reading=reading.strip()))

    def _insert_text_block(self, cursor: QTextCursor, block: Block, first: bool) -> None:
        self._new_block(cursor, first, self._text_format(block))
        self._insert_runs(cursor, block)

    # ----------------------------------------------------------------- pictures
    def _picture_image(self, picture: Picture) -> QImage:
        path = picture.resolve(self._image_root)
        image = QImage(str(path)) if path is not None else QImage()
        if image.isNull():  # file missing: a grey box keeps the layout readable
            image = QImage(max(1, picture.width // 4), max(1, picture.height // 4),
                           QImage.Format.Format_RGB32)
            image.fill(QColor(RULE))
        return image

    def _image_format(self, picture: Picture, max_px: int) -> QTextImageFormat:
        """Inline image for a picture, sized as printed (capped at ``max_px`` wide)."""
        self.document().addResource(QTextDocument.ResourceType.ImageResource,
                                    QUrl(picture.path), self._picture_image(picture))
        width = picture.width / max(1, picture.dpi) * SCREEN_DPI
        height = picture.height / max(1, picture.dpi) * SCREEN_DPI
        if width > max_px:
            width, height = max_px, height * max_px / width
        fmt = QTextImageFormat()
        fmt.setName(picture.path)
        fmt.setWidth(width)
        fmt.setHeight(height)
        fmt.setProperty(PICTURE_ALIGN, picture.align)
        fmt.setProperty(PICTURE_WIDTH, picture.width)
        fmt.setProperty(PICTURE_HEIGHT, picture.height)
        fmt.setProperty(PICTURE_DPI, picture.dpi)
        fmt.setToolTip(self.tr("Picture copied from the scan. Right-click it to remove it "
                               "from the Word file."))
        return fmt

    @staticmethod
    def _picture_of(fmt: QTextImageFormat) -> Picture:
        return Picture(path=fmt.name(), width=fmt.intProperty(PICTURE_WIDTH),
                       height=fmt.intProperty(PICTURE_HEIGHT),
                       dpi=fmt.intProperty(PICTURE_DPI) or 300,
                       align=fmt.stringProperty(PICTURE_ALIGN) or "center")

    def _insert_images(self, cursor: QTextCursor, pictures: list[Picture], max_px: int) -> None:
        for n, picture in enumerate(pictures):
            if n:
                cursor.insertText("   ", QTextCharFormat())
            cursor.insertImage(self._image_format(picture, max_px))

    def _insert_picture_line(self, cursor: QTextCursor, block: Block, first: bool) -> None:
        fmt = QTextBlockFormat()
        fmt.setBottomMargin(8)
        _set_spacing(fmt, block)
        single = block.pictures[0].align if len(block.pictures) == 1 else "center"
        fmt.setAlignment(ALIGN.get(single, Qt.AlignmentFlag.AlignHCenter))
        self._new_block(cursor, first, fmt)
        self._insert_images(cursor, block.pictures, LINE_PICTURE_PX)

    def _insert_side_row(self, cursor: QTextCursor, block: Block, first: bool) -> None:
        """Letterhead row: a borderless table with the pictures beside the text."""
        if not first:
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
        left = [p for p in block.pictures if p.align == "left"]
        right = [p for p in block.pictures if p.align != "left"]
        widest = max(min(SIDE_PICTURE_PX, p.width / max(1, p.dpi) * SCREEN_DPI)
                     for p in block.pictures)
        side = round(widest) + 12
        table_fmt = QTextTableFormat()
        table_fmt.setBorder(0)
        table_fmt.setBorderStyle(QTextTableFormat.BorderStyle.BorderStyle_None)
        table_fmt.setCellPadding(2)
        table_fmt.setCellSpacing(0)
        table_fmt.setBottomMargin(8)
        table_fmt.setWidth(QTextLength(QTextLength.Type.PercentageLength, 98))
        table_fmt.setColumnWidthConstraints([
            QTextLength(QTextLength.Type.FixedLength, side),
            QTextLength(QTextLength.Type.VariableLength, 0),
            QTextLength(QTextLength.Type.FixedLength, side)])
        table_fmt.setProperty(SIDE_ROW, True)
        table = cursor.insertTable(1, 3, table_fmt)
        for column, pictures, align in ((0, left, Qt.AlignmentFlag.AlignLeft),
                                        (2, right, Qt.AlignmentFlag.AlignRight)):
            cell_cursor = table.cellAt(0, column).firstCursorPosition()
            fmt = QTextBlockFormat()
            fmt.setAlignment(align)
            cell_cursor.setBlockFormat(fmt)
            self._insert_images(cell_cursor, pictures, SIDE_PICTURE_PX)
        middle = table.cellAt(0, 1)
        cell_fmt = middle.format()
        cell_fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignMiddle)
        middle.setFormat(cell_fmt)
        text_cursor = middle.firstCursorPosition()
        fmt = self._text_format(block)
        fmt.setBottomMargin(0)
        if block.centred:
            fmt.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        text_cursor.setBlockFormat(fmt)
        self._insert_runs(text_cursor, block)
        cursor.movePosition(QTextCursor.MoveOperation.End)

    def picture_at(self, position: int) -> int | None:
        """Position of the picture at or just before ``position``, if there is one."""
        doc = self.document()
        for candidate in (position, position - 1):
            if 0 <= candidate < doc.characterCount() and doc.characterAt(candidate) == OBJECT:
                cursor = QTextCursor(doc)
                cursor.setPosition(candidate)
                cursor.setPosition(candidate + 1, QTextCursor.MoveMode.KeepAnchor)
                if cursor.charFormat().isImageFormat():
                    return candidate
        return None

    def remove_picture(self, position: int) -> bool:
        """Remove the picture at ``position`` (undoable). False if there is none."""
        if self.picture_at(position) != position:
            return False
        cursor = QTextCursor(self.document())
        cursor.setPosition(position)
        cursor.setPosition(position + 1, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        return True

    def picture_count(self) -> int:
        """Pictures currently in the text."""
        return len(self.to_document().pictures())

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """Standard menu, plus "Remove picture" when the click is on a picture."""
        menu = self.createStandardContextMenu(event.pos())
        position = self.picture_at(self.cursorForPosition(event.pos()).position())
        if position is not None:
            menu.addSeparator()
            menu.addAction(self.tr("Remove picture"), lambda: self.remove_picture(position))
        menu.exec(event.globalPos())
        menu.deleteLater()

    def _insert_page_break(self, cursor: QTextCursor, first: bool) -> None:
        fmt = QTextBlockFormat()
        fmt.setProperty(PAGE_BREAK, True)
        fmt.setProperty(QTextFormat.Property.BlockTrailingHorizontalRulerWidth,
                        QTextLength(QTextLength.Type.PercentageLength, 100))
        fmt.setTopMargin(6)
        fmt.setBottomMargin(10)
        self._new_block(cursor, first, fmt)

    def _insert_table(self, cursor: QTextCursor, block: Block, first: bool) -> None:
        rows = [r for r in block.rows] or [[""]]
        cols = max(1, *(len(r) for r in rows))
        if not first:
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
        table_fmt = QTextTableFormat()
        table_fmt.setBorder(1)
        table_fmt.setCellPadding(4)
        table_fmt.setCellSpacing(0)
        table_fmt.setBorderStyle(QTextTableFormat.BorderStyle.BorderStyle_Solid)
        table_fmt.setWidth(QTextLength(QTextLength.Type.PercentageLength, 98))
        if block.space_before is not None:
            table_fmt.setProperty(SPACE_BEFORE, float(block.space_before))
        if len(block.column_widths) == cols:
            table_fmt.setProperty(COLUMN_WIDTHS, ",".join(f"{w:g}" for w in block.column_widths))
        if block.cell_refs:
            table_fmt.setProperty(CELL_REFS, json.dumps(block.cell_refs))
        table = cursor.insertTable(len(rows), cols, table_fmt)
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                cell_cursor = table.cellAt(r, c).firstCursorPosition()
                cell_cursor.insertText(text.replace("\n", LINE_BREAK), QTextCharFormat())
        cursor.movePosition(QTextCursor.MoveOperation.End)

    # ----------------------------------------------------------------- read back
    def to_document(self) -> EditableDocument:
        """The edited text as an EditableDocument."""
        doc = EditableDocument(page_setups=list(self._page_setups))
        page = 0
        drawn = ""  # shapes of the row before: a row split in two keeps them on its first part
        block = self.document().begin()
        while block.isValid():
            table = QTextCursor(block).currentTable()
            if table is not None:
                if table.format().boolProperty(SIDE_ROW):
                    doc.blocks += self._side_row_blocks(table, page)
                else:
                    doc.blocks.append(Block(
                        kind="table", rows=self._table_rows(table), page=page,
                        space_before=_spacing_of(table.format())["space_before"],
                        column_widths=_column_widths(table),
                        cell_refs=_cell_refs(table)))
                block = table.lastCursorPosition().block().next()
                continue
            fmt = block.blockFormat()
            if fmt.boolProperty(PAGE_BREAK):
                page += 1
                doc.blocks.append(Block(kind="page_break", page=page))
            runs, pictures = self._block_content(block)
            spacing = _spacing_of(fmt)
            shapes = fmt.stringProperty(SHAPES)
            if shapes and shapes == drawn:
                spacing["shapes"] = []
            drawn = shapes
            if pictures:
                doc.blocks.append(Block(kind="picture", pictures=pictures, page=page,
                                        **spacing))
                if spacing["space_before"] is not None:
                    spacing["space_before"] = 0.0  # text typed after the pictures
            text = "".join(r.text for r in runs)
            if text.strip() or (spacing["tabs"] and "\t" in text):  # a blank answer line stays
                level = fmt.headingLevel()
                doc.blocks.append(Block(kind="heading" if level else "paragraph", runs=runs,
                                        level=level, page=page, **spacing))
            block = block.next()
        return doc

    def _cell_content(self, cell: QTextTableCell
                      ) -> tuple[list[Run], list[Picture], int, dict]:
        """Runs (blocks joined by line breaks), pictures, heading level and spacing of a
        table cell."""
        runs: list[Run] = []
        pictures: list[Picture] = []
        block = cell.firstCursorPosition().block()
        last = cell.lastCursorPosition().block().blockNumber()
        level = block.blockFormat().headingLevel()
        spacing = _spacing_of(block.blockFormat())
        while block.isValid() and block.blockNumber() <= last:
            block_runs, block_pictures = self._block_content(block)
            if runs and block_runs:
                runs.append(Run("\n"))
            runs += block_runs
            pictures += block_pictures
            block = block.next()
        return runs, pictures, level, spacing

    def _side_row_blocks(self, table: QTextTable, page: int) -> list[Block]:
        """A letterhead row back as a text block with side pictures (or a picture line)."""
        _, left, _, _ = self._cell_content(table.cellAt(0, 0))
        runs, middle, level, spacing = self._cell_content(table.cellAt(0, 1))
        _, right, _, _ = self._cell_content(table.cellAt(0, 2))
        pictures = [dataclasses.replace(p, align="left") for p in left] + \
            [dataclasses.replace(p, align="right") for p in middle + right]
        if "".join(r.text for r in runs).strip():
            return [Block(kind="heading" if level else "paragraph", runs=runs, level=level,
                          page=page, pictures=pictures, **spacing)]
        if not pictures:
            return []
        return [Block(kind="picture", pictures=pictures, page=page,
                      space_before=spacing["space_before"])]

    def _block_content(self, block: QTextBlock) -> tuple[list[Run], list[Picture]]:
        """Text runs and pictures of one text block."""
        runs: list[Run] = []
        pictures: list[Picture] = []
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            it += 1
            if not fragment.isValid():
                continue
            fmt = fragment.charFormat()
            if fmt.isImageFormat():
                picture = self._picture_of(fmt.toImageFormat())
                pictures += [picture] * fragment.text().count(OBJECT)
                continue
            text = fragment.text().replace(LINE_BREAK, "\n").replace(OBJECT, "")
            if not text:
                continue
            ref = _ref_of(fmt)
            weak = fmt.boolProperty(WEAK) and ref is not None \
                and text == self._ocr_text.get(ref)
            ai_from = fmt.stringProperty(AI_FROM) if fmt.hasProperty(AI_FROM) and ref \
                and fragment.text() == fmt.stringProperty(AI_TEXT) else None
            bar = fmt.boolProperty(BAR)
            if runs and runs[-1].ref == ref and runs[-1].weak == weak and ref is None \
                    and runs[-1].bar == bar:
                runs[-1].text += text
            else:
                runs.append(Run(text, ref, weak, ai_from=ai_from or None, bar=bar))
        return runs, pictures

    @staticmethod
    def _table_rows(table) -> list[list[str]]:
        rows = []
        for r in range(table.rows()):
            row = []
            for c in range(table.columns()):
                cell = table.cellAt(r, c)
                cursor = cell.firstCursorPosition()
                cursor.setPosition(cell.lastCursorPosition().position(),
                                   QTextCursor.MoveMode.KeepAnchor)
                row.append(cursor.selectedText().replace(" ", " ")
                           .replace(LINE_BREAK, " ").strip())
            rows.append(row)
        return rows

    # ----------------------------------------------------------------- weak words
    def _fragments(self, start: int = 0, end: int | None = None):
        """Yield every text fragment, in order; with ``start`` and ``end`` only those of the
        paragraphs between the two positions (typing looks at its own paragraph only)."""
        block = self.document().findBlock(start) if start else self.document().begin()
        while block.isValid() and (end is None or block.position() <= end):
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                if fragment.isValid():
                    yield fragment
                it += 1
            block = block.next()

    def marks(self) -> tuple[list[tuple[str, str]], int]:
        """The words still to check (reference and text) and how many words automatic
        correction changed, in one walk: called after every pause in typing."""
        weak: list[tuple[str, str]] = []
        changed = 0
        block = self.document().begin()
        while block.isValid():
            text = None
            for r in block.textFormats():
                fmt = r.format
                if fmt.hasProperty(AI_FROM):
                    changed += 1
                if fmt.boolProperty(WEAK) and (ref := _ref_of(fmt)):
                    if text is None:  # Qt counts in UTF-16 units: an emoji is two
                        text = block.text().encode("utf-16-le")
                    weak.append((ref, text[2 * r.start:2 * (r.start + r.length)].decode(
                        "utf-16-le", "replace")))
            block = block.next()
        return weak, changed

    def weak_refs(self) -> set[str]:
        """OCR references of words still marked for checking."""
        return {ref for f in self._fragments()
                if f.charFormat().boolProperty(WEAK) and (ref := _ref_of(f.charFormat()))}

    def weak_words(self) -> list[tuple[str, str]]:
        """Reference and text of every word still marked for checking, in reading order."""
        return [(ref, f.text()) for f in self._fragments()
                if f.charFormat().boolProperty(WEAK) and (ref := _ref_of(f.charFormat()))]

    def weak_count(self) -> int:
        """Words still marked for checking."""
        return sum(1 for f in self._fragments() if f.charFormat().boolProperty(WEAK))

    def ai_count(self) -> int:
        """Words automatic correction changed that nobody has edited since."""
        return sum(1 for f in self._fragments() if f.charFormat().hasProperty(AI_FROM))

    def next_ai(self, backward: bool = False) -> bool:
        """Select the next (or previous) word automatic correction changed, wrapping around."""
        changed = [(f.position(), f.length()) for f in self._fragments()
                   if f.charFormat().hasProperty(AI_FROM)]
        if not changed:
            return False
        cursor = self.textCursor()
        if backward:
            here = cursor.selectionStart()
            start, length = next(((s, n) for s, n in reversed(changed) if s < here), changed[-1])
        else:
            here = cursor.selectionEnd()
            start, length = next(((s, n) for s, n in changed if s >= here), changed[0])
        self._select(start, length)
        return True

    def _set_checked(self, start: int, length: int) -> None:
        """Take the to-check and changed-automatically marks off a word."""
        cursor = QTextCursor(self.document())
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        fmt = cursor.charFormat()
        fmt.setProperty(WEAK, False)
        fmt.clearBackground()
        if fmt.boolProperty(BAR):  # back to white on the dark bar
            fmt.setBackground(QColor(BAR_INK))
            fmt.setForeground(QColor(PAPER))
        if fmt.hasProperty(AI_FROM):
            fmt.clearProperty(AI_FROM)
            fmt.clearProperty(AI_TEXT)
            fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.NoUnderline)
            fmt.clearProperty(QTextFormat.Property.TextToolTip)
        self._updating = True
        try:
            cursor.setCharFormat(fmt)
        finally:
            self._updating = False

    def _on_contents_change(self, position: int, _removed: int, added: int) -> None:
        """Drop the highlight from weak words the user has corrected, and the automatic
        change mark from words the user has changed (typing or deleting). Not while undoing:
        a change made then would throw away everything that can still be redone."""
        if self._loading or self._updating or self.document().isRedoAvailable():
            return
        end = position + added
        changed = []
        for f in self._fragments(max(0, position - 1), end):
            if f.position() > end or f.position() + f.length() < position:
                continue
            fmt = f.charFormat()
            corrected = added and fmt.boolProperty(WEAK) \
                and f.text() != self._ocr_text.get(_ref_of(fmt) or "")
            edited = fmt.hasProperty(AI_FROM) and f.text() != fmt.stringProperty(AI_TEXT)
            if corrected or edited:
                changed.append((f.position(), f.length()))
        for start, length in changed:
            self._set_checked(start, length)

    def mark_checked(self) -> int:
        """Mark the weak word(s) under the cursor or selection as checked. Returns how many."""
        cursor = self.textCursor()
        lo, hi = cursor.selectionStart(), cursor.selectionEnd()
        targets = [(f.position(), f.length()) for f in self._fragments(lo, hi)
                   if f.charFormat().boolProperty(WEAK)
                   and f.position() <= hi and f.position() + f.length() >= lo]
        if not cursor.hasSelection():
            targets = [t for t in targets if t[0] <= lo <= t[0] + t[1]][:1]
        for start, length in targets:
            self._set_checked(start, length)
        if targets:
            self.document().setModified(True)
        return len(targets)

    def next_weak(self) -> bool:
        """Select the next weak word after the cursor (wrapping around)."""
        here = self.textCursor().selectionEnd()
        weak = next(((f.position(), f.length()) for start in (here, 0)
                     for f in self._fragments(start)
                     if f.position() >= start and f.charFormat().boolProperty(WEAK)), None)
        if weak is None:
            return False
        self._select(*weak)
        return True

    def select_page(self, page: int) -> bool:
        """Go to the first word to check of a page (from 0), or to its first word. The
        keyboard stays where it is."""
        first: tuple[int, int, str] | None = None
        for f in self._fragments():
            ref = _ref_of(f.charFormat())
            if ref is None or not ref.startswith(f"{page}:"):
                continue
            weak = f.charFormat().boolProperty(WEAK)
            if weak or first is None:
                first = (f.position(), f.length(), ref)
            if weak:
                break
        if first is None:
            return False
        self._last_ref = first[2]
        self._select(first[0], first[1], focus=False)
        return True

    def select_ref(self, ref: str) -> bool:
        """Select the word whose OCR reference is ``ref``."""
        for fragment in self._fragments():
            if _ref_of(fragment.charFormat()) == ref:
                self._last_ref = ref
                self._select(fragment.position(), fragment.length())
                return True
        return False

    def _select(self, start: int, length: int, focus: bool = True) -> None:
        cursor = QTextCursor(self.document())
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()
        if focus:
            self.setFocus()

    def ref_at_cursor(self) -> str | None:
        """OCR reference of the word at the cursor (checks both sides)."""
        cursor = self.textCursor()
        ref = _ref_of(cursor.charFormat())
        if ref is None and not cursor.atBlockEnd():
            after = QTextCursor(cursor)
            after.clearSelection()
            after.movePosition(QTextCursor.MoveOperation.NextCharacter)
            ref = _ref_of(after.charFormat())
        return ref

    def word_at_cursor(self) -> tuple[str, str, bool] | None:
        """Reference, text and "still to check" of the word at the cursor."""
        ref = self.ref_at_cursor()
        if ref is None:
            return None
        here = self.textCursor()
        for f in self._fragments(here.selectionStart(), here.selectionEnd()):
            if _ref_of(f.charFormat()) == ref and f.position() <= here.selectionEnd() \
                    and f.position() + f.length() >= here.selectionStart():
                return ref, f.text(), f.charFormat().boolProperty(WEAK)
        return None

    def _on_cursor_moved(self) -> None:
        if self._loading:
            return
        ref = self.ref_at_cursor()
        if ref and ref != self._last_ref:
            self._last_ref = ref
            self.word_activated.emit(ref)

    # ----------------------------------------------------------------- typing
    def paintEvent(self, event: QPaintEvent) -> None:
        """Draw the form's lines and bars first, behind the text, from each row's baseline."""
        painter = QPainter(self.viewport())
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.translate(-self.horizontalScrollBar().value(),
                              -self.verticalScrollBar().value())
            left = self.document().documentMargin()
            top = self.verticalScrollBar().value() + event.rect().top()
            bottom = self.verticalScrollBar().value() + event.rect().bottom()
            drawn = ""
            block = self.document().begin()
            while block.isValid():
                text = block.blockFormat().stringProperty(SHAPES)
                layout = block.layout()
                if text and text != drawn and layout is not None and layout.lineCount():
                    line = layout.lineAt(0)
                    baseline = layout.position().y() + line.y() + line.ascent()
                    shapes = _painted_shapes(text)
                    if not _seen(shapes, baseline, top, bottom):
                        shapes = ()
                    for shape in shapes:
                        path = QPainterPath()
                        path.setFillRule(Qt.FillRule.OddEvenFill)
                        for points in shape.paths:
                            path.moveTo(left + points[0][0] * PT_TO_PX,
                                        baseline + points[0][1] * PT_TO_PX)
                            for x, y in points[1:]:
                                path.lineTo(left + x * PT_TO_PX, baseline + y * PT_TO_PX)
                            path.closeSubpath()
                        painter.fillPath(path, QColor("#" + shape.fill))
                drawn = text
                block = block.next()
        finally:
            painter.end()
        super().paintEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Enter after a heading or page break starts a plain paragraph."""
        super().keyPressEvent(event)
        if event.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter) or \
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            return
        cursor = self.textCursor()
        fmt = cursor.blockFormat()
        if cursor.block().text() == "" and (fmt.headingLevel() or fmt.boolProperty(PAGE_BREAK)):
            plain = QTextBlockFormat()
            plain.setBottomMargin(8)
            cursor.setBlockFormat(plain)
            cursor.setBlockCharFormat(QTextCharFormat())
            self.setCurrentCharFormat(QTextCharFormat())

    def is_dirty(self) -> bool:
        """True when there are unsaved changes."""
        return self.document().isModified()

    def set_clean(self) -> None:
        """Mark the current text as saved."""
        self.document().setModified(False)
