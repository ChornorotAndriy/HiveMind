# Lets players check bees, quests and amulets before saving.
# Даёт проверить пчёл, квесты и амулеты перед сохранением.

from itertools import zip_longest

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QPlainTextEdit, QSpinBox

from .analysis import compare, range_warnings
from .import_data import Card, CellGuess, CounterRow, QuestCard, merge_hive, merge_quest
from .matches import quest_conflicts
from .models import Amulets
from .widgets import Button, Dialog, choice, label, panel, row


def spin(low, high, value):
    item = QSpinBox()
    item.setRange(low, high)
    item.setValue(value)
    return item


def review_hive(dialog, box, guesses):
    profile, catalog = dialog.PROFILE, dialog.STORE.CATALOG
    count = sum(bool(g.species) for g in guesses)
    box.addWidget(label(f"{len(guesses)} cells   ·   {len(guesses)-count} unidentified", "heading", True))
    box.addWidget(label("Check the first cell and every suggested bee. Hidden cells keep their saved details.", "muted", True))
    full = QCheckBox("This is the entire hive")
    replace = QCheckBox("Replace conflicting saved details")
    box.addWidget(full)
    box.addWidget(replace)
    start = 0
    anchor = label("Aligned to the start of the hive", "muted", True)
    def align():
        from .hive import HiveMap
        nonlocal start
        picker = Dialog(dialog, "Choose the first visible cell", 390)
        view = HiveMap(profile.hive, False, start, catalog=catalog)
        picker.BOX.addWidget(view)
        def pick(index):
            nonlocal start
            start = index
            full.setChecked(False)
            anchor.setText("Aligned to selected cell" if index else "Aligned to the start of the hive")
            picker.accept()
        view.selected.connect(pick)
        picker.resize(390, 500)
        picker.exec()
    bar = row(box)
    bar.addWidget(anchor, 1)
    bar.addWidget(Button("Align", align))
    names = {bee.name: key for key, bee in catalog.bees.items()}
    editors = []
    for guess in guesses:
        card = panel(box)
        line = row(card)
        crop = label("?")
        crop.setFixedSize(46, 44)
        crop.setAlignment(Qt.AlignCenter)
        if guess.box:
            fragment = dialog.IMAGE.copy(*guess.box)
            crop.setPixmap(QPixmap.fromImage(fragment).scaled(46, 44, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        line.addWidget(crop)
        options = [catalog.bees[k].name for k in guess.options]
        species = choice(["Unknown"] + options + sorted(names.keys() - set(options)),
                         catalog.bees[guess.species].name if guess.species else "Unknown")
        species.setEditable(True)
        species.setInsertPolicy(QComboBox.NoInsert)
        species.completer().setFilterMode(Qt.MatchContains)
        line.addWidget(species, 1)
        fields = row(card)
        fields.addWidget(label("Level", "muted"))
        level = spin(0, 99, guess.level or 0)
        level.setSpecialValueText("?")
        fields.addWidget(level)
        status = {None: "Unknown", True: "Gifted", False: "Standard"}[guess.gifted]
        gifted = choice(["Unknown", "Gifted", "Standard"], status)
        fields.addWidget(gifted, 1)
        if not guess.species:
            reason = "Icon unclear" if guess.box else "Cell is hidden"
            if options:
                reason += " · Check " + ", ".join(options)
            card.addWidget(label(reason, "gold", True))
        if guess.box and guess.level is None:
            card.addWidget(label("Level unclear. Check the digits or leave the level unknown.", "gold", True))
        if guess.box and guess.gifted is None:
            card.addWidget(label("Gifted mark unclear. Check the rim or leave Unknown.", "gold", True))
        editors.append((species, level, gifted))

    def changes():
        values = []
        for species, level, gifted in editors:
            text = species.currentText().strip()
            if text not in names and text != "Unknown":
                raise ValueError("Select a bee from the list or leave it unknown.")
            values.append(CellGuess(names.get(text, ""), level.value() or None, (None, True, False)[gifted.currentIndex()]))
        if full.isChecked() and (start or any(not g.species for g in values)):
            raise ValueError("Check all cells and align to the start before resizing. Otherwise leave the full hive box unchecked.")
        if start + len(values) > catalog.data.capacity:
            raise ValueError("The selection extends beyond the hive. Check alignment.")
        hive = merge_hive(profile.hive, values, full.isChecked(), replace.isChecked(), start)
        combos = profile.checked_combos(hive, catalog)
        summary = [f"Hive size   {len(profile.hive.cells)} → {len(hive.cells)}"]
        def describe(cell):
            if not cell.bee:
                return cell.state
            bee = cell.bee
            status = {True: "Gifted", False: "Standard", None: "?"}[bee.gifted]
            return f"{catalog.bees[bee.species].name} · {bee.level or '?'} · {status}"
        for a, b in zip_longest(profile.hive.cells, hive.cells):
            if a == b:
                continue
            if b is None:
                if a.bee or a.fixed:
                    summary.append("Removed · " + describe(a))
            else:
                summary.append(f"{describe(a) if a else 'Added'} → {describe(b)}")
        for key, state in profile.combos.items():
            if state.active != combos[key].active:
                summary.append("Lost active layout · " + catalog.combos[key].name)
        summary += [msg for msg, _ in quest_conflicts(profile, catalog, hive)]
        if not replace.isChecked():
            summary.append("Saved bees and known details take priority.")
        return dict(hive=hive, combos=combos), summary
    return changes


def review_quests(dialog, box, cards):
    if len(cards) == 1:
        return review_quest(dialog, box, cards[0])
    editors = []
    for index, card in enumerate(cards, 1):
        section = panel(box)
        include = QCheckBox(f"Include quest {index}")
        include.setChecked(True)
        section.addWidget(include)
        editors.append((include, review_quest(dialog, section, card)))

    def changes():
        profile = dialog.PROFILE
        summary = []
        for include, read in editors:
            if include.isChecked():
                updates, lines = read(profile)
                profile = profile.model_copy(update=updates)
                summary.extend(lines)
        if not summary:
            raise ValueError("Select at least one quest.")
        return dict(quests=profile.quests), summary
    return changes


def review_quest(dialog, box, card):
    profile, catalog = dialog.PROFILE, dialog.STORE.CATALOG
    target = QComboBox()
    target.addItem("New quest", None)
    possible = []
    for quest in profile.quests:
        if quest.turned_in:
            continue
        target.addItem(f"{quest.npc} · {quest.name} · {quest.stage} / {quest.run}", quest.id)
        if (card.name.casefold() == quest.name.casefold() and card.stage == quest.stage and
                (not card.npc or card.npc.casefold() == quest.npc.casefold())):
            possible.append(target.count() - 1)
    if len(possible) == 1:
        target.setCurrentIndex(possible[0])
    box.addWidget(label("Save to", "muted"))
    box.addWidget(target)
    npc, name = QLineEdit(card.npc), QLineEdit(card.name)
    npc.setPlaceholderText("NPC")
    name.setPlaceholderText("Quest name")
    box.addWidget(npc)
    box.addWidget(name)
    line = row(box)
    stage, run = spin(1, 999, card.stage), spin(1, 999, 1)
    for title, field in (("Stage", stage), ("Run", run)):
        line.addWidget(label(title, "muted"))
        line.addWidget(field, 1)
    def toggle():
        for field in (npc, name, stage, run):
            field.setEnabled(not target.currentData())
    target.currentIndexChanged.connect(toggle)
    toggle()
    replace = QCheckBox("Allow lower counts or changed targets")
    box.addWidget(replace)
    box.addWidget(label("Check each counter. K, M, B and T are treated as rounded amounts.", "muted", True))
    editors = []
    def add(value):
        card_box = panel(box)
        include = QCheckBox("Include objective")
        include.setChecked(True)
        card_box.addWidget(include)
        title = QLineEdit(value.title)
        title.setPlaceholderText("Objective")
        card_box.addWidget(title)
        counts = row(card_box)
        current, required = QLineEdit(value.current), QLineEdit(value.target)
        current.setPlaceholderText("Current")
        required.setPlaceholderText("Target")
        counts.addWidget(current)
        counts.addWidget(label("/"))
        counts.addWidget(required)
        if value.raw:
            card_box.addWidget(label(value.raw, "muted", True))
        if value.warning:
            card_box.addWidget(label(value.warning, "gold", True))
        editors.append((include, title, current, required, value.raw))
    box.addWidget(Button("Add Objective", lambda: add(CounterRow("", "", "", ""))))
    for value in card.rows or [CounterRow("", "", "", "", "No counter found. Enter the values manually.")]:
        add(value)

    def changes(previous=profile):
        data = QuestCard(npc.text().strip(), name.text().strip(), stage.value())
        for include, title, current, required, raw in editors:
            if include.isChecked():
                data.rows.append(CounterRow(title.text(), current.text(), required.text(), raw))
        updated = merge_quest(previous, data, target.currentData(), replace.isChecked(), run.value(), catalog)
        result = next((q for q in updated if q.id == target.currentData()), updated[-1])
        before = {g.id: g for q in previous.quests for g in q.goals}
        summary = [f"{result.npc} · {result.name} · Stage {result.stage}, run {result.run}"]
        for goal in result.goals:
            prior = before.get(goal.id)
            if goal != prior:
                old = f"{prior.current:,} / {prior.target:,}" if prior else "New"
                summary.append(f"{goal.title}   {old} → {goal.current:,} / {goal.target:,}")
        return dict(quests=updated), summary
    return changes


def review_amulets(dialog, box, cards):
    profile, catalog = dialog.PROFILE, dialog.STORE.CATALOG
    book = catalog.book.amulets
    families = list(dict.fromkeys(t.name for t in book))
    editors = []
    cards = list(cards)
    if len(cards) == 1:
        single = cards[0]
        box.addWidget(Button("Read Next Card" if dialog.WINDOW.QUEUE else "Add Second Card", dialog.add_card))
        saved = profile.equipped_amulets.get(single.family)
        other = Card(single.family)
        if saved and single.role != "Current":
            other = Card(saved.family, saved.tier, "Current", saved.stats.splitlines())
        cards = [single, other] if single.role == "Current" else [other, single]
    box.addWidget(label("Check both cards, including all passives. Incomplete cards will not receive a score.", "muted", True))
    def swap():
        values = [(a.currentText(), b.currentText(), c.toPlainText()) for a,b,c in editors]
        for (a,b,c), (family,tier,stats) in zip(editors, reversed(values)):
            a.setCurrentText(family)
            b.setCurrentText(tier)
            c.setPlainText(stats)
        complete.setChecked(False)
    box.addWidget(Button("Swap Sides", swap))
    for role, card in zip(("Current", "New"), cards):
        section = panel(box, role)
        selectors = row(section)
        family = choice(["Family"] + families, card.family or "Family")
        tier = choice(["Any tier"] + list(dict.fromkeys(t.tier for t in book if t.tier)), card.tier or "Any tier")
        selectors.addWidget(family, 1)
        selectors.addWidget(tier, 1)
        editor = QPlainTextEdit("\n".join(card.stats))
        editor.setMinimumHeight(125)
        editor.setPlaceholderText("Enter the missing stats or paste the other card.")
        section.addWidget(editor)
        editors.append((family, tier, editor))
        if card.role != role:
            section.addWidget(label("Check which side this card belongs to.", "gold", True))
        for warning in card.warnings:
            section.addWidget(label(warning, "gold", True))
    complete = QCheckBox("Both cards and their roles are complete")
    box.addWidget(complete)
    def changes():
        entries = []
        for family, tier, editor in editors:
            if family.currentIndex() == 0 or not editor.toPlainText().strip():
                raise ValueError("Choose both families and enter stats for both cards.")
            entries.append((family.currentText(), tier.currentText() if tier.currentIndex() else "", editor.toPlainText()))
        (family, tier, stats), (other, new_tier, new) = entries
        old = profile.amulets
        pair = Amulets(family=family, current=stats, current_tier=tier, proposed=new,
                       proposed_family=other if other != family else "", proposed_tier=new_tier,
                       complete=complete.isChecked(), threshold=old.threshold if old else 5,
                       pinned=old.pinned if old and old.family == family == other else "")
        _, rows = compare(pair)
        summary = ["Replace the comparison only. Equipped amulets stay unchanged."]
        if not pair.complete:
            summary.append("Needs Review · Confirm the sides and all passives before scoring.")
        summary.extend(range_warnings(pair, catalog))
        summary.extend(f"{a} → {b}   ·   {delta}" for a, b, delta in rows)
        return dict(amulets=pair), summary
    return changes
