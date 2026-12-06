"""Built-in settings and named profiles."""

DEFAULTS = {"batch": 100, "delimiter": ",", "skip_header": True, "profile": "standard"}

PROFILES = {
    "standard": {"batch": 250},
    "bulk": {"batch": 1000, "skip_header": False},
}
