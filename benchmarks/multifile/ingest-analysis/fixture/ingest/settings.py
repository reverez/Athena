"""Settings resolution."""
import json

from .defaults import DEFAULTS, PROFILES


def load_settings(user=None):
    user = dict(user or {})
    profile = user.get("profile", DEFAULTS["profile"])
    return {**DEFAULTS, **PROFILES[profile], **user}


def legacy_settings(path):
    with open(path, encoding="utf-8") as f:
        return {**DEFAULTS, **json.load(f)}
