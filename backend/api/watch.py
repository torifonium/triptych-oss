"""`/api/watch` — the must-watch list and its reservation / cleanup reminders (specs/watch-reminders/design.md)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Response

from ..watch import notifier, reminders, store
from ..watch.dto import RelatedFilm, SettingsBody, TestResult, WatchItem, WatchPage, WatchPatch, WatchSettings
from .catalog import _open

router = APIRouter(prefix="/api/watch", tags=["watch"])


def _settings() -> WatchSettings:
    return WatchSettings(
        macNotify=store.mac_notify(),
        theaters=store.theaters(),
        discounts=store.discounts(),
        discountUses=store.discount_uses(),
        notifier=notifier.available(),
    )


def _item(entry_id: str) -> WatchItem:
    found = next((i for i in reminders.load_items() if i.entryId == entry_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail="not found")
    return found


@router.get("", response_model=WatchPage)
def get_watch() -> WatchPage:
    return WatchPage(items=reminders.load_items(), settings=_settings())


@router.put("/settings", response_model=WatchSettings)
def put_settings(body: SettingsBody) -> WatchSettings:
    if body.macNotify is not None:
        store.set_mac_notify(body.macNotify)
    if body.theaters is not None:
        if len({t.name for t in body.theaters}) != len(body.theaters):
            raise HTTPException(status_code=422, detail="theater names must differ")  # reminders tell theaters apart by name
        store.set_theaters(body.theaters)
    if body.discounts is not None:
        store.set_discounts(body.discounts)
    if body.discountUses is not None:
        store.set_discount_uses(body.discountUses)
    return _settings()


@router.get("/films", response_model=list[RelatedFilm])
def get_related_films(entry: list[str] = Query(default=[], max_length=500)) -> list[RelatedFilm]:
    """Coming films of the works on the watch list and of `entry` (the AniList rows of the Library's works)."""
    return reminders.related_films(entry)


@router.post("/test-notification", response_model=TestResult)
def test_notification() -> TestResult:
    detail: Optional[str] = notifier.send("triptych", "テスト通知です。これが見えれば Mac の通知は使えます")
    return TestResult(ok=detail is None, detail=detail)


@router.put("/{entry_id}", response_model=WatchItem)
def put_watch(entry_id: str) -> WatchItem:
    with _open() as conn:
        row = conn.execute("SELECT 1 FROM entries WHERE id = ? AND kind = 'anime'", (entry_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="anime not found")
    store.add(entry_id)
    return _item(entry_id)


@router.delete("/{entry_id}", status_code=204)
def delete_watch(entry_id: str) -> Response:
    store.remove(entry_id)
    return Response(status_code=204)


@router.patch("/{entry_id}", response_model=WatchItem)
def patch_watch(entry_id: str, body: WatchPatch) -> WatchItem:
    if store.get(entry_id) is None:
        raise HTTPException(status_code=404, detail="not on the list")
    if body.reserved is not None:
        store.set_flag(entry_id, "reserved_at", body.reserved)
    if body.cleared is not None:
        store.set_flag(entry_id, "cleared_at", body.cleared)
    if body.ticket is not None:
        if body.ticket.id not in {t.id for t in _item(entry_id).tickets}:
            raise HTTPException(status_code=404, detail="ticket not found")
        store.mark_ticket(entry_id, body.ticket.id, body.ticket.mark)
    return _item(entry_id)
