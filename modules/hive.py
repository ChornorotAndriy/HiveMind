# Displays the hive and lets you edit bees and preview changes.
# Показывает улей и позволяет менять пчёл и их расстановку.
from math import ceil

from PySide6.QtCore import Qt, QPointF, QRectF, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QCheckBox, QGraphicsView, QGraphicsScene, QLineEdit, QSpinBox, QComboBox, QListWidget

from .analysis import hive_type, overview, sources
from .matches import scan
from .models import BUNDLED, Bee, Cell
from .planner import Plan, cost_text, draft_steps
from .suggestions import suggestions
from .widgets import Button, Dialog, choice, form, label, layout, message, mix, panel, picture, portrait, row, scroll


class HiveMap(QGraphicsView):
    selected = Signal(int)
    edit = Signal(int)
    swap = Signal(int, int)

    def __init__(self, hive, levels, selected, highlights=(), catalog=BUNDLED, active=()):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setSceneRect(0, 0, 1, 1)
        self.setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumSize(208, 328)
        self.HIVE = hive
        self.CATALOG = catalog
        self.LEVELS = levels
        self.SELECTED = selected
        self.HIGHLIGHTS = highlights
        self.ACTIVE = active
        self.START = self.HOVER = self.LAST = None
        self.FADE = QVariantAnimation(self)
        self.FADE.setDuration(120)
        self.FADE.setStartValue(0.0)
        self.FADE.setEndValue(1.0)
        self.FADE.valueChanged.connect(lambda: self.viewport().update())

    def geometry_for_cell(self, i):
        height = (ceil(len(self.HIVE.cells) / 5) + .5) * .88
        w = min((self.viewport().width() - 4) / 4.10, (self.viewport().height() - 4) / height)
        x = (self.viewport().width() - w * 4.10) / 2 + i % 5 * .775 * w
        y = (self.viewport().height() - w * height) / 2 + (i // 5 + (i % 5 % 2) / 2) * .88 * w
        h = .83 * w
        y = self.viewport().height() - y - h
        return QPolygonF([QPointF(x + a * w, y + b * h) for a, b in
                          ((0, .5), (.25, 0), (.75, 0), (1, .5), (.75, 1), (.25, 1))])

    def at(self, point):
        for i in range(len(self.HIVE.cells)):
            if self.geometry_for_cell(i).containsPoint(point, Qt.OddEvenFill):
                return i

    def paintEvent(self, event):
        painter = QPainter(self.viewport())
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        painter.fillRect(self.viewport().rect(), QColor("#111114"))
        for i, cell in enumerate(self.HIVE.cells):
            poly = self.geometry_for_cell(i)
            rect = poly.boundingRect()
            w, h = rect.width(), rect.height()
            hover = self.FADE.currentValue() or 0
            value = hover if i == self.HOVER else 1 - hover if i == self.LAST else 0
            bg = "#381012" if i == self.SELECTED else "#18181d"
            edge = "#dc2626" if i == self.SELECTED else "#da9b35" if i in self.HIGHLIGHTS else "#45454c"
            painter.setBrush(mix(bg, "#371719", value))
            painter.setPen(QPen(mix(edge, "#dc2626", value), 1.45 if i == self.SELECTED else 1))
            painter.drawPolygon(poly)
            if i in self.ACTIVE:
                painter.setPen(QPen(QColor("#e4e4e7"), 1))
                center = rect.center()
                painter.drawPolygon(QPolygonF([center + (p - center) * .87 for p in poly]))
            font = self.font()
            font.setPixelSize(max(10, min(16, int(w * .22))))
            painter.setFont(font)
            painter.setPen(QColor("#9898a1"))
            bee = cell.bee
            if not bee:
                mark = {"Empty": "+", "Locked": "×", "Not visible": "?"}
                painter.drawText(rect, Qt.AlignCenter, mark[cell.state])
                continue
            pix = picture(bee.species, self.CATALOG)
            if pix.isNull():
                painter.drawText(rect, Qt.AlignCenter, bee.species[:3].title())
            else:
                ratio = min(.95 * w / pix.width(), (.77 if self.LEVELS else .9) * h / pix.height())
                pw, ph = pix.width() * ratio, pix.height() * ratio
                target = QRectF(rect.center().x() - pw / 2, rect.y() + h * (.4 if self.LEVELS else .5) - ph / 2, pw, ph)
                painter.drawPixmap(target, pix, QRectF(pix.rect()))
            painter.setPen(QColor("#ffffff"))
            if bee.gifted:
                painter.drawText(rect.adjusted(w * .21, -1, 0, 0), Qt.AlignLeft | Qt.AlignTop, "★")
            if cell.fixed:
                painter.drawText(rect.adjusted(0, -1, -w * .21, 0), Qt.AlignRight | Qt.AlignTop, "◆")
            if self.LEVELS:
                font.setWeight(QFont.Medium)
                painter.setFont(font)
                area = rect.adjusted(0, 0, -w * .22, -h * .02)
                flag = Qt.AlignRight | Qt.AlignBottom
                number = str(bee.level or "?")
                painter.setPen(QColor("#101014"))
                for dx, dy in ((0, -1), (1, 0), (-1, 0), (0, 1)):
                    painter.drawText(area.translated(dx, dy), flag, number)
                painter.setPen(QColor("#ffffff"))
                painter.drawText(area, flag, number)
        painter.end()

    def hover(self, i):
        if self.HOVER != i:
            self.LAST, self.HOVER = self.HOVER, i
            self.FADE.stop()
            self.FADE.start()
            self.viewport().setCursor(Qt.PointingHandCursor if i is not None else Qt.ArrowCursor)

    def mouseMoveEvent(self, event):
        self.hover(self.at(event.position()))

    def leaveEvent(self, event):
        self.hover(None)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.START = self.at(event.position())

    def mouseReleaseEvent(self, event):
        i, start = self.at(event.position()), self.START
        self.START = None
        if start is not None and i is not None:
            if i == start:
                self.SELECTED = i
                self.viewport().update()
                self.selected.emit(i)
            else:
                self.swap.emit(start, i)

    def mouseDoubleClickEvent(self, event):
        i = self.at(event.position())
        if i is not None:
            self.edit.emit(i)

    def wheelEvent(self, event):
        event.ignore()


def quest_warning(parent, store, warnings, action):
    dialog = Dialog(parent, "Quest conflict", 520)
    dialog.BOX.addWidget(label("This combo is still needed for an unfinished quest.", "gold", True))
    cards = scroll(dialog.BOX)

    def show(positions):
        view = Dialog(dialog, "Current Hive", 390)
        canvas = HiveMap(store.PROFILE.hive, store.PROFILE.levels, None, positions, store.CATALOG)
        canvas.setEnabled(False)
        view.BOX.addWidget(canvas, 1)
        view.BOX.addWidget(Button("Close", view.accept))
        view.resize(460, 560)
        view.exec()

    for text, positions in warnings:
        line = row(cards)
        line.addWidget(label(text, wrap=True), 1)
        line.addWidget(Button("View Hive", lambda p=positions: show(p)))
    cards.addStretch()
    dialog.actions(action, lambda: None)
    dialog.resize(640, 320)
    return dialog.exec()


def edit_cell(parent, cell, catalog):
    dialog = Dialog(parent, "Edit bee" if cell.bee else "Add bee")
    grid = form(dialog.BOX)
    original = cell.bee
    state = choice(["Occupied", "Empty", "Not visible", "Locked"], cell.state if cell.state != "Empty" else "Occupied")
    grid.addRow("Cell state", state)
    species = QComboBox()
    species.setEditable(True)
    species.setInsertPolicy(QComboBox.NoInsert)
    for bee in sorted(catalog.bees.values(), key=lambda b: b.name):
        species.addItem(bee.name, bee.id)
    species.completer().setFilterMode(Qt.MatchContains)
    if original:
        species.setCurrentText(catalog.bees[original.species].name)
    grid.addRow("Bee", species)
    level = QSpinBox()
    level.setRange(0, 99)
    level.setSpecialValueText("Unknown")
    grid.addRow("Level", level)
    gifted = choice(["Unknown", "Gifted", "Standard"])
    grid.addRow("Gifted", gifted)
    mutation = choice(["Unknown", "None"] + sorted({c.mutation for c in catalog.combos.values() if c.mutation}))
    mutation.setEditable(True)
    grid.addRow("Mutation", mutation)
    beequip = QLineEdit()
    grid.addRow("Beequip", beequip)
    fixed = QCheckBox("Lock position")
    fixed.setChecked(cell.fixed)
    protected = QCheckBox("Protect from replacement")
    grid.addRow("", fixed)
    grid.addRow("", protected)

    def update():
        for item in (species, level, gifted, mutation, beequip, protected):
            item.setEnabled(state.currentText() == "Occupied")

    def reset():
        current = original if original and species.currentText() == catalog.bees[original.species].name else None
        level.setValue((current.level or 0) if current else 0)
        gifted.setCurrentIndex({None: 0, True: 1, False: 2}[current.gifted if current else None])
        mutation.setCurrentText(current.mutation if current else "Unknown")
        beequip.setText(current.beequip if current else "Unknown")
        protected.setChecked(bool(current and current.protected))

    result = []
    def save():
        bee = None
        if state.currentText() == "Occupied":
            index = species.findText(species.currentText(), Qt.MatchFixedString)
            if index < 0:
                raise ValueError("Choose a bee from the list.")
            selected = species.itemData(index)
            bee = Bee(species=selected, level=level.value() or None, gifted=[None, True, False][gifted.currentIndex()],
                      mutation=mutation.currentText().strip() or "Unknown", beequip=beequip.text().strip() or "Unknown",
                      protected=protected.isChecked())
            if original and original.species == selected:
                bee.id = original.id
        if original and (not bee or bee.id != original.id) and (original.protected or cell.fixed):
            raise ValueError("Remove the lock or protection and save before replacing this bee.")
        result.append(Cell(state=state.currentText(), bee=bee, fixed=fixed.isChecked()))

    state.currentTextChanged.connect(update)
    species.currentTextChanged.connect(reset)
    reset()
    update()
    dialog.actions("Save", save)
    if dialog.exec():
        return result[0]


def bee_details(parent, bee):
    catalog = parent.STORE.CATALOG
    dialog = Dialog(parent, catalog.bees[bee.species].name, 475)
    traits = catalog.traits[bee.species]
    dialog.BOX.addWidget(portrait(bee.species, catalog=catalog))
    grid = form(dialog.BOX)
    grid.addRow("Abilities", label(", ".join(traits.abilities_for(bee)) or "None", wrap=True))
    grid.addRow("Passives", label(", ".join(traits.passives) or "None", wrap=True))
    if traits.gifted_ability and not bee.gifted:
        grid.addRow("Requires Gifted", label(traits.gifted_ability))
    if traits.beequip:
        grid.addRow(traits.beequip.item, label(", ".join(traits.beequip.abilities), wrap=True))
        if traits.beequip.replaces and bee.beequip.casefold() == "unknown":
            grid.addRow("Check Beequip", label(f"{traits.beequip.replaces} depends on equipment.", wrap=True))
    status = {True: "Gifted", False: "Standard", None: "Gifted unknown"}[bee.gifted]
    dialog.BOX.addWidget(label(f"Gifted hive bonus   ·   {status}", "heading"))
    for bonus in traits.gifted_bonus:
        dialog.BOX.addWidget(label(bonus.display()))
    dialog.BOX.addWidget(label("Only confirmed Gifted bees count. A bonus applies once per species.", "muted", True))
    dialog.exec()


def show_report(parent, hive):
    profile, catalog = parent.STORE.PROFILE, parent.STORE.CATALOG
    groups = sources(hive, catalog)
    stats = overview(hive, catalog, groups)
    dialog = Dialog(parent, "Hive summary", 570)
    dialog.BOX.addWidget(label(hive_type(stats), "heading", True))
    for fields in (("Bees", "Gifted", "Unique Gifted", "Not visible"), ("Avg. level", "Known levels")):
        dialog.BOX.addWidget(label("     ·     ".join(f"{k}   {stats[k]}" for k in fields), "muted", True))

    results = scan(hive, catalog)
    for key, items in results.items():
        active = profile.combos[key].active if key in profile.combos else []
        for n, item in enumerate(items, 1):
            if item.status == "No match":
                continue
            status = "Active" if item.positions in active else item.status
            name = catalog.combos[key].name + (f" · Layout {n}" if len(items) > 1 else "")
            groups.setdefault("Combo layouts", {})[f"{name}   ·   {status}"] = item.positions
    groups.setdefault("Combo layouts", {})
    abilities = set()
    for traits in catalog.traits.values():
        abilities.update(traits.abilities)
        if traits.gifted_ability:
            abilities.add(traits.gifted_ability)
        if traits.beequip:
            abilities.update(traits.beequip.abilities)
    groups["No recorded sources"] = {name: [] for name in sorted(abilities - groups["Ability sources"].keys())}
    section = choice(groups, "Species")
    dialog.BOX.addWidget(section)
    hint = label("", "muted", True)
    dialog.BOX.addWidget(hint)
    entries = QListWidget()
    entries.setSpacing(2)
    dialog.BOX.addWidget(entries, 1)
    rules = {
        "Unknown details": "Check these cells to improve the report. One bee may have several unknown properties.",
        "Ability sources": "Counted once per source bee. Buff uptime cannot be inferred from a snapshot.",
        "No recorded sources": "No confirmed bee provides these abilities. Check unknown details before making changes.",
        "Passive sources": "Each bee with the listed passive counts as one source.",
        "Gifted hive bonuses": "Each confirmed Gifted species contributes its bonus once, even with duplicate bees.",
        "Levels": "Only known levels contribute to the average.",
        "Combo layouts": "Only confirmed layouts count as active. Review shared bees in Hive Combo Helper."
    }

    def refresh():
        group = section.currentText()
        rule = rules.get(group, "Each occupied cell counts once. Select a row to highlight its bees.")
        entries.clear()
        for name, positions in sorted(groups[group].items(), key=lambda pair: -len(pair[1])):
            count = "" if not positions or group in ("Gifted hive bonuses", "Combo layouts") else f"    ·    {len(positions)}"
            entries.addItem(name + count)
            entries.item(entries.count() - 1).setData(Qt.UserRole, list(positions))
        if entries.count():
            entries.setCurrentRow(0)
        else:
            rule = "None recorded. " + rule
        hint.setText(rule)
        show.setEnabled(bool(entries.count()) and group != "No recorded sources")

    def highlight():
        positions = entries.currentItem().data(Qt.UserRole)
        if not positions:
            return
        parent.INDEX = positions[0]
        parent.HIGHLIGHTS = positions
        parent.COMBO_POSITIONS = None
        dialog.accept()
        parent.render()

    show = Button("Show in Hive", highlight, True)
    dialog.BOX.addWidget(show)
    entries.itemDoubleClicked.connect(highlight)
    section.currentIndexChanged.connect(refresh)
    refresh()
    dialog.resize(630, 540)
    dialog.exec()


def show_suggestions(window):
    profile, catalog = window.STORE.PROFILE, window.STORE.CATALOG
    dialog = Dialog(window, "Hive suggestions", 600)
    dialog.BOX.addWidget(label("Each suggestion is checked against your current hive. Preview changes before replacing a bee.", "muted", True))
    cards = scroll(dialog.BOX)
    def locate(position):
        window.INDEX = position
        window.HIGHLIGHTS = []
        dialog.accept()
        window.render()

    options = suggestions(profile, catalog)
    if not options:
        text = "Add bees to your hive first." if not any(c.bee for c in profile.hive.cells) else "No suitable changes for the current hive."
        panel(cards).addWidget(label(text, "muted", True))
    for item in options:
        box = panel(cards)
        top = row(box)
        top.addWidget(label(item.title, "heading", True), 1)
        top.addWidget(Button("Show in Hive", lambda i=item.position: locate(i)))
        box.addWidget(label(item.reason, "", True))
        loss = ", ".join(item.losses) or "No confirmed bonuses or sources lost"
        box.addWidget(label("Tradeoff   ·   " + loss, "error" if item.losses else "muted", True))
        box.addWidget(label("Quests   ·   " + (", ".join(item.quests) or "No known change"), "muted", True))
    if profile.equipped_amulets:
        box = panel(cards, "Equipped amulets")
        for item in profile.equipped_amulets.values():
            box.addWidget(label(item.name, "gold"))
            box.addWidget(label(item.stats, "muted", True))
    cards.addStretch()
    dialog.resize(600, 540)
    dialog.exec()


def render_hive(window, parent):
    catalog = window.STORE.CATALOG
    profile = window.STORE.PROFILE
    hive = profile.hive
    if window.QUEST_LINK:
        link = row(parent)
        link.addWidget(Button("Back to Quest", lambda: window.open_page(1)))
        link.addStretch()
    main = row(parent, 16)
    board = panel(main, stretch=6)
    title = row(board)
    title.addWidget(label("Hive layout", "heading"))
    title.addStretch()
    title.addWidget(Button("Suggestions", lambda: show_suggestions(window)))
    title.addWidget(Button("Summary", lambda: show_report(window, hive)))
    stats = overview(hive, catalog)
    counts = row(board)
    counts.addWidget(label("     ".join(f"{k}   {stats[k]}" for k in ("Bees", "Gifted", "Avg. level")), "muted"), 1)
    if window.STORE.plan()[0]:
        from .plan_dialog import steps
        counts.addWidget(Button("Resume Plan", lambda: steps(window)))
    window.INDEX = min(window.INDEX, len(hive.cells) - 1)
    active = {i for state in profile.combos.values() for positions in state.active for i in positions}
    canvas = HiveMap(hive, profile.levels, window.INDEX, window.HIGHLIGHTS, catalog, active)
    board.addWidget(canvas, 1)
    legend = row(board, 7)
    legend.addWidget(label("★  Gifted   ", "muted"))
    mark = label("")
    mark.setFixedSize(14, 14)
    mark.setStyleSheet("background:#381012; border:1px solid #dc2626;")
    legend.addWidget(mark)
    legend.addWidget(label("Selected", "muted"))
    if active:
        legend.addWidget(label("⬡ Active", "muted"))
    legend.addStretch()
    levels = QCheckBox("Levels")
    levels.setChecked(profile.levels)
    legend.addWidget(levels)
    levels.toggled.connect(lambda on: window.change(levels=on))

    side = layout()
    main.addLayout(side, 5)

    def edit(i):
        window.INDEX = i
        changed = edit_cell(window, hive.cells[i], catalog)
        if changed is not None and changed != hive.cells[i]:
            updated = hive.model_copy(deep=True)
            updated.cells[i] = changed
            window.save_hive(updated)

    def select(i):
        window.INDEX = i
        if side.count():
            old = side.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        info = panel(side, stretch=1)
        cell = hive.cells[i]
        bee = cell.bee
        top = row(info)
        top.addWidget(label("Selected bee", "heading"), 1)
        if bee:
            top.addWidget(label({True: "★ Gifted", False: "Standard", None: "Gifted unknown"}[bee.gifted], "muted"))
            info.addWidget(portrait(bee.species, catalog=catalog))
            data = catalog.bees[bee.species]
            grid = form(info)
            for name, value in (("Name", data.name), ("Level", bee.level or "Unknown"), ("Rarity", data.rarity),
                                ("Color", data.color), ("Mutation", bee.mutation), ("Beequip", bee.beequip)):
                grid.addRow(label(name, "muted"), label(value))
            fixed = QCheckBox("Lock position")
            fixed.setChecked(cell.fixed)
            fixed.toggled.connect(lambda on: lock(i, on))
            info.addWidget(fixed)
        else:
            info.addStretch()
            info.addWidget(label("Your hive is empty" if not stats["Bees"] and cell.state == "Empty" else cell.state, "heading"))
            info.addWidget(label("Select a cell and add a bee. Double-click any cell to edit it.", "muted", True))
        info.addStretch()
        buttons = row(info)
        buttons.addWidget(Button("Edit Bee" if bee else "Add Bee", lambda: edit(i), True))
        if bee:
            buttons.addWidget(Button("Details", lambda: bee_details(window, bee)))
        buttons.addWidget(Button("Preview Changes", lambda: preview(window)))
        buttons.addStretch()
        info.parentWidget().show()

    def lock(i, on):
        updated = hive.model_copy(deep=True)
        updated.cells[i].fixed = on
        window.save_hive(updated)

    def swap(start, end):
        try:
            updated = hive.model_copy(deep=True)
            updated.swap(start, end)
            if message(window, "Swap bees", "Swap these two bees with their levels, mutations and beequips?", "Swap"):
                window.INDEX = end
                window.save_hive(updated)
        except ValueError as error:
            message(window, "Swap bees", str(error))

    canvas.selected.connect(select)
    canvas.edit.connect(edit)
    canvas.swap.connect(swap)
    select(window.INDEX)


def preview(window):
    from .plan_dialog import comparison, save_plan, steps

    store = window.STORE
    expected = store.ID, store.VERSION
    draft, stale = store.draft()
    saved = store.PROFILE.hive
    reason = "Your saved hive changed." if stale else ""
    if draft and not stale:
        try:
            draft_steps(saved, draft)
        except ValueError as error:
            reason = str(error)
    if reason:
        if not message(window, "Outdated draft", reason + " Discard the old draft?", "Discard"):
            return
        store.discard_draft()
        draft = None
    draft = draft or saved.model_copy(deep=True)
    dialog = Dialog(window, "Preview Changes", 800)
    maps = row(dialog.BOX)
    left = panel(maps, "Saved hive", 1)
    right = panel(maps, "Draft · drag to swap", 1)
    left.addWidget(HiveMap(saved, store.PROFILE.levels, None, catalog=store.CATALOG), 1)
    canvas = HiveMap(draft, store.PROFILE.levels, window.INDEX, catalog=store.CATALOG)
    right.addWidget(canvas, 1)
    status = label("", "muted", True)
    dialog.BOX.addWidget(status)

    def update():
        swaps = draft_steps(saved, draft)
        if draft != saved:
            store.save_draft(draft)
        else:
            store.discard_draft()
        canvas.viewport().update()
        if swaps is None:
            text = "Bee or property changes require separate edits. Swaps alone cannot produce this draft."
        else:
            text = cost_text(len(swaps), store.PROFILE.swappers)
        guide.setEnabled(bool(swaps) and (store.PROFILE.swappers is None or store.PROFILE.swappers >= len(swaps)))
        status.setText(text)

    def swap(a, b):
        try:
            if saved.cells[a].fixed or saved.cells[b].fixed:
                raise ValueError("Unlock these positions in the saved hive first.")
            draft.swap(a, b)
            update()
        except ValueError as error:
            message(dialog, "Swap bees", str(error))

    def edit(i):
        cell = edit_cell(dialog, draft.cells[i], store.CATALOG)
        if cell:
            old = draft.cells[i]
            try:
                draft.cells[i] = cell
                update()
            except ValueError as error:
                draft.cells[i] = old
                message(dialog, "Edit Draft Bee", str(error))

    def discard():
        if message(dialog, "Restore Original Hive", "Discard all draft changes?", "Restore"):
            store.discard_draft()
            dialog.reject()

    def apply():
        if window.save_hive(draft, discard=True):
            dialog.accept()

    def guide_swaps():
        plan = Plan(start=saved, steps=draft_steps(saved, draft))
        if save_plan(dialog, store, plan, expected):
            dialog.done(2)

    canvas.swap.connect(swap)
    canvas.edit.connect(edit)
    buttons = row(dialog.BOX)
    buttons.addWidget(Button("Edit Draft Bee", lambda: edit(canvas.SELECTED)))
    buttons.addWidget(Button("Restore Original Hive", discard))
    buttons.addWidget(Button("Compare", lambda: comparison(dialog, store, draft)))
    guide = Button("View Steps", guide_swaps)
    buttons.addWidget(guide)
    buttons.addStretch()
    buttons.addWidget(Button("Keep Draft", dialog.reject))
    buttons.addWidget(Button("Apply Changes", apply, True))
    update()
    dialog.resize(930, 610)
    if dialog.exec() == 2:
        steps(window)
