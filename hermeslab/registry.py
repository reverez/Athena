"""Model registry access. Only verified models are launchable; candidates are listed, never fetched."""
from .paths import REGISTRY, read_json


def load():
    data = read_json(REGISTRY)
    if not data or "models" not in data:
        raise RuntimeError(f"model registry missing or invalid: {REGISTRY}")
    return data


def models():
    return load()["models"]


def launchable(key):
    spec = models().get(key)
    if spec is None:
        raise SystemExit(f"unknown model {key!r}; known: {', '.join(models())}")
    if spec.get("status") != "verified":
        raise SystemExit(f"{key} is {spec.get('status')}; only verified models can be launched "
                         "(installing a candidate needs explicit authorisation)")
    return spec


ALIASES = {"qwen": "qwen-flash-next", "gemma": "gemma-e4b", "primary": "qwen-flash-next", "specialist": "gemma-e4b"}


def resolve(name):
    return ALIASES.get(name, name)
