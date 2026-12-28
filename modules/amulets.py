from PySide6.QtWidgets import QCheckBox, QLineEdit, QPlainTextEdit

from .analysis import compare
from .models import Amulets
from .widgets import Button, Dialog, choice, label, panel, row, scroll


def edit_pair(window):
    pair = window.STORE.PROFILE.amulets
    dialog = Dialog(window, "Compare Amulets", 730)
    families = ["Moon", "King Beetle", "Ant", "Shell", "Stick Bug", "Cog", "Star"]
    bar = row(dialog.BOX)
    bar.addWidget(label("Family", "muted"))
    family = choice(families, pair.family if pair else None)
    bar.addWidget(family)
    bar.addWidget(label("Pinned passive", "muted"))
    pinned = QLineEdit(pair.pinned if pair else "")
    pinned.setPlaceholderText("Optional")
    bar.addWidget(pinned, 1)
    dialog.BOX.addWidget(label("Enter one stat per line. Keep the same names on both sides.", "muted"))
    sides = row(dialog.BOX)
    current, new = QPlainTextEdit(), QPlainTextEdit()
    for key, editor in (("Current", current), ("New", new)):
        box = panel(sides, key, 1)
        editor.setPlaceholderText("+10% Blue Pollen\n×1.05 Capacity\n+1 Max Blue Boost Stacks\nPassive: Pop Star")
        box.addWidget(editor)
    if pair:
        current.setPlainText(pair.current)
        new.setPlainText(pair.proposed)
    def swap():
        left = current.toPlainText()
        current.setPlainText(new.toPlainText())
        new.setPlainText(left)
    controls = row(dialog.BOX)
    complete = QCheckBox("Both amulets are fully visible")
    complete.setChecked(pair.complete if pair else True)
    controls.addWidget(complete, 1)
    controls.addWidget(Button("Swap Sides", swap))

    def save():
        data = Amulets(family=family.currentText(), current=current.toPlainText(), proposed=new.toPlainText(),
                       pinned=pinned.text(), complete=complete.isChecked())
        compare(data)
        if pair and pair.current == data.current and pair.proposed == data.proposed and pair.family == data.family:
            data.equipped = pair.equipped
        window.change("Compared amulets", amulets=data)
    dialog.actions("Compare", save)
    dialog.exec()


def render_amulets(window, parent):
    pair = window.STORE.PROFILE.amulets
    top = row(parent)
    top.addWidget(label(f"{pair.family} Amulet" if pair else "Compare two amulets of the same family", "muted"), 1)
    top.addWidget(Button("Edit Comparison" if pair else "Compare Amulets", lambda: edit_pair(window), True))
    cards = scroll(parent)
    if not pair:
        panel(cards, "No comparison yet").addWidget(label("Enter both sets of stats to see changes and lost passives.", "muted"))
    else:
        note, rows = compare(pair)
        box = panel(cards, "Comparison")
        box.addWidget(label(note, "gold", True))
        for i, values in enumerate([("Current", "New", "Difference")] + rows):
            bar = row(box)
            for value, stretch in zip(values, (3, 3, 1)):
                bar.addWidget(label(value, "muted" if i == 0 else "", True), stretch)
        bottom = row(box)
        role = choice(["Current", "New"], pair.equipped)
        bottom.addWidget(role)
        def equip():
            data = pair.model_copy(update={"equipped": role.currentText()})
            window.change("Confirmed equipped amulet", amulets=data)
        bottom.addWidget(Button("I Equipped This Amulet", equip))
        bottom.addStretch()
        if pair.equipped:
            bottom.addWidget(label(f"Equipped   {pair.equipped}", "muted"))
    cards.addStretch()
