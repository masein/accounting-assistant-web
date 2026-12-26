from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from datetime import date as _date  # alias: fields literally named `date` shadow the type
from typing import Annotated, Literal, Optional
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, field_validator
from app.core.money import Money


_QUANTITY_MAX = Decimal("99999999999999.9999")


def _four_places(v: float) -> float:
    # to the column's 4 places, half-up, before the line total is worked out:
    # 0.00015 was billed as 0.00015 but stored as 0.0002 (#183)
    q = Decimal(repr(v)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    if q > _QUANTITY_MAX:      # 1e14 passes the float bound below, which is 1e14 itself
        raise ValueError(f"Quantity must be at most {_QUANTITY_MAX}.")
    return float(q)


# A line's quantity as invoice_items.quantity, Numeric(18, 4), can hold it: a
# smaller one was stored as 0 and the invoice could no longer be read back; a
# larger one is refused here, not left to the database (#183). The AI assistant's draft uses it too.
Quantity = Annotated[float, Field(ge=0.0001, le=float(_QUANTITY_MAX), allow_inf_nan=False),
                     AfterValidator(_four_places)]


class InvoiceItemBase(BaseModel):
    # no min_length here: the read model must still list a line saved with an
    # empty name before #168; new lines are held to it by InvoiceItemCreate
    product_name: str
    quantity: Quantity = 1
    unit_price: Money = Field(default=0, ge=0)
    unit_cost: Money | None = Field(default=None, ge=0)
    line_total: Money | None = Field(default=None, ge=0)
    tax_rate: float = Field(default=0, ge=0, le=100, description="VAT/sales-tax percent, e.g. 20")
    taxable: bool = Field(default=True, description="Exempt lines (False) contribute to subtotal but not tax")
    tax_code: str | None = Field(default=None, description="Effective-dated tax code, e.g. UK_VAT_STANDARD; rate auto-derived as of the invoice date when no explicit rate is given")
    # an unknown treatment is refused, not taken for standard (#1)
    tax_treatment: Literal["standard", "zero_rated", "exempt", "reverse_charge"] = Field(
        default="standard", description="standard | zero_rated | exempt | reverse_charge")
    description: str | None = None
    inventory_item_id: UUID | None = None
    sstid: str | None = Field(default=None, description="سامانه مؤدیان goods/service id, 13 digits")
    mu: str | None = Field(default=None, max_length=8, description="سامانه مؤدیان measurement-unit code")

    @field_validator("tax_treatment", mode="before")
    @classmethod
    def _treatment(cls, v):
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("sstid")
    @classmethod
    def _sstid(cls, v):
        v = (v or "").strip()
        if not v:
            return None
        v = v.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        if not (v.isdigit() and len(v) == 13):
            raise ValueError("The goods/service id (شناسه کالا/خدمت) is 13 digits.")
        return v


class InvoiceItemCreate(InvoiceItemBase):
    # stripped before the length check, so a name of only spaces is a 422 on
    # that line instead of being saved as '' (#168)
    product_name: str = Field(..., min_length=1)

    @field_validator("product_name", mode="before")
    @classmethod
    def _product_name(cls, v):
        return v.strip() if isinstance(v, str) else v


class InvoiceItemRead(InvoiceItemBase):
    id: UUID
    # a line already stored as 0 (#183) still reads, so the list keeps working
    quantity: float = Field(default=1, ge=0)

    model_config = {"from_attributes": True}


class InvoiceBase(BaseModel):
    number: str = Field(..., min_length=1)
    kind: str = Field(..., description="sales or purchase")
    issue_date: date
    due_date: date
    amount: Money = Field(..., ge=0)
    # None: the company's base currency (it was a literal "IRR")
    currency: Optional[str] = Field(default=None, max_length=8)
    description: Optional[str] = None
    entity_id: UUID | None = None
    items: list[InvoiceItemCreate] = Field(default_factory=list)


class InvoiceCreate(InvoiceBase):
    status: str = Field(default="issued", description="draft|issued|paid|canceled")


class InvoiceUpdate(BaseModel):
    number: str | None = None
    kind: str | None = None
    status: str | None = None
    issue_date: date | None = None
    due_date: date | None = None
    amount: Money | None = Field(default=None, ge=0)
    currency: str | None = None
    description: str | None = None
    entity_id: UUID | None = None
    scheduled_payment_date: date | None = None
    items: list[InvoiceItemCreate] | None = None


class MarkInvoicePaidRequest(BaseModel):
    payment_date: date
    bank_account_code: str | None = Field(default=None)
    bank_entity_id: UUID | None = None
    reference: str | None = None
    description: str | None = None
    method: str = Field(default="bank", description="cash|bank|transfer")


class PaymentCreate(BaseModel):
    amount: Money = Field(..., gt=0, description="In the currency's own unit, > 0 (7.50 is £7.50)")
    date: _date | None = None
    currency: str | None = None
    method: str = Field(default="bank", description="cash|bank|transfer")
    bank_account_code: str | None = None
    reference: str | None = None
    description: str | None = None


class PaymentRead(BaseModel):
    id: UUID
    invoice_id: UUID
    date: _date
    amount: Money
    currency: str
    method: str
    direction: str
    transaction_id: UUID | None = None
    created_at: datetime
    # A foreign invoice settled at another rate than it was booked at: the
    # realised gain (+) or loss (−) in the base currency (roadmap §4.6).
    realised_fx: Money | None = None
    base_currency: str | None = None

    model_config = {"from_attributes": True}


class StockReturn(BaseModel):
    """Goods coming back on a credit note: a customer's return, or ours to a
    supplier (docs/PLAN_INVENTORY_GL.md, phase G3)."""
    item_id: UUID
    quantity: Decimal = Field(..., gt=0)


class CreditNoteCreate(BaseModel):
    amount: Money = Field(..., gt=0, description="In the currency's own unit, > 0 (7.50 is £7.50)")
    date: _date | None = None
    currency: str | None = None
    reason: str | None = None
    # the part beyond what the invoice still owes becomes the party's credit:
    # pay it back now (to this bank account, else the default one) or keep it
    refund: bool = False
    bank_account_code: str | None = Field(None, max_length=16)
    # the invoice's stock that comes back with it (only while stock posts)
    returns: list[StockReturn] = Field(default_factory=list, max_length=200)


class CreditRefund(BaseModel):
    """Pay back the credit an invoice gave rise to: all of it unless ``amount``."""
    amount: Money | None = Field(None, gt=0)
    date: _date | None = None
    bank_account_code: str | None = Field(None, max_length=16)


class CreditApply(BaseModel):
    """Settle an invoice from the party's credit: as much as it can unless ``amount``."""
    amount: Money | None = Field(None, gt=0)
    date: _date | None = None


class CreditNoteRead(BaseModel):
    id: UUID
    invoice_id: UUID | None = None
    entity_id: UUID | None = None
    kind: str
    date: _date
    amount: Money
    currency: str
    reason: str | None = None
    note_type: str
    credit_id: UUID | None = None
    transaction_id: UUID | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class InvoiceRead(InvoiceBase):
    id: UUID
    status: str
    transaction_id: UUID | None = None
    scheduled_payment_date: date | None = None
    # Tax breakdown, computed from line items.
    subtotal: Money = 0
    tax_total: Money = 0
    grand_total: Money = 0
    # AR/AP balance, computed from payments + credit notes.
    amount_paid: Money = 0
    credited: Money = 0
    balance_due: Money = 0
    # Paid beyond the invoice: customer credit / supplier advance, not "paid".
    overpaid: Money = 0
    # what is left of the credit this invoice gave rise to (an overpayment, or a
    # credit note beyond what it owed), and the party's credit available to it
    credit_available: Money = 0
    party_credit: Money = 0
    # سامانه مؤدیان
    moadian_status: str | None = None
    moadian_taxid: str | None = None
    moadian_reference: str | None = None
    pdf_url: str | None = None
    items: list[InvoiceItemRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class InvoiceTimelineEvent(BaseModel):
    at: datetime
    event: str
    detail: str | None = None          # English, for API readers
    params: dict = {}                  # the values the page words in the reader's language


class InvoiceOCRResult(BaseModel):
    vendor_name: str | None = None
    invoice_or_receipt_no: str | None = None
    date: str | None = None
    amount: Money | None = None
    currency: str | None = None
    confidence: float | None = None
    raw_text: str | None = None
    suggested: InvoiceCreate
    created_invoice: InvoiceRead | None = None
