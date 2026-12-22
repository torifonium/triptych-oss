"""The optional-source switches (backend/features.py: AniList, しょぼいカレンダー) and what they change:
routes, health, search, book events. The public copy ships neither adapter, so routers are stubbed here."""

from __future__ import annotations

import importlib
import sys
import types

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

from backend import app as app_module
from backend import errors, features
from backend.api import search as search_module
from backend.catalog import db
from backend.tests.catalog import test_api_events as ev
from backend.tests.catalog.test_api_events import (  # noqa: F401  (fixtures are re-used from test_api_events)
    build_events_catalog,
    built,
    catalog_path,
    client as catalog_client,
    events_catalog,
)


@pytest.fixture(autouse=True)
def clean_adapter_errors():
    errors.last_adapter_errors.clear()
    yield
    errors.last_adapter_errors.clear()


@pytest.fixture()
def anilist_off(monkeypatch):
    monkeypatch.setattr(features, "anilist_enabled", lambda: False)


SWITCHES = [
    pytest.param("anilist", features.ANILIST_ENV_VAR, id="anilist"),
    pytest.param("syoboi", features.SYOBOI_ENV_VAR, id="syoboi"),
]


def _switch(name: str):
    return getattr(features, f"{name}_enabled")


def _stub_router(monkeypatch, name: str) -> str:
    """Installs `backend.api.<name>` with one route, standing in for the router the public copy leaves out."""
    path = f"/api/{name}/stub"
    router = APIRouter()
    router.add_api_route(path, lambda: {})
    module = types.ModuleType(f"backend.api.{name}")
    module.router = router  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(importlib.import_module("backend.api"), name, module, raising=False)  # where the real one is loaded, `from .api import` reads this
    return path


@pytest.mark.parametrize(("name", "env_var"), SWITCHES)
def test_enabled_by_default_and_off_with_the_env_var(monkeypatch, name, env_var):
    monkeypatch.setattr(features, "module_installed", lambda module: True)
    monkeypatch.delenv(env_var, raising=False)
    assert _switch(name)() is True
    monkeypatch.setenv(env_var, "0")
    assert _switch(name)() is False  # read on every call
    monkeypatch.setenv(env_var, "1")
    assert _switch(name)() is True


@pytest.mark.parametrize(("name", "env_var"), SWITCHES)
def test_off_when_the_adapter_module_is_absent(monkeypatch, name, env_var):
    monkeypatch.delenv(env_var, raising=False)
    monkeypatch.setattr(features.importlib.util, "find_spec", lambda module: None)
    assert _switch(name)() is False


def test_create_app_without_anilist_has_no_anilist_routes(anilist_off):
    paths = set(app_module.create_app().openapi()["paths"])
    assert not any(p.startswith("/api/anilist") or "anilist-origins" in p for p in paths)
    assert "/api/search" in paths and "/api/health" in paths


def test_create_app_without_syoboi_has_no_syoboi_routes(monkeypatch):
    monkeypatch.setattr(features, "syoboi_enabled", lambda: False)
    paths = set(app_module.create_app().openapi()["paths"])
    assert not any(p.startswith("/api/syoboi") for p in paths)
    assert "/api/search" in paths and "/api/health" in paths


@pytest.mark.parametrize(("name", "env_var"), SWITCHES)
def test_create_app_registers_the_router_of_an_enabled_source(monkeypatch, name, env_var):
    path = _stub_router(monkeypatch, name)
    monkeypatch.setattr(features, f"{name}_enabled", lambda: True)
    assert path in app_module.create_app().openapi()["paths"]
    monkeypatch.setattr(features, f"{name}_enabled", lambda: False)
    assert path not in app_module.create_app().openapi()["paths"]


@pytest.mark.skipif(
    not features.module_installed("backend.adapters.anilist"), reason="the AniList adapter is not installed"
)
def test_create_app_with_anilist_registers_its_routes(monkeypatch):
    monkeypatch.setattr(features, "anilist_enabled", lambda: True)
    paths = set(app_module.create_app().openapi()["paths"])
    assert "/api/anilist/media/{media_id}" in paths
    assert "/api/search/anilist-origins/{media_id}" in paths


def test_health_reports_the_feature_flags(monkeypatch):
    _stub_router(monkeypatch, "anilist")
    _stub_router(monkeypatch, "syoboi")
    monkeypatch.setattr(features, "anilist_enabled", lambda: True)
    monkeypatch.setattr(features, "syoboi_enabled", lambda: True)
    body = TestClient(app_module.create_app()).get("/api/health").json()
    assert body["features"] == {"anilist": True, "syoboi": True}
    monkeypatch.setattr(features, "anilist_enabled", lambda: False)
    monkeypatch.setattr(features, "syoboi_enabled", lambda: False)
    body = TestClient(app_module.create_app()).get("/api/health").json()
    assert body["features"] == {"anilist": False, "syoboi": False}
    assert body["status"] == "ok" and body["errors"] == {}


def test_search_without_anilist_skips_it_and_treats_its_urls_as_plain_queries(anilist_off, monkeypatch, tmp_path):
    seen: list[str] = []

    async def narou_search(q, *, cache=None, client=None, refresh=False):
        seen.append(q)
        return []

    class NoKakuyomu:
        async def search(self, q, refresh=False):
            return []

    async def ndl_search(q):
        return []

    def boom():
        raise AssertionError("the AniList adapter must not be touched")

    monkeypatch.setattr(search_module, "get_anilist_adapter", boom)
    monkeypatch.setattr(search_module, "get_kakuyomu_adapter", lambda: NoKakuyomu())
    monkeypatch.setattr(search_module.narou_adapter, "search", narou_search)
    monkeypatch.setattr(search_module.ndl_adapter, "search_books", ndl_search, raising=False)
    client = TestClient(app_module.create_app())

    url = "https://anilist.co/anime/101280"
    body = client.get("/api/search", params={"q": url}).json()

    assert body == {"results": [], "errors": []}
    assert seen == [url]  # fanned out as a keyword, not resolved as a direct lookup
    assert search_module.parse_direct_query(url) is None


def test_book_events_need_no_popularity_without_anilist(events_catalog, anilist_off, catalog_client):
    ids = {i["entryId"] for i in catalog_client.get(ev.URL, params={"kind": "book", **ev.OCT}).json()["items"]}
    assert "ndl:9784000000100" in ids  # a work with popularity 0: shown once AniList is off
    assert "ndl:9784000000016" in ids


def test_book_events_keep_the_popularity_filter_with_anilist(events_catalog, monkeypatch, catalog_client):
    monkeypatch.setattr(features, "anilist_enabled", lambda: True)
    ids = {i["entryId"] for i in catalog_client.get(ev.URL, params={"kind": "book", **ev.OCT}).json()["items"]}
    assert "ndl:9784000000100" not in ids
