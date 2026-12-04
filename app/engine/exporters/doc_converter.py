"""Optional legacy Word 97-2003 (.doc) output.

Microsoft Word makes the file when it is installed (most LGU offices have it). LibreOffice
in headless mode is used when Word is missing or fails. Neither is bundled.
"""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from app import config
from app.fsutil import atomic_path

if TYPE_CHECKING:
    from PySide6.QtAxContainer import QAxObject

log = logging.getLogger(__name__)

CONVERT_TIMEOUT_S = 180
WORD_PROGID = "Word.Application"
WD_FORMAT_DOCUMENT97 = 0    # wdFormatDocument97: the Word 97-2003 .doc format
WD_DO_NOT_SAVE_CHANGES = 0  # wdDoNotSaveChanges
WD_ALERTS_NONE = 0          # wdAlertsNone: Word shows no message boxes while hidden
COINIT_APARTMENTTHREADED = 0x2

# Exit codes of the Word helper process (argparse already uses 1 and 2).
WORD_NOT_STARTED, WORD_NOT_OPENED, WORD_NOT_SAVED = 10, 11, 12
WORD_PROBLEMS = {
    WORD_NOT_STARTED: "Microsoft Word could not be started",
    WORD_NOT_OPENED: "Microsoft Word could not open the .docx file",
    WORD_NOT_SAVED: "Microsoft Word did not save the .doc file",
}


class DocConversionError(RuntimeError):
    """Neither Word nor LibreOffice is installed, or the conversion failed."""


def find_libreoffice() -> Path | None:
    """Path to soffice, or None when LibreOffice is not installed."""
    return config.find_soffice()


def libreoffice_available() -> bool:
    """True when LibreOffice can make the .doc file."""
    return find_libreoffice() is not None


def _command_exe(command: str) -> Path | None:
    """The program in a registry command line such as ``"C:\\...\\WINWORD.EXE" /Automation``."""
    command = command.strip()
    if command.startswith('"'):
        return Path(command[1:].split('"', 1)[0])
    end = command.lower().find(".exe")
    return Path(command[:end + 4]) if end >= 0 else None


def find_word() -> Path | None:
    """Path to WINWORD.EXE as registered for automation, or None when Word is not installed.

    32-bit Office registers in the 32-bit registry view, so both views are checked.
    """
    if os.name != "nt":
        return None
    import winreg

    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        access = winreg.KEY_READ | view
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{WORD_PROGID}\CLSID", 0,
                                access) as key:
                clsid = winreg.QueryValue(key, None)
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\LocalServer32", 0,
                                access) as key:
                exe = _command_exe(winreg.QueryValue(key, None))
        except OSError:
            continue
        if exe is not None and exe.is_file():
            return exe
    return None


def word_bridge_available() -> bool:
    """True when Qt's ActiveX module, which talks to Word, is present."""
    try:
        from PySide6 import QtAxContainer  # noqa: F401
    except ImportError:
        return False
    return True


def word_available() -> bool:
    """True when Microsoft Word can make the .doc file."""
    return find_word() is not None and word_bridge_available()


def available() -> bool:
    """True when the .doc option can be offered (Word or LibreOffice is installed)."""
    return word_available() or libreoffice_available()


def convert_docx_to_doc(docx_path: Path, out_path: Path) -> Path:
    """Convert ``docx_path`` to ``out_path`` (.doc) with Word, else with LibreOffice."""
    soffice = find_libreoffice()
    if word_available():
        try:
            return convert_with_word(docx_path, out_path)
        except DocConversionError as exc:
            if soffice is None:
                raise
            log.warning("%s; trying LibreOffice", exc)
    if soffice is None:
        raise DocConversionError("Neither Microsoft Word nor LibreOffice is installed")
    return convert_with_libreoffice(docx_path, out_path, soffice)


def _helper_command(source: Path, target: Path) -> tuple[list[str], Path | None]:
    """Command (and working folder) that runs ``word_helper`` in a new process of this
    program: ``ArchiveScanOCR.exe --word-to-doc`` when installed, ``python -m app.main``
    when run from the source folder."""
    args = ["--word-to-doc", str(source), str(target)]
    if getattr(sys, "frozen", False):
        return [sys.executable, *args], None
    return [sys.executable, "-m", "app.main", *args], Path(__file__).resolve().parents[3]


def convert_with_word(docx_path: Path, out_path: Path,
                      timeout: float = CONVERT_TIMEOUT_S) -> Path:
    """Convert through a hidden copy of Microsoft Word.

    Word works on a copy in a temporary folder, so it leaves no lock files in the archive.
    The program talks to Word from a short-lived helper process: Qt's bridge to Word holds
    Python's lock while Word starts, which would freeze the window, and a Word stuck on a
    hidden prompt can be given up on by ending the helper.
    """
    with tempfile.TemporaryDirectory(prefix="archivescan-word-",
                                     ignore_cleanup_errors=True) as work:
        source = Path(work) / "source.docx"
        produced = Path(work) / "converted.doc"
        shutil.copyfile(docx_path, source)
        cmd, cwd = _helper_command(source, produced)
        try:
            result = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout,
                                    check=False, **_hidden_window_kwargs())
        except subprocess.TimeoutExpired as exc:
            raise DocConversionError("Microsoft Word did not finish in time") from exc
        except OSError as exc:
            raise DocConversionError("The Word helper could not be started") from exc
        if result.returncode != 0 or not produced.is_file():
            code = result.returncode or WORD_NOT_SAVED
            raise DocConversionError(WORD_PROBLEMS.get(
                code, f"The Word helper stopped with code {code}"))
        with atomic_path(out_path) as tmp:
            tmp.write_bytes(produced.read_bytes())
    return out_path


def word_helper(source: Path, target: Path) -> int:
    """Helper process body: open ``source`` in a new hidden Word, save it as ``target``
    (.doc), close Word. Returns the exit code: 0, or a key of ``WORD_PROBLEMS``.

    Word is only closed when no other document is open in it, so a Word the user is
    working in is never closed.
    """
    from PySide6.QtAxContainer import QAxObject

    ole32 = ctypes.windll.ole32  # type: ignore[attr-defined]
    initialised = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED) >= 0
    word: QAxObject | None = None
    try:
        word = QAxObject(WORD_PROGID)
        if word.isNull():
            return WORD_NOT_STARTED
        word.setProperty("DisplayAlerts", WD_ALERTS_NONE)
        documents = word.querySubObject("Documents")
        try:
            code = _open_and_save(documents, source, target)
            still_open = documents.property("Count")
        finally:
            documents.clear()  # let go of Word's objects while Word is still running
        if still_open == 0:
            word.dynamicCall("Quit(QVariant)", WD_DO_NOT_SAVE_CHANGES)
        return code
    finally:
        if word is not None:
            word.clear()
        if initialised:
            ole32.CoUninitialize()


def _open_and_save(documents: QAxObject, source: Path, target: Path) -> int:
    """Open ``source`` read-only, save it as Word 97-2003, close it without saving."""
    # FileName, ConfirmConversions, ReadOnly, AddToRecentFiles
    document = documents.querySubObject("Open(QVariant,QVariant,QVariant,QVariant)",
                                        str(source), False, True, False)
    if document is None or document.isNull():
        return WORD_NOT_OPENED
    try:
        document.dynamicCall("SaveAs2(QVariant,QVariant)", str(target), WD_FORMAT_DOCUMENT97)
        if not target.is_file():  # Word 2007 has SaveAs only
            document.dynamicCall("SaveAs(QVariant,QVariant)", str(target), WD_FORMAT_DOCUMENT97)
        document.dynamicCall("Close(QVariant)", WD_DO_NOT_SAVE_CHANGES)
    finally:
        document.clear()
    return 0 if target.is_file() else WORD_NOT_SAVED


def _hidden_window_kwargs() -> dict:
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": info, "creationflags": subprocess.CREATE_NO_WINDOW}


def convert_with_libreoffice(docx_path: Path, out_path: Path,
                             soffice: Path | None = None) -> Path:
    """Convert with LibreOffice in headless mode, using a private LibreOffice profile."""
    exe = soffice or find_libreoffice()
    if exe is None:
        raise DocConversionError("LibreOffice is not installed")
    with tempfile.TemporaryDirectory(prefix="archivescan-lo-") as work:
        work_dir = Path(work)
        profile = (work_dir / "profile").as_uri()
        cmd = [str(exe), f"-env:UserInstallation={profile}", "--headless", "--norestore",
               "--convert-to", "doc", "--outdir", str(work_dir), str(docx_path)]
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=CONVERT_TIMEOUT_S,
                                    check=False, **_hidden_window_kwargs())
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DocConversionError(f"LibreOffice did not finish: {exc}") from exc
        produced = work_dir / f"{docx_path.stem}.doc"
        if result.returncode != 0 or not produced.is_file():
            raise DocConversionError(f"LibreOffice exited with code {result.returncode}")
        with atomic_path(out_path) as tmp:
            tmp.write_bytes(produced.read_bytes())
    return out_path
