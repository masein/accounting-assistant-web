"""Role-based access control (RBAC) — the single, central, default-deny guard.

Roles live *within* a company (they pair with the tenant `company_id` filter in
`app/db/tenant.py`; every check is company AND role). `is_superadmin` stays
orthogonal — it's a platform-level flag, not a company role.

Enforcement is deliberately NOT ad-hoc per route. Instead:

* `ROLE_PERMISSIONS` maps each role to the set of capabilities it holds.
* `ROUTE_PERMISSIONS` maps every `(HTTP method, route path template)` to the
  permission(s) that unlock it.
* `enforce_route_permission` is one dependency attached to every business router
  (`include_router(..., dependencies=[Depends(enforce_route_permission)])`). It
  runs after routing, so `request.scope["route"].path` is the templated path
  (e.g. `/transactions/{transaction_id}`), which it looks up in the table.

Default-deny: a route with no mapping is denied to everyone except the Owner
(and superadmin). So forgetting to map a new endpoint fails closed, never open.

Object-level ownership (an Employee may read only their *own* time / expenses /
payslips) and sensitive-field stripping (salary, bank numbers) are enforced in
the data layer on top of this — this module is the route-level gate.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status

from app.core.auth import SessionUser, get_current_user


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
class Role:
    OWNER = "owner"
    CFO = "cfo"
    ACCOUNTANT = "accountant"
    MANAGER = "manager"
    EMPLOYEE = "employee"
    VIEWER = "viewer"
    # Personal-finance mode: the sole user of their own single-user company
    # (kind='personal'). Full books + reports inside that tenant, none of the
    # SME machinery (payroll, approvals, POs, migration, user management).
    PERSONAL = "personal"


ALL_ROLES = (Role.OWNER, Role.CFO, Role.ACCOUNTANT, Role.MANAGER, Role.EMPLOYEE, Role.VIEWER, Role.PERSONAL)
DEFAULT_ROLE = Role.OWNER  # the pre-RBAC single company login becomes the Owner


# ---------------------------------------------------------------------------
# Permissions (capability:action)
# ---------------------------------------------------------------------------
class Perm:
    SETTINGS_READ = "settings:read"
    SETTINGS_WRITE = "settings:write"
    USERS_MANAGE = "users:manage"
    BOOKS_READ = "books:read"
    BOOKS_WRITE = "books:write"
    PAYROLL_READ = "payroll:read"
    PAYROLL_WRITE = "payroll:write"
    PAYROLL_OWN = "payroll:own"        # an employee's own payslip only
    BANK_READ = "bank:read"            # bank account numbers / balances
    REPORTS_READ = "reports:read"      # dashboard + standard/manager reports
    REPORTS_LIMITED = "reports:limited"  # the slice a Manager may see
    CFO_READ = "cfo:read"              # CFO / CEO mode
    APPROVALS_WRITE = "approvals:write"
    MIGRATION_WRITE = "migration:write"  # import from another accounting system
    PETTY_OWN = "petty:own"        # hold a petty cash float, record expenses
    PETTY_MANAGE = "petty:manage"  # create/charge/adjust accounts, approve expenses
    TIME_OWN = "time:own"              # log/view own time
    EXPENSES_OWN = "expenses:own"      # submit/view own expenses
    # LLM provider/model wiring. Owner-only by construction: no other role
    # lists it, and ALL_PERMS (Owner) is derived by reflection. Spelled out as
    # its own capability so the route table states the intent, rather than
    # leaving it to a require_admin stacked on top of a laxer mapping.
    AI_CONFIG = "ai:config"
    # The AI review queue (roadmap §5.5): other users' chat turns, kept for
    # review. Owner-only by construction, like AI_CONFIG.
    AI_REVIEW = "ai:review"
    # The statements mailbox (roadmap §4.1): its password reads the company's
    # mail, so setting it up is the owner's (and a personal user's, for their
    # own books) — not every role that can import a statement.
    BANK_MAIL = "bank_mail:manage"
    # Platform-level settings (AI providers, chat shape). Held by NO company
    # role — only the super-admin passes (user_can_access short-circuits on
    # is_superadmin). Excluded from ALL_PERMS below so the owner doesn't get it.
    PLATFORM_ADMIN = "platform:admin"


ALL_PERMS = frozenset(
    v for k, v in vars(Perm).items()
    if not k.startswith("_") and isinstance(v, str) and k != "PLATFORM_ADMIN"
)

# Any authenticated user with a known role may hit these harmless lookups
# (currency metadata, chart of accounts, payment methods) — the forms need them.
ANY_ROLE = "*"


# ---------------------------------------------------------------------------
# Role -> permissions
# ---------------------------------------------------------------------------
ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    # Owner: everything within the company.
    Role.OWNER: ALL_PERMS,
    # CFO: full books + payroll + all reports incl CFO/CEO + approvals; reads
    # settings; NO user management, NO settings write.
    Role.CFO: frozenset({
        Perm.SETTINGS_READ,
        Perm.BOOKS_READ, Perm.BOOKS_WRITE,
        Perm.PAYROLL_READ, Perm.PAYROLL_WRITE,
        Perm.BANK_READ,
        Perm.REPORTS_READ, Perm.REPORTS_LIMITED,
        Perm.CFO_READ,
        Perm.APPROVALS_WRITE,
        Perm.PETTY_OWN, Perm.PETTY_MANAGE,
    }),
    # Accountant: full books + payroll (read/write) + standard reports; NO CFO
    # mode, NO user management, NO settings write, NO approvals.
    Role.ACCOUNTANT: frozenset({
        Perm.BOOKS_READ, Perm.BOOKS_WRITE,
        Perm.PAYROLL_READ, Perm.PAYROLL_WRITE,
        Perm.BANK_READ,
        Perm.REPORTS_READ, Perm.REPORTS_LIMITED,
        Perm.MIGRATION_WRITE,
        Perm.PETTY_OWN, Perm.PETTY_MANAGE,
    }),
    # Manager/Approver: act on over-threshold items + a limited report slice.
    Role.MANAGER: frozenset({
        Perm.APPROVALS_WRITE,
        Perm.REPORTS_LIMITED,
        Perm.PETTY_OWN,
    }),
    # Employee: self-service only — own time, own expenses, own payslip.
    Role.EMPLOYEE: frozenset({
        Perm.TIME_OWN,
        Perm.EXPENSES_OWN,
        Perm.PAYROLL_OWN,
        Perm.PETTY_OWN,
    }),
    # Viewer: read-only reports/dashboard (sensitive fields stripped downstream).
    Role.VIEWER: frozenset({
        Perm.REPORTS_READ, Perm.REPORTS_LIMITED,
    }),
    # Personal: own books + reports (incl. the AI accountant, which rides on
    # books:read/write) inside their own personal-kind company. Reads settings
    # (calendar/currency) but cannot change company settings, manage users,
    # touch payroll/approvals/CFO mode, or import migrations.
    Role.PERSONAL: frozenset({
        Perm.SETTINGS_READ,
        Perm.BOOKS_READ, Perm.BOOKS_WRITE,
        Perm.BANK_READ, Perm.BANK_MAIL,
        Perm.REPORTS_READ,
    }),
}


def role_permissions(role: str | None) -> frozenset[str]:
    return ROLE_PERMISSIONS.get(role or DEFAULT_ROLE, frozenset())


def role_can(role: str | None, required) -> bool:
    """True if `role` satisfies `required` (a single perm, an iterable of perms
    meaning any-of, or the ANY_ROLE sentinel meaning any known role)."""
    if required == ANY_ROLE:
        return (role or DEFAULT_ROLE) in ROLE_PERMISSIONS
    held = role_permissions(role)
    if isinstance(required, str):
        return required in held
    return any(p in held for p in required)  # any-of


# ---------------------------------------------------------------------------
# Route -> permission(s)
# ---------------------------------------------------------------------------
# Value is a single Perm, a frozenset of Perms (any-of), or ANY_ROLE.
# Keys are (METHOD, exact route path template as FastAPI sees it).
_READ_LOOKUPS = ANY_ROLE  # tiny read-only lookups every form needs

ROUTE_PERMISSIONS: dict[tuple[str, str], object] = {}


def _add(method: str, path: str, perm) -> None:
    ROUTE_PERMISSIONS[(method.upper(), path)] = perm


def _reads(paths, perm):
    for p in paths:
        _add("GET", p, perm)


# --- The phone app (app/api/mobile.py) --------------------------------------
# Every role signs in on a phone and manages its own devices; what each role
# may then do is decided by the business routes the app calls.
# support: every signed-in person can write to the support desk (DA1–DA8)
for _m, _p in [("GET", "/support"), ("POST", "/support/messages"), ("POST", "/support/attachments"),
               ("POST", "/support/seen"), ("GET", "/api/mobile/v1/support"),
               ("POST", "/api/mobile/v1/support/messages"), ("POST", "/api/mobile/v1/support/attachments"),
               ("POST", "/api/mobile/v1/support/seen")]:
    _add(_m, _p, ANY_ROLE)
# the page's own script errors, for the daily review: every signed-in person's page reports them (DE3)
_add("POST", "/client-errors", ANY_ROLE)
# ...and the pages it opens, for the same review (DE7)
_add("POST", "/activity/view", ANY_ROLE)
_add("GET", "/admin/support-desk", Perm.PLATFORM_ADMIN)
_add("POST", "/admin/support-desk/key", Perm.PLATFORM_ADMIN)
_add("DELETE", "/admin/support-desk", Perm.PLATFORM_ADMIN)
_add("GET", "/api/mobile/v1/me", ANY_ROLE)
_add("PUT", "/api/mobile/v1/me/language", ANY_ROLE)
_add("DELETE", "/api/mobile/v1/session", ANY_ROLE)
_add("GET", "/api/mobile/v1/devices", ANY_ROLE)
_add("DELETE", "/api/mobile/v1/devices/{device_id}", ANY_ROLE)
_add("POST", "/api/mobile/v1/crashes", ANY_ROLE)                 # the app's own crash reports, no data from the books
_add("GET", "/api/mobile/v1/feed", ANY_ROLE)                     # what to notify; each part checks its own right
_add("GET", "/api/mobile/v1/books/currency", Perm.BOOKS_WRITE)    # a person's books' currency (scenario Z3)
_add("PUT", "/api/mobile/v1/books/currency", Perm.BOOKS_WRITE)

# --- Company settings & branding -------------------------------------------
_add("GET", "/admin/company-profile", Perm.SETTINGS_READ)
_add("GET", "/admin/company-profile/logo", ANY_ROLE)  # logo is shown in every header
_add("PUT", "/admin/company-profile", Perm.SETTINGS_WRITE)
_add("POST", "/admin/company-profile/logo", Perm.SETTINGS_WRITE)
_add("POST", "/admin/company-profile/signature", Perm.SETTINGS_WRITE)
for _p in ("/admin/reporting-locale", "/admin/display-calendar",
           "/admin/iran-shares-outstanding", "/admin/closed-period"):
    _add("GET", _p, Perm.SETTINGS_READ)
    _add("PUT", _p, Perm.SETTINGS_WRITE)
# Every page draws dates and month pickers in the company's calendar, so every
# role reads it — an accountant in an Iranian company saw Gregorian (§3.5).
_add("GET", "/admin/display-calendar", ANY_ROLE)
# Likewise the reporting locale: it picks the Iranian / UK statement templates
# and default accounts, and without it an accountant got the generic ones.
_add("GET", "/admin/reporting-locale", ANY_ROLE)
# Sending a test email exposes the mail host and can emit traffic: owner-only.
_add("POST", "/admin/test-email", Perm.SETTINGS_WRITE)
# AI provider wiring is PLATFORM-wide (one runtime, one key, every company):
# super-admin only, reads included. Decided 2026-09-24 after the QA run found
# a per-company save flipping the model for every tenant until restart.
for _m, _p in [
    # Tenant console: provisioning, suspension, password resets — super-admin only.
    ("GET", "/admin/companies"), ("POST", "/admin/companies"),
    ("GET", "/admin/companies/{company_id}/logo"), ("PATCH", "/admin/companies/{company_id}"),
    ("POST", "/admin/companies/{company_id}/reset-password"),
    ("GET", "/admin/companies/{company_id}/books"), ("POST", "/admin/companies/{company_id}/reset-books"),
    ("GET", "/admin/jobs/status"),
    ("GET", "/admin/ai-config"), ("PATCH", "/admin/ai-config"),
    ("GET", "/admin/anthropic-config"), ("PATCH", "/admin/anthropic-config"),
    ("GET", "/admin/chat-provider-shape"), ("PUT", "/admin/chat-provider-shape"),
]:
    _add(_m, _p, Perm.PLATFORM_ADMIN)
_add("POST", "/admin/reset-db", Perm.SETTINGS_WRITE)  # destructive, owner-only

# --- User management (Owner only) ------------------------------------------
_add("GET", "/admin/users", Perm.USERS_MANAGE)
_add("POST", "/admin/users", Perm.USERS_MANAGE)
_add("PATCH", "/admin/users/{user_id}", Perm.USERS_MANAGE)
_add("DELETE", "/admin/users/{user_id}", Perm.USERS_MANAGE)

# --- Books: chart of accounts (read-only lookups) --------------------------
_reads(["/accounts", "/accounts/by-code/{code}", "/accounts/{account_id}", "/accounts/tree",
        "/accounts/suggest-code/{parent_code}", "/accounts/opening-balances", "/accounts/posting-roles"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
# Chart management (roadmap §4.5): changing the chart is a books write.
for _m, _p in [("POST", "/accounts"), ("PATCH", "/accounts/{account_id}"), ("DELETE", "/accounts/{account_id}"),
               ("PUT", "/accounts/opening-balances"), ("PUT", "/accounts/posting-roles")]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# A company switched to its own account codes (docs/PLAN_OWN_CODES.md): a migration's step, the whole chart.
_reads(["/accounts/own-codes"], Perm.MIGRATION_WRITE)
_add("POST", "/accounts/own-codes", Perm.MIGRATION_WRITE)

# --- Books: transactions ----------------------------------------------------
_reads(["/transactions", "/transactions/{transaction_id}",
        "/transactions/fees/methods", "/transactions/fees"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
_add("POST", "/transactions/fees/calculate", frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
_reads(["/transactions/attachments/{attachment_id}/file"], Perm.BOOKS_READ)
for _m, _p in [
    ("POST", "/transactions"), ("PATCH", "/transactions/{transaction_id}"),
    ("DELETE", "/transactions/{transaction_id}"),
    ("POST", "/transactions/attachments"),
    ("DELETE", "/transactions/attachments/{attachment_id}"),
    ("POST", "/transactions/attachments/{attachment_id}/ocr"),
    ("PUT", "/transactions/fees"),
    ("POST", "/transactions/import"),
    ("POST", "/transactions/excel-import/preview"),
    ("POST", "/transactions/excel-import/confirm"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- AI chat sessions (ChatGPT-style sidebar) --------------------------------
for _m, _p in [
    ("POST", "/ai-accountant/sessions"),
    ("PATCH", "/ai-accountant/sessions/{session_id}"),
    ("DELETE", "/ai-accountant/sessions/{session_id}"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Notifications feed + personal reminders (any authenticated role) -------
for _m, _p in [
    ("GET", "/notifications/feed"),
    ("POST", "/notifications/feed/{notification_id}/read"),
    ("POST", "/notifications/feed/read-all"),
    ("GET", "/notifications/reminders"),
    ("POST", "/notifications/reminders"),
    ("PATCH", "/notifications/reminders/{reminder_id}"),
    ("DELETE", "/notifications/reminders/{reminder_id}"),
    # push to one's own devices (roadmap §4.10): every role has a bell
    ("GET", "/notifications/push/key"),
    ("GET", "/notifications/push/subscriptions"),
    ("POST", "/notifications/push/subscriptions"),
    ("DELETE", "/notifications/push/subscriptions"),
    ("POST", "/notifications/push/test"),
]:
    _add(_m, _p, ANY_ROLE)

# --- Petty cash (تنخواه): own float for everyone, management for finance ----
for _m, _p in [
    ("GET", "/petty-cash/accounts"),
    ("GET", "/petty-cash/accounts/{account_id}"),
    ("POST", "/petty-cash/accounts/{account_id}/expenses"),
]:
    _add(_m, _p, frozenset({Perm.PETTY_OWN, Perm.PETTY_MANAGE}))
for _m, _p in [
    ("POST", "/petty-cash/accounts"),
    ("POST", "/petty-cash/accounts/{account_id}/deposit"),
    ("POST", "/petty-cash/accounts/{account_id}/adjust"),
    ("POST", "/petty-cash/expenses/{txn_id}/approve"),
    ("POST", "/petty-cash/expenses/{txn_id}/reject"),
]:
    _add(_m, _p, Perm.PETTY_MANAGE)

# --- Recurring materializer --------------------------------------------------
_add("POST", "/recurring/run-due", Perm.BOOKS_WRITE)

# --- Books: migration from another accounting system (Owner/Accountant only) -
for _m, _p in [
    ("POST", "/migration/import/preview"),
    ("POST", "/migration/import/confirm"),
    ("GET", "/migration/batches"),
    ("GET", "/migration/pending"),
    ("POST", "/migration/pending/{pending_id}/resolve"),
    ("POST", "/migration/pending/{pending_id}/dismiss"),
    ("POST", "/migration/journals/preview"),
    ("POST", "/migration/journals/review"),
    ("POST", "/migration/journals/apply"),
    ("GET", "/migration/journals/repairs"),
    ("POST", "/migration/journals/repairs"),
]:
    _add(_m, _p, Perm.MIGRATION_WRITE)

# --- Books: invoices --------------------------------------------------------
_reads(["/invoices", "/invoices/{invoice_id}/payments",
        "/invoices/{invoice_id}/credit-notes", "/invoices/{invoice_id}/stock-returns",
        "/invoices/{invoice_id}/payments/{payment_id}/receipt",
        "/invoices/{invoice_id}/timeline", "/invoices/{invoice_id}/pdf"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
for _m, _p in [
    ("POST", "/invoices/ocr-import"), ("POST", "/invoices/preview-pdf"),
    ("POST", "/invoices"), ("PATCH", "/invoices/{invoice_id}"),
    ("DELETE", "/invoices/{invoice_id}"),
    ("POST", "/invoices/{invoice_id}/payments"),
    ("POST", "/invoices/{invoice_id}/credit-notes"),
    ("POST", "/invoices/{invoice_id}/refund-credit"),
    ("POST", "/invoices/{invoice_id}/apply-credit"),
    ("POST", "/invoices/{invoice_id}/void"),
    ("POST", "/invoices/{invoice_id}/payments/{payment_id}/reverse"),
    ("POST", "/invoices/{invoice_id}/mark-paid"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)
# Invoice e-mail: sending one invoice is a books action; turning automatic
# customer reminders on (mail goes out with nobody clicking) is owner-level.
_reads(["/invoices/{invoice_id}/emails", "/invoices/reminder-settings"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
_add("POST", "/invoices/{invoice_id}/send", Perm.BOOKS_WRITE)
# Statements of account by e-mail (roadmap §4.9): like sending an invoice.
_add("POST", "/entities/{entity_id}/statement/email", Perm.BOOKS_WRITE)
_add("GET", "/entities/{entity_id}/emails", frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
_add("PUT", "/invoices/reminder-settings", Perm.SETTINGS_WRITE)
# سامانه مؤدیان export: books people prepare and track it; the memory id and
# defaults are company settings.
_reads(["/moadian/settings", "/moadian/invoices", "/moadian/invoices/{invoice_id}/preview"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
_add("POST", "/moadian/export", Perm.BOOKS_WRITE)
# Seasonal filings (TTMS report, VAT return): read-only figures for whoever
# prepares or reviews the books.
_reads(["/tax/ir/seasons", "/tax/ir/quarterly", "/tax/ir/quarterly/export", "/tax/ir/vat-return"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
# UK Making Tax Digital: same readers; the MTD settings are company settings.
_reads(["/tax/uk/settings", "/tax/uk/vat/periods", "/tax/uk/vat/return", "/tax/uk/vat/return/export",
        "/tax/uk/itsa/quarters", "/tax/uk/itsa/update", "/tax/uk/itsa/update/export", "/tax/uk/itsa/categories"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
_add("PUT", "/tax/uk/settings", Perm.SETTINGS_WRITE)
_add("PATCH", "/moadian/invoices/{invoice_id}", Perm.BOOKS_WRITE)
_add("PUT", "/moadian/settings", Perm.SETTINGS_WRITE)
# Recurring invoices: raising invoices on a schedule is a books action.
_reads(["/recurring-invoices", "/recurring-invoices/{template_id}", "/recurring-invoices/{template_id}/invoices"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
for _m, _p in [("POST", "/recurring-invoices"), ("PATCH", "/recurring-invoices/{template_id}"),
               ("DELETE", "/recurring-invoices/{template_id}")]:
    _add(_m, _p, Perm.BOOKS_WRITE)
# Quotes (پیش‌فاکتور): same people as invoices; a quote never posts, but
# converting one issues an invoice, so writes need BOOKS_WRITE.
_reads(["/quotes", "/quotes/next-number", "/quotes/{quote_id}", "/quotes/{quote_id}/pdf"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
for _m, _p in [
    ("POST", "/quotes"), ("PATCH", "/quotes/{quote_id}"), ("DELETE", "/quotes/{quote_id}"),
    ("POST", "/quotes/{quote_id}/convert"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Books: entities --------------------------------------------------------
_reads(["/entities", "/entities/{entity_id}", "/entities/{entity_id}/statement.pdf", "/entities/account-candidates"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
for _m, _p in [
    ("POST", "/entities/resolve"), ("POST", "/entities"), ("POST", "/entities/from-accounts"),
    ("PATCH", "/entities/{entity_id}"), ("DELETE", "/entities/{entity_id}"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Books: shareholder equity ----------------------------------------------
# Equity actions (contributions, capital increases, dividends, current accounts)
# are Owner / CFO / Accountant only — BOOKS_WRITE excludes Manager/Employee/Viewer.
_reads(["/equity/cap-table"], Perm.BOOKS_READ)
for _m, _p in [
    ("POST", "/equity/shareholdings"),
    ("PATCH", "/equity/shareholdings/{shareholding_id}"),
    ("DELETE", "/equity/shareholdings/{shareholding_id}"),
    ("POST", "/equity/contribution"),
    ("POST", "/equity/capital-increase"),
    ("POST", "/equity/dividend/declare"),
    ("POST", "/equity/dividend/pay"),
    ("POST", "/equity/current-account"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Books: recurring rules -------------------------------------------------
_reads(["/recurring", "/recurring/detected"], Perm.BOOKS_READ)
for _m, _p in [("POST", "/recurring"), ("POST", "/recurring/from-text"),
               ("PATCH", "/recurring/{rule_id}"), ("DELETE", "/recurring/{rule_id}")]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Books: adjustments (accrual / prepayment / depreciation) --------------
_reads(["/adjustments", "/adjustments/{adjustment_id}"], Perm.BOOKS_READ)
for _m, _p in [
    ("POST", "/adjustments/accrual"), ("POST", "/adjustments/prepayment"),
    ("POST", "/adjustments/depreciation"),
    ("POST", "/adjustments/{adjustment_id}/release"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Books: FX --------------------------------------------------------------
_reads(["/fx/metadata", "/fx/reporting-currency", "/fx/rates"], _READ_LOOKUPS)
_add("POST", "/fx/convert", _READ_LOOKUPS)
_add("PUT", "/fx/reporting-currency", Perm.SETTINGS_WRITE)
_add("POST", "/fx/relabel", Perm.SETTINGS_WRITE)      # entries saved in the wrong currency
for _m, _p in [("POST", "/fx/rates"), ("DELETE", "/fx/rates/{rate_id}"),
               ("POST", "/fx/revalue")]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Books: products / catalog (read-only analytics) -----------------------
_reads(["/products/catalog", "/products/detail/{product_name}",
        "/products/entity-matrix", "/products/profitability"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))

# --- Books: purchase orders -------------------------------------------------
_reads(["/purchase-orders", "/purchase-orders/{po_id}", "/purchase-orders/{po_id}/pdf",
        "/purchase-orders/price-history"], Perm.BOOKS_READ)
for _m, _p in [
    ("POST", "/purchase-orders"), ("PATCH", "/purchase-orders/{po_id}"),
    ("DELETE", "/purchase-orders/{po_id}"),
    ("POST", "/purchase-orders/{po_id}/receipts"),
    ("POST", "/purchase-orders/{po_id}/match"),
    ("POST", "/purchase-orders/{po_id}/bill"),   # posts the payable: books write, like a bill
]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Books: AI accountant ---------------------------------------------------
_reads(["/ai-accountant/sessions", "/ai-accountant/sessions/{session_id}/messages",
        "/ai-accountant/proposals/{token}", "/ai-accountant/review-prefs"], Perm.BOOKS_READ)
_add("PUT", "/ai-accountant/review-prefs", Perm.BOOKS_READ)         # a reader's own switches (AL14)
for _m, _p in [
    ("POST", "/ai-accountant/chat"), ("POST", "/ai-accountant/execute"),
    ("POST", "/ai-accountant/undo"), ("POST", "/ai-accountant/reverse"),
    ("POST", "/ai-accountant/briefing"), ("POST", "/ai-accountant/reviews"),
    ("POST", "/ai-accountant/proposals/{token}/cancel"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)
# The phone's chat (app/api/mobile_chat.py): the same rights as the web chat.
_reads(["/api/mobile/v1/threads", "/api/mobile/v1/threads/{thread_id}/messages", "/api/mobile/v1/summary"], Perm.BOOKS_READ)
_reads(["/api/mobile/v1/documents/invoices/{invoice_id}"], frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
_reads(["/api/mobile/v1/documents/payslips/{run_id}/{entity_id}"], Perm.PAYROLL_READ)
# the journal's Excel and a close pack, as the manager reports' own downloads (get_file, scenario CU8)
_reads(["/api/mobile/v1/documents/journal", "/api/mobile/v1/documents/close-pack"], Perm.REPORTS_READ)
for _m, _p in [
    ("POST", "/api/mobile/v1/chat"), ("POST", "/api/mobile/v1/chat/stream"),
    ("POST", "/api/mobile/v1/proposals/{token}/confirm"),
    ("POST", "/api/mobile/v1/proposals/{token}/cancel"), ("POST", "/api/mobile/v1/postings/{audit_log_id}/undo"),
    ("POST", "/api/mobile/v1/proposals/{token}/edit"),
    ("POST", "/api/mobile/v1/statements/{statement_id}/next"),
    ("POST", "/api/mobile/v1/bank-sms"),
    ("POST", "/api/mobile/v1/uploads"), ("POST", "/api/mobile/v1/transcribe"), ("POST", "/api/mobile/v1/briefing"),
    ("POST", "/api/mobile/v1/uploads/begin"), ("PUT", "/api/mobile/v1/uploads/{upload_id}"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)
# What the assistant learned from corrections (roadmap §5.4).
_reads(["/ai-accountant/preferences"], Perm.BOOKS_READ)
_reads(["/ai-accountant/statements/{statement_id}/card"], Perm.BANK_READ)   # a statement read in the background (AJ6)
_add("POST", "/ai-accountant/statements/{statement_id}/next", Perm.BOOKS_WRITE)   # step by step on the web (AJ13)
_add("POST", "/ai-accountant/transcribe", Perm.BOOKS_WRITE)      # voice notes (roadmap §5.7)
# Messenger bots (roadmap §5.7): a chat linked to a login can use the assistant.
_reads(["/ai-accountant/messenger"], Perm.BOOKS_READ)
_add("POST", "/ai-accountant/messenger/link", Perm.BOOKS_WRITE)
_add("DELETE", "/ai-accountant/messenger/links/{link_id}", Perm.BOOKS_WRITE)
_add("GET", "/admin/messenger-bots", Perm.PLATFORM_ADMIN)
_add("PUT", "/admin/messenger-bots/{platform}", Perm.PLATFORM_ADMIN)
_add("DELETE", "/admin/messenger-bots/{platform}", Perm.PLATFORM_ADMIN)
_add("POST", "/admin/messenger-bots/{platform}/relay", Perm.PLATFORM_ADMIN)   # relay mode (DEPLOY.md §14)
_add("POST", "/ai-accountant/preferences", Perm.BOOKS_WRITE)
_add("DELETE", "/ai-accountant/preferences/{pref_id}", Perm.BOOKS_WRITE)
# Guardrails (roadmap §5.6): the owner sets the two-person threshold; the
# people who can approve (owner, CFO, manager) execute or reject what waits.
_add("GET", "/ai-accountant/guardrails", Perm.SETTINGS_READ)
_add("PUT", "/ai-accountant/guardrails", Perm.SETTINGS_WRITE)
_add("GET", "/ai-accountant/approvals", Perm.APPROVALS_WRITE)
_add("GET", "/ai-accountant/review-samples", Perm.AI_REVIEW)
_add("PATCH", "/ai-accountant/review-samples/{sample_id}", Perm.AI_REVIEW)
_add("DELETE", "/ai-accountant/review-samples/{sample_id}", Perm.AI_REVIEW)
_add("GET", "/ai-accountant/review-samples/{sample_id}/scenario", Perm.AI_REVIEW)
_add("PUT", "/ai-accountant/review-settings", Perm.AI_REVIEW)
_add("GET", "/admin/companies/ai-review", Perm.PLATFORM_ADMIN)   # counts only, never text
_add("POST", "/ai-accountant/approvals/{token}/approve", Perm.APPROVALS_WRITE)
_add("POST", "/ai-accountant/approvals/{token}/reject", Perm.APPROVALS_WRITE)
# …and from the phone, as cards in the chat.
_add("GET", "/api/mobile/v1/approvals", Perm.APPROVALS_WRITE)
_add("POST", "/api/mobile/v1/approvals/{token}/approve", Perm.APPROVALS_WRITE)
_add("POST", "/api/mobile/v1/approvals/{token}/reject", Perm.APPROVALS_WRITE)

# --- Books: bank statements & reconcile (brain) ----------------------------
# Reads expose bank account numbers -> BANK_READ.
_reads(["/brain/bank-statements", "/brain/bank-statements/{statement_id}", "/brain/bank-accounts",
        "/brain/ocr-health", "/brain/bank-statements/{statement_id}/reading"], Perm.BANK_READ)
for _m, _p in [
    ("POST", "/brain/bank-statements/upload"),
    ("POST", "/brain/bank-statements/{statement_id}/reconcile"),
    ("POST", "/brain/bank-statements/{statement_id}/review"),
    ("POST", "/brain/bank-statements/{statement_id}/approve"),
    ("PUT", "/brain/bank-statements/{statement_id}/bank-account"),
    # bank SMS pasted into the SMS-feed statements (roadmap §4.1)
    ("POST", "/bank-sms"), ("POST", "/bank-sms/preview"),
    # the statements mailbox: checking now imports like an upload
    ("POST", "/bank-mailbox/check"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)
# The statements mailbox: the settings (password never returned) and what was read.
_reads(["/bank-mailbox", "/bank-mailbox/messages"], Perm.BANK_READ)
_add("PUT", "/bank-mailbox", Perm.BANK_MAIL)
_add("POST", "/bank-mailbox/test", Perm.BANK_MAIL)
# Audit views (who did what) — books-level read.
_reads(["/brain/audit/report", "/brain/audit/logs", "/brain/audit/integrity-history",
        "/brain/audit/versions/{transaction_id}"], Perm.BOOKS_READ)
_add("GET", "/brain/settings/{key}", Perm.SETTINGS_READ)
_add("POST", "/brain/settings", Perm.SETTINGS_WRITE)
_add("POST", "/brain/cfo/seed-sample-data", Perm.SETTINGS_WRITE)

# --- CFO / CEO mode ---------------------------------------------------------
_add("GET", "/brain/cfo/report", Perm.CFO_READ)
_add("GET", "/brain/ceo/report", Perm.CFO_READ)
_add("POST", "/brain/cfo/ask", Perm.CFO_READ)

# --- Payroll / salaries -----------------------------------------------------
_reads(["/payroll/profiles", "/payroll/runs", "/payroll/runs/{run_id}",
        "/payroll/year-summary", "/payroll/hours-summary",
        # Statutory rule sets are readable by anyone who runs payroll; the
        # monthly insurance and salary-tax lists are derived from a run.
        "/payroll/rules", "/payroll/rules/active",
        "/payroll/runs/{run_id}/insurance-list.csv", "/payroll/runs/{run_id}/tax-list.csv"],
       Perm.PAYROLL_READ)
# Statutory parameters are platform-wide (one decree, every tenant): super-admin only.
_add("POST", "/payroll/rules", Perm.PLATFORM_ADMIN)
_add("PUT", "/payroll/rules/{rule_set_id}", Perm.PLATFORM_ADMIN)
# Payslips by e-mail: each employee gets only their own; sending is payroll work.
_add("POST", "/payroll/runs/{run_id}/payslips/email", Perm.PAYROLL_WRITE)
_add("GET", "/payroll/runs/{run_id}/emails", Perm.PAYROLL_READ)
# Payslip: books payroll people OR the employee's own (object-checked downstream).
_reads(["/payroll/runs/{run_id}/payslip/{entity_id}",
        "/payroll/runs/{run_id}/payslip/{entity_id}/pdf",
        "/payroll/my-payslips"],
       frozenset({Perm.PAYROLL_READ, Perm.PAYROLL_OWN}))
for _m, _p in [
    ("POST", "/payroll/profiles"), ("POST", "/payroll/runs"), ("POST", "/payroll/runs/year-end"),
    ("POST", "/payroll/runs/{run_id}/post"), ("POST", "/payroll/runs/{run_id}/pay"),
    ("POST", "/payroll/runs/{run_id}/void"),
    ("POST", "/payroll/prorate-raise"),
]:
    _add(_m, _p, Perm.PAYROLL_WRITE)
# Self-service timesheet summary (own hours; payroll people may pass entity_id).
_add("GET", "/time/my-summary", frozenset({Perm.TIME_OWN, Perm.PAYROLL_READ}))
# Parked integration pushes: books people review/resolve them.
_add("GET", "/time/pending", Perm.BOOKS_READ)
_add("POST", "/time/pending/{pending_id}/resolve", Perm.BOOKS_WRITE)
_add("POST", "/time/pending/{pending_id}/reject", Perm.BOOKS_WRITE)
# Company API keys — Owner only (same gate as user management).
_add("GET", "/admin/api-keys", Perm.USERS_MANAGE)
_add("GET", "/admin/api-keys/scopes", Perm.USERS_MANAGE)
_add("POST", "/admin/users/{user_id}/reset-2fa", Perm.USERS_MANAGE)
# AI usage (roadmap §2.5): owner and CFO see it, the owner sets the per-user
# budget; platform limits and company budgets are the super-admin's.
_add("GET", "/admin/ai-usage", frozenset({Perm.SETTINGS_READ, Perm.CFO_READ}))
_add("PUT", "/admin/ai-usage/user-budget", Perm.SETTINGS_WRITE)
_add("GET", "/admin/ai-limits", Perm.PLATFORM_ADMIN)
_add("PUT", "/admin/ai-limits", Perm.PLATFORM_ADMIN)
# Daily exchange-rate feeds (roadmap §4.6): the shared rates every company sees.
_add("GET", "/admin/rate-feeds", Perm.PLATFORM_ADMIN)
_add("PUT", "/admin/rate-feeds", Perm.PLATFORM_ADMIN)
_add("POST", "/admin/rate-feeds/run", Perm.PLATFORM_ADMIN)
_add("POST", "/admin/rate-feeds/test", Perm.PLATFORM_ADMIN)
_add("GET", "/admin/companies/ai-usage", Perm.PLATFORM_ADMIN)
_add("PUT", "/admin/companies/{company_id}/ai-budget", Perm.PLATFORM_ADMIN)
_add("POST", "/admin/api-keys", Perm.USERS_MANAGE)
_add("DELETE", "/admin/api-keys/{key_id}", Perm.USERS_MANAGE)

# --- Reports (dashboard, ledger, manager) ----------------------------------
_reads([
    "/reports/ledger-summary", "/reports/accounts/{account_code}/detail",
    "/reports/entities/{entity_id}/transactions", "/reports/owner-dashboard",
    "/reports/tax-summary", "/reports/tax-rates", "/reports/tax-rates/effective",
    "/reports/missing-references", "/reports/transactions/search",
    "/insights", "/reports/cash-forecast",
], Perm.REPORTS_READ)
_add("POST", "/reports/cash-forecast/scenario", Perm.REPORTS_READ)   # a what-if read: changes nothing
_add("POST", "/reports/tax-rates", Perm.BOOKS_WRITE)
# Budgets — reporting/planning reads + books writes.
_reads(["/budgets", "/budgets/actual-vs-budget"], Perm.REPORTS_READ)

# --- Personal finance: net worth + the holdings behind it ------------------
# Reads expose asset balances -> the same bar as the dashboard.
_reads(["/personal/net-worth", "/personal/holdings", "/personal/goals", "/personal/report-card",
        "/personal/currencies"], Perm.REPORTS_READ)          # each currency on its own (docs/PLAN_CURRENCIES.md)

# --- Installments + cheques -------------------------------------------------
# Same bar as reading transactions: a Viewer who can already see every entry
# and the trial balance can infer the schedule anyway.
_reads(["/commitments", "/commitments/summary", "/commitments/plans/{plan_id}",
        "/commitments/{commitment_id}/history", "/commitments/print-layout"],
       frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
for _m, _p in [("POST", "/commitments/installments"), ("POST", "/commitments/cheques"),
               ("POST", "/commitments/{commitment_id}/settle"),
               ("POST", "/commitments/{commitment_id}/bounce"),
               ("POST", "/commitments/{commitment_id}/deposit"),
               ("POST", "/commitments/{commitment_id}/return"),
               ("POST", "/commitments/{commitment_id}/endorse"),
               ("POST", "/commitments/{commitment_id}/sayad"),
               ("POST", "/commitments/{commitment_id}/print"),
               ("PUT", "/commitments/print-layout"), ("POST", "/commitments/print-layout/reset"),
               ("POST", "/commitments/print-test"),
               ("DELETE", "/commitments/{commitment_id}")]:
    _add(_m, _p, Perm.BOOKS_WRITE)
# --- Fixed-asset register ---------------------------------------------------
# Reads at the same bar as the books; every write posts (or could post) journals.
_reads(["/fixed-assets", "/fixed-assets/categories", "/fixed-assets/depreciation-run",
        "/fixed-assets/{asset_id}"], frozenset({Perm.BOOKS_READ, Perm.REPORTS_READ}))
for _m, _p in [("POST", "/fixed-assets"), ("PATCH", "/fixed-assets/{asset_id}"),
               ("DELETE", "/fixed-assets/{asset_id}"), ("POST", "/fixed-assets/depreciation-run"),
               ("POST", "/fixed-assets/{asset_id}/dispose"), ("POST", "/fixed-assets/{asset_id}/dispose/preview")]:
    _add(_m, _p, Perm.BOOKS_WRITE)
_add("POST", "/personal/holdings", Perm.BOOKS_WRITE)
_add("DELETE", "/personal/holdings/{holding_id}", Perm.BOOKS_WRITE)
_add("POST", "/personal/goals", Perm.BOOKS_WRITE)                              # savings goals (§4.12)
_add("PATCH", "/personal/goals/{goal_id}", Perm.BOOKS_WRITE)
_add("DELETE", "/personal/goals/{goal_id}", Perm.BOOKS_WRITE)
# A shared household (§4.12) — personal books only, enforced in the service.
_reads(["/personal/household"], Perm.BOOKS_READ)
# a person's own books choose their currency (scenario Z3); the service refuses a company's
_reads(["/personal/currency"], Perm.BOOKS_READ)
_add("PUT", "/personal/currency", Perm.BOOKS_WRITE)
_add("POST", "/personal/household/invites", Perm.BOOKS_WRITE)
_add("DELETE", "/personal/household/invites/{invite_id}", Perm.BOOKS_WRITE)
_add("DELETE", "/personal/household/members/{user_id}", Perm.BOOKS_WRITE)
_add("POST", "/budgets", Perm.BOOKS_WRITE)
_add("PATCH", "/budgets/{budget_id}", Perm.BOOKS_WRITE)
_add("POST", "/budgets/roll-forward", Perm.BOOKS_WRITE)
_add("DELETE", "/budgets/{budget_id}", Perm.BOOKS_WRITE)
# Exports of the books/reports.
_reads(["/exports/transactions.csv", "/exports/transactions.xlsx"], Perm.REPORTS_READ)
_add("POST", "/exports/monthly-snapshot", Perm.BOOKS_WRITE)
_add("GET", "/exports/monthly-snapshot/{name}", Perm.BOOKS_WRITE)

# Manager-reports: financial statements + books + operational + inventory + sales.
_MR_READ = [
    "/manager-reports/financial/balance-sheet", "/manager-reports/financial/income-statement",
    "/manager-reports/financial/cash-flow", "/manager-reports/financial/cash-flow-periods",
    "/manager-reports/financial/balance-sheet-periods",
    "/manager-reports/financial/iran/income-statement", "/manager-reports/financial/iran/balance-sheet", "/manager-reports/financial/{statement}/balance-sheet/lines/{key}",
    "/manager-reports/financial/iran/changes-in-equity", "/manager-reports/financial/iran/comprehensive-income",
    "/manager-reports/financial/iran/cash-flow",
    "/manager-reports/financial/uk/balance-sheet", "/manager-reports/financial/uk/profit-and-loss",
    "/manager-reports/financial/uk/comprehensive-income", "/manager-reports/financial/uk/changes-in-equity",
    "/manager-reports/financial/uk/cash-flow",
    "/manager-reports/financial/export",          # the same statements as a PDF / workbook (§4.9)
    "/manager-reports/close-pack", "/manager-reports/close-pack/checklist",   # the monthly close pack (§4.9)
    "/manager-reports/accounts/list",
    "/manager-reports/books/general-journal", "/manager-reports/books/general-ledger",
    "/manager-reports/books/general-journal/export",   # the journal as the tax office's Excel sheet (BL)
    "/manager-reports/books/account-ledger/{account_code}", "/manager-reports/books/trial-balance",
    "/manager-reports/books/trial-balance-by-currency",
    "/manager-reports/operational/debtor-creditor", "/manager-reports/operational/accounts-payable",
    "/manager-reports/operational/accounts-receivable", "/manager-reports/operational/person-running-balance",
    "/manager-reports/operational/cash-bank-statement",
    "/manager-reports/inventory/items", "/manager-reports/inventory/movements",
    "/manager-reports/inventory/balance", "/manager-reports/inventory/settings",
    "/manager-reports/inventory/valuation", "/manager-reports/inventory/low-stock",
    "/manager-reports/inventory/items/by-barcode/{barcode}", "/manager-reports/inventory/items/{item_id}/bom",
    "/manager-reports/inventory/ledger", "/manager-reports/inventory/count-sheet",
    "/manager-reports/sales/trend", "/manager-reports/sales/by-product", "/manager-reports/sales/by-invoice",
    "/manager-reports/purchases/by-product", "/manager-reports/purchases/by-invoice",
    "/manager-reports/journal/entries",
    "/manager-reports/entities/search", "/manager-reports/products/names",
]
_reads(_MR_READ, Perm.REPORTS_READ)
for _m, _p in [
    ("POST", "/manager-reports/inventory/items"),
    ("POST", "/manager-reports/inventory/movements"),
    ("PATCH", "/manager-reports/inventory/items/{item_id}/price"),
    ("PATCH", "/manager-reports/inventory/items/{item_id}"),
    ("PUT", "/manager-reports/inventory/settings"),
    ("PUT", "/manager-reports/inventory/items/{item_id}/bom"),
    ("POST", "/manager-reports/inventory/production"),
    ("PUT", "/manager-reports/inventory/ledger"),
    ("POST", "/manager-reports/inventory/ledger/sync"),
    ("POST", "/manager-reports/inventory/counts"),
    ("POST", "/manager-reports/journal/register"),
    ("PATCH", "/manager-reports/journal/{transaction_id}"),
    ("POST", "/manager-reports/journal/{transaction_id}/reverse"),
]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Approvals + expenses ---------------------------------------------------
# The approval inbox / expense list: approvers, books people, or the owner-employee.
_reads(["/expenses", "/expenses/{claim_id}"],
       frozenset({Perm.EXPENSES_OWN, Perm.APPROVALS_WRITE, Perm.BOOKS_READ}))
_add("GET", "/expenses/settings", frozenset({Perm.BOOKS_READ, Perm.APPROVALS_WRITE}))
_add("GET", "/expenses/pickers", frozenset({Perm.EXPENSES_OWN, Perm.APPROVALS_WRITE, Perm.BOOKS_READ}))
_add("POST", "/expenses/settings", Perm.SETTINGS_WRITE)
_add("POST", "/expenses/mileage", Perm.EXPENSES_OWN)
_add("POST", "/expenses/{claim_id}/approve", Perm.APPROVALS_WRITE)
_add("POST", "/expenses/{claim_id}/reject", Perm.APPROVALS_WRITE)
_add("POST", "/expenses/{claim_id}/reimburse", Perm.BOOKS_WRITE)

# --- Time tracking / time-billing ------------------------------------------
# Reads: the employee (own) or books people (all, to bill).
_reads(["/time/projects", "/time/rates", "/time/entries", "/time/unbilled"],
       frozenset({Perm.TIME_OWN, Perm.BOOKS_READ}))
_add("GET", "/time/invoice/{invoice_id}/pdf", frozenset({Perm.TIME_OWN, Perm.BOOKS_READ}))
_add("GET", "/time/pickers", frozenset({Perm.TIME_OWN, Perm.BOOKS_READ}))       # workers + clients for the form
# Logging own time.
for _m, _p in [("POST", "/time/entries"), ("PATCH", "/time/entries/{entry_id}"),
               ("DELETE", "/time/entries/{entry_id}")]:
    _add(_m, _p, frozenset({Perm.TIME_OWN, Perm.BOOKS_WRITE}))
# Budgets are what the business expects to earn: books people only.
_add("GET", "/time/project-budgets", Perm.BOOKS_READ)
# Billing/setup is a books activity.
for _m, _p in [("POST", "/time/projects"), ("PATCH", "/time/projects/{project_id}"), ("POST", "/time/rates"),
               ("POST", "/time/entries/{entry_id}/write-off"),
               ("POST", "/time/invoice-preview"), ("POST", "/time/invoice")]:
    _add(_m, _p, Perm.BOOKS_WRITE)

# --- Notifications trigger + low-cash digest (Owner + CFO) ------------------
_add("POST", "/notifications/check", Perm.REPORTS_READ)
_add("GET", "/notifications/digest-settings", frozenset({Perm.SETTINGS_READ, Perm.CFO_READ}))
_add("PUT", "/notifications/digest-settings", Perm.SETTINGS_WRITE)
_add("POST", "/notifications/daily-digest", Perm.CFO_READ)


# ---------------------------------------------------------------------------
# Resolve a concrete request path (e.g. /transactions/abc-123) back to its
# templated table key (/transactions/{transaction_id}).
# ---------------------------------------------------------------------------
# `scope["route"]` is not populated by Starlette and this FastAPI version wraps
# include_router so leaf routes can't be introspected at startup — so we match
# the concrete path against our own templates, most-specific first.
import re as _re

_COMPILED: list[tuple] = []


def _compile_templates() -> None:
    _COMPILED.clear()
    seen = set()
    for (method, template) in ROUTE_PERMISSIONS:
        if (method, template) in seen:
            continue
        seen.add((method, template))
        segs = [s for s in template.split("/") if s]
        n_params = sum(1 for s in segs if s.startswith("{"))
        n_static = len(segs) - n_params
        regex = _re.compile("^" + _re.sub(r"\{[^}]+\}", r"[^/]+", template) + "$")
        # Sort key: most static segments, then fewest params, then longest.
        _COMPILED.append(((n_static, -n_params, len(template)), method, template, regex))
    _COMPILED.sort(key=lambda t: t[0], reverse=True)


def resolve_template(method: str, path: str) -> str | None:
    """Map a concrete path to the matching table template, or None."""
    method = method.upper()
    if (method, path) in ROUTE_PERMISSIONS:  # exact/static hit
        return path
    for _key, m, template, regex in _COMPILED:
        if m == method and regex.match(path):
            return template
    return None


# ---------------------------------------------------------------------------
# The guard
# ---------------------------------------------------------------------------
def user_can_access(user: SessionUser, method: str, path: str) -> bool:
    """Pure check (no request) — used by the guard and by tests. `path` may be a
    concrete path or an exact template key."""
    if getattr(user, "is_superadmin", False):
        return True
    role = getattr(user, "role", None) or DEFAULT_ROLE
    template = resolve_template(method, path)
    required = ROUTE_PERMISSIONS.get((method.upper(), template)) if template else None
    if required is None:
        return role == Role.OWNER  # default-deny: only the Owner
    return role_can(role, required)


# ---------------------------------------------------------------------------
# Object-level ownership
# ---------------------------------------------------------------------------
def own_scope(user, full_perm) -> tuple[bool, str | None]:
    """Decide whether a caller is restricted to their OWN records for a domain.

    Returns ``(restricted, own_entity_id)``:
      * ``restricted=False`` — the caller holds the domain's full read
        permission (or is superadmin): they see everything in the company.
      * ``restricted=True`` — a self-service caller (e.g. an Employee with only
        the ``*_OWN`` permission): they may see only rows whose owner entity ==
        ``own_entity_id`` (their linked ``User.entity_id``; ``None`` if unlinked,
        which then matches nothing).
    """
    if user is None or getattr(user, "is_superadmin", False):
        return (False, None)
    role = getattr(user, "role", None) or DEFAULT_ROLE
    if role_can(role, full_perm):
        return (False, None)
    return (True, getattr(user, "entity_id", None))


def enforce_route_permission(request: Request, user: SessionUser = Depends(get_current_user)) -> SessionUser:
    """Router-level dependency: default-deny RBAC for the matched route."""
    if not user_can_access(user, request.method, request.url.path):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have permission to perform this action",
        )
    return user


_compile_templates()
