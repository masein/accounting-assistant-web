"""Company branding profile — Settings → Company profile. The company's own
admin edits its issuer identity (logo, brand colour, address, tax id, bank
details, footer). Logos/stamps are stored tenant-scoped and embedded into PDFs
server-side, never served from the public /uploads mount."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import get_current_user, require_admin
from app.db.session import get_db
from app.db.tenant import get_current_company
from app.models.company import Company
from app.models.company_profile import DEFAULT_BRAND_COLOR, CompanyProfile
from app.services.audit_service import log_audit_event

router = APIRouter(prefix="/admin/company-profile", tags=["company-profile"])

# A company's own VAT number, by its country: Oman's VATIN is OM + 10 digits,
# with no published check digit (#124); the UAE's TRN is exactly 15 digits (#141).
VAT_NUMBER_FORMATS = {"om": (re.compile(r"OM\d{10}"), "OM followed by 10 digits, e.g. OM1100000300"),
                      "ae": (re.compile(r"[0-9]{15}"), "a 15-digit TRN, e.g. 100123456700003")}

UPLOADS_DIR = Path(__file__).resolve().parents[1] / "uploads"
_ALLOWED_IMG = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"}
_MAX_BYTES = 2 * 1024 * 1024  # 2 MB

_FIELDS = [
    "legal_name", "brand_color", "address", "tax_id", "registration_number",
    "economic_code", "national_id", "province", "city", "postal_code",
    "bank_account_no", "iban",
    "email", "phone", "website", "bank_details", "default_payment_terms",
    "invoice_footer", "invoice_number_prefix",
]


class CompanyProfilePut(BaseModel):
    legal_name: str | None = Field(None, max_length=256)
    brand_color: str | None = Field(None, max_length=16)
    address: str | None = None
    tax_id: str | None = Field(None, max_length=128)
    registration_number: str | None = Field(None, max_length=128)
    economic_code: str | None = Field(None, max_length=32)
    national_id: str | None = Field(None, max_length=32)
    province: str | None = Field(None, max_length=128)
    city: str | None = Field(None, max_length=128)
    postal_code: str | None = Field(None, max_length=16)
    bank_account_no: str | None = Field(None, max_length=64)
    iban: str | None = Field(None, max_length=34)
    email: str | None = Field(None, max_length=256)
    phone: str | None = Field(None, max_length=64)
    website: str | None = Field(None, max_length=256)
    bank_details: str | None = None
    default_payment_terms: str | None = Field(None, max_length=128)
    invoice_footer: str | None = None
    invoice_number_prefix: str | None = Field(None, max_length=32)

    @field_validator("tax_id", "registration_number", "economic_code", "national_id", "postal_code", "bank_account_no",
                     "iban", "phone", mode="before")
    @classmethod
    def _ascii_identifiers(cls, v):
        """Typed on a Persian keyboard, stored in 0–9 (the invoice PDF and the Moadian export read these)."""
        from app.utils.digits import ascii_digits
        return ascii_digits(v)


def _get_or_create(db: Session) -> CompanyProfile:
    profile = db.execute(select(CompanyProfile)).scalars().first()
    if profile is None:
        profile = CompanyProfile(brand_color=DEFAULT_BRAND_COLOR)
        db.add(profile)
        db.flush()
    return profile


def _serialize(db: Session, profile: CompanyProfile) -> dict:
    import uuid
    cid = get_current_company()
    company = db.get(Company, uuid.UUID(str(cid))) if cid else None      # the context may hold the id as text
    return {
        "company": {
            "name": company.name if company else None,
            "locale": company.locale if company else None,
            "base_currency": company.base_currency if company else None,
        },
        "legal_name": profile.legal_name,
        "brand_color": profile.brand_color or DEFAULT_BRAND_COLOR,
        "address": profile.address,
        "tax_id": profile.tax_id,
        "registration_number": profile.registration_number,
        "economic_code": profile.economic_code,
        "national_id": profile.national_id,
        "province": profile.province,
        "city": profile.city,
        "postal_code": profile.postal_code,
        "bank_account_no": profile.bank_account_no,
        "iban": profile.iban,
        "email": profile.email,
        "phone": profile.phone,
        "website": profile.website,
        "bank_details": profile.bank_details,
        "default_payment_terms": profile.default_payment_terms,
        "invoice_footer": profile.invoice_footer,
        "invoice_number_prefix": profile.invoice_number_prefix,
        "has_logo": bool(profile.logo_path),
        "has_signature": bool(profile.signature_path),
    }


@router.get("")
def get_profile(db: Session = Depends(get_db), _=Depends(get_current_user)) -> dict:
    """Read the profile. Authorization is the router-level RBAC guard
    (SETTINGS_READ — owner, CFO, personal); an extra require_admin here used
    to 403 CFO/personal users despite the route table. Writes below stay
    admin-only (require_admin + SETTINGS_WRITE)."""
    profile = _get_or_create(db)
    db.commit()
    return _serialize(db, profile)


@router.get("/logo")
def get_logo(db: Session = Depends(get_db), _=Depends(get_current_user)) -> FileResponse:
    """Serve the current tenant's logo to any of its signed-in users (it appears
    on every document — not a secret), so the sidebar/brand can render it. Still
    tenant-scoped: the query only sees this company's row, never another's."""
    profile = db.execute(select(CompanyProfile)).scalars().first()
    if profile is None or not profile.logo_path:
        raise HTTPException(status_code=404, detail="No logo")
    abs_path = (UPLOADS_DIR / profile.logo_path).resolve()
    try:
        abs_path.relative_to(UPLOADS_DIR.resolve())  # guard against traversal
    except ValueError:
        raise HTTPException(status_code=404, detail="No logo")
    if not abs_path.is_file():
        raise HTTPException(status_code=404, detail="No logo")
    return FileResponse(abs_path)


@router.put("")
def put_profile(payload: CompanyProfilePut, db: Session = Depends(get_db), _=Depends(require_admin)) -> dict:
    data = payload.model_dump(exclude_unset=True)
    if (data.get("tax_id") or "").strip():
        from app.services.locale_service import get_reporting_locale
        fmt = VAT_NUMBER_FORMATS.get(get_reporting_locale(db))
        if fmt:
            vatin = re.sub(r"\s+", "", data["tax_id"]).upper()
            if not fmt[0].fullmatch(vatin):
                raise HTTPException(status_code=422, detail=f"The VAT number must be {fmt[1]}.")
            data["tax_id"] = vatin
    profile = _get_or_create(db)
    before = {f: getattr(profile, f) for f in _FIELDS}
    for f in _FIELDS:
        if f in data:
            val = data[f]
            if isinstance(val, str):
                val = val.strip() or None
            setattr(profile, f, val)
    if not profile.brand_color:
        profile.brand_color = DEFAULT_BRAND_COLOR
    # What every invoice says about the issuer — its bank details above all,
    # where a changed IBAN redirects customers' payments — leaves a trail
    # (review 2026-11-28, scenario CV7).
    changed = {f: {"from": before[f], "to": getattr(profile, f)} for f in _FIELDS if before[f] != getattr(profile, f)}
    if changed:
        db.flush()
        from app.core.money import json_dumps
        log_audit_event(db, action="update", entity_type="company_profile", entity_id=str(profile.id),
                        detail=json_dumps(changed, fallback=str))
    db.commit()
    db.refresh(profile)
    return _serialize(db, profile)


def _save_image(db: Session, file: UploadFile, kind: str) -> dict:
    if file.content_type not in _ALLOWED_IMG:
        raise HTTPException(status_code=400, detail="Logo must be PNG, JPG, GIF or WEBP")
    raw = file.file.read()
    if len(raw) > _MAX_BYTES:
        raise HTTPException(status_code=400, detail="Image too large (max 2 MB)")
    # Check the bytes, not the browser's label: these images are embedded in
    # every PDF and served back, so an HTML/SVG payload must never pass as PNG.
    from app.core.file_validation import validate_file_magic
    validate_file_magic(raw, file.content_type)
    cid = get_current_company()
    if not cid:
        raise HTTPException(status_code=400, detail="No company context")
    ext = _ALLOWED_IMG[file.content_type]
    rel_dir = Path("branding") / str(cid)
    abs_dir = UPLOADS_DIR / rel_dir
    abs_dir.mkdir(parents=True, exist_ok=True)
    rel_path = rel_dir / f"{kind}{ext}"
    (UPLOADS_DIR / rel_path).write_bytes(raw)
    profile = _get_or_create(db)
    if kind == "logo":
        profile.logo_path = str(rel_path)
    else:
        profile.signature_path = str(rel_path)
    db.flush()
    log_audit_event(db, action="update", entity_type="company_profile", entity_id=str(profile.id),
                    detail=f"{kind} uploaded ({file.content_type}, {len(raw)} bytes)")
    db.commit()
    return {"ok": True, "kind": kind}


@router.post("/logo")
def upload_logo(file: UploadFile = File(...), db: Session = Depends(get_db), _=Depends(require_admin)) -> dict:
    return _save_image(db, file, "logo")


@router.post("/signature")
def upload_signature(file: UploadFile = File(...), db: Session = Depends(get_db), _=Depends(require_admin)) -> dict:
    return _save_image(db, file, "signature")
