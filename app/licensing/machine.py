"""This PC's machine code: 16 letters and digits a licence names to say which PCs it covers.

The code is cut from a SHA-256 of Windows' own installation id (``MachineGuid``), so it
says nothing about the PC or its owner and stays the same for every Windows user of the PC.
It changes when Windows is reinstalled. Where that id cannot be read (another system, a
locked-down PC) a random id kept in the user's ArchiveScan folder stands in for it.

Codes use Crockford's base-32 letters (no I, L, O or U), so a code read out over the phone
cannot be mistaken: :func:`normalise_code` turns O into 0 and I or L into 1.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from pathlib import Path

from app import config
from app.fsutil import atomic_write_text

log = logging.getLogger(__name__)

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_CHARS = 16  # 80 bits
GROUP = 4
_SALT = b"archivescan-machine-v1:"
_LOOK_ALIKES = str.maketrans({"O": "0", "I": "1", "L": "1"})
FALLBACK_FILE = "machine-id"


def encode(raw: bytes) -> str:
    """The first 80 bits of ``raw`` as a grouped code: ``ABCD-EFGH-JKMN-PQRS``."""
    number = int.from_bytes(raw[:10], "big")
    chars = [ALPHABET[(number >> (5 * n)) & 31] for n in reversed(range(CODE_CHARS))]
    text = "".join(chars)
    return "-".join(text[i:i + GROUP] for i in range(0, CODE_CHARS, GROUP))


def normalise_code(text: str) -> str:
    """A code as typed (any case, spaces, dashes, O for 0) in its grouped form; "" if it is
    not a machine code."""
    plain = "".join(ch for ch in str(text).upper() if ch not in " -\t").translate(_LOOK_ALIKES)
    if len(plain) != CODE_CHARS or any(ch not in ALPHABET for ch in plain):
        return ""
    return "-".join(plain[i:i + GROUP] for i in range(0, CODE_CHARS, GROUP))


def code_for(machine_id: str) -> str:
    """The machine code of a Windows installation id."""
    return encode(hashlib.sha256(_SALT + machine_id.strip().lower().encode("utf-8")).digest())


def _windows_machine_guid() -> str | None:
    if not config.IS_WINDOWS:
        return None
    try:
        import winreg

        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                             winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
        with key:
            value, _kind = winreg.QueryValueEx(key, "MachineGuid")
        return str(value) or None
    except OSError:
        log.warning("Windows' installation id could not be read; using a stored id")
        return None


def _fallback_id(folder: Path) -> str:
    path = folder / FALLBACK_FILE
    try:
        text = path.read_text(encoding="utf-8").strip()
        if text:
            return text
    except OSError:
        pass
    text = str(uuid.uuid4())
    try:
        folder.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, text)
    except OSError:
        log.warning("The stored machine id could not be saved")
    return text


def machine_code() -> str:
    """This PC's machine code."""
    return code_for(_windows_machine_guid() or _fallback_id(config.user_data_dir()))
