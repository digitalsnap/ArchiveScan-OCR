"""The version lives in one place and every release has a changelog entry."""

from __future__ import annotations

import re
from pathlib import Path

import app

ROOT = Path(__file__).resolve().parents[2]


def test_version_is_three_numbers() -> None:
    """The .exe version details need plain X.Y.Z (see build/archivescan.spec)."""
    assert re.fullmatch(r"\d+\.\d+\.\d+", app.__version__)


def test_pyproject_reads_the_app_version() -> None:
    """pyproject.toml takes the version from app.__version__ instead of its own copy."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'dynamic = ["version"]' in text
    assert 'version = { attr = "app.__version__" }' in text
    assert not re.search(r'^version = "', text, re.MULTILINE)


def test_changelog_starts_with_this_version() -> None:
    """Bumping the version means writing what changed, newest entry first."""
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    first = re.search(r"^## (\d+\.\d+\.\d+) \(\d{4}-\d{2}-\d{2}\)$", text, re.MULTILINE)
    assert first is not None
    assert first.group(1) == app.__version__
