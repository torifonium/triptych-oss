"""Mac notifications through a small app of our own, and the loop that sends the due ones (every 10 minutes) and looks once a day
at the official sites of the watched films for advance tickets (the catalog's own runs are weekly, and a sale is often
announced only days ahead)."""

from __future__ import annotations

import asyncio
import os
import plistlib
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import httpx

from ..catalog import db, lock
from ..catalog.harvest import ticket as ticket_harvest
from ..catalog.runtime import DEFAULT_TIMEOUT, RealClock
from ..timeutil import JST
from . import reminders, store
from .dto import WatchItem, WatchTicket

INTERVAL_SECONDS = 600
TICKET_CHECK_HOUR = 6  # JST; after the 5:30 catalog runs, before the first notices of the day (8:00)
_APP_SCRIPT = Path(__file__).with_name("notify.applescript")
_ICON = Path(__file__).resolve().parents[2] / "public" / "icon-512.png"
_SCRIPT = ("on run argv", "display notification (item 2 of argv) with title (item 1 of argv)", "end run")


def available() -> bool:
    return sys.platform == "darwin" and shutil.which("osascript") is not None


def build_app(app: Path, source: str) -> None:
    """An app that shows a notice under triptych's name and icon, made with what macOS has. Raises when a step fails."""
    run = lambda *args, **kw: subprocess.run(args, check=True, capture_output=True, timeout=60, **kw)  # noqa: E731
    shutil.rmtree(app, ignore_errors=True)
    run("osacompile", "-o", str(app), "-", input=source.encode())
    contents = app / "Contents"
    run("sips", "-s", "format", "icns", str(_ICON), "--out", str(contents / "Resources" / "droplet.icns"))
    (contents / "Resources" / "Assets.car").unlink(missing_ok=True)  # with CFBundleIconName, it wins over the icon
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    info.pop("CFBundleIconName", None)
    info.update(CFBundleIdentifier="dev.torifo.triptych.notify", CFBundleName="triptych", LSUIElement=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    run("codesign", "--force", "--deep", "-s", "-", str(app))  # macOS refuses the notices of an unsigned app


def _app() -> Path:
    """The app, built the first time and when its script changes: macOS may ask for the permission again after a rebuild."""
    app, built_from = store.LOCAL_DIR / "triptych-notify.app", store.LOCAL_DIR / "triptych-notify.applescript"
    url = f"http://triptych.localhost:{os.environ.get('TRIPTYCH_PORT', '18000')}/"
    source = _APP_SCRIPT.read_text(encoding="utf-8").replace("__URL__", url)
    if not (app.is_dir() and built_from.is_file() and built_from.read_text(encoding="utf-8") == source):
        store.LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        build_app(app, source)
        built_from.write_text(source, encoding="utf-8")
    return app


def send(title: str, body: str) -> Optional[str]:
    """Shows a notification. Returns None on success, else why it did not show. Never runs under pytest.

    Pressing it opens triptych. One shown by `osascript` belongs to Script Editor and opens that: only when the app fails."""
    if "pytest" in sys.modules:
        return "notifications are off under pytest"
    if not available():
        return "osascript is not available here"
    try:
        app, notice = _app(), store.LOCAL_DIR / "notice.txt"
        notice.write_text(f"{title}\n{body}", encoding="utf-8")
        # -W: until the app has read the file and quit, so that the next notice does not take its place
        subprocess.run(["open", "-g", "-W", "-a", str(app), str(notice)], check=True, capture_output=True, timeout=15)
        return None
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"notifier: the app failed, using osascript: {exc}", file=sys.stderr)
    args = ["osascript", *(part for line in _SCRIPT for part in ("-e", line)), "--", title, body]
    try:
        done = subprocess.run(args, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc)
    return None if done.returncode == 0 else (done.stderr.strip() or f"osascript exited {done.returncode}")


def _when(item: WatchItem) -> str:
    first = item.firstBroadcast
    if not first:
        return ""
    lead = item.stations[0] if item.stations else None
    station = f"{lead.name} {lead.number or ''}".strip() if lead else None
    return f"（初回 {' '.join(filter(None, (date_text(first.date), first.time, station)))}）"


def date_text(day: str) -> str:
    return f"{int(day[5:7])}/{int(day[8:10])}"


def ticket_text(ticket: WatchTicket) -> str:
    """「特典：特製クリアファイル（数量限定）・1,600円」; a bonus that could not be read is said to be so."""
    bonus = f"特典：{ticket.bonus}" if ticket.bonus else "特典あり（中身は公式サイトで確認）"
    limited = "（数量限定）" if ticket.limited else ""
    return f"{bonus}{limited}" + (f"・{ticket.price:,}円" if ticket.price else "")


def _ticket_message(kind: str, item: WatchItem, tickets: list[WatchTicket], now: datetime) -> tuple[str, str]:
    """The words follow the clock, not the plan: the Mac may have slept past the planned time."""
    first, today = tickets[0], now.date().isoformat()
    last = next((r.until for r in item.reminders if r.ticketId == first.id), None)
    sale = f"{date_text(first.saleFrom)}{f' {first.saleFromTime}' if first.saleFromTime else ''}" if first.saleFrom else None
    if kind == "ticket-last":
        title = f"前売り券は{'今日' if last and last.date == today else '明日'}まで。まだ買っていません"
    elif first.saleFrom and first.saleFrom > today:
        title = f"前売り券 明日発売（{sale}）"
    elif first.saleFrom == today:
        title = f"前売り券 今日発売（{sale}）"
    else:
        title = f"前売り券 発売中（{sale}〜）" if sale else "前売り券が出ています（発売日は公式サイトで確認）"
    return title, f"{item.title}　" + " / ".join(ticket_text(t) for t in tickets)


def message(kind: str, item: WatchItem, now: datetime, theater: Optional[str] = None) -> tuple[str, str]:
    if kind == "seat-open":
        seat = next(r for r in item.reminders if r.kind == "seat" and r.theater == theater)
        opens = f"{date_text(item.releaseDate)} 公開" if item.releaseDate else ""
        if now >= reminders.moment(seat.from_, seat.fromTime):
            when = "もう予約できます"
        else:
            when = "今夜 0:00 から予約できます" if seat.fromTime == "00:00" else f"今日 {seat.fromTime} から予約できます"
        return "映画の座席の予約が始まります" if "から" in when else "映画の座席を予約できます", (
            f"{item.title}（{opens}）　{theater + 'の' if theater else ''}初日の席は{when}（目安。{'対象外の作品もあります' if theater else '映画館で違います'}）"
        )
    if kind == "reserve-open":
        return "予約できるようになりました", f"{item.title}{_when(item)}"
    if kind == "reserve-last":
        return "明日が初回です。まだ予約していません", f"{item.title}{_when(item)}"
    return "最終話まで放送しました。連続録画を消しましょう", item.title


def check_once(now: Optional[datetime] = None) -> int:
    """Sends every due notice not sent yet (each kind once per entry). Returns how many went out."""
    if not store.mac_notify():
        return 0
    now = (now or datetime.now(JST)).astimezone(JST)
    today = now.date().isoformat()
    sent = store.sent_notices()
    count = 0
    for item in reminders.load_items(today):
        groups: dict[tuple[str, Optional[str]], list[str]] = {}  # tickets on sale the same day share one notice
        by_id = {t.id: t for t in item.tickets}
        for kind in reminders.due_notices(item, now):
            if (item.entryId, kind) not in sent:
                name, _, of = kind.partition(":")  # a ticket's id, or a theater
                groups.setdefault((name, by_id[of].saleFrom if name.startswith("ticket-") else of or None), []).append(kind)
        for (name, of), kinds in groups.items():
            tickets = [by_id[k.partition(":")[2]] for k in kinds if name.startswith("ticket-")]
            title, body = _ticket_message(name, item, tickets, now) if tickets else message(name, item, now, of)
            if send(title, body) is None:
                for kind in kinds:
                    store.record_notice(item.entryId, kind)
                count += 1
    return count


async def check_tickets(now: Optional[datetime] = None) -> bool:
    """Once a day: reads the official sites of the watched films again. False when it is not time or the catalog is busy.
    When no site could be read (no network yet at login) it is tried again an hour later."""
    now = (now or datetime.now(JST)).astimezone(JST)
    today, this_hour = now.date().isoformat(), now.strftime("%Y-%m-%dT%H")
    if now.hour < TICKET_CHECK_HOUR or store.setting("tickets_checked") in (today, this_hour):
        return False
    watched = set(store.all_watch())
    if not watched or not db.db_path().is_file():
        return False
    held = lock.acquire(store.LOCAL_DIR)
    if held is None:
        return False  # a catalog build is writing; the next round asks again
    try:
        store.set_setting("tickets_checked", this_hour)
        conn = db.connect()
        try:
            async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
                result = await ticket_harvest.harvest(conn, client, clock=RealClock(), only=watched, log=lambda _: None)
            if result.slices_error < result.slices_done or not result.slices_done:
                store.set_setting("tickets_checked", today)
        finally:
            conn.close()
    finally:
        os.close(held)
    return True


async def loop() -> None:
    while True:
        try:
            await asyncio.to_thread(lambda: asyncio.run(check_tickets()))  # a thread: sqlite writes must not hold the API up
        except Exception as exc:
            print(f"ticket check: {exc}", file=sys.stderr)
        try:
            await asyncio.to_thread(check_once)
        except Exception as exc:  # the loop must outlive a missing catalog or a locked file
            print(f"watch notifier: {exc}", file=sys.stderr)
        await asyncio.sleep(INTERVAL_SECONDS)


def should_run() -> bool:
    return sys.platform == "darwin" and os.environ.get("TRIPTYCH_NOTIFY") != "0" and "pytest" not in sys.modules
