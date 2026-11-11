"""The AniList switch (backend/features.py) and what it changes: routes, health, search, book events."""

from __future__ import annotations

import pytest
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


def test_enabled_by_default_and_off_with_the_env_var(monkeypatch):
    monkeypatch.delenv(features.ANILIST_ENV_VAR, raising=False)
    assert features.anilist_enabled() is True
    monkeypatch.setenv(features.ANILIST_ENV_VAR, "0")
    assert features.anilist_enabled() is False  # read on every call
    monkeypatch.setenv(features.ANILIST_ENV_VAR, "1")
    assert features.anilist_enabled() is True


def test_off_when_the_adapter_module_is_absent(monkeypatch):
    monkeypatch.delenv(features.ANILIST_ENV_VAR, raising=False)
    monkeypatch.setattr(features.importlib.util, "find_spec", lambda name: None)
    assert features.anilist_enabled() is False


def test_create_app_without_anilist_has_no_anilist_routes(anilist_off):
    paths = set(app_module.create_app().openapi()["paths"])
    assert not any(p.startswith("/api/anilist") or "anilist-origins" in p for p in paths)
    assert "/api/search" in paths and "/api/health" in paths


def test_create_app_with_anilist_registers_its_routes(monkeypatch):
    monkeypatch.setattr(features, "anilist_enabled", lambda: True)
    paths = set(app_module.create_app().openapi()["paths"])
    assert "/api/anilist/media/{media_id}" in paths
    assert "/api/search/anilist-origins/{media_id}" in paths


def test_health_reports_the_feature_flag(monkeypatch):
    monkeypatch.setattr(features, "anilist_enabled", lambda: True)
    assert TestClient(app_module.create_app()).get("/api/health").json()["features"] == {"anilist": True}
    monkeypatch.setattr(features, "anilist_enabled", lambda: False)
    body = TestClient(app_module.create_app()).get("/api/health").json()
    assert body["features"] == {"anilist": False}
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
