from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLineEdit, QComboBox, QFrame

from .analysis import amount, short
from .models import Objective, Quest
from .widgets import Button, Dialog, form, label, layout, panel, row, scroll


def combo_choice(catalog, current=None, optional=False):
    widget = QComboBox()
    widget.setEditable(True)
    widget.setInsertPolicy(QComboBox.NoInsert)
    widget.setMaxVisibleItems(12)
    if optional:
        widget.addItem("No combo", None)
    names = [(combo.name, combo.id) for combo in catalog.combos.values()]
    for item in catalog.revisions.values():
        if item.alias:
            names.append((f"{item.alias} → {catalog.combos[item.id].name}", item.id))
    for name, key in sorted(names):
        widget.addItem(name, key)
    widget.completer().setFilterMode(Qt.MatchContains)
    widget.setCurrentIndex(max(0, widget.findData(current)))
    return widget


def counter_text(value):
    compact = short(value)
    return compact if amount(compact) == value else str(value)


def edit_quest(window, quest=None, template=None):
    catalog = window.STORE.CATALOG
    dialog = Dialog(window, "Edit Quest" if quest else "Add Quest", 760)
    grid = form(dialog.BOX)
    initial = quest or template
    npc = QLineEdit(initial.npc if initial else "")
    name = QLineEdit(initial.name if initial else "")
    grid.addRow("NPC", npc)
    grid.addRow("Quest name", name)
    dialog.BOX.addWidget(label("Objectives   ·   Enter progress and target as numbers, K, M, B or T.", "muted"))
    goals = scroll(dialog.BOX)
    items = []

    def add(goal=None):
        frame = QFrame()
        line = layout(frame, horizontal=True, gap=6)
        title = QLineEdit(goal.title if goal else "")
        title.setPlaceholderText("Objective")
        current = QLineEdit(counter_text(goal.current) if goal else "0")
        current.setAccessibleName("Progress")
        target = QLineEdit(counter_text(goal.target) if goal else "")
        target.setPlaceholderText("Target")
        for item in (current, target):
            item.setMinimumWidth(item.fontMetrics().horizontalAdvance("0000000000") + 27)
        combo = combo_choice(catalog, goal.combo if goal else None, True)
        combo.setMinimumWidth(192)
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for item, size in ((title, 3), (current, 1), (label("/"), 0), (target, 1), (combo, 2)):
            line.addWidget(item, size)
        entry = (title, current, target, combo)
        items.append(entry)
        def remove():
            items.remove(entry)
            frame.deleteLater()
        line.addWidget(Button("×", remove))
        goals.insertWidget(goals.count() - 1, frame)

    goals.addStretch()
    if template:
        dialog.BOX.addWidget(label("Reported objectives. Check the counters and sticker requests in game before saving.", "gold", True))
        for goal in template.goals:
            title = goal.title
            if goal.field:
                title += f" · {catalog.fields[goal.field].name}"
            add(Objective(title=title, current=0, target=goal.target, combo=goal.combo))
    else:
        for goal in quest.goals if quest else [None]:
            add(goal)
    dialog.BOX.addWidget(Button("Add Objective", add))

    def save():
        if not items or not npc.text().strip() or not name.text().strip():
            raise ValueError("Enter an NPC, quest name and at least one objective.")
        objectives = []
        for title, current, target, combo in items:
            i = combo.findText(combo.currentText(), Qt.MatchFixedString)
            if i < 0 or not title.text().strip():
                raise ValueError("Enter an objective and choose a combo or No combo.")
            objectives.append(Objective(title=title.text(), current=amount(current.text()),
                                        target=amount(target.text()), combo=combo.itemData(i)))
        result = Quest(npc=npc.text(), name=name.text(), goals=objectives)
        quests = window.STORE.PROFILE.quests.copy()
        if quest:
            result.id = quest.id
            quests[quests.index(quest)] = result
        else:
            quests.append(result)
        window.QUEST_LINK = (result.id, 0)
        window.change("Saved quest", quests=quests)

    dialog.actions("Save Quest", save)
    dialog.resize(920 if template else 800, 550 if template else 440)
    dialog.exec()


def choose_template(window):
    catalog = window.STORE.CATALOG
    dialog = Dialog(window, catalog.season.season, 480)
    picker = QComboBox()
    for quest in catalog.season.quests:
        stage = f" {quest.stage}" if quest.stage else ""
        picker.addItem(f"{quest.npc}{stage} · {quest.name}")
    dialog.BOX.addWidget(picker)
    dialog.actions("Review Objectives", lambda: None)
    if dialog.exec():
        edit_quest(window, template=catalog.season.quests[picker.currentIndex()])


def field_guide(window):
    catalog = window.STORE.CATALOG
    dialog = Dialog(window, "Field Guide", 610)
    box = scroll(dialog.BOX)
    for zone in dict.fromkeys(field.zone for field in catalog.fields.values()):
        box.addWidget(label(zone, "heading"))
        if zone != "Mountain":
            box.addWidget(label("Additional access conditions apply.", "muted"))
        for field in catalog.fields.values():
            if field.zone != zone:
                continue
            line = row(box)
            line.addWidget(label(field.name), 3)
            line.addWidget(label(f"{field.bees} bees" if field.bees else "No gate", "muted"), 2)
            line.addWidget(label("   ".join(f"{v:g}% {k}" for k, v in field.percent.items()), "muted"), 5)
    box.addWidget(label("Runes and anomalies", "heading"))
    for anomaly in catalog.season.anomalies:
        box.addWidget(label(f"{catalog.fields[anomaly.field].name}   ·   {anomaly.name}"))
    for rune in catalog.season.runes:
        badge = f"Reported badge · {rune.badge}+" if rune.badge else "No badge listed"
        shape = "Reroll available" if rune.reroll else "Fixed shape"
        box.addWidget(label(f"{rune.type}   ·   {badge}   ·   {shape}", "muted"))
    dialog.resize(710, 520)
    dialog.exec()


def render_quests(window, parent):
    catalog = window.STORE.CATALOG
    quests = window.STORE.PROFILE.quests
    line = row(parent)
    line.addWidget(label(f"{sum(q.active for q in quests)} active quests", "muted"), 1)
    line.addWidget(Button("Field Guide", lambda: field_guide(window)))
    line.addWidget(Button(catalog.season.season, lambda: choose_template(window)))
    line.addWidget(Button("Add Quest", lambda: edit_quest(window), True))
    cards = scroll(parent)
    if not quests:
        panel(cards, "No quests yet").addWidget(label("Add a quest with one or more objectives to track progress.", "muted"))
    for quest in sorted(quests, key=lambda q: not q.active):
        card = panel(cards)
        header = row(card)
        header.addWidget(label(f"{quest.npc}  ·  {quest.name}", "heading", True), 1)
        header.addWidget(Button("Edit Quest", lambda q=quest: edit_quest(window, q)))
        for n, goal in enumerate(quest.goals):
            line = row(card)
            name = label(goal.title, "", True)
            line.addWidget(name, 2)
            line.addWidget(label(f"{goal.current:,} / {goal.target:,}    ·    {goal.left:,} left" if goal.left else "Complete", "muted", True), 2)
            if goal.combo:
                def visit(key=(quest.id, n), combo=goal.combo):
                    window.QUEST_LINK = key
                    window.COMBO = combo
                    window.COMBO_POSITIONS = None
                    window.open_page(2)
                line.addWidget(Button(catalog.combos[goal.combo].name + "  →", visit))
            if window.QUEST_LINK == (quest.id, n):
                area = cards.parentWidget().parentWidget().parentWidget()
                QTimer.singleShot(0, name, lambda a=area, w=name: a.ensureWidgetVisible(w))
    cards.addStretch()
