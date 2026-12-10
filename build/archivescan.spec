# PyInstaller spec: one-folder, windowed build of ArchiveScan OCR.
#
# Run through build\build.ps1, or directly from the repository root:
#   .venv\Scripts\python -m PyInstaller build\archivescan.spec --noconfirm --clean ^
#       --workpath build\_work --distpath dist
#
# Bundles Tesseract and its tessdata from vendor\tesseract (see vendor\README.md for how to
# fill it) into _internal\tesseract, where app.config.find_tesseract() looks first.
# When vendor\ai is filled (tools\populate_ai.ps1), the optional AI correction pack goes to
# _internal\ai, where app.config.find_ai_pack() looks; the installer makes it a component.

import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).resolve().parent
APP_VERSION = re.search(r'^__version__ = "(\d+\.\d+\.\d+)"$',
                        (ROOT / "app" / "__init__.py").read_text(encoding="utf-8"),
                        re.MULTILINE).group(1)
_numbers = tuple(int(part) for part in APP_VERSION.split(".")) + (0,)
VERSION_INFO = VSVersionInfo(
    ffi=FixedFileInfo(filevers=_numbers, prodvers=_numbers, mask=0x3F, flags=0x0,
                      OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "ArchiveScan OCR"),
            StringStruct("FileDescription", "ArchiveScan OCR"),
            StringStruct("FileVersion", APP_VERSION),
            StringStruct("InternalName", "ArchiveScanOCR"),
            StringStruct("OriginalFilename", "ArchiveScanOCR.exe"),
            StringStruct("ProductName", "ArchiveScan OCR"),
            StringStruct("ProductVersion", APP_VERSION),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)
VENDOR = ROOT / "vendor" / "tesseract"
# eng_id: read on ID pages; eng_print: on pages with small print (bills, statements)
REQUIRED_LANGUAGES = ("eng", "eng_id", "eng_print", "fil", "ceb", "osd")

if not (VENDOR / "tesseract.exe").is_file():
    raise SystemExit("vendor\\tesseract is empty. Run tools\\populate_vendor.ps1 first "
                     "(see vendor\\README.md).")
missing = [lang for lang in REQUIRED_LANGUAGES
           if not (VENDOR / "tessdata" / f"{lang}.traineddata").is_file()]
if missing:
    raise SystemExit(f"vendor\\tesseract\\tessdata lacks: {', '.join(missing)}")

datas = [
    (str(ROOT / "resources" / "lgu_template.docx"), "resources"),
    (str(ROOT / "resources" / "icons"), "resources/icons"),
    (str(ROOT / "resources" / "i18n" / "*.qm"), "resources/i18n"),
    (str(ROOT / "app" / "data" / "migrations" / "*.sql"), "app/data/migrations"),
    (str(VENDOR), "tesseract"),
]
AI_PACK = ROOT / "vendor" / "ai"
HAS_AI = any((AI_PACK / "model").glob("*.gguf")) and all(
    (AI_PACK / "runtime" / name).is_file() for name in ("llama.dll", "ggml.dll", "ggml-base.dll"))
if HAS_AI:
    datas.append((str(AI_PACK), "ai"))
else:
    print("vendor\\ai is not filled: building without the AI correction pack")
datas += collect_data_files("docx")
binaries = []
hiddenimports = ["app.engine.ocr.tesseract_engine", "app.engine.exporters.doc_converter",
                 "app.engine.correct.llama_corrector"]
for package in ("pypdfium2", "pypdfium2_raw"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    [str(ROOT / "build" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "pandas", "IPython", "pytest", "pytestqt", "jiwer",
              "llama_cpp.server",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtMultimedia", "PySide6.QtQuick", "PySide6.QtQml"],
    noarchive=False,
)
DROP_NAMES = {"opengl32sw.dll"}  # software OpenGL: not needed by a widgets-only app
VENDOR_RESOLVED = VENDOR.resolve()
AI_RESOLVED = AI_PACK.resolve()


def _keep(entry) -> bool:
    """Drop unused DLLs, and the top-level copies PyInstaller makes of tesseract.exe's own
    DLLs and of the AI runtime's (they already sit in their own folders)."""
    dest, src = entry[0], entry[1]
    name = Path(dest).name.lower()
    if name in DROP_NAMES or name.startswith("opencv_videoio_ffmpeg"):
        return False
    if Path(dest).parts[:2] == ("llama_cpp", "lib"):
        return False  # the wheel's own runtime: one CPU variant only; _internal\ai has all
    try:
        parents = Path(src).resolve().parents
        inside_vendor = VENDOR_RESOLVED in parents or AI_RESOLVED in parents
    except (OSError, TypeError):
        inside_vendor = False
    return not (inside_vendor and len(Path(dest).parts) == 1)


a.binaries = [entry for entry in a.binaries if _keep(entry)]
a.datas = [entry for entry in a.datas if _keep(entry)]
# Python's ctypes (used by pypdfium2 for PDF scans and for the Word .doc export) needs
# Python's own libffi-8.dll at the top level. Tesseract ships a libffi-8.dll too; PyInstaller
# can pick that copy for ctypes, and _keep() then drops it, which broke ctypes in 0.1.0-0.2.0.
# Always bundle Python's copy.
PYTHON_LIBFFI = Path(sys.base_prefix) / "DLLs" / "libffi-8.dll"
if not PYTHON_LIBFFI.is_file():
    raise SystemExit(f"Python's libffi-8.dll was not found at {PYTHON_LIBFFI}")
a.binaries = [entry for entry in a.binaries if entry[0].lower() != "libffi-8.dll"]
a.binaries.append(("libffi-8.dll", str(PYTHON_LIBFFI), "BINARY"))
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ArchiveScanOCR",
    icon=str(ROOT / "resources" / "icons" / "archivescan.ico"),
    version=VERSION_INFO,
    console=False,
    debug=False,
    strip=False,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ArchiveScanOCR",
)
