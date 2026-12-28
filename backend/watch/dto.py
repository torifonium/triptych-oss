"""Mirrored in src/lib/watch/types.ts."""

from __future__ import annotations

from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

from ..catalog.dto import FilmTicket, SpecialProgramme, StationAiring


class Moment(BaseModel):
    date: str  # YYYY-MM-DD, broadcast-day notation
    time: Optional[str] = None  # HH:MM, may be 24:30 style


class NextEpisode(Moment):
    episode: int


class FinalEpisode(BaseModel):
    date: str
    episode: Optional[int] = None
    estimated: bool = False  # projected weekly from the next airing, not a recorded end date


class WatchReminder(BaseModel):
    kind: Literal["reserve", "clear", "ticket", "seat"]  # the last two: films
    state: Literal["upcoming", "due", "done"]
    from_: str = Field(alias="from")  # YYYY-MM-DD
    fromTime: Optional[str] = None  # HH:MM, ticket and seat only
    until: Optional[Moment] = None  # the deadline: the first broadcast / the ticket's last day / the opening day
    ticketId: Optional[str] = None  # ticket only
    theater: Optional[str] = None  # seat only: the registered theater; None = the usual rule, none is registered
    quiet: bool = False  # a ticket without a bonus: on the lists, never a task or a Mac notice

    model_config = {"populate_by_name": True}


class WatchTicket(FilmTicket):
    mark: Optional[Literal["bought", "skipped"]] = None


class WatchItem(BaseModel):
    entryId: str
    clusterId: Optional[str] = None
    title: str
    cover: Optional[str] = None
    firstBroadcast: Optional[Moment] = None  # in the user's area once the programme table has it
    stations: list[StationAiring] = Field(default_factory=list)  # where the first episode can be seen in the user's area
    specials: list[SpecialProgramme] = Field(default_factory=list)  # of the work, still to come before the first episode
    reserveFrom: Optional[str] = None
    finalEpisode: Optional[FinalEpisode] = None
    episodes: Optional[int] = None
    film: bool = False
    releaseDate: Optional[str] = None  # a film's opening day; a film has no broadcast, reservation or episodes
    nextEpisode: Optional[NextEpisode] = None  # as harvested; may be past until the next harvest
    reservedAt: Optional[str] = None
    clearedAt: Optional[str] = None
    tickets: list[WatchTicket] = Field(default_factory=list)  # films only
    reminders: list[WatchReminder] = Field(default_factory=list)


class RelatedFilm(BaseModel):
    """A coming film of a work on the watch list or in the Library, not on the watch list yet."""

    entryId: str
    clusterId: Optional[str] = None
    title: str
    cover: Optional[str] = None
    releaseDate: Optional[str] = None
    releasePrecision: Optional[Literal["day", "month", "year"]] = None
    tickets: list[FilmTicket] = Field(default_factory=list)


class Theater(BaseModel):
    """A theater the user goes to, and when it opens the seats of a day to them."""

    name: str = Field(min_length=1, max_length=40)
    daysBefore: int = Field(ge=0, le=14)
    opensAt: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


DiscountId = Annotated[str, Field(pattern=r"^[a-z0-9-]{1,40}$")]  # src/lib/watch/discounts.ts


class DiscountUse(BaseModel):
    """One purchase with a once-a-week cinema discount."""

    discount: DiscountId
    boughtOn: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")  # YYYY-MM-DD, JST
    tickets: int = Field(ge=1, le=10)


class WatchSettings(BaseModel):
    macNotify: bool
    theaters: list[Theater] = Field(default_factory=list)
    discounts: list[DiscountId] = Field(default_factory=list)  # the discounts the user has
    discountUses: list[DiscountUse] = Field(default_factory=list)
    notifier: bool  # this collector can show Mac notifications


class WatchPage(BaseModel):
    items: list[WatchItem]
    settings: WatchSettings


class TicketMark(BaseModel):
    id: str
    mark: Optional[Literal["bought", "skipped"]] = None  # None takes the mark back


class WatchPatch(BaseModel):
    reserved: Optional[bool] = None  # a show: its recording; a film: its seat
    cleared: Optional[bool] = None
    ticket: Optional[TicketMark] = None


class SettingsBody(BaseModel):
    macNotify: Optional[bool] = None
    theaters: Optional[list[Theater]] = Field(default=None, max_length=10)  # replaces the whole list
    discounts: Optional[list[DiscountId]] = Field(default=None, max_length=20)  # replaces the whole list
    discountUses: Optional[list[DiscountUse]] = Field(default=None, max_length=50)  # replaces the whole list


class TestResult(BaseModel):
    ok: bool
    detail: Optional[str] = None
