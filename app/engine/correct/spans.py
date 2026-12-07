"""Find the unsure words of a document with their surroundings, and apply fixes back."""

from __future__ import annotations

from dataclasses import dataclass

from app.engine.correct.lexicon import word_core
from app.engine.correct.spelling import split_token
from app.engine.document import EditableDocument

CONTEXT_WORDS = 15  # words on each side shown to the language model


@dataclass
class Target:
    """One unsure (weak) word run, or one that may have been cut off at the photo's edge."""

    block: int
    run: int
    text: str     # the run as read, e.g. "Departrnent,"
    lead: str     # punctuation before the word
    core: str     # the word itself
    tail: str     # punctuation after the word
    before: str   # the word in front (for capital letters at a sentence start)
    context: str  # nearby text with the word marked [[like this]]
    cut: str = ""  # "start"/"end": the side that ran off the photo, letters may be missing

    @property
    def key(self) -> tuple[int, int]:
        """(block index, run index)."""
        return self.block, self.run


def _words(document: EditableDocument) -> list[tuple[int, int, str]]:
    """Every word of the text in order: (block index, run index or -1, word)."""
    found = []
    for b, block in enumerate(document.blocks):
        for r, run in enumerate(block.runs):
            tokens = run.text.split()
            if len(tokens) == 1 and run.ref is not None:
                found.append((b, r, tokens[0]))
            else:
                found += [(b, -1, token) for token in tokens]
    return found


def reading_words(document: EditableDocument) -> list[tuple[int, int, str]]:
    """Every word of the text in reading order: (block index, run index, word); the run
    index is -1 for a word inside a run of several words."""
    return _words(document)


def targets(document: EditableDocument) -> list[Target]:
    """Weak or cut-off one-word runs in reading order (tables have no weak words)."""
    words = _words(document)
    found = []
    for i, (b, r, token) in enumerate(words):
        if r < 0:
            continue
        run = document.blocks[b].runs[r]
        if not (run.weak or run.cut) or run.text != token:
            continue
        lead, core, tail = split_token(token)
        lo, hi = max(0, i - CONTEXT_WORDS), min(len(words), i + CONTEXT_WORDS + 1)
        context = " ".join([w for _, _, w in words[lo:i]] + [f"[[{token}]]"]
                           + [w for _, _, w in words[i + 1:hi]])
        found.append(Target(b, r, token, lead, core, tail,
                            words[i - 1][2] if i else "", context, cut=run.cut))
    return found


def confident_words(document: EditableDocument) -> list[str]:
    """Plain words the OCR was sure of (not weak, not cut off), for the page's own word list."""
    found = []
    for block in document.blocks:
        for run in block.runs:
            if run.weak or run.cut:
                continue
            for token in run.text.split():
                core = word_core(token)
                if core:
                    found.append(core)
    return found


def apply_fix(document: EditableDocument, target: Target, word: str) -> None:
    """Replace the word (keeping its punctuation), clear its yellow mark, remember the OCR
    reading so the approver can see what changed."""
    run = document.blocks[target.block].runs[target.run]
    run.ai_from = run.ai_from if run.ai_from is not None else run.text
    run.text = f"{target.lead}{word}{target.tail}"
    run.weak = False
