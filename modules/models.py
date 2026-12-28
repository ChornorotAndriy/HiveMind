import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
IMAGES = (Path(sys.executable).parent if getattr(sys, "frozen", False) else ROOT) / "assets" / "bees"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Goal = Literal["Mixed", "Blue", "Red", "White", "Undecided"]
Priority = Literal["Quests", "Gathering", "Conversion", "Combat"]


def new_id():
    return uuid4().hex


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")


class Species(Record):
    id: Text
    name: Text
    rarity: Text
    color: Text
    file: Text = Field(pattern=r"^[a-z]+\.(png|webp)$")
    source: Text


def by_id(items):
    result = {item.id: item for item in items}
    if len(result) != len(items):
        raise ValueError("Duplicate catalog ID.")
    return result


BEES = by_id([Species.model_validate(row) for row in json.loads(
    (ASSETS / "bees/index.json").read_text(encoding="utf-8")
)])


class Requirement(Record):
    bee: Text
    q: int
    r: int
    gifted: bool


class Combo(Record):
    id: Text
    name: Text
    cells: list[Requirement] = Field(min_length=1)
    mutation: Text | None
    reward: Text

    @model_validator(mode="after")
    def check_cells(self):
        if any(c.bee not in BEES for c in self.cells):
            raise ValueError(f"{self.id}: unknown bee.")
        if len({(c.q, c.r) for c in self.cells}) != len(self.cells):
            raise ValueError(f"{self.id}: duplicate position.")
        return self


class Catalog(Record):
    version: Text
    status: Literal["reported"]
    source: Text
    capacity: int = Field(gt=0)
    combos: list[Combo]


DATA = Catalog.model_validate_json((ASSETS / "combos.json").read_bytes())
COMBOS = by_id(DATA.combos)


class Bee(Record):
    id: Text = Field(default_factory=new_id)
    species: Text
    level: int | None = Field(default=None, ge=1, le=99)
    gifted: bool | None = None
    mutation: Text = "Unknown"
    beequip: Text = "Unknown"
    protected: bool = False

    @model_validator(mode="after")
    def check_species(self):
        if self.species not in BEES:
            raise ValueError(f"Unknown bee species: {self.species}")
        return self


class Cell(Record):
    state: Literal["Empty", "Locked", "Not visible", "Occupied"] = "Empty"
    bee: Bee | None = None
    fixed: bool = False

    @model_validator(mode="after")
    def check_state(self):
        if (self.state == "Occupied") != (self.bee is not None):
            raise ValueError("Only occupied cells must have a bee.")
        return self


class Hive(Record):
    cells: list[Cell] = Field(default_factory=lambda: [Cell() for _ in range(DATA.capacity)],
                              min_length=1, max_length=DATA.capacity)

    @model_validator(mode="after")
    def check_ids(self):
        ids = [c.bee.id for c in self.cells if c.bee]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate bee ID.")
        return self

    def swap(self, start: int, end: int):
        a, b = self.cells[start], self.cells[end]
        if a.fixed or b.fixed:
            raise ValueError("Unlock both positions before swapping.")
        if not a.bee or not b.bee:
            raise ValueError("A swap needs two occupied cells.")
        a.bee, b.bee = b.bee, a.bee


class Objective(Record):
    title: Text
    current: int = Field(ge=0)
    target: int = Field(gt=0)
    combo: str | None = None

    @model_validator(mode="after")
    def check_combo(self):
        if self.combo and self.combo not in COMBOS:
            raise ValueError("Unknown combo.")
        return self

    @property
    def left(self):
        return max(0, self.target - self.current)


class Quest(Record):
    id: Text = Field(default_factory=new_id)
    npc: Text
    name: Text
    goals: list[Objective] = Field(min_length=1)

    @property
    def active(self):
        return any(goal.left for goal in self.goals)


class HoneyEntry(Record):
    session: Text
    hour: datetime
    honey: int = Field(ge=0)
    minutes: int = Field(ge=0, le=60)

    @model_validator(mode="after")
    def check_hour(self):
        if self.hour.tzinfo is None or self.hour.minute or self.hour.second or self.hour.microsecond:
            raise ValueError("Use a full hour with a time zone.")
        return self


class Amulets(Record):
    family: Text
    current: Text
    proposed: Text
    pinned: str = ""
    complete: bool = True
    equipped: Literal["Current", "New"] | None = None


class Profile(Record):
    schema_version: Literal[1] = 1
    catalog_version: Text = DATA.version
    name: Text = "My profile"
    goal: Goal = "Mixed"
    priority: Priority = "Quests"
    swappers: int | None = Field(default=None, ge=0)
    levels: bool = True
    hive: Hive = Field(default_factory=Hive)
    quests: list[Quest] = Field(default_factory=list)
    entries: list[HoneyEntry] = Field(default_factory=list)
    amulets: Amulets | None = None

    @model_validator(mode="after")
    def check_data(self):
        if self.catalog_version != DATA.version:
            raise ValueError("Unsupported catalog_version.")
        if len({q.id for q in self.quests}) != len(self.quests):
            raise ValueError("Duplicate quest ID.")
        if len({e.hour for e in self.entries}) != len(self.entries):
            raise ValueError("Duplicate hour in honey entries.")
        return self
