# Plans bee swaps and checks how they affect combos and quests.
# Планирует перестановки пчёл и проверяет их влияние на комбо и квесты.
from collections import Counter
from concurrent.futures import CancelledError
from dataclasses import dataclass, field
from itertools import permutations
from time import monotonic

from pydantic import Field

from .analysis import overview, swap_plan
from .matches import fits, reason, scan, shape, translations
from .models import Hive, Record
from .ratings import evaluate


MODES = ("My Bees Only", "Discover for Quest", "Keep Active Combos", "Match Rune")


class Plan(Record):
    start: Hive
    steps: list[tuple[int, int]]
    target: str | None = None
    positions: tuple[int, ...] = ()
    mode: str = MODES[0]
    required: tuple[str, ...] = ()
    done: int = Field(default=0, ge=0)
    returning: bool = False
    paused: bool = False

    def apply(self, hive, index):
        a, b = self.steps[index]
        if a == b or not (0 <= a < len(hive.cells) and 0 <= b < len(hive.cells)):
            raise ValueError("Invalid swap positions.")
        hive.swap(a, b)

    def at(self, count):
        if not 0 <= count <= len(self.steps):
            raise ValueError("Invalid step number.")
        hive = self.start.model_copy(deep=True)
        for index in range(count):
            self.apply(hive, index)
        return hive

    def reverse(self, count):
        return Plan(start=self.at(count), steps=self.steps[:count][::-1], target=self.target,
                    mode=self.mode, required=self.required, returning=True)


def active_layouts(profile):
    return [(key, positions) for key, state in profile.combos.items() for positions in state.active]


def verify(plan, profile, catalog):
    hive = plan.at(plan.done)
    if plan.paused or hive != profile.hive:
        raise ValueError("Hive changed. Recalculate the plan.")
    locked = [(key, p) for key, p in active_layouts(profile) if key in plan.required]
    if set(plan.required) != {key for key, _ in locked}:
        raise ValueError("A required combo is no longer active.")
    for index in range(plan.done, len(plan.steps)):
        plan.apply(hive, index)
        if any(not fits(hive, catalog.combos[key], p) for key, p in locked):
            raise ValueError("This step breaks a required combo.")
    if plan.target and not plan.returning:
        if plan.target not in catalog.combos or not fits(hive, catalog.combos[plan.target], plan.positions):
            raise ValueError("The plan does not form the requested combo.")
        for key, p in locked:
            if (key, p) != (plan.target, plan.positions) and not set(p).isdisjoint(plan.positions):
                raise ValueError("A required combo uses the same bees.")
    return hive


def recalculate(plan, profile, catalog, back=False):
    if back:
        goal = plan.start
    elif profile.hive == plan.at(plan.done):
        resumed = plan.model_copy(update={"paused": False})
        verify(resumed, profile, catalog)
        return resumed
    else:
        goal = plan.at(len(plan.steps))
    swaps = swap_plan(profile.hive, goal)
    if swaps is None:
        raise ValueError("The bees have changed. Check your hive and create a new plan.")
    if not swaps:
        raise ValueError("These bees are already in the requested positions.")
    updated = Plan(start=profile.hive, steps=swaps, required=plan.required, mode=plan.mode,
                   returning=back or plan.returning, target=plan.target, positions=() if back else plan.positions)
    verify(updated, profile, catalog)
    return updated


def cost_text(count, stock, returning=False):
    text = f"Swaps   {count}"
    if not returning:
        text += f"     Return   {count}     Total   {2 * count}"
    if stock is None:
        return text + "     Stock unknown"
    text += f"     Available   {stock}"
    if stock < count:
        text += f"     Unavailable · Missing   {count - stock} Slot-Swapper" + ("s" if count - stock > 1 else "")
    elif not returning and stock < count * 2:
        text += f"     Missing for round trip   {2 * count - stock}"
    return text


def matching_keys(hive, catalog):
    return {key for key, items in scan(hive, catalog).items() if items and items[0].status == "Match"}


def draft_steps(saved, draft):
    for old, new in zip(saved.cells, draft.cells):
        if old.fixed and (old.bee and old.bee.id) != (new.bee and new.bee.id):
            raise ValueError("Unlock fixed positions in the saved hive first.")
    remaining = {cell.bee.id for cell in draft.cells if cell.bee}
    if any(c.bee and c.bee.protected and c.bee.id not in remaining for c in saved.cells):
        raise ValueError("Remove protection in the saved hive before replacing this bee.")
    steps = swap_plan(saved, draft)
    if steps is None:
        return None
    copy = saved.model_copy(deep=True)
    for a, b in steps:
        copy.swap(a, b)
    return steps if copy == draft else None


def compare_hives(profile, after, catalog):
    before = profile.hive
    old, new = overview(before, catalog), overview(after, catalog)
    lines = [f"{key}   {old[key]} → {new[key]}" for key in ("Bees", "Avg. level", "Gifted", "Unique Gifted")]
    original = {c.bee.id: c.bee for c in before.cells if c.bee}
    remaining = {c.bee.id for c in after.cells if c.bee}
    moved = sum(1 for a, b in zip(before.cells, after.cells)
                if a.bee and a.bee.id in remaining and (not b.bee or b.bee.id != a.bee.id))
    lines.append(f"Bees moved   {moved}")
    for old_cell, new_cell in zip(before.cells, after.cells):
        a, b = old_cell.bee, new_cell.bee
        if a and b and a.id not in remaining and b.id not in original:
            lines.append(f"Replacement   {catalog.bees[a.species].name} → {catalog.bees[b.species].name}")
    for cell in after.cells:
        bee = cell.bee
        if not bee or bee.id not in original:
            continue
        prior = original[bee.id]
        for prop in ("level", "gifted", "mutation", "beequip", "protected"):
            a, b = getattr(prior, prop), getattr(bee, prop)
            if a != b:
                lines.append(f"{catalog.bees[bee.species].name} · {prop.title()}   "
                             f"{a if a is not None else '?'} → {b if b is not None else '?'}")
    fixed = sum(c.fixed for c in before.cells), sum(c.fixed for c in after.cells)
    if fixed[0] != fixed[1]:
        lines.append(f"Fixed positions   {fixed[0]} → {fixed[1]}")
    for group in ("Species", "Levels", "Ability sources", "Passive sources", "Gifted hive bonuses"):
        changes = [f"{name}   {old[group][name]} → {new[group][name]}"
                   for name in sorted(old[group].keys() | new[group].keys()) if old[group][name] != new[group][name]]
        lines.extend(["", group, *changes] if changes else [f"{group}   Unchanged"])
    had, now = matching_keys(before, catalog), matching_keys(after, catalog)
    lost = [catalog.combos[k].name for k, p in active_layouts(profile) if not fits(after, catalog.combos[k], p)]
    lines.extend(["", f"Matching combos   {len(had)} → {len(now)}",
                  "Active layouts broken   " + (", ".join(lost) or "None")])
    for title, keys in (("New matches", now - had), ("Lost matches", had - now)):
        if keys:
            lines.append(title + "   " + ", ".join(sorted(catalog.combos[k].name for k in keys)))
    for quest, goal in profile.pending_goals():
        if goal.combo and (goal.combo in had ^ now or catalog.combos[goal.combo].name in lost):
            status = "Match available" if goal.combo in now else "No match"
            lines.append(f"{quest.npc} · {quest.name} · {goal.title} · {status} · {goal.remaining}")
    for item in profile.equipped_amulets.values():
        lines.extend(["", f"Equipped {item.name} · Unchanged", item.stats])
    if profile.amulets:
        for label, hive in (("Current", before), ("After Swaps", after)):
            rating = evaluate(profile, catalog, hive)
            points = f"   {rating.scores[0]:.1f} vs {rating.scores[1]:.1f} pts" if rating.scores else ""
            lines.append(f"{label} · {rating.verdict}{points}")
    return lines


@dataclass
class Option:
    plan: Plan
    lost: list[str]
    added: set[str]
    conflicts: list[str]


@dataclass
class Search:
    options: list[Option] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    incomplete: bool = False


def missing_requirements(hive, combo):
    available = {i for i, cell in enumerate(hive.cells) if cell.bee}
    for req in sorted(combo.cells, key=lambda c: not c.gifted):
        suitable = next((i for i in available if reason(hive.cells[i], req, combo.mutation) == "Matches"), None)
        if suitable is None:
            yield req
        else:
            available.remove(suitable)


def missing_bees(hive, combo, catalog):
    missing = Counter()
    for req in missing_requirements(hive, combo):
        title = ("Gifted " if req.gifted else "") + catalog.bees[req.bee].name
        if combo.mutation:
            title += " · " + combo.mutation
        missing[title] += 1
    return [f"{count} × {title}" for title, count in missing.items()]


def assignments(domains, stop):
    order = sorted(range(len(domains)), key=lambda i: len(domains[i]))
    chosen = [None] * len(order)

    def visit(depth):
        if stop():
            return
        if depth == len(order):
            yield tuple(chosen)
            return
        i = order[depth]
        for source in domains[i]:
            if source in chosen:
                continue
            chosen[i] = source
            yield from visit(depth + 1)
            chosen[i] = None
            if stop():
                return

    yield from visit(0)


def arrange(size, destinations, sources):
    """Close each partial permutation independently, leaving unrelated bees in place."""
    current = list(range(size))
    steps = []
    for dest, source in zip(destinations, sources):
        index = current.index(source)
        if index != dest:
            steps.append((dest, index))
            current[dest], current[index] = current[index], current[dest]
    return steps


def find_plans(profile, catalog, key, mode=MODES[0], required=(), cancelled=None, progress=None, seconds=7):
    hive, stock = profile.hive, profile.swappers
    selected = catalog.combos[key]
    active = active_layouts(profile)
    if mode == "Keep Active Combos":
        required = tuple(k for k, state in profile.combos.items() if state.active)
    required = tuple(required)
    frozen = {i for i, cell in enumerate(hive.cells) if cell.fixed}
    protected = [(k, p) for k, p in active if k in required]
    for _, group in protected:
        frozen.update(group)
    result = Search()
    deadline = monotonic() + seconds

    def stop():
        if cancelled and cancelled.is_set():
            raise CancelledError
        if monotonic() >= deadline:
            result.incomplete = True
        return result.incomplete

    if mode == "Discover for Quest":
        if key in profile.combos and profile.combos[key].discovered:
            return Search(missing=["Already discovered. Use My Bees Only to rebuild this layout."])
        if not any(g.combo == key for _, g in profile.pending_goals()):
            return Search(missing=["Choose a combo linked to an unfinished quest objective."])
    targets = [selected]
    if mode == "Match Rune":
        targets = [c for c in catalog.data.combos if shape(c) == shape(selected)]
    occupied = {i for i, c in enumerate(hive.cells) if c.bee}
    work = []
    for combo in targets:
        if stop():
            return result
        missing = missing_bees(hive, combo, catalog)
        if missing:
            result.missing.append(f"{combo.name}   ·   " + ", ".join(missing))
            continue
        allowed = [{i for i in occupied if reason(hive.cells[i], req, combo.mutation) == "Matches"}
                   for req in combo.cells]
        offsets = tuple((c.q, c.r) for c in combo.cells)
        for positions in translations(len(hive.cells), offsets):
            if not occupied.issuperset(positions):
                continue
            if any((k, p) != (combo.id, positions) and not set(p).isdisjoint(positions) for k, p in protected):
                continue
            domains = []
            for dest, pool in zip(positions, allowed):
                usable = pool & {dest} if dest in frozen else pool - frozen
                if not usable:
                    break
                domains.append(sorted(usable, key=lambda i: (i != dest, i not in positions, i)))
            else:
                work.append((combo, positions, assignments(domains, stop)))
    if not work:
        if len(result.missing) < len(targets):
            result.missing.insert(0, "No layout fits the occupied cells. Check fixed positions and required combos.")
        return result

    active_cells = {i for _, group in active for i in group}
    possible = [c for c in catalog.data.combos if not missing_bees(hive, c, catalog)]

    def matches(board):
        return {c.id for c in possible if any(fits(board, c, p) for p in translations(
            len(board.cells), tuple((r.q, r.r) for r in c.cells)))}

    initial = matches(hive)
    best = []
    checked = 0

    def consider(combo, positions, steps):
        cost = len(steps)
        deficit = max(0, cost - stock) if stock is not None else 0
        if len(best) == 3 and (deficit, 0, cost) > best[-1][0][:3]:
            return
        candidate = hive.model_copy(update={"cells": [c.model_copy() for c in hive.cells]})
        lost = set()
        for a, b in steps:
            candidate.swap(a, b)
            if a in active_cells or b in active_cells:
                lost.update((k, p) for k, p in active if not fits(candidate, catalog.combos[k], p))
        conflicts = [(k, p) for k, p in active if (k, p) not in lost and (k, p) != (combo.id, positions)
                     and not set(p).isdisjoint(positions)]
        rank = (deficit, len(lost) + len(conflicts), cost)
        if len(best) == 3 and rank > best[-1][0][:3]:
            return
        signature = combo.id, tuple(c.bee.id if c.bee else None for c in candidate.cells)
        previous = next((item for item in best if item[1] == signature), None)
        if previous and previous[0][:3] <= rank:
            return
        added = matches(candidate) - initial - {combo.id} if steps else set()
        rank += (-len(added),)
        if len(best) == 3 and rank >= best[-1][0]:
            return
        plan = Plan(start=hive, steps=steps, target=combo.id, positions=positions, required=required, mode=mode)
        verify(plan, profile, catalog)
        option = Option(plan, sorted(k for k, _ in lost), added, [k for k, _ in conflicts])
        if previous:
            best.remove(previous)
        best.append((rank, signature, option))
        best.sort(key=lambda entry: entry[0])
        del best[3:]

    while work and not stop():
        pending = []
        for combo, positions, choices in work:
            if stop():
                break
            sources = next(choices, None)
            if sources is None:
                continue
            checked += 1
            consider(combo, positions, arrange(len(hive.cells), positions, sources))
            outside = tuple(i for i in sources if i not in positions)
            if len(outside) > 1 and not active_cells.isdisjoint(outside):
                # A different displaced bee can preserve a layout outside the target.
                for displaced in permutations(i for i in positions if i not in sources):
                    if stop():
                        break
                    steps = arrange(len(hive.cells), outside + positions, displaced + sources)
                    consider(combo, positions, steps)
            if positions != sources:
                pending.append((combo, positions, choices))
            if progress:
                progress(checked, len(best))
        work = pending
    result.options = [option for _, _, option in best]
    if not best and not result.incomplete:
        result.missing.insert(0, "Fixed positions or required combos prevent a valid assignment.")
    return result
