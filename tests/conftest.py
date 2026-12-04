"""Shared pytest fixtures."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

# Keep tests away from the real %LOCALAPPDATA%\ArchiveScan and run Qt without a screen.
_TEST_HOME = Path(tempfile.mkdtemp(prefix="archivescan-test-home-"))
os.environ["ARCHIVESCAN_HOME"] = str(_TEST_HOME)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "tests" / "fixtures" / "samples"


@pytest.fixture(scope="session")
def samples_dir() -> Path:
    """Folder of synthetic scans; generated on first use if missing."""
    if not (SAMPLES / "manifest.json").is_file():
        sys.path.insert(0, str(ROOT / "tools"))
        import make_samples

        make_samples.generate(SAMPLES)
    return SAMPLES


@pytest.fixture(scope="session")
def manifest(samples_dir: Path) -> list[dict[str, str]]:
    """Entries of tests/fixtures/samples/manifest.json."""
    return json.loads((samples_dir / "manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def engine():
    """A working TesseractEngine with eng, fil and ceb, or skip the test."""
    from app.engine.ocr.base import EngineUnavailableError
    from app.engine.ocr.tesseract_engine import TesseractEngine

    try:
        eng = TesseractEngine()
        eng.version()
    except EngineUnavailableError:
        pytest.skip("Tesseract is not installed")
    missing = eng.check_languages("eng+fil+ceb")
    if missing:
        pytest.skip(f"Tesseract language data missing: {missing}")
    return eng


@pytest.fixture
def make_services(tmp_path: Path):
    """Factory: open a fresh archive in tmp_path with a given engine factory."""
    from app.services.container import open_archive

    def factory(engine_factory, name: str = "archive"):
        return open_archive(tmp_path / name, engine_factory=engine_factory)

    return factory


@pytest.fixture
def fake_services(make_services):
    """Services on a fresh archive with the deterministic FakeEngine."""
    from tests.fakes import FakeEngine

    return make_services(FakeEngine)


@pytest.fixture
def real_services(make_services, engine):
    """Services on a fresh archive with the real Tesseract engine."""
    return make_services(lambda: engine)


def make_users(services):
    """(admin, encoder, reviewer) accounts on an archive."""
    from app.data.models import Role

    admin = services.auth.create_first_admin("admin", "Records Administrator", "Admin#2024pass")
    encoder = services.auth.create_user(admin, "encoder1", "Encoder One", Role.ENCODER,
                                        "Encoder#2024")
    reviewer = services.auth.create_user(admin, "reviewer1", "Reviewer One", Role.REVIEWER,
                                         "Reviewer#2024")
    return admin, encoder, reviewer


ACCURACY_REPORT = pytest.StashKey[str]()


def pytest_terminal_summary(terminalreporter, exitstatus, config) -> None:
    """Print the OCR accuracy report (written by tests/accuracy) at the end of the run."""
    report = config.stash.get(ACCURACY_REPORT, None)
    if report:
        terminalreporter.write_sep("=", "OCR accuracy")
        terminalreporter.write_line(report)
