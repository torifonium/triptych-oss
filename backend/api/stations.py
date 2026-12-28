"""`/api/stations`: the prefecture whose TV stations the app shows, and their numbers (specs/tv-area/requirements.md)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..catalog.stations import AREAS, COVERED, all_numbers, elsewhere, pay_stations
from ..watch import store

router = APIRouter(prefix="/api/stations", tags=["stations"])


class Area(BaseModel):
    name: str
    covered: bool  # the programme table has the local stations


class StationsPage(BaseModel):
    area: str
    areas: list[Area]
    numbers: dict[str, str]  # station -> what to press for it in the area
    local: list[str]  # the terrestrial ones among them, by number
    elsewhere: list[str]  # stations of other prefectures
    pay: list[str]  # the ones that need a contract


class AreaBody(BaseModel):
    area: str


@router.get("", response_model=StationsPage)
def get_stations() -> StationsPage:
    area = store.area()
    numbers = all_numbers(area)
    return StationsPage(
        area=area,
        areas=[Area(name=name, covered=name in COVERED) for name in AREAS],
        numbers=numbers,
        local=sorted((n for n, key in numbers.items() if key.endswith("ch") and not key.startswith("0")), key=lambda n: int(numbers[n][:-2])),
        elsewhere=elsewhere(area),
        pay=pay_stations(),
    )


@router.put("", response_model=StationsPage)
def put_area(body: AreaBody) -> StationsPage:
    if body.area not in AREAS:
        raise HTTPException(status_code=422, detail="unknown prefecture")
    store.set_area(body.area)
    return get_stations()
