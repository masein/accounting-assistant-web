"""The bell's reminder form and the support drawer in Persian and Arabic (#58): every control in each form has
one height, Add is only as wide as its label, and Send and the clip take the message box's height. The rules
are for right-to-left pages only: English and Spanish are left as they were. The browser check of the same
layout is tests_e2e/test_rtl_form_controls.py."""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
CSS = (STATIC / "css" / "app.css").read_text(encoding="utf-8")


def _rules(selector_part: str) -> dict[str, str]:
    """Every rule whose selector list mentions selector_part: {selector list: declarations}."""
    css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    return {sel.strip(): body.strip() for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
            if selector_part in sel}


def _decl(rules: dict[str, str], selector: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for sel, body in rules.items():
        if selector in [s.strip() for s in sel.split(",")]:
            for d in body.split(";"):
                if ":" in d:
                    k, v = d.split(":", 1)
                    out[k.strip()] = v.strip()
    return out


def test_the_reminder_form_is_one_grid_of_controls_of_one_height_in_rtl():
    form = HTML[HTML.index('class="rem-form"'):]
    form = form[:form.index("</div>")]
    for control in ('id="rem-new-title"', 'id="rem-new-date"', 'id="rem-new-repeat"', 'id="rem-new-add"'):
        assert control in form, control
    rules = _rules(".rem-form")
    assert rules and all(all(s.strip().startswith('html[dir="rtl"]') for s in sel.split(",")) for sel in rules), rules
    for child in ("input", "select", ".jdate", ".btn"):
        d = _decl(rules, f'html[dir="rtl"] .rem-form > {child}')
        assert (d.get("height"), d.get("min-height"), d.get("margin")) == ("38px", "38px", "0"), (child, d)
    assert _decl(rules, 'html[dir="rtl"] .rem-form > .btn').get("justify-self") == "start"     # sized to its label


def test_send_and_the_clip_take_the_message_box_height_in_rtl():
    rules = _rules(".support-compose")
    rtl = {sel: body for sel, body in rules.items() if 'dir="rtl"' in sel}
    assert all(all(s.strip().startswith('html[dir="rtl"]') for s in sel.split(",")) for sel in rtl), rtl
    assert _decl(rules, 'html[dir="rtl"] .support-compose').get("align-items") == "stretch"
    assert _decl(rules, 'html[dir="rtl"] .support-compose > textarea').get("margin") == "0"
    for child in (".icon-btn", ".btn"):
        d = _decl(rules, f'html[dir="rtl"] .support-compose > {child}')
        assert (d.get("height"), d.get("min-height")) == ("auto", "0"), (child, d)
    # left to right keeps its old bottom alignment
    assert _decl(rules, ".support-compose").get("align-items") == "flex-end"
