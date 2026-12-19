"""Arabic / bilingual 'Tax Invoice' PDF for Oman, the UAE and the UK (#142). Country = locale,
else base currency (an Emirati company is 'default' + AED). OM figures from ns-oracle."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from app.db.tenant import use_company
from app.models.company_profile import CompanyProfile
from app.models.entity import Entity
from app.models.invoice import Invoice
from app.models.invoice_item import InvoiceItem
from app.services.documents import formatting as F
from app.services.documents import labels as LB
from tests.test_document_engine import Session, _company  # noqa: F401  (fixture)

FIG = '<bdi dir="ltr">&#x2066;{}&#x2069;</bdi>'                    # a figure, isolated LTR
CODE = '<bdi dir="ltr">&#x2066;&#x202D;{}&#x202C;&#x2069;</bdi>'   # a code, in typed order


def _html(db, locale, ccy, lang=None, *, tax_id="OM1234567890", number="INV-ع-1001", unit_price=Decimal("12.345"),
          qty=1, net=Decimal("12.345"), total=Decimal("12.962"), rate=5, uk_vrn=None):
    from app.services.documents import engine as E
    from app.services.documents import render as R
    company = _company(db, locale, ccy, f"{locale}-{lang}-{tax_id}")
    out, orig = {}, R.render_pdf
    R.render_pdf = lambda ctx, t="document.html": out.setdefault("html", E.render_html(ctx, t)) and b"%PDF"
    try:
        with use_company(company.id):
            db.add(CompanyProfile(legal_name="Muscat Trading LLC", address="Way 3021, Muscat", tax_id=tax_id))
            if uk_vrn:
                from app.services.uk_mtd.settings import save_settings
                save_settings(db, vat_registered=True, vrn=uk_vrn)
            client = Entity(type="client", name="Gulf Buyer", legal_name="Gulf Buyer SAOC",
                            address="Ruwi, Muscat", tax_id="OM9876543210")
            db.add(client); db.flush()
            inv = Invoice(number=number, kind="sales", status="issued", issue_date=date(2026, 12, 1),
                          due_date=date(2026, 12, 31), amount=total, currency=ccy, entity_id=client.id)
            db.add(inv); db.flush()
            db.add(InvoiceItem(invoice_id=inv.id, product_name="Consulting", quantity=qty,
                               unit_price=unit_price, line_total=net, tax_rate=rate))
            db.flush()
            R.render_invoice_pdf(db, db.get(Invoice, inv.id), client, lang=lang)
    finally:
        R.render_pdf = orig
    html = out["html"]
    return html, re.sub(r"<[^>]+>", " ", html.split("<body>", 1)[1])


def test_ar_label_pack_and_digit_policy():
    assert set(LB.AR) == set(LB.EN) == set(LB.FA)
    assert all(re.search(r"[ء-ي]", v) and not re.search("[کی]", v) for v in LB.AR.values())
    assert LB.labels_for("ar") is LB.AR and LB.labels_for("ir") is LB.FA and LB.labels_for("uk") is LB.EN
    assert F.is_rtl("ar") and F.fmt_money(Decimal("1234.5"), "OMR", "ar") == "1,234.500 OMR"
    assert F.fmt_date(date(2026, 12, 1), "ar") == "2026-12-01" and F.fmt_digits("2.5", "ar") == "2.5"
    assert F.fmt_money(2500000, "IRR", "ir") == "۲٬۵۰۰٬۰۰۰ ریال"
    assert set(LB.STATUS_AR) == set(LB.STATUS)                  # every status in Arabic
    for k in LB.STATUS:
        assert LB.status_label(k, "bilingual") == f"{LB.STATUS[k][0]} / {LB.STATUS_AR[k]}"
        assert re.search(r"[ء-ي]", LB.status_label(k, "ar")), k


def test_om_invoice_in_arabic_is_a_tax_invoice_with_latin_digits(Session):
    html, text = _html(Session(), "om", "OMR", "ar")
    assert 'dir="rtl"' in html and 'lang="ar"' in html and "persian" not in html
    assert "فاتورة ضريبية" in text and "فاکتور" not in text
    assert LB.AR["seller"] in text and LB.AR["buyer"] in text
    assert not re.search(r"[۰-۹٠-٩]", text)
    assert FIG.format("0.617 OMR") in html and FIG.format("12.962 OMR") in html
    assert CODE.format("INV-ع-1001") in html
    assert CODE.format("OM1234567890") in html and CODE.format("OM9876543210") in html
    assert all(s in text for s in ("Muscat Trading LLC", "Way 3021, Muscat", "Gulf Buyer SAOC", "Ruwi, Muscat"))
    assert re.search(r"[۰-۹]", _html(Session(), "om", "OMR", "fa")[1])     # fa keeps Persian digits


def test_bilingual_ae_invoice_shows_english_and_arabic_labels(Session):
    # an Emirati company as the product makes it: no locale of its own, AED books
    db = Session()
    html, text = _html(db, "default", "AED", "bilingual", tax_id="100123456700003",
                       unit_price=Decimal("100"), net=Decimal("100"), total=Decimal("105"))
    assert "<h1>Tax Invoice / فاتورة ضريبية</h1>" in html
    for k in ("subtotal", "tax", "amount_payable"):
        assert f"{LB.EN[k]} / {LB.AR[k]}" in text
    assert FIG.format("5.00 AED") in html


def test_ae_and_om_companies_on_default_locale_get_a_tax_invoice(Session):
    db = Session()
    assert "<h1>Tax Invoice</h1>" in _html(db, "om", "OMR")[0]
    assert "<h1>INVOICE</h1>" in _html(db, "om", "OMR", tax_id=None)[0]      # needs a VAT number
    assert "<h1>Tax Invoice</h1>" in _html(db, "default", "AED", tax_id="100123456700003")[0]
    assert "<h1>Tax Invoice</h1>" in _html(db, "default", "OMR")[0]
    html, text = _html(db, "default", "OMR", "bilingual", tax_id="OM1111111111")
    assert "<h1>Tax Invoice / فاتورة ضريبية</h1>" in html
    assert f"{LB.EN['amount_payable']} / {LB.AR['amount_payable']}" in text
    assert "<h1>INVOICE</h1>" in _html(db, "default", "USD", tax_id="X1")[0]     # no country: no statutory title
    assert "فاتورة" not in _html(db, "default", "USD", "bilingual", tax_id="X2")[0]   # OM/AE only


def test_gb_vat_invoice_shows_both_parties_and_the_vrn_from_vat_settings(Session):
    html, text = _html(Session(), "uk", "GBP", tax_id=None, uk_vrn="333289454", number="INV-1001",
                       unit_price=Decimal("0.50"), qty=2, net=Decimal("1.00"), total=Decimal("1.20"), rate=20)
    assert "<h1>VAT invoice</h1>" in html and "GB333289454" in text
    parties = ("Muscat Trading LLC", "Way 3021, Muscat", "Gulf Buyer SAOC", "Ruwi, Muscat", "OM9876543210")
    assert all(s in text for s in parties)
    assert "<bdi" not in html                     # English documents print as before


def test_persian_invoice_html_is_unchanged_by_the_arabic_isolation(Session):
    html, text = _html(Session(), "ir", "IRR", tax_id="411111111111", number="INV-12",
                       unit_price=Decimal("2500000"), net=Decimal("2500000"), total=Decimal("2725000"), rate=9)
    assert "<bdi" not in html and "&#x2066;" not in html and 'lang="fa"' in html
    assert "<span>۲۲۵٬۰۰۰ ریال</span>" in html and '<span class="val">۲٬۷۲۵٬۰۰۰ ریال</span>' in html
    assert "counter(page, persian)" in html
    assert "<h1>فاکتور</h1>" in html


from tests.test_invoice_lifecycle_http import _issue, client_entity  # noqa: E402,F401  (fixture)


def test_invoice_pdf_endpoint_takes_a_document_language(auth_client, client_entity):  # noqa: F811
    inv = _issue(auth_client, client_entity["id"])
    for lang in ("ar", "bilingual", "en", "fa"):
        r = auth_client.get(f"/invoices/{inv['id']}/pdf", params={"lang": lang})
        assert r.status_code == 200 and r.content[:5] == b"%PDF-", (lang, r.text[:200])
    assert auth_client.get(f"/invoices/{inv['id']}/pdf", params={"lang": "de"}).status_code == 422
