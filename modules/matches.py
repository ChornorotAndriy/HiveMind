# Finds bee arrangements that match a combo or rune.
# Ищет расстановки пчёл, которые подходят для комбо или руны.
from dataclasses import dataclass
from functools import lru_cache

from .catalog import axial


@dataclass(frozen=True)
class Layout:
    positions: tuple[int, ...]
    reasons: tuple[str, ...]
    status: str


def shape(combo):
    left = min(c.q for c in combo.cells)
    top = min(c.r for c in combo.cells)
    return tuple(sorted((c.q - left, c.r - top) for c in combo.cells))


@lru_cache(maxsize=512)
def translations(size, offsets):
    board = {axial(i): i for i in range(size)}
    result = []
    for q, r in board:
        positions = tuple(board.get((q + x, r + y)) for x, y in offsets)
        if None not in positions:
            result.append(positions)
    return result


def reason(cell, req, mutation):
    bee = cell.bee
    if cell.state == "Not visible":
        return "Not visible"
    if not bee or bee.species != req.bee:
        return "Missing bee"
    if req.gifted and bee.gifted is False:
        return "Needs Gifted"
    if mutation and bee.mutation.casefold() not in ("unknown", mutation.casefold()):
        return "Check mutation"
    if req.gifted and bee.gifted is None and mutation and bee.mutation.casefold() == "unknown":
        return "Gifted and mutation unknown"
    if req.gifted and bee.gifted is None:
        return "Gifted unknown"
    if mutation and bee.mutation.casefold() == "unknown":
        return "Mutation unknown"
    return "Matches"


def layouts(hive, combo):
    """Keep every possible translation, or one closest example when none fit."""
    offsets = tuple((req.q, req.r) for req in combo.cells)
    found = []
    best, score = None, (-1, -1)
    for positions in translations(len(hive.cells), offsets):
        if any(hive.cells[i].state == "Locked" for i in positions):
            continue
        reasons = tuple(reason(hive.cells[i], req, combo.mutation)
                        for i, req in zip(positions, combo.cells))
        hits = reasons.count("Matches")
        if hits == len(positions):
            found.append(Layout(positions, reasons, "Match"))
        elif not any(s in ("Missing bee", "Needs Gifted", "Check mutation") for s in reasons):
            found.append(Layout(positions, reasons, "Needs review"))
        elif not found:
            value = hits, -reasons.count("Missing bee")
            if value > score:
                best, score = Layout(positions, reasons, "No match"), value
    if found:
        return sorted(found, key=lambda item: -item.reasons.count("Matches"))
    return [best] if best else []


def scan(hive, catalog):
    return {key: layouts(hive, combo) for key, combo in catalog.combos.items()}


def conflicts(results, key, selected):
    if selected.status != "Match":
        return []
    return [(other, option.positions) for other, items in results.items() for option in items
            if option.status == "Match" and (other, option.positions) != (key, selected.positions)
            and not set(selected.positions).isdisjoint(option.positions)]


def filter_combos(profile, catalog, results, mode, query="", pattern=None):
    needed = {goal.combo for _, goal in profile.pending_goals()}
    reserved = {i for state in profile.combos.values() for positions in state.active for i in positions}
    for key, combo in catalog.combos.items():
        if pattern and shape(combo) != pattern:
            continue
        change = catalog.revisions.get(key)
        terms = [combo.name, combo.reward, combo.mutation or "", (change.alias or "") if change else ""]
        terms.extend(catalog.bees[c.bee].name for c in combo.cells)
        if query.strip().casefold() not in " ".join(terms).casefold():
            continue
        state = profile.combos.get(key)
        items = results[key]
        selected = next(iter(state.active), None) if state else None
        status = "Active" if selected else items[0].status if items else "No match"
        if mode == "Active" and not (state and state.active):
            continue
        if mode in ("Can Form", "Needs Review"):
            status = "Match" if mode == "Can Form" else "Needs review"
            selected = next((p.positions for p in items if p.status == status
                             and (mode == "Needs Review" or reserved.isdisjoint(p.positions))), None)
            if not selected:
                continue
        if mode == "Missing Requirements" and status != "No match":
            continue
        if mode == "Undiscovered" and not (state and state.discovered is False):
            continue
        if mode == "For Quest" and key not in needed:
            continue
        yield key, status, selected


def rune_access(hive, field, rune):
    count = sum(bool(c.bee) for c in hive.cells)
    missing = max(0, field.bees - count)
    gate = f"{missing} more confirmed bees needed" if missing else "Bee requirement met"
    gate = f"{gate} ({count}/{field.bees})" if field.bees else "No bee gate"
    badge = f"Reported badge for this type · {rune.badge}+" if rune.badge else "No badge listed"
    return f"{gate}   ·   {badge}   ·   " + ("Can reroll" if rune.reroll else "Fixed shape")


def fits(hive, combo, positions):
    offsets = tuple((req.q, req.r) for req in combo.cells)
    return (tuple(positions) in translations(len(hive.cells), offsets)
            and all(reason(hive.cells[i], req, combo.mutation) == "Matches"
                    for i, req in zip(positions, combo.cells)))


def quest_conflicts(profile, catalog, after, before=None):
    before = before or profile.hive
    warnings = []
    for quest, goal in profile.pending_goals():
        if not goal.combo:
            continue
        combo = catalog.combos[goal.combo]
        state = profile.combos.get(goal.combo)
        active = state.active if state else []
        positions = next((p for p in active if fits(before, combo, p) and not fits(after, combo, p)), None)
        if not positions:
            positions = next((p.positions for p in layouts(before, combo) if p.status == "Match"), None)
            if not positions or any(p.status == "Match" for p in layouts(after, combo)):
                continue
        warnings.append((f"{quest.npc} · {quest.name} · {combo.name} · {goal.title} · {goal.remaining}", positions))
    return warnings
