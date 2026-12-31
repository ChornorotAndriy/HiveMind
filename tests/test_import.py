# Tests screenshot recognition and the changes saved after review.
# Проверяет распознавание снимков и сохранение после проверки.

import pytest

from modules.models import BUNDLED, Hive, Profile, Quest, Objective
from modules.import_data import Line, read_cards, read_quests, merge_quest, merge_hive, detect_kind, CellGuess


def lines(*values, x=10):
    return [Line(text, x, i * 40, 240, 30, .98) for i, text in enumerate(values)]


def test_quest_overlap_preserves_objectives():
    goals = [Objective(title="Collect Blue Pollen", current=200_000_000, target=500_000_000),
             Objective(title="Goo", current=9, target=10)]
    old = Quest(npc="Bee Bear", name="Blue Quest", goals=goals)
    p = Profile(quests=[old])
    data = lines("Bee Bear: Blue Quest", "Collect Blue Pollen", "300M / 500M")
    assert detect_kind(data, BUNDLED) == "Quests"
    card = read_quests(data, BUNDLED)[0]
    updated = merge_quest(p, card, old.id)
    assert len(updated) == 1 and len(updated[0].goals)==2
    assert updated[0].goals[0].current == 300_000_000
    assert updated[0].goals[0].rounded and "300M" in updated[0].goals[0].source
    assert updated[0].goals[1] == goals[1] and old.goals[0].current == 200_000_000
    assert updated[0].goals[0].id == goals[0].id
    with pytest.raises(ValueError):
        merge_quest(Profile(quests=updated),read_quests(lines("Bee Bear: Blue Quest","Collect Blue Pollen 100M/500M"),BUNDLED)[0],old.id)


def test_amulet_roles_and_unknown():
    data = lines("Keep", "Supreme Star Amulet", "+25% Blue Pollen", "Passive: Pop Star")
    data += lines("Replace", "Supreme Star Amulet", "+50% Blue Pollen", "Passive: Star S", x=510)
    assert detect_kind(data, BUNDLED) == "Amulets"
    a, b = read_cards(data, 900, BUNDLED)
    assert a.role == "Current" and b.role == "New" and b.tier=="Supreme"
    assert "Passive: Pop Star" in a.stats and b.warnings
    c = read_cards(lines("King Beetle Amulet","+1 Max Blue Boost Stacks"),800,BUNDLED)[0]
    assert c.family=="King Beetle" and c.stats==["+1 Max Blue Boost Stacks"] and not c.role


def test_37_and_cropped():
    hive = Hive()
    guesses = [CellGuess(species="basic") for _ in range(37)]
    full = merge_hive(hive, guesses, full=True)
    assert len(full.cells)==37
    full.cells[0].bee.species="music"
    full.cells[0].bee.gifted=True
    cropped = merge_hive(full,guesses[:5])
    assert len(cropped.cells)==37 and cropped.cells[0].bee.species=="music"
    assert cropped.cells[0].bee.gifted
    guesses[12] = CellGuess()
    hidden = merge_hive(hive,guesses)
    assert hidden.cells[12].state=="Not visible" and len(hidden.cells)==50
    assert len(merge_hive(hive, guesses, full=True).cells)==50
    assert not hive.cells[0].bee


def test_manual_title_survives_new_observation():
    old = Quest(npc="Bee Bear", name="Blue Quest", goals=[
        Objective(title="Collect Blue Pollen", source="Collect Blue PoIlen 200M/500M",
                  current=200_000_000, target=500_000_000)])
    card = read_quests(lines("Bee Bear: Blue Quest", "Collect Blue PoIlen", "300M/500M"), BUNDLED)[0]
    result = merge_quest(Profile(quests=[old]), card, old.id)[0]
    assert len(result.goals) == 1 and result.goals[0].title == "Collect Blue Pollen"
    assert result.goals[0].current == 300_000_000 and result.goals[0].id == old.goals[0].id


def test_imported_objective_has_field_and_color():
    data = lines("Bee Bear: Blue Quest", "Stage 2", "Collect Blue Pollen from Pine Tree Forest", "1.25B / 2B")
    card = read_quests(data, BUNDLED)[0]
    quest = merge_quest(Profile(), card, catalog=BUNDLED)[0]
    goal = quest.goals[0]
    assert quest.stage == 2 and goal.current == 1_250_000_000 and goal.rounded
    assert (goal.kind, goal.color, goal.field) == ("Pollen", "Blue", "pine-tree-forest")


def test_counter_and_passive_with_missing_context():
    q = read_quests(lines("200M/500M"), BUNDLED)[0]
    with pytest.raises(ValueError):
        merge_quest(Profile(), q)
    card = read_cards(lines("Supreme Star Amulet", "Passive: Pop St"), 600, BUNDLED)[0]
    assert not card.stats and card.warnings and not card.role


def test_incomplete_hive_does_not_expand_a_saved_grid():
    hive = merge_hive(Hive(), [CellGuess("music") for _ in range(37)], full=True)
    with pytest.raises(ValueError):
        merge_hive(hive, [CellGuess("basic")] * 3, start=36)
