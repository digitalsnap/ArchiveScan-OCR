"""Private accuracy comparison: ArchiveScan against another OCR program (ABBYY FineReader).

Real records never enter the repository: everything is written to a folder you choose
outside it, and only numbers are printed.

    python tools/benchmark.py prepare --archive D:\\Archive --out E:\\private\\bench --limit 50
    python tools/benchmark.py read E:\\private\\bench [--ai]
    python tools/benchmark.py score E:\\private\\bench

prepare  copies the original scans of approved records (checked against their SHA-256) to
         scans/<ref>/, their approved text to truth/<ref>.txt, ArchiveScan's first reading
         to archivescan_first/ and its text after automatic correction (when there was
         some) to archivescan_corrected/, and INSTRUCTIONS.txt for the other program.
read     reads the scans again with today's ArchiveScan into archivescan_today/ (and, with
         --ai, corrected by the word lists into archivescan_today_ai/).
score    compares every set with the approved text: CER, WER and word recall (words found
         in any order), into report.txt and report.csv in the folder.

The answer key is the approved text. Staff made it by correcting ArchiveScan's reading, so
wherever they left its choices (spacing, line breaks, a doubtful character) the key agrees
with ArchiveScan: the comparison leans its way. The report says so.

Records with pages taken out, turned or split by a person are left out: the other program
reads the whole original files.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sqlite3
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SETS = ("archivescan_first", "archivescan_corrected", "archivescan_today",
        "archivescan_today_ai", "abbyy")
BIAS_NOTE = (
    "Note: the answer key is the approved text, which staff made by correcting ArchiveScan's "
    "own reading. Where they kept its choices the key agrees with ArchiveScan, so these "
    "numbers lean in its favour. Compare the other program's numbers with that in mind.")
INSTRUCTIONS = """How to add the other program's reading (ABBYY FineReader PDF trial)

1. Open FineReader and choose "Convert to other formats" (or open each file in the OCR Editor).
2. For each folder in scans\\, open the files of that folder together, in name order, as one
   document. Set the languages to English and Filipino (Tagalog).
3. Save the result as plain text (TXT, UTF-8) named after the folder, in the abbyy\\ folder:
   scans\\{example}\\ -> abbyy\\{example}.txt
4. When every folder is done, run:  python tools/benchmark.py score "{folder}"

Do not correct the text by hand: the point is what each program reads by itself.
These files are real records: keep this folder private and delete it when you are done.
"""


class BenchmarkError(Exception):
    """Something the person running the tool must fix."""


def _inside(path: Path, folder: Path) -> bool:
    path, folder = path.resolve(), folder.resolve()
    return path == folder or folder in path.parents


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe(ref: str) -> str:
    from app.fsutil import safe_name

    return safe_name(ref, fallback="record")


# --------------------------------------------------------------------------- prepare
def prepare(archive: Path, out: Path, limit: int = 50) -> dict[str, int]:
    """Copy approved records for the comparison (see the module notes); counts only."""
    from app.config import DB_FILE

    if _inside(out, ROOT):
        raise BenchmarkError("--out must be outside the program's folder: real records "
                             "never go into the repository")
    if _inside(out, archive):
        raise BenchmarkError("--out must be outside the archive folder")
    db = archive / DB_FILE
    if not db.is_file():
        raise BenchmarkError(f"no archive database in {archive}")
    out.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    counts = Counter()
    listed = []
    try:
        records = conn.execute(
            "SELECT * FROM records WHERE deleted_at IS NULL AND status IN ('approved',"
            " 'archived') ORDER BY approved_at DESC").fetchall()
        for record in records:
            if counts["records"] >= limit:
                break
            pages = conn.execute("SELECT * FROM pages WHERE record_id = ? ORDER BY page_no",
                                 (record["id"],)).fetchall()
            if any(p["removed_at"] or p["part"] or p["user_rotation"] is not None
                   for p in pages):
                counts["skipped_changed_pages"] += 1
                continue
            versions = conn.execute("SELECT source, plain_text FROM versions WHERE record_id = ?"
                                    " ORDER BY version_no", (record["id"],)).fetchall()
            first = next((v["plain_text"] for v in versions if v["source"] == "ocr"), None)
            if first is None or not versions:
                counts["skipped_no_reading"] += 1
                continue
            name = _safe(record["ref_no"])
            folder = out / "scans" / name
            folder.mkdir(parents=True, exist_ok=True)
            files = []
            for page in pages:
                source = archive / page["source_file"]
                target = folder / Path(page["source_file"]).name
                if target.name in files:
                    continue
                if not source.is_file() or _sha256(source) != page["source_sha256"]:
                    raise BenchmarkError(f"an original of {record['ref_no']} does not match "
                                         "its fingerprint; check the archive first")
                shutil.copyfile(source, target)
                files.append(target.name)
            _write(out / "truth" / f"{name}.txt", versions[-1]["plain_text"])
            _write(out / "archivescan_first" / f"{name}.txt", first)
            corrected = next((v["plain_text"] for v in versions if v["source"] == "ai"), None)
            if corrected is not None:
                _write(out / "archivescan_corrected" / f"{name}.txt", corrected)
                counts["with_correction"] += 1
            listed.append({"name": name, "language": record["language"], "files": files})
            counts["records"] += 1
            counts["pages"] += len(pages)
    finally:
        conn.close()
    (out / "abbyy").mkdir(exist_ok=True)
    (out / "records.json").write_text(json.dumps(listed, indent=1), encoding="utf-8")
    example = listed[0]["name"] if listed else "AS-2026-00001"
    (out / "INSTRUCTIONS.txt").write_text(
        INSTRUCTIONS.format(example=example, folder=out) + "\n" + BIAS_NOTE + "\n",
        encoding="utf-8")
    return dict(counts)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------- read
def read(folder: Path, engine_factory: Callable | None = None, ai: bool = False,
         lexicon=None) -> int:
    """Read the scans again with today's ArchiveScan; returns how many records."""
    from app.engine.correct.corrector import Corrector
    from app.engine.pipeline import PipelineOptions, build_document, process_file

    if engine_factory is None:
        from app.engine.ocr.tesseract_engine import TesseractEngine

        engine_factory = TesseractEngine
    engine = engine_factory()
    if ai and lexicon is None:
        from app.services.correction import default_lexicon

        lexicon = default_lexicon()
    listed = json.loads((folder / "records.json").read_text(encoding="utf-8"))
    for entry in listed:
        options = PipelineOptions(languages=entry.get("language") or "eng+fil")
        results = []
        for name in entry["files"]:
            for result in process_file(folder / "scans" / entry["name"] / name, engine,
                                       options):
                result.layout.page_index = len(results)
                results.append(result)
        document = build_document(results, options.confidence_threshold)
        _write(folder / "archivescan_today" / f"{entry['name']}.txt", document.plain_text())
        if ai:
            Corrector(lexicon).correct(document)
            _write(folder / "archivescan_today_ai" / f"{entry['name']}.txt",
                   document.plain_text())
    return len(listed)


# --------------------------------------------------------------------------- score
@dataclass
class SetScore:
    """How one set of readings compares with the answer key."""

    name: str
    records: int
    cer: float
    wer: float
    recall: float


def word_recall(truth: str, reading: str) -> float:
    """Share of the key's words found in the reading, in any order (each as often)."""
    from tests.accuracy.metrics import normalise

    want = Counter(normalise(truth).lower().split())
    have = Counter(normalise(reading).lower().split())
    total = sum(want.values())
    return sum((want & have).values()) / total if total else 1.0


def score(folder: Path) -> list[SetScore]:
    """Compare every set with the answer key; writes report.txt and report.csv."""
    import jiwer

    from tests.accuracy.metrics import normalise

    truths = {p.stem: p.read_text(encoding="utf-8") for p in (folder / "truth").glob("*.txt")}
    rows: list[list[str | float]] = []
    sets: list[SetScore] = []
    for name in SETS:
        cers, wers, recalls = [], [], []
        for ref, truth in sorted(truths.items()):
            path = folder / name / f"{ref}.txt"
            if not path.is_file() or not normalise(truth):
                continue
            reading = path.read_text(encoding="utf-8-sig", errors="replace")
            key, hypothesis = normalise(truth), normalise(reading)
            cer = float(jiwer.cer(key, hypothesis)) if hypothesis else 1.0
            wer = float(jiwer.wer(key, hypothesis)) if hypothesis else 1.0
            recall = word_recall(truth, reading)
            cers.append(cer)
            wers.append(wer)
            recalls.append(recall)
            rows.append([name, ref, round(cer, 4), round(wer, 4), round(recall, 4)])
        if cers:
            sets.append(SetScore(name, len(cers), sum(cers) / len(cers), sum(wers) / len(wers),
                                 sum(recalls) / len(recalls)))
    with (folder / "report.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["set", "record", "cer", "wer", "word_recall"])
        writer.writerows(rows)
    (folder / "report.txt").write_text(report(sets), encoding="utf-8")
    return sets


def report(sets: list[SetScore]) -> str:
    """The summary table (numbers only) and the note about the answer key."""
    lines = [f"{'set':<24}{'records':>8}{'char acc':>10}{'CER':>8}{'WER':>8}{'recall':>9}"]
    for s in sets:
        lines.append(f"{s.name:<24}{s.records:>8}{max(0.0, 1 - s.cer) * 100:>9.2f}%"
                     f"{s.cer:>8.3f}{s.wer:>8.3f}{s.recall * 100:>8.1f}%")
    return "\n".join([*lines, "", BIAS_NOTE, ""])


# --------------------------------------------------------------------------- command line
def main(argv: list[str] | None = None) -> int:
    """Command line (see the module notes)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare", help="copy approved records for the comparison")
    prep.add_argument("--archive", type=Path, required=True)
    prep.add_argument("--out", type=Path, required=True)
    prep.add_argument("--limit", type=int, default=50)
    again = commands.add_parser("read", help="read the scans again with today's ArchiveScan")
    again.add_argument("folder", type=Path)
    again.add_argument("--ai", action="store_true", help="also correct with the word lists")
    scoring = commands.add_parser("score", help="compare every set with the approved text")
    scoring.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            counts = prepare(args.archive, args.out, args.limit)
            print(", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) or "no records")
            print(f"Next: follow {args.out / 'INSTRUCTIONS.txt'}")
        elif args.command == "read":
            print(f"records read: {read(args.folder, ai=args.ai)}")
        else:
            print(report(score(args.folder)))
    except BenchmarkError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
