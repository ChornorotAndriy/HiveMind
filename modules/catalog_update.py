# Checks how a game data update would affect your profile.
# Проверяет, как обновление игровых данных повлияет на профиль.
import json
from concurrent.futures import CancelledError

from .analysis import overview, placement, range_warnings
from .catalog import CatalogError, Package


def display(value):
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def differences(old, new, path=""):
    if old == new:
        return
    if isinstance(old, list) and isinstance(new, list):
        if all(isinstance(row, str) for row in old + new):
            for name in sorted(set(old) - set(new)):
                yield f"− {path} · {name}"
            for name in sorted(set(new) - set(old)):
                yield f"+ {path} · {name}"
            return
        if all(isinstance(row, dict) and "id" in row for row in old + new):
            old, new = ({row["id"]: row for row in group} for group in (old, new))
        else:
            old, new = (dict(enumerate(group, 1)) for group in (old, new))
    if isinstance(old, dict) and isinstance(new, dict):
        for key in dict.fromkeys([*old, *new]):
            title = str(key).replace("_", " ").replace("-", " ").capitalize() if str(key).islower() else str(key)
            name = f"{path} · {title}" if path else title
            if key not in new:
                yield f"− {name}"
            elif key not in old:
                yield f"+ {name}"
            else:
                yield from differences(old[key], new[key], name)
    else:
        yield f"{path}    {display(old)} → {display(new)}"


def impact(profile, catalog, cancelled=None):
    stats = overview(profile.hive, catalog)
    matches = []
    for combo in catalog.data.combos:
        if cancelled and cancelled.is_set():
            raise CancelledError
        slots = placement(profile.hive, combo)
        if slots and all(reason == "Matches" for _, reason in slots):
            matches.append(combo.name)
    return {
        "Possible matches": dict.fromkeys(matches, True),
        "Confirmed layouts": {catalog.combos[k].name: len(s.active) for k, s in profile.combos.items() if s.active},
        "Ability sources": dict(stats["Ability sources"]),
        "Passive sources": dict(stats["Passive sources"]),
        "Gifted bonuses": dict(stats["Gifted hive bonuses"]),
        "Amulet warnings": range_warnings(profile.amulets, catalog) if profile.amulets else []
    }


def preview_update(profile, current, raw, cancelled=None):
    package = Package.from_json(raw)
    if current.version == package.version:
        raise CatalogError("Choose a different catalog.")
    candidate = profile.for_catalog(package)
    before = json.loads(current.to_json())
    after = json.loads(package.to_json())
    del before["version"], after["version"]
    edits = list(differences(before, after))
    old = impact(profile, current, cancelled)
    new = impact(candidate, package, cancelled)
    effects = list(differences(old, new))
    return package, edits, effects
