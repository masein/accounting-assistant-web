"""#48: the payroll page's statutory-rules block in Arabic and Persian. Each figure (a band's amount, a rate,
an amount with its currency code, the year) is its own left-to-right run, so the colons, «%» and «/» stay on
the right side of it; and a seeded rule set's law title is in the page's language, not the stored Persian
«قانون کار و بودجه ۱۴۰۵» or English "PAYE and National Insurance 2026/27". (The gate has no JS engine:
the page's source is read, as tests/test_fa_web.py does.)"""
from __future__ import annotations

import re
from datetime import date

from app.models.payroll_rules import PayrollRuleSet
from app.services.payroll_rules import DEFAULT_RULE_SETS, rule_set_read, seed_payroll_rules
from tests.i18n_source import JS, pack_values
from tests.test_payroll import uk  # noqa: F401  (fixture)


def _summary_source() -> str:
    src = (JS / "11-time-expenses-payroll.js").read_text(encoding="utf-8")
    return re.search(r"function prRuleSummary\(rs\) \{\n(.*?)\n    \}\n", src, re.S).group(1)


def test_every_figure_in_the_rules_block_is_isolated_left_to_right():
    src = _summary_source()
    assert "const ltr = (s) => `<bdi dir=\"ltr\">${s}</bdi>`;" in src
    # the bands and the employee / employer shares: each number with its «%» one run, the «/» between them not
    assert "figures(shown(brackets))" in src
    assert "item('payrollRulesInsurance', figures(shown(" in src
    # an amount and its currency code read as one run: «⁦4,189.00 GBP⁩», not «GBP 4,189.00» in Arabic
    assert "item(label, ltr(`${formatAmount(n, cur)} ${escapeHtml(cur)}`))" in src
    assert "ltr(`${formatAmount(p.insurance_ceiling, cur)} ${escapeHtml(cur)}`)" in src
    assert "item('payrollRulesOvertime', ltr(shown(" in src
    # the year in its parentheses
    assert "(${ltr(escapeHtml(localDigits(rs.year)))})" in src
    # no amount or rate is left bare beside the page's words
    assert "${formatAmount(n, cur)} ${cur}`)" not in src and "${shown(brackets) ||" not in src


def test_figures_matches_each_number_with_its_percent():
    src = _summary_source()
    pattern = re.search(r"const figures = \(s\) => String\(s\)\.replace\(/(.+?)/g, ltr\);", src).group(1)
    rx = re.compile(pattern)
    assert rx.findall("حتى 1,048.00: 0%، فوق: 45%") == ["1,048.00", "0%", "45%"]
    assert rx.findall("تا ۱٬۰۴۸٫۰۰: ۰٪") == ["۱٬۰۴۸٫۰۰", "۰٪"]
    assert rx.findall("8% / 15%") == ["8%", "15%"]


def test_a_seeded_rule_set_is_titled_in_the_page_language():
    src = _summary_source()
    assert "const titleKey = 'payrollRuleSetTitle_' + rs.locale;" in src
    assert "rs.seeded_name && t(titleKey) !== titleKey ? t(titleKey) : rs.name" in src
    values = pack_values()
    for locale in {spec["locale"] for spec in DEFAULT_RULE_SETS}:
        key = f"payrollRuleSetTitle_{locale}"
        assert all(values[lang].get(key) for lang in ("en", "fa", "es", "ar")), key
    assert values["ar"]["payrollRuleSetTitle_ir"] == "قانون العمل والميزانية"
    assert values["ar"]["payrollRuleSetTitle_uk"] == "ضريبة الرواتب والتأمين الوطني"
    assert values["fa"]["payrollRuleSetTitle_ir"] == "قانون کار و بودجه"
    assert values["fa"]["payrollRuleSetTitle_uk"] == "مالیات حقوق و بیمه ملی"
    assert values["en"]["payrollRuleSetTitle_uk"] == "PAYE and National Insurance"
    # Arabic: Arabic letters (no Persian kaf / yeh) and no digits of either script
    for key in ("payrollRuleSetTitle_ir", "payrollRuleSetTitle_uk"):
        assert not re.search(r"[کیگپچژ۰-۹٠-٩0-9]", values["ar"][key]), values["ar"][key]


def test_the_api_says_whether_a_rule_set_keeps_its_seeded_name(uk):  # noqa: F811
    seed_payroll_rules(uk)
    seeded = uk.query(PayrollRuleSet).filter_by(locale="uk", year="2026/27").one()
    assert rule_set_read(seeded)["seeded_name"] is True
    renamed = PayrollRuleSet(locale="uk", year="2030/31", name="My own UK set", effective_from=date(2030, 4, 6),
                             effective_to=date(2031, 4, 5), params=seeded.params)
    uk.add(renamed)
    uk.commit()
    assert rule_set_read(renamed)["seeded_name"] is False      # a super-admin's own name is shown as written
