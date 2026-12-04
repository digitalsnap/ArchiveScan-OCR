"""Translation workflow for the desktop UI (Qt Linguist files).

    python tools/i18n.py update    # scan app/ for strings -> resources/i18n/*.ts
    python tools/i18n.py fill      # put draft Filipino text into the .ts (marked unfinished)
    python tools/i18n.py release   # compile .ts -> .qm (what the app loads)
    python tools/i18n.py all       # update + fill + release

Filipino entries filled from ``tools/i18n_fil.py`` stay ``type="unfinished"`` so they show up
in Qt Linguist as "needs review" until a native speaker checks them. lrelease still includes
them, so the app shows the draft text instead of English in the meantime. Entries a reviewer
has already finished in Linguist are never overwritten.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "resources" / "i18n"
LANGUAGES = ("en", "fil")
SCRIPTS = Path(sys.executable).parent
PLACEHOLDER = re.compile(r"\{[a-z_]+\}")


def _tool(name: str) -> str:
    exe = SCRIPTS / (f"{name}.exe" if sys.platform == "win32" else name)
    return str(exe) if exe.is_file() else name


def ts_path(language: str) -> Path:
    """resources/i18n/archivescan_<language>.ts"""
    return I18N / f"archivescan_{language}.ts"


def update() -> None:
    """Collect translatable strings from the Python sources into every .ts file."""
    I18N.mkdir(parents=True, exist_ok=True)
    sources = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "app").rglob("*.py"))
    for language in LANGUAGES:
        subprocess.run([_tool("pyside6-lupdate"), "-no-obsolete", "-locations", "none",
                        "-source-language", "en", "-target-language", language, *sources,
                        "-ts", str(ts_path(language).relative_to(ROOT))],
                       cwd=ROOT, check=True)


def fill(language: str = "fil") -> tuple[int, int]:
    """Write draft translations into the .ts. Returns (filled, still empty)."""
    sys.path.insert(0, str(ROOT / "tools"))
    from i18n_fil import TRANSLATIONS

    path = ts_path(language)
    tree = ET.parse(path)
    filled = empty = 0
    for context in tree.getroot().iter("context"):
        for message in context.iter("message"):
            source = message.findtext("source") or ""
            translation = message.find("translation")
            if translation is None:
                continue
            if translation.get("type") is None and translation.text:
                continue  # finished by a reviewer: keep
            draft = TRANSLATIONS.get(source)
            if draft and sorted(PLACEHOLDER.findall(draft)) == sorted(PLACEHOLDER.findall(source)):
                translation.text = draft
                translation.set("type", "unfinished")
                filled += 1
            else:
                empty += 1
    ET.indent(tree, space="    ")
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return filled, empty


def release() -> None:
    """Compile every .ts into a .qm next to it."""
    for language in LANGUAGES:
        ts = ts_path(language)
        subprocess.run([_tool("pyside6-lrelease"), str(ts), "-qm", str(ts.with_suffix(".qm"))],
                       cwd=ROOT, check=True)


def main(argv: list[str] | None = None) -> int:
    """Command line."""
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("update", "fill", "release", "all"))
    args = parser.parse_args(argv)
    if args.command in ("update", "all"):
        update()
    if args.command in ("fill", "all"):
        filled, empty = fill()
        print(f"Filipino: {filled} draft translation(s) marked for review, {empty} left in "
              "English")
    if args.command in ("release", "all"):
        release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
