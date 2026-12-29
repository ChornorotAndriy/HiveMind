import re
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, localcontext

from .matches import layouts
from .models import BUNDLED


def amount(text: str):
    text = text.strip().upper().replace("\u00a0", " ").replace("\u202f", " ")
    if re.fullmatch(r"\d{1,3}([, ])\d{3}(?:\1\d{3})*", text):
        text = text.replace(",", "").replace(" ", "")
    if "," in text:
        raise ValueError("Check the separator. Use 1.25B for decimals or 1 250 000 for a whole number.")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([KMBT]?)", text)
    if not match:
        raise ValueError("Enter a whole amount or use K, M, B or T, for example 1.25B.")
    value, unit = match.groups()
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, len(value) + 12)
        result = Decimal(value) * 1000 ** (" KMBT".index(unit or " "))
    if result != int(result):
        raise ValueError("The amount must be a whole number.")
    return int(result)


def short(value):
    if value is None:
        return "—"
    for unit, n in (("T", 12), ("B", 9), ("M", 6), ("K", 3)):
        if value >= 10 ** n:
            return f"{value / (10 ** n):.2f}".rstrip("0").rstrip(".") + unit
    return f"{value:.2f}".rstrip("0").rstrip(".")


def honey_stats(entries, period, now=None):
    today = (now or datetime.now()).date()
    week = period == "7 days"
    if period == "Session" and entries:
        latest = max(entries, key=lambda e: e.hour).session
        entries = [e for e in entries if e.session == latest]
    else:
        days = 7 if week else 1
        entries = [e for e in entries if 0 <= (today - e.hour.astimezone().date()).days < days]

    total = sum(e.honey for e in entries)
    minutes = sum(e.minutes for e in entries)
    values = Counter()
    for entry in entries:
        key = entry.hour.astimezone().date() if week else int(entry.hour.timestamp() // 3600)
        values[key] += entry.honey

    points = []
    if values:
        if week:
            keys = [today - timedelta(days=i) for i in reversed(range(7))]
        else:
            keys = range(min(values), max(values) + 1)
            if len(keys) > 168:
                keys = sorted(values)
        for k in keys:
            step = timedelta(days=1) if week else 1
            sample = [values[k - step * i] for i in range(3) if k - step * i in values]
            label = k.strftime("%d %b") if week else datetime.fromtimestamp(k * 3600).strftime("%H:%M")
            points.append((label, values.get(k), sum(sample) / len(sample) if sample else None))
    return total, minutes, total * 60 / minutes if minutes else None, points


def sources(hive, catalog=BUNDLED):
    groups = {key: {} for key in ("Colors", "Rarity", "Species", "Levels", "Gifted status",
                                  "Ability sources", "Passive sources", "Gifted hive bonuses", "Unknown details")}

    def add(group, key):
        groups[group].setdefault(key, []).append(i)

    for i, cell in enumerate(hive.cells):
        bee = cell.bee
        if cell.state == "Not visible":
            add("Unknown details", "Not visible")
        if not bee:
            continue
        data, traits = catalog.bees[bee.species], catalog.traits[bee.species]
        add("Colors", data.color)
        add("Rarity", data.rarity)
        add("Species", data.name)
        add("Levels", str(bee.level or "Unknown"))
        add("Gifted status", {True: "Gifted", False: "Standard", None: "Unknown"}[bee.gifted])
        for name, value in (("Level", bee.level), ("Gifted", bee.gifted),
                            ("Mutation", bee.mutation), ("Beequip", bee.beequip)):
            if value is None or str(value).casefold() == "unknown":
                add("Unknown details", name)
        for name in traits.abilities_for(bee):
            add("Ability sources", name)
        for name in traits.passives:
            add("Passive sources", name)
        if bee.gifted:
            for bonus in traits.gifted_bonus:
                add("Gifted hive bonuses", f"{data.name} · {bonus.display()}")
    return groups


def overview(hive, catalog=BUNDLED, groups=None):
    groups = groups if groups is not None else sources(hive, catalog)
    bees = [cell.bee for cell in hive.cells if cell.bee]
    gifted = [b.species for b in bees if b.gifted]
    levels = [b.level for b in bees if b.level is not None]
    stats = {
        "Bees": len(bees),
        "Gifted": len(gifted),
        "Avg. level": f"{sum(levels) / len(levels):.1f}" if levels else "—",
        "Known levels": f"{len(levels)} / {len(bees)}",
        "Unique Gifted": len(set(gifted)),
        "Not visible": sum(c.state == "Not visible" for c in hive.cells)
    }
    for group, values in groups.items():
        stats[group] = Counter({name: 1 if group == "Gifted hive bonuses" else len(items)
                                for name, items in values.items()})
    return stats


def hive_type(stats):
    total = stats["Bees"] + stats["Not visible"]
    if not stats["Bees"]:
        return "Hive type unknown · add bees to estimate the color balance."
    for color in ("Blue", "Red"):
        count = stats["Colors"][color]
        if count * 2 > total:
            return f"Likely {color} · {count} of {total} occupied or hidden cells are {color.lower()}."
    if stats["Not visible"] or not stats["Colors"]["Blue"] or not stats["Colors"]["Red"]:
        return "Uncertain · no confirmed red or blue majority. Colorless bees alone cannot identify a white build."
    return "Possibly mixed · both colors are present, with no red or blue majority."


def placement(hive, combo):
    options = layouts(hive, combo)
    if not options:
        return []
    return list(zip(options[0].positions, options[0].reasons))


def swap_plan(before, after):
    current = [cell.bee.id if cell.bee else None for cell in before.cells]
    target = [cell.bee.id if cell.bee else None for cell in after.cells]
    if Counter(current) != Counter(target):
        return None
    steps = []
    for i, wanted in enumerate(target):
        if current[i] == wanted:
            continue
        j = current.index(wanted)
        if not wanted or not current[i] or before.cells[i].fixed or before.cells[j].fixed:
            raise ValueError("Swaps require two occupied, unlocked positions.")
        steps.append((i, j))
        current[i], current[j] = current[j], current[i]
    return steps


def parse_stats(text: str):
    stats = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([+×x-]?)(\d+(?:[.,]\d+)?)(%?)\s+(.+)", line.strip())
        if match:
            sign, raw, percent, label = match.groups()
            unit = "×" if sign in ("x", "×") else percent or "+"
            value = Decimal(raw.replace(",", ".")) * (-1 if sign == "-" else 1)
        elif line.strip().casefold().startswith("passive:"):
            unit, value, label = "passive", 1, line.split(":", 1)[1].strip()
        else:
            raise ValueError(f"Check this line: {line.strip()}. Use +10% Blue Pollen or Passive: Pop Star.")
        key = (label.strip().casefold(), unit)
        if key in stats or not key[0]:
            raise ValueError(f"Missing or repeated stat: {label}")
        stats[key] = (value, line.strip())
    if not stats:
        raise ValueError("Enter at least one line for each amulet.")
    return stats


def compare(pair):
    old, new = parse_stats(pair.current), parse_stats(pair.proposed)
    rows = []
    lost = False
    for key in sorted(old.keys() | new.keys(), key=lambda k: (k[1] != "passive", k)):
        name, unit = key
        a, b = old.get(key), new.get(key)
        if not a or not b:
            delta = ("Gained" if b else "Lost") if pair.complete else "Unknown"
            if not b and unit == "passive" and name == pair.pinned.strip().casefold():
                lost = True
        elif unit == "passive":
            delta = "Unchanged"
        else:
            diff = b[0] - a[0]
            delta = f"{diff:+f}" + {"%": " pp", "×": "×", "+": ""}[unit]
        rows.append((a[1] if a else "—", b[1] if b else "—", delta))
    if not pair.complete:
        note = "Needs Review · The comparison is incomplete."
    elif lost:
        note = f"Keep Current · You would lose your pinned {pair.pinned} passive."
    else:
        note = "Needs Review · Compare the changes before choosing. No score is assumed."
    return note, rows


def range_warnings(pair, catalog):
    units = {"percent": "%", "multiplier": "×", "flat": "+"}
    bounds = {}
    for tier in catalog.book.amulets:
        if tier.name == pair.family:
            for stat in tier.ranges:
                key = (stat.stat.casefold(), units[stat.unit])
                bounds.setdefault(key, []).append((Decimal(str(stat.min)), Decimal(str(stat.max))))
    warnings = []
    for role, text in (("Current", pair.current), ("New", pair.proposed)):
        for key, (value, raw) in parse_stats(text).items():
            if key in bounds and not any(low <= value <= high for low, high in bounds[key]):
                warnings.append(f"{role} · {raw} is outside all reported {pair.family} ranges.")
    return warnings
