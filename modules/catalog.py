# Loads and checks game data about bees, combos, fields and amulets.
# Загружает и проверяет данные о пчёлах, комбо, полях и амулетах.
import json
from datetime import date
from functools import cached_property
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError, model_validator


ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Id = Annotated[Text, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
Source = Annotated[Text, Field(pattern=r"^https://[a-z0-9.-]+/[^\s]*$")]
Version = Annotated[Text, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,31}$")]
Status = Literal["verified", "reported", "disputed", "unknown"]
Mutation = Literal["Critical Chance", "Energy", "Ability Rate", "Convert Amount",
                   "Attack", "Gather Amount", "Movespeed", "Instant Conversion"]


class CatalogError(ValueError):
    pass


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


def by_id(items):
    result = {}
    for item in items:
        if item.id in result:
            raise ValueError(f"Duplicate ID: {item.id}")
        result[item.id] = item
    return result


class Species(Entry):
    id: Id
    name: Text
    rarity: Literal["Common", "Rare", "Epic", "Legendary", "Mythic", "Event"]
    color: Literal["Colorless", "Red", "Blue"]
    file: Text = Field(pattern=r"^[a-z]+\.(png|webp)$")
    source: Source


class Bonus(Entry):
    stat: Text
    unit: Literal["multiplier", "percent", "flat"]
    value: float

    @model_validator(mode="after")
    def check_value(self):
        if self.unit == "multiplier" and self.value <= 0:
            raise ValueError("Multiplier must be positive.")
        return self

    def display(self):
        if self.unit == "multiplier":
            return f"×{self.value:g} {self.stat}"
        suffix = "%" if self.unit == "percent" else ""
        return f"{self.value:+g}{suffix} {self.stat}"


class Equipment(Entry):
    item: Text
    replaces: Text | None = None
    abilities: list[Text] = Field(min_length=1)


class Traits(Entry):
    id: Id
    abilities: list[Text]
    passives: list[Text]
    gifted_ability: Text | None
    gifted_bonus: list[Bonus] = Field(min_length=1)
    beequip: Equipment | None = None

    @model_validator(mode="after")
    def check_duplicates(self):
        names = self.abilities + self.passives
        if self.gifted_ability:
            names.append(self.gifted_ability)
        if self.beequip:
            if self.beequip.replaces and self.beequip.replaces not in self.abilities:
                raise ValueError(f"{self.id}: equipment replaces an unknown ability.")
            names.extend(self.beequip.abilities)
        if len(set(names)) != len(names):
            raise ValueError(f"{self.id}: duplicate ability.")
        if len({b.stat for b in self.gifted_bonus}) != len(self.gifted_bonus):
            raise ValueError(f"{self.id}: duplicate gifted bonus.")
        return self

    def abilities_for(self, bee):
        names = self.abilities.copy()
        if bee.gifted and self.gifted_ability:
            names.append(self.gifted_ability)
        if self.beequip:
            equipped = self.beequip.item.casefold() == bee.beequip.casefold()
            if self.beequip.replaces and (equipped or bee.beequip.casefold() == "unknown"):
                names.remove(self.beequip.replaces)
            if equipped:
                names.extend(self.beequip.abilities)
        return names


class FlowerField(Entry):
    id: Id
    name: Text
    zone: Literal["Mountain", "Ant Challenge", "Hive Hub", "Retro Challenge"]
    bees: int = Field(ge=0)
    flowers: int = Field(gt=0)
    percent: dict[Literal["white", "red", "blue"], Annotated[float, Field(ge=0, le=100)]]

    @model_validator(mode="after")
    def check_colors(self):
        if len(self.percent) != 3 or abs(sum(self.percent.values()) - 100) > .011:
            raise ValueError(f"{self.id}: flower percentages must total 100 after rounding.")
        return self


class Revision(Entry):
    id: Id
    source_id: Id
    effects_agree: bool
    status: Status
    note: Text | None = None
    alias: Text | None = None


class Snapshot(Entry):
    version: Version
    checked_on: date
    status: Status


class Reference(Snapshot):
    release: date
    sources: dict[Literal["bees", "fields", "combos"], Annotated[list[Source], Field(min_length=1)]]
    bees: list[Traits]
    fields: list[FlowerField] = Field(min_length=1)
    revisions: list[Revision]

    @model_validator(mode="after")
    def check_metadata(self):
        if self.release > self.checked_on or len(self.sources) != 3:
            raise ValueError("Check release date and sources.")
        return self


class TemplateGoal(Entry):
    title: Text
    target: int = Field(gt=0)
    field: Id | None = None
    combo: Id | None = None
    kind: Literal["counter", "discover", "activate", "catch", "anomaly"]


class QuestTemplate(Entry):
    id: Id
    npc: Text
    name: Text
    stage: int | None = Field(gt=0)
    goals: list[TemplateGoal] = Field(min_length=1)


class Rune(Entry):
    type: Literal["Permanent", "Random"]
    badge: Text | None
    reroll: bool


class Anomaly(Entry):
    field: Id
    name: Text


class Season(Snapshot):
    season: Text
    sources: list[Source] = Field(min_length=1)
    rune_sources: list[Source] = Field(min_length=1)
    runes: list[Rune] = Field(min_length=1)
    anomalies: list[Anomaly] = Field(min_length=1)
    quests: list[QuestTemplate] = Field(min_length=1)


class StatRange(Entry):
    stat: Text
    unit: Literal["flat", "multiplier", "percent"]
    min: float
    max: float
    source: Source | None = None

    @model_validator(mode="after")
    def check_bounds(self):
        if self.max < self.min or (self.unit == "multiplier" and self.min <= 0):
            raise ValueError(f"{self.stat}: invalid range.")
        return self


class AmuletTier(Entry):
    id: Id
    name: Text
    tier: Literal["Bronze", "Silver", "Gold", "Diamond", "Supreme"] | None
    source: Source
    ranges: list[StatRange] = Field(min_length=1)
    passives: list[Text]

    @model_validator(mode="after")
    def check_stats(self):
        if len({(s.stat.casefold(), s.unit) for s in self.ranges}) != len(self.ranges):
            raise ValueError(f"{self.id}: duplicate stat and unit.")
        if len(set(self.passives)) != len(self.passives):
            raise ValueError(f"{self.id}: duplicate passive.")
        return self


class AmuletBook(Snapshot):
    amulets: list[AmuletTier] = Field(min_length=1)


class Requirement(Entry):
    bee: Id
    q: int
    r: int
    gifted: bool


class Combo(Entry):
    id: Id
    name: Text
    cells: list[Requirement] = Field(min_length=3)
    mutation: Mutation | None
    reward: Text

    @model_validator(mode="after")
    def check_cells(self):
        points = {(c.q, c.r) for c in self.cells}
        if len(points) != len(self.cells):
            raise ValueError(f"{self.id}: duplicate position.")
        if (0, 0) not in points:
            raise ValueError(f"{self.id}: missing origin.")
        pending = [(0, 0)]
        while pending:
            q, r = pending.pop()
            if (q, r) in points:
                points.remove((q, r))
                pending.extend([(q - 1, r), (q + 1, r), (q, r + 1), (q, r - 1),
                                (q + 1, r - 1), (q - 1, r + 1)])
        if points:
            raise ValueError(f"{self.id}: disconnected cells.")
        return self


class Catalog(Entry):
    version: Version
    status: Status
    source: Source
    capacity: int = Field(gt=0, le=50)
    combos: list[Combo] = Field(min_length=1)


def axial(i):
    q = i % 5
    return q, i // 5 - q // 2


def validate_links(species, data, reference, season, book):
    bees = by_id(species)
    combos = by_id(data.combos)
    traits = by_id(reference.bees)
    fields = by_id(reference.fields)
    changes = by_id(reference.revisions)
    by_id(season.quests)
    by_id(book.amulets)
    for section in (reference, season, book):
        if section.version != data.version:
            raise ValueError(f"{type(section).__name__}.version does not match combos.version.")
    if len({(a.name, a.tier) for a in book.amulets}) != len(book.amulets):
        raise ValueError("Duplicate amulet tier.")
    if len({r.type for r in season.runes}) != len(season.runes):
        raise ValueError("Duplicate rune type.")
    for anomaly in season.anomalies:
        if anomaly.field not in fields:
            raise ValueError(f"{anomaly.name}: unknown field {anomaly.field}.")
    for quest in season.quests:
        for goal in quest.goals:
            if goal.field and goal.field not in fields:
                raise ValueError(f"{quest.id}: unknown field {goal.field}.")
            if goal.combo and goal.combo not in combos:
                raise ValueError(f"{quest.id}: unknown combo {goal.combo}.")
    if bees.keys() != traits.keys():
        raise ValueError(f"Missing bee reference: {sorted(bees.keys() ^ traits.keys())}")
    for group in (species, data.combos, reference.fields):
        if len({item.name.casefold() for item in group}) != len(group):
            raise ValueError(f"Duplicate {type(group[0]).__name__} name.")
    for bee in species:
        if Path(bee.file).stem != bee.id:
            raise ValueError(f"{bee.id}: image file does not match ID.")
    for field in fields.values():
        if field.bees > data.capacity:
            raise ValueError(f"{field.id}: invalid bee gate.")
    for change in changes.values():
        if change.id not in combos:
            raise ValueError(f"Unknown revision: {change.id}")
    board = {axial(i) for i in range(data.capacity)}
    for combo in data.combos:
        for cell in combo.cells:
            if cell.bee not in bees:
                raise ValueError(f"{combo.id}: unknown bee {cell.bee}.")
        if not any(all((q + c.q, r + c.r) in board for c in combo.cells) for q, r in board):
            raise ValueError(f"{combo.id}: shape does not fit the hive.")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise CatalogError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


class Package(Entry):
    schema_version: Literal[1]
    species: list[Species] = Field(min_length=1)
    data: Catalog
    reference: Reference
    season: Season
    book: AmuletBook

    @model_validator(mode="after")
    def check_package(self):
        validate_links(self.species, self.data, self.reference, self.season, self.book)
        return self

    @property
    def version(self):
        return self.data.version

    @cached_property
    def bees(self):
        return by_id(self.species)

    @cached_property
    def combos(self):
        return by_id(self.data.combos)

    @cached_property
    def traits(self):
        return by_id(self.reference.bees)

    @cached_property
    def fields(self):
        return by_id(self.reference.fields)

    @cached_property
    def revisions(self):
        return by_id(self.reference.revisions)

    def to_json(self, indent=None):
        doc = self.model_dump(mode="json")
        for section in ("data", "reference", "season", "book"):
            del doc[section]["version"]
        return json.dumps({"version": self.version, **doc}, ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, raw):
        try:
            doc = json.loads(raw, object_pairs_hook=unique_keys)
            if not isinstance(doc, dict) or not isinstance(doc.get("version"), str):
                raise CatalogError("Missing or invalid catalog version.")
            version = doc.pop("version")
            for key in ("data", "reference", "season", "book"):
                if not isinstance(doc.get(key), dict):
                    raise CatalogError(f"Missing or invalid catalog section: {key}")
                if "version" in doc[key]:
                    raise CatalogError(f"Use only the top-level version, not {key}.version.")
                doc[key]["version"] = version
            return cls.model_validate_json(json.dumps(doc))
        except ValidationError as error:
            first = error.errors(include_input=False)[0]
            field = ".".join(map(str, first["loc"])) or "Catalog"
            raise CatalogError(f"{field} · {first['msg']}") from error
        except (json.JSONDecodeError, UnicodeError, RecursionError) as error:
            raise CatalogError("Invalid catalog JSON.") from error


def load_catalog(folder=ASSETS):
    def read(name, model):
        try:
            return TypeAdapter(model).validate_json((folder / name).read_bytes())
        except ValidationError as error:
            first = error.errors(include_input=False)[0]
            field = ".".join(map(str, first["loc"]))
            raise CatalogError(f"{name} {field} · {first['msg']}") from error
        except OSError as error:
            raise CatalogError(f"Cannot read {name}.") from error

    species = read("bees/index.json", list[Species])
    data = read("combos.json", Catalog)
    reference = read("reference.json", Reference)
    season = read("season.json", Season)
    book = read("amulets.json", AmuletBook)
    try:
        return Package(schema_version=1, species=species, data=data, reference=reference,
                       season=season, book=book)
    except ValidationError as error:
        raise CatalogError(error.errors(include_input=False)[0]["msg"]) from error
