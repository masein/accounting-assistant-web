"""The invoice form's totals read like the list's: 0–9 and the currency's
symbol — on a Persian browser they came in Persian digits ("IRR ۰"), and a
UK company's read "3,600 GBP" next to a list of "£3,600"; the Iran-only goods
id column is a UK company's no more (deep browser test, 2026-10-02, #18, #34)."""
from __future__ import annotations

import uuid

from playwright.sync_api import expect

from tests_e2e.conftest import BASE_URL, _flow_states, _log_in
from tests_e2e.test_jalali_dates import _owner

PUT = r"""async ([path, body]) => { const r = await fetch(path, { method: 'PUT',
  headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); return r.status; }"""


def test_the_form_totals_read_like_the_list(browser):
    octx, owner = _owner(browser)
    before = owner.evaluate("async () => (await (await fetch('/admin/reporting-locale')).json()).locale")
    if "e2e_invform" not in _flow_states:
        _flow_states["e2e_invform"] = _log_in(browser, "e2e_invform")
    try:
        for locale in ("uk", "ir"):
            assert owner.evaluate(PUT, ["/admin/reporting-locale", {"locale": locale}]) == 200
            ctx = browser.new_context(storage_state=_flow_states["e2e_invform"], locale="fa-IR")
            page = ctx.new_page()
            page.goto(f"{BASE_URL}/#invoices")
            page.wait_for_load_state("networkidle")
            if page.locator("#inv-mode-itemized").is_visible():
                page.click("#inv-mode-itemized")
            row = page.locator("#inv-items-body .inv-line").first
            row.locator(".il-qty").fill("2")
            row.locator(".il-price").fill("1500")
            # a new line is standard-rated (#122): 20% in the UK, 10% in Iran; the code loads async
            expect(page.locator("#inv-grand")).to_contain_text("3,600" if locale == "uk" else "3,300")
            grand = page.inner_text("#inv-grand")
            assert not any("\u06f0" <= ch <= "\u06f9" for ch in grand), grand      # 0–9, as the list
            assert ("3,600" if locale == "uk" else "3,300") in grand, grand
            goods = page.evaluate("() => getComputedStyle(document.querySelector('#inv-items-body .il-sstid').closest('td')).display")
            if locale == "uk":
                assert grand.startswith("£"), grand
                assert goods == "none"
            else:
                assert goods != "none"
            ctx.close()
    finally:
        owner.evaluate(PUT, ["/admin/reporting-locale", {"locale": before}])
        octx.close()


# the invoice the form would post, as the server bills it
BILL = r"""async (number) => { document.getElementById('inv-number').value = number;
  const r = await fetch('/invoices', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(invBuildBody()) }); return [r.status, (await r.json()).tax_total]; }"""


def test_a_rate_typed_over_the_standard_code_is_the_rate_billed(browser):
    """A new line, and the single-amount form, start on the country's standard
    code, not Manual rate 0% (#122). A code bills its own rate (#93), so a rate
    typed over the code set for the user puts it back to Manual rate: the form
    shows 5% and the invoice bills 5%, not 20%."""
    octx, owner = _owner(browser)
    before = owner.evaluate("async () => (await (await fetch('/admin/reporting-locale')).json()).locale")
    if "e2e_invform" not in _flow_states:
        _flow_states["e2e_invform"] = _log_in(browser, "e2e_invform")
    try:
        assert owner.evaluate(PUT, ["/admin/reporting-locale", {"locale": "uk"}]) == 200
        ctx = browser.new_context(storage_state=_flow_states["e2e_invform"])
        page = ctx.new_page()
        page.goto(f"{BASE_URL}/#invoices")
        page.wait_for_load_state("networkidle")
        if page.locator("#inv-mode-itemized").is_visible():
            page.click("#inv-mode-itemized")
        row = page.locator("#inv-items-body .inv-line").first
        expect(row.locator(".il-code")).to_have_value("UK_VAT_STANDARD")
        expect(row.locator(".il-rate")).to_have_value("20")
        row.locator(".il-desc").fill("Widget")
        row.locator(".il-qty").fill("1")
        row.locator(".il-price").fill("100")
        assert "20.00" in page.inner_text("#inv-tax-total")
        row.locator(".il-rate").fill("5")
        assert row.locator(".il-code").input_value() == ""
        assert "5.00" in page.inner_text("#inv-tax-total")
        assert page.evaluate(BILL, f"E2E-122-L-{uuid.uuid4().hex[:6]}") == [201, 5]

        page.click("#inv-mode-simple")
        expect(page.locator("#inv-tax-code")).to_have_value("UK_VAT_STANDARD")
        expect(page.locator("#inv-tax-rate")).to_have_value("20")
        page.fill("#inv-amount", "100")
        page.fill("#inv-tax-rate", "5")
        assert page.input_value("#inv-tax-code") == ""
        assert page.evaluate(BILL, f"E2E-122-S-{uuid.uuid4().hex[:6]}") == [201, 5]
        ctx.close()
    finally:
        owner.evaluate(PUT, ["/admin/reporting-locale", {"locale": before}])
        octx.close()
