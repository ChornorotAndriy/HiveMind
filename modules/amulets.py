from PySide6.QtWidgets import QCheckBox, QLineEdit, QPlainTextEdit

from .analysis import compare, range_warnings
from .models import Amulets
from .widgets import Button, Dialog, choice, label, panel, row, scroll


def edit_pair(window):
    pair = window.STORE.PROFILE.amulets
    dialog = Dialog(window, "Compare Amulets", 730)
    families = list(dict.fromkeys(item.name for item in window.STORE.CATALOG.book.amulets))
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


def show_ranges(window):
    dialog = Dialog(window, "Stat Ranges", 550)
    tiers = window.STORE.CATALOG.book.amulets
    picker = choice([f"{item.tier} {item.name}" if item.tier else item.name for item in tiers])
    dialog.BOX.addWidget(picker)
    dialog.BOX.addWidget(label("Reported ranges only. A value outside a range needs review.", "muted", True))
    box = scroll(dialog.BOX)

    def display(index):
        while box.count():
            old = box.takeAt(0).widget()
            if old:
                old.hide()
                old.deleteLater()
        item = tiers[index]
        if item.passives:
            box.addWidget(label("Passives   ·   " + ", ".join(item.passives), "gold", True))
        for stat in item.ranges:
            prefix = "×" if stat.unit == "multiplier" else "+"
            suffix = "%" if stat.unit == "percent" else ""
            limits = f"{prefix}{stat.min:g}{suffix}"
            if stat.min != stat.max:
                limits += f" – {prefix}{stat.max:g}{suffix}"
            box.addWidget(label(f"{stat.stat}     {limits}", "gold" if stat.source else "", True))
        box.addStretch()

    pair = window.STORE.PROFILE.amulets
    if pair:
        picker.setCurrentIndex(next((i for i, item in enumerate(tiers) if item.name == pair.family), 0))
    display(picker.currentIndex())
    picker.currentIndexChanged.connect(display)
    dialog.resize(550, 500)
    dialog.exec()


def render_amulets(window, parent):
    pair = window.STORE.PROFILE.amulets
    top = row(parent)
    top.addWidget(label(f"{pair.family} Amulet" if pair else "Compare two amulets of the same family", "muted"), 1)
    top.addWidget(Button("Stat Ranges", lambda: show_ranges(window)))
    top.addWidget(Button("Edit Comparison" if pair else "Compare Amulets", lambda: edit_pair(window), True))
    cards = scroll(parent)
    if not pair:
        panel(cards, "No comparison yet").addWidget(label("Enter both sets of stats to see changes and lost passives.", "muted"))
    else:
        note, rows = compare(pair)
        box = panel(cards, "Comparison")
        box.addWidget(label(note, "gold", True))
        for warning in range_warnings(pair, window.STORE.CATALOG):
            box.addWidget(label(warning, "error", True))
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
