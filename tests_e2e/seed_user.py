"""Create the users the browser suite logs in as — for a THROWAWAY database
only (CI's postgres service, a scratch DB). Reads E2E_USERNAME / E2E_PASSWORD
from the environment; refuses to run with APP_ENV=prod.

* the owner every page smoke test uses;
* an accountant for the two-factor flow (E2E_TFA_USERNAME, same password),
  so turning 2FA on and off never touches the owner, and seeding it here
  costs none of the owner's API rate-limit budget;
* one accountant per feature flow (FLOW_USERS, same password): forecast,
  fixed assets and inventory each make many requests, and sharing a user
  ran into the per-user limit of 120 requests a minute;
* one user per other company role (ROLE_USERS)."""
from __future__ import annotations

import os
import sys

FLOW_USERS = ("e2e_forecast", "e2e_assets", "e2e_stock", "e2e_chart", "e2e_reports", "e2e_persian", "e2e_mobile_en", "e2e_mobile_fa",
              "e2e_tables", "e2e_a11y", "e2e_keyboard", "e2e_jalali",
              "e2e_letters", "e2e_arabic", "e2e_chat", "e2e_messages",
              "e2e_persian_2", "e2e_arabic_2", "e2e_files", "e2e_jdate", "e2e_valid", "e2e_petty",
              "e2e_units", "e2e_units_2", "e2e_screen", "e2e_locale", "e2e_chat_csv", "e2e_banks", "e2e_touch", "e2e_ux", "e2e_invform", "e2e_tablet", "e2e_bankcode", "e2e_rows", "e2e_credits", "e2e_dash_tabs", "e2e_taps", "e2e_payroll", "e2e_chat_history", "e2e_fadigits", "e2e_migchoice", "e2e_roles", "e2e_handbook", "e2e_parties", "e2e_voice", "e2e_returns", "e2e_choices", "e2e_replies", "e2e_cards", "e2e_stmtrules", "e2e_people", "e2e_journals", "e2e_wipe", "e2e_pdfstmt", "e2e_reviews", "e2e_stepbystep", "e2e_owncodes", "e2e_finances", "e2e_fajoins", "e2e_jxlsx", "e2e_opening", "e2e_bscounts")
FLOW_USERS += ("e2e_support",)   # the support drawer in every language (#57)
FLOW_USERS += ("e2e_formalign",)  # reminder form / support drawer control alignment (#58)
# one user per remaining company role, for checks that differ by role (what a
# page load fetches, which pages a role lands on)
ROLE_USERS = {"e2e_cfo": "cfo", "e2e_manager": "manager", "e2e_employee": "employee", "e2e_viewer": "viewer"}


def main() -> int:
    from sqlalchemy import select

    from app.core.auth import hash_password
    from app.core.config import settings
    from app.core.release_notes import CURRENT_RELEASE
    from app.db.seed import DEFAULT_COMPANY_ID
    from app.db.session import SessionLocal
    from app.db.tenant import tenant_bypass
    from app.models.user import User

    if settings.app_env == "prod":
        print("refusing to seed an e2e user in production", file=sys.stderr)
        return 2
    import uuid

    password = os.environ["E2E_PASSWORD"]
    wanted = [
        (os.environ.get("E2E_USERNAME", "e2e_owner"), "owner"),
        (os.environ.get("E2E_TFA_USERNAME", "e2e_tfa"), "accountant"),
        *[(name, "accountant") for name in FLOW_USERS],
        *ROLE_USERS.items(),
    ]
    db = SessionLocal()
    try:
        with tenant_bypass():
            for username, role in wanted:
                user = db.execute(select(User).where(User.username == username)).scalars().first()
                ph, salt = hash_password(password)
                if user is None:
                    user = User(username=username, is_admin=(role == "owner"), role=role, is_active=True)
                    db.add(user)
                user.company_id = uuid.UUID(DEFAULT_COMPANY_ID)
                user.password_hash, user.password_salt = ph, salt
                user.last_seen_release = CURRENT_RELEASE   # no "what's new" tour over the pages
                # a rerun on the same scratch DB starts without 2FA
                user.totp_secret = user.totp_pending_secret = user.totp_recovery = None
                user.totp_enabled_at = None
                user.totp_last_step = None
                db.commit()
                print(f"e2e user {username} ({role}) ready")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
