from __future__ import annotations

import hashlib
import json
import logging
import time
from threading import RLock
from typing import Any

from app.core.config import settings

_lock = RLock()
_logger = logging.getLogger(__name__)

_DB_KEY = "ai_config"

# Multi-worker freshness (roadmap §2.2): every worker loads the platform row at
# startup; a save on one worker changes that row, and the others notice within
# REFRESH_SECONDS by comparing a hash of its value (cheap, one indexed read).
REFRESH_SECONDS: float = float(settings.ai_config_refresh_seconds or 0)
_loaded_marker: str | None = None
_last_check: float = 0.0


def _session_factory():
    from app.db.session import SessionLocal
    return SessionLocal


def _marker(value: str | None) -> str | None:
    return hashlib.sha256(value.encode("utf-8")).hexdigest() if value else None


def _refresh_if_stale() -> None:
    global _last_check
    if not REFRESH_SECONDS:
        return
    now = time.monotonic()
    if now - _last_check < REFRESH_SECONDS:
        return
    _last_check = now
    try:
        from app.db.tenant import tenant_bypass
        from app.models.app_setting import AppSetting
        db = _session_factory()()
        try:
            with tenant_bypass():
                row = (db.query(AppSetting.value)
                       .filter(AppSetting.key == _DB_KEY, AppSetting.company_id.is_(None)).first())
        finally:
            db.close()
    except Exception:
        _logger.debug("AI config freshness check failed", exc_info=True)
        return
    marker = _marker(row[0]) if row else None
    if marker and marker != _loaded_marker:
        _logger.info("AI config changed on another worker; reloading")
        load_ai_config_from_db()
_KEYED_PROVIDERS = ("lmstudio", "metis", "custom", "anthropic")


_SUPPORTED_PROVIDERS = ("lmstudio", "metis", "custom", "anthropic")


def _default_provider() -> str:
    p = (settings.ai_provider or "").strip().lower()
    if p in _SUPPORTED_PROVIDERS:
        return p
    if settings.ai_base_url:
        return "custom"
    return "lmstudio"


_state: dict[str, Any] = {
    "provider": _default_provider(),
    "lmstudio": {
        "base_url": (settings.lm_studio_base_url or "").strip(),
        "model": (settings.lm_studio_model or "").strip(),
        "api_key": "",
        "api_key_header": "Authorization",
        "api_key_prefix": "Bearer",
    },
    "metis": {
        "base_url": (settings.metis_base_url or "https://api.metisai.ir/openai/v1").strip(),
        "model": (settings.metis_model or "gpt-4o-mini").strip(),
        "api_key": (settings.metis_api_key or settings.ai_api_key or "").strip(),
        "api_key_header": "Authorization",
        "api_key_prefix": "Bearer",
    },
    "custom": {
        "base_url": (settings.ai_base_url or "").strip(),
        "model": (settings.ai_model or settings.lm_studio_model or "").strip(),
        "api_key": (settings.ai_api_key or "").strip(),
        "api_key_header": (settings.ai_api_key_header or "Authorization").strip(),
        "api_key_prefix": (settings.ai_api_key_prefix or "Bearer").strip(),
    },
    # Anthropic: separate code path (not OpenAI-compatible). Used by the AI
    # accountant chat feature. Other AI calls (suggest transaction etc.)
    # continue to use the OpenAI-compatible providers above.
    "anthropic": {
        "base_url": (settings.anthropic_base_url or "https://api.anthropic.com").strip(),
        "model": (settings.anthropic_model or "claude-opus-4-6").strip(),
        "api_key": (settings.anthropic_api_key or "").strip(),
        "api_key_header": "x-api-key",
        "api_key_prefix": "",
    },
}


# Keys that came from the environment. An operator who rotates METIS_API_KEY
# in .env expects it to take effect; the database copy (set through the UI)
# must not silently override it (security review 2026-09-24, M10).
_ENV_KEYS: dict[str, str] = {prov: _state[prov]["api_key"] for prov in _KEYED_PROVIDERS}

# The variable each of those keys is read from, so the owner is told where a new key has to go.
_ENV_KEY_NAMES: dict[str, str] = {
    "lmstudio": "",
    "metis": "METIS_API_KEY" if (settings.metis_api_key or "").strip() else "AI_API_KEY",
    "custom": "AI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}


class KeyFromEnvironment(ValueError):
    """A key typed in Settings for a provider whose key the server's environment sets: the environment's key wins
    on every reload and restart (M10), so the typed one would quietly stop working at the next deploy."""


def key_from_env(provider: str | None) -> str:
    """The environment variable ``provider``'s key comes from ("METIS_API_KEY"), or "" when the key is the one
    saved in Settings → AI providers. 2026-12: Metis rejected production's key, and the chat sent the owner to
    Settings, where a new key would have been overridden by the server's .env."""
    prov = (provider or "").strip().lower()
    return _ENV_KEY_NAMES.get(prov, "") if _ENV_KEYS.get(prov) else ""


def key_hint(provider: str | None) -> str:
    """Where a new key for ``provider`` goes, for an error message."""
    name = key_from_env(provider)
    if name:
        return f"The key comes from the server's environment ({name}): put a new one there and restart the app."
    return "Put a new one in Settings → AI providers."


def _refuse_key_from_settings(provider: str, api_key: str | None) -> None:
    name = key_from_env(provider)
    if name and api_key is not None and str(api_key).strip():
        raise KeyFromEnvironment(
            f"This provider's key comes from the server's environment ({name}), which wins over a key saved here. "
            f"Put the new key in the server's .env as {name} and restart the app."
        )


def _sanitize_provider(p: str | None) -> str:
    v = (p or "").strip().lower()
    return v if v in _SUPPORTED_PROVIDERS else _state["provider"]


# ---------------------------------------------------------------------------
# DB persistence helpers
# ---------------------------------------------------------------------------
def load_ai_config_from_db() -> None:
    """Load AI config from the app_settings table (called once at startup)."""
    global _loaded_marker
    try:
        from app.models.app_setting import AppSetting

        db = _session_factory()()
        try:
            # The AI wiring is one platform-wide row (company_id NULL, migration 035). The per-company
            # copies older deployments saved were never read since: the fallback to them sorted by a column
            # app_settings doesn't have, so the load failed and only the environment's settings applied.
            # Migration 092 removes them with the plain-text keys they held (scenario DD1).
            from app.db.tenant import tenant_bypass
            with tenant_bypass():
                row = (
                    db.query(AppSetting)
                    .filter(AppSetting.key == _DB_KEY, AppSetting.company_id.is_(None))
                    .first()
                )
            if row and row.value:
                from app.core.secrets import decrypt_secret, is_encrypted
                _loaded_marker = _marker(row.value)
                saved = json.loads(row.value)
                had_plaintext_key = False
                with _lock:
                    if "provider" in saved:
                        _state["provider"] = _sanitize_provider(saved["provider"])
                    for prov in _KEYED_PROVIDERS:
                        if prov in saved and isinstance(saved[prov], dict):
                            incoming = dict(saved[prov])
                            stored_key = incoming.pop("api_key", None)
                            _state[prov].update(incoming)
                            if stored_key:
                                if not is_encrypted(stored_key):
                                    had_plaintext_key = True
                                if _ENV_KEYS.get(prov):
                                    continue  # the environment's key wins
                                _state[prov]["api_key"] = decrypt_secret(stored_key)
                _logger.info("Loaded AI config from database (provider=%s)", _state["provider"])
                if had_plaintext_key:
                    _logger.warning("AI config held a plain-text API key; re-saving it encrypted")
                    _persist_to_db()
        finally:
            db.close()
    except Exception:
        _logger.debug("Could not load AI config from DB (table may not exist yet)", exc_info=True)


def _persist_to_db() -> None:
    """Save current AI config state to the database (best-effort)."""
    global _loaded_marker
    try:
        from app.models.app_setting import AppSetting

        from app.core.secrets import encrypt_secret
        with _lock:
            # Never write a plain-text key: encrypt each api_key in the snapshot.
            data = {k: (dict(v) if isinstance(v, dict) else v) for k, v in _state.items()}
            for prov in _KEYED_PROVIDERS:
                if isinstance(data.get(prov), dict):
                    data[prov]["api_key"] = encrypt_secret(data[prov].get("api_key") or "")
            snapshot = json.dumps(data)

        db = _session_factory()()
        try:
            from app.db.tenant import tenant_bypass
            with tenant_bypass():
                row = (
                    db.query(AppSetting)
                    .filter(AppSetting.key == _DB_KEY, AppSetting.company_id.is_(None))
                    .first()
                )
                if row:
                    row.value = snapshot
                else:
                    db.add(AppSetting(key=_DB_KEY, value=snapshot, company_id=None))
                db.commit()
            _loaded_marker = _marker(snapshot)
        finally:
            db.close()
    except Exception:
        _logger.warning("Failed to persist AI config to database", exc_info=True)


# ---------------------------------------------------------------------------
# Public API (unchanged signatures)
# ---------------------------------------------------------------------------
def get_ai_config_public() -> dict[str, Any]:
    _refresh_if_stale()
    with _lock:
        provider = _state["provider"]
        active = dict(_state.get(provider, {}))
        active["api_key"] = ""
        active["key_from_env"] = key_from_env(provider)
        return {
            "provider": provider,
            "providers": list(_SUPPORTED_PROVIDERS),
            "active": active,
            "lmstudio": {
                "base_url": _state["lmstudio"]["base_url"],
                "model": _state["lmstudio"]["model"],
                "has_api_key": bool(_state["lmstudio"]["api_key"]),
                "key_from_env": key_from_env("lmstudio"),
            },
            "metis": {
                "base_url": _state["metis"]["base_url"],
                "model": _state["metis"]["model"],
                "has_api_key": bool(_state["metis"]["api_key"]),
                "key_from_env": key_from_env("metis"),
            },
            "custom": {
                "base_url": _state["custom"]["base_url"],
                "model": _state["custom"]["model"],
                "api_key_header": _state["custom"]["api_key_header"],
                "api_key_prefix": _state["custom"]["api_key_prefix"],
                "has_api_key": bool(_state["custom"]["api_key"]),
                "key_from_env": key_from_env("custom"),
            },
            "anthropic": {
                "base_url": _state["anthropic"]["base_url"],
                "model": _state["anthropic"]["model"],
                "has_api_key": bool(_state["anthropic"]["api_key"]),
                "key_from_env": key_from_env("anthropic"),
            },
        }


def update_ai_config(
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    api_key_header: str | None = None,
    api_key_prefix: str | None = None,
) -> dict[str, Any]:
    if api_key is not None and str(api_key).strip():
        with _lock:
            chosen = _sanitize_provider(provider) if provider is not None else _state["provider"]
        _refuse_key_from_settings(chosen, api_key)        # before anything changes
    with _lock:
        if provider is not None:
            _state["provider"] = _sanitize_provider(provider)
        active_provider = _state["provider"]
        target = _state[active_provider]
        if model is not None and str(model).strip():
            target["model"] = str(model).strip()
        if base_url is not None and str(base_url).strip():
            target["base_url"] = str(base_url).strip()
        if api_key is not None:
            # allow empty to keep existing; explicit "-" clears
            if str(api_key).strip() == "-":
                target["api_key"] = ""
            elif str(api_key).strip():
                target["api_key"] = str(api_key).strip()
        if api_key_header is not None and str(api_key_header).strip():
            target["api_key_header"] = str(api_key_header).strip()
        if api_key_prefix is not None and str(api_key_prefix).strip():
            target["api_key_prefix"] = str(api_key_prefix).strip()
    # Persist to DB in background (outside the lock)
    _persist_to_db()
    return get_ai_config_public()


def resolve_active_ai_backend() -> dict[str, str]:
    _refresh_if_stale()
    with _lock:
        provider = _state["provider"]
        cfg = _state[provider]
        return {
            "provider": provider,
            "base_url": str(cfg.get("base_url") or "").strip(),
            "model": str(cfg.get("model") or "").strip(),
            "api_key": str(cfg.get("api_key") or "").strip(),
            "api_key_header": str(cfg.get("api_key_header") or "Authorization").strip() or "Authorization",
            "api_key_prefix": str(cfg.get("api_key_prefix") or "").strip(),
        }


def gemini_wrapper_key(active: dict | None = None) -> str:
    """The key for ``settings.gemini_base_url`` (Metis's Gemini wrapper, used by
    OCR and speech), or "" when there is none to send.

    It is the active backend's key — but only when that backend lives on the
    same host as the wrapper (Metis for both). With another provider active
    (OpenAI, a self-hosted model) its key went to api.metisai.ir with every
    scan and voice note (review 2026-11-16); then OCR and speech use the
    active backend's own endpoint instead."""
    from urllib.parse import urlparse

    from app.core.config import settings

    wrapper = (settings.gemini_base_url or "").strip()
    active = active if active is not None else resolve_active_ai_backend()
    key = active.get("api_key") or ""
    if not wrapper or not key:
        return ""
    want = (urlparse(wrapper).hostname or "").lower()
    have = (urlparse(active.get("base_url") or "").hostname or "").lower()
    return key if want and want == have else ""


def update_anthropic_config(
    *,
    base_url: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Update the Anthropic-specific config without touching the active
    provider (which is still one of lmstudio / metis / custom for the
    OpenAI-compatible flows). Empty / unset fields fall back to defaults
    on read via ``resolve_anthropic_config``."""
    _refuse_key_from_settings("anthropic", api_key)
    with _lock:
        target = _state["anthropic"]
        if model is not None and str(model).strip():
            target["model"] = str(model).strip()
        if base_url is not None:
            # Empty string clears → falls back to the default on read.
            target["base_url"] = str(base_url).strip()
        if api_key is not None:
            if str(api_key).strip() == "-":
                target["api_key"] = ""
            elif str(api_key).strip():
                target["api_key"] = str(api_key).strip()
    _persist_to_db()
    return get_ai_config_public()


def resolve_anthropic_config() -> dict[str, str]:
    """Always returns the Anthropic backend config, regardless of the
    currently-selected default provider. Used by the AI accountant feature,
    which uses Claude irrespective of the OpenAI-compatible default."""
    _refresh_if_stale()
    with _lock:
        cfg = _state["anthropic"]
        return {
            "base_url": str(cfg.get("base_url") or "https://api.anthropic.com").strip(),
            "model": str(cfg.get("model") or "claude-opus-4-6").strip(),
            "api_key": str(cfg.get("api_key") or "").strip(),
        }


# --- the chat's request shape (Anthropic messages or OpenAI chat-completions) ----------------------------

CHAT_SHAPE_KEY = "ai_chat_provider_shape"
CHAT_SHAPES = ("anthropic", "openai")


def stored_chat_shape(db) -> str:
    """The platform's choice of chat shape: "anthropic", "openai", or "" for
    auto. One for every company, like the AI config: it was saved under the
    super-admin's own company, so every other company auto-detected, and
    chatted through Anthropic whenever a key was set, whatever Settings showed
    (AI QA on migrated books, 2026-10-12). A choice saved that way is still
    honoured until it is saved again."""
    from sqlalchemy import select

    from app.db.tenant import tenant_bypass
    from app.models.app_setting import AppSetting
    with tenant_bypass():
        rows = db.execute(select(AppSetting).where(AppSetting.key == CHAT_SHAPE_KEY)).scalars().all()
    row = next((r for r in rows if r.company_id is None), None) or (rows[0] if rows else None)
    value = (row.value or "").strip().lower() if row else ""
    return value if value in CHAT_SHAPES else ""


def save_chat_shape(db, value: str) -> None:
    """Store the platform's chat shape (``""`` = auto), replacing any copy a
    company held. The caller commits."""
    from sqlalchemy import select

    from app.db.tenant import tenant_bypass
    from app.models.app_setting import AppSetting
    with tenant_bypass():
        rows = db.execute(select(AppSetting).where(AppSetting.key == CHAT_SHAPE_KEY)).scalars().all()
        platform = next((r for r in rows if r.company_id is None), None)
        for r in rows:
            if r.company_id is not None:
                db.delete(r)
        if platform is not None:
            platform.value = value
        else:
            db.add(AppSetting(key=CHAT_SHAPE_KEY, value=value, company_id=None))
        db.flush()


def effective_chat_shape(db) -> str:
    """The shape the chat uses: the stored choice, else Anthropic when an
    Anthropic key is configured (legacy behaviour), else OpenAI."""
    return stored_chat_shape(db) or ("anthropic" if resolve_anthropic_config().get("api_key") else "openai")
