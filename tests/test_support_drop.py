"""Support panel: a file dropped on it is attached, and the accepted formats are said (#134).

The paperclip worked but a file dragged onto the support panel did nothing: 15b-support.js had no
dragover/drop handler (the AI chat has one), and nothing said that only PNG/JPEG/WebP pictures and PDFs are
taken. The browser test is tests_e2e/test_support_drop.py."""
from __future__ import annotations

import re
from pathlib import Path

from app.api.support import _SUPPORT_TYPES
from tests.i18n_source import pack_values

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
JS = (STATIC / "js" / "15b-support.js").read_text(encoding="utf-8")
HTML = (STATIC / "index.html").read_text(encoding="utf-8")


def test_the_panel_takes_a_dropped_file_like_the_paperclip():
    for event in ("dragenter", "dragover"):
        assert f"'{event}'" in JS, event
    assert "panel.addEventListener('drop'" in JS
    drop = JS.split("panel.addEventListener('drop'", 1)[1].split("});", 1)[0]
    assert "e.preventDefault()" in drop and "dataTransfer.files" in drop
    # a dropped file goes through the same upload as the paperclip's
    assert "attachFile(f)" in drop
    change = JS.split("fileInput.addEventListener('change'", 1)[1].split("});", 1)[0]
    assert "attachFile(" in change


def test_the_accepted_formats_are_the_servers_and_are_said_in_every_language():
    types = re.search(r"const TYPES = \[([^\]]*)\]", JS)
    assert types and set(re.findall(r"'([^']+)'", types.group(1))) == set(_SUPPORT_TYPES)
    assert "t('supportFormats')" in JS                                     # a refused file says why
    attach = re.search(r'<button[^>]*id="support-attach"[^>]*>', HTML).group(0)
    assert 'data-i18n-title="supportFormats"' in attach                     # the paperclip's hint
    values = pack_values()
    for lang in ("en", "fa", "es", "ar"):
        text = values[lang].get("supportFormats", "")
        for fmt in ("PNG", "JPEG", "WebP", "PDF"):
            assert fmt in text, (lang, text)
    assert re.search(r"[؀-ۿ]", values["fa"]["supportFormats"])
    assert re.search(r"[؀-ۿ]", values["ar"]["supportFormats"])
