"""Optional-feature switches, read on every call (like the auth token)."""

from __future__ import annotations

import importlib.util
import os
import sys

ANILIST_ENV_VAR = "TRIPTYCH_ANILIST"
SYOBOI_ENV_VAR = "TRIPTYCH_SYOBOI"


def module_installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):  # ValueError: a stub in sys.modules without a spec
        return name in sys.modules


def anilist_enabled() -> bool:
    """AniList is on unless TRIPTYCH_ANILIST=0 or its adapter module is not installed."""
    if os.environ.get(ANILIST_ENV_VAR) == "0":
        return False
    return module_installed("backend.adapters.anilist")


def syoboi_enabled() -> bool:
    """しょぼいカレンダー is on unless TRIPTYCH_SYOBOI=0 or its adapter module is not installed."""
    if os.environ.get(SYOBOI_ENV_VAR) == "0":
        return False
    return module_installed("backend.adapters.syoboi")
