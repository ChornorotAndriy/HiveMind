# Shows amulet stats side by side and saves your choice.
# Сравнивает характеристики двух амулетов и сохраняет выбор.
from typing import get_args

from PySide6.QtWidgets import QCheckBox, QGridLayout, QPlainTextEdit, QSpinBox

from .analysis import compare, stat_names
from .models import Amulets, Priority
from .ratings import evaluate
from .widgets import Button, Dialog, choice, label, panel, row, scroll


def stat_value(stat, value):
    prefix = "×" if stat.unit == "multiplier" else "+"
    if stat.stat == "Monster Respawn Time":
        prefix = "-"
    suffix = "%" if stat.unit == "percent" else ""
    return f"{prefix}{value:g}{suffix}"


def edit_pair(window):
    profile = window.STORE.PROFILE
    pair = profile.amulets
    dialog = Dialog(window, "Compare Amulets", 780)
    tiers = window.STORE.CATALOG.book.amulets
    families = list(dict.fromkeys(item.name for item in tiers))
    bar = row(dialog.BOX)
    priority = choice(get_args(Priority), profile.priority)
    pinned = choice(["None"] + sorted({p for t in tiers for p in t.passives}))
    pinned.setEditable(True)
    pinned.setCurrentText(pair.pinned if pair and pair.pinned else "None")
    threshold = QSpinBox()
    threshold.setRange(0, 100)
    threshold.setSuffix(" pts")
    threshold.setValue(pair.threshold if pair else 5)
    pin_label = label("Pinned passive", "muted")
    for title, field in ((label("Optimize for", "muted"), priority), (pin_label, pinned),
                         (label("Close below", "muted"), threshold)):
        bar.addWidget(title)
        bar.addWidget(field, 1)
    dialog.BOX.addWidget(label("Enter one stat per line. Type a family name for a manual comparison.", "muted"))
    sides = row(dialog.BOX)
    def side(role):
        box = panel(sides, role, 1)
        item = pair.side(role) if pair else None
        bar = row(box)
        family = choice(families)
        family.setEditable(True)
        family.setCurrentText(item.family if item else "Star")
        tier = choice([])
        bar.addWidget(family, 1)
        bar.addWidget(tier, 1)
        def update():
            names = [t.tier for t in tiers if t.name.casefold() == family.currentText().strip().casefold() and t.tier]
            tier.clear()
            tier.addItems(["Any tier"] + names)
            tier.setVisible(bool(names))
        family.currentTextChanged.connect(update)
        update()
        editor = QPlainTextEdit()
        if item:
            tier.setCurrentText(item.tier or "Any tier")
            editor.setPlainText(item.stats)
        def example():
            name = family.currentText().strip().casefold()
            selected = next((t for t in reversed(tiers) if t.name.casefold() == name
                             and (tier.currentIndex() <= 0 or t.tier == tier.currentText())), None)
            if not selected:
                editor.setPlaceholderText("Enter one stat per line")
                return
            rows = [f"{stat_value(s, s.max)} {stat_names(s)[0]}" for s in selected.ranges[:2]]
            if selected.passives:
                rows.append(f"Passive: {selected.passives[0]}")
            editor.setPlaceholderText("\n".join(rows))
        tier.currentIndexChanged.connect(example)
        example()
        box.addWidget(editor)
        return family, tier, editor
    left, right = side("Current"), side("New")
    def match_family():
        if not right[2].toPlainText().strip():
            right[0].setCurrentText(left[0].currentText())
    left[0].activated.connect(match_family)

    def update_pin():
        family = left[0].currentText().strip().casefold()
        other = right[0].currentText().strip().casefold()
        allowed = family == other and any(t.passives and t.name.casefold() == family for t in tiers)
        pin_label.setVisible(allowed)
        pinned.setVisible(allowed)
        if not allowed:
            pinned.setCurrentText("None")
    left[0].currentTextChanged.connect(update_pin)
    right[0].currentTextChanged.connect(update_pin)
    update_pin()

    def set_side(side, name, tier, stats):
        side[0].setCurrentText(name)
        side[1].setCurrentText(tier or "Any tier")
        side[2].setPlainText(stats)

    def values(side):
        family, tier, editor = side
        name = family.currentText().strip()
        name = next((s for s in families if s.casefold() == name.casefold()), name)
        return name, tier.currentText() if tier.currentIndex() > 0 else "", editor.toPlainText()

    def swap():
        a, b = values(left), values(right)
        set_side(left, *b)
        set_side(right, *a)

    controls = row(dialog.BOX)
    complete = QCheckBox("Both amulets are fully visible")
    complete.setChecked(pair.complete if pair else True)
    controls.addWidget(complete, 1)
    if profile.equipped_amulets:
        def load_equipped():
            item = profile.equipped_amulets[left[0].currentText().strip()]
            set_side(left, item.family, item.tier, item.stats)
        load = Button("Use Equipped", load_equipped)
        def enabled():
            load.setEnabled(left[0].currentText().strip() in profile.equipped_amulets)
        left[0].currentTextChanged.connect(enabled)
        enabled()
        controls.addWidget(load)
    controls.addWidget(Button("Swap Sides", swap))

    def save():
        family, current_tier, current = values(left)
        other, new_tier, new = values(right)
        if not family or not other:
            raise ValueError("Enter a family on each card.")
        pin = pinned.currentText().strip()
        data = Amulets(family=family, current=current, proposed=new, current_tier=current_tier,
                       proposed_tier=new_tier, proposed_family=other if other != family else "",
                       threshold=threshold.value(), pinned="" if pin == "None" else pin, complete=complete.isChecked())
        compare(data)
        for role in ("Current", "New"):
            item = data.side(role)
            if profile.equipped_amulets.get(item.family) == item:
                data.equipped = role
                break
        window.change(amulets=data, priority=priority.currentText())
    dialog.actions("Compare", save)
    dialog.resize(780, 540)
    dialog.exec()


def show_ranges(window):
    dialog = Dialog(window, "Stat Ranges", 550)
    tiers = window.STORE.CATALOG.book.amulets
    picker = choice([f"{item.tier} {item.name}" if item.tier else item.name for item in tiers])
    dialog.BOX.addWidget(picker)
    dialog.BOX.addWidget(label("Reported ranges only. A value outside a range needs review.", "muted", True))
    box = scroll(dialog.BOX)
    box.setContentsMargins(12, 10, 12, 10)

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
            limits = stat_value(stat, stat.min)
            if stat.min != stat.max:
                limits += f" – {stat_value(stat, stat.max)}"
            for name in stat_names(stat):
                box.addWidget(label(f"{name}     {limits}", "gold" if stat.source else "", True))
        box.addStretch()

    pair = window.STORE.PROFILE.amulets
    if pair:
        picker.setCurrentIndex(next((i for i, item in enumerate(tiers)
                                     if item.name == pair.family and (not pair.current_tier or item.tier == pair.current_tier)), 0))
    display(picker.currentIndex())
    picker.currentIndexChanged.connect(display)
    dialog.resize(550, 500)
    dialog.exec()


def render_amulets(window, parent):
    profile, catalog = window.STORE.PROFILE, window.STORE.CATALOG
    pair = profile.amulets
    top = row(parent)
    draft, stale = window.STORE.draft()
    if draft is None:
        plan, stale = window.STORE.plan()
        if plan and not stale:
            draft = plan.at(len(plan.steps))
    view = choice(["Current", "After Swaps"])
    if pair and draft and not stale:
        top.addWidget(label("Hive", "muted"))
        top.addWidget(view)
    elif pair and stale:
        top.addWidget(label("Review the outdated hive draft or plan first.", "muted", True))
    top.addStretch()
    top.addWidget(Button("Stat Ranges", lambda: show_ranges(window)))
    top.addWidget(Button("Edit Comparison" if pair else "Compare Amulets", lambda: edit_pair(window), True))
    cards = scroll(parent)
    if not pair:
        box = panel(cards, "Compare two amulets")
        box.addWidget(label("Enter both cards to see which stats suit your hive and which passives you would lose.", "muted", True))
        box.addWidget(label("Use Stat Ranges to check values for each family and tier.", "muted", True))
        cards.addStretch()
        return

    def display(index):
        while cards.count():
            old = cards.takeAt(0).widget()
            if old:
                old.hide()
                old.deleteLater()
        hive = draft if index else profile.hive
        result = evaluate(profile, catalog, hive)
        box = panel(cards)
        head = row(box)
        head.addWidget(label(result.verdict, "heading"), 1)
        head.addWidget(label(f"{profile.goal}   ·   {profile.priority}", "muted"))
        for reason in result.reasons:
            box.addWidget(label(reason, "error" if "pinned" in reason else "", True))
        for warning in result.warnings:
            if warning not in result.reasons:
                box.addWidget(label(warning, "error", True))
        if result.scores:
            scores = row(box, 22)
            for name, score in zip(("Current", "New"), result.scores):
                scores.addWidget(label(f"{name}    {score:.1f} / 100", "heading"), 1)
            other = "Conversion" if profile.priority == "Gathering" else "Gathering"
            alt = evaluate(profile, catalog, hive, other)
            a, b = alt.scores
            box.addWidget(label(f"{other}   ·   {alt.verdict}   ·   {a:.1f} vs {b:.1f} pts", "muted", True))
            box.addWidget(label("Scores reflect your goals and the stats on these cards. They do not predict honey gains.", "muted", True))
        table = panel(cards)
        grid = QGridLayout()
        table.addLayout(grid)
        grid.setHorizontalSpacing(15)
        grid.setVerticalSpacing(12)
        for col, width in enumerate((3, 3, 2, 5)):
            grid.setColumnStretch(col, width)
        headers = (f"Current · {pair.side('Current').name}", f"New · {pair.side('New').name}",
                   "Difference", "Why It Matters")
        for i, values in enumerate([headers] + result.details):
            for j, value in enumerate(values):
                style = "muted" if not i or j == 3 else ""
                if i and j == 2 and value not in ("Unknown", "Unchanged", "Separate"):
                    style = "error" if value.startswith("-") or value == "Lost" else "gold"
                    if "respawn time" in values[0].lower() and value.startswith(("-", "+")):
                        style = "gold" if value.startswith("-") else "error"
                grid.addWidget(label(value, style, True), i, j)
        bottom = row(table)
        role = choice(["Current", "New"], pair.equipped)
        bottom.addWidget(role)
        def equip():
            window.change(**profile.equip(role.currentText()))
        confirm = Button("I Equipped This Amulet", equip, pair.complete)
        confirm.setEnabled(pair.complete)
        role.setEnabled(pair.complete)
        bottom.addWidget(confirm)
        bottom.addStretch()
        if pair.equipped:
            bottom.addWidget(label(f"Equipped   ·   {pair.equipped}", "muted"))
        if profile.equipped_amulets:
            names = [a.name for a in profile.equipped_amulets.values()]
            table.addWidget(label("Saved amulets   ·   " + ", ".join(names), "muted", True))
        cards.addStretch()
    view.currentIndexChanged.connect(display)
    display(0)
