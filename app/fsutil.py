"""Crash-safe file helpers: atomic writes, hashing and safe folder names."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import uuid
from collections.abc import Iterator
from pathlib import Path

TMP_MARKER = ".as-tmp-"
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    """Return the hex SHA-256 of a file, read in chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def temp_path_for(target: Path) -> Path:
    """Temp file name in the same folder as ``target`` so the final rename is atomic."""
    return target.with_name(f"{TMP_MARKER}{uuid.uuid4().hex[:8]}-{target.name}")


@contextlib.contextmanager
def atomic_path(target: Path) -> Iterator[Path]:
    """Yield a temp path to write to; on success rename it over ``target``.

    If the block raises, the temp file is removed and ``target`` is left untouched.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = temp_path_for(target)
    try:
        yield tmp
        with contextlib.suppress(OSError), open(tmp, "rb+") as handle:
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            with contextlib.suppress(OSError):
                tmp.unlink()


def atomic_write_bytes(target: Path, data: bytes) -> None:
    """Write bytes to ``target`` via a temp file and rename."""
    with atomic_path(target) as tmp:
        tmp.write_bytes(data)


def atomic_write_text(target: Path, text: str, encoding: str = "utf-8") -> None:
    """Write text to ``target`` via a temp file and rename."""
    atomic_write_bytes(target, text.encode(encoding))


def remove_stale_temp_files(root: Path) -> int:
    """Delete temp files left by an interrupted atomic write under ``root``.

    Only files carrying this app's temp marker are touched. Returns how many were removed.
    """
    removed = 0
    if not root.is_dir():
        return 0
    for path in root.rglob(f"{TMP_MARKER}*"):
        if path.is_file():
            with contextlib.suppress(OSError):
                path.unlink()
                removed += 1
    return removed


def safe_name(value: str, fallback: str = "untitled", max_len: int = 80) -> str:
    """Turn a reference number or title into a safe Windows folder/file name."""
    cleaned = _UNSAFE.sub("-", value).strip().strip(".").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned)[:max_len].rstrip(" .")
    if not cleaned or cleaned.upper() in _RESERVED:
        return fallback
    return cleaned
