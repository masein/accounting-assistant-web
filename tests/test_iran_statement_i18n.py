"""Issue #18: the Iranian statements speak the UI's language.

The tables drawn by ``renderIranStatementTable`` / ``renderIranEquityMatrix``
(app/static/js/07-chat-reports.js) used ``label_fa`` and Persian headings for
every language, while the charts beside them fell back to ``label_en`` — an es
(or ar, en) user saw Persian rows next to English legends. Now the table, its
frame and the charts follow one rule: Persian for a Persian UI, English for
every other language, and every heading comes from ``t()`` in all four packs."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.i18n_source import PACKS

JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"
REPORTS = (JS / "07-chat-reports.js").read_text(encoding="utf-8")
UI = (JS / "03-ui.js").read_text(encoding="utf-8")
PERSIAN = re.compile(r"[؀-ۿ]")


def _function(src: str, name: str) -> str:
    start = src.index(f"function {name}(")
    depth, i = 0, src.index("{", start)
    while True:
        ch = src[i]
        depth += ch == "{"
        depth -= ch == "}"
        if depth == 0:
            return src[start:i + 1]
        i += 1


def _code(fn: str) -> str:
    # comments may explain the Persian template; only the code is drawn
    return re.sub(r"//[^\n]*", "", fn)


RENDERERS = ("renderIranStatementTable", "renderIranEquityMatrix")
KEYS = (
    "iranStmtTitleIncome", "iranStmtTitleBalanceSheet", "iranStmtTitleChangesInEquity",
    "iranStmtTitleComprehensiveIncome", "iranStmtTitleCashFlow", "iranStmtDescription", "iranStmtAsAt",
    "iranStmtPeriodEnded", "iranStmtRestatedAsAt", "iranStmtChangePct", "iranStmtTotal",
    "iranStmtPeriodAndNote", "iranAllAmountsIn", "iranUnitIRR", "iranUnitIRT",
)


@pytest.mark.parametrize("name", RENDERERS)
def test_the_tables_draw_no_persian_literal(name):
    code = _code(_function(REPORTS, name))
    assert not PERSIAN.search(code), PERSIAN.findall(code)[:20]
    assert 'dir="rtl"' not in code, "the page's direction, not a forced RTL"


@pytest.mark.parametrize("name", RENDERERS)
def test_the_tables_pick_the_label_for_the_ui_language(name):
    code = _code(_function(REPORTS, name))
    assert "label_fa" not in code, "a row or column label read in Persian whatever the language"
    assert "iranLabel(" in code


def test_the_label_rule_is_the_charts_rule():
    helper = _code(_function(REPORTS, "iranLabel"))
    assert "currentLanguage === 'fa' ? o.label_fa : o.label_en" in helper
    # the charts and the what-changed drill-down follow the same rule
    manager = (JS / "05-reports-manager.js").read_text(encoding="utf-8")
    assert "(_fa ? r.label_fa : r.label_en)" in manager
    assert "currentLanguage !== 'fa' && row.label_en ? row.label_en : row.label_fa" in manager


def test_the_amounts_note_is_translated():
    note = _code(_function(UI, "iranAmountsNote"))
    assert not PERSIAN.search(note)
    assert "tf('iranAllAmountsIn'" in note


def _value(lang: str, key: str) -> str:
    src = PACKS[lang].read_text(encoding="utf-8")
    found = re.findall(r"^        " + re.escape(key) + r": \"((?:[^\"\\]|\\.)*)\",$", src, re.M)
    assert len(found) == 1, f"{lang}.{key}: {len(found)}"
    return found[0]


@pytest.mark.parametrize("key", KEYS)
def test_every_key_is_in_all_four_packs(key):
    values = {lang: _value(lang, key) for lang in PACKS}
    assert all(values.values()), values
    assert PERSIAN.search(values["fa"]) and PERSIAN.search(values["ar"]), values
    assert not PERSIAN.search(values["en"]) and not PERSIAN.search(values["es"]), values
    used = re.findall(r"'" + re.escape(key) + r"'", _code(REPORTS + UI))
    assert used, f"{key} is never drawn"


def test_persian_keeps_the_statutory_wording():
    assert _value("fa", "iranStmtTitleBalanceSheet") == "صورت وضعیت مالی"
    assert _value("fa", "iranStmtDescription") == "شرح"
    assert _value("fa", "iranAllAmountsIn") == "کلیه مبالغ به {unit} است"


@pytest.mark.parametrize("path", (
    "income-statement", "balance-sheet", "changes-in-equity", "comprehensive-income", "cash-flow",
))
def test_every_statement_row_has_an_english_label(auth_client, path):
    """The English fallback is only as good as the rows that carry ``label_en``."""
    resp = auth_client.get(f"/manager-reports/financial/iran/{path}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    labelled = list(body.get("rows") or []) + list(body.get("components") or [])
    for section in body.get("sections") or []:
        if isinstance(section, dict):
            labelled += [section] + list(section.get("rows") or [])
    assert labelled
    missing = [r.get("key") for r in labelled if r.get("label_fa") and not r.get("label_en")]
    assert not missing, missing
