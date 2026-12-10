"""Make and check ArchiveScan licence files (the owner's tool; never shipped).

The signing key is the one secret of the licence system: whoever has it can make licences.
It is written only outside this repository. Keep it on your own PC and a backup (an
encrypted USB drive), never in e-mail, chat or a cloud folder shared with others.

    python tools/licence_tool.py keygen --out E:\\keys\\archivescan-key-1.json --key-id 1
    python tools/licence_tool.py machine-code
    python tools/licence_tool.py sign --key E:\\keys\\archivescan-key-1.json \\
        --customer "Municipality of Sample" --plan "Office" --pcs 3 \\
        --machine 71P0-1PKQ-QMGM-W9VT --machine ... --starts 2027-01-01 --months 12 \\
        --out E:\\licences\\sample-2027.lic
    python tools/licence_tool.py verify E:\\licences\\sample-2027.lic

keygen       makes a signing key and prints the line to add to app/licensing/keys.py.
machine-code prints this PC's machine code.
sign         writes a licence file for the listed machine codes.
verify       checks a licence file against the keys in app/licensing/keys.py and shows it.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import secrets
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.licensing import ed25519  # noqa: E402
from app.licensing.keys import TRUSTED_KEYS, trusted_keys  # noqa: E402
from app.licensing.licence import (  # noqa: E402
    FILE_SUFFIX,
    LicenceFileError,
    make_licence_text,
    read_licence,
)
from app.licensing.machine import machine_code, normalise_code  # noqa: E402

KEY_FORMAT = "archivescan-signing-key"


class ToolError(Exception):
    """A problem to print instead of a traceback."""


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
    except ValueError:
        return False
    return True


def _write_new(path: Path, text: str) -> None:
    if _inside(path, ROOT):
        raise ToolError(f"{path} is inside the program's folder; write it outside the "
                        "repository so it is never committed")
    if path.exists():
        raise ToolError(f"{path} already exists; choose another name")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(text)


# --------------------------------------------------------------------------- keys
def keygen(out: Path, key_id: int) -> str:
    """Write a new signing key to ``out``; returns the line for keys.py."""
    if key_id < 1:
        raise ToolError("--key-id must be 1 or more")
    if key_id in TRUSTED_KEYS:
        raise ToolError(f"key {key_id} is already in app/licensing/keys.py; use the next "
                        "number")
    seed = secrets.token_bytes(ed25519.KEY_BYTES)
    public = ed25519.public_key(seed).hex()
    data = {"format": KEY_FORMAT, "key": key_id, "seed": seed.hex(), "public": public,
            "made": dt.datetime.now(dt.UTC).isoformat(timespec="seconds")}
    _write_new(out, json.dumps(data, indent=2) + "\n")
    return f'    {key_id}: "{public}",'


def load_key(path: Path) -> tuple[int, bytes]:
    """Key number and private key from a file made by keygen."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") != KEY_FORMAT:
            raise ValueError
        key_id, seed = int(data["key"]), bytes.fromhex(data["seed"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ToolError(f"{path} is not a signing key made by this tool") from exc
    if len(seed) != ed25519.KEY_BYTES:
        raise ToolError(f"{path} is not a signing key made by this tool")
    return key_id, seed


# --------------------------------------------------------------------------- licences
def add_months(day: dt.date, months: int) -> dt.date:
    """The same day ``months`` later (the last day of the month when it has fewer days)."""
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    for last in (31, 30, 29, 28):
        try:
            return day.replace(year=year, month=month, day=min(day.day, last))
        except ValueError:
            continue
    raise ToolError("date out of range")


def build_payload(customer: str, plan: str, pcs: int, machines: list[str], starts: dt.date,
                  ends: dt.date, licence_id: str | None = None) -> dict[str, object]:
    """The licence JSON, checked."""
    codes = [normalise_code(code) for code in machines]
    bad = [given for given, code in zip(machines, codes, strict=True) if not code]
    if bad:
        raise ToolError(f"not machine codes: {', '.join(bad)}")
    if len(set(codes)) != len(codes):
        raise ToolError("a machine code is listed twice")
    if not codes:
        raise ToolError("list at least one --machine code")
    if pcs < len(codes):
        raise ToolError(f"--pcs {pcs} is fewer than the {len(codes)} machine codes listed")
    if ends < starts:
        raise ToolError("the licence ends before it starts")
    return {"licence_id": licence_id or str(uuid.uuid4()), "customer": customer.strip(),
            "plan": plan.strip(), "pcs": pcs, "machines": codes,
            "starts": starts.isoformat(), "ends": ends.isoformat(),
            "issued": dt.datetime.now(dt.UTC).isoformat(timespec="seconds")}


def sign(key_path: Path, payload: dict[str, object], out: Path) -> str:
    """Write the licence file; returns a warning ("" when none)."""
    key_id, seed = load_key(key_path)
    if out.suffix.lower() != FILE_SUFFIX:
        raise ToolError(f"name the licence file …{FILE_SUFFIX}")
    text = make_licence_text(payload, seed, key_id)
    _write_new(out, text)
    trusted = trusted_keys().get(key_id)
    if trusted != ed25519.public_key(seed):
        return (f"warning: key {key_id} is not in app/licensing/keys.py of this copy, so the "
                "program will not accept this licence until that key is added and released")
    return ""


def describe(text: str) -> str:
    """A licence file's contents, checked against the trusted keys."""
    try:
        licence = read_licence(text, trusted_keys())
    except LicenceFileError as exc:
        raise ToolError(f"not accepted: {exc.code}") from exc
    lines = [f"licence   {licence.licence_id}", f"customer  {licence.customer}",
             f"plan      {licence.plan}", f"pcs       {licence.pcs}",
             f"covers    {licence.starts.isoformat()} to {licence.ends.isoformat()}",
             f"issued    {licence.issued}", f"key       {licence.key_id}",
             *(f"machine   {code}" for code in licence.machines)]
    return "\n".join(lines)


# --------------------------------------------------------------------------- command line
def _date(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("use YYYY-MM-DD") from exc


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("keygen", help="make a signing key (outside the repository)")
    gen.add_argument("--out", type=Path, required=True)
    gen.add_argument("--key-id", type=int, required=True)
    sub.add_parser("machine-code", help="print this PC's machine code")
    make = sub.add_parser("sign", help="write a licence file")
    make.add_argument("--key", type=Path, required=True)
    make.add_argument("--customer", required=True)
    make.add_argument("--plan", required=True)
    make.add_argument("--pcs", type=int, required=True)
    make.add_argument("--machine", action="append", default=[], required=True)
    make.add_argument("--starts", type=_date, default=dt.date.today())
    until = make.add_mutually_exclusive_group(required=True)
    until.add_argument("--ends", type=_date, help="last day covered")
    until.add_argument("--months", type=int, help="length; ends the day before")
    make.add_argument("--licence-id", help="keep the id of the licence being changed")
    make.add_argument("--out", type=Path, required=True)
    check = sub.add_parser("verify", help="check a licence file")
    check.add_argument("file", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "keygen":
            line = keygen(args.out, args.key_id)
            print(f"Signing key written to {args.out}. Keep it secret and back it up.")
            print("Add this line to TRUSTED_KEYS in app/licensing/keys.py:")
            print(line)
        elif args.command == "machine-code":
            print(machine_code())
        elif args.command == "sign":
            ends = args.ends or add_months(args.starts, args.months) - dt.timedelta(days=1)
            payload = build_payload(args.customer, args.plan, args.pcs, args.machine,
                                    args.starts, ends, args.licence_id)
            warning = sign(args.key, payload, args.out)
            print(f"Licence written to {args.out}: {payload['starts']} to {payload['ends']}, "
                  f"{len(set(args.machine))} of {args.pcs} PC(s) listed.")
            if warning:
                print(warning)
        elif args.command == "verify":
            print(describe(args.file.read_text(encoding="utf-8-sig")))
    except (ToolError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
