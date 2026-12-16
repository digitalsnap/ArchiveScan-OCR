"""Licence files: what they hold, how they are signed and how the program reads them.

A licence file is a small JSON text::

    {"format": "archivescan-licence", "version": 1, "key": 1,
     "data": "<base64 of the licence JSON>", "signature": "<base64 Ed25519 signature>"}

The signature covers the exact bytes inside ``data``, so nothing has to be re-encoded
before checking it. ``key`` says which of the trusted public keys (``keys.py``) signed it,
so a key can be replaced in a later release without breaking licences already sold.

The licence JSON names the customer, the plan, how many PCs it covers, the machine codes of
those PCs, and its first and last day (inclusive). A changed letter anywhere breaks the
signature.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.licensing import ed25519
from app.licensing.machine import normalise_code

FORMAT = "archivescan-licence"
FORMAT_VERSION = 1
FILE_SUFFIX = ".lic"
MAX_FILE_BYTES = 64 * 1024
MAX_PCS = 1000
MAX_TEXT = 200
LAST_YEAR = 2100  # later last days are typing mistakes (and dates end at the year 9999)


class LicenceFileError(ValueError):
    """The file is not a licence this program accepts; ``code`` says why:

    ``licence_damaged`` (not a licence, or changed), ``licence_signature`` (signature does
    not match), ``licence_unknown_key`` (signed with a key this version does not trust),
    ``licence_too_new`` (made for a newer version of the program).
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Licence:
    """A licence whose signature has been checked."""

    licence_id: str
    customer: str
    plan: str
    pcs: int
    machines: tuple[str, ...]
    starts: dt.date
    ends: dt.date          # last day it covers
    issued: str
    key_id: int
    text: str              # the file, exactly as read

    def covers(self, machine_code: str) -> bool:
        """True when this licence names the PC with ``machine_code``."""
        return normalise_code(machine_code) in self.machines

    def audit_details(self) -> dict[str, Any]:
        """What the audit log keeps: no customer name (it can be a person's name)."""
        return {"licence_id": self.licence_id, "plan": self.plan, "pcs": self.pcs,
                "starts": self.starts.isoformat(), "ends": self.ends.isoformat()}


def _b64(text: object) -> bytes:
    if not isinstance(text, str):
        raise LicenceFileError("licence_damaged")
    try:
        return base64.b64decode(text.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError) as exc:
        raise LicenceFileError("licence_damaged") from exc


def _text(data: Mapping[str, Any], name: str) -> str:
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT:
        raise LicenceFileError("licence_damaged")
    return value.strip()


def _date(data: Mapping[str, Any], name: str) -> dt.date:
    try:
        return dt.date.fromisoformat(_text(data, name))
    except ValueError as exc:
        raise LicenceFileError("licence_damaged") from exc


def _payload(raw: bytes, key_id: int, text: str) -> Licence:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise LicenceFileError("licence_damaged") from exc
    if not isinstance(data, dict):
        raise LicenceFileError("licence_damaged")
    pcs = data.get("pcs")
    machines = data.get("machines")
    if not isinstance(pcs, int) or isinstance(pcs, bool) or not 1 <= pcs <= MAX_PCS:
        raise LicenceFileError("licence_damaged")
    if not isinstance(machines, list) or not 1 <= len(machines) <= pcs:
        raise LicenceFileError("licence_damaged")
    codes = tuple(normalise_code(m) if isinstance(m, str) else "" for m in machines)
    if not all(codes):
        raise LicenceFileError("licence_damaged")
    starts, ends = _date(data, "starts"), _date(data, "ends")
    if ends < starts or ends.year > LAST_YEAR:
        raise LicenceFileError("licence_damaged")
    return Licence(licence_id=_text(data, "licence_id"), customer=_text(data, "customer"),
                   plan=_text(data, "plan"), pcs=pcs, machines=codes, starts=starts,
                   ends=ends, issued=_text(data, "issued"), key_id=key_id, text=text)


def read_licence(text: str, trusted: Mapping[int, bytes]) -> Licence:
    """Check a licence file's signature and return what it says.

    Raises :class:`LicenceFileError` when the file is not a licence, was changed, or was
    signed with a key not in ``trusted``.
    """
    if len(text.encode("utf-8", "replace")) > MAX_FILE_BYTES:
        raise LicenceFileError("licence_damaged")
    try:
        outer = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise LicenceFileError("licence_damaged") from exc
    if not isinstance(outer, dict) or outer.get("format") != FORMAT:
        raise LicenceFileError("licence_damaged")
    version, key_id = outer.get("version"), outer.get("key")
    if not isinstance(version, int) or not isinstance(key_id, int):
        raise LicenceFileError("licence_damaged")
    if version > FORMAT_VERSION:
        raise LicenceFileError("licence_too_new")
    raw, signature = _b64(outer.get("data")), _b64(outer.get("signature"))
    public = trusted.get(key_id)
    if public is None:
        raise LicenceFileError("licence_unknown_key")
    if not ed25519.verify(public, raw, signature):
        raise LicenceFileError("licence_signature")
    return _payload(raw, key_id, text)


def make_licence_text(payload: Mapping[str, Any], private_key: bytes, key_id: int) -> str:
    """Sign ``payload`` (the licence JSON as a dict) and return the licence file's text.

    Used by ``tools/licence_tool.py`` and the tests; the program never signs.
    """
    raw = json.dumps(dict(payload), ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    signature = ed25519.sign(private_key, raw)
    outer = {"format": FORMAT, "version": FORMAT_VERSION, "key": key_id,
             "data": base64.b64encode(raw).decode("ascii"),
             "signature": base64.b64encode(signature).decode("ascii")}
    return json.dumps(outer, indent=2) + "\n"
