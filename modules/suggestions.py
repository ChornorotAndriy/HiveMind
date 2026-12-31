# Suggests hive changes and shows which bonuses you could lose.
# Предлагает изменения в улье и предупреждает о возможной потере бонусов.
from dataclasses import dataclass

from .analysis import equipped_stats, overview
from .models import Bee, Cell
from .planner import active_layouts, matching_keys, missing_requirements
from .ratings import SOURCES


@dataclass
class Suggestion:
    position: int
    title: str
    reason: str
    losses: list[str]
    quests: list[str]


def suggestions(profile, catalog):
    hive = profile.hive
    stats = overview(hive, catalog)
    if not stats["Bees"]:
        return []
    busy = {i for _, layout in active_layouts(profile) for i in layout}
    goals = sorted(profile.pending_goals(), key=lambda item: -item[1].priority)
    wanted = []
    def ability(name, reason):
        if not name or stats["Ability sources"][name]:
            return
        providers = [k for k, t in catalog.traits.items() if name in t.abilities]
        if providers:
            key = min(providers, key=lambda k: (catalog.bees[k].color != profile.goal,
                                                catalog.bees[k].rarity == "Event", catalog.bees[k].name))
            wanted.append((Bee(species=key), f"{reason} · Adds a source of {name}."))

    quest_combos = {}
    for quest, goal in goals:
        if goal.combo:
            combo = catalog.combos[goal.combo]
            missing = list(missing_requirements(hive, combo))
            quest_combos[combo.id] = len(missing)
            for req in missing:
                bee = Bee(species=req.bee, gifted=True if req.gifted else None, mutation=combo.mutation or "Unknown")
                wanted.append((bee, f"{quest.name} · Fills a requirement for {combo.name}. Check the layout separately."))
        if goal.kind == "Ability":
            for traits in catalog.traits.values():
                for name in traits.abilities:
                    if name.casefold() in goal.title.casefold():
                        ability(name, quest.name)
    for item, key, _, raw in equipped_stats(profile, catalog):
        ability(SOURCES.get(key.name), f"{item.name} · {raw}")
    if profile.goal in ("Blue", "Red"):
        ability(profile.goal + " Boost", profile.goal + " goal")
    for name in (("Rage", "Focus") if profile.priority == "Combat" else ("Focus", "Melody", "Haste")):
        ability(name, "No confirmed source")

    def cost(i):
        bee = hive.cells[i].bee
        if not bee:
            return (0,)
        traits = catalog.traits[bee.species]
        unique = sum(stats["Ability sources"][name] == 1 for name in traits.abilities_for(bee))
        return (1, bee.gifted is not False, unique, bee.level or 0)

    available = sorted((i for i, cell in enumerate(hive.cells)
                        if cell.state in ("Empty", "Occupied") and not cell.fixed and i not in busy
                        and not (cell.bee and cell.bee.protected)), key=cost)
    results, proposed = [], set()
    matches = matching_keys(hive, catalog) if wanted and available else set()
    for bee, why in wanted:
        if bee.species in proposed:
            continue
        for i in available:
            old = hive.cells[i].bee
            if old and old.species == bee.species:
                continue
            draft = hive.model_copy(deep=True)
            draft.cells[i] = Cell(state="Occupied", bee=bee)
            counts = {key: len(list(missing_requirements(draft, catalog.combos[key]))) for key in quest_combos}
            if any(counts[k] > quest_combos[k] for k in counts):
                continue
            after = overview(draft, catalog)
            losses = []
            for group in ("Gifted hive bonuses", "Ability sources", "Passive sources"):
                losses.extend(f"{name} ({n} → {after[group][name]})" for name, n in stats[group].items()
                              if n > after[group][name])
            broken = matches - matching_keys(draft, catalog)
            losses.extend(catalog.combos[key].name + " match" for key in sorted(broken))
            impact = []
            for quest, goal in goals:
                if goal.combo in broken:
                    impact.append(f"{quest.name} · loses a matching layout")
                elif goal.combo and counts[goal.combo] < quest_combos[goal.combo]:
                    impact.append(f"{quest.name} · one fewer missing requirement")
                elif goal.kind == "Ability":
                    for name in stats["Ability sources"].keys() | after["Ability sources"].keys():
                        delta = after["Ability sources"][name] - stats["Ability sources"][name]
                        if delta and name.casefold() in goal.title.casefold():
                            impact.append(f"{quest.name} · {name} sources {delta:+d}")
            title = (catalog.bees[old.species].name if old else "Empty cell") + " → "
            title += ("Gifted " if bee.gifted else "") + catalog.bees[bee.species].name
            if bee.mutation != "Unknown":
                title += " · " + bee.mutation
            results.append(Suggestion(i, title, why, losses, impact))
            available.remove(i)
            proposed.add(bee.species)
            break
        if len(results) == 3 or not available:
            break
    return results
