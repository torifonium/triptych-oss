"""Shared test setup.

The NDL series adapter reads the catalog (backend/catalog.db) for 近刊 volumes; tests must never
see the real one, so every test starts with TRIPTYCH_CATALOG_DB pointing at a file that does not
exist. Tests that need a catalog set the variable themselves (monkeypatch.setenv wins).

Without a token the API answers this machine only, so every TestClient is a caller on it unless it says otherwise.
"""

from __future__ import annotations

from functools import partialmethod

import pytest
from fastapi.testclient import TestClient

from backend.catalog import db
from backend.watch import store


@pytest.fixture(scope="session")
def _missing_catalog(tmp_path_factory):
    return tmp_path_factory.mktemp("no-catalog") / "catalog.db"


@pytest.fixture(autouse=True)
def _no_real_catalog(monkeypatch, _missing_catalog):
    monkeypatch.setenv(db.DB_ENV_VAR, str(_missing_catalog))


@pytest.fixture(autouse=True)
def _no_real_settings(monkeypatch, tmp_path):
    """The user's own area and must-watch list (local/watch.db) stay out of the tests."""
    monkeypatch.setattr(store, "LOCAL_DIR", tmp_path / "local")


@pytest.fixture(autouse=True)
def _on_this_machine(monkeypatch):
    here = partialmethod(TestClient.__init__, base_url="http://localhost", client=("127.0.0.1", 50000))
    monkeypatch.setattr(TestClient, "__init__", here)
