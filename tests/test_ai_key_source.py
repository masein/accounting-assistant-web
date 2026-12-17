"""The AI provider's key: one platform row, no plain-text copies, and the owner told where a new key goes
(2026-12-17, scenarios DD1–DD3).

Metis rejected production's key from 2026-12-06 and the chat said "try again in a moment — the owner can check
Settings → AI providers" for eleven days. But production's key came from the server's .env, which wins over a key
saved in Settings, so a new key put there would have stopped working at the next deploy. Meanwhile the AI settings
saved in the database were never loaded (the fallback to the old per-company rows sorted by a column app_settings
doesn't have), and those rows still held a Metis key in plain text."""
from __future__ import annotations

import importlib.util
import json
import logging
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, text

from app.core import ai_runtime
from app.db.tenant import tenant_bypass
from app.models.app_setting import AppSetting
from app.services.ai_accountant.anthropic_client import AIAccountantError

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def runtime(db, monkeypatch):
    from app.db import session as db_session
    from tests.conftest import _TestSession
    monkeypatch.setattr(db_session, "SessionLocal", _TestSession)
    saved = {k: (dict(v) if isinstance(v, dict) else v) for k, v in ai_runtime._state.items()}
    saved_env, saved_names = dict(ai_runtime._ENV_KEYS), dict(ai_runtime._ENV_KEY_NAMES)
    yield db
    with ai_runtime._lock:
        ai_runtime._state.clear(); ai_runtime._state.update(saved)
        ai_runtime._ENV_KEYS.clear(); ai_runtime._ENV_KEYS.update(saved_env)
        ai_runtime._ENV_KEY_NAMES.clear(); ai_runtime._ENV_KEY_NAMES.update(saved_names)


def _env_key(provider: str, name: str, value: str = "env-key") -> None:
    ai_runtime._ENV_KEYS[provider] = value
    ai_runtime._ENV_KEY_NAMES[provider] = name
    ai_runtime._state[provider]["api_key"] = value


# ─── DD1: one platform row; the old per-company copies go with their keys ──────────────────────────────────────────

def test_old_per_company_rows_no_longer_break_the_load(runtime, caplog):
    """Only a per-company row (production, 2026-12): the load used to fail on AppSetting.updated_at and fall back
    to the environment without a word. It now reads only the platform row, and the old copy changes nothing."""
    with tenant_bypass():
        runtime.query(AppSetting).filter(AppSetting.key == ai_runtime._DB_KEY).delete()
        runtime.add(AppSetting(key=ai_runtime._DB_KEY, company_id=uuid.uuid4(), value=json.dumps(
            {"provider": "metis", "metis": {"model": "legacy-model", "api_key": "tpsg-legacy-plain"}})))
        runtime.commit()
    ai_runtime._state["metis"]["model"] = "env-model"
    with caplog.at_level(logging.DEBUG, logger=ai_runtime._logger.name):
        ai_runtime.load_ai_config_from_db()
    assert not [r for r in caplog.records if "Could not load AI config" in r.getMessage()]
    assert ai_runtime._state["metis"]["model"] == "env-model"
    assert ai_runtime._state["metis"]["api_key"] != "tpsg-legacy-plain"


def test_a_platform_row_is_still_loaded(runtime):
    ai_runtime._ENV_KEYS["metis"] = ""
    ai_runtime.update_ai_config(provider="metis", model="gpt-saved", api_key="tpsg-saved")
    ai_runtime._state["metis"].update(model="scrambled", api_key="scrambled")
    ai_runtime.load_ai_config_from_db()
    assert ai_runtime._state["metis"]["model"] == "gpt-saved"
    assert ai_runtime._state["metis"]["api_key"] == "tpsg-saved"


def _migrate_092(eng):
    spec = importlib.util.spec_from_file_location("m092", ROOT / "alembic/versions/092_ai_config_platform_only.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    with eng.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        mod.upgrade()


def test_migration_092_removes_the_per_company_copies_and_their_plain_keys():
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE app_settings (id TEXT PRIMARY KEY, key TEXT, value TEXT, company_id TEXT)"))
        rows = [("1", "ai_config", '{"metis": {"api_key": "tpsg-plain"}}', "company-a"),
                ("2", "ai_config", '{"metis": {"api_key": "tpsg-plain"}}', "company-b"),
                ("3", "ai_config", '{"metis": {"api_key": "enc:v1:x"}}', None),
                ("4", "job:daily_digest", "{}", "company-a"),
                ("5", "ai_limits", "{}", None)]
        for r in rows:
            c.execute(text("INSERT INTO app_settings VALUES (:i, :k, :v, :c)"), dict(zip("ikvc", r)))
    _migrate_092(eng)
    _migrate_092(eng)                                         # safe to run twice
    with eng.connect() as c:
        left = sorted(r[0] for r in c.execute(text("SELECT id FROM app_settings")))
        values = " ".join(r[0] for r in c.execute(text("SELECT value FROM app_settings")))
    assert left == ["3", "4", "5"]
    assert "tpsg-plain" not in values


# ─── DD2: a key the server's .env sets is said to be there, not overridden in silence ──────────────────────────────

def test_settings_say_where_the_key_comes_from(runtime, superadmin_client):
    _env_key("metis", "METIS_API_KEY")
    ai_runtime._ENV_KEYS["custom"] = ""
    ai_runtime._state["provider"] = "metis"
    body = superadmin_client.get("/admin/ai-config").json()
    assert body["metis"]["key_from_env"] == "METIS_API_KEY"
    assert body["active"]["key_from_env"] == "METIS_API_KEY"
    assert body["custom"]["key_from_env"] == ""
    assert "env-key" not in json.dumps(body)                  # the key itself never leaves


def test_a_key_typed_in_settings_is_refused_when_the_env_sets_it(runtime, superadmin_client):
    _env_key("metis", "METIS_API_KEY")
    ai_runtime._state["provider"] = "metis"
    ai_runtime._state["metis"]["model"] = "gpt-env"
    for key in ("tpsg-new", "-"):                             # a new key, or clearing it
        r = superadmin_client.patch("/admin/ai-config",
                                    json={"provider": "metis", "model": "gpt-other", "api_key": key})
        assert r.status_code == 409, r.text
        assert "METIS_API_KEY" in r.json()["detail"] and "restart" in r.json()["detail"]
    assert ai_runtime._state["metis"]["api_key"] == "env-key"            # nothing changed
    assert ai_runtime._state["metis"]["model"] == "gpt-env"
    # without a key the rest still saves
    r = superadmin_client.patch("/admin/ai-config", json={"provider": "metis", "model": "gpt-other"})
    assert r.status_code == 200 and ai_runtime._state["metis"]["model"] == "gpt-other"
    # another provider without an env key takes a typed key as before
    ai_runtime._ENV_KEYS["custom"] = ""
    r = superadmin_client.patch("/admin/ai-config", json={"provider": "custom", "api_key": "custom-typed"})
    assert r.status_code == 200 and ai_runtime._state["custom"]["api_key"] == "custom-typed"


def test_the_anthropic_key_too(runtime, superadmin_client):
    _env_key("anthropic", "ANTHROPIC_API_KEY")
    assert superadmin_client.get("/admin/anthropic-config").json()["key_from_env"] == "ANTHROPIC_API_KEY"
    r = superadmin_client.patch("/admin/anthropic-config", json={"api_key": "sk-ant-typed"})
    assert r.status_code == 409 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    assert ai_runtime._state["anthropic"]["api_key"] == "env-key"


def test_the_settings_page_shows_it():
    page = (ROOT / "app/static/index.html").read_text(encoding="utf-8")
    js = (ROOT / "app/static/js/04-admin-settings.js").read_text(encoding="utf-8")
    assert 'id="ai-key-env-note"' in page
    assert "key_from_env" in js and "tf('aiKeyFromEnv'" in js and "aiKeyInput.disabled" in js


# ─── DD3: a rejected key says so, and where a new one goes ─────────────────────────────────────────────────────────

def test_a_rejected_key_names_where_a_new_one_goes(runtime):
    _env_key("metis", "METIS_API_KEY")
    assert "METIS_API_KEY" in ai_runtime.key_hint("metis") and "restart" in ai_runtime.key_hint("metis")
    ai_runtime._ENV_KEYS["custom"] = ""
    assert "Settings → AI providers" in ai_runtime.key_hint("custom")


def test_the_chat_tells_a_rejected_key_from_a_passing_failure(auth_client, monkeypatch):
    from app.api import ai_accountant

    async def rejected(*a, **k):
        raise AIAccountantError("OpenAI-shape provider rejected the API key (401). The key comes from the server's "
                                "environment (METIS_API_KEY): put a new one there and restart the app. URL: https://x")

    monkeypatch.setattr(ai_accountant, "run_chat_turn", rejected)
    r = auth_client.post("/ai-accountant/chat", json={"message": "what is my cash?"})
    assert r.status_code == 502 and r.headers.get("x-error-code") == "ai_unavailable"   # the phones read this as before
    assert r.headers.get("x-error-reason") == "key_rejected"
    assert "METIS_API_KEY" in r.json()["detail"]
    js = (ROOT / "app/static/js/15-ai-chat.js").read_text(encoding="utf-8")
    assert "'key_rejected'" in js and "t('aiKeyRejected')" in js
    for f in ("js/02-i18n.js", "js/i18n/fa.js", "js/i18n/ar.js", "js/i18n/es.js"):
        s = (ROOT / "app/static" / f).read_text(encoding="utf-8")
        assert "aiKeyRejected:" in s and "aiKeyFromEnv:" in s and "{name}" in s, f
