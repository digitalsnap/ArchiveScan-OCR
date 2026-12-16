"""Milestone 1 checks: samples, file helpers and path resolution."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from PIL import Image

from app import config
from app.fsutil import (
    TMP_MARKER,
    atomic_path,
    atomic_write_text,
    remove_stale_temp_files,
    safe_name,
    sha256_file,
)

SAMPLE_TYPES = {"clean", "rotated", "noisy", "faded", "twocolumn", "border", "table", "logo",
                "banner"}


def test_samples_cover_every_type_and_language(manifest: list[dict[str, str]]) -> None:
    assert len(manifest) >= 20
    assert {m["type"] for m in manifest} == SAMPLE_TYPES
    assert {"eng", "fil"} <= {m["language"] for m in manifest}


def test_every_sample_has_300dpi_image_and_truth(samples_dir: Path, manifest) -> None:
    for entry in manifest:
        image = Image.open(samples_dir / entry["file"])
        dpi = image.info.get("dpi", (0, 0))
        assert round(float(dpi[0])) == 300, entry["file"]
        truth = (samples_dir / entry["truth"]).read_text(encoding="utf-8")
        assert len(truth.split()) > 20, entry["truth"]


def test_atomic_write_replaces_and_leaves_no_temp(tmp_path: Path) -> None:
    target = tmp_path / "out.txt"
    atomic_write_text(target, "first")
    atomic_write_text(target, "second")
    assert target.read_text(encoding="utf-8") == "second"
    assert not list(tmp_path.glob(f"{TMP_MARKER}*"))


def test_atomic_path_keeps_old_file_when_write_fails(tmp_path: Path) -> None:
    target = tmp_path / "keep.txt"
    target.write_text("original", encoding="utf-8")
    with pytest.raises(RuntimeError), atomic_path(target) as tmp:
        tmp.write_text("half written", encoding="utf-8")
        raise RuntimeError("simulated crash")
    assert target.read_text(encoding="utf-8") == "original"
    assert not list(tmp_path.glob(f"{TMP_MARKER}*"))


def test_remove_stale_temp_files_only_touches_our_marker(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    stale = tmp_path / "sub" / f"{TMP_MARKER}abcd1234-x.docx"
    stale.write_bytes(b"partial")
    keep = tmp_path / "sub" / "x.docx"
    keep.write_bytes(b"real")
    assert remove_stale_temp_files(tmp_path) == 1
    assert keep.exists() and not stale.exists()


def test_temp_files_of_work_still_going_on_are_left(tmp_path: Path) -> None:
    old, new = (tmp_path / f"{TMP_MARKER}{n}-x.docx" for n in ("old", "new"))
    for path in (old, new):
        path.write_bytes(b"partial")
    os.utime(old, (1_000_000, 1_000_000))
    assert remove_stale_temp_files(tmp_path, before=2_000_000) == 1
    assert new.exists() and not old.exists()


def test_sha256_matches_known_value(tmp_path: Path) -> None:
    path = tmp_path / "abc.bin"
    path.write_bytes(b"abc")
    assert sha256_file(path) == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("LCR/2024/0123", "LCR-2024-0123"),
        ('Title: "Deed" <copy>?', "Title- -Deed- -copy-"),
        ("CON", "untitled"),
        ("   ", "untitled"),
        ("Bayan ng Parañaque", "Bayan ng Parañaque"),
    ],
)
def test_safe_name(raw: str, expected: str) -> None:
    assert safe_name(raw) == expected


def test_bootstrap_config_round_trip(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ARCHIVESCAN_HOME", str(tmp_path))
    monkeypatch.delenv("ARCHIVESCAN_ARCHIVE_ROOT", raising=False)
    cfg = config.BootstrapConfig.load()
    assert cfg.archive_path == config.default_archive_root()
    cfg.archive_root = str(tmp_path / "archive")
    cfg.ui_language = "fil"
    cfg.save()
    again = config.BootstrapConfig.load()
    assert again.archive_path == tmp_path / "archive"
    assert again.ui_language == "fil"
    assert again.db_path.name == config.DB_FILE


def test_migrations_and_resources_resolve_from_repo() -> None:
    assert config.bundle_root() == Path(__file__).resolve().parents[2]
    assert config.resources_dir().name == "resources"
