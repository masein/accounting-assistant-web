"""The bell's reminder form and the support drawer (#58): every control in each form has one height, Add is only
as wide as its label, and Send and the clip take the message box's height, in every language (the cause did not
depend on the text direction). This is a quick check of the rules; the browser check of the layout itself, in
fa, ar, en and es, is tests_e2e/test_form_controls_alignment.py."""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
CSS = (STATIC / "css" / "app.css").read_text(encoding="utf-8")


def _decl(selector: str) -> dict[str, str]:
    """The declarations of every top-level rule whose selector list has exactly `selector`, later ones winning."""
    css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    out: dict[str, str] = {}
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if selector in [s.strip() for s in sel.split(",")]:
            for d in body.split(";"):
                if ":" in d:
                    k, v = d.split(":", 1)
                    out[k.strip()] = v.strip()
    return out


def test_the_reminder_form_is_one_grid_of_controls_of_one_height():
    form = HTML[HTML.index('class="rem-form"'):]
    form = form[:form.index("</div>")]
    for control in ('id="rem-new-title"', 'id="rem-new-date"', 'id="rem-new-repeat"', 'id="rem-new-add"'):
        assert control in form, control
    for child in ("input", "select", ".jdate", ".btn"):
        d = _decl(f".rem-form > {child}")
        assert (d.get("height"), d.get("min-height"), d.get("margin")) == ("38px", "38px", "0"), (child, d)
    assert _decl(".rem-form > .btn").get("justify-self") == "start"                 # sized to its label


def test_send_and_the_clip_take_the_message_box_height():
    assert _decl(".support-compose").get("align-items") == "stretch"
    for child in (".icon-btn", ".btn"):
        d = _decl(f".support-compose > {child}")
        assert (d.get("height"), d.get("min-height")) == ("auto", "0"), (child, d)
