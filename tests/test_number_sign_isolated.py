"""A negative plain figure in Arabic or Persian reads with its minus first (#5).

In a right-to-left line a bare «-9,392» shows as «9,392-», so a loss reads like a
profit. formatMoney isolates the sign (#143); the two plain number formatters,
fmtNum (01-core.js) and formatNum (03-ui.js), go through isolateSign for the same
«⁦-9,392⁩» / fa «⁦−۹٬۳۹۲⁩». The behaviour itself is checked in a browser
(tests_e2e/test_number_sign_isolated.py): the gate's test image has no JavaScript engine."""
from __future__ import annotations

import re
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"


def _body(src: str, name: str) -> str:
    m = re.search(r"function " + name + r"\([^)]*\) \{[\s\S]*?\n    \}", src)
    assert m, f"function {name} not found"
    return m[0]


def test_both_plain_number_formatters_isolate_a_negative_sign():
    core = (JS / "01-core.js").read_text(encoding="utf-8")
    ui = (JS / "03-ui.js").read_text(encoding="utf-8")
    helper = _body(core, "isolateSign")
    assert "\\u2066" in helper and "\\u2069" in helper and "_uiIsRtl()" in helper
    assert "return isolateSign(" in _body(core, "fmtNum")
    assert "return isolateSign(" in _body(ui, "formatNum")
