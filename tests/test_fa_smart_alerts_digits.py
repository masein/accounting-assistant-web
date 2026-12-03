"""The dashboard's alerts in Persian digits (feature #56).

The server words the dashboard's smart alerts and checklist lines in English
("Overdue AR is 5,530,025,000. Follow up collections.", "Estimated runway is
0.4 months …", "Data quality score is 45/100 …"); the page says them in its
language with ``localizeDynamicText``. Its figures went into the Persian
sentence as the server wrote them, «مطالبات معوق از مشتریان: 5,530,025,000»,
beside the insights panel's «کاهش ۱۰۰٪ درآمد در مهر ۱۴۰۵». Each figure now goes
through ``localDigits`` — Persian digits, «٫» for the decimal point and the
«,» between thousands kept (the owner's choice, 2026-10-31, kept for this
issue on 2026-12-01); a no-op in English, Spanish and Arabic. The data-quality
score beside them («45/100», «3 (4%)») goes the same way, «۳ (۴٪)».
"""
from __future__ import annotations

import re

from tests.i18n_source import JS


def _localize_dynamic_text() -> str:
    src = (JS / "03-ui.js").read_text(encoding="utf-8")
    start = src.index("function localizeDynamicText(value) {")
    return src[start:src.index("function localizeReportFieldName(", start)]


def test_every_figure_the_alerts_and_checks_fill_in_is_in_the_pages_digits():
    body = _localize_dynamic_text()
    filled = re.findall(r"tf\('(\w+)', \{([^}]*)\}\)", body)
    assert len(filled) >= 8, filled                     # runway, AR, AP, quality score, four checks
    for key, params in filled:
        for value in re.findall(r":\s*([^,]+)", params):
            assert value.strip().startswith("localDigits(m["), (key, value)


def test_the_overdue_receivables_alert_reads_in_persian_digits():
    body = _localize_dynamic_text()
    assert "tf('alertOverdueArMessage', { amount: localDigits(m[1]) })" in body
    assert "tf('alertRunwayMessage', { months: localDigits(m[1]) })" in body
    assert "tf('alertDataQualityMessage', { score: localDigits(m[1]) })" in body


def test_local_digits_keeps_the_comma_and_says_the_percent_and_decimal_point_in_persian():
    core = (JS / "01-core.js").read_text(encoding="utf-8")
    assert "if (!_uiIsPersian()) return str;" in core              # en, es and ar unchanged
    assert ".replace(/([۰-۹])\\.(?=[۰-۹])/g, '$1٫').replace(/([۰-۹])%/g, '$1٪')" in core


def test_the_data_quality_score_and_its_shares_are_in_the_pages_digits_and_percent_sign():
    # «امتیاز: 45/100», «بدون شماره مرجع: 3 (4%)» under the insights' «کاهش ۱۰۰٪ درآمد»
    src = (JS / "05-reports-manager.js").read_text(encoding="utf-8")
    start = src.index("const health = document.getElementById('health-wrap');")
    body = src[start:src.index("const checklist = document.getElementById('checklist-wrap');", start)]
    assert "localDigits(`${data.health_score}/100`)" in body, body
    assert "localDigits(`${i.count} (${Math.round((i.ratio || 0) * 100)}%)`)" in body, body


def test_the_notification_bells_unread_count_is_in_the_pages_digits():
    # the bell's badge said «3» / «99+» over a panel of «۳ روز از سررسید گذشته»
    src = (JS / "12-ops.js").read_text(encoding="utf-8")
    start = src.index("async function notifyRefresh() {")
    body = src[start:src.index("async function remRefresh() {", start)]
    assert "badge.textContent = localDigits(unread > 99 ? '99+' : unread);" in body, body
