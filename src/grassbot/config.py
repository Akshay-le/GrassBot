"""
Central configuration loader.

Reads config.yaml once and exposes it as a plain nested dict via
`load_config()`. All other modules receive their slice of config
through dependency injection (passed in from main.py) rather than
re-reading the file themselves — keeps the modules testable.
"""
from __future__ import annotations

import os
import yaml

_DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "config.yaml"
)

_cached_config: dict | None = None


def load_config(path: str | None = None, force_reload: bool = False) -> dict:
    """Load and cache config.yaml (or the given path)."""
    global _cached_config
    if _cached_config is not None and not force_reload:
        return _cached_config

    config_path = path or os.environ.get("GRASSBOT_CONFIG", _DEFAULT_CONFIG_PATH)
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with open(config_path, "r") as f:
        _cached_config = yaml.safe_load(f)

    return _cached_config
