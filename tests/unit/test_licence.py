"""Subscription licences: signatures, licence files, the trial, the end date, read-only mode."""

from __future__ import annotations

import base64
import datetime as dt
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.data.models import RecordStatus
from app.licensing import ed25519
from app.licensing.licence import LicenceFileError, make_licence_text, read_licence
from app.licensing.machine import code_for, encode, normalise_code
from app.services.audit import AuditAction, list_audit
from app.services.document_service import RecordMetadata
from app.services.errors import PermissionDeniedError, ValidationError
from app.services.folder_watch import SETTLE_S, FolderWatch, FolderWatcher
from app.services.licence_service import (
    GRACE_DAYS,
    TRIAL_DAYS,
    LicenceError,
    LicenceService,
    LicenceState,
)
from app.services.page_service import PageEdit
from tests.conftest import make_users
from tests.form_photo import font
from tools import licence_tool

# RFC 8032 section 7.1, tests 1 to 3: private key, public key, message, signature
RFC8032 = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39"
     "701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f36"
     "13d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f7"
     "60984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]
SEED = bytes(range(32))           # the tests' own signing key, never a real one
KEY_ID = 7
TRUSTED = {KEY_ID: ed25519.public_key(SEED)}
HERE = "71P0-1PKQ-QMGM-W9VT"
OTHER = "0000-1111-2222-3333"
DAY0 = dt.date(2027, 1, 4)


class Clock:
    """A clock the test moves by whole days (noon UTC, the same date in Manila)."""

    def __init__(self, day: dt.date = DAY0) -> None:
        self.day = day

    def __call__(self) -> dt.datetime:
        return dt.datetime.combine(self.day, dt.time(12), tzinfo=dt.UTC)

    def advance(self, days: int) -> None:
        self.day += dt.timedelta(days=days)


def _payload(**changes: object) -> dict[str, object]:
    data: dict[str, object] = {
        "licence_id": "4f1c2a5e-0000-4000-8000-000000000001", "customer": "Sample Office",
        "plan": "Office", "pcs": 2, "machines": [HERE], "starts": "2027-01-01",
        "ends": "2027-12-31", "issued": "2026-12-20T00:00:00+00:00"}
    data.update(changes)
    return data


def _licence(**changes: object) -> str:
    return make_licence_text(_payload(**changes), SEED, KEY_ID)


def _service(services, tmp_path: Path, clock: Clock, machine: str = HERE,
             state: str = "licence-state.json") -> LicenceService:
    licence = LicenceService(services.db, clock=clock, machine=lambda: machine,
                             trusted=TRUSTED, state_file=tmp_path / state)
    services.licence = licence
    services.documents.licence = licence
    return licence


def _scan(path: Path, text: str = "Barangay Clearance") -> Path:
    page = Image.new("L", (1400, 400), 255)
    ImageDraw.Draw(page).text((40, 40), text, fill=0, font=font(40))
    path.parent.mkdir(parents=True, exist_ok=True)
    page.save(path, dpi=(300, 300))
    return path


# --------------------------------------------------------------------------- signatures
@pytest.mark.parametrize(("seed", "public", "message", "signature"), RFC8032)
def test_ed25519_matches_rfc8032(seed: str, public: str, message: str, signature: str) -> None:
    sk, pk, msg, sig = (bytes.fromhex(v) for v in (seed, public, message, signature))
    assert ed25519.public_key(sk) == pk
    assert ed25519.sign(sk, msg) == sig
    assert ed25519.verify(pk, msg, sig)
    assert not ed25519.verify(pk, msg + b"!", sig)
    assert not ed25519.verify(pk, msg, sig[:-1] + bytes([sig[-1] ^ 1]))
    assert not ed25519.verify(pk, msg, sig[:5] + bytes([sig[5] ^ 1]) + sig[6:])


def test_ed25519_rejects_malformed_input() -> None:
    sk, pk, _, sig = (bytes.fromhex(v) for v in RFC8032[0])
    assert not ed25519.verify(pk[:31], b"", sig)
    assert not ed25519.verify(pk, b"", sig[:63])
    big_s = sig[:32] + (int.from_bytes(sig[32:], "little") + ed25519.L).to_bytes(32, "little")
    assert not ed25519.verify(pk, b"", big_s)     # S must be below the group order
    assert not ed25519.verify(b"\xff" * 32, b"", sig)
    with pytest.raises(ValueError):
        ed25519.sign(sk[:16], b"")


# --------------------------------------------------------------------------- machine codes
def test_machine_codes_are_short_stable_and_forgiving() -> None:
    code = code_for("1b4e28ba-2fa1-11d2-883f-0016d3cca427")
    assert code == code_for(" 1B4E28BA-2FA1-11D2-883F-0016D3CCA427 ")
    assert len(code) == 19 and code.count("-") == 3
    assert code != code_for("1b4e28ba-2fa1-11d2-883f-0016d3cca428")
    assert encode(bytes(10)) == "0000-0000-0000-0000"
    assert normalise_code(code.lower().replace("-", " ")) == code
    assert normalise_code("oooo-iiii-llll-0000") == "0000-1111-1111-0000"
    assert normalise_code("ABCD-EFGH") == "" and normalise_code("UUUU-UUUU-UUUU-UUUU") == ""


# --------------------------------------------------------------------------- licence files
def test_a_licence_file_reads_back_exactly() -> None:
    licence = read_licence(_licence(machines=[HERE.lower(), OTHER]), TRUSTED)
    assert licence.customer == "Sample Office" and licence.pcs == 2
    assert licence.machines == (HERE, OTHER) and licence.covers(HERE.replace("-", ""))
    assert licence.starts == dt.date(2027, 1, 1) and licence.ends == dt.date(2027, 12, 31)
    assert "customer" not in licence.audit_details()
    assert not licence.covers("ZZZZ-ZZZZ-ZZZZ-ZZZZ")


def _reason(text: str) -> str:
    with pytest.raises(LicenceFileError) as caught:
        read_licence(text, TRUSTED)
    return caught.value.code


def test_changed_or_foreign_licence_files_are_refused() -> None:
    outer = json.loads(_licence())
    longer = dict(outer, data=base64.b64encode(json.dumps(_payload(
        ends="2099-12-31")).encode()).decode())
    assert _reason(json.dumps(longer)) == "licence_signature"      # end date pushed out
    assert _reason(json.dumps(dict(outer, key=99))) == "licence_unknown_key"
    assert _reason(json.dumps(dict(outer, version=2))) == "licence_too_new"
    assert _reason("not a licence") == "licence_damaged"
    assert _reason(json.dumps(dict(outer, data="%%%"))) == "licence_damaged"
    other_key = make_licence_text(_payload(), bytes(32), KEY_ID)    # someone else's key
    assert _reason(other_key) == "licence_signature"
    assert _reason(_licence(pcs=1, machines=[HERE, OTHER])) == "licence_damaged"
    assert _reason(_licence(ends="2026-12-31")) == "licence_damaged"
    assert _reason(_licence(machines=["not-a-code"])) == "licence_damaged"


# --------------------------------------------------------------------------- the rules
def test_the_trial_runs_thirty_days_then_only_reading_stops(fake_services, tmp_path) -> None:
    clock = Clock()
    licence = _service(fake_services, tmp_path, clock)
    status = licence.status()
    assert status.state == LicenceState.TRIAL and status.days_left == TRIAL_DAYS
    assert status.trial_ends == DAY0 + dt.timedelta(days=TRIAL_DAYS - 1)
    clock.advance(TRIAL_DAYS - 1)
    assert licence.status(fresh=True).days_left == 1 and licence.allows_new_work()
    clock.advance(1)
    status = licence.status(fresh=True)
    assert status.state == LicenceState.TRIAL_ENDED and not status.allows_new_work
    with pytest.raises(LicenceError) as caught:
        licence.check_new_work()
    assert caught.value.code == "trial_ended"


def test_a_clock_set_back_does_not_bring_the_trial_back(fake_services, tmp_path) -> None:
    clock = Clock()
    licence = _service(fake_services, tmp_path, clock)
    licence.status()
    clock.advance(TRIAL_DAYS + 5)
    assert licence.status(fresh=True).state == LicenceState.TRIAL_ENDED
    clock.advance(-(TRIAL_DAYS + 3))
    status = licence.status(fresh=True)
    assert status.state == LicenceState.TRIAL_ENDED and status.clock_behind
    assert status.today == DAY0 + dt.timedelta(days=TRIAL_DAYS + 5)


def test_the_trial_start_survives_a_new_archive_or_a_lost_file(make_services,
                                                                tmp_path) -> None:
    from tests.fakes import FakeEngine

    clock = Clock()
    first = make_services(FakeEngine, "first")
    _service(first, tmp_path, clock).status()
    clock.advance(TRIAL_DAYS)
    second = make_services(FakeEngine, "second")         # a fresh archive on the same PC
    assert _service(second, tmp_path, clock).status().state == LicenceState.TRIAL_ENDED
    (tmp_path / "licence-state.json").unlink()            # the user file deleted
    assert _service(first, tmp_path, clock).status().state == LicenceState.TRIAL_ENDED


def test_a_licence_covers_its_days_then_grace_then_read_only(fake_services, tmp_path) -> None:
    admin, encoder, _ = make_users(fake_services)
    clock = Clock()
    licence = _service(fake_services, tmp_path, clock)
    with pytest.raises(PermissionDeniedError):
        licence.install_text(encoder, _licence())
    licence.install_text(admin, _licence())
    licence.install_text(admin, _licence())               # twice is harmless
    assert len(licence.installed()) == 1
    status = licence.status()
    assert status.state == LicenceState.ACTIVE and not status.renewal_due
    assert status.days_left == (dt.date(2027, 12, 31) - DAY0).days + 1
    clock.day = dt.date(2027, 12, 2)
    status = licence.status(fresh=True)
    assert status.days_left == 30 and status.renewal_due and status.allows_new_work
    clock.day = dt.date(2028, 1, 1)
    status = licence.status(fresh=True)
    assert status.state == LicenceState.GRACE and status.allows_new_work
    assert status.days_left == GRACE_DAYS and status.grace_ends == dt.date(2028, 1, 14)
    clock.day = dt.date(2028, 1, 15)
    status = licence.status(fresh=True)
    assert status.state == LicenceState.EXPIRED and not status.allows_new_work
    with pytest.raises(LicenceError) as caught:
        licence.check_new_work()
    assert caught.value.code == "licence_ended"
    renewal = _licence(licence_id="4f1c2a5e-0000-4000-8000-000000000002",
                       starts="2028-01-01", ends="2028-12-31")
    licence.install_text(admin, renewal)
    status = licence.status(fresh=True)
    assert status.state == LicenceState.ACTIVE and status.licence is not None
    assert status.licence.ends == dt.date(2028, 12, 31)


def test_installing_is_audited_without_the_customer_name(fake_services, tmp_path) -> None:
    admin, _, _ = make_users(fake_services)
    licence = _service(fake_services, tmp_path, Clock())
    path = tmp_path / "office.lic"
    path.write_text(_licence(), encoding="utf-8")
    licence.install_file(admin, path)
    entry = next(e for e in list_audit(fake_services.db)
                 if e.action == AuditAction.LICENCE_INSTALL)
    assert entry.details["ends"] == "2027-12-31" and "Sample" not in json.dumps(entry.details)
    with fake_services.db.read() as conn:
        row = conn.execute("SELECT * FROM outbox WHERE entity_type = 'licence'").fetchone()
        assert row is not None and "Sample" not in row["payload"]


def test_licences_for_other_pcs_or_changed_files_do_not_count(fake_services, tmp_path) -> None:
    admin, _, _ = make_users(fake_services)
    clock = Clock()
    here = _service(fake_services, tmp_path, clock)
    with pytest.raises(ValidationError) as caught:
        here.install_text(admin, _licence(machines=[OTHER]))
    assert caught.value.code == "licence_other_pc" and caught.value.params["machine"] == HERE
    with pytest.raises(ValidationError) as caught:
        here.install_text(admin, "{}")
    assert caught.value.code == "licence_damaged"
    here.install_text(admin, _licence(machines=[HERE, OTHER]))
    # the same archive opened on a third PC (a shared drive): its own trial applies
    elsewhere = _service(fake_services, tmp_path, clock, machine="ZZZZ-ZZZZ-ZZZZ-ZZZZ",
                         state="third-pc.json")
    status = elsewhere.status()
    assert status.state == LicenceState.TRIAL and status.other_pc
    # an installed row changed by hand stops counting
    with fake_services.db.transaction() as conn:
        conn.execute("UPDATE licences SET content = replace(content, '\"key\": 7',"
                     " '\"key\": 8')")
    assert here.installed() == []
    assert here.status(fresh=True).state == LicenceState.TRIAL


def test_a_licence_that_has_not_started_yet_does_not_count(fake_services, tmp_path) -> None:
    admin, _, _ = make_users(fake_services)
    clock = Clock(dt.date(2026, 12, 20))
    licence = _service(fake_services, tmp_path, clock)
    licence.install_text(admin, _licence())
    assert licence.status().state == LicenceState.TRIAL
    clock.day = dt.date(2027, 1, 1)
    assert licence.status(fresh=True).state == LicenceState.ACTIVE


# --------------------------------------------------------------------------- read-only mode
def test_after_the_trial_records_stay_usable_but_no_new_scans(fake_services, tmp_path) -> None:
    services = fake_services
    admin, encoder, _ = make_users(services)
    clock = Clock()
    _service(services, tmp_path, clock)
    done = services.documents.import_record(encoder, [_scan(tmp_path / "a.png")],
                                            RecordMetadata(ref_no="LC-001"))
    waiting = services.documents.import_record(encoder, [_scan(tmp_path / "b.png")],
                                               RecordMetadata(ref_no="LC-002"))
    assert services.processing.process_record(done.id) == RecordStatus.NEEDS_REVIEW
    clock.advance(TRIAL_DAYS)
    services.licence.status(fresh=True)

    with pytest.raises(LicenceError) as caught:
        services.documents.import_record(encoder, [_scan(tmp_path / "c.png")],
                                         RecordMetadata(ref_no="LC-003"))
    assert caught.value.code == "trial_ended"
    with services.db.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 2
    # waiting records stay in the queue, unread
    assert services.processing.process_record(waiting.id) == RecordStatus.IMPORTED
    assert services.documents.get_record(waiting.id).status == RecordStatus.IMPORTED
    # pages that would need reading again are not changed
    pages = services.documents.pages(done.id)
    with pytest.raises(LicenceError):
        services.pages.apply(encoder, done.id, [PageEdit(pages[0].uuid, rotation=90)],
                             reread_ok=True)
    assert services.documents.pages(done.id)[0].user_rotation is None
    # what is already read can still be worked on
    record = services.documents.get_record(done.id)
    assert record.status == RecordStatus.NEEDS_REVIEW

    services.licence.install_text(admin, _licence())
    assert services.processing.process_record(waiting.id) == RecordStatus.NEEDS_REVIEW


def test_the_scanner_folder_keeps_scans_until_there_is_a_licence(fake_services,
                                                                 tmp_path) -> None:
    services = fake_services
    admin, encoder, _ = make_users(services)
    clock = Clock()
    licence = _service(services, tmp_path, clock)
    licence.status()                                  # the trial starts
    clock.advance(TRIAL_DAYS)
    licence.status(fresh=True)
    folder = tmp_path / "scanner"
    scan = _scan(folder / "scan-0001.png")
    ticks = {"now": 1000.0}
    watcher = FolderWatcher(services.documents, services.settings)
    watcher.set_folder(folder)
    watcher._watch = FolderWatch(folder, lambda: ticks["now"])
    problems: list[tuple[str, str]] = []
    watcher.problem.connect(lambda code, name: problems.append((code, name)))
    watcher._actor = encoder
    watcher.poll()
    for _ in range(3):
        ticks["now"] += SETTLE_S + 1
        assert watcher.poll() == []
    assert problems == [("trial_ended", "")] and scan.exists()   # said once, file kept
    licence.install_text(admin, _licence())
    ticks["now"] += SETTLE_S + 1
    assert len(watcher.poll()) == 1 and not scan.exists()


def test_open_archive_checks_the_licence(fake_services) -> None:
    assert fake_services.documents.licence is fake_services.licence
    assert fake_services.licence.status().allows_new_work


# --------------------------------------------------------------------------- owner's tool
def test_the_owner_tool_signs_licences_the_program_accepts(tmp_path, monkeypatch) -> None:
    key = tmp_path / "keys" / "key.json"
    line = licence_tool.keygen(key, 3)
    public = json.loads(key.read_text(encoding="utf-8"))["public"]
    assert line == f'    3: "{public}",'
    with pytest.raises(licence_tool.ToolError):
        licence_tool.keygen(key, 4)                                  # never overwritten
    with pytest.raises(licence_tool.ToolError):
        licence_tool.keygen(licence_tool.ROOT / "tests" / "_output" / "k.json", 4)
    payload = licence_tool.build_payload("Sample Office", "Office", 2, [HERE.lower()],
                                         dt.date(2027, 1, 31), dt.date(2028, 1, 30))
    out = tmp_path / "office.lic"
    assert "not in app/licensing/keys.py" in licence_tool.sign(key, payload, out)
    monkeypatch.setattr("app.licensing.keys.TRUSTED_KEYS", {3: public})
    licence = read_licence(out.read_text(encoding="utf-8"), {3: bytes.fromhex(public)})
    assert licence.machines == (HERE,) and licence.ends == dt.date(2028, 1, 30)
    assert "Sample Office" in licence_tool.describe(out.read_text(encoding="utf-8"))
    with pytest.raises(licence_tool.ToolError):
        licence_tool.build_payload("X", "Office", 1, [HERE, OTHER], DAY0, DAY0)
    assert licence_tool.add_months(dt.date(2027, 1, 31), 1) == dt.date(2027, 2, 28)
    assert licence_tool.add_months(dt.date(2027, 11, 15), 2) == dt.date(2028, 1, 15)


# --------------------------------------------------------------------------- found in review
def test_a_renewal_installed_early_extends_the_licence(fake_services, tmp_path: Path) -> None:
    admin, _encoder, _reviewer = make_users(fake_services)
    clock = Clock(dt.date(2027, 12, 20))
    licence = _service(fake_services, tmp_path, clock)
    licence.install_text(admin, _licence())
    assert licence.status(fresh=True).renewal_due
    licence.install_text(admin, _licence(
        licence_id="4f1c2a5e-0000-4000-8000-000000000002", starts="2028-01-01",
        ends="2028-12-31"))
    status = licence.status(fresh=True)
    assert status.covered_until == dt.date(2028, 12, 31) and not status.renewal_due
    clock.advance(20)  # the second one has taken over
    assert licence.status(fresh=True).state == LicenceState.ACTIVE


def test_a_licence_that_starts_later_is_mentioned(fake_services, tmp_path: Path) -> None:
    from app.ui.licence_dialog import explanation

    admin, _encoder, _reviewer = make_users(fake_services)
    clock = Clock()
    licence = _service(fake_services, tmp_path, clock)
    assert licence.status().state == LicenceState.TRIAL
    clock.advance(TRIAL_DAYS)
    licence.install_text(admin, _licence(starts="2027-03-01"))
    status = licence.status(fresh=True)
    assert status.state == LicenceState.TRIAL_ENDED and not status.allows_new_work
    assert "A licence that starts on 2027-03-01 is installed." in explanation(status)


def test_a_last_day_that_dates_cannot_reach_is_refused() -> None:
    with pytest.raises(LicenceFileError) as refused:
        read_licence(_licence(ends="9999-12-31"), TRUSTED)
    assert refused.value.code == "licence_damaged"


def test_a_file_nested_without_end_is_damaged() -> None:
    with pytest.raises(LicenceFileError) as refused:
        read_licence("[" * 60_000, TRUSTED)
    assert refused.value.code == "licence_damaged"


def test_the_first_run_note_does_not_promise_a_trial_that_is_over(
        fake_services, tmp_path: Path) -> None:
    from app.ui.licence_dialog import first_run_note

    clock = Clock()
    licence = _service(fake_services, tmp_path, clock)
    assert "starts today" in first_run_note(licence.status())
    clock.advance(10)
    assert "20 day(s) left" in first_run_note(licence.status(fresh=True))
    clock.advance(TRIAL_DAYS)
    ended = first_run_note(licence.status(fresh=True))
    assert "has ended" in ended and "starts today" not in ended
