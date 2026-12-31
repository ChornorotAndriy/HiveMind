# Calculates hive stats, honey earnings and differences between amulets.
# Считает показатели улья, добычу мёда и разницу между амулетами.
import re
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from typing import NamedTuple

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


class StatKey(NamedTuple):
    name: str
    unit: str
    condition: str = ""

    @property
    def scope(self):
        for color in ("blue", "red", "white", "colorless"):
            if color in self.name.split():
                return color
        return ""


def parse_stats(text: str):
    stats = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([+×xX-]?)(\d+(?:[.,]\d+)?)(%?)\s+(.+)", line.strip())
        if match:
            sign, raw, percent, label = match.groups()
            unit = "×" if sign in ("x", "X", "×") else percent or "+"
            if unit == "×" and percent:
                raise ValueError("Use either a multiplier or a percentage.")
            value = Decimal(raw.replace(",", ".")) * (-1 if sign == "-" else 1)
        elif line.strip().casefold().startswith("passive:"):
            unit, value, label = "passive", 1, line.split(":", 1)[1].strip()
        else:
            raise ValueError(f"Check this line: {line.strip()}. Use +10% Blue Pollen or Passive: Pop Star.")
        name, _, condition = " ".join(label.casefold().split()).partition("[")
        key = StatKey(name.strip(), unit, condition.rstrip("]").strip())
        if key in stats or not key.name:
            raise ValueError(f"Missing or repeated stat: {label}")
        stats[key] = (value, line.strip())
    if not stats:
        raise ValueError("Enter at least one line for each amulet.")
    return stats


def comparison_keys(old, new):
    return sorted(old.keys() | new.keys(), key=lambda k: (k.unit != "passive", k in new, k in old, k))


def compare(pair):
    old, new = parse_stats(pair.current), parse_stats(pair.proposed)
    rows = []
    lost = False
    for key in comparison_keys(old, new):
        name, unit = key.name, key.unit
        a, b = old.get(key), new.get(key)
        if pair.proposed_family and pair.proposed_family != pair.family:
            delta = "Separate"
        elif not a or not b:
            delta = ("Gained" if b else "Lost") if pair.complete else "Unknown"
            if not b and unit == "passive" and name == pair.pinned.strip().casefold():
                lost = True
        elif unit == "passive":
            delta = "Unchanged"
        else:
            diff = b[0] - a[0]
            delta = f"{diff:+f}" + {"%": " pp", "×": "×", "+": ""}[unit] if diff else "Unchanged"
        rows.append((a[1] if a else "—", b[1] if b else "—", delta))
    if pair.proposed_family and pair.proposed_family != pair.family:
        note = "Needs Review · Different families can be equipped together."
    elif not pair.complete:
        note = "Needs Review · The comparison is incomplete."
    elif lost:
        note = f"Keep Current · You would lose your pinned {pair.pinned} passive."
    else:
        note = "Needs Review · Compare the changes before choosing. No score is assumed."
    return note, rows


def stat_names(stat):
    if stat.stat == "Red/Colorless/Blue Bee Attack":
        return ("Red Bee Attack", "Colorless Bee Attack", "Blue Bee Attack")
    return (stat.stat,)


def tier_ranges(item, catalog):
    units = {"percent": "%", "multiplier": "×", "flat": "+"}
    bounds = {}
    for tier in catalog.book.amulets:
        if tier.name != item.family or (item.tier and tier.tier != item.tier):
            continue
        for stat in tier.ranges:
            for name in stat_names(stat):
                key = StatKey(name.casefold(), units[stat.unit])
                bounds.setdefault(key, []).append(stat)
        for name in tier.passives:
            bounds[StatKey(name.casefold(), "passive")] = []
    return bounds


def in_range(key, value, bounds):
    if key.name == "monster respawn time":
        value = -value
    return key in bounds and (key.unit == "passive" or any(
        Decimal(str(s.min)) <= value <= Decimal(str(s.max)) for s in bounds[key]))


def card_warnings(item, stats, bounds, catalog, complete):
    warnings = []
    count = sum(k.unit == "passive" for k in stats)
    if item.family == "Star":
        if item.tier == "Diamond" and count > 1:
            warnings.append("Diamond Star allows at most one passive.")
        elif count > 2 or (item.tier == "Supreme" and not count and complete):
            warnings.append("Supreme Star needs one or two passives.")
    for key, (value, raw) in stats.items():
        if key not in bounds:
            warnings.append(f"{raw} has no matching entry for {item.name}.")
        elif not in_range(key, value, bounds):
            warnings.append(f"{raw} is outside the reported range for {item.name}.")
    if not item.tier and not warnings and len(stats) > 1:
        tiers = [t.tier for t in catalog.book.amulets if t.name == item.family and t.tier]
        for tier in tiers:
            if item.family == "Star" and tier == "Diamond" and count > 1:
                continue
            limits = tier_ranges(item.model_copy(update={"tier": tier}), catalog)
            if all(in_range(key, value, limits) for key, (value, _) in stats.items()):
                break
        else:
            if tiers:
                warnings.append(f"No single {item.family} tier matches all these stats. Check the tier and values.")
    return warnings


def range_warnings(pair, catalog):
    warnings = []
    for role in ("Current", "New"):
        item = pair.side(role)
        errors = card_warnings(item, parse_stats(item.stats), tier_ranges(item, catalog), catalog, pair.complete)
        warnings.extend(f"{role} · {error}" for error in errors)
    return warnings


def equipped_stats(profile, catalog):
    for item in profile.equipped_amulets.values():
        bounds = tier_ranges(item, catalog)
        stats = parse_stats(item.stats)
        if card_warnings(item, stats, bounds, catalog, True):
            continue
        for key, (value, raw) in stats.items():
            if not any(s.source for s in bounds[key]):
                yield item, key, value, raw
