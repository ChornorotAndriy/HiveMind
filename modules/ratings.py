# Scores two amulets for your hive and explains the result.
# Оценивает два амулета для выбранного улья и объясняет результат.
from dataclasses import dataclass

from .analysis import compare, comparison_keys, overview, parse_stats, range_warnings, tier_ranges


PASSIVE_COLORS = {"pop star": "blue", "scorching star": "red", "gummy star": "white"}
SOURCES = {"pop star": "Blue Boost", "scorching star": "Red Boost", "gummy star": "Gumdrop Barrage",
           "blue bomb pollen": "Blue Bomb", "red bomb pollen": "Red Bomb", "buzz bomb pollen": "Buzz Bomb",
           "flame pollen": "Flame", "bubble pollen": "Summon Frog", "mark ability pollen": "Pollen Mark",
           "critical power": "Focus"}


@dataclass
class Rating:
    verdict: str
    reasons: list[str]
    scores: tuple[float, float] | None
    details: list
    warnings: list[str]


def importance(key, profile, stats, active, priority, catalog):
    name = key.name
    color = PASSIVE_COLORS.get(name, key.scope)
    weight = 2 if key.unit == "passive" else 1
    why = []
    if color:
        count = stats["Colors"][color.title()]
        if color == profile.goal.lower():
            weight += 2
            why.append(f"{profile.goal} goal")
        if count:
            weight += count / stats["Bees"]
            why.append(f"{count} {color} bees")
    source = SOURCES.get(name)
    if source and stats["Ability sources"][source]:
        weight += .5
        why.append(f"{stats['Ability sources'][source]} × {source}")
    if name == "bee ability rate" and stats["Ability sources"]:
        weight += .5
        why.append("Confirmed ability sources")
    if active and (name == "bee ability rate" or source in active):
        weight += .5
        why.append("Active combo sources")
    if priority == "Quests":
        for quest, goal in profile.pending_goals():
            field = catalog.fields[goal.field].name.lower() if goal.field else ""
            if ((field and name == f"{field} pollen") or (goal.color and color == goal.color.lower())
                    or (goal.kind == "Goo" and name in ("goo", "gummy star"))
                    or (name == "pollen" and goal.kind == "Pollen")):
                weight += 1
                why.append(quest.name)
                break
    elif ((priority == "Conversion" and ("convert" in name or "conversion" in name))
          or (priority == "Combat" and any(x in name for x in ("attack", "critical", "defense", "respawn", "star saw")))
          or (priority == "Gathering" and ("pollen" in name or name in ("capacity", "goo")))):
        weight += 2
        why.append(priority)
    if not why:
        if key.unit == "passive":
            why.append("Adds a passive effect")
        elif "convert" in name or "conversion" in name:
            why.append("Pollen conversion")
        elif name == "capacity":
            why.append("More room for pollen")
        elif "pollen" in name:
            why.append("Pollen collection")
        elif "attack" in name or "critical" in name:
            why.append("Combat damage")
        else:
            why.append("Base weight")
    return weight, " · ".join(why)


def utility(value, bounds, key):
    if value is None:
        return 0
    if key.unit == "passive":
        return 1
    low, high = min(s.min for s in bounds), max(s.max for s in bounds)
    if low == high:
        return 1
    number = float(value[0])
    if key.name == "monster respawn time":
        number = -number
    return max(0, min(1, (number - low) / (high - low)))


def evaluate(profile, catalog, hive=None, priority=None):
    pair = profile.amulets
    current, proposed = pair.side("Current"), pair.side("New")
    old, new = parse_stats(current.stats), parse_stats(proposed.stats)
    note, rows = compare(pair)
    warnings = range_warnings(pair, catalog)
    pinned = pair.pinned.strip().casefold()
    different = current.family != proposed.family
    lost = pair.complete and not different and any(k.unit == "passive" and k.name == pinned and k not in new for k in old)
    if different or not pair.complete:
        warnings.insert(0, note.split(" · ", 1)[1])
    elif pinned and not any(k.unit == "passive" and k.name == pinned for k in old.keys() | new.keys()):
        warnings.append(f"Check pinned passive · {pair.pinned} is missing from both cards.")

    hive = hive or profile.hive
    stats = overview(hive, catalog)
    active = set()
    for state in profile.checked_combos(hive, catalog).values():
        for positions in state.active:
            for i in positions:
                bee = hive.cells[i].bee
                active.update(catalog.traits[bee.species].abilities_for(bee))

    limits = [tier_ranges(item, catalog) for item in (current, proposed)]
    values = []
    for key, row in zip(comparison_keys(old, new), rows):
        bounds = limits[0].get(key, []) + limits[1].get(key, [])
        if any(s.source for s in bounds):
            source = next(s.source for s in bounds if s.source)
            values.append((row, 0, 0, 0, f"Reported only · excluded from score · {source}"))
        elif warnings:
            values.append((row, 0, 0, 0, "Check both cards" if not different else "Separate equipment slots"))
        else:
            weight, why = importance(key, profile, stats, active, priority or profile.priority, catalog)
            a, b = [utility(side.get(key), bounds, key) for side in (old, new)]
            values.append((row, weight, a, b, why))
    total = sum(v[1] for v in values)
    reasons = [f"You would lose your pinned {pair.pinned.strip()} passive."] if lost else []
    if not total:
        if not warnings:
            warnings.append("No confirmed criteria are available for scoring.")
        reasons.extend([warnings[0], "Check the original stats before choosing."])
        return Rating("Needs Review", reasons[:2], None,
                      [(*row, why) for row, _, _, _, why in values], warnings)

    details, changes = [], []
    left = right = 0
    for row, weight, a, b, why in values:
        x, y = 100 * weight * a / total, 100 * weight * b / total
        left += x
        right += y
        if weight:
            why += f"   ·   {x:.1f} → {y:.1f} pts"
        details.append((*row, why))
        if x != y and not (lost and row[0].split(":")[-1].strip().casefold() == pinned):
            if row[0] == "—":
                effect = "Gain " + row[1].removeprefix("Passive: ")
            elif row[1] == "—":
                effect = "Lose " + row[0].removeprefix("Passive: ")
            else:
                effect = f"{row[0]} → {row[1]}"
            changes.append((abs(y - x), f"{effect}   ·   {y - x:+.1f} pts"))
    delta = round(right - left, 10)
    if lost:
        verdict = "Keep Current"
    elif not delta or abs(delta) < pair.threshold:
        verdict = "Nearly Equal"
    else:
        verdict = "Choose New" if delta > 0 else "Keep Current"
    reasons.extend(reason for _, reason in sorted(changes, reverse=True))
    if not changes:
        reasons.append("Both cards have the same scored benefits." if not delta else "No other scored benefit changed.")
    reasons.append(f"Gap of {abs(delta):.1f} pts   ·   close below {pair.threshold} pts")
    return Rating(verdict, reasons[:2], (left, right), details, warnings)
