from __future__ import annotations

import hmac

from fastapi.responses import RedirectResponse
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    parse_session_token,
    create_session_token,
    get_current_user,
    hash_password,
    needs_rehash,
    require_admin,
    validate_password_strength,
    verify_password,
)
from app.core.audit import audit_log, get_client_ip
from app.core.config import settings
from app.core.rate_limit import RateLimiter  # noqa: F401  (re-exported for older imports)
from app.core.secrets import decrypt_secret, encrypt_secret
from app.core.shared_state import DbRateLimiter
from app.core.two_factor import (
    issue_challenge,
    new_recovery_codes,
    new_secret,
    parse_challenge,
    provisioning_uri,
    qr_svg,
    recovery_codes_left,
    use_recovery_code,
    verify_totp,
    was_already_used,
)
from app.db.session import get_db
from app.models.user import User
from app.services.email_verification import (
    awaiting_verification,
    consume_token,
    issue_token,
    send_verification_email,
    verification_required,
)
from app.services.company_service import SUPPORTED_LOCALES, provision_company

router = APIRouter(prefix="/auth", tags=["auth"])


def _company_dict(company) -> dict | None:
    if company is None:
        return None
    return {
        "id": str(company.id),
        "name": company.name,
        "slug": company.slug,
        "locale": company.locale,
        "base_currency": company.base_currency,
        "status": company.status,
    }

# Brute-force protection (security review 2026-09-24, M2):
#  * per username: 5 FAILED attempts per 15 minutes (successes never count, so
#    a legitimate user logging in often is never locked out);
#  * per client IP: 30 failed attempts per 15 minutes across all usernames
#    (stops one address spraying a password over many accounts).
# Counted in Postgres (roadmap §2.2) so every worker sees the same attempts.
_login_limiter = DbRateLimiter("login", max_requests=5, window_seconds=900)
_login_ip_limiter = DbRateLimiter("login_ip", max_requests=30, window_seconds=900)
_signup_limiter = DbRateLimiter("signup", max_requests=5, window_seconds=3600)
# Verifying against this when the username does not exist makes an unknown
# name cost the same time as a wrong password — no user enumeration by timing.
_DUMMY_HASH, _DUMMY_SALT = hash_password("no-such-user-timing-equaliser")
SUPPORTED_LANGUAGES = {"en", "fa", "es", "ar"}


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class SignupRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    # Required only when the server can send mail — see the signup handler.
    email: str | None = Field(default=None, max_length=254)
    # What to call their books; defaults to the username.
    display_name: str | None = Field(default=None, max_length=256)
    locale: str = Field(default="default")
    # A household invitation (roadmap §4.12): join an existing person's books
    # instead of starting new ones. Works even with self-signup off.
    invite: str | None = Field(default=None, max_length=128)


# The password the seed gives the first admin. A login that presents it (for
# any account) is let in only as far as the change-password screen.
DEFAULT_SEED_PASSWORD = "admin"


def _same_text(a: str, b: str) -> bool:
    """Constant-time equality for any text. ``hmac.compare_digest`` refuses
    str with non-ASCII characters (TypeError): a correct Persian password used
    to end its sign-in with a 500 (review 2026-11-16)."""
    return hmac.compare_digest((a or "").encode("utf-8"), (b or "").encode("utf-8"))
MIN_PASSWORD_LENGTH = 8


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=128)


def _set_session_cookie(request: Request, response: Response, token: str) -> None:
    # Secure flag: explicit override if set, else follow the request scheme so
    # plain-HTTP access still stores the cookie (a Secure cookie is dropped by
    # browsers over http://).
    cookie_secure = (
        settings.auth_cookie_secure
        if settings.auth_cookie_secure is not None
        else request.url.scheme == "https"
    )
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=cookie_secure,
        max_age=int(settings.auth_session_hours * 3600),
        path="/",
    )


def _session_token_for(user: User, *, must_change_password: bool = False) -> str:
    return create_session_token(
        user_id=str(user.id), username=user.username, is_admin=user.is_admin,
        company_id=str(user.company_id) if user.company_id else None,
        is_superadmin=user.is_superadmin, token_version=user.token_version,
        role=getattr(user, "role", None) or "owner",
        entity_id=str(user.entity_id) if getattr(user, "entity_id", None) else None,
        must_change_password=must_change_password,
    )


class PreferencesPatchRequest(BaseModel):
    language: str = Field(min_length=2, max_length=8)


def password_step(username: str, password: str, request: Request, db: Session):
    """The password half of a sign-in, shared by the web (cookie) and the phone
    (bearer) sign-ins: limits, verification, the suspended-company check and
    the default-password lock. Returns ``(user, company, must_change,
    challenge)``; ``challenge`` is set when the account has two-factor on and
    the session must wait for the code."""
    username = username.strip()
    ip_key = f"ip:{get_client_ip(request) or 'unknown'}"
    if not _login_limiter.would_allow(db, username) or not _login_ip_limiter.would_allow(db, ip_key):
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again later.")
    user = db.execute(select(User).where(User.username == username)).scalars().first()
    if user is None:
        verify_password(password, _DUMMY_HASH, _DUMMY_SALT)  # constant-time-ish: same work as a real check
    if not user or not user.is_active or not verify_password(password, user.password_hash, user.password_salt):
        _login_limiter.hit(db, username)
        _login_ip_limiter.hit(db, ip_key)
        audit_log(db, action="login_failed", entity_type="user", detail=f"Failed login for '{username}'", ip_address=get_client_ip(request))
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid username or password")

    if awaiting_verification(user):
        raise HTTPException(
            status_code=403,
            detail="Confirm your email address before signing in. Check your inbox for the link.",
        )

    # Upgrade a stale hash now — a successful verify is the only moment the
    # plaintext exists, so raising the work factor can only ever take effect
    # here. Never block the login on it: a failed rehash is not the user's
    # problem, and the old hash still verifies fine.
    try:
        if needs_rehash(user.password_hash):
            user.password_hash, user.password_salt = hash_password(password)
            db.commit()
    except Exception:  # pragma: no cover - defensive
        db.rollback()

    # Refuse a login whose company is suspended. Checked AFTER credential
    # verification so it never leaks whether a username exists.
    company = _active_company_or_refuse(db, user, request)

    # The seeded default password gets a locked session: nothing but the
    # change-password screen works until a real password is set (production
    # QA 2026-09-24 found admin/admin still active on a live server).
    must_change = _same_text(password, DEFAULT_SEED_PASSWORD)
    _login_limiter.reset(db, username)  # a correct password clears the failed-attempt count

    if two_factor_on(user):
        # The password was right; the session waits for the authenticator
        # code (POST /auth/login/2fa). No cookie yet — only a signed,
        # five-minute challenge that is useless as a session.
        audit_log(db, action="login_2fa_challenge", entity_type="user", entity_id=str(user.id),
                  user_id=str(user.id), username=user.username, ip_address=get_client_ip(request))
        db.commit()
        return user, company, must_change, issue_challenge(
            user_id=str(user.id), token_version=int(user.token_version or 0), must_change_password=must_change)
    return user, company, must_change, None


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    user, company, must_change, challenge = password_step(payload.username, payload.password, request, db)
    if challenge:
        return {"ok": False, "two_factor_required": True, "challenge": challenge}
    audit_log(db, action="login", entity_type="user", entity_id=str(user.id), user_id=str(user.id), username=user.username,
              detail=("default password — change required" if must_change else None), ip_address=get_client_ip(request))
    db.commit()  # the successful sign-in used to be flushed and then rolled back with the session
    _set_session_cookie(request, response, _session_token_for(user, must_change_password=must_change))
    return _login_body(user, company, must_change)


def _active_company_or_refuse(db: Session, user: User, request: Request):
    company = None
    if user.company_id is not None:
        from app.models.company import Company
        from app.db.tenant import tenant_bypass
        with tenant_bypass():
            company = db.get(Company, user.company_id)
        if company is not None and company.status != "active":
            audit_log(db, action="login_refused", entity_type="user", entity_id=str(user.id),
                      detail=f"Suspended company for '{user.username}'", ip_address=get_client_ip(request))
            db.commit()
            raise HTTPException(status_code=403, detail="This company account is suspended")
    return company


def _login_body(user: User, company, must_change: bool) -> dict:
    return {
        "ok": True,
        "must_change_password": must_change,
        "user": {
            "id": str(user.id),
            "username": user.username,
            "is_admin": user.is_admin,
            "is_superadmin": user.is_superadmin,
            "role": getattr(user, "role", None) or "owner",
            "entity_id": str(user.entity_id) if getattr(user, "entity_id", None) else None,
            "preferred_language": user.preferred_language or "en",
        },
        "company": _company_dict(company),
    }


# --- two-factor sign-in (app/core/two_factor.py) ------------------------------------
# Five wrong codes per user per 15 minutes, shared by every worker.
_two_factor_limiter = DbRateLimiter("login_2fa", max_requests=5, window_seconds=900)


def two_factor_on(user: User | None) -> bool:
    return bool(user is not None and user.totp_enabled_at is not None and user.totp_secret)


def _check_second_factor(user: User, code: str, *, allow_recovery: bool = True) -> str | None:
    """'totp' or 'recovery' when the code is good (and consumed), else None."""
    step = verify_totp(decrypt_secret(user.totp_secret), code, last_step=user.totp_last_step)
    if step is not None:
        user.totp_last_step = step
        return "totp"
    if allow_recovery:
        remaining = use_recovery_code(user.totp_recovery, code)
        if remaining is not None:
            user.totp_recovery = remaining
            return "recovery"
    return None


def _clear_two_factor(user: User) -> None:
    user.totp_secret = None
    user.totp_pending_secret = None
    user.totp_enabled_at = None
    user.totp_last_step = None
    user.totp_recovery = None


class TwoFactorLoginRequest(BaseModel):
    challenge: str = Field(min_length=1, max_length=1024)
    code: str = Field(min_length=1, max_length=32)


def second_factor_step(challenge: str, code: str, request: Request, db: Session, *, via: str | None = None):
    """The code half of a sign-in (web and phone alike). Returns ``(user,
    company, must_change, method, recovery_codes_left)``."""
    import uuid as _uuid

    data = parse_challenge(challenge)
    # the code lets the page start over whatever language the message is in
    expired = HTTPException(status_code=401, detail="Sign-in timed out. Enter your password again.",
                            headers={"X-Error-Code": "signin_timed_out"})
    if data is None:
        raise expired
    uid = str(data["uid"])
    if not _two_factor_limiter.would_allow(db, uid):
        raise HTTPException(status_code=429, detail="Too many wrong codes. Try again later.")
    try:
        user = db.get(User, _uuid.UUID(uid))
    except ValueError:
        user = None
    # A password change, deactivation or 2FA reset since the password step
    # bumps token_version and kills the challenge.
    if (user is None or not user.is_active or not two_factor_on(user)
            or int(user.token_version or 0) != int(data.get("tv", -1))):
        raise expired
    company = _active_company_or_refuse(db, user, request)
    method = _check_second_factor(user, code)
    if method is None:
        _two_factor_limiter.hit(db, uid)
        audit_log(db, action="login_2fa_failed", entity_type="user", entity_id=uid, user_id=uid,
                  username=user.username, ip_address=get_client_ip(request))
        db.commit()
        if was_already_used(decrypt_secret(user.totp_secret), code, last_step=user.totp_last_step):
            raise HTTPException(status_code=401, detail="That code was already used. Wait for the next one.")
        raise HTTPException(status_code=401, detail="That code is not right. Check the time on your phone and try again.")
    _two_factor_limiter.reset(db, uid)
    left = recovery_codes_left(user.totp_recovery)
    must_change = bool(data.get("pwc"))
    audit_log(db, action="login", entity_type="user", entity_id=uid, user_id=uid, username=user.username,
              detail=("two-factor: authenticator code" if method == "totp"
                      else f"two-factor: recovery code ({left} left)")
                     + ("; default password — change required" if must_change else "")
                     + (f"; {via}" if via else ""),
              ip_address=get_client_ip(request))
    db.commit()
    return user, company, must_change, method, left


@router.post("/login/2fa")
def login_two_factor(payload: TwoFactorLoginRequest, request: Request, response: Response,
                     db: Session = Depends(get_db)) -> dict:
    """Second step of a sign-in: the password was right, now the code."""
    user, company, must_change, method, left = second_factor_step(payload.challenge, payload.code, request, db)
    _set_session_cookie(request, response, _session_token_for(user, must_change_password=must_change))
    body = _login_body(user, company, must_change)
    body["two_factor_method"] = method
    body["recovery_codes_left"] = left
    return body


@router.get("/invite/{token}")
def invite_info(token: str, request: Request, db: Session = Depends(get_db)) -> dict:
    """What a household link is for — the books' name and who sent it — so the
    sign-up page can say "Join Sara's books". Rate-limited like sign-up."""
    from app.services import household as hh
    ip = get_client_ip(request)
    if not _signup_limiter.is_allowed(db, ip or "unknown"):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again later.")
    try:
        return hh.describe(db, token)
    except hh.HouseholdError as e:
        raise HTTPException(status_code=e.status, detail=str(e)) from e


def _join_household(payload: "SignupRequest", request: Request, response: Response, db: Session, ip) -> dict:
    """Sign-up through a household invitation: a personal user of the inviter's books."""
    from app.services import household as hh
    try:
        user, inv = hh.accept(db, payload.invite, username=payload.username, password=payload.password,
                              email=payload.email)
    except hh.HouseholdError as e:
        db.rollback()
        raise HTTPException(status_code=e.status, detail=str(e)) from e
    from app.core.messages import request_language
    user.preferred_language = request_language(request.headers)   # the language they signed up in
    pending = verification_required() and user.email_verified_at is None
    if pending and not user.email:
        db.rollback()
        raise HTTPException(status_code=400, detail="A valid email address is required.")
    if pending:
        issue_token(user)
    audit_log(db, action="signup", entity_type="user", entity_id=str(user.id), user_id=str(user.id),
              username=user.username, detail=f"Joined the household by invitation {inv.id}", ip_address=ip)
    db.commit()
    if pending:
        send_verification_email(user)
        return {"ok": True, "pending_verification": True,
                "message": f"Account created. Check {user.email} to confirm your address before signing in."}
    _set_session_cookie(request, response, _session_token_for(user))
    return {"ok": True, "joined": True,
            "user": {"id": str(user.id), "username": user.username, "is_admin": False, "is_superadmin": False,
                     "role": user.role}}


def valid_email(candidate: str | None) -> bool:
    candidate = (candidate or "").strip()
    return bool(candidate) and "@" in candidate and not candidate.startswith("@") and not candidate.endswith("@")


def create_personal_account(db: Session, *, username: str, password: str, email: str | None,
                            display_name: str | None = None, locale: str | None = "default",
                            language: str | None = None, ip: str | None = None, via: str | None = None):
    """A new person's own books and their login — the sign-up page's and the bot's (scenario CU3) alike.
    Returns ``(company, user, pending_verification)``; when the server sends mail, the address must be
    confirmed before the first sign-in and the e-mail has gone. Raises HTTPException (400) for a weak
    password, a missing address, an unknown locale or a username already taken. Commits."""
    username = (username or "").strip()
    try:
        validate_password_strength(password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    # Checked before provision_company, which commits: rejecting afterwards
    # would leave an orphan account holding the username.
    if verification_required() and not valid_email(email):
        raise HTTPException(status_code=400, detail="A valid email address is required.")

    locale = (locale or "default").strip().lower()
    if locale not in SUPPORTED_LOCALES:
        raise HTTPException(status_code=400, detail=f"Unsupported locale '{locale}'")

    try:
        company, user = provision_company(
            db,
            name=(display_name or "").strip() or username,
            locale=locale,
            base_currency="",                    # the locale's (company_service.LOCALE_CURRENCIES)
            username=username,
            password=password,
            kind="personal",
        )
    except ValueError as e:
        db.rollback()
        # Covers the duplicate-username case; the message is the service's.
        raise HTTPException(status_code=400, detail=str(e)) from e

    if language in SUPPORTED_LANGUAGES:
        user.preferred_language = language

    email = (email or "").strip() or None
    pending_verification = verification_required()
    if pending_verification:
        user.email = email
        issue_token(user)
    elif email:
        user.email = email

    audit_log(db, action="signup", entity_type="user", entity_id=str(user.id),
              detail=f"Self-signup for '{username}'" + (f" ({via})" if via else ""), ip_address=ip)
    db.commit()

    if pending_verification:
        # Best effort: the account exists either way, and the user can ask for
        # another link. Failing the signup over a mail hiccup would be worse.
        send_verification_email(user)
    return company, user, pending_verification


@router.post("/signup", status_code=201)
def signup(payload: SignupRequest, request: Request, response: Response,
           db: Session = Depends(get_db)) -> dict:
    """Create a personal-finance account and sign the user in.

    Only ever creates a **personal** tenant: an anonymous stranger must not be
    able to provision a business company with payroll, approvals and user
    management attached. Business tenants stay super-admin provisioned.

    Off unless the operator sets ALLOW_SELF_SIGNUP. When the server sends mail
    (SMTP_HOST set), an e-mail address is required and must be confirmed before
    the first sign-in; without mail (air-gapped servers) the protections are the
    opt-in flag and a per-IP rate limit. The Telegram/Bale bot makes accounts
    the same way (``create_personal_account``, scenario CU3).
    """
    if not settings.allow_self_signup and not payload.invite:
        raise HTTPException(status_code=403, detail="Self-signup is disabled on this server.")

    ip = get_client_ip(request)
    if not _signup_limiter.is_allowed(db, ip or "unknown"):
        raise HTTPException(status_code=429, detail="Too many sign-up attempts. Try again later.")
    if payload.invite:
        return _join_household(payload, request, response, db, ip)

    from app.core.messages import request_language
    email = (payload.email or "").strip() or None
    company, user, pending_verification = create_personal_account(
        db, username=payload.username, password=payload.password, email=email,
        display_name=payload.display_name, locale=payload.locale,
        # the language they signed up in, for the e-mails that follow and their first sign-in
        language=request_language(request.headers), ip=ip)

    if pending_verification:
        return {
            "ok": True,
            "pending_verification": True,
            "message": f"Account created. Check {email} to confirm your address before signing in.",
        }

    # Sign them in: they just proved the password, so a second step would be
    # friction with no security gain.
    token = create_session_token(
        user_id=str(user.id), username=user.username, is_admin=user.is_admin,
        company_id=str(user.company_id) if user.company_id else None,
        is_superadmin=user.is_superadmin, token_version=user.token_version,
        role=user.role, entity_id=None,
    )
    cookie_secure = (
        settings.auth_cookie_secure
        if settings.auth_cookie_secure is not None
        else request.url.scheme == "https"
    )
    response.set_cookie(
        key=settings.auth_cookie_name, value=token, httponly=True, samesite="lax",
        secure=cookie_secure, max_age=int(settings.auth_session_hours * 3600), path="/",
    )
    return {
        "ok": True,
        "user": {
            "id": str(user.id),
            "username": user.username,
            "is_admin": user.is_admin,
            "is_superadmin": user.is_superadmin,
            "role": user.role,
            "entity_id": None,
            "preferred_language": user.preferred_language or "en",
        },
        "company": _company_dict(company),
    }


@router.get("/verify")
def verify_email(token: str = "", db: Session = Depends(get_db)) -> RedirectResponse:
    """Confirm an address from the emailed link.

    A GET because it is clicked in a mail client, and it redirects to the login
    page rather than returning JSON — nobody wants a raw payload in a browser
    tab. The outcome is carried in the query string so the page can say what
    happened.
    """
    ok, message = consume_token(db, token)
    from urllib.parse import quote

    return RedirectResponse(
        url=f"/login?verified={'1' if ok else '0'}&msg={quote(message)}",
        status_code=303,
    )


@router.post("/resend-verification")
def resend_verification(payload: LoginRequest, db: Session = Depends(get_db)) -> dict:
    """Send a fresh confirmation link.

    Credentials are required so this cannot be used to spray mail at an address
    on someone else's behalf, and the reply is deliberately identical whether
    or not the account exists — otherwise it would confirm which usernames are
    registered.
    """
    generic = {"ok": True, "message": "If that account needs confirming, a new link is on its way."}
    if not _login_limiter.is_allowed(db, f"resend:{payload.username.strip()}"):
        raise HTTPException(status_code=429, detail="Too many requests. Try again later.")

    user = db.execute(
        select(User).where(User.username == payload.username.strip())
    ).scalars().first()
    if not user or not verify_password(payload.password, user.password_hash, user.password_salt):
        return generic
    if not awaiting_verification(user):
        return generic

    issue_token(user)
    db.commit()
    send_verification_email(user)
    return generic


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """Log out everywhere: bump token_version so the cookie (and any copy of
    it on another device) stops working, not just the browser's copy."""
    current = getattr(request.state, "user", None) or parse_session_token(request.cookies.get(settings.auth_cookie_name))
    if current is not None:
        user = _load_user(db, current)
        if user is not None:
            user.token_version = int(user.token_version or 0) + 1
            db.commit()
            audit_log(db, action="logout", entity_type="user", entity_id=str(user.id), user_id=str(user.id),
                      username=user.username, ip_address=get_client_ip(request))
            db.commit()
    response.delete_cookie(key=settings.auth_cookie_name, path="/")
    return {"ok": True}


def _load_user(db: Session, current) -> User | None:
    """Session user ids travel as strings; the column is a UUID (SQLite in
    tests insists on the real type)."""
    import uuid as _uuid

    try:
        key = _uuid.UUID(str(current.user_id))
    except (ValueError, TypeError, AttributeError):
        key = current.user_id
    try:
        return db.get(User, key)
    except Exception:
        return None


@router.get("/me")
def me(current=Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    from app.models.company import Company
    from app.db.tenant import tenant_bypass
    user_row = _load_user(db, current)
    user_language = user_row.preferred_language if user_row and user_row.preferred_language else "en"
    import uuid as _uuid

    company = None
    if current.company_id:
        try:
            company_key = _uuid.UUID(str(current.company_id))
        except ValueError:
            company_key = None
        if company_key is not None:
            with tenant_bypass():
                company = db.get(Company, company_key)
    from app.core.release_notes import whats_new_for

    role = getattr(current, "role", None) or "owner"
    return {
        "authenticated": True,
        "user": {
            "id": current.user_id,
            "username": current.username,
            "is_admin": current.is_admin,
            "is_superadmin": current.is_superadmin,
            "role": role,
            "entity_id": (
                str(user_row.entity_id) if user_row and user_row.entity_id else None
            ),
            "preferred_language": user_language,
            "two_factor_enabled": two_factor_on(user_row),
            # Owners and super-admins can move money and users: nudge them.
            "two_factor_recommended": bool(current.is_superadmin or role == "owner"),
        },
        "company": _company_dict(company),
        # Releases this user hasn't been walked through yet (first login after
        # an update shows the tour; POST /auth/whats-new/seen marks it done).
        "whats_new": whats_new_for(role, user_row.last_seen_release if user_row else None,
                                   locale=(company.locale if company else None)),
    }


@router.get("/whats-new")
def whats_new(current=Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Every release's highlights for this role (the Settings button), plus
    what is still unseen."""
    from app.core.release_notes import whats_new_for

    user_row = _load_user(db, current)
    role = getattr(current, "role", None) or "owner"
    locale = None
    if getattr(current, "company_id", None):
        import uuid as _uuid
        from app.models.company import Company
        try:
            company = db.get(Company, _uuid.UUID(str(current.company_id)))
        except (ValueError, TypeError):
            company = None
        locale = company.locale if company else None
    return whats_new_for(role, user_row.last_seen_release if user_row else None, include_all=True,
                         locale=locale)


@router.post("/whats-new/seen")
def whats_new_seen(current=Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Remember that this user has seen the current release's tour."""
    from app.core.release_notes import CURRENT_RELEASE

    user_row = _load_user(db, current)
    if user_row is None:
        raise HTTPException(status_code=404, detail="User not found")
    user_row.last_seen_release = CURRENT_RELEASE
    db.commit()
    return {"last_seen_release": CURRENT_RELEASE, "seen": True}


@router.post("/change-password")
def change_password(payload: PasswordChangeRequest, request: Request, response: Response,
                    db: Session = Depends(get_db), current=Depends(get_current_user)) -> dict:
    user = _load_user(db, current)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    # Proof of possession: a hijacked session must not be able to set a new
    # password (security review 2026-09-24, H3).
    if not verify_password(payload.current_password, user.password_hash, user.password_salt):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    new = payload.password
    try:
        validate_password_strength(new)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if _same_text(new, DEFAULT_SEED_PASSWORD) or new.lower() == user.username.lower():
        raise HTTPException(status_code=400, detail="Choose a password that is not the default and not your username.")
    if _same_text(new, payload.current_password):
        raise HTTPException(status_code=400, detail="The new password must differ from the current one.")
    h, s = hash_password(new)
    user.password_hash = h
    user.password_salt = s
    # Every other session of this user dies with the old password; this one
    # is re-issued below with the new version.
    user.token_version = int(user.token_version or 0) + 1
    db.commit()
    audit_log(db, action="password_changed", entity_type="user", entity_id=str(user.id), user_id=str(user.id),
              username=user.username, ip_address=get_client_ip(request))
    db.commit()
    # Re-issue the session without the change-required lock.
    _set_session_cookie(request, response, _session_token_for(user, must_change_password=False))
    return {"ok": True}


class TwoFactorPasswordRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class TwoFactorCodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=32)


class TwoFactorDisableRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=32)


def _require_password(db: Session, user: User, password: str) -> None:
    """Re-authentication for 2FA changes. Wrong guesses count against the same
    per-username bucket as the login form, so a stolen session cannot be used
    to brute-force the password here either."""
    if not _login_limiter.would_allow(db, user.username):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again later.")
    if not verify_password(password, user.password_hash, user.password_salt):
        _login_limiter.hit(db, user.username)
        raise HTTPException(status_code=400, detail="Password is incorrect.")


def _two_factor_status(user: User) -> dict:
    return {
        "enabled": two_factor_on(user),
        "enabled_at": user.totp_enabled_at.isoformat() if user.totp_enabled_at else None,
        "pending": bool(user.totp_pending_secret) and not two_factor_on(user),
        "recovery_codes_left": recovery_codes_left(user.totp_recovery) if two_factor_on(user) else 0,
    }


def _reissue(request: Request, response: Response, db: Session, user: User) -> None:
    """Every other session ends; this one continues on the new version."""
    user.token_version = int(user.token_version or 0) + 1
    db.commit()
    _set_session_cookie(request, response, _session_token_for(user))


@router.get("/2fa")
def two_factor_status(db: Session = Depends(get_db), current=Depends(get_current_user)) -> dict:
    user = _load_user(db, current)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return _two_factor_status(user)


@router.post("/2fa/setup")
def two_factor_setup(payload: TwoFactorPasswordRequest, db: Session = Depends(get_db),
                     current=Depends(get_current_user)) -> dict:
    """Step 1: a fresh secret to scan. Nothing changes for sign-in until the
    first code confirms it (POST /auth/2fa/enable)."""
    user = _load_user(db, current)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if two_factor_on(user):
        raise HTTPException(status_code=409, detail="Two-factor sign-in is already on. Turn it off first to move it to a new phone.")
    _require_password(db, user, payload.password)
    secret = new_secret()
    user.totp_pending_secret = encrypt_secret(secret)
    db.commit()
    uri = provisioning_uri(secret, user.username)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": qr_svg(uri)}


@router.post("/2fa/enable")
def two_factor_enable(payload: TwoFactorCodeRequest, request: Request, response: Response,
                      db: Session = Depends(get_db), current=Depends(get_current_user)) -> dict:
    """Step 2: the first code from the app proves the scan worked."""
    from datetime import datetime, timezone

    user = _load_user(db, current)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if two_factor_on(user):
        raise HTTPException(status_code=409, detail="Two-factor sign-in is already on.")
    secret = decrypt_secret(user.totp_pending_secret)
    if not secret:
        raise HTTPException(status_code=400, detail="Start the setup again — scan a new code first.")
    step = verify_totp(secret, payload.code)
    if step is None:
        raise HTTPException(status_code=400, detail="That code is not right. Check the time on your phone and try again.")
    codes, hashes = new_recovery_codes()
    user.totp_secret = user.totp_pending_secret
    user.totp_pending_secret = None
    user.totp_enabled_at = datetime.now(timezone.utc)
    user.totp_last_step = step
    user.totp_recovery = hashes
    audit_log(db, action="2fa_enabled", entity_type="user", entity_id=str(user.id), user_id=str(user.id),
              username=user.username, ip_address=get_client_ip(request))
    _reissue(request, response, db, user)
    return {**_two_factor_status(user), "recovery_codes": codes}


@router.post("/2fa/disable")
def two_factor_disable(payload: TwoFactorDisableRequest, request: Request, response: Response,
                       db: Session = Depends(get_db), current=Depends(get_current_user)) -> dict:
    """Needs the password AND a code (or a recovery code): a session left open
    on a shared computer must not be enough to remove the second factor."""
    user = _load_user(db, current)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not two_factor_on(user):
        raise HTTPException(status_code=400, detail="Two-factor sign-in is not on.")
    _require_password(db, user, payload.password)
    if _check_second_factor(user, payload.code) is None:
        db.rollback()
        raise HTTPException(status_code=400, detail="That code is not right.")
    _clear_two_factor(user)
    audit_log(db, action="2fa_disabled", entity_type="user", entity_id=str(user.id), user_id=str(user.id),
              username=user.username, ip_address=get_client_ip(request))
    _reissue(request, response, db, user)
    return _two_factor_status(user)


@router.post("/2fa/recovery-codes")
def two_factor_new_recovery_codes(payload: TwoFactorCodeRequest, request: Request,
                                  db: Session = Depends(get_db), current=Depends(get_current_user)) -> dict:
    """Replace the recovery codes (the old ones stop working). Needs a code
    from the app itself, not a recovery code."""
    user = _load_user(db, current)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not two_factor_on(user):
        raise HTTPException(status_code=400, detail="Two-factor sign-in is not on.")
    if _check_second_factor(user, payload.code, allow_recovery=False) is None:
        raise HTTPException(status_code=400, detail="That code is not right.")
    codes, hashes = new_recovery_codes()
    user.totp_recovery = hashes
    audit_log(db, action="2fa_recovery_codes_replaced", entity_type="user", entity_id=str(user.id),
              user_id=str(user.id), username=user.username, ip_address=get_client_ip(request))
    db.commit()
    return {**_two_factor_status(user), "recovery_codes": codes}


@router.patch("/preferences")
def update_preferences(payload: PreferencesPatchRequest, db: Session = Depends(get_db), current=Depends(get_current_user)) -> dict:
    user = _load_user(db, current)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    lang = (payload.language or "").strip().lower()
    if lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail="Unsupported language")
    user.preferred_language = lang
    db.commit()
    return {"ok": True, "language": user.preferred_language}


@router.get("/admin-check")
def admin_check(_=Depends(require_admin)) -> dict:
    return {"ok": True}
