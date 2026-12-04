"""Optional legacy Word 97-2003 (.doc) output through LibreOffice in headless mode."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from app import config
from app.fsutil import atomic_path

CONVERT_TIMEOUT_S = 180


class DocConversionError(RuntimeError):
    """LibreOffice is missing or the conversion failed."""


def find_libreoffice() -> Path | None:
    """Path to soffice, or None when LibreOffice is not installed."""
    return config.find_soffice()


def libreoffice_available() -> bool:
    """True when the .doc option can be offered."""
    return find_libreoffice() is not None


def _hidden_window_kwargs() -> dict:
    if os.name != "nt":
        return {}
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": info, "creationflags": subprocess.CREATE_NO_WINDOW}


def convert_docx_to_doc(docx_path: Path, out_path: Path, soffice: Path | None = None) -> Path:
    """Convert ``docx_path`` to ``out_path`` (.doc). Uses a private LibreOffice profile."""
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
