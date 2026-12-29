import re
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal

from .catalog import axial
from .models import BUNDLED


def amount(text: str):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([KMBT]?)", text.strip().upper())
    if not match:
        raise ValueError("Enter a whole amount or use K, M, B or T, for example 1.25B.")
    value, unit = match.groups()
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


def overview(hive, catalog=BUNDLED):
    bees = [cell.bee for cell in hive.cells if cell.bee]
    gifted = [b.species for b in bees if b.gifted]
    levels = [b.level for b in bees if b.level is not None]
    return {
        "Bees": len(bees),
        "Gifted": len(gifted),
        "Avg. level": f"{sum(levels) / len(levels):.1f}" if levels else "—",
        "Known levels": f"{len(levels)} / {len(bees)}",
        "Unique Gifted": len(set(gifted)),
        "Not visible": sum(c.state == "Not visible" for c in hive.cells),
        "Colors": Counter(catalog.bees[b.species].color for b in bees),
        "Rarity": Counter(catalog.bees[b.species].rarity for b in bees),
        "Species": Counter(catalog.bees[b.species].name for b in bees),
        "Ability sources": Counter(name for b in bees for name in catalog.traits[b.species].abilities_for(b)),
        "Passive sources": Counter(name for b in bees for name in catalog.traits[b.species].passives),
        "Gifted hive bonuses": Counter(f"{catalog.bees[key].name} · {bonus.display()}"
                                       for key in dict.fromkeys(gifted) for bonus in catalog.traits[key].gifted_bonus)
    }


def placement(hive, combo):
    positions = {axial(i): i for i in range(len(hive.cells))}
    best, score = [], -1
    for q, r in positions:
        pattern = [(q + c.q, r + c.r) for c in combo.cells]
        if not all(pos in positions for pos in pattern):
            continue
        candidate = []
        for req, pos in zip(combo.cells, pattern):
            i = positions[pos]
            cell = hive.cells[i]
            bee = cell.bee
            if cell.state == "Locked":
                break
            if not bee or bee.species != req.bee:
                reason = "Not visible" if cell.state == "Not visible" else "Missing bee"
            elif req.gifted and not bee.gifted:
                reason = "Gifted unknown" if bee.gifted is None else "Needs Gifted"
            elif combo.mutation and bee.mutation != combo.mutation:
                reason = "Mutation unknown" if bee.mutation == "Unknown" else "Check mutation"
            else:
                reason = "Matches"
            candidate.append((i, reason))
        else:
            value = sum(3 if why == "Matches" else 0 if why in ("Not visible", "Missing bee") else 1
                        for i, why in candidate)
            if value > score:
                best, score = candidate, value
    return best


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
