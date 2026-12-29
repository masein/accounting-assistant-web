"""A negative plain figure in Arabic or Persian reads with its minus first (#5): fmtNum and formatNum
isolate it left-to-right, as formatMoney does (#143), so «-9,392» no longer shows as «9,392-» in a
right-to-left cell. Runs the real functions in a blank page (no login needed)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LRI, PDI = "⁦", "⁩"
CORE = ["_uiIsPersian", "_uiIsRtl", "localDigits", "numLocale", "isolateSign", "fmtNum", "latinDigits"]
RUN = """([lang, values, plain]) => { currentLanguage = lang;
  return values.map(v => [formatNum(v), fmtNum(v, { maximumFractionDigits: 2 })].map(s => plain ? latinDigits(s) : s)); }"""


def _fn(src: str, name: str) -> str:
    return re.search(r"function " + name + r"\([^)]*\) \{[\s\S]*?\n    \}", src)[0]


@pytest.fixture()
def fmt(browser):
    core = (ROOT / "app/static/js/01-core.js").read_text(encoding="utf-8")
    ui = (ROOT / "app/static/js/03-ui.js").read_text(encoding="utf-8")
    code = "var currentLanguage = 'en';\n" + re.search(r"const _FA_DIGITS = .*;", core)[0] + "\n" \
        + "\n".join(_fn(core, n) for n in CORE) + "\n" + _fn(ui, "formatNum")
    page = browser.new_page()
    page.goto("about:blank")
    page.add_script_tag(content=code)
    yield lambda lang, values, plain=False: page.evaluate(RUN, [lang, values, plain])
    page.close()


def test_a_negative_figure_is_isolated_with_its_sign_first_in_arabic(fmt):
    assert fmt("ar", [-9392, -12.5, 9392]) == [
        [f"{LRI}-9,392{PDI}", f"{LRI}-9,392{PDI}"],
        [f"{LRI}-12.50{PDI}", f"{LRI}-12.5{PDI}"],
        ["9,392", "9,392"],
    ]


def test_a_negative_figure_is_isolated_with_the_persian_minus_in_persian(fmt):
    assert fmt("fa", [-9392, -12.5, 9392]) == [
        [f"{LRI}−۹٬۳۹۲{PDI}", f"{LRI}−۹٬۳۹۲{PDI}"],
        [f"{LRI}−۱۲٫۵۰{PDI}", f"{LRI}−۱۲٫۵{PDI}"],
        ["۹٬۳۹۲", "۹٬۳۹۲"],
    ]


def test_left_to_right_pages_are_unchanged(fmt):
    assert fmt("en", [-9392, -12.5, 0]) == [["-9,392", "-9,392"], ["-12.50", "-12.5"], ["0", "0"]]


def test_an_export_turns_the_isolated_figure_back_into_plain_text(fmt):
    # _exportTableFromEl writes each cell through latinDigits: a spreadsheet gets «-9,392»
    assert fmt("fa", [-9392], plain=True) == [["-9,392", "-9,392"]]
    assert fmt("ar", [-9392], plain=True) == [["-9,392", "-9,392"]]
