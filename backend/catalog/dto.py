"""Catalog API shapes (`/api/catalog/*`). Mirrored in src/lib/catalog/types.ts."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

CatalogKind = Literal["anime", "manga", "novel", "web-novel", "book"]
CatalogSort = Literal["popularity", "recent", "upcoming", "title"]
CatalogEventKind = Literal["anime", "book"]
CatalogEventType = Literal["season-start", "movie", "release", "episode", "special", "tv-film", "stream-run"]


class CatalogSourceCount(BaseModel):
    source: str
    entries: int
    lastHarvestAt: Optional[str] = None
    errorSlices: int = 0


class CatalogStats(BaseModel):
    ready: bool
    works: int = 0
    entries: int = 0
    links: int = 0
    sources: list[CatalogSourceCount] = Field(default_factory=list)
    kinds: dict[str, int] = Field(default_factory=dict)  # kind -> works having that face
    lastLinkAt: Optional[str] = None


class CatalogWorkSummary(BaseModel):
    id: str  # cluster id
    title: str
    kinds: list[CatalogKind]
    entryCount: int
    animeStatus: Optional[str] = None
    firstYear: Optional[int] = None
    lastYear: Optional[int] = None
    nextDate: Optional[str] = None
    nextPrecision: Optional[Literal["day", "month", "year"]] = None
    nextLabel: Optional[str] = None
    popularity: int = 0
    cover: Optional[str] = None  # the original medium's cover (or the season's, when the list is narrowed to one)
    origin: Optional[Literal["novel", "manga", "anime"]] = None  # the original medium


class CatalogWorkPage(BaseModel):
    total: int
    page: int
    per: int
    items: list[CatalogWorkSummary]


class CatalogEntry(BaseModel):
    id: str  # "<source>:<externalId>"
    source: str
    externalId: str
    kind: CatalogKind
    format: Optional[str] = None
    title: str
    titleNative: Optional[str] = None
    titleRomaji: Optional[str] = None
    titleEnglish: Optional[str] = None
    synonyms: list[str] = Field(default_factory=list)
    status: Optional[str] = None
    startDate: Optional[str] = None
    startPrecision: Optional[Literal["day", "month", "year"]] = None
    endDate: Optional[str] = None
    endPrecision: Optional[Literal["day", "month", "year"]] = None
    season: Optional[str] = None
    seasonYear: Optional[int] = None
    episodes: Optional[int] = None
    chapters: Optional[int] = None
    volumes: Optional[int] = None
    genres: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    studios: list[str] = Field(default_factory=list)
    creators: list[str] = Field(default_factory=list)
    popularity: Optional[int] = None
    score: Optional[int] = None
    url: Optional[str] = None
    cover: Optional[str] = None
    sourceMaterial: Optional[str] = None  # AniList source (LIGHT_NOVEL / MANGA / ORIGINAL ...): tells an adaptation from the original
    extra: dict[str, Any] = Field(default_factory=dict)
    # How this entry joined the work: None for AniList members, else the link that attached it
    linkMethod: Optional[str] = None
    linkConfidence: Optional[float] = None
    twinOf: Optional[str] = None  # the AniList season a broadcast row is about: that entry's `extra` holds what this row knows


class WorkIntro(BaseModel):
    """What a work is about, in the words of its author, of its official site, or the opening of its Wikipedia article."""

    source: Literal["author", "official", "wikipedia"]
    text: str
    entryId: str
    title: Optional[str] = None  # the page's own title: the Web novel's, the article's
    url: Optional[str] = None


class RelatedWork(CatalogWorkSummary):
    relation: Literal["PARENT", "SIDE_STORY", "SPIN_OFF", "SUMMARY", "ALTERNATIVE"]  # what it is to this work


class CatalogWorkDetail(BaseModel):
    id: str
    title: str
    kinds: list[CatalogKind]
    nextDate: Optional[str] = None  # the nearest thing to come: a season, an episode, a book (None once it has passed)
    nextPrecision: Optional[Literal["day", "month", "year"]] = None
    nextLabel: Optional[str] = None
    entries: list[CatalogEntry]  # members, AniList first then by kind / date; a book's `extra.volumeLabel` is its volume as shown
    candidates: list[CatalogEntry] = Field(default_factory=list)  # low-confidence links (< 0.8)
    cover: Optional[str] = None  # the original medium's cover
    origin: Optional[Literal["novel", "manga", "anime"]] = None
    novelCover: Optional[str] = None  # the original novel's cover: for the work's novel books and web novels
    mangaCover: Optional[str] = None  # the main manga's cover: for the work's manga books
    intros: list[WorkIntro] = Field(default_factory=list)  # the one to show first is first
    related: list[RelatedWork] = Field(default_factory=list)  # side stories, spin-offs ... that are works of their own


class CatalogEvent(BaseModel):
    """One dated thing on the calendar: an anime starting / a film opening / a book on sale / an airing anime's next episode."""

    clusterId: str
    entryId: str  # the anime or book row the date comes from
    title: str  # the work's title (cluster_summary.title)
    kind: CatalogEventKind
    event: CatalogEventType
    date: str  # YYYY-MM-DD (JST)
    time: Optional[str] = None  # HH:MM, JST, the real clock (not 24:30); only TV airings that have one
    # 放送開始 / 第2期 放送開始 / 公開 / 2巻 / 第3話 / 第1〜7話 一挙放送（TOKYO MX 9ch）; "" for a book that only has the work's own title
    label: str
    cover: Optional[str] = None
    popularity: int = 0
    episode: Optional[int] = None  # event == 'episode' only: the episode number, and the show's total when known
    total: Optional[int] = None
    estimated: bool = False  # a later episode projected weekly from the harvested next one, not a listed airing
    url: Optional[str] = None  # the programme's page: a run on the net, or a TV special without a work in the catalog
    paid: bool = False  # event == 'stream-run' only: needs a ticket or a membership


class CatalogEventPage(BaseModel):
    items: list[CatalogEvent]
    truncated: bool  # more events than the limit: only the earliest ones are here


class StationAiring(BaseModel):
    """A programme on one station that can be seen in the user's area."""

    name: str
    number: Optional[str] = None  # what to press: 6ch / BS211 / CS333; None for a station without a known number
    date: str  # YYYY-MM-DD, broadcast-day notation
    time: str  # HH:MM, may be 24:30 style


class SpecialProgramme(BaseModel):
    """A special of the work still to come before the first episode."""

    label: str
    stations: list[StationAiring]


class SeasonBroadcast(BaseModel):
    date: str  # YYYY-MM-DD, broadcast-day notation
    time: Optional[str] = None  # HH:MM, may be 24:30 style


class SeasonVideo(BaseModel):
    id: str  # YouTube video id
    title: Optional[str] = None
    channel: Optional[str] = None
    kind: str  # PV | CM | OP/ED
    origin: Literal["auto", "manual", "anilist"]
    current: bool  # false for an older season's video or a film's


class SeasonSite(BaseModel):
    status: Literal["ok", "none", "robots", "error"]
    checkedAt: str
    manualAt: Optional[str] = None  # when a person collected this work's videos by hand


class FilmTicket(BaseModel):
    """One kind of advance ticket (前売券・ムビチケ) read on a film's official site."""

    id: str
    name: str
    price: Optional[int] = None  # yen
    saleFrom: Optional[str] = None  # YYYY-MM-DD; None = the site does not say
    saleFromTime: Optional[str] = None  # HH:MM
    saleUntil: Optional[str] = None
    saleUntilTime: Optional[str] = None
    hasBonus: bool = False
    bonus: Optional[str] = None  # None with hasBonus: there is one, see the official page
    limited: bool = False
    page: Optional[str] = None
    foundAt: str


class SeasonItem(BaseModel):
    entryId: str
    clusterId: Optional[str] = None
    title: str
    cover: Optional[str] = None
    format: Optional[str] = None
    startDate: Optional[str] = None
    startPrecision: Optional[Literal["day", "month", "year"]] = None
    broadcast: Optional[SeasonBroadcast] = None
    studios: list[str] = Field(default_factory=list)
    genres: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    intro: Optional[str] = None  # what the official site says the story is
    staff: list[tuple[str, str]] = Field(default_factory=list)  # (role, names)
    cast: list[tuple[str, str]] = Field(default_factory=list)  # (character, voice)
    sourceMaterial: Optional[str] = None
    popularity: Optional[int] = None
    officialSite: Optional[str] = None
    x: Optional[str] = None  # the show's account on X
    streaming: list[str] = Field(default_factory=list)
    videos: list[SeasonVideo] = Field(default_factory=list)
    site: Optional[SeasonSite] = None
    episodes: Optional[int] = None  # total episodes when known
    reserveFrom: Optional[str] = None  # YYYY-MM-DD: a week before the first broadcast's day
    tickets: list[FilmTicket] = Field(default_factory=list)  # films only
    stations: list[StationAiring] = Field(default_factory=list)  # where the first episode can be seen in the user's area
    specials: list[SpecialProgramme] = Field(default_factory=list)


class SeasonPage(BaseModel):
    year: int
    season: str
    collectedAt: Optional[str] = None
    notAuto: int  # items whose official site could not be collected automatically
    items: list[SeasonItem]


class FilmPage(BaseModel):
    """The anime films that have not opened yet, dated ones first."""

    ticketsAt: Optional[str] = None  # the last look at the official sites for advance tickets
    items: list[SeasonItem]
