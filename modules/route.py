# Finds fields and actions that help with several quests at once.
# Подбирает поля и действия для нескольких квестов сразу.
from dataclasses import dataclass, field

from .analysis import equipped_stats
from .matches import layouts
from .models import Objective, Quest
from .planner import missing_bees


def objective_type(goal, catalog):
    title = goal.title.casefold()
    location = goal.field
    if goal.kind != "Auto":
        return goal.kind, location, goal.color
    if goal.combo:
        return ("Discover combo" if goal.discovery else "Use combo"), location, None
    for item in catalog.fields.values():
        suffix = item.name.casefold()
        if title.endswith(suffix):
            location = location or item.id
            title = title[:-len(suffix)].rstrip(" ·-")
            break
    title = title.removeprefix("collect ")
    color = goal.color
    for name in ("Blue", "Red", "White"):
        if title.startswith(name.lower() + " "):
            color = color or name
            title = title[len(name) + 1:]
            break
    if title in ("pollen", "pollen from", "pollen in"):
        return "Pollen", location, color
    if title == "goo from white flowers":
        return "Goo", location, "White"
    if title == "goo":
        return "Goo", location, color
    if title.endswith("tokens"):
        return "Tokens", location, None
    if title.endswith("defeated"):
        return "Mob", location, None
    return "Manual", location, None


def access(profile, item):
    explicit = profile.route.access.get(item.id)
    if explicit is True:
        return ""
    if explicit is False:
        return "Marked locked. Change access in Field Guide."
    conditions = []
    if item.bees > sum(bool(cell.bee) for cell in profile.hive.cells):
        conditions.append(f"{item.bees} bees required")
    if item.zone != "Mountain":
        conditions.append(f"Confirm access to {item.zone}")
    return " · ".join(conditions)


def waiting_for(profile, quest):
    return next((q for q in profile.quests if q.series == quest.series and q.stage < quest.stage
                 and not q.turned_in), None)


def contribution(item, kind, location, color):
    if location and location != item.id:
        return 0, ""
    if kind not in ("Pollen", "Goo") and not location:
        return 0, ""
    conditions = []
    if color:
        percent = item.percent[color.lower()]
        if not percent:
            return 0, ""
        if percent < 100:
            conditions.append(f"{color} flowers make up {percent:g}% of this field. Only {color.lower()} counts.")
    if kind == "Goo":
        conditions.append("Requires a source of Goo.")
    elif kind != "Pollen":
        conditions.append("Visit this field and perform the objective separately.")
    if conditions:
        return .5, " ".join(conditions)
    return 1, "Pollen collected here counts toward this objective."


def measured(sample, kind, color):
    if not sample:
        return None
    if kind == "Pollen":
        return getattr(sample, color.lower() if color else "pollen")
    if kind == "Goo" and not color:
        return sample.goo
    return None


def record_run(profile, catalog, key, sample, apply):
    item = catalog.fields[key]
    if access(profile, item):
        raise ValueError("Confirm field access in Field Guide first.")
    for color in ("blue", "red", "white"):
        if getattr(sample, color) and not item.percent[color]:
            raise ValueError(f"{item.name} has no {color} flowers in the current catalog.")
    updated = profile.model_copy(deep=True)
    updated.route.samples[key] = sample
    changes = []
    for quest, goal in updated.pending_goals():
        if goal.combo or goal.rounded or waiting_for(profile, quest):
            continue
        kind, location, color = objective_type(goal, catalog)
        value = measured(sample, kind, color)
        if not value or not contribution(item, kind, location, color)[0]:
            continue
        progress = min(goal.target, goal.current + value)
        changes.append(f"{quest.npc} · {quest.name} · {goal.title}    {goal.current:,} → {progress:,}")
        if apply:
            goal.current = progress
    return updated, changes


@dataclass
class Impact:
    quest: Quest
    goal: Objective | None
    weight: float
    reason: str
    forecast: int | None = None
    minutes: int | None = None


@dataclass
class Step:
    name: str
    field_id: str | None = None
    combo: str | None = None
    moves: int = 0
    impacts: list[Impact] = field(default_factory=list)
    field_bonus: float = 0

    @property
    def score(self):
        return sum(i.weight * (i.goal.priority if i.goal else 1) for i in self.impacts)


def plan_route(profile, catalog):
    settings = profile.route
    bonuses = [(item.name, key.name, float(value), raw)
               for item, key, value, raw in equipped_stats(profile, catalog)
               if key.unit == "%" and key.name.endswith(" pollen")]
    candidates = {}
    blocked = {}
    for quest in profile.quests:
        if quest.turned_in:
            continue
        parent = waiting_for(profile, quest)
        if parent:
            blocked[quest.id] = f"{quest.name} · Turn in {parent.name} first."
            continue
        if not quest.active(profile.combos):
            step = Step(f"Turn in {quest.name} · {quest.npc}")
            step.impacts.append(Impact(quest, None, 1, "All objectives are complete. Confirm the hand-in in game."))
            candidates[quest.id] = step
            continue
        for goal in quest.goals:
            if not goal.pending(profile.combos):
                continue
            kind, location, color = objective_type(goal, catalog)
            if goal.rounded and not goal.left:
                blocked[goal.id] = f"{quest.npc} · {goal.title} · Check the exact counter before completing."
                continue
            if location and access(profile, catalog.fields[location]):
                item = catalog.fields[location]
                blocked[location] = f"{item.name} · {access(profile, item)}"
                continue
            if goal.combo:
                combo = catalog.combos[goal.combo]
                state = profile.combos.get(combo.id)
                active = state and state.active
                if active:
                    action = "Use" if not goal.discovery else "Check"
                    reason = "Keep this combo active until the counter is complete."
                elif any(p.status == "Match" for p in layouts(profile.hive, combo)):
                    action = "Confirm"
                    reason = "The layout matches. Verify activation in game."
                else:
                    missing = missing_bees(profile.hive, combo, catalog)
                    if missing:
                        blocked[combo.id] = f"{combo.name} · Missing " + ", ".join(missing)
                        continue
                    if profile.swappers == 0:
                        blocked[combo.id] = f"{combo.name} · No Slot-Swappers. Update stock in Settings."
                        continue
                    if sum(bool(c.bee) and not c.fixed for c in profile.hive.cells) < 2:
                        blocked[combo.id] = f"{combo.name} · Unlock at least two occupied cells for swaps."
                        continue
                    action = "Plan"
                    reason = "Check fixed positions, conflicts and stock in Find Best Plan."
                group = ("combo", combo.id)
                step = candidates.setdefault(group, Step(f"{action} {combo.name}", combo=combo.id))
                step.impacts.append(Impact(quest, goal, 1 if active else .5, reason))
            elif kind in ("Pollen", "Goo") or location:
                for item in catalog.fields.values():
                    weight, reason = contribution(item, kind, location, color)
                    if not weight:
                        continue
                    lock = access(profile, item)
                    if lock:
                        blocked[item.id] = f"{item.name} · {lock}"
                        continue
                    move = int(bool(settings.location and settings.location != item.id))
                    step = candidates.setdefault(("field", item.id), Step(item.name, field_id=item.id, moves=move))
                    impact = Impact(quest, goal, weight, reason)
                    if kind == "Pollen":
                        for name, stat, amount, raw in bonuses:
                            if stat == item.name.casefold() + " pollen":
                                step.field_bonus = max(step.field_bonus, amount)
                                impact.reason += f" {name} · {raw} helps break ties between fields."
                    sample = settings.samples.get(item.id)
                    value = measured(sample, kind, color)
                    if value is not None and not goal.rounded:
                        travel = move * settings.travel
                        available = max(0, settings.minutes - travel)
                        impact.forecast = min(goal.left, value * available // sample.minutes)
                        if value:
                            impact.minutes = travel + (goal.left * sample.minutes + value - 1) // value
                    step.impacts.append(impact)
            else:
                group = (kind, goal.title.casefold(), color)
                step = candidates.setdefault(group, Step(goal.title))
                step.impacts.append(Impact(quest, goal, 1, "Perform the task and record the confirmed counter."))
    ranked = sorted(candidates.values(), key=lambda s: (-s.score, s.moves, -s.field_bonus, s.name.casefold()))
    return ranked[:3], sorted(blocked.values())
