"""Rich-text editor for the OCR result.

Each word keeps its OCR reference (``"page:index"``) and weak flag as custom character
properties, so a click in the text can highlight the word on the scan and the edited text can
be turned back into an :class:`EditableDocument`. A weak word stops being weak as soon as its
text is changed or the user marks it as checked.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QTextBlock,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QTextLength,
    QTextTableFormat,
)
from PySide6.QtWidgets import QTextEdit, QWidget

from app.engine.document import Block, EditableDocument, Run
from app.ui.theme import WEAK_BG

_USER = QTextFormat.Property.UserProperty.value
REF = _USER + 1
WEAK = _USER + 2
PAGE_BREAK = _USER + 3
LINE_BREAK = " "  # soft line break inside a paragraph (Shift+Enter)
HEADING_SIZES = {1: 16.0, 2: 13.5, 3: 12.5}


def _char_format(ref: str | None = None, weak: bool = False, heading: int = 0) -> QTextCharFormat:
    fmt = QTextCharFormat()
    if ref:
        fmt.setProperty(REF, ref)
    if weak:
        fmt.setProperty(WEAK, True)
        fmt.setBackground(QColor(WEAK_BG))
    if heading:
        fmt.setFontWeight(QFont.Weight.Bold)
        fmt.setFontPointSize(HEADING_SIZES.get(heading, 12.5))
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
        self._loading = False
        self._updating = False
        self._last_ref: str | None = None
        self.document().contentsChange.connect(self._on_contents_change)
        self.cursorPositionChanged.connect(self._on_cursor_moved)

    # ----------------------------------------------------------------- load
    def load(self, document: EditableDocument, ocr_text: dict[str, str]) -> None:
        """Show ``document``. ``ocr_text`` maps refs to the text the OCR engine read."""
        self._loading = True
        try:
            self._ocr_text = dict(ocr_text)
            self.clear()
            cursor = QTextCursor(self.document())
            first = True
            for block in document.blocks:
                if block.kind == "table":
                    self._insert_table(cursor, block, first)
                    first = True  # reuse the empty block Qt leaves after a table
                    continue
                if block.kind == "page_break":
                    self._insert_page_break(cursor, first)
                else:
                    self._insert_text_block(cursor, block, first)
                first = False
            self.document().setModified(False)
            self.document().clearUndoRedoStacks()
            self.moveCursor(QTextCursor.MoveOperation.Start)
        finally:
            self._loading = False
        self._last_ref = None

    def _new_block(self, cursor: QTextCursor, first: bool, fmt: QTextBlockFormat) -> None:
        if first:
            cursor.setBlockFormat(fmt)
            cursor.setBlockCharFormat(QTextCharFormat())
        else:
            cursor.insertBlock(fmt, QTextCharFormat())

    def _insert_text_block(self, cursor: QTextCursor, block: Block, first: bool) -> None:
        fmt = QTextBlockFormat()
        fmt.setBottomMargin(8)
        heading = block.level if block.kind == "heading" else 0
        if heading:
            fmt.setHeadingLevel(heading)
            if heading == 1:
                fmt.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._new_block(cursor, first, fmt)
        for run in block.runs:
            text = run.text.replace("\r\n", "\n").replace("\n", LINE_BREAK)
            if text:
                cursor.insertText(text, _char_format(run.ref, run.weak, heading))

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
        table = cursor.insertTable(len(rows), cols, table_fmt)
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                cell_cursor = table.cellAt(r, c).firstCursorPosition()
                cell_cursor.insertText(text.replace("\n", LINE_BREAK), QTextCharFormat())
        cursor.movePosition(QTextCursor.MoveOperation.End)

    # ----------------------------------------------------------------- read back
    def to_document(self) -> EditableDocument:
        """The edited text as an EditableDocument."""
        doc = EditableDocument()
        page = 0
        block = self.document().begin()
        while block.isValid():
            table = QTextCursor(block).currentTable()
            if table is not None:
                doc.blocks.append(Block(kind="table", rows=self._table_rows(table), page=page))
                block = table.lastCursorPosition().block().next()
                continue
            fmt = block.blockFormat()
            if fmt.boolProperty(PAGE_BREAK):
                page += 1
                doc.blocks.append(Block(kind="page_break", page=page))
            runs = self._block_runs(block)
            if "".join(r.text for r in runs).strip():
                level = fmt.headingLevel()
                doc.blocks.append(Block(kind="heading" if level else "paragraph", runs=runs,
                                        level=level, page=page))
            block = block.next()
        return doc

    def _block_runs(self, block: QTextBlock) -> list[Run]:
        runs: list[Run] = []
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            if fragment.isValid():
                fmt = fragment.charFormat()
                text = fragment.text().replace(LINE_BREAK, "\n")
                ref = _ref_of(fmt)
                weak = fmt.boolProperty(WEAK) and ref is not None \
                    and text == self._ocr_text.get(ref)
                if runs and runs[-1].ref == ref and runs[-1].weak == weak and ref is None:
                    runs[-1].text += text
                else:
                    runs.append(Run(text, ref, weak))
            it += 1
        return runs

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
    def _fragments(self):
        """Yield every text fragment outside tables, in order."""
        block = self.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                if fragment.isValid():
                    yield fragment
                it += 1
            block = block.next()

    def weak_refs(self) -> set[str]:
        """OCR references of words still marked for checking."""
        return {ref for f in self._fragments()
                if f.charFormat().boolProperty(WEAK) and (ref := _ref_of(f.charFormat()))}

    def weak_count(self) -> int:
        """Words still marked for checking."""
        return sum(1 for f in self._fragments() if f.charFormat().boolProperty(WEAK))

    def _set_checked(self, start: int, length: int) -> None:
        cursor = QTextCursor(self.document())
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        fmt = cursor.charFormat()
        fmt.setProperty(WEAK, False)
        fmt.clearBackground()
        self._updating = True
        try:
            cursor.setCharFormat(fmt)
        finally:
            self._updating = False

    def _on_contents_change(self, position: int, _removed: int, added: int) -> None:
        """Drop the highlight from weak words the user has corrected."""
        if self._loading or self._updating or added == 0:
            return
        end = position + added
        changed = [(f.position(), f.length()) for f in self._fragments()
                   if f.position() <= end and f.position() + f.length() >= position
                   and f.charFormat().boolProperty(WEAK)
                   and f.text() != self._ocr_text.get(_ref_of(f.charFormat()) or "")]
        for start, length in changed:
            self._set_checked(start, length)

    def mark_checked(self) -> int:
        """Mark the weak word(s) under the cursor or selection as checked. Returns how many."""
        cursor = self.textCursor()
        lo, hi = cursor.selectionStart(), cursor.selectionEnd()
        targets = [(f.position(), f.length()) for f in self._fragments()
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
        weak = [(f.position(), f.length()) for f in self._fragments()
                if f.charFormat().boolProperty(WEAK)]
        if not weak:
            return False
        start, length = next(((s, n) for s, n in weak if s >= here), weak[0])
        self._select(start, length)
        return True

    def select_ref(self, ref: str) -> bool:
        """Select the word whose OCR reference is ``ref``."""
        for fragment in self._fragments():
            if _ref_of(fragment.charFormat()) == ref:
                self._last_ref = ref
                self._select(fragment.position(), fragment.length())
                return True
        return False

    def _select(self, start: int, length: int) -> None:
        cursor = QTextCursor(self.document())
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()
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

    def _on_cursor_moved(self) -> None:
        if self._loading:
            return
        ref = self.ref_at_cursor()
        if ref and ref != self._last_ref:
            self._last_ref = ref
            self.word_activated.emit(ref)

    # ----------------------------------------------------------------- typing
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
