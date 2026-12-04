"""Processing pipeline: preprocess -> OCR -> layout -> save.

Also a command-line tool:

    python -m app.engine.pipeline scan.png --lang eng+fil --out out.docx [--txt out.txt]
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from app.engine import imageio
from app.engine.document import EditableDocument, Picture, PictureMap, document_from_layout
from app.engine.figures import (
    DEFAULT_DPI,
    Figure,
    crop_figure,
    detect_figures,
    drop_covered_words,
    save_picture,
)
from app.engine.layout import PageLayout, build_page_layout
from app.engine.ocr.base import OcrEngine, OcrPageResult
from app.engine.preprocess import PreprocessOptions, PreprocessResult, preprocess, to_gray
from app.engine.tables import detect_tables, erase_rules

DEFAULT_LANGUAGES = "eng+fil"
DEFAULT_THRESHOLD = 70.0

ProgressCallback = Callable[[int, int], None]


@dataclass
class PipelineOptions:
    """Everything that controls how a page is processed."""

    languages: str = DEFAULT_LANGUAGES
    preprocess: PreprocessOptions = field(default_factory=PreprocessOptions)
    confidence_threshold: float = DEFAULT_THRESHOLD
    detect_tables: bool = True
    detect_figures: bool = True  # copy logos, seals, banners and photos as pictures


@dataclass
class PageResult:
    """One processed page: the corrected display image, OCR words and rebuilt layout."""

    page_index: int
    display_image: np.ndarray
    ocr: OcrPageResult
    layout: PageLayout
    steps: list[str]
    dpi: int | None = None
    seconds: float = 0.0
    figures: list[Figure] = field(default_factory=list)


def process_page(page: imageio.PageImage, engine: OcrEngine, options: PipelineOptions,
                 page_index: int = 0) -> PageResult:
    """Clean, OCR and lay out a single page."""
    started = time.perf_counter()
    prep: PreprocessResult = preprocess(page.image, options.preprocess, engine.detect_orientation)
    ocr_input = prep.ocr_image
    tables = []
    if options.detect_tables:
        gray = to_gray(prep.display)
        tables = detect_tables(gray)
        ocr_input = erase_rules(ocr_input, gray, tables)
    words = engine.recognize(ocr_input, options.languages, dpi=page.dpi)
    figures: list[Figure] = []
    if options.detect_figures:
        figures = detect_figures(prep.display, words, tables, page.dpi)
        words = drop_covered_words(words, figures)  # junk read from seals and banners
    height, width = ocr_input.shape[:2]
    ocr = OcrPageResult(page_index=page_index, width=width, height=height,
                        languages=options.languages, engine=engine.version(), words=words,
                        rotation=prep.rotation, skew=prep.skew)
    layout = build_page_layout(words, width, height, page_index, tables, figures,
                               dpi=page.dpi or DEFAULT_DPI, skew=prep.skew)
    return PageResult(page_index=page_index, display_image=prep.display, ocr=ocr, layout=layout,
                      steps=prep.steps, dpi=page.dpi, seconds=time.perf_counter() - started,
                      figures=figures)


def save_pictures(result: PageResult, root: Path, folder: str, page_no: int) -> PictureMap:
    """Cut each picture out of the page and save it as ``root/folder/page-NNN-picture-K``.

    Returns the saved pictures keyed by (page index, figure index), with paths relative to
    ``root``, ready for :func:`document_from_layout`.
    """
    dpi = result.dpi or DEFAULT_DPI
    saved: dict[tuple[int, int], Picture] = {}
    for n, figure in enumerate(result.figures):
        stem = f"page-{page_no:03d}-picture-{n + 1}"
        path = save_picture(crop_figure(result.display_image, figure),
                            root / folder / stem if folder else root / stem, dpi)
        saved[(result.page_index, n)] = Picture(
            path=path.relative_to(root).as_posix(), width=figure.width, height=figure.height,
            dpi=dpi)
    return saved


def process_file(path: Path, engine: OcrEngine, options: PipelineOptions,
                 progress: ProgressCallback | None = None) -> list[PageResult]:
    """Process every page of an image or PDF file."""
    pages = imageio.load_pages(path)
    results: list[PageResult] = []
    for n, page in enumerate(pages):
        if progress:
            progress(n, len(pages))
        results.append(process_page(page, engine, options, page_index=n))
    if progress:
        progress(len(pages), len(pages))
    return results


def build_document(results: list[PageResult], threshold: float,
                   pictures: PictureMap | None = None) -> EditableDocument:
    """Editable document for all processed pages (with saved pictures, if given)."""
    return document_from_layout([r.layout for r in results], threshold, pictures)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.engine.pipeline",
        description="OCR a scan (JPG, PNG, TIFF or PDF) straight to an editable Word file.")
    parser.add_argument("input", type=Path, help="scan to read")
    parser.add_argument("--out", type=Path, help="output .docx (default: next to the input)")
    parser.add_argument("--txt", type=Path, help="also write plain text here")
    parser.add_argument("--lang", default=DEFAULT_LANGUAGES, help="e.g. eng, fil, eng+fil, ceb")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD,
                        help="words below this confidence are highlighted (0-100)")
    parser.add_argument("--title", default="", help="document title property")
    for step in ("auto-rotate", "deskew", "crop-borders", "denoise", "contrast", "threshold"):
        parser.add_argument(f"--no-{step}", action="store_true", help=f"skip the {step} step")
    parser.add_argument("--no-tables", action="store_true", help="skip ruled-table detection")
    parser.add_argument("--no-pictures", action="store_true",
                        help="do not copy logos, seals or other pictures into the Word file")
    return parser.parse_args(argv)


def _print_progress(done: int, total: int) -> None:
    if done < total:
        print(f"page {done + 1}/{total}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns a process exit code."""
    from app.engine.exporters.docx_exporter import DocxMetadata, export_docx
    from app.engine.exporters.txt_exporter import export_txt
    from app.engine.ocr.base import EngineUnavailableError, OcrError
    from app.engine.ocr.tesseract_engine import TesseractEngine

    args = _parse_args(argv)
    if not args.input.is_file():
        print(f"error: {args.input} not found", file=sys.stderr)
        return 2
    options = PipelineOptions(
        languages=args.lang,
        confidence_threshold=args.threshold,
        detect_tables=not args.no_tables,
        detect_figures=not args.no_pictures,
        preprocess=PreprocessOptions(
            auto_rotate=not args.no_auto_rotate, deskew=not args.no_deskew,
            crop_borders=not args.no_crop_borders, denoise=not args.no_denoise,
            contrast=not args.no_contrast, threshold=not args.no_threshold,
        ),
    )
    try:
        engine = TesseractEngine()
        missing = engine.check_languages(args.lang)
        if missing:
            print(f"error: language data not installed: {', '.join(missing)}", file=sys.stderr)
            return 3
        results = process_file(args.input, engine, options, progress=_print_progress)
    except imageio.UnsupportedFileError:
        print(f"error: cannot read {args.input.name} as an image or PDF", file=sys.stderr)
        return 2
    except (EngineUnavailableError, OcrError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3

    out = args.out or args.input.with_suffix(".docx")
    meta = DocxMetadata(title=args.title or args.input.stem, language=args.lang, status="draft",
                        source_note=f"OCR: {engine.version()}, source file {args.input.name}")
    from app.config import resources_dir

    with tempfile.TemporaryDirectory(prefix="archivescan-pictures-") as tmp:
        pictures: dict[tuple[int, int], Picture] = {}
        for result in results:
            pictures.update(save_pictures(result, Path(tmp), "", result.page_index + 1))
        document = build_document(results, args.threshold, pictures)
        export_docx(document, out, meta, template=resources_dir() / "lgu_template.docx",
                    image_root=Path(tmp))
    if args.txt:
        export_txt(document, args.txt)
    words = sum(len(r.ocr.words) for r in results)
    weak = sum(r.ocr.weak_words(args.threshold) for r in results)
    mean = float(np.mean([r.ocr.mean_confidence for r in results])) if results else 0.0
    print(f"{out}: {len(results)} page(s), {words} words, mean confidence {mean:.1f}, "
          f"{weak} below {args.threshold:g}, {len(document.pictures())} picture(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
