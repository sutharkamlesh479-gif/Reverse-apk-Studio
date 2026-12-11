"""Settings persistence. First run copies default_settings.json (providers start disabled and require
user-supplied credentials) into data/settings.json."""
import copy
import os
import threading

from . import util

_lock = threading.Lock()
_cache = None

DEFAULTS = {
    "first_run": True,
    "fallback_enabled": True,
    "active_provider": "nvidia",
    "providers": [
        {
            "id": "nvidia",
            "label": "NVIDIA (preset)",
            "type": "openai",
            "enabled": False,
            "base_url": "https://integrate.api.nvidia.com/v1",
            "api_key": "",
            "model": "minimaxai/minimax-m3.1-flash",
            "max_tokens": 16384,
            "temperature": 1,
            "top_p": 0.95,
            "seed": 0,
            "stream": True
        },
        {
            "id": "openai",
            "label": "OpenAI",
            "type": "openai",
            "enabled": False,
            "base_url": "https://api.openai.com/v1",
            "api_key": "",
            "model": "gpt-4o-mini",
            "max_tokens": 4096,
            "temperature": 0.7,
            "top_p": 0.95,
            "seed": None,
            "stream": True
        },
        {
            "id": "google",
            "label": "Google Gemini (backup)",
            "type": "google",
            "enabled": False,
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "api_key": "",
            "model": "gemini-3.5-flash-lite",
            "max_tokens": 8192,
            "temperature": 0.7,
            "top_p": 0.95,
            "seed": None,
            "stream": True
        },
        {
            "id": "deploy",
            "label": "Deploy (DeepSeek)",
            "type": "openai",
            "enabled": False,
            "base_url": "https://api-cdn.deploy.com/api/v1",
            "api_key": "",
            "model": "deepseek-ai/deepseek-v4.1-flash-1017",
            "max_tokens": 16384,
            "temperature": 0.7,
            "top_p": 0.95,
            "seed": None,
            "stream": True
        },
        {
            "id": "custom",
            "label": "Custom (OpenAI-compatible)",
            "type": "openai",
            "enabled": False,
            "base_url": "http://localhost:1234/v1",
            "api_key": "",
            "model": "",
            "max_tokens": 4096,
            "temperature": 0.7,
            "top_p": 0.95,
            "seed": None,
            "stream": True
        }
    ],
    "signing": {
        "mode": "user-configured",
        "alias": "",
        "storepass": "",
        "keypass": ""
    }
}


def _merge_defaults(saved):
    """Ensure saved settings contain every default key/provider."""
    out = copy.deepcopy(DEFAULTS)
    if not isinstance(saved, dict):
        return out
    for k, v in saved.items():
        if k != "providers":
            out[k] = v
    saved_providers = {p.get("id"): p for p in saved.get("providers", []) if isinstance(p, dict)}
    merged = []
    for dp in out["providers"]:
        sp = saved_providers.get(dp["id"])
        if sp:
            m = copy.deepcopy(dp)
            m.update(sp)
            merged.append(m)
            saved_providers.pop(dp["id"], None)
        else:
            merged.append(dp)
    for extra in saved_providers.values():  # user-added custom providers
        merged.append(extra)
    out["providers"] = merged
    return out


def load(force=False):
    global _cache
    with _lock:
        if _cache is not None and not force:
            return copy.deepcopy(_cache)
        util.ensure_dirs()
        data = util.load_json(util.SETTINGS_PATH, None)
        if data is None:
            # seed from shipped default (contains the provided NVIDIA key)
            shipped = util.load_json(util.DEFAULT_SETTINGS_PATH, None)
            data = _merge_defaults(shipped if isinstance(shipped, dict) else {})
            util.dump_json(util.SETTINGS_PATH, data)
        else:
            data = _merge_defaults(data)
        _cache = data
        return copy.deepcopy(data)


def save(data):
    global _cache
    with _lock:
        merged = _merge_defaults(data)
        util.ensure_dirs()
        util.dump_json(util.SETTINGS_PATH, merged)
        _cache = merged
        return copy.deepcopy(merged)


def get_provider(provider_id):
    s = load()
    for p in s.get("providers", []):
        if p.get("id") == provider_id:
            return copy.deepcopy(p)
    return None


def provider_chain():
    """Enabled providers in priority order, active one first if enabled."""
    s = load()
    chain = [copy.deepcopy(p) for p in s.get("providers", []) if p.get("enabled") and p.get("api_key")]
    active_id = s.get("active_provider")
    chain.sort(key=lambda p: 0 if p.get("id") == active_id else 1)
    return chain, s
