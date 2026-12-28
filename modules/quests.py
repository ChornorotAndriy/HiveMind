from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLineEdit, QComboBox, QFrame

from .analysis import amount, placement
from .models import BEES, COMBOS, Objective, Quest
from .widgets import Button, Dialog, form, label, layout, panel, portrait, row, scroll


def combo_choice(current=None, optional=False):
    widget = QComboBox()
    widget.setEditable(True)
    widget.setInsertPolicy(QComboBox.NoInsert)
    widget.setMaxVisibleItems(12)
    if optional:
        widget.addItem("No combo", None)
    for combo in sorted(COMBOS.values(), key=lambda c: c.name):
        widget.addItem(combo.name, combo.id)
    widget.completer().setFilterMode(Qt.MatchContains)
    widget.setCurrentIndex(max(0, widget.findData(current)))
    return widget


def edit_quest(window, quest=None):
    dialog = Dialog(window, "Edit Quest" if quest else "Add Quest", 760)
    grid = form(dialog.BOX)
    npc = QLineEdit(quest.npc if quest else "")
    name = QLineEdit(quest.name if quest else "")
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
        current = QLineEdit(str(goal.current) if goal else "0")
        current.setAccessibleName("Progress")
        target = QLineEdit(str(goal.target) if goal else "")
        target.setPlaceholderText("Target")
        combo = combo_choice(goal.combo if goal else None, True)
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
    dialog.resize(800, 440)
    dialog.exec()


def render_quests(window, parent):
    quests = window.STORE.PROFILE.quests
    line = row(parent)
    line.addWidget(label(f"{sum(q.active for q in quests)} active quests", "muted"), 1)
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
                    window.open_page(2)
                line.addWidget(Button(COMBOS[goal.combo].name + "  →", visit))
            if window.QUEST_LINK == (quest.id, n):
                area = cards.parentWidget().parentWidget().parentWidget()
                QTimer.singleShot(0, name, lambda a=area, w=name: a.ensureWidgetVisible(w))
    cards.addStretch()


def render_combo(window, parent):
    profile = window.STORE.PROFILE
    combo = COMBOS[window.COMBO]
    bar = row(parent)
    picker = combo_choice(combo.id)
    picker.setMinimumWidth(290)
    bar.addWidget(picker)
    bar.addWidget(label(f"{len(COMBOS)} combos", "muted"))
    bar.addStretch()
    if window.QUEST_LINK:
        bar.addWidget(Button("Back to Quest", lambda: window.open_page(1)))

    def choose():
        index = picker.findText(picker.currentText(), Qt.MatchFixedString)
        if index < 0:
            picker.setCurrentText(combo.name)
        elif picker.itemData(index) != window.COMBO:
            window.COMBO = picker.itemData(index)
            window.render()
    picker.activated.connect(choose)
    picker.lineEdit().editingFinished.connect(choose)
    result = placement(profile.hive, combo)
    cards = scroll(parent)
    box = panel(cards, combo.name)
    found = sum(why == "Matches" for _, why in result)
    box.addWidget(label(f"Best placement   ·   {found} / {len(combo.cells)} match   ·   Discovery reward   {combo.reward}", "muted", True))
    if combo.mutation:
        box.addWidget(label(f"Reported mutation   ·   {combo.mutation}. Confirm the requirement in game.", "gold"))
    box.addWidget(label("BSSMeta   ·   Reported layout. A match does not confirm activation or rewards.", "muted"))
    if window.QUEST_LINK:
        for quest in profile.quests:
            for n, goal in enumerate(quest.goals):
                if (quest.id, n) == window.QUEST_LINK and goal.combo == combo.id:
                    box.addWidget(label(f"{quest.npc}   ·   {goal.title}   ·   {goal.left:,} left", "gold", True))

    def show(i):
        window.HIGHLIGHTS = [pos for pos, why in result]
        window.INDEX = i
        window.open_page(0, linked=True)

    if not result:
        box.addWidget(label("This pattern does not fit the unlocked cells.", "error"))
    else:
        for req, (i, reason) in zip(combo.cells, result):
            line = row(box)
            line.addWidget(portrait(req.bee, 68, 46))
            line.addWidget(label(("★ Gifted " if req.gifted else "") + BEES[req.bee].name), 2)
            line.addWidget(label(reason, "muted" if reason == "Matches" else "gold"), 1)
            line.addWidget(Button("Show in Hive", lambda index=i: show(index)))
        box.addWidget(Button("View Hive", lambda: show(result[0][0]), True))
    cards.addStretch()
