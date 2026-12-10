"""Fine-tune Tesseract's English model on the ID lines (run once, on the build PC).

    python tools/id_training/train.py DATA --tessdata DIR [--iterations 4000] [--out FILE]
                                      [--name eng_id]

``DATA`` is the folder ``make_lines.py`` wrote (``train.txt`` and ``eval.txt``), ``--tessdata``
the folder holding the full-precision ``eng.traineddata`` from tesseract-ocr/tessdata_best.
Prints the character error on the held-out lines before and after, and writes the compact
(integer) model to ``--out`` (default DATA/<name>.traineddata). Training picks up from its
last checkpoint when run again. Uses only the programs that come with Tesseract. The model
for small print (``--name eng_print``) is trained the same way on the lines of
``tools/print_training/make_lines.py``.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

PROGRAMS = Path(r"C:\Program Files\Tesseract-OCR")
LEARNING_RATE = 0.0001  # small: the model already reads print, it only has to adapt
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(program: str, *args: str | Path, log: Path | None = None) -> str:
    """Run one of Tesseract's programs and return its output (they write to stderr); with
    ``log``, the output goes there as it comes, to follow a long run."""
    command = [str(PROGRAMS / f"{program}.exe"), *map(str, args)]
    if log is None:
        done = subprocess.run(command, capture_output=True, text=True, check=False,
                              creationflags=NO_WINDOW)
        output = done.stdout + done.stderr
    else:
        with log.open("a", encoding="utf-8") as handle:
            done = subprocess.run(command, stdout=handle, stderr=subprocess.STDOUT, text=True,
                                  check=False, creationflags=NO_WINDOW)
        output = log.read_text(encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise SystemExit(f"{program} failed:\n{output[-2000:]}")
    return output


def error_rate(model: Path, traineddata: Path, listfile: Path) -> float:
    """Character error in percent of ``model`` on the lines in ``listfile``."""
    output = _run("lstmeval", "--model", model, "--traineddata", traineddata,
                  "--eval_listfile", listfile)
    found = re.findall(r"BCER eval=([\d.]+)", output)
    if not found:
        raise SystemExit(f"lstmeval gave no error rate:\n{output[-2000:]}")
    return float(found[-1])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("data", type=Path)
    parser.add_argument("--tessdata", type=Path, required=True)
    parser.add_argument("--iterations", type=int, default=4000)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--name", default="eng_id")
    args = parser.parse_args(argv)
    name = args.name
    best = args.tessdata / "eng.traineddata"
    work = args.data / "model"
    work.mkdir(exist_ok=True)
    train, held_out = args.data / "train.txt", args.data / "eval.txt"
    start = work / "eng.lstm"
    if not start.is_file():
        _run("combine_tessdata", "-e", best, start)
    # the MRZ rows apart: the program reads them with only A-Z 0-9 < allowed anyway
    text_only = work / "eval_text.txt"
    rows = held_out.read_bytes().decode("utf-8").split()
    text_only.write_bytes("".join(
        f"{row}\n" for row in rows
        if "<" not in Path(row).with_suffix(".gt.txt").read_text(encoding="utf-8")).encode())

    mrz = len(text_only.read_bytes().split()) < len(rows)

    def report(stage: str, model: Path) -> None:
        without = (f", {error_rate(model, best, text_only):.2f}% without the MRZ rows"
                   if mrz else "")
        print(f"held-out error {stage}: {error_rate(model, best, held_out):.2f}% of characters"
              f"{without}", flush=True)

    report("before", start)

    checkpoint = work / f"{name}_checkpoint"
    log = work / "training.log"
    print(f"training {args.iterations} iterations (log: {log})", flush=True)
    _run("lstmtraining", "--continue_from", start, "--traineddata", best,
         "--train_listfile", train, "--eval_listfile", held_out,
         "--model_output", work / name, "--learning_rate", str(LEARNING_RATE),
         "--max_iterations", str(args.iterations), "--target_error_rate", "0.01", log=log)
    report("after", checkpoint)

    out = args.out or args.data / f"{name}.traineddata"
    floating = work / f"{name}_float.traineddata"
    _run("lstmtraining", "--stop_training", "--continue_from", checkpoint,
         "--traineddata", best, "--model_output", floating)
    _run("lstmtraining", "--stop_training", "--convert_to_int", "--continue_from", checkpoint,
         "--traineddata", best, "--model_output", out)
    print(f"model written: {out} ({out.stat().st_size / 1e6:.1f} MB)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
