"""An Iranian company sees Iran's tax and payroll, a UK company the UK's: a UK
company was offered the Moadian panel, both were offered each other's VAT
codes, and a UK rule set listed Iran's allowances at "0 GBP" (deep browser
test, 2026-10-02, finding #20)."""
from __future__ import annotations

from tests_e2e.conftest import switch_language, wait_until
from tests_e2e.test_jalali_dates import _owner

PUT = r"""async ([path, body]) => { const r = await fetch(path, { method: 'PUT',
  headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); return [r.status, await r.text()]; }"""
SEEN = r"""() => {
  const shown = (id) => { const el = document.getElementById(id); return !!el && getComputedStyle(el).display !== 'none'; };
  const codes = [...new Set([...document.querySelectorAll('#tr-list-body tr td:first-child')].map(td => td.textContent.trim()))];
  return { moadian: shown('moadian-panel'), ttms: shown('ttms-panel'), mtd: shown('mtd-panel'), codes,
           placeholder: document.getElementById('tr-code').placeholder }; }"""


def _visit(page, name):
    page.evaluate("(p) => { location.hash = p; }", name)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(300)


def test_each_country_sees_its_own_tax_and_payroll(browser, flow_page):
    octx, owner = _owner(browser)
    before = owner.evaluate("async () => (await (await fetch('/admin/reporting-locale')).json()).locale")
    try:
        for locale, own, other in (("uk", "UK_", "IR_"), ("ir", "IR_", "UK_")):
            assert owner.evaluate(PUT, ["/admin/reporting-locale", {"locale": locale}])[0] == 200
            page, watch = flow_page("e2e_locale")
            _visit(page, "invoices")
            wait_until(page, "() => document.querySelectorAll('#tr-list-body tr td').length > 1")
            seen = page.evaluate(SEEN)
            assert seen["moadian"] == (locale == "ir") and seen["ttms"] == (locale == "ir"), seen
            assert seen["mtd"] == (locale == "uk"), seen
            assert seen["codes"] and all(not c.startswith(other) for c in seen["codes"]), seen
            assert any(c.startswith(own) for c in seen["codes"]) and seen["placeholder"].startswith(own), seen
            _visit(page, "payroll")
            # networkidle returns at once after a hash change: wait for the rules
            wait_until(page, "() => document.getElementById('pr-rules-summary').innerText.trim().length > 0")
            rules = page.inner_text("#pr-rules-summary")
            if locale == "uk":
                assert rules and " 0 GBP" not in rules and "Housing" not in rules, rules
            else:
                assert "Housing" in rules, rules
            _visit(page, "commitments")
            sayad = page.evaluate("() => getComputedStyle(document.getElementById('cm-c-sayad').closest('div')).display !== 'none'")
            assert sayad == (locale != "uk"), "the Sayad id is Iran's cheque registry"
            assert watch.problems() == [], watch.problems()
    finally:
        owner.evaluate(PUT, ["/admin/reporting-locale", {"locale": before}])
        octx.close()


OM_SEEN = r"""() => {
  const hidden = (id) => { const el = document.getElementById(id); return !el || getComputedStyle(el.closest('div')).display === 'none'; };
  const iranian = ['entity-economic_code', 'entity-national_id', 'entity-province', 'cp-economic_code', 'cp-national_id',
                   'cp-province', 'entity-edit-economic_code', 'entity-edit-national_id', 'entity-edit-province', 'cm-c-sayad'];
  const ibanLabels = ['entity-iban', 'cp-iban', 'entity-edit-iban'].map(id => document.querySelector(`label[for="${id}"]`).textContent);
  const codes = [...new Set([...document.querySelectorAll('#tr-list-body tr td:first-child')].map(td => td.textContent.trim()))];
  return { shown: iranian.filter(id => !hidden(id)), ibanLabels, codes, lang: document.documentElement.lang }; }"""


def test_an_omani_company_sees_no_iranian_fields_in_en_or_ar(browser, flow_page):
    """#124: an Omani company is offered Oman's VAT codes only, and none of
    Iran's fields (economic code, national ID, province, شبا, Sayad)."""
    octx, owner = _owner(browser)
    before = owner.evaluate("async () => (await (await fetch('/admin/reporting-locale')).json()).locale")
    page = None
    try:
        assert owner.evaluate(PUT, ["/admin/reporting-locale", {"locale": "om"}])[0] == 200
        page, watch = flow_page("e2e_locale")
        for lang in ("en", "ar"):
            if lang != "en":
                switch_language(page, lang)
                page.reload()
                page.wait_for_load_state("networkidle")
            _visit(page, "invoices")
            wait_until(page, "() => document.querySelectorAll('#tr-list-body tr td').length > 1")
            seen = page.evaluate(OM_SEEN)
            assert seen["lang"] == lang and seen["shown"] == [], seen
            assert all("شبا" not in label and label.strip() for label in seen["ibanLabels"]), seen
            assert seen["codes"] and all(c.startswith("OM_") for c in seen["codes"]), seen
            assert "OM_VAT_ZERO_FOOD_2026" in seen["codes"], seen
            assert watch.problems() == [], watch.problems()
    finally:
        if page is not None:
            page.evaluate("""() => { const s = document.getElementById('topbar-language'); s.value = 'en';
                s.dispatchEvent(new Event('change', { bubbles: true })); }""")
        owner.evaluate(PUT, ["/admin/reporting-locale", {"locale": before}])
        octx.close()
