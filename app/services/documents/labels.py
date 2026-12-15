"""Document strings in the PDF locales: English (uk/default), Persian (ir), Arabic (ar), en+ar (bilingual).

PDFs render in one of these per the company's locale or an invoice's ``lang``; the app UI i18n
(en/fa/es/ar) is separate.
"""
from __future__ import annotations

EN = {
    "invoice": "INVOICE",
    "tax_invoice": "Tax Invoice",        # the statutory title in Oman and the UAE (#142)
    "vat_invoice": "VAT invoice",        # and in the UK
    "quote": "QUOTE",
    "valid_until": "Valid until",
    "time_invoice": "INVOICE",
    "receipt": "RECEIPT",
    "statement": "ACCOUNT STATEMENT",
    "purchase_order": "PURCHASE ORDER",
    "payslip": "PAYSLIP",
    # the two parties, by their role on each document (render.ROLES)
    "seller": "Seller",
    "buyer": "Buyer",
    "received_by": "Received by",
    "payer": "Paid by",
    "from": "From",
    "account_of": "Account of",
    "supplier": "Supplier",
    "employer": "Employer",
    "employee": "Employee",
    "number": "No.",
    "issue_date": "Issue date",
    "due_date": "Due date",
    "date": "Date",
    "status": "Status",
    "period": "Period",
    "pay_period": "Pay period",
    "po_reference": "PO reference",
    "description": "Description",
    "qty": "Qty",
    "hours": "Hours",
    "rate": "Rate",
    "unit_price": "Unit price",
    "tax": "Tax",
    "amount": "Amount",
    "subtotal": "Subtotal",
    "discount": "Discount",
    "total": "Total",
    "amount_payable": "Amount payable",
    "amount_paid": "Amount paid",
    "balance_due": "Balance due",
    "net_pay": "Net pay",
    "gross_pay": "Gross pay",
    "eidi": "Year-end bonus (Eidi)",
    "sanavat": "Service pay (Sanavat)",
    "days_worked": "Days worked in the year",
    "year_end_payslip": "YEAR-END PAYSLIP",
    "deductions": "Deductions",
    "income_tax": "Income tax",
    "social_security": "National Insurance",
    "amount_in_words": "Amount in words",
    "how_to_pay": "How to pay",
    "payment_terms": "Payment terms",
    "tax_id": "Tax ID / VAT",
    "reg_no": "Reg. no.",
    "economic_code": "Economic code",
    "national_id": "National ID",
    "postal_code": "Postal code",
    "account_no": "Account no.",
    "iban": "IBAN",
    "paid_to": "Paid to",
    "signature": "Signature",
    "stamp": "Stamp",
    "page": "Page",
    "tel": "Tel",
    "email": "Email",
    "web": "Web",
    "received_with_thanks": "Received with thanks",
    "opening_balance": "Opening balance",
    "closing_balance": "Closing balance",
    "debit": "Debit",
    "credit": "Credit",
    "balance": "Balance",
    "regular_hours": "Regular hours",
    "overtime_hours": "Overtime hours",
    "leave_hours": "Paid leave hours",
    "hours_unit": "h",
    "item": "Item",
    "goods_services": "Service / Product",
    "paid_by": "Payment method",      # how a receipt was paid; "Paid by" is now its payer's box
}

FA = {
    "invoice": "فاکتور",
    "tax_invoice": "صورتحساب مالیاتی",
    "vat_invoice": "صورتحساب مالیات بر ارزش افزوده",
    "quote": "پیش‌فاکتور",
    "valid_until": "معتبر تا",
    "time_invoice": "فاکتور",
    "receipt": "رسید",
    "statement": "صورت‌حساب طرف حساب",
    "purchase_order": "سفارش خرید",
    "payslip": "فیش حقوقی",
    "seller": "فروشنده",
    "buyer": "خریدار",
    "received_by": "دریافت‌کننده",
    "payer": "پرداخت‌کننده",
    "from": "صادرکننده",
    "account_of": "طرف حساب",
    "supplier": "تأمین‌کننده",
    "employer": "کارفرما",
    "employee": "کارمند",
    "number": "شماره",
    "issue_date": "تاریخ صدور",
    "due_date": "سررسید",
    "date": "تاریخ",
    "status": "وضعیت",
    "period": "دوره",
    "pay_period": "دوره پرداخت",
    "po_reference": "شماره سفارش",
    "description": "شرح",
    "qty": "تعداد",
    "hours": "ساعت",
    "rate": "نرخ",
    "unit_price": "قیمت واحد",
    "tax": "مالیات",
    "amount": "مبلغ",
    "subtotal": "جمع جزء",
    "discount": "تخفیف",
    "total": "جمع کل",
    "amount_payable": "مبلغ قابل پرداخت",
    "amount_paid": "مبلغ پرداختی",
    "balance_due": "مانده بدهی",
    "net_pay": "خالص پرداختی",
    "gross_pay": "حقوق ناخالص",
    "eidi": "عیدی و پاداش",
    "sanavat": "حق سنوات",
    "days_worked": "روزهای کارکرد در سال",
    "year_end_payslip": "فیش عیدی و سنوات",
    "deductions": "کسورات",
    "income_tax": "مالیات حقوق",
    "social_security": "بیمهٔ سهم کارمند",
    "amount_in_words": "مبلغ به حروف",
    "how_to_pay": "نحوه پرداخت",
    "payment_terms": "شرایط پرداخت",
    "tax_id": "شناسه مالیاتی",
    "reg_no": "شماره ثبت",
    "economic_code": "شماره اقتصادی",
    "national_id": "شناسه ملی",
    "postal_code": "کد پستی",
    "account_no": "شماره حساب",
    "iban": "شبا",
    "paid_to": "واریز به",
    "signature": "امضا",
    "stamp": "مهر",
    "page": "صفحه",
    "tel": "تلفن",
    "email": "ایمیل",
    "web": "وب‌سایت",
    "received_with_thanks": "دریافت شد، با سپاس",
    "opening_balance": "مانده ابتدای دوره",
    "closing_balance": "مانده پایان دوره",
    "debit": "بدهکار",
    "credit": "بستانکار",
    "balance": "مانده",
    "regular_hours": "کارکرد عادی",
    "overtime_hours": "اضافه‌کاری",
    "leave_hours": "مرخصی با حقوق",
    "hours_unit": "ساعت",
    "item": "کالا",
    "goods_services": "کالا / خدمات",
    "paid_by": "روش پرداخت",
}

AR = {
    "invoice": "فاتورة",
    "tax_invoice": "فاتورة ضريبية",
    "vat_invoice": "فاتورة ضريبة القيمة المضافة",
    "quote": "عرض سعر",
    "valid_until": "صالح حتى",
    "time_invoice": "فاتورة",
    "receipt": "إيصال",
    "statement": "كشف حساب",
    "purchase_order": "أمر شراء",
    "payslip": "قسيمة راتب",
    "seller": "البائع",
    "buyer": "المشتري",
    "received_by": "المستلم",
    "payer": "الدافع",
    "from": "من",
    "account_of": "حساب",
    "supplier": "المورد",
    "employer": "صاحب العمل",
    "employee": "الموظف",
    "number": "الرقم",
    "issue_date": "تاريخ الإصدار",
    "due_date": "تاريخ الاستحقاق",
    "date": "التاريخ",
    "status": "الحالة",
    "period": "الفترة",
    "pay_period": "فترة الدفع",
    "po_reference": "مرجع أمر الشراء",
    "description": "الوصف",
    "qty": "الكمية",
    "hours": "الساعات",
    "rate": "السعر",
    "unit_price": "سعر الوحدة",
    "tax": "ضريبة القيمة المضافة",
    "amount": "المبلغ",
    "subtotal": "المجموع الفرعي",
    "discount": "الخصم",
    "total": "الإجمالي",
    "amount_payable": "المبلغ المستحق",
    "amount_paid": "المبلغ المدفوع",
    "balance_due": "الرصيد المستحق",
    "net_pay": "صافي الراتب",
    "gross_pay": "إجمالي الراتب",
    "eidi": "مكافأة نهاية السنة",
    "sanavat": "مكافأة الخدمة",
    "days_worked": "أيام العمل في السنة",
    "year_end_payslip": "قسيمة راتب نهاية السنة",
    "deductions": "الاستقطاعات",
    "income_tax": "ضريبة الدخل",
    "social_security": "التأمينات الاجتماعية",
    "amount_in_words": "المبلغ كتابةً",
    "how_to_pay": "طريقة الدفع",
    "payment_terms": "شروط الدفع",
    "tax_id": "الرقم الضريبي",
    "reg_no": "رقم السجل التجاري",
    "economic_code": "الرمز الاقتصادي",
    "national_id": "الرقم الوطني",
    "postal_code": "الرمز البريدي",
    "account_no": "رقم الحساب",
    "iban": "رقم الآيبان",
    "paid_to": "مدفوع إلى",
    "signature": "التوقيع",
    "stamp": "الختم",
    "page": "صفحة",
    "tel": "هاتف",
    "email": "البريد الإلكتروني",
    "web": "الموقع الإلكتروني",
    "received_with_thanks": "استلمنا مع الشكر",
    "opening_balance": "الرصيد الافتتاحي",
    "closing_balance": "الرصيد الختامي",
    "debit": "مدين",
    "credit": "دائن",
    "balance": "الرصيد",
    "regular_hours": "الساعات العادية",
    "overtime_hours": "ساعات العمل الإضافي",
    "leave_hours": "ساعات الإجازة المدفوعة",
    "hours_unit": "ساعة",
    "item": "صنف",
    "goods_services": "سلعة / خدمة",
    "paid_by": "طريقة السداد",
}

# English and Arabic side by side, for a bilingual Omani or Emirati invoice.
BILINGUAL = {k: f"{v} / {AR[k]}" for k, v in EN.items()}


def document_locale(company_locale: str | None, lang: str | None, country: str | None = None) -> str:
    """The company's locale, unless ``lang`` asks for English, Arabic, Persian
    or (an Omani or Emirati company only: ``country`` OM/AE) English + Arabic
    side by side."""
    loc = (company_locale or "default").lower()
    if lang == "bilingual" and country not in ("OM", "AE"):
        return loc
    return {"en": "default" if loc == "ir" else loc, "fa": "ir", "ar": "ar",
            "bilingual": "bilingual"}.get(lang or "", loc)


def labels_for(locale: str | None) -> dict:
    return {"ir": FA, "ar": AR, "bilingual": BILINGUAL}.get((locale or "").lower(), EN)


# A document's status in words, as the pages name it (02-i18n.js / i18n/fa.js):
# the PDF printed «partially_paid» (scenario S1).
STATUS = {
    "draft": ("Draft", "پیش‌نویس"),
    "issued": ("Issued", "صادرشده"),
    "sent": ("Sent", "ارسال‌شده"),
    "partially_paid": ("Partially paid", "بخشی پرداخت‌شده"),
    "paid": ("Paid", "پرداخت‌شده"),
    "overdue": ("Overdue", "سررسیدگذشته"),
    "credited": ("Credited", "برگشت‌شده"),
    "canceled": ("Canceled", "لغوشده"),
    "cancelled": ("Cancelled", "لغوشده"),
    "voided": ("Voided", "باطل‌شده"),
    "accepted": ("Accepted", "پذیرفته‌شده"),
    "declined": ("Declined", "ردشده"),
    "expired": ("Expired", "منقضی"),
    "converted": ("Invoiced", "فاکتورشده"),
    "partially_received": ("Partially received", "دریافت جزئی"),
    "received": ("Received", "دریافت‌شده"),
    "closed": ("Closed", "بسته‌شده"),
}

# Every status in STATUS in Arabic (#142); STATUS keeps its (English, Persian) pairs.
STATUS_AR = {
    "draft": "مسودة",
    "issued": "صادرة",
    "sent": "مرسلة",
    "partially_paid": "مدفوعة جزئياً",
    "paid": "مدفوعة",
    "overdue": "متأخرة",
    "credited": "مستردة",
    "canceled": "ملغاة",
    "cancelled": "ملغاة",
    "voided": "باطلة",
    "accepted": "مقبول",
    "declined": "مرفوض",
    "expired": "منتهي الصلاحية",
    "converted": "تمت فوترته",
    "partially_received": "مستلم جزئياً",
    "received": "مستلم",
    "closed": "مغلق",
}


def status_label(status: str | None, locale: str | None) -> str:
    """«Partially paid» for ``partially_paid``; a status not listed reads as
    words too («On hold»), never with its underscore."""
    key = (status or "").strip().lower()
    words = STATUS.get(key)
    if words:
        loc = (locale or "").lower()
        ar = STATUS_AR[key]
        return {"ir": words[1], "ar": ar, "bilingual": f"{words[0]} / {ar}"}.get(loc, words[0])
    return key.replace("_", " ").capitalize()


# How a payment was made (app/models/payment.py ``method``), for a receipt:
# it printed the raw code («شرایط پرداخت: bank»; scenario BE4).
METHOD = {
    "bank": ("Bank", "بانک"),
    "transfer": ("Bank transfer", "انتقال بانکی"),
    "cash": ("Cash", "نقد"),
    "cheque": ("Cheque", "چک"),
    "credit": ("Credit note", "برگ بستانکار"),
}


def method_label(method: str | None, locale: str | None) -> str:
    key = (method or "bank").strip().lower()
    words = METHOD.get(key)
    if words:
        return words[1] if (locale or "").lower() == "ir" else words[0]
    return key.replace("_", " ").capitalize()
