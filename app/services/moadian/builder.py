"""One invoice → a سامانه مؤدیان packet, plus the problems that block it.

Field codes follow the tax organisation's "دستورالعمل صدور صورتحساب
الکترونیکی" JSON (header / body / payments), as implemented by the public
SDKs. Amounts are whole rials. Values chosen here:

* inty  1 = نوع اول (buyer identified: national id / economic code), 2 = نوع دوم
* inp   1 = الگوی فروش          ins 1 = اصلی (original)
* tob   1 = حقیقی (10-digit national code), 2 = حقوقی (11-digit national id)
* setm  1 = نقد (paid in full), 2 = نسیه (nothing paid), 3 = نقد و نسیه
* indatim = the issue date at 12:00 Tehran time in epoch milliseconds, so the
  calendar day inside the 22-char tax number matches however it is read.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entity import Entity
from app.models.invoice import Invoice
from app.core.money import tax_on
from app.services.tax_service import half_even_vat
from app.services.moadian.settings import get_settings
from app.services.moadian.taxid import generate_taxid, valid_memory_id
from app.utils.digits import ascii_digits
from app.utils.ir_ids import valid_economic_code, valid_party_national_id

TEHRAN = timezone(timedelta(hours=3, minutes=30))
SENDABLE = ("issued", "partially_paid", "paid", "credited")


@dataclass
class Built:
    packet: dict | None
    problems: list[str] = field(default_factory=list)   # block the export
    warnings: list[str] = field(default_factory=list)   # informational

    @property
    def ready(self) -> bool:
        return not self.problems


def _digits(v: str | None) -> str:
    return "".join(ch for ch in (v or "") if ch.isdigit())


def indatim_ms(d: date) -> int:
    return int(datetime.combine(d, time(12, 0), tzinfo=TEHRAN).timestamp() * 1000)


def _company_ids(db: Session) -> tuple[str, str]:
    from app.models.company_profile import CompanyProfile
    prof = db.execute(select(CompanyProfile)).scalars().first()
    econ = _digits(prof.economic_code) if prof else ""
    nid = _digits(prof.national_id) if prof else ""
    return econ, nid


def _buyer(ent: Entity | None) -> tuple[int | None, str | None, str | None, str | None]:
    """(tob, bid, tinb, bpc) from the customer record."""
    if ent is None:
        return None, None, None, None
    nid = _digits(ent.national_id)
    econ = _digits(ent.economic_code)
    tob = 1 if len(nid) == 10 else 2 if len(nid) == 11 else (2 if len(econ) == 11 else 1 if len(econ) == 14 else None)
    return tob, (nid or None), (econ or None), (_digits(ent.postal_code) or None)


@dataclass
class Shared:
    """What every invoice of a list shares or can read at once: the settings,
    the company's ids, the customers and the invoices' totals. Built one by
    one, the مؤدیان list took 5.9 s and 17,508 queries on a year of books
    (performance pass, 2026-10-06)."""
    conf: dict
    company_ids: tuple
    parties: dict = field(default_factory=dict)
    totals: dict = field(default_factory=dict)


def shared_for(db: Session, invoices: list[Invoice]) -> Shared:
    from app.api.invoices import totals_for
    ids = {i.entity_id for i in invoices if i.entity_id}
    parties = {e.id: e for e in db.execute(select(Entity).where(Entity.id.in_(ids))).scalars()} if ids else {}
    return Shared(conf=get_settings(db), company_ids=_company_ids(db), parties=parties,
                  totals=totals_for(db, invoices))


def build(db: Session, inv: Invoice, *, serial: int | None = None, shared: Shared | None = None) -> Built:
    from app.api.invoices import _invoice_totals

    conf = shared.conf if shared else get_settings(db)
    b = Built(packet=None)
    if inv.kind != "sales":
        b.problems.append("Only sales invoices go to سامانه مؤدیان.")
    if inv.status not in SENDABLE:
        b.problems.append(f"A {inv.status} invoice can't be sent; issue it first." if inv.status == "draft"
                          else f"A {inv.status} invoice can't be sent.")
    if (inv.currency or "").upper() != "IRR":
        b.problems.append(f"Only rial invoices are supported in this export (this one is {inv.currency}).")
    if not valid_memory_id(conf["memory_id"]):
        b.problems.append("Enter the company's tax memory id (شناسه یکتای حافظه مالیاتی) in the مؤدیان settings.")
    econ, nid = shared.company_ids if shared else _company_ids(db)
    tins = econ or nid
    if not tins:
        b.problems.append("Add the company's economic code (شماره اقتصادی) or national id to the company profile.")

    party = ((shared.parties.get(inv.entity_id) if shared else db.get(Entity, inv.entity_id))
             if inv.entity_id else None)
    tob, bid, tinb, bpc = _buyer(party)
    inty = 1 if (bid or tinb) else 2
    if inty == 2:
        b.warnings.append("The customer has no national id or economic code, so this goes as نوع دوم (type 2).")
    elif tob is None or (bid and len(bid) not in (10, 11)):
        b.problems.append("The customer's national id must be 10 digits (person) or 11 digits (company).")
    elif bid and not valid_party_national_id(bid):
        b.problems.append("The customer's national id fails its check digit; re-check the number.")
    if inty == 1 and tinb and not valid_economic_code(tinb):
        b.problems.append("The customer's economic code is not valid; re-check the number.")
    if inty == 1 and bpc and len(bpc) != 10:
        b.problems.append("The customer's postal code must be 10 digits.")
    if inty == 1 and not bpc:
        b.warnings.append("The customer has no postal code.")

    default_sstid = (conf.get("default_sstid") or "").strip()
    default_mu = (conf.get("default_mu") or "").strip()
    lines = list(inv.items or [])
    body: list[dict] = []
    if not lines:
        lines_src = [(inv.description or f"Invoice {inv.number}", 1.0, int(inv.amount or 0), int(inv.amount or 0),
                      0.0, False, None, None)]
    else:
        lines_src = [(it.product_name, float(it.quantity or 0), int(it.unit_price or 0), int(it.line_total or 0),
                      float(it.tax_rate or 0), bool(it.taxable), it.sstid, it.mu) for it in lines]
    old = half_even_vat(inv)   # a rial invoice issued before issue #2 keeps the VAT it was sent with
    for n, (title, am, fee, line_total, rate, taxable, sstid, mu) in enumerate(lines_src, start=1):
        sid = ascii_digits((sstid or default_sstid or "").strip())   # the packet carries 0–9 only (#169)
        unit = ascii_digits((mu or default_mu or "").strip())
        if not (sid.isascii() and sid.isdigit() and len(sid) == 13):
            b.problems.append(f"Line {n} ({title}): no 13-digit goods/service id (شناسه کالا/خدمت) and no default set.")
        if not unit:
            b.problems.append(f"Line {n} ({title}): no measurement-unit code and no default set.")
        prdis = int(round(am * fee))
        if prdis != line_total:
            b.problems.append(f"Line {n} ({title}): quantity × unit price ({prdis:,}) differs from the line total ({line_total:,}).")
        vra = rate if taxable else 0.0
        vam = tax_on(line_total, vra, None, half_even=old) if vra > 0 else 0   # whole rials, as the invoice's VAT
        body.append({
            "sstid": sid, "sstt": (title or "")[:400], "am": am, "mu": unit, "fee": fee,
            "prdis": line_total, "dis": 0, "adis": line_total, "vra": vra, "vam": vam,
            "odam": 0, "olam": 0, "tsstam": line_total + vam,
        })

    tprdis = sum(x["prdis"] for x in body)
    tvam = sum(x["vam"] for x in body)
    tbill = tprdis + tvam
    if tbill != int(inv.amount or 0):
        b.problems.append(f"Line totals ({tbill:,}) do not add up to the invoice amount ({int(inv.amount or 0):,}).")
    paid, credited, _balance = shared.totals[inv.id] if shared else _invoice_totals(db, inv)
    if credited:
        b.warnings.append("This invoice has credit notes; send them as return invoices (برگشت از فروش) separately.")
    cash = min(paid, tbill)
    setm = 1 if cash >= tbill else 2 if cash <= 0 else 3

    header = {
        "taxid": None, "indatim": indatim_ms(inv.issue_date), "indati2m": indatim_ms(inv.issue_date),
        "inty": inty, "inno": None, "irtaxid": None, "inp": 1, "ins": 1, "tins": tins,
        "tob": tob if inty == 1 else None, "bid": bid if inty == 1 else None,
        "tinb": tinb if inty == 1 else None, "bpc": bpc if inty == 1 else None,
        "tprdis": tprdis, "tdis": 0, "tadis": tprdis, "tvam": tvam, "todam": 0, "tbill": tbill,
        "setm": setm, "cap": cash, "insp": tbill - cash,
    }
    if serial is not None and valid_memory_id(conf["memory_id"]):
        header["taxid"] = generate_taxid(conf["memory_id"], inv.issue_date, serial)
        header["inno"] = f"{int(serial):010X}"
    b.packet = {"header": header, "body": body, "payments": [],
                "_meta": {"invoice_id": str(inv.id), "number": inv.number}}
    return b


def next_serial(db: Session) -> int:
    """One above the company's highest serial: a guess for a preview. Only
    ``assign_serial`` hands a serial out."""
    top = db.execute(select(func.max(Invoice.moadian_serial))).scalar()
    return int(top or 0) + 1


class SerialBusy(Exception):
    """Every attempt met a serial another export had just taken."""


SERIAL_ATTEMPTS = 10


def assign_serial(db: Session, inv: Invoice) -> int:
    """Give ``inv`` its serial, once and for good.

    ``next_serial`` is max + 1 with no lock: two exports at the same moment
    read the same top and handed one serial (one tax number) to two invoices
    (review 2026-11-28, scenario CV5). The database now refuses a second
    invoice with the same serial in a company
    (``uq_invoices_company_moadian_serial``), so each try is written inside a
    savepoint: when another export got there first, ours is undone and the
    next try reads the new top. On PostgreSQL the losing write waits for the
    winner's commit before it fails, so the retry sees the serial taken.
    """
    from sqlalchemy.exc import IntegrityError
    if inv.moadian_serial is not None:
        return int(inv.moadian_serial)
    for _ in range(SERIAL_ATTEMPTS):
        serial = next_serial(db)
        try:
            with db.begin_nested():
                inv.moadian_serial = serial
                db.flush()
            return serial
        except IntegrityError as e:
            if "moadian_serial" not in str(getattr(e, "orig", e)):
                raise
            # the savepoint's rollback expired ``inv``: it reads back with no serial
    raise SerialBusy("Another export kept taking the next serial; try again.")


def deadline(db: Session, inv: Invoice, conf: dict | None = None) -> date:
    return inv.issue_date + timedelta(days=int((conf or get_settings(db))["deadline_days"]))
