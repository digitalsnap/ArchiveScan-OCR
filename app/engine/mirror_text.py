"""Which reviewed text goes where on the page, for the mirror copy.

The mirror copy draws the reviewed text over the page picture, word by word where each word
was read. A reviewer's edits are matched back to the words read:

* paragraph, heading and form-row words through their run's ``ref`` ("page:index");
* table cells through ``Block.cell_refs``, and inside a cell by lining up the words
  (``difflib``): a changed stretch is drawn over the words it replaces;
* records without ``cell_refs`` (read before 0.8.0): the table's words are lined up with
  the page's words that no paragraph took, in reading order.

A word the reviewer deleted is not drawn and its print stays in the picture, so deleting
junk read from a logo keeps the logo whole. A word typed after another joins that word; a
paragraph typed where nothing was read is drawn on a line of its own under the line of the
word before it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from app.engine.document import EditableDocument, Run
from app.engine.ocr.base import OcrWord


@dataclass
class Placed:
    """A word read on the page and the reviewed text drawn over it."""

    text: str                  # "" with ``absorbed``: drawn as part of the word before it
    weak: bool = False         # still to check: highlighted until the record is approved
    ai_from: str | None = None  # changed by automatic correction from this reading
    glue: bool = False         # no space between it and the word before it
    absorbed: bool = False     # one of several words read where the reviewer wrote fewer


@dataclass
class PageText:
    """The reviewed text of one page, by the index of the word read under it."""

    words: dict[int, Placed] = field(default_factory=dict)
    typed: list[tuple[int | None, str]] = field(default_factory=list)  # (under word, text)


def _ref(ref: str | None) -> tuple[int, int] | None:
    if not ref:
        return None
    page, _, index = ref.partition(":")
    try:
        return int(page), int(index)
    except ValueError:
        return None


def _tokens(text: str) -> list[str]:
    return text.split()


def _align(indices: Sequence[int], read: Sequence[str], tokens: Sequence[str],
           out: dict[int, Placed]) -> int | None:
    """Line up reviewed ``tokens`` with the words read (``indices``, their ``read`` text).

    Returns the index of the last word drawn (where typed text goes)."""
    last: int | None = None
    matcher = SequenceMatcher(None, list(read), list(tokens), autojunk=False)
    for op, a0, a1, b0, b1 in matcher.get_opcodes():
        if op == "equal":
            for i, j in zip(range(a0, a1), range(b0, b1), strict=True):
                out[indices[i]] = Placed(tokens[j])
                last = indices[i]
        elif op == "replace":
            # the stretch is drawn over all the words it replaces
            out[indices[a0]] = Placed(" ".join(tokens[b0:b1]))
            for i in range(a0 + 1, a1):
                out[indices[i]] = Placed("", absorbed=True)
            last = indices[a1 - 1]
        elif op == "insert":
            text = " ".join(tokens[b0:b1])
            if last is not None:
                out[last].text = f"{out[last].text} {text}".strip()
            elif indices:
                first = out.setdefault(indices[0], Placed(read[0]))
                first.text = f"{text} {first.text}".strip()
        # "delete": not drawn; the print stays in the picture
    return last


def _run_words(runs: Sequence[Run], page_words: Mapping[int, Sequence[OcrWord]],
               pages: dict[int, PageText], last: dict[int, int | None],
               block_page: int) -> None:
    """Paragraph, heading and form-row runs: words through their refs."""
    previous: tuple[int, int] | None = None
    gap = True       # a separator (space, tab, line break) since the last word
    pending = ""     # typed before the block's first word
    found = False
    for run in runs:
        where = _ref(run.ref)
        if where is not None and where[1] < len(page_words.get(where[0], ())):
            page, index = where
            text = " ".join(_tokens(run.text))
            placed = pages.setdefault(page, PageText()).words
            if where == previous and index in placed:
                placed[index].text += text  # the same word split by a change of marks
                placed[index].weak = placed[index].weak and run.weak
            else:
                placed[index] = Placed(f"{pending} {text}".strip() if pending else text,
                                       weak=run.weak, ai_from=run.ai_from,
                                       glue=not gap and previous is not None)
                pending = ""
            previous, gap, found = where, False, True
            last[page] = index
            continue
        if run.text and not run.text.strip():
            gap = True
            continue
        typed = " ".join(_tokens(run.text))
        if not typed:
            continue
        if previous is not None:
            word = pages[previous[0]].words[previous[1]]
            word.text = f"{word.text}{'' if not gap and not run.text[:1].isspace() else ' '}" \
                f"{typed}"
            gap = run.text[-1:].isspace()
        else:
            pending = f"{pending} {typed}".strip()
    if pending and not found:  # a paragraph typed where nothing was read
        pages.setdefault(block_page, PageText()).typed.append(
            (last.get(block_page), pending))


def _table_words(rows: Sequence[Sequence[str]], cell_refs: Sequence[Sequence[Sequence[str]]],
                 page_words: Mapping[int, Sequence[OcrWord]], pages: dict[int, PageText],
                 last: dict[int, int | None], block_page: int,
                 spare: dict[int, list[int]]) -> None:
    """Table cells: by the words stored with each cell, or (older records) by lining up."""
    if not cell_refs:
        indices = spare.get(block_page, [])
        words = page_words.get(block_page, ())
        tokens = [t for row in rows for cell in row for t in _tokens(cell)]
        placed = pages.setdefault(block_page, PageText()).words
        end = _align(indices, [words[i].text for i in indices], tokens, placed)
        used = {i for i in indices if i in placed}
        spare[block_page] = [i for i in indices if i not in used]
        if end is not None:
            last[block_page] = end
        return
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            refs = cell_refs[r][c] if r < len(cell_refs) and c < len(cell_refs[r]) else []
            where = [w for w in (_ref(ref) for ref in refs) if w is not None
                     and w[1] < len(page_words.get(w[0], ()))]
            tokens = _tokens(cell)
            if not where:
                if tokens:
                    pages.setdefault(block_page, PageText()).typed.append(
                        (last.get(block_page), " ".join(tokens)))
                continue
            page = where[0][0]
            indices = [i for p, i in where if p == page]
            placed = pages.setdefault(page, PageText()).words
            end = _align(indices, [page_words[page][i].text for i in indices], tokens, placed)
            if end is not None:
                last[page] = end


def reviewed_text(document: EditableDocument,
                  page_words: Mapping[int, Sequence[OcrWord]]) -> dict[int, PageText]:
    """For each page index, the reviewed text over each word read (see the module notes)."""
    pages: dict[int, PageText] = {}
    last: dict[int, int | None] = {}
    referenced = {w for block in document.blocks for run in block.runs
                  if (w := _ref(run.ref)) is not None}
    referenced |= {w for block in document.blocks for row in block.cell_refs for cell in row
                   for ref in cell if (w := _ref(ref)) is not None}
    spare = {page: [i for i in _reading_order(words) if (page, i) not in referenced]
             for page, words in page_words.items()}
    for block in document.blocks:
        if block.kind == "table":
            _table_words(block.rows, block.cell_refs, page_words, pages, last, block.page,
                         spare)
        elif block.runs:
            _run_words(block.runs, page_words, pages, last, block.page)
    return pages


def _reading_order(words: Sequence[OcrWord]) -> list[int]:
    """Word indices top to bottom, left to right along each line."""
    return sorted(range(len(words)), key=lambda i: (words[i].block, words[i].par,
                                                     words[i].line, words[i].left))
