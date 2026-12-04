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
