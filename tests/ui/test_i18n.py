"""Filipino UI strings: present, loadable, placeholders intact, marked for review."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QMessageBox

from app import config
from app.main import install_translator
from app.ui.messages import message_for, status_label

pytestmark = pytest.mark.ui
TS = config.resources_dir() / "i18n" / "archivescan_fil.ts"
PLACEHOLDER = re.compile(r"\{[a-z_]+\}")


def _messages():
    return list(ET.parse(TS).getroot().iter("message"))


def test_every_translation_keeps_placeholders() -> None:
    for message in _messages():
        source = message.findtext("source") or ""
        text = message.find("translation").text or ""
        if text:
            assert sorted(PLACEHOLDER.findall(text)) == sorted(PLACEHOLDER.findall(source)), source


def test_every_string_has_filipino_text_and_no_stale_entries() -> None:
    messages = _messages()
    translated = [m for m in messages if (m.find("translation").text or "").strip()]
    assert len(translated) == len(messages), "run python tools/i18n.py all"
    # Drafts stay "unfinished" (needs review) until a native speaker finishes them in Linguist;
    # "obsolete"/"vanished" would mean the .ts was not refreshed after code changes.
    assert all(m.find("translation").get("type") in (None, "unfinished") for m in translated)


def test_filipino_translator_changes_the_ui(qapp) -> None:
    translator = install_translator(qapp, "fil")
    assert translator is not None, "archivescan_fil.qm missing: run python tools/i18n.py all"
    try:
        assert status_label("needs_review") == "Kailangang suriin"
        assert message_for("password_too_short", minimum=8).startswith("Dapat may")
        assert QCoreApplication.translate("MainWindow", "Work queue") == "Pila ng trabaho"
        box = QMessageBox()
        box.setStandardButtons(QMessageBox.StandardButton.Cancel)
        assert box.button(QMessageBox.StandardButton.Cancel).text() == "Kanselahin"
    finally:
        qapp.removeTranslator(translator)
    assert status_label("needs_review") == "Needs review"


def test_english_needs_no_translator(qapp) -> None:
    assert install_translator(qapp, "en") is None
