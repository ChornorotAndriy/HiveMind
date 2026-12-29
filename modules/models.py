import sys
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from .catalog import ROOT, Text, load_catalog


IMAGES = (Path(sys.executable).parent if getattr(sys, "frozen", False) else ROOT) / "assets" / "bees"
Goal = Literal["Mixed", "Blue", "Red", "White", "Undecided"]
Priority = Literal["Quests", "Gathering", "Conversion", "Combat"]


def new_id():
    return uuid4().hex


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")


BUNDLED = load_catalog()
DATA, SEASON, AMULET_BOOK = BUNDLED.data, BUNDLED.season, BUNDLED.book
BEES, COMBOS, TRAITS = BUNDLED.bees, BUNDLED.combos, BUNDLED.traits
FIELDS, REVISIONS = BUNDLED.fields, BUNDLED.revisions


class Bee(Record):
    id: Text = Field(default_factory=new_id)
    species: Text
    level: int | None = Field(default=None, ge=1, le=99)
    gifted: bool | None = None
    mutation: Text = "Unknown"
    beequip: Text = "Unknown"
    protected: bool = False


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

    def check_catalog(self, catalog):
        if len(self.cells) > catalog.data.capacity:
            raise ValueError("Catalog capacity is too small for this hive.")
        for cell in self.cells:
            if cell.bee and cell.bee.species not in catalog.bees:
                raise ValueError(f"Unknown bee species: {cell.bee.species}")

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
    def check_data(self, info: ValidationInfo):
        catalog = info.context or BUNDLED
        if self.catalog_version != catalog.version:
            raise ValueError("Unsupported catalog_version.")
        self.hive.check_catalog(catalog)
        for quest in self.quests:
            for goal in quest.goals:
                if goal.combo is not None and goal.combo not in catalog.combos:
                    raise ValueError(f"{quest.name}: unknown combo {goal.combo}.")
        if len({q.id for q in self.quests}) != len(self.quests):
            raise ValueError("Duplicate quest ID.")
        if len({e.hour for e in self.entries}) != len(self.entries):
            raise ValueError("Duplicate hour in honey entries.")
        return self
