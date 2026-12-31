# Shows bee combos and tracks which ones you have unlocked.
# Показывает комбо пчёл и отмечает, какие из них уже открыты.
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QComboBox, QLineEdit, QListWidget, QListWidgetItem

from .hive import quest_warning
from .matches import conflicts, filter_combos, rune_access, scan, shape
from .models import ComboState
from .plan_dialog import find_best, steps
from .quests import combo_choice
from .widgets import Button, Dialog, choice, form, label, panel, picture, row, scroll


def diagram(combo, catalog=None):
    pix = QPixmap(208, 132) if catalog else QPixmap(78, 54)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    points = [(c.q * .77, (c.r + c.q / 2) * .89) for c in combo.cells]
    xs, ys = zip(*points)
    width, height = max(xs) - min(xs) + 1, max(ys) - min(ys) + .86
    size = min((pix.width() - 4) / width, (pix.height() - 4) / height)
    for req, (x, y) in zip(combo.cells, points):
        left = (pix.width() - width * size) / 2 + (x - min(xs)) * size
        top = (pix.height() - height * size) / 2 + (y - min(ys)) * size
        vertices = ((0, .43), (.25, 0), (.75, 0), (1, .43), (.75, .86), (.25, .86))
        painter.setBrush(QColor("#1d1d22" if catalog else "#621b20"))
        painter.setPen(QPen(QColor("#edae45" if catalog and req.gifted else "#a1a1aa"), 1))
        painter.drawPolygon(QPolygonF([QPointF(left + q * size, top + r * size) for q, r in vertices]))
        if catalog:
            icon = picture(req.bee, catalog)
            if not icon.isNull():
                scale = min(.84 * size / icon.width(), .72 * size / icon.height())
                w, h = icon.width() * scale, icon.height() * scale
                target = QRectF(left + (size - w) / 2, top + (.86 * size - h) / 2, w, h)
                painter.drawPixmap(target, icon, QRectF(icon.rect()))
            else:
                painter.drawText(QRectF(left, top, size, .86 * size), Qt.AlignCenter, req.bee[:3].title())
    painter.end()
    return pix


def open_combo(window, key, positions=None):
    window.COMBO = key
    window.COMBO_POSITIONS = positions
    window.open_page(2)


def finder(window, results, runes=False):
    profile, catalog = window.STORE.PROFILE, window.STORE.CATALOG
    dialog = Dialog(window, "Rune Finder" if runes else "Find Combos", 660)
    toolbar = row(dialog.BOX)
    search = QLineEdit()
    search.setPlaceholderText("Search by combo, bee, mutation or reward")
    mode = choice(["All", "Active", "Can Form", "Needs Review", "Missing Requirements", "Undiscovered", "For Quest"])
    toolbar.addWidget(search, 1)
    toolbar.addWidget(mode)
    if runes:
        line = row(dialog.BOX)
        fields = choice([catalog.fields[a.field].name for a in catalog.season.anomalies])
        types = choice([r.type for r in catalog.season.runes])
        shapes = QComboBox()
        shapes.setIconSize(QSize(78, 54))
        patterns = {shape(c): c for c in catalog.combos.values()}
        for n, (pattern, combo) in enumerate(sorted(patterns.items(), key=lambda p: (len(p[0]), p[0])), 1):
            shapes.addItem(QIcon(diagram(combo)), f"Shape {n} · {len(pattern)} bees", pattern)
            if pattern == shape(catalog.combos[window.COMBO]):
                shapes.setCurrentIndex(n - 1)
        for widget in (fields, types, shapes):
            line.addWidget(widget, 1)
        access = label("", "gold", True)
        dialog.BOX.addWidget(access)
    info = label("", "muted", True)
    dialog.BOX.addWidget(info)
    options = QListWidget()
    options.setSpacing(2)
    dialog.BOX.addWidget(options, 1)

    def refresh():
        pattern = None
        if runes:
            anomaly = catalog.season.anomalies[fields.currentIndex()]
            rune = catalog.season.runes[types.currentIndex()]
            access.setText(anomaly.name + "   ·   " + rune_access(profile.hive, catalog.fields[anomaly.field], rune))
            pattern = shapes.currentData()
        options.clear()
        items = filter_combos(profile, catalog, results, mode.currentText(), search.text(), pattern)
        order = ["Active", "Match", "Needs review", "No match"]
        for key, status, positions in sorted(items, key=lambda t: (order.index(t[1]), catalog.combos[t[0]].name)):
            item = QListWidgetItem(f"{catalog.combos[key].name}    ·    {status}")
            item.setData(Qt.UserRole, key)
            item.setData(Qt.UserRole + 1, positions)
            options.addItem(item)
        hint = {"Can Form": "Exact matches using unreserved bees, without swaps.",
                "Undiscovered": "Only combos marked as undiscovered.",
                "Needs Review": "At least one placement has unknown requirements."}
        text = hint.get(mode.currentText(), "Only confirmed layouts count as active.")
        if runes:
            text += " Check field access in game."
        info.setText(f"{options.count()} results    ·    " + text)
        if options.count():
            options.setCurrentRow(0)

    def select():
        if not options.currentItem():
            raise ValueError("Choose a combo or change the filters.")

    search.textChanged.connect(refresh)
    mode.currentIndexChanged.connect(refresh)
    if runes:
        for widget in (fields, types, shapes):
            widget.currentIndexChanged.connect(refresh)
    options.itemDoubleClicked.connect(dialog.accept)
    dialog.actions("View Combo", select)
    refresh()
    dialog.resize(700, 540)
    if dialog.exec():
        selected = options.currentItem()
        open_combo(window, selected.data(Qt.UserRole), selected.data(Qt.UserRole + 1))


def edit_progress(window, combo, state):
    dialog = Dialog(window, "Discovery and Reward")
    dialog.BOX.addWidget(label(combo.name, "heading"))
    grid = form(dialog.BOX)
    values = [None, True, False]
    discovered = choice(["Unknown", "Yes", "No"])
    claimed = choice(["Unknown", "Yes", "No"])
    discovered.setCurrentIndex(values.index(state.discovered))
    discovered.setEnabled(not state.active)
    claimed.setCurrentIndex(values.index(state.claimed))
    grid.addRow("Discovered", discovered)
    grid.addRow("Reward claimed", claimed)
    dialog.BOX.addWidget(label("Record what you saw in game. This reward can only be collected once.", "muted", True))

    def save():
        if claimed.currentText() == "Yes" and discovered.currentText() != "Yes":
            raise ValueError("Set Discovered to Yes before recording a claimed reward.")
        updated = ComboState(discovered=values[discovered.currentIndex()], claimed=values[claimed.currentIndex()],
                             active=state.active)
        if updated != state:
            window.change(combos={**window.STORE.PROFILE.combos, combo.id: updated})

    dialog.actions("Save", save)
    dialog.exec()


def render_combo(window, parent):
    profile, catalog = window.STORE.PROFILE, window.STORE.CATALOG
    combo = catalog.combos[window.COMBO]
    state = profile.combos.get(combo.id, ComboState())
    results = scan(profile.hive, catalog)
    items = results[combo.id]
    toolbar = row(parent)
    picker = combo_choice(catalog, combo.id)
    toolbar.addWidget(picker, 1)
    toolbar.addWidget(Button("Find Combos", lambda: finder(window, results)))
    toolbar.addWidget(Button("Rune Finder", lambda: finder(window, results, True)))
    if window.QUEST_LINK:
        toolbar.addWidget(Button("Back to Quest", lambda: window.open_page(1)))

    def choose():
        index = picker.findText(picker.currentText(), Qt.MatchFixedString)
        if index < 0:
            picker.setCurrentText(combo.name)
        elif picker.itemData(index) != window.COMBO:
            open_combo(window, picker.itemData(index))
    picker.activated.connect(choose)
    picker.lineEdit().editingFinished.connect(choose)

    cards = scroll(parent)
    box = panel(cards)
    header = row(box)
    header.addWidget(label(combo.name, "heading", True), 1)
    if window.STORE.plan()[0]:
        header.addWidget(Button("Resume Plan", lambda: steps(window)))
    header.addWidget(Button("Find Best Plan", lambda: find_best(window), True))
    header.addWidget(Button("Edit Progress", lambda: edit_progress(window, combo, state)))
    flags = {None: "Unknown", True: "Yes", False: "No"}
    box.addWidget(label(f"Discovered   {flags[state.discovered]}     ·     Reward claimed   {flags[state.claimed]}"
                        f"     ·     One-time reward   {combo.reward}", "muted", True))
    for quest, goal in profile.pending_goals():
        if goal.combo == combo.id:
            box.addWidget(label(f"{quest.npc}   ·   {goal.title}   ·   {goal.remaining}", "gold", True))
    change = catalog.revisions.get(combo.id)
    if change and change.note:
        box.addWidget(label(change.note, "gold", True))
    if combo.mutation:
        box.addWidget(label(f"Required on every bee   ·   {combo.mutation}", "gold", True))
    if not items:
        box.addWidget(label("This pattern does not fit the unlocked cells.", "error"))
        cards.addStretch()
        return
    selected = window.COMBO_POSITIONS or next(iter(state.active), None)
    index = next((i for i, item in enumerate(items) if item.positions == selected), 0)
    item = items[index]
    active = item.positions in state.active
    if len(items) > 1:
        selector = choice([f"Layout {n}   ·   " + ("Active" if p.positions in state.active else p.status)
                           for n, p in enumerate(items, 1)])
        selector.setCurrentIndex(index)
        selector.activated.connect(lambda i: open_combo(window, combo.id, items[i].positions))
        box.addWidget(selector)
    overlaps = conflicts(results, combo.id, item)
    blocked = False
    if overlaps:
        alternatives = QComboBox()
        for other, positions in overlaps:
            confirmed = positions in profile.combos.get(other, ComboState()).active
            blocked |= confirmed
            n = next(j for j, option in enumerate(results[other], 1) if option.positions == positions)
            alternatives.addItem(f"{catalog.combos[other].name} · Layout {n}" + (" · Active" if confirmed else ""))
        line = row(box)
        line.addWidget(label("Shared bees", "gold"))
        line.addWidget(alternatives, 1)
        line.addWidget(Button("View Alternative", lambda: open_combo(window, *overlaps[alternatives.currentIndex()])))
        text = "Clear the overlapping active layout before confirming this one." if blocked else "Only one layout can use each bee. Check the active border in game."
        box.addWidget(label(text, "gold", True))

    def show(i):
        window.HIGHLIGHTS = list(item.positions)
        window.COMBO_POSITIONS = item.positions
        window.INDEX = i
        window.open_page(0, linked=True)

    def toggle():
        positions = state.active.copy()
        if active:
            linked = [(f"{q.npc} · {combo.name} · {g.title} · {g.remaining}", item.positions)
                      for q, g in profile.pending_goals()
                      if g.combo == combo.id]
            if len(positions) == 1 and linked and not quest_warning(window, window.STORE, linked, "Clear Active"):
                return
            positions.remove(item.positions)
        else:
            positions.append(item.positions)
        updated = ComboState(active=positions, discovered=True, claimed=state.claimed)
        window.change(combos={**profile.combos, combo.id: updated})

    line = row(box)
    status = "Active · confirmed" if active else item.status
    line.addWidget(label(f"{status}   ·   {item.reasons.count('Matches')} / {len(combo.cells)}", "heading"), 1)
    if item.status == "Match" and not blocked:
        line.addWidget(Button("Clear Active" if active else "Confirm Active", toggle))
    line.addWidget(Button("View Hive", lambda: show(item.positions[0]), True))
    if item.status == "Match" and not active and not blocked:
        box.addWidget(label("Confirm only if active in game. This also records discovery.", "muted", True))
    plan = panel(cards)
    line = row(plan, 16)
    preview = label("")
    preview.setPixmap(diagram(combo, catalog))
    line.addWidget(preview)
    grid = form(line)
    for req, i, why in zip(combo.cells, item.positions, item.reasons):
        name = ("★ " if req.gifted else "") + catalog.bees[req.bee].name
        button = Button(why + "  →", lambda pos=i: show(pos))
        grid.addRow(label(name, "", True), button)
        button.setToolTip("Show this bee in the hive")
    star = "★ Gifted required    ·    " if any(c.gifted for c in combo.cells) else ""
    plan.addWidget(label(star + "Select a result to highlight its position in the hive.", "muted", True))
    plan.addWidget(label(f"Layout source   ·   {catalog.data.source}", "muted", True))
    cards.addStretch()
